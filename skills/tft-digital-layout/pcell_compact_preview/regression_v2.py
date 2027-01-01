from pathlib import Path
import json,argparse
from placement import *
from pcell import tft,diff_pair,series,parallel,logic_cell,abut_row
from stream import read,write
from verify import verify
def load(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def savej(path,val):Path(path).write_text(json.dumps(val,indent=2),encoding='utf-8')
def canonical(sh):return sorted((s['layer'],tuple(s['box'])) for s in sh)
def svg(g,c,path,result):
    _,sh=read(g,c['process']['layers'],'klayout',c.get('gds_dbu_um',1));x,y,X,Y=result['metrics']['bbox']
    colors={'SD':'#da9020','G':'#357fbd','U':'#2eaf83','CUT':'#252525'}
    lines=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x-8} {-Y-18} {X-x+16} {Y-y+26}" width="{(X-x+16)*3}" height="{(Y-y+26)*3}"><rect x="{x-8}" y="{-Y-18}" width="{X-x+16}" height="{Y-y+26}" fill="white"/><text x="{x}" y="{-Y-7}" font-size="5" font-family="sans-serif">{c["name"]} | {result["status"]}</text>']
    for l in ('SD','G','U','CUT'):
        for a in sh:
            if a['layer']!=l:continue
            x0,y0,x1,y1=a['box'];lines.append(f'<rect x="{x0}" y="{-y1}" width="{x1-x0}" height="{y1-y0}" fill="{colors[l]}" fill-opacity=".65" stroke="{colors[l]}" stroke-width=".3"/>')
    for z in result['metrics']['observed_channels']:
        x0,y0,x1,y1=z['box'];lines.append(f'<rect x="{x0}" y="{-y1}" width="{x1-x0}" height="{y1-y0}" fill="none" stroke="#111" stroke-dasharray="1 1" stroke-width=".6"/>')
    for a in c['pins']:
        x0,y0,x1,y1=a['box'];lines.append(f'<text x="{(x0+x1)/2}" y="{-(y0+y1)/2}" font-size="3.5" text-anchor="middle" font-family="sans-serif">{a["net"]}</text>')
    lines.append('</svg>');Path(path).write_text(''.join(lines),encoding='utf-8')
def run(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    e=out/'positive';e.mkdir();n=out/'negative';n.mkdir();summary={'positive':{},'negative':{},'holds':{}}
    A=logic3_inv('INV8_4',8,4);B=logic3_nand('NAND16_16_4',16,16,4);C=logic3_inv('INV12_8',12,8,height=160,tracks=(20,36,52));D=logic3_nand('NAND12_20_8',12,20,8,height=160,tracks=(20,36,52))
    P=[A,B,C,D,facing_rows('FACING_BENCH',A,B),facing_rows('FACING_VARIANT',C,D),multifinger_mirror('MIRROR256_NF8_PAIR32',256,8,'BIAS','TAIL','VSS',pair_W=32),multifinger_mirror('MIRROR48_NF3_PAIR12',48,3,'REF','OUT','S',pair_W=12),multifinger_mirror('MIRROR8_NF1',8,1,'REF','OUT','S'),multifinger_mirror('MIRROR96_NF4',96,4,'REF','OUT','S')]
    # Additional dimension/width variants. Covers both smallest and max Wf, high NF, custom layer IDs & independent rail names.
    rr={**RULES,'layers':{'SD':[11,0],'G':[12,0],'CUT':[13,0],'U':[14,0]}}
    P.append(logic3('ALT_RAIL_NAMES',[device('M0','Z','SIG','V0',28),device('ML','VP','VB','Z',12)],['V0','Z','VP'],{'VSS':'V0','VLOGIC':'VP','VTUNE':'VB'},height=168,tracks=(24,40,56),rules=rr))
    P.append(logic3_nand('NAND4_32_4',4,32,4,height=152))
    P.append(multifinger_mirror('MIRROR64_NF16_PAIR8',64,16,'REF','OUT','S',pair_W=8))
    P.append(multifinger_mirror('MIRROR64_NF2_PAIR4',64,2,'REF','OUT','S',pair_W=4))
    # Legacy v1 regression suite (full set) with default-sized profile
    from demo import examples
    P+=list(examples())
    # Alternate writer/DBU per example AND explicitly cross-check same source both DBU values/writers.
    for i,p in enumerate(P):
        backend='native' if i%2==0 else 'klayout';dbu=.001 if i%3 else 1
        for tag,be,unit in [('',backend,dbu)]+([('_scalecheck','klayout' if backend=='native' else 'native',1 if dbu==.001 else .001)] if i in (0,4,6) else []):
            q=copy.deepcopy(p);q.name=q.name+tag if len(q.name+tag)<=32 else q.name[:21]+tag;q.spec['name']=q.name
            g,c=q.save(e,be,unit);C0=load(c);a=verify(g,c,'native');b=verify(g,c,'klayout')
            shape_equal=canonical(read(g,q.r['layers'],'native',unit)[1])==canonical(read(g,q.r['layers'],'klayout',unit)[1])==canonical(q.sh)
            for r,ext in [(a,'native'),(b,'klayout')]:savej(e/(q.name+'.'+ext+'.report.json'),r)
            ok=a['status']==b['status']=='PASS' and shape_equal
            summary['positive'][q.name]={'pass':ok,'backend':be,'dbu':unit,'physical_boxes_equal':shape_equal,'errors_native':a['errors'],'errors_klayout':b['errors'],'metrics':a['metrics'],'hard':sum(z['hard'] for z in a['constraints'])}
            if ok:svg(g,C0,e/(q.name+'.svg'),b)
            print(q.name,ok,a['errors'],b['errors'],flush=True)
    def neg(base,name,mutate,expect,dbu=None):
        c=load(e/(base+'.json'));_,sh=read(e/(base+'.gds'),c['process']['layers'],'klayout',c['gds_dbu_um']);c['name']=name
        sh=mutate(sh,c)
        g=n/(name+'.gds');js=n/(name+'.json');write(g,name,sh,c['process']['layers'],'native',c['gds_dbu_um'] if dbu is None else dbu);savej(js,c)
        a=verify(g,c,'native');b=verify(g,c,'klayout')
        ok=all(r['status']=='FAIL' and any(expect in x for x in r['errors']) for r in (a,b))
        summary['negative'][name]={'pass':ok,'expected':expect,'native':a['errors'],'klayout':b['errors']}
        for r,ext in [(a,'native'),(b,'klayout')]:savej(n/(name+'.'+ext+'.report.json'),r)
        print(name,ok,a['errors'],flush=True)
    def wrong_side(sh,c):
        # Remove the actual VSS-side output strip/extension, and give Y a physically real
        # but wrong-region pin on its active-region tab. Preserve net identity and geometry
        # of all transistor channels and all other ports.
        cs=next(x for x in c['constraints'] if x['type']=='signal_strip_access' and x['net']=='Y')
        old=cs['box'];new=[12,84,20,92];cs['box']=new
        for p in c['pins']:
            if p['net']=='Y' and p['role']=='signal_strip':p['box']=new;p['anchor']=[16,88]
        for a in c['anchors']:
            if a['net']=='Y' and a['role']=='signal_strip':a['point']=[16,88]
        return [z for z in sh if not (z['layer']=='SD' and z['box'] in (old,[8,16,16,88]))]+[dict(layer='SD',box=new)]
    neg('INV8_4','NEG_WRONG_SIDE',wrong_side,'hard_constraint_failed:signal_strip_access')
    def wrong_rail(sh,c):
        r=c['rail_boxes'];x=r['VTUNE'][2]-4
        # Physically connect distinct upper supply/tune rails in SD, violating actual role separation.
        return sh+[dict(layer='SD',box=[x,r['VLOGIC'][1],x+4,r['VTUNE'][3]])]
    neg('INV8_4','NEG_RAIL_SHORT',wrong_rail,'hard_constraint_failed:three_rail_roles')
    def blocked(sh,c):
        return sh+[dict(layer='U',box=[138,18,142,34])]
    neg('FACING_BENCH','NEG_BLOCKED_U_TRACK',blocked,'hard_constraint_failed:through_track')
    def wrong_track(sh,c):
        # Add U in a reserved free corridor of the single cell without appropriate endpoint.
        return sh+[dict(layer='U',box=[30,18,40,22])]
    neg('INV8_4','NEG_RESERVED_TRACK',wrong_track,'hard_constraint_failed:reserved_tracks')
    def nonoverlap(sh,c):
        co=next(x for x in c['constraints'] if x['type']=='overlapping_sd_connection');b=co['box']
        assert any(z['layer']=='SD' and z['box']==b for z in sh)
        return [{**z,'box':[b[0],b[1],b[2]-8,b[3]]} if z['layer']=='SD' and z['box']==b else z for z in sh]
    neg('MIRROR48_NF3_PAIR12','NEG_NONOVERLAP_SD',nonoverlap,'hard_constraint_failed:overlapping_sd_connection')
    # Contract DBU differs from actual stream DBU even though physical geometry is unchanged when interpreted properly.
    base='INV8_4';du=load(e/(base+'.json'))['gds_dbu_um'];neg(base,'NEG_WRONG_DBU',lambda s,c:s,'wrong_dbu',dbu=.001 if du==1 else 1)
    def bad_cut(sh,c):return [z for i,z in enumerate(sh) if not (z['layer']=='CUT' and z==next(x for x in sh if x['layer']=='CUT'))]
    neg('MIRROR48_NF3_PAIR12','NEG_LOST_CUT',bad_cut,'insufficient_cuts')
    cases={
        'unsupported_rule':lambda:logic3_inv('bad',8,4,rules={**RULES,'metal_space':6}),
        'wrong_load_identity':lambda:logic3('bad',[device('P','Y','A','VSS',8),device('L','VLOGIC','VLOGIC','Y',4)],['VSS','Y','VLOGIC']),
        'wrong_rail_names':lambda:logic3('bad',[device('P','Y','A','VSS',8),device('L','VLOGIC','VTUNE','Y',4)],['VSS','Y','VLOGIC'],{'VSS':'VSS','VLOGIC':'VLOGIC','VTUNE':'VLOGIC'}),
        'track_pitch':lambda:logic3_inv('bad',8,4,tracks=(20,24,44)),
        'too_short_height':lambda:logic3_nand('bad',16,16,4,height=140),
        'track_into_core':lambda:logic3_nand('bad',16,16,4,tracks=(20,36,56)),
        'row_height_mismatch':lambda:facing_rows('bad',A,D),
        'mirror_illegal_Wf':lambda:multifinger_mirror('bad',72,2,'REF','OUT','S'),
        'mirror_pair_net_alias':lambda:multifinger_mirror('bad',48,3,'REF','OUT','S',pair_W=12,pair_gates=('REF','INM')),
        'unsupported_dbu':lambda:A.save(n,'native',dbu=.01)
    }
    for k,f in cases.items():
        try:f();summary['holds'][k]={'pass':False,'observed':'accepted invalid input'}
        except (Hold,ValueError) as ex:summary['holds'][k]={'pass':True,'observed':str(ex)}
    savej(out/'summary.json',summary)
    result=all(v['pass'] for group in summary.values() for v in group.values());print('SUMMARY',[(k,sum(z['pass'] for z in v.values()),len(v)) for k,v in summary.items()],flush=True);return result
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--out',required=True);args=a.parse_args();raise SystemExit(not run(args.out))
