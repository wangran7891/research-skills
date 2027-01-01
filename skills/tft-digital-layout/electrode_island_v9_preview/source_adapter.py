"""Actual source GDS+contract extraction into literal graph and explicitly supplied kernels."""
from pathlib import Path
import argparse,hashlib
from island_packer import load,savej,Hold
from verify3 import verify
from verify_graph import independent
def run(gds,contract,kernels,ports,name,out):
 g=Path(gds);c=Path(contract);src=load(c);K=load(kernels);P=load(ports)
 if not isinstance(K,list) or not isinstance(P,list):raise Hold('Supply exact source device IDs in kernels and explicit ports')
 checker=independent if 'geometry_plan' in src else verify
 for b in ('native','klayout'):
  if checker(g,src,b)['status']!='PASS':raise Hold('Source GDS failed actual verification '+b)
 d=src.get('source_devices',src['devices']);q=dict(name=name,devices=[{k:v[k] for k in ('name','D','G','S','W_drawn','L_drawn','NF')} for v in d],physical_end_aliases=src.get('physical_end_aliases',{}),kernels=K,ports=P,source_provenance={'gds_sha256':hashlib.sha256(g.read_bytes()).hexdigest(),'contract_sha256':hashlib.sha256(c.read_bytes()).hexdigest()})
 out=Path(out)
 if out.exists():raise FileExistsError('preserve existing source')
 savej(out,q);return out
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--gds',required=True);a.add_argument('--contract',required=True);a.add_argument('--kernels',required=True);a.add_argument('--ports',required=True);a.add_argument('--name',required=True);a.add_argument('--out',required=True);z=a.parse_args()
 try:print(run(z.gds,z.contract,z.kernels,z.ports,z.name,z.out))
 except (Hold,ValueError,KeyError,FileExistsError) as e:print('HOLD',e);raise SystemExit(2)
