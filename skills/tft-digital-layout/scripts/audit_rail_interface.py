"""Check a saved pair of un-routed, mirrored TFT rows against a frozen master library."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import klayout.db as k


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def inspect_pair(masters, pair, spec):
    issues = []
    result = dict(status="HOLD", issues=issues, master_sha256=digest(masters), pair_sha256=digest(pair),
                  scope="Bare R0/MX pair, shared SD rail and cross-row keepouts. No LVS or full DRC.")

    def require(ok, rule, **kw):
        if not ok:
            issues.append(dict(type=rule, **kw))

    def positive(x):
        if type(x) is not int or x <= 0:
            raise ValueError("Require positive integer DBU values")
        return x

    if any(spec[q] != result[q] for q in ("master_sha256", "pair_sha256")):
        issues.append(dict(type="HASH_MISMATCH"))
        return result
    lib, test = k.Layout(), k.Layout()
    lib.read(str(masters))
    test.read(str(pair))
    if any(abs(l.dbu - spec["dbu_um"]) > 1e-10 for l in (lib, test)):
        raise ValueError("DBU mismatch")
    layers = spec["layers"]
    if set(layers) != {"G", "SD", "U", "CUT"} or len(set(map(tuple, layers.values()))) != 4:
        raise ValueError("Declare four distinct layers")
    top = test.cell(spec["cell"])
    if top is None:
        raise ValueError("Missing pair top")

    def region(c, key):
        ix = c.layout().find_layer(*layers[key])
        if ix is None:
            raise ValueError("Missing layer")
        return k.Region(c.begin_shapes_rec(ix)).merged()

    expected = Counter()
    subsets = []
    rail = spec["shared"]
    if len(rail) != 4 or not all(type(x) is int for x in rail):
        raise ValueError("Shared rail requires integer DBU bounds")
    a, b, u, v = rail
    if a >= u or b >= v or not spec["net"] or not spec["role"]:
        raise ValueError("Require positive-area seam, explicit net and role")
    band = k.Region(k.Box(*rail))
    orientations = []
    for side in ("lower", "upper"):
        start = a
        pieces = {layer: k.Region() for layer in layers}
        row_orient = set()
        for i in spec[side]:
            cell, orient, x, y = (i[z] for z in ("cell", "orient", "x", "y"))
            if orient not in ("R0", "MX") or type(x) is not int or type(y) is not int:
                raise ValueError("Explicit R0/MX and integer origin required")
            row_orient.add(orient)
            trans = k.Trans(0, orient == "MX", x, y)
            master = lib.cell(cell)
            if not master:
                raise ValueError("Unknown frozen master")
            expected[(cell, trans.to_s())] += 1
            extent = master.bbox().transformed(trans)
            require(extent.left == start and (extent.top == v and extent.bottom < b if side == "lower"
                                            else extent.bottom == b and extent.top > v),
                    "BAD_ROW_EXTENT", cell=cell, row=side)
            face = spec["faces"][cell]
            local = k.Box(*face["box"])
            port = local.transformed(trans)
            require(port == k.Box(extent.left, b, extent.right, v) and
                    (k.Region(local)-region(master, "SD")).is_empty(), "FACE_NOT_COVERED", cell=cell)
            require(face["role"] == spec["role"] and i["net"] == spec["net"] and
                    face["name"] == i["port"], "FACE_NET_OR_ROLE", cell=cell)
            for layer in layers:
                pieces[layer] += region(master, layer).transformed(trans)
            start = extent.right
        require(start == u and len(row_orient) == 1, "ROW_INCOMPLETE", row=side)
        subsets.append(pieces)
        orientations.append(row_orient)
    require(orientations[0] != orientations[1], "NOT_MIRRORED")
    actual = Counter()
    for obj in top.each_inst():
        if obj.is_regular_array() or obj.is_complex():
            raise ValueError("Require individual orthogonal instances")
        actual[(obj.cell.name, obj.trans.to_s())] += 1
    require(actual == expected, "INSTANCE_CONTRACT")
    bottom, upper = subsets
    for key, layer in layers.items():
        require(top.shapes(test.find_layer(*layer)).is_empty(), "PARENT_GEOMETRY", layer=key)
        full = region(top, key)
        require(((bottom[key] + upper[key]) ^ full).is_empty(), "MASTER_GEOMETRY", layer=key)
        if key == "SD":
            require(((bottom[key] & upper[key]) ^ band).is_empty(), "SD_SEAM_NOT_EXACT")
            continue
        # Keep every non-shared layer separated even if two nominal terminals are homonyms.
        gap = positive(spec["spacing"][key])
        hit = (bottom[key].sized(gap) & upper[key]) + (upper[key].sized(gap) & bottom[key])
        require(hit.is_empty(), "CROSS_ROW_SPACING", layer=key, box=str(hit.bbox()))
        if key == "CUT":
            before = sum(r[key].count() for r in subsets)
            result.update(cuts_before=before, cuts_after=full.count())
            require(full.count() == before, "COLLAPSED_CUTS", before=before, after=full.count())
    result["instances"] = sum(actual.values())
    if not issues:
        result["status"] = "PASS_RAIL_INTERFACE_SCREEN"
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("masters")
    p.add_argument("pair")
    p.add_argument("contract", type=Path)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    try:
        result = inspect_pair(a.masters, a.pair, json.loads(a.contract.read_text(encoding="utf-8-sig")))
    except (KeyError, RuntimeError, IndexError, OSError, TypeError, ValueError) as e:
        result = {"status":"HOLD", "error":str(e)}
    with a.out.open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2)
    print(result["status"])
    return 0 if result["status"] == "PASS_RAIL_INTERFACE_SCREEN" else 2


if __name__ == "__main__":
    raise SystemExit(main())

