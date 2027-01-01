#!/usr/bin/env python3
"""Neutral real-GDS positives and failure mutations for bank geometry screen."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys
import klayout.db as k

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from audit_bank_geometry import audit

L={"SD":[11,0],"G":[12,0],"U":[13,0],"DSU":[21,0],"GU":[22,0]}
# Artificial graph, not a characterized gate. Exact D/G/S connectivity and
# intended Y gaps are frozen only to make topology and port roles explicit.
ANCHORS=[
 ("M1.S","VLOGIC","SD",30,110),("M1.D","MID","SD",30,100),("M1.G","A","G",45,106),
 ("M2.S","MID","SD",30,94),("M2.D","Y","SD",30,78),("M2.G","B","G",46,88),
 ("M3.D","VLOGIC","SD",110,130),("M3.S","VTUNE","SD",110,158),("M3.G","C","G",126,144),
 ("M4.S","VSS","SD",84,62),("M4.D","Y","SD",84,80),("M4.G","D","G",96,72),
]
# Nonfunctional synthetic geometry uses common source/drain electrode MID.
SD=[
 ("VSS",(0,0,160,8)),("VLOGIC",(0,112,160,120)),("VTUNE",(0,172,160,180)),
 ("M1.S",(20,108,44,112)),("MID",(20,90,44,104)),("Y1",(20,72,44,86)),
 ("M3.D",(100,120,124,142)),("M3.S",(100,146,124,172)),
 ("M4.S",(74,8,92,70)),("Y2",(74,74,92,84)),("Y3",(20,76,92,80)),
]
G=[("A",(18,102,66,110)),("B",(4,84,48,92)),("C",(98,140,144,148)),("D",(72,68,116,76))]
U=[("A",(56,54,64,110)),("B",(6,54,14,92)),("Y",(25,54,33,80)),("D",(108,54,116,76)),("C",(134,54,142,148))]
CUTS=[
 ("GU","A",(58,104,60,106)),("GU","A",(61,104,63,106)),
 ("GU","B",(7,86,9,88)),("GU","B",(10,86,12,88)),
 ("DSU","Y",(26,74,28,76)),("DSU","Y",(29,74,31,76)),
 ("GU","D",(109,70,111,72)),("GU","D",(112,70,114,72)),
 ("GU","C",(135,142,137,144)),("GU","C",(138,142,140,144)),
]
def build(path, mode):
    l=k.Layout();l.dbu=1.0
    li={n:l.layer(*v) for n,v in L.items()}
    core=l.create_cell("CORE")
    def put(n,r):core.shapes(li[n]).insert(k.Box(*r))
    for n,r in SD:
        if n=="VLOGIC" and mode=="rail_gap":
            put("SD",(0,112,145,120));put("SD",(150,112,160,120))
        else:put("SD",r)
    for n,r in G:put("G",r)
    for n,r in U:
        if n=="A" and mode=="blocked_track":put("U",(56,17,64,110))
        else:put("U",r)
    for lay,n,r in CUTS:
        if n!="B" or mode!="missing_via":put("DSU" if mode in ("common_cut","ambiguous_cut") else lay,r)
    if mode=="ambiguous_cut":put("SD",(56,102,64,110))
    if mode=="local_leak":
        put("SD",(20,94,54,100))
        put("U",(46,48,54,100))
        put("DSU",(47,96,49,98));put("DSU",(50,96,52,98))
    if mode=="floating":
        put("U",(144,16,154,20))
    if mode=="witness_clearance":
        put("U",(0,47,160,51))
    if mode in ("witness","mirror"):
        put("U",(0,15,160,19));put("U",(0,27,160,31))
    top=l.create_cell("TOP")
    top.insert(k.CellInstArray(core.cell_index(),k.Trans()))
    if mode in ("mirror","seam_role","wrong_mirror"):
        top.insert(k.CellInstArray(core.cell_index(),k.Trans(0,True,0,4 if mode=="wrong_mirror" else 8)))
    l.write(str(path))


def contract(path, mode):
    spec={"cell":"TOP","gds_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"dbu_um":1.0,
          "layers":{n:L[n] for n in ("SD","G","U")},
          "vias":[{"name":"DSU","layer":L["DSU"],"enclosure":1,"allowed_pairs":[["SD","U"]]},
                  {"name":"GU","layer":L["GU"],"enclosure":1,"allowed_pairs":[["G","U"]]}],
          "rows":[],"anchors":[],"seams":[]}
    if mode in ("common_cut","ambiguous_cut"):
        spec["vias"]=[{"name":"COMMON_CUT","layer":L["DSU"],"enclosure":1,"allowed_pairs":[["SD","U"],["G","U"]]}]
    def row(rn,mirror):
        def flip(r): return [r[0],8-r[3],r[2],8-r[1]] if mirror else list(r)
        def net(n): return "SHARED_VSS" if n=="VSS" and mode!="seam_role" else rn+"/"+n
        r={"name":rn,"bbox":flip((0,0,160,180)),"expected_rail_count":3,"facing_rail":"VSS",
           "rails":[{"name":n,"net":net(n),"layer":"SD","box":flip(x)} for n,x in SD[:3]],
           "expected_signals":[x[0] for x in U],
           "signals":[{"name":n,"net":net(n),"layer":"U","box":flip((x[0],54,x[2],58))} for n,x in U],
           "internal_nets":[net("MID")],
           "bank":{"side":"below" if mirror else "above","box":flip((0,12,160,60)),"u_spacing":4,"foreign_via_clearance":4,
                   "internal_forbidden_layers":["U"],"min_free_tracks":1 if mode in ("witness","mirror") else 3,
                   "tracks":[{"name":"T"+str(i),"y_bottom":flip((0,y,160,y+4))[1],"width":4} for i,y in enumerate((15,27,39,51))]}}
        if mode=="witness_clearance":
            r["bank"]["min_free_tracks"]=0
            r["bank"]["tracks"][-1]["y_bottom"]=47
            r["witnesses"]=[{"name":"W3","net":net("W3"),"layer":"U","box":[0,47,160,51]}]
        if mode in ("witness","mirror"):
            r["witnesses"]=[{"name":"W"+str(i),"net":net("W"+str(i)),"layer":"U","box":flip((0,y,160,y+4))} for i,y in enumerate((15,27))]
        if mode=="wrong_port":
            # Actual same-net A metal; an electrically valid access but wrong side.
            r["signals"][0]["box"]=[56,94,64,98]
        for name,n,layer,x,y in ANCHORS:
            spec["anchors"].append({"name":rn+"/"+name,"row":rn,"net":net(n),"layer":layer,"point":[x,8-y-1 if mirror else y]})
        spec["rows"].append(r)
    row("R0",False)
    if mode in ("mirror","seam_role","wrong_mirror"):
        row("R1",True)
        spec["seams"]=[{"rows":["R0","R1"],"rails":["VSS","VSS"]}]
    if mode=="stale_hash":spec["gds_sha256"]="0"*64
    return spec


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    cases={
        "base":None,"witness":None,"mirror":None,"common_cut":None,
        "ambiguous_cut":"UNENCLOSED_OR_AMBIGUOUS_CUT",
        "local_leak":"INTERNAL_NET_OCCUPIES_EXTERNAL_BANK",
        "rail_gap":"MISSING_OR_SPLIT_ACCESS",
        "blocked_track":"INSUFFICIENT_FOREIGN_THROUGH_TRACKS",
        "floating":"UNSEEDED_OR_SHORTED_COMPONENT",
        "witness_clearance":"WITNESS_FOREIGN_U_CLEARANCE",
        "missing_via":"OPEN_SOURCE_NET",
        "wrong_port":"PORT_OUTSIDE_FACING_BANK",
        "seam_role":"SEAM_RAIL_NOT_SHARED_SAME_NET",
        "wrong_mirror":"MISSING_OR_SPLIT_ACCESS",
        "stale_hash":"GDS_HASH_MISMATCH",
    }
    records=[]
    for mode,expected in cases.items():
        d=a.out/mode;d.mkdir()
        g=d/"layout.gds";build(g,mode)
        c=contract(g,mode)
        (d/"contract.json").write_text(json.dumps(c,indent=2))
        r=audit(g,c)
        (d/"report.json").write_text(json.dumps(r,indent=2))
        found={i["type"] for i in r["issues"]}
        passed=(r["status"]=="PASS_BANK_SCREEN" if expected is None else r["status"]=="HOLD" and expected in found)
        records.append({"case":mode,"expected_issue":expected,"status":r["status"],"actual_issues":sorted(found),"test_pass":passed,
                        "components":r.get("actual_conductor_components"),"cuts":r.get("physical_cuts"),
                        "rows":{k:{q:v[q] for q in ("free_tracks","actual_witnesses")} for k,v in r.get("rows",{}).items()}})
    out={"tests":len(records),"passed":sum(x["test_pass"] for x in records),"records":records,
         "scope":"actual saved synthetic GDS; positive and negative acceptance tests; not foundry/electrical verification"}
    (a.out/"regression.json").write_text(json.dumps(out,indent=2))
    print(json.dumps(out,indent=2))
    return int(out["passed"]!=out["tests"])
if __name__=="__main__":raise SystemExit(main())


