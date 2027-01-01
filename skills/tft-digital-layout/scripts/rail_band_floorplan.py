"""Bounded envelope-only multi-rail floorplan allocator; no GDS or PDK access."""
import math,json,argparse

def _pos(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) and x>0

def prepare(data):
    site=data["site_um"];gap=data["gap_um"]
    if not _pos(site) or not isinstance(gap,(int,float)) or not math.isfinite(gap) or gap<0:raise ValueError("bad site/gap")
    bands=data["bands"]; ids=[b["id"] for b in bands]
    if not ids or len(ids)!=len(set(ids)):raise ValueError("bad bands")
    by={b["id"]:b for b in bands}
    for b in bands:
        lo,hi=b["y_lo_um"],b["y_hi_um"]
        if not all(isinstance(n,(int,float)) and math.isfinite(n) for n in (lo,hi)) or hi<=lo:raise ValueError("bad Y bounds")
    bandsort=sorted(bands,key=lambda b:b["y_lo_um"])
    if any(a["y_hi_um"]>b["y_lo_um"] for a,b in zip(bandsort,bandsort[1:])):raise ValueError("bands overlap")
    tiles=data["tiles"]
    if not tiles or len({t["id"] for t in tiles})!=len(tiles):raise ValueError("bad tiles")
    eligible=[]
    for t in tiles:
        opts=[]
        for o in t["options"]:
            b=by.get(o["band"])
            if b is None:raise ValueError("unknown band")
            if not all(_pos(o[n]) for n in ("width_um","height_um")) or not math.isfinite(o["local_cost"]) or o["local_cost"]<0:raise ValueError("bad footprint")
            if o["anchor"] is not None and (o["anchor"] not in t["terminal_nets"] or o["anchor"] not in b["allowed_anchors"]):raise ValueError("false rail anchor")
            if o["height_um"]>b["y_hi_um"]-b["y_lo_um"]:continue
            width=math.ceil(o["width_um"]/site-1e-10)*site
            opts.append({**o,"width_quantized_um":width,"tile":t["id"]})
        if not opts:raise ValueError("no height-feasible footprint for "+t["id"])
        eligible.append(opts)
    return site,math.ceil(gap/site-1e-10)*site,bands,ids,eligible

def solve(data,beam_size=4096,allowed=None):
    site,gap,bands,ids,opts=prepare(data)
    by={b["id"]:b for b in bands}
    if not isinstance(beam_size,int) or beam_size<1:raise ValueError("bad beam")
    # Dynamic program keyed by exact vector of band widths; cost and selected alternatives are preserved.
    order=sorted(range(len(opts)),key=lambda i:(len(opts[i]),-max(o["width_quantized_um"] for o in opts[i])))
    states={(0,)*len(ids):(0,[])}
    trunc=False
    for k in order:
        out={}
        for widths,(cost,choices) in states.items():
            for o in opts[k]:
                if allowed is not None and o["band"] not in allowed:continue
                idx=ids.index(o["band"]); nw=list(widths)
                nw[idx]+=o["width_quantized_um"]+(gap if nw[idx] else 0); nw=tuple(nw)
                nc=cost+o["local_cost"]
                if nw not in out or nc<out[nw][0]:out[nw]=(nc,choices+[o])
        if not out:return {"status":"HOLD_NO_FEASIBLE_ASSIGNMENT","exact":not trunc}
        if len(out)>beam_size:
            trunc=True
            out=dict(sorted(out.items(),key=lambda kv:(max(kv[0]),kv[1][0],sum(kv[0])))[:beam_size])
        states=out
    widths,(cost,choices)=min(states.items(),key=lambda kv:(max(kv[0]),kv[1][0],sum(kv[0])))
    placed=[]; x={i:0 for i in ids}
    for o in choices:
        b=by[o["band"]];start=x[o["band"]]
        end=start+o["width_quantized_um"]; x[o["band"]]=end+gap
        placed.append({**o,"envelope_um":[start,b["y_lo_um"],end,b["y_lo_um"]+o["height_um"]]})
    return {"status":"ENVELOPE_ONLY","exact_allocation_not_layout":not trunc,"width_um":max(widths),"band_width_um":dict(zip(ids,widths)),"proxy_local_cost":cost,"placements":placed,"scope":"declared footprint bounds only; verify actual rail anchoring, Y choice, routing, DRC, extraction and common electrode topology"}

def compare(data,beam_size=4096):
    return {"multi":solve(data,beam_size),"one_band":{b["id"]:solve(data,beam_size,{b["id"]}) for b in data["bands"]}}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("input");p.add_argument("--beam",type=int,default=4096);a=p.parse_args()
    with open(a.input,encoding="utf-8-sig") as f: data=json.load(f)
    print(json.dumps(compare(data,a.beam),indent=2))
