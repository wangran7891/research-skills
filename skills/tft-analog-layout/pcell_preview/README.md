# Synthetic TFT topology-placement toolkit v2

**REVIEW / NOFAB.** This is a versioned preview of a bounded synthetic SD/G/U/CUT geometry toolkit, not an OTFT/IGZO PDK, device model, general router, PEX, or fabrication release. No production process data or simulations are used. v1 and the blind-consumer retest are unchanged; the reviewed reusable geometry patterns from the latter have been generalized here into explicit parameterized APIs. The original benchmark is retained as one of several dimension variants, rather than the only allowed geometry.

## Quick start

Requirements: Python 3.10+; pure standard library for native rectangle-GDS generation and readback; KLayout Python module for independent KLayout writer/reader and the full dual-reader regression. Matplotlib optional for PNG plots. Do not install anything or access a network as part of building a layout. Set PYTHONPATH locally if using a locally supplied KLayout package. No absolute project paths in toolkit scripts.

```sh
python cli.py build example_facing.json --out new_facing --backend klayout --dbu .001
python cli.py verify new_facing/FRESH_FACING.gds new_facing/FRESH_FACING.json --backend native
python cli.py verify new_facing/FRESH_FACING.gds new_facing/FRESH_FACING.json --backend klayout
python regression_v2.py --out new_evidence
python demo.py --out legacy_examples
python negative.py --src legacy_examples --out legacy_negative
```

Output GDS coordinates are scaled exactly from **integer physical micrometres** to DBU 1 or 0.001 µm. Native and KLayout readbacks independently restore integer physical coordinates; unsupported DBU, unexpected stream DBU, and noninteger physical geometry fail. V1 default `Primitive.save(...,dbu=1)` remains; CLI defaults to .001. Only flat rectangle streams supported. The default layer numbers are synthetic 1/2/3/4 and may be replaced explicitly by distinct valid layer/datatype tuples.

## API: choose topology, then placement

```python
from placement import logic3_inv, logic3_nand, logic3, device, facing_rows, multifinger_mirror
from pcell import series
from verify import verify
A = logic3_inv("INV12", Wpull=12, Wload=8, height=160, tracks=(20,36,52))
B = logic3_nand("NAND1220", Wbottom=12, Wtop=20, Wload=8, height=160, tracks=(20,36,52))
row = facing_rows("ROW", A, B)
mirror = multifinger_mirror("MIRROR", W=48, NF=3, REF="REF", OUT="TAIL", S="VSS", pair_W=12)
gds, contract = mirror.save("new_mirror", backend="klayout", dbu=.001)
assert verify(gds,contract,"native")["status"] == verify(gds,contract,"klayout")["status"] == "PASS"
```

- All v1 functions remain: `tft` (NF + 1 real alternating SD teeth), `parallel`, `series` (1–8 NF1 devices with arbitrary supported widths, independently sized lower/upper half of one physical SD junction), `diff_pair`, `mirror` (NF1), `logic_cell` (v1 diode-load two-rail connection graph only), `abut_row` (v1 rail seam demo). Prefer v2 `logic3` for enhancement-load three-rail layouts. They are distinct topologies, not interchangeable.
- `logic3(name,devices,electrodes,rail_roles=None,height=144,tracks=(20,32,44),rules=None)`: supports exactly one or two single-finger pull devices plus a single-finger explicit enhancement load. `devices` objects include name, W, L, NF, D/G/S; electrode order starts at VSS and ends at VLOGIC; terminal convention is checked exactly. The load is D=VLOGIC, G=VTUNE, S=output. All three rails are independent X-oriented physical SD components, not labels or tied sources. No diode assumption, no polarity or logic-level truth claim. Wrapper functions `logic3_inv` and `logic3_nand` supply these explicit graph identities.
- W widths are individual finger widths for logic3; widths multiple of 4 and <=32 µm. L=4; NF=1. Pull and load widths may differ; unequal-width shared core physically steps between face widths. H must be >=144 on a 4 µm grid, and all three track centers on 4 µm grid, first >=20, pitch >=12; layout checks corridor fit. Cell x-span is derived from maximum actual Wf, local lower/upper access and number of inputs. Signal strip metal is on VSS-facing side only, with actual 8×10 µm cut landing at each track; no signal pitch claims beyond this tested geometry. VSS rail at y=0..8, VLOGIC at H-28..H-20, VTUNE at H-8..H. Actual strips + clear U corridor are hard checked.
- `facing_rows(name,left,right)`: exactly one one-input logic3 plus one two-input logic3, equal height, same rails/track contract; mirror both across y=0 so VSS rail faces inward. Two horizontal continuous U intercell connections per row plus a local U output port on third track; named rail stitches remain outside cell x extents. Uses actual pin rectangles (not fixed benchmark x values). Independent seam isolation (only P/N-equivalent three rail SD seams plus intended two U tracks); no general signal router or arbitrary arbitrary row topology. Additional facing-row topology must be a new reviewed template.
- `multifinger_mirror(name,W,NF,REF,OUT,S,pair_W=None,pair_gates=('INP','INM'),pair_drains=('OUTP','OUTM'),rules=None)`: W is total device width, NF 1–16, W/NF is integer multiple of 4 <=32 µm. Two nearby identical combs with explicit reference D=G and distinct output D, same source SD component. Core dimensions and shape equality (actual reread SD/G cropped union after translation), NF+1 teeth, axis and locality verified. Local reference route employs three effective SD/G–U two-cut groups; no U over channels. With pair_W supplied, an NF1 mirrored matched diff pair is physically adjacent to mirror output/tail and connected by an actual overlapping common SD conductor. Mirror source and pair common source identities kept independent. Pair W is physical finger width; its drains and gates must be distinct from mirror supply/reference/tail. External loads and arbitrary additional circuitry are deliberately not instantiated. This checks geometric matching only, not RC/contact/gradient/threshold matching.
- Unsupported process/profile/size/topology returns HOLD (invalid schema or known input infeasibility), or independent readback FAIL (layout constraint violation). Never silently adjusts process dimensions.

## Rules and hard physical contracts

`process.synthetic.json` provides the external numeric rule schema. Only this synthetic profile is supported; validated fields must exactly agree (except layer mapping). Process nominal L4, W grid4, Wf max32, SD/G/U min width/space4, overlap2, CUT size/spacing/enclosure2, CUT-to-other/channel clearance4, two effective cuts per physical lower+upper component pair. No active or ESL, no etch/electrical scaling or process-specific rule extrapolation. Template budgets (16 µm electrode strip, 8/10/12 µm access/rail/landing/offset widths, gate access placement) are bounded geometry for that fixed profile, not generic design rules. H/tracks/widths and layer map are explicit parameters. The generator's source topology is included in the JSON contract; readback is derived only from saved GDS geometry.

Placement constraints report actual verification evidence:

- **Geometry and shared SD:** independent extraction of physical channel gap dimension/axis/overlap and D/G/S component identity; adjacent channels share one physical SD component (not electrically connected via metal bridge only). Matched mirrored pair positional relation; actual NF+1 teeth; actual multi-finger core equality, relative translation and common source/actual output-to-pair integration.
- **Rails and ports:** true 3-role physical X SD rails, ordered and distinct on electrical as well as local SD component basis; explicit power net identities; each output/input pin shape at correct VSS side, in physical cell bounds, with all required width/spacing landing regions connected to its real SD component.
- **Tracks and row placement:** reserved U corridors clear in standalone cells; in facing assembly actual U rectangular through connection and endpoints, distinct electrical net components, two effective cuts, no U over channels; seam checks on actual SD/G/U/CUT, no extra signal crossings. Mirrored VSS common seam and outer power stitch geometry checked.
- **Connectivity:** physical component extraction (SD, G, U separately), CUT eligibility and enclosure, two cuts per component pair, opens/shorts/unclaimed conductor, minimum metal geometry, SD channel-only gaps, and exact device W/L/NF. The check is conservative integer-grid teaching verification, not arbitrary-polygon foundry DRC or formal LVS/PEX.

`verify.py` reads both GDS backends; source and readback are independent of the write backend. For the final regression each positive stream is read by both, then physical rectangle lists must exactly equal each other and the generated geometry. Three representative macros are emitted at both DBUs and opposite writer backend. Actual same-net electrical checks are supplemented by positive physical overlap of SD connector with both endpoint rectangles; simply touching or near placement cannot claim completion.

## Evidence and release scope

- `evidence_final/positive` contains named GDS, JSON contract, separate native and KLayout verification reports, and SVG plots from actual KLayout readback. Original benchmark INV/NAND/facing row and mirror+diff pair are included along with new width/height/track/NF/custom-rail variants. Legacy v1 positive regression is included. 
- `evidence_final/negative` contains physical wrong-side access, rail-role short, blocked U path, reserved-track obstruction, non-overlapping SD connection, wrong DBU and missing CUT fixtures. Each has two-reader reports. `summary.json` includes explicit HOLD checks.
- `evidence_final/legacy_negative` additionally includes old negative fixture tests (fake shared SD through electrically valid U, rogue perpendicular channel, etc.). `fresh_cli` shows fresh nonbenchmark parameters through the public JSON CLI, not only hand-coded fixtures.
- `REPORT.md`, `ORIGIN.json`, `SHA256SUMS.txt` identify source lineage, verified results, limitations and exact shipped files. Prior trial directories are retained in workspace as development history, not shipped as duplicate results.

Outstanding: independent consumer retest, broader physical topology and routing, arbitrary polygon/production PDK rules, real matching/parasitic/etch models, full digital logic and analog circuit function. Nothing in the package is authorized for mask fabrication.
