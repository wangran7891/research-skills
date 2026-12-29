"""Size a p-channel, diode-loaded differential pair with a reference mirror. No simulator invoked."""
import argparse
import csv
import json
import math
import shutil
from pathlib import Path

import demo_iv
from lookup import Plane, load, num, require
from schematic import draw

HERE = Path(__file__).resolve().parent.parent
PORTS = "INP INM OUTP OUTM VDD VSS BIAS"
# Device labels, role and D/G/S. BIAS is an external current-sink port.
TABLE = [
    ("M1", "input", "OUTM", "INP", "TAIL"), ("M2", "input", "OUTP", "INM", "TAIL"),
    ("M3", "load", "VSS", "VSS", "OUTM"), ("M4", "load", "VSS", "VSS", "OUTP"),
    ("M5", "tail", "TAIL", "BIAS", "VDD"), ("M6", "reference", "BIAS", "BIAS", "VDD")
]


def save(path, rows):
    with path.open("x", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def dump(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def voltage_map(c):
    v = {n: num(x, n) for n, x in c["node_V"].items()}
    require(v["VSS"] < v["OUT_CM"] < v["TAIL"] < v["VDD"], "invalid p-channel voltage order")
    require(v["VSS"] < v["IN_CM"] < v["TAIL"] and v["VSS"] < v["BIAS"] < v["VDD"],
            "invalid common-mode or mirror voltage")
    v.update(INP=v["IN_CM"], INM=v["IN_CM"], OUTP=v["OUT_CM"], OUTM=v["OUT_CM"])
    return v


def proposal(c, plane):
    require(c["schema"] == 1 and c["topology"] == "DIODE_DIFF6", "unsupported topology")
    require(c["adapter"] == {"model_name":"PUNIT","geometry_basis":"effective",
            "card_supplied":False,"simulator":"none"}, "no simulation or card binding in this tool")
    v = voltage_map(c)
    cfg = c["geometry"]
    require(cfg["intended_layout"]=="interdigitated_shared_teeth" and
            plane.width<=num(cfg["max_finger_um"],"single-finger limit",True),
            "choose a characterized unit width and interdigitate large devices")
    current = num(cfg["branch_current_nA"], "branch current", True)
    cap = cfg["max_nf"]
    require(type(cap) is int and 1 <= cap <= 512, "invalid finger count limit")
    limits = {key: num(val, key, True) for key, val in c["checks"].items()}
    require(limits["max_kcl_fraction"] < 1, "KCL tolerance must be below 1")
    devices, op, issues = [], [], []
    for name, role, d, g, s in TABLE:
        args = (v[s]-v[g], v[s]-v[d])
        point = plane.sample(*args)
        want = current * (2 if role == "tail" else 1)
        nf = 1 if role == "reference" else max(1, math.floor(want/point["I_nA"]+0.5))
        require(nf <= cap, f"{name}: finger budget exceeded")
        w = plane.width * nf
        devices.append(dict(device=name, role=role, D=d, G=g, S=s, Wf_um=plane.width,
                            L_um=plane.length, NF=nf, m=1, Wtotal_um=w, evidence=c["mode"]))
        p = plane.sample(*args, nf)
        true_diode = d == g
        op.append(dict(device=name, **p, needs_plateau=not true_diode, diode_DG=true_diode,
                       signed_size_error=None if role == "reference" else p["I_nA"]/want-1))
        if not true_diode and (p["plateau_margin_V"] < limits["min_plateau_margin_V"]
                or p["gds_id_per_V"] > limits["max_gds_over_id_per_V"]):
            issues.append(name + " lacks plateau evidence")
        if role != "reference" and abs(p["I_nA"]/want-1) > limits["max_kcl_fraction"]:
            issues.append(name + " current rounding")
    i, _, ell, _, tail, ref = op
    residuals = {"TAIL":tail["I_nA"]-2*i["I_nA"],
                 "OUTM":i["I_nA"]-ell["I_nA"], "OUTP":i["I_nA"]-ell["I_nA"]}
    if any(abs(x) > current*(2 if n=="TAIL" else 1)*limits["max_kcl_fraction"]
           for n, x in residuals.items()):
        issues.append("unbalanced KCL at proposed node voltages")
    supply = v["VDD"]-v["VSS"]
    pwr = (tail["I_nA"]+ref["I_nA"])*supply/1000
    target = c["target"]
    load = target["load"]
    require(load["kind"] in {"bridge","per_side"}, "choose bridge or per_side pure load")
    cl = num(load["pF"], "load", True)
    extra = num(target["extra_each_pF"], "internal C")
    require(extra>=0,"negative internal capacitance")
    ct = cl*(2 if load["kind"]=="bridge" else 1)+extra
    plateau = num(target["mid_gain_dB"], "dB")
    require(-100 < plateau < 100, "gain request out of scope")
    freq = num(target["upper_Hz"], "frequency", True)
    swing = num(target["vout_diff_Vpp"], "swing", True)
    low = v["OUT_CM"]-swing/4
    high = v["OUT_CM"]+swing/4
    if low <= v["VSS"] or high >= v["TAIL"] or i["plateau_margin_V"]-swing/4 < limits["min_plateau_margin_V"]:
        issues.append("swing headroom insufficient")
    # The differential bridge is seen twice by a single differential half-circuit.
    G = i["gds_nS"] + ell["gm_nS"] + ell["gds_nS"]
    Gf = 2*math.pi*freq*ct*1e-3
    A = 10**(plateau/20)
    gm_need = A*Gf
    gain = i["gm_nS"]/G
    upper = 1000*G/(2*math.pi*ct)
    if Gf*swing/4 >= min(i["I_nA"],ell["I_nA"]):
        issues.append("target capacitive current exceeds a quiescent branch")
    if G < Gf or G > i["gm_nS"]/A:
        issues.append("gain and bandwidth window")
    if pwr > num(target["power_limit_uW"], "power", True):
        issues.append("power budget")
    report = dict(mode=c["mode"], decision="HOLD" if issues else "BUDGET_ONLY",
                  release="NOFAB", device_simulated=False, observed_result=False, issues=issues,
                  load=load, target=target, half_total_pF=ct,
                  current_input_each_nA=i["I_nA"], reference_nA=ref["I_nA"],
                  mirror_ratio_geometry=devices[4]["NF"], mirror_ratio_at_plane=tail["I_nA"]/ref["I_nA"],
                  power_total_uW=pwr, power_tail_uW=tail["I_nA"]*supply/1000,
                  power_ref_uW=ref["I_nA"]*supply/1000, kcl_injected_minus_drawn_nA=residuals,
                  input_gm_required_nS=gm_need, input_current_floor_nA=gm_need/i["gm_id_per_V"],
                  G_nS=G, G_limits_nS=[Gf,i["gm_nS"]/A],
                  gain_dB_proxy=20*math.log10(gain), upper_Hz_proxy=upper,
                  Av_times_fH_per_W_proxy_Hz_W=gain*upper/(pwr*1e-6),
                  UGF_Hz=None, noise=None, cmrr_dB=None, output_each_peak_V=swing/4,
                  drain_current_scaling="parallel unit approximation; shared contact crowding unverified",
                  estimate="symmetric one-pole hand calculation, not a solution of the nonlinear circuit",
                  load_only_peak_each_nA=2*math.pi*freq*cl*1e-3*swing/(2 if load["kind"]=="bridge" else 4),
                  cap_peak_each_nA=Gf*swing/4,
                  channel_area_um2=sum(x["Wtotal_um"]*x["L_um"] for x in devices))
    return devices, op, report


def decks(config, devices, results, out):
    v = voltage_map(config)
    header = "* " + config["mode"] + " | NOFAB | UNBOUND TEMPLATE | NO SIMULATION\n"
    base = header + ".subckt DIFF6 " + PORTS + "\n"
    for r in devices:
        base += ("X{device} {D} {G} {S} PUNIT WF={Wf_um:g}u L={L_um:g}u NF={NF}\n").format(**r)
    base += ".ends DIFF6\n"
    (out/"dut.inc").write_text(base, encoding="ascii")
    for kind, plus, minus in [("diff","0.5 0","0.5 180"),("cm","1 0","1 0")]:
        t = header + '* Provide your own D G S subcircuit PUNIT with WF L NF\n'
        t += '.include "local_wrapper.inc"\n.include "dut.inc"\n'
        t += f'VH VDD 0 DC {v["VDD"]:g}\nVL VSS 0 DC {v["VSS"]:g}\n'
        t += f'VIP INP 0 DC {v["IN_CM"]:g} AC {plus}\nVIM INM 0 DC {v["IN_CM"]:g} AC {minus}\n'
        t += f'IB BIAS VSS DC {results["reference_nA"]:.10g}n\nXU {PORTS} DIFF6\n'
        a = config["target"]["load"]
        if a["kind"]=="bridge":
            t += f'CB OUTP OUTM {a["pF"]:g}p\n'
        else:
            t += f'CP OUTP VSS {a["pF"]:g}p\nCM OUTM VSS {a["pF"]:g}p\n'
        t += '* Internal capacitance is a budget only. Check wrapper parasitics before adding any.\n'
        t += '.op\n.ac dec 30 0.1 1meg\n.print ac v(OUTP) v(OUTM)\n.end\n'
        (out/(kind+".cir.in")).write_text(t, encoding="ascii")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    init = sub.add_parser("demo", help="make a new synthetic project")
    init.add_argument("folder", type=Path)
    for action in ["size","point"]:
        cmd = sub.add_parser(action)
        cmd.add_argument("folder", type=Path)
        if action=="size":
            cmd.add_argument("out", type=Path)
        else:
            cmd.add_argument("vsg", type=float)
            cmd.add_argument("vsd", type=float)
            cmd.add_argument("--nf", type=int, default=1)
    a = parser.parse_args()
    try:
        if a.action=="demo":
            a.folder.mkdir(parents=True, exist_ok=False)
            for key in ["design","variation"]:
                shutil.copyfile(HERE/"assets"/(key+".demo.json"), a.folder/(key+".json"))
            demo_iv.write(a.folder/"iv.csv")
            return 0
        cfg = load(a.folder/"design.json")
        plane = Plane(cfg, a.folder/"iv.csv")
        if a.action=="point":
            print(json.dumps(dict(mode=cfg["mode"], status="NOFAB", **plane.sample(a.vsg, a.vsd, a.nf)),
                             indent=2, allow_nan=False))
            return 0
        devices, points, report = proposal(cfg, plane)
        a.out.mkdir(parents=True, exist_ok=False)
        save(a.out/"devices.csv", devices)
        save(a.out/"operating_points.csv", points)
        dump(a.out/"budget.json", report)
        decks(cfg, devices, report, a.out)
        draw(a.out/"schematic.svg", cfg["mode"])
        print(cfg["mode"], report["decision"], "NOFAB", *report["issues"])
        return int(bool(report["issues"]))
    except (ValueError, OSError, KeyError, TypeError, OverflowError) as e:
        print("BLOCKED:", e)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
