"""Check actual SD electrode reuse using independent saved-GDS geometry.

Optional KLayout Python dependency. Inputs are a private project JSON contract
with gds path, cell, SD layer/datatype, terminal records and predeclared
same-net sharing targets. It is not a transistor extractor or LVS/DRC.
"""
import argparse
import hashlib
import json
from pathlib import Path

def audit(spec, base):
    import klayout.db as k
    path = (base / spec["gds"]).resolve()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if spec.get("sha256") and spec["sha256"] != digest:
        raise ValueError("GDS hash exceeds or differs from the frozen contract")
    g = k.Layout(); g.read(str(path))
    cell = g.cell(spec["cell"])
    if cell is None:
        raise ValueError("cell not found")
    li = g.find_layer(*spec["sd_layer"])
    if li is None:
        raise ValueError("declared SD layer absent")
    poly = list(k.Region(cell.begin_shapes_rec(li)).merged().each())
    terminal = {}; invalid = []
    for item in spec["terminals"]:
        tid = item["id"]
        if tid in terminal:
            raise ValueError("duplicate terminal " + tid)
        if item["role"] not in ("D", "S"):
            raise ValueError("only actual D/S terminals are accepted")
        x, y = item["point_um"]
        xy = k.Point(round(x / g.dbu), round(y / g.dbu))
        hit = [n for n, p in enumerate(poly) if p.inside(xy)]
        terminal[tid] = {"net": item["net"], "component": hit[0] if len(hit)==1 else None}
        if len(hit)!=1:
            invalid.append({"terminal": tid, "hits": hit})
    if not terminal:
        raise ValueError("missing endpoint ledger")
    by_comp = {}
    for tid, v in terminal.items():
        if v["component"] is not None:
            by_comp.setdefault(v["component"], []).append(tid)
    conflicts = [v for v in by_comp.values() if len({terminal[t]["net"] for t in v})>1]
    if not spec["sharing_targets"] and not spec.get("no_sharing_targets_reason"):
        raise ValueError("predeclare sharing targets or explicit no-target rationale")
    targets = []
    for t in spec["sharing_targets"]:
        ids = t["terminals"]
        if len(ids)<2 or len(ids)!=len(set(ids)) or any(x not in terminal for x in ids):
            raise ValueError("invalid target endpoints")
        if len({terminal[x]["net"] for x in ids})!=1:
            raise ValueError("target must share one source-net identity")
        comps = [terminal[x]["component"] for x in ids]
        shared = None not in comps and len(set(comps))==1
        targets.append({"id":t["id"], "terminals":ids, "components":comps, "shared":shared})
    status = "FAIL" if invalid or conflicts else ("HOLD" if any(not t["shared"] for t in targets) else "PASS")
    return {"scope":"SD locality from frozen terminal points, not full LVS/DRC",
            "gds_sha256":digest,"cell":spec["cell"],"dbu_um":g.dbu,"status":status,
            "total_sd_components":len(poly),"terminal_count":len(terminal),
            "terminal_components":len(by_comp),
            "shared_terminal_components":sum(len(v)>1 for v in by_comp.values()),
            "shared_terminal_count":sum(len(v) for v in by_comp.values() if len(v)>1),
            "unresolved_points":invalid,"cross_net_sd_components":conflicts,
            "sharing_targets":targets,"terminal_evidence":terminal}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("contract",type=Path)
    ap.add_argument("--out",type=Path)
    args=ap.parse_args()
    spec=json.loads(args.contract.read_text(encoding="utf-8-sig"))
    out=audit(spec,args.contract.parent)
    data=json.dumps(out,indent=2)
    if args.out:
        args.out.write_text(data+"\n",encoding="utf-8")
    print(data)
    return 0 if out["status"]=="PASS" else 1

if __name__=="__main__":
    raise SystemExit(main())
