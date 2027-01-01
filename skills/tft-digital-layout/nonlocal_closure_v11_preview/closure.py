"""Bounded physical component closure. No abstract net joins; every extension and cut checked."""
from collections import defaultdict
from itertools import combinations,product
from heapq import heappush,heappop
from process_profile import Hold
from verify3 import gap,overlap,intervals,fully,merged,touch,UF
from packer import _linebox,_landing_geometry,band

def scan_channels(P, additions):
    """Extract actual merged SD/G gaps before committing a lower-layer candidate."""
    rr={l:[q['box'] for q in P.route if q['layer']==l]+[q for ll,q in additions if ll==l] for l in ('SD','G')}
    expected={(z['axis'],tuple(z['box'])) for z in P.ch}
    actual=set()
    for axis in ('X','Y'):
        ss=intervals(rr['SD'],axis);gg=intervals(rr['G'],axis);groups=defaultdict(list)
        for x,runs in ss.items():
            for a,b in zip(runs,runs[1:]):
                lo,hi=a[1],b[0]
                if fully(gg.get(x,[]),lo,hi):groups[(lo,hi)].append((x,x+1))
        for (lo,hi),rs in groups.items():
            for x,X in merged(rs):actual.add((axis,(x,lo,X,hi) if axis=='Y' else (lo,x,hi,X)))
    return actual==expected

def clean_runs(P, additions):
    r=P.r;m=r['metal_width'];s=r['metal_space']
    exp=[z['box'] for z in P.ch]
    for l in set(a for a,b in additions):
        rr=[z['box'] for z in P.route if z['layer']==l]+[q for a,q in additions if a==l]
        for axis in ('X','Y'):
            for x,rs in intervals(rr,axis).items():
                if any(b-a<m for a,b in rs):return False
                for a,b in zip(rs,rs[1:]):
                    lo,hi=a[1],b[0]
                    if hi-lo>=s:continue
                    if l=='SD' and axis=='Y' and any(z[1]==lo and z[3]==hi and z[0]<=x<z[2] for z in exp):continue
                    return False
    return True

def sites(P,net,item):
    r=P.r;b=P.b;m=r['metal_width'];s=r['metal_space'];L=b['via_landing_long'];ls=b['via_landing_short'];cl=b['access_clearance'];layer=item['layer'];other='G' if layer=='SD' else 'SD'
    foreign=[q['box'] for q in P.route if q['layer']==layer and q['net']!=net];opp=[q['box'] for q in P.route if q['layer']==other]
    oldcuts=[q['box'] for q in P.sh if q['layer']=='CUT'];uobs=[q['box'] for q in P.route if q['layer']=='U' and q['net']!=net]
    result=[]
    # Each item contains actual connected rectangles. SD landing starts on trunk, G on active or connected strap.
    for q in item['rects']:
        x,y,X,Y=q;cy=(y+Y)//2
        for xx in sorted({x+L//2,(x+X)//2,X-(L-L//2),x-cl-(L-L//2),X+cl+L//2,x-2*cl-L,X+2*cl+L}):
            pad,cuts=_landing_geometry(P,xx,cy)
            if xx<x: access=[pad[0],*band(cy,m)[:1],x+m,band(cy,m)[1]]
            elif xx>X:access=[X-m,band(cy,m)[0],pad[2],band(cy,m)[1]]
            else:access=_linebox((max(x+m//2,min(xx,X-m//2)),cy),(xx,cy),m)
            # Both pad and access must be attached; cuts cannot touch ANY opposite lower conductor.
            if not touch(q,access) or not touch(access,pad):continue
            if any(gap(a,z)<s for a in (pad,access) for z in foreign):continue
            if any(gap(pad,z)<s for z in uobs) or any(overlap(pad,z['box']) for z in P.ch):continue
            if any(gap(c,z)<r['via_other_clear'] for c in cuts for z in opp):continue
            if any(gap(c,z)<r['via_space'] for c in cuts for z in oldcuts):continue
            if any(gap(c,z['box'])<r['via_channel_clear']+int(r['channel_clear_strict']) for c in cuts for z in P.ch):continue
            # Addition must not invalidate a previously installed opposite lower cut.
            if any(a['lower']==other and gap(c,z)<r['via_other_clear'] for a in P.links for c in a['cuts'] for z in (pad,access)):continue
            if not scan_channels(P,[(layer,pad),(layer,access)]) or not clean_runs(P,[(layer,pad),(layer,access)]):continue
            v=dict(layer=layer,point=[xx,cy],pad=pad,cuts=cuts,access=access,source=item['id'],cost=max(access[2]-access[0],access[3]-access[1]))
            if all(v['point']!=a['point'] for a in result):result.append(v)
    return sorted(result,key=lambda v:(v['cost'],v['point']))[:16]

def upath(P,net,a,b,pads):
    """Visibility-grid rectilinear router. Nodes constrained by actual channel/U obstacle edges."""
    m=P.r['metal_width'];s=P.r['metal_space'];lo=m//2;hi=m-lo
    obst=[(z['box'],0) for z in P.ch]+[(z['box'],s) for z in P.route if z['layer']=='U' and z['net']!=net]
    def legal(q):return all((gap(q,o)>=c if c else not overlap(q,o)) for o,c in obst)
    start=tuple(a);end=tuple(b)
    def poly(points):
        if any(x==y for x,y in zip(points,points[1:])):points=[x for i,x in enumerate(points) if i==0 or x!=points[i-1]]
        boxes=[_linebox(x,y,m) for x,y in zip(points,points[1:])]
        if boxes and all(legal(q) for q in boxes) and clean_runs(P,[('U',q) for q in boxes+pads]):return sum(abs(x[0]-y[0])+abs(x[1]-y[1]) for x,y in zip(points,points[1:])),boxes
        return None
    xs={start[0],end[0]};ys={start[1],end[1]}
    for (x,y,X,Y),c in obst:
        xs.update((x-c-hi,X+c+lo));ys.update((y-c-hi,Y+c+lo))
    # first short one/two-bend paths, then bounded grid if necessary
    options=[poly([start,(start[0],end[1]),end]),poly([start,(end[0],start[1]),end])]
    options += [poly([start,(x,start[1]),(x,end[1]),end]) for x in xs]
    options += [poly([start,(start[0],y),(end[0],y),end]) for y in ys]
    vv=[x for x in options if x]
    if vv:return min(vv,key=lambda q:(q[0],len(q[1])))
    return None

def emit(P,net,sites,boxes):
    for v in sites:
        l=v['layer']
        for ll,q,k in [(l,v['access'],'closure_access'),(l,v['pad'],'closure_lower_landing'),('U',v['pad'],'closure_U_landing')]:P.netrect(ll,q,net,k)
        for c in v['cuts']:P.rect('CUT',c)
        P.anchor(net,l,v['point'],'closure_'+l);P.anchor(net,'U',v['point'],'closure_U')
        P.links.append(dict(net=net,lower=l,upper='U',cuts=v['cuts'],lower_point=v['point'],upper_point=v['point']))
    for q in boxes:P.netrect('U',q,net,'closure_U_route')

def compatible(P,a,b):
    r=P.r
    if any(gap(c,z)<r['via_space'] for c in a['cuts'] for z in b['cuts']):return False
    if a['layer']!=b['layer']:
        if any(gap(c,z)<r['via_other_clear'] for v,w in ((a,b),(b,a)) for c in v['cuts'] for z in (w['pad'],w['access'])):return False
    add=[(z['layer'],q) for z in (a,b) for q in (z['pad'],z['access'])];return scan_channels(P,add) and clean_runs(P,add)

def close(P,islands,ge):
    items=defaultdict(list)
    for id,z in islands.items():items[z['net']].append(dict(id=id,layer='SD',rects=[z['trunk']],center=z['anchor']))
    for net,ee in ge.items():
        rr=P.gshape[net];u=UF(range(len(rr)))
        for i,j in combinations(range(len(rr)),2):
            if touch(rr[i],rr[j]):u.join(i,j)
        groups=defaultdict(list)
        for i,q in enumerate(rr):groups[u.root(i)].append(q)
        for k,qq in groups.items():
            items[net].append(dict(id='G'+str(k),layer='G',rects=qq,center=[(qq[0][0]+qq[0][2])//2,(qq[0][1]+qq[0][3])//2]))
    records=[]
    # Mixed closure first, nearest per component. Each newly joined component can reuse its real site.
    for net,vv in sorted(items.items(),key=lambda kv:(-len(set(v['layer'] for v in kv[1])),-len(kv[1]),kv[0])):
        if len(vv)<2:continue
        connected=[vv[0]];pending=vv[1:];existing={}
        while pending:
            best=None
            for a,b in product(connected,pending):
                aa=[existing[a['id']]] if a['id'] in existing else sites(P,net,a)
                bb=sites(P,net,b)
                for c,d in product(aa,bb):
                    if a['id'] not in existing and not compatible(P,c,d):continue
                    p=upath(P,net,c['point'],d['point'],[d['pad']] if a['id'] in existing else [c['pad'],d['pad']])
                    if p is None:continue
                    score=p[0]+d['cost']+(0 if a['id'] in existing else c['cost'])
                    if best is None or score<best[0]:best=(score,a,b,c,d,p)
            if best is None:raise Hold('V11 no legal closure for '+net+' remaining '+str([z['id'] for z in pending]))
            score,a,b,c,d,p=best;fresh=[d] if a['id'] in existing else [c,d]
            emit(P,net,fresh,p[1]);existing[a['id']]=c;existing[b['id']]=d
            records.append(dict(net=net,from_occurrence=a['id'],to_occurrence=b['id'],from_layer=a['layer'],to_layer=b['layer'],sites=fresh,route_boxes=p[1],route_span_um=p[0],score=score))
            connected.append(b);pending.remove(b)
    return records
