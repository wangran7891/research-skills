import importlib.util,sys,unittest
from pathlib import Path
p=Path(__file__).resolve().parents[1]/"scripts"/"partition_floorplan.py"
m=importlib.util.module_from_spec(importlib.util.spec_from_file_location("part",p));m.__spec__.loader.exec_module(m)
class PartitionTest(unittest.TestCase):
 def test_preserve_and_fold(self):
  ts=[{"id":str(i),"size_um":[30,20],"pins":[{"net":str(i//2),"kind":"SD","xy_um":[15,5]},{"net":"P","kind":"G","xy_um":[20,10]}]} for i in range(8)]
  spec={"tiles":ts,"gap_x_um":10,"gap_y_um":10,"row_counts":[1,2,4],"global_nets":["P"]}
  x=m.plan(spec)
  self.assertEqual({len(c["rows"]) for c in x["candidates"]},{1,2,4})
  for c in x["candidates"]:
   self.assertEqual(len(c["tiles"]),8)
   self.assertFalse(any(v["orientation"]!="R0" for v in c["tiles"].values()))
   self.assertTrue(c["bbox_area_um2"]>0)
   self.assertNotIn("P",c["local_cross_row_nets"])
 def test_optimistic_span(self):
  ts=[{"id":"A","size_um":[10,10],"pins":[{"net":"z","kind":"SD","xy_um":[10,5]}]},{"id":"B","size_um":[10,10],"pins":[{"net":"z","kind":"G","xy_um":[0,5]}]}]
  c=m.plan({"tiles":ts,"gap_x_um":2,"gap_y_um":3,"row_counts":[1]})["candidates"]
  self.assertEqual(min(x["local_hpwl_um"] for x in c),2)
 def test_bad(self):
  with self.assertRaises(ValueError):m.plan({"tiles":[],"gap_x_um":1,"gap_y_um":1})
if __name__=="__main__":unittest.main()
