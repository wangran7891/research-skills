"""Propose explicit rail-delimited source-kernel edge partitions. Planning only;
island packer still must realize/verify actual geometry. No rail semantics inferred."""
from collections import defaultdict,deque
from pathlib import Path
import argparse
from island_packer import load,savej,Hold
def suggest(spec,outer,central,kcount,orientations):
    if outer==central or not 2<=kcount<=4 or len(orientations)!=kcount or any(z not in ('up','down') for z in orientations):raise Hold('Explicit distinct boundary nets, 2..4 kernels, orientations')
    aliases=spec.get('physical_end_aliases',{});physical=lambda n:aliases.get(n,n);outer=physical(outer);central=physical(central);rails={outer,central}
    ds=spec['devices'];adj=defaultdict(set);links=[]
    for d in ds:
        a,b=physical(d['D']),physical(d['S']);links.append((d['name'],a,b,d['NF']))
        for n in (a,b):
            if n not in rails:adj[n]
        if a not in rails and b not in rails:adj[a].add(b);adj[b].add(a)
    seen=set();groups=[]
    for n in sorted(adj):
        if n in seen:continue
        seen.add(n);todo=[n];comp={n}
        while todo:
            q=todo.pop()
            for z in adj[q]:
                if z not in seen:seen.add(z);comp.add(z);todo.append(z)
        es=[z for z in links if z[1] in comp or z[2] in comp];touch={x for z in es for x in z[1:3] if x in rails}
        if touch!=rails:raise Hold('Rail-delimited component does not touch both explicit boundaries')
        groups.append(es)
    groups += [[z] for z in links if set(z[1:3])==rails]
    if sum(len(x) for x in groups)!=len(ds) or len(groups)<kcount:raise Hold('Components cannot form requested nonempty exact kernel partition')
    groups.sort(key=lambda g:min(z[0] for z in g));total=sum(sum(z[3] for z in g) for g in groups);bins=[[]];acc=0
    for j,g in enumerate(groups):
        w=sum(z[3] for z in g);remaining=len(groups)-j;need=kcount-len(bins)
        if bins[-1] and need>0 and (remaining==need or (acc+w>total/kcount and acc>=total/kcount/2)):bins.append([]);acc=0
        bins[-1]+=g;acc+=w
    if len(bins)!=kcount:raise Hold('Balanced contiguous branch partition unavailable')
    q=dict(spec);q['kernels']=[dict(id='K'+str(i),devices=[z[0] for z in gg],root=outer,orientation=orientations[i]) for i,gg in enumerate(bins)]
    return q
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--spec',required=True);a.add_argument('--outer',required=True);a.add_argument('--central',required=True);a.add_argument('--kernels',required=True,type=int);a.add_argument('--orientations',nargs='+',required=True);a.add_argument('--out',required=True);z=a.parse_args()
 try:
  out=Path(z.out)
  if out.exists():raise FileExistsError('preserve prior output')
  q=suggest(load(z.spec),z.outer,z.central,z.kernels,z.orientations);savej(out,q);print(out)
 except (Hold,ValueError,KeyError,FileExistsError) as e:print('HOLD',e);raise SystemExit(2)
