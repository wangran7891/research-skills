from pathlib import Path
import json
from router import load,savej,read,write,transbox,transpoint
from verify3 import verify
base=Path('fixtures/tiles2');g=base/'TWO_INV.gds';c=load(base/'TWO_INV.json');_,sh=read(g,c['profile']['layers'],'native',.001);H=c['footprint'][3];B=lambda v:transbox(v,0,H,True);P=lambda v:transpoint(v,0,H,True)
c['name']='TWO_INV_TOP'
for q in c['anchors']:q['point']=P(q['point'])
for q in c['pins']:q['box']=B(q['box']);q['anchor']=P(q['anchor']);q['side']='top' if q['side']=='bottom' else q['side']
for q in c['channels']:q['box']=B(q['box']);q['lower'],q['upper']=q['upper'],q['lower']
for q in c['links']:q['cuts']=[B(b) for b in q['cuts']];q['lower_point']=P(q['lower_point']);q['upper_point']=P(q['upper_point'])
for q in c['constraints']:
 if q['type']=='shared_sd':q['lower_channel'],q['upper_channel']=q['upper_channel'],q['lower_channel']
 if q['type']=='explicit_rail_identities':q['boxes']={n:B(b) for n,b in q['boxes'].items()};q['sign']=-1
for q in c['ports']:q['box']=B(q['box']);q['direction']='top' if q['direction']=='bottom' else q['direction']
out=base/'TWO_INV_TOP.gds';j=base/'TWO_INV_TOP.json';
if out.exists() or j.exists():raise FileExistsError('Preserve existing reflected source')
write(out,c['name'],[dict(layer=z['layer'],box=B(z['box'])) for z in sh],c['profile']['layers'],'klayout',.001);savej(j,c)
a=verify(out,j);b=verify(out,j,'klayout');savej(base/'TWO_INV_TOP.native.json',a);savej(base/'TWO_INV_TOP.klayout.json',b);assert a['status']==b['status']=='PASS';savej(Path('fixtures/two_top_descriptor.json'),{k:c[k] for k in ('footprint','ports','rail_ids','facing_rail')});print('top-source PASS both')
