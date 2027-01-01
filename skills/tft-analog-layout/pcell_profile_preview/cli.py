"""Explicit profile JSON plus primitive request JSON."""
from pathlib import Path
import argparse,json
from process_profile import validate,Hold
from primitives import tft,parallel,series,diff_pair,mirror,x_rail_panel,logic3,facing_rows
from verify3 import verify
def load(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))
def build(spec,profile):
    s=dict(spec);kind=s.pop('kind');f={'single':tft,'interdigitated':tft,'parallel':parallel,'series':series,'diff_pair':diff_pair,'mirror':mirror,'rail_panel':x_rail_panel,'logic3':logic3,'facing_rows':facing_rows}.get(kind)
    if not f:raise Hold('Unsupported primitive')
    return f(profile=validate(profile),**s)
if __name__=='__main__':
    a=argparse.ArgumentParser();sub=a.add_subparsers(dest='cmd',required=True)
    b=sub.add_parser('build');b.add_argument('--profile',required=True);b.add_argument('--spec',required=True);b.add_argument('--out',required=True);b.add_argument('--backend',choices=['auto','native','klayout'],default='auto');b.add_argument('--dbu',type=float,choices=[1,.001],default=.001)
    v=sub.add_parser('verify');v.add_argument('gds');v.add_argument('contract');v.add_argument('--backend',choices=['native','klayout'],default='native')
    n=a.parse_args()
    try:
        if n.cmd=='build':
            p=build(load(n.spec),load(n.profile));g,c=p.save(n.out,n.backend,n.dbu);res=verify(g,c);Path(n.out,p.name+'.report.json').write_text(json.dumps(res,indent=2))
        else:res=verify(n.gds,n.contract,n.backend)
    except (Hold,ValueError,KeyError,TypeError,FileExistsError) as ex:res={'status':'HOLD','reason':str(ex)}
    print(json.dumps(res,indent=2));raise SystemExit(0 if res['status']=='PASS' else 2)
