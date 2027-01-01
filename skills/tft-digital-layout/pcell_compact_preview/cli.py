from argparse import ArgumentParser
from pathlib import Path
import json
from compact import compact_inv,compact_nand,compact_logic3,compact_facing
from pcell import Hold
from verify import verify
def build(d):
    d=dict(d);kind=d.pop('kind')
    if kind=='facing':return compact_facing(d['name'],build(d['left']),build(d['right']))
    f={'inv':compact_inv,'nand':compact_nand,'logic3':compact_logic3}.get(kind)
    if f is None:raise Hold('Unsupported compact topology')
    return f(**d)
if __name__=='__main__':
 a=ArgumentParser();sub=a.add_subparsers(dest='cmd',required=True)
 b=sub.add_parser('build');b.add_argument('--spec',required=True);b.add_argument('--out',required=True);b.add_argument('--dbu',type=float,choices=[1,.001],default=.001);b.add_argument('--backend',choices=['native','klayout','auto'],default='auto')
 v=sub.add_parser('verify');v.add_argument('gds');v.add_argument('contract');v.add_argument('--backend',choices=['native','klayout'],default='native')
 z=a.parse_args()
 try:
  if z.cmd=='build':
   p=build(json.loads(Path(z.spec).read_text(encoding='utf-8-sig')));g,c=p.save(z.out,z.backend,z.dbu);res=verify(g,c);Path(z.out,p.name+'.report.json').write_text(json.dumps(res,indent=2))
  else:res=verify(z.gds,z.contract,z.backend)
 except (ValueError,Hold,KeyError,TypeError,FileExistsError) as ex:res={'status':'HOLD','reason':str(ex)}
 print(json.dumps(res,indent=2));raise SystemExit(0 if res['status']=='PASS' else 2)
