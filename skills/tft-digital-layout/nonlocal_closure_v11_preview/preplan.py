from pathlib import Path
p=Path('island_packer.py');s=p.read_text(encoding='utf-8-sig')
s=s.replace("exact=policy.startswith('exact_');placement=None","""# Pre-pack source occurrence obligations and profile-derived reserved lane width.
    source_closure_plan=dict(mixed=[dict(net=n,SD_occurrences=sorted(k for k,v in occ.items() if v['net']==n),G_fingers=sorted(e['id'] for e in edges if e['G']==n)) for n in sorted(logical_SD) if any(e['G']==n for e in edges)],reserved_lane_um=(ll+clear+s+m if has_local else 0),strategy='reserve lateral access gap then enumerate actual landing positions and U path')
    exact=policy.startswith('exact_');placement=None""").replace('P.meta.update(closure_records=closures,','P.meta.update(source_closure_plan=source_closure_plan,closure_records=closures,')
p.write_text(s,encoding='utf-8')
