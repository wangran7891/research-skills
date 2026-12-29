"""Project-specific external working area; no project data or paths are hardcoded."""
import json, hashlib, os, re
from pathlib import Path

def default_workspace(root):
    name=re.sub(r'[^A-Za-z0-9_-]','-',root.name).strip('-')[:50] or 'project'
    key=hashlib.sha256(str(root).encode('utf-8')).hexdigest()[:8]
    return root.parent/'.codex-work'/(name+'-'+key)

def safe_workspace(root, path):
    p=path.expanduser().resolve()
    if p==root or p.is_relative_to(root) or root.is_relative_to(p):
        raise ValueError('working area must be a distinct directory outside project root, not its ancestor')
    return p

def config(root, chosen=None):
    f=root/'WORKSPACE.json'
    if f.exists():
        if chosen is not None: raise ValueError('WORKSPACE.json already exists; inspect and update the project configuration intentionally instead of overwriting')
        return get_workspace(root)
    w=safe_workspace(root,chosen if chosen is not None else default_workspace(root))
    try: path=os.path.relpath(w,root).replace('\\','/')
    except ValueError: path=str(w)
    with f.open('x',encoding='utf-8') as h:json.dump({'schema_version':1,'work_root':path},h,indent=2);h.write('\n')
    return w

def get_workspace(root):
    c=json.loads((root/'WORKSPACE.json').read_text(encoding='utf-8'))
    if c.get('schema_version')!=1 or not isinstance(c.get('work_root'),str) or not c['work_root'].strip():raise ValueError('invalid WORKSPACE.json')
    path=Path(c['work_root']);return safe_workspace(root,path if path.is_absolute() else root/path)

def resolve_work(root,value):
    if not value.startswith('work:'):raise ValueError('expected work: reference')
    rel=Path(value[5:].replace('\\','/'));w=get_workspace(root)
    if not rel.parts or rel.is_absolute() or re.match(r'^[A-Za-z]:|^//',str(rel)):raise ValueError('invalid work reference')
    q=(w/rel).resolve()
    if not q.is_relative_to(w):raise ValueError('work path escapes configured workspace')
    return q

def work_ref(root,path):
    w=get_workspace(root);return 'work:'+path.resolve().relative_to(w).as_posix()
