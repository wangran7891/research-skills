from pathlib import Path
from island_packer import *
from verify_graph import independent
from stream import write
from regression9 import plot
import argparse,copy,hashlib
def run(out):
 out=Path(out);out.mkdir(parents=True,exist_ok=False)
 results={};summary={'actual':{},'hold':{},'negative':{},'same_source':{}}
 def actual(tag,spec,prof,pol,rank=0,optional=False):
  s=load('fixtures/'+spec+'.json');P=load('fixtures/'+prof+'.json');s['name']=tag.upper()[:32]
  try:
   p=generate(s,P,pol,rank);D=out/tag;g,c=p.save(D,'klayout',.001);co=load(c);a=independent(g,c,'native');b=independent(g,c,'klayout');eq=canonical(read(g,P['layers'],'native',.001)[1])==canonical(read(g,P['layers'],'klayout',.001)[1])==canonical(p.sh)
   ok=a['status']==b['status']=='PASS' and eq
   savej(D/'native.report.json',a);savej(D/'klayout.report.json',b)
   if ok:plot(g,co,D/'actual.svg',b)
   summary['actual'][tag]={'pass':ok,'native':a['errors'],'klayout':b['errors'],'equal_physical_boxes':eq,'metrics':a['metrics'],'placement':co.get('variable_placement')}
   results[tag]=(g,c,co)
   print(tag,ok,a['errors'],a['metrics'].get('bbox'),flush=True)
   assert ok or optional
  except Hold as e:
   summary['hold'][tag]={'reason':str(e),'optional':optional};print(tag,'HOLD',e,flush=True)
   assert optional
 for tag,spec,prof,pol,rank,opt in [
   ('branch7_exact','branch7','variable_profile','exact_stacked',0,False),
   ('branch7_fixed','branch7','variable_profile','stacked',0,False),
   ('branch8_exact','branch8','variable_profile','exact_stacked',0,False),
   ('branch8_fixed','branch8','variable_profile','stacked',0,True),
   ('opposing_stack','opposing_branches','variable_profile','exact_stacked',0,False),
   ('opposing_side','opposing_branches','variable_profile','exact_side_by_side',0,False),
   ('opposing_side_reverse','opposing_branches','variable_profile','exact_side_by_side',1,False),
   ('v9_mixed_exact','mixed_stage12','mixed_profile','exact_stacked',0,True),
   ('v9_mixed_fixed','mixed_stage12','mixed_profile','stacked',0,False),
   ('v9_nflist_exact','mixed_per_finger','mixed_parity_profile','exact_stacked',0,True),
   ('v9_nflist_fixed','mixed_per_finger','mixed_parity_profile','stacked',0,False),
   ('v9_uniform40_fixed','bound40_nf64','neutral_profile','stacked',0,False),
 ]:actual(tag,spec,prof,pol,rank,opt)
 for t,u in [('branch7_exact','branch7_fixed'),('opposing_stack','opposing_side'),('opposing_side','opposing_side_reverse'),('v9_mixed_exact','v9_mixed_fixed'),('v9_nflist_exact','v9_nflist_fixed')]:
  if t not in results or u not in results:continue
  A,B=results[t][2],results[u][2];same=all(A[k]==B[k] for k in ('source_devices','devices','profile','ports_requested'));assert same
  summary['same_source'][t+'/'+u]=same
 D=out/'negative';D.mkdir()
 def neg(name,base,mut,expected):
  g,c,co=results[base];_,s=read(g,co['profile']['layers'],'native',co['gds_dbu_um']);cc=copy.deepcopy(co);cc['name']=name.upper()[:32];s=mut(copy.deepcopy(s),cc);g=D/(name+'.gds');c=D/(name+'.json');write(g,cc['name'],s,cc['profile']['layers'],'native',cc['gds_dbu_um']);savej(c,cc)
  a=independent(g,c);b=independent(g,c,'klayout');ok=all(q['status']=='FAIL' and any(expected in z for z in q['errors']) for q in (a,b));assert ok,(name,a['errors'],b['errors']);summary['negative'][name]={'pass':ok,'expected':expected,'native':a['errors'],'klayout':b['errors']};savej(D/(name+'.native.json'),a);savej(D/(name+'.klayout.json'),b);print(name,ok,flush=True)
 def wrongL(s,c):
  e=c['edge_assignment'][0];q=next(z['box'] for z in c['electrode_occurrences'][e['low']]['contacts'] if z['finger']==e['id'] and z['face']=='top');s.remove(dict(layer='SD',box=q));s.append(dict(layer='SD',box=[q[0],q[1],q[2],q[3]-1]));return s
 def phantom(s,c):
  vv=list(c['electrode_occurrences'].values())
  for a,b in combinations(vv,2):
   if a['level']!=b['level'] or a['net']==b['net']:continue
   A,B=sorted((a['trunk'],b['trunk']),key=lambda q:q[0]);x,X=A[2],B[0];y,Y=max(A[1],B[1]),min(A[3],B[3])
   if X-x>=6 and Y-y>=4:
    c['anchors'].append(dict(net='PHANTOM',layer='G',point=[x,y+1],role='extra_gate'));return s+[dict(layer='G',box=[x-2,y,X+2,y+4])]
  raise RuntimeError('No phantom witness gap')
 def blocked(s,c):
  q=c['repeated_SD_joins'][0]['sites'][0]['cuts'][0];m=c['profile']['rules']['metal_width'];b=[q[0]-m,q[1]-m,q[0],q[1]];c['anchors'].append(dict(net='BLOCK',layer='G',point=[b[0]+1,b[1]+1],role='obstacle'));return s+[dict(layer='G',box=b)]
 def openrail(s,c):
  s.remove(dict(layer='U',box=c['repeated_SD_joins'][0]['route_box']));return s
 def missing_pin(s,c):
  net=c['ports_requested'][0];c['pins']=[q for q in c['pins'] if q['net']!=net];return s
 neg('misdrawn_L','branch7_exact',wrongL,'channel_geometry_mismatch')
 neg('phantom_X','branch7_exact',phantom,'channel_geometry_mismatch')
 neg('U_over_channel','branch7_exact',lambda s,c:s+[dict(layer='U',box=c['channels'][0]['box'])],'U_over_channel')
 neg('blocked_via','opposing_stack',blocked,'cut_to_other_conductor')
 neg('opened_rail','opposing_stack',openrail,'open_net:')
 neg('missing_port','branch7_exact',missing_pin,'requested_physical_port_missing')
 def wrong_width(s,c):
  c['edge_assignment'][0]['Wf']+=c['profile']['rules']['W_grid'];return s
 neg('false_finger_width','branch7_exact',wrong_width,'v10_source_finger_identity')
 # Source-domain nonplanarity: K2,2 in one band does not permit both endpoint groups consecutive.
 # root R connects two nodes A/B, then complete bipartite A/B-to-C/D.
 s=dict(name='NONPLANAR',devices=[],kernels=[],ports=[])
 for i,(a,b) in enumerate([('R','A'),('R','B'),('A','C'),('A','D'),('B','C'),('B','D')]):
  s['devices'].append(dict(name='X'+str(i),D=b,S=a,G='G'+str(i),W_drawn=12,L_drawn=3,NF=1))
 s['kernels']=[dict(id='k',root='R',orientation='up',devices=[q['name'] for q in s['devices']])]
 savej(out/'nonplanar.json',s)
 try:generate(s,load('fixtures/variable_profile.json'),'exact_stacked');raise RuntimeError('Invalid planar graph was accepted')
 except Hold as e:summary['hold']['nonconsecutive_K22']={'reason':str(e),'optional':False}
 savej(out/'summary.json',summary)
 print('DONE',len(summary['actual']),len(summary['negative']),len(summary['hold']),flush=True)
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--out',required=True);run(a.parse_args().out)
