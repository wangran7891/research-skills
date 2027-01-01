"""Regression tests: synthetic inputs only; no GDS or process claim."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from layout_intent import plan,audit,Invalid

def read(name):
    return json.loads((ROOT/"assets"/name).read_text(encoding="utf-8"))

class IntentTest(unittest.TestCase):
    def setUp(self):
        self.c=read("intent.synthetic.json")
        self.e=read("evidence.synthetic.json")
        self.p=read("rc-process.synthetic.json")

    def run_audit(self):
        return audit(self.c,self.e,self.p)

    def held(self,phrase):
        r=self.run_audit()
        self.assertEqual(r["status"],"HOLD")
        self.assertTrue(any(phrase in x for x in r["errors"]),r["errors"])

    def test_plan(self):
        self.assertEqual(plan(self.c)["status"],"PLAN_ONLY")

    def test_positive_arithmetic(self):
        r=self.run_audit()
        self.assertEqual(r["status"],"ESTIMATE_ONLY")
        self.assertEqual(r["groups"]["mirror_ratio"]["area_ratio"],2)
        self.assertEqual(r["groups"]["mirror_ratio"]["centroid_delta_um"],[0,0])
        self.assertEqual(r["paths"]["outm_path"]["R_ohm"],(11,22))
        self.assertAlmostEqual(r["paths"]["outm_path"]["drop_V"][1],22e-6)
        self.assertEqual(r["couplings"]["IP_OUTM"]["extra_C_fF"],(1.1,2.2))
        self.assertEqual(r["comparisons"]["output_resistance_balance"]["worst_delta"],11)

    def test_bad_connection(self):
        self.c["devices"][1]["terminals"]["S"]="SPLIT"
        with self.assertRaises(Invalid): plan(self.c)

    def test_bad_endpoint(self):
        self.c["paths"][0]["start"]="M2.D"
        with self.assertRaises(Invalid): plan(self.c)

    def test_missing_role(self):
        self.c["motifs"][2]["devices"].remove("M7")
        self.c["motifs"][2]["relations"]=[r for r in self.c["motifs"][2]["relations"] if "M7" not in r["a"] and "M7" not in r["b"]]
        with self.assertRaises(Invalid): plan(self.c)

    def test_missing_group(self):
        self.e["groups"].pop()
        self.held("groups: missing")

    def test_missing_units(self):
        self.e["groups"][2]["units"].pop()
        self.held("unit inventory")

    def test_unequal_unit_width(self):
        self.e["groups"][2]["units"][0]["w_um"]=39
        self.held("changed unit w_um")

    def test_ratio_mismatch(self):
        self.c["groups"][2]["ratio"]=[3,1]
        self.held("unit ratio differs")

    def test_centroid_shift(self):
        self.e["groups"][2]["units"][0]["xy_um"][0]+=5
        self.held("centroid delta")

    def test_orientation(self):
        self.e["groups"][0]["units"][0]["orientation"]="R90"
        self.held("orientation histogram")

    def test_contacts(self):
        self.e["groups"][0]["units"][0]["contact_count"]=3
        self.held("contact_count histogram")

    def test_second_moment(self):
        self.c["groups"][0]["max_moment_delta_um2"]=100
        self.held("second moment")

    def test_adjacent_not_common_centroid(self):
        self.c["groups"][1]["max_center_separation_um"]=50
        self.held("pair too far apart")

    def test_duplicate_unit(self):
        self.e["groups"][0]["units"].append(copy.deepcopy(self.e["groups"][0]["units"][0]))
        self.held("duplicate id")

    def test_missing_path(self):
        self.e["paths"].pop()
        self.held("paths: missing")

    def test_path_limit(self):
        self.e["paths"][0]["segments"][0]["length_um"]=1200
        self.held("R upper exceeds limit")

    def test_missing_process_coefficient(self):
        del self.p["sheet_R_ohm_sq"]["SD"]
        self.held("missing/invalid evidence")

    def test_parallel_not_supported(self):
        self.e["paths"][0]["type"]="parallel"
        self.held("path topology")

    def test_via_sharing(self):
        self.e["paths"][0]["via_arrays"][0]["equal_sharing"]=False
        self.held("via current sharing absent")

    def test_zero_overlap_is_not_zero_fringing(self):
        self.e["couplings"][0]["area_um2"]["extra"]=0
        r=self.run_audit()
        self.assertEqual(r["couplings"][self.e["couplings"][0]["id"]]["extra_C_fF"],(0.1,0.2))

    def test_missing_edge_coefficient(self):
        del self.p["coupling_coefficients"]["G-SD"]["edge_fF_um"]
        self.held("missing/invalid evidence")

    def test_extra_c_large(self):
        self.e["couplings"][0]["area_um2"]["extra"]=100
        self.held("extra C proxy upper")

    def test_missing_coupling(self):
        self.e["couplings"].pop()
        self.held("couplings: missing")

    def test_mismatch_budget(self):
        self.e["paths"][0]["segments"][0]["length_um"]=240
        self.held("output_resistance_balance: worst interval difference")

    def test_mode_mismatch(self):
        self.p["mode"]="PROJECT_ESTIMATE"
        with self.assertRaises(Invalid): self.run_audit()

    def test_duplicate_pair(self):
        q=copy.deepcopy(self.c["couplings"][0]); q["id"]="duplicate"
        q["nets"].reverse(); self.c["couplings"].append(q)
        with self.assertRaises(Invalid): plan(self.c)

if __name__=="__main__":
    unittest.main(verbosity=2)

