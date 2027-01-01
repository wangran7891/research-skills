"""Reviewed synthetic composition templates, derived from v1 + blind retest.
No general P&R; geometry is bounded to the explicit process schema.
"""
import copy
from pcell import Primitive,RULES,Hold,series,diff_pair,tft,valid_width,validate_rules

def device(name,D,G,S,W):return dict(name=name,D=D,G=G,S=S,W=W,L=4,NF=1)
def _ceil4(x):return (x+3)//4*4
def h(p,l,x,X,y,w=4):
    if x==X:return
    p.rect(l,[min(x,X),y-w//2,max(x,X),y+w//2])
def v(p,l,x,y,Y,w=4):
    if y==Y:return
    p.rect(l,[x-w//2,min(y,Y),x+w//2,max(y,Y)])
def link(p,net,layer,x,y,vertical=False):
    # Each helper constructs a legal double-via landing. Its connection to existing geometry is verified, not assumed.
    if layer not in ('SD','G'):raise Hold('Unsupported lower link layer')
    b=[x-4,y-5,x+4,y+5] if vertical else [x-5,y-4,x+5,y+4]
    p.rect(layer,b);p.rect('U',b)
    cuts=([[x-1,y-3,x+1,y-1],[x-1,y+1,x+1,y+3]] if vertical else [[x-3,y-1,x-1,y+1],[x+1,y-1,x+3,y+1]])
    for c in cuts:p.rect('CUT',c)
    p.anchor(net,layer,[x,y],'via_'+net);p.anchor(net,'U',[x,y],'viaU_'+net)
    p.links.append(dict(net=net,lower=layer,upper='U',cuts=cuts,lower_point=[x,y],upper_point=[x,y]))

def transform(p,name,dx=0,dy=0,flip=False,net=lambda n:n,prefix=''):
    """Physical pixel half-open reflection about y=dy/2 after translation.
    Retains raw local topology constraints; assembly-level rail/track constraints rebuilt by caller.
    """
    q=Primitive(name,p.kind,p.r)
    pt=lambda x:[x[0]+dx,dy-x[1]-1 if flip else x[1]+dy]
    box=lambda b:[b[0]+dx,dy-b[3] if flip else b[1]+dy,b[2]+dx,dy-b[1] if flip else b[3]+dy]
    for s in p.sh:q.rect(s['layer'],box(s['box']))
    for a in p.anchors:q.anchor(net(a['net']),a['layer'],pt(a['point']),prefix+a['role'])
    for a in p.pins:
        side={'bottom':'top','top':'bottom'}.get(a['side'],a['side']) if flip else a['side']
        q.pins.append({**a,'net':net(a['net']),'box':box(a['box']),'anchor':pt(a['anchor']),'role':prefix+a['role'],'side':side})
    for d in p.devices:q.devices.append({**d,'name':prefix+d['name'],**{i:net(d[i]) for i in ['D','G','S']}})
    for a in p.ch:q.ch.append({**a,'device':prefix+a['device'],'box':box(a['box']),**{i:net(a[i]) for i in ['D','G','S']},'lower':net(a['upper' if flip else 'lower']),'upper':net(a['lower' if flip else 'upper'])})
    for a in p.links:q.links.append({**a,'net':net(a['net']),'cuts':[box(b) for b in a['cuts']],'lower_point':pt(a['lower_point']),'upper_point':pt(a['upper_point'])})
    if 'footprint' in p.spec:q.spec['footprint']=box(p.spec['footprint'])
    for a in p.constraints:
        if a['type']=='shared_sd':q.constraints.append({**a,'net':net(a['net']),'lower_channel':a['upper_channel'] if flip else a['lower_channel'],'upper_channel':a['lower_channel'] if flip else a['upper_channel']})
        elif a['type']=='comb_teeth':q.constraints.append({**a,'channel_indices':list(reversed(a['channel_indices'])) if flip else a['channel_indices'],'sd_nets':[net(n) for n in a['sd_nets']]})
        elif a['type']=='mirror_about_x_axis':q.constraints.append({**a,'axis_y':dy-a['axis_y'] if flip else a['axis_y']+dy,'channel_indices':list(reversed(a['channel_indices'])) if flip else a['channel_indices'],'common_source':net(a['common_source'])})
        elif a['type']=='axis':q.constraints.append(copy.deepcopy(a))
    return q

def merge(p,q):
    if p.r!=q.r:raise Hold('Mixed profile')
    if set(d['name'] for d in p.devices)&set(d['name'] for d in q.devices):raise Hold('Device name collision')
    n=len(p.ch);p.sh+=q.sh;p.anchors+=q.anchors;p.devices+=q.devices;p.ch+=q.ch;p.pins+=q.pins;p.links+=q.links
    for a in q.constraints:
        if a['type']=='shared_sd':p.constraints.append({**a,'lower_channel':a['lower_channel']+n,'upper_channel':a['upper_channel']+n})
        elif a['type'] in ('comb_teeth','mirror_about_x_axis'):p.constraints.append({**a,'channel_indices':[v+n for v in a['channel_indices']]})
        else:p.constraints.append(copy.deepcopy(a))

def _rail_constraints(p,roles,bounds,rail_boxes,sign):
    p.hard('three_rail_roles',roles=roles,boxes=rail_boxes,sign=sign,bounds=bounds)
    for role,b in rail_boxes.items():p.hard('x_rail',net=roles[role],box=b)

def _port(p,n,b,side,tracks,bounds,rail_box,active_y):
    p.hard('signal_strip_access',net=n,box=b,expected_side=side,tracks=tracks,bounds=bounds,vss_box=rail_box,active_boundary_y=active_y)

def logic3(name,devices,electrodes,rail_roles=None,height=144,tracks=(20,32,44),rules=None):
    """One/two pull-device series graph plus an explicit enhancement load. 3 active-independent rails.
    Terminal identities from supplied devices; no transistor polarity or functional/level assertion.
    """
    r=validate_rules(dict(RULES if rules is None else rules))
    roles=dict(rail_roles or {'VSS':'VSS','VLOGIC':'VLOGIC','VTUNE':'VTUNE'})
    if set(roles)!={'VSS','VLOGIC','VTUNE'} or len(set(roles.values()))!=3:raise Hold('Require three distinct named rail roles')
    n=len(devices)
    if n not in (2,3) or len(electrodes)!=n+1 or electrodes[0]!=roles['VSS'] or electrodes[-1]!=roles['VLOGIC']:raise Hold('Only one/two pull devices and one enhancement load between VSS/VLOGIC')
    ds=devices
    if ds[-1]['D']!=roles['VLOGIC'] or ds[-1]['S']!=electrodes[-2] or ds[-1]['G']!=roles['VTUNE']:raise Hold('Load must explicitly carry D=VLOGIC, G=VTUNE, S=output')
    if any(d['D']!=electrodes[j+1] or d['S']!=electrodes[j] for j,d in enumerate(ds[:-1])):raise Hold('Pull-device D/S ordering required')
    if len(set(d['G'] for d in ds))!=n or set(d['G'] for d in ds)&set(electrodes) or roles['VTUNE'] in electrodes:raise Hold('Separate enhancement gate and signal gates required')
    if len(set(electrodes))!=len(electrodes):raise Hold('Distinct serial electrode nets required')
    tr=list(tracks)
    if len(tr)!=3 or any(type(q)!=int or q%4 for q in tr) or tr[0]<20 or min(b-a for a,b in zip(tr,tr[1:]))<12:raise Hold('Three track centers on 4 um grid, starts >=20, pitch >=12')
    if type(height)!=int or height%4 or height<144:raise Hold('Height >=144 on 4 um grid')
    bottom=height-28-(n+1)*16-n*4
    if tr[-1]+4>bottom+12:raise Hold('Signal corridor overlaps routed active region')
    # Preserve benchmark geometry for original widths but derive all x placements from maximum physical finger width.
    M=max(valid_width(d['W'],r) for d in ds)//2;cx=_ceil4(max(44,M+36));gx=cx+M+28;sx0=_ceil4(max(96,gx+16));sxT=_ceil4(gx+16)
    xs=[sx0+20*j for j in range(n-1)]
    W=_ceil4(max(xs[-1]+12,sxT+12));H=height
    raw=series(name,ds,electrodes,r);p=transform(raw,name,cx,bottom);p.kind='logic3';p.spec['kind']='logic3'
    rb={'VSS':[0,0,W,8],'VLOGIC':[0,H-28,W,H-20],'VTUNE':[0,H-8,W,H]}
    for role,b in rb.items():p.pin(roles[role],'SD',b,'rail_'+role,'both')
    v(p,'SD',cx,4,bottom+8,4);v(p,'SD',cx,H-36,H-24,4)
    yout=bottom+20*(n-1)+8;out=electrodes[-2];pin_hi=tr[-1]+4;port_boxes={}
    h(p,'SD',12,cx-M-8,yout,8);v(p,'SD',12,16,yout,8)
    ob=[8,12,16,pin_hi+1] # enough for 8x10 cut landing, including uppermost track +5
    p.pin(out,'SD',ob,'signal_strip','bottom');port_boxes[out]=ob
    for j,d in enumerate(ds[:-1]):
        gy=bottom+18+20*j;sx=xs[j]
        link(p,d['G'],'G',gx,gy);h(p,'U',gx,sx,gy,8);link(p,d['G'],'SD',sx,gy)
        v(p,'SD',sx,16,gy,8);b=[sx-4,12,sx+4,pin_hi+1];p.pin(d['G'],'SD',b,'signal_strip','bottom');port_boxes[d['G']]=b
    gy=bottom+18+20*(n-1);link(p,roles['VTUNE'],'G',gx,gy);h(p,'U',gx,sxT,gy,8);v(p,'U',sxT,gy,H-4,8);link(p,roles['VTUNE'],'SD',sxT,H-4,vertical=False)
    f=[0,0,W,H];p.spec.update(footprint=f,rail_roles=roles,rail_boxes=rb,signal_side='VSS',tracks=tr,port_boxes=port_boxes,output=out,inputs=[d['G'] for d in ds[:-1]],load_device=ds[-1]['name'],layout_profile='synthetic_3rail_v2',function_claim='explicit_connection_graph_only')
    p.hard('axis',value='Y');p.hard('no_u_over_channel');_rail_constraints(p,roles,f,rb,1)
    for net,b in port_boxes.items():_port(p,net,b,'bottom',tr,f,rb['VSS'],bottom+16)
    p.hard('reserved_tracks',tracks=tr,x_range=[0,W],width=4,clearance=4)
    p.hard('explicit_load_identity',device=ds[-1]['name'],D=roles['VLOGIC'],G=roles['VTUNE'],S=out)
    p.hard('equal_height',height=H)
    return p

def logic3_inv(name,Wpull,Wload,height=144,tracks=(20,32,44),rules=None):
    return logic3(name,[device('PD','Y','A','VSS',Wpull),device('LOAD','VLOGIC','VTUNE','Y',Wload)],['VSS','Y','VLOGIC'],height=height,tracks=tracks,rules=rules)

def logic3_nand(name,Wbottom,Wtop,Wload,height=144,tracks=(20,32,44),rules=None):
    return logic3(name,[device('PDB','X','B','VSS',Wbottom),device('PDA','Y','A','X',Wtop),device('LOAD','VLOGIC','VTUNE','Y',Wload)],['VSS','X','Y','VLOGIC'],height=height,tracks=tracks,rules=rules)

def facing_rows(name,left,right):
    """Exactly two same-height INV/NAND style primitives per row. Mirrored facing row with VSS inward.
    Two intercell through tracks + one local NAND output pin per row. Does not route arbitrary nets.
    """
    if any(p.kind!='logic3' for p in (left,right)) or left.r!=right.r or len(left.spec['inputs'])!=1 or len(right.spec['inputs'])!=2:raise Hold('Only one-input plus two-input logic3 cells')
    a,b=left,right;A=a.spec['footprint'][2];W=A+b.spec['footprint'][2];H=a.spec['footprint'][3];tr=a.spec['tracks'];roles=a.spec['rail_roles']
    if b.spec['footprint'][3]!=H or b.spec['tracks']!=tr or b.spec['rail_roles']!=roles:raise Hold('Facing rows require equal height, track and rail-role contracts')
    p=Primitive(name,'facing_rows',a.r);p.spec.update(layout_profile='synthetic_3rail_v2',row_bounds=[[0,-H,W,0],[0,0,W,H]],rail_roles=roles,tracks=tr)
    power=set(roles.values())
    for side,flip,sign in [('T',False,1),('B',True,-1)]:
        def netmap(i,c):
            def nn(n):
                if n in power:return n
                if (i==0 and n==a.spec['output']) or (i==1 and n==b.spec['inputs'][1]):return side+'_LINK'
                if (i==0 and n==a.spec['inputs'][0]) or (i==1 and n==b.spec['inputs'][0]):return side+'_EXTRA'
                return side+str(i)+'_'+n
            return nn
        rail_boxes={}
        pins={}
        for i,(c,x) in enumerate([(a,0),(b,A)]):
            nam=netmap(i,c);q=transform(c,c.name,x,0,flip,nam,side+str(i)+'_');merge(p,q)
            f=q.spec['footprint'];rb={}
            for role,bb in c.spec['rail_boxes'].items():
                bb=[bb[0]+x,-bb[3] if flip else bb[1],bb[2]+x,-bb[1] if flip else bb[3]]
                rb[role]=bb
                if role not in rail_boxes:rail_boxes[role]=bb[:]
                else:rail_boxes[role][2]=bb[2]
            for PP in q.pins:
                if PP['role'].endswith('signal_strip'):
                    # Original physical strip survives reflection, with role and source identity.
                    nn=PP['net'];pins[(i,nn)]=PP['box'];active=min(z['box'][1] for z in q.ch) if sign==1 else max(z['box'][3] for z in q.ch)
                    _port(p,nn,PP['box'],'bottom' if sign==1 else 'top',[sign*v for v in tr],f,rb['VSS'],active)
        f=[0,0,W,H] if sign==1 else [0,-H,W,0];_rail_constraints(p,roles,f,rail_boxes,sign)
        p.hard('row_seam_only_power_v2',seam=A,sd_y_ranges=[list(bb[1::2]) for bb in rail_boxes.values()],u_cross_y=[sign*tr[0],sign*tr[1]],u_width=4)
        for net,j in [(side+'_LINK',0),(side+'_EXTRA',1)]:
            b0,b1=pins[(0,net)],pins[(1,net)]
            x1=(b0[0]+b0[2])//2;x2=(b1[0]+b1[2])//2;y=sign*tr[j]
            h(p,'U',x1,x2,y,4);link(p,net,'SD',x1,y,True);link(p,net,'SD',x2,y,True)
            p.hard('through_track',net=net,box=[x1,y-2,x2,y+2],endpoints=[[x1,y],[x2,y]])
        net=side+'1_'+b.spec['output'];bb=pins[(1,net)];x=(bb[0]+bb[2])//2;y=sign*tr[2];X=A+min(60,b.spec['footprint'][2]-12)
        link(p,net,'SD',x,y,True);h(p,'U',x,X,y,4);p.pin(net,'U',[X-8,y-2,X,y+2],'local_access','horizontal')
        p.hard('through_track',net=net,box=[x,y-2,X,y+2],endpoints=[[x,y]],local=True)
    # Outer power stitches: signal corridor never crossed by vertical U except beyond cell x extents.
    for role,x,y,edge in [('VLOGIC',-12,H-24,0),('VTUNE',W+12,H-4,W)]:
        net=roles[role]
        for yy in (y,-y):
            h(p,'SD',x,edge+(-4 if x>edge else 4),yy,8);link(p,net,'SD',x,yy)
        v(p,'U',x,-y,y,8)
        p.hard('outer_power_stitch',net=net,x=x,ys=[-y,y],row_x=[0,W],width=8)
    p.hard('axis',value='Y');p.hard('no_u_over_channel')
    p.hard('facing_vss',net=roles['VSS'],box=[0,-8,W,8],axis_y=0)
    return p

def multifinger_mirror(name,W,NF,REF,OUT,S,pair_W=None,pair_gates=('INP','INM'),pair_drains=('OUTP','OUTM'),rules=None):
    """Matched identical local combs; nearby D=G reference and separate output.
    Optional mirrored NF1 common-source differential pair joined directly to mirror output SD bus.
    """
    r=validate_rules(dict(RULES if rules is None else rules))
    if len({REF,OUT,S})!=3:raise Hold('REF/OUT/S distinct')
    if type(NF)!=int or NF<1 or NF>16 or type(W)!=int or W%NF:raise Hold('Integer 1..16 NF and exact width')
    wf=valid_width(W//NF,r);M=wf//2;pitch=wf+40;gx=-M+4;refx=M+18
    p=Primitive(name,'multifinger_mirror_pair' if pair_W is not None else 'multifinger_mirror',r)
    for n,x,D in [('REF',0,REF),('TAIL' if pair_W is not None else 'OUT',pitch,OUT)]:
        q=tft(n,W,r['L'],NF,D,REF,S,r,device=n);q=transform(q,n,x,0);merge(p,q)
        v(p,'G',x+gx,-16,-4,8);link(p,REF,'G',x+gx,-16)
        p.pin(S,'SD',[x-M-12,0,x-M-4,16],'supply','left')
    sx=-M-8
    v(p,'SD',sx,-28,8,8);h(p,'SD',sx,pitch+sx,-28,8);v(p,'SD',pitch+sx,-28,8,8)
    # one real shared SD supply root and local reference D=G via route, no U on channel
    h(p,'SD',M+8,refx,28,12);link(p,REF,'SD',refx,28,True);v(p,'U',refx,-16,28,8);h(p,'U',gx,pitch+gx,-16,8)
    p.pin(REF,'SD',[refx-4,23,refx+4,33],'external_reference','right')
    tail='TAIL' if pair_W is not None else 'OUT'
    p.hard('matched_comb_units',devices=['REF',tail],offset=[pitch,0],expected_D=[REF,OUT],common_G=REF,common_S=S,unit_core_boxes=[[-M-12,0,M+12,20*NF+16],[pitch-M-12,0,pitch+M+12,20*NF+16]])
    p.hard('terminal_shared_sd',terminals=[['REF','S'],[tail,'S']],net=S)
    p.hard('mirror_reference_v2',ref_device='REF',out_device=tail,REF=REF,OUT=OUT,S=S)
    if pair_W is not None:
        PW=valid_width(pair_W,r)
        if len(set([REF,OUT,S,*pair_gates,*pair_drains]))!=7:raise Hold('Pair input/output and mirror external nets must not alias')
        py=_ceil4((20*NF+16)//2);px=pitch+M+12+PW//2+12+8
        pair=diff_pair('PAIR',PW,pair_gates[0],pair_gates[1],pair_drains[0],pair_drains[1],OUT,r)
        pair=transform(pair,'PAIR',px,py-28,prefix='PAIR_');merge(p,pair)
        x0=pitch+M+8;x1=px-PW//2-8
        # Embed overlap at both terminals, not merely touch a corner.
        h(p,'SD',x0,x1,py,8)
        p.hard('terminal_shared_sd',terminals=[[tail,'D'],['PAIR_M1','S'],['PAIR_M2','S']],net=OUT)
        p.hard('overlapping_sd_connection',net=OUT,box=[x0,py-4,x1,py+4],endpoints=[[x0,py],[x1-1,py]])
        p.hard('pair_near_tail',tail=tail,pair_devices=['PAIR_M1','PAIR_M2'],max_channel_center_dx=px-pitch,max_center_dy=4)
    p.hard('axis',value='Y');p.hard('no_u_over_channel')
    return p
