"""Input contracts shared by the emitter and the independent geometry reader."""
import csv
import hashlib
import json
import math
from pathlib import Path


def require(test, msg):
    if not test:
        raise ValueError(msg)


def number(x, name, positive=True):
    if isinstance(x, bool) or x is None:
        raise ValueError("missing " + name)
    value = float(x)
    require(math.isfinite(value) and (value > 0 or (not positive and value >= 0)), "invalid " + name)
    return value


def read(path):
    def get(pairs):
        result = {}
        for k, v in pairs:
            require(k not in result, "duplicate field " + k)
            result[k] = v
        return result
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=get)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dump(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, allow_nan=False, ensure_ascii=False)
        f.write("\n")


def table(path, rows, fields=None):
    with path.open("x", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, fields or list(rows[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def load_process(path):
    p = read(path)
    require(p["schema"] == 1 and p["mode"] in ("DEMO_ONLY","LOCAL_REVIEW") and p["reference"],
            "supply a documented process, blank template is blocked")
    require(p["polarity"]=="p" and p["device"]=="interdigitated_sd_gap", "unsupported device stack")
    # The demo is explicitly labelled. Local profiles must independently bind family and layers.
    demo=p["mode"]=="DEMO_ONLY"
    require(p.get("technology","OTFT" if demo else None)=="OTFT"
            and p.get("requires_active",False if demo else None) is False
            and p.get("requires_esl",False if demo else None) is False,
            "only a confirmed separate-active-free and ESL-free p-OTFT stack is supported")
    ref=p["reference"]
    require(isinstance(ref,str) and ref.strip() and "igzo" not in ref.casefold(),
            "a compatible OTFT process reference is required")
    if not demo:
        require(ref.strip().casefold() not in ("unknown","none","demo","demo_only","invented teaching geometry"),
                "identify the real private rule edition, do not relabel teaching data")
        number(p["rules"]["min_cap_guard_um"],"minimum capacitor plate guard",False)
    require(1e-5 <= number(p["dbu_um"],"DBU") <= 0.1, "DBU outside supported range")
    layers = p["layers"]
    require(set(layers)=={"SD","G","U","VS","VG","FV"}, "unexpected layer roles")
    for tag, v in layers.items():
        require(isinstance(v, list) and len(v)==2 and all(type(i) is int and 0<=i<=32767 for i in v),
                "layer/datatype for "+tag)
    require(len(set(map(tuple,layers.values())))==len(layers), "ambiguous layer/datatype")
    s = p["stack"]
    require(s["pad_mode"] in {"upper","bare"} and type(s["open_fv"]) is bool,
            "use upper or bare pad and explicit FV choice")
    require(s["links"] == {"VG":["G","U"],"VS":["SD","U"]} and s["fv_is_opening"] is True,
            "unsupported via roles or FV semantics")
    r, g, e, t = p["rules"], p["geometry"], p["etch"], p["test"]
    for f in ["min_width_um","min_space_um"]:
        for n in ["G","SD","U"]:
            number(r[f][n], f+" "+n)
    for f in ["edge_recession_um","edge_growth_um"]:
        for n in ["G","SD","U"]:
            number(e[f][n], f+" "+n, False)
    for n in ["sd_inset_nom_um","cut_growth_um","cut_recession_um","overlay_um"]:
        number(e[n], n, False)
    require(e["sd_inset_nom_um"]<=e["edge_recession_um"]["SD"], "nominal etch outside worst envelope")
    for n in ["min_gate_extension_um","min_gate_overlap_um","min_contact_depth_um","min_channel_um",
              "min_cut_um","min_cut_space_um","min_enclosure_um","min_pad_opening_um",
              "min_pad_space_um","edge_keepout_um"]:
        number(r[n], n)
    for n in ["metal_tooth_um","gate_extension_um","gate_overlap_um","gate_end_clear_um","max_finger_um","gate_wire_um",
              "signal_wire_um","return_wire_um","bus_offset_um","cut_um","landing_um",
              "pad_um","opening_um","pad_approach_um"]:
        number(g[n], n)
    for n in ["width_um","height_um","gap_um"]:
        x = number(p["die"][n], n)
        require(x/p["dbu_um"] < 1.0e9, "die coordinate range")
    for n in ["one_L_um","Wf_um","cap_guard_um","cap_density_fF_um2","cc_pitch_um"]:
        number(t[n], n)
    require(type(t["one_nf"]) is int and 1 <= t["one_nf"] <= 16, "test NF")
    require(type(t["repeats"]) is int and 1 <= t["repeats"] <= 6, "repeat count")
    require(len(t["cap_overlap_um"])==2, "capacitor dimensions")
    for v in t["cap_overlap_um"]:
        number(v,"capacitor dimension")
    ls = t["tlm_L_um"]
    require(2<=len(ls)<=24 and sorted(set(ls))==ls, "TLM lengths must be strictly increasing")
    for length in ls:
        number(length, "TLM length")
    require(g["metal_tooth_um"]-2*e["edge_recession_um"]["SD"] >= r["min_contact_depth_um"],
            "worst contact depth")
    require(g["gate_overlap_um"] < g["metal_tooth_um"]/2 and g["return_wire_um"] >= g["signal_wire_um"],
            "contact or return width")
    require(g["opening_um"] < g["pad_um"], "opening outside pad")
    require(g["bus_offset_um"]>e["edge_growth_um"]["SD"]+e["edge_growth_um"]["G"]+e["overlay_um"] and
            g["gate_end_clear_um"]>e["edge_growth_um"]["SD"]+e["edge_growth_um"]["G"]+e["overlay_um"],
            "gate and SD rail corner intrusion")
    require(t["Wf_um"] <= g["max_finger_um"],"coupon above single-finger limit")
    require(g["metal_tooth_um"]-2*g["gate_overlap_um"] >= r["min_space_um"]["G"]+2*e["edge_growth_um"]["G"],
            "adjacent gate strips too close")
    require(g["gate_wire_um"] <= min(t["one_L_um"], min(ls))-2*e["sd_inset_nom_um"]+2*g["gate_overlap_um"],
            "gate bus too wide")
    for layer, key in [("G","gate_wire_um"),("SD","signal_wire_um"),("U","signal_wire_um")]:
        require(g[key]-2*e["edge_recession_um"][layer] >= r["min_width_um"][layer],
                "worst width "+layer)
    require(g["gate_overlap_um"]-e["edge_recession_um"]["G"]-e["edge_recession_um"]["SD"]-
            e["overlay_um"] >= r["min_gate_overlap_um"], "worst gate overlap")
    require(g["gate_extension_um"]-e["edge_recession_um"]["G"]-e["edge_growth_um"]["SD"]-
            e["overlay_um"] >= r["min_gate_extension_um"], "worst gate extension")
    if s["pad_mode"]=="upper":
        require((g["landing_um"]-g["cut_um"])/2 >= r["min_enclosure_um"]+e["overlay_um"]+
                max(e["edge_recession_um"].values())+e["cut_growth_um"], "worst via enclosure")
    if s["open_fv"]:
        require(g["opening_um"]-2*e["cut_recession_um"]>=r["min_pad_opening_um"],"worst FV aperture")
    return p


SPEC = {
    "M1":("input","OUTM","INP","TAIL"),"M2":("input","OUTP","INM","TAIL"),
    "M3":("load","VSS","VSS","OUTM"),"M4":("load","VSS","VSS","OUTP"),
    "M5":("tail","TAIL","BIAS","VDD"),"M6":("reference","BIAS","BIAS","VDD")}


def load_devices(path, p):
    with Path(path).open(encoding="utf-8-sig",newline="") as f:
        rows = list(csv.DictReader(f))
    require(len(rows)==6 and {x["device"] for x in rows}==set(SPEC), "six named devices required")
    widths = {}
    for x in rows:
        tag = x["device"]
        require(x["evidence"]==p["mode"], "mismatched provenance")
        require(tuple(x[k] for k in ["role","D","G","S"])==SPEC[tag], "pin contract "+tag)
        nf = int(x["NF"])
        w, l = number(x["Wf_um"],"Wf"), number(x["L_um"],"L")
        require(1 <= nf <= 24 and x["m"]=="1", "physical fingers once only")
        require(math.isclose(w*nf,number(x["Wtotal_um"],"Wtotal"),abs_tol=1e-8), "Wtotal mismatch")
        require(w <= p["geometry"]["max_finger_um"],"exceeds single-finger limit; use shared comb")
        widths[tag] = (w,l,nf)
    for a,b in [("M1","M2"),("M3","M4")]:
        require(widths[a]==widths[b], "asymmetric pair")
    require(widths["M5"][:2]==widths["M6"][:2] and widths["M6"][2]==1,"unit mirror")
    return widths
