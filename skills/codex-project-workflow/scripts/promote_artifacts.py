#!/usr/bin/env python3
"""Copy only explicit verified deliverable files from a run to a new project version; no implicit recursive copy or deletion."""
import argparse,csv,hashlib,shutil,re
from pathlib import Path
from workspace import resolve_work,work_ref,get_workspace
from validate_project import table,TASK_COLS

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--root',required=True,type=Path);ap.add_argument('--task',required=True);ap.add_argument('--version',required=True);ap.add_argument('--run',required=True,help='work:explorations/task/run directory');ap.add_argument('--file',action='append',required=True,help='One explicitly accepted path inside run; repeat per file');ap.add_argument('--verified',action='store_true',required=True,help='Confirm outputs actually opened/verified; script itself only verifies copy');a=ap.parse_args();root=a.root.expanduser().resolve()
    for v in (a.task,a.version):
        if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,79}',v):ap.error('unsafe task or version ID')
    ids={r['ID'] for _,r in table(root/'TASKS.md',TASK_COLS)}
    if a.task not in ids:ap.error('task not found')
    run=resolve_work(root,a.run);w=get_workspace(root)
    taskfolder=(w/'explorations'/a.task).resolve()
    if not run.is_dir() or run.parent!=taskfolder:ap.error('run must be the actual direct directory under this task in the configured workspace')
    dest=root/'deliverables'/a.task/a.version
    if not dest.resolve().is_relative_to(root) or dest.exists() or dest.is_symlink():ap.error('destination invalid/existing; use a new version; never overwrite')
    selected=[];seen=set()
    for raw in a.file:
        rel=Path(raw.replace('\\','/'))
        if rel.is_absolute() or re.match(r'^[A-Za-z]:|^//',str(rel)) or '..' in rel.parts or not rel.parts:ap.error('need explicit run-relative file paths')
        src=(run/rel).resolve()
        if not src.is_relative_to(run) or not src.is_file() or (run/rel).is_symlink():ap.error(f'missing, unsafe, or nonfile: {raw}')
        if rel.as_posix().casefold() in seen or rel.as_posix().casefold()=='manifest.csv':ap.error('duplicate or reserved manifest path')
        seen.add(rel.as_posix().casefold());selected.append((src,rel,src.stat().st_size,sha(src)))
    dest.mkdir(parents=True,exist_ok=False)
    with (dest/'manifest.csv').open('x',encoding='utf-8-sig',newline='') as f:
        cw=csv.writer(f);cw.writerow(['relative_path','source_work_ref','bytes','sha256'])
        for src,rel,size,hashval in selected:
            out=dest/rel;out.parent.mkdir(parents=True,exist_ok=True)
            with src.open('rb') as i,out.open('xb') as o:shutil.copyfileobj(i,o)
            if out.stat().st_size!=size or sha(out)!=hashval:raise IOError(f'copy mismatch: {rel}; retain as incomplete and do not declare done')
            cw.writerow([rel.as_posix(),work_ref(root,src),size,hashval]);print('promoted',rel.as_posix())
    print('Version output:',dest.relative_to(root).as_posix(),'\nOnly allowlisted files copied. Retained all run files. Update TASKS/PROGRESS/WORKTREE/HISTORY after reviewing manifest.')
if __name__=='__main__':main()
