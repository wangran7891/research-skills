import json,copy
from pathlib import Path
def obj(l,n,b): return dict(layer=l,net=n,box=b)
d=dict(profile=dict(dbu=1.0,layers=dict(SD=[1,0],G=[2,0],U=[3,0],CUT_SD=[4,0],CUT_G=[5,0]),width=8,space=6,cut=4,cut_space=4,enclosure=2,via_clear=4,channel_max=5,max_pins=4,max_nets=20,max_tracks=16,max_landings=3,max_candidates_per_net=512,search_cap=20000),bounds=[-30,-40,1600,260],tracks=[170-i*16 for i in range(12)],source=[],pins=[],channels=[[1490,220,1510,225]])
def pin(n,x,l,i,alt=False):
    y=210; d['source'].append(obj(l,n,[x-6,y-6,x+6,y+6]))
    d['pins'].append(dict(net=n,layer=l,point=[x,y],landings=[[x,y],[x+18,y]] if alt else [[x,y]],window=[x-10,y-10,x+(28 if alt else 10),y+10]))
for b in range(4):
    for i,(a,z) in enumerate([(20,320),(70,270),(120,220)]):
        n=['DATA_Q','SCAN_RST','CLOCK_B','ROW5','AN_BIAS','MUX_EN','SAMPLE','REF_FB','WRITE_N','CMP_OUT','Q_QUAL','STROBE'][b*3+i]
        a+=340*b+2*b*i; z+=340*b-3*b*i
        pin(n,a,'G' if (i+b)%2 else 'SD',i,alt=(b==0 and i==0))
        pin(n,z,'SD' if (i+b)%2 else 'G',i)
        if b==2 and i==2: pin(n,a+50,'G',i)
# Actual obstruction blocks first candidate and not the shifted landing or adjacent routing.
d['source'].append(obj('U','OBST',[12,185,27,197]))
# One actual TFT channel, completely outside the route field.
d['source']+= [obj('SD','DEV_D',[1490,204,1510,220]),obj('SD','DEV_S',[1490,225,1510,241]),obj('G','DEV_G',[1488,216,1512,229])]
Path('fixtures/varied.json').write_text(json.dumps(d,indent=2))
b=copy.deepcopy(d)
b['source'].append(obj('U','BAR',[0,180,1400,189]))
# make first individual source obstruction not overlap the global obstruction
b['source']=[q for q in b['source'] if q['net']!='OBST']
Path('fixtures/blocked.json').write_text(json.dumps(b,indent=2))
