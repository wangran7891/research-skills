"""Flat integer-um rectangle GDS subset. Optional independent KLayout reader/writer."""
from pathlib import Path
import struct

def _rec(t,d,b=b''):
    if len(b)%2:b+=b'\0'
    return struct.pack('>HBB',4+len(b),t,d)+b

def _ints(*v): return struct.pack('>'+str(len(v))+'h',*v)
def _real(x):
    if not x:return b'\0'*8
    exp=64;sgn=128 if x<0 else 0;x=abs(x)
    while x>=1:x/=16;exp+=1
    while x<1/16:x*=16;exp-=1
    return bytes([exp|sgn])+int(x*(1<<56)).to_bytes(7,'big')

def dbu_scale(dbu):
    if isinstance(dbu,bool) or dbu not in (1, .001):
        raise ValueError("unsupported_dbu: only 1 or .001 um")
    return 1 if dbu==1 else 1000

def write(path, name, shapes, layers, backend='auto', dbu=1):
    scale=dbu_scale(dbu)
    assert len(name)<=32 and name.isascii()
    if backend in ('auto','klayout'):
        try: import klayout.db as k
        except ImportError:
            if backend=='klayout': raise
        else:
            ly=k.Layout();ly.dbu=float(dbu); c=ly.create_cell(name)
            for s in shapes:c.shapes(ly.layer(*layers[s['layer']])).insert(k.Box(*[v*scale for v in s['box']]))
            ly.write(str(path));return 'klayout'
    date=_ints(2026,12,31,0,0,0)*2
    b=_rec(0,2,_ints(600))+_rec(1,2,date)+_rec(2,6,b'SYNTH_PCELLS')+_rec(3,5,_real(dbu)+_real(dbu*1e-6))
    b+=_rec(5,2,date)+_rec(6,6,name.encode())
    for s in shapes:
        x,y,X,Y=[v*scale for v in s['box']];l,d=layers[s['layer']]
        b+=_rec(8,0)+_rec(13,2,_ints(l))+_rec(14,2,_ints(d))+_rec(16,3,struct.pack('>10i',x,y,X,y,X,Y,x,Y,x,y))+_rec(17,0)
    b+=_rec(7,0)+_rec(4,0);Path(path).write_bytes(b);return 'native_rect_gds'

def read(path,layers,backend='native',expected_dbu=1):
    scale=dbu_scale(expected_dbu)
    def coord(v):
        if v%scale:raise ValueError('noninteger_physical_coordinate')
        return v//scale
    lmap={tuple(v):n for n,v in layers.items()}
    if backend=='klayout':
        import klayout.db as k
        ly=k.Layout();ly.read(str(path))
        if abs(ly.dbu-expected_dbu)>1e-12:raise ValueError('wrong_dbu')
        c=ly.top_cell();assert c is not None and c.child_cells()==0
        sh=[]
        for li in ly.layer_indices():
            info=ly.get_info(li);layer=lmap[(info.layer,info.datatype)]
            for s in c.shapes(li).each():
                if not s.is_box():raise ValueError('Only flat boxes supported')
                box=s.box;sh.append({'layer':layer,'box':[coord(v) for v in [box.left,box.bottom,box.right,box.top]]})
        return c.name,sh
    data=Path(path).read_bytes();i=0;sh=[];name=None;state=None;dbu=None;ended=False
    def real(b):return ((-1 if b[0]&128 else 1)*int.from_bytes(b[1:],'big')/(1<<56)*16**((b[0]&127)-64))
    while i<len(data):
        n,t,d=struct.unpack('>HBB',data[i:i+4]);assert n>=4 and i+n<=len(data);v=data[i+4:i+n];i+=n
        if t==3:
            dbu=real(v[8:]);uu=real(v[:8])
            if abs(dbu-expected_dbu*1e-6)>1e-15 or abs(uu-expected_dbu)>1e-12:raise ValueError('wrong_dbu')
        elif t==6:assert name is None;name=v.rstrip(b'\0').decode()
        elif t in (8,45):assert state is None;state={}
        elif t==13:state['l']=struct.unpack('>h',v)[0]
        elif t in (14,46):state['d']=struct.unpack('>h',v)[0]
        elif t==16:
            xy=list(zip(*[iter(struct.unpack('>'+str(len(v)//4)+'i',v))]*2));assert len(xy)==5 and xy[0]==xy[-1]
            xs=[p[0] for p in xy[:-1]];ys=[p[1] for p in xy[:-1]];x,X=min(xs),max(xs);y,Y=min(ys),max(ys)
            assert set(xy[:-1])=={(x,y),(X,y),(X,Y),(x,Y)} and x<X and y<Y
            state['box']=[coord(v) for v in [x,y,X,Y]]
        elif t==17:
            sh.append({'layer':lmap[(state['l'],state['d'])],'box':state['box']});state=None
        elif t==4:ended=True;break
        elif t not in (0,1,2,5,7):raise ValueError(f'Unsupported GDS record {t}')
    assert name and ended and dbu is not None and state is None
    return name,sh
