import importlib.util
from pathlib import Path
import tempfile
import unittest
try:
    import klayout.db as k
except ImportError:
    k = None
p=Path(__file__).resolve().parents[1]/"scripts/audit_sd_locality.py"
sp=importlib.util.spec_from_file_location("audit_sd_locality",p)
m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)

@unittest.skipIf(k is None, "requires KLayout Python")
class Locality(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.base=Path(self.tmp.name)
        self.spec={"gds":"test.gds","cell":"DUT","sd_layer":[11,0],
                   "terminals":[{"id":"A.S","role":"S","net":"N","point_um":[2,2]},
                                {"id":"B.D","role":"D","net":"N","point_um":[8,2]}],
                   "sharing_targets":[{"id":"series","terminals":["A.S","B.D"]}]}
    def tearDown(self): self.tmp.cleanup()
    def write(self,shared):
        g=k.Layout(); g.dbu=.001
        c=g.create_cell("DUT"); i=g.layer(11,0)
        if shared:
            c.shapes(i).insert(k.Box(0,0,10000,5000))
        else:
            c.shapes(i).insert(k.Box(0,0,4000,5000)); c.shapes(i).insert(k.Box(6000,0,10000,5000))
        g.write(str(self.base/"test.gds"))
    def test_shared(self):
        self.write(True); r=m.audit(self.spec,self.base); self.assertEqual(r["status"],"PASS");self.assertEqual(r["shared_terminal_count"],2)
    def test_global_connection_not_local(self):
        self.write(False);r=m.audit(self.spec,self.base);self.assertEqual(r["status"],"HOLD");self.assertEqual(r["shared_terminal_count"],0)
    def test_missing_terminal(self):
        self.write(True);self.spec["terminals"][1]["point_um"]=[30,30];self.assertEqual(m.audit(self.spec,self.base)["status"],"FAIL")
    def test_wrong_net(self):
        self.write(True);self.spec["terminals"][1]["net"]="Z";self.spec["sharing_targets"]=[];self.spec["no_sharing_targets_reason"]="separate nets";self.assertEqual(m.audit(self.spec,self.base)["status"],"FAIL")
    def test_missing_plan(self):
        self.write(True);self.spec["sharing_targets"]=[]
        with self.assertRaises(ValueError):m.audit(self.spec,self.base)
    def test_stale_hash(self):
        self.write(True);self.spec["sha256"]="0"*64
        with self.assertRaises(ValueError):m.audit(self.spec,self.base)
if __name__=="__main__":
    unittest.main()
