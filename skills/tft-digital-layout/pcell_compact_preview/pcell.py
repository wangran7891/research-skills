"""Synthetic geometry primitives: no process-specific bias or active inference."""
import json
from pathlib import Path
from stream import write
RULES=dict(stack='synthetic_SD_G_U_CUT',no_active=True,no_ESL=True,axis='Y',L=4,Wgrid=4,Wf_max=32,metal_width=4,metal_space=4,gate_ov=2,via_size=2,via_space=2,via_enc=2,via_clear=4,min_cuts=2,layers={'SD':[1,0],'G':[2,0],'U':[3,0],'CUT':[4,0]})
class Hold(ValueError): pass

def validate_rules(r):
    if set(r)!=set(RULES):raise Hold('Unknown/missing process fields')
    for k in RULES:
        if k=='layers':
            if set(r[k])!=set(RULES[k]) or len({tuple(v) for v in r[k].values()})!=4 or any(len(v)!=2 or any(type(x)!=int or not 0<=x<32768 for x in v) for v in r[k].values()):raise Hold('Invalid layer mapping')
        elif r[k]!=RULES[k]:raise Hold('Unsupported profile value '+k+'; no extrapolation')
    return r

def valid_width(w,r):
    if type(w)!=int or w<r['Wgrid'] or w%r['Wgrid'] or w>r['Wf_max']:raise Hold(f'Unsupported finger width {w}')
    return w

def names(*ns):
    if any(not isinstance(n,str) or not n.strip() for n in ns):raise Hold('Net/device names must be nonempty strings')

class Primitive:
    def __init__(self,name,kind,rules=None):
        self.r=validate_rules(dict(RULES if rules is None else rules));self.name=name;self.kind=kind
        self.sh=[];self.ch=[];self.anchors=[];self.devices=[];self.constraints=[];self.pins=[];self.links=[]
        self.spec={'name':name,'kind':kind,'status':'SYNTHETIC_NOFAB','process':self.r}
    def rect(self,layer,b):
        b=list(b)
        if len(b)!=4 or any(type(z)!=int for z in b) or b[0]>=b[2] or b[1]>=b[3]:raise Hold('Invalid box')
        self.sh.append({'layer':layer,'box':b});return b
    def anchor(self,n,layer,p,role):
        a={'net':n,'layer':layer,'point':list(p),'role':role};self.anchors.append(a);return a
    def pin(self,n,layer,b,role,side):
        self.rect(layer,b);a=self.anchor(n,layer,((b[0]+b[2])//2,(b[1]+b[3])//2),role)
        self.pins.append({'net':n,'layer':layer,'box':list(b),'role':role,'side':side,'anchor':a['point']})
    def hard(self,kind,**attrs):self.constraints.append({'type':kind,'hard':True,'verified':None,**attrs})
    def soft(self,kind,**attrs):self.constraints.append({'type':kind,'hard':False,'verified':None,**attrs})
    def channel(self,d,g,s,dev,b,lower,upper):
        names(d,g,s,dev)
        if d==s or set((lower,upper))!=set((d,s)):raise Hold('S/D identities conflict')
        x,y,X,Y=b;cx=(x+X)//2
        self.ch.append({'device':dev,'axis':'Y','box':list(b),'D':d,'G':g,'S':s,'lower':lower,'upper':upper})
        self.anchor(lower,'SD',(cx,y-1),dev+'.lower');self.anchor(upper,'SD',(cx,Y),dev+'.upper');self.anchor(g,'G',(cx,y),dev+'.G')
    def device(self,n,d,g,s,w,nf):
        names(n,d,g,s)
        if d==s:raise Hold('D/S short not a device')
        if n in [v['name'] for v in self.devices]:raise Hold('Duplicate device name')
        self.devices.append(dict(name=n,D=d,G=g,S=s,W=w,L=self.r['L'],NF=nf))
    def contract(self):
        self.spec.update(devices=self.devices,channels=self.ch,anchors=self.anchors,pins=self.pins,constraints=self.constraints,links=self.links)
        return self.spec
    def save(self,directory,backend='auto',dbu=1):
        directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
        gd=directory/(self.name+'.gds');js=directory/(self.name+'.json')
        if gd.exists() or js.exists():raise FileExistsError('Version already exists; select new output directory')
        source=self.contract();source['gds_dbu_um']=dbu;source['backend']=write(gd,self.name,self.sh,self.r['layers'],backend,dbu)
        js.write_text(json.dumps(source,indent=2));return gd,js

def _comb(name,fingers,kind,rules=None):
    # entries are independent source devices/fingers, identical terminal identities and width by construction.
    p=Primitive(name,kind,rules);r=p.r;t=16;L=r['L'];o=r['gate_ov'];space=r['metal_space']
    if not 1<=len(fingers)<=16:raise Hold('1..16 fingers per primitive')
    w,d,g,s=fingers[0]['w'],fingers[0]['D'],fingers[0]['G'],fingers[0]['S'];valid_width(w,r)
    if any((v['w'],v['D'],v['G'],v['S'])!=(w,d,g,s) for v in fingers):raise Hold('Parallel sharing requires same G,D,S and Wf; cannot silently share')
    N=len(fingers);h=(N+1)*t+N*L;x=-w//2;X=w//2
    left=[x-12,0,x-space,h];right=[X+space,0,X+12,h]
    for j in range(N+1):
        y=j*(L+t);b=[x-12 if j%2==0 else x,y,X if j%2==0 else X+12,y+t]
        p.rect('SD',b);net=s if j%2==0 else d;p.anchor(net,'SD',((x+X)//2,y+t//2),'tooth'+str(j))
    # no side buses on single TFT; on multifinger these are short, local comb roots only.
    if N>1:p.rect('SD',left);p.rect('SD',right)
    p.pin(s,'SD',[x-12,0,x-4,t], 'source', 'left');p.pin(d,'SD',[X+4,t+L,X+12,2*t+L],'drain','right')
    for j,v in enumerate(fingers):
        y=(j+1)*t+j*L; p.rect('G',[x,y-o,X,y+L+o]);p.channel(d,g,s,v['name'],[x,y,X,y+L],s if j%2==0 else d,d if j%2==0 else s)
    # A G spine inside the width stays over already-aligned SD teeth. No gate in ordinary side clearance.
    y=t-o;Y=N*t+(N-1)*L+L+o
    p.rect('G',[x,-8,x+4,Y])
    # Exit via the outer SD tooth in Y, avoiding gate over side-bus clearances.
    p.pin(g,'G',[x,-8,x+8,0],'gate','bottom')
    p.hard('axis',value='Y');p.hard('comb_teeth',count=N+1,channel_indices=list(range(N)),sd_nets=[s,d]);p.soft('local_bbox',area=h*(w+32));return p

def tft(name,W,L,NF,D,G,S,rules=None,device='M1'):
    r=validate_rules(dict(RULES if rules is None else rules))
    if L!=r['L'] or type(NF)!=int or not 1<=NF<=16 or type(W)!=int or W%NF:raise Hold('Invalid L/W/NF')
    wf=valid_width(W//NF,r);f=dict(name=device,w=wf,D=D,G=G,S=S)
    p=_comb(name,[f]*NF,'single' if NF==1 else 'interdigitated',r);p.device(device,D,G,S,W,NF);return p

def parallel(name,devices,rules=None):
    if len(devices)<2:raise Hold('Parallel requires >=2 devices')
    p=_comb(name,[dict(name=d['name'],w=d['W'],D=d['D'],G=d['G'],S=d['S']) for d in devices],'parallel',rules)
    for d in devices:
        if d.get('L')!=p.r['L'] or d.get('NF',1)!=1:raise Hold('Parallel primitive only NF1 per source device')
        p.device(d['name'],d['D'],d['G'],d['S'],d['W'],1)
    p.hard('parallel_identity',devices=[d['name'] for d in devices]);return p

def chain(name,devices,sd_nets,kind='series',rules=None,*,mirror=False,logic=False,height=None):
    # A shared strip has independently sized lower/upper half, joined through a common centred SD overlap.
    # Each face has exactly its adjacent device width. Rectangles overlap at the seam by 2 um.
    p=Primitive(name,kind,rules);r=p.r;n=len(devices);t=16;L=r['L'];o=r['gate_ov']
    if not 1<=n<=8 or len(sd_nets)!=n+1 or len(set(sd_nets))!=len(sd_nets):raise Hold('Linear chain requires distinct ordered electrode nets; cycle/branch unsupported')
    w=[valid_width(d['W'],r) for d in devices];M=max(w)//2
    if any(d.get('NF',1)!=1 or d['L']!=L for d in devices):raise Hold('Chain supports NF1 each; L fixed')
    if mirror and (n!=2 or w[0]!=w[1] or devices[0]['G']!=devices[1]['G']):raise Hold('Matched two-device mirror only')
    gs=[d['G'] for d in devices]
    if not mirror and not logic and (len(set(gs))!=len(gs) or set(gs)&set(sd_nets)):raise Hold('Repeated/SD-connected gates require explicit routed template')
    if logic and (n not in (2,3) or gs[0]!=sd_nets[1] or len(set(gs))!=len(gs) or set(gs[1:])&set(sd_nets)):raise Hold('Logic only diode-load INV/NAND stacks as specified')
    band=[t]*(n+1)
    default_h=sum(band)+n*L
    if height is None:height=default_h
    if height<default_h or (height-default_h)%4 or (height!=default_h and not logic):raise Hold('Height cannot fit chain or non-logic fixed height requested')
    if logic:band[1]+=height-default_h
    bottom=[0]
    for j in range(n):bottom.append(bottom[-1]+band[j]+L)
    if logic:
        rail_x=-M-20;rail_X=M+40;p.spec['footprint']=[rail_x,0,rail_X,height]
    for j,net in enumerate(sd_nets):
        y=bottom[j];T=band[j];lo=w[max(j-1,0)]//2;hi=w[min(j,n-1)]//2
        p.rect('SD',[-lo,y,lo,y+T//2+1]);p.rect('SD',[-hi,y+T//2-1,hi,y+T]);p.anchor(net,'SD',(0,y+T//2),'electrode'+str(j))
        if logic and j in (0,n):
            # Rail spans cell, but only outermost half of outer electrodes reaches outside device x.
            ry=y if j==0 else y+T-8; rb=[rail_x,ry,rail_X,ry+8]
            p.pin(net,'SD',rb,'power_rail','left_right');p.hard('x_rail',net=net,box=rb);continue
        cy=y+T//2
        # Left pin via a center-band tab: never narrows ordinary S/D clearances at channel faces.
        p.rect('SD',[-M-12,cy-4,0,cy+4]);p.pin(net,'SD',[-M-12,cy-4,-M-4,cy+4],'shared_junction' if 0<j<n else 'terminal','left')
        if (mirror and j in (0,n)) or (logic and j==1):
            # Mirror drains have duplicated local access geometry; logic has one diode tie on Y.
            p.rect('SD',[0,cy-4,M+18,cy+4]);p.pin(net,'SD',[M+6,cy-4,M+18,cy+4],'local_drain_access','right')
    for j,d in enumerate(devices):
        if set((d['D'],d['S']))!=set(sd_nets[j:j+2]):raise Hold('Adjacent S/D identity mismatch')
        p.device(d['name'],d['D'],d['G'],d['S'],d['W'],1)
        y=bottom[j]+band[j];x=-w[j]//2;X=w[j]//2
        p.rect('G',[x,y-o,M+36,y+L+o]);p.pin(d['G'],'G',[M+24,y-o,M+36,y+L+o],'gate','right')
        p.channel(d['D'],d['G'],d['S'],d['name'],[x,y,X,y+L],sd_nets[j],sd_nets[j+1])
    for j in range(1,n):
        p.hard('shared_sd',net=sd_nets[j],lower_channel=j-1,upper_channel=j,max_face_separation=band[j]);p.soft('junction_density',max_face_separation=band[j],unit='um')
    p.hard('axis',value='Y')
    if kind in ('diff_pair','mirror'):
        if n!=2 or w[0]!=w[1] or devices[0]['S']!=sd_nets[1] or devices[1]['S']!=sd_nets[1]:raise Hold('Matched common-source pair only')
        p.hard('mirror_about_x_axis',channel_indices=[0,1],axis_y=bottom[1]+band[1]//2,common_source=sd_nets[1]);p.soft('equal_local_access',devices=[d['name'] for d in devices])
    if mirror:
        if gs[0] not in (sd_nets[0],sd_nets[2]):raise Hold('Mirror gate must equal one outer drain')
        j=sd_nets.index(gs[0]);cy=bottom[j]+band[j]//2
        y0=min(cy-4,p.ch[0]['box'][1]-o);Y0=max(cy+4,p.ch[-1]['box'][3]+o)
        p.rect('G',[M+24,y0,M+36,Y0]);_tie(p,gs[0],M,cy)
        p.hard('mirror_ref_identity',ref=gs[0],output=sd_nets[n-j],source=sd_nets[1])
    if logic:
        cy=bottom[1]+band[1]//2;y0=bottom[0]+band[0]-o
        p.rect('G',[M+24,y0,M+36,cy+4]);_tie(p,gs[0],M,cy)
        p.hard('equal_height',height=height);p.hard('side_access',nets=['P','N','Y',*gs[1:]]);p.hard('sd_first',max_u_ties=1)
        p.spec['function_claim']='topology_only_no_logic_levels_or_polarity_claim'
    return p

def _tie(p,net,M,cy):
    y=cy-4;Y=cy+4
    # CUT has inferred two-layer endpoint, either SD+U or G+U; no CUT contacting SD+G simultaneously.
    p.rect('G',[M+24,y,M+36,Y]);p.rect('U',[M+6,y,M+36,Y])
    points=[]
    for layer,base in [('SD',M+6),('G',M+24)]:
        cuts=[]
        for x in [base+2,base+6]:
            b=[x,cy-1,x+2,cy+1];p.rect('CUT',b);cuts.append(b)
        a=p.anchor(net,layer,(base+3,cy),'local_tie_'+layer);points.append(a['point'])
        p.links.append({'net':net,'lower':layer,'upper':'U','cuts':cuts,'lower_point':a['point'],'upper_point':[base+3,cy]})
    p.anchor(net,'U',(M+9,cy),'local_tie_U');p.hard('two_effective_cuts',net=net,count=2,links=len(p.links));p.hard('no_u_over_channel')

def series(name,devices,sd_nets,rules=None):return chain(name,devices,sd_nets,rules=rules)
def diff_pair(name,W,G1,G2,D1,D2,S,rules=None):
    if len({G1,G2,D1,D2,S})!=5:raise Hold('Differential terminals must be distinct except common source')
    ds=[dict(name='M1',W=W,L=4,NF=1,D=D1,G=G1,S=S),dict(name='M2',W=W,L=4,NF=1,D=D2,G=G2,S=S)]
    return chain(name,ds,[D1,S,D2],kind='diff_pair',rules=rules)
def mirror(name,W,REF,OUT,S,rules=None):
    if len({REF,OUT,S})!=3:raise Hold('Mirror external terminals distinct')
    ds=[dict(name='Mref',W=W,L=4,NF=1,D=REF,G=REF,S=S),dict(name='Mout',W=W,L=4,NF=1,D=OUT,G=REF,S=S)]
    return chain(name,ds,[REF,S,OUT],kind='mirror',rules=rules,mirror=True)
def logic_cell(name,kind,W,height=80,rules=None):
    # No polarity assumption: connection graph only. Bottom P rail, top N rail.
    if kind not in ('INV','NAND'):raise Hold('Only topology demonstrations INV/NAND')
    nets=['P','Y','N'] if kind=='INV' else ['P','Y','X','N'];g=['Y','A'] if kind=='INV' else ['Y','A','B']
    ds=[dict(name='M'+str(j),W=W,L=4,NF=1,D=nets[j+1],G=g[j],S=nets[j]) for j in range(len(g))]
    return chain(name,ds,nets,kind=kind,rules=rules,logic=True,height=height)

def abut_row(name,cells,rules=None):
    """Place closed local logic topology primitives side by side. Only power rails may touch seam.
    Exposed gates remain per-cell ports. No signal/global router is claimed.
    """
    import copy
    p=Primitive(name,'logic_row',rules);xpos=0;height=None;seams=[];bounds=[]
    if len(cells)<2:raise Hold('Row requires at least two cells')
    for i,c in enumerate(cells):
        if c.kind not in ('INV','NAND') or c.r!=p.r:raise Hold('Only same-profile local logic cells')
        f=c.spec['footprint'];dx=xpos-f[0];W=f[2]-f[0];h=f[3]-f[1]
        if height is None:height=h
        if h!=height:raise Hold('Unequal cell height')
        pre='C'+str(i)+'_';net=lambda n:n if n in ('P','N') else pre+n
        box=lambda b:[b[0]+dx,b[1],b[2]+dx,b[3]];point=lambda q:[q[0]+dx,q[1]]
        for s in c.sh:p.rect(s['layer'],box(s['box']))
        for a in c.anchors:p.anchor(net(a['net']),a['layer'],point(a['point']),pre+a['role'])
        for v in c.pins:p.pins.append({**v,'net':net(v['net']),'box':box(v['box']),'anchor':point(v['anchor']),'role':pre+v['role']})
        for v in c.devices:p.device(pre+v['name'],net(v['D']),net(v['G']),net(v['S']),v['W'],v['NF'])
        for v in c.ch:
            p.ch.append({**v,'device':pre+v['device'],'box':box(v['box']),**{k:net(v[k]) for k in ('D','G','S','lower','upper')}})
        for v in c.links:p.links.append({**v,'net':net(v['net']),'cuts':[box(b) for b in v['cuts']],'lower_point':point(v['lower_point']),'upper_point':point(v['upper_point'])})
        bounds.append([xpos,0,xpos+W,h]);xpos+=W
        if i!=len(cells)-1:seams.append(xpos)
    p.spec['footprint']=[0,0,xpos,height];p.spec['cell_bounds']=bounds
    p.hard('axis',value='Y');p.hard('equal_height',height=height)
    for net,b in [('P',[0,0,xpos,8]),('N',[0,height-8,xpos,height])]:p.hard('x_rail',net=net,box=b)
    for seam in seams:p.hard('row_seam_only_power',seam=seam,rail_y_ranges=[[0,8],[height-8,height]])
    p.hard('two_effective_cuts',net='each_local_diode_load',count=2,links=len(p.links));p.hard('no_u_over_channel')
    return p
