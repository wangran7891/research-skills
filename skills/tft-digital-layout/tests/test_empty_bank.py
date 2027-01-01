"""Process-neutral math regressions. No process values or layout acceptance inferred."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import audit_empty_bank as e


class TestTrackAccess(unittest.TestCase):
    def test_adjacent_track(self):
        for w in (8, 12, 16):
            gap = w
            line = e.k.Region(e.center_box(0, w + gap, 12*w, w))
            for size, expected in ((w, False), (w+2, True)):
                pad = e.k.Region(e.center_box(0, 0, 2*w, size))
                self.assertEqual(e.clash(pad, line, gap), expected)

    def test_both_axes(self):
        for ax in ("X", "Y"):
            a, b = e.pair_at(10, 18, 2, 6, ax)
            lo, hi = a.center(), b.center()
            self.assertEqual((hi.x-lo.x, hi.y-lo.y), (6, 0) if ax == "X" else (0, 6))

    def test_reject_off_grid(self):
        for bad in ((2, 3, "Y"), (2, 2, "X"), (2, 6, "Z"), (3, 6, "Y")):
            self.assertRaises(ValueError, e.pair_at, 0, 0, *bad)

    def test_strict_edge(self):
        a = e.k.Region(e.center_box(0, 0, 4, 4))
        b = e.k.Region(e.center_box(0, 7, 2, 2))
        self.assertFalse(e.clash(a, b, 4))
        self.assertTrue(e.clash(a, b, 5))


if __name__ == "__main__":
    unittest.main()

