"""Parameterized bounded primitives, all dimensions in integer drawn micrometres."""
from pathlib import Path
import json
from process_profile import validate,budgets,width,bounds,Hold,allowed_L
from stream import write

class Primitive:
    def __init__(self,name,kind,profile,finished_target=None):
        if not isinstance(name,str) or not name.isascii() or not 1<=len(name)<=32:raise Hold('ASCII cell name <=32')
        self.p=validate(profile);self.b=budgets(self.p);self.r=self.p['rules'];self.name=name;self.kind=kind
        self.sh=[];self.ch=[];self.anchors=[];self.devices=[];self.pins=[];self.links=[];self.cons=[]
        self.target=finished_target
        if finished_target is not None and not isinstance(finished_target,dict):raise Hold('Finished targets are optional explicit metadata objects, never sizing inputs')
    def rect(self,l,b):
        if l not in self.p['layers'] or len(b)!=4 or any(type(q)!=int for q in b) or b[0]>=b[2] or b[1]>=b[3]:raise Hold('Bad rectangle')
        self.sh.append({'layer':l,'box':list(b)});return list(b)
    def anchor(self,net,l,pt,role):
        if not isinstance(net,str) or not net:raise Hold('Invalid net')
        self.anchors.append({'net':net,'layer':l,'point':list(pt),'role':role})
    def pin(self,net,l,b,role,side):
        self.rect(l,b);q=[(b[0]+b[2])//2,(b[1]+b[3])//2];self.anchor(net,l,q,role)
        self.pins.append(dict(net=net,layer=l,box=b,role=role,side=side,anchor=q))
    def hard(self,k,**kw):self.cons.append(dict(type=k,hard=True,verified=None,**kw))
    def device(self,n,D,G,S,W,NF,L=None):
        if not all(isinstance(x,str) and x for x in (n,D,G,S)) or D==S or n in [d['name'] for d in self.devices]:raise Hold('Distinct source/drain and unique device name required')
        if type(NF)!=int or not 1<=NF<=16 or type(W)!=int or W%NF:raise Hold('Invalid W/NF')
        width(W//NF,self.p)
        lengths=allowed_L(self.p)
        if L is None:
            if len(lengths)!=1:raise Hold('Device requires explicit drawn L in mixed profile')
            L=lengths[0]
        if isinstance(L,list):
            if len(L)!=NF or any(type(v)!=int or v not in lengths for v in L):raise Hold('Explicit per-finger drawn L list must match NF and allowed lengths')
        elif type(L)!=int or L not in lengths:raise Hold('Drawn L not explicitly allowed')
        self.devices.append(dict(name=n,D=D,G=G,S=S,W_drawn=W,L_drawn=L,NF=NF))
    def channel(self,n,D,G,S,b,low,high):
        if {D,S}!={low,high}:raise Hold('SD identity')
        x,y,X,Y=b;cx=(x+X)//2
        self.ch.append(dict(device=n,D=D,G=G,S=S,axis='Y',box=b,lower=low,upper=high))
        self.anchor(low,'SD',[cx,y-1],n+'.lower');self.anchor(high,'SD',[cx,Y],n+'.upper');self.anchor(G,'G',[cx,y],n+'.gate')
    def contract(self,dbu):
        return dict(name=self.name,kind=self.kind,status='REVIEW_NOFAB',profile=self.p,budgets=self.b,dimensions={'drawn_only':True,'finished_target_metadata':self.target,'etched_dimensions':'UNKNOWN_NO_TRANSFORM'},gds_dbu_um=dbu,devices=self.devices,channels=self.ch,anchors=self.anchors,pins=self.pins,links=self.links,constraints=self.cons)
    def save(self,directory,backend='auto',dbu=.001):
        directory=Path(directory);directory.mkdir(parents=True,exist_ok=True);g=directory/(self.name+'.gds');c=directory/(self.name+'.json')
        if g.exists() or c.exists():raise FileExistsError('Preserve prior version')
        co=self.contract(dbu);co['backend']=write(g,self.name,self.sh,self.p['layers'],backend,dbu);c.write_text(json.dumps(co,indent=2),encoding='utf-8');return g,c

def _band(cy,t):return cy-t//2,cy-t//2+t
def _comb(name,devs,profile,kind,finished_target=None):
    p=Primitive(name,kind,profile,finished_target);r=p.r;b=p.b
    if 'L' not in r:raise Hold('Use mixed-length island packer, legacy primitive uses scalar L')
    L=r['L'];T=b['electrode_thickness'];m=r['metal_width'];s=r['metal_space'];o=b['gate_overlap']
    N=len(devs)
    if not 1<=N<=16:raise Hold('1..16 fingers')
    w,D,G,S=devs[0]['Wf'],devs[0]['D'],devs[0]['G'],devs[0]['S'];width(w,p.p)
    if len({D,G,S})!=3:raise Hold('Comb requires distinct D/G/S; local tie needs explicit template')
    if any((d['Wf'],d['D'],d['G'],d['S'])!=(w,D,G,S) for d in devs):raise Hold('Parallel requires identical Wf and D/G/S')
    x,X=bounds(w);left=x-s-m;right=X+s+m;H=(N+1)*T+N*L
    for j in range(N+1):
        y=j*(T+L);p.rect('SD',[left if j%2==0 else x,y,X if j%2==0 else right,y+T])
        p.anchor(S if j%2==0 else D,'SD',[(x+X)//2,y+T//2],'tooth_'+str(j))
    if N>1:p.rect('SD',[left,0,x-s,H]);p.rect('SD',[X+s,0,right,H])
    p.pin(S,'SD',[left,0,x-s,T],'source','left');p.pin(D,'SD',[X+s,T+L,right,2*T+L],'drain','right')
    for j,d in enumerate(devs):
        y=(j+1)*T+j*L;p.rect('G',[x,y-o,X,y+L+o]);p.channel(d['name'],D,G,S,[x,y,X,y+L],S if j%2==0 else D,D if j%2==0 else S)
    # Gate spine stays strictly inside active x range; exits past end electrode, never across ordinary SD side gaps.
    Y=N*T+(N-1)*L+L+o;p.rect('G',[x,-m,x+m,Y]);p.pin(G,'G',[x,-m,x+m,0],'gate','bottom')
    p.hard('axis',value='Y');p.hard('comb_teeth',count=N+1,channel_indices=list(range(N)),D=D,S=S);return p

def tft(name,W,NF,D,G,S,profile,device='M1',finished_target=None):
    if type(NF)!=int or not 1<=NF<=16 or type(W)!=int or W%NF:raise Hold('W/NF exact required')
    p=_comb(name,[dict(name=device,Wf=W//NF,D=D,G=G,S=S)]*NF,profile,'single' if NF==1 else 'interdigitated',finished_target);p.device(device,D,G,S,W,NF);return p

def parallel(name,devices,profile,finished_target=None):
    if len(devices)<2:raise Hold('At least two devices')
    if any(d.get('NF',1)!=1 or d.get('L_drawn',validate(profile)['rules']['L'])!=validate(profile)['rules']['L'] for d in devices):raise Hold('Parallel supports explicit NF1 and profile L')
    p=_comb(name,[dict(name=d['name'],D=d['D'],G=d['G'],S=d['S'],Wf=d['W_drawn']) for d in devices],profile,'parallel',finished_target)
    for d in devices:p.device(d['name'],d['D'],d['G'],d['S'],d['W_drawn'],1)
    p.hard('parallel_identity',devices=[d['name'] for d in devices]);return p

def device(n,D,G,S,W):return dict(name=n,D=D,G=G,S=S,W_drawn=W,NF=1)

def chain(name,devices,sd_nets,profile,kind='series',finished_target=None):
    p=Primitive(name,kind,profile,finished_target);r=p.r;b=p.b;n=len(devices);T=b['electrode_thickness']
    if 'L' not in r:raise Hold('Use mixed-length island packer, legacy primitive uses scalar L')
    L=r['L'];m=r['metal_width'];s=r['metal_space'];o=b['gate_overlap'];ls=b['via_landing_short'];ll=b['via_landing_long'];gclear=b['access_clearance']
    if not 1<=n<=8 or len(sd_nets)!=n+1 or len(set(sd_nets))!=n+1:raise Hold('Ordered unique SD chain, 1..8 NF1')
    w=[width(d['W_drawn'],p.p) for d in devices];B=[bounds(v) for v in w];lo=min(x for x,X in B);hi=max(X for x,X in B)
    for j,d in enumerate(devices):
        if d.get('NF',1)!=1 or d.get('L_drawn',L)!=L or {d['D'],d['S']}!=set(sd_nets[j:j+2]):raise Hold('Wrong series identity/NF/L')
        p.device(d['name'],d['D'],d['G'],d['S'],d['W_drawn'],1)
    gs=[d['G'] for d in devices]
    if kind=='mirror':
        if n!=2 or w[0]!=w[1] or gs[0]!=gs[1] or gs[0] not in (sd_nets[0],sd_nets[-1]):raise Hold('Matched mirror reference tie only')
    elif len(set(gs))!=n or set(gs)&set(sd_nets):raise Hold('Repeated or SD-connected gate needs explicit routed template')
    sx=hi+s;sX=sx+ll;gx=sX+gclear;gX=gx+ll
    for j,net in enumerate(sd_nets):
        y=j*(T+L);cy=y+T//2;x0,X0=B[max(j-1,0)];x1,X1=B[min(j,n-1)];dy=m//2
        p.rect('SD',[x0,y,X0,cy+(m-dy)]);p.rect('SD',[x1,cy-dy,X1,y+T])
        p.anchor(net,'SD',[0,cy],'electrode_'+str(j));a,A=_band(cy,ls)
        p.rect('SD',[lo-s-ll,a,max(X0,X1),A]);p.pin(net,'SD',[lo-s-ll,a,lo-s,A],'shared_junction' if 0<j<n else 'terminal','left')
        if kind=='mirror' and j in (0,n):
            p.rect('SD',[min(x0,x1),a,sX,A]);p.pin(net,'SD',[sx,a,sX,A],'mirror_drain_local_access','right')
    for j,d in enumerate(devices):
        y=j*(T+L)+T;x,X=B[j];p.rect('G',[x,y-o,gX,y+L+o]);p.pin(d['G'],'G',[gx,y-o,gX,y+L+o],'gate','right');p.channel(d['name'],d['D'],d['G'],d['S'],[x,y,X,y+L],sd_nets[j],sd_nets[j+1])
    for j in range(1,n):p.hard('shared_sd',net=sd_nets[j],lower_channel=j-1,upper_channel=j,max_face_separation=T)
    p.hard('axis',value='Y')
    if kind in ('diff_pair','mirror'):
        if n!=2 or w[0]!=w[1] or any(d['S']!=sd_nets[1] for d in devices):raise Hold('Matched common-source pair only')
        p.hard('mirror_about_x_axis',channel_indices=[0,1],axis_y=T+L+T//2,common_source=sd_nets[1])
    if kind=='mirror':
        ref=gs[0];j=sd_nets.index(ref);cy=j*(T+L)+T//2;a,A=_band(cy,ls);p.rect('G',[gx,min(a,T-o),gX,max(A,2*T+2*L+o)]);p.rect('U',[sx,a,gX,A])
        for layer,x in [('SD',sx),('G',gx)]:_link(p,ref,layer,x,a)
        p.hard('mirror_identity',ref=ref,output=sd_nets[n-j],source=sd_nets[1]);p.hard('no_u_over_channel')
    return p

def _link(p,net,l,x,y):
    r=p.r;b=p.b;ll=b['via_landing_long'];ls=b['via_landing_short'];v=r['via_size'];enc=r['via_enclosure'];g=r['via_space'];N=r['min_cuts']
    box=[x,y,x+ll,y+ls];p.rect(l,box);p.rect('U',box);cuts=[]
    yy=y+(ls-v)//2
    for j in range(N):
        xx=x+enc+j*(v+g);q=[xx,yy,xx+v,yy+v];p.rect('CUT',q);cuts.append(q)
    pt=[x+enc,yy];p.anchor(net,l,pt,'tie_'+l);p.anchor(net,'U',pt,'tie_U');p.links.append(dict(net=net,lower=l,upper='U',cuts=cuts,lower_point=pt,upper_point=pt))

def series(name,devices,sd_nets,profile,finished_target=None):return chain(name,devices,sd_nets,profile,finished_target=finished_target)
def diff_pair(name,W,D1,D2,G1,G2,S,profile,finished_target=None):
    if len({D1,D2,G1,G2,S})!=5:raise Hold('Distinct pair terminals except source')
    return chain(name,[device('M1',D1,G1,S,W),device('M2',D2,G2,S,W)],[D1,S,D2],profile,'diff_pair',finished_target)
def mirror(name,W,REF,OUT,S,profile,finished_target=None):
    if len({REF,OUT,S})!=3:raise Hold('Distinct mirror nodes')
    return chain(name,[device('Mref',REF,REF,S,W),device('Mout',OUT,REF,S,W)],[REF,S,OUT],profile,'mirror',finished_target)
def x_rail_panel(name,roles,span,profile):
    """Three isolated X rails. Verifies rail-role placement only, NOT a logic cell."""
    if set(roles)!={'VSS','VLOGIC','VTUNE'} or len(set(roles.values()))!=3:raise Hold('Distinct three rail roles')
    p=Primitive(name,'three_rail_panel',profile);m=p.r['metal_width'];s=p.r['metal_space']
    if type(span)!=int or span<3*m:raise Hold('Rail span must exceed rail widths')
    boxes={}
    for j,role in enumerate(('VSS','VLOGIC','VTUNE')):
        y=j*(m+s);b=[0,y,span,y+m];p.pin(roles[role],'SD',b,'rail_'+role,'both');boxes[role]=b
    p.hard('three_rail_roles',roles=roles,boxes=boxes);return p

def logic3(*args,**kwargs):raise Hold('V3 complex logic/row placement not generalized; use reviewed V2 exact profile only')
def facing_rows(*args,**kwargs):raise Hold('V3 row composition not generalized')

