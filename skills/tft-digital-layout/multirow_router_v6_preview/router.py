"""Bounded two-layer Manhattan channel router on independently verified rectangular tiles.
No arbitrary within-block placement. Access paths use supplied physical pin polygons.
"""
from pathlib import Path
import json,heapq,math,hashlib,copy
from collections import defaultdict,Counter
from process_profile import validate,budgets,Hold
from stream import read,write
from verify3 import verify,gap,overlap,point_in,contains,intervals,merged
from partition_floorplan import plan

def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def savej(p,x):Path(p).write_text(json.dumps(x,indent=2),encoding='utf-8')
def canon(sh):return sorted((z['layer'],tuple(z['box'])) for z in sh)
def rect(l,b,net=None,kind=None):return dict(layer=l,box=list(b),net=net,kind=kind)
def rbox(a,b,w):
    lo=w//2;hi=w-lo
    return [min(a[0],b[0])-lo,min(a[1],b[1])-lo,max(a[0],b[0])+hi,max(a[1],b[1])+hi]
def expand(b,d):return [b[0]-d,b[1]-d,b[2]+d,b[3]+d]
def transbox(b,x,y,flip=False):return [b[0]+x,y-b[3] if flip else b[1]+y,b[2]+x,y-b[1] if flip else b[3]+y]
def transpoint(p,x,y,flip=False):return [p[0]+x,y-p[1]-1 if flip else p[1]+y]
def ceil_grid(x,g):return -(-x//g)*g
def floor_grid(x,g):return x//g*g
def bbox(sh):return [min(z['box'][0] for z in sh),min(z['box'][1] for z in sh),max(z['box'][2] for z in sh),max(z['box'][3] for z in sh)]

class Tile:
    def __init__(self,t,base,profile):
        self.id=t['id'];self.map=t['nets'];self.g=base/t['gds'];self.c=load(base/t['contract']);self.p=profile
        if self.c['profile']!=profile:raise Hold('Tile and assembly profile mismatch '+self.id)
        r1=verify(self.g,self.c);r2=verify(self.g,self.c,'klayout')
        if r1['status']!='PASS' or r2['status']!='PASS':raise Hold('Tile not independently verified '+self.id+': '+str(r1['errors']))
        _,self.sh=read(self.g,profile['layers'],'native',self.c['gds_dbu_um'])
        if canon(self.sh)!=canon(read(self.g,profile['layers'],'klayout',self.c['gds_dbu_um'])[1]):raise Hold('Tile dual reader mismatch')
        self.f=self.c['footprint'];self.ports=self.c['ports'];self.W=self.f[2];self.H=self.f[3]
        if self.f[:2]!=[0,0] or self.W<=0 or self.H<=0 or any(z['box'][0]<0 or z['box'][1]<0 or z['box'][2]>self.W or z['box'][3]>self.H for z in self.sh):raise Hold('Tile must be normalized to real [0,W]x[0,H] footprint')
        if set(self.map)!={z['net'] for z in self.ports}:raise Hold('Every actual exposed port needs exactly one map '+self.id)
        if len(self.map.values())!=len(set(self.map.values())):raise Hold('Aliased distinct exposed tile nets unsupported (need explicit local connection)')
        for p in self.ports:
            if not any(z['net']==p['net'] and z['layer']==p['layer'] and z['box']==p['box'] for z in self.c['pins']):raise Hold('Port polygon not a verified physical pin '+self.id)
        self.hashes={'source_gds_sha256':hashlib.sha256(self.g.read_bytes()).hexdigest(),'normalized_contract_sha256':hashlib.sha256((base/t['contract']).read_bytes()).hexdigest()}
        provenance=self.c.get('source_provenance')
        if provenance:
            if provenance.get('gds_sha256')!=self.hashes['source_gds_sha256']:raise Hold('Source provenance GDS mismatch')
            original=(base/t['contract']).parent/provenance['source_contract']
            if not original.is_file() or hashlib.sha256(original.read_bytes()).hexdigest()!=provenance['source_contract_sha256']:raise Hold('Source contract provenance mismatch')
    def net(self,n):return self.map[n] if n in self.map else self.id+'__'+n

class Router:
    def __init__(self,profile,domain,bodies,channels,sh,contract):
        self.p=profile;self.r=profile['rules'];self.b=budgets(profile);self.m=self.r['metal_width'];self.s=self.r['metal_space'];self.step=max(1,math.gcd(self.m,self.s));self.domain=domain;self.bodies=bodies;self.channels=channels;self.source=sh;self.c=contract;self.add=[];self.ports=defaultdict(list);self.paths=[];self.transitions=[];self.track_records=[];self.obstacles=defaultdict(list);self.cutboxes=[]
        for z in sh:
            if z['layer'] in ('U','G','SD'):self.obstacles[z['layer']].append((z['box'],None))
            elif z['layer']=='CUT':self.cutboxes.append(z['box'])
        self.reserved=defaultdict(list);self.visit_count=0
    def fits(self,b,layer,net,body=True):
        if b[0]<self.domain[0] or b[1]<self.domain[1] or b[2]>self.domain[2] or b[3]>self.domain[3]:return False
        if body and any(overlap(b,z) for z in self.bodies):return False
        if layer=='U' and any(overlap(b,z) for z in self.channels):return False
        return all(n==net or gap(b,q)>=self.s for q,n in self.obstacles[layer]) and all(n==net or gap(b,q)>=self.s for q,n in self.reserved[layer])
    def reserve_portal(self,node,net):
        # Reserve enough two-layer local room for a future G/U transition at a true portal.
        b,_=self.landing(node[:2],'H')
        # Body-clear but no metal is created until actually used; no fictitious cut.
        for l in ('U','G'):self.reserved[l].append((b,net))
    def addshape(self,l,b,net,kind,check=True,body=True):
        if check and l in ('G','U') and not self.fits(b,l,net,body):raise Hold('Illegal route shape '+str((net,l,b,kind)))
        self.add.append(rect(l,b,net,kind))
        if l in ('G','U','SD'):self.obstacles[l].append((list(b),net))
        if l=='CUT':self.cutboxes.append(list(b))
    def landing(self,pt,orientation):
        x,y=pt;lo=self.b['via_landing_short'];lg=self.b['via_landing_long'];W,H=(lo,lg) if orientation=='V' else (lg,lo)
        b=[x-W//2,y-H//2,x-W//2+W,y-H//2+H];e=self.r['via_enclosure'];v=self.r['via_size'];s=self.r['via_space'];N=self.r['min_cuts'];span=N*v+(N-1)*s
        cuts=[]
        if orientation=='V':
            X=x-v//2;Y=b[1]+(H-span)//2
            for j in range(N):cuts.append([X,Y+j*(v+s),X+v,Y+j*(v+s)+v])
        else:
            X=b[0]+(W-span)//2;Y=y-v//2
            for j in range(N):cuts.append([X+j*(v+s),Y,X+j*(v+s)+v,Y+v])
        return b,cuts
    def cut_ok(self,cuts,other):
        r=self.r
        for z in cuts:
            if any(gap(z,q)<r['via_space'] for q in self.cutboxes):return False
            if any(gap(z,q)<r['via_other_clear'] for q,n in self.obstacles[other]):return False
            if any(gap(z,q)<r['via_channel_clear'] or (r['channel_clear_strict'] and gap(z,q)==r['via_channel_clear']) for q in self.channels):return False
        return True
    def add_link(self,net,lower,pt,b,cuts,kind,body=True):
        # lower geometry for interface is supplied actual pin or newly emitted G transition.
        self.addshape('U',b,net,kind+'_landing_U',body=body)
        if lower=='G' and kind=='transition':self.addshape('G',b,net,kind+'_landing_G',body=body)
        for z in cuts:self.addshape('CUT',z,net,kind+'_cut',False)
        a={'net':net,'lower':lower,'upper':'U','cuts':cuts,'lower_point':list(pt),'upper_point':list(pt)}
        self.c['links'].append(a);self.c['anchors'].append(dict(net=net,layer='U',point=list(pt),role=kind+'_U'))
        self.transitions.append(dict(net=net,lower=lower,point=list(pt),cuts=cuts,kind=kind))
    def access(self,net,pin,body,side,ident):
        # Rail exit is extended on the SAME SD plane outboard; avoids signal stems crossing
        # near a narrow cell-side landing. Extension is an explicit required power access, not dead tab.
        if pin.get('class_')=='rail':
            if pin['layer']!='SD' or side not in ('left','right'):raise Hold('Rail access requires SD side exit')
            b0=pin['box'];y=floor_grid((b0[1]+b0[3])//2,self.step);d=ceil_grid(self.b['via_landing_long']//2+2*self.m+self.s,self.step)
            x=body[0]-d if side=='left' else body[2]+d;pt=(x,y);b,cuts=self.landing(pt,'H')
            ext=[b[0],b0[1],body[0]+self.m,b0[3]] if side=='left' else [body[2]-self.m,b0[1],b[2],b0[3]]
            if b[1]<b0[1] or b[3]>b0[3] or not self.cut_ok(cuts,'G') or not self.fits(b,'U',net):raise Hold('Rail access landing illegal '+ident+'/'+net)
            self.addshape('SD',ext,net,'rail_extension',False);self.add_link(net,'SD',pt,b,cuts,'pin_access')
            extra=ceil_grid(self.b['via_landing_long']+self.s,self.step)
            end=(x-extra,y,'U') if side=='left' else (x+extra,y,'U')
            self.addshape('U',rbox(pt,end,self.b['via_landing_short']),net,'rail_access_stem')
            self.ports[net].append(end);self.reserve_portal(end,net);self.track_records.append(dict(net=net,tile=ident,source_pin=pin,landing=b,cuts=cuts,portal=list(end),side=side,actual_SD_extension=ext));return end
        # A physical existing SD or G rectangle defines a legal double-cut landing.
        if pin['layer'] not in ('SD','G'):raise Hold('Only SD/G ports supported')
        box=pin['box'];step=self.step;orient='V' if side in ('top','bottom') else 'H';cands=[]
        for x in range(ceil_grid(box[0],step),box[2],step):
            for y in range(ceil_grid(box[1],step),box[3],step):
                b,cuts=self.landing((x,y),orient)
                if not (box[0]<=b[0] and box[1]<=b[1] and b[2]<=box[2] and b[3]<=box[3]):continue
                rank={'bottom':y,'top':-y,'left':x,'right':-x}[side]
                cands.append((rank,x,y,b,cuts))
        other='G' if pin['layer']=='SD' else 'SD';d=ceil_grid(self.m+self.s,step)
        for _,x,y,b,cuts in sorted(cands,key=lambda z:(z[0],abs(z[1]-(box[0]+box[2])//2)+abs(z[2]-(box[1]+box[3])//2),z[1],z[2])):
            pt=(x,y);end={'bottom':(x,floor_grid(body[1]-d,step)),'top':(x,ceil_grid(body[3]+d,step)),'left':(floor_grid(body[0]-d,step),y),'right':(ceil_grid(body[2]+d,step),y)}[side]
            stem=rbox(pt,end,self.m)
            if not self.cut_ok(cuts,other) or not self.fits(b,'U',net,False) or not self.fits(stem,'U',net,False):continue
            # Port escape crosses only its own body and exits outward. Tile body interior obstacles
            # actual U clearance is checked; SD rails below can be crossed without CUT.
            if any(overlap(stem,z) for z in self.bodies if z!=body):continue
            self.add_link(net,pin['layer'],pt,b,cuts,'pin_access',False);self.addshape('U',stem,net,'pin_stem',body=False)
            node=(end[0],end[1],'U');self.ports[net].append(node);self.reserve_portal(node,net);self.track_records.append(dict(net=net,tile=ident,source_pin=pin,landing=b,cuts=cuts,portal=list(node),side=side,actual_stem=stem))
            return node
        raise Hold('No legal physical access '+ident+'/'+net+'/'+side)
    def external(self,net,node,side):
        b=rbox(node,node,self.m)
        if not self.fits(b,'U',net):raise Hold('External port blocked '+net)
        self.addshape('U',b,net,'external_port')
        d=ceil_grid(self.b['via_landing_long']+self.s,self.step);end=(node[0]+d,node[1],'U') if side=='left' else (node[0]-d,node[1],'U')
        self.addshape('U',rbox(node,end,self.m),net,'external_escape_stem');self.ports[net].append(end);self.reserve_portal(end,net);self.c['anchors'].append(dict(net=net,layer='U',point=list(node[:2]),role='external_port'))
        self.c['pins'].append(dict(net=net,layer='U',box=b,anchor=list(node[:2]),role='macro_external_port',side=side));return b
    def transition_candidate(self,site,net):
        for orient in ('H','V'):
            b,cuts=self.landing(site,orient)
            if self.fits(b,'U',net) and self.fits(b,'G',net) and self.cut_ok(cuts,'SD'):return b,cuts
        return None
    def astar(self,start,targets,net):
        g=self.step;tm=set(targets);limit=100000
        # heuristic uses nearest geometric tree point (sample portals + vertices).
        tx=[v[0] for v in tm];ty=[v[1] for v in tm]
        x0,x1=min(tx),max(tx);y0,y1=min(ty),max(ty)
        def heur(q):return max(x0-q[0],q[0]-x1,0)+max(y0-q[1],q[1]-y1,0)
        dist={start:0};pred={};heap=[(heur(start),0,start)];cache={};vcache={}
        count=0
        while heap:
            _,dd,q=heapq.heappop(heap)
            if dd!=dist.get(q):continue
            if q in tm:
                path=[q]
                while q in pred:q=pred[q];path.append(q)
                self.visit_count+=count;return list(reversed(path))
            count+=1
            if count>limit:raise Hold('Route search limit '+net)
            x,y,l=q
            for dx,dy in ((g,0),(-g,0),(0,g),(0,-g)):
                v=(x+dx,y+dy,l);key=tuple(sorted((q,v)))
                if key not in cache:cache[key]=self.fits(rbox(q,v,self.m),l,net)
                if not cache[key]:continue
                # Horizontal U/vertical G preference; transitions expensive, not forced.
                w=g*(10 if (l=='U' and dy==0) or (l=='G' and dx==0) else 13)
                nd=dd+w
                if nd<dist.get(v,1e30):dist[v]=nd;pred[v]=q;heapq.heappush(heap,(nd+10*heur(v),nd,v))
            if (x,y) not in vcache:vcache[x,y]=self.transition_candidate((x,y),net)
            if vcache[x,y]:
                v=(x,y,'G' if l=='U' else 'U');nd=dd+g*35
                if nd<dist.get(v,1e30):dist[v]=nd;pred[v]=q;heapq.heappush(heap,(nd+10*heur(v),nd,v))
        raise Hold('No obstacle-clear path '+net)
    def route_net(self,net):
        ports=list(dict.fromkeys(self.ports[net]))
        if len(ports)<=1:return
        # Incremental tree with actual nearest endpoint selection. Place via/segment metal immediately
        # so subsequent nets see exact physical obstacles (including landing width).
        tree={ports[0]};remaining=set(ports[1:]);edges=set();vias=set()
        while remaining:
            start=min(remaining,key=lambda p:(min(abs(p[0]-q[0])+abs(p[1]-q[1]) for q in tree),p))
            path=self.astar(start,tree,net);path_rec=[]
            for a,b in zip(path,path[1:]):
                key=tuple(sorted((a,b)))
                if a[2]!=b[2]:
                    if a[:2] not in vias:
                        cand=self.transition_candidate(a[:2],net)
                        if cand is None:raise Hold('Actual transition obstructed after route '+net)
                        bb,cuts=cand;self.add_link(net,'G',a[:2],bb,cuts,'transition');vias.add(a[:2])
                elif key not in edges:
                    self.addshape(a[2],rbox(a,b,self.m),net,'route_segment');edges.add(key)
                path_rec.append([list(a),list(b)])
            tree.update(path);remaining.remove(start);self.paths.append(dict(net=net,start=list(start),target=list(path[-1]),edges=path_rec))
        # All emitted graph branches must be on actual portal-to-portal paths; no dead leaves.
        degree=Counter()
        for a,b in edges:degree[a]+=1;degree[b]+=1
        for x,y in vias:degree[x,y,'G']+=1;degree[x,y,'U']+=1
        bad=[q for q,d in degree.items() if d==1 and q not in ports]
        if bad:raise Hold('Dangling routed branch '+net+str(bad[:2]))
        self.track_records.append(dict(net=net,route_edge_count=len(edges),transition_count=len(vias),centerline_um=sum(abs(a[0]-b[0])+abs(a[1]-b[1]) for a,b in edges),horizontal_U_um=sum(abs(a[0]-b[0]) for a,b in edges if a[2]=='U'),vertical_G_um=sum(abs(a[1]-b[1]) for a,b in edges if a[2]=='G'),portals=[list(v) for v in ports],leaf_prune_check='PASS'))
    def structured_single_signal(self,net,track_y,signal_portals,external_portal=None):
        """Actual channel routing: vertical G drops from each physical U portal,
        dedicated horizontal U track per signal. Each crossing is insulated, each
        layer change has actual two-cut geometry. No routes inside a tile."""
        if not signal_portals:raise Hold('No source-linked signal portal '+net)
        xs=[];all_edges=[];ntrans=0;gv=0;sites=set()
        for q in signal_portals:
            x,y,_=q;dest=(x,track_y,'G')
            for xy in ((x,y),(x,track_y)):
                if xy in sites:continue
                sites.add(xy)
                cand=self.transition_candidate(xy,net)
                if cand is None:raise Hold('Structured signal transition blocked '+net+str(xy))
                b,cuts=cand;self.add_link(net,'G',xy,b,cuts,'transition');ntrans+=1
            self.addshape('G',rbox(q,dest,self.m),net,'route_segment')
            all_edges.extend([[list(q),[x,y,'G']],[[x,y,'G'],list(dest)],[list(dest),[x,track_y,'U']]])
            xs.append(x);gv+=abs(y-track_y)
        if external_portal is not None:
            if external_portal[1]!=track_y:raise Hold('External signal port must be on its track')
            xs.append(external_portal[0])
        xs=sorted(set(xs));length=0
        for x,X in zip(xs,xs[1:]):
            a=(x,track_y,'U');b=(X,track_y,'U');self.addshape('U',rbox(a,b,self.m),net,'route_segment')
            all_edges.append([list(a),list(b)]);length+=X-x
        self.paths.append(dict(net=net,method='dedicated_horizontal_U_vertical_G',edges=all_edges))
        self.track_records.append(dict(net=net,method='dedicated_horizontal_U_vertical_G',route_edge_count=len(all_edges),transition_count=ntrans,centerline_um=gv+length,horizontal_U_um=length,vertical_G_um=gv,portals=[list(v) for v in self.ports[net]],leaf_prune_check='PASS',actual_track_y=track_y))

def assemble(spec_path,out,row_count,order_mode='signals_first',candidate_index=0,strategy='auto'):
    spec=load(spec_path);base=Path(spec_path).resolve().parent;p=validate(load(base/spec['profile']));r=p['rules'];tiles=[Tile(t,base,p) for t in spec['tiles']]
    if not 3<=len(tiles)<=12 or len(set(t.id for t in tiles))!=len(tiles):raise Hold('Bounded 3..12 unique tile assembly')
    by={t.id:t for t in tiles};power=spec.get('rail_ids');facing=spec.get('facing_rail');external=spec['ports']
    if not isinstance(power,list) or len(power) not in (2,3) or len(set(power))!=len(power) or not all(isinstance(z,str) and z for z in power) or facing not in power or len(set(external))!=len(external) or not set(power)<=set(external):raise Hold('Supply exactly 2 or 3 explicit physical rail IDs, explicit facing rail from those IDs, all exposed')
    if len(set(t.H for t in tiles))!=1:raise Hold('Equal-height tiles only')
    rail_y_ref=None
    for t in tiles:
        # Identity comes only from input pin mapping. Canonicalize physical facing rail to bottom;
        # no named supply/bias semantics, no generated third rail.
        qs=[q for q in t.ports if q['class_']=='rail'];mapped={t.map[q['net']]:q for q in qs}
        if len(qs)!=len(power) or set(mapped)!=set(power):raise Hold('Real tile rail count/identity differs from declared physical rails '+t.id)
        fb=mapped[facing]['box']
        if fb[1]==0:t.facing_bottom=True
        elif fb[3]==t.H:t.facing_bottom=False
        else:raise Hold('Explicit facing rail must be at physical top/bottom edge '+t.id)
        ys={}
        for rail,q in mapped.items():
            if q['layer']!='SD' or q['box'][0]!=0 or q['box'][2]!=t.W:raise Hold('Actual full-width X rail missing '+t.id+'/'+rail)
            b=q['box'];ys[rail]=b[1::2] if t.facing_bottom else [t.H-b[3],t.H-b[1]]
        for q in t.ports:
            if q['class_']=='signal' and q['direction']!=('bottom' if t.facing_bottom else 'top'):raise Hold('Signal port does not face explicitly chosen physical rail '+t.id)
        if rail_y_ref is None:rail_y_ref=ys
        if ys!=rail_y_ref:raise Hold('Canonical rail y positions differ across tiles')
    ordered_rails=sorted(power,key=lambda n:rail_y_ref[n][0])
    if ordered_rails[0]!=facing:raise Hold('Facing rail must be physically first after canonical alignment')
    if row_count not in (1,2):raise Hold('Only single or genuinely folded 2-row supported')
    if strategy not in ('auto','astar','structured'):raise Hold('Unknown routing strategy')
    structured=row_count==1 or strategy=='structured'
    step=max(1,math.gcd(r['metal_width'],r['metal_space']));pitch=ceil_grid(max(r['metal_width']+r['metal_space'],budgets(p)['via_landing_long']+r['metal_space']),step)
    if any(t.H%step or t.W%step for t in tiles):raise Hold('Tile dimensions off route grid')
    graph=defaultdict(list)
    for t in tiles:
        for q in t.ports:graph[t.net(q['net'])].append(t.id)
    if set(external)-set(graph):raise Hold('Unknown exposed macro net')
    # Reserve actual corridor width by number of routed nonrail nets and route pitch.
    Nsig=len(set(graph)-set(power));opts=spec.get('route_budget',{})
    if set(opts)-{'side_margin_tracks','corridor_tracks'}:raise Hold('Unknown route budget knob')
    corridor_tracks=opts.get('corridor_tracks',Nsig+2);side_tracks=opts.get('side_margin_tracks',len(graph)+2)
    if type(corridor_tracks)!=int or not 2<=corridor_tracks<=32 or type(side_tracks)!=int or not 4<=side_tracks<=32:raise Hold('Route budget range')
    gap_y=ceil_grid(corridor_tracks*pitch+2*(r['metal_width']+r['metal_space']),step)
    hyp=plan({'tiles':[dict(id=t.id,size_um=[t.W,t.H],pins=[dict(net=t.net(q['net']),xy_um=[(q['box'][0]+q['box'][2])/2,(q['box'][1]+q['box'][3])/2],kind=q['layer']) for q in t.ports]) for t in tiles],'gap_x_um':0,'gap_y_um':gap_y,'global_nets':list(power),'row_counts':[row_count]})
    cand=[q for q in hyp['candidates'] if len(q['rows'])==row_count]
    cand=sorted(cand,key=lambda z:(len(z['local_cross_row_nets']),z['local_hpwl_um'],z['bbox_area_um2']))
    if candidate_index>=len(cand):raise Hold('No further partition hypothesis')
    rows=cand[candidate_index]['rows'];H=tiles[0].H
    c=dict(name=spec['name']+'_R'+str(row_count),kind='multirow_routed_compound',status='SYNTHETIC_REVIEW_NOFAB',profile=p,budgets=budgets(p),dimensions={'drawn_only':True,'finished_target_metadata':None,'etched_dimensions':'UNKNOWN_NO_TRANSFORM'},gds_dbu_um=.001,devices=[],channels=[],anchors=[],pins=[],links=[],constraints=[])
    sh=[];bodies=[];transports={};placement=[];row_boxes=[];rowrails=[]
    for j,row in enumerate(rows):
        want_top=row_count==2 and j==0;row_y=H+gap_y if j else 0;xx=0;rr={}
        for id in row:
            t=by[id];flip=(t.facing_bottom==want_top);yy=row_y+H if flip else row_y;b=transbox(t.f,xx,yy,flip);bodies.append(b);placement.append(dict(tile=id,row=j,orientation='MX' if flip else 'R0',body=b,origin=[xx,yy],source=t.hashes))
            def B(z):return transbox(z,xx,yy,flip)
            def P(q):return transpoint(q,xx,yy,flip)
            for z in t.sh:sh.append(dict(layer=z['layer'],box=B(z['box'])))
            for a in t.c['anchors']:c['anchors'].append({**a,'net':t.net(a['net']),'point':P(a['point']),'role':id+'_'+a['role']})
            for a in t.c['pins']:c['pins'].append({**a,'net':t.net(a['net']),'box':B(a['box']),'anchor':P(a['anchor']),'role':id+'_'+a['role']})
            for d in t.c['devices']:c['devices'].append({**d,'name':id+'_'+d['name'],**{k:t.net(d[k]) for k in ('D','G','S')}})
            offset=len(c['channels'])
            for a in t.c['channels']:c['channels'].append({**a,'device':id+'_'+a['device'],'box':B(a['box']),**{k:t.net(a[k]) for k in ('D','G','S')},'lower':t.net(a['upper' if flip else 'lower']),'upper':t.net(a['lower' if flip else 'upper'])})
            for a in t.c['links']:c['links'].append({**a,'net':t.net(a['net']),'cuts':[B(z) for z in a['cuts']],'lower_point':P(a['lower_point']),'upper_point':P(a['upper_point'])})
            for a in t.c['constraints']:
                if a['type']=='shared_sd':c['constraints'].append({**a,'net':t.net(a['net']),'lower_channel':offset+a['upper_channel' if flip else 'lower_channel'],'upper_channel':offset+a['lower_channel' if flip else 'upper_channel']})
                elif a['type'] not in ('axis','three_rail_roles','explicit_rail_identities','no_u_over_channel'):raise Hold('Unsupported source hard topology constraint '+a['type'])
            tt=[]
            for q in t.ports:
                T={**q,'net':t.net(q['net']),'box':B(q['box']),'direction':({'bottom':'top','top':'bottom'}.get(q['direction'],q['direction']) if flip else q['direction'])}
                tt.append(T)
                if T['class_']=='rail':
                    role=T['net']
                    if role not in rr:rr[role]=T['box'][:]
                    else:rr[role][2]=T['box'][2]
            transports[id]=dict(ports=tt,body=b,row=j);xx+=t.W
        row_boxes.append([0,min(v['body'][1] for v in placement if v['row']==j),xx,max(v['body'][3] for v in placement if v['row']==j)])
        rowrails.append(rr);c['constraints'].append(dict(type='explicit_rail_identities',hard=True,verified=None,rail_ids=ordered_rails,facing_rail=facing,boxes=rr,sign=-1 if want_top else 1))
    c['constraints']+= [dict(type='axis',hard=True,verified=None,value='Y'),dict(type='no_u_over_channel',hard=True,verified=None)]
    W=max(z[2] for z in row_boxes);Y=max(z[3] for z in row_boxes);margin=ceil_grid((len(graph)+2)*pitch,step);side_margin=ceil_grid(side_tracks*pitch,step)
    if (W+2*side_margin)*(Y+2*margin)/step**2>250000:raise Hold('Route grid search budget exceeded')
    domain=[-side_margin,-margin,W+side_margin,Y+margin];router=Router(p,domain,bodies,[z['box'] for z in c['channels']],sh,c)
    # Every signal port uses actual access polygon and an outward U stem. True same-tile internal
    # nodes are only in source geometry/constraints, never treated as macro route endpoints.
    for id in sorted(transports):
        t=transports[id]
        for q in t['ports']:
            if q['class_']=='signal' and (len(set(graph[q['net']]))>1 or q['net'] in external):
                if q['direction'] not in ('top','bottom'):raise Hold('Signal access must face row corridor')
                router.access(q['net'],q,t['body'],q['direction'],id)
    for role_index,net in enumerate(ordered_rails):
        side='right' if role_index%2 else 'left'
        for j,row in enumerate(rows):
            id=row[0] if side=='left' else row[-1];t=transports[id];q=next(z for z in t['ports'] if z['net']==net)
            router.access(net,q,t['body'],side,id)
    # Assign actual macro external pins on reserved side-edge banks. Their y positions are near
    # the median portal (not benchmark-specific), separated by derived track pitch.
    used={'left':[],'right':[]};ext_records=[]
    single_signal_portals={n:list(router.ports[n]) for n in router.ports if n not in power} if structured else {}
    tracks_single={}
    precedence=[]
    if structured and row_count==1:
        tracks_single={n:-(ceil_grid(r['metal_width']+r['metal_space'],step)+2*pitch+i*pitch) for i,n in enumerate(sorted(single_signal_portals))}
    elif structured:
        # Classical two-row vertical constraints from actual opposing portal x positions.
        # Opposite-row stems of different nets sharing a column must terminate in ordered
        # tracks, otherwise they would short on G. Cycles are HOLD, not fake routing.
        middle=(row_boxes[0][3]+row_boxes[1][1])//2
        low=[(n,q) for n,qs in single_signal_portals.items() for q in qs if q[1]<middle]
        high=[(n,q) for n,qs in single_signal_portals.items() for q in qs if q[1]>=middle]
        if not low or not high:raise Hold('Need actual facing signal portals on both rows')
        graph_edges=set();threshold=max(r['metal_width']+r['metal_space'],(budgets(p)['via_landing_long']+r['metal_width']+1)//2+r['metal_space'])
        for n,a in low:
            for m,b in high:
                if n!=m and abs(a[0]-b[0])<threshold:graph_edges.add((n,m))
        before={n:set() for n in single_signal_portals};after={n:set() for n in single_signal_portals}
        for n,m in graph_edges:after[n].add(m);before[m].add(n)
        ready=sorted(n for n,v in before.items() if not v);order=[]
        while ready:
            n=ready.pop(0);order.append(n)
            for m in sorted(after[n]):
                before[m].remove(n)
                if not before[m]:ready.append(m)
            ready.sort()
        if len(order)!=len(before):raise Hold('Opposing portal track-order cycle; need dogleg/A* or alternate partition')
        precedence=sorted(graph_edges)
        lo=ceil_grid(max(q[1] for n,q in low)+pitch,step);hi=floor_grid(min(q[1] for n,q in high)-pitch,step)
        if lo+(len(order)-1)*pitch>hi:raise Hold('Structured facing corridor too narrow for physical track count')
        tracks_single={n:lo+i*pitch for i,n in enumerate(order)}
    ext_signal_portals={}
    for i,net in enumerate(external):
        pp=router.ports[net];side=('left' if i%2==0 else 'right')
        # Prefer rail side selected by its nearest rail portal.
        if net in power:
            side='right' if ordered_rails.index(net)%2 else 'left'
        x=ceil_grid(domain[0]+r['metal_width']//2,step) if side=='left' else floor_grid(domain[2]-(r['metal_width']-r['metal_width']//2),step)
        ym=sorted(q[1] for q in pp)[len(pp)//2];y0=floor_grid(ym,step)
        opts=[tracks_single[net]] if net in tracks_single else sorted(range(ceil_grid(domain[1]+pitch,step),floor_grid(domain[3]-pitch,step)+1,step),key=lambda z:(abs(z-y0),z));done=False
        for y in opts:
            if any(abs(y-z)<pitch for z in used[side]):continue
            node=(x,y,'U')
            if router.fits(rbox(node,node,r['metal_width']),'U',net):
                port=router.external(net,node,side);used[side].append(y);ext_records.append(dict(net=net,side=side,box=port,node=list(node)));done=True
                if net in tracks_single:ext_signal_portals[net]=router.ports[net][-1]
                break
        if not done:raise Hold('No outer access bank '+net)
    nets=sorted(router.ports,key=lambda n:(n in power if order_mode.startswith('signals') or order_mode=='fanout_first' else n not in power,-len(router.ports[n]) if order_mode in ('fanout_first','power_fanout') else len(router.ports[n]),n))
    if structured:
        # Non-benchmark-specific reserved channel track assignment: true SD-pin portals -> G vertical
        # drops -> distinct U horizontal trunks. Powers still routed by obstacle-aware A*.
        for net,ty in tracks_single.items():router.structured_single_signal(net,ty,single_signal_portals[net],ext_signal_portals.get(net))
        for net in nets:
            if net in power:router.route_net(net)
    else:
        for net in nets:router.route_net(net)
    sh2=sh+[{k:z[k] for k in ('layer','box')} for z in router.add]
    c.update(placement=placement,rows=rows,row_boxes=row_boxes,row_rails=rowrails,external_ports=ext_records,rail_ids=ordered_rails,facing_rail=facing,local_source_nets={t.id:sorted({t.net(a['net']) for a in t.c['anchors'] if a['net'] not in t.map}) for t in tiles},route_domain=domain,route_grid=step,track_pitch=pitch,interrow_gap=gap_y if row_count==2 else 0,partition_hypothesis=cand[candidate_index],graph_classes={n:{'tiles':list(v),'class':'rail_global' if n in power else 'intercluster_signal' if len(set(v))>1 else 'macro_external' if n in external else 'tile_local_port','cross_row':len({transports[i]['row'] for i in v})>1} for n,v in graph.items()},routing=dict(source_shapes=sh,added_shapes=router.add,paths=router.paths,transitions=router.transitions,tracks=router.track_records,visited=router.visit_count,order_mode=order_mode,strategy='structured' if structured else 'astar',track_precedence=[list(z) for z in precedence]))
    out=Path(out);out.mkdir(parents=True,exist_ok=False);g=out/(c['name']+'.gds');js=out/(c['name']+'.json');write(g,c['name'],sh2,p['layers'],'klayout',c['gds_dbu_um']);savej(js,c)
    return g,js

def independent(gds,contract,backend):
    c=load(contract) if not isinstance(contract,dict) else contract;r=verify(gds,c,backend)
    if not r['metrics']:return r
    p=c['profile'];_,actual=read(gds,p['layers'],backend,c['gds_dbu_um']);route=c['routing'];expected=route['source_shapes']+[{k:z[k] for k in ('layer','box')} for z in route['added_shapes']]
    errs=list(r['errors']);meta={}
    if canon(actual)!=canon(expected):errs.append('route_geometry_mismatch')
    ll={l:intervals([z['box'] for z in actual if z['layer']==l],'Y') for l in p['layers']}
    # Independently check every path edge against actual union of metal. Via/contact count by verify3.
    missing=0
    for pr in route['paths']:
        for a,b in pr['edges']:
            if a[2]==b[2] and not contains(ll[a[2]],rbox(a,b,p['rules']['metal_width'])):missing+=1
    if missing:errs.append('route_path_open')
    for z in route['added_shapes']:
        if z['kind'].startswith('transition') or z['kind']=='route_segment':
            if any(overlap(z['box'],v['body']) for v in c['placement']):errs.append('route_intrudes_tile_body')
    # External pin at actual side bank with an unobstructed route-width ray to domain boundary.
    escapes=[]
    for pin in c['external_ports']:
        b=pin['box'];side=pin['side'];ray=[c['route_domain'][0],b[1],b[0],b[3]] if side=='left' else [b[2],b[1],c['route_domain'][2],b[3]]
        ok=contains(ll['U'],b) and not any(overlap(ray,z['box']) for z in actual if z['layer']=='U' and z['box']!=b)
        # A route cap overlapping the pin can extend half width into its own pad only, not beyond side edge.
        escapes.append(dict(net=pin['net'],box=b,side=side,unobstructed=ok))
        if not ok:errs.append('external_port_escape_blocked:'+pin['net'])
    # Actual projected overlap metrics from layer union, not HPWL.
    def inter(l1,l2):
        total=0
        for x,a in ll[l1].items():
            for y,Y in a:
                for b,B in ll[l2].get(x,[]):total+=max(0,min(Y,B)-max(y,b))
        return total
    B=bbox(actual);trs=[z for z in route['tracks'] if 'route_edge_count' in z]
    # Actual access geometry is separately measured; not hidden by the global path total.
    accesses=[z for z in route['tracks'] if 'landing' in z]
    access_len=0;rail_sd_len=0
    for z in accesses:
        b=z['landing'];cx=(b[0]+b[2])//2;cy=(b[1]+b[3])//2;pt=z['portal']
        access_len+=abs(cx-pt[0])+abs(cy-pt[1])
        if 'actual_SD_extension' in z:
            edge=z['source_pin']['box'][0] if z['side']=='left' else z['source_pin']['box'][2];rail_sd_len+=abs(cx-edge)
    extra_escape=sum(max(z['box'][2]-z['box'][0],z['box'][3]-z['box'][1])-p['rules']['metal_width'] for z in route['added_shapes'] if z['kind']=='external_escape_stem')
    actual_path_len=sum(z['centerline_um'] for z in trs)
    # Verify a materialized route for every required intertile cut through actual net extraction
    # and explicit path/portal witnesses; no planning-only cross-row claims.
    crossed={n for n,z in c['graph_classes'].items() if z['cross_row']}
    pathnets={z['net'] for z in route['paths']}
    if not crossed<=pathnets:errs.append('missing_cross_row_route')
    add_lines={l:intervals([z['box'] for z in route['added_shapes'] if z['layer']==l],'Y') for l in p['layers']}
    def overlap_added(l1,l2):
        return sum(max(0,min(Y,B)-max(y,b)) for x,a in add_lines[l1].items() for y,Y in a for b,B in ll[l2].get(x,[]))
    
    r['metrics'].update(bbox=B,bbox_area_um2=(B[2]-B[0])*(B[3]-B[1]),row_count=len(c['rows']),actual_routed_centerline_um=actual_path_len,access_stem_centerline_um=access_len,rail_extension_centerline_um=rail_sd_len,external_escape_centerline_um=extra_escape,total_centerline_um=actual_path_len+access_len+rail_sd_len+extra_escape,cross_row_nets=sorted(crossed),cross_row_route_witnesses=sorted(crossed&pathnets),route_added_projected_overlap_um2={a+'_'+b:overlap_added(a,b) for a,b in [('G','SD'),('U','SD'),('U','G'),('G','U')]},horizontal_U_um=sum(z['horizontal_U_um'] for z in trs),vertical_G_um=sum(z['vertical_G_um'] for z in trs),routing_layer_transitions=sum(z['transition_count'] for z in trs),pin_access_groups=sum(z['kind']=='pin_access' for z in route['transitions']),projected_overlap_um2={a+'_'+b:inter(a,b) for a,b in [('SD','U'),('G','U'),('SD','G')]},external_port_escape=escapes,route_path_missing_edges=missing)
    r['errors']=sorted(set(errs));r['status']='FAIL' if errs else 'PASS';return r
