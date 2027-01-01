import csv,json,copy,sys,hashlib
from pathlib import Path
from island_packer import generate
from packer import load
from stream import read,write
from verify_graph import independent
out=Path(sys.argv[1]);assert not out.exists();out.mkdir()
prof=load('fixtures/variable_profile.json');metrics=[]
cases=[('chain_cross','exact_stacked',0),('branch_cross','exact_stacked',0),('opposing_cross','exact_stacked',0),('opposing_cross','exact_side_by_side',0),('opposing_compete','exact_stacked',0),('opposing_compete','exact_side_by_side',0)]
def reports(g,c,d):
    vv=[independent(g,c,backend) for backend in ['native','klayout']]
    for z in vv:Path(d,z['backend']+'.report.json').write_text(json.dumps(z,indent=2))
    return vv
for case,policy,rank in cases:
    d=out/(case+'_'+policy);p=generate(load('fixtures/'+case+'.json'),prof,policy,rank);g,c=p.save(d,'native',.001)
    vv=reports(g,c,d);assert all(z['status']=='PASS' for z in vv),(case,policy,[z['errors'] for z in vv]);v=vv[0]['metrics'];metrics.append(dict(case=case,policy=policy,area_um2=v['bbox_area_um2'],bbox=v['bbox'],U_area_um2=v['layer_area_um2']['U'],route_span_um=v['v11_closure']['route_span_um'],actual_route_rect_span_um=v['v11_closure']['actual_U_route_rectangle_spans_um'],mixed=v['v11_closure']['mixed_layer_connections'],effective_cuts=v['effective_cuts'],channels=v['channel_count'],native=vv[0]['status'],klayout=vv[1]['status']))
    print(metrics[-1])
d=out/'opposing_compete_exact_side_by_side';g=d/'OPPOSING_COMPETE.gds';c=load(d/'OPPOSING_COMPETE.json');_,sh=read(g,prof['layers'],'native',.001)
for mode in ('blocked_via','phantom_channel','missing_closure','missing_pin'):
    ss=copy.deepcopy(sh);cc=copy.deepcopy(c)
    if mode=='blocked_via':
        site=next(z for r in cc['closure_records'] for z in r['sites']);q=site['pad'];ss.append(dict(layer='G' if site['layer']=='SD' else 'SD',box=q))
    elif mode=='phantom_channel':
        x=max(q['box'][2] for q in ss)+30;y=0
        ss += [dict(layer='SD',box=[x,y,x+12,y+8]),dict(layer='SD',box=[x,y+11,x+12,y+19]),dict(layer='G',box=[x,y+6,x+12,y+13])]
    elif mode=='missing_closure':
        q=max((q for r in c['closure_records'] for q in r['route_boxes']),key=lambda q:max(q[2]-q[0],q[3]-q[1]))
        ss=[z for z in ss if not(z['layer']=='U' and z['box']==q)]
    else:
        pn=next(z for z in c['pins'] if z['net']=='E');q=pn['box']
        # remove all G rectangles physically covering this requested port's anchor
        x,y=pn['anchor'];ss=[z for z in ss if not(z['layer']=='G' and z['box'][0]<=x<z['box'][2] and z['box'][1]<=y<z['box'][3])]
    dd=out/('negative_'+mode);dd.mkdir();gg=dd/'mutation.gds';cp=dd/'contract.json';write(gg,c['name'],ss,prof['layers'],'native',.001);cp.write_text(json.dumps(cc,indent=2));vv=reports(gg,cp,dd);assert all(z['status']=='FAIL' for z in vv),mode
    print(mode,[z['errors'] for z in vv])
with (out/'comparison.csv').open('w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=metrics[0]);w.writeheader();w.writerows(metrics)
