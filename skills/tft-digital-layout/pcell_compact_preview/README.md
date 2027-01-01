# V4 compact role-aware digital placement preview

**REVIEW / NOFAB, fixed V2 synthetic rule profile only.** This is a separate digital preview, not V3 larger-profile generalization, not fabricated R7 layout, no real process data or simulations. Previous V2/V3 and existing live skills unchanged.

## Why the small lateral SD tabs were present

The V2 generic linear-chain primitive exposed each SD electrode with a lateral latch/tab whether or not the node required a connection outside the electrode. This makes placing arbitrary local circuitry convenient but wastes width in a closed logic cell. In particular the NAND series node X needs only the *same physical SD electrode* between its two adjacent transistors, not a side branch into the intercell wiring corridor. VSS and VLOGIC connect to rails; unused side probes/tabs need not protrude when a probe/placement marker is already available inside their physical electrodes. The output Y and actual A/B inputs do require access to other cells.

V4 generates topology-aware electrode faces and local access only when role demands it. Each physical SD junction remains genuine co-planar shared SD. All source W/L/NF/load/rail roles and y heights are preserved, with actual core electrode probe regions retained inside the metal. No active/gate/contact coverage removed. External signal strips A/B/Y remain in the VSS-side access region; nearest G→U→SD conversion stays by each transistor at the shortest legal selected local via separation. The load G connection uses a same-X U route to VTUNE, not a trip into the lower intercell band. The internal X junction has no U wiring or external strip. Pad/rail connections and output connector remain mandatory geometry.

## Three rail roles

The connection graph is explicit, no diode connection or polarity assumption. From bottom VSS, one/two series pull TFTs end at output Y; load TFT D=VLOGIC, G=VTUNE, S=Y. Thus VSS is the return reference rail, VLOGIC is the load supply, VTUNE is a separately adjustable load-gate bias, all three distinct X-oriented physical SD rails. Not an inference about arbitrary unipolar threshold or correct logic voltage. No truth-table or drive-current claim. Facing rows mirror VSS inward and preserve independently connected upper rail roles using outer power stitches. Only intentional intercell signal tracks occupy the shared routing corridor.

```
VTUNE  =================================== load gate bias X rail
VLOGIC =================================== supply X rail
                  | local same-X U to GLOAD
        [ LOAD ]  |         no lower-band detour
     Y <--- shared output electrode -- necessary left strip
        [ PULL A ] -- local G/U/SD -- A strip
     X  === common SD junction ===       (local probe in metal, no protrusion)
        [ PULL B ] -- local G/U/SD -- B strip
          |                 A B Y external signal strips
VSS ====================================== return X rail
             intercell U routing band (actual external connections only)
```

Diagram labels schematic only; actual rail order from low to high Y is VSS, VLOGIC at H-28..H-20, VTUNE at H-8..H; VDD terminology not inferred. Refer to readback SVG/PNG geometries for actual physical placement.

## API / usage

```sh
python cli.py build --spec example.json --out fresh_001 --backend klayout --dbu .001
python cli.py verify fresh_001/FRESH_COMPACT.gds fresh_001/FRESH_COMPACT.json --backend native
python cli.py verify fresh_001/FRESH_COMPACT.gds fresh_001/FRESH_COMPACT.json --backend klayout
python regression4.py --out fresh_evidence
```

```python
from compact import compact_inv, compact_nand, compact_logic3, compact_facing
from verify import verify
a=compact_inv("INV",12,8,height=160,tracks=(20,36,52))
b=compact_nand("NAND",12,20,8,height=160,tracks=(20,36,52))
row=compact_facing("FACING",a,b)
g,c=row.save("fresh_row","klayout",.001)
assert verify(g,c,"native")["status"]==verify(g,c,"klayout")["status"]=="PASS"
```

Uses a copy of V2 verified source profile and geometric verifier. V2 exact synthetic SD/G/U/CUT stack with L4, Wgrid4, Wf 4..32, metal width/space4, two cuts, via size/spacing/enclosure2. H>=144 on 4 µm grid, three tracks center pitch>=12, corridor fit hard checked; widths independently parameterized. Cell x width derives from widest active Wf and actual external pin count, not benchmark width. Left active boundary at 24 µm budget includes 8 µm edge, 8 µm Y strip and 8 µm gap. G via center is 8 µm beyond widest active edge, nearest SD via center 12 µm farther (actual 4 µm cut-to-other-layer clearance), external input strips pitch16 µm to ensure legal spacing between landing overhang and neighboring strip. Right edge margin 8 µm from last strip center. No proof globally area-optimal; explicit compact local topology candidate. Different production rules, arbitrary logic graph, multi-finger load/PD, generalized V3 profiles, arbitrary row routing all outside scope.

## Physical constraints and independent readback

- Source/device W/L/NF, D/G/S, polarity-independent graph, equal height and identical actual rail Y positions compared against V2 exact-source baseline for every pair. All channels Y; shared SD series junction physically verified; no U over channel. Net opens/shorts, effective cuts, ordinary width/spacing, pin access and rail face/row seams checked. Native and KLayout read both write backends at DBU 1 and .001; exact physical rectangle equality.
- Endpoint classification is explicit: external_signal A/B/Y; supply_bias independent actual rail; local_internal X probe in electrode, local_probe other internal electrode access, local_gate actual G landing. Facing-row local_access U output endpoint classified separately. Hard endpoint-role verification checks that every actual local pin matches declared physical box/role and each internal node stays local with probe. No externalized internal X.
- `sd_role_geometry`: independently read actual SD component material in cell footprint must fit per-net planned electrode/rail/necessary connection envelope. This catches extra connected dead protrusions although no electrical error. All required connector areas must be present and attached to correct net; removal fails independent physical checks. The envelope derives from explicit role-based electrode faces and route corridors; it is not a list of whatever shapes the GDS happened to contain. Local probe footprints do not expand it.
- `local_U_routes`: actual route centerline is present and conforms to declared endpoint net; standalone all U lies in local route plans, above active boundary margin/clear lower corridor. No internal X U. Facing assembly has deliberate through-track U nets only on verified corridor/seam tracks, transformed local route plans and cell-scoped SD-role constraints retained.
- Negative fixtures inject electrically harmless dead X tab (only dead geometry fails), prune precisely it (full PASS), delete mandatory Y connector (open Y + missing required geometry), split local X (real sharing fails), block through track (short), short rail roles. Honest limitations: this demonstrates role-specific pruning, not arbitrary polygon dead-code solver or full automated placement/route optimization.

Reports show area/width reduction at identical height and source, and local U centerline connection length between valid CUT endpoints, plus horizontal through-track lengths for actual facing rows. Outer rail stitch vertical distances unchanged; routes not simulated RC/extraction. Full source/evidence in final archive; exploratory directories retained outside shipped ZIP. See REPORT.md for measured values and current acceptance. General V3 profile digital placement remains HOLD until matching budgets and independent validation.
