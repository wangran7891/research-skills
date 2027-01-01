"""Simple SVG plot generated solely from actual GDS readback."""
import json
from pathlib import Path
import klayout.db as k
d=json.loads(Path('fixtures/varied.json').read_text()); colors={'SD':'#D97706','G':'#16A34A','U':'#2563EB','CUT_SD':'#DC2626','CUT_G':'#9333EA'}
lines=['<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="740" viewBox="0 0 1600 740"><rect width="1600" height="740" fill="white"/>']
for kind,off in [('packed',55),('dedicated',395)]:
    L=k.Layout(); L.read('evidence/'+kind+'/layout.gds'); top=L.top_cell(); lines.append(f'<text x="20" y="{off-15}" font-size="22" font-family="Arial">{kind.upper()} — actual GDS rectangles, same scale</text>')
    for l,v in d['profile']['layers'].items():
        for sh in top.shapes(L.find_layer(*v)).each():
            b=sh.box; lines.append(f'<rect x="{b.left+30}" y="{off+250-b.top}" width="{b.width()}" height="{b.height()}" fill="{colors[l]}" fill-opacity=".8"/>')
for i,(l,c) in enumerate(colors.items()): lines.append(f'<rect x="{20+i*180}" y="700" width="18" height="18" fill="{c}"/><text x="{45+i*180}" y="716" font-size="16" font-family="Arial">{l}</text>')
lines.append('</svg>'); Path('evidence/compare.svg').write_text(''.join(lines),encoding='utf-8')
