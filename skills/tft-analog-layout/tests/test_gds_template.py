"""Synthetic GDS templates and negative tests; no real process values."""
import tempfile
import unittest
from pathlib import Path
import sys
import json
import klayout.db as K
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from gds_template import extract,assemble,derive,sha

class Templates(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.src=self.root/"original.gds"
        l=K.Layout();l.dbu=.01
        layer=l.layer(71,0); other=l.layer(72,0)
        a=l.create_cell("DEMO_PAD")
        a.shapes(layer).insert(K.Box(-50,-50,50,50))
        b=l.create_cell("DEMO_TEST_ROW")
        b.insert(K.CellInstArray(a.cell_index(),K.Trans(0,0),K.Vector(200,0),K.Vector(0,200),3,1))
        b.shapes(other).insert(K.Text("TEST",K.Trans(0,0)))
        c=l.create_cell("DEMO_CONNECTOR")
        c.shapes(layer).insert(K.Box(0,0,40,100))
        l.create_cell("EXCLUDED_CIRCUIT").shapes(layer).insert(K.Box(10,10,100,100))
        l.write(str(self.src));self.h=sha(self.src)
        self.cfg={"top":"DEMO_BASE","placements":[{"cell":"DEMO_TEST_ROW","xy_um":[0,0],"angle_deg":0,"mirror":False},{"cell":"DEMO_CONNECTOR","xy_um":[50,0],"angle_deg":0,"mirror":False}]}
    def tearDown(self):self.tmp.cleanup()
    def test_extract(self):
        out=self.root/"a.gds"
        r=extract(self.src,self.h,["DEMO_TEST_ROW"],out)
        self.assertEqual(r["cells"],2);self.assertEqual(r["top_cells"],["DEMO_TEST_ROW"])
        self.assertEqual(sha(self.src),self.h)
    def test_multiple_roots(self):
        r=extract(self.src,self.h,["DEMO_TEST_ROW","DEMO_CONNECTOR"],self.root/"a.gds")
        self.assertEqual(r["cells"],3)
    def test_assemble(self):
        out=self.root/"a.gds";r=assemble(self.src,self.h,self.cfg,out)
        self.assertEqual(r["top_cells"],["DEMO_BASE"]);self.assertEqual(r["cells"],4)
        self.assertGreater(r["retained_source_comparisons"],0)
    def test_clone(self):
        a=self.root/"a.gds";b=self.root/"b.gds"
        assemble(self.src,self.h,self.cfg,a)
        r=derive(a,sha(a),b);self.assertEqual(sha(a),sha(b));self.assertEqual(r["status"],"REVIEW_NOFAB")
    def test_wrong_hash(self):
        with self.assertRaises(ValueError):extract(self.src,"0"*64,["DEMO_TEST_ROW"],self.root/"a.gds")
    def test_existing(self):
        a=self.root/"a.gds";a.write_bytes(b"protected")
        with self.assertRaises(FileExistsError):extract(self.src,self.h,["DEMO_TEST_ROW"],a)
        self.assertEqual(a.read_bytes(),b"protected")
    def test_bad_cell(self):
        with self.assertRaises(ValueError):extract(self.src,self.h,["UNKNOWN"],self.root/"a.gds")
    def test_overlap(self):
        self.cfg["placements"][1]["xy_um"]=[0,0]
        with self.assertRaises(ValueError):assemble(self.src,self.h,self.cfg,self.root/"a.gds")
    def test_duplicate(self):
        self.cfg["placements"].append(self.cfg["placements"][0].copy())
        with self.assertRaises(ValueError):assemble(self.src,self.h,self.cfg,self.root/"a.gds")
    def test_wrong_grid(self):
        self.cfg["placements"][1]["xy_um"]=[50.001,0]
        with self.assertRaises(ValueError):assemble(self.src,self.h,self.cfg,self.root/"a.gds")
    def test_multiroot_not_base(self):
        a=self.root/"a.gds";extract(self.src,self.h,["DEMO_TEST_ROW","DEMO_CONNECTOR"],a)
        with self.assertRaises(ValueError):derive(a,sha(a),self.root/"bad.gds")

if __name__=="__main__":unittest.main(verbosity=2)

