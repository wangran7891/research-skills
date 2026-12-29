#!/usr/bin/env python3
"""Publish a small, explicit, categorized view of verified artifacts into a new directory.
This checks paths and bytes, not technical acceptance or manufacturing readiness.
The authoritative versions and history are never changed.
"""
import argparse, csv, hashlib, json, re, shutil, tempfile
from pathlib import Path, PurePosixPath

def digest(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def relpath(s):
    if not isinstance(s,str) or not s.strip():
        raise ValueError("nonempty relative path required")
    s=s.replace(chr(92),"/")
    p=PurePosixPath(s)
    if p.is_absolute() or any(t in ("",".","..") for t in s.split("/")) or ":" in s or not p.parts:
        raise ValueError(f"unsafe relative path: {s}")
    return Path(*p.parts)

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--root",type=Path,required=True)
    a.add_argument("--destination",required=True,help="new project-relative publication directory")
    a.add_argument("--plan",type=Path,required=True,help="JSON array of explicitly accepted source/target/hash/status/scope")
    a.add_argument("--verified",action="store_true",required=True,help="human/technical acceptance has actually been checked for the stated scope")
    args=a.parse_args()
    root=args.root.expanduser().resolve()
    try:
        dest=root/relpath(args.destination)
        if not root.is_dir() or dest.exists() or dest.is_symlink() or not dest.resolve().is_relative_to(root):
            raise ValueError("root missing or destination unsafe/already exists; use a new version")
        plan=json.loads(args.plan.read_text(encoding="utf-8-sig"))
        if not isinstance(plan,list) or not plan: raise ValueError("empty or malformed plan")
        selections=[]; sources=set(); targets=set()
        for row in plan:
            sr,tr=relpath(row["source"]),relpath(row["target"])
            raw=root/sr; src=raw.resolve()
            if not src.is_relative_to(root) or not src.is_file() or raw.is_symlink() or src.is_relative_to(dest.resolve()):
                raise ValueError(f"source not a safe existing project file: {sr}")
            if sr.as_posix().casefold() in sources or tr.as_posix().casefold() in targets:
                raise ValueError("duplicate source or target (case-insensitive)")
            # Also catch path component conflicts, e.g. 'foo' and 'foo/bar'.
            key=tr.as_posix().casefold()
            if key=="manifest.csv" or key.startswith("manifest.csv/") or any(key.startswith(t+"/") or t.startswith(key+"/") for t in targets):
                raise ValueError(f"reserved or conflicting target {tr}")
            if src.as_posix().casefold() in {z[0].as_posix().casefold() for z in selections}:
                raise ValueError("same resolved file selected more than once")
            sha=str(row["sha256"]).lower()
            status=str(row["status"]).lower();scope=str(row["scope"]).strip()
            if not re.fullmatch("[0-9a-f]{64}",sha) or sha!=digest(src):
                raise ValueError(f"source hash mismatch: {sr}")
            if status not in {"accepted","review"} or not scope:
                raise ValueError(f"missing accepted/review scope: {sr}")
            if status=="review" and not any(tag in tr.as_posix().lower() for tag in ("review","nofab","hold","draft","待审","审核","审图")):
                raise ValueError(f"review target must visibly identify status: {tr}")
            sources.add(sr.as_posix().casefold());targets.add(key)
            selections.append((src,sr,tr,sha,src.stat().st_size,status,scope))
        dest.parent.mkdir(parents=True,exist_ok=True)
        if not dest.parent.resolve().is_relative_to(root) or dest.exists():
            raise ValueError("destination changed during preflight")
        with tempfile.TemporaryDirectory(prefix=".publication-",dir=dest.parent) as temp:
            stage=Path(temp)/"ready";stage.mkdir()
            with (stage/"manifest.csv").open("x",encoding="utf-8-sig",newline="") as f:
                w=csv.writer(f);w.writerow(["target","source","bytes","sha256","status","scope"])
                for src,sr,tr,sha,size,status,scope in selections:
                    q=stage/tr;q.parent.mkdir(parents=True,exist_ok=True)
                    with src.open("rb") as i,q.open("xb") as o: shutil.copyfileobj(i,o)
                    if q.stat().st_size!=size or digest(q)!=sha or digest(src)!=sha:
                        raise ValueError(f"copy/source mismatch: {sr}")
                    w.writerow([tr.as_posix(),sr.as_posix(),size,sha,status,scope])
            if dest.exists() or dest.is_symlink(): raise ValueError("destination became occupied")
            # Build the publication in a fresh staging directory; do not replace any result.
            dest.mkdir(exist_ok=False)
            for f in stage.iterdir():
                target=dest/f.name
                if f.is_dir(): shutil.copytree(f,target)
                else:
                    with f.open("rb") as i,target.open("xb") as o:shutil.copyfileobj(i,o)
            # Verify public output again, including its manifest. Any partial publication is explicitly incomplete.
            if digest(dest/"manifest.csv")!=digest(stage/"manifest.csv"):
                raise ValueError("manifest copy mismatch; publication incomplete")
            for _,sr,tr,sha,size,_,_ in selections:
                q=dest/tr
                if q.stat().st_size!=size or digest(q)!=sha:
                    raise ValueError(f"publication incomplete: {tr}")
        print(f"Published {len(selections)} checked files at {dest}. Technical scope in manifest; history unchanged.")
        return 0
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print(f"NOT PUBLISHED: {exc}")
        return 1

if __name__=="__main__":
    raise SystemExit(main())
