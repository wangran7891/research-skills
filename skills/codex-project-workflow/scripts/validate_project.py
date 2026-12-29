#!/usr/bin/env python3
"""Check project index structure and evidence paths without changing files or claiming technical verification."""
import argparse, csv,hashlib,json,re,sys
from pathlib import Path
from workspace import resolve_work,get_workspace
REQUIRED=['README.md','AGENTS.md','TASKS.md','PROGRESS.md','WORKTREE.md','HISTORY.md','DECISIONS.md']
STATUS={'TODO','DOING','REVIEW','HOLD','DONE','ARCHIVE'}
TASK_COLS=['ID','Priority','Status','Task','Owner/Conversation','Depends on','Acceptance','Output','Next']
HIST_COLS=['Run','Date','Task','Question','Result','Evidence','Next']

def table(path,cols):
    rows=[];active=False
    for i,raw in enumerate(path.read_text(encoding='utf-8-sig').splitlines(),1):
        line=raw.strip()
        if not line.startswith('|'):
            if active and rows:break
            continue
        fields=[s.strip() for s in re.split(r'(?<!\\)\|',line.strip('|'))]
        if fields==cols:active=True;continue
        if not active:continue
        if all(re.fullmatch(r'[-: ]+',s) for s in fields):continue
        if len(fields)!=len(cols):raise ValueError(f'{path.name}:{i}: expected {len(cols)} columns; got {len(fields)}')
        rows.append((i,dict(zip(cols,fields))))
    if not active:raise ValueError(f'{path.name}: template table header not found')
    return rows

def path_value(v):
    v=v.strip();m=re.fullmatch(r'\[[^\]]*\]\(([^)]+)\)',v)
    if m:v=m.group(1)
    return v.strip('`').replace('\\','/')

def evidence(root,v,allow_work=False):
    v=path_value(v)
    if v in ('','-'):return 'evidence path missing'
    if v.startswith('work:'):
        if not allow_work:return 'a reviewed/completed task output must be curated project-relative, not work: scratch'
        try: x=resolve_work(root,v)
        except (OSError,ValueError,KeyError) as exc:return f'invalid work evidence: {exc}'
        return None if x.exists() else f'work evidence does not exist: {v}'
    q=Path(v)
    if q.is_absolute() or re.match(r'^[A-Za-z]:|^//|^[a-zA-Z]+://',v):return 'expected project-relative evidence; put a local index in the project for authorized external sources'
    x=(root/q).resolve()
    if not x.is_relative_to(root):return 'evidence escapes project root'
    if not x.exists():return f'evidence does not exist: {v}'
    return None

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--root',required=True,type=Path);ap.add_argument('--json',type=Path);a=ap.parse_args();root=a.root.expanduser().resolve()
    errors=[];warnings=[];tasks={};runs={};tr=[];hr=[]
    for n in REQUIRED:
        if not (root/n).is_file():errors.append('missing '+n)
    try:tr=table(root/'TASKS.md',TASK_COLS)
    except (ValueError,OSError) as e:errors.append(str(e))
    for i,r in tr:
        tid=r['ID'];prefix=f'TASKS.md:{i} {tid}'
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*',tid):errors.append(prefix+': invalid ID')
        if tid in tasks:errors.append(prefix+': duplicate ID')
        tasks[tid]=r
        if r['Status'] not in STATUS:errors.append(prefix+': invalid status '+r['Status'])
        if not r['Task'].strip() or r['Task']=='-':errors.append(prefix+': missing task')
        if r['Status'] in ('DOING','REVIEW','DONE') and r['Acceptance'] in ('','-'):errors.append(prefix+': acceptance undefined')
        if r['Status'] in ('REVIEW','DONE'):
            v=evidence(root,r['Output'])
            if v:errors.append(prefix+': '+v)
        if r['Status']=='HOLD' and r['Next'] in ('','-'):warnings.append(prefix+': specify blocker and unlock condition')
    graph={tid:[] for tid in tasks}
    for tid,r in tasks.items():
        deps=[x.strip() for x in r['Depends on'].split(',') if x.strip() not in ('','-')]
        for dep in deps:
            if dep==tid or dep not in tasks:errors.append(f'{tid}: invalid dependency {dep}')
            else:graph[tid].append(dep)
    done=set();visiting=set()
    def visit(tid):
        if tid in visiting:errors.append(f'{tid}: circular task dependency');return
        if tid in done:return
        visiting.add(tid)
        for dep in graph[tid]:visit(dep)
        visiting.remove(tid);done.add(tid)
    for k in graph:visit(k)
    try:hr=table(root/'HISTORY.md',HIST_COLS)
    except (ValueError,OSError) as e:errors.append(str(e))
    for i,r in hr:
        rid=r['Run'];prefix=f'HISTORY.md:{i} {rid}'
        if not rid or rid=='-' or rid in runs:errors.append(prefix+': missing or duplicate run ID')
        runs[rid]=r
        if r['Task'] not in tasks:errors.append(prefix+': task not in TASKS.md')
        if r['Result'] in ('','-'):errors.append(prefix+': actual result including failure required')
        v=evidence(root,r['Evidence'],allow_work=True)
        if v:errors.append(prefix+': '+v)
    if (root/'WORKSPACE.json').exists():
        try:get_workspace(root)
        except (OSError,ValueError,KeyError) as exc:errors.append(f'WORKSPACE.json: {exc}')
    else:warnings.append('Legacy project has no WORKSPACE.json yet; review existing structure and explicitly adopt missing workspace config without moving files.')
    for manifest in (root/'deliverables').glob('*/*/manifest.csv'):
        if not manifest.resolve().is_relative_to(root):errors.append('manifest escapes project');continue
        try:
            with manifest.open(encoding='utf-8-sig',newline='') as fp:
                reader=csv.DictReader(fp)
                if reader.fieldnames!=['relative_path','source_work_ref','bytes','sha256']:continue
                mr=list(reader)
            paths=set();folder=manifest.parent.resolve()
            for r in mr:
                rel=Path(r['relative_path']);q=(folder/rel).resolve()
                if rel.is_absolute() or not q.is_relative_to(folder) or q in paths or not q.is_file():errors.append(f'{manifest.relative_to(root)}: invalid/missing/duplicate artifact {rel}');continue
                paths.add(q);h=hashlib.sha256()
                with q.open('rb') as fp:
                    for chunk in iter(lambda:fp.read(1024*1024),b''):h.update(chunk)
                if q.stat().st_size!=int(r['bytes']) or h.hexdigest()!=r['sha256']:errors.append(f'{q.relative_to(root)}: promoted artifact differs from manifest')
            actual={q.resolve() for q in folder.rglob('*') if q.is_file() and q!=manifest}
            for rogue in actual-paths:errors.append(f'{manifest.relative_to(root)}: unlisted project deliverable {rogue.name}')
        except (OSError,ValueError,KeyError,TypeError) as exc:errors.append(f'{manifest.relative_to(root)}: {exc}')
    if not tasks:warnings.append('No task rows yet; this is an empty framework, not evidence of completion.')
    result={'scope':'Project index structure and existence only, NOT artifact or technical validation','task_count':len(tasks),'run_count':len(runs),'errors':errors,'warnings':warnings}
    dat=json.dumps(result,ensure_ascii=False,indent=2)
    if a.json:a.json.write_text(dat+'\n',encoding='utf-8')
    print(dat);return 1 if errors else 0
if __name__=='__main__':sys.exit(main())
