from island_packer import *
from verify_graph import independent
from stream import write
from pathlib import Path
import argparse,copy
def plot(g,c,out,v):
 _,sh=read(g,c['profile']['layers'],'klayout',c['gds_dbu_um']);x,y,X,Y=v['metrics']['bbox'];pad=8;cols={'SD':'#dc9232','G':'#387db9','U':'#2da780','CUT':'#171717'}
 st=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x-pad} {-Y-3*pad} {X-x+2*pad} {Y-y+4*pad}" width="900"><rect x="{x-pad}" y="{-Y-3*pad}" width="{X-x+2*pad}" height="{Y-y+4*pad}" fill="white"/><text x="{x}" y="{-Y-pad}" font-size="6" font-family="sans-serif">{c["name"]} {c["policy"]} | {v["status"]}</text>']
 for l in cols:
  for z in sh:
   if z['layer']==l:
    a,b,A,B=z['box'];st.append(f'<rect x="{a}" y="{-B}" width="{A-a}" height="{B-b}" fill="{cols[l]}" fill-opacity=".7" stroke="{cols[l]}" stroke-width=".15"/>')
 for n,i in c['electrode_occurrences'].items():
  x0,y0,X0,Y0=i['trunk'];st.append(f'<text x="{(x0+X0)/2}" y="{-i["center_y"]}" font-size="4" text-anchor="middle" font-weight="bold">{n}</text>')
 for e in c['edge_assignment']:
  a,b,A,B=e['box'];st.append(f'<rect x="{a}" y="{-B}" width="{A-a}" height="{B-b}" fill="none" stroke="#111" stroke-width=".4" stroke-dasharray="1 1"/><text x="{(a+A)/2}" y="{-B-1}" font-size="3" text-anchor="middle">L{e["L"]}</text>')
 st.append('</svg>');Path(out).write_text(''.join(st),encoding='utf-8')
def run(out,legacy=None):
 out=Path(out);out.mkdir(parents=True,exist_ok=False);s={'positive':{},'negative':{},'holds':{},'legacy_recheck':{}}
 P=load('fixtures/neutral_profile.json');Q=load('fixtures/mixed_profile.json');R=load('fixtures/mixed_parity_profile.json');results={}
 for tag,spec,profile,pol,dbu in [('mixed_stacked','mixed_stage12',Q,'stacked',.001),('mixed_side_packed','mixed_stage12',Q,'side_by_side',1),('mixed_side_grouped','mixed_stage12',Q,'side_grouped',.001),('mixed_parity_NF_alias','mixed_parity_nf_alias',R,'stacked',.001),('explicit_per_finger','mixed_per_finger',R,'stacked',1),('uniform_legacy','stage12',P,'stacked',.001),('uniform40_nf64','bound40_nf64',P,'stacked',.001)]:
  z=load('fixtures/'+spec+'.json');z['name']=tag.upper();p=generate(z,profile,pol);D=out/tag;g,c=p.save(D,'native' if dbu==1 else 'klayout',dbu);co=load(c);a=independent(g,c,'native');b=independent(g,c,'klayout');eq=canonical(read(g,profile['layers'],'native',dbu)[1])==canonical(read(g,profile['layers'],'klayout',dbu)[1])==canonical(p.sh);ok=a['status']==b['status']=='PASS' and eq
  savej(D/'native.report.json',a);savej(D/'klayout.report.json',b)
  if ok:plot(g,co,D/'actual.svg',b)
  s['positive'][tag]={'pass':ok,'native':a['errors'],'klayout':b['errors'],'equal_physical_boxes':eq,'metrics':a['metrics'],'hard':sum(z['hard'] for z in a['constraints'])};results[tag]=(g,c,co);print(tag,ok,a['errors'],a['metrics'].get('actual_drawn_L_histogram'),flush=True)
 def same(a,b):
  A=results[a][2];B=results[b][2];return A['source_devices']==B['source_devices'] and A['devices']==B['devices'] and A['profile']==B['profile'] and A['ports_requested']==B['ports_requested']
 s['same_source']={a+'/'+b:same(a,b) for a,b in [('mixed_stacked','mixed_side_packed'),('mixed_stacked','mixed_side_grouped')]};assert all(s['same_source'].values())
 D=out/'negative';D.mkdir()
 def test(name,base,fn,expect):
  g,c,co=results[base];_,sh=read(g,co['profile']['layers'],'native',co['gds_dbu_um']);cc=copy.deepcopy(co);cc['name']=name;zz=fn(copy.deepcopy(sh),cc);g=D/(name+'.gds');j=D/(name+'.json');write(g,name,zz,cc['profile']['layers'],'native',cc['gds_dbu_um']);savej(j,cc);a=independent(g,j);b=independent(g,j,'klayout');ok=all(z['status']=='FAIL' and any(expect in e for e in z['errors']) for z in (a,b));s['negative'][name]={'pass':ok,'native':a['errors'],'klayout':b['errors'],'expected':expect};savej(D/(name+'.native.json'),a);savej(D/(name+'.klayout.json'),b);print(name,ok,a['errors'],flush=True)
 def misdraw(sh,c):
  mix={z['band'] for z in c['band_plans'] if len(z['used_drawn_L'])>1};e=next(z for z in c['edge_assignment'] if z['band'] in mix and z['L']==3)
  q=next(z['box'] for z in c['electrode_occurrences'][e['low']]['contacts'] if z['finger']==e['id'] and z['face']=='top')
  old=dict(layer='SD',box=q);sh.remove(old);sh.append(dict(layer='SD',box=[q[0],q[1],q[2],q[3]-1]));return sh
 test('NEG_ACTUAL_MISDRAWN_L','mixed_stacked',misdraw,'channel_geometry_mismatch')
 def nonadjacent(sh,c):
  V=list(c['electrode_occurrences'].values())
  for a,b in combinations(V,2):
   if a['level']!=b['level'] or a['net']==b['net']:continue
   A,B=sorted((a['trunk'],b['trunk']),key=lambda q:q[0]);x=A[2];X=B[0];y=max(A[1],B[1]);Y=min(A[3],B[3])
   if X-x>=6 and Y-y>=4:
    z=[x-2,y,X+2,y+4];c['anchors'].append(dict(net='PHANTOM',layer='G',point=[x,y+1],role='extra_nonadjacent_gate'));return sh+[dict(layer='G',box=z)]
  raise RuntimeError('No nonadjacent electrode gap')
 test('NEG_NONADJACENT_PHANTOM','mixed_stacked',nonadjacent,'channel_geometry_mismatch')
 def blocked(sh,c):
  site=c['repeated_SD_joins'][0]['sites'][0];q=site['cuts'][0];m=c['profile']['rules']['metal_width'];b=[q[0]-m,q[1]-m,q[0],q[1]]
  c['anchors'].append(dict(net='BLOCKED_G',layer='G',point=[b[0]+1,b[1]+1],role='obstacle'));return sh+[dict(layer='G',box=b)]
 test('NEG_BLOCKED_VIA','mixed_stacked',blocked,'cut_to_other_conductor')
 test('NEG_U_OVER_CHANNEL','mixed_stacked',lambda sh,c:sh+[dict(layer='U',box=c['channels'][0]['box'])],'U_over_channel')
 def unjoin(sh,c):
  b=c['repeated_SD_joins'][0]['route_box'];sh.remove(dict(layer='U',box=b));return sh
 test('NEG_UNJOINED_RAIL','mixed_stacked',unjoin,'hard_constraint_failed:repeated_electrode_join')
 def order(sh,c):
  d=next(z for z in c['devices'] if isinstance(z['L_drawn'],list));d['L_drawn']=list(reversed(d['L_drawn']))
  for z in c['source_devices']:
   if z['name']==d['name']:z['L_drawn']=d['L_drawn'][:]
  for z in c['constraints']:
   if z['type']=='source_mapping':
    for e in z['source_devices']:
     if e['name']==d['name']:e['L_drawn']=d['L_drawn'][:]
  return sh
 test('NEG_FINGER_ORDER_SWAP','explicit_per_finger',order,'explicit_finger_length_identity')
 def pitch(sh,c):
  q=next(z for z in c['constraints'] if z['type']=='mixed_band_geometry');q['bands'][0]['max_drawn_L']+=2;return sh
 test('NEG_WRONG_BAND_PITCH','mixed_stacked',pitch,'hard_constraint_failed:mixed_band_geometry')
 base=load('fixtures/mixed_stage12.json')
 def change(fn):
  z=copy.deepcopy(base);fn(z);return z
 cases={
    'source_L_not_allowed':lambda:generate(change(lambda z:z['devices'][0].update(L_drawn=5)),Q),
    'allowed_L_duplicate':lambda:generate(base,{**Q,'rules':{**Q['rules'],'allowed_drawn_L':[3,3,9]}}),
    'ambiguous_scalar_and_list':lambda:generate(base,{**Q,'rules':{**Q['rules'],'L':3}}),
    'invalid_finger_list':lambda:generate(change(lambda z:z['devices'][0].update(L_drawn=[3,9],NF=1)),Q),
    'invalid_finger_value':lambda:generate(change(lambda z:z['devices'][0].update(L_drawn=[3,8],NF=2)),Q),
    'missing_kernel_device':lambda:generate(change(lambda z:z['kernels'][0]['devices'].pop()),Q)
 }
 for k,fn in cases.items():
  try:fn();s['holds'][k]={'pass':False,'reason':'accepted'}
  except Hold as ex:s['holds'][k]={'pass':True,'reason':str(ex)}
 if legacy:
  old=Path(legacy)
  for D0 in sorted(old.iterdir()):
   gg=list(D0.glob('*.gds'))
   if not gg or D0.name=='negative':continue
   G=gg[0];C=G.with_suffix('.json');a=independent(G,C);b=independent(G,C,'klayout');s['legacy_recheck'][D0.name]={'pass':a['status']==b['status']=='PASS','native':a['errors'],'klayout':b['errors']}
 savej(out/'summary.json',s);print('SUMMARY',[(k,sum(v['pass'] for v in s[k].values()),len(s[k])) for k in ('positive','negative','holds','legacy_recheck')],flush=True)
 return all(v['pass'] for k in ('positive','negative','holds','legacy_recheck') for v in s[k].values())
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--out',required=True);a.add_argument('--legacy');z=a.parse_args();raise SystemExit(not run(z.out,z.legacy))
