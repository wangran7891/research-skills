"""Original editable SVG drawing. All devices shown source-up, gate bubbles indicate p-channel."""
from xml.sax.saxutils import escape


def draw(path, mode):
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 700 550" width="700" height="550">',
             '<title>p-channel reference-biased differential pair</title>',
             '<rect width="700" height="550" fill="white"/>',
             '<g fill="none" stroke="black" stroke-width="2.5" stroke-linejoin="round">']

    def wire(data):
        lines.append(f'<path d="{data}"/>')

    def dot(x, y, r=4, port=False):
        lines.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{"white" if port else "black"}"/>')

    def tag(x, y, text, anchor="middle", size=21):
        lines.append(f'<text x="{x}" y="{y}" font-family="serif" font-size="{size}" '
                     f'text-anchor="{anchor}" stroke="none" fill="black">{escape(text)}</text>')

    def device(index, x, y, direction):
        # S at y-42, D at y+42, G at x+44*direction
        lines.append(f'<g id="M{index}"><g transform="translate({x} {y}) scale({direction} 1)">')
        wire('M0 -42 V-20 H13 V20 H0 V42 M13 -26 V26 M21 -22 V22 M33 0 H44')
        dot(27, 0, 6, True)
        lines.append('</g>')
        lines.append(f'<text x="{x-29*direction}" y="{y+5}" font-family="serif" font-size="23" '
                     'font-style="italic" text-anchor="middle" stroke="none" fill="black">'
                     f'M<tspan dy="5" font-size="16">{index}</tspan></text></g>')
    wire("M318 48 H572 M350 48 V68 M572 48 V68")
    tag(350, 34, "VDD")
    dot(350,48)
    device(5,350,110,1)
    device(6,572,110,-1)
    wire("M394 110 H528 M572 152 V166 H488 V110 M572 166 H635")
    dot(488,110)
    dot(572,166)
    dot(635,166,5,True)
    tag(626,151,"BIAS")
    wire("M350 152 V196 M200 196 H500 M200 196 V218 M500 196 V218")
    dot(350,196)
    tag(380,185,"TAIL",size=15)
    for x, sign, j, inp, out in [(200,-1,1,"INP","OUTM"),(500,1,2,"INM","OUTP")]:
        device(j,x,260,sign)
        device(j+2,x,407,sign)
        w = x+sign*44
        e = x+sign*110
        wire(f"M{w} 260 H{e} M{x} 302 V365 M{x} 333 H{e} M{x} 449 V478 M{w} 407 H{x+sign*61} V478")
        dot(e,260,5,True)
        dot(e,333,5,True)
        dot(x,333)
        dot(x,478)
        tag(e,245,inp)
        tag(e,318,out)
    wire("M139 478 H561")
    tag(350,504,"VSS")
    tag(350,535,mode+"   /   NOFAB      ·      D G S netlist      ·      external load omitted",size=15)
    lines.append("</g></svg>")
    path.write_text("\n".join(lines)+"\n", encoding="utf-8")
