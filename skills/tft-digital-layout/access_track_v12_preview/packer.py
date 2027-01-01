import json, itertools, argparse
from pathlib import Path
import klayout.db as k

def box(x,y,w,h): return [x-w//2,y-h//2,x+w//2,y+h//2]
def wire(a,b,w):
    x,y=a; X,Y=b
    assert x==X or y==Y
    return [min(x,X)-w//2,min(y,Y)-w//2,max(x,X)+w//2,max(y,Y)+w//2]
def conflict(a,b,s):
    return max(a[0]-b[2], b[0]-a[2],a[1]-b[3],b[1]-a[3])<s
def positive(a,b): return max(a[0],b[0])<min(a[2],b[2]) and max(a[1],b[1])<min(a[3],b[3])
def obj(l,n,b): return dict(layer=l,net=n,box=b)
def gate_gap(rects, maxgap):
    sd=[q['box'] for q in rects if q['layer']=='SD']
    gates=[q['box'] for q in rects if q['layer']=='G']
    gaps=set()
    for a,b in itertools.permutations(sd,2):
        for axis in [0,1]:
            j=1-axis; dist=b[axis]-a[axis+2]
            lo=max(a[j],b[j]); hi=min(a[j+2],b[j+2])
            if 0<dist<=maxgap and hi>lo:
                gap=[0]*4; gap[axis]=a[axis+2]; gap[axis+2]=b[axis]; gap[j]=lo; gap[j+2]=hi
                if any(positive(gap,g) for g in gates): gaps.add(tuple(gap))
    return gaps
def exact_intervals(intervals,space):
    ends=[]; alloc={}
    for n,(l,r) in sorted(intervals.items(),key=lambda e:(e[1][0],e[0])):
        free=[i for i,x in enumerate(ends) if x+space<=l]
        i=min(free) if free else len(ends)
        if i==len(ends): ends.append(r)
        else: ends[i]=r
        alloc[n]=i
    return alloc,len(ends)
def solve(data, mode):
    p=data['profile']; base=data['source']; channels={tuple(q) for q in data['channels']}; ports=data['pins']
    w=p['width']; s=p['space']; cut=p['cut']; gap=p['cut_space']; enc=p['enclosure']; stride=cut+gap
    pw=2*cut+gap+2*enc; ph=cut+2*enc
    if any(v%2 for v in [w,cut,gap,pw,ph]) or w<ph or cut<=0 or any(v<0 for v in [s,gap,enc]): raise ValueError('unsupported integer pad profile')
    if gate_gap(base,p['channel_max'])!=channels: raise ValueError('source registered gaps mismatch')
    groups={n:[q for q in ports if q['net']==n] for n in sorted({q['net'] for q in ports})}
    if not groups or max(map(len,groups.values()))>p['max_pins'] or len(groups)>p['max_nets']: return {'status':'HOLD','reason':'source cap'},[]
    def candidate(n,pp,choices,y):
        shapes=[]; spans=[]; centers=[]
        for q,xy in zip(pp,choices):
            a=q['point']; x,z=xy; l=q['layer']; bends=[a,[x,a[1]],xy]
            shapes.extend(obj(l,n,wire(u,v,w)) for u,v in zip(bends,bends[1:]) if u!=v)
            shapes.extend([obj(l,n,box(x,z,pw,ph)),obj('U',n,box(x,z,pw,ph)),obj('U',n,wire(xy,[x,y],w))])
            cl='CUT_'+l
            for cx in [x-stride//2,x+stride//2]: shapes.append(obj(cl,n,box(cx,z,cut,cut)))
            spans.append(x); centers.append([x,z,l])
        shapes.append(obj('U',n,wire([min(spans),y],[max(spans),y],w)))
        # Explicit local lower access window and routing domain.
        bound=data['bounds']
        for b in shapes:
            r=b['box']
            if not(bound[0]<=r[0]<=r[2]<=bound[2] and bound[1]<=r[1]<=r[3]<=bound[3]): return None
        for q,xy in zip(pp,choices):
            a=q['point']; region=q['window']; x,z=xy
            for b in [wire(a,[x,a[1]],w),wire([x,a[1]],xy,w),box(x,z,pw,ph)]:
                if not(region[0]<=b[0]<=b[2]<=region[2] and region[1]<=b[1]<=b[3]<=region[3]): return None
        return shapes,centers
    def compat(shapes, others):
        for a in shapes:
            l=a['layer']; r=a['box']
            if l=='U' and any(positive(r,ch) for ch in channels): return False
            for b in others:
                m=b['layer']; t=b['box']; same=a['net']==b['net']
                if l==m and not same and conflict(r,t,gap if l.startswith('CUT_') else s): return False
                if l.startswith('CUT_') and m in [l[4:],'U'] and not same and conflict(r,t,p['via_clear']): return False
                if m.startswith('CUT_') and l in [m[4:],'U'] and not same and conflict(r,t,p['via_clear']): return False
                if l.startswith('CUT_') and m.startswith('CUT_') and conflict(r,t,gap): return False
        return True
    tracks=data['tracks']; intervals={}
    if len(tracks)>p['max_tracks'] or any(len(q['landings'])>p['max_landings'] for q in ports) or any(len(z['landings'])==0 for z in ports) or any(a<=b for a,b in zip(tracks,tracks[1:])): return {'status':'HOLD','reason':'track/landing input outside bounded descending-grid contract'},[]
    if any(len(tracks)*__import__('math').prod(len(q['landings']) for q in pp)>p['max_candidates_per_net'] for pp in groups.values()): return {'status':'HOLD','reason':'candidate enumeration cap'},[]
    for n,qq in groups.items():
        xx=[q['landings'][0][0] for q in qq]; intervals[n]=(min(xx)-max(w,pw)//2,max(xx)+max(w,pw)//2)
    ia,ic=exact_intervals(intervals,s)
    trials=0
    if any(not any(r['net']==q['net'] and r['layer']==q['layer'] and r['box'][0]<q['point'][0]<r['box'][2] and r['box'][1]<q['point'][1]<r['box'][3] for r in base) for q in ports): raise ValueError('source pin point not metal')
    # All candidate track/landing options enumerated, then bounded recursive search.
    for count in ([len(groups)] if mode=='dedicated' else range(1,len(tracks)+1)):
        if count>len(tracks): continue
        options={}
        for n,pp in groups.items():
            opts=[]
            for i,y in enumerate(tracks[:count]):
                for ch in itertools.product(*(q['landings'] for q in pp)):
                    if (r:=candidate(n,pp,ch,y)) is not None:
                        shapes,centers=r
                        if compat(shapes,base) and gate_gap(base+shapes,p['channel_max'])==channels:
                            # compare internal cut-to-cut half pairs separately
                            cuts=[sh for sh in shapes if sh['layer'].startswith('CUT_')]
                            if any(conflict(a['box'],b['box'],gap) for a,b in itertools.combinations(cuts,2)): continue
                            opts.append((i,shapes,centers))
            options[n]=opts
        def dfs(todo,made,chosen,used):
            nonlocal trials
            if not todo: return made,chosen
            feasible={}
            for n in todo:
                feasible[n]=[]
                for i,sh,cent in options[n]:
                    trials+=1
                    if trials>p['search_cap']: return None
                    if mode=='dedicated' and i in used: continue
                    if compat(sh,made) and gate_gap(base+made+sh,p['channel_max'])==channels:
                        feasible[n].append((i,sh,cent))
                if not feasible[n]: return None
            n=min(feasible,key=lambda x:(len(feasible[x]),x))
            for i,sh,cent in feasible[n]:
                found=dfs([z for z in todo if z!=n],made+sh,chosen+[(n,i,cent)],used|{i})
                if found: return found
                if trials>p['search_cap']: break
            return None
        found=dfs(list(groups),[],[],set())
        if found:
            made,chosen=found
            shapes=base+made
            bb=[min(q['box'][0] for q in shapes),min(q['box'][1] for q in shapes),max(q['box'][2] for q in shapes),max(q['box'][3] for q in shapes)]
            return dict(status='PASS_CANDIDATE',mode=mode,track_prefix=count,used_tracks=len({x[1] for x in chosen}),selected=chosen,trials=trials,unconstrained_fixed_first_landing_envelope_colors=ic,intervals=intervals,bbox=bb,area=(bb[2]-bb[0])*(bb[3]-bb[1])),shapes
        if trials>p['search_cap']: return dict(status='HOLD',reason='search cap',trials=trials),[]
    return dict(status='HOLD',reason='no legal solution in supplied track/landing grid',trials=trials),[]
def write_gds(data,shapes,path):
    lay=k.Layout(); lay.dbu=data['profile']['dbu']; c=lay.create_cell('TOP')
    for q in shapes:
        l=lay.layer(*data['profile']['layers'][q['layer']]); c.shapes(l).insert(k.Box(*q['box']))
    lay.write(str(path))
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('source'); ap.add_argument('mode',choices=['dedicated','packed']); ap.add_argument('out'); a=ap.parse_args()
    d=json.loads(Path(a.source).read_text()); dest=Path(a.out); dest.mkdir(parents=True,exist_ok=True)
    report,sh=solve(d,a.mode); (dest/'allocation.json').write_text(json.dumps(report,indent=2))
    if sh: write_gds(d,sh,dest/'layout.gds')
    print(json.dumps({k:v for k,v in report.items() if k not in ('selected','intervals')}))
if __name__=='__main__': main()
