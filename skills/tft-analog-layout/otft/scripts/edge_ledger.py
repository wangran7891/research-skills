"""Actual mask edges for the restricted comb hierarchy. Units are um after conversion from GDS DBU."""
import itertools
from stack_rules import require


class Ledger:
    def __init__(self,run):
        self.r=run
        self.rules=run.p["rules"]
        self.e=run.p["etch"]
        self.rows=[]
        self.frame="block"
        self.block=""
        self.name=""

    def value(self,tag,quantity):
        return self.e["cut_"+quantity+"_um"] if tag in ("VG","VS","FV") else self.e["edge_"+quantity+"_um"][tag]

    def bound(self,metric,axis,lo,hi,layer1,layer2,mode1,mode2,limit,bias=None,strict=False):
        start,end=self.r.um(lo),self.r.um(hi)
        measured=end-start
        delta=self.value(layer1,mode1)+self.value(layer2,mode2)
        overlay=self.e["overlay_um"] if layer1!=layer2 else 0.0
        worst=measured-delta-overlay
        margin=worst-limit
        passed=margin>1e-9 if strict else margin>=-1e-9
        rec=dict(cell=self.block,item=self.name,frame=self.frame,metric=metric,axis=axis,
             first=layer1,second=layer2,edge_a_um=start,edge_b_um=end,drawn_um=round(measured,8),
             nominal_um="" if bias is None else round(measured+bias,8),
             cd_loss_um=round(delta,8),relative_overlay_um=overlay,min_finished_um=round(worst,8),
             requirement_um=limit,margin_um=round(margin,8),strict_positive_margin=strict,
             status="PASS" if passed else "HOLD")
        self.rows.append(rec)
        require(passed,f"HOLD {self.block}/{self.name} {metric} {axis}: drawn {measured:g}, CD loss {delta:g}, "
                       f"overlay {overlay:g}, lower bound {worst:g}, required {limit:g} um")
        return rec

    def cover(self,outer,inner,metal,cut,rule):
        r=self.rules[rule]
        for pos,i,j in [("x-",outer.left,inner.left),("x+",inner.right,outer.right),
                         ("y-",outer.bottom,inner.bottom),("y+",inner.top,outer.top)]:
            self.bound("land_"+cut,pos,i,j,metal,cut,"recession","growth",r)

    def spacing(self,metric,a,b,layer1,layer2,req,strict=False):
        # The largest axial separation is conservative relative to Euclidean distance at a corner.
        dx=(min(a.right,b.right),max(a.left,b.left))
        dy=(min(a.top,b.top),max(a.bottom,b.bottom))
        axis,(lo,hi)=("x",dx) if dx[1]-dx[0]>=dy[1]-dy[0] else ("y",dy)
        self.bound(metric,axis,lo,hi,layer1,layer2,"growth","growth",req,strict=strict)

    def process_block(self,b):
        self.block=b.name
        self.frame="block"
        q=b.q
        r=self.rules
        via=[]
        pads=[]
        for tag in ("VG","VS"):
            for n,cut in enumerate(b.boxes(tag),1):
                self.name=tag+str(n)
                via.append((tag,cut))
                for axis,u,v in (("x",cut.left,cut.right),("y",cut.bottom,cut.top)):
                    self.bound("cut_width",axis,u,v,tag,tag,"recession","recession",r["min_cut_um"])
                for layer in b.p["stack"]["links"][tag]:
                    # Actual single landing rectangle gives a conservative enclosure even at a tee.
                    boxes=[v for v in b.boxes(layer) if v.center()==cut.center() and
                           v.width()==v.height()==q(b.dim["landing_um"])]
                    b.check(bool(boxes),"no centered landing on "+layer)
                    self.cover(boxes[0],cut,layer,tag,"min_enclosure_um")
        for n,((tag,a),(other,z)) in enumerate(itertools.combinations(via,2),1):
            self.name="cut_pair_"+str(n)
            self.spacing("cut_space",a,z,tag,other,r["min_cut_space_um"])
        for pad in b.record["pads"]:
            layer=pad["layer"]
            cx,cy=q(pad["x_um"]),q(pad["y_um"])
            self.name=pad["net"]
            metal=next(v for v in b.boxes(layer) if (v.center().x,v.center().y)==(cx,cy) and
                            v.width()==v.height()==q(b.dim["pad_um"]))
            pads.append((layer,metal,pad["net"]))
            if not b.p["stack"]["open_fv"]:
                continue
            hole=next(v for v in b.boxes("FV") if v.center()==metal.center())
            self.cover(metal,hole,layer,"FV","min_enclosure_um")
            for axis,u,v in (("x",hole.left,hole.right),("y",hole.bottom,hole.top)):
                self.bound("pad_open",axis,u,v,"FV","FV","recession","recession",r["min_pad_opening_um"])
            for tag,cut in via:
                self.spacing("FV_cut_clear",hole,cut,"FV",tag,0,True)
        for (l,a,n),(m,z,k) in itertools.combinations(pads,2):
            self.name=n+"_"+k
            self.spacing("pad_space",a,z,l,m,r["min_pad_space_um"])
        if b.kind=="cap":
            self.name="C1"
            # Identify actual electrode bodies by overlap with the origin, independently of runners.
            g=next(v for v in b.boxes("G") if v.left<0<v.right and v.bottom<0<v.top)
            sd=next(v for v in b.boxes("SD") if v.left<0<v.right and v.bottom<0<v.top)
            for axis,lo,hi,outer,inner in [("x-",g.left,sd.left,"G","SD"),("x+",g.right,sd.right,"SD","G"),
                                ("y-",g.bottom,sd.bottom,"G","SD"),("y+",sd.top,g.top,"G","SD")]:
                lower=r.get("min_cap_guard_um",0)
                self.bound("plate_guard",axis,lo,hi,outer,inner,"recession","growth",lower,strict=lower==0)
        self.frame="native_master_R0"
        by_name={d["master"]:self.r.ly.cell(d["master"]) for d in b.record["devices"]}
        for d in b.record["devices"]:
            master=by_name[d["master"]]
            sd=b.boxes("SD",master)
            gates=b.boxes("G",master)
            left,right=min(sd,key=lambda x:x.left),max(sd,key=lambda x:x.right)
            teeth=sorted([x for x in sd if x not in (left,right)],key=lambda x:-x.top)
            rails=sorted([z for z in gates if z.top==max(x.top for x in gates)
                          and z.bottom==min(x.bottom for x in gates)],key=lambda x:x.left)
            bars=sorted([x for x in gates if x not in rails],key=lambda x:-x.top)
            self.name=d["name"]
            for axis,u,v in [("y+",teeth[0].top,bars[0].bottom),("y-",bars[-1].top,teeth[-1].bottom),
                               ("x-",left.right,rails[0].left),("x+",rails[1].right,right.left)]:
                self.bound("bar_clear",axis,u,v,"G","SD","growth","growth",0,strict=True)
            for j,t in enumerate(teeth,1):
                self.name=d["name"]+"_T"+str(j)
                self.bound("tooth_depth","y",t.bottom,t.top,"SD","SD","recession","recession",
                           max(r["min_width_um"]["SD"],r["min_contact_depth_um"]))
                if j%2:
                    lo,hi=t.right,right.left
                else:
                    lo,hi=left.right,t.left
                self.bound("tip_bus_space","x",lo,hi,"SD","SD","growth","growth",r["min_space_um"]["SD"])
            for j,(u,v) in enumerate(zip(bars,bars[1:]),1):
                self.name=d["name"]+"_G"+str(j)
                self.bound("gate_rung_space","y",v.top,u.bottom,"G","G","growth","growth",r["min_space_um"]["G"])
            nominal=2*self.e["sd_inset_nom_um"]
            for j,(a,z,g) in enumerate(zip(teeth,teeth[1:],bars[1:-1]),1):
                self.name=d["name"]+"_CH"+str(j)
                xmin=max(a.left,z.left)
                xmax=min(a.right,z.right)
                w=self.bound("channel_W","x",xmin,xmax,"SD","SD","recession","recession",
                             r["min_width_um"]["SD"],-nominal)
                ell=self.bound("channel_L","y",z.top,a.bottom,"SD","SD","growth","growth",
                              max(r["min_channel_um"],r["min_space_um"]["SD"]),nominal)
                b.check(abs(w["nominal_um"]-d["Wf_um"])<1e-7 and abs(ell["nominal_um"]-d["L_um"])<1e-7,
                        "nominal Wf/L must match without worst-corner resizing")
                for axis,lo,hi in [("y+",a.bottom,g.top),("y-",g.bottom,z.top)]:
                    self.bound("gate_overlap",axis,lo,hi,"G","SD","recession","recession",r["min_gate_overlap_um"])
                for axis,lo,hi in [("x-",rails[0].right,xmin),("x+",xmax,rails[1].left)]:
                    self.bound("gate_extension",axis,lo,hi,"G","SD","recession","growth",r["min_gate_extension_um"])

    def limiting(self):
        groups={}
        for x in self.rows:
            key=(x["metric"],x["first"],x["second"])
            if key not in groups or x["margin_um"]<groups[key]["margin_um"]:
                groups[key]=x
        return list(groups.values())
