"""Estimate TOTAL-pair RcW from same-bias differential resistance. No compact model fitting."""
import argparse
import csv
import json
import math
from pathlib import Path
from lookup import num, require

FIELDS="provenance lot sample direction temp_C W_um VSG_V VSD_low_V VSD_high_V L_um I_low_nA I_high_nA fixture_ohm".split()


def analyze(source):
    identity=None
    values=[]
    with source.open(encoding="utf-8-sig",newline="") as f:
        rows=csv.DictReader(f)
        require(rows.fieldnames==FIELDS,"unexpected TLM header")
        for row in rows:
            require(None not in row and None not in row.values(), "ragged TLM row")
            key=tuple(row[x] for x in FIELDS[:9])
            if identity is None:
                identity=key
            require(key==identity,"mixed TLM cohort, geometry, sweep or bias")
            require(key[0] in ("LOCAL_REVIEW","DEMO_ONLY") and all(key) and key[3] in ("F","R"),"TLM identity")
            num(key[4],"temperature")
            w=num(key[5],"width",True)
            vsg=num(key[6],"VSG",True)
            a,b=num(key[7],"low VSD"),num(key[8],"high VSD",True)
            require(0<=a<b and b<=0.1*vsg+1e-12,"use two points in a separately verified small-VSD region")
            l=num(row["L_um"],"measured length",True)
            low=num(row["I_low_nA"],"low I")
            high=num(row["I_high_nA"],"high I",True)
            ex=num(row["fixture_ohm"],"fixture")
            require(0<=low<high and ex>=0,"current or fixture sign")
            resistance=(b-a)*1e9/(high-low)-ex
            require(resistance>0,"fixture exceeds measured resistance")
            values.append((l,resistance*w*1e-7))
    require(len(values)>=4 and len(set(x for x,_ in values))==len(values),
            "need at least four distinct lengths, one row per length for one matched series")
    values.sort()
    def line(v):
        n=len(v)
        xm=sum(x for x,y in v)/n
        ym=sum(y for x,y in v)/n
        ss=sum((x-xm)**2 for x,y in v)
        slope=sum((x-xm)*(y-ym) for x,y in v)/ss
        return ym-slope*xm,slope,xm,ym,ss
    k,m,xm,ym,ss=line(values)
    n=len(values)
    residual=[y-k-m*x for x,y in values]
    std=math.sqrt(sum(r*r for r in residual)/(n-2))
    se=std*math.sqrt(1/n+xm*xm/ss)
    delta=[line(values[:j]+values[j+1:])[0] for j in range(n)]
    r2=1-sum(v*v for v in residual)/max(1e-30,sum((y-ym)**2 for x,y in values))
    flags=[]
    if m<=0 or k<=0 or min(delta)<=0:
        flags.append("non-positive slope, intercept or deletion estimate")
    if r2<.98 or se>.2*abs(k) or max(abs(i-k) for i in delta)>.25*abs(k):
        flags.append("unstable intercept or poor linearity by teaching thresholds")
    return dict(mode=identity[0],release="NOFAB",status="HOLD" if flags else "TLM_ESTIMATE_ONLY",
           issues=flags,n=n,external_width_um=w,VSG_V=vsg,VSD_window_V=[a,b],
           pair_RcW_kohm_cm=k,ols_standard_error_kohm_cm=se,Rsheet_ohm_sq=m*1e7,R2=r2,
           points=[dict(L_um=x,RW_kohm_cm=y,residual_kohm_cm=residual[j],
                 intercept_when_omitted_kohm_cm=delta[j]) for j,(x,y) in enumerate(values)],
           assumptions="External small-signal slope, fixture corrected, uniform sheet, consistent contact geometry, no automatic transfer to a circuit.")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    try:
        result=analyze(args.source)
        text=json.dumps(result,indent=2,allow_nan=False)
        if args.out:
            with args.out.open("x",encoding="utf-8") as output:
                output.write(text+"\n")
        print(text)
        return int(bool(result["issues"]))
    except (ValueError,TypeError,KeyError,ArithmeticError,OSError) as err:
        print("BLOCKED:",err)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
