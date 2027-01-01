"""Bounded terminal-graph separator preflight for local layout blocks."""
import argparse,collections,itertools,json

def partition(data,max_cuts=3,max_trials=5000):
    dev=data["devices"];rail=set(data["rails"]);ports=set(data["ports"]);protected=set(data.get("protected_nets",[]))
    ids=[q["id"] for q in dev]
    if not dev or len(ids)!=len(set(ids)) or any(not q[k] for q in dev for k in ("D","G","S")):raise ValueError("invalid devices")
    if not isinstance(max_cuts,int) or max_cuts<0 or not isinstance(max_trials,int) or max_trials<1:raise ValueError("invalid bounds")
    fixed=rail|ports
    netroles=collections.defaultdict(list)
    by={q["id"]:q for q in dev}
    for q in dev:
        for k in ("D","G","S"):netroles[q[k]].append((q["id"],k))
    cand=sorted(n for n,a in netroles.items() if n not in fixed|protected and any(k=="G" for _,k in a) and any(k!="G" for _,k in a) and len({d for d,k in a})>=2)
    def one(cuts):
        cut=set(cuts)|fixed
        edges={d:set() for d in ids}
        for n,a in netroles.items():
            if n in rail:continue
            # At signal boundaries keep SD-side occurrences grouped as a local electrode
            # opportunity; disconnect only gate-side occurrences from the SD group.
            links=[(d,k) for d,k in a if k!="G"] if n in cut else a
            for d,k in links:edges[d].update(q for q,l in links if q!=d)
        seen=set();blocks=[]
        for d in ids:
            if d in seen:continue
            stack=[d];b=set()
            while stack:
                x=stack.pop()
                if x in b:continue
                b.add(x);stack.extend(edges[x]-b)
            seen.update(b)
            used={by[x][k] for x in b for k in ("D","G","S")}
            bounds=sorted(n for n in used if n in fixed or any(x not in b for x,k in netroles[n]))
            local=sorted(used-set(bounds))
            shared={n:sorted({x for x,k in netroles[n] if x in b and k!="G"}) for n in local}
            blocks.append({"devices":sorted(b),"boundary_nets":bounds,"local_nets":local,"local_shared_SD":{n:x for n,x in shared.items() if len(x)>1}})
        actual_cross=sorted(n for n in cuts if sum(n in b["boundary_nets"] for b in blocks)>1)
        all_boundary=sum(len(set(b["boundary_nets"])-rail) for b in blocks)
        assert sorted(x for b in blocks for x in b["devices"])==sorted(ids)
        biggest=max(len(b["devices"]) for b in blocks)
        return {"cuts":list(cuts),"crossing_signal_nets":actual_cross,"max_block_devices":biggest,"nonrail_boundary_incidence":all_boundary,"blocks":blocks}
    base=one(())
    results=[];tested=0;trunc=False
    for k in range(1,min(max_cuts,len(cand))+1):
        for cuts in itertools.combinations(cand,k):
            if tested>=max_trials:trunc=True;break
            tested+=1;v=one(cuts)
            if len(v["blocks"])>len(base["blocks"]) and len(v["crossing_signal_nets"])==len(cuts):results.append(v)
        if trunc:break
    # Pareto screen: small connected blocks vs boundary incidence and crossing count; no hidden scoring.
    def cost(v):return (v["max_block_devices"],v["nonrail_boundary_incidence"],len(v["crossing_signal_nets"]))
    results.append(base)
    unique={}
    for v in results:
        key=tuple(tuple(b["devices"]) for b in v["blocks"])
        if key not in unique or cost(v)<cost(unique[key]):unique[key]=v
    results=list(unique.values())
    opts=[v for v in results if not any(all(a<=b for a,b in zip(cost(u),cost(v))) and cost(u)!=cost(v) for u in results)]
    return {"scope":"topology-only block proposal; physical local closure and global routing still required","baseline":base,"separator_candidates":cand,"tested":tested,"truncated":trunc,"pareto":sorted(opts,key=cost)}
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("input");p.add_argument("--max-cuts",type=int,default=3);p.add_argument("--max-trials",type=int,default=5000);a=p.parse_args()
    with open(a.input,encoding="utf-8-sig") as f:data=json.load(f)
    print(json.dumps(partition(data,a.max_cuts,a.max_trials),indent=2))
