"""Run public neutral synthetic profile regression, no private rule inputs."""
import argparse, json, copy
from pathlib import Path
from primitives import *
from process_profile import validate, Hold
from verify3 import verify
from stream import read, write
def savej(p,d): Path(p).write_text(json.dumps(d,indent=2),encoding="utf-8")
def run(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=False);pos={};neg={}
    for f in sorted((Path(__file__).parent/"profiles").glob("*.json")):
        p=validate(f);r=p["rules"];W=r["W_grid"];cap=(r["Wf_max"]//W)*W;folder=out/f.stem
        tasks=[tft("SINGLE",W,1,"D","G","S",p),tft("COMB",cap*4,4,"D","G","S",p),
               parallel("PAR",[device("M1","D","G","S",2*W),device("M2","D","G","S",2*W)],p),
               series("SER",[device("M1","J1","A","S",3*W),device("M2","J2","B","J1",W),device("M3","D","C","J2",2*W)],["S","J1","J2","D"],p),
               diff_pair("DIFF",2*W,"D1","D2","G1","G2","S",p),mirror("MIRROR",2*W,"REF","OUT","S",p),
               x_rail_panel("RAILS",{"VSS":"VSS","VLOGIC":"VLOGIC","VTUNE":"VTUNE"},W*20,p)]
        for i,z in enumerate(tasks):
            db=.001 if i%2==0 else 1
            g,c=z.save(folder,"klayout" if i%3==0 else "native",db)
            a=verify(g,c,"native");b=verify(g,c,"klayout")
            canon=lambda sh:sorted((v["layer"],tuple(v["box"])) for v in sh)
            pos[f.stem+"/"+z.name]=a["status"]==b["status"]=="PASS" and canon(read(g,p["layers"],"native",db)[1])==canon(read(g,p["layers"],"klayout",db)[1])==canon(z.sh)
            savej(folder/(z.name+".native.json"),a);savej(folder/(z.name+".klayout.json"),b)
        # Introduce an unrelated, un-gated same-layer narrow gap outside the original single cell.
        c=json.loads((folder/"SINGLE.json").read_text());_,sh=read(folder/"SINGLE.gds",p["layers"],"native",c["gds_dbu_um"])
        c["name"]="NEG_ORDINARY"; m=r["metal_width"]; s=r["metal_space"]; X=2000
        sh+=[{"layer":"SD","box":[X,0,X+2*m,3*m]},{"layer":"SD","box":[X+2*m+s-1,0,X+4*m+s-1,3*m]}]
        c["anchors"] += [dict(net="AUX1",layer="SD",point=[X+m,m],role="test"),dict(net="AUX2",layer="SD",point=[X+3*m+s-1,m],role="test")]
        g=folder/"NEG_ORDINARY.gds";js=folder/"NEG_ORDINARY.json";write(g,c["name"],sh,p["layers"],"native",c["gds_dbu_um"]);savej(js,c)
        a=verify(g,js,"native");b=verify(g,js,"klayout")
        neg[f.stem]=all(z["status"]=="FAIL" and any("ordinary_spacing:SD" in e for e in z["errors"]) for z in [a,b])
        savej(folder/"NEG_ORDINARY.native.json",a);savej(folder/"NEG_ORDINARY.klayout.json",b)
    savej(out/"summary.json",{"positive":pos,"negative":neg})
    print("positive",sum(pos.values()),len(pos),"negative",sum(neg.values()),len(neg))
    return all(pos.values()) and all(neg.values())
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--out",required=True);args=parser.parse_args();raise SystemExit(not run(args.out))
