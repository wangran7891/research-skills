"""Screen a standalone single-sided TFT master from a saved GDS and a frozen contract."""
import argparse
import itertools
import json
import sys
from pathlib import Path

import klayout.db as k

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_bank_geometry import audit
from check_free_gate_pairs import check as free_gate


def positive(x):
    if type(x) is not int or x < 1:
        raise ValueError("Expected a positive integer DBU dimension")
    return x


def center_box(x, y, w, h):
    if any(type(i) is not int for i in (x, y, w, h)) or min(w, h) <= 0 or w % 2 or h % 2:
        raise ValueError("A symmetric template must have integer DBU corners")
    return k.Box(x-w//2, y-h//2, x+w//2, y+h//2)


def pair_at(x, y, size, pitch, axis):
    if axis not in ("X", "Y") or pitch % 2 or pitch <= size:
        raise ValueError("Invalid paired cut template")
    dx, dy = (pitch//2, 0) if axis == "X" else (0, pitch//2)
    return [center_box(x+n*dx, y+n*dy, size, size) for n in (-1, 1)]


def clash(first, second, spacing):
    return not (first.sized(positive(spacing)) & second).is_empty()


def check(gds, spec):
    base = audit(gds, spec)
    issues = list(base["issues"])
    out = dict(status="HOLD", gds_sha256=base["gds_sha256"], upstream=base, issues=issues, aps=[],
               scope="Empty single-master bank, access template and no-active screen. "
                     "Separate DRC, extracted devices, routed witnesses and assembly checks required.")
    if base["status"] != "PASS_BANK_SCREEN":
        return out

    def require(ok, kind, **detail):
        if not ok:
            issues.append(dict(type=kind, **detail))

    if len(spec["rows"]) != 1 or len(spec["vias"]) != 1 or spec.get("seams"):
        raise ValueError("Use exactly one unplaced master and one shared-cut process")
    row, via, rule = spec["rows"][0], spec["vias"][0], spec["empty_bank"]
    bank = row["bank"]
    if row.get("witnesses") or set(bank["internal_forbidden_layers"]) != {"SD", "G", "U"}:
        raise ValueError("Forbid all internal conductors and omit routed witnesses")
    if not row["signals"] or len(set(s["net"] for s in row["signals"])) != len(row["signals"]):
        raise ValueError("Require a unique physical strip per signal net")
    need = positive(rule["expected_tracks"])
    require(need == len(bank["tracks"]) == base["rows"][row["name"]]["free_tracks"] ==
            bank["min_free_tracks"], "ALL_TRACKS_REQUIRED")
    required = ["wire_min", "cut", "cut_pitch", "min_gap", "min_cut", "stem_min", "stem_space", "via_channel"]
    for name in required:
        positive(rule[name])
    enc = positive(via["enclosure"])
    cw, pitch, axis = rule["cut"], rule["cut_pitch"], rule["cut_axis"]
    lw, lh = map(positive, rule["landing"])
    require(min(lw, lh) >= rule["wire_min"] and cw >= rule["min_cut"] and
            pitch >= cw + rule["min_gap"], "ACCESS_TEMPLATE_RULE")
    if rule.get("no_patterned_active") is not True:
        raise ValueError("Explicit no-patterned-active stack required for this screen")
    ch = rule["channels"]
    n = positive(rule["expected_fingers"])
    if len(ch) != n or len({r["id"] for r in ch}) != n:
        raise ValueError("Incomplete frozen finger table")
    l = k.Layout()
    l.read(str(gds))
    top = l.cell(spec["cell"])
    R = k.Region

    def real(layer):
        ix = l.find_layer(*layer)
        return R(top.begin_shapes_rec(ix)).merged() if ix is not None else R()

    m = {z: real(layer) for z, layer in spec["layers"].items()}
    cuts = real(via["layer"])
    box = k.Box(*bank["box"])
    area = R(box)
    require(top.bbox() == k.Box(*row["bbox"]), "MASTER_BOUNDS")
    for name, mat in (("U", m["U"]), ("CUT", cuts)):
        require((mat & area).is_empty(), "PREBUILT_BANK_MATERIAL", layer=name)

    # Each window is registered by three signed points. The free-gate test checks
    # actual opposite plates and looks for an additional mediated plate pair.
    out["free_gate"] = free_gate(gds, dict(cell=spec["cell"], layers=spec["layers"],
                                         no_patterned_active=True, channels=ch))
    require(out["free_gate"]["status"] == "PASS_SCREEN", "FREE_GATE_PAIR_REVIEW")
    windows = R()
    anchors = {a["name"]: a for a in spec["anchors"]}
    expected = set()
    for entry in ch:
        x, y, u, v = [round(t/l.dbu) for t in entry["box_um"]]
        if entry["axis"] != "Y" or not x < u or not y < v:
            raise ValueError("This single-sided screen supports Y channels only")
        win = R(k.Box(x, y, u, v))
        require((windows & win).is_empty(), "OVERLAPPING_FINGERS")
        windows += win
        for suffix in ("lo", "gate", "hi"):
            key = entry["id"] + "_" + suffix
            expected.add(key)
            a = anchors[key]
            ax, ay = a["point"]
            gate = suffix == "gate"
            correct = y <= ay < v if gate else ay < y if suffix == "lo" else ay >= v
            require(correct and x <= ax < u and a["layer"] == ("G" if gate else "SD"),
                    "ANCHOR_NOT_ON_EXPECTED_FACE", anchor=key)
            if not gate:
                strip = k.Box(ax, min(y, ay), ax+1, y) if ay < y else k.Box(ax, v, ax+1, max(ay+1, v+1))
                require((R(strip)-m["SD"]).is_empty(), "DISCONNECTED_FACE_ANCHOR", anchor=key)
    require(set(anchors) == expected, "TERMINAL_LEDGER")
    require((area & windows).is_empty(), "CHANNEL_IN_BANK")
    require(not clash(windows, m["U"], 1), "U_TOUCHES_CHANNEL")
    # L-infinity clearance for this rectilinear pre-screen is conservative on diagonals.
    require(not clash(windows, cuts, rule["via_channel"]+1), "CUT_CHANNEL_STRICT")
    bxs = [p.bbox() for p in cuts.each()]
    for p, b in zip(cuts.each(), bxs):
        require(p.is_box() and min(b.width(), b.height()) >= rule["min_cut"], "EXISTING_CUT_SHAPE")
        require(any((R(b).sized(rule["min_gap"]) & R(q)).is_empty() and
                    (abs(b.center().x-q.center().x), abs(b.center().y-q.center().y)) in ((pitch, 0), (0, pitch))
                    for q in bxs if b != q), "NO_NEIGHBOUR_CUT", box=str(b))

    # The only unsignalled stem allowed in the corridor is a continuous
    # vertical feed straight into the facing rail on its own layer.
    face = next(t for t in row["rails"] if t["name"] == row["facing_rail"])
    fb = k.Box(*face["box"])
    authorized = set(rule["gate_signal_nets"])
    require(authorized == {s["net"] for s in row["signals"] if s["layer"] == "G"}, "GATE_ACCESS_LIST")
    for layer in ("SD", "G"):
        region = (m[layer] & area).merged()
        intended = [k.Box(*s["box"]) for s in row["signals"] if s["layer"] == layer]
        parts = list(region.each())
        for p in parts:
            b = p.bbox()
            require(p.is_box() and b.bottom == box.bottom and b.top == box.top and b.width() >= rule["stem_min"],
                    "NONVERTICAL_OR_PARTIAL_STEM", layer=layer, box=str(b))
            if b in intended:
                intended.remove(b)
            else:
                feed = R(k.Box(b.left, min(b.bottom, fb.bottom), b.right, max(b.top, fb.top)))
                require(face["layer"] == layer and (feed-m[layer]).is_empty(), "UNSIGNED_BRANCH", layer=layer, box=str(b))
        require(not intended, "STRIP_SHAPE_MISMATCH", layer=layer)
        for a, b in itertools.combinations(parts, 2):
            require(not clash(R(a), R(b), rule["stem_space"]), "STEM_SPACING", layer=layer)
    lines = {}
    for t in bank["tracks"]:
        width = t["width"]
        if width % 2 or width < rule["wire_min"]:
            raise ValueError("Invalid track width")
        y = t["y_bottom"]+width//2
        lines[t["name"]] = (y, R(k.Box(box.left, y-width//2, box.right, y+width//2)))
    pairs = {frozenset(a) for a in via["allowed_pairs"]}
    for t, (y, line) in lines.items():
        pads = R()
        for pin in row["signals"]:
            name, layer = pin["name"], pin["layer"]
            if layer not in ("SD", "G") or frozenset((layer, "U")) not in pairs:
                raise ValueError("Signal landing must use a permitted lower conductor")
            b = k.Box(*pin["box"])
            x = b.center().x
            pad = R(center_box(x, y, lw, lh))
            vias = pair_at(x, y, cw, pitch, axis)
            vr = R(vias[0])+R(vias[1])
            meta = dict(pin=name, track=t)
            require((pad-R(b)).is_empty() and (vr.sized(enc)-pad).is_empty(), "BAD_PAIR_ENCLOSURE_OR_STRIP", **meta)
            require(not clash(pad, m["U"]+pads, bank["u_spacing"]), "PAD_CONFLICT", **meta)
            require(not clash(vr, cuts, rule["min_gap"]), "CUT_SPACING", **meta)
            other = "G" if layer == "SD" else "SD"
            require(not clash(vr, m[other]+m["U"], bank["foreign_via_clearance"]), "FOREIGN_CONDUCTOR", **meta)
            require(not clash(vr, windows, rule["via_channel"]+1) and not clash(pad, windows, 1),
                    "LANDING_CHANNEL", **meta)
            for t2, (_, line2) in lines.items():
                if t2 == t:
                    continue
                require(not clash(pad, line2, bank["u_spacing"]) and
                        not clash(vr, line2, bank["foreign_via_clearance"]), "NEIGHBOUR_BLOCKED", other=t2, **meta)
            pads += pad
            out["aps"].append(dict(**meta, center=[x, y], cuts=[[q.left,q.bottom,q.right,q.top] for q in vias]))
    if not issues:
        out["status"] = "PASS_EMPTY_MASTER_SCREEN"
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("gds")
    p.add_argument("contract", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    try:
        result = check(a.gds, json.loads(a.contract.read_text(encoding="utf-8-sig")))
    except (ValueError, TypeError, KeyError, RuntimeError, OSError, StopIteration, IndexError) as exc:
        result = {"status":"HOLD", "error":str(exc)}
    with a.out.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
    print(result["status"])
    return 0 if result["status"] == "PASS_EMPTY_MASTER_SCREEN" else 2


if __name__ == "__main__":
    raise SystemExit(main())

