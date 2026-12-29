"""Write a deterministic toy table. No measurements, fitted parameters or PDK."""
import argparse
import csv
from pathlib import Path

FIELDS = "provenance lot sample direction temp_C Wf_um L_um VSG_V VSD_V Id_nA RcW_kohm_cm plateau_min_V".split()


def write(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(FIELDS)
        for direction, scale in [("F", 1.0), ("R", 0.95)]:
            for g in range(8, 25):
                v = g / 10
                excess = v - 0.6
                for d in range(2, 33, 2):
                    u = d / 10
                    shape = 1 - (1 - min(u / excess, 1.0))**2
                    current = 60 * scale * (excess / 0.6)**2 * shape * (1 + 0.02 * (u - 1.8))
                    out.writerow(["DEMO_ONLY", "FICTION", "TOY01", direction, 25, 144, 12,
                                  v, u, round(current, 9), round(2.4 / v, 9), round(excess, 3)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_file", type=Path)
    write(parser.parse_args().new_file)
