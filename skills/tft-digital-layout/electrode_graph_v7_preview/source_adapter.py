"""Adapter: independently verify a V3/graph source GDS + contract, then extract literal source graph.
Does not infer devices from arbitrary polygons or guess circuit topology.
"""
import argparse,hashlib,json
from pathlib import Path
from packer import load,savej,Hold
from verify3 import verify
from verify_graph import independent
def extract(gds,contract,ports,root,name,out):
    g=Path(gds);c=Path(contract);src=load(c);ports=load(ports)
    if not isinstance(ports,list):raise Hold('Provide explicit requested physical port net IDs')
    checker=independent if 'geometry_plan' in src else verify
    for be in ('native','klayout'):
        q=checker(g,src,be)
        if q['status']!='PASS':raise Hold('Source GDS/contract failed actual verification '+be)
    ds=src.get('source_devices',src['devices']);aliases=src.get('physical_end_aliases',{})
    d=[{k:z[k] for k in ('name','D','G','S','W_drawn','L_drawn','NF')} for z in ds]
    q=dict(name=name,root=root,devices=d,physical_end_aliases=aliases,ports=ports,source_provenance={'gds_sha256':hashlib.sha256(g.read_bytes()).hexdigest(),'contract_sha256':hashlib.sha256(c.read_bytes()).hexdigest(),'note':'literal verified source extracted; new placement re-generated from source graph'})
    p=Path(out)
    if p.exists():raise FileExistsError('preserve existing output')
    savej(p,q);return p
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--gds',required=True);a.add_argument('--contract',required=True);a.add_argument('--ports',required=True);a.add_argument('--root',required=True);a.add_argument('--name',required=True);a.add_argument('--out',required=True);q=a.parse_args()
 try:print(extract(q.gds,q.contract,q.ports,q.root,q.name,q.out))
 except (Hold,ValueError,KeyError,FileExistsError) as ex:print('HOLD',str(ex));raise SystemExit(2)
