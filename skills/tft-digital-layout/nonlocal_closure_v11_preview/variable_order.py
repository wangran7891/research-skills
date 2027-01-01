"""Exact bounded enumeration of consecutive endpoint blocks, not a slot beam.
Orders are enumerated without geometric discretization of finger centers.
Spacing inequalities are integer difference constraints; feasible longest
paths give the minimum horizontal extent for each order/layer-interleave.
Trunk extent is then reduced without violating those constraints.
"""
from collections import defaultdict
from process_profile import Hold,budgets
from itertools import islice

def runs(order,key):
    return tuple(dict.fromkeys(key(e) for e in order))

def orders(B, limit=50000):
    # Every electrode must be one consecutive projected interval on each face.
    B=sorted(B,key=lambda e:e['id']); n=len(B)
    if n>12: raise Hold('V10 exact enumeration limited to 12 fingers per simultaneous band')
    count=0
    def visit(path,rem,last,closed):
        nonlocal count
        count+=1
        if count>limit:raise Hold('V10 consecutive-block enumeration budget exhausted')
        if not rem:yield tuple(path);return
        for i,e in enumerate(rem):
            tags=(e['low'],e['high'])
            if any(t in c for t,c in zip(tags,closed)):continue
            nxt=rem[:i]+rem[i+1:]
            # Cannot leave a block while any remaining edge still needs it.
            if any(a is not None and a!=b and any(z[k]==a for z in nxt) for a,b,k in zip(last,tags,('low','high'))):continue
            nc=tuple(c|({a} if a is not None and a!=b else set()) for a,b,c in zip(last,tags,closed))
            yield from visit(path+[e],nxt,tags,nc)
    yield from visit([],B,(None,None),(set(),set()))

def merge_orders(a,b):
    # Exact topological interleaves of opposite-face occurrence sequences.
    # Common group order must agree; no arbitrary embedding of absent groups.
    aa=tuple(x for x in a if x in b);bb=tuple(x for x in b if x in a)
    if aa!=bb:return
    def rec(a,b,start):
        if not a:yield start+b;return
        if not b:yield start+a;return
        x,y=a[0],b[0]
        if x==y:yield from rec(a[1:],b[1:],start+(x,));return
        if x not in b:yield from rec(a[1:],b,start+(x,))
        if y not in a:yield from rec(a,b[1:],start+(y,))
    yield from rec(a,b,())

def place(hist,levels,edges,profile,reserve_mixed=False):
    r=profile['rules'];b=budgets(profile)
    m,s=r['metal_width'],r['metal_space']
    sd={e[k].split('@')[0] for e in edges for k in ('low','high')}
    tie=reserve_mixed or any(e['G'] in sd for e in edges)
    sep=s+m+(b['via_landing_long']+b['access_clearance']+s+m if tie else 0)
    ed={e['id']:e for e in edges};ids=sorted(ed)
    W={i:ed[i]['Wf'] for i in ids};by=defaultdict(list)
    for e in edges:
        for k in ('low','high'):by[e[k]].append(e['id'])
    # x_j >= x_i + width_i + sep. Cross-face group separation uses
    # *actual intervals* not the global maximum finger size.
    links=set()
    for B in hist:
        for a,c in zip(B,B[1:]):links.add((a['id'],c['id'],W[a['id']]+sep))
    for lev in levels:
        for a,c in zip(lev,lev[1:]):
            for i in by[a]:
                for j in by[c]:links.add((i,j,W[i]+sep))
    out=defaultdict(list);inc=defaultdict(list);deg={i:0 for i in ids}
    for i,j,d in sorted(links):out[i].append((j,d));inc[j].append((i,d));deg[j]+=1
    q=sorted(i for i in ids if not deg[i]);x=dict.fromkeys(ids,0);done=[]
    while q:
        i=q.pop(0);done.append(i)
        for j,d in out[i]:
            x[j]=max(x[j],x[i]+d);deg[j]-=1
            if not deg[j]:q.append(j);q.sort()
    if len(done)!=len(ids):return None
    width=max(x[i]+W[i] for i in ids)
    def objective(x):
        return sum(max(x[i]+W[i] for i in vv)-min(x[i] for i in vv) for vv in by.values())
    # Exact integer LP/MILP for center alignment/trunk extents at fixed minimum width.
    # Deferred to finalists to avoid solving thousands of reflected candidates.
    return dict(x=x,width=width,trunk=objective(x),links=sorted(links),by=dict(by),slot_count=max(map(len,hist)),order=[[e['id'] for e in B] for B in hist],levels=[list(z) for z in levels])

def align(z,edges):
    # Integer linear objective, simultaneous opposite faces; no pairwise rounding.
    from scipy.optimize import milp, Bounds, LinearConstraint
    import numpy as np
    ids=sorted(z['x']);ind={i:k for k,i in enumerate(ids)}
    W={e['id']:e['Wf'] for e in edges};groups=sorted(z['by'])
    n=len(ids)+2*len(groups);rows=[];rhs=[];cost=np.zeros(n)
    hi=[z['width']-W[i] for i in ids]+[z['width']]*(2*len(groups))
    def constraint(terms,b):
        q=np.zeros(n)
        for i,v in terms:q[i]=v
        rows.append(q);rhs.append(b)
    for a,b,d in z['links']:constraint([(ind[a],1),(ind[b],-1)],-d)
    for k,g in enumerate(groups):
        lo=len(ids)+2*k;up=lo+1;cost[lo]=-1;cost[up]=1
        for i in z['by'][g]:
            constraint([(lo,1),(ind[i],-1)],0)
            constraint([(ind[i],1),(up,-1)],-W[i])
    res=milp(cost,integrality=np.ones(n),bounds=Bounds(np.zeros(n),hi),constraints=LinearConstraint(np.array(rows),-np.inf,rhs),options={'time_limit':3})
    if res.x is None:return z
    x={i:int(round(res.x[k])) for k,i in enumerate(ids)}
    if any(x[b]<x[a]+d for a,b,d in z['links']) or any(x[i]<0 or x[i]+W[i]>z['width'] for i in ids):return z
    trunk=sum(max(x[i]+W[i] for i in vv)-min(x[i] for i in vv) for vv in z['by'].values())
    if trunk<=z['trunk']:z={**z,'x':x,'trunk':trunk,'trunk_optimal':res.status==0}
    return z

def solve(Bs,edges,profile,max_states=20000,max_final=16,reserve_mixed=False):
    # Every DFS branch feasible in group order, state bound explicit. Keep deterministic
    # best candidate set by minimum extent; do not call a truncated search exhaustive.
    opts=[list(orders(B)) for B in Bs]
    if any(not o for o in opts):raise Hold('No consecutive endpoint order in a band')
    best=[];states=0;exhausted=False
    def walk(hist,levels):
        nonlocal states,exhausted
        if states>=max_states:exhausted=True;return
        states+=1;j=len(hist)
        if j==len(Bs):
            lev=runs(hist[-1],lambda e:e['high']);z=place(hist,levels+[lev],edges,profile,reserve_mixed)
            if z:
                best.append(z);best.sort(key=lambda v:(v['width'],v['trunk'],v['order']));del best[max_final:]
            return
        for order in opts[j]:
            states+=1
            if states>=max_states:exhausted=True;return
            a=runs(hist[-1],lambda e:e['high']) if hist else ()
            b=runs(order,lambda e:e['low'])
            for lv in merge_orders(a,b):
                walk(hist+[order],levels+[lv])
                if exhausted:return
    walk([],[])
    if not best:raise Hold('V10 ordering search bound exhausted' if exhausted else 'No compatible projected interval order')
    # Align compact candidate arrangements; actual G/via closure is separately verified.
    finalists=[align(z,edges) for z in best]
    finalists.sort(key=lambda v:(v['width'],v['trunk'],v['order']))
    for i,z in enumerate(finalists):
        z.update(states=states,exhaustive=not exhausted,candidate_rank=i,band_order_counts=list(map(len,opts)))
    return finalists

def solve_side(Bs,edges,profile,kernels):
    """Alternative bank arrangement: solve each independently, then evaluate all
    physical bank orders. Common same-level rail occurrence is allowed only if
    its *actual union projection* remains disjoint from different occurrences.
    No fake rail joins or per-band offsets that cut the common island."""
    from itertools import permutations
    r=profile['rules'];b=budgets(profile);sep=r['metal_space']+r['metal_width']
    reserve_mixed=any(e['G'] in {v[k].split('@')[0] for v in edges for k in ('low','high')} for e in edges)
    if reserve_mixed:
        sep+=b['via_landing_long']+b['access_clearance']+r['metal_space']+r['metal_width']
    local={}
    for k in kernels:
        ee=[e for e in edges if e['kernel']==k['id']]
        bb=[[e for e in B if e['kernel']==k['id']] for B in Bs]
        local[k['id']]=solve([B for B in bb if B],ee,profile,reserve_mixed=reserve_mixed)[0]
    finalists=[]
    for order in permutations(sorted(local)):
        x={};shift=0
        for k in order:
            q=local[k];x.update({i:v+shift for i,v in q['x'].items()});shift+=q['width']+sep
        hist=[sorted(B,key=lambda e:x[e['id']]) for B in Bs]
        inc=defaultdict(list)
        for e in edges:
            for f,l in (('low',e['band']),('high',e['band']+1)):inc[(l,e[f])].append((x[e['id']],x[e['id']]+e['Wf']))
        levels=[];ok=True;trunk=0
        for l in range(len(Bs)+1):
            rr=sorted((min(x for x,X in q),max(X for x,X in q),n) for (level,n),q in inc.items() if level==l)
            if any(a[1]+sep>c[0] for a,c in zip(rr,rr[1:])):ok=False;break
            levels.append([z[2] for z in rr]);trunk+=sum(X-x for x,X,n in rr)
        if ok:finalists.append(dict(x=x,width=shift-sep,trunk=trunk,slot_count=max(map(len,hist)),order=[[e['id'] for e in B] for B in hist],levels=levels,bank_order=list(order),states=sum(q['states'] for q in local.values()),exhaustive=all(q['exhaustive'] for q in local.values()),trunk_optimal=False))
    if not finalists:raise Hold('No legal separate-bank occurrence projection; try stacked')
    finalists.sort(key=lambda v:(v['width'],v['trunk'],v['bank_order']))
    for i,z in enumerate(finalists):z['candidate_rank']=i
    return finalists
