import json,random,itertools,collections
from pathlib import Path
import klayout.db as k
from packer import exact_intervals,write_gds,solve
from independent import check
D=Path('evidence'); d=json.loads(Path('fixtures/varied.json').read_text()); b=json.loads(Path('fixtures/blocked.json').read_text())
out={}
for kind in ('short','missing_cut','over_channel','phantom_gap'):
    L=k.Layout(); L.read(str(D/'packed/layout.gds')); t=L.top_cell()
    def insert(layer,coords): t.shapes(L.layer(*d['profile']['layers'][layer])).insert(k.Box(*coords))
    if kind=='short': insert('U',[175,135,183,174])
    if kind=='missing_cut': next(t.shapes(L.layer(*d['profile']['layers']['CUT_SD'])).each()).delete()
    if kind=='over_channel': insert('U',[1495,212,1503,233])
    if kind=='phantom_gap':
        insert('SD',[1410,205,1426,217]); insert('SD',[1410,221,1426,233]); insert('G',[1408,213,1428,225])
    f=D/(kind+'.gds'); L.write(str(f)); report=check(d,f)
    assert report['status']=='FAIL'
    (D/(kind+'.json')).write_text(json.dumps(report,indent=2)); out[kind]=report['errors']
write_gds(b,b['source'],D/'blocked/source_only.gds')
report=check(b,D/'blocked/source_only.gds')
assert report['status']=='FAIL'; (D/'blocked/source_only_readback.json').write_text(json.dumps(report,indent=2))
assert solve(b,'packed')[0]['status']=='HOLD'
# Independent brute exact coloring for bounded independent random arbitrary swept intervals.
rng=random.Random(5031)
for trial in range(80):
    intervals={str(i):(a:=rng.randrange(0,25), a+rng.randrange(1,12)) for i in range(rng.randint(2,7))}
    s=rng.randint(1,4)
    def feasible(c):
        nodes=list(intervals); assign={}
        def dfs(i):
            if i==len(nodes): return True
            n=nodes[i]; x,y=intervals[n]
            for j in range(c):
                if all(j!=col or y+s<=intervals[m][0] or intervals[m][1]+s<=x for m,col in assign.items()):
                    assign[n]=j
                    if dfs(i+1): return True
                    del assign[n]
            return False
        return dfs(0)
    alloc,n=exact_intervals(intervals,s)
    assert feasible(n) and not feasible(n-1)
# profile and bounded cap changes preserved as explicit test contracts
cap=json.loads(json.dumps(d)); cap['profile']['search_cap']=1
assert solve(cap,'packed')[0]['status']=='HOLD'
for kind in ('packed','dedicated'):
    alloc=json.loads((D/kind/'allocation.json').read_text())
    r=check(d,D/kind/'layout.gds'); assert r['status']=='PASS'
    assert next(row for row in alloc['selected'] if row[0]=='DATA_Q')[2][0][0]==38
out['interval_exact_vs_brute']=80
out['bounded_search_cap_hold']=True
out['forced_landing_selection']=True
out['blocked_source_only_expected_fail']=True
(D/'regression.json').write_text(json.dumps(out,indent=2))
print(json.dumps(out))
