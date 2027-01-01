from packer import *
from verify_graph import independent
from pathlib import Path
import argparse,copy
def plot(g,c,out,v):
    _,sh=read(g,c['profile']['layers'],'klayout',c['gds_dbu_um']);x,y,X,Y=v['metrics']['bbox'];pad=8
    cols={'SD':'#dc9232','G':'#387db9','U':'#2da780','CUT':'#171717'}
    st=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x-pad} {-Y-3*pad} {X-x+2*pad} {Y-y+4*pad}" width="800"><rect x="{x-pad}" y="{-Y-3*pad}" width="{X-x+2*pad}" height="{Y-y+4*pad}" fill="white"/><text x="{x}" y="{-Y-pad}" font-size="6" font-family="sans-serif">{c["name"]} {c["policy"]} | {v["status"]}</text>']
    for l in cols:
        for z in sh:
            if z['layer']==l:
                a,b,A,B=z['box'];st.append(f'<rect x="{a}" y="{-B}" width="{A-a}" height="{B-b}" fill="{cols[l]}" fill-opacity=".7" stroke="{cols[l]}" stroke-width=".15"/>')
    for n,i in c['islands'].items():
        x0,y0,X0,Y0=i['trunk'];st.append(f'<text x="{(x0+X0)/2}" y="{-i["center_y"]}" font-size="4" text-anchor="middle" fill="#111" font-weight="bold">{n}</text>')
    for e in c['edge_assignment']:
        a,b,A,B=e['box'];st.append(f'<rect x="{a}" y="{-B}" width="{A-a}" height="{B-b}" fill="none" stroke="#111" stroke-width=".4" stroke-dasharray="1 1"/><text x="{(a+A)/2}" y="{-B-1}" font-size="3" text-anchor="middle">{e["id"]}</text>')
    st.append('</svg>');Path(out).write_text(''.join(st),encoding='utf-8')
def run(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False);s={'positive':{},'negative':{},'holds':{}}
    base=load('fixtures/stack8.json');alt=load('fixtures/alternate_nf_alias.json');P=load('fixtures/neutral_profile.json');Q=load('fixtures/alternate_profile.json')
    results={}
    for tag,spec,prof,pol,be,dbu in [('packed',base,P,'packed','klayout',.001),('run_separated',base,P,'run_separated','native',1),('alternate_NF_alias',alt,Q,'packed','native',.001),('packed_DBU1',base,P,'packed','native',1)]:
        p=generate({**spec,'name':tag.upper()},prof,pol);d=out/tag;g,c=p.save(d,be,dbu);co=load(c);a=independent(g,c,'native');b=independent(g,c,'klayout')
        eq=canonical(read(g,prof['layers'],'native',dbu)[1])==canonical(read(g,prof['layers'],'klayout',dbu)[1])==canonical(p.sh)
        ok=a['status']==b['status']=='PASS' and eq;print(tag,ok,a['errors'],a['metrics'].get('bbox'),flush=True);savej(d/'native.report.json',a);savej(d/'klayout.report.json',b)
        if ok:plot(g,co,d/'actual.svg',b)
        s['positive'][tag]={'pass':ok,'shape_lists_equal':eq,'native':a['errors'],'klayout':b['errors'],'metrics':a['metrics'],'hard':sum(z['hard'] for z in a['constraints'])};results[tag]=(g,c,co)
    A=results['packed'][2];B=results['run_separated'][2];same=A['source_devices']==B['source_devices'] and A['devices']==B['devices'] and A['profile']==B['profile'] and A['electrode_levels']==B['electrode_levels'];assert same;s['same_source']=same
    d=out/'negative';d.mkdir();g,c,co=results['packed'];_,sh=read(g,P['layers'],'native',.001)
    def test(name,fn,expect):
        cc=copy.deepcopy(co);cc['name']=name;zz=fn(copy.deepcopy(sh),cc);g=d/(name+'.gds');j=d/(name+'.json');write(g,name,zz,cc['profile']['layers'],'native',cc['gds_dbu_um']);savej(j,cc)
        a=independent(g,j);b=independent(g,j,'klayout');ok=all(v['status']=='FAIL' and any(expect in e for e in v['errors']) for v in (a,b));print(name,ok,a['errors'],flush=True);s['negative'][name]={'pass':ok,'native':a['errors'],'klayout':b['errors'],'expected':expect};savej(d/(name+'.native.json'),a);savej(d/(name+'.klayout.json'),b);return zz,cc
    def break_sd(sh,c):
        b=c['islands']['C']['trunk'];old=dict(layer='SD',box=b);assert old in sh;sh.remove(old);return sh
    test('NEG_BROKEN_SHARED_SD',break_sd,'hard_constraint_failed:electrode_cluster')
    def phantom(sh,c):
        x=500;y=0;L=c['profile']['rules']['L'];o=c['budgets']['gate_overlap'];S=[x,y,x+16,y+16];D=[x,y+16+L,x+16,y+32+L];G=[x,y+16-o,x+16,y+16+L+o]
        for n,l,b in [('N1','SD',S),('N2','SD',D),('NG','G',G)]:c['anchors'].append(dict(net=n,layer=l,point=[b[0]+2,b[1]+2],role='phantom'))
        return sh+[dict(layer='SD',box=S),dict(layer='SD',box=D),dict(layer='G',box=G)]
    test('NEG_PHANTOM_GATE',phantom,'channel_geometry_mismatch')
    test('NEG_U_CHANNEL',lambda sh,c:sh+[dict(layer='U',box=c['channels'][0]['box'])],'U_over_channel')
    def gateshort(sh,c):
        a=c['edge_assignment'][1];b=c['edge_assignment'][2];x=a['cx'];y=(a['box'][1]+a['box'][3])//2;Y=(b['box'][1]+b['box'][3])//2
        return sh+[dict(layer='G',box=[x-2,y-2,x+2,Y+2])]
    test('NEG_GATE_SHORT',gateshort,'short_nets:')
    test('NEG_CUT_REMOVED',lambda sh,c:[z for z in sh if z!=next(q for q in sh if q['layer']=='CUT')],'insufficient_cuts')
    def alias_mut(sh,c):
        c['source_devices'][0]['D']='WRONG_LITERAL';return sh
    test('NEG_LITERAL_MAPPING',alias_mut,'hard_constraint_failed:source_mapping')
    def wrongW(sh,c):
        c['devices'][0]['W_drawn']+=4;return sh
    test('NEG_WRONG_W',wrongW,'device_dimension_identity')
    extra=None
    def spur(sh,c):
        nonlocal extra
        b=c['islands']['A']['trunk'];q=[b[0]-4,b[1],b[0]+4,b[3]];extra=dict(layer='SD',box=q);return sh+[extra]
    ss,cc=test('NEG_UNUSED_SD_SPUR',spur,'physical_geometry_plan_mismatch');ss.remove(extra);cc['name']='PRUNE_ONLY_SPUR';g=d/'PRUNE_ONLY_SPUR.gds';j=d/'PRUNE_ONLY_SPUR.json';write(g,cc['name'],ss,cc['profile']['layers'],'native',cc['gds_dbu_um']);savej(j,cc);a=independent(g,j);b=independent(g,j,'klayout');s['negative']['PRUNE_ONLY_SPUR']={'pass':a['status']==b['status']=='PASS','native':a['errors'],'klayout':b['errors'],'expected':'PASS after removing unused spur'};savej(d/'PRUNE_ONLY_SPUR.native.json',a);savej(d/'PRUNE_ONLY_SPUR.klayout.json',b)
    def modified(fn):
        z=copy.deepcopy(base);fn(z);return z
    cases={
      'odd_cycle':lambda:generate(modified(lambda z:z['devices'].append(dict(name='odd',D='C',S='A',G='ODD',W_drawn=8,L_drawn=4,NF=1))),P),
      'disconnected':lambda:generate(modified(lambda z:z['devices'].append(dict(name='isolated',D='Q',S='R',G='QG',W_drawn=8,L_drawn=4,NF=1))),P),
      'nonadjacent_SD_G':lambda:generate(modified(lambda z:z['devices'][0].update(G='OUT')),P),
      'disconnected_repeated_G':lambda:generate(modified(lambda z:z['devices'][-1].update(G='G0')),P),
      'invalid_alias_chain':lambda:generate(modified(lambda z:z.update(physical_end_aliases={'A':'AA','AA':'AAA'})),P),
      'invalid_WNF':lambda:generate(modified(lambda z:z['devices'][0].update(NF=4)),P),
    }
    for k,f in cases.items():
        try:f();s['holds'][k]={'pass':False,'reason':'accepted'}
        except Hold as ex:s['holds'][k]={'pass':True,'reason':str(ex)}
    savej(out/'summary.json',s);print('SUMMARY',[(k,sum(v['pass'] for v in s[k].values()),len(s[k])) for k in ('positive','negative','holds')],flush=True);return all(v['pass'] for k in ('positive','negative','holds') for v in s[k].values())
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--out',required=True);q=a.parse_args();raise SystemExit(not run(q.out))
