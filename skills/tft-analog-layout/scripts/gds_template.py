#!/usr/bin/env python3
"""Extract reusable GDS cell trees or assemble/derive a local template. Not DRC or signoff."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import struct
import sys

import klayout.db as K

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def open_verified(path, expected):
    p=Path(path)
    if not p.is_file() or not re.fullmatch(r"[0-9a-fA-F]{64}",expected) or sha(p)!=expected.lower():
        raise ValueError("source hash mismatch or missing source")
    lay=K.Layout()
    lay.read(str(p))
    return lay

def keys(l):
    return {(l.get_info(i).layer,l.get_info(i).datatype):i for i in l.layer_indexes()}

def reg(cell, idx, deep=False):
    if idx is None: return K.Region()
    return K.Region(cell.begin_shapes_rec(idx) if deep else cell.shapes(idx)).merged()

def texts(c, idx):
    if idx is None: return []
    return sorted(s.text.to_s() for s in c.shapes(idx).each() if s.is_text())

def insts(l,c):
    return sorted((l.cell(i.cell_index).name,str(t)) for i in c.each_inst() for t in i.cell_inst.each_cplx_trans())

def subtree(l,names):
    keep=set()
    for name in names:
        c=l.cell(name)
        if c is None: raise ValueError(f"unknown source cell {name}")
        keep.add(c.cell_index())
        keep.update(c.called_cells())
    return keep

def retain(l, top_names):
    keep=subtree(l,top_names)
    discard=[c.cell_index() for c in l.each_cell() if c.cell_index() not in keep]
    if discard: l.delete_cells(discard)
    return keep

def verify_cells(src,dst,names):
    if abs(src.dbu-dst.dbu)>1e-12: raise ValueError("DBU changed")
    a,b=keys(src),keys(dst)
    checked=0
    for n in names:
        c,d=src.cell(n),dst.cell(n)
        if c is None or d is None or insts(src,c)!=insts(dst,d):
            raise ValueError(f"hierarchy changed {n}")
        for pair in a.keys()|b.keys():
            if not (reg(c,a.get(pair)) ^ reg(d,b.get(pair))).is_empty():
                raise ValueError(f"polygon XOR nonzero {n} layer {pair}")
            if texts(c,a.get(pair))!=texts(d,b.get(pair)): raise ValueError(f"native text changed {n} layer {pair}")
            checked+=1
    return checked

def trim_zeros(p):
    # Normalize the stream only; an older native importer may require block padding.
    # See legacy_stream.py and the actual native reference; do not infer compatibility.
    # Parse records, remove only trailing zero padding after a valid ENDLIB.
    data=p.read_bytes(); pos=0
    while pos+4<=len(data):
        length,kind,dt=struct.unpack_from(">HBB",data,pos)
        if length<4 or length%2 or pos+length>len(data):
            raise ValueError("invalid GDS record before ENDLIB")
        pos+=length
        if kind==4 and dt==0 and length==4:
            if any(data[pos:]): raise ValueError("nonzero data after ENDLIB")
            if pos<len(data): p.write_bytes(data[:pos])
            return
    raise ValueError("missing ENDLIB")

def reserve_output(path):
    p=Path(path)
    if p.suffix.lower()!=".gds": raise ValueError("output must be GDS")
    if p.exists() or p.with_suffix(".json").exists() or p.with_name(p.stem+".tmp.gds").exists():
        raise FileExistsError("existing output, use a new version")
    p.parent.mkdir(parents=True,exist_ok=True)
    return p

def export(l,source,names,out,expected_tops,metadata):
    p=reserve_output(out); tmp=p.with_name(p.stem+".tmp.gds")
    l.write(str(tmp)); trim_zeros(tmp)
    d=K.Layout();d.read(str(tmp))
    if set(c.name for c in d.top_cells())!=set(expected_tops):
        raise ValueError("unexpected top cell inventory")
    checked=verify_cells(l,d,[c.name for c in l.each_cell()])
    # Separately compare every retained source cell to the unchanged original layout.
    original_checked=verify_cells(source,d,names)
    result={"scope":"source geometry/hierarchy, not process DRC, LVS or PEX","status":"REVIEW_NOFAB",
            "output_sha256":sha(tmp),"dbu_um":d.dbu,"top_cells":sorted(expected_tops),"cells":d.cells(),
            "retained_source_comparisons":original_checked,"readback_comparisons":checked,**metadata}
    with p.open("xb") as f:f.write(tmp.read_bytes())
    if sha(p)!=result["output_sha256"]: raise ValueError("write hash mismatch")
    p.with_suffix(".json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    # Temporary file created in this call; remove only that file.
    tmp.unlink()
    return result

def extract(path,digest,roots,out):
    if not roots or len(set(roots))!=len(roots): raise ValueError("need distinct roots")
    src=open_verified(path,digest); l=open_verified(path,digest)
    names=[src.cell(i).name for i in subtree(src,roots)]
    retain(l,roots)
    return export(l,src,names,out,[c.name for c in l.top_cells()],{"operation":"extract","source_sha256":digest.lower(),"source_roots":roots})

def grid(v,dbu):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v): raise ValueError("invalid coordinate")
    q=round(v/dbu)
    if abs(q*dbu-v)>1e-8: raise ValueError("placement off DBU grid")
    return q

def assemble(path,digest,config,out):
    src=open_verified(path,digest); l=open_verified(path,digest)
    top=config["top"]
    if not isinstance(top,str) or not top or l.cell(top) is not None: raise ValueError("top name exists or invalid")
    placements=config["placements"]
    if not placements: raise ValueError("no placements")
    names=[x["cell"] for x in placements]
    keep_names=[src.cell(i).name for i in subtree(src,names)]
    root=l.create_cell(top)
    marks=set()
    for p in placements:
        name=p["cell"]
        a=p["angle_deg"]; m=p["mirror"]
        if isinstance(a,bool) or a not in (0,90,180,270) or not isinstance(m,bool): raise ValueError("only orthogonal explicit rotations/mirror supported")
        x,y=(grid(v,l.dbu) for v in p["xy_um"])
        ident=(name,a,m,x,y)
        if ident in marks: raise ValueError("duplicate placement")
        marks.add(ident)
        root.insert(K.CellInstArray(l.cell(name).cell_index(),K.ICplxTrans(1,a,m,x,y)))
    retain(l,[top])
    # No electrical assumption: reject unintended positive same-layer overlap between separate components.
    placed=[]
    for i in root.each_inst():
        placed.append((l.cell(i.cell_index).name,i))
    overlap=[]
    for j,(n,i) in enumerate(placed):
        c=l.cell(i.cell_index)
        for z,t in placed[:j]:
            d=l.cell(t.cell_index)
            for pair,li in keys(l).items():
                a=reg(c,li,True).transformed(i.cplx_trans)
                b=reg(d,li,True).transformed(t.cplx_trans)
                if not (a & b).is_empty(): overlap.append({"a":n,"b":z,"layer":pair})
    if overlap: raise ValueError("positive overlap between distinct placements: "+str(overlap[:12]))
    return export(l,src,keep_names,out,[top],{"operation":"assemble","source_sha256":digest.lower(),"placements":placements,
                      "inter_component_positive_same_layer_overlap":"none; touching and other rules not checked"})

def derive(path,digest,out):
    l=open_verified(path,digest)
    if len(l.top_cells())!=1: raise ValueError("choose a single-top base template, not a multi-root library")
    p=reserve_output(out)
    with p.open("xb") as f:
        with Path(path).open("rb") as src: shutil.copyfileobj(src,f)
    if sha(p)!=digest.lower(): raise ValueError("base changed during copy")
    d=K.Layout();d.read(str(p))
    n=[c.name for c in l.each_cell()]
    checked=verify_cells(l,d,n)
    result={"scope":"byte-exact new editable base copy; no circuit added, no signoff","status":"REVIEW_NOFAB",
            "operation":"derive","base_sha256":digest.lower(),"output_sha256":sha(p),
            "top_cells":[c.name for c in d.top_cells()],"readback_comparisons":checked}
    p.with_suffix(".json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    return result

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="mode",required=True)
    for mode in ("extract","assemble","derive"):
        p=sub.add_parser(mode)
        p.add_argument("source",type=Path)
        p.add_argument("sha256")
        p.add_argument("out",type=Path)
        if mode=="extract":p.add_argument("--cell",action="append",required=True)
        if mode=="assemble":p.add_argument("--config",type=Path,required=True)
    a=ap.parse_args()
    try:
        if a.mode=="extract":r=extract(a.source,a.sha256,a.cell,a.out)
        elif a.mode=="assemble":r=assemble(a.source,a.sha256,json.loads(a.config.read_text(encoding="utf-8-sig")),a.out)
        else:r=derive(a.source,a.sha256,a.out)
        print(json.dumps(r,indent=2))
        return 0
    except (ValueError,OSError,RuntimeError,KeyError,TypeError) as e:
        print(json.dumps({"status":"HOLD","error":str(e)}))
        return 1

if __name__=="__main__":sys.exit(main())

