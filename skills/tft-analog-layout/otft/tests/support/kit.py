"""Offline OTFT teaching workflow. No EDA launch, model, network connection or fabrication release."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

BASE=Path(__file__).resolve().parent
CK=BASE/"skills"/"otft-circuit-design"
LK=BASE/"skills"/"otft-layout-check"
C=CK/"scripts"
L=LK/"scripts"
DEMO=BASE/"project"


def require(test,message):
    if not test:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    def unique(pairs):
        d=dict(pairs)
        require(len(d)==len(pairs),"duplicate JSON keys")
        return d
    return json.loads(path.read_text(encoding="utf-8-sig"),object_pairs_hook=unique)


def write(path,data):
    with path.open("x",encoding="utf-8") as out:
        json.dump(data,out,ensure_ascii=False,indent=2,allow_nan=False)
        out.write("\n")


def hashes(path):
    return {f.relative_to(path).as_posix():sha(f) for f in sorted(path.rglob("*")) if f.is_file()}


def verify(path):
    doc=read(path/"manifest.json")
    require(doc["schema"]==1 and doc["release"]=="NOFAB" and doc["sha256"],"invalid manifest")
    for rel,digest in doc["sha256"].items():
        f=(path/rel).resolve()
        require(f.is_relative_to(path.resolve()) and f.is_file() and sha(f)==digest,
                "missing or changed file "+rel)
    print("PASS | SHA-256 |",len(doc["sha256"]),"listed files")
    return 0


def init(path,blank):
    path.mkdir(parents=True,exist_ok=False)
    for stem in ["design.json","variation.json","process.json","iv.csv","tlm.csv"]:
        name=stem.replace(".",".blank.") if blank else stem
        shutil.copyfile(DEMO/name,path/stem)
    for item in ("model_contract.blank.json","ac.blank.csv","project_notes.md"):
        shutil.copyfile(DEMO/item,path/item)
    print("UNCONFIGURED" if blank else "DEMO_ONLY","| fresh project | NOFAB")


def validate_scenarios(p):
    require(p["run"] is False and p["schema"]==1 and p["checks"]["mismatch_yield"] is False,
            "no PVT, MC or yield mode in this workflow")
    mc,v=p["mc"],p["pvt"]
    seeds=mc["seeds"]
    require(all(type(seeds[x]) is int and seeds[x]>=0 for x in ["screen","holdout"])
            and seeds["screen"]!=seeds["holdout"],"distinct screening and holdout seeds required")
    require(len(mc["sample_counts"])==2 and all(type(x) is int and x>0 for x in mc["sample_counts"]),
            "screening / independent sample plan")
    require(mc["bias"]=="fixed" and p["checks"]["compare_untrimmed_first"] is True,"fix bias for first comparison")
    for key in ("supply_factors","temp_C","input_cm_V"):
        arr=v[key]
        require(arr and len(arr)==len(set(arr)) and all(type(x) in (int,float) and math.isfinite(x)
                for x in arr),"invalid PVT "+key)
    require(min(v["supply_factors"])>0 and v["corners"] and all(isinstance(x,str) and x.strip()
            for x in v["corners"]),"PVT grid")
    return dict(simulation=False,grid_points_planned=math.prod(len(v[k]) for k in
             ("supply_factors","temp_C","input_cm_V","corners")),mc_planned=mc["sample_counts"],
             calibrated_claim=False)


def invoke(*parts):
    return subprocess.run([sys.executable,"-B","-X","utf8",*map(str,parts)],check=False).returncode


def make(args):
    from dashboard import report
    project=args.project.resolve()
    out=args.out.resolve()
    has_c=not args.geometry_only
    has_l=not args.circuit_only
    require(not args.devices or args.geometry_only,"--devices is for --geometry-only")
    files={}
    if has_c:
        files.update({name:project/name for name in ("design.json","variation.json","iv.csv")})
        mode=read(files["design.json"])["mode"]
        scenario=read(files["variation.json"])
        require(mode in ("DEMO_ONLY","LOCAL_REVIEW") and scenario["mode"]==mode,"blank or mixed project")
        plan=validate_scenarios(scenario)
    else:
        mode=read(project/"process.json")["mode"]
        require(mode in ("DEMO_ONLY","LOCAL_REVIEW"),"blank process")
        require(args.devices or mode=="DEMO_ONLY","local geometry requires an explicit --devices CSV")
        files["devices.csv"]=args.devices or LK/"assets"/"devices.demo.csv"
        plan=None
    if has_l:
        files["process.json"]=project/"process.json"
        require(read(files["process.json"])["mode"]==mode,"mixed process and data provenance")
    inputs={k:sha(f) for k,f in files.items()}
    out.mkdir(parents=True,exist_ok=False)
    info=dict(schema=1,mode=mode,release="NOFAB",simulation=False,plan=plan,
         input_sha256=inputs,python=sys.version.split()[0],stages={},status="INCOMPLETE")
    def save(state):
        info["status"]=state
        write(out/"run.json",info)
        write(out/"manifest.json",dict(schema=1,release="NOFAB",sha256=hashes(out)))
    def step(name,*items):
        rc=invoke(*items)
        info["stages"][name]=rc
        if rc:
            save("HOLD" if rc==1 and name=="circuit" and (out/"circuit"/"budget.json").exists() else "REJECTED")
        return rc
    if has_c:
        rc=step("circuit",C/"circuit.py","size",project,out/"circuit")
        if rc:
            return rc
    if has_l:
        table=(out/"circuit"/"devices.csv") if has_c else files["devices.csv"]
        rc=step("geometry",L/"build.py",files["process.json"],table,out/"mask")
        if rc:
            return rc
        rc=step("readback",L/"readback.py",files["process.json"],table,
                out/"mask"/"review.gds",out/"mask"/"contract.json",out/"check")
        if rc:
            return rc
    if inputs!={k:sha(f) for k,f in files.items()}:
        save("INPUTS_CHANGED")
        raise ValueError("inputs changed during workflow")
    report(out,mode)
    save("REVIEW_ONLY")
    print(mode,"| review report.html | NOFAB")
    return verify(out)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    creator=sub.add_parser("init",help="copy a fresh synthetic project, or blank input forms")
    creator.add_argument("path",type=Path)
    creator.add_argument("--blank",action="store_true")
    runner=sub.add_parser("run",help="write only to a fresh output directory")
    runner.add_argument("--project",type=Path,default=DEMO)
    runner.add_argument("--out",type=Path,required=True)
    runner.add_argument("--devices",type=Path)
    phase=runner.add_mutually_exclusive_group()
    phase.add_argument("--circuit-only",action="store_true")
    phase.add_argument("--geometry-only",action="store_true")
    check=sub.add_parser("verify",help="verify files listed in a kit or result manifest")
    check.add_argument("path",type=Path,nargs="?",default=BASE)
    sub.add_parser("test",help="run synthetic tests in new temporary directories")
    args=parser.parse_args()
    try:
        if args.action=="init":
            init(args.path,args.blank)
            return 0
        if args.action=="run":
            return make(args)
        if args.action=="verify":
            return verify(args.path)
        return invoke(BASE/"tests"/"test_kit.py")
    except (OSError,ValueError,TypeError,ArithmeticError,KeyError) as e:
        print("BLOCKED:",e)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
