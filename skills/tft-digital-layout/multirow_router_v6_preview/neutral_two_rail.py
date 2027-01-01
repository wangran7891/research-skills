"""Neutral two-rail source tile fixture. Explicit diode-load graph, no polarity/logic claim.
Fixed neutral synthetic profile only; no guessed third rail.
"""
from pathlib import Path
import json,hashlib
from primitives import Primitive
from process_profile import validate,Hold
from verify3 import verify
from stream import read
from router import canon,savej
def h(p,l,x,X,y,w=4):
    if x!=X:p.rect(l,[min(x,X),y-w//2,max(x,X),y+w//2])
def v(p,l,x,y,Y,w=4):
    if y!=Y:p.rect(l,[x-w//2,min(y,Y),x+w//2,max(y,Y)])
def link(p,net,l,x,y,vertical=False):
    # Neutral profile: 2 cuts, width2, space2, enclosure2, size 10x8 or 8x10.
    b=[x-4,y-5,x+4,y+5] if vertical else [x-5,y-4,x+5,y+4]
    p.rect(l,b);p.rect('U',b)
    cuts=([[x-1,y-3,x+1,y-1],[x-1,y+1,x+1,y+3]] if vertical else [[x-3,y-1,x-1,y+1],[x+1,y-1,x+3,y+1]])
    for q in cuts:p.rect('CUT',q)
    p.anchor(net,l,[x,y],'via_'+net);p.anchor(net,'U',[x,y],'via_U_'+net);p.links.append(dict(net=net,lower=l,upper='U',cuts=cuts,lower_point=[x,y],upper_point=[x,y]))
def device(n,D,G,S,W):return dict(name=n,D=D,G=G,S=S,W=W)
def make(name,widths,profile,H=124):
    p=Primitive(name,'neutral_two_rail_source',profile);r=p.r
    if any(r[k]!=v for k,v in {'L':4,'W_grid':4,'metal_width':4,'metal_space':4,'gate_overlap_min':2,'via_size':2,'via_space':2,'via_enclosure':2,'via_other_clear':4,'via_channel_clear':4,'min_cuts':2}.items()):raise Hold('Fixture source generator only tested neutral rule')
    if len(widths)==2:
        pull,load=widths;ds=[device('P0','Y','A','RA',pull),device('LOAD','Y','Y','RB',load)];nets=['RA','Y','RB']
    elif len(widths)==3:
        a,b,load=widths;ds=[device('P0','X','B','RA',a),device('P1','Y','A','X',b),device('LOAD','Y','Y','RB',load)];nets=['RA','X','Y','RB']
    else:raise Hold('Fixture 1 or 2 pull + load')
    n=len(ds);bottom=H-8-(n+1)*16-n*4;M=max(widths)//2;cx=24+M;gx=cx+M+8;xs=[gx+12+16*j for j in range(n-1)];W=xs[-1]+8;ports=[]
    for j,net in enumerate(nets):
        y=bottom+20*j;lo=widths[max(0,j-1)]//2;hi=widths[min(n-1,j)]//2
        p.rect('SD',[cx-lo,y,cx+lo,y+9]);p.rect('SD',[cx-hi,y+7,cx+hi,y+16]);p.anchor(net,'SD',[cx,y+8],'local_electrode')
        m=min(lo,hi);p.pin(net,'SD',[cx-m,y+4,cx+m,y+12],'local_probe','internal')
    for j,d in enumerate(ds):
        y=bottom+16+20*j;x=cx-d['W']//2;X=cx+d['W']//2
        p.device(d['name'],d['D'],d['G'],d['S'],d['W'],1)
        if j<n-1:
            p.rect('G',[x,y-2,gx+5,y+6]);p.pin(d['G'],'G',[gx-5,y-2,gx+5,y+6],'local_gate','internal')
        else:
            # Actual diode-load D=G=Y ties output electrode through closest left-side local landing.
            gl=16;p.rect('G',[gl-5,y-2,X,y+6]);p.pin('Y','G',[gl-5,y-2,gl+5,y+6],'local_load_gate','internal')
        p.channel(d['name'],d['D'],d['G'],d['S'],[x,y,X,y+4],nets[j],nets[j+1])
    for j in range(1,n):p.hard('shared_sd',net=nets[j],lower_channel=j-1,upper_channel=j,max_face_separation=16)
    rb={'RA':[0,0,W,8],'RB':[0,H-8,W,H]}
    for net,b in rb.items():p.pin(net,'SD',b,'rail','both');ports.append(dict(net=net,layer='SD',box=b,class_='rail',direction='both'))
    v(p,'SD',cx,4,bottom+8,4);v(p,'SD',cx,H-16,H-4,4)
    yc=bottom+20*(n-1)+8;h(p,'SD',12,cx,yc,8);v(p,'SD',12,16,yc,8)
    yport=[8,12,16,49];p.pin('Y','SD',yport,'signal_strip','bottom');ports.append(dict(net='Y',layer='SD',box=yport,class_='signal',direction='bottom'))
    for j,d in enumerate(ds[:-1]):
        gy=bottom+18+20*j;sx=xs[j];net=d['G']
        link(p,net,'G',gx,gy);h(p,'U',gx,sx,gy,8);link(p,net,'SD',sx,gy);v(p,'SD',sx,16,gy,8)
        b=[sx-4,12,sx+4,49];p.pin(net,'SD',b,'signal_strip','bottom');ports.append(dict(net=net,layer='SD',box=b,class_='signal',direction='bottom'))
    gy=bottom+18+20*(n-1)
    link(p,'Y','G',16,gy);link(p,'Y','SD',12,yc-2,vertical=True);v(p,'U',12,yc-2,gy,8);h(p,'U',12,16,gy,8)
    p.hard('axis',value='Y');p.hard('no_u_over_channel')
    p.hard('explicit_rail_identities',rail_ids=['RA','RB'],facing_rail='RA',boxes=rb,sign=1)
    return p,dict(footprint=[0,0,W,H],ports=ports,rail_ids=['RA','RB'],facing_rail='RA',function_claim='explicit D=G diode-load connection graph only, no polarity/logic truth claim')
def main():
    p=validate(Path('fixtures/neutral_profile.json'));out=Path('fixtures/tiles2');out.mkdir(parents=True,exist_ok=False)
    for name,ws in [('TWO_INV',[8,4]),('TWO_NAND',[16,16,4])]:
        q,d=make(name,ws,p);g,c=q.save(out,'klayout',.001);co=json.loads(c.read_text());co.update(d);savej(c,co)
        a=verify(g,c);b=verify(g,c,'klayout');savej(out/(name+'.native.json'),a);savej(out/(name+'.klayout.json'),b);print(name,a['status'],a['errors'],b['status'])
        if not a['status']==b['status']=='PASS':raise SystemExit(1)
        assert canon(read(g,p['layers'],'native',.001)[1])==canon(read(g,p['layers'],'klayout',.001)[1])==canon(q.sh)
if __name__=='__main__':main()
