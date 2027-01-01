from argparse import ArgumentParser
from pathlib import Path
import json
from router import assemble,independent,savej,Hold
if __name__=='__main__':
 a=ArgumentParser();sub=a.add_subparsers(dest='cmd',required=True)
 b=sub.add_parser('build');b.add_argument('--spec',required=True);b.add_argument('--out',required=True);b.add_argument('--rows',type=int,choices=[1,2],required=True);b.add_argument('--order',choices=['signals_first','power_first','fanout_first','power_fanout'],default='signals_first');b.add_argument('--candidate',type=int,default=0);b.add_argument('--strategy',choices=['auto','astar','structured'],default='auto')
 v=sub.add_parser('verify');v.add_argument('gds');v.add_argument('contract');v.add_argument('--backend',choices=['native','klayout'],default='native')
 q=a.parse_args()
 try:
  if q.cmd=='build':
   g,c=assemble(q.spec,q.out,q.rows,q.order,q.candidate,q.strategy);n=independent(g,c,'native');k=independent(g,c,'klayout');savej(Path(q.out)/'native.report.json',n);savej(Path(q.out)/'klayout.report.json',k);res={'status':'PASS' if n['status']==k['status']=='PASS' else 'FAIL','native':n,'klayout':k}
  else:res=independent(q.gds,q.contract,q.backend)
 except (Hold,ValueError,TypeError,KeyError,FileExistsError) as e:res={'status':'HOLD','reason':str(e)}
 print(json.dumps(res,indent=2));raise SystemExit(0 if res['status']=='PASS' else 2)
