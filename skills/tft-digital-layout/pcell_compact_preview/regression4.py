"""Paired, same-source baseline/compact regression with independent dual GDS readback."""
import json,argparse,copy
from pathlib import Path
from compact import *
from placement import logic3_inv,logic3_nand,facing_rows
from verify import verify
from stream import write,read
from regression_v2 import svg,canonical
def savej(p,x):Path(p).write_text(json.dumps(x,indent=2),encoding='utf-8')
def load(p):return json.loads(Path(p).read_text())
def routes(c):
    # Compute actual local tie path center-to-center from source link anchors;
    # row-level horizontal routes measured from verified through-track constraint boxes.
    by={}
    for l in c['links']:
        n=l['net'];by.setdefault(n,[]).append(l)
    # Cell local input/load ties (2 groups per net, G and SD); baseline uses rectilinear monotone routing.
    local=sum(abs(a['lower_point'][0]-b['lower_point'][0])+abs(a['lower_point'][1]-b['lower_point'][1]) for vv in by.values() if len(vv)==2 and {a['lower'] for a in vv}=={'SD','G'} for a,b in [(vv[0],vv[1])])
    track=sum(z['box'][2]-z['box'][0] for z in c['constraints'] if z['type']=='through_track')
    return {'local_U_centerline_um':local,'row_through_U_um':track}
def run(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False);pos=out/'positive';pos.mkdir();neg=out/'negative';neg.mkdir();result={'paired':{},'negatives':{}}
    old=[logic3_inv('BASE_INV_8_4',8,4),logic3_nand('BASE_NAND_16_16_4',16,16,4),logic3_inv('BASE_INV_12_8',12,8,160,(20,36,52)),logic3_nand('BASE_NAND_12_20_8',12,20,8,160,(20,36,52)),logic3_inv('BASE_INV_28_12',28,12,168,(24,40,56)),logic3_nand('BASE_NAND_4_32_4',4,32,4,168,(24,40,56))]
    new=[compact_inv('COMPACT_INV_8_4',8,4),compact_nand('COMPACT_NAND_16_16_4',16,16,4),compact_inv('COMPACT_INV_12_8',12,8,160,(20,36,52)),compact_nand('COMPACT_NAND_12_20_8',12,20,8,160,(20,36,52)),compact_inv('COMPACT_INV_28_12',28,12,168,(24,40,56)),compact_nand('COMPACT_NAND_4_32_4',4,32,4,168,(24,40,56))]
    old += [facing_rows('BASE_ROW',old[0],old[1]),facing_rows('BASE_ROW_VAR',old[2],old[3]),facing_rows('BASE_ROW_WIDE',old[4],old[5])]
    new += [compact_facing('COMPACT_ROW',new[0],new[1]),compact_facing('COMPACT_ROW_VAR',new[2],new[3]),compact_facing('COMPACT_ROW_WIDE',new[4],new[5])]
    def emit(p,backend,dbu):
        g,c=p.save(pos,backend,dbu);cc=load(c);a=verify(g,c);b=verify(g,c,'klayout');eq=canonical(read(g,p.r['layers'],'native',dbu)[1])==canonical(read(g,p.r['layers'],'klayout',dbu)[1])==canonical(p.sh)
        savej(pos/(p.name+'.native.json'),a);savej(pos/(p.name+'.klayout.json'),b)
        if a['status']==b['status']=='PASS':svg(g,cc,pos/(p.name+'.svg'),b)
        print(p.name,a['status'],b['status'],a['errors'],flush=True)
        return cc,a,b,eq
    for i,(a,b) in enumerate(zip(old,new)):
        ca,va,ka,ea=emit(a,'native' if i%2==0 else 'klayout',1 if i%2 else .001);cb,vb,kb,eb=emit(b,'klayout' if i%2==0 else 'native',.001 if i%2 else 1)
        da=sorted((z['name'],z['W'],z['L'],z['NF'],z['D'],z['G'],z['S']) for z in ca['devices']);db=sorted((z['name'],z['W'],z['L'],z['NF'],z['D'],z['G'],z['S']) for z in cb['devices'])
        same=da==db
        ba=va['metrics']['bbox'];bb=vb['metrics']['bbox'];wa=ba[2]-ba[0];wb=bb[2]-bb[0];ha=ba[3]-ba[1];hb=bb[3]-bb[1]
        if 'rail_boxes' in ca:rail_y_equal=all(ca['rail_boxes'][role][1::2]==cb['rail_boxes'][role][1::2] for role in ca['rail_boxes'])
        else:rail_y_equal=all([z['box'][1::2] for z in ca['constraints'] if z['type']=='x_rail']==[z['box'][1::2] for z in cb['constraints'] if z['type']=='x_rail'] for unused in [0])
        # Check row rail role positions from local rail pin boxes, because V2 row may not carry local rail constraints.
        if 'row_bounds' in ca:
            ra=sorted((q['net'],q['box'][1],q['box'][3]) for q in ca['pins'] if q['role'].endswith('rail_VSS') or q['role'].endswith('rail_VLOGIC') or q['role'].endswith('rail_VTUNE') or q['role'].endswith('_rail'))
            rb=sorted((q['net'],q['box'][1],q['box'][3]) for q in cb['pins'] if q['role'].endswith('rail_VSS') or q['role'].endswith('rail_VLOGIC') or q['role'].endswith('rail_VTUNE') or q['role'].endswith('_rail'))
            rail_y_equal=ra==rb
        status=all(x['status']=='PASS' for x in [va,ka,vb,kb]) and ea and eb and same and rail_y_equal and ha==hb and wb<wa
        ra,rb=routes(ca),routes(cb)
        if i>=6:
            parents=list(result['paired'].values())[2*(i-6):2*(i-6)+2]
            ra['local_U_centerline_um']=2*sum(z['baseline_routes']['local_U_centerline_um'] for z in parents)
            rb['local_U_centerline_um']=2*sum(z['compact_routes']['local_U_centerline_um'] for z in parents)
        result['paired'][b.name]=dict(pass_=status,source_equal=same,rail_y_equal=rail_y_equal,baseline=a.name,old_bbox=[wa,ha],new_bbox=[wb,hb],width_reduction=1-wb/wa,area_reduction=1-wb*hb/(wa*ha),baseline_routes=ra,compact_routes=rb,baseline_hard=sum(z['hard'] for z in va['constraints']),compact_hard=sum(z['hard'] for z in vb['constraints']),dual_box_equality=ea and eb)
    def mutate(base,name,fn,expect):
        c=load(pos/(base+'.json'));_,sh=read(pos/(base+'.gds'),c['process']['layers'],'native',c['gds_dbu_um']);c['name']=name;sh=fn(sh,c);g=neg/(name+'.gds');j=neg/(name+'.json');write(g,name,sh,c['process']['layers'],'native',c['gds_dbu_um']);savej(j,c)
        a=verify(g,c);b=verify(g,c,'klayout');savej(neg/(name+'.native.json'),a);savej(neg/(name+'.klayout.json'),b)
        ok=all(z['status']=='FAIL' and any(expect in q for q in z['errors']) for z in (a,b));result['negatives'][name]={'pass':ok,'errors_native':a['errors'],'errors_klayout':b['errors'],'expected':expect};print(name,ok,a['errors'],flush=True)
        return g,j,c,sh
    def remove_required(sh,c):
        v=[z for z in c['required_SD_connections'] if z['net']=='Y'][0]
        assert any(z['layer']=='SD' and z['box']==v['box'] for z in sh)
        return [z for z in sh if not(z['layer']=='SD' and z['box']==v['box'])]
    mutate('COMPACT_NAND_16_16_4','NEG_REMOVE_REQUIRED_Y',remove_required,'hard_constraint_failed:sd_role_geometry')
    def dead_tab(sh,c):
        b=[20,64,32,72]
        return sh+[dict(layer='SD',box=b)]
    g,j,c,sh=mutate('COMPACT_NAND_16_16_4','NEG_UNUSED_X_TAB',dead_tab,'hard_constraint_failed:sd_role_geometry')
    # Remove only injected dead tab, keep all source W/L/NF and probes; actual physical connectivity remains.
    cc=copy.deepcopy(c);cc['name']='PRUNE_ONLY_DEAD_TAB';g2=neg/(cc['name']+'.gds');j2=neg/(cc['name']+'.json')
    write(g2,cc['name'],[z for z in sh if not(z['layer']=='SD' and z['box']==[20,64,32,72])],cc['process']['layers'],'native',cc['gds_dbu_um']);savej(j2,cc)
    a=verify(g2,j2);b=verify(g2,j2,'klayout');savej(neg/(cc['name']+'.native.json'),a);savej(neg/(cc['name']+'.klayout.json'),b)
    result['negatives']['PRUNE_ONLY_DEAD_TAB']={'pass':a['status']==b['status']=='PASS','errors_native':a['errors'],'errors_klayout':b['errors'],'expected':'PASS after dead geometry removed'}
    def strand(sh,c):
        bb=c['core_box']['X'];x,y,X,Y=[min(z[0] for z in bb),min(z[1] for z in bb),max(z[2] for z in bb),max(z[3] for z in bb)];remove=[z for z in bb]+[q['box'] for q in c['pins'] if q['net']=='X' and q['layer']=='SD']
        return [z for z in sh if not(z['layer']=='SD' and z['box'] in remove)]+[dict(layer='SD',box=[x,y,X,y+6]),dict(layer='SD',box=[x,y+10,X,Y])]
    mutate('COMPACT_NAND_16_16_4','NEG_STRANDED_LOCAL_X',strand,'hard_constraint_failed:shared_sd')
    mutate('COMPACT_ROW','NEG_BLOCKED_TRACK',lambda sh,c:sh+[dict(layer='U',box=[54,18,58,34])],'hard_constraint_failed:through_track')
    def rail_short(sh,c):
        b=c['rail_boxes'];X=b['VTUNE'][2];return sh+[dict(layer='SD',box=[X-4,b['VLOGIC'][1],X,b['VTUNE'][3]])]
    mutate('COMPACT_NAND_16_16_4','NEG_RAIL_SHORT',rail_short,'hard_constraint_failed:three_rail_roles')
    savej(out/'summary.json',result);print('SUMMARY',sum(q['pass_'] for q in result['paired'].values()),len(result['paired']),sum(q['pass'] for q in result['negatives'].values()),len(result['negatives']),flush=True)
    return all(q['pass_'] for q in result['paired'].values()) and all(q['pass'] for q in result['negatives'].values())
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--out',required=True);z=a.parse_args();raise SystemExit(not run(z.out))

