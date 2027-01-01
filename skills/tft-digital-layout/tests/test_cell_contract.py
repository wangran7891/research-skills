"""Neutral synthetic fixtures only. They do not certify real layout."""
import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from check_cell_contract import check

def fixture():
    profile={"row_height_um":100,"width_pitch_um":10,"tolerance_um":0.001,"expected_rail_count":3,
             "rails":[{"name":n,"layer":"M","y_um":y,"width_um":4} for n,y in zip(["P","R","B"],[10,50,90])],
             "signal_min_width_um":3,"transforms":["normal"],"gds_sha256":"0"*64}
    cells=[]
    for name,width in [("INV",40),("NAND",60)]:
        rails=[dict(d,x0_um=0,x1_um=width,component="r"+d["name"],connected=True) for d in profile["rails"]]
        sn=["A","Y"] if name=="INV" else ["A","C","Y"]
        signals=[dict(name=n,layer="U",width_um=4,component="s"+n,accessible=True,connected=True) for n in sn]
        cells.append(dict(name=name,width_um=width,height_um=100,source_sha256="1"*64,rails=rails,expected_signals=sn,signals=signals,gates=dict.fromkeys(["netlist","geometry","via","channel","visual"],"PASS")))
    ab=[]
    for a,b,t in itertools.product(["INV","NAND"],["INV","NAND"],["normal"]):
        ab.append(dict(left=a,right=b,transform=t,rails=[dict(name=n,component="p"+n,connected=True) for n in ["P","R","B"]],no_shorts=True,geometry_pass=True,signal_access_pass=True))
    return dict(profile=profile,cells=cells,abutments=ab)

class Tests(unittest.TestCase):
    def bad(self,fn):
        d=fixture();fn(d);self.assertTrue(check(d))
    def test_good(self):self.assertEqual(check(fixture()),[])
    def test_wrong_height(self):self.bad(lambda d:d["cells"][0].update(height_um=120))
    def test_pitch(self):self.bad(lambda d:d["cells"][0].update(width_um=41))
    def test_missing_rail(self):self.bad(lambda d:d["cells"][0]["rails"].pop())
    def test_swapped_rail(self):self.bad(lambda d:d["cells"][0]["rails"][0].update(y_um=50))
    def test_open_rail(self):self.bad(lambda d:d["cells"][0]["rails"][0].update(connected=False))
    def test_truncated_rail(self):self.bad(lambda d:d["cells"][0]["rails"][0].update(x1_um=39))
    def test_rail_short(self):self.bad(lambda d:d["cells"][0]["rails"][0].update(component="rB"))
    def test_signal_short(self):self.bad(lambda d:d["cells"][0]["signals"][0].update(component="rB"))
    def test_signal_missing(self):self.bad(lambda d:d["cells"][0]["signals"].pop())
    def test_not_accessible(self):self.bad(lambda d:d["cells"][0]["signals"][0].update(accessible=False))
    def test_signal_width(self):self.bad(lambda d:d["cells"][0]["signals"][0].update(width_um=2))
    def test_pending_gate(self):self.bad(lambda d:d["cells"][0]["gates"].update(channel="UNKNOWN"))
    def test_missing_abut(self):self.bad(lambda d:d["abutments"].pop())
    def test_abut_short(self):self.bad(lambda d:d["abutments"][0]["rails"][0].update(component="pR"))
    def test_abut_open(self):self.bad(lambda d:d["abutments"][0]["rails"][0].update(connected=False))
    def test_abut_signal(self):self.bad(lambda d:d["abutments"][0].update(signal_access_pass=False))
    def test_source(self):self.bad(lambda d:d["cells"][0].update(source_sha256="not-a-hash"))
    def test_duplicate_pair(self):self.bad(lambda d:d["abutments"].append(d["abutments"][0]))
    def test_overlap_profile(self):self.bad(lambda d:d["profile"]["rails"][0].update(y_um=50))
    def test_duplicate_signal(self):self.bad(lambda d:d["cells"][0]["signals"][0].update(component="sY"))
    def test_wrong_transform(self):self.bad(lambda d:d["profile"]["transforms"].append("mirror"))

if __name__=="__main__":
    unittest.main(verbosity=2)
