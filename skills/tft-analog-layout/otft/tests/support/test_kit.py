"""Portable synthetic acceptance tests. Mutations apply only to isolated in-memory copies."""
import csv
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT=Path(__file__).resolve().parents[1]
C=ROOT/"skills"/"otft-circuit-design"
L=ROOT/"skills"/"otft-layout-check"
PROJ=ROOT/"project"
sys.path[:0]=list(map(str,[ROOT,C/"scripts",L/"scripts"]))
import kit
import lookup
import circuit
import metrics
import tlm
import plan_comb
import stack_rules


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


def save(path,data):
    path.write_text(json.dumps(data),encoding="utf-8")


def rows(path):
    with path.open(encoding="utf-8",newline="") as f:
        return list(csv.DictReader(f))


def table(path,records):
    with path.open("w",encoding="utf-8",newline="") as f:
        out=csv.DictWriter(f,list(records[0]))
        out.writeheader()
        out.writerows(records)


def execute(*args,cwd):
    return subprocess.run([sys.executable,"-B","-X","utf8",*map(str,args)],cwd=cwd,
                           encoding="utf-8",capture_output=True,timeout=90)


class Budget(unittest.TestCase):
    def setUp(self):
        self.ctx=tempfile.TemporaryDirectory(prefix="otft 数据 ")
        self.base=Path(self.ctx.name)
        self.c=read(PROJ/"design.json")
        self.iv=PROJ/"iv.csv"
        self.p=lookup.Plane(self.c,self.iv)

    def tearDown(self):
        self.ctx.cleanup()

    def test_01_grid_derivatives_and_contact(self):
        x=self.p.sample(1.2,1.8,4)
        self.assertAlmostEqual(x["I_nA"],240)
        self.assertAlmostEqual(x["Id_per_W_nA_um"],60/144)
        self.assertAlmostEqual(x["gm_id_per_V"],10/3)
        self.assertAlmostEqual(x["gds_id_per_V"],.02)
        self.assertAlmostEqual(x["Rs_each_end_ohm"],5e6*2/576)
        self.assertAlmostEqual(x["diagnostic_VSD_internal_V"],1.8-2*5e6*2/576*240e-9)
        self.assertEqual(lookup.contact(1,"single_end_kohm_cm",576),lookup.contact(2,"total_pair_kohm_cm",576))

    def test_02_interpolation_not_width_scaling(self):
        y=self.p.sample(1.25,1.9)
        self.assertEqual(y["method"],"bilinear")
        corners=[self.p.data[(g,d)][0] for g in (1.2,1.3) for d in (1.8,2.0)]
        self.assertAlmostEqual(y["I_nA"],sum(corners)/4)
        self.c["geometry"]["Wf_um"]=140
        with self.assertRaisesRegex(ValueError,"no matching"):
            lookup.Plane(self.c,self.iv)

    def test_03_no_extrapolation_or_bad_windows(self):
        for g,d,nf in [(2.8,2.,1),(.8,1.8,1),(1.2,.2,1),(1.2,1.8,0),(math.nan,1.8,1)]:
            with self.assertRaises(ValueError):
                self.p.sample(g,d,nf)

    def test_04_missing_corner_duplicate_row_and_sign(self):
        records=rows(self.iv)
        target=next(x for x in records if x["VSG_V"]=="1.2" and x["VSD_V"]=="1.8")
        bad=self.base/"input.csv"
        table(bad,[r for r in records if r!=target])
        with self.assertRaisesRegex(ValueError,"missing rectangle"):
            lookup.Plane(self.c,bad).sample(1.25,1.9)
        table(bad,records+[target])
        with self.assertRaisesRegex(ValueError,"duplicate"):
            lookup.Plane(self.c,bad)
        target["Id_nA"]="-5"
        table(bad,records)
        with self.assertRaisesRegex(ValueError,"Id magnitude"):
            lookup.Plane(self.c,bad)

    def test_05_reverse_separate_and_no_double_contact(self):
        self.c["table"]["direction"]="R"
        rev=lookup.Plane(self.c,self.iv)
        self.assertAlmostEqual(rev.sample(1.2,1.8)["I_nA"],57)
        self.c["table"]["add_series"]=True
        with self.assertRaisesRegex(ValueError,"second series"):
            lookup.Plane(self.c,self.iv)

    def test_06_kcl_diode_and_accounting(self):
        ds,pts,b=circuit.proposal(self.c,self.p)
        self.assertEqual(b["issues"],[])
        self.assertEqual([d["NF"] for d in ds],[4,4,1,1,2,1])
        self.assertEqual([x["needs_plateau"] for x in pts],[True,True,False,False,True,False])
        self.assertAlmostEqual(b["power_total_uW"],(480+240)*5.4/1000)
        self.assertAlmostEqual(b["G_nS"],409.6)
        self.assertTrue(math.isclose(b["Av_times_fH_per_W_proxy_Hz_W"],800e-9/(2*math.pi*30e-12)/3.888e-6,rel_tol=1e-12))
        self.assertTrue(all(abs(i)<1e-8 for i in b["kcl_injected_minus_drawn_nA"].values()))
        self.assertIsNone(b["UGF_Hz"])
        self.assertFalse(b["device_simulated"])

    def test_07_per_side_capacitance(self):
        ds,_,a=circuit.proposal(self.c,self.p)
        self.c["target"]["load"]={"kind":"per_side","pF":24}
        _,_,b=circuit.proposal(self.c,self.p)
        for field in ["half_total_pF","upper_Hz_proxy","cap_peak_each_nA","load_only_peak_each_nA"]:
            self.assertAlmostEqual(a[field],b[field])
        circuit.decks(self.c,ds,b,self.base)
        y=(self.base/"diff.cir.in").read_text()
        self.assertIn("CP OUTP VSS 24p",y)
        self.assertIn("CM OUTM VSS 24p",y)
        self.assertNotIn("CB OUTP OUTM",y)

    def test_08_gate_budget_and_random_plan(self):
        self.c["target"]["power_limit_uW"]=.5
        self.c["geometry"]["branch_current_nA"]=277
        q=circuit.proposal(self.c,self.p)[2]
        self.assertEqual(q["decision"],"HOLD")
        self.assertIn("power budget",q["issues"])
        self.assertTrue(any("rounding" in text for text in q["issues"]))
        spec=read(PROJ/"variation.json")
        self.assertEqual(kit.validate_scenarios(spec)["grid_points_planned"],81)
        spec["mc"]["seeds"]["holdout"]=spec["mc"]["seeds"]["screen"]
        with self.assertRaisesRegex(ValueError,"distinct"):
            kit.validate_scenarios(spec)
        spec["run"]=True
        with self.assertRaisesRegex(ValueError,"no PVT"):
            kit.validate_scenarios(spec)

    def test_09_tlm_pair_and_cohort(self):
        t=tlm.analyze(PROJ/"tlm.csv")
        self.assertEqual(t["n"],9)
        self.assertAlmostEqual(t["pair_RcW_kohm_cm"],2.00302704,6)
        self.assertEqual(t["issues"],[])
        sample=rows(PROJ/"tlm.csv")
        altered=self.base/"tlm.csv"
        sample[3]["I_high_nA"]=str(float(sample[3]["I_low_nA"])+.001)
        table(altered,sample)
        self.assertEqual(tlm.analyze(altered)["status"],"HOLD")
        sample[-1]["VSG_V"]="1.3"
        table(altered,sample)
        with self.assertRaisesRegex(ValueError,"mixed"):
            tlm.analyze(altered)

    def test_10_reference_edges_not_unity(self):
        f=self.base/"paired.csv"
        records=[]
        for hz,gain in [(1,1),(10,10),(100,10/math.sqrt(2)),(1000,1),(10000,.1)]:
            records.append(dict(zip(metrics.FIELDS,["DEMO_ONLY","TEST","bridge",12,hz,
                     0,gain/2,0,-gain/2,1,0,1,0])))
        table(f,records)
        result=metrics.compute(f,10,5,1e-5)
        self.assertAlmostEqual(result["fH_Hz"],100)
        self.assertAlmostEqual(result["UGF_Hz"],1000)
        self.assertAlmostEqual(result["Av_times_fH_per_W_Hz_W"],2e8,4)
        self.assertEqual(result["CMRR_interpretation"],"lower bound only")
        self.assertAlmostEqual(result["CMRR_dB"],120)
        records[-1]["load_pF"]=18
        table(f,records)
        with self.assertRaisesRegex(ValueError,"mixed"):
            metrics.compute(f,10,5,1e-5)

    def test_11_comb_plan_and_integer_sizes(self):
        p=stack_rules.load_process(PROJ/"process.json")
        a=plan_comb.plan(p,1152,18)
        self.assertEqual((a["NF"],a["metal_teeth"],a["top_to_bottom"]),(8,9,"DSDSDSDSD"))
        self.assertEqual(a["unrotated_bbox_no_leads_um"],[254,414])
        for n in [1,2,3,4,6,8,15,16,24]:
            b=plan_comb.plan(p,n*144,12)
            self.assertEqual(b["interior_shared_teeth"],n-1)
        for total,unit,length in [(1151,144,18),(174,174,18),(144,144,5),(144,144,12.001)]:
            with self.assertRaises(ValueError):
                plan_comb.plan(p,total,length,unit)

    def test_12_schema_grid_stack_and_card_boundary(self):
        for keys,value in [(("layers","SD"),[31,2]),(("stack","fv_is_opening"),False),
                           (("geometry","gate_overlap_um"),2),(("etch","overlay_um"),23),
                           (("geometry","max_finger_um"),120),(("geometry","landing_um"),10)]:
            p=read(PROJ/"process.json")
            p[keys[0]][keys[1]]=value
            save(self.base/"bad.json",p)
            with self.assertRaises(ValueError):
                stack_rules.load_process(self.base/"bad.json")
        with self.assertRaises(ValueError):
            stack_rules.load_process(PROJ/"process.blank.json")
        self.c["adapter"]["card_supplied"]=True
        with self.assertRaisesRegex(ValueError,"no simulation"):
            circuit.proposal(self.c,self.p)

    def test_13_cli_hold_blank_and_preservation(self):
        def invoke(*args):
            return execute(ROOT/"kit.py",*args,cwd=self.base)
        self.assertEqual(invoke("init","新工程").returncode,0)
        self.assertNotEqual(invoke("init","新工程").returncode,0)
        self.assertEqual(invoke("init","blank","--blank").returncode,0)
        self.assertNotEqual(invoke("run","--project","blank","--out","reject").returncode,0)
        self.c["target"]["power_limit_uW"]=.1
        save(self.base/"新工程"/"design.json",self.c)
        rc=invoke("run","--project","新工程","--out","reject2")
        self.assertEqual(rc.returncode,1,rc.stdout+rc.stderr)
        self.assertEqual(read(self.base/"reject2"/"run.json")["status"],"HOLD")
        self.assertFalse((self.base/"reject2"/"mask").exists())


class Geometry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import klayout.db as k
        cls.k=k
        cls.ctx=tempfile.TemporaryDirectory(prefix="差分 pair ")
        cls.base=Path(cls.ctx.name)
        cls.full=cls.base/"fresh review"
        rc=execute(ROOT/"kit.py","run","--out",cls.full,cwd=cls.base)
        if rc.returncode:
            raise RuntimeError(rc.stdout+rc.stderr)
        cls.gds=cls.full/"mask"/"review.gds"
        cls.contract=cls.full/"mask"/"contract.json"
        cls.devices=cls.full/"circuit"/"devices.csv"
        cls.process=PROJ/"process.json"
        cls.cfg=read(cls.process)

    @classmethod
    def tearDownClass(cls):
        cls.ctx.cleanup()

    def test_14_open_from_other_cwd_and_manifest(self):
        q=read(self.full/"check"/"readback.json")
        self.assertEqual(q["structural_checks"],"PASS")
        self.assertEqual(q["release"],"NOFAB")
        self.assertFalse(q["device_simulation"])
        self.assertEqual((q["cells"],q["blocks"],q["transistor_groups"]),(27,13,20))
        self.assertEqual((q["fingers"],q["metal_teeth"],q["interior_shared_teeth"]),(34,54,14))
        self.assertEqual((q["pads"],q["vias"],q["named_nets"],q["matched_paths"]),(45,50,46,17))
        self.assertEqual(q["gds_sha256"],hashlib.sha256(self.gds.read_bytes()).hexdigest())
        self.assertEqual(kit.verify(self.full),0)
        for file in self.full.rglob("*.svg"):
            ElementTree.parse(file)
        self.assertEqual(len(list(self.full.rglob("*.svg"))),4)
        before=kit.hashes(self.full)
        rc=execute(ROOT/"kit.py","run","--out",self.full,cwd=self.base)
        self.assertNotEqual(rc.returncode,0)
        self.assertEqual(before,kit.hashes(self.full))

    def test_15_one_master_not_a_row_of_transistors(self):
        ly=self.k.Layout()
        ly.read(str(self.gds))
        core=ly.cell("SINGLE_TEST")
        instances=list(core.each_inst())
        self.assertEqual(len(instances),1)
        master=instances[0].cell
        self.assertEqual(master.name,"OT_W144_L18_NF8")
        self.assertFalse(list(master.each_inst()))
        self.assertEqual([master.shapes(ly.layer(*self.cfg["layers"][tag])).size()
                           for tag in ("SD","G")],[11,12])
        actual=[r for r in rows(self.full/"check"/"fingers.csv") if r["cell"]=="SINGLE_TEST"]
        self.assertEqual(len(actual),8)
        for x in actual:
            self.assertEqual([float(x[k]) for k in ("Wdraw_um","Ldraw_um","Wnom_um","Lnom_um")],[146,16,144,18])
        self.assertEqual(len(set(row["master"] for row in rows(self.full/"check"/"combs.csv")
                                      if row["device"] in ("M1","M2"))),1)
        self.assertEqual(len([v for v in rows(self.full/"check"/"teeth.csv")
                        if v["cell"]=="SINGLE_TEST" and int(v["shared_channels"])==2]),7)

    def test_16_stream_netlist_and_projection(self):
        designs=rows(self.devices)
        lines=[s.split() for s in (self.full/"circuit"/"dut.inc").read_text().splitlines() if s.startswith("XM")]
        self.assertEqual(len(lines),6)
        nets=[r for r in rows(self.full/"check"/"nets.csv") if r["cell"]=="DIODE_DIFF6"]
        for d,line in zip(designs,lines):
            self.assertEqual(line[:5],["X"+d["device"],d["D"],d["G"],d["S"],"PUNIT"])
            self.assertEqual(line[5:],[f'WF={float(d["Wf_um"]):g}u',f'L={float(d["L_um"]):g}u',"NF="+d["NF"]])
            for pin in "DGS":
                self.assertEqual([r["net"] for r in nets if d["device"]+"."+pin in r["terminals"].split()],[d[pin]])
        self.assertTrue(all(float(r["delta_um"])==0 for r in rows(self.full/"check"/"matched_paths.csv")))
        q=rows(self.full/"check"/"coupling.csv")
        self.assertEqual(len(q),4)
        self.assertTrue(all(float(v["extra_um2"])==0 for v in q))
        self.assertIn("CB OUTP OUTM 12p",(self.full/"circuit"/"diff.cir.in").read_text())

    def mutate(self,tag,change,expect):
        k=self.k
        ly=k.Layout()
        ly.read(str(self.gds))
        layers={key:ly.layer(*pair) for key,pair in self.cfg["layers"].items()}
        cell=ly.cell("SINGLE_TEST")
        change(k,ly,cell,layers)
        changed=self.base/(tag+".gds")
        ly.write(str(changed))
        result=self.base/tag
        rc=execute(L/"scripts"/"readback.py",self.process,self.devices,changed,self.contract,result,cwd=self.base)
        self.assertEqual(rc.returncode,2,rc.stdout+rc.stderr)
        reason=read(result/"failure.json")["reason"]
        self.assertIn(expect,reason)
        self.assertFalse((result/"readback.json").exists())
        print("NEGATIVE",tag,"REJECTED",reason,flush=True)

    def test_17_short_D_to_S(self):
        self.mutate("short",lambda k,ly,c,m:c.shapes(m["U"]).insert(k.DBox(-180,-7,180,7)),"SHORT")

    def test_18_open_gate_contact(self):
        self.mutate("open",lambda k,ly,c,m:c.shapes(m["VG"]).clear(),"OPEN G")

    def test_19_missing_comb_tooth(self):
        def change(k,ly,c,levels):
            s=ly.cell("OT_W144_L18_NF8").shapes(levels["SD"])
            picks=[obj for obj in s.each() if obj.box.width()>obj.box.height()]
            self.assertEqual(len(picks),9)
            picks[3].delete()
        self.mutate("lost_tooth",change,"wrong number of comb shapes")

    def test_20_extra_foreign_projection(self):
        self.mutate("overlay",lambda k,ly,c,m:c.shapes(m["U"]).insert(k.DBox(-180,-7,4,7)),
                    "foreign U projection")

    def test_21_missing_pad_opening(self):
        self.mutate("opening",lambda k,ly,c,m:c.shapes(m["FV"]).clear(),"missing FV")

    def test_22_odd_comb_and_alternate_layer_map(self):
        alt=self.base/"alternate"
        alt.mkdir()
        p=read(self.process)
        for layer in p["layers"].values():
            layer[0]+=83
        p["dbu_um"]=.005
        p["stack"]["open_fv"]=False
        p["test"]["one_nf"]=3
        save(alt/"process.json",p)
        data=rows(self.devices)
        for r in data[:2]:
            r.update(NF=3,Wtotal_um=432)
        table(alt/"units.csv",data)
        target=alt/"result"
        rc=execute(ROOT/"kit.py","run","--geometry-only","--devices",alt/"units.csv","--project",alt,"--out",target,cwd=self.base)
        self.assertEqual(rc.returncode,0,rc.stdout+rc.stderr)
        self.assertTrue(all(row["opening_um"]=="none" for row in rows(target/"check"/"pads.csv")))
        self.assertEqual([row["sequence"] for row in rows(target/"check"/"combs.csv")
                           if row["device"] in ["M1","M2"]],["DSDS","DSDS"])
        q=read(target/"check"/"readback.json")
        self.assertEqual((q["dbu_um"],q["matched_paths"]),(.005,14))

    def test_23_bare_stack(self):
        alt=self.base/"bare"
        alt.mkdir()
        p=read(self.process)
        p["stack"].update(pad_mode="bare",open_fv=False)
        save(alt/"process.json",p)
        result=alt/"output"
        rc=execute(ROOT/"kit.py","run","--geometry-only","--project",alt,"--out",result,cwd=self.base)
        self.assertEqual(rc.returncode,0,rc.stdout+rc.stderr)
        q=read(result/"check"/"readback.json")
        self.assertEqual((q["vias"],q["blocks"],q["matched_paths"]),(0,12,2))
        self.assertNotIn("amp",q["classes"])
        self.assertFalse((result/"check"/"differential.svg").exists())

    def test_24_tamper_and_pin_mismatch(self):
        copies=self.base/"copy"
        copies.mkdir()
        data=rows(self.devices)
        path=copies/"bad.csv"
        data[0]["D"]="OUTP"
        table(path,data)
        with self.assertRaisesRegex(ValueError,"pin contract"):
            stack_rules.load_devices(path,self.cfg)
        data=rows(self.devices)
        data[0]["m"]="4"
        table(path,data)
        with self.assertRaisesRegex(ValueError,"once"):
            stack_rules.load_devices(path,self.cfg)
        save(copies/"manifest.json",dict(schema=1,release="NOFAB",sha256=kit.hashes(copies)))
        path.write_text("changed",encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"changed"):
            kit.verify(copies)

    def test_25_wrong_layer_and_provenance(self):
        self.mutate("foreign_layer",lambda k,ly,c,m:c.shapes(ly.layer(243,99)).insert(k.DBox(0,0,1,1)),"unknown stream layer")
        p=read(self.process)
        p["mode"]="LOCAL_REVIEW"
        with self.assertRaisesRegex(ValueError,"provenance"):
            stack_rules.load_devices(self.devices,p)


    def test_26_gate_rung_and_shifted_tip(self):
        def change(k,ly,c,m):
            master=ly.cell("OT_W144_L18_NF8")
            shape=next(z for z in master.shapes(m["SD"]).each() if z.box.width()>z.box.height())
            box=shape.box
            if box.left < -9000:
                box.right-=100
            else:
                box.left+=100
            shape.box=box
        self.mutate("short_tooth",change,"channel tip")
        def delete_rung(k,ly,c,m):
            master=ly.cell("OT_W144_L18_NF8")
            shape=next(z for z in master.shapes(m["G"]).each() if z.box.width()>z.box.height() and z.box.height()>1600)
            shape.delete()
        self.mutate("gate_gap",delete_rung,"wrong number of comb shapes")

    def test_27_bare_with_windows_and_tlm_repeat(self):
        alt=self.base/"bare_window"
        alt.mkdir()
        p=read(self.process)
        p["stack"].update(pad_mode="bare",open_fv=True)
        p["test"]["repeats"]=2
        p["die"]["height_um"]=4250
        save(alt/"process.json",p)
        target=alt/"result"
        rc=execute(ROOT/"kit.py","run","--geometry-only","--project",alt,"--out",target,cwd=self.base)
        self.assertEqual(rc.returncode,0,rc.stdout+rc.stderr)
        q=read(target/"check"/"readback.json")
        self.assertEqual((q["vias"],q["blocks"],q["classes"]["tlm"]),(0,21,18))
        self.assertTrue(all(x["opening_um"]=="64" for x in rows(target/"check"/"pads.csv")))

    def test_28_width_and_edge_rejection(self):
        for label,bad in [("edge",{"height_um":400}),("grid",{"width_um":50})]:
            dest=self.base/label
            dest.mkdir()
            p=read(self.process)
            p["die"].update(bad)
            save(dest/"process.json",p)
            rc=execute(ROOT/"kit.py","run","--geometry-only","--project",dest,"--out",dest/"result",cwd=self.base)
            self.assertNotEqual(rc.returncode,0)
            self.assertIn("die too small",rc.stdout)
        alt=self.base/"thin"
        alt.mkdir()
        p=read(self.process)
        p["geometry"]["signal_wire_um"]=7
        save(alt/"process.json",p)
        with self.assertRaisesRegex(ValueError,"worst width"):
            stack_rules.load_process(alt/"process.json")

    def test_29_comb_plan_to_fresh_GDS(self):
        dest=self.base/"odd"
        dest.mkdir()
        rc=execute(L/"scripts"/"plan_comb.py",self.process,720,18,"--coupon",dest/"process.json",cwd=dest)
        self.assertEqual(rc.returncode,0,rc.stdout+rc.stderr)
        plan=json.loads(rc.stdout)
        self.assertEqual(plan["metal_teeth"],6)
        rc=execute(ROOT/"kit.py","run","--geometry-only","--project",dest,"--out",dest/"result",cwd=dest)
        self.assertEqual(rc.returncode,0,rc.stdout+rc.stderr)
        ly=self.k.Layout()
        ly.read(str(dest/"result"/"mask"/"review.gds"))
        mb=ly.cell("OT_W144_L18_NF5").bbox()
        self.assertEqual(plan["unrotated_bbox_no_leads_um"],[mb.width()*ly.dbu,mb.height()*ly.dbu])
        self.assertEqual(read(dest/"result"/"check"/"readback.json")["interior_shared_teeth"],11)

    def test_30_digest_and_local_separation(self):
        modified=self.base/"process-alt.json"
        cfg=read(self.process)
        cfg["reference"]="fictional alternative"
        save(modified,cfg)
        output=self.base/"contract_change"
        rc=execute(L/"scripts"/"readback.py",modified,self.devices,self.gds,self.contract,output,cwd=self.base)
        self.assertEqual(rc.returncode,2)
        self.assertIn("hashes differ",read(output/"failure.json")["reason"])
        local=self.base/"local"
        local.mkdir()
        cfg["mode"]="LOCAL_REVIEW"
        save(local/"process.json",cfg)
        rc=execute(ROOT/"kit.py","run","--geometry-only","--project",local,"--out",local/"result",cwd=local)
        self.assertNotEqual(rc.returncode,0)
        self.assertIn("explicit --devices",rc.stdout)


    def test_31_isolated_master_and_terminals(self):
        unit=self.full/"check"/"unit"
        q=read(unit/"audit.json")
        self.assertTrue(all(z["delta_dbu2"]==0 for z in q["masks"].values()))
        p=rows(unit/"ports.csv")
        self.assertEqual([(v["port"],v["role"]) for v in p],[("D","SD"),("G","G"),("S","SD")])
        ly=self.k.Layout()
        ly.read(str(unit/"unit_NOFAB.gds"))
        self.assertEqual(ly.cells(),1)
        top=ly.top_cell()
        for row in p:
            region=self.k.Region(top.begin_shapes_rec(ly.layer(int(row["layer"]),int(row["datatype"])))).merged()
            pt=self.k.Point(*(round(float(row[axis])/ly.dbu) for axis in ["x_um","y_um"]))
            self.assertEqual(sum(b.inside(pt) for b in region.each()),1)
        target=self.base/"m1"
        rc=execute(L/"scripts"/"isolate.py",self.process,self.devices,self.gds,self.contract,
                   "OT_W144_L12_NF4",target,cwd=self.base)
        self.assertEqual(rc.returncode,0,rc.stdout+rc.stderr)
        self.assertEqual(read(target/"audit.json")["channels"],4)
        rc=execute(L/"scripts"/"isolate.py",self.process,self.devices,self.gds,self.contract,
                   "DIODE_DIFF6",self.base/"no_macro",cwd=self.base)
        self.assertEqual(rc.returncode,2)
        self.assertFalse((self.base/"no_macro").exists())


if __name__=="__main__":
    unittest.main(verbosity=2)
