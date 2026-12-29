"""Reduce paired AC responses already normalized to 1 V differential or common excitation. No simulator."""
import argparse
import csv
import json
import math
from pathlib import Path
from lookup import require,num

FIELDS="provenance case_id load_kind load_pF freq_Hz d_outp_re d_outp_im d_outm_re d_outm_im c_outp_re c_outp_im c_outm_re c_outm_im".split()


def compute(path,reference,power_uw,floor):
    ref=num(reference,"reference Hz",True)
    watts=num(power_uw,"total static power uW",True)*1e-6
    floor=num(floor,"conversion gain floor",True)
    series=[]
    key=None
    with path.open(encoding="utf-8-sig",newline="") as f:
        table=csv.DictReader(f)
        require(table.fieldnames==FIELDS,"unexpected paired AC header")
        for row in table:
            require(None not in row and None not in row.values(),"ragged AC row")
            identity=tuple(row[k] for k in FIELDS[:4])
            if key is None:
                key=identity
            require(identity==key and all(key),"mixed AC conditions")
            require(key[0] in ("DEMO_ONLY","LOCAL_SIMULATION","LOCAL_MEASUREMENT") and
                    key[2] in ("bridge","per_side"),"unclassified data or load")
            cap=num(key[3],"load pF",True)
            freq=num(row["freq_Hz"],"frequency",True)
            require(not series or freq>series[-1][0],"frequencies must increase")
            a,b,c,d=[complex(num(row[k+"_re"],k),num(row[k+"_im"],k))
                     for k in ("d_outp","d_outm","c_outp","c_outm")]
            add,acc,acd,adc=a-b,(c+d)/2,c-d,(a+b)/2
            require(all(math.isfinite(abs(x)) for x in (add,acc,acd,adc)) and abs(add)>0,
                    "invalid response or true null, split the band")
            series.append((freq,20*math.log10(abs(add)),add,acc,acd,adc))
    j=next((i for i,v in enumerate(series) if math.isclose(v[0],ref,rel_tol=1e-10)),None)
    require(j is not None and 0<j<len(series)-1,"an interior measured reference sample is required")
    f0,db,add,acc,acd,adc=series[j]
    def crossings(level,down):
        x=[]
        for p,q in zip(series,series[1:]):
            if (p[1]>level>=q[1]) if down else (p[1]<=level<q[1]):
                frac=(level-p[1])/(q[1]-p[1])
                x.append(p[0]*(q[0]/p[0])**frac)
        return x
    half=db-10*math.log10(2)
    highs=[v for v in crossings(half,True) if v>ref]
    lows=[v for v in crossings(half,False) if v<ref]
    ug=[v for v in crossings(0,True)]
    fh=min(highs) if highs else None
    fl=max(lows) if lows else None
    return dict(provenance=key[0],release="NOFAB",load_kind=key[2],load_pF=cap,
            reference_Hz=f0,power_W=watts,reference_gain_dB=db,reference_gain_V_V=abs(add),
            abs_Acc=abs(acc),abs_Acd=abs(acd),abs_Adc=abs(adc),floor_V_V=floor,
            CMRR_dB=20*math.log10(abs(add)/max(abs(acd),floor)),
            CMRR_interpretation="lower bound only" if abs(acd)<=floor else "ratio at reference",
            fL_Hz=fl,fH_Hz=fh,falling_unity_crossings_Hz=ug,
            UGF_Hz=ug[0] if len(ug)==1 and db>0 and ug[0]>ref else None,
            Av_times_fH_per_W_Hz_W=abs(add)*fh/watts if fh else None,
            peak_above_reference_dB=max(v[1] for v in series)-db,
            half_power_falling_Hz=crossings(half,True),half_power_rising_Hz=crossings(half,False),
            method="Nearest half-power edges around declared reference. dB linear against log frequency. Null denotes unresolved.",
            limitations="Inspect ripple, extra bands and all unity crossings. No phase margin or closed-loop stability inference.")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("ac",type=Path)
    for key in ("reference-Hz","power-uW","floor"):
        p.add_argument("--"+key,type=float,required=True)
    p.add_argument("--out",type=Path)
    a=p.parse_args()
    try:
        q=compute(a.ac,a.reference_Hz,a.power_uW,a.floor)
        s=json.dumps(q,indent=2,allow_nan=False)
        if a.out:
            with a.out.open("x",encoding="utf-8") as f:
                f.write(s+"\n")
        print(s)
        return 0
    except (TypeError,KeyError,ValueError,ArithmeticError,OSError) as exc:
        print("BLOCKED:",exc)
        return 2


if __name__=="__main__":
    raise SystemExit(main())
