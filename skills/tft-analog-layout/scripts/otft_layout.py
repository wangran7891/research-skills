"""Explicit p-OTFT comb workflow for the no-active, no-ESL stack. All results are NOFAB."""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parents[1]
BASE=HERE/"otft"
SCRIPTS=BASE/"scripts"
ASSETS=BASE/"assets"


def run(program,*args):
    return subprocess.run([sys.executable,"-B","-X","utf8",str(program),*map(str,args)],check=False).returncode


def check(process,devices,gds,contract,out):
    code=run(SCRIPTS/"readback.py",process,devices,gds,contract,out)
    if code:return code
    for mode,source in [("routes","matched_paths.csv"),("centroid","centroid.csv")]:
        rc=run(HERE/"scripts"/"check_geometry_metrics.py",mode,out/source,"--json",out/(mode+"_crosscheck.json"))
        if rc:return rc
        result=json.loads((out/(mode+"_crosscheck.json")).read_text(encoding="utf-8"))
        with (out/source).open(encoding="utf-8-sig",newline="") as f:
            path_rows=list(csv.DictReader(f))
        required=len(path_rows) if mode=="routes" else len({row["group"] for row in path_rows})
        if required==0 or result["checked"]!=required or result["failed"]:
            raise ValueError("incomplete "+mode+" report cross-check")
    return 0


def write(path,data):
    with path.open("x",encoding="utf-8") as f:
        json.dump(data,f,indent=2,ensure_ascii=False)
        f.write("\n")


def review(process,devices,out):
    out.mkdir(parents=True,exist_ok=False)
    mask=out/"mask"
    geometry=out/"check"
    code=run(SCRIPTS/"build.py",process,devices,mask)
    stage="mask"
    if not code:
        stage="readback"
        code=check(process,devices,mask/"review.gds",mask/"contract.json",geometry)
    summary={"decision":"HOLD" if code else "STRUCTURE_ONLY","release":"NOFAB",
             "electrical_simulation":False,"last_stage":stage,"exit_code":code}
    if not code:
        r=json.loads((geometry/"readback.json").read_text(encoding="utf-8"))
        for key in ("mode","gds_sha256","edge_pairs","edge_groups","matched_paths","fingers","interior_shared_teeth"):
            summary[key]=r[key]
    elif (geometry/"failure.json").exists():
        summary["reason"]=json.loads((geometry/"failure.json").read_text(encoding="utf-8"))["reason"]
    else:
        summary["reason"]="See the failed stage and console diagnostics. Do not use partial output."
    write(out/"review.json",summary)
    return code


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--klayout-dir",type=Path,help="Approved local directory containing klayout; passed to child processes only")
    actions=p.add_subparsers(dest="action",required=True)
    for action,helptext in [
        ("demo","Run only the labelled teaching example"),
        ("review","Build from explicit process JSON + sizing CSV, then verify geometry and matching"),
        ("readback","Inspect a separately saved GDS and run the original matching checker"),
        ("isolate","Extract an audited leaf and compare each layer"),
        ("plan","Plan a comb, without a KLayout dependency"),
        ("test","Run paired 31-case offline regression in a fresh directory")]:
        q=actions.add_parser(action,help=helptext)
        if action not in ("demo","test"):
            q.add_argument("process",type=Path)
        if action in ("review","readback","isolate"):
            q.add_argument("devices",type=Path)
        if action in ("readback","isolate"):
            q.add_argument("gds",type=Path)
            q.add_argument("contract",type=Path)
        if action=="isolate":
            q.add_argument("master")
        if action=="plan":
            q.add_argument("total_um",type=float)
            q.add_argument("length_um",type=float)
            q.add_argument("--unit",type=float)
            q.add_argument("--coupon",type=Path)
        else:
            q.add_argument("out",type=Path)
        if action=="test":
            q.add_argument("--ams-root",type=Path,default=HERE.parent/"unipolar-tft-ams")
    args=p.parse_args()
    try:
        if args.klayout_dir:
            lib=args.klayout_dir.resolve()
            if not (lib/"klayout").is_dir():
                raise ValueError("--klayout-dir must contain the approved klayout package")
            prev=os.environ.get("PYTHONPATH")
            os.environ["PYTHONPATH"]=str(lib)+(os.pathsep+prev if prev else "")
        if args.action=="plan":
            extra=[]
            if args.unit is not None:extra+=["--unit",args.unit]
            if args.coupon:extra+=["--coupon",args.coupon]
            rc=run(SCRIPTS/"plan_comb.py",args.process,args.total_um,args.length_um,*extra)
        else:
            probe=subprocess.run([sys.executable,"-B","-c","import klayout.db"],capture_output=True)
            if probe.returncode:
                raise ValueError("klayout.db missing. Select a compatible Python or provide --klayout-dir. No installation performed.")
            if args.action=="demo":
                rc=review(ASSETS/"process.demo.json",ASSETS/"devices.demo.csv",args.out)
            elif args.action=="review":
                rc=review(args.process,args.devices,args.out)
            elif args.action=="readback":
                rc=check(args.process,args.devices,args.gds,args.contract,args.out)
            elif args.action=="isolate":
                rc=run(SCRIPTS/"isolate.py",args.process,args.devices,args.gds,args.contract,args.master,args.out)
            else:
                rc=run(BASE/"tests"/"regression.py",args.ams_root,args.out)
        if rc:
            print("HOLD | NOFAB | review failed",args.action)
        return rc
    except (ValueError,RuntimeError,ArithmeticError,TypeError,KeyError,OSError) as exc:
        print("HOLD | NOFAB |",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
