"""Bounded exact local SD interval planner (not a router, DRC or LVS).
All coordinates and design rules are explicit integer database units.
"""
import argparse
import itertools
import json
from pathlib import Path

def integer(value, label, minimum=None):
    if type(value) is not int or (minimum is not None and value < minimum):
        raise ValueError(f"invalid {label}: {value!r}")
    return value

def rect(value):
    if not isinstance(value, list) or len(value)!=4:
        raise ValueError("rectangle must be [left,bottom,right,top]")
    x,y,X,Y=(integer(v,"coordinate") for v in value)
    if x>=X or y>=Y: raise ValueError("nonpositive rectangle")
    return (x,y,X,Y)

def conflict(a,b,clearance):
    # Conservative square clearance: touching foreign metal is never legal.
    dx=max(a[0]-b[2],b[0]-a[2],0)
    dy=max(a[1]-b[3],b[1]-a[3],0)
    return (dx==0 and dy==0) or max(dx,dy)<clearance

def reflect(box, axis, twice):
    if box is None: return None
    x,y,X,Y=box
    return (twice-X,y,twice-x,Y) if axis=="X" else (x,twice-Y,X,twice-y)

def choose(spec):
    grid=integer(spec["grid"],"grid",1)
    width=integer(spec["min_width"],"min width",1)
    clearance=integer(spec["min_spacing"],"min spacing",1)
    overlap=integer(spec["join_overlap"],"positive join overlap",1)
    limit=integer(spec.get("max_states",200000),"state cap",1)
    max_options=integer(spec.get("max_candidates_per_target",10000),"candidate cap",1)
    electrodes={}
    for e in spec["electrodes"]:
        if e["id"] in electrodes: raise ValueError("duplicate electrode")
        if not e["net"]: raise ValueError("missing net identity")
        k=rect(e["box"])
        # Box must be a verified safe rectangular contact access window;
        # not a guessed bbox of an irregular electrode.
        electrodes[e["id"]]=(e["net"],k)
    blockers=[(rect(o["box"]),integer(o.get("clearance",clearance),"keepout",0)) for o in spec["keepouts"]]
    obstacles=[(o["net"],rect(o["box"])) for o in spec.get("other_sd",[])]
    targets={}
    for t in spec["targets"]:
        name=t["id"]
        if name in targets or len(t["ends"])!=2 or len(set(t["ends"]))!=2: raise ValueError("duplicate target or endpoint")
        a,b=(electrodes[e] for e in t["ends"])
        if a[0]!=b[0]: raise ValueError("sharing different source nets")
        w=integer(t.get("width",width),"width",width)
        if w%grid: raise ValueError("route width must be grid multiple")
        targets[name]=(a[0],a[1],b[1],w)
    if not targets: raise ValueError("no sharing targets")
    if width%grid or overlap%grid: raise ValueError("width/overlap not on grid")
    incomplete=False
    def options(t):
        net,a,b,w=t
        foreign=[r for n,r in list(electrodes.values())+obstacles if n!=net]
        out=[]
        # Positive overlap/long shared edge, not diagonal corner contact.
        ix=min(a[2],b[2])-max(a[0],b[0]); iy=min(a[3],b[3])-max(a[1],b[1])
        if (ix>=w and iy>=0) or (iy>=w and ix>=0):
            return [(None,0,0)]
        for axis in (0,1):
            other=1-axis
            left,right=sorted((a,b),key=lambda r:r[axis])
            gap=right[axis]-left[axis+2]
            if gap<=0 or left[axis+2]-left[axis]<overlap or right[axis+2]-right[axis]<overlap: continue
            lo=max(left[other],right[other]); hi=min(left[other+2],right[other+2])-w
            # Choose every feasible grid-aligned access interval; not just centers.
            start=((lo+grid-1)//grid)*grid
            if hi<start: continue
            if (hi-start)//grid+1>max_options: raise OverflowError("candidate cap reached")
            for y in range(start,hi+1,grid):
                low=left[axis+2]-overlap; high=right[axis]+overlap
                if low%grid or high%grid: continue
                r=(low,y,high,y+w) if axis==0 else (y,low,y+w,high)
                if any(conflict(r,f,clearance) for f in foreign): continue
                if any(conflict(r,f,c) for f,c in blockers): continue
                # Longitudinal length first; then prefer centered access in shared interval.
                out.append((r,gap,abs((2*y+w)-(lo+hi+w))))
                if len(out)>max_options: raise OverflowError("candidate cap reached")
        return sorted(set(out),key=lambda o:(o[1],o[2],o[0]))
    by_target={}
    for i,t in targets.items():
        try: by_target[i]=options(t)
        except OverflowError: by_target[i]=[]; incomplete=True
    used=set(); blocks=[]
    def mutually_legal(a,b):
        return a[1][0] is None or b[1][0] is None or targets[a[0]][0]==targets[b[0]][0] or not conflict(a[1][0],b[1][0],clearance)
    for pair in spec.get("mirror_pairs",[]):
        a,b=pair["targets"]
        if a==b or a in used or b in used or a not in targets or b not in targets: raise ValueError("invalid mirror group")
        axis=pair["axis"]; twice=integer(pair["twice_axis"],"twice axis")
        if axis not in ("X","Y"): raise ValueError("bad mirror coordinate")
        # Verify access windows and widths really are reflected; endpoint net labels may differ.
        p,q=targets[a],targets[b]
        if p[3]!=q[3] or {reflect(x,axis,twice) for x in p[1:3]}!=set(q[1:3]):
            raise ValueError("matched electrode access geometry is not reflected")
        index={o[0]:o for o in by_target[b]}
        opts=[]
        for oa in by_target[a]:
            ob=index.get(reflect(oa[0],axis,twice))
            if ob is not None and mutually_legal((a,oa),(b,ob)):
                opts.append(((a,oa),(b,ob)))
        blocks.append(((a,b),opts)); used.update((a,b))
    for i in targets:
        if i not in used: blocks.append(((i,),[((i,o),) for o in by_target[i]]))
    blocks.sort(key=lambda t:(len(t[1]),t[0]))
    best=[]; bestkey=(0,0,0,()); states=0; budget=False
    def visit(idx,sel):
        nonlocal best,bestkey,states,budget
        if states>=limit: budget=True; return
        states+=1
        key=(-len(sel),sum(x[1][1] for x in sel),sum(x[1][2] for x in sel),tuple(sorted((i,str(o[0])) for i,o in sel)))
        if key<bestkey: best=list(sel); bestkey=key
        if idx==len(blocks): return
        if len(sel)+sum(len(x[0]) for x in blocks[idx:])<len(best): return
        _,opts=blocks[idx]
        for o in opts:
            if states>=limit: budget=True
            if budget: break
            states+=1  # also bound rejected candidate combinations
            if all(mutually_legal(x,y) for x,y in itertools.product(sel,o)):
                visit(idx+1,sel+list(o))
        if not budget: visit(idx+1,sel)
    visit(0,[])
    selected=dict(best)
    missing=[i for i in targets if i not in selected]
    return {
        "scope":"finite straight SD access candidates; conservative rectangle clearances; not full DRC/LVS or electrical validation",
        "status":"HOLD" if missing or incomplete or budget else "PLAN_COMPLETE",
        "target_count":len(targets),"selected_count":len(best),"unresolved":missing,
        "candidate_counts":{i:len(o) for i,o in by_target.items()},"search_states":states,
        "search_complete":not(incomplete or budget),"budget_limited":incomplete or budget,
        "added_span_dbu":sum(o[1] for i,o in best),
        "bridges":[{"target":i,"net":targets[i][0],"box":o[0],"span_dbu":o[1],"already_shared":o[0] is None} for i,o in sorted(best)],
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("contract",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if a.out.exists(): raise FileExistsError(a.out)
    result=choose(json.loads(a.contract.read_text(encoding="utf-8-sig")))
    a.out.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    print(result["status"],result["selected_count"],"/",result["target_count"])
    return 0 if result["status"]=="PLAN_COMPLETE" else 2
if __name__=="__main__":
    raise SystemExit(main())

