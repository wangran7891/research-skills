"""V6 actual saved-GDS neutral regression, 2/3 explicit rail identities."""
from pathlib import Path
import json,copy,argparse
from router import *
def plot(g,c,out,v):
    _,sh=read(g,c['profile']['layers'],'klayout',c['gds_dbu_um']);x,y,X,Y=v['metrics']['bbox'];pad=12;cols={'SD':'#dd9431','G':'#397db8','U':'#2ba779','CUT':'#191919'}
    st=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x-pad} {-Y-3*pad} {X-x+2*pad} {Y-y+4*pad}" width="1200"><rect x="{x-pad}" y="{-Y-3*pad}" width="{X-x+2*pad}" height="{Y-y+4*pad}" fill="white"/><text x="{x}" y="{-Y-pad}" font-size="12" font-family="sans-serif">{c["name"]} | {v["status"]} | actual GDS</text>']
    for l in cols:
        for z in sh:
            if z['layer']!=l:continue
            a,b,A,B=z['box'];st.append(f'<rect x="{a}" y="{-B}" width="{A-a}" height="{B-b}" fill="{cols[l]}" fill-opacity=".72" stroke="{cols[l]}" stroke-width=".15"/>')
    for z in c['placement']:
        a,b,A,B=z['body'];st.append(f'<rect x="{a}" y="{-B}" width="{A-a}" height="{B-b}" fill="none" stroke="#17202a" stroke-width="1" stroke-dasharray="3 2"/>');st.append(f'<text x="{(a+A)/2}" y="{-B+13}" font-size="8" text-anchor="middle" fill="#111">{z["tile"]} {z["orientation"]}</text>')
    for q in c['external_ports']:
        a,b,A,B=q['box'];st.append(f'<text x="{(a+A)/2}" y="{-b+10}" font-size="7" text-anchor="middle" fill="#111">{q["net"]}</text>')
    st.append('</svg>');Path(out).write_text(''.join(st),encoding='utf-8')
def run(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False);summary={'positive':{},'negative':{},'holds':{},'optional':{}}
    results={}
    def test(spec,tag,n,order='signals_first',idx=0,strategy='auto',optional=False):
        d=out/tag
        try:g,c=assemble(spec,d,n,order,idx,strategy)
        except Hold as ex:
            if optional:summary['optional'][tag]={'status':'HOLD','reason':str(ex)};print(tag,'HOLD',str(ex),flush=True);return
            raise
        a=independent(g,c,'native');b=independent(g,c,'klayout');co=load(c)
        eq=canon(read(g,co['profile']['layers'],'native',co['gds_dbu_um'])[1])==canon(read(g,co['profile']['layers'],'klayout',co['gds_dbu_um'])[1])
        good=a['status']==b['status']=='PASS' and eq
        savej(d/'native.report.json',a);savej(d/'klayout.report.json',b)
        if good:plot(g,co,d/'actual.svg',b)
        row={'pass':good,'native':a['errors'],'klayout':b['errors'],'shape_lists_equal':eq,'metrics':a['metrics'],'rail_ids':co['rail_ids'],'facing_rail':co['facing_rail'],'rows':co['rows'],'original_tiles':[(z['tile'],z['source']) for z in co['placement']],'orientation':[z['orientation'] for z in co['placement']],'strategy':co['routing']['strategy']}
        if optional:summary['optional'][tag]=row
        else:summary['positive'][tag]=row
        results[tag]=(g,c,co);print(tag,good,a['errors'],a['metrics'].get('bbox'),flush=True)
    test('fixtures/six_two_rail.json','SIX_R1',1,strategy='structured')
    test('fixtures/six_two_rail.json','SIX_R2',2,'fanout_first',0,'astar')
    test('fixtures/six_two_rail_structured.json','SIX_R2_STRUCTURED',2,'signals_first',1,'structured')
    test('fixtures/mixed_orientation.json','MIXED_R1',1,strategy='structured')
    test('fixtures/mixed_orientation.json','MIXED_R2',2,strategy='astar')
    test('fixtures/three_rail_compat.json','THREE_R1',1,strategy='structured')
    test('fixtures/three_rail_compat.json','THREE_R2',2,strategy='astar')
    test('fixtures/twelve_two_rail.json','TWELVE_R1',1,strategy='structured',optional=True)
    # The upper-count folded case may be infeasible. Explicit bounded attempt, no fabricated geometry.
    test('fixtures/twelve_two_rail.json','TWELVE_R2',2,strategy='structured',optional=True)
    def sig(c):return sorted((d['name'],d['W_drawn'],d['L_drawn'],d['NF'],d['D'],d['G'],d['S']) for d in c['devices'])
    def compare(a,b):
        A=results[a][2];B=results[b][2];return sig(A)==sig(B) and A['rail_ids']==B['rail_ids'] and A['facing_rail']==B['facing_rail'] and sorted((z['tile'],z['source']) for z in A['placement'])==sorted((z['tile'],z['source']) for z in B['placement'])
    summary['same_source']={a+'/'+b:compare(a,b) for a,b in [('SIX_R1','SIX_R2'),('SIX_R1','SIX_R2_STRUCTURED'),('MIXED_R1','MIXED_R2'),('THREE_R1','THREE_R2')]}
    if all(n in results and summary['optional'][n].get('pass') for n in ('TWELVE_R1','TWELVE_R2')):summary['same_source']['TWELVE_R1/TWELVE_R2']=compare('TWELVE_R1','TWELVE_R2')
    assert all(summary['same_source'].values())
    folder=out/'negative';folder.mkdir();g0,c0,co0=results['SIX_R1'];_,base=read(g0,co0['profile']['layers'],'native',co0['gds_dbu_um'])
    def neg(name,fn,expect,base_sh=base,co=co0):
        cc=copy.deepcopy(co);cc['name']=name;sh=fn(copy.deepcopy(base_sh),cc);g=folder/(name+'.gds');js=folder/(name+'.json');write(g,name,sh,cc['profile']['layers'],'native',cc['gds_dbu_um']);savej(js,cc)
        a=independent(g,js,'native');b=independent(g,js,'klayout');ok=all(z['status']=='FAIL' and any(expect in e for e in z['errors']) for z in (a,b));summary['negative'][name]={'pass':ok,'expected':expect,'native':a['errors'],'klayout':b['errors']};print(name,ok,a['errors'],flush=True);savej(folder/(name+'.native.json'),a);savej(folder/(name+'.klayout.json'),b);return sh,cc
    def railshort(sh,c):
        rr=c['row_rails'][0];a,b=[rr[n] for n in c['rail_ids']];x=a[0];return sh+[dict(layer='SD',box=[x,min(a[1],b[1]),x+4,max(a[3],b[3])])]
    neg('NEG_RAIL_SHORT',railshort,'hard_constraint_failed:explicit_rail_identities')
    def railopen(sh,c):
        a=c['row_rails'][0][c['facing_rail']];body=min((z['body'] for z in c['placement']),key=lambda b:b[0]);q=[body[0],a[1],body[2],a[3]]
        assert any(z['layer']=='SD' and z['box']==q for z in sh)
        return [{**z,'box':[q[0],q[1],q[2]-4,q[3]]} if z['layer']=='SD' and z['box']==q else z for z in sh]
    neg('NEG_ABUTTED_RAIL_OPEN',railopen,'hard_constraint_failed:explicit_rail_identities')
    trunks=[z for z in co0['routing']['added_shapes'] if z['layer']=='U' and z['kind']=='route_segment' and z['box'][2]-z['box'][0]>20 and z['box'][3]<-10]
    from itertools import combinations
    def short(sh,c):
        for a,b in combinations(trunks,2):
            if a['net']==b['net']:continue
            A=a['box'];B=b['box'];lo=max(A[0],B[0]);hi=min(A[2],B[2]);y,Y=sorted([(A[1]+A[3])//2,(B[1]+B[3])//2])
            if hi-lo>12 and Y-y>8:
                x=(lo+hi)//2;return sh+[dict(layer='U',box=[x-2,y,x+2,Y])]
        raise RuntimeError('No short target')
    neg('NEG_SHORT_TRUNKS',short,'short_nets:')
    def missing(sh,c):
        z=max((z for z in trunks if z['net'] not in ('IN0','IN1','OUT')),key=lambda z:z['box'][2]-z['box'][0]);sh.remove({k:z[k] for k in ('layer','box')});return sh
    neg('NEG_OPEN_REQUIRED_TRACK',missing,'open_net:')
    def obstacle(sh,c):
        for z in trunks:
            b=z['box']
            for x in range(b[0]+8,b[2]-8,4):
                q=[x,b[3]+1,x+8,b[3]+5]
                if all(not overlap(q,u['box']) for u in sh if u['layer']=='U'):
                    c['anchors'].append(dict(net='OBSTACLE',layer='U',point=[x+2,b[3]+2],role='blocked_track'));return sh+[dict(layer='U',box=q)]
        raise RuntimeError('No obstacle target')
    neg('NEG_BLOCKED_TRACK',obstacle,'ordinary_spacing:U')
    def rogue(sh,c):
        b=bbox(sh);x=b[2]+40;y=b[3]+40;L=c['profile']['rules']['L'];o=c['budgets']['gate_overlap'];S=[x,y,x+16,y+12];D=[x,y+12+L,x+16,y+24+L];G=[x,y+12-o,x+16,y+12+L+o]
        for n,l,q in [('ROGUE_S','SD',S),('ROGUE_D','SD',D),('ROGUE_G','G',G)]:c['anchors'].append(dict(net=n,layer=l,point=[q[0]+2,q[1]+2],role='phantom'))
        return sh+[dict(layer='SD',box=S),dict(layer='SD',box=D),dict(layer='G',box=G)]
    neg('NEG_EXTRA_CHANNEL',rogue,'channel_geometry_mismatch')
    def dropcut(sh,c):
        z=next(z for z in c['routing']['added_shapes'] if z['kind']=='transition_cut');sh.remove({k:z[k] for k in ('layer','box')});return sh
    neg('NEG_MISSING_CUT',dropcut,'insufficient_cuts')
    extra=None
    def spur(sh,c):
        nonlocal extra
        for z in trunks:
            b=z['box']
            for x in range(b[0]+12,b[2]-12,4):
                q=[x-2,b[3]-2,x+2,b[3]+4]
                if all(gap(q,u['box'])>=4 or (u['box'][1]==b[1] and u['box'][3]==b[3]) for u in sh if u['layer']=='U'):
                    extra=dict(layer='U',box=q);return sh+[extra]
        raise RuntimeError('No spur target')
    ss,cc=neg('NEG_DEAD_SPUR',spur,'route_geometry_mismatch');cc['name']='PRUNE_DEAD_SPUR';g=folder/'PRUNE_DEAD_SPUR.gds';j=folder/'PRUNE_DEAD_SPUR.json';ss.remove(extra);write(g,cc['name'],ss,cc['profile']['layers'],'native',cc['gds_dbu_um']);savej(j,cc);a=independent(g,j,'native');b=independent(g,j,'klayout');summary['negative']['PRUNE_DEAD_SPUR']={'pass':a['status']==b['status']=='PASS','native':a['errors'],'klayout':b['errors'],'expected':'PASS after removing unused spur'};savej(folder/'PRUNE_DEAD_SPUR.native.json',a);savej(folder/'PRUNE_DEAD_SPUR.klayout.json',b)
    spec=load('fixtures/six_two_rail.json')
    # Derived specs in fixture directory preserve relative source file paths; they are explicit invalid inputs.
    for label,change in [('INVENTED_THIRD',lambda v:(v['rail_ids'].append('GHOST'),v['ports'].append('GHOST'))),('WRONG_FACING',lambda v:v.update(facing_rail='S1')),('SWAPPED_LOCAL_RAILS',lambda v:v['tiles'][0]['nets'].update(RA='S1',RB='S0'))]:
        vv=copy.deepcopy(spec);change(vv);path=Path('fixtures')/('invalid_'+label+'.json')
        if not path.exists():savej(path,vv)
        try:assemble(path,out/'bad',1);summary['holds'][label]={'pass':False}
        except Hold as e:summary['holds'][label]={'pass':True,'reason':str(e)}
    try:assemble('fixtures/six_two_rail.json',out/'bad',3);summary['holds']['BAD_ROW_COUNT']={'pass':False}
    except Hold as e:summary['holds']['BAD_ROW_COUNT']={'pass':True,'reason':str(e)}
    savej(out/'summary.json',summary);print('SUMMARY',[(k,sum(z['pass'] for z in summary[k].values()),len(summary[k])) for k in ('positive','negative','holds')],summary['optional'],flush=True)
    return all(v['pass'] for k in ('positive','negative','holds') for v in summary[k].values()) and all(summary['same_source'].values())
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--out',required=True);q=a.parse_args();raise SystemExit(not run(q.out))
