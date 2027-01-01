"""Portable JSON build/verify command line. No absolute paths, no data or network dependencies."""
from argparse import ArgumentParser
from pathlib import Path
import json
from pcell import *
from verify import verify
from placement import logic3,logic3_inv,logic3_nand,facing_rows,multifinger_mirror

def load(path):return json.loads(Path(path).read_text())
def build(s):
    s=dict(s);kind=s.pop('kind');
    fn={'single':tft,'interdigitated':tft,'series':series,'parallel':parallel,'diff_pair':diff_pair,'mirror':mirror,'logic_cell':None,'logic3':logic3,'logic3_inv':logic3_inv,'logic3_nand':logic3_nand,'multifinger_mirror':multifinger_mirror}.get(kind)
    if kind=='facing_rows':
        return facing_rows(s['name'],build(s['left']),build(s['right']))
    if kind=='logic_cell':
        s['kind']=s.pop('logic_kind');fn=logic_cell
    if not fn:raise Hold('Unknown primitive kind')
    return fn(**s)

def main():
    a=ArgumentParser();sub=a.add_subparsers(dest='cmd',required=True)
    b=sub.add_parser('build');b.add_argument('spec');b.add_argument('--out',required=True);b.add_argument('--backend',choices=['auto','native','klayout'],default='auto');b.add_argument('--dbu',type=float,choices=[1,.001],default=.001)
    v=sub.add_parser('verify');v.add_argument('gds');v.add_argument('contract');v.add_argument('--backend',choices=['native','klayout'],default='native')
    x=a.parse_args()
    try:
        if x.cmd=='build':
            p=build(load(x.spec));g,c=p.save(x.out,x.backend,x.dbu);r=verify(g,c);Path(x.out,p.name+'.report.json').write_text(json.dumps(r,indent=2))
        else:r=verify(x.gds,x.contract,x.backend)
        print(json.dumps(r,indent=2));return int(r['status']!='PASS')
    except (Hold,KeyError,TypeError,ValueError,FileExistsError) as e:
        print(json.dumps({'status':'HOLD','reason':str(e)},indent=2));return 2
if __name__=='__main__':raise SystemExit(main())
