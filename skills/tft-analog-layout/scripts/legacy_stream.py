#!/usr/bin/env python3
"""Explicit legacy GDS compatibility profile from a known-good stream, not generic GDS repair."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

def sha(data):
    return hashlib.sha256(data).hexdigest()

def recs(data):
    off=0; result=[]
    while off+4<=len(data):
        length,kind,typ=struct.unpack_from(">HBB",data,off)
        if length<4 or length%2 or off+length>len(data):
            raise ValueError("invalid GDS record at "+str(off))
        result.append((off,length,kind,typ,data[off+4:off+length]))
        off+=length
        if kind==4:
            if length!=4 or typ!=0 or any(data[off:]):
                raise ValueError("invalid ENDLIB or nonzero tail")
            return result,off
    raise ValueError("missing ENDLIB")

def fix(source,source_sha,reference,reference_sha,out,block=2048):
    s=Path(source).read_bytes();ref=Path(reference).read_bytes()
    if sha(s)!=source_sha.lower() or sha(ref)!=reference_sha.lower():
        raise ValueError("source/reference hash mismatch")
    if block<4 or len(ref)%block:
        raise ValueError("reference does not match requested blocking")
    rs,end=recs(s);rr,rend=recs(ref)
    if rr[0][2:]!=(0,2,b"\x00\x03") or len(ref)==rend:
        raise ValueError("reference is not observed header-3 zero-padded legacy format")
    if rs[0][2:4]!=(0,2) or rs[0][1]!=6:
        raise ValueError("missing stream header")
    allowed={(x[2],x[3]) for x in rr}
    unknown={(x[2],x[3]) for x in rs}-allowed
    if unknown:raise ValueError(f"record types not witnessed in reference: {sorted(unknown)}")
    for x in rr:
        if x[2] in (1,5):
            if x[1]!=28 or any(not 0<=struct.unpack_from(">h",x[4],y)[0]<1900 for y in (0,12)):
                raise ValueError("reference does not use consistent legacy year offset")
    dst=bytearray(s[:end]);count=0
    dst[4:6]=rr[0][4]
    for i,n,t,k,d in rs:
        if t in (1,5):
            if n!=28 or k!=2:raise ValueError("unexpected date record")
            for j in (i+4,i+16):
                year=struct.unpack_from(">h",dst,j)[0]
                if year>=1900:
                    struct.pack_into(">h",dst,j,year-1900);count+=1
                elif year<0:raise ValueError("invalid year")
    dst.extend(b"\0"*((-len(dst))%block))
    result=bytes(dst);check,finish=recs(result)
    if len(check)!=len(rs) or finish!=end or len(result)%block:
        raise ValueError("invalid output blocking or record count")
    for a,b in zip(rs,check):
        if a[:4]!=b[:4]:raise ValueError("record identity changed")
        if a[2] in (1,5):
            if a[4][2:12]!=b[4][2:12] or a[4][14:24]!=b[4][14:24]:raise ValueError("non-year timestamp field changed")
        elif a[2]!=0 and a[4]!=b[4]:raise ValueError("non-header record changed")
    o=Path(out)
    if o.exists() or o.with_suffix(".json").exists():raise FileExistsError("use a new output version")
    o.parent.mkdir(parents=True,exist_ok=True)
    with o.open("xb") as f:f.write(result)
    if o.read_bytes()!=result:raise ValueError("output changed")
    report={"status":"COMPATIBILITY_CANDIDATE_NOFAB","source_sha256":sha(s),"reference_sha256":sha(ref),
            "source_bytes":len(s),"compat_bytes":len(result),"header_before":struct.unpack(">h",rs[0][4])[0],
            "header_after":3,"dates_updated":count,"endlib_offset":end-4,"zero_padding":len(result)-end,
            "records":len(rs),"non_metadata_records_byte_identical":True,"sha256":sha(result),
            "native_import":"PENDING_NATIVE_TEST"}
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path);p.add_argument("source_sha256")
    p.add_argument("reference",type=Path);p.add_argument("reference_sha256")
    p.add_argument("output",type=Path);p.add_argument("--block",type=int,default=2048)
    a=p.parse_args()
    try:
        r=fix(a.source,a.source_sha256,a.reference,a.reference_sha256,a.output,a.block)
        a.output.with_suffix(".json").write_text(json.dumps(r,indent=2)+"\n",encoding="utf-8")
        print(json.dumps(r,indent=2));return 0
    except (ValueError,OSError,struct.error) as e:print(json.dumps({"status":"HOLD","error":str(e)}));return 1
if __name__=="__main__":sys.exit(main())

