"""Plan one interdigitated OTFT. No electrical scaling or silent width rounding."""
import argparse
import json
import math
from pathlib import Path

from stack_rules import load_process, dump, number, require


def plan(p,total,length,unit=None):
    e,r,g=p["etch"],p["rules"],p["geometry"]
    w=number(total,"W total")
    l=number(length,"L nominal")
    wmax=g["max_finger_um"]
    wf=number(p["test"]["Wf_um"] if unit is None else unit,"unit W")
    require(wf<=wmax,"unit exceeds the configured single-finger limit")
    ratio=w/wf
    nf=round(ratio)
    require(nf>=1 and math.isclose(nf*wf,w,rel_tol=1e-11,abs_tol=1e-8),
        f"not an integer number of units; explicitly reconsider W = {max(1,math.floor(ratio))*wf:g} or {math.ceil(ratio)*wf:g} um")
    require(nf<=24,"review bus resistance, area and separate blocks above 24 gaps; generator limit only")
    wd=wf+2*e["sd_inset_nom_um"]
    gap=l-2*e["sd_inset_nom_um"]
    t=g["metal_tooth_um"]
    pitch=gap+t
    radius=nf*pitch/2+t/2+g["gate_end_clear_um"]+g["gate_wire_um"]
    half=wd/2+g["gate_extension_um"]+g["gate_wire_um"]+g["bus_offset_um"]+g["return_wire_um"]
    grid=p["dbu_um"]
    for x in (wd/2, gap/2, t/2, nf*pitch/2, radius, half, g["gate_wire_um"]/2,
              g["gate_overlap_um"],g["gate_extension_um"],g["return_wire_um"]/2):
        require(abs(x/grid-round(x/grid))<1e-6,"off-grid mask coordinate")
    require(wd-2*e["edge_recession_um"]["SD"]>=r["min_width_um"]["SD"],"insufficient finished width")
    lmin=gap-2*e["edge_growth_um"]["SD"]
    require(lmin>=max(r["min_channel_um"],r["min_space_um"]["SD"]),"worst channel / SD spacing")
    require(gap+2*g["gate_overlap_um"]>=g["gate_wire_um"],"gate contact wider than rung")
    return dict(mode=p["mode"],release="NOFAB",method="single_gap" if nf==1 else "one_interdigitated_device",
        Wtotal_nom_um=w,Wf_nom_um=wf,Lnom_um=l,NF=nf,minimum_NF_from_width_limit=math.ceil(w/wmax-1e-12),
        metal_teeth=nf+1,interior_shared_teeth=nf-1,
        top_to_bottom="".join("DS"[i%2] for i in range(nf+1)),
        Wdraw_um=wd,Ldraw_um=gap,Lmin_um=lmin,pitch_um=pitch,
        unrotated_bbox_no_leads_um=[2*half,2*radius],bare_device_area_um2=4*half*radius,
        channel_area_nom_um2=w*l,coupon_supported=nf<=16,
        warning="Geometric plan only. Confirm unit IV and contacts, then build and read back the GDS.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("process",type=Path)
    parser.add_argument("total_um",type=float)
    parser.add_argument("length_um",type=float)
    parser.add_argument("--unit",type=float,help="Unit nominal W in um. Default is process.test.Wf_um.")
    parser.add_argument("--coupon",type=Path,help="New process JSON, modifying SINGLE_TEST NF and L only.")
    args=parser.parse_args()
    try:
        settings=load_process(args.process)
        result=plan(settings,args.total_um,args.length_um,args.unit)
        if args.coupon:
            require(result["coupon_supported"],"SINGLE_TEST accepts 1 to 16 channels in this fixture")
            require(result["Wf_nom_um"]==settings["test"]["Wf_um"],
                    "coupon Wf is shared by test sites; prepare a dedicated process configuration")
            settings["test"].update(one_nf=result["NF"],one_L_um=result["Lnom_um"])
            dump(args.coupon,settings)
        print(json.dumps(result,indent=2,allow_nan=False))
        return 0
    except (ValueError, KeyError, TypeError, OverflowError, OSError) as exc:
        print("BLOCKED:",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
