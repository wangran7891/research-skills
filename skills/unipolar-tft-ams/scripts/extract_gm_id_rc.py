#!/usr/bin/env python3
"""Contact-resistance-aware gm/ID normalized LUT extractor (Guest EDA only).

Generates a sanitized Spectre DC/AC characterization deck that wraps a single
unit TFT with external symmetric contact resistors R_S = R_D = 0.5 * (R_c*W / W)
(or scaled by user-supplied de-embedding factor) and provides a helper to compute normalized electrical metrics. The command-line runner
generates decks only by default; it does not parse waveforms or export CSV automatically.

SECURITY CONTRACT:
- Never hardcode PDK model paths, parameter names, or raw model values here.
- Pass --model-include and --model-name strictly inside the EDA guest VM.
- Generated decks and waveform data are private, guest-local. Review any derived metrics before sharing.
- Never run this helper when project simulations are paused. Explicit --run is required to invoke Spectre.

Usage (inside EDA guest):
    python extract_gm_id_rc.py \
      --model-include "<GUEST_WRAPPER.scs>" \
      --model-name "<DEVICE_MODEL>" \
      --polarity p \
      --wf-um <VERIFIED_W_UM> --lengths <VERIFIED_L_LIST> \
      --rc-values <VERIFIED_TOTAL_RC_W_LIST> --vsup <RAIL> \
      --vds-mag <VDS_MAG> --vgs-start <VGS_START> --vgs-stop <VGS_STOP> --vgs-step <STEP> --ac-freq <FREQ> \
      --out-dir ./lut_work \
      --dry-run
"""

from __future__ import annotations

import argparse
import csv
import math
import subprocess
import sys
from pathlib import Path
from typing import List


DECK_TEMPLATE = """simulator lang=spectre
global 0
// Guest-only contact-resistance-aware gm/ID extraction deck.
// Do NOT copy this generated deck off the EDA guest; export only the normalized CSV.
include "{model_include}"

parameters wf={wf_u}u lch={l_u}u rc_end={rc_end_ohm} vgs_mag={vgs_start} vds_mag={vds_mag}

// Polarity sign: +1 for n-type (V_G > 0, V_D > 0), -1 for p-type (V_S = V_SUP, V_G/V_D pulled down)
VSRC (src_ext 0) vsource dc=0
VSUP (vsup 0) vsource dc={vsup}
VGS_S (gate_bias vsup) vsource dc={sgn}*vgs_mag
VDS_S (drain_ext vsup) vsource dc={sgn}*vds_mag

// External contact resistances (testbench harness only; never inside DUT)
RS (vsup s_int) resistor r=rc_end
RD (drain_ext d_int) resistor r=rc_end

// Small-signal AC probe for effective transconductance & gate capacitance
VAC_G (g_int gate_bias) vsource dc=0 mag=1
MDUT (d_int g_int s_int) {model_name} w=wf l=lch m=1

// DC sweep of |V_GS| at fixed |V_DS|
dc_sw dc param=vgs_mag start={vgs_start} stop={vgs_stop} step={vgs_step}
ac_pt ac freq={ac_freq} param=vgs_mag start={vgs_start} stop={vgs_stop} step={vgs_step}
save VDS_S:currents VAC_G:currents d_int s_int g_int
"""

CSV_COLUMNS = [
    "corner",
    "temp_C",
    "polarity",
    "L_um",
    "W_ref_um",
    "Rc_W_kohm_cm",
    "Vds_mag_V",
    "Vgs_mag_V",
    "Id_per_W_nA_um",
    "gm_eff_per_Id_invV",
    "gm_eff_per_W_nS_um",
    "Ron_eff_W_kohm_cm",
    "Cgg_per_W_fF_um",
    "fT_eff_kHz",
    "Ioff_per_W_pA_um",
]


def calc_rc_end_ohm(rc_w_kohm_cm: float, wf_um: float, end_factor: float = 0.5) -> float:
    """Convert width-normalized R_c*W (kOhm*cm) into per-terminal Ohm for width wf_um.

    Unit conversion: 1 kOhm*cm = 1e3 Ohm * 1e4 um = 1e7 Ohm*um.
    For symmetric source/drain halves (end_factor = 0.5): R_end = 5e6 * (R_c*W) / W_um.
    """
    return end_factor * 1e7 * rc_w_kohm_cm / wf_um


def compute_normalized_metrics(
    vgs_list: List[float],
    id_a_list: List[float],
    cgg_f_list: List[float],
    vds_mag: float,
    wf_um: float,
) -> List[dict]:
    """Compute effective finite-difference gm/ID, Ron*W, and fT_eff from terminal currents."""
    rows = []
    n = len(vgs_list)
    if n < 2:
        return rows
    ioff_per_w_pa = abs(id_a_list[0]) * 1e12 / wf_um

    for i in range(n):
        vgs = vgs_list[i]
        id_a = abs(id_a_list[i])
        if i == 0:
            gm = (abs(id_a_list[1]) - abs(id_a_list[0])) / max(vgs_list[1] - vgs_list[0], 1e-12)
        elif i == n - 1:
            gm = (abs(id_a_list[-1]) - abs(id_a_list[-2])) / max(vgs_list[-1] - vgs_list[-2], 1e-12)
        else:
            gm = (abs(id_a_list[i + 1]) - abs(id_a_list[i - 1])) / max(vgs_list[i + 1] - vgs_list[i - 1], 1e-12)
        gm = max(gm, 0.0)
        id_per_w_na = id_a * 1e9 / wf_um
        gm_per_id = gm / id_a if id_a > 1e-18 else 0.0
        gm_per_w_ns = gm * 1e9 / wf_um
        ron_w_kohm_cm = ((vds_mag / id_a) * wf_um / 1e7) if id_a > 1e-15 else float("inf")
        cgg_f = abs(cgg_f_list[i]) if i < len(cgg_f_list) else 0.0
        cgg_per_w_ff = cgg_f * 1e15 / wf_um
        ft_khz = (gm / (2.0 * math.pi * cgg_f) / 1e3) if cgg_f > 1e-21 else 0.0
        rows.append({
            "Vgs_mag_V": round(vgs, 6),
            "Id_per_W_nA_um": round(id_per_w_na, 6),
            "gm_eff_per_Id_invV": round(gm_per_id, 6),
            "gm_eff_per_W_nS_um": round(gm_per_w_ns, 6),
            "Ron_eff_W_kohm_cm": round(ron_w_kohm_cm, 6) if math.isfinite(ron_w_kohm_cm) else "",
            "Cgg_per_W_fF_um": round(cgg_per_w_ff, 6),
            "fT_eff_kHz": round(ft_khz, 6),
            "Ioff_per_W_pA_um": round(ioff_per_w_pa, 6),
        })
    return rows


def generate_decks(args: argparse.Namespace) -> List[Path]:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    lengths = [float(x) for x in args.lengths.split(",") if x.strip()]
    rcs = [float(x) for x in args.rc_values.split(",") if x.strip()]
    sgn = -1 if args.polarity == "p" else 1
    vsup = args.vsup if args.polarity == "p" else 0.0

    created: List[Path] = []
    for l_u in lengths:
        for rc_w in rcs:
            rc_end = calc_rc_end_ohm(rc_w, args.wf_um, args.end_factor)
            deck = DECK_TEMPLATE.format(
                model_include=args.model_include,
                model_name=args.model_name,
                wf_u=args.wf_um,
                l_u=l_u,
                rc_end_ohm=f"{rc_end:.6g}",
                vgs_start=args.vgs_start,
                vgs_stop=args.vgs_stop,
                vgs_step=args.vgs_step,
                vds_mag=args.vds_mag,
                sgn=sgn,
                vsup=vsup,
                ac_freq=args.ac_freq,
            )
            deck_path = out_dir / f"lut_L{l_u:g}u_Rc{rc_w:g}.scs"
            with deck_path.open("x", encoding="ascii") as out:
                out.write(deck)
            created.append(deck_path)
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate guest-only Rc-aware gm/ID Spectre decks.")
    parser.add_argument("--model-include", required=True, help="Guest-local model wrapper path (never commit)")
    parser.add_argument("--model-name", required=True, help="Device model/subckt name inside guest")
    parser.add_argument("--polarity", choices=("p", "n"), required=True)
    parser.add_argument("--wf-um", type=float, required=True, help="Unit finger width in um")
    parser.add_argument("--lengths", required=True, help="Comma-separated L values in um")
    parser.add_argument("--rc-values", required=True, help="Comma-separated Rc*W values in kOhm*cm")
    parser.add_argument("--end-factor", type=float, default=0.5, help="Per-terminal share of total Rc (default 0.5)")
    parser.add_argument("--vsup", type=float, required=True, help="Source rail voltage for p-type sweep")
    parser.add_argument("--vds-mag", type=float, required=True, help="Fixed |V_DS| magnitude in V")
    parser.add_argument("--vgs-start", type=float, required=True)
    parser.add_argument("--vgs-stop", type=float, required=True)
    parser.add_argument("--vgs-step", type=float, required=True)
    parser.add_argument("--ac-freq", type=float, required=True, help="AC probe frequency in Hz")
    parser.add_argument("--out-dir", required=True, help="Guest-local scratch dir for decks")
    parser.add_argument("--spectre-bin", default="spectre", help="Spectre executable on EDA guest")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Generate decks only (default; no Spectre)")
    mode.add_argument("--run", action="store_true", help="Explicitly invoke Spectre only when authorized and simulation is enabled")
    args = parser.parse_args()

    try:
        lengths = [float(x) for x in args.lengths.split(",") if x.strip()]
        rcs = [float(x) for x in args.rc_values.split(",") if x.strip()]
        if not lengths or not rcs or any(not math.isfinite(v) or v <= 0 for v in lengths+[args.wf_um,args.vds_mag,args.vgs_step,args.ac_freq]) or any(not math.isfinite(v) or v < 0 for v in rcs) or any(not math.isfinite(v) for v in [args.vsup,args.vgs_start,args.vgs_stop]):
            raise ValueError("invalid explicit geometry, Rc or bias/sweep values")
        if args.vgs_stop < args.vgs_start: raise ValueError("VGS sweep range reversed")
        if not math.isclose(args.end_factor, 0.5): raise ValueError("symmetric total Rc requires per-terminal end_factor=0.5; convert input RcW to total first")
        out=Path(args.out_dir)
        if out.exists() and (not out.is_dir() or any(out.iterdir())): raise ValueError("output directory must be new or empty; preserve old runs")
        names=[f"lut_L{l:g}u_Rc{rc:g}.scs" for l in lengths for rc in rcs]
        if len(names)!=len(set(names)): raise ValueError("duplicate deck names")
    except (ValueError,OSError) as exc: parser.error(str(exc))
    decks = generate_decks(args)
    print(f"Generated {len(decks)} guest-only deck(s) in {args.out_dir}.")
    if not args.run:
        print("Generation only; Spectre was not invoked.")
        return 0

    for deck in decks:
        raw_dir = deck.with_suffix(".raw")
        cmd = [args.spectre_bin, "+aps", "-format", "psfascii", "-raw", str(raw_dir), str(deck)]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            print(f"Spectre failed on {deck.name}: {proc.stderr[-400:]}", file=sys.stderr)
            return proc.returncode

    print("Guest Spectre runs finished. Parse psfascii terminal currents into CSV_COLUMNS using compute_normalized_metrics().")
    return 0


if __name__ == "__main__":
    sys.exit(main())
