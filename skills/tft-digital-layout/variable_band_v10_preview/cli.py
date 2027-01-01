from argparse import ArgumentParser
from pathlib import Path
import json
from island_packer import generate,Hold,load
from verify_graph import independent
if __name__=='__main__':
 a=ArgumentParser();sub=a.add_subparsers(dest='cmd',required=True);b=sub.add_parser('build');b.add_argument('--spec',required=True);b.add_argument('--profile',required=True);b.add_argument('--out',required=True);b.add_argument('--policy',choices=['stacked','side_by_side','side_grouped','exact_stacked','exact_side_by_side'],default='exact_stacked');b.add_argument('--dbu',type=float,choices=[1,.001],default=.001);b.add_argument('--backend',choices=['native','klayout','auto'],default='auto')
 b.add_argument('--candidate-rank',type=int,default=0)
 v=sub.add_parser('verify');v.add_argument('gds');v.add_argument('contract');v.add_argument('--backend',choices=['native','klayout'],default='native');z=a.parse_args()
 try:
  if z.cmd=='build':
   p=generate(load(z.spec),load(z.profile),z.policy,z.candidate_rank);g,c=p.save(z.out,z.backend,z.dbu);n=independent(g,c,'native');k=independent(g,c,'klayout');Path(z.out,'native.report.json').write_text(json.dumps(n,indent=2));Path(z.out,'klayout.report.json').write_text(json.dumps(k,indent=2));r={'status':'PASS' if n['status']==k['status']=='PASS' else 'FAIL','native':n,'klayout':k}
  else:r=independent(z.gds,z.contract,z.backend)
 except (Hold,ValueError,KeyError,FileExistsError) as ex:r={'status':'HOLD','reason':str(ex)}
 print(json.dumps(r,indent=2));raise SystemExit(0 if r['status']=='PASS' else 2)
