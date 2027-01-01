"""Regression for portable planning; geometry output is a neutral test fixture."""
import copy
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from plan_sd_intervals import choose
from audit_sd_locality import audit

def fixture(e,t,**kwargs):
    return dict(grid=2,min_width=4,min_spacing=4,join_overlap=2,
                electrodes=[dict(id=i,net=n,box=b) for i,n,b in e],
                targets=[dict(id=i,ends=ends) for i,ends in t],keepouts=[],**kwargs)

class Planner(unittest.TestCase):
    def test_offset_actual_interval(self):
        s=fixture([("A","net",[0,0,8,12]),("B","net",[16,8,24,20])],[("join",["A","B"])])
        r=choose(s); self.assertEqual(r["status"],"PLAN_COMPLETE")
        self.assertEqual(tuple(r["bridges"][0]["box"]),(6,8,18,12))
        self.assertEqual(r["added_span_dbu"],8)

    def test_block_center_select_edge(self):
        s=fixture([("A","net",[0,0,8,28]),("B","net",[16,0,24,28])],[("join",["A","B"])])
        s["keepouts"]=[{"box":[9,8,15,20],"clearance":2}]
        r=choose(s); self.assertEqual(r["status"],"PLAN_COMPLETE")
        b=r["bridges"][0]["box"]
        self.assertTrue(b[3]<=6 or b[1]>=22)

    def test_widened_power(self):
        s=fixture([("A","power",[0,0,8,20]),("B","power",[16,0,24,20])],[("join",["A","B"])])
        s["targets"][0]["width"]=12
        b=choose(s)["bridges"][0]["box"]; self.assertEqual(b[3]-b[1],12)

    def test_keepout_forces_hold(self):
        s=fixture([("A","net",[0,0,8,12]),("B","net",[16,8,24,20])],[("join",["A","B"])])
        s["keepouts"]=[{"box":[9,8,15,12],"clearance":0}]
        self.assertEqual(choose(s)["status"],"HOLD")

    def test_mirror_atomic(self):
        s=fixture([("A","left",[-32,0,-24,20]),("B","left",[-16,6,-8,20]),
                   ("C","right",[24,0,32,20]),("D","right",[8,6,16,20])],
                  [("left",["A","B"]),("right",["C","D"])])
        s["mirror_pairs"]=[{"targets":["left","right"],"axis":"X","twice_axis":0}]
        s["keepouts"]=[{"box":[-23,10,-17,14],"clearance":0}]
        r=choose(s)
        self.assertEqual(r["status"],"PLAN_COMPLETE")
        a,b=[x["box"] for x in r["bridges"]]
        self.assertEqual(b,(-a[2],a[1],-a[0],a[3]))
        s["keepouts"]=[{"box":[-23,6,-17,20],"clearance":0}]
        self.assertEqual(choose(s)["selected_count"],0)

    def test_crossing_targets(self):
        s=fixture([("A","a",[-20,-4,-12,4]),("B","a",[12,-4,20,4]),
                   ("C","b",[-4,-20,4,-12]),("D","b",[-4,12,4,20])],
                  [("a",["A","B"]),("b",["C","D"])])
        r=choose(s); self.assertEqual(r["status"],"HOLD")
        self.assertEqual(r["selected_count"],1)

    def test_joint_search_beats_center_first(self):
        s=fixture([("A","a",[-20,0,-12,4]),("B","a",[12,0,20,4]),
                   ("C","b",[-12,-20,28,-12]),("D","b",[-12,12,28,20])],
                  [("a",["A","B"]),("b",["C","D"])])
        solo=copy.deepcopy(s); solo["targets"]=[s["targets"][1]]
        solo_b=choose(solo)["bridges"][0]["box"]
        self.assertTrue(solo_b[0]<14 and solo_b[2]>-14)
        r=choose(s)
        self.assertEqual(r["status"],"PLAN_COMPLETE")
        b=r["bridges"][1]["box"]
        self.assertGreaterEqual(b[0],24)
        self.assertNotEqual(solo_b,b)
    def test_already_shared_and_corner(self):
        s=fixture([("A","net",[0,0,8,8]),("B","net",[8,0,16,8])],[("join",["A","B"])])
        self.assertTrue(choose(s)["bridges"][0]["already_shared"])
        s["electrodes"][1]["box"]=[8,8,16,16]
        self.assertEqual(choose(s)["status"],"HOLD")

    def test_other_sd(self):
        s=fixture([("A","net",[0,0,8,12]),("B","net",[16,8,24,20])],[("join",["A","B"])],
                  other_sd=[{"net":"foreign","box":[10,8,14,12]}])
        self.assertEqual(choose(s)["status"],"HOLD")

    def test_invalid_graph(self):
        s=fixture([("A","a",[0,0,8,12]),("B","b",[16,8,24,20])],[("join",["A","B"])])
        with self.assertRaises(ValueError): choose(s)

    def test_budget_never_passes(self):
        s=fixture([("A","net",[0,0,8,20]),("B","net",[16,0,24,20])],[("join",["A","B"])],max_states=1)
        r=choose(s); self.assertEqual(r["status"],"HOLD"); self.assertFalse(r["search_complete"])
        s["max_states"]=200000; s["max_candidates_per_target"]=1
        r=choose(s); self.assertEqual(r["status"],"HOLD"); self.assertFalse(r["search_complete"])

    def test_random_against_exhaustive_grid_oracle(self):
        rng=random.Random(173)
        for i in range(120):
            y1=rng.randrange(-8,10,2); y2=rng.randrange(-8,10,2)
            A=[0,y1,8,y1+12]; B=[16,y2,24,y2+12]
            obs=[10,rng.randrange(-12,16,2),14,0]; obs[3]=obs[1]+6
            s=fixture([("A","n",A),("B","n",B)],[("join",["A","B"])])
            s["keepouts"]=[{"box":obs,"clearance":2}]
            legal=[]
            for y in range(-20,30,2):
                box=(6,y,18,y+4)
                if not (A[1]<=y and y+4<=A[3] and B[1]<=y and y+4<=B[3]): continue
                # X extents overlap, so independent Y gap oracle.
                if box[3]+2>obs[1] and obs[3]+2>box[1]: continue
                legal.append(box)
            r=choose(s)
            self.assertEqual(r["status"]=="PLAN_COMPLETE",bool(legal),i)
            if legal: self.assertIn(r["bridges"][0]["box"],legal)

    def test_actual_gds_readback_and_negatives(self):
        import klayout.db as k
        s=fixture([("A","net",[0,0,8,12]),("B","net",[16,8,24,20]),("X","foreign",[0,24,8,32])],[("join",["A","B"])])
        r=choose(s)
        with tempfile.TemporaryDirectory() as td:
            base=Path(td)
            verify={"gds":"layout.gds","cell":"TOP","sd_layer":[11,0],
                "terminals":[{"id":"A","role":"D","net":"net","point_um":[4,6]},
                             {"id":"B","role":"S","net":"net","point_um":[20,14]},
                             {"id":"X","role":"D","net":"foreign","point_um":[4,28]}],
                "sharing_targets":[{"id":"join","terminals":["A","B"]}]}
            for mode,status in [("correct","PASS"),("removed","HOLD"),("short","FAIL")]:
                g=k.Layout();g.dbu=1;top=g.create_cell("TOP");li=g.layer(11,0)
                for e in s["electrodes"]:top.shapes(li).insert(k.Box(*e["box"]))
                if mode!="removed":
                    for b in r["bridges"]:top.shapes(li).insert(k.Box(*b["box"]))
                if mode=="short":top.shapes(li).insert(k.Box(2,10,6,26))
                g.write(str(base/"layout.gds"))
                report=audit(verify,base)
                self.assertEqual(report["status"],status)
if __name__=="__main__": unittest.main(verbosity=2)



