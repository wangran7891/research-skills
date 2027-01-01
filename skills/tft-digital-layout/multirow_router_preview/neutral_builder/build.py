"""Generate only neutral reusable tile fixtures from verified V4 compact geometry.
The normalized V3 schema is subsequently independently checked by router.
"""
from pathlib import Path
import json,hashlib,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(Path(__file__).resolve().parent))
from compact import compact_inv,compact_nand
from verify import verify
def save(path,q):Path(path).write_text(json.dumps(q,indent=2),encoding='utf-8')
def main():
    out=ROOT/'fixtures'/'tiles';out.mkdir(parents=True,exist_ok=False)
    profile=json.loads((ROOT/'fixtures'/'neutral_profile.json').read_text());from_rules=profile['rules']
    # Budgets are computed in the main process from the external numeric profile; this builder
    # writes only the source-linked normalized fields, then router verifies effective budgets.
    import importlib.util
    spec=importlib.util.spec_from_file_location('v3_profile',ROOT/'process_profile.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    for p in [compact_inv('INV_TILE',8,4),compact_nand('NAND_TILE',16,16,4)]:
        g,c=p.save(out,'klayout',.001);x=json.loads(c.read_text());r=verify(g,c,'klayout');assert r['status']=='PASS';save(out/(p.name+'.v4.report.json'),r)
        ds=[{**{k:z[k] for k in ('name','D','G','S','NF')},'W_drawn':z['W'],'L_drawn':z['L']} for z in x['devices']]
        co=dict(name=p.name,kind='normalized_verified_tile',status='REVIEW_NOFAB',profile=profile,budgets=m.budgets(profile),dimensions=dict(drawn_only=True,finished_target_metadata=None,etched_dimensions='UNKNOWN_NO_TRANSFORM'),gds_dbu_um=x['gds_dbu_um'],devices=ds,channels=x['channels'],anchors=x['anchors'],links=x['links'],pins=x['pins'],constraints=[z for z in x['constraints'] if z['type'] in ('axis','shared_sd','three_rail_roles','no_u_over_channel')],footprint=x['footprint'],rail_roles=x['rail_roles'],ports=[dict(net=z['net'],layer=z['layer'],box=z['box'],class_='rail' if z['role'].startswith('rail_') else 'signal',direction='both' if z['role'].startswith('rail_') else 'bottom') for z in x['pins'] if z['role']=='signal_strip' or z['role'].startswith('rail_')],source_provenance=dict(gds_sha256=hashlib.sha256(g.read_bytes()).hexdigest(),source_contract_sha256=hashlib.sha256(c.read_bytes()).hexdigest(),source_generator='neutral compact.py V4',source_contract=c.name))
        save(out/(p.name+'.tile.json'),co)
if __name__=='__main__':main()
