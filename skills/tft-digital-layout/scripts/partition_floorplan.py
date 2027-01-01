"""Deterministic RT0 placement hypotheses for terminal-hypergraph tiles.
This is a planning aid using actual supplied tile boxes and pin estimates.
No physical routing, transform, transistor inference, DRC/LVS or signoff.
"""
import argparse, json, math
from itertools import combinations
from pathlib import Path

def plan(spec):
    tiles=spec["tiles"]
    if not tiles or len({t["id"] for t in tiles})!=len(tiles): raise ValueError("unique nonempty tiles required")
    by={t["id"]:t for t in tiles}; ids=list(by)
    gaps=(float(spec["gap_x_um"]),float(spec["gap_y_um"]))
    if any(not math.isfinite(x) or x<0 for x in gaps):raise ValueError("nonnegative finite gaps")
    glob=set(spec.get("global_nets",[])); edges={}; nets={}
    for id,t in by.items():
        width,height=map(float,t["size_um"])
        if min(width,height)<=0 or not all(math.isfinite(x) for x in (width,height)): raise ValueError("invalid body size")
        pts=t["pins"]
        if not pts:raise ValueError("pins required for "+id)
        for p in pts:
            net=p["net"]; x,y=map(float,p["xy_um"])
            if not (0<=x<=width and 0<=y<=height):raise ValueError("pin outside tile "+id)
            if p["kind"] not in ("SD","G","OTHER"):raise ValueError("pin kind")
            nets.setdefault(net,[]).append((id,x,y,p["kind"]))
    for net,pts in nets.items():
        if net in glob:continue
        members=sorted({a[0] for a in pts})
        degree=max(1,len(members)-1)
        kinds={i:{p[3] for p in pts if p[0]==i} for i in members}
        for i,j in combinations(members,2):
            # Prefer actual shared planar terminals and SD-to-G neighbor edges.
            strength=(3 if "SD" in kinds[i] and "SD" in kinds[j] else
                      2 if ("SD" in kinds[i] and "G" in kinds[j]) or ("G" in kinds[i] and "SD" in kinds[j]) else 1)/degree
            edges[i,j]=edges.get((i,j),0)+strength
    def aff(i,j):return edges.get(tuple(sorted((i,j))),0)
    def order(seed):
        q=[seed]; rem=set(ids)-{seed}
        while rem:
            x=max(sorted(rem),key=lambda i:(aff(q[-1],i)+0.5*sum(aff(j,i) for j in q[-3:]),sum(aff(j,i) for j in rem if i!=j)))
            q.append(x); rem.remove(x)
        return q
    def arrange(seq,nrow,snake):
        width_sum=sum(by[i]["size_um"][0] for i in seq)+gaps[0]*max(0,len(seq)-nrow)
        target=width_sum/nrow
        rows=[[]]; rw=0
        for index,i in enumerate(seq):
            ww=by[i]["size_um"][0]
            remaining=len(seq)-index; left=nrow-len(rows)
            if rows[-1] and left>0 and (remaining==left or (rw+gaps[0]+ww>target and rw>=target*0.65)):
                rows.append([]);rw=0
            rw+=ww+(gaps[0] if rows[-1] else 0);rows[-1].append(i)
        if len(rows)!=nrow:return None
        pos={}; yy=0; maxw=0
        for ri,row0 in enumerate(rows):
            row=list(reversed(row0)) if snake and ri%2 else row0
            xx=0; height=max(by[i]["size_um"][1] for i in row)
            for i in row:
                ww,hh=by[i]["size_um"];pos[i]=(xx,yy,ri);xx+=ww+gaps[0]
            maxw=max(maxw,xx-gaps[0]);yy+=height+gaps[1]
        h=yy-gaps[1]; spans={};cuts=[]
        for net,ps in nets.items():
            xyz=[(pos[i][0]+x,pos[i][1]+y,pos[i][2]) for i,x,y,_ in ps]
            spans[net]=max(z[0] for z in xyz)-min(z[0] for z in xyz)+max(z[1] for z in xyz)-min(z[1] for z in xyz)
            if len({z[2] for z in xyz})>1 and net not in glob:cuts.append(net)
        return {"rows":rows,"snake":snake,"bbox_um":[maxw,h],"bbox_area_um2":maxw*h,
                "local_hpwl_um":sum(v for n,v in spans.items() if n not in glob),
                "global_hpwl_um":sum(v for n,v in spans.items() if n in glob),
                "local_cross_row_nets":sorted(cuts),"net_hpwl_um":spans,
                "tiles":{i:{"origin_um":list(pos[i][:2]),"row":pos[i][2],"orientation":"R0"} for i in ids}}
    # Multiple seed graph orders + original order; no hidden random state.
    ranked=sorted(ids,key=lambda i:(-sum(aff(i,j) for j in ids if i!=j),i))
    orders=[ids]+[order(i) for i in ranked[:min(12,len(ranked))]]
    counts=sorted(set(int(x) for x in spec.get("row_counts",[1,2,3])))
    if not counts or min(counts)<1 or max(counts)>len(ids):raise ValueError("invalid row counts")
    candidates=[]; seen=set()
    for n in counts:
        bank=[]
        for seq in orders:
            for snake in (False,True):
                c=arrange(seq,n,snake)
                if c is None:continue
                key=tuple(tuple(pos) for pos in c["rows"])+(snake,)
                if key in seen:continue
                seen.add(key);bank.append(c)
        bank.sort(key=lambda x:(x["bbox_area_um2"],x["local_hpwl_um"],len(x["local_cross_row_nets"])))
        if bank:
            # Retain independent best area, best local span and best row-cut candidates.
            keep=[bank[0],min(bank,key=lambda c:(c["local_hpwl_um"],c["bbox_area_um2"])),
                  min(bank,key=lambda c:(len(c["local_cross_row_nets"]),c["local_hpwl_um"],c["bbox_area_um2"]))]
            for c in keep:
                if c not in candidates:candidates.append(c)
    if not candidates:raise ValueError("no placement hypothesis")
    return {"status":"PLANNING_ONLY","warning":"Actual legal routing, contacted electrode geometry, net extraction and placement transform must be verified separately. HPWL is an optimistic estimate. No assumed rail roles or electrical correctness.", "candidates":candidates,"unrealized_row_counts":sorted(set(counts)-{len(c["rows"]) for c in candidates})}

if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("spec");a.add_argument("--out",required=True);p=a.parse_args();output=Path(p.out)
    if output.exists():raise SystemExit("refusing to overwrite")
    output.write_text(json.dumps(plan(json.loads(Path(p.spec).read_text(encoding="utf-8"))),indent=2)+"\n",encoding="utf-8")
