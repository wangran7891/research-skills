#!/usr/bin/env python3
"""Topology-intent and readback evidence audit; no layout generation, PEX or device simulation."""
import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

MOTIFS = {
    "diff_pair": "Place matched input devices close; verify source access and two drain routes.",
    "mirror": "Use equivalent unit devices and source access; keep reference/bias local.",
    "cross_coupled": "Place reciprocal loads by actual output/feedback nodes; match both paths.",
    "bootstrap": "Put capacitor at the actual floating gate; preserve DC isolation.",
    "cmfb": "Place paired sensors by outputs, reference near pair, control near actuator.",
    "cascade": "Group stages by signal flow and keep high-Z interstage route short.",
    "buffer": "Put buffer near driven load; preserve raw and buffered nets separately.",
    "neutralization": "Place paired capacitors near designated real input/feedback nodes.",
    "capacitors": "Use equal unit plates, balanced edges and explicit upper/lower contacts.",
    "bias": "Keep bias and reference distribution local; check return voltage drop.",
    "custom": "Use an explicit project-specific terminal/placement contract.",
}

class Invalid(ValueError):
    pass

def number(x, label, positive=False):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
        raise Invalid(f"{label}: expected a finite number")
    if x < 0 or (positive and x <= 0):
        raise Invalid(f"{label}: invalid nonpositive value")
    return float(x)

def integer(x, label):
    n = number(x, label, True)
    if int(n) != n:
        raise Invalid(f"{label}: expected a positive integer")
    return int(n)

def string(x, label):
    if not isinstance(x, str) or not x.strip():
        raise Invalid(f"{label}: missing string")
    return x

def unique(rows, key="id"):
    result = {}
    for row in rows:
        name = string(row[key], key)
        if name in result:
            raise Invalid(f"duplicate {key}: {name}")
        result[name] = row
    return result

def equal(actual, desired, label):
    if actual != desired:
        raise Invalid(f"{label}: {actual!r} != {desired!r}")

def interval(v, label):
    if not isinstance(v, list) or len(v) != 2:
        raise Invalid(f"{label}: provide [low, high]")
    lo, hi = (number(x, label) for x in v)
    if lo > hi:
        raise Invalid(f"{label}: reversed interval")
    return lo, hi

def add(a, b):
    return a[0]+b[0], a[1]+b[1]

def scale(a, k):
    return a[0]*k, a[1]*k

def delta(a, b):
    return max(abs(a[0]-b[1]), abs(a[1]-b[0]))

def plan(c):
    if c["schema"] != 1:
        raise Invalid("unsupported contract schema")
    string(c["source"], "frozen source reference")
    dev = unique(c["devices"])
    if not dev:
        raise Invalid("no devices")
    nets = set()
    for d in dev.values():
        required = {"D","G","S"} if d["kind"] == "TFT" else {"P","N"} if d["kind"] == "CAP" else None
        if required is None or set(d["terminals"]) != required:
            raise Invalid(f"{d['id']}: unsupported or incomplete terminal table")
        nets.update(string(n, "terminal net") for n in d["terminals"].values())
        string(d["role"], "role")
    ports = c["ports"]
    if len(set(ports)) != len(ports) or not set(ports) <= nets:
        raise Invalid("invalid external ports")
    covered, brief = set(), []
    for m in unique(c["motifs"]).values():
        kind = m["kind"]
        if kind not in MOTIFS:
            raise Invalid(f"unknown motif {kind}")
        members = set(m["devices"])
        if not members or not members <= dev.keys():
            raise Invalid(f"{m['id']}: missing/unknown devices")
        if not m["relations"]:
            raise Invalid(f"{m['id']}: declare actual terminal relations")
        def resolve(term):
            name, pin = term.rsplit(".", 1)
            if name not in members:
                raise Invalid(f"{m['id']}: relation outside motif")
            return dev[name]["terminals"][pin]
        for rel in m["relations"]:
            a, b = resolve(rel["a"]), resolve(rel["b"])
            op = rel["op"]
            if op not in ("same", "different") or (a == b) != (op == "same"):
                raise Invalid(f"{m['id']}: terminal relation violated: {rel}")
        covered.update(members)
        brief.append({"id":m["id"], "pattern":MOTIFS[kind],
                      "members":sorted(members), "constraints":m.get("placement_intent","")})
    equal(covered, set(dev), "functional motif coverage")
    groups = unique(c["groups"])
    for g in groups.values():
        if g["strategy"] not in ("common_centroid", "adjacent_mirror"):
            raise Invalid("unsupported matching strategy")
        a,b = g["A"],g["B"]
        if not a or not b or set(a)&set(b) or not set(a+b)<=dev.keys():
            raise Invalid(f"{g['id']}: invalid device membership")
        if len(set(a+b)) != len(a+b):
            raise Invalid(f"{g['id']}: duplicate device")
        if any(dev[u]["kind"] != "TFT" for u in a+b):
            raise Invalid("equal-unit TFT ratio checker does not audit capacitor devices")
        if len(g["ratio"]) != 2:
            raise Invalid("ratio must contain two positive integers")
        for n in g["ratio"]: integer(n, "ratio")
        if set(g["expected_units"]) != set(a+b):
            raise Invalid(f"{g['id']}: expected units missing")
        for n in g["expected_units"].values(): integer(n, "expected_units")
        string(g["unit_geometry_source"], "unit geometry source")
        for k in ("unit_w_um","unit_l_um"): number(g[k],k,True)
        number(g["geometry_tolerance_um"],"geometry_tolerance_um")
        if g["strategy"] == "common_centroid":
            number(g["centroid_tolerance_um"],"centroid_tolerance_um")
        else:
            number(g["max_center_separation_um"],"max_center_separation_um",True)
        if not set(g["match_histograms"]) <= {"orientation","edge_class","contact_count"} or "orientation" not in g["match_histograms"]:
            raise Invalid("match_histograms must include orientation; optional edge_class/contact_count")
        if "max_moment_delta_um2" in g: number(g["max_moment_delta_um2"], "moment tolerance")
    path = unique(c["paths"])
    def endpoint_net(ep):
        if ep in ports:
            return ep
        name,pin=ep.rsplit(".",1)
        return dev[name]["terminals"][pin]
    for p in path.values():
        if p["net"] not in nets: raise Invalid("unknown path net")
        for k in ("start","end","budget_source"): string(p[k],k)
        if p["start"]==p["end"] or endpoint_net(p["start"])!=p["net"] or endpoint_net(p["end"])!=p["net"]:
            raise Invalid(f"{p['id']}: endpoints not distinct terminals of declared net")
        for k in ("max_R_ohm","max_drop_V"): number(p[k],k,True)
        number(p["Imax_A"],"Imax_A")
    coupling = unique(c["couplings"])
    keys = set()
    for p in coupling.values():
        a,b=p["nets"]
        if a==b or not {a,b}<=nets: raise Invalid("unknown or identical coupling nets")
        key=(tuple(sorted((a,b))),p["layer_pair"])
        if key in keys: raise Invalid("duplicate mutual coupling")
        keys.add(key)
        number(p["max_extra_fF"],"max_extra_fF",True)
        string(p["budget_source"],"budget source")
    for p in unique(c["comparisons"]).values():
        a,b=p["items"]
        kind=p["kind"]
        ref=path if kind=="R" else coupling if kind=="extra_C" else None
        if ref is None or a==b or not {a,b}<=ref.keys(): raise Invalid("invalid comparison")
        number(p["max_delta"],"max_delta")
    if not groups or not path or not coupling:
        raise Invalid("declare required matching groups, path budgets and coupling pairs")
    return {"scope":"declared topology intent only; not a netlist extractor or layout",
            "status":"PLAN_ONLY","motifs":brief,"matching_groups":list(groups),
            "required_paths":list(path),"required_couplings":list(coupling)}

def groups_check(g, row):
    string(row["readback_ref"], "readback evidence")
    fs = unique(row["units"])
    positions = set()
    tol = g["geometry_tolerance_um"]
    for u in fs.values():
        if u["device"] not in g["expected_units"]: raise Invalid("unexpected active unit")
        for k,v in [("w_um",g["unit_w_um"]),("l_um",g["unit_l_um"])]:
            if abs(number(u[k],k,True)-v)>tol:
                raise Invalid(f"{u['id']}: changed unit {k}")
        # Coordinates may be signed; validate finite.
        xy = tuple(u["xy_um"])
        if len(xy)!=2 or any(isinstance(x,bool) or not isinstance(x,(float,int)) or not math.isfinite(x) for x in xy): raise Invalid("invalid center")
        if xy in positions: raise Invalid("coincident active units")
        positions.add(xy)
        string(u["orientation"],"orientation")
        if "contact_count" in g["match_histograms"]: integer(u["contact_count"],"contact_count")
        if "edge_class" in g["match_histograms"]: string(u["edge_class"],"edge_class")
    equal(dict(Counter(u["device"] for u in fs.values())),g["expected_units"],"unit inventory")
    sides, moments, hist = {},{},{}
    for side in ("A","B"):
        rows=[u for u in fs.values() if u["device"] in g[side]]
        area=[u["w_um"]*u["l_um"] for u in rows]
        total=sum(area)
        center=tuple(sum(w*u["xy_um"][axis] for w,u in zip(area,rows))/total for axis in (0,1))
        sides[side]=(len(rows),center,total)
        vals=[(u["xy_um"][0]-center[0],u["xy_um"][1]-center[1]) for u in rows]
        moments[side]=[sum(w*k for w,k in zip(area,seq))/total for seq in ([x*x for x,y in vals],[y*y for x,y in vals],[x*y for x,y in vals])]
        hist[side]={k:Counter(u[k] for u in rows) for k in g["match_histograms"]}
    na,ca,aa=sides["A"]; nb,cb,ab=sides["B"]
    ma,mb=g["ratio"]
    errors=[]
    if na*mb!=nb*ma: errors.append("unit ratio differs")
    for k in g["match_histograms"]:
        a,b=hist["A"][k],hist["B"][k]
        if any(a[v]*nb != b[v]*na for v in a.keys()|b.keys()):
            errors.append(f"normalized {k} histogram differs")
    cd=[ca[i]-cb[i] for i in (0,1)]
    if g["strategy"]=="common_centroid":
        if any(abs(x)>g["centroid_tolerance_um"] for x in cd): errors.append("centroid delta exceeds limit")
    elif math.hypot(*cd)>g["max_center_separation_um"]: errors.append("pair too far apart")
    md=[moments["A"][i]-moments["B"][i] for i in range(3)]
    if "max_moment_delta_um2" in g and max(map(abs,md))>g["max_moment_delta_um2"]: errors.append("second moment delta exceeds limit")
    return {"counts":[na,nb],"area_ratio":aa/ab,"centers_um":[ca,cb],"centroid_delta_um":cd,
            "moment_delta_um2_xx_yy_xy":md,"errors":errors}

def path_check(p,r,pr):
    string(r["readback_ref"],"readback evidence")
    for k in ("net","start","end"): equal(r[k],p[k],k)
    equal(r["type"],"series_path","path topology (parallel or branched needs network extraction)")
    if not r["segments"]: raise Invalid("no conducting segment")
    total=(0.,0.)
    for s in r["segments"]:
        l=number(s["length_um"],"length",True); w=number(s["width_um"],"width",True)
        equal(s["width_method"],"constant_or_conservative_min","width method")
        coef=pr["sheet_R_ohm_sq"][s["layer"]]
        total=add(total,scale(interval(coef,"sheet_R"),l/w))
    for v in r["via_arrays"]:
        if v["equal_sharing"] is not True: raise Invalid("via current sharing absent; require network/upper bound")
        n=integer(v["count"],"via parallel count")
        total=add(total,scale(interval(pr["via_R_ohm"][v["type"]],"via R"),1/n))
    # Explicit access/spreading/contact lumped series budget or evidence of actual zero.
    total=add(total,interval(r["other_series_R_ohm"],"other series R"))
    string(r["contact_source"],"contact assumption reference")
    drop=scale(total,p["Imax_A"])
    errors=[]
    if total[1]>p["max_R_ohm"]: errors.append("R upper exceeds limit")
    if drop[1]>p["max_drop_V"]: errors.append("drop upper exceeds limit")
    return {"R_ohm":total,"drop_V":drop,"max_utilization":max(total[1]/p["max_R_ohm"],drop[1]/p["max_drop_V"]),"errors":errors}

def cap_check(c,r,pr):
    string(r["readback_ref"],"readback evidence")
    if len(r["nets"])!=2: raise Invalid("coupling must have exactly two nets")
    equal(set(r["nets"]),set(c["nets"]),"coupling net pair")
    equal(r["layer_pair"],c["layer_pair"],"layer_pair")
    equal(set(r["area_um2"]),{"intrinsic","intentional","extra"},"classification")
    for v in r["area_um2"].values(): number(v,"area")
    p=pr["coupling_coefficients"][r["layer_pair"]]
    string(p["source"],"cap coefficient source")
    a=number(r["area_um2"]["extra"],"extra area")
    e=number(r["extra_edge_um"],"extra edge")
    z=add(scale(interval(p["area_fF_um2"],"area coefficient"),a),scale(interval(p["edge_fF_um"],"edge coefficient"),e))
    return {"extra_C_fF":z,"area_um2":r["area_um2"],"max_utilization":z[1]/c["max_extra_fF"],
            "errors":["extra C proxy upper exceeds limit"] if z[1]>c["max_extra_fF"] else []}

def audit(c,e,pr):
    plan(c)
    string(e["geometry_source"],"geometry evidence source")
    string(pr["source"],"process source")
    if pr["mode"] not in ("SYNTHETIC","PROJECT_ESTIMATE"): raise Invalid("unknown process mode")
    # Synthetic data cannot be presented as project evidence.
    equal(c["mode"],e["mode"],"contract/evidence mode")
    equal(c["mode"],pr["mode"],"contract/process mode")
    out={"scope":"readback evidence and interval budgets only; NOT GDS extraction, DRC, LVS, PEX or circuit signoff",
         "mode":pr["mode"],"status":"ESTIMATE_ONLY","groups":{},"paths":{},"couplings":{},"comparisons":{},"errors":[]}
    for kind,fn in (("groups",groups_check),("paths",path_check),("couplings",cap_check)):
        wanted,seen=unique(c[kind]),unique(e[kind])
        if set(wanted)!=set(seen): out["errors"].append(f"{kind}: missing={sorted(set(wanted)-set(seen))}, unexpected={sorted(set(seen)-set(wanted))}")
        for k in wanted.keys()&seen.keys():
            try:
                out[kind][k]=fn(wanted[k],seen[k]) if kind=="groups" else fn(wanted[k],seen[k],pr)
                out["errors"] += [f"{kind}/{k}: {v}" for v in out[kind][k]["errors"]]
            except (Invalid,KeyError,TypeError,ValueError,ZeroDivisionError) as ex:
                out["errors"].append(f"{kind}/{k}: missing/invalid evidence: {ex}")
    for k,p in unique(c["comparisons"]).items():
        a,b=p["items"]; group,field=("paths","R_ohm") if p["kind"]=="R" else ("couplings","extra_C_fF")
        if a not in out[group] or b not in out[group]:
            out["errors"].append(f"{k}: missing comparison evidence"); continue
        d=delta(out[group][a][field],out[group][b][field]); ok=d<=p["max_delta"]
        out["comparisons"][k]={"worst_delta":d,"limit":p["max_delta"],"pass":ok}
        if not ok: out["errors"].append(f"{k}: worst interval difference exceeds limit")
    if out["errors"]: out["status"]="HOLD"
    return out

def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="mode",required=True)
    a=sub.add_parser("plan"); a.add_argument("contract")
    a=sub.add_parser("audit"); a.add_argument("contract"); a.add_argument("evidence"); a.add_argument("process")
    args=ap.parse_args()
    try:
        c=load(args.contract)
        res=plan(c) if args.mode=="plan" else audit(c,load(args.evidence),load(args.process))
    except (Invalid,KeyError,TypeError,ValueError,IndexError,AttributeError,ZeroDivisionError) as ex:
        res={"status":"HOLD","errors":[str(ex)],"scope":"input invalid; no verification"}
    print(json.dumps(res,indent=2,ensure_ascii=True,sort_keys=True,allow_nan=False))
    return 1 if res["status"]=="HOLD" else 0

if __name__=="__main__":
    sys.exit(main())

