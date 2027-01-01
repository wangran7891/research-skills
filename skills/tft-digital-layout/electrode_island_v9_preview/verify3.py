"""Independent flat rectangle readback, exact integer orthogonal interval geometry."""
from pathlib import Path
from collections import defaultdict,Counter
from itertools import combinations
import json
from stream import read
from process_profile import validate,budgets,allowed_L,overlap_for

def merged(vals):
    out=[]
    for a,b in sorted(vals):
        if not out or a>out[-1][1]:out.append([a,b])
        else:out[-1][1]=max(out[-1][1],b)
    return out
def intervals(rects,axis):
    out=defaultdict(list)
    for b in rects:
        a,c=(0,1) if axis=='Y' else (1,0)
        for q in range(b[a],b[a+2]):out[q].append((b[c],b[c+2]))
    return {k:merged(v) for k,v in out.items()}
def fully(rr,a,b):return any(x<=a and B>=b for x,B in rr)
def contains(lines,b):return all(fully(lines.get(x,[]),b[1],b[3]) for x in range(b[0],b[2]))
def point_in(b,p):return b[0]<=p[0]<b[2] and b[1]<=p[1]<b[3]
def projection(a,b):return min(a[2],b[2])-max(a[0],b[0]),min(a[3],b[3])-max(a[1],b[1])
def gap(a,b):
    dx,dy=projection(a,b);return max(0,-dx,-dy)
def touch(a,b):
    dx,dy=projection(a,b);return dx>=0 and dy>=0 and (dx>0 or dy>0)
def overlap(a,b):
    dx,dy=projection(a,b);return dx>0 and dy>0

class UF:
    def __init__(self,keys):self.p={k:k for k in keys}
    def root(self,k):
        if k not in self.p:return None
        while self.p[k]!=k:k=self.p[k]
        return k
    def join(self,a,b):
        x,y=self.root(a),self.root(b)
        if x!=y:self.p[x]=y

def verify(gds,contract,backend='native'):
    c=json.loads(Path(contract).read_text(encoding='utf-8-sig')) if not isinstance(contract,dict) else contract;p=validate(c['profile']);r=p['rules'];B=budgets(p);LL=allowed_L(p)
    errors=[];err=lambda e:errors.append(e)
    try:name,sh=read(gds,p['layers'],backend,c['gds_dbu_um'])
    except (ValueError,AssertionError,KeyError) as ex:return dict(status='FAIL',backend=backend,errors=['stream_readback:'+str(ex)],metrics={},constraints=[])
    if name!=c['name']:err('cell_name')
    if c['budgets']!=B:err('budget_mismatch')
    if c.get('dimensions',{}).get('drawn_only') is not True or c.get('dimensions',{}).get('etched_dimensions')!='UNKNOWN_NO_TRANSFORM':err('dimension_metadata_invalid')
    rects={l:[] for l in p['layers']}
    for z in sh:
        q=z['box'];l=z['layer'];rects[l].append(q)
        if l=='CUT':
            if q[2]-q[0]!=r['via_size'] or q[3]-q[1]!=r['via_size']:err('cut_size')
        elif min(q[2]-q[0],q[3]-q[1])<r['metal_width']:err('metal_width:'+l)
    lines={l:{a:intervals(rects[l],a) for a in ('Y','X')} for l in ('SD','G','U')}
    phys={l:UF(range(len(rects[l]))) for l in ('SD','G','U')}
    for l,uf in phys.items():
        for i,j in combinations(range(len(rects[l])),2):
            if touch(rects[l][i],rects[l][j]):uf.join(i,j)
        if any(y-x<r['metal_width'] for a in ('Y','X') for rr in lines[l][a].values() for x,y in rr):err('merged_metal_neck:'+l)
    def node(l,pt):
        vv={phys[l].root(i) for i,q in enumerate(rects[l]) if point_in(q,pt)}
        return (l,next(iter(vv))) if len(vv)==1 else None
    def nrect(l,i):return (l,phys[l].root(i))
    allnodes={nrect(l,i) for l in phys for i in range(len(rects[l]))};u=UF(allnodes)
    # Derive all gated opposite SD gaps on both axes, independent of expected channel metadata.
    observed=[]
    for axis in ('Y','X'):
        grp=defaultdict(list);sd=lines['SD'][axis];g=lines['G'][axis]
        for q,rr in sd.items():
            for a,b in zip(rr,rr[1:]):
                lo,hi=a[1],b[0]
                if not fully(g.get(q,[]),lo,hi):continue
                # G must cover the entire gap; record even if registration incomplete or wrong length.
                grp[(lo,hi)].append((q,q+1))
                if hi-lo not in LL:err('unexpected_drawn_gap_length:'+str(hi-lo))
                ov=overlap_for(p,hi-lo) if hi-lo in LL else r['gate_overlap_min']
                if not fully(g.get(q,[]),lo-ov,hi+ov) or a[0]>lo-ov or b[1]<hi+ov:err('gate_registration_incomplete')
        for (lo,hi),rr in grp.items():
            for x,X in merged(rr):
                observed.append(dict(axis=axis,box=[x,lo,X,hi] if axis=='Y' else [lo,x,hi,X]))
    actual={(z['axis'],tuple(z['box'])):z for z in observed};expected={(z['axis'],tuple(z['box'])):z for z in c['channels']}
    if len(expected)!=len(c['channels']):err('duplicate_expected_channel')
    if actual.keys()!=expected.keys():err('channel_geometry_mismatch:missing='+str(list(expected.keys()-actual.keys()))+' unexpected='+str(list(actual.keys()-expected.keys())))
    # Ordinary spacing exemption: a specific rectangle pair's opposing Y-facing projected segment must
    # be covered entirely by independently extracted AND declared expected channel geometry of L.
    # Rectangular pairs with diagonal proximity or side gaps are never exempt.
    waived=[];bad=[]
    for l in phys:
        for i,j in combinations(range(len(rects[l])),2):
            a,b=rects[l][i],rects[l][j]
            if nrect(l,i)==nrect(l,j):continue
            if gap(a,b)>=r['metal_space']:continue
            dx,dy=projection(a,b);ok=False
            if l=='SD' and dx>0 and dy<0 and -dy in LL:
                x=max(a[0],b[0]);X=min(a[2],b[2]);lo=min(a[3],b[3]);hi=max(a[1],b[1])
                k0=[k for k in actual.keys()&expected.keys() if k[0]=='Y' and k[1][1]==lo and k[1][3]==hi and k[1][0]<=x and k[1][2]>=X]
                ok=bool(k0)
                if ok:waived.append(dict(gap=[x,lo,X,hi],actual_channel=list(k0[0][1])))
            if not ok:bad.append(dict(layer=l,boxes=[a,b],clearance=gap(a,b)));err('ordinary_spacing:'+l)
    # Also scan merged SD runs: narrow same-component voids outside channels must not be waived by connectivity.
    for axis in ('Y','X'):
        for q,rr in lines['SD'][axis].items():
            for a,b in zip(rr,rr[1:]):
                lo,hi=a[1],b[0]
                if hi-lo>=r['metal_space']:continue
                ok=axis=='Y' and hi-lo in LL and any(k[0]=='Y' and k[1][1]==lo and k[1][3]==hi and k[1][0]<=q<k[1][2] for k in actual.keys()&expected.keys())
                if not ok:err('ordinary_SD_run_gap')
    for l in ('G','U'):
        for axis in ('Y','X'):
            if any(b[0]-a[1]<r['metal_space'] for rr in lines[l][axis].values() for a,b in zip(rr,rr[1:])):err('ordinary_run_gap:'+l)
    # Physical via connectivity and clearance; do not permit same electrical net to waive geometry.
    cuts=rects['CUT'];groups=Counter();facts=[]
    for a,b in combinations(cuts,2):
        if gap(a,b)<r['via_space']:err('cut_spacing')
    for cut in cuts:
        e=r['via_enclosure'];pad=[cut[0]-e,cut[1]-e,cut[2]+e,cut[3]+e]
        low=[l for l in ('SD','G') if contains(lines[l]['Y'],pad)]
        if len(low)!=1 or not contains(lines['U']['Y'],pad):err('cut_enclosure_or_ambiguous');continue
        l=low[0];other='G' if l=='SD' else 'SD'
        if any(gap(cut,q)<r['via_other_clear'] for q in rects[other]):err('cut_to_other_conductor')
        for z in observed:
            gg=gap(cut,z['box'])
            if gg<r['via_channel_clear'] or (r['channel_clear_strict'] and gg==r['via_channel_clear']):err('cut_to_channel')
        a=node(l,cut[:2]);b=node('U',cut[:2])
        if a is None or b is None:err('via_open');continue
        u.join(a,b);groups[(a,b)]+=1;facts.append((cut,a,b))
    for k,n in groups.items():
        if n<r['min_cuts']:err('insufficient_cuts')
    for q in c['links']:
        a=node(q['lower'],q['lower_point']);b=node('U',q['upper_point']);gg={tuple(v) for v,x,y in facts if x==a and y==b}
        if len(gg)<r['min_cuts'] or not set(map(tuple,q['cuts']))<=gg:err('expected_via_contact_missing')
    # Anchors assign nets only AFTER physical connectivity is extracted.
    nr=defaultdict(set);rn=defaultdict(set)
    for a in c['anchors']:
        n=node(a['layer'],a['point'])
        if n is None:err('anchor_missing:'+a['role']);continue
        rr=u.root(n);nr[a['net']].add(rr);rn[rr].add(a['net'])
    for n,rr in nr.items():
        if len(rr)!=1:err('open_net:'+n)
    for rr,nn in rn.items():
        if len(nn)>1:err('short_nets:'+','.join(sorted(nn)))
    for rr in {u.root(z) for z in allnodes}:
        if rr not in rn:err('unclaimed_conductor_component')
    for a in c['pins']:
        if not contains(lines[a['layer']]['Y'],a['box']) or u.root(node(a['layer'],a['anchor'])) not in nr[a['net']]:err('pin_geometry_or_identity')
    devch=defaultdict(list)
    for k in actual.keys()&expected.keys():
        z=expected[k];o=actual[k];x,y,X,Y=z['box'];cx=(x+X)//2
        if z['axis']!='Y':err('wrong_axis');continue
        low=node('SD',[cx,y-1]);high=node('SD',[cx,Y]);G=node('G',[cx,y]);o.update(lower_component=low,upper_component=high,gate_component=G)
        for a,n in [(low,z['lower']),(high,z['upper']),(G,z['G'])]:
            if u.root(a) not in nr[n]:err('channel_terminal_identity:'+z['device'])
        if low==high or u.root(low)==u.root(high):err('channel_SD_short')
        if any(overlap(q,z['box']) for q in rects['U']):err('U_over_channel')
        devch[z['device']].append((X-x,Y-y,z))
    for d in c['devices']:
        cc=devch[d['name']];decl=d['L_drawn'];want=decl if isinstance(decl,list) else [decl]*d['NF']
        if len(cc)!=d['NF'] or len(want)!=d['NF'] or sorted(L for w,L,z in cc)!=sorted(want) or sum(w for w,L,z in cc)!=d['W_drawn'] or any(L not in LL or w%r['W_grid'] or w>r['Wf_max'] or w<r['metal_width'] or any(z[n]!=d[n] for n in ('D','G','S')) for w,L,z in cc):err('device_dimension_identity:'+d['name'])
        if isinstance(decl,list):
            ee=[e for e in c.get('edge_assignment',[]) if e['device']==d['name']]
            if len(ee)!=len(want) or sorted(e['finger'] for e in ee)!=list(range(len(want))) or any(e['L']!=want[e['finger']] or ('Y',tuple(e['box'])) not in actual or e['box'][3]-e['box'][1]!=want[e['finger']] for e in ee):err('explicit_finger_length_identity:'+d['name'])
    report=[]
    def f(i):
        z=c['channels'][i];return actual.get((z['axis'],tuple(z['box'])),{})
    def share(a,b):return a.get('upper_component') is not None and a.get('upper_component')==b.get('lower_component')
    for k in c['constraints']:
        typ=k['type'];ok=False;detail=None
        if typ=='axis':ok=len(actual)==len(expected) and all(z['axis']==k['value'] for z in observed)
        elif typ=='comb_teeth':
            zz=[f(i) for i in k['channel_indices']];faces=[zz[0].get('lower_component')]+[z.get('upper_component') for z in zz];ok=len(faces)==k['count'] and None not in faces and len(set(faces[::2]))==len(set(faces[1::2]))==1 and faces[0]!=faces[1] and all(share(a,b) for a,b in zip(zz,zz[1:])) and u.root(faces[0]) in nr[k['S']] and u.root(faces[1]) in nr[k['D']];detail=faces
        elif typ=='parallel_identity':
            ds=[d for d in c['devices'] if d['name'] in k['devices']];ok=len(ds)==len(k['devices']) and len({(d['D'],d['G'],d['S'],d['W_drawn']) for d in ds})==1
        elif typ=='shared_sd':
            a,b=f(k['lower_channel']),f(k['upper_channel']);ok=share(a,b) and b['box'][1]-a['box'][3]<=k['max_face_separation'] and u.root(a['upper_component']) in nr[k['net']];detail={'physical_component':a.get('upper_component'),'separation':b.get('box',[0,0])[1]-a.get('box',[0,0,0,0])[3]}
        elif typ=='mirror_about_x_axis':
            a,b=[f(i) for i in k['channel_indices']];q=k['axis_y'];ok=share(a,b) and a['box'][0]==b['box'][0] and a['box'][2]==b['box'][2] and a['box'][1]+b['box'][3]==2*q and a['box'][3]+b['box'][1]==2*q and u.root(a['upper_component']) in nr[k['common_source']];detail={'boxes':[a.get('box'),b.get('box')],'axis_y':q}
        elif typ=='mirror_identity':
            ns=[k['ref'],k['output'],k['source']];ok=all(len(nr[n])==1 for n in ns) and len({next(iter(nr[n])) for n in ns})==3 and len(groups)==2 and all(n>=r['min_cuts'] for n in groups.values())
        elif typ=='no_u_over_channel':ok=all(not overlap(q,z['box']) for q in rects['U'] for z in observed)
        elif typ=='three_rail_roles':
            ids={role:node('SD',bb[:2]) for role,bb in k['boxes'].items()};order=[k['boxes'][role][1] for role in ('VSS','VLOGIC','VTUNE')]
            ok=order==sorted(order) and len(set(ids.values()))==3 and len({u.root(v) for v in ids.values()})==3
            ok=ok and all(contains(lines['SD']['Y'],bb) and bb[2]-bb[0]>bb[3]-bb[1] and u.root(ids[role]) in nr[k['roles'][role]] for role,bb in k['boxes'].items());detail={'actual_SD_components':ids,'order_y':order}
        elif typ=='electrode_cluster':
            faces=[]
            for q in k['channel_faces']:
                z=f(q['channel']);faces.append(z.get(q['side']+'_component'))
            nd=node('SD',k['anchor']);ok=bool(faces) and None not in faces and len(set(faces))==1 and faces[0]==nd and u.root(nd) in nr[k['net']] and contains(lines['SD']['Y'],k['trunk'])
            detail={'actual_face_components':faces,'actual_anchor_component':nd,'trunk':k['trunk'],'level':k['level']}
        elif typ=='local_tie':
            z=f(k['channel']);b=k['route_box'];nd=node('U',[(b[0]+b[2])//2,(b[1]+b[3])//2])
            q=[a for a in c['links'] if a['net']==k['net'] and a['lower_point'][0]==k['via_x']]
            ok=bool(z) and contains(lines['U']['Y'],b) and u.root(nd) in nr[k['net']] and all(not overlap(b,w['box']) for w in observed)
            # Effective lower/upper pairs are checked again against the actual local tie links.
            ok=ok and len(q)>=k['via_groups'] and {'SD','G'}<=set(a['lower'] for a in q) and all(groups.get((node(a['lower'],a['lower_point']),node('U',a['upper_point'])),0)>=r['min_cuts'] for a in q)
            detail={'actual_U_component':nd,'local_route_box':b,'local_links':len(q)}
        elif typ=='source_mapping':
            source=k['source_devices'];alias=k['aliases']
            mapped=sorted((d['name'],alias.get(d['D'],d['D']),alias.get(d['G'],d['G']),alias.get(d['S'],d['S']),d['W_drawn'],d['L_drawn'],d['NF']) for d in source)
            actual_mapped=sorted((d['name'],d['D'],d['G'],d['S'],d['W_drawn'],d['L_drawn'],d['NF']) for d in c['devices'])
            ok=mapped==actual_mapped and source==c.get('source_devices') and alias==c.get('physical_end_aliases')
            detail={'literal_source_count':len(source),'physical_aliases':alias}
        elif typ=='direct_G_link':
            b=k['box'];nd=node('G',((b[0]+b[2])//2,(b[1]+b[3])//2));ok=contains(lines['G']['Y'],b) and u.root(nd) in nr[k['net']];detail={'actual_G_component':nd,'box':b}
        elif typ=='physical_gate_cluster':
            nn=[f(i).get('gate_component') for i in k['channel_indices']];ok=bool(nn) and None not in nn and len(set(nn))==1 and u.root(nn[0]) in nr[k['net']];detail={'actual_G_components':nn}
        elif typ=='repeated_electrode_join':
            ids=[node('SD',pt) for pt in k['anchors']];bb=k['route_box'];U0=node('U',[bb[0]+(bb[2]-bb[0])//2,bb[1]])
            ok=len(ids)==len(k['occurrences'])>=2 and None not in ids and len(set(ids))==len(ids) and len({u.root(v) for v in ids})==1 and u.root(ids[0]) in nr[k['net']]
            ok=ok and contains(lines['U']['Y'],bb) and u.root(U0) in nr[k['net']]
            siteids=[]
            for z in k['sites']:
                a=node('SD',z['point']);v=node('U',z['point']);siteids.append(a);ok=ok and groups.get((a,v),0)>=r['min_cuts'] and u.root(v)==u.root(U0)
            ok=ok and set(siteids)==set(ids);detail={'physical_SD_occurrences':ids,'actual_site_nodes':siteids,'actual_U':U0,'route_box':bb}
        elif typ=='nonlocal_G_join':
            nodes=[f(i).get('gate_component') for i in k['channel_indices']];bb=k['route_box'];U0=node('U',[bb[0]+(bb[2]-bb[0])//2,bb[1]]);sites=[]
            ok=bool(nodes) and None not in nodes and len(set(nodes))>=2 and all(u.root(v) in nr[k['net']] for v in nodes) and contains(lines['U']['Y'],bb) and u.root(U0) in nr[k['net']]
            for z in k['sites']:
                a=node('G',z['point']);v=node('U',z['point']);sites.append(a);ok=ok and groups.get((a,v),0)>=r['min_cuts'] and u.root(v)==u.root(U0)
            ok=ok and set(sites)==set(nodes);detail={'actual_G_components':nodes,'actual_site_components':sites,'route_box':bb}
        elif typ=='exact_kernel_partition':
            kk=k['kernels'];listed=[n for q in kk for n in q['devices']];ok=sorted(listed)==sorted(k['source_devices']) and len(listed)==len(set(listed))
            ee=c.get('edge_assignment',[]);OO=c.get('electrode_occurrences',{})
            for z in ee:
                k0=[q for q in kk if z['device'] in q['devices']]
                ok=ok and len(k0)==1 and z['kernel']==k0[0]['id'] and OO[z['low']]['net']==z['logical_low'] and OO[z['high']]['net']==z['logical_high'] and OO[z['high']]['level']==OO[z['low']]['level']+1 and z['physical_end_order']==('D_low' if z['logical_low']==z['D'] else 'S_low')
                actualz=c['channels'][z['channel_index']];ok=ok and actualz['lower']==z['logical_low'] and actualz['upper']==z['logical_high'] and f(z['channel_index']).get('box')==z['box']
            detail={'kernels':kk,'source_count':len(listed),'actual_finger_assignments':len(ee)}
        elif typ=='opposing_gate_sublevels':
            lo=k['lower'];hi=k['upper'];ok=bool(lo and hi) and contains(lines['SD']['Y'],k['SD_trunk']);details=[]
            for a in lo:
                for b in hi:
                    aa=a['box'];bb=b['box'];g0=node('G',[(aa[0]+aa[2])//2,(aa[1]+aa[3])//2]);g1=node('G',[(bb[0]+bb[2])//2,(bb[1]+bb[3])//2])
                    legal=(contains(lines['G']['Y'],aa) and contains(lines['G']['Y'],bb) and contains(lines['SD']['Y'],aa) and contains(lines['SD']['Y'],bb) and (a['net']==b['net'] or (g0!=g1 and gap(aa,bb)>=r['metal_space'])))
                    ok=ok and legal;details.append({'nets':[a['net'],b['net']],'actual_G_components':[g0,g1],'gap':gap(aa,bb)})
            detail=details
        elif typ=='mixed_band_geometry':
            bb=k['bands'];bases=k['level_bases'];T=k['electrode_thickness'];ee=c.get('edge_assignment',[]);oo=c.get('electrode_occurrences',{})
            ok=len(bases)==len(bb)+1;details=[]
            for j,z in enumerate(bb):
                here=[e for e in ee if e['band']==j];actual_boxes=[f(e['channel_index']).get('box') for e in here]
                used=sorted({e['L'] for e in here});ML=max(used) if used else -1
                ok=ok and bool(here) and None not in actual_boxes and ML==z['max_drawn_L'] and used==z['used_drawn_L'] and z['start_y']==bases[j]+T and z['end_y']==bases[j+1] and z['end_y']-z['start_y']==ML
                for e,a in zip(here,actual_boxes):
                    if a is None:ok=False;continue
                    ok=ok and a[3]-a[1]==e['L'] and e['L'] in LL and abs(a[1]+a[3]-z['start_y']-z['end_y'])<=1 and a[1]>=z['start_y'] and a[3]<=z['end_y']
                details.append({'band':j,'actual_drawn_L':[a[3]-a[1] for a in actual_boxes if a is not None],'zone':[z['start_y'],z['end_y']]})
            for v in oo.values():
                expectedy=bases[v['level']]+T//2
                ok=ok and v['center_y']==expectedy and v['anchor'][1]==expectedy and u.root(node('SD',v['anchor'])) in nr[v['net']]
            detail=details
        else:err('unknown_constraint:'+typ)
        report.append({**k,'verified':bool(ok),'evidence':detail})
        if k.get('hard') and not ok:err('hard_constraint_failed:'+typ)
    metric=dict(channel_count=len(observed),observed_channels=observed,SD_components=len({nrect('SD',i) for i in range(len(rects['SD']))}),effective_cuts=len(facts),via_groups=len(groups),channel_only_spacing_exemptions=waived,ordinary_spacing_failures=bad,bbox=[min(q['box'][i] for q in sh) if i<2 else max(q['box'][i] for q in sh) for i in range(4)] if sh else None,drawn_dimensions=True,finished_dimensions='UNKNOWN_NO_TRANSFORM')
    return dict(status='PASS' if not errors else 'FAIL',backend=backend,errors=sorted(set(errors)),metrics=metric,constraints=report)
