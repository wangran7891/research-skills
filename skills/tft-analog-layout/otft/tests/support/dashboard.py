"""Relative, offline HTML report. Images come from the completed checks."""
import csv
from html import escape
import json


def data(path):
    return json.loads(path.read_text(encoding="utf-8"))


def report(out,mode):
    def image(src,alt):
        return f'<a class="sheet" href="{src}"><img src="{src}" alt="{alt}"></a>'
    def links(base,names):
        return '<nav>'+"".join(f'<a href="{base}/{name}">{name}</a>' for name in names)+'</nav>'
    def badges(items):
        return '<div class="numbers">'+"".join('<div><small>'+tag+'</small><strong>'+value+'</strong></div>'
              for tag,value in items)+'</div>'
    c=out/"circuit"
    g=out/"check"
    s=['''<!DOCTYPE html><html lang="zh-Hans"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>OTFT · 设计复核</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;padding:32px 4% 68px;max-width:1200px;background:#f3f6f7;color:#132d3f;font:16px/1.7 system-ui,sans-serif}
header{padding:24px 0 0;border-top:5px solid #206d65}h1{font-size:clamp(26px,5vw,42px);line-height:1.2;margin:.5em 0}
h2{font-size:25px;margin:30px 0 10px}p{margin:12px 0}small{display:block;color:#4c6372;font-size:14px}
strong{display:block;font-size:23px;line-height:1.5}b{color:#974324;letter-spacing:.02em}
.numbers{display:grid;grid-template-columns:repeat(auto-fit,minmax(178px,1fr));gap:2px;margin:16px 0}
.numbers div{padding:15px;background:white;border-bottom:2px solid #bad5d0}
.sheet{display:block;background:white;margin:18px 0;border:1px solid #d5e1e7}img{display:block;width:100%;max-height:850px;object-fit:contain}
nav{display:flex;flex-wrap:wrap;gap:.7em 1em}a{color:#126358;text-underline-offset:4px}
.split{display:grid;grid-template-columns:1fr 1fr;align-items:center;gap:22px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{padding:9px 5px;border-bottom:1px solid #c9d8df;text-align:left}
footer{margin-top:38px;border-top:1px solid #a9bdc7;padding-top:16px} @media(max-width:850px){.split{display:block}}
@media print{body{background:white;font-size:12pt}h2,nav{break-after:avoid}.sheet,.numbers,table{break-inside:avoid}img{max-height:60vh}}
</style></head><body><header>''']
    s.append('<b>OTFT　 /　'+escape(mode)+'　 /　NOFAB</b><h1>电路尺寸与叉指版图复核</h1></header>')
    s.append('<p>'+('本页使用虚构数据与演示规则。' if mode=="DEMO_ONLY" else '本页为本地输入的初审。')+
             '没有运行器件仿真，也没有通过制造签核。点击图可打开独立矢量文件。</p>')
    if g.exists():
        r=data(g/"readback.json")
        s.append('<h2>从 GDS 回读的结构</h2>')
        s.append(badges([("独立测试区",str(r["blocks"])),("物理沟道",str(r["fingers"])),
                         ("金属齿 / 其中共用",f'{r["metal_teeth"]} / {r["interior_shared_teeth"]}'),
                         ("探针盘 / 接触孔",f'{r["pads"]} / {r["vias"]}'),
                         ("匹配路径对",str(r["matched_paths"]))]))
        s.append(image("check/comb.svg","由相反两侧伸入的源漏指及栅条"))
        s.append('<p>优先按可用单位指宽划分大管。NF 条沟道需要 NF+1 根交替金属齿。W 为相邻齿的轴向重叠，L 为指侧净距。图中的重叠面积来自掩膜几何，电容仍需方块密度、边缘和实际介质校准。</p>')
        s.append(links("check",["combs.csv","teeth.csv","fingers.csv","drc.csv","readback.json"]))
        s.append(links("check/unit",["unit_NOFAB.gds","ports.csv","audit.json"]))
    if c.exists():
        t=data(c/"budget.json")
        s.append('<h2>六管静态预算</h2>')
        s.append(badges([("输入单支路",f'{t["current_input_each_nA"]:.4g} nA'),
                       ("含参考支路",f'{t["power_total_uW"]:.4g} µW'),
                       ("半电路总电容",f'{t["half_total_pF"]:.4g} pF'),
                       ("增益近似",f'{t["gain_dB_proxy"]:.3g} dB'),
                       ("高截止近似",f'{t["upper_Hz_proxy"]:.4g} Hz')]))
        how="差分两端跨接" if t["load"]["kind"]=="bridge" else "每侧对 VSS"
        s.append(f'<p>{how} {t["load"]["pF"]:g} pF。上表按单极点作初筛。UGF、CMRR、失配和稳定性均未验证。</p>')
        s.append('<div class="split">'+image("circuit/schematic.svg","六管差分对、二极管负载和电流镜")+
            '<div><table><thead><tr><th>管</th><th>D</th><th>G</th><th>S</th><th>NF × Wf / L　µm</th></tr></thead><tbody>')
        with (c/"devices.csv").open(encoding="utf-8",newline="") as f:
            for d in csv.DictReader(f):
                s.append("<tr>"+"".join("<td>"+escape(d[key])+"</td>" for key in ("device","D","G","S"))+
                   f'<td>{int(d["NF"])} × {float(d["Wf_um"]):g} / {float(d["L_um"]):g}</td></tr>')
        s.append('</tbody></table><p>BIAS 端接外部参考电流下拉。输出负载留在测试台。尺寸为名义有效值，m 均为 1。</p></div></div>')
        s.append(links("circuit",["devices.csv","operating_points.csv","budget.json","dut.inc","diff.cir.in","cm.cir.in"]))
    if g.exists():
        if (g/"differential.svg").exists():
            s.append('<h2>差分走线与各管位置</h2>'+image("check/differential.svg","六管差分单元实际布线"))
            s.append(links("check",["matched_paths.csv","coupling.csv","nets.csv","contacts.csv"]))
        else:
            s.append('<p>此配置仅生成裸电极测试结构。六管放大器需要经核实的跨层互连。</p>')
        s.append('<h2>探针与测试区</h2>'+image("check/overview.svg","总图及测试区索引"))
        s.append(links("check",["blocks.csv","pads.csv","centroid.csv","review.lyp"]))
        s.append(links("mask",["review.gds","contract.json"]))
    s.append('<footer>仅完成已列出的计算与结构检查。实际工艺、接触、互连、工作区和电气性能另行验证。'+links(".",["run.json","manifest.json"])+'</footer></body></html>')
    (out/"report.html").write_text("\n".join(s),encoding="utf-8")
