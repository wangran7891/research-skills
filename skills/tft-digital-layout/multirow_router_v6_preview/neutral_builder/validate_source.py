"""Validate a V4 neutral source tile with its existing independent verifier, no generation."""
import argparse,json
from pathlib import Path
from verify import verify
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('gds');a.add_argument('contract');a.add_argument('--out',required=True);q=a.parse_args()
 v={b:verify(q.gds,q.contract,b) for b in ('native','klayout')};Path(q.out).write_text(json.dumps(v,indent=2),encoding='utf-8');raise SystemExit(not all(r['status']=='PASS' for r in v.values()))
