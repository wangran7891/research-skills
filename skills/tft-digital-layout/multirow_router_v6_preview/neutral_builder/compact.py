"""Compact endpoint-role-aware logic3 placement for V2 fixed synthetic geometry.
No PDK scaling, no global router. Retains original source and rail y contracts.
"""
import copy
from pcell import Primitive,RULES,Hold,valid_width,validate_rules
from placement import device,h,v,link,facing_rows,_rail_constraints,_port

def compact_logic3(name,devices,electrodes,rail_roles=None,height=144,tracks=(20,32,44),rules=None):
    r=validate_rules(dict(RULES if rules is None else rules));roles=dict(rail_roles or {'VSS':'VSS','VLOGIC':'VLOGIC','VTUNE':'VTUNE'})
    n=len(devices);tr=list(tracks)
    if set(roles)!={'VSS','VLOGIC','VTUNE'} or len(set(roles.values()))!=3:raise Hold('Distinct 3 rails')
    if n not in (2,3) or len(electrodes)!=n+1 or len(set(electrodes))!=n+1 or electrodes[0]!=roles['VSS'] or electrodes[-1]!=roles['VLOGIC']:raise Hold('One/two series devices + load only')
    ds=devices;out=electrodes[-2];gs=[d['G'] for d in ds]
    if any(d['D']!=electrodes[j+1] or d['S']!=electrodes[j] or d.get('NF',1)!=1 or d['L']!=4 for j,d in enumerate(ds)) or ds[-1]['G']!=roles['VTUNE'] or len(set(gs))!=n or set(gs)&set(electrodes) or roles['VTUNE'] in electrodes:raise Hold('Explicit D/S order, NF1 L4 and separate VTUNE gate')
    if type(height)!=int or height<144 or height%4 or len(tr)!=3 or any(type(x)!=int or x%4 for x in tr) or tr[0]<20 or min(b-a for a,b in zip(tr,tr[1:]))<12:raise Hold('Invalid height/track contract')
    bottom=height-28-(n+1)*16-n*4
    if tr[-1]+4>bottom+12:raise Hold('Signal corridor not clear')
    widths=[valid_width(d['W'],r) for d in ds];M=max(widths)//2
    # x budget: 8um edge clearance, 8um output strip, 8um clearance to widest active core;
    # G via center 8um beyond widest core, nearest SD landing 12um farther; input pitch 16um (8um strip + landing overhang + spacing).
    cx=24+M;right=cx+M;gx=right+8;xs=[gx+12+16*j for j in range(n-1)];W=xs[-1]+8;H=height
    p=Primitive(name,'logic3',r);plan={};need=[];core_box={};pin_roles=[]
    def allow(net,b):
        plan.setdefault(net,[]).append(list(b))
    def sd(net,b,required=False):
        p.rect('SD',b);allow(net,b)
        if required:need.append(dict(net=net,box=list(b)))
    def sdpin(net,b,role,side,classification):
        p.pin(net,'SD',b,role,side);pin_roles.append(dict(net=net,role=role,classification=classification,box=list(b),layer='SD'))
    # Each SD junction face comes from its adjacent exact W; no generic side tabs.
    for j,net in enumerate(electrodes):
        y=bottom+20*j;lo=widths[max(j-1,0)]//2;hi=widths[min(j,n-1)]//2
        a=[cx-lo,y,cx+lo,y+9];b=[cx-hi,y+7,cx+hi,y+16];sd(net,a);sd(net,b)
        core_box[net]=[a,b];p.anchor(net,'SD',[cx,y+8],'electrode'+str(j))
        # Real accessible observation area within physical electrode, not extra protrusion.
        m=min(lo,hi);q=[cx-m,y+4,cx+m,y+12]
        if q[2]-q[0]>=4:
            sdpin(net,q,'local_electrode_probe','internal','local_internal' if net not in roles.values() and net!=out else 'local_probe')
    for j,d in enumerate(ds):
        w=d['W'];y=bottom+16+20*j;x=cx-w//2;X=cx+w//2
        p.device(d['name'],d['D'],d['G'],d['S'],w,1)
        p.rect('G',[x,y-2,gx+5,y+6]);p.pin(d['G'],'G',[gx-5,y-2,gx+5,y+6],'local_gate_contact','internal');pin_roles.append(dict(net=d['G'],role='local_gate_contact',classification='local_gate',box=[gx-5,y-2,gx+5,y+6],layer='G'))
        p.channel(d['D'],d['G'],d['S'],d['name'],[x,y,X,y+4],electrodes[j],electrodes[j+1])
    for j in range(1,n):
        p.hard('shared_sd',net=electrodes[j],lower_channel=j-1,upper_channel=j,max_face_separation=16)
    rb={'VSS':[0,0,W,8],'VLOGIC':[0,H-28,W,H-20],'VTUNE':[0,H-8,W,H]}
    for k,b in rb.items():net=roles[k];sd(net,b);sdpin(net,b,'rail_'+k,'both','supply_bias')
    sd(roles['VSS'],[cx-2,4,cx+2,bottom+8],True);sd(roles['VLOGIC'],[cx-2,H-36,cx+2,H-24],True)
    yc=bottom+20*(n-1)+8
    # One necessary output connection to its explicitly external Y strip; no X or power-side tab.
    sd(out,[12,yc-4,cx,yc+4],True);sd(out,[8,16,16,yc],True)
    port_boxes={};pin_hi=tr[-1]+5
    q=[8,12,16,pin_hi];sd(out,q);sdpin(out,q,'signal_strip','bottom','external_signal');port_boxes[out]=q
    local_u=[]
    for j,d in enumerate(ds[:-1]):
        net=d['G'];gy=bottom+18+20*j;sx=xs[j]
        link(p,net,'G',gx,gy);h(p,'U',gx,sx,gy,8);link(p,net,'SD',sx,gy)
        allow(net,[sx-5,gy-4,sx+5,gy+4]);sd(net,[sx-4,16,sx+4,gy],True)
        q=[sx-4,12,sx+4,pin_hi];sd(net,q);sdpin(net,q,'signal_strip','bottom','external_signal');port_boxes[net]=q
        local_u.append(dict(net=net,box=[gx-5,gy-4,sx+5,gy+4],route_um=sx-gx))
    # Load local G via -> nearest same-X VTUNE rail landing, no lateral or lower-band loop.
    gy=bottom+18+20*(n-1);tn=roles['VTUNE'];link(p,tn,'G',gx,gy);v(p,'U',gx,gy,H-4,8);link(p,tn,'SD',gx,H-4)
    allow(tn,[gx-5,H-8,gx+5,H]);local_u.append(dict(net=tn,box=[gx-5,gy-4,gx+5,H],route_um=H-4-gy))
    f=[0,0,W,H];p.spec.update(footprint=f,rail_roles=roles,rail_boxes=rb,tracks=tr,signal_side='VSS',port_boxes=port_boxes,output=out,inputs=gs[:-1],load_device=ds[-1]['name'],function_claim='explicit_connection_graph_only',layout_profile='synthetic_compact_logic_v4',endpoint_roles=pin_roles,placement_plan=plan,required_SD_connections=need,local_U_plan=local_u,core_box=core_box)
    p.hard('axis',value='Y');p.hard('no_u_over_channel');_rail_constraints(p,roles,f,rb,1)
    for net,b in port_boxes.items():_port(p,net,b,'bottom',tr,f,rb['VSS'],bottom+16)
    p.hard('reserved_tracks',tracks=tr,x_range=[0,W],width=4,clearance=4);p.hard('explicit_load_identity',device=ds[-1]['name'],D=roles['VLOGIC'],G=roles['VTUNE'],S=out);p.hard('equal_height',height=H)
    p.hard('sd_role_geometry',scope=f,allowed=plan,required=need)
    p.hard('endpoint_roles',scope=f,external=[*gs[:-1],out],power=list(roles.values()),local=electrodes[1:-2],pin_roles=pin_roles)
    p.hard('local_U_routes',routes=local_u,active_boundary=bottom+16,local_nets=electrodes[1:-2],require_clear_band=True,scope=f)
    return p

def compact_inv(name,Wpull,Wload,height=144,tracks=(20,32,44),rules=None):
    return compact_logic3(name,[device('PD','Y','A','VSS',Wpull),device('LOAD','VLOGIC','VTUNE','Y',Wload)],['VSS','Y','VLOGIC'],height=height,tracks=tracks,rules=rules)
def compact_nand(name,Wbottom,Wtop,Wload,height=144,tracks=(20,32,44),rules=None):
    return compact_logic3(name,[device('PDB','X','B','VSS',Wbottom),device('PDA','Y','A','X',Wtop),device('LOAD','VLOGIC','VTUNE','Y',Wload)],['VSS','X','Y','VLOGIC'],height=height,tracks=tracks,rules=rules)

def compact_facing(name,a,b):
    if any(c.spec.get('layout_profile')!='synthetic_compact_logic_v4' for c in (a,b)):raise Hold('Compact row requires compact topology cells')
    # V2 facing row route template itself uses actual access coordinates. Local third pin destination
    # needs to avoid second through track; only y track separation matters, not benchmark x.
    p=facing_rows(name,a,b);A=a.spec['footprint'][2];power=set(a.spec['rail_roles'].values());p.spec['layout_profile']='synthetic_compact_logic_v4_facing'
    for side,flip in [('T',False),('B',True)]:
        for i,(c,x) in enumerate([(a,0),(b,A)]):
            def nam(n):
                if n in power:return n
                if (i==0 and n==a.spec['output']) or (i==1 and n==b.spec['inputs'][1]):return side+'_LINK'
                if (i==0 and n==a.spec['inputs'][0]) or (i==1 and n==b.spec['inputs'][0]):return side+'_EXTRA'
                return side+str(i)+'_'+n
            box=lambda z:[z[0]+x,-z[3] if flip else z[1],z[2]+x,-z[1] if flip else z[3]]
            plan={nam(n):[box(z) for z in vv] for n,vv in c.spec['placement_plan'].items()};required=[dict(net=nam(v['net']),box=box(v['box'])) for v in c.spec['required_SD_connections']]
            rr=[dict(**{**v,'net':nam(v['net']),'box':box(v['box']),'role':side+str(i)+'_'+v['role']}) for v in c.spec['endpoint_roles']]
            scope=box(c.spec['footprint'])
            # Outer power stitch may overlap the edge only at existing rail; all added signal landings are inside actual pin strips.
            p.hard('sd_role_geometry',scope=scope,allowed=plan,required=required)
            p.hard('endpoint_roles',scope=scope,external=[nam(v) for v in [*c.spec['inputs'],c.spec['output']]],power=list(power),local=[nam(v) for v in c.spec['core_box'] if v not in power and v!=c.spec['output']],pin_roles=rr)
            p.hard('local_U_routes',routes=[{**v,'net':nam(v['net']),'box':box(v['box'])} for v in c.spec['local_U_plan']],active_boundary=0,local_nets=[nam(v) for v in c.spec['core_box'] if v not in power and v!=c.spec['output']],require_clear_band=False,scope=scope)
    rowports=[{'net':q['net'],'role':q['role'],'classification':'row_local_output','box':q['box'],'layer':'U'} for q in p.pins if q['layer']=='U' and q['role']=='local_access']
    p.spec['row_endpoint_roles']=rowports;p.hard('row_local_access_role',ports=rowports)
    return p
