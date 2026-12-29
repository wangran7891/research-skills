"""Copy a verified unrotated comb master to its own review-only GDS and compare every mask."""
import argparse
from pathlib import Path

import klayout.db as k
from stack_rules import dump,table,require,sha


def isolate(r,master,out):
    entry=next((x for x in r.combs if x["master"]==master),None)
    require(entry is not None,"select a measured primitive from combs.csv")
    src=r.ly.cell(master)
    require(src is not None and not list(src.each_inst()),"primitive must be a leaf")
    out.mkdir(parents=True,exist_ok=False)
    ly=k.Layout()
    ly.dbu=r.dbu
    copy=ly.create_cell(master)
    copy.copy_tree(src)
    opt=k.SaveLayoutOptions()
    opt.gds2_write_timestamps=False
    file=out/"unit_NOFAB.gds"
    ly.write(str(file),opt)
    back=k.Layout()
    back.read(str(file))
    require(back.cells()==1 and back.top_cell().name==master and abs(back.dbu-r.dbu)<1e-12,
            "extracted hierarchy or DBU")
    cell=back.top_cell()
    require({(a.layer,a.datatype) for a in back.layer_infos()}==
            {tuple(r.p["layers"][t]) for t in ("G","SD")},"unexpected primitive layers")
    results={}
    for tag in ("SD","G"):
        li=back.layer(*r.p["layers"][tag])
        # Compare leaf shapes in their own coordinate frame. A recursive iterator
        # may count a reused master once per parent instance.
        one=k.Region([s.box for s in src.shapes(r.layers[tag]).each()])
        two=k.Region([s.box for s in cell.shapes(li).each()])
        delta=(one^two).area()
        require(delta==0 and one.count()==two.count(),"layer XOR or rectangle count differs")
        results[tag]=dict(rectangles=two.count(),delta_dbu2=delta)
    metal=[s.box for s in cell.shapes(back.layer(*r.p["layers"]["SD"])).each()]
    gates=[s.box for s in cell.shapes(back.layer(*r.p["layers"]["G"])).each()]
    left=min(metal,key=lambda b:b.left)
    right=max(metal,key=lambda b:b.right)
    top=max([v for v in gates if v.width()>v.height()],key=lambda b:b.top)
    ports=[]
    for name,role,box,edge in [("D","SD",left,"left"),("G","G",top,"top"),("S","SD",right,"right")]:
        x,y=box.center().x,box.center().y
        require((x==0 if name=="G" else y==0),"noncentral port")
        layer,dt=r.p["layers"][role]
        ports.append(dict(port=name,role=role,layer=layer,datatype=dt,x_um=r.um(x),y_um=r.um(y),
                          nearest_side=edge,landing_width_um=r.um(min(box.width(),box.height()))))
    table(out/"ports.csv",ports)
    dump(out/"audit.json",dict(mode=r.p["mode"],release="NOFAB",master=master,
        original_stream_sha256=sha(r.sources.gds),extracted_stream_sha256=sha(file),
        masks=results,channels=entry["channels"],metal_teeth=entry["metal_teeth"],
        Wtotal_nom_um=entry["Wtotal_nom_um"],orientation="native R0",
        note="Landing centers only, no pads or via holes. Recheck integration, spacing and all new routes."))


def main():
    from readback import Audit
    p=argparse.ArgumentParser(description=__doc__)
    for name in ["process","devices","gds","contract"]:
        p.add_argument(name,type=Path)
    p.add_argument("master")
    p.add_argument("out",type=Path)
    a=p.parse_args()
    try:
        r=Audit(a)
        r.verify_contract()
        r.global_checks()
        isolate(r,a.master,a.out)
        print(r.p["mode"],"NOFAB | verified single comb |",a.master)
        return 0
    except (OSError,ValueError,TypeError,RuntimeError,KeyError,IndexError,ArithmeticError) as err:
        print("BLOCKED:",err)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
