"""Adversarial fixtures, generated independently by editing saved readback geometry/contracts."""
import copy,json,argparse
from pathlib import Path
from stream import read,write
from verify import verify
from pcell import *

def main(src,out):
    src=Path(src);out=Path(out);out.mkdir(parents=True,exist_ok=False);res={}
    def mutate(base,name,fn,contract_fn=None,expect=None,not_expect=None):
        c=json.loads((src/(base+'.json')).read_text());_,sh=read(src/(base+'.gds'),c['process']['layers']);c['name']=name;sh=fn(sh,c)
        if contract_fn:contract_fn(c)
        g=out/(name+'.gds');p=out/(name+'.json');write(g,name,sh,c['process']['layers'],'native');p.write_text(json.dumps(c,indent=2));v=verify(g,p);(out/(name+'.report.json')).write_text(json.dumps(v,indent=2));errors=v['errors'];ok=v['status']=='FAIL' and any(expect in e for e in errors) and not any(not_expect in e for e in errors) if not_expect else v['status']=='FAIL' and any(expect in e for e in errors)
        res[name]={'test_pass':ok,'observed':errors,'expected_substring':expect};print(name,ok,errors)
    mutate('MIRROR_W8','DROP_ONE_CUT',lambda s,c:[z for i,z in enumerate(s) if not (z['layer']=='CUT' and z==next(x for x in s if x['layer']=='CUT'))],expect='insufficient_cuts')
    def rogue_channel(s,c):
        return s+[dict(layer='SD',box=[80,0,84,8]),dict(layer='SD',box=[88,0,92,8]),dict(layer='G',box=[82,0,90,8])]
    mutate('TFT_W8','ROGUE_X_CHANNEL',rogue_channel,expect='channel_geometry_mismatch')
    mutate('TFT_W8','BAD_DIMENSION',lambda s,c:s,lambda c:c['devices'][0].update(W=12),expect='source_dimension')
    mutate('TFT_W8','NARROW_METAL',lambda s,c:s+[dict(layer='SD',box=[90,3,92,20])],expect='metal_width')
    mutate('TFT_W8','BAD_CUT_EDGE',lambda s,c:s+[dict(layer='CUT',box=[-4,0,-2,2])],expect='cut_enclosure')
    def fake_cut(s,c):
        # Gap in common TAIL SD strip y20..36. Preserve 6 um faces, then connect the two physically
        # separate SD islands via a legitimate local U bridge and two enclosed cuts at each side.
        out=[]
        for z in s:
            b=z['box'];layer=z['layer'];
            if layer!='SD' or b[3]<=20 or b[1]>=36:out.append(z);continue
            for a,B in [(20,26),(30,36)]:
                y=max(b[1],a);Y=min(b[3],B)
                if y<Y and min(b[2]-b[0],Y-y)>=4:out.append({'layer':'SD','box':[b[0],y,b[2],Y]})
        # proper 10x6 tabs and U landing on the left, physically separate on SD
        for a in (20,30):
            out.append(dict(layer='SD',box=[-34,a,0,a+6]))
            for x in (-32,-28):out.append(dict(layer='CUT',box=[x,a+2,x+2,a+4]))
        out.append(dict(layer='U',box=[-34,20,-22,36]))
        # Preserve source topology but move one external-access contract pin to actual upper SD island.
        for a in c['anchors']:
            if a['net']=='TAIL' and a['role'] in ('electrode1','shared_junction'):a['point']=[-12,32]
        for pin in c['pins']:
            if pin['net']=='TAIL':pin['box']=[-16,30,-8,36];pin['anchor']=[-12,32]
        # Tag intentional via groups so the open/short checker does not rely on net labels.
        for a in (20,30):c['links'].append(dict(net='TAIL',lower='SD',upper='U',cuts=[[-32,a+2,-30,a+4],[-28,a+2,-26,a+4]],lower_point=[-31,a+3],upper_point=[-31,a+3]))
        c['anchors'].append(dict(net='TAIL',layer='U',point=[-31,33],role='fake_bridge'))
        return out
    mutate('DIFF_W8','FAKE_SHARE_U',fake_cut,expect='hard_constraint_failed:shared_sd',not_expect='open_net:TAIL')
    bad_cases={
        'unsupported_process':lambda:tft('BAD',8,4,1,'D','G','S',{**RULES,'no_active':False}),
        'invalid_layer_alias':lambda:tft('BAD',8,4,1,'D','G','S',{**RULES,'layers':{**RULES['layers'],'CUT':[1,0]}}),
        'bad_width_grid':lambda:tft('BAD',10,4,1,'D','G','S'),
        'bad_Wf_max':lambda:tft('BAD',36,4,1,'D','G','S'),
        'invalid_L':lambda:tft('BAD',8,2,1,'D','G','S'),
        'bad_parallel_identity':lambda:parallel('BAD',[dict(name='M1',W=8,L=4,D='D',G='A',S='S'),dict(name='M2',W=8,L=4,D='D',G='B',S='S')]),
        'bad_logic_height':lambda:logic_cell('BAD','NAND',8,72),
        'bad_seam_height':lambda:abut_row('BAD',[logic_cell('A','INV',8,80),logic_cell('B','NAND',8,84)]),
    }
    for k,f in bad_cases.items():
        try:f();res[k]={'test_pass':False,'observed':'accepted invalid input'}
        except Hold as e:res[k]={'test_pass':True,'observed':str(e)}
    (out/'summary.json').write_text(json.dumps(res,indent=2));print('negative/schema tests',sum(x['test_pass'] for x in res.values()),'/',len(res));return all(v['test_pass'] for v in res.values())
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--src',required=True);a.add_argument('--out',required=True);v=a.parse_args();raise SystemExit(not main(v.src,v.out))
