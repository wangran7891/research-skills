"""Static, portable SVG and layer palette from reopened stream. No labels on masks."""
from xml.sax.saxutils import escape
import klayout.db as K


COLORS = {"G":"#326dab","SD":"#da8123","U":"#218470","VG":"#13192e","VS":"#603bb0","FV":"#ffffff"}
DARK = "#152f43"


class Page:
    def __init__(self,title,sub,mode,height):
        self.contents = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1380" height="{height}" viewBox="0 0 1380 {height}">',
                 '<rect width="100%" height="100%" fill="#ffffff"/>']
        self.text(45,55,title,33,bold=True)
        self.text(45,87,sub,17,"#526673")
        self.text(1335,51,mode+"  /  NOFAB",19,"#99492a","end",True)

    def text(self,x,y,v,sz,color=DARK,anchor="start",bold=False):
        self.contents.append(f'<text x="{x:.3f}" y="{y:.3f}" font-size="{sz}" font-family="Arial, sans-serif" '
            f'text-anchor="{anchor}" fill="{color}" font-weight="{700 if bold else 400}">{escape(str(v))}</text>')

    def rect(self,x,y,w,h,fill,edge="none",weight=1):
        self.contents.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" '
                             f'fill="{fill}" stroke="{edge}" stroke-width="{weight}"/>')

    def line(self,x,y,a,b,col=DARK,width=1.2,dash=None):
        attrs=f' stroke-dasharray="{dash}"' if dash else ''
        self.contents.append(f'<path d="M{x:.3f} {y:.3f} L{a:.3f} {b:.3f}" stroke="{col}" stroke-width="{width}" fill="none"{attrs}/>')

    def paint(self,r,cell,xy):
        for tag,col in COLORS.items():
            reg = K.Region(cell.begin_shapes_rec(r.layers[tag])).merged()
            for p in reg.each():
                s=""
                for coords in [p.each_point_hull()]+[p.each_point_hole(h) for h in range(p.holes())]:
                    s += "M"+" L".join("%.3f %.3f"%xy(r.um(pt.x),r.um(pt.y)) for pt in coords)+" Z "
                stroke=col if tag!="FV" else "#1c6256"
                opacity={"G":.78,"SD":.80,"FV":.68}.get(tag,.95)
                self.contents.append(f'<path d="{s}" fill="{col}" fill-opacity="{opacity}" '
                                  f'stroke="{stroke}" stroke-width=".65" fill-rule="evenodd"/>')

    def end(self,path,y):
        for j,(tag,col) in enumerate(COLORS.items()):
            x=45+j*121
            self.rect(x,y-15,20,16,col,"#406267",.6)
            self.text(x+28,y-1,tag,15)
        self.text(1335,y,"False colors and text are for inspection only.",15,"#526673","end")
        path.write_text("\n".join(self.contents)+"\n</svg>\n",encoding="utf-8")


def export(r,out):
    mode=r.p["mode"]
    die=r.p["die"]
    w,h=die["width_um"],die["height_um"]
    scale=min(900/w,780/h)
    page=Page("OTFT   /   Layout review","One top cell   ·   Read back from the GDS   ·   dimensions in µm", mode,992)
    def xy(x,y):
        return (46+x*scale,118+(h-y)*scale)
    page.rect(46,118,w*scale,h*scale,"#f2f7fa","#6d8495",1)
    border=r.p["rules"]["edge_keepout_um"]*scale
    page.rect(46+border,118+border,w*scale-2*border,h*scale-2*border,"#ffffff","#b5c7d3",1)
    page.paint(r,r.top,xy)
    page.text(982,145,"Probe map",23,bold=True)
    page.text(982,173,"Labels are keyed to blocks.csv.",16,"#526673")
    for j,rec in enumerate(r.blocks):
        bx,by,ex,ey=rec["bbox_local_um"]
        a,b=rec["origin_um"]
        x,y=xy(a+bx,b+ey)
        page.text(x,y-3,f"{j+1:02d}",12,DARK,bold=True)
        if j<20:
            page.text(982,207+j*26,f"{j+1:02d}",16,"#637e8f")
            page.text(1027,207+j*26,rec["cell"],16,DARK,bold=True)
    if len(r.blocks)>20:
        page.text(982,734,"More sites in blocks.csv",16)
    for n,t in enumerate([f"{len(r.pads)} pads  /  {len(r.contacts)} vias",
                           f"{len(r.fingers)} physical channels",
                           f"Die   {w:g} × {h:g} µm",
                           f"DBU   {r.dbu:g} µm"]):
        page.text(982,780+n*29,t,18)
    if h*scale<515:
        for index,(site,title) in enumerate([("SINGLE_TEST","Single device"),("CC_FOUR_DRAINS","Four-drain pair"),("MIM_REVIEW","Overlap capacitor")]):
            c=r.ly.cell(site)
            box=c.bbox()
            k=min(250/r.um(box.width()),186/r.um(box.height()))
            px=192+302*index
            page.rect(px-146,655,286,240,"#f3f7fa")
            page.text(px,687,title,18,DARK,"middle",True)
            def zoom(x,y):
                return (px+k*(x-r.um(box.center().x)),790-k*(y-r.um(box.center().y)))
            page.paint(r,c,zoom)
            for pad in [u for u in r.pads if u["cell"]==site]:
                x,y=zoom(pad["x_local_um"],pad["y_local_um"])
                page.text(x,y+4,pad["net"],11,DARK,"middle",True)
    page.end(out/"overview.svg",955)
    comb_detail(r,out)
    if r.upper:
        cell=r.ly.cell("DIODE_DIFF6")
        box=cell.bbox()
        sc=min(1190/r.um(box.width()),774/r.um(box.height()))
        def detail(x,y):
            return (690+sc*(x-r.um(box.center().x)),518-sc*(y-r.um(box.center().y)))
        p=Page("Reference-biased p-channel pair","Gates in blue   ·   source and drain in amber   ·   upper contacts in green",mode,1010)
        p.paint(r,cell,detail)
        for pad in [u for u in r.pads if u["cell"]==cell.name]:
            x,y=detail(pad["x_local_um"],pad["y_local_um"])
            p.text(x,y+5,pad["net"],14,DARK,"middle",True)
        rec=next(t for t in r.contract["blocks"] if t["cell"]==cell.name)
        for t in rec["devices"]:
            x,y=detail(t["x_um"],t["y_um"])
            sign=-1 if t["name"] in ("M1","M3","M5") else 1
            anchor="start" if sign==1 else "end"
            offset=-(r.p["geometry"]["pad_um"]/2+16)*sc
            outer=690+sign*min(438,sc*r.um(box.width())/2+48)
            tx=outer+sign*17
            b=r.ly.cell(t["master"]).bbox()
            p.line(outer,y+offset,x+sign*(sc*r.um(b.height())/2+8),y+offset,"#7795a8",1.1,"4 4")
            p.text(tx,y+5+offset,t["name"],22,DARK,anchor,True)
            p.text(tx,y+28+offset,f'{t["NF"]} × {t["Wf_um"]:g} / {t["L_um"]:g} µm',16,"#3a617c",anchor)
        p.end(out/"differential.svg",974)
    text=['<?xml version="1.0" encoding="utf-8"?>','<layer-properties>']
    for j,(role,clr) in enumerate(COLORS.items()):
        a,b=r.p["layers"][role]
        text.append(f'<properties><frame-color>{clr if role!="FV" else "#69988e"}</frame-color>'
          f'<fill-color>{clr}</fill-color><dither-pattern>I{j+1}</dither-pattern>'
          f'<visible>true</visible><name>{role} ({a}/{b})</name><source>{a}/{b}@1</source></properties>')
    text.append('</layer-properties>')
    (out/"review.lyp").write_text('\n'.join(text)+'\n',encoding='utf-8')


def comb_detail(r,out):
    """Render the actual nested test structure; a separate inset explains one measured gap."""
    site="SINGLE_TEST"
    cell=r.ly.cell(site)
    box=cell.bbox()
    k=min(772/r.um(box.width()),690/r.um(box.height()))
    def xy(x,y):
        return (427+k*(x-r.um(box.center().x)),497-k*(y-r.um(box.center().y)))
    v=next(u for u in r.combs if u["cell"]==site)
    fingers=[u for u in r.fingers if u["cell"]==site]
    teeth=[u for u in r.teeth if u["cell"]==site]
    a=fingers[0]
    p=Page("OTFT   /   Shared source and drain teeth",
        "Independent GDS readback   ·   One device, one gate net   ·   All dimensions in µm",r.p["mode"],963)
    p.paint(r,cell,xy)
    for pad in [u for u in r.pads if u["cell"]==site]:
        x,y=xy(pad["x_local_um"],pad["y_local_um"])
        p.text(x,y+7,pad["net"],21,DARK,"middle",True)
    for t in teeth:
        x,y=xy(0,t["y_um"])
        if k*t["width_um"]>15:
            p.text(x,y+5,t["terminal"],min(16,int(.69*k*t["width_um"])),DARK,"middle",True)
    p.line(842,131,842,875,"#b7cbd5",1)
    p.text(877,154,"One channel",24,bold=True)
    p.text(877,183,"Plan view of two adjacent metal teeth",16,"#556e7c")
    p.text(877,205,"Dimension key   ·   not to scale",15,"#556e7c")
    x1,x2=976,1238
    # S/D contacts, gate underlap and dimension markers are diagrammatic here only.
    p.rect(x1-16,302,x2-x1+32,64,"#5688bd")
    p.rect(876,266,x2-876,52,"#e59a49")
    p.rect(x1,350,1335-x1,52,"#e59a49")
    p.text(899,299,"D",20,bold=True)
    p.text(1294,383,"S",20,bold=True)
    p.text(1106,340,"G",17,"white","middle",True)
    for xx,stop in [(x1,352),(x2,268)]:
        p.line(xx,244,xx,stop,"#173a4b",1.2,"4 3")
        p.line(xx,240,xx,258)
    p.line(x1,249,x2,249)
    p.text(1107,240,"W drawn",17,DARK,"middle",True)
    p.line(1264,318,1264,350)
    p.line(x2,318,1271,318)
    p.line(x2,350,1271,350)
    p.text(1276,341,"L",18,bold=True)
    p.text(877,464,"Measured from masks",23,bold=True)
    rows=[
        ("Channels  /  teeth  /  shared",f'{v["channels"]}  /  {v["metal_teeth"]}  /  {v["shared_teeth"]}'),
        ("Order, top to bottom",v["sequence"]),("Drawn W  /  L",f'{a["Wdraw_um"]:g}  /  {a["Ldraw_um"]:g}'),
        ("Nominal W per gap  /  L",f'{a["Wnom_um"]:g}  /  {a["Lnom_um"]:g}'),
        ("Total nominal W",f'{v["Wtotal_nom_um"]:g}'),
        ("L bounds",f'{a["Lmin_um"]:g} – {a["Lmax_um"]:g}'),
        ("Gate overlap at gaps",f'{v["overlap_channel_edges_um2"]:g} µm²'),
        ("Other gate overlap",f'{v["additional_intrinsic_um2"]:g} µm²')]
    for idx,(label,value) in enumerate(rows):
        y=504+idx*39
        p.text(878,y,label,17,"#4c6274")
        p.text(1335,y,value,16 if len(value.strip().replace(" ",""))<13 else 13,DARK,"end",True)
        p.line(877,y+12,1335,y+12,"#d0dfe6",.85)
    p.text(877,840,"Each interior tooth serves two channels." if v["channels"]>1 else "One channel uses two metal teeth.",17,bold=True)
    p.text(877,865,"Geometric overlap does not measure capacitance.",16,"#526673")
    p.end(out/"comb.svg",925)
