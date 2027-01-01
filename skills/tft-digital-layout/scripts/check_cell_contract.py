#!/usr/bin/env python3
"""Validate independent GDS *evidence* for a row-library contract; no geometry extractor."""
import argparse
import hashlib
import itertools
import json
import math
import re
from pathlib import Path


def check(data, gds=None):
    errors = []

    def require(ok, msg):
        if not ok:
            errors.append(msg)

    def number(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)

    def positive(x):
        return number(x) and x > 0

    def named(rows, label):
        require(isinstance(rows, list) and bool(rows), f"{label}: nonempty list required")
        out = {}
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row["name"].strip():
                errors.append(f"{label}: invalid name"); continue
            n = row["name"]
            if n in out:
                errors.append(f"{label}: duplicate {n}")
            out[n] = row
        return out

    def names(items, label):
        require(isinstance(items, list) and bool(items) and all(isinstance(x,str) and x.strip() for x in items), f"{label}: nonempty list of names required")
        if not isinstance(items,list) or not all(isinstance(x,str) for x in items):
            return set()
        s = set(items); require(len(s) == len(items), f"{label}: duplicate")
        return s

    def digest(h):
        return isinstance(h,str) and re.fullmatch(r"[A-Fa-f0-9]{64}",h) is not None

    p = data["profile"]
    H, P, tol = p["row_height_um"],p["width_pitch_um"],p["tolerance_um"]
    if not (positive(H) and positive(P) and number(tol) and 0 <= tol < P/2):
        return ["invalid height/pitch/tolerance"]
    sw=p["signal_min_width_um"]
    if not positive(sw):
        return ["invalid signal minimum width"]
    close=lambda a,b: number(a) and number(b) and abs(a-b)<=tol
    raildefs=named(p["rails"],"profile rails")
    rc=p["expected_rail_count"]
    require(isinstance(rc,int) and not isinstance(rc,bool) and rc>0 and len(raildefs)==rc,"wrong number of profile rails")
    require(digest(p.get("gds_sha256")), "invalid source GDS SHA256")
    if gds is not None:
        require(hashlib.sha256(Path(gds).read_bytes()).hexdigest()==p.get("gds_sha256"),"source GDS hash mismatch")
    for n,r in raildefs.items():
        require(isinstance(r.get("layer"),str) and bool(r["layer"].strip()),f"{n}: missing layer")
        y,ww=r.get("y_um"),r.get("width_um")
        require(number(y) and positive(ww) and y-ww/2>=-tol and y+ww/2<=H+tol,f"{n}: invalid rail within row")
    for (na,ra),(nb,rb) in itertools.combinations(raildefs.items(),2):
        if ra.get("layer")==rb.get("layer") and number(ra.get("y_um")) and number(rb.get("y_um")) and positive(ra.get("width_um")) and positive(rb.get("width_um")):
            require(abs(ra["y_um"]-rb["y_um"])>(ra["width_um"]+rb["width_um"])/2, f"profile: rail overlap {na}/{nb}")
    transforms=names(p["transforms"],"transforms")
    cells=named(data["cells"],"cells")

    def components(rows,label):
        chosen=[]
        for n,r in rows.items():
            c=r.get("component")
            if isinstance(c,str) and c.strip():
                chosen.append(c)
            else:
                errors.append(f"{label}/{n}: missing extracted component")
            require(r.get("connected") is True,f"{label}/{n}: not independently connected")
        require(len(chosen)==len(set(chosen)),f"{label}: independent nets share a component")
        return set(chosen)

    for n,c in cells.items():
        W=c.get("width_um")
        require(close(c.get("height_um"),H),f"{n}: unequal row height")
        require(positive(W) and close(W,round(W/P)*P),f"{n}: width not on pitch")
        require(digest(c.get("source_sha256")),f"{n}: invalid netlist source SHA256")
        rails=named(c.get("rails"),f"{n}: rails")
        require(set(rails)==set(raildefs),f"{n}: rail identities differ")
        for k in set(rails)&set(raildefs):
            r,d=rails[k],raildefs[k]
            require(r.get("layer")==d.get("layer") and close(r.get("y_um"),d.get("y_um")) and close(r.get("width_um"),d.get("width_um")),f"{n}/{k}: wrong rail track")
            require(close(r.get("x0_um"),0) and close(r.get("x1_um"),W),f"{n}/{k}: rail doesn't span row")
        rr=components(rails,f"{n} rails")
        sig=named(c.get("signals"),f"{n}: signals")
        expect=names(c.get("expected_signals"),f"{n}: expected signals")
        require(set(sig)==expect and not set(sig)&set(raildefs),f"{n}: wrong/missing signal identities")
        ss=components(sig,f"{n} signals")
        require(not rr&ss,f"{n}: signal rail component short")
        for k,s in sig.items():
            require(isinstance(s.get("layer"),str) and bool(s["layer"].strip()) and positive(s.get("width_um")) and s["width_um"]>=sw-tol and s.get("accessible") is True,f"{n}/{k}: missing/unusable signal metal strip")
        gates=c.get("gates",{})
        for gate in ("netlist","geometry","via","channel","visual"):
            require(gates.get(gate)=="PASS",f"{n}: {gate} gate missing or failed")
    all_pairs=set(itertools.product(cells,cells,transforms)); seen=set()
    for a in data.get("abutments",[]):
        key=(a.get("left"),a.get("right"),a.get("transform"))
        label="/".join(str(x) for x in key)
        require(key in all_pairs and key not in seen,f"{label}: extra/duplicate abutment")
        seen.add(key)
        rails=named(a.get("rails"),label+" rails")
        require(set(rails)==set(raildefs),f"{label}: rail identity mismatch")
        components(rails,label)
        for g in ("no_shorts","geometry_pass","signal_access_pass"):
            require(a.get(g) is True,f"{label}: {g} missing or failed")
    require(seen==all_pairs,f"ordered abutment coverage: {len(all_pairs-seen)} missing, {len(seen-all_pairs)} extra")
    return errors


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("evidence",type=Path)
    ap.add_argument("--gds",type=Path,help="Optional actual GDS to check its declared hash")
    args=ap.parse_args()
    try:
        errors=check(json.loads(args.evidence.read_text(encoding="utf-8")),args.gds)
    except (KeyError,TypeError,ValueError,AttributeError,OSError) as exc:
        errors=[f"malformed or unavailable evidence: {exc}"]
    print(json.dumps({"status":"HOLD" if errors else "EVIDENCE_CONSISTENCY_PASS","errors":errors,
                      "scope":"Declared independent readback evidence only; not GDS extraction or DRC/LVS/PEX signoff"},indent=2))
    return int(bool(errors))


if __name__=="__main__":
    raise SystemExit(main())
