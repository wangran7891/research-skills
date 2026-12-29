"""External-terminal p-type data. Explicit interpolation, no extrapolation or implicit width scaling."""
import bisect
import csv
import json
import math
from pathlib import Path

from demo_iv import FIELDS


def num(x, label, positive=False):
    if isinstance(x, bool) or x is None:
        raise ValueError(f"{label}: missing or invalid number")
    value = float(x)
    if not math.isfinite(value) or (positive and value <= 0):
        raise ValueError(f"{label}: out of range")
    return value


def load(path):
    def unique(pairs):
        z = {}
        for key, val in pairs:
            if key in z:
                raise ValueError("duplicate setting: " + key)
            z[key] = val
        return z
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def require(ok, note):
    if not ok:
        raise ValueError(note)


def contact(value, definition, width_um):
    k = num(value, "RcW")
    require(k >= 0, "RcW must be non-negative")
    if definition == "single_end_kohm_cm":
        k *= 2
    elif definition != "total_pair_kohm_cm":
        raise ValueError("unknown RcW definition")
    return k, 5e6 * k / num(width_um, "parallel contact width", True)


class Plane:
    def __init__(self, cfg, table_path):
        q = cfg["table"]
        self.mode = cfg["mode"]
        require(self.mode in {"DEMO_ONLY", "LOCAL_REVIEW"}, "unconfigured data")
        require(cfg["polarity"] == "p", "p-type, positive VSG/VSD required")
        if self.mode=="LOCAL_REVIEW":
            require(cfg.get("technology")=="OTFT" and q.get("lot")!="FICTION"
                    and q.get("sample")!="TOY01","declare OTFT and supply your own local measurement identity")
        require(cfg.get("technology","OTFT")=="OTFT","p-OTFT only")
        self.length = num(cfg["geometry"]["L_um"], "L", True)
        self.width = num(cfg["geometry"]["Wf_um"], "Wf", True)
        self.hg = num(q["hg_V"], "hg", True)
        self.hd = num(q["hd_V"], "hd", True)
        self.definition = q["rc_definition"]
        require(q["contact_basis"] == "external_included" and q["add_series"] is False,
                "external currents already include contacts; no second series term")
        require(q["direction"] in {"F", "R"} and q["lot"] and q["sample"], "measurement identity")
        self.data = {}
        with Path(table_path).open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            require(reader.fieldnames == FIELDS, "use the exact IV header and units")
            for n, r in enumerate(reader, 2):
                require(None not in r and None not in r.values(), f"ragged row {n}")
                if (r["lot"], r["sample"], r["direction"]) != (q["lot"], q["sample"], q["direction"]):
                    continue
                if (num(r["temp_C"], "temp"), num(r["L_um"], "L", True), num(r["Wf_um"], "W", True)) != (
                    num(q["temp_C"], "temp"), self.length, self.width):
                    continue
                require(r["provenance"] == self.mode, f"row {n}: demo/local data must remain separate")
                g = num(r["VSG_V"], "VSG")
                d = num(r["VSD_V"], "VSD")
                require(min(g, d) >= 0 and (g, d) not in self.data, f"duplicate or signed row {n}")
                k, _ = contact(r["RcW_kohm_cm"], self.definition, self.width)
                self.data[g, d] = (num(r["Id_nA"], "Id magnitude", True), k,
                                   num(r["plateau_min_V"], "plateau evidence", True))
        require(self.data, "no matching lot, sample, direction, temperature and geometry")
        self.g = sorted({a for a, _ in self.data})
        self.d = sorted({b for _, b in self.data})

    @staticmethod
    def bracket(axis, x):
        i = bisect.bisect_left(axis, x)
        for j in (i-1, i):
            if 0 <= j < len(axis) and abs(axis[j]-x) < 1e-10:
                return [(axis[j], 1.0)]
        require(0 < i < len(axis), f"outside measured domain: {x:g}, range {axis[0]:g}..{axis[-1]:g}")
        t = (x-axis[i-1])/(axis[i]-axis[i-1])
        return [(axis[i-1], 1-t), (axis[i], t)]

    def point(self, g, d):
        corners = [(a, b, wa*wb) for a, wa in self.bracket(self.g, g)
                   for b, wb in self.bracket(self.d, d)]
        require(all((a, b) in self.data for a, b, _ in corners), "missing rectangle corner")
        return tuple(sum(w*self.data[a, b][i] for a, b, w in corners) for i in range(3))

    def sample(self, vsg, vsd, nf=1):
        g, d = num(vsg, "VSG"), num(vsd, "VSD")
        require(type(nf) is int and 0 < nf <= 512, "nf must be a positive integer, up to 512 in the arithmetic tool")
        i, k, knee = self.point(g, d)
        gm = (self.point(g+self.hg, d)[0] - self.point(g-self.hg, d)[0])/(2*self.hg)
        gd = (self.point(g, d+self.hd)[0] - self.point(g, d-self.hd)[0])/(2*self.hd)
        require(gm > 0 and gd >= 0, "slope sign incompatible with this sizing example")
        total = nf*self.width
        _, rs = contact(k, "total_pair_kohm_cm", total)
        drop = rs*i*nf*1e-9
        require(2*drop < d and drop < g, "inconsistent contact drop and terminal biases")
        return dict(VSG_V=g, VSD_V=d, I_nA=i*nf, Id_per_W_nA_um=i/self.width, gm_nS=gm*nf,
                    gds_nS=gd*nf, gm_id_per_V=gm/i, gds_id_per_V=gd/i,
                    plateau_margin_V=d-knee, pair_RcW_kohm_cm=k, Rs_each_end_ohm=rs,
                    diagnostic_drop_each_end_V=drop, diagnostic_VSD_internal_V=d-2*drop,
                    method="grid" if any(abs(g-x)<1e-10 for x in self.g) and
                    any(abs(d-x)<1e-10 for x in self.d) else "bilinear")
