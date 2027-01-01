"""Independent flat-GDS geometry reader, no import of the allocator."""
import argparse, collections, itertools, json
from pathlib import Path
import klayout.db as k
def check(d,path):
    p=d['profile']; err=[]; L=k.Layout(); L.read(str(path)); top=L.top_cell()
    if abs(L.dbu-p['dbu'])>1e-12: err.append('DBU')
    nodes=[]; cuts=[]
    if top.child_cells(): err.append('hierarchy outside flat scope')
    if any([L.get_info(idx).layer,L.get_info(idx).datatype] not in p['layers'].values() for idx in L.layer_indexes()): err.append('unknown layer')
    for name,ly in p['layers'].items():
        idx=L.find_layer(*ly)
        if idx is None: continue
        for sh in top.shapes(idx).each():
            if not sh.is_box(): err.append('nonrectangle'); continue
            r=sh.box
            (cuts if name.startswith('CUT_') else nodes).append((name,r))
    n=len(nodes); parent=list(range(n))
    def root(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]]; i=parent[i]
        return i
    def join(i,j): parent[root(i)]=root(j)
    def dist(a,b): return max(a.left-b.right,b.left-a.right,a.bottom-b.top,b.bottom-a.top)
    def encl(r,c,e): return r.left<=c.left-e and r.right>=c.right+e and r.bottom<=c.bottom-e and r.top>=c.top+e
    for i,(l,a) in enumerate(nodes):
        if min(a.width(),a.height())<p['width']: err.append('metal width')
        for j,(m,b) in enumerate(nodes[:i]):
            if l==m and dist(a,b)<=0: join(i,j)
    cut_pairs=[]
    for l,c in cuts:
        if c.width()!=p['cut'] or c.height()!=p['cut']: err.append('cut size')
        a=[i for i,(m,r) in enumerate(nodes) if m==l[4:] and encl(r,c,p['enclosure'])]
        b=[i for i,(m,r) in enumerate(nodes) if m=='U' and encl(r,c,p['enclosure'])]
        if not a or not b: err.append('cut enclosure'); continue
        join(a[0],b[0]); cut_pairs.append((l,c,a[0],b[0]))
    for (l,a),(m,b) in itertools.combinations(cuts,2):
        if dist(a,b)<p['cut_space']: err.append('cut spacing')
    labels=collections.defaultdict(set); src_positions=[]
    for q in d['source']:
        box=k.Box(*q['box']); matches=[i for i,(l,r) in enumerate(nodes) if l==q['layer'] and r==box]
        if not matches: err.append('missing source rectangle '+q['net']); continue
        labels[root(matches[0])].add(q['net']); src_positions.append(matches[0])
    for i in range(n):
        if not labels[root(i)]: err.append('unseeded conductor')
        if len(labels[root(i)])>1: err.append('short '+','.join(sorted(labels[root(i)])))
    for name in {q['net'] for q in d['source']}:
        if sum(name in x for x in labels.values())!=1: err.append('open '+name)
    for i,(l,a) in enumerate(nodes):
        for j,(m,b) in enumerate(nodes[:i]):
            if l==m and root(i)!=root(j) and dist(a,b)<p['space']:
                # Only exact source-registered SD channel gaps are accepted.
                if l=='SD':
                    aa=[a.left,a.bottom,a.right,a.top]; bb=[b.left,b.bottom,b.right,b.top]
                    legal=False
                    for axis in (0,1):
                        e,f=sorted([aa,bb],key=lambda x:x[axis]); z=1-axis
                        gap=[0]*4; gap[axis]=e[axis+2]; gap[axis+2]=f[axis]; gap[z]=max(e[z],f[z]); gap[z+2]=min(e[z+2],f[z+2]);
                        if gap in d['channels']: legal=True
                    if legal: continue
                err.append('foreign metal spacing')
    for l,c,i,j in cut_pairs:
        for z,(m,r) in enumerate(nodes):
            if m in (l[4:],'U') and root(z)!=root(i) and dist(c,r)<p['via_clear']: err.append('foreign via clearance')
    # Independently enumerate actual symmetric face gaps intersecting real G rectangles.
    sd=[r for l,r in nodes if l=='SD']; gates=[r for l,r in nodes if l=='G']
    observed=set()
    for a,b in itertools.combinations(sd,2):
        for axis in [0,1]:
            aa=[a.left,a.bottom,a.right,a.top]; bb=[b.left,b.bottom,b.right,b.top]
            e,f=sorted([aa,bb],key=lambda x:x[axis]); z=1-axis
            lo=max(e[z],f[z]); hi=min(e[z+2],f[z+2]); length=f[axis]-e[axis+2]
            if 0<length<=p['channel_max'] and lo<hi:
                t=[0]*4; t[axis]=e[axis+2]; t[axis+2]=f[axis]; t[z]=lo; t[z+2]=hi
                b0=k.Box(*t)
                if any((b0&g).area()>0 for g in gates): observed.add(tuple(t))
    if observed!={tuple(c) for c in d['channels']}: err.append('gate controlled gap set')
    for l,r in nodes:
        if l=='U' and any((r&k.Box(*ch)).area()>0 for ch in d['channels']): err.append('U above real channel')
    # The two-group exact witness must derive from actual cuts, not allocator assignment.
    actual=collections.Counter((l,c.center().x,c.center().y) for l,c in cuts)
    remaining=actual.copy(); stride=p['cut']+p['cut_space']
    for q in d['pins']:
        choices=[]
        for x,y in q['landings']:
            keys=[('CUT_'+q['layer'],x-stride//2,y),('CUT_'+q['layer'],x+stride//2,y)]
            if all(remaining[z]>0 for z in keys): choices.append(keys)
        if len(choices)!=1: err.append('missing/ambiguous two-cut group '+q['net']); continue
        for z in choices[0]: remaining[z]-=1
    if any(remaining.values()): err.append('extra/unmatched cuts')
    # Physical extent and metal union area from GDS.
    U=k.Region()
    for q,r in nodes:
        if q=='U': U.insert(r)
    U.merge()
    return dict(status='PASS' if not err else 'FAIL',errors=dict(collections.Counter(err)),rectangles=n,cuts=len(cuts),components=len(labels),U_union_area=U.area(),bbox=[top.bbox().left,top.bbox().bottom,top.bbox().right,top.bbox().top],bbox_area=top.bbox().area(),registered_gaps=len(observed))
if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('source'); ap.add_argument('gds'); ap.add_argument('out'); a=ap.parse_args()
    d=json.loads(Path(a.source).read_text()); report=check(d,a.gds); Path(a.out).write_text(json.dumps(report,indent=2)); print(json.dumps(report))
