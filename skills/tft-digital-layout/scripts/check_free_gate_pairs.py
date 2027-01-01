'''Conservative connected free-gate contact-pair screen for explicit
rectangular no-patterned-active TFT stacks. Actual GDS readback, not LVS/PEX.
Only use where exposed gap material under the gate can form a transistor.
Contract: {cell: optional name, layers: {SD:[layer,datatype],G:[layer,datatype]},
no_patterned_active:true, channels:[{id,axis:'Y'|'X',box_um:[x,y,X,Y]}]}.
A REVIEW marks a potential extra gate-mediated path, NOT proven conduction.
'''
import argparse,json,pathlib,hashlib,itertools,klayout.db as k
def check(gds,contract):
    if contract.get('no_patterned_active') is not True: return {'status':'HOLD','reason':'Need explicit no-patterned-active applicability'}
    l=k.Layout();l.read(str(gds));t=l.cell(contract['cell']) if contract.get('cell') else l.top_cell()
    if not t: return {'status':'HOLD','reason':'No selected top'}
    db=l.dbu
    def region(n):
        ix=l.find_layer(*contract['layers'][n]);return k.Region(t.begin_shapes_rec(ix)).merged() if ix is not None else k.Region()
    sd,gate=region('SD'),region('G');parts=[k.Region(p) for p in sd.each()];free=(gate-sd).merged()
    def hits(r):return [i for i,p in enumerate(parts) if not (r&p).is_empty()]
    reg=[];issues=[]
    for d in contract['channels']:
        coords=d['box_um'];s=[int(round(x/db)) for x in coords]
        if any(abs(x-y*db)>db*1e-5 for x,y in zip(coords,s)):return {'status':'HOLD','reason':'Channel box off actual DBU'}
        x,y,X,Y=s; c=k.Region(k.Box(x,y,X,Y));axis=d['axis']
        if axis=='Y':a,b=k.Box(x,y-1,X,y),k.Box(x,Y,X,Y+1)
        elif axis=='X':a,b=k.Box(x-1,y,x,Y),k.Box(X,y,X+1,Y)
        else:return {'status':'HOLD','reason':'Unregistered axis'}
        aa,bb=hits(k.Region(a)),hits(k.Region(b))
        if len(aa)!=1 or len(bb)!=1 or not (c-gate).is_empty() or not (c&sd).is_empty():
            issues.append({'type':'channel_registration_review','id':d['id'],'endpoint_counts':[len(aa),len(bb)]});continue
        reg.append((c,tuple(sorted([aa[0],bb[0]]))))
    for n,p in enumerate(free.each()):
        f=k.Region(p);touched=hits(f.sized(1));allowed={pair for box,pair in reg if (box-f).is_empty()}
        other=[pair for pair in itertools.combinations(touched,2) if pair not in allowed]
        if other:
            b=p.bbox();issues.append({'type':'free_gate_unregistered_SD_pair','component':n,'box_um':[b.left*db,b.bottom*db,b.right*db,b.top*db],'physical_sd_pairs':other})
    return {'status':'PASS_SCREEN' if not issues else 'REVIEW','gds_sha256':hashlib.sha256(pathlib.Path(gds).read_bytes()).hexdigest(),'registered_channels':len(reg),'expected_channels':len(contract['channels']),'physical_sd_components':len(parts),'issues':issues,'scope':'potential no-active SD/G geometry only; no proof of electrical conduction'}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('gds');p.add_argument('contract');p.add_argument('--out',required=True);a=p.parse_args()
    r=check(a.gds,json.loads(pathlib.Path(a.contract).read_text(encoding='utf-8-sig')));o=pathlib.Path(a.out)
    if o.exists():raise FileExistsError('Use a new output path')
    o.write_text(json.dumps(r,indent=2),encoding='utf-8');print(r['status']);raise SystemExit(0 if r['status']=='PASS_SCREEN' else 2)
