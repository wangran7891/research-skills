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
    v['errors']=sorted(set(err));v['status']='FAIL' if err else 'PASS';return v
