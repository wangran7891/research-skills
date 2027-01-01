"""Physical electrode occurrence graph. Logical net may appear at multiple physical levels.
Explicit source-device partition into local adjacent-level kernels; outboard actual U joins.
"""
from pathlib import Path
from collections import defaultdict,Counter
from itertools import combinations
import json,copy
from packer import (source_graph,pack_slots,level_slots,valid_spans,GraphLayout,gate_components,
                    _linebox,_local_tie,_choose_SD_site,_landing_geometry,load,savej,canonical,band)
from process_profile import validate,bounds,Hold,allowed_L,overlap_for
from verify3 import gap,overlap,contains,intervals
from stream import read

def partition_graph(spec,profile,policy):
    exact=policy.startswith("exact_"); policy=policy.removeprefix("exact_")
    ds=spec['devices'];kernels=spec['kernels'];aliases=spec.get('physical_end_aliases',{})
    if not 1<=len(ds)<=48 or len({d['name'] for d in ds})!=len(ds):raise Hold('Bounded 1..48 source devices, unique ids')
    if not 1<=len(kernels)<=4 or len({k['id'] for k in kernels})!=len(kernels):raise Hold('Bounded 1..4 explicit source kernels')
    dk={d['name']:d for d in ds};assigned=[n for k in kernels for n in k['devices']]
    if Counter(assigned)!=Counter(dk.keys()):raise Hold('Kernels must partition exact source devices once')
    source=[];phys=[];edges=[];infos=[];occ={};level_offset=0;slot_offset=0;placement_bands=defaultdict(dict)
    for k in kernels:
        if set(k)!={'id','devices','root','orientation'} or k['orientation'] not in ('up','down'):raise Hold('Kernel schema/orientation')
        sub={'devices':[dk[n] for n in k['devices']],'physical_end_aliases':aliases,'root':k['root']}
        p,src,pp,ee,bb,lev=source_graph(sub,profile);depth=len(bb)
        if not 2<=depth<=4:raise Hold('Each explicit source kernel requires 2..4 channel bands')
        # Side-by-side uses canonical local root-low for each kernel; stacked uses explicit orientation.
        flip=policy=='stacked' and k['orientation']=='down'
        if policy not in ('stacked','side_by_side','side_grouped'):raise Hold('Unknown policy')
        start=level_offset if policy=='stacked' else 0
        mapping={}
        for n,l in lev.items():
            glob=start+(depth-l if flip else l);id=n+'@'+str(glob)
            mapping[n]=id
            if id not in occ:occ[id]=dict(id=id,net=n,level=glob,kernels=[])
            occ[id]['kernels'].append(k['id'])
        if not exact and policy in ('side_by_side','side_grouped'):
            hh,K=pack_slots(bb,ee,'run_separated' if policy=='side_grouped' else 'packed');local_slots={n:v+slot_offset for h in hh for n,v in h.items()};slot_offset+=K
        for e in ee:
            # Preserve exact source end order; only physical placement orientation can flip.
            e['kernel']=k['id'];e['local_band']=e['band'];e['logical_low']=e['high'] if flip else e['low'];e['logical_high']=e['low'] if flip else e['high']
            e['low']=mapping[e['logical_low']];e['high']=mapping[e['logical_high']]
            e['band']=occ[e['low']]['level'];e['physical_end_order']='D_low' if e['logical_low']==e['D'] else 'S_low'
            if not exact and policy in ('side_by_side','side_grouped'):placement_bands[e['band']][e['id']]=local_slots[e['id']]
            edges.append(e)
        source+=src;phys+=pp;infos.append(dict(id=k['id'],devices=k['devices'],root=k['root'],specified_orientation=k['orientation'],actual_orientation='down' if flip else 'up',depth=depth,first_level=start,last_level=start+depth,occurrences=mapping))
        if policy=='stacked':level_offset+=depth
    if len(edges)>64:raise Hold('Bounded 64 physical channel fingers')
    maxband=max(z['band'] for z in edges)+1;groups=[[e for e in edges if e['band']==i] for i in range(maxband)]
    if any(not b for b in groups):raise Hold('Empty channel band')
    if exact:
        place,K={},0
    elif policy=='stacked':
        hist,K=pack_slots(groups,edges,'packed');place={n:v for z in hist for n,v in z.items()}
    else:
        hist=[placement_bands[j] for j in range(maxband)];place={n:v for z in hist for n,v in z.items()};K=slot_offset
        eb={e['id']:e for e in edges};prev={}
        for h in hist:
            if not valid_spans(level_slots(prev,h,eb)):raise Hold('Side-by-side electrode intervals interlace; use another partition')
            prev=h
        if not valid_spans(level_slots(prev,{},eb)):raise Hold('Side final intervals interlace')
    return p,source,phys,edges,groups,occ,infos,place,K

def actual_bounds(P):
    return min(z['box'][0] for z in P.sh),max(z['box'][2] for z in P.sh)

def _cut_clear(P,cuts,other,extra=[]):
    r=P.r;b=P.b
    for z in cuts:
        if any(gap(z,q)<r['via_other_clear'] for q in other):return False
        if any(gap(z,q)<r['via_space'] for q in [s['box'] for s in P.sh if s['layer']=='CUT']+extra):return False
        if any(gap(z,ch['box'])<r['via_channel_clear'] or (r['channel_clear_strict'] and gap(z,ch['box'])==r['via_channel_clear']) for ch in P.ch):return False
    return True
def _emit_spine(P,net,sites,route_box,kind):
    # Sites already verified geometrically; emit actual local SD/G extension and U landings,
    # effective CUTs and continuous pad-width U spine, then independent readback checks.
    for v in sites:
        l=v['layer'];P.netrect(l,v['access'],net,kind+'_access');P.netrect(l,v['pad'],net,kind+'_lower_landing');P.netrect('U',v['pad'],net,kind+'_U_landing')
        for q in v['cuts']:P.rect('CUT',q)
        P.anchor(net,l,v['point'],kind+'_'+l);P.anchor(net,'U',v['point'],kind+'_U')
        P.links.append(dict(net=net,lower=l,upper='U',cuts=v['cuts'],lower_point=v['point'],upper_point=v['point']))
    P.netrect('U',route_box,net,kind+'_outboard_U_spine')

def _outside_spine(P,net,items,kind,side_preference=None):
    """items: each separate SD occurrence or G component requiring legal outboard access.
    Try both physical sides, route only if each complete actual access can be placed.
    """
    r=P.r;b=P.b;m=r['metal_width'];s=r['metal_space'];ll=b['via_landing_long'];ls=b['via_landing_short'];clear=b['access_clearance'];a,A=actual_bounds(P);candidates=[]
    for side in ('left','right'):
        xx=a-clear-ll if side=='left' else A+clear+ll
        sites=[];failed=False;extra=[]
        for it in items:
            # SD item has actual trunk; G item selects an outermost edge of that component.
            if it['layer']=='SD':
                trunk=it['trunk'];y=it['center_y'];start=trunk[0]+m//2 if side=='left' else trunk[2]-m//2
                pad,cuts=_landing_geometry(P,xx,y);yl,yh=band(y,ls);access=[min(start,pad[0]),yl,max(start+1,pad[2]),yh]
                other=[z for n,vv in P.gshape.items() for z in vv]
                obstacles=[q for n,vv in P.sshape.items() if n!=net for q in vv]
            else:
                ee=it['edges'];e=min(ee,key=lambda q:(q['box'][0],q['band'])) if side=='left' else max(ee,key=lambda q:(q['box'][2],-q['band']))
                x,y0,X,Y=e['box'];y=(y0+Y)//2;pad,cuts=_landing_geometry(P,xx,y)
                ov=overlap_for(P.p,e['L']);access=[pad[0],y0-ov,x+m,Y+ov] if side=='left' else [X-m,y0-ov,pad[2],Y+ov]
                other=[z for n,vv in P.sshape.items() for z in vv]
                obstacles=[q for n,vv in P.gshape.items() if n!=net for q in vv]
            if any(gap(v,q)<s for v in (access,pad) for q in obstacles) or not _cut_clear(P,cuts,other,extra):failed=True;break
            extra+=cuts;sites.append(dict(layer=it['layer'],point=[xx,y],pad=pad,cuts=cuts,access=access,source=it.get('id'),kind=kind))
        if failed:continue
        route=[min(z['pad'][0] for z in sites),min(z['pad'][1] for z in sites),max(z['pad'][2] for z in sites),max(z['pad'][3] for z in sites)]
        if any(overlap(route,z['box']) for z in P.ch):continue
        uobs=[z['box'] for z in P.route if z['layer']=='U' and z['net']!=net]
        if any(gap(route,q)<s for q in uobs):continue
        length=sum(q['access'][2]-q['access'][0] for q in sites)+(route[3]-route[1])
        candidates.append((0 if side==side_preference else 1 if side_preference else 0,length,side,sites,route))
    if not candidates:raise Hold('No legal outboard join for repeated net '+net)
    _,length,side,sites,route=min(candidates,key=lambda q:q[:3]);_emit_spine(P,net,sites,route,kind)
    return dict(net=net,kind=kind,side=side,sites=sites,route_box=route,nominal_span=length)

def generate(spec,profile,policy=None,candidate_rank=0):
    policy=policy or spec.get('policy','stacked');pp,source,phy,edges,bands,occ,kernels,place,K=partition_graph(spec,profile,policy)
    P=GraphLayout(spec['name'],pp,spec);r=P.r;b=P.b;T=b['electrode_thickness'];m=r['metal_width'];s=r['metal_space'];o=b['gate_overlap'];ll=b['via_landing_long'];clear=b['access_clearance']
    logical_SD={v['net'] for v in occ.values()};has_local=any(e['G'] in logical_SD for e in edges)
    # External repeated-net spines are outboard, not a per-slot extra lane. Only nearby D=G-like ties
    # require the conservative interior lane of V7. Gate access width/space remains real.
    pitch=max(e['Wf'] for e in edges)+s+m+(ll+clear+s+m if has_local else 0)
    exact=policy.startswith('exact_');placement=None
    if exact:
        from variable_order import solve,solve_side
        finalists=solve_side(bands,edges,pp,kernels) if policy=="exact_side_by_side" and len(kernels)>1 else solve(bands,edges,pp)
        if candidate_rank>=len(finalists):raise Hold('No such alternative rank')
        placement=finalists[candidate_rank];place={n:i for z in placement['order'] for i,n in enumerate(z)}
        K=placement['slot_count'];pitch=None
    # Physical electrode levels are derived from actual longest used drawn gap in EACH band.
    # Individual channels stay exact, centered in the common per-band gap zone. Integer
    # coordinate parity can shift a center by at most 0.5 um, never changes drawn L.
    level_bases=[0];band_plans=[]
    for j,B in enumerate(bands):
        ML=max(e['L'] for e in B);start=level_bases[-1]+T;end=start+ML
        band_plans.append(dict(band=j,start_y=start,end_y=end,max_drawn_L=ML,used_drawn_L=sorted({e['L'] for e in B}),electrode_thickness=T))
        level_bases.append(end)
    for d in phy:P.device(d['name'],d['D'],d['G'],d['S'],d['W_drawn'],d['NF'],d['L_drawn'])
    for e in edges:
        slot=place[e['id']];x,X=bounds(e['Wf']);cx=placement['x'][e['id']]-x if exact else slot*pitch;z=band_plans[e['band']];L=e['L'];y=z['start_y']+(z['max_drawn_L']-L)//2
        e.update(slot=slot,cx=cx,box=[cx+x,y,cx+X,y+L],gate_overlap=overlap_for(P.p,L),band_center_twice=z['start_y']+z['end_y'])
    inc=defaultdict(list)
    for e in edges:inc[e['low']].append((e,'top'));inc[e['high']].append((e,'bottom'))
    # Opposing same-net straps of DIFFERENT gate identities must not share one central G strip.
    # Reserve separate G sublevels within the actual same-SD electrode; widen only the physical
    # SD trunk when both faces need a strap. No invented rail or G short.
    sf=defaultdict(set)
    for B in bands:
        oo=sorted(B,key=lambda z:z['slot'])
        for a,c in zip(oo,oo[1:]):
            if a['G']==c['G']:
                if a['low']==c['low']:sf[a['low']].add('top')
                elif a['high']==c['high']:sf[a['high']].add('bottom')
    offset=(m+s+1)//2
    islands={}
    for id,v in sorted(occ.items(),key=lambda q:(q[1]['level'],q[0])):
        net=v['net'];base=level_bases[v['level']];cy=base+T//2;split=len(sf[id])==2
        thick=m+2*offset if split else m;yl,yh=band(cy,thick)
        if yl<base+o or yh>base+T-o:raise Hold('Electrode band too shallow for separate opposing G straps')
        contacts=[]
        for e,face in inc[id]:
            x,y,X,Y=e['box'];q=[x,yl,X,y] if face=='top' else [x,Y,X,yh]
            P.netrect('SD',q,net,'channel_face_electrode');contacts.append(dict(finger=e['id'],face=face,box=q))
        x=min(q['box'][0] for q in contacts);X=max(q['box'][2] for q in contacts);tr=[x,yl,X,yh];P.netrect('SD',tr,net,'local_shared_SD_trunk');anchor=[(x+X)//2,cy];P.anchor(net,'SD',anchor,'occurrence_'+id);P.n_pin(net,'SD',[x,yl,x+m,yh],'occurrence_probe_'+id)
        islands[id]=dict(**v,center_y=cy,trunk=tr,contacts=contacts,anchor=anchor,opposing_strap_split=split,strap_offset=offset if split else 0)
    for j,e in enumerate(edges):
        x,y,X,Y=e['box'];ov=e['gate_overlap'];P.netrect('G',[x,y-ov,X,Y+ov],e['G'],'active_gate');P.channel(e['device'],e['D'],e['G'],e['S'],e['box'],e['logical_low'],e['logical_high']);e['channel_index']=j
    direct=[]
    for a,c in combinations(edges,2):
        if a['G']!=c['G']:continue
        x=max(a['box'][0],c['box'][0]);X=min(a['box'][2],c['box'][2]);lo,hi=sorted((a,c),key=lambda e:e['band'])
        if hi['band']==lo['band']+1 and lo['high']==hi['low'] and X-x>=m:
            xx=x+(X-x)//2;q=_linebox((xx,(lo['box'][1]+lo['box'][3])//2),(xx,(hi['box'][1]+hi['box'][3])//2),m)
            P.netrect('G',q,a['G'],'direct_vertical_G_on_shared_SD');direct.append(dict(net=a['G'],fingers=[a['id'],c['id']],kind='vertical_G',box=q))
    for B in bands:
        ordered=sorted(B,key=lambda e:e['slot'])
        for a,c in zip(ordered,ordered[1:]):
            if a['G']!=c['G']:continue
            shared=a['low'] if a['low']==c['low'] else a['high'] if a['high']==c['high'] else None
            if shared is None:
                lo=max(a['box'][1],c['box'][1]);hi=min(a['box'][3],c['box'][3])
                if hi-lo<m:continue
                yy=lo+m//2+(hi-lo-m)//2;q=_linebox((a['cx'],yy),(c['cx'],yy),m);P.netrect('G',q,a['G'],'direct_horizontal_G_in_channel_band');direct.append(dict(net=a['G'],fingers=[a['id'],c['id']],kind='horizontal_G',box=q));continue
            cy=islands[shared]['center_y']+(islands[shared]['strap_offset'] if shared==a['low'] else -islands[shared]['strap_offset'])
            for e in (a,c):
                gy=(e['box'][1]+e['box'][3])//2;P.netrect('G',_linebox((e['cx'],gy),(e['cx'],cy),m),e['G'],'G_branch_on_shared_SD')
            q=_linebox((a['cx'],cy),(c['cx'],cy),m);P.netrect('G',q,a['G'],'direct_horizontal_G_on_shared_SD');direct.append(dict(net=a['G'],fingers=[a['id'],c['id']],kind='shared_SD_G_strap',box=q,shared_SD=shared))
    # Gate connectivity: connected external G gets a real local access; disconnected external
    # G components become an actual outboard U spine. Local SD/G tie uses incident occurrence.
    ge=defaultdict(list)
    for e in edges:ge[e['G']].append(e)
    multi_gate={};localties=[]
    for net,ee in sorted(ge.items(),key=lambda z:(z[0] in logical_SD,z[0])):
        g,u=gate_components(P,net);groups=defaultdict(list)
        for e in ee:
            pt=[e['cx'],e['box'][1]];ids={u.root(i) for i,q in enumerate(g) if q[0]<=pt[0]<q[2] and q[1]<=pt[1]<q[3]}
            if len(ids)!=1:raise Hold('Gate component not identifiable')
            groups[next(iter(ids))].append(e)
        if net not in logical_SD:
            if len(groups)==1:
                e=min(ee,key=lambda z:(z['band'],z['slot']));x,y,X,Y=e['box'];ov=e['gate_overlap'];P.n_pin(net,'G',[X,y-ov,X+m,Y+ov],'gate_access','right')
            else:multi_gate[net]=list(groups.values())
        else:
            for gg,elist in groups.items():
                eligible=[e for e in elist if net in (e['logical_low'],e['logical_high'])]
                if not eligible:raise Hold('Non-adjacent SD-to-G component unsupported '+net)
                e=min(eligible,key=lambda z:(z['band'],z['slot']));id=e['low'] if e['logical_low']==net else e['high'];x,y,X,Y=e['box'];ov=e['gate_overlap'];gy=(y+Y)//2;candidates=[]
                for direction,viax in [('right',X+clear+ll//2),('left',x-clear-(ll-ll//2))]:
                    gx0=viax-ll//2;gx1=gx0+ll;ag=[X-m,y-ov,gx1,Y+ov] if direction=='right' else [gx0,y-ov,x+m,Y+ov]
                    try:
                        snd,mid,vert=_choose_SD_site(P,net,islands[id],e,viax,gy,T,ag);candidates.append((abs(snd-gy)+abs(viax-e['cx']),direction,viax,snd,mid,vert,ag))
                    except Hold:pass
                if not candidates:raise Hold('No clear local SD-G lane '+net)
                _,direction,viax,snd,mid,vert,ag=min(candidates);P.netrect('G',ag,net,'local_G_access');P.netrect('SD',mid,net,'local_SD_access_horizontal');P.netrect('SD',vert,net,'local_SD_access_vertical');_local_tie(P,e,occ[id]['level'],viax,gy,snd,net,e['slot']);localties.append(dict(net=net,occurrence=id,finger=e['id']))
    # Explicit logical net vs physical occurrence joins. Same-level same-net already merged.
    grouped=defaultdict(list)
    for id,z in islands.items():grouped[z['net']].append(z)
    joins=[]
    for j,(net,vv) in enumerate(sorted(grouped.items())):
        if len(vv)>1:
            q=_outside_spine(P,net,[dict(layer='SD',id=z['id'],trunk=z['trunk'],center_y=z['center_y']) for z in vv],'repeated_SD_join','left' if j%2==0 else 'right')
            q['occurrences']=[z['id'] for z in vv];joins.append(q);P.hard('repeated_electrode_join',net=net,occurrences=q['occurrences'],anchors=[z['anchor'] for z in vv],route_box=q['route_box'],sites=q['sites'])
    gatejoins=[]
    for j,(net,vv) in enumerate(sorted(multi_gate.items())):
        # Prefer side opposite rail spine (clearance check still controls acceptance).
        q=_outside_spine(P,net,[dict(layer='G',id='G_component_'+str(i),edges=z) for i,z in enumerate(vv)],'nonlocal_G_join','right')
        gatejoins.append(q);P.hard('nonlocal_G_join',net=net,channel_indices=[e['channel_index'] for z in vv for e in z],route_box=q['route_box'],sites=q['sites'])
        z=q['sites'][0];P.n_pin(net,'G',z['pad'],'nonlocal_gate_access',q['side'])
    for id,z in islands.items():
        P.hard('electrode_cluster',net=z['net'],occurrence=id,level=z['level'],channel_faces=[dict(channel=e['channel_index'],side='lower' if face=='top' else 'upper') for e,face in inc[id]],anchor=z['anchor'],trunk=z['trunk'])
    for q in direct:P.hard('direct_G_link',net=q['net'],box=q['box'],kind=q['kind'],fingers=q['fingers'])
    for id,z in islands.items():
        if z['opposing_strap_split']:
            lo=[q for q in direct if q.get('shared_SD')==id and (q['box'][1]+q['box'][3])/2<z['center_y']]
            hi=[q for q in direct if q.get('shared_SD')==id and (q['box'][1]+q['box'][3])/2>z['center_y']]
            P.hard('opposing_gate_sublevels',occurrence=id,lower=lo,upper=hi,SD_trunk=z['trunk'])
    for net,ee in ge.items():
        if net not in logical_SD and net not in multi_gate:P.hard('physical_gate_cluster',net=net,channel_indices=[e['channel_index'] for e in ee])
    P.hard('mixed_band_geometry',bands=band_plans,level_bases=level_bases,electrode_thickness=T);P.hard('axis',value='Y');P.hard('no_u_over_channel');P.hard('source_mapping',source_devices=source,aliases=spec.get('physical_end_aliases',{}));P.hard('exact_kernel_partition',kernels=kernels,source_devices=[d['name'] for d in source])
    ext=spec.get('ports',[])
    if not set(ext)<=logical_SD|set(ge):raise Hold('Unknown source port')
    P.meta.update(source_devices=source,physical_end_aliases=spec.get('physical_end_aliases',{}),edge_assignment=edges,electrode_occurrences=islands,electrode_levels={id:z['level'] for id,z in islands.items()},kernels=kernels,band_plans=band_plans,level_bases=level_bases,slot_pitch=pitch,slot_count=K,policy=policy,physical_gate_links=direct,repeated_SD_joins=joins,nonlocal_G_joins=gatejoins,local_ties=localties,ports_requested=ext,local_port_claim='actual physical metal access, no global pad escape',placement_search='bounded exact edge partition + electrode interval beam')
    if exact:P.meta.update(placement_search='bounded exact consecutive branch order + variable-width difference constraints + integer trunk minimization',variable_placement={k:v for k,v in placement.items() if k not in ('links','by')})
    if spec.get('source_provenance') is not None:P.meta['source_provenance']=spec['source_provenance']
    return P
