from island_packer import *
from verify_graph import independent
from stream import write
from pathlib import Path
import argparse,copy
def plot(g,c,out,v):
 _,sh=read(g,c['profile']['layers'],'klayout',c['gds_dbu_um']);x,y,X,Y=v['metrics']['bbox'];pad=8
 cols={'SD':'#dc9232','G':'#387db9','U':'#2da780','CUT':'#171717'}
 st=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x-pad} {-Y-3*pad} {X-x+2*pad} {Y-y+4*pad}" width="900"><rect x="{x-pad}" y="{-Y-3*pad}" width="{X-x+2*pad}" height="{Y-y+4*pad}" fill="white"/><text x="{x}" y="{-Y-pad}" font-size="6" font-family="sans-serif">{c["name"]} {c["policy"]} | {v["status"]}</text>']
 for l in cols:
  for z in sh:
   if z['layer']==l:
    a,b,A,B=z['box'];st.append(f'<rect x="{a}" y="{-B}" width="{A-a}" height="{B-b}" fill="{cols[l]}" fill-opacity=".7" stroke="{cols[l]}" stroke-width=".15"/>')
 for n,i in c['electrode_occurrences'].items():
  x0,y0,X0,Y0=i['trunk'];st.append(f'<text x="{(x0+X0)/2}" y="{-i["center_y"]}" font-size="4" text-anchor="middle" fill="#111" font-weight="bold">{n}</text>')
 for e in c['edge_assignment']:
  a,b,A,B=e['box'];st.append(f'<rect x="{a}" y="{-B}" width="{A-a}" height="{B-b}" fill="none" stroke="#111" stroke-width=".4" stroke-dasharray="1 1"/>')
 st.append('</svg>');Path(out).write_text(''.join(st),encoding='utf-8')
def run(out):
 out=Path(out);out.mkdir(parents=True,exist_ok=False);s={'positive':{},'negative':{},'holds':{}}
 P=load('fixtures/neutral_profile.json');Q=load('fixtures/alternate_profile.json');results={}
 for tag,spec,profile,pol,dbu in [('opposing12_stacked','two_kernel12',P,'stacked',.001),('opposing12_side','two_kernel12',P,'side_by_side',1),('stage12_stacked','stage12',P,'stacked',.001),('stage12_side_packed','stage12',P,'side_by_side',.001),('stage12_side_grouped','stage12',P,'side_grouped',1),('alternate12_stacked','alternate12',Q,'stacked',.001),('bound40_nf64','bound40_nf64',P,'stacked',.001)]:
  z=load('fixtures/'+spec+'.json');z['name']=tag.upper();p=generate(z,profile,pol);D=out/tag;g,c=p.save(D,'native' if dbu==1 else 'klayout',dbu);co=load(c);a=independent(g,c,'native');b=independent(g,c,'klayout');eq=canonical(read(g,profile['layers'],'native',dbu)[1])==canonical(read(g,profile['layers'],'klayout',dbu)[1])==canonical(p.sh);ok=a['status']==b['status']=='PASS' and eq
  savej(D/'native.report.json',a);savej(D/'klayout.report.json',b)
  if ok:plot(g,co,D/'actual.svg',b)
  s['positive'][tag]={'pass':ok,'native':a['errors'],'klayout':b['errors'],'equal_physical_boxes':eq,'metrics':a['metrics'],'hard':sum(z['hard'] for z in a['constraints'])};results[tag]=(g,c,co);print(tag,ok,a['errors'],a['metrics'].get('bbox'),flush=True)
 def same(a,b):
  A=results[a][2];B=results[b][2];return A['source_devices']==B['source_devices'] and A['devices']==B['devices'] and A['profile']==B['profile'] and set(A['ports_requested'])==set(B['ports_requested'])
 s['same_source']={a+'/'+b:same(a,b) for a,b in [('opposing12_stacked','opposing12_side'),('stage12_stacked','stage12_side_packed'),('stage12_stacked','stage12_side_grouped')]};assert all(s['same_source'].values())
 D=out/'negative';D.mkdir();g,c,co=results['opposing12_stacked'];_,sh=read(g,P['layers'],'native',co['gds_dbu_um'])
 def test(name,fn,expect):
  cc=copy.deepcopy(co);cc['name']=name;zz=fn(copy.deepcopy(sh),cc);g=D/(name+'.gds');j=D/(name+'.json');write(g,name,zz,cc['profile']['layers'],'native',cc['gds_dbu_um']);savej(j,cc);a=independent(g,j);b=independent(g,j,'klayout');ok=all(z['status']=='FAIL' and any(expect in e for e in z['errors']) for z in (a,b));s['negative'][name]={'pass':ok,'native':a['errors'],'klayout':b['errors'],'expected':expect};savej(D/(name+'.native.json'),a);savej(D/(name+'.klayout.json'),b);print(name,ok,a['errors'],flush=True);return zz,cc
 def unjoined(sh,c):
  b=c['repeated_SD_joins'][0]['route_box'];sh.remove(dict(layer='U',box=b));return sh
 test('NEG_UNJOINED_DUPLICATED_RAIL',unjoined,'hard_constraint_failed:repeated_electrode_join')
 def wrongrail(sh,c):
  z=c['repeated_SD_joins'][0];r=z['route_box'];other=next(v for v in c['electrode_occurrences'].values() if v['net']=='R1');cx=(r[0]+r[2])//2;cy=other['center_y'];pad=[cx-5,cy-3,cx+5,cy+3];tr=other['trunk'];a=[min(tr[0]+2,pad[0]),cy-3,max(tr[2]-2,pad[2]),cy+3]
  cuts=[[cx-3,cy-1,cx-1,cy+1],[cx+1,cy-1,cx+3,cy+1]]
  return sh+[dict(layer='SD',box=a),dict(layer='SD',box=pad)]+[dict(layer='CUT',box=q) for q in cuts]
 test('NEG_WRONG_RAIL_JOIN',wrongrail,'short_nets:R0,R1')
 def extra(sh,c):
  x=500;y=0;L=c['profile']['rules']['L'];o=c['budgets']['gate_overlap'];S=[x,y,x+16,y+16];D=[x,y+16+L,x+16,y+32+L];G=[x,y+16-o,x+16,y+16+L+o]
  for n,l,b in [('BAD_S','SD',S),('BAD_D','SD',D),('BAD_G','G',G)]:c['anchors'].append(dict(net=n,layer=l,point=[b[0]+2,b[1]+2],role='phantom'))
  return sh+[dict(layer='SD',box=S),dict(layer='SD',box=D),dict(layer='G',box=G)]
 test('NEG_EXTRA_G_CHANNEL',extra,'channel_geometry_mismatch')
 def strapshort(sh,c):
  z=next(q for q in c['constraints'] if q['type']=='opposing_gate_sublevels');a=z['lower'][0]['box'];b=z['upper'][0]['box'];x=(max(a[0],b[0])+min(a[2],b[2]))//2
  return sh+[dict(layer='G',box=[x-2,a[1],x+2,b[3]])]
 test('NEG_OPPOSING_GATE_SHORT',strapshort,'short_nets:PEND,QEND')
 def cut(sh,c):
  q=c['repeated_SD_joins'][0]['sites'][0]['cuts'][0];sh.remove(dict(layer='CUT',box=q));return sh
 test('NEG_RAIL_CUT_LOSS',cut,'insufficient_cuts')
 def nonlocal_open(sh,c):
  q=c['nonlocal_G_joins'][0]['route_box'];sh.remove(dict(layer='U',box=q));return sh
 test('NEG_NONLOCAL_GATE_OPEN',nonlocal_open,'hard_constraint_failed:nonlocal_G_join')
 test('NEG_U_OVER_CHANNEL',lambda sh,c:sh+[dict(layer='U',box=c['channels'][0]['box'])],'U_over_channel')
 def wrong_end(sh,c):
  z=c['edge_assignment'][0];z['physical_end_order']='D_low' if z['physical_end_order']=='S_low' else 'S_low';return sh
 test('NEG_FALSE_END_FLIP',wrong_end,'hard_constraint_failed:exact_kernel_partition')
 base=load('fixtures/two_kernel12.json')
 def change(fn):
  q=copy.deepcopy(base);fn(q);return q
 for name,fn in {
    'duplicate_kernel_device':lambda:generate(change(lambda q:q['kernels'][1]['devices'].append(q['kernels'][0]['devices'][0])),P),
    'missing_kernel_device':lambda:generate(change(lambda q:q['kernels'][1]['devices'].pop()),P),
    'unknown_orientation':lambda:generate(change(lambda q:q['kernels'][1].update(orientation='guessed')),P),
    'unknown_kernel_root':lambda:generate(change(lambda q:q['kernels'][0].update(root='UNKNOWN')),P),
    'invalid_source_NF':lambda:generate(change(lambda q:q['devices'][0].update(NF=3)),P)
 }.items():
  try:fn();s['holds'][name]={'pass':False,'reason':'accepted'}
  except Hold as ex:s['holds'][name]={'pass':True,'reason':str(ex)}
 savej(out/'summary.json',s);print('SUMMARY',[(k,sum(v['pass'] for v in s[k].values()),len(s[k])) for k in ('positive','negative','holds')],flush=True)
 return all(v['pass'] for k in ('positive','negative','holds') for v in s[k].values())
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--out',required=True);z=a.parse_args();raise SystemExit(not run(z.out))

