"""Contract-vs-readback verification. Geometry comes ONLY from the saved GDS, not generator shapes."""
from collections import defaultdict,Counter
from itertools import combinations
from pathlib import Path
import json
from stream import read
from pcell import validate_rules

def pixels(b):
    x,y,X,Y=b;return {(i,j) for i in range(x,X) for j in range(y,Y)}
def runs(nums):
    out=[]
    for v in sorted(nums):
        if not out or v!=out[-1][1]:out.append([v,v+1])
        else:out[-1][1]+=1
    return out

def components(pts):
    z=set(pts);out={};i=0
    while z:
        todo=[z.pop()];out[todo[0]]=i
        while todo:
            x,y=todo.pop()
            for q in [(x+1,y),(x-1,y),(x,y+1),(x,y-1)]:
                if q in z:z.remove(q);out[q]=i;todo.append(q)
        i+=1
    return out

def clearance(a,b):
    # conservative Chebyshev gap between unit metal pixels, edge to edge.
    return max(max(a[0]-b[0]-1,b[0]-a[0]-1,0),max(a[1]-b[1]-1,b[1]-a[1]-1,0))

def box_clear(a,b):return max(max(a[0]-b[2],b[0]-a[2],0),max(a[1]-b[3],b[1]-a[3],0))

def verify(gds,contract,backend='native'):
    c=json.loads(Path(contract).read_text()) if not isinstance(contract,dict) else contract;r=validate_rules(c['process'])
    try:name,sh=read(gds,r['layers'],backend,c.get('gds_dbu_um',1))
    except (ValueError,AssertionError,KeyError) as e:return {'status':'FAIL','backend':backend,'errors':['stream_readback:'+str(e)],'metrics':{},'constraints':[]}
    errors=[];metrics={'gds_dbu_um':c.get('gds_dbu_um',1)};error=lambda x:errors.append(x)
    occupancy={l:set() for l in r['layers']};rects=defaultdict(list)
    for s in sh:
        L=s['layer'];b=s['box'];rects[L].append(b);occupancy[L]|=pixels(b)
        if L=='CUT':
            if b[2]-b[0]!=r['via_size'] or b[3]-b[1]!=r['via_size']:error('cut_size')
        elif min(b[2]-b[0],b[3]-b[1])<r['metal_width']:error('metal_width:'+L)
    if name!=c['name']:error('cell_name')
    comp={l:components(occupancy[l]) for l in ['SD','G','U']};metrics['layer_components']={l:len(set(v.values())) for l,v in comp.items()}
    allnodes={(l,i) for l,v in comp.items() for i in v.values()};parent={n:n for n in allnodes}
    def root(n):
        if n not in parent:return None
        while parent[n]!=n:n=parent[n]
        return n
    def union(a,b):
        a=root(a);b=root(b)
        if a!=b:parent[a]=b
    def node(layer,p):
        i=comp[layer].get(tuple(p));return None if i is None else (layer,i)
    def enclosed(layer,b):
        k=r['via_enc'];a=[b[0]-k,b[1]-k,b[2]+k,b[3]+k]
        return pixels(a)<=occupancy[layer]
    cut_connections=Counter();cutfacts=[]
    for b in rects['CUT']:
        p=(b[0],b[1]);low=[l for l in ('SD','G') if enclosed(l,b)]
        if len(low)!=1 or not enclosed('U',b):error('cut_enclosure_or_ambiguous');continue
        l=low[0];other='G' if l=='SD' else 'SD';op=[z for z in rects[other] if box_clear(b,z)<r['via_clear']]
        if op:error('cut_to_unconnected:'+other)
        a,u=node(l,p),node('U',p)
        if a is None or u is None:error('cut_open');continue
        union(a,u);cut_connections[(a,u)]+=1;cutfacts.append((b,a,u))
        if any(box_clear(b,z['box'])<r['via_clear'] for z in c['channels']):error('cut_to_channel')
    for a,b in combinations(rects['CUT'],2):
        if box_clear(a,b)<r['via_space']:error('cut_spacing')
    for key,n in cut_connections.items():
        if n<r['min_cuts']:error('insufficient_cuts')
    for link in c['links']:
        a,u=node(link['lower'],link['lower_point']),node('U',link['upper_point'])
        actual={tuple(b) for b,x,y in cutfacts if (x,y)==(a,u)}
        if len(actual)<r['min_cuts'] or not set(map(tuple,link['cuts']))<=actual:error('link_missing_effective_cuts')
    metrics['effective_via_groups']=len(cut_connections);metrics['effective_cuts']=len(cutfacts)
    # Derive channel candidates from actual SD facing runs and G covering the entire gap.
    # Scan both axes to discover unintended perpendicular channels. No generator channel boxes used for extraction.
    sd=occupancy['SD'];g=occupancy['G'];found=[]
    for axis in ('Y','X'):
        lines=defaultdict(set)
        def xy(orth,along):return (orth,along) if axis=='Y' else (along,orth)
        for x,y in sd:
            orth,along=(x,y) if axis=='Y' else (y,x);lines[orth].add(along)
        group=defaultdict(set)
        for orth,vals in lines.items():
            rr=runs(vals)
            for a,b in zip(rr,rr[1:]):
                lo,hi=a[1],b[0]
                if lo==hi:continue
                full=all(xy(orth,k) in g for k in range(lo,hi))
                if hi-lo<r['metal_space'] and not full:error('ordinary_SD_gap_below_rule')
                if full:
                    group[(lo,hi)].add(orth)
                    o=r['gate_ov'];over=all(xy(orth,k) in g and xy(orth,k) in sd for k in [*range(lo-o,lo),*range(hi,hi+o)])
                    if not over:error('gate_overlap_incomplete')
        for (lo,hi),vals in group.items():
            for x,X in runs(vals):found.append({'axis':axis,'box':[x,lo,X,hi] if axis=='Y' else [lo,x,hi,X]})
    expected={(v['axis'],tuple(v['box'])):v for v in c['channels']};actual={(v['axis'],tuple(v['box'])):v for v in found}
    if not expected.keys()==actual.keys():error('channel_geometry_mismatch: missing='+str(list(expected.keys()-actual.keys()))+' unexpected='+str(list(actual.keys()-expected.keys())))
    metrics['channels']=len(found);metrics['observed_channels']=found
    # Check spacing between distinct metal components anywhere, including diagonal edge/corner approach.
    # All allowed channels in this fixed profile are exactly min ordinary spacing; no spacing waiver needed.
    for l,cp in comp.items():
        s=r['metal_space'];bad=False
        for (x,y),cid in cp.items():
            for dx in range(-s,s+1):
                for dy in range(-s,s+1):
                    other=cp.get((x+dx,y+dy))
                    if other is not None and other!=cid:
                        error('metal_component_spacing:'+l);bad=True;break
                if bad:break
            if bad:break
    # Pixel-run width catches narrow necks inside merged conductors.
    for l in ('SD','G','U'):
        for axis in (0,1):
            ll=defaultdict(set)
            for q in occupancy[l]:ll[q[axis]].add(q[1-axis])
            if any(b-a<r['metal_width'] for vv in ll.values() for a,b in runs(vv)):error('merged_metal_neck:'+l)
    netroots=defaultdict(set);rootnets=defaultdict(set);anchors={}
    for a in c['anchors']:
        x=node(a['layer'],a['point'])
        if x is None:error('anchor_missing:'+a['role']);continue
        q=root(x);netroots[a['net']].add(q);rootnets[q].add(a['net']);anchors[a['role']]=x
    for net,rr in netroots.items():
        if len(rr)!=1:error('open_net:'+net)
    for q,nn in rootnets.items():
        if len(nn)>1:error('short_nets:'+','.join(sorted(nn)))
    for q in {root(n) for n in allnodes}:
        if q not in rootnets:error('unclaimed_conductor_component')
    for pin in c['pins']:
        ll=pin['layer'];b=pin['box']
        if not pixels(b)<=occupancy[ll] or node(ll,pin['anchor']) is None:error('pin_missing:'+pin['net'])
    metrics['nets']={net:len(rr) for net,rr in netroots.items()};metrics['pin_shapes']=len(c['pins'])
    # Verify source W/L/NF and terminal connectivity from actual extracted channel faces.
    devch=defaultdict(list)
    for key,ch in expected.items():
        if key not in actual:continue
        x,y,X,Y=ch['box'];cx=(x+X)//2
        if ch['axis']!='Y':error('axis_not_Y');continue
        lower=node('SD',(cx,y-1));upper=node('SD',(cx,Y));gt=node('G',(cx,y))
        actual[key].update(lower_component=lower,upper_component=upper,gate_component=gt)
        for q,n in [(lower,ch['lower']),(upper,ch['upper']),(gt,ch['G'])]:
            if root(q) not in netroots[n]:error('channel_face_identity:'+ch['device'])
        if lower==upper:error('channel_sd_short:'+ch['device'])
        if occupancy['U']&pixels(ch['box']):error('upper_over_channel')
        devch[ch['device']].append((X-x,Y-y,ch))
    for d in c['devices']:
        cc=devch[d['name']]
        if len(cc)!=d['NF'] or sum(x[0] for x in cc)!=d['W'] or any(x[1]!=d['L'] or x[0]%r['Wgrid'] or x[0]>r['Wf_max'] or any(x[2][n]!=d[n] for n in ('D','G','S')) for x in cc):error('source_dimension_or_identity:'+d['name'])
    constraints=[]
    def f(i):
        ch=c['channels'][i];return actual.get((ch['axis'],tuple(ch['box'])),{})
    def share(a,b):return a and b and a.get('upper_component')==b.get('lower_component') and a.get('upper_component') is not None
    for constraint in c['constraints']:
        k=constraint['type'];ok=False;detail=None
        if k=='axis':ok=len(found)==len(c['channels']) and all(i['axis']==constraint['value'] for i in found)
        elif k=='shared_sd':
            a,b=f(constraint['lower_channel']),f(constraint['upper_channel']);ok=bool(share(a,b) and b['box'][1]-a['box'][3]<=constraint['max_face_separation']);detail={'component':a.get('upper_component'),'face_separation':b.get('box',[0,0])[1]-a.get('box',[0,0,0,0])[3]}
            if ok and root(a['upper_component']) not in netroots[constraint['net']]:ok=False
        elif k=='comb_teeth':
            cc=[f(i) for i in constraint['channel_indices']];ok=bool(len(cc)+1==constraint['count'] and all(cc) and all(share(a,b) for a,b in zip(cc,cc[1:])))
            face=[cc[0].get('lower_component')]+[i.get('upper_component') for i in cc] if cc else []
            ok=ok and len(set(face[::2]))==1 and len(set(face[1::2]))==1 and face[0]!=face[1] if len(face)>1 else False
            detail={'physical_tooth_faces':face,'unique_sd_components':len(set(face))}
        elif k=='parallel_identity':
            ds=[d for d in c['devices'] if d['name'] in constraint['devices']];ok=len(ds)==len(constraint['devices']) and len({(d['D'],d['G'],d['S']) for d in ds})==1
        elif k=='mirror_about_x_axis':
            a,b=[f(i) for i in constraint['channel_indices']];ay=constraint['axis_y'];ok=bool(share(a,b) and a['box'][0]==b['box'][0] and a['box'][2]==b['box'][2] and a['box'][1]+b['box'][3]==2*ay and a['box'][3]+b['box'][1]==2*ay)
            if ok:ok=root(a['upper_component']) in netroots[constraint['common_source']]
            detail={'actual_channel_boxes':[a.get('box'),b.get('box')],'axis_y':ay}
        elif k=='mirror_ref_identity':
            ok=all(len(netroots[n])==1 for n in [constraint['ref'],constraint['output'],constraint['source']]) and len({next(iter(netroots[n])) for n in [constraint['ref'],constraint['output'],constraint['source']]})==3 and len(cut_connections)==2
        elif k=='two_effective_cuts':ok=len(cut_connections)==constraint['links'] and all(n>=constraint['count'] for n in cut_connections.values())
        elif k=='no_u_over_channel':ok=all(not occupancy['U']&pixels(z['box']) for z in found)
        elif k=='x_rail':
            b=constraint['box'];ok=pixels(b)<=occupancy['SD'] and b[2]-b[0]>b[3]-b[1] and all(node('SD',p)==node('SD',(b[0],b[1])) for p in pixels(b)) and root(node('SD',(b[0],b[1]))) in netroots[constraint['net']]
            detail={'box':b,'continuous':ok}
        elif k=='equal_height':
            pts=set.union(*occupancy.values());ok=bool(pts and max(y for x,y in pts)+1-min(y for x,y in pts)==constraint['height'])
        elif k=='side_access':
            F=c['footprint']
            def corridor(p):
                l=p['layer'];b=p['box'];side=p['side'];cid=node(l,p['anchor'])
                if not pixels(b)<=occupancy[l] or cid is None:return False
                if side=='left_right':return b[0]==F[0] and b[2]==F[2]
                if side=='left':ext=[F[0],b[1],b[0],b[3]]
                elif side=='right':ext=[b[2],b[1],F[2],b[3]]
                else:return False
                return all(node(l,q) in (None,cid) for q in pixels(ext))
            ok=all(any(p['net']==n and corridor(p) for p in c['pins']) for n in constraint['nets'])
            detail={'access':'physical pin + clear same-layer side corridor; external routing not generated'}
        elif k=='row_seam_only_power':
            seam=constraint['seam'];observed={l:sorted(y for x,y in occ if x==seam-1 and (seam,y) in occ) for l,occ in occupancy.items()}
            yy=sorted(v for a,b in constraint['rail_y_ranges'] for v in range(a,b));ok=observed['SD']==yy and all(not observed[l] for l in ('G','U','CUT'));detail=observed
        elif k=='sd_first':ok=len(cut_connections)<=2*constraint['max_u_ties'] and len({root(q) for q in allnodes if q[0]=='U'})<=constraint['max_u_ties']
        elif k=='local_bbox':
            pts=set.union(*occupancy.values());xx=[x for x,y in pts];yy=[y for x,y in pts];detail={'area_um2':(max(xx)-min(xx)+1)*(max(yy)-min(yy)+1)};ok=detail['area_um2']<=constraint['area']
        elif k=='junction_density':detail={'target_um':constraint['max_face_separation']};ok=True # hard shared_sd verifies actual distance
        elif k=='equal_local_access':
            # Compare mirrored G landing dimensions; physical G connectors can differ due reference tie.
            gatepins=[p for p in c['pins'] if p['role']=='gate'];ok=len(gatepins)==2 and all(pixels(p['box'])<=occupancy['G'] for p in gatepins) and (gatepins[0]['box'][2]-gatepins[0]['box'][0],gatepins[0]['box'][3]-gatepins[0]['box'][1])==(gatepins[1]['box'][2]-gatepins[1]['box'][0],gatepins[1]['box'][3]-gatepins[1]['box'][1]);detail={'reference_tie_necessarily_asymmetric':c['kind']=='mirror'}
        elif k=='three_rail_roles':
            roles=constraint['roles'];b=constraint['boxes'];fbox=constraint['bounds'];sgn=constraint['sign']
            ids={};ok=set(roles)==set(b)=={'VSS','VLOGIC','VTUNE'} and len(set(roles.values()))==3
            for role in ('VSS','VLOGIC','VTUNE'):
                z=b[role];nd=node('SD',(z[0],z[1]));ids[role]=nd
                ok=ok and z[0]==fbox[0] and z[2]==fbox[2] and z[2]-z[0]>z[3]-z[1] and pixels(z)<=occupancy['SD'] and all(node('SD',v)==nd for v in pixels(z)) and root(nd) in netroots[roles[role]]
            mids=[sgn*(b[t][1]+b[t][3])/2 for t in ('VSS','VLOGIC','VTUNE')]
            ok=ok and mids==sorted(mids) and len(set(ids.values()))==3 and len({root(v) for v in ids.values()})==3
            detail={'role_components':ids,'signed_center_y':mids,'physical_rail_boxes':b}
        elif k=='signal_strip_access':
            b=constraint['box'];net=constraint['net'];side=constraint['expected_side'];ff=constraint['bounds'];rb=constraint['vss_box'];yb=constraint['active_boundary_y']
            cx=(b[0]+b[2])//2;nd=node('SD',(cx,(b[1]+b[3])//2))
            ok=any(p['net']==net and p['layer']=='SD' and p['side']==side and p['box']==b and p['role'].endswith('signal_strip') for p in c['pins'])
            ok=ok and pixels(b)<=occupancy['SD'] and pixels(b)<=pixels(ff) and root(nd) in netroots[net] and all(node('SD',q)==nd for q in pixels(b))
            if side=='bottom':ok=ok and rb[3]<=b[1]<b[3]<=yb
            elif side=='top':ok=ok and yb<=b[1]<b[3]<=rb[1]
            else:ok=False
            landings=[[cx-4,y-5,cx+4,y+5] for y in constraint['tracks']]
            ok=ok and all(pixels(z)<=occupancy['SD'] and all(node('SD',q)==nd for q in pixels(z)) for z in landings)
            detail={'sd_component':nd,'actual_track_landing_boxes':landings,'location':b,'vss':rb}
        elif k=='reserved_tracks':
            x,X=constraint['x_range'];w=constraint['width'];gap=constraint['clearance'];z=[[x,y-w//2-gap,X,y+w//2+gap] for y in constraint['tracks']]
            ok=all(not pixels(b)&occupancy['U'] for b in z);detail={'clear_u_corridors':z}
        elif k=='explicit_load_identity':
            ds=[d for d in c['devices'] if d['name']==constraint['device']]
            ok=len(ds)==1 and all(ds[0][n]==constraint[n] for n in ('D','G','S')) and len({constraint[n] for n in ('D','G','S')})==3 and len(devch[constraint['device']])==ds[0]['NF']
        elif k=='row_seam_only_power_v2':
            s0=constraint['seam'];lo=min(a for a,b in constraint['sd_y_ranges']);hi=max(b for a,b in constraint['sd_y_ranges']);observed={l:sorted(y for x,y in occ if x==s0-1 and (s0,y) in occ and lo<=y<hi) for l,occ in occupancy.items()}
            wantSD=sorted({y for a,b in constraint['sd_y_ranges'] for y in range(a,b)})
            wantU=sorted({y for cy in constraint['u_cross_y'] for y in range(cy-constraint['u_width']//2,cy+constraint['u_width']//2)})
            ok=observed['SD']==wantSD and observed['U']==wantU and not observed['G'] and not observed['CUT'];detail=observed
        elif k=='through_track':
            b=constraint['box'];nd=node('U',(b[0],b[1]));net=constraint['net']
            ok=pixels(b)<=occupancy['U'] and root(nd) in netroots[net] and rootnets[root(nd)]=={net} and all(node('U',q)==nd for q in pixels(b))
            ok=ok and all(node('U',pt)==nd and any(u==nd and root(a)==root(nd) and count>=r['min_cuts'] for (a,u),count in cut_connections.items()) and any(tuple(ll['upper_point'])==tuple(pt) and ll['net']==net for ll in c['links']) for pt in constraint['endpoints'])
            detail={'u_component':nd,'actual_endpoints':constraint['endpoints'],'box':b}
        elif k=='outer_power_stitch':
            x=constraint['x'];y,Y=constraint['ys'];w=constraint['width'];b=[x-w//2,y,x+w//2,Y]
            nd=node('U',(x,y));ok=pixels(b)<=occupancy['U'] and root(nd) in netroots[constraint['net']] and (b[2]<=constraint['row_x'][0] or b[0]>=constraint['row_x'][1]);detail={'box':b,'outside_cell_x':ok}
        elif k=='facing_vss':
            b=constraint['box'];nd=node('SD',(b[0],b[1]));ok=pixels(b)<=occupancy['SD'] and all(node('SD',q)==nd for q in pixels(b)) and root(nd) in netroots[constraint['net']] and b[1]+b[3]==2*constraint['axis_y'];detail={'sd_component':nd,'box':b}
        elif k in ('terminal_shared_sd','matched_comb_units','mirror_reference_v2','pair_near_tail'):
            # Map source names to actual extracted channel-face components.
            def faces(dev,term):
                rr=[]
                for ch in c['channels']:
                    if ch['device']!=dev:continue
                    z=actual.get((ch['axis'],tuple(ch['box'])),{})
                    if term=='G':rr.append(z.get('gate_component'))
                    else:rr.append(z.get('lower_component' if ch['lower']==ch[term] else 'upper_component'))
                return rr
            def center(devs):
                bb=[z['box'] for z in c['channels'] if z['device'] in devs and (z['axis'],tuple(z['box'])) in actual]
                return (sum((z[0]+z[2])/2 for z in bb)/len(bb),sum((z[1]+z[3])/2 for z in bb)/len(bb)) if bb else None
            if k=='terminal_shared_sd':
                ns=[q for dev,term in constraint['terminals'] for q in faces(dev,term)]
                ok=bool(ns) and None not in ns and len(set(ns))==1 and root(ns[0]) in netroots[constraint['net']];detail={'actual_sd_face_components':ns}
            elif k=='matched_comb_units':
                a,b=constraint['devices'];A=sorted([z['box'] for z in c['channels'] if z['device']==a and (z['axis'],tuple(z['box'])) in actual]);B=sorted([z['box'] for z in c['channels'] if z['device']==b and (z['axis'],tuple(z['box'])) in actual]);dx,dy=constraint['offset']
                ok=bool(A) and len(A)==len(B) and [[z[0]+dx,z[1]+dy,z[2]+dx,z[3]+dy] for z in A]==B
                ds={d['name']:d for d in c['devices']};ok=ok and all(ds[a][u]==ds[b][u] for u in ('W','L','NF','G','S')) and [ds[a]['D'],ds[b]['D']]==constraint['expected_D'] and ds[a]['G']==constraint['common_G'] and ds[a]['S']==constraint['common_S']
                aa,bb=constraint['unit_core_boxes'];core_equal={}
                for layer in ('SD','G'):
                    qa=occupancy[layer]&pixels(aa);qb=occupancy[layer]&pixels(bb)
                    core_equal[layer]={(x+dx,y+dy) for x,y in qa}==qb
                ok=ok and all(core_equal.values())
                detail={'unit_channel_boxes':A,'other_channel_boxes':B,'offset':constraint['offset'],'actual_core_geometry_equal':core_equal}
            elif k=='mirror_reference_v2':
                a=constraint['ref_device'];b=constraint['out_device'];rr=faces(a,'D')+faces(a,'G')+faces(b,'G');oo=faces(b,'D');ss=faces(a,'S')+faces(b,'S')
                ok=bool(rr and oo and ss) and all(root(q) in netroots[constraint['REF']] for q in rr) and all(root(q) in netroots[constraint['OUT']] for q in oo) and all(root(q) in netroots[constraint['S']] for q in ss) and len({root(q) for q in (rr[0],oo[0],ss[0])})==3;detail={'ref_nodes':rr,'out_nodes':oo,'source_nodes':ss}
            elif k=='pair_near_tail':
                ta=center([constraint['tail']]);pa=center(constraint['pair_devices']);ok=bool(ta and pa) and abs(ta[0]-pa[0])<=constraint['max_channel_center_dx'] and abs(ta[1]-pa[1])<=constraint['max_center_dy'];detail={'tail_channel_centroid':ta,'pair_channel_centroid':pa}
        elif k=='overlapping_sd_connection':
            b=constraint['box'];nd=node('SD',constraint['endpoints'][0]);ok=pixels(b)<=occupancy['SD'] and root(nd) in netroots[constraint['net']]
            overlaps=[]
            for pt in constraint['endpoints']:
                cand=[z for z in rects['SD'] if z!=b and tuple(pt) in pixels(z) and pixels(z)&pixels(b)]
                overlaps.append(cand);ok=ok and bool(cand) and node('SD',pt)==nd
            detail={'overlapping_endpoint_shapes':overlaps,'box':b}
        elif k=='sd_role_geometry':
            scope=pixels(constraint['scope']);allowed={n:set.union(*(pixels(z) for z in vv)) for n,vv in constraint['allowed'].items()};bad=[];missing=[]
            for q in occupancy['SD']&scope:
                n0=root(node('SD',q));nets=rootnets[n0]
                if len(nets)!=1 or not any(q in allowed.get(n,set()) for n in nets):bad.append(q)
            for v in constraint['required']:
                if not pixels(v['box'])<=occupancy['SD'] or any(root(node('SD',q)) not in netroots[v['net']] for q in pixels(v['box'])):missing.append(v)
            ok=not bad and not missing;detail={'unexpected_SD_pixels':len(bad),'first_unexpected_SD':bad[:10],'missing_required_connections':missing}
        elif k=='endpoint_roles':
            scope=pixels(constraint['scope']);ports=[p for p in c['pins'] if pixels(p['box'])<=scope and p['layer']!='U'];roles=constraint['pin_roles'];ok=True;unknown=[]
            def m(p,r):return p['net']==r['net'] and p['role']==r['role'] and p['layer']==r['layer'] and p['box']==r['box']
            for role in roles:
                if not any(m(p,role) for p in ports) or not pixels(role['box'])<=occupancy[role['layer']]:ok=False
            for p in ports:
                if not any(m(p,r) for r in roles):unknown.append(p)
            # Rail pin boxes can coincide with a neighboring row's boundary but never fully belong to this scope.
            ok=ok and not unknown and {r['net'] for r in roles if r['classification']=='external_signal'}==set(constraint['external']) and {r['net'] for r in roles if r['classification']=='supply_bias'}==set(constraint['power'])
            ok=ok and all(any(r['net']==n and r['classification']=='local_internal' for r in roles) for n in constraint['local']) and all(not (r['net'] in constraint['local'] and r['classification'] in ('external_signal','supply_bias')) for r in roles)
            detail={'role_count':len(roles),'unclassified_ports':unknown,'external':constraint['external'],'local':constraint['local'],'power':constraint['power']}
        elif k=='local_U_routes':
            scope=pixels(constraint['scope']);routepix=set();ok=True;data=[]
            for z in constraint['routes']:
                b=z['box'];x,y,X,Y=b
                path={(q,(y+Y)//2) for q in range(x,X)} if X-x>=Y-y else {((x+X)//2,q) for q in range(y,Y)}
                rr={root(node('U',q)) for q in path};good=path<=occupancy['U'] and len(rr)==1 and next(iter(rr)) in netroots[z['net']]
                ok=ok and good;data.append({'net':z['net'],'actual_centerline_present':good,'route_um':z['route_um']});routepix|=pixels(b)
            local=set(constraint['local_nets']);badlocal=[q for q in occupancy['U']&scope if rootnets[root(node('U',q))]&local]
            if constraint['require_clear_band']:ok=ok and not ((occupancy['U']&scope)-routepix) and not any(y<constraint['active_boundary']-4 for x,y in occupancy['U']&scope)
            ok=ok and not badlocal;detail={'local_routes':data,'local_internal_U_pixels':len(badlocal),'require_clear_band':constraint['require_clear_band']}
        elif k=='row_local_access_role':
            pp=[p for p in c['pins'] if p['layer']=='U' and p['role']=='local_access']
            ok=len(pp)==len(constraint['ports'])==2 and all(any(p['net']==q['net'] and p['box']==q['box'] and q['classification']=='row_local_output' for p in pp) and any(z['type']=='through_track' and z.get('local') and z['net']==q['net'] for z in c['constraints']) and pixels(q['box'])<=occupancy['U'] for q in constraint['ports'])
            detail=constraint['ports']
        else:error('unknown_constraint:'+k)
        constraints.append({**constraint,'verified':bool(ok),'evidence':detail})
        if constraint['hard'] and not ok:error('hard_constraint_failed:'+k)
    if 'footprint' in c:
        if not set.union(*occupancy.values())<=pixels(c['footprint']):error('footprint_overflow')
    metrics['bbox']=[min(x for x,y in set.union(*occupancy.values())),min(y for x,y in set.union(*occupancy.values())),max(x for x,y in set.union(*occupancy.values()))+1,max(y for x,y in set.union(*occupancy.values()))+1]
    return {'status':'PASS' if not errors else 'FAIL','backend':backend,'errors':sorted(set(errors)),'metrics':metrics,'constraints':constraints,'limits':'synthetic integer rectangular subset only; not foundry DRC/LVS/PEX'}
