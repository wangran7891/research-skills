#!/usr/bin/env python3
"""Read-only keyword lookup in project history, decisions, and exploration records."""
import argparse
from pathlib import Path
from workspace import get_workspace,work_ref

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--root',required=True,type=Path);ap.add_argument('--query',required=True);ap.add_argument('--limit',type=int,default=15);a=ap.parse_args();root=a.root.expanduser().resolve();terms=a.query.casefold().split()
    if not terms or a.limit<1:ap.error('query and positive limit required')
    fs=[root/'HISTORY.md',root/'DECISIONS.md'];exp=root/'explorations'
    if exp.is_dir():fs.extend(exp.glob('*/*/README.md'))
    work=get_workspace(root) if (root/'WORKSPACE.json').is_file() else None
    if work is not None and (work/'explorations').is_dir():fs.extend((work/'explorations').glob('*/*/README.md'))
    matches=[]
    for f in fs:
        if not f.is_file():continue
        resolved=f.resolve()
        if resolved.is_relative_to(root): label=f.relative_to(root).as_posix()
        elif work is not None and resolved.is_relative_to(work):label=work_ref(root,resolved)
        else:continue
        txt=f.read_text(encoding='utf-8-sig',errors='replace');lines=txt.splitlines()
        for n,s in enumerate(lines,1):
            text=s.casefold();score=sum(text.count(k) for k in terms)
            if score:matches.append((score,label,n,s.strip()[:450]))
    matches.sort(key=lambda x:(-x[0],x[1],x[2]))
    for score,f,n,s in matches[:a.limit]:print(f'{f}:{n} [{score}] {s}')
    if not matches:print('No indexed history matches; not evidence of absence outside indexed records.')
if __name__=='__main__':main()
