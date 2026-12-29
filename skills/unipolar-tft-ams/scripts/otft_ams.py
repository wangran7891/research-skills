"""Offline p-OTFT arithmetic, terminal-data and handoff tools. No EDA program is started."""
import argparse
import csv
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

SKILL=Path(__file__).resolve().parent.parent
OT=SKILL/"otft"
TOOLS=OT/"scripts"


def run(script,*args,capture=False):
    return subprocess.run([sys.executable,"-B","-X","utf8",str(script),*map(str,args)],
                          capture_output=capture,encoding="utf-8",check=False)


def store(file,data):
    with file.open("x",encoding="utf-8") as out:
        json.dump(data,out,ensure_ascii=False,indent=2,allow_nan=False)
        out.write("\n")


def view(out):
    """Cross-check CSV vs the generated unbound .inc, then use the old parser on an audit-only view."""
    with (out/"devices.csv").open(encoding="utf-8-sig",newline="") as f:
        rows=list(csv.DictReader(f))
    lines=[s.split() for s in (out/"dut.inc").read_text(encoding="ascii").splitlines()
           if s.strip() and not s.startswith(("*",".subckt",".ends"))]
    if len(rows)!=6 or len(lines)!=len(rows):
        raise ValueError("unexpected six-device export")
    net=["// STATIC VIEW ONLY. NO MODEL. NOFAB. No simulation directives.",
         "subckt TEACH6 (INP INM OUTP OUTM VDD VSS BIAS)"]
    for row,entry in zip(rows,lines):
        name=row["device"]
        wire=[row[pin] for pin in "DGS"]
        w,l=float(row["Wf_um"]),float(row["L_um"])
        nf=int(row["NF"])
        if entry[:5]!=["X"+name,*wire,"PUNIT"] or row["m"]!="1" or entry[5:]!=[
                f"WF={w:g}u",f"L={l:g}u",f"NF={nf}"]:
            raise ValueError("D/G/S or size/export mismatch "+name)
        if not math.isclose(nf*w,float(row["Wtotal_um"]),rel_tol=1e-10):
            raise ValueError("multiply parallel width only once")
        net.append(f'{name} ({" ".join(wire)}) UNBOUND_P w={w:.12g}u l={l:.12g}u m={nf}')
    net.append("ends TEACH6")
    # The historical parser understands three-terminal leaves, not SPICE X-parameters.
    f=out/"audit_view.scs"
    with f.open("x",encoding="ascii") as fp:
        fp.write("\n".join(net)+"\n")
    audit=run(SKILL/"scripts"/"static_audit.py",f,"--top","TEACH6",capture=True)
    doc=json.loads(audit.stdout)
    budget=json.loads((out/"budget.json").read_text(encoding="utf-8"))
    summary=doc.get("summary",{})
    passed=not audit.returncode and doc.get("status")=="PASS" and summary.get("tft_instances")==6
    passed=passed and not summary.get("dut_resistors") and math.isclose(
        summary.get("total_tft_area_mm2",float("inf")),budget["channel_area_um2"]*1e-6,abs_tol=5.01e-6)
    store(out/"handoff.json",dict(status="STATIC_ONLY" if passed else "HOLD",mode=budget["mode"],
             release="NOFAB",simulation=False,pin_size_check=True,static_view=doc,
             scope="DGS and size parity between CSV and X calls. NF mapped once as area multiplier for old syntax. No model, connectivity signoff or operating point."))
    if not passed:
        raise ValueError("audit-only view rejected or area mismatch")


def size(source,out):
    rc=run(TOOLS/"circuit.py","size",source,out).returncode
    if rc==0:
        view(out)
    return rc


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    for name,helptext in [("demo","Create synthetic source, sizing, static audit and a separate TLM estimate"),
                          ("size","Size a DIODE_DIFF6 project. No implicit source"),
                          ("point","Query same-plane terminal data"),
                          ("tlm","Analyze one small-bias length series"),
                          ("metrics","Reduce existing paired complex AC data")]:
        q=sub.add_parser(name,help=helptext)
        if name=="demo":
            q.add_argument("out",type=Path)
        elif name=="size":
            q.add_argument("source",type=Path)
            q.add_argument("out",type=Path)
        elif name=="point":
            q.add_argument("source",type=Path)
            q.add_argument("vsg",type=float)
            q.add_argument("vsd",type=float)
            q.add_argument("--nf",type=int,default=1)
        else:
            q.add_argument("csv",type=Path)
            if name=="metrics":
                for k in ["reference-Hz","power-uW","floor"]:
                    q.add_argument("--"+k,type=float,required=True)
            q.add_argument("--out",type=Path)
    a=p.parse_args()
    try:
        if a.action=="demo":
            a.out.mkdir(parents=True,exist_ok=False)
            source=a.out/"source"
            rc=run(TOOLS/"circuit.py","demo",source).returncode
            if rc:return rc
            for old,new in [("tlm.demo.csv","tlm.csv"),("model_contract.blank.json","model_contract.blank.json"),
                            ("ac.blank.csv","ac.blank.csv")]:
                shutil.copyfile(OT/"assets"/old,source/new)
            rc=size(source,a.out/"circuit")
            if rc:return rc
            t=run(TOOLS/"tlm.py",source/"tlm.csv","--out",a.out/"tlm.json",capture=True)
            if t.returncode:
                print("HOLD",t.stdout,t.stderr)
                return t.returncode
            print("DEMO_ONLY | NOFAB | CSV, unbound decks, static view and synthetic TLM checked")
            return 0
        if a.action=="size":
            return size(a.source,a.out)
        if a.action=="point":
            return run(TOOLS/"circuit.py","point",a.source,a.vsg,a.vsd,"--nf",a.nf).returncode
        args=[a.csv]
        if a.action=="metrics":
            args+=["--reference-Hz",a.reference_Hz,"--power-uW",a.power_uW,"--floor",a.floor]
        if a.out:
            args+=["--out",a.out]
        return run(TOOLS/(a.action+".py"),*args).returncode
    except (OSError,ValueError,KeyError,ArithmeticError,TypeError) as exc:
        print("HOLD | NOFAB |",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
