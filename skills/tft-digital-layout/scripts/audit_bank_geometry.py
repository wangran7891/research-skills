#!/usr/bin/env python3
"""Actual saved-GDS row-bank gate: local nets, rails, ports, track clearance.
Scoped conductor-component check: not terminal extraction, foundry DRC or LVS.
All coordinate values are exact integer DBUs of the declared file.
"""
import argparse
import hashlib
import itertools
import json
from pathlib import Path

import klayout.db as k


def audit(gds, spec):
    gds = Path(gds)
    digest = hashlib.sha256(gds.read_bytes()).hexdigest()
    errors = []
    def require(test, issue_type, **detail):
        if not test:
            errors.append({"type": issue_type, **detail})
        return test

    if spec.get("gds_sha256") != digest:
        return {"status": "HOLD", "issues": [{"type": "GDS_HASH_MISMATCH"}], "gds_sha256": digest}
    l = k.Layout()
    l.read(str(gds))
    if abs(l.dbu - spec["dbu_um"]) > 1e-9:
        raise ValueError("declared DBU does not match actual GDS")
    top = l.cell(spec["cell"])
    if top is None:
        raise ValueError("missing explicit GDS cell")
    def integer(v):
        return isinstance(v, int) and not isinstance(v, bool)
    def positive(v):
        if not integer(v) or v <= 0:
            raise ValueError("rule must be positive integer DBU")
        return v
    def box(x):
        if len(x) != 4 or not all(integer(v) for v in x) or x[0]>=x[2] or x[1]>=x[3]:
            raise ValueError("invalid nonempty integer-DBU rectangle")
        return k.Box(*x)
    def reg(b):
        return k.Region(b)
    def bounds(r):
        b = r.bbox()
        return [b.left,b.bottom,b.right,b.top]
    def covered(a,b):
        return (a-b).is_empty()
    def named(records):
        out={}
        for x in records:
            n=x["name"]
            if not isinstance(n,str) or not n or n in out:
                raise ValueError("duplicate or invalid name")
            out[n]=x
        return out
    lm=spec["layers"]
    if set(lm) != {"SD","G","U"}:
        raise ValueError("declare exactly SD, G and U conductor layer/datatype")
    via_defs=named(spec["vias"])
    layer_ids=[tuple(x) for x in lm.values()]+[tuple(x["layer"]) for x in via_defs.values()]
    if any(len(x)!=2 or not all(integer(v) and v>=0 for v in x) for x in layer_ids):
        raise ValueError("invalid integer layer/datatype")
    if len(layer_ids)!=len(set(layer_ids)):
        raise ValueError("layer/datatype definitions must not alias")
    def source_region(layer):
        i=l.find_layer(*layer)
        return k.Region(top.begin_shapes_rec(i)).merged() if i is not None else k.Region()
    # Recursive real polygons, not generator bbox or labels. Merge each conductor layer.
    parts=[]
    layer_parts={}
    for n,layer in lm.items():
        layer_parts[n]=[]
        for p in source_region(layer).each():
            layer_parts[n].append(len(parts))
            parts.append((n,reg(p)))
    parents=list(range(len(parts)))
    def find(a):
        while parents[a]!=a:
            parents[a]=parents[parents[a]]
            a=parents[a]
        return a
    def union(a,b):
        a,b=find(a),find(b)
        if a!=b: parents[b]=a
    def matching(n,r):
        return [i for i in layer_parts[n] if covered(r,parts[i][1])]
    cuts=[]
    for vn,v in via_defs.items():
        enc=positive(v["enclosure"])
        pairs=[tuple(p) for p in v["allowed_pairs"]]
        if not pairs or any(len(p)!=2 or p[0]==p[1] or not set(p)<=set(lm) for p in pairs) or len({frozenset(p) for p in pairs})!=len(pairs):
            raise ValueError("invalid allowed via pairs")
        for cr in source_region(v["layer"]).each():
            r=reg(cr)
            er=r.sized(enc)
            hits=[]
            for a,b in pairs:
                aa,bb=matching(a,er),matching(b,er)
                if len(aa)==len(bb)==1:
                    hits.append((aa[0],bb[0],a,b))
            if require(len(hits)==1,"UNENCLOSED_OR_AMBIGUOUS_CUT",via=vn,box=bounds(r),candidate_pairs=[list(h[2:]) for h in hits]):
                a,b,la,lb=hits[0]
                union(a,b)
                cuts.append((vn,r,a,b,la,lb))
            else:
                cuts.append((vn,r,None,None,None,None))
    groups={}
    for i in range(len(parts)):
        groups.setdefault(find(i),[]).append(i)
    labels={}
    anchor_rows={}
    # Terminal anchors, source-signed: one DBU square must lie fully on actual metal.
    anchors=named(spec["anchors"])
    rows=named(spec["rows"])
    if not rows or not anchors:
        raise ValueError("nonempty rows and signed terminal anchors required")
    def bind(layer,r,net,kind,name):
        hits=matching(layer,r)
        if not require(len(hits)==1,"MISSING_OR_SPLIT_ACCESS",kind=kind,name=name,layer=layer,net=net,box=bounds(r)):
            return None
        root=find(hits[0])
        labels.setdefault(root,set()).add(net)
        return root
    for name,a in anchors.items():
        if a["row"] not in rows or a["layer"] not in lm or not a["net"]:
            raise ValueError("unknown anchor row/layer/net")
        x,y=a["point"]
        if not integer(x) or not integer(y):
            raise ValueError("anchor must use integer DBU")
        r=reg(k.Box(x,y,x+1,y+1))
        require(covered(r,reg(box(rows[a["row"]]["bbox"]))),"TERMINAL_OUTSIDE_ROW",anchor=name,row=a["row"])
        bind(a["layer"],r,a["net"],"terminal",name)
        anchor_rows.setdefault(a["row"],set()).add(a["net"])
    row_data={}
    for rn,row in rows.items():
        rb=box(row["bbox"])
        raildefs=named(row["rails"])
        rc=positive(row["expected_rail_count"])
        require(rc==len(raildefs),"WRONG_RAIL_COUNT",row=rn,expected=rc,actual=len(raildefs))
        if row["facing_rail"] not in raildefs:
            raise ValueError("missing facing_rail")
        railroots={}
        for n,r in raildefs.items():
            b=box(r["box"])
            require(b.left==rb.left and b.right==rb.right and covered(reg(b),reg(rb)),"RAIL_NOT_FULL_X_REGION",row=rn,rail=n)
            railroots[n]=bind(r["layer"],reg(b),r["net"],"rail",rn+"/"+n)
        railnets={r["net"] for r in raildefs.values()}
        require(len(railnets)==len(raildefs),"ALIASED_RAIL_ROLES",row=rn)
        bank=box(row["bank"]["box"])
        facing=box(raildefs[row["facing_rail"]]["box"])
        direction=row["bank"]["side"]
        if direction not in ("above","below"):
            raise ValueError("bank side must be above or below")
        require(bank.left==rb.left and bank.right==rb.right and covered(reg(bank),reg(rb)) and
                (bank.bottom>=facing.top if direction=="above" else bank.top<=facing.bottom),
                "WRONG_BANK_SIDE_OR_BOUNDS",row=rn)
        for n,r in raildefs.items():
            require((reg(bank)&reg(box(r["box"]))).is_empty(),"BANK_INTERSECTS_RAIL",row=rn,rail=n)
        sigs=named(row["signals"])
        wits=named(row.get("witnesses",[]))
        signalnets={s["net"] for s in sigs.values()}
        witnessnets={s["net"] for s in wits.values()}
        require(set(sigs)==set(row["expected_signals"]) and len(row["expected_signals"])==len(sigs),"MISSING_OR_EXTRA_SIGNAL",row=rn)
        require(not (signalnets&railnets or witnessnets&(railnets|signalnets)) and len(witnessnets)==len(wits),
                "SIGNAL_RAIL_OR_WITNESS_ALIAS",row=rn)
        for name,s in sigs.items():
            b=box(s["box"])
            require(covered(reg(b),reg(bank)),"PORT_OUTSIDE_FACING_BANK",row=rn,port=name)
            bind(s["layer"],reg(b),s["net"],"signal",rn+"/"+name)
            require(s["net"] in anchor_rows.get(rn,set()),"SIGNAL_NO_SOURCE_TERMINAL",row=rn,port=name)
        for name,s in wits.items():
            b=box(s["box"])
            require(b.left==bank.left and b.right==bank.right and covered(reg(b),reg(bank)) and s["layer"]=="U",
                    "INVALID_THROUGH_WITNESS",row=rn,witness=name)
            bind(s["layer"],reg(b),s["net"],"witness",rn+"/"+name)
        internal=anchor_rows.get(rn,set())-railnets-signalnets
        unknown=set(row["internal_nets"]) ^ internal
        require(not unknown and len(row["internal_nets"])==len(internal),"INTERNAL_NET_LEDGER_MISMATCH",row=rn,nets=sorted(unknown))
        row_data[rn]=(rb,bank,raildefs,railroots,railnets,signalnets,witnessnets,internal,wits)
    # Global source-net correspondence must be injective; unseeded islands are not quietly accepted.
    net_roots={}
    for root,indices in groups.items():
        names=labels.get(root,set())
        require(len(names)==1,"UNSEEDED_OR_SHORTED_COMPONENT",component=root,nets=sorted(names),layers=sorted({parts[i][0] for i in indices}))
        for n in names: net_roots.setdefault(n,[]).append(root)
    for n,rs in net_roots.items():
        require(len(rs)==1,"OPEN_SOURCE_NET",net=n,components=rs)
    # Back-to-back: overlap equals explicit same-net rail seam, nothing more.
    seen_seams={}
    for s in spec.get("seams",[]):
        a,b=s["rows"]
        if a==b or a not in row_data or b not in row_data:
            raise ValueError("invalid seam rows")
        pair=tuple(sorted((a,b)))
        if pair in seen_seams: raise ValueError("duplicate seam")
        A,B=row_data[a],row_data[b]
        ra,rb=s["rails"]
        rrA,rrB=A[2][ra],B[2][rb]
        require(ra==rows[a]["facing_rail"] and rb==rows[b]["facing_rail"],"SEAM_NOT_FACING_RAIL",rows=list(pair))
        overlap=reg(A[0])&reg(B[0])
        physical=reg(box(rrA["box"]))&reg(box(rrB["box"]))
        require(not overlap.is_empty() and (overlap^physical).is_empty(),"INVALID_BACK_TO_BACK_OVERLAP",rows=list(pair))
        require(rrA["net"]==rrB["net"] and rrA["layer"]==rrB["layer"] and A[3][ra] is not None and A[3][ra]==B[3][rb],
                "SEAM_RAIL_NOT_SHARED_SAME_NET",rows=list(pair))
        seen_seams[pair]=True
    for a,b in itertools.combinations(rows,2):
        if not (reg(row_data[a][0])&reg(row_data[b][0])).is_empty():
            require(tuple(sorted((a,b))) in seen_seams,"UNDECLARED_ROW_OVERLAP",rows=[a,b])
    # Conductor-label proof of internal-vs-external resource separation.
    # No internal-only net should invade the bank or escape its own row.
    reports={}
    for rn,row in rows.items():
        rb,bank,raildefs,railroots,railnets,signals,witnesses,internal,wits=row_data[rn]
        forbidden=set(row["bank"]["internal_forbidden_layers"])
        if "U" not in forbidden or not forbidden<=set(lm):
            raise ValueError("declare U and any additional forbidden internal layers")
        internal_projection={n:0 for n in lm}
        for n in sorted(internal):
            require(not any(n in anchor_rows.get(other,set()) for other in rows if other!=rn),"INTERNAL_NET_CROSSES_ROWS",row=rn,net=n)
            for root in net_roots.get(n,[]):
                for pi in groups[root]:
                    layer,r=parts[pi]
                    overlap=r&reg(bank)
                    internal_projection[layer]+=overlap.area()
                    if layer in forbidden:
                        require(overlap.is_empty(),"INTERNAL_NET_OCCUPIES_EXTERNAL_BANK",row=rn,net=n,layer=layer,area_dbu2=overlap.area())
                    require(covered(r,reg(rb)),"INTERNAL_NET_ESCAPES_ROW",row=rn,net=n,layer=layer)
        bspec=row["bank"]
        clearance=positive(bspec["u_spacing"])
        cut_spacing=positive(bspec["foreign_via_clearance"])
        summary=[]
        track_regions=[]
        for tr in named(bspec["tracks"]).values():
            width=positive(tr["width"])
            y=tr["y_bottom"]
            if not integer(y): raise ValueError("track y must use integer DBU")
            track=reg(k.Box(bank.left,y,bank.right,y+width))
            require(covered(track,reg(bank)),"TRACK_OUTSIDE_BANK",row=rn,track=tr["name"])
            for prev,pr in track_regions:
                require((track.sized(clearance)&pr).is_empty(),"TRACK_PITCH_TOO_SMALL",row=rn,tracks=[prev,tr["name"]])
            track_regions.append((tr["name"],track))
            blockers=[]
            for pi in layer_parts["U"]:
                r=parts[pi][1]
                clash=track&r.sized(clearance)
                if not clash.is_empty():
                    blockers.append({"kind":"U","nets":sorted(labels.get(find(pi),set())),"x_dbu":[clash.bbox().left,clash.bbox().right]})
            for vn,cr,pa,pb,la,lb in cuts:
                if pa is None or "U" in (la,lb):
                    clash=track&cr.sized(cut_spacing)
                    if not clash.is_empty():
                        blockers.append({"kind":vn,"nets":sorted(labels.get(find(pa),set())) if pa is not None else [],"x_dbu":[clash.bbox().left,clash.bbox().right]})
            summary.append({"name":tr["name"],"box":bounds(track),"foreign_full_width_clear":not blockers,"blockers":blockers})
        # Actual materialized through witnesses must match exactly one declared track each.
        for n,s in wits.items():
            r=reg(box(s["box"]))
            matches=[t for t,tr in track_regions if (r^tr).is_empty()]
            require(len(matches)==1,"WITNESS_OFF_TRACK",row=rn,witness=n)
            legal_root=net_roots.get(s["net"],[])
            for pi in layer_parts["U"]:
                if find(pi) not in legal_root:
                    require((r&parts[pi][1].sized(clearance)).is_empty(),"WITNESS_FOREIGN_U_CLEARANCE",row=rn,witness=n)
            for vn,cr,pa,pb,la,lb in cuts:
                if pa is None or ("U" in (la,lb) and find(pa) not in legal_root):
                    require((r&cr.sized(cut_spacing)).is_empty(),"WITNESS_FOREIGN_VIA_CLEARANCE",row=rn,witness=n,via=vn)
        free=sum(t["foreign_full_width_clear"] for t in summary)
        minimum=bspec["min_free_tracks"]
        if not integer(minimum) or not 0<=minimum<=len(summary):
            raise ValueError("invalid minimum free tracks")
        require(free>=minimum,"INSUFFICIENT_FOREIGN_THROUGH_TRACKS",row=rn,actual=free,required=minimum)
        blocked_by={}
        for t in summary:
            for n in {n for b in t["blockers"] for n in b["nets"]}:
                blocked_by.setdefault(n,[]).append(t["name"])
        reports[rn]={"internal_nets":sorted(internal),"internal_bank_projection_dbu2":internal_projection,"free_tracks":free,"occupied_or_blocked_tracks":len(summary)-free,"actual_witnesses":len(wits),"blocked_tracks_by_net":blocked_by,"tracks":summary}
    return {
        "status":"PASS_BANK_SCREEN" if not errors else "HOLD", "issues":errors,
        "gds_sha256":digest,"actual_conductor_components":len(groups),"physical_cuts":len(cuts),
        "actual_layer_components":{n:len(v) for n,v in layer_parts.items()},"rows":reports,
        "scope":"Actual conductor graph, facing-bank local-net separation, rail/port footprints, straight U track clearance and explicit same-net facing-rail seams only; no transistor extraction, general DRC/LVS, PEX or route/electrical signoff."
    }


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("gds",type=Path)
    p.add_argument("contract",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.out.exists(): raise FileExistsError("Use a new output path")
    try:
        r=audit(a.gds,json.loads(a.contract.read_text(encoding="utf-8-sig")))
    except (KeyError,ValueError,TypeError,OSError,RuntimeError) as e:
        r={"status":"HOLD","issues":[{"type":"MALFORMED_OR_UNSUPPORTED_INPUT","reason":str(e)}]}
    a.out.write_text(json.dumps(r,indent=2)+"\n",encoding="utf-8")
    print(r["status"])
    return 0 if r["status"]=="PASS_BANK_SCREEN" else 2

if __name__=="__main__":
    raise SystemExit(main())



