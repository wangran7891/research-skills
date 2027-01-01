"""Bounded electrode graph packer: adjacent-level Y channel edges, physical SD node islands.
No hidden graph templates. Unsupported graph, gate connectivity or rule geometry must HOLD/FAIL.
"""
from pathlib import Path
from collections import defaultdict,deque,Counter
from itertools import permutations,combinations
import json,math,copy
from process_profile import validate,budgets,width,bounds,Hold,allowed_L
from primitives import Primitive
from stream import write,read
from verify3 import verify,touch,overlap,gap,intervals,contains,UF

def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def savej(p,d):Path(p).write_text(json.dumps(d,indent=2),encoding='utf-8')
def canonical(sh):return sorted((z['layer'],tuple(z['box'])) for z in sh)
def span(q):return max(q)-min(q)
def band(y,t):return y-t//2,y-t//2+t

def source_graph(spec,profile):
    p=validate(profile);r=p['rules'];ds=spec['devices'];aliases=spec.get('physical_end_aliases',{})
    if not 1<=len(ds)<=32:raise Hold('Bounded 1..32 devices')
    if len({d['name'] for d in ds})!=len(ds):raise Hold('Unique source device ids')
    if not isinstance(aliases,dict) or any(not isinstance(a,str) or not a or not isinstance(b,str) or not b for a,b in aliases.items()):raise Hold('Explicit physical alias mapping must be nonempty names')
    if any(a!=b and b in aliases and aliases[b]!=b for a,b in aliases.items()):raise Hold('Alias chains/cycles unsupported: give direct mapping')
    physical=[];edges=[]
    for d in ds:
        if set(d)-{'name','D','G','S','W_drawn','L_drawn','NF'} or not all(isinstance(d[k],str) and d[k] for k in ('name','D','G','S')):raise Hold('Bad source device schema')
        NF=d['NF'];W=d['W_drawn'];L=d['L_drawn']
        if type(NF)!=int or not 1<=NF<=16 or type(W)!=int or W%NF:raise Hold('Invalid source W/NF')
        lengths=L if isinstance(L,list) else [L]*NF
        if len(lengths)!=NF or any(type(v)!=int or v not in allowed_L(p) for v in lengths):raise Hold('Invalid source drawn L; scalar or explicit NF-length list must match profile')
        Wf=width(W//NF,p);q={**d,**{k:aliases.get(d[k],d[k]) for k in ('D','G','S')}}
        if q['D']==q['S']:raise Hold('Physical alias shorts source/drain')
        physical.append(q)
        for j in range(NF):edges.append(dict(id=d['name']+'#'+str(j),device=d['name'],finger=j,D=q['D'],G=q['G'],S=q['S'],Wf=Wf,L=lengths[j]))
    if len(edges)>48:raise Hold('Bounded 48 channel fingers')
    adj=defaultdict(set)
    for e in edges:adj[e['D']].add(e['S']);adj[e['S']].add(e['D'])
    root=spec.get('root',sorted(adj,key=lambda n:(len(adj[n]),n))[0]);root=aliases.get(root,root)
    if root not in adj:raise Hold('Unknown source electrode root')
    lev={root:0};Q=deque([root])
    while Q:
        n=Q.popleft()
        for z in sorted(adj[n]):
            if z not in lev:lev[z]=lev[n]+1;Q.append(z)
    if len(lev)!=len(adj):raise Hold('Disconnected SD graph: compose verified separate clusters')
    bands=defaultdict(list);level_count=max(lev.values())+1
    if level_count>17:raise Hold('Bounded 16 channel bands')
    for e in edges:
        a,b=e['D'],e['S']
        if abs(lev[a]-lev[b])!=1:raise Hold('SD graph not adjacent-level bipartite; select another topology/explicit decomposition')
        e['low'],e['high']=(a,b) if lev[a]<lev[b] else (b,a);e['band']=min(lev[a],lev[b]);e['physical_end_order']='D_low' if e['low']==e['D'] else 'S_low'
        bands[e['band']].append(e)
    return p,ds,physical,edges,[bands[i] for i in range(level_count-1)],lev

def level_slots(prev,now,edges):
    # Combine channel-facing slot identities on both sides of one actual SD electrode level.
    z=defaultdict(set)
    for id,slot in prev.items():z[edges[id]['high']].add(slot)
    for id,slot in now.items():z[edges[id]['low']].add(slot)
    return z
def valid_spans(z):
    rr=sorted((min(v),max(v),n) for n,v in z.items())
    return all(a[1]<b[0] for a,b in zip(rr,rr[1:]))
def score(z):return sum(span(v) for v in z.values())
def candidate_orders(band,prev,edges):
    inc=defaultdict(list)
    for n,v in prev.items():inc[edges[n]['high']].append(v)
    def key(e):return (sum(inc[e['low']])/len(inc[e['low']]) if inc[e['low']] else 1e6,e['low'],e['high'],e['device'],e['finger'])
    base=sorted(band,key=key);byhigh=sorted(band,key=lambda e:(e['high'],key(e)))
    ids=[e['id'] for e in base];out=[ids,list(reversed(ids)),[e['id'] for e in byhigh],list(reversed([e['id'] for e in byhigh]))]
    if len(band)<=4:out+=list(permutations(ids))
    seen=set()
    return [list(v) for v in out if not (tuple(v) in seen or seen.add(tuple(v)))]

def pack_slots(bands,edges,policy,beam=24):
    eb={e['id']:e for e in edges};K0=max(len(b) for b in bands)
    if K0>10:raise Hold('Bounded max 10 simultaneous fingers per band')
    if policy=='run_separated':
        # Start a new x-column whenever graph branches/merges or the one-to-one run ends.
        # Reuse only 1-in/1-out series runs, never reuse x across separate stage runs.
        hist=[];prev={};slotnext=0
        for j,b in enumerate(bands):
            outdegree=Counter(e['low'] for e in b);incoming=defaultdict(list)
            for n,v in prev.items():incoming[eb[n]['high']].append(v)
            now={}
            for e in sorted(b,key=lambda a:(min(incoming[a['low']],default=10**6),a['low'],a['high'],a['device'],a['finger'])):
                inc=incoming[e['low']]
                if len(inc)==1 and outdegree[e['low']]==1:now[e['id']]=inc[0]
                else:now[e['id']]=slotnext;slotnext+=1
            if not valid_spans(level_slots(prev,now,eb)):raise Hold('Run-separated electrode spans intersect; alternate order needed')
            hist.append(now);prev=now
        if not valid_spans(level_slots(prev,{},eb)):raise Hold('Final electrode spans intersect')
        return hist,slotnext
    if policy!='packed':raise Hold('Unknown placement policy')
    # Deterministic bounded beam search: physical node intervals must remain disjoint at every
    # shared electrode level. Reuse columns across different bands, score actual trunk span,
    # not gate-name guesses. Try slightly wider grids only if necessary.
    for K in range(K0,min(K0+6,16)+1):
        bank=[([],{},0)]
        for j,b in enumerate(bands):
            nxt=[];N=len(b)
            # Limit combinations in extremely fragmented layers; deterministic legal candidate subset.
            combos=list(combinations(range(K),N))
            if len(combos)>300:combos=combos[:150]+combos[-150:]
            for hist,prev,cost in bank:
                for order in candidate_orders(b,prev,eb):
                    for slots in combos:
                        now=dict(zip(order,slots));z=level_slots(prev,now,eb)
                        if not valid_spans(z):continue
                        up=level_slots(now,{},eb)
                        if not valid_spans(up):continue
                        # Shared-node span penalty + slight compact-X preference.
                        val=cost+score(z)*100+sum(slots)+score(up)
                        nxt.append((hist+[now],now,val))
            if not nxt:bank=[];break
            nxt.sort(key=lambda q:(q[2],tuple(tuple(sorted(v.items())) for v in q[0])));bank=nxt[:beam]
        if bank:
            hist=bank[0][0];Kactual=max(v for now in hist for v in now.values())+1
            return hist,Kactual
    raise Hold('No compatible adjacent electrode interval packing within bounded beam search')

class GraphLayout(Primitive):
    def __init__(self,name,profile,spec):
        super().__init__(name,'electrode_graph',profile,spec.get('finished_target'));self.meta={};self.gshape=defaultdict(list);self.sshape=defaultdict(list);self.route=[]
    def netrect(self,l,b,n,kind):
        self.rect(l,b)
        if l=='SD':self.sshape[n].append(list(b))
        elif l=='G':self.gshape[n].append(list(b))
        self.route.append(dict(layer=l,net=n,box=list(b),kind=kind))
    def n_pin(self,n,l,b,role,side='local'):
        self.netrect(l,b,n,'physical_pin');q=[(b[0]+b[2])//2,(b[1]+b[3])//2];self.anchor(n,l,q,role);self.pins.append(dict(net=n,layer=l,box=b,role=role,side=side,anchor=q))
    def contract(self,dbu):
        c=super().contract(dbu);c.update(self.meta);c['geometry_plan']=self.route;return c

def gate_components(p,net):
    g=p.gshape[net];u=UF(range(len(g)))
    for i,j in combinations(range(len(g)),2):
        if touch(g[i],g[j]):u.join(i,j)
    return g,u

def _linebox(a,b,m):
    lo=m//2;hi=m-lo
    return [min(a[0],b[0])-lo,min(a[1],b[1])-lo,max(a[0],b[0])+hi,max(a[1],b[1])+hi]

def _landing_geometry(p,viax,y):
    r=p.r;b=p.b;ll=b['via_landing_long'];ls=b['via_landing_short'];v=r['via_size'];N=r['min_cuts'];spacing=r['via_space']
    x0=viax-ll//2;x1=x0+ll;y0,y1=band(y,ls);sp=N*v+(N-1)*spacing;cx=x0+(ll-sp)//2;cy=y0+(ls-v)//2
    cuts=[[cx+j*(v+spacing),cy,cx+j*(v+spacing)+v,cy+v] for j in range(N)]
    return [x0,y0,x1,y1],cuts

def _choose_SD_site(p,node,island,e,viax,gy,T,accessG):
    # Central SD trunk can deliberately carry a G strap of another net. Search actual
    # alternate positions within the SAME electrode band, with explicit clearance and
    # a same-plane SD connector; no CUT to/through unconnected G.
    r=p.r;b=p.b;ls=b['via_landing_short'];ll=b['via_landing_long'];s=r['metal_space'];L=e['L'];cy=island['center_y'];base=cy-T//2
    gatepad,gcuts=_landing_geometry(p,viax,gy);gboxes=[q for vv in p.gshape.values() for q in vv]+[gatepad,accessG]
    gb=[q for n,vv in p.gshape.items() if n!=node for q in vv]
    if any(gap(v,q)<s for q in gb for v in (gatepad,accessG)):raise Hold('Local gate landing obstructed '+node)
    margin=max(0,s-L);trunk=island['trunk'];cx=max(trunk[0]+r['metal_width']//2,min(viax,trunk[2]-r['metal_width']//2))
    for snd in sorted(range(base+ls//2+margin,base+T-(ls-ls//2)-margin+1),key=lambda y:(abs(y-gy),abs(y-cy),y)):
        pad,cuts=_landing_geometry(p,viax,snd)
        mid=_linebox((cx,cy),(viax,cy),r['metal_width']);yl,yh=band(cy,r['metal_width']);vert=[viax-ll//2,min(yl,pad[1]),viax-ll//2+ll,max(yh,pad[3])];candidate=[pad,mid,vert]
        if any(gap(q,z)<s for q in candidate for n,vv in p.sshape.items() if n!=node for z in vv):continue
        sd=[q for vv in p.sshape.values() for q in vv]+candidate
        if any(gap(q,z)<r['via_other_clear'] for q in gcuts for z in sd):continue
        if any(gap(q,z)<r['via_other_clear'] for q in cuts for z in gboxes):continue
        if any(gap(q,z)<r['via_space'] for q in gcuts for z in cuts):continue
        rp=[viax-ll//2,min(gy,snd)-ls//2,viax-ll//2+ll,max(gy,snd)+(ls-ls//2)]
        if any(overlap(rp,z['box']) for z in p.ch):continue
        return snd,mid,vert
    raise Hold('No geometrically clear local SD-G via landing '+node)

def _local_tie(p,e,sdlevel,viax,gatey,sdcy,node,sl):
    # x lane strictly outside channel-facing SD contact intervals. G landing and SD contact
    # landing have the same X, local U vertical connection does not overlap channel.
    r=p.r;bb=p.b;ll=bb['via_landing_long'];ls=bb['via_landing_short'];m=r['metal_width'];v=r['via_size'];enc=r['via_enclosure'];spacing=r['via_space'];N=r['min_cuts']
    x0=viax-ll//2;x1=x0+ll
    for layer,y in (('G',gatey),('SD',sdcy)):
        y0,y1=band(y,ls);b=[x0,y0,x1,y1];p.netrect(layer,b,node,'local_tie_landing');p.netrect('U',b,node,'local_tie_U_landing')
        cuts=[];span=N*v+(N-1)*spacing;cx=x0+(ll-span)//2;cy=y0+(ls-v)//2
        for k in range(N):
            q=[cx+k*(v+spacing),cy,cx+k*(v+spacing)+v,cy+v];p.rect('CUT',q);cuts.append(q)
        pt=[viax,y];p.anchor(node,layer,pt,'tie_'+layer);p.anchor(node,'U',pt,'tie_U');p.links.append(dict(net=node,lower=layer,upper='U',cuts=cuts,lower_point=pt,upper_point=pt))
    rp=[viax-ll//2,min(gatey,sdcy)-ls//2,viax-ll//2+ll,max(gatey,sdcy)+(ls-ls//2)]
    p.netrect('U',rp,node,'local_vertical_U_tie')
    p.hard('local_tie',net=node,channel=e['channel_index'],sd_level=sdlevel,route_box=rp,via_x=viax,via_groups=2)

def generate(spec,profile,policy=None):
    p0,source,phy,edges,bands,lev=source_graph(spec,profile);policy=policy or spec.get('policy','packed');P=GraphLayout(spec['name'],p0,spec);r=P.r;b=P.b
    T=b['electrode_thickness'];L=r['L'];m=r['metal_width'];s=r['metal_space'];o=b['gate_overlap'];ll=b['via_landing_long'];ls=b['via_landing_short'];clear=b['access_clearance'];sdnodes=set(lev)
    has_tie=any(e['G'] in sdnodes for e in edges)
    # Slot x pitch from actual maximum Wf and gate/pin clearance budget. Extra lane when
    # any local SD-G identity exists; no guessed process constants.
    maxw=max(e['Wf'] for e in edges);tie_lane=(ll+clear+s+m) if has_tie else 0;pitch=maxw+s+m+tie_lane
    hist,K=pack_slots(bands,edges,policy);place={eid:v for q in hist for eid,v in q.items()};eb={e['id']:e for e in edges}
    for e in edges:
        slot=place[e['id']];cx=slot*pitch;x0,X0=bounds(e['Wf']);y=e['band']*(T+L)+T
        e['slot']=slot;e['cx']=cx;e['box']=[cx+x0,y,cx+X0,y+L]
    for d in phy:P.device(d['name'],d['D'],d['G'],d['S'],d['W_drawn'],d['NF'])
    # Build actual physical electrode islands. Contact stubs exact W on EACH channel face,
    # merged only in central same-net SD trunk; no generic extra tabs.
    islands={};inc=defaultdict(list)
    for e in edges:
        inc[e['low']].append((e,'top'));inc[e['high']].append((e,'bottom'))
    for node,level in sorted(lev.items(),key=lambda q:(q[1],q[0])):
        base=level*(T+L);cy=base+T//2;yl,yh=band(cy,m);contacts=[]
        for e,face in inc[node]:
            x,_,X,_=e['box'];q=[x,yl,X,base+T] if face=='top' else [x,base,X,yh]
            P.netrect('SD',q,node,'channel_face_electrode');contacts.append(dict(finger=e['id'],face=face,box=q))
        x=min(q['box'][0] for q in contacts);X=max(q['box'][2] for q in contacts)
        trunk=[x,yl,X,yh];P.netrect('SD',trunk,node,'local_shared_SD_trunk')
        anchor=[(x+X)//2,cy];P.anchor(node,'SD',anchor,'electrode_island')
        # Actual port or probe in physical central electrode; not extra tab.
        px=x;P.n_pin(node,'SD',[px,yl,px+m,yh],'SD_electrode_access')
        islands[node]=dict(level=level,center_y=cy,trunk=trunk,contacts=contacts,anchor=anchor)
    # Add only intended gate coverage and physical exact source channel edges.
    for j,e in enumerate(edges):
        x,y,X,Y=e['box'];P.netrect('G',[x,y-o,X,Y+o],e['G'],'active_gate');P.channel(e['device'],e['D'],e['G'],e['S'],e['box'],e['low'],e['high']);e['channel_index']=j
    # Direct same-gate across consecutive bands with the same physical SD junction and
    # overlapping x: gate spine lies over continuous central SD, not ordinary gaps.
    direct=[]
    for a,c in combinations(edges,2):
        if a['G']!=c['G']:continue
        x=max(a['box'][0],c['box'][0]);X=min(a['box'][2],c['box'][2])
        lo,hi=sorted((a,c),key=lambda e:e['band'])
        if hi['band']==lo['band']+1 and lo['high']==hi['low'] and X-x>=m:
            xx=x+(X-x)//2;q=_linebox((xx,(lo['box'][1]+lo['box'][3])//2),(xx,(hi['box'][1]+hi['box'][3])//2),m)
            P.netrect('G',q,a['G'],'direct_vertical_G_on_shared_SD');direct.append(dict(net=a['G'],fingers=[a['id'],c['id']],kind='vertical_G',box=q))
    # Same-band same-gate adjoining edges: share G over common central SD trunk (safe even
    # when L<m); only if direct same-node path. Do not cover ordinary SD gaps with a broad gate.
    for j,B in enumerate(bands):
        ordered=sorted(B,key=lambda e:e['slot'])
        for a,c in zip(ordered,ordered[1:]):
            if a['G']!=c['G']:continue
            shared=a['low'] if a['low']==c['low'] else a['high'] if a['high']==c['high'] else None
            if shared is None:
                if L<m:continue
                yy=a['box'][1]+L//2;q=_linebox((a['cx'],yy),(c['cx'],yy),m);P.netrect('G',q,a['G'],'direct_horizontal_G_in_channel_band');direct.append(dict(net=a['G'],fingers=[a['id'],c['id']],kind='horizontal_G',box=q));continue
            cy=islands[shared]['center_y'];ga=(a['box'][1]+a['box'][3])//2
            for e in (a,c):P.netrect('G',_linebox((e['cx'],ga),(e['cx'],cy),m),e['G'],'G_branch_on_shared_SD')
            q=_linebox((a['cx'],cy),(c['cx'],cy),m);P.netrect('G',q,a['G'],'direct_horizontal_G_on_shared_SD');direct.append(dict(net=a['G'],fingers=[a['id'],c['id']],kind='shared_SD_G_strap',box=q,shared_SD=shared))
    # Gate access or local SD->G tie. Every gate component must be truly connected to its
    # declared net. If it is an electrode net, each disconnected G component needs a
    # physically adjacent eligible electrode edge. External repeated gates must already share G.
    ge=defaultdict(list)
    for e in edges:ge[e['G']].append(e)
    for net,ee in sorted(ge.items(),key=lambda z:(z[0] in sdnodes,z[0])):
        g,u=gate_components(P,net);groups=defaultdict(list)
        for e in ee:
            pt=[e['cx'],e['box'][1]];ids={u.root(i) for i,q in enumerate(g) if q[0]<=pt[0]<q[2] and q[1]<=pt[1]<q[3]}
            if len(ids)!=1:raise Hold('Gate component not identifiable')
            groups[next(iter(ids))].append(e)
        if net not in sdnodes:
            if len(groups)!=1:raise Hold('Repeated gate needs unsupported connection: '+net)
            e=min(ee,key=lambda z:(z['band'],z['slot']));x,y,X,Y=e['box'];P.n_pin(net,'G',[X,y-o,X+m,Y+o],'gate_access','right')
        else:
            for comp,elist in groups.items():
                elig=[e for e in elist if net in (e['low'],e['high'])]
                if not elig:raise Hold('Non-adjacent SD-to-G connection unsupported for '+net)
                e=min(elig,key=lambda z:(z['band'],z['slot']));x,y,X,Y=e['box'];cy=islands[net]['center_y'];gy=(y+Y)//2
                # Lane near this slot; both CUT landings outside active x, U only local.
                candidates=[]
                for direction,viax in [('right',X+clear+ll//2),('left',x-clear-(ll-ll//2))]:
                    gx0=viax-ll//2;gx1=gx0+ll
                    ag=[X-m,y-o,gx1,Y+o] if direction=='right' else [gx0,y-o,x+m,Y+o]
                    try:
                        snd,mid,vert=_choose_SD_site(P,net,islands[net],e,viax,gy,T,ag);candidates.append((abs(snd-gy)+abs(viax-e['cx']),direction,viax,snd,mid,vert,ag))
                    except Hold:pass
                if not candidates:raise Hold('No clear local SD-G lane on either side '+net)
                _,direction,viax,snd,mid,vert,ag=min(candidates)
                P.netrect('G',ag,net,'local_G_access')
                P.netrect('SD',mid,net,'local_SD_access_horizontal');P.netrect('SD',vert,net,'local_SD_access_vertical')
                _local_tie(P,e,lev[net],viax,gy,snd,net,e['slot'])
    # Hard electrode cluster: every channel face of a net must use exactly one physical SD component.
    for nd,info in islands.items():
        P.hard('electrode_cluster',net=nd,level=info['level'],channel_faces=[dict(channel=eb[e['id']]['channel_index'],side='lower' if face=='top' else 'upper') for e,face in inc[nd]],anchor=info['anchor'],trunk=info['trunk'])
    for z in direct:P.hard('direct_G_link',net=z['net'],box=z['box'],kind=z['kind'],fingers=z['fingers'])
    for net,ee in ge.items():
        if net not in sdnodes:P.hard('physical_gate_cluster',net=net,channel_indices=[e['channel_index'] for e in ee])
    P.hard('axis',value='Y');P.hard('no_u_over_channel');P.hard('source_mapping',source_devices=source,aliases=spec.get('physical_end_aliases',{}))
    ext=spec.get('ports',[])
    if not set(ext)<=set(lev)|set(ge):raise Hold('Unknown declared external port')
    P.meta.update(source_provenance=spec.get('source_provenance'),source_devices=source,physical_end_aliases=spec.get('physical_end_aliases',{}),edge_assignment=edges,electrode_levels=lev,islands=islands,slot_pitch=pitch,slot_count=K,policy=policy,physical_gate_links=direct,ports_requested=ext,local_port_claim='actual physical SD/G access/probe only; no macro escape routing',placement_search='deterministic_bounded_electrode_interval_beam')
    return P
