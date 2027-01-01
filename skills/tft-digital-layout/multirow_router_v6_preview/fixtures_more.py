from router import *
from pathlib import Path
# Three-rail compatibility is explicit identities, not role semantics inferred by router.
v=load(Path(__file__).resolve().parents[1]/'multirow_router_preview'/'fixtures'/'compound_budget5_4.json')
v['rail_ids']=list(v.pop('power_roles').values());v['facing_rail']='P0'
for t in v['tiles']:t['gds']=t['gds'].replace('tiles/','tiles3/');t['contract']=t['contract'].replace('tiles/','tiles3/')
v['name']='THREE_RAIL_COMPAT';savej('fixtures/three_rail_compat.json',v)
# Actual mixed-original-orientation two-rail 3-tile compound. Explicit ID list deliberately reversed.
v=load('fixtures/six_two_rail.json');v['name']='TWO_RAIL_MIXED';v['tiles']=v['tiles'][:3]
v['tiles'][2]['gds']='tiles2/TWO_INV_TOP.gds';v['tiles'][2]['contract']='tiles2/TWO_INV_TOP.json';v['tiles'][2]['nets']['Y']='OUT';v['ports']=['IN0','IN1','OUT','S0','S1'];v['rail_ids']=['S1','S0'];v['route_budget']={'side_margin_tracks':6,'corridor_tracks':6};savej('fixtures/mixed_orientation.json',v)
