"""Independent custom checks on a reopened GDS. Input is the strict supplied hierarchy, not arbitrary foundry GDS."""
import argparse
import itertools
import math
import sys
from collections import Counter
from pathlib import Path

import klayout.db as K
from stack_rules import SPEC, read, require, load_process, load_devices, table, dump, sha
from extract import DeviceBlock, children, rectangle
import matching
from edge_ledger import Ledger


class Audit:
    def __init__(self, files):
        self.sources = files
        self.p = load_process(files.process)
        self.sizes = load_devices(files.devices,self.p)
        self.contract = read(files.contract)
        require(self.contract["schema"]==1 and self.contract["release"]=="NOFAB"
                and self.p["mode"]==self.contract["mode"], "invalid scope")
        require(sha(files.process)==self.contract["process_sha256"] and
                sha(files.devices)==self.contract["device_table_sha256"],"input hashes differ")
        self.ly = K.Layout()
        self.ly.read(str(files.gds))
        self.dbu = self.p["dbu_um"]
        require(abs(self.ly.dbu-self.dbu)<1e-12, "DBU mismatch")
        require(len(self.ly.top_cells())==1 and self.ly.top_cell().name==self.contract["top"]=="OTFT_REVIEW_NOFAB",
                "unresolved, extra or wrong top")
        self.top = self.ly.top_cell()
        roles = self.p["layers"]
        actual={(li.layer,li.datatype) for li in self.ly.layer_infos()}
        require(actual.issubset({tuple(z) for z in roles.values()}),"unknown stream layer")
        self.layers={k:self.ly.layer(*v) for k,v in roles.items()}
        self.pads,self.nets,self.paths,self.centroid,self.fingers = [],[],[],[],[]
        self.blocks,self.coupling,self.drc,self.contacts = [],[],[],[]
        self.capacitor={}
        self.combs,self.teeth=[],[]
        self.upper=self.p["stack"]["pad_mode"]=="upper"
        self.t=self.p["test"]
        self.edges=Ledger(self)

    def q(self,value):
        x=value/self.dbu
        require(abs(x-round(x))<1e-6,"off-grid coordinate")
        return round(x)

    def guard(self,value):
        return math.ceil(value/self.dbu-1e-7)

    def um(self,n):
        return round(n*self.dbu,8)

    def verify_contract(self):
        records=self.contract["blocks"]
        kinds=Counter(i["kind"] for i in records)
        n=len(self.t["tlm_L_um"])*self.t["repeats"]
        expected={"cap":1,"centroid":1,"single":1,"tlm":n}
        if self.upper:
            expected["amp"]=1
        require(kinds==expected,"missing or extra site")
        ids={a["cell"] for a in records}
        require(len(records)==len(ids),"duplicate macro")
        lengths=[]
        for z in records:
            kind=z["kind"]
            unit=(self.t["Wf_um"],self.t["one_L_um"],1)
            if kind=="amp":
                want={x:(SPEC[x][1:], v) for x,v in self.sizes.items()}
                pads={"INP","INM","OUTP","OUTM","VDD","VSS","BIAS"}
            elif kind=="cap":
                want={}
                pads={"LO","HI"}
            elif kind=="centroid":
                want={x:(("D"+x,"G","S"),unit) for x in ["A1","A2","B1","B2"]}
                pads={"G","S","DA1","DA2","DB1","DB2"}
            else:
                if kind=="tlm":
                    length=z["devices"][0]["L_um"]
                    lengths.append(length)
                    unit=(unit[0],length,1)
                else:
                    unit=(unit[0],unit[1],self.t["one_nf"])
                want={"Q":(("D","G","S"),unit)}
                pads={"S","G","D"}
            require({a["net"] for a in z["pads"]}==pads and len(pads)==len(z["pads"]),"pad contract")
            require({a["name"] for a in z["devices"]}==set(want) and len(z["devices"])==len(want),"device set")
            for a in z["devices"]:
                require((tuple(a[k] for k in "DGS"),tuple(a[k] for k in ["Wf_um","L_um","NF"]))==want[a["name"]],
                        "frozen DGS or sizes mismatch")
        require(Counter(lengths)==Counter(self.t["tlm_L_um"]*self.t["repeats"]),"TLM completeness")

    def global_checks(self):
        for cell in self.ly.each_cell():
            require(not cell.is_ghost_cell(),"missing GDS cell")
            for tag,li in self.layers.items():
                require(all(z.is_box() for z in cell.shapes(li).each()),"only box masks supported")
        require(all(self.top.shapes(li).is_empty() for li in self.layers.values()),"top-level conductor intrusion")
        die = self.p["die"]
        edge=self.p["rules"]["edge_keepout_um"]
        req=edge+max(self.p["etch"]["edge_growth_um"].values())+self.p["etch"]["overlay_um"]
        seen=set()
        boxes=[]
        lookup={a["cell"]:a for a in self.contract["blocks"]}
        for cell,x,y in children(self.top):
            rec=lookup.get(cell.name)
            require(rec and cell.name not in seen,"unexpected instance in top")
            seen.add(cell.name)
            require([x,y]==list(map(self.q,rec["origin_um"])),"site displacement")
            b=cell.bbox().moved(x,y)
            space=min(self.um(b.left),self.um(b.bottom),die["width_um"]-self.um(b.right),
                      die["height_um"]-self.um(b.top))
            require(space+1e-8>=req,"edge keep-out")
            for old in boxes:
                require(not b.enlarged(self.guard(die["gap_um"])).overlaps(old),"site envelope conflict")
            boxes.append(b)
        require(seen==set(lookup),"unplaced site")
        self.edge_distance=min(min(self.um(z.left),self.um(z.bottom),die["width_um"]-self.um(z.right),
                          die["height_um"]-self.um(z.top)) for z in boxes)
        self.check_drc()
        for rec in self.contract["blocks"]:
            cell=self.ly.cell(rec["cell"])
            b=DeviceBlock(self,cell,rec)
            b.link_contacts()
            b.devices()
            b.pads()
            b.overlaps()
            matching.analyse(b)
            self.edges.process_block(b)
            for (x,y),kind in b.cuts.items():
                layer=self.p["stack"]["links"][kind][0]
                net=b.labels[b.leader(b.node(layer,(x,y)))]
                self.contacts.append(dict(cell=b.name,type=kind,net=net,x_um=self.um(x),y_um=self.um(y)))
            self.blocks.append(dict(cell=b.name,kind=b.kind,sites=len(rec["devices"]),nets=len(b.by_name),
                   pads=len(b.ports),cuts=len(b.cuts),bbox_local_um=[self.um(n) for n in rectangle(cell.bbox())],
                   origin_um=rec["origin_um"]))
        require(self.capacitor,"no capacitor")
        require(len(self.centroid)==4,"centroid evidence")
        if self.upper:
            require(len(self.coupling)==4 and len(self.paths)==2+3*(self.sizes["M1"][2]+self.sizes["M3"][2]),
                    "matching evidence incomplete")

    def check_drc(self):
        e,r=self.p["etch"],self.p["rules"]
        for tag in ["G","SD","U"]:
            reg=K.Region(self.top.begin_shapes_rec(self.layers[tag])).merged()
            if tag=="U" and not self.upper:
                require(reg.is_empty(),"upper metal in bare flow")
                continue
            require(not reg.is_empty(),"missing required layer")
            recess=e["edge_recession_um"][tag]
            grow=e["edge_growth_um"][tag]
            w=r["min_width_um"][tag]+2*recess
            g=r["min_space_um"][tag]+2*grow
            count_w=reg.width_check(self.guard(w)).count()
            count_s=reg.space_check(self.guard(g)).count()
            eroded=reg.sized(-self.guard(recess)).merged()
            enlarged=reg.sized(self.guard(grow)).merged()
            self.drc.append(dict(layer=tag,drawn_width_required_um=w,drawn_spacing_required_um=g,
                         width_errors=count_w,space_errors=count_s,components=reg.count(),
                         after_recession=eroded.count(),after_growth=enlarged.count()))
            require(not count_w and not count_s and reg.count()==eroded.count()==enlarged.count(),
                    f"width/space or connectivity at a mask corner: {tag} {count_w}/{count_s}")

    def save(self,out):
        table(out/"edge_pairs.csv",self.edges.rows)
        table(out/"edge_limits.csv",self.edges.limiting())
        table(out/"fingers.csv", self.fingers)
        table(out/"combs.csv",self.combs)
        table(out/"teeth.csv",self.teeth)
        table(out/"pads.csv",self.pads)
        table(out/"contacts.csv",self.contacts,["cell","type","net","x_um","y_um"])
        table(out/"nets.csv",self.nets)
        table(out/"drc.csv",self.drc)
        table(out/"centroid.csv",self.centroid)
        table(out/"coupling.csv",self.coupling,["cell","input","output","overlap_um2","intrinsic_um2","extra_um2"])
        table(out/"matched_paths.csv",self.paths)
        table(out/"blocks.csv",self.blocks)
        from preview import export
        from isolate import isolate
        export(self,out)
        master=next(t["master"] for t in self.combs if t["cell"]=="SINGLE_TEST")
        isolate(self,master,out/"unit")
        report=dict(mode=self.p["mode"],release="NOFAB",structural_checks="PASS",device_simulation=False,
             gds_sha256=sha(self.sources.gds),contract_sha256=sha(self.sources.contract),
             layout_reader_version=K.__version__,classes=dict(Counter(r["kind"] for r in self.blocks)),
             top=self.top.name,dbu_um=self.dbu,cells=self.ly.cells(),blocks=len(self.blocks),
             minimum_drawn_edge_distance_um=self.edge_distance,edge_pairs=len(self.edges.rows),
             edge_groups=len(self.edges.limiting()),
             dimension_contract="fixed nominal Wf and L, other guarded edges at worst CD and relative overlay",
             transistor_groups=sum(t["sites"] for t in self.blocks),fingers=len(self.fingers),metal_teeth=len(self.teeth),
             interior_shared_teeth=sum(t["shared_channels"]==2 for t in self.teeth),pads=len(self.pads),
             named_nets=len(self.nets),vias=len(self.contacts),matched_paths=len(self.paths),
             declared_mode="upper contacts and full differential stage" if self.upper else "bare test structures only",
             capacitor=self.capacitor,
             limitations=["custom teaching checks only","no foundry DRC/LVS/PEX","no contact, dielectric or yield validation"])
        dump(out/"readback.json",report)
        print(self.p["mode"],"NOFAB | geometric checks PASS |",len(self.pads),"pads,",len(self.paths),"path pairs")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ["process","devices","gds","contract","out"]:
        parser.add_argument(key,type=Path)
    args=parser.parse_args()
    if args.out.exists():
        print("BLOCKED: choose a fresh output path")
        return 2
    try:
        args.out.mkdir(parents=True,exist_ok=False)
        views=Audit(args)
        views.verify_contract()
        views.global_checks()
        views.save(args.out)
        return 0
    except (RuntimeError, ValueError, KeyError, IndexError, TypeError, OSError, OverflowError, StopIteration) as error:
        if "views" in locals() and views.edges.rows and args.out.is_dir() and not (args.out/"edge_partial.csv").exists():
            table(args.out/"edge_partial.csv",views.edges.rows)
        if args.out.is_dir() and not (args.out/"failure.json").exists():
            dump(args.out/"failure.json",dict(status="REJECTED",decision="HOLD",release="NOFAB",reason=str(error)))
        print("HOLD | NOFAB | REJECTED:",error)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
