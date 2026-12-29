"""Box-only OTFT teaching layout. Run readback.py on the saved stream before use."""
import argparse
import math
from pathlib import Path

import klayout.db as K
from stack_rules import SPEC, dump, load_devices, load_process, require, sha, table


def code(z):
    return format(z, ".6f").rstrip("0").rstrip(".").replace(".", "p")


class Mask:
    def __init__(self, settings):
        self.p = settings
        self.g = settings["geometry"]
        self.t = settings["test"]
        self.top_pad = self.p["stack"]["pad_mode"]=="upper"
        self.layout = K.Layout()
        self.layout.dbu = self.p["dbu_um"]
        self.layer = {n:self.layout.layer(*spec) for n,spec in self.p["layers"].items()}
        self.top = self.layout.create_cell("OTFT_REVIEW_NOFAB")
        self.blocks = []
        self.fw, self.sw, self.rw = (self.g[n+"_wire_um"] for n in ["gate","signal","return"])
        self.b = self.p["etch"]["sd_inset_nom_um"]

    def q(self, x):
        value = x/self.layout.dbu
        require(abs(value-round(value))<1e-6 and abs(value)<1e9, "off grid or overflow: "+str(x))
        return round(value)

    def box(self, cell, layer, x1, y1, x2, y2):
        require(x1 < x2 and y1 < y2, "degenerate rectangle")
        cell.shapes(self.layer[layer]).insert(K.Box(*map(self.q,(x1,y1,x2,y2))))

    def square(self, cell, layer, x, y, w):
        self.box(cell,layer,x-w/2,y-w/2,x+w/2,y+w/2)

    def wire(self, cell, layer, width, *points):
        r = width/2
        for (x,y),(u,v) in zip(points,points[1:]):
            require(x==u or y==v, "non-Manhattan trace")
            self.box(cell,layer,min(x,u)-r,min(y,v)-r,max(x,u)+r,max(y,v)+r)

    def put(self, cell, child, x, y):
        cell.insert(K.CellInstArray(child.cell_index(), K.Trans(self.q(x), self.q(y))))

    def dims(self,w,l,nf):
        # Native cell: left D rail, right S rail. Width is the overlap along x.
        wd,gap = w+2*self.b,l-2*self.b
        require(gap-2*self.p["etch"]["edge_growth_um"]["SD"] >= self.p["rules"]["min_channel_um"],
                "worst SD gap")
        t = self.g["metal_tooth_um"]
        pitch = t+gap
        outer = nf*pitch/2+t/2
        require(w<=self.g["max_finger_um"] and self.fw<=gap+2*self.g["gate_overlap_um"],
                "unsupported long finger or gate lead")
        h = wd/2+self.g["gate_extension_um"]+self.fw+self.g["bus_offset_um"]+self.rw/2
        radius = outer+self.g["gate_end_clear_um"]+self.fw
        return wd,gap,pitch,outer,h,radius

    def device(self,w,l,nf):
        name = f"OT_W{code(w)}_L{code(l)}_NF{nf}"
        require(len(name)<=32, "GDS cell name too long")
        wd,gap,pitch,outer,h,r = self.dims(w,l,nf)
        if self.layout.cell(name):
            return self.layout.cell(name),h,r
        cell = self.layout.create_cell(name)
        t = self.g["metal_tooth_um"]
        # One shared comb, never NF isolated transistors. Exactly NF+1 teeth.
        for side in (-1,1):
            self.box(cell,"SD",side*h-self.rw/2,-outer,side*h+self.rw/2,outer)
        for j in range(nf+1):
            y = (nf/2-j)*pitch
            low,high = (-h,wd/2) if j%2==0 else (-wd/2,h)
            self.box(cell,"SD",low,y-t/2,high,y+t/2)
        rail=wd/2+self.g["gate_extension_um"]+self.fw/2
        # Narrow gate rungs span each physical gap. Side strips tie both ends.
        for j in range(nf):
            y=(nf/2-j-.5)*pitch
            a=gap/2+self.g["gate_overlap_um"]
            self.box(cell,"G",-rail,y-a,rail,y+a)
        for sign in (-1,1):
            self.box(cell,"G",sign*rail-self.fw/2,-r,sign*rail+self.fw/2,r)
            center=sign*(r-self.fw/2)
            self.box(cell,"G",-rail,center-self.fw/2,rail,center+self.fw/2)
        return cell,h,r


    def block(self, name, kind):
        self.cell = self.layout.create_cell(name)
        self.record = dict(cell=name, kind=kind, pads=[], devices=[])
        self.blocks.append(self.record)

    def add(self,label,terms,dims,x=0,y=0):
        master,h,r = self.device(*dims)
        # Test devices use native horizontal teeth. Circuit teeth run vertically.
        orient = "R0" if self.record["kind"] in ("single","tlm") else "R90"
        if self.record["kind"]=="amp" and label in ("M2","M4") and dims[2]%2:
            orient="M45"
        tr=K.Trans(getattr(K.Trans,orient),self.q(x),self.q(y))
        self.cell.insert(K.CellInstArray(master.cell_index(),tr))
        self.record["devices"].append(dict(name=label,master=master.name,
            orientation=orient,x_um=x,y_um=y,Wf_um=dims[0],L_um=dims[1],NF=dims[2],
            D=terms[0],G=terms[1],S=terms[2]))
        return h,r


    def via(self, layer,x,y):
        for tag in [layer,"U"]:
            self.square(self.cell,tag,x,y,self.g["landing_um"])
        self.square(self.cell,"VG" if layer=="G" else "VS",x,y,self.g["cut_um"])

    def pad(self, name, layer, x,y, dx,dy, width):
        # (x,y) is the access centre. FV stays away from the optional contact cut.
        b = self.g["pad_um"]
        k = b/2+self.g["pad_approach_um"]
        px,py = x+dx*k,y+dy*k
        metal = layer
        if self.top_pad:
            if layer!="U":
                self.via(layer,x,y)
            metal = "U"
        self.wire(self.cell,metal,width,(x,y),(px,py))
        self.square(self.cell,metal,px,py,b)
        if self.p["stack"]["open_fv"]:
            self.square(self.cell,"FV",px,py,self.g["opening_um"])
        self.record["pads"].append(dict(net=name,layer=metal,x_um=px,y_um=py,
                                         access_x_um=x,access_y_um=y))

    def switch_layers(self, x,yG,yD):
        self.via("G",x,yG)
        self.via("SD",x,yD)
        self.wire(self.cell,"U",self.sw,(x,yG),(x,yD))

    def amp(self, sizes):
        self.block("DIODE_DIFF6","amp")
        h_i, radius = self.dims(*sizes["M1"])[-2:]
        h_l, r_l = self.dims(*sizes["M3"])[-2:]
        h_t, r_t = self.dims(*sizes["M5"])[-2:]
        h_r, r_r = self.dims(*sizes["M6"])[-2:]
        X = max(radius,r_l)+44
        Y = max(228, h_i+max(h_l,h_t)+104)
        pin = X+max(radius,r_l)+66
        out_y = (-h_i-Y+h_l)/2
        ref_x = r_t+75+r_r
        bx = ref_x+r_r+48
        for sign,ii,ll,vin,out in [(-1,"M1","M3","INP","OUTM"),(1,"M2","M4","INM","OUTP")]:
            x, p = sign*X, sign*pin
            self.add(ii,SPEC[ii][1:],sizes[ii],x,0)
            self.add(ll,SPEC[ll][1:],sizes[ll],x,-Y)
            self.wire(self.cell,"G",self.fw,(x+sign*(radius-self.fw/2),0),(p,0))
            self.pad(vin,"G",p,0,sign,0,self.sw)
            self.wire(self.cell,"SD",self.sw,(x,-h_i),(x,-Y+h_l))
            self.wire(self.cell,"SD",self.sw,(x,out_y),(p,out_y))
            self.pad(out,"SD",p,out_y,sign,0,self.sw)
            j = sign*(X+r_l+48)
            self.wire(self.cell,"G",self.fw,(x+sign*(r_l-self.fw/2),-Y),(j,-Y))
            self.wire(self.cell,"SD",self.rw,(0,-Y-h_l),(j,-Y-h_l))
            self.switch_layers(j,-Y,-Y-h_l)
        self.add("M5",SPEC["M5"][1:],sizes["M5"],0,Y)
        self.add("M6",SPEC["M6"][1:],sizes["M6"],ref_x,Y)
        self.wire(self.cell,"SD",self.rw,(-X,h_i),(X,h_i))
        self.wire(self.cell,"SD",self.rw,(0,h_i),(0,Y-h_t))
        self.wire(self.cell,"G",self.fw,(r_t-self.fw/2,Y),(ref_x-r_r+self.fw/2,Y))
        self.wire(self.cell,"G",self.fw,(ref_x+r_r-self.fw/2,Y),(bx,Y))
        self.wire(self.cell,"SD",self.sw,(ref_x,Y-h_r),(bx,Y-h_r))
        self.switch_layers(bx,Y,Y-h_r)
        self.pad("BIAS","U",bx,Y,1,0,self.sw)
        self.wire(self.cell,"SD",self.rw,(0,Y+h_t),(ref_x,Y+h_t),(ref_x,Y+h_r))
        for name,sy,y in [("VDD",1,Y+h_t),("VSS",-1,-Y-h_l)]:
            self.wire(self.cell,"SD",self.rw,(0,y),(0,y+sy*54))
            self.pad(name,"SD",0,y+sy*54,0,sy,self.rw)

    def coupon(self,name,kind,dim):
        self.block(name,kind)
        h,r = self.add("Q",["D","G","S"],dim)
        for n,sign in [("D",-1),("S",1)]:
            self.wire(self.cell,"SD",self.rw,(sign*h,0),(sign*(h+48),0))
            self.pad(n,"SD",sign*(h+48),0,sign,0,self.rw)
        self.wire(self.cell,"G",self.fw,(0,r-self.fw/2),(0,r+48))
        self.pad("G","G",0,r+48,0,1,self.sw)


    def centroid(self):
        self.block("CC_FOUR_DRAINS","centroid")
        pitch = self.t["cc_pitch_um"]
        for index,label in enumerate(("A1","B1","B2","A2")):
            x = (index-1.5)*pitch
            h,r = self.add(label,["D"+label,"G","S"],(self.t["Wf_um"],self.t["one_L_um"],1),x)
            self.wire(self.cell,"SD",self.sw,(x,-h),(x,-h-48))
            self.pad("D"+label,"SD",x,-h-48,0,-1,self.sw)
        x = 1.5*pitch
        self.wire(self.cell,"G",self.fw,(-x-r-48,0),(-x-r+self.fw/2,0))
        for i in range(3):
            a=(i-1.5)*pitch
            self.wire(self.cell,"G",self.fw,(a+r-self.fw/2,0),(a+pitch-r+self.fw/2,0))
        self.pad("G","G",-x-r-48,0,-1,0,self.sw)
        self.wire(self.cell,"SD",self.rw,(-x,h),(x,h))
        self.wire(self.cell,"SD",self.rw,(0,h),(0,h+48))
        self.pad("S","SD",0,h+48,0,1,self.rw)

    def capacitor(self):
        self.block("MIM_REVIEW","cap")
        width,height = self.t["cap_overlap_um"]
        a,b,c = width/2,height/2,self.t["cap_guard_um"]
        self.box(self.cell,"G",-a-c,-b-c,a,b+c)
        self.box(self.cell,"SD",-a,-b,a+c,b)
        for sg,net,layer in [(-1,"LO","G"),(1,"HI","SD")]:
            x = sg*(a+c+48)
            self.wire(self.cell,layer,self.sw,(sg*(a+c),0),(x,0))
            self.pad(net,layer,x,0,sg,0,self.sw)

    def compose(self, devices):
        if self.top_pad:
            self.amp(devices)
        self.centroid()
        self.coupon("SINGLE_TEST","single",(self.t["Wf_um"],self.t["one_L_um"],self.t["one_nf"]))
        self.capacitor()
        for rep in range(self.t["repeats"]):
            order = self.t["tlm_L_um"][::(-1 if rep%2 else 1)]
            for ell in order:
                self.coupon("TLM_L"+code(ell)+"_R"+str(rep+1),"tlm",(self.t["Wf_um"],ell,1))
        die = self.p["die"]
        margin = self.p["rules"]["edge_keepout_um"]+10
        x = y = margin
        row = 0
        for m in self.blocks:
            cell = self.layout.cell(m["cell"])
            b = cell.bbox()
            w,h = b.width()*self.layout.dbu,b.height()*self.layout.dbu
            if x+w+margin > die["width_um"]:
                x,y,row = margin,y+row+die["gap_um"],0
            require(x+w+margin<=die["width_um"] and y+h+margin<=die["height_um"],"die too small for coupons")
            dx,dy = x-b.left*self.layout.dbu, y-b.bottom*self.layout.dbu
            self.put(self.top,cell,dx,dy)
            m.update(origin_um=[round(dx,8),round(dy,8)])
            x += w+die["gap_um"]
            row = max(row,h)

    def write(self,out,config,devices):
        out.mkdir(exist_ok=False,parents=True)
        opt = K.SaveLayoutOptions()
        opt.gds2_write_timestamps = False
        path = out/"review.gds"
        self.layout.write(str(path),opt)
        dump(out/"contract.json",dict(schema=1,mode=self.p["mode"],release="NOFAB",
             top=self.top.name,process_sha256=sha(config),device_table_sha256=sha(devices),
             blocks=self.blocks))
        print(self.p["mode"],"NOFAB | written, readback required |",len(self.blocks),"blocks")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for n in ["process","devices","out"]:
        parser.add_argument(n,type=Path)
    a = parser.parse_args()
    try:
        p = load_process(a.process)
        sizes = load_devices(a.devices,p)
        gen = Mask(p)
        gen.compose(sizes)
        gen.write(a.out,a.process,a.devices)
        return 0
    except (OSError,KeyError,TypeError,ValueError,RuntimeError,OverflowError) as err:
        print("HOLD | NOFAB | BLOCKED:",err)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
