"""Reassemble test fixtures using the actual installed OTFT modules, without nested skill registration."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def copy_pair(src,dest,hashes):
    for folder,pattern in (("scripts","*.py"),("assets","*")):
        for f in sorted((src/folder).glob(pattern)):
            if f.is_symlink() or not f.is_file():
                raise ValueError("unsupported test fixture source")
            new=dest/folder/f.name
            new.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,new)
            if sha(f)!=sha(new):
                raise ValueError("fixture copy changed")
            hashes[dest.name+"/"+folder+"/"+f.name]=sha(f)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("ams",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    here=Path(__file__).resolve().parent
    support=here/"support"
    src=a.ams.resolve()/"otft"
    layout=here.parent
    work=a.out.resolve()
    if any(work.is_relative_to(r.parent) for r in [src,layout]):
        raise ValueError("use a new work directory outside both installed skills")
    if not (src/"scripts"/"circuit.py").is_file():
        raise ValueError("provide paired unipolar-tft-ams using --ams-root")
    work.mkdir(parents=True,exist_ok=False)
    c=work/"skills"/"otft-circuit-design"
    l=work/"skills"/"otft-layout-check"
    hashes={}
    copy_pair(src,c,hashes)
    copy_pair(layout,l,hashes)
    for name in ("kit.py","dashboard.py","test_kit.py"):
        target=work/("tests" if name=="test_kit.py" else "")/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(support/name,target)
        hashes["support/"+name]=sha(target)
    demo=work/"project"
    subprocess.run([sys.executable,"-B","-X","utf8",str(c/"scripts"/"circuit.py"),"demo",str(demo)],
                   check=True,cwd=work)
    for source,target in [
        (c/"assets"/"tlm.demo.csv","tlm.csv"),(l/"assets"/"process.demo.json","process.json"),
        (support/"project_notes.md","project_notes.md")]:
        shutil.copyfile(source,demo/target)
    for f in [*(c/"assets").glob("*.blank.*"),*(l/"assets").glob("*.blank.*")]:
        shutil.copyfile(f,demo/f.name)
    tmp=work/"scratch"
    tmp.mkdir()
    env=dict(os.environ,TEMP=str(tmp),TMP=str(tmp),TMPDIR=str(tmp),PYTHONDONTWRITEBYTECODE="1",
             PYTHONIOENCODING="utf-8")
    res=subprocess.run([sys.executable,"-B","-X","utf8","tests/test_kit.py"],cwd=work,env=env,
           stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf-8",timeout=300)
    (work/"regression.log").write_text(res.stdout,encoding="utf-8")
    rejected=res.stdout.count("NEGATIVE ")
    ok=res.returncode==0 and "Ran 31 tests" in res.stdout and "OK" in res.stdout and rejected==8
    (work/"regression.json").write_text(json.dumps(dict(mode="DEMO_ONLY",release="NOFAB",
         status="PASS" if ok else "HOLD",python=sys.version.split()[0],expected_tests=31,
         negative_streams_rejected=rejected,simulation=False,sources=hashes),indent=2)+"\n",encoding="utf-8")
    print(res.stdout)
    return int(not ok)


if __name__=="__main__":
    try:
        raise SystemExit(main())
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        print("HOLD | NOFAB |",e)
        raise SystemExit(2)
