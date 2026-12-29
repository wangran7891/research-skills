#!/usr/bin/env python3
"""Create the portable project skeleton; never replace existing files or create Git metadata."""
import argparse
from pathlib import Path
from workspace import config

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root',required=True,type=Path);ap.add_argument('--name',required=True)
    ap.add_argument('--work-root',type=Path,help='Explicit independent work/archive directory outside project root')
    ap.add_argument('--merge-missing',action='store_true',help='Explicitly adopt only missing template files into an existing project')
    a=ap.parse_args(); root=a.root.expanduser().resolve()
    if not a.name.strip() or '\n' in a.name or '\r' in a.name: ap.error('name must be a nonempty single line')
    if root.exists() and not root.is_dir():ap.error('root is not a directory')
    if root.exists() and any(root.iterdir()) and not a.merge_missing:ap.error('nonempty project; inspect existing conventions first, then use --merge-missing if appropriate')
    template=Path(__file__).resolve().parents[1]/'assets/project-template'
    if not template.is_dir():ap.error('template folder missing')
    root.mkdir(parents=True,exist_ok=True)
    for src in sorted(template.rglob('*.md')):
        out=root/src.relative_to(template)
        # Symlinks may point to another project. Never write through them.
        if not out.resolve().is_relative_to(root):ap.error(f'template target escapes root: {out}')
        if out.exists() or out.is_symlink(): print('preserved:',out.relative_to(root));continue
        out.parent.mkdir(parents=True,exist_ok=True)
        data=src.read_text(encoding='utf-8').replace('{{PROJECT_NAME}}',a.name)
        with out.open('x',encoding='utf-8') as f:f.write(data)
        print('created:',out.relative_to(root))
    for name in ['deliverables']:
        out=root/name
        if not out.resolve().is_relative_to(root):ap.error(f'directory escapes root: {out}')
        out.mkdir(exist_ok=True)
    work=config(root,a.work_root); print('Project:',root,'\nSeparate work/archive area:',work,'\nPopulate objective/tasks and existing constraints; no Git initialized.')
if __name__=='__main__':main()
