"""Read-only GDS geometry and net extraction. Does not import the layout emitter."""
import itertools
import math
from collections import Counter, defaultdict

import klayout.db as K
from stack_rules import SPEC, require


def children(cell):
    for inst in cell.each_inst():
        require(not inst.is_regular_array() and not inst.is_complex() and
                inst.trans.angle==0 and not inst.trans.is_mirror(), "unexpected transformed child")
        d = inst.trans.disp
        yield inst.cell, d.x, d.y


def covers(region, box):
    return (K.Region(box) - region).is_empty()


def rectangle(box):
    return [box.left,box.bottom,box.right,box.top]


class DeviceBlock:
    """All coordinates in DBU until tabulation, local to one independently probed block."""
    def __init__(self, run, cell, record):
        self.run, self.record, self.cell = run,record,cell
        self.name = cell.name
        self.kind = record["kind"]
        self.layers = run.layers
        self.p = run.p
        self.q,self.um = run.q,run.um
        self.rules,self.etch,self.dim = (self.p[k] for k in ("rules","etch","geometry"))
        self.metal = {tag:K.Region(cell.begin_shapes_rec(self.layers[tag])).merged()
                      for tag in ("G","SD","U")}
        self.nodes = {}
        for layer,reg in self.metal.items():
            for j,poly in enumerate(reg.each()):
                self.nodes[layer,j] = poly
        self.parent = {t:t for t in self.nodes}
        self.by_name = {}
        self.labels = {}
        self.ports = {}
        self.transistors = {}
        self.cuts = {}
        self.allowed = K.Region()
        self.overlay_envelope = K.Region()
        self.guard_g = self.run.guard(self.etch["edge_growth_um"]["G"]+self.etch["overlay_um"])
        self.guard_sd = self.run.guard(self.etch["edge_growth_um"]["SD"])
        self.mask_area = defaultdict(int)

    def check(self, result, message):
        require(result, self.name+" | "+message)

    def leader(self, a):
        if self.parent[a]!=a:
            self.parent[a]=self.leader(self.parent[a])
        return self.parent[a]

    def node(self, layer, xy):
        ids = [n for n,poly in self.nodes.items() if n[0]==layer and poly.inside(K.Point(*xy))]
        self.check(len(ids)==1, "open or ambiguous location "+layer+" "+str(xy))
        return ids[0]

    def assign(self, layer, xy, name):
        root = self.leader(self.node(layer,xy))
        self.check(root not in self.labels or self.labels[root]==name,
                   f"SHORT {self.labels.get(root)} vs {name}")
        self.check(name not in self.by_name or self.by_name[name]==root, "OPEN "+name)
        self.labels[root]=name
        self.by_name[name]=root

    def group(self, net, layer):
        return K.Region([p for i,p in self.nodes.items()
                         if i[0]==layer and self.leader(i)==self.by_name[net]]).merged()

    def boxes(self, tag, cell=None):
        return [shape.box for shape in (cell or self.cell).shapes(self.layers[tag]).each()]

    def link_contacts(self):
        upper = self.p["stack"]["pad_mode"]=="upper"
        cuts = []
        for tag in ["VG","VS"]:
            lower,top = self.p["stack"]["links"][tag]
            boxes = self.boxes(tag)
            total = K.Region(self.cell.begin_shapes_rec(self.layers[tag]))
            self.check(total.count()==len(boxes), "unsupported nested contacts")
            for box in boxes:
                self.check(upper and box.width()==box.height()==self.q(self.dim["cut_um"]), "via size")
                self.check(self.um(box.width())-2*self.etch["cut_recession_um"] >= self.rules["min_cut_um"],
                           "contact cut below minimum after etch")
                center = (box.center().x, box.center().y)
                self.check(center not in self.cuts,"duplicate via")
                self.cuts[center]=tag
                for role in (lower,top):
                    enc = self.run.guard(self.rules["min_enclosure_um"]+self.etch["edge_recession_um"][role]+
                                         self.etch["cut_growth_um"]+self.etch["overlay_um"])
                    self.check(covers(self.metal[role],box.enlarged(enc)),f"via enclosure on {role}")
                other = "SD" if lower=="G" else "G"
                avoid = self.etch["overlay_um"]+self.etch["cut_growth_um"]+self.etch["edge_growth_um"][other]
                self.check((self.metal[other]&K.Region(box.enlarged(self.run.guard(avoid)))).is_empty(),
                           "via exposes wrong lower layer")
                a,b = self.node(lower,center),self.node(top,center)
                self.parent[self.leader(a)] = self.leader(b)
                cuts.append(box)
        for a,b in itertools.combinations(cuts,2):
            clearance = self.rules["min_cut_space_um"] + 2*self.etch["cut_growth_um"]
            self.check(not a.enlarged(self.run.guard(clearance)).overlaps(b),"via clearance")

    def comb(self, master, trans, design):
        # Identify the actual two buses and alternating bars from unlabelled metal.
        self.check(not list(master.each_inst()),"expected one comb, not tiled device references")
        self.check(not any(self.boxes(k,master) for k in ("U","VS","VG","FV")),"extra layer in comb")
        sd,gate=self.boxes("SD",master),self.boxes("G",master)
        nf=design["NF"]
        fmt=lambda x: format(x,".6f").rstrip("0").rstrip(".").replace(".","p")
        self.check(master.name==f'OT_W{fmt(design["Wf_um"])}_L{fmt(design["L_um"])}_NF{nf}',"name/geometry contract")
        self.check(len(sd)==nf+3 and len(gate)==nf+4,"wrong number of comb shapes")
        left=min(sd,key=lambda b:b.left)
        right=max(sd,key=lambda b:b.right)
        self.check(left!=right and left.right<right.left and left.top==right.top and
                   left.bottom==right.bottom and left.left==-right.right and
                   left.width()==right.width()==self.q(self.dim["return_wire_um"]), "SD side bars")
        teeth=sorted([v for v in sd if v not in [left,right]],key=lambda b:-b.top)
        self.check(len(teeth)==nf+1 and left.top==teeth[0].top and left.bottom==teeth[-1].bottom,
                   "NF+1 and rail span")
        rails=sorted((g for g in gate if g.top==max(t.top for t in gate) and g.bottom==min(t.bottom for t in gate)),
                     key=lambda b:b.left)
        self.check(len(rails)==2 and rails[0].left==-rails[1].right and rails[0].right==-rails[1].left
                   and all(v.width()==self.q(self.dim["gate_wire_um"]) for v in rails),"gate rails")
        rungs=sorted([g for g in gate if g not in rails],key=lambda g:-g.top)
        top,bot=rungs[0],rungs[-1]
        self.check(len(rungs)==nf+2 and top.top==rails[0].top and bot.bottom==rails[0].bottom
                   and top.top==-bot.bottom and top.height()==bot.height()==rails[0].width(),"gate ties")
        self.check(all(g.left==rails[0].center().x and g.right==rails[1].center().x for g in rungs),
                   "gate tie ends")
        self.check(all(g.center().x==0 for g in rungs),"gate center")
        r=self.rules
        e=self.etch
        nominal=e["sd_inset_nom_um"]
        rec=e["edge_recession_um"]["SD"]
        growth=e["edge_growth_um"]["SD"]
        rec_g=e["edge_recession_um"]["G"]
        tol=e["overlay_um"]
        clearance=tol+growth+e["edge_growth_um"]["G"]
        tips=min(self.um(top.bottom-left.top),self.um(left.bottom-bot.top))
        railspace=min(self.um(rails[0].left-left.right),self.um(right.left-rails[1].right))
        self.check(tips==self.dim["gate_end_clear_um"] and railspace==self.dim["bus_offset_um"]
                   and min(tips,railspace)>clearance, "extra gate-to-bus projection")
        self.check(K.Region(sd).merged().count()==2 and K.Region(gate).merged().count()==1,"comb continuity")
        global_sd=K.Region(sd).transformed(trans)
        global_gate=K.Region(gate).transformed(trans)
        self.allowed += global_gate & global_sd
        self.overlay_envelope += global_gate.sized(self.guard_g) & global_sd.sized(self.guard_sd)
        ends=[]
        gate_union=K.Region(gate).merged()
        tooth_area=0
        for j,tooth in enumerate(teeth):
            d=tooth.overlaps(left)
            ss=tooth.overlaps(right)
            self.check(d!=ss and (j%2==0)==d, "tooth must contact exactly one alternating side rail")
            self.check(tooth.height()==self.q(self.dim["metal_tooth_um"]) and
                       (tooth.left==left.center().x if d else tooth.right==right.center().x),
                       "metal tooth width or contact")
            self.check(tooth.left<0<tooth.right,"inadequate tip overlap")
            role="D" if d else "S"
            xy=trans*K.Point(0,tooth.center().y)
            self.assign("SD",(xy.x,xy.y),design[role])
            area=(gate_union & K.Region(tooth)).area()
            tooth_area += area
            tag=tuple(sorted((design["G"],design[role])))
            self.mask_area[tag]+=area
            ends.append((role,xy))
            self.run.teeth.append(dict(cell=self.name,device=design["name"],index=j+1,terminal=role,
                 net=design[role],shared_channels=1 if j in (0,nf) else 2,
                 x_um=self.um(xy.x),y_um=self.um(xy.y),width_um=self.um(tooth.height()),
                 gate_overlap_area_um2=round(area*self.run.dbu**2,7)))
        self.check(tooth_area==(global_gate&global_sd).area(),"unclassified gate/SD overlap in primitive")
        channels=[]
        direct=0
        for j,(a,b,gatebar) in enumerate(zip(teeth,teeth[1:],rungs[1:-1])):
            xx=max(a.left,b.left)
            xx2=min(a.right,b.right)
            ww=xx2-xx
            ll=a.bottom-b.top
            self.check(ww>0 and ll>0 and xx==-xx2,"channel tip or gap")
            win=K.Box(xx,b.top,xx2,a.bottom)
            self.check((self.metal["SD"]&K.Region(win.transformed(trans))).is_empty(),"metal enters channel")
            self.check(covers(K.Region(gatebar),win), "uncovered channel")
            ext=self.um(min(xx-rails[0].right,rails[1].left-xx2))
            ov=self.um(min(gatebar.top-a.bottom,b.top-gatebar.bottom))
            self.check(ext==self.dim["gate_extension_um"] and ov==self.dim["gate_overlap_um"]
                       and gatebar.center()==win.center(),"gate registration")
            direct+=2*ww*self.q(ov)
            vals=dict(Wdraw_um=self.um(ww),Ldraw_um=self.um(ll),
               Wnom_um=self.um(ww)-2*nominal,Lnom_um=self.um(ll)+2*nominal,
               Wmin_um=self.um(ww)-2*rec,Wmax_um=self.um(ww)+2*growth,
               Lmin_um=self.um(ll)-2*growth,Lmax_um=self.um(ll)+2*rec,
               contact_min_um=self.um(a.height())-2*rec,overlap_min_um=ov-rec_g-rec-tol,
               extension_min_um=ext-rec_g-growth-tol)
            self.check(abs(vals["Wnom_um"]-design["Wf_um"])<1e-7 and
                       abs(vals["Lnom_um"]-design["L_um"])<1e-7,"nominal W/L")
            for key,rule in [("Lmin_um","min_channel_um"),("Wmin_um",None),("contact_min_um","min_contact_depth_um"),
                      ("overlap_min_um","min_gate_overlap_um"),("extension_min_um","min_gate_extension_um")]:
                limit=r[rule] if rule else r["min_width_um"]["SD"]
                self.check(vals[key]+1e-9>=limit,"finished bound "+key)
            c=trans*win.center()
            self.assign("G",(c.x,c.y),design["G"])
            terminals=dict(ends[j:j+2])
            self.check(set(terminals)=={"D","S"},"channel polarity")
            self.run.fingers.append(dict(cell=self.name,device=design["name"],index=j+1,
                x_um=self.um(c.x),y_um=self.um(c.y),D=design["D"],G=design["G"],S=design["S"],
                orientation=design["orientation"],tooth_pair=f"T{j+1}-T{j+2}",**{key:round(value,8) for key,value in vals.items()}))
            channels.append(dict(x=c.x,y=c.y,dx=terminals["D"].x,sx=terminals["S"].x,
                        w=vals["Wnom_um"],l=vals["Lnom_um"],gate_width=gatebar.height()))
        self.run.combs.append(dict(cell=self.name,device=design["name"],master=master.name,
                 channels=nf,metal_teeth=len(teeth),shared_teeth=nf-1,
                 sequence="".join(q[0] for q in ends),
                 Wtotal_nom_um=round(sum(t["w"] for t in channels),8),
                 overlap_channel_edges_um2=round(direct*self.run.dbu**2,7),
                 additional_intrinsic_um2=round((tooth_area-direct)*self.run.dbu**2,7),
                 gate_SD_total_um2=round(tooth_area*self.run.dbu**2,7)))
        x=trans.disp.x
        y=trans.disp.y
        return dict(x=x,y=y,fingers=sorted(channels,key=lambda z:z["x"]),
                lo=y+left.center().x,hi=y+right.center().x,gate_y=y+rails[1].center().x,
                gate_dx=top.center().y,tooth=teeth[0].height())

    def devices(self):
        planned=self.record["devices"]
        by_position={(self.q(a["x_um"]),self.q(a["y_um"])):a for a in planned}
        self.check(len(by_position)==len(planned),"overlapping device origins")
        for instance in self.cell.each_inst():
            self.check(not instance.is_regular_array() and not instance.is_complex(),"unsupported hierarchy")
            trans=instance.trans
            x,y=trans.disp.x,trans.disp.y
            master=instance.cell
            info=by_position.pop((x,y),None)
            self.check(info and info["master"]==master.name,"physical master mismatch")
            orientation="R0" if self.kind in ("single","tlm") else "R90"
            if self.kind=="amp" and info["name"] in ("M2","M4") and info["NF"]%2:
                orientation="M45"
            self.check(trans.rot==getattr(K.Trans,orientation).rot and info["orientation"]==orientation,
                    "orientation or terminal reversal")
            self.transistors[info["name"]]=self.comb(master,trans,info)
        self.check(not by_position,"missing placed device")
        if self.kind=="cap":
            for tag,net in [("G","LO"),("SD","HI")]:
                self.assign(tag,(0,0),net)
            w,h=map(self.q,self.p["test"]["cap_overlap_um"])
            target = K.Box(-w//2,-h//2,w//2,h//2)
            area = self.metal["G"] & self.metal["SD"]
            self.check((area ^ K.Region(target)).is_empty(),"wrong capacitor overlap")
            self.allowed.insert(target)
            self.overlay_envelope.insert(target.enlarged(max(self.guard_g,self.guard_sd)))
            um2 = area.area()*self.run.dbu**2
            self.run.capacitor = dict(cell=self.name,plates=["LO","HI"],drawn_overlap_um2=um2,
                            assumed_pF=um2*self.p["test"]["cap_density_fF_um2"]/1000,
                            status="area-density estimate only")

    def pads(self):
        recs = self.record["pads"]
        self.check(len(recs)==len({r["net"] for r in recs}), "duplicate pad name")
        fv_boxes = self.boxes("FV")
        self.check(len(fv_boxes)==K.Region(self.cell.begin_shapes_rec(self.layers["FV"])).count(),
                   "nested opening")
        via_guard = self.run.guard(self.etch["overlay_um"]+2*self.etch["cut_growth_um"])
        pad_boxes=[]
        for rec in recs:
            n,role=rec["net"],rec["layer"]
            self.check(role in self.metal, "invalid pad layer")
            expected="U" if self.p["stack"]["pad_mode"]=="upper" else ("G" if n in ("G","LO") else "SD")
            self.check(role==expected,"pad metallurgy")
            x,y,ax,ay=(self.q(rec[k+"_um"]) for k in ["x","y","access_x","access_y"])
            half = self.q(self.dim["pad_um"]/2)
            box=K.Box(x-half,y-half,x+half,y+half)
            self.check(box in self.boxes(role) and covers(self.metal[role],box),"pad shape or access missing")
            self.assign(role,(x,y),n)
            pad_boxes.append(box)
            if self.p["stack"]["open_fv"]:
                v=self.q(self.dim["opening_um"]/2)
                fv=K.Box(x-v,y-v,x+v,y+v)
                self.check(fv in fv_boxes,"missing FV "+n)
                fv_boxes.remove(fv)
                inset=self.rules["min_enclosure_um"]+self.etch["overlay_um"]+self.etch["cut_growth_um"]+self.etch["edge_recession_um"][role]
                self.check(box.contains(K.Point(fv.left-self.run.guard(inset),fv.bottom-self.run.guard(inset))),
                           "FV edge enclosure")
                for cx,cy in self.cuts:
                    dist=self.q(self.dim["cut_um"]/2)+via_guard
                    self.check(not fv.overlaps(K.Box(cx-dist,cy-dist,cx+dist,cy+dist)), "via under FV")
            self.ports[n]=(x,y,ax,ay)
            ox,oy=self.record["origin_um"]
            self.run.pads.append(dict(cell=self.name,net=n,role=role,
                 x_local_um=self.um(x),y_local_um=self.um(y),
                 x_top_um=round(ox+self.um(x),7),y_top_um=round(oy+self.um(y),7),
                 opening_um=self.dim["opening_um"] if self.p["stack"]["open_fv"] else "none"))
        self.check(not fv_boxes,"unexpected FV opening")
        for a,b in itertools.combinations(pad_boxes,2):
            clearance = self.rules["min_pad_space_um"]+2*max(self.etch["edge_growth_um"].values())
            self.check(not a.enlarged(self.run.guard(clearance)).overlaps(b),"pad spacing")
        self.check(all(self.leader(i) in self.labels for i in self.nodes),"floating conductor")
        expected = 0 if self.p["stack"]["pad_mode"]=="bare" else (12 if self.kind=="amp" else len(recs))
        self.check(len(self.cuts)==expected,"contact count mismatch")
        for label,key in sorted(self.by_name.items()):
            parts = [n for n in self.nodes if self.leader(n)==key]
            ends = [r["name"]+"."+pin for r in self.record["devices"] for pin in "DGS" if r[pin]==label]
            if self.kind=="cap":
                ends.append("C1."+label)
            self.run.nets.append(dict(cell=self.name,net=label,pad=int(label in self.ports),
                terminals=" ".join(ends),G_parts=sum(n[0]=="G" for n in parts),
                SD_parts=sum(n[0]=="SD" for n in parts),U_parts=sum(n[0]=="U" for n in parts)))

    def overlaps(self):
        self.check(((self.metal["G"] & self.metal["SD"]) ^ self.allowed).is_empty(),
                   "unplanned G/SD projection")
        envelope = self.metal["G"].sized(self.guard_g) & self.metal["SD"].sized(self.guard_sd)
        self.check((envelope-self.overlay_envelope).is_empty(), "foreign G/SD projection at overlay corner")
        for (m,a),(n,b) in itertools.combinations(self.nodes.items(),2):
            if m[0]==n[0] or "U" not in (m[0],n[0]) or self.leader(m)==self.leader(n):
                continue
            dz = self.etch["overlay_um"]+sum(self.etch["edge_growth_um"][z[0]] for z in [m,n])
            self.check((K.Region(a).sized(self.run.guard(dz)) & K.Region(b)).is_empty(), "foreign U projection")
        if self.kind=="amp":
            for a,b in itertools.product(["INP","INM"],["OUTP","OUTM"]):
                measured = sum((self.group(a,x)&self.group(b,y)).area()
                               for x,y in itertools.permutations(self.metal,2))
                intended=self.mask_area[tuple(sorted([a,b]))]
                self.check(measured==intended,"input-output overlap")
                self.run.coupling.append(dict(cell=self.name,input=a,output=b,
                    overlap_um2=round(measured*self.run.dbu**2,6),
                    intrinsic_um2=round(intended*self.run.dbu**2,6),
                    extra_um2=round((measured-intended)*self.run.dbu**2,6)))
