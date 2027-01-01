"""Tests for explicit legacy stream metadata conversion; record fixture only."""
import hashlib
import struct
import sys
from pathlib import Path
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from legacy_stream import fix,recs,sha

def rec(t,k,data=b""):
    return struct.pack(">HBB",len(data)+4,t,k)+data

def stream(version,year,pad=False,extra=b""):
    dates=struct.pack(">12h",year,12,29,1,2,3,year,12,29,1,2,3)
    result=rec(0,2,struct.pack(">h",version))+rec(1,2,dates)+rec(2,6,b"DEMO")+rec(5,2,dates)+rec(6,6,b"CELL")+extra+rec(7,0)+rec(4,0)
    if pad:result+=b"\0"*((-len(result))%2048)
    return result

class LegacyTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); d=Path(self.tmp.name)
        self.s=d/"input.gds";self.r=d/"reference.gds";self.o=d/"out.gds"
        self.s.write_bytes(stream(600,2026)); self.r.write_bytes(stream(3,126,True))
    def tearDown(self):self.tmp.cleanup()
    def run_fix(self):return fix(self.s,sha(self.s.read_bytes()),self.r,sha(self.r.read_bytes()),self.o)
    def test_conversion(self):
        r=self.run_fix();self.assertEqual(r["header_after"],3);self.assertEqual(r["dates_updated"],4)
        self.assertEqual(len(self.o.read_bytes())%2048,0)
        a,e=recs(self.s.read_bytes());b,f=recs(self.o.read_bytes());self.assertEqual(e,f)
        self.assertEqual(a[2:],b[2:3]+a[3:4]+b[4:])
    def test_existing(self):
        self.o.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):self.run_fix()
        self.assertEqual(self.o.read_bytes(),b"keep")
    def test_hash(self):
        with self.assertRaises(ValueError):fix(self.s,"0"*64,self.r,sha(self.r.read_bytes()),self.o)
    def test_unknown_record(self):
        self.s.write_bytes(stream(600,2026,extra=rec(60,0)))
        with self.assertRaises(ValueError):self.run_fix()
    def test_bad_tail(self):
        self.s.write_bytes(self.s.read_bytes()+b"X")
        with self.assertRaises(ValueError):self.run_fix()
    def test_bad_reference(self):
        self.r.write_bytes(stream(600,2026,True))
        with self.assertRaises(ValueError):self.run_fix()
    def test_missing_end(self):
        self.s.write_bytes(self.s.read_bytes()[:-4])
        with self.assertRaises(ValueError):self.run_fix()
    def test_idempotent_metadata(self):
        self.s.write_bytes(stream(3,126,True))
        r=self.run_fix();self.assertEqual(r["dates_updated"],0)
        self.assertEqual(self.s.read_bytes(),self.o.read_bytes())
if __name__=="__main__":unittest.main(verbosity=2)

