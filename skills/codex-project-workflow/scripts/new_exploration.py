#!/usr/bin/env python3
"""Create a new versioned exploration record, without editing shared indexes."""
import argparse,re,sys
from pathlib import Path
from datetime import datetime,timezone
from validate_project import table,TASK_COLS
from workspace import get_workspace,work_ref

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--root',required=True,type=Path);ap.add_argument('--task',required=True);ap.add_argument('--name',required=True);a=ap.parse_args();root=a.root.expanduser().resolve()
    for value,label in [(a.task,'task'),(a.name,'name')]:
        if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,79}',value):ap.error(label+' must be a safe ID/slug (letters, digits, hyphen, underscore)')
    ids={r['ID'] for _,r in table(root/'TASKS.md',TASK_COLS)}
    if a.task not in ids:ap.error('record the task in TASKS.md first')
    stem=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+a.name
    rid=a.task+'-'+stem; work=get_workspace(root);out=work/'explorations'/a.task/stem
    if not out.resolve().is_relative_to(work):ap.error('output escapes configured work/archive area')
    out.mkdir(parents=True,exist_ok=False)
    local=root/'templates/EXPLORATION.md';base=Path(__file__).resolve().parents[1]/'assets/project-template/templates/EXPLORATION.md'
    t=(local if local.is_file() else base).read_text(encoding='utf-8')
    for k,v in {'RUN_ID':rid,'RUN_NAME':a.name,'TASK_ID':a.task,'STARTED':datetime.now(timezone.utc).isoformat(timespec='seconds')}.items():t=t.replace('{{'+k+'}}',v)
    (out/'README.md').write_text(t,encoding='utf-8');(out/'evidence').mkdir();(out/'scratch').mkdir();(out/'run-source').mkdir()
    print('Run:',rid,'\nRecord:',work_ref(root,out/'README.md'),'\nAfter meaningful outcome, update HISTORY and TASKS via designated coordinator; preserve failures.')
if __name__=='__main__':main()
