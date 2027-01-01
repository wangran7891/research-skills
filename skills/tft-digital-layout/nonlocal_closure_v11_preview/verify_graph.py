"""Independent verification wrapper for graph physical plan and actual coupling/area metrics."""
from pathlib import Path
from collections import Counter
from packer import *
def independent(gds,contract,backend='native'):
    c=load(contract) if not isinstance(contract,dict) else contract;v=verify(gds,c,backend)
    if not v['metrics']:return v
    _,sh=read(gds,c['profile']['layers'],backend,c['gds_dbu_um']);err=list(v['errors'])
    plan=[{k:z[k] for k in ('layer','box')} for z in c['geometry_plan']]+[dict(layer='CUT',box=q) for a in c['links'] for q in a['cuts']]
    if canonical(plan)!=canonical(sh):err.append('physical_geometry_plan_mismatch')
    ll={l:intervals([z['box'] for z in sh if z['layer']==l],'Y') for l in ('SD','G','U','CUT')}
    def area(l):return sum(b-a for vs in ll[l].values() for a,b in vs)
    def inter(l1,l2):return sum(max(0,min(A,B)-max(a,b)) for x,vs in ll[l1].items() for a,A in vs for b,B in ll[l2].get(x,[]))
    if not all(any(z['net']==n and contains(ll[z['layer']],z['box']) for z in c['pins']) for n in c['ports_requested']):err.append('requested_physical_port_missing')
    # Sum structural conductor centerline spans by role, excluding contact face area (not R/C).
    routes={}
    for kind in ('local_shared_SD_trunk','direct_vertical_G_on_shared_SD','direct_horizontal_G_on_shared_SD','direct_horizontal_G_in_channel_band','G_branch_on_shared_SD','local_G_access','local_SD_access_horizontal','local_SD_access_vertical','local_vertical_U_tie','repeated_SD_join_access','repeated_SD_join_outboard_U_spine','nonlocal_G_join_access','nonlocal_G_join_outboard_U_spine'):
        routes[kind]=sum(max(z['box'][2]-z['box'][0],z['box'][3]-z['box'][1]) for z in c['geometry_plan'] if z['kind']==kind)
    B=v['metrics']['bbox'];v['metrics'].update(bbox_area_um2=(B[2]-B[0])*(B[3]-B[1]),layer_area_um2={l:area(l) for l in ll},projected_overlap_um2={a+'_'+b:inter(a,b) for a,b in [('SD','G'),('SD','U'),('G','U')]},structural_span_um=routes,slot_count=c['slot_count'],level_count=len(set(c['electrode_levels'].values())),channel_band_count=len(set(z['band'] for z in c['edge_assignment'])),physical_gate_links=len(c['physical_gate_links']),local_tie_via_groups=len(c['links']),physical_ports=c['ports_requested'],device_count=len(c['source_devices']),actual_drawn_L_histogram=dict(Counter(str(z['box'][3]-z['box'][1]) for z in v['metrics']['observed_channels'] if z['axis']=='Y')),mixed_band_count=sum(len(z['used_drawn_L'])>1 for z in c.get('band_plans',[])),band_plans=c.get('band_plans',[]),occurrence_count=len(c.get('electrode_occurrences',{})),logical_SD_net_count=len({z['net'] for z in c.get('electrode_occurrences',{}).values()}),repeated_SD_net_joins=len(c.get('repeated_SD_joins',[])),nonlocal_G_joins=len(c.get('nonlocal_G_joins',[])),opposing_gate_sublevels=sum(v.get('opposing_strap_split',False) for v in c.get('electrode_occurrences',{}).values()))
    # V10 independent per-finger source ledger and variable projection audit.
    # Trust neither optimizer x coordinates nor declared Wf as observed geometry.
    if c.get('variable_placement'):
        vp=c['variable_placement'];obs={tuple(z['box']):z for z in v['metrics']['observed_channels'] if z['axis']=='Y'}
        source={z['name']:z for z in c['source_devices']};aliases=c.get('physical_end_aliases',{})
        ee=c['edge_assignment'];seen=set();project=defaultdict(list);actual_x={};actual_order=defaultdict(list)
        for e in ee:
            d=source[e['device']];i=e['finger'];q=obs.get(tuple(e['box']));source_lengths=d['L_drawn'] if isinstance(d['L_drawn'],list) else [d['L_drawn']]*d['NF']
            if q is None or not 0<=i<d['NF'] or (e['device'],i) in seen:err.append('v10_source_finger_identity');continue
            seen.add((e['device'],i));b=q['box'];expected_w=d['W_drawn']//d['NF']
            if b[2]-b[0]!=expected_w or b[3]-b[1]!=source_lengths[i] or e['Wf']!=expected_w or e['L']!=source_lengths[i] or any(e[k]!=aliases.get(d[k],d[k]) for k in ('D','G','S')):err.append('v10_source_finger_identity')
            if {e['logical_low'],e['logical_high']}!={aliases.get(d['D'],d['D']),aliases.get(d['S'],d['S'])}:err.append('v10_literal_terminal_identity')
            actual_x[e['id']]=b[0];actual_order[e['band']].append((b[0],e['id']))
            for f,l in (('low',e['band']),('high',e['band']+1)):project[(l,e[f])].append((b[0],b[2]))
        if len(seen)!=sum(z['NF'] for z in source.values()) or len(obs)!=len(seen):err.append('v10_source_finger_identity')
        if actual_x!=vp['x'] or [[z[1] for z in sorted(actual_order[k])] for k in sorted(actual_order)]!=vp['order']:err.append('v10_actual_variable_order')
        trunk=0;levels=[]
        for l in range(len(vp['order'])+1):
            rr=sorted((min(x for x,X in q),max(X for x,X in q),n) for (level,n),q in project.items() if level==l)
            if any(a[1]+c['profile']['rules']['metal_space']>b[0] for a,b in zip(rr,rr[1:])):err.append('v10_interlaced_electrode_projection')
            levels.append([z[2] for z in rr]);trunk+=sum(X-x for x,X,n in rr)
        if trunk!=vp['trunk'] or levels!=vp['levels']:err.append('v10_projected_trunk_identity')
        v['metrics']['v10_independent_projection']={'finger_count':len(seen),'trunk_span_um':trunk,'level_orders':levels,'actual_x':actual_x}
    if 'closure_records' in c:
        rec=c['closure_records']
        actual_boxes={(q['layer'],tuple(q['box'])) for q in sh}
        for q in rec:
            if any(('U',tuple(b)) not in actual_boxes for b in q['route_boxes']):err.append('v11_missing_closure_route')
            if any((z['layer'],tuple(z['pad'])) not in actual_boxes or ('U',tuple(z['pad'])) not in actual_boxes or any(('CUT',tuple(b)) not in actual_boxes for b in z['cuts']) for z in q['sites']):err.append('v11_missing_closure_site')
        v['metrics']['v11_closure']={'connections':len(rec),'mixed_layer_connections':sum(q['from_layer']!=q['to_layer'] for q in rec),'route_span_um':sum(q['route_span_um'] for q in rec),'actual_U_route_rectangle_spans_um':sum(max(z['box'][2]-z['box'][0],z['box'][3]-z['box'][1]) for z in c['geometry_plan'] if z['kind']=='closure_U_route' and ('U',tuple(z['box'])) in actual_boxes),'cut_sites':sum(len(q['sites']) for q in rec)}
    v['errors']=sorted(set(err));v['status']='FAIL' if err else 'PASS';return v
