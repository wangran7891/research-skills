#!/usr/bin/env python3
"""Pre-simulation static audit gate for unipolar TFT/OTFT Spectre DUT netlists.

Performs fast (< 2 s), zero-simulation checks before launching EDA batches:
1. Security & desensitization redline (0 DUT resistors, 0 leaked model/credential tokens)
2. Subcircuit hierarchy integrity, device counts, explicit cap & area summary
3. Unipolar ratioed gate pull-up / VTUNE-bias pull-down ratio check
4. Differential 5T gain ratio (W_in / W_L) and same-L matching check
5. Series-stack pull-up warning on critical phase drivers

Usage:
    python scripts/static_audit.py <dut.scs> [--top TOP_SUBCKT] [--min-5t-ratio 50]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple


# Sanitized security patterns: detect leaked model definitions, PDK includes,
# compact-model card overrides, credentials, or on-chip resistors.
FORBIDDEN_PATTERNS = [
    ("model_card_def", re.compile(r"^\s*model\s+\w+\s+(?:p?mos|n?mos|tft|bsim|rpi|ekv)", re.I | re.M)),
    ("restricted_include", re.compile(r"^\s*include\s+[\"'].*(?:pdk|foundry|model|corner|license)", re.I | re.M)),
    ("credential_or_license", re.compile(r"\b(?:password|passwd|secret_key|private_key|flexlm|lm_license)\b", re.I)),
    ("ip_address_literal", re.compile(r"\b(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}\b")),
]

SUBCKT_RE = re.compile(
    r"^\s*subckt\s+(\w+)\s*\(([^)]*)\)\s*\n(.*?)^\s*ends\s+\1\b",
    re.M | re.S,
)
INST_RE = re.compile(r"^(\w+)\s+\(([^)]+)\)\s+(\w+)(?:\s+(.*))?$")
UNIT_SCALE = {
    "f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3,
    "k": 1e3, "meg": 1e6, "g": 1e9, "": 1.0,
}


def parse_eng(value: str, params: Dict[str, float]) -> Optional[float]:
    raw = value.strip().strip("()")
    if raw in params:
        return params[raw]
    m = re.fullmatch(r"([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z]*)", raw)
    if not m:
        return None
    num, unit = float(m.group(1)), m.group(2).lower()
    if unit not in UNIT_SCALE:
        return None
    return num * UNIT_SCALE[unit]


def parse_kv(text: str) -> Dict[str, str]:
    result: Dict[str, str] = {}
    if not text:
        return result
    for token in text.split():
        if "=" in token:
            k, v = token.split("=", 1)
            result[k.strip()] = v.strip()
    return result


def parse_netlist(text: str) -> Dict[str, dict]:
    joined = re.sub(r"\\\r?\n\s*", " ", text)
    subckts: Dict[str, dict] = {}
    for name, pin_str, body in SUBCKT_RE.findall(joined):
        pins = [p for p in pin_str.strip().split() if p]
        defaults: Dict[str, float] = {}
        rows = []
        for raw_line in body.splitlines():
            line = raw_line.split("//", 1)[0].strip()
            if not line:
                continue
            if line.lower().startswith("parameters "):
                for k, v in parse_kv(line[len("parameters "):]).items():
                    val = parse_eng(v, defaults)
                    if val is not None:
                        defaults[k] = val
                continue
            m = INST_RE.fullmatch(line)
            if not m:
                continue
            inst, net_str, master, opt_str = m.groups()
            rows.append({
                "inst": inst,
                "nets": net_str.split(),
                "master": master,
                "params": parse_kv(opt_str or ""),
            })
        subckts[name] = {"name": name, "pins": pins, "defaults": defaults, "rows": rows}
    return subckts


def expand_counts(
    subckts: Dict[str, dict],
    root: str,
    overrides: Optional[Dict[str, float]] = None,
) -> Tuple[Counter, float, float, List[str]]:
    devices: Counter = Counter()
    total_cap_f = 0.0
    total_area_um2 = 0.0
    errors: List[str] = []

    def walk(name: str, inst_params: Dict[str, float], mult: int = 1) -> None:
        nonlocal total_cap_f, total_area_um2
        cell = subckts[name]
        env = dict(cell["defaults"])
        env.update(inst_params)
        for row in cell["rows"]:
            master = row["master"]
            low = master.lower()
            if low == "resistor":
                devices["resistor"] += mult
                continue
            if low == "capacitor":
                devices["capacitor"] += mult
                c_val = parse_eng(row["params"].get("c", "0"), env)
                if c_val is not None:
                    total_cap_f += c_val * mult
                continue
            if master in subckts:
                child = subckts[master]
                if len(row["nets"]) != len(child["pins"]):
                    errors.append(
                        f"Port count mismatch: {name}.{row['inst']} passes {len(row['nets'])} "
                        f"nets to {master} ({len(child['pins'])} pins)"
                    )
                child_env: Dict[str, float] = {}
                for k, v in row["params"].items():
                    val = parse_eng(v, env)
                    if val is not None:
                        child_env[k] = val
                walk(master, child_env, mult)
            else:
                # Treat remaining 3-terminal leaf primitives as TFT instances
                devices["tft"] += mult
                w = parse_eng(row["params"].get("w", "0"), env) or 0.0
                l = parse_eng(row["params"].get("l", "0"), env) or 0.0
                m = parse_eng(row["params"].get("m", "1"), env) or 1.0
                total_area_um2 += (w * 1e6) * (l * 1e6) * m * mult

    walk(root, overrides or {})
    return devices, total_cap_f * 1e12, total_area_um2, errors


def check_ratioed_gates(
    subckts: Dict[str, dict],
    min_ratio_warn: float,
    min_ratio_fail: float,
) -> Tuple[List[str], List[str]]:
    """Detect broken pull-up vs VTUNE-bias pull-down ratios in unipolar gates."""
    errors: List[str] = []
    warnings: List[str] = []
    bias_rail_names = {"vtune", "tune", "vneg", "vbb"}
    supply_rail_names = {"vlogic", "vdd", "vdd_dig", "ldig"}

    for cname, cell in subckts.items():
        env = cell["defaults"]
        # Group leaf TFTs by driven internal node
        pull_up_wl: Dict[str, float] = defaultdict(float)
        bias_dn_wl: Dict[str, float] = defaultdict(float)

        for row in cell["rows"]:
            if row["master"] in subckts or row["master"].lower() in ("capacitor", "resistor"):
                continue
            if len(row["nets"]) != 3:
                continue
            d, g, s = row["nets"]
            w = parse_eng(row["params"].get("w", "0"), env)
            l = parse_eng(row["params"].get("l", "0"), env)
            m = parse_eng(row["params"].get("m", "1"), env) or 1.0
            if not w or not l:
                continue
            wl = (w / l) * m
            dl, gl, sl = d.lower(), g.lower(), s.lower()
            # Diode-connected pull-down to negative bias rail: (VTUNE, VTUNE, node)
            if dl in bias_rail_names and gl in bias_rail_names and sl not in bias_rail_names:
                bias_dn_wl[s] += wl
            # Signal-driven pull-up from VLOGIC to node: (node, sig, VLOGIC)
            if sl in supply_rail_names and gl not in supply_rail_names and gl != dl:
                pull_up_wl[d] += wl

        for node, dn in bias_dn_wl.items():
            up = pull_up_wl.get(node, 0.0)
            if up <= 0.0 or dn <= 0.0:
                continue
            # Ignore level-shifter seed/assist output nodes (normally driven by stacked MHI)
            if any(tok in cname.lower() for tok in ("level", "phase", "shifter")):
                continue
            ratio = up / dn
            msg = (
                f"Ratioed node {cname}.{node}: pull-up (W/L)={up:.2f} vs "
                f"VTUNE-bias (W/L)={dn:.2f} -> ratio={ratio:.2f}:1"
            )
            if ratio < min_ratio_fail:
                errors.append(f"FAIL_RATIO (<{min_ratio_fail}:1): {msg}")
            elif ratio < min_ratio_warn:
                warnings.append(f"LOW_RATIO (<{min_ratio_warn}:1): {msg}")
    return errors, warnings


def check_diff_5t(subckts: Dict[str, dict], min_5t_ratio: float) -> Tuple[List[str], List[str]]:
    """Audit instantiated 5T differential stages for same-L matching and W_in/W_L floor."""
    errors: List[str] = []
    warnings: List[str] = []

    # Identify 5T-like subcircuits (parameters include mi and ml, or MIP/MLP devices)
    five_t_masters = set()
    for cname, cell in subckts.items():
        inst_names = {r["inst"].upper() for r in cell["rows"]}
        if {"MIP", "MIN", "MLP", "MLN"}.issubset(inst_names):
            five_t_masters.add(cname)
            # Check same-L inside master
            l_vals = {}
            for r in cell["rows"]:
                if r["inst"].upper() in ("MIP", "MIN", "MLP", "MLN"):
                    l_vals[r["inst"].upper()] = r["params"].get("l", "")
            if len(set(l_vals.values())) > 1:
                errors.append(f"MISMATCHED_L in {cname}: {l_vals} (input/load must share identical L)")

    for cname, cell in subckts.items():
        env = cell["defaults"]
        for row in cell["rows"]:
            if row["master"] not in five_t_masters:
                continue
            m_env = dict(subckts[row["master"]]["defaults"])
            for k, v in row["params"].items():
                val = parse_eng(v, env)
                if val is not None:
                    m_env[k] = val
            mi = m_env.get("mi")
            ml = m_env.get("ml")
            if mi and ml and ml > 0:
                ratio = mi / ml
                if ratio < min_5t_ratio:
                    warnings.append(
                        f"LOW_5T_GAIN_RATIO: {cname}.{row['inst']} ({row['master']}) "
                        f"W_in/W_L={ratio:.1f} (< {min_5t_ratio:.1f}; check gain collapse!)"
                    )
    return errors, warnings


def check_series_stacks(subckts: Dict[str, dict]) -> List[str]:
    """Warn if critical phase/hold level shifters use >= 3 series pull-up FETs."""
    warnings: List[str] = []
    for cname, cell in subckts.items():
        if not any(tok in cname.lower() for tok in ("snap", "hold", "phase", "az")):
            continue
        hi_count = sum(1 for r in cell["rows"] if re.match(r"^MHI\d+$", r["inst"], re.I))
        if hi_count >= 3:
            warnings.append(
                f"DEEP_SERIES_STACK: {cname} has {hi_count} series MHI pull-up FETs "
                f"({hi_count}x R_on + {hi_count}x R_c; verify rising edge <= 10 us at SS)"
            )
    return warnings


def audit_file(path: Path, top: Optional[str], min_5t_ratio: float, min_ratio_warn: float, min_ratio_fail: float) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    errors: List[str] = []
    warnings: List[str] = []

    for label, pattern in FORBIDDEN_PATTERNS:
        hits = pattern.findall(text)
        if hits:
            errors.append(f"SECURITY_VIOLATION ({label}): {len(hits)} match(es) found in {path.name}")

    subckts = parse_netlist(text)
    if not subckts:
        errors.append("No Spectre subckt blocks parsed.")
        return {"file": str(path.name), "status": "FAIL", "errors": errors, "warnings": warnings}

    # Default top = last defined subcircuit not referenced by others (or last subckt)
    if top is None:
        referenced = {r["master"] for c in subckts.values() for r in c["rows"] if r["master"] in subckts}
        roots = [name for name in subckts if name not in referenced]
        top = roots[-1] if roots else list(subckts.keys())[-1]
    elif top not in subckts:
        errors.append(f"Requested --top subckt '{top}' not found in {path.name}")
        return {"file": str(path.name), "status": "FAIL", "errors": errors, "warnings": warnings}

    devices, cap_pf, area_um2, hier_errors = expand_counts(subckts, top)
    errors.extend(hier_errors)
    if devices.get("resistor", 0) > 0:
        errors.append(f"DUT_RESISTOR_VIOLATION: {devices['resistor']} resistor(s) found inside {top}")

    r_err, r_warn = check_ratioed_gates(subckts, min_ratio_warn, min_ratio_fail)
    errors.extend(r_err)
    warnings.extend(r_warn)

    g_err, g_warn = check_diff_5t(subckts, min_5t_ratio)
    errors.extend(g_err)
    warnings.extend(g_warn)

    warnings.extend(check_series_stacks(subckts))

    return {
        "file": path.name,
        "top_subckt": top,
        "status": "PASS" if not errors else "FAIL",
        "summary": {
            "subckt_count": len(subckts),
            "tft_instances": devices.get("tft", 0),
            "capacitor_instances": devices.get("capacitor", 0),
            "dut_resistors": devices.get("resistor", 0),
            "explicit_cap_pF": round(cap_pf, 3),
            "total_tft_area_mm2": round(area_um2 * 1e-6, 5),
        },
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Pre-simulation static audit for unipolar TFT DUT netlists.")
    parser.add_argument("netlist", type=Path, help="Path to public Spectre DUT netlist (.scs)")
    parser.add_argument("--top", default=None, help="Top subcircuit name (auto-detected if omitted)")
    parser.add_argument("--min-5t-ratio", type=float, default=50.0, help="Warn if 5T W_in/W_L falls below this")
    parser.add_argument("--min-ratio-warn", type=float, default=8.0, help="Warn if ratioed gate (W/L)_up/(W/L)_dn < value")
    parser.add_argument("--min-ratio-fail", type=float, default=5.0, help="Fail if ratioed gate (W/L)_up/(W/L)_dn < value")
    parser.add_argument("--strict-warnings", action="store_true", help="Exit non-zero on warnings too")
    args = parser.parse_args()

    if not args.netlist.is_file():
        print(json.dumps({"status": "FAIL", "errors": [f"File not found: {args.netlist}"]}, indent=2))
        return 2

    report = audit_file(
        args.netlist, args.top, args.min_5t_ratio, args.min_ratio_warn, args.min_ratio_fail
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if report["status"] != "PASS":
        return 1
    if args.strict_warnings and report["warnings"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
