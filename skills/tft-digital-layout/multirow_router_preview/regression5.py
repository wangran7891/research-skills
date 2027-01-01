from pathlib import Path
import json,copy,argparse
from router import *
def plot(g,c,out,v):
    _,sh=read(g,c['profile']['layers'],'klayout',c['gds_dbu_um']);x,y,X,Y=v['metrics']['bbox'];pad=12
    cols={'SD':'#dd9431','G':'#397db8','U':'#2ba779','CUT':'#191919'}
    st=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x-pad} {-Y-3*pad} {X-x+2*pad} {Y-y+4*pad}" width="1100"><rect x="{x-pad}" y="{-Y-3*pad}" width="{X-x+2*pad}" height="{Y-y+4*pad}" fill="white"/><text x="{x}" y="{-Y-pad}" font-size="12" font-family="sans-serif">{c["name"]} | {v["status"]} | actual GDS</text>']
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
    out=Path(out);out.mkdir(parents=True,exist_ok=False);summary={'positive':{},'negative':{},'holds':{}}
    results=[]
    for n in (1,2):
        d=out/('R'+str(n));g,c=assemble('fixtures/compound_budget5_4.json',d,n)
        a=independent(g,c,'native');b=independent(g,c,'klayout');co=load(c)
        exact=canon(read(g,co['profile']['layers'],'native',co['gds_dbu_um'])[1])==canon(read(g,co['profile']['layers'],'klayout',co['gds_dbu_um'])[1])
        savej(d/'native.report.json',a);savej(d/'klayout.report.json',b);plot(g,co,d/'actual.svg',b)
        good=a['status']==b['status']=='PASS' and exact
        summary['positive']['R'+str(n)]={'pass':good,'dual_actual_boxes_equal':exact,'native':a['errors'],'klayout':b['errors'],'metrics':a['metrics'],'rows':co['rows'],'source_hashes':[(z['tile'],z['source']) for z in co['placement']]}
        results.append((g,c,co));print('R',n,good,a['errors'],a['metrics']['bbox'],flush=True)
    sig=lambda c:sorted((d['name'],d['W_drawn'],d['L_drawn'],d['NF'],d['D'],d['G'],d['S']) for d in c['devices'])
    same=sig(results[0][2])==sig(results[1][2]) and sorted(summary['positive']['R1']['source_hashes'],key=lambda x:x[0])==sorted(summary['positive']['R2']['source_hashes'],key=lambda x:x[0])
    assert same;summary['same_source']=same
    folder=out/'negative';folder.mkdir()
    g0,c0,co0=results[0];_,base=read(g0,co0['profile']['layers'],'native',co0['gds_dbu_um'])
    def neg(name,fn,expect,base_sh=base,co=co0):
        cc=copy.deepcopy(co);cc['name']=name;sh=fn(copy.deepcopy(base_sh),cc);g=folder/(name+'.gds');js=folder/(name+'.json');write(g,name,sh,cc['profile']['layers'],'native',cc['gds_dbu_um']);savej(js,cc)
        a=independent(g,js,'native');b=independent(g,js,'klayout');ok=all(z['status']=='FAIL' and any(expect in e for e in z['errors']) for z in (a,b));summary['negative'][name]={'pass':ok,'expected':expect,'native':a['errors'],'klayout':b['errors']};print(name,ok,a['errors'],flush=True)
        savej(folder/(name+'.native.json'),a);savej(folder/(name+'.klayout.json'),b);return sh,cc
    trunks=[z for z in co0['routing']['added_shapes'] if z['layer']=='U' and z['kind']=='route_segment' and z['box'][2]-z['box'][0]>20 and z['box'][3]<-10]
    def short(sh,c):
        for a,b in combinations(trunks,2):
            if a['net']==b['net']:continue
            A=a['box'];B=b['box'];lo=max(A[0],B[0]);hi=min(A[2],B[2]);y,Y=sorted([(A[1]+A[3])//2,(B[1]+B[3])//2])
            if hi-lo>12 and Y-y>8:
                x=(lo+hi)//2;return sh+[dict(layer='U',box=[x-2,y,x+2,Y])]
        raise RuntimeError('No short target')
    from itertools import combinations
    neg('NEG_SHORT_TRUNKS',short,'short_nets:')
    def missing(sh,c):
        z=max((z for z in trunks if z['net'] not in ('IN0','IN1','OUT')),key=lambda z:z['box'][2]-z['box'][0]);q={k:z[k] for k in ('layer','box')};sh.remove(q);return sh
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
    neg('NEG_EXTRA_GATED_CHANNEL',rogue,'channel_geometry_mismatch')
    def dropcut(sh,c):
        z=next(z for z in c['routing']['added_shapes'] if z['kind']=='transition_cut');sh.remove({k:z[k] for k in ('layer','box')});return sh
    neg('NEG_MISSING_CUT',dropcut,'insufficient_cuts')
    extra=None
    def spur(sh,c):
        nonlocal extra
        # Attach an unused same-net spur to a real trunk while maintaining clearance to all
        # other U shapes. Reject purely due to authorized path witness, not fake electrical error.
        for z in trunks:
            b=z['box']
            for x in range(b[0]+12,b[2]-12,4):
                q=[x-2,b[3]-2,x+2,b[3]+4]
                if all(gap(q,u['box'])>=4 or u['box']==b for u in sh if u['layer']=='U'):
                    extra=dict(layer='U',box=q);return sh+[extra]
        # Adjacent path rectangles belonging to same horizontal trunk may be split. Alternative
        # spur selection is checked by independent verification, not assumed.
        for z in trunks:
            b=z['box'];x=(b[0]+b[2])//2;q=[x-2,b[3]-2,x+2,b[3]+4]
            if all(gap(q,u['box'])>=4 or (u['box'][1]==b[1] and u['box'][3]==b[3]) for u in sh if u['layer']=='U'):
                extra=dict(layer='U',box=q);return sh+[extra]
        raise RuntimeError('No dead branch target')
    ss,cc=neg('NEG_DEAD_SPUR',spur,'route_geometry_mismatch');assert extra is not None
    cc['name']='PRUNE_DEAD_SPUR';g=folder/'PRUNE_DEAD_SPUR.gds';js=folder/'PRUNE_DEAD_SPUR.json';ss.remove(extra);write(g,cc['name'],ss,cc['profile']['layers'],'native',cc['gds_dbu_um']);savej(js,cc);a=independent(g,js,'native');b=independent(g,js,'klayout');summary['negative']['PRUNE_DEAD_SPUR']={'pass':a['status']==b['status']=='PASS','native':a['errors'],'klayout':b['errors'],'expected':'pass after exact unused spur removal'};savej(folder/'PRUNE_DEAD_SPUR.native.json',a);savej(folder/'PRUNE_DEAD_SPUR.klayout.json',b)
    # Input HOLD: source shape/port mismatch and invalid budget are refused up front.
    for name,fn in {'unsupported_row_count':lambda:assemble('fixtures/compound_budget5_4.json',out/'bad',3),'unsupported_candidate':lambda:assemble('fixtures/compound_budget5_4.json',out/'bad',1,candidate_index=99)}.items():
        try:fn();summary['holds'][name]={'pass':False}
        except Hold as ex:summary['holds'][name]={'pass':True,'reason':str(ex)}
    savej(out/'summary.json',summary);print('SUMMARY',[(k,sum(v['pass'] for v in summary[k].values()),len(summary[k])) for k in ('positive','negative','holds')],flush=True)
    return all(v['pass'] for k in ('positive','negative','holds') for v in summary[k].values())
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--out',required=True);q=a.parse_args();raise SystemExit(not run(q.out))
