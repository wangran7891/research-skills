# V9 mixed drawn-length electrode occurrence packer

**Neutral SYNTHETIC REVIEW / NOFAB.** Separate unscored development. V8 preserved; no real project, hidden reference, official PDK, estimated etch minimum, live skill addition or push.

V9 extends V8 electrode occurrences and source kernel decomposition to explicit mixed drawn channel lengths. Scalar-L legacy profiles remain valid. Mixed profile replaces scalar L with exactly a sorted unique allowed_drawn_L list; no implicit interpolation, rescaling or guessed physical/finished translation. A source device L_drawn may be scalar or an explicitly supplied list of NF exact drawn lengths; geometry never changes its requested values. All identical and varied finger assignments are source-mapped (no claim that electrically varying fingers are equivalent to given single L).

## Run

    python cli.py build --spec fixtures/mixed_stage12.json --profile fixtures/mixed_profile.json --policy stacked --out fresh_stack --backend klayout --dbu .001
    python cli.py build --spec fixtures/mixed_stage12.json --profile fixtures/mixed_profile.json --policy side_grouped --out fresh_grouped --backend native --dbu 1
    python cli.py build --spec fixtures/mixed_per_finger.json --profile fixtures/mixed_parity_profile.json --policy stacked --out fresh_NF
    python cli.py verify fresh_NF/EXACT_FINGER_LENGTHS.gds fresh_NF/EXACT_FINGER_LENGTHS.json --backend native
    python regression9.py --out fresh_regression

Python 3.10+, local KLayout module for actual dual readback. No network. Write into fresh version directory. Explicit source JSON schema: devices name,D,G,S,W_drawn,L_drawn,NF. W total split exactly into equal Wf; NF 1..16. For mixed NF L_drawn:[3,10] with NF2 means finger0 drawn L3, finger1 drawn L10; no rounding or averaging. All lengths must belong to explicit profile allowed_drawn_L. Physical end aliases optional explicit map; kernel list exact partition of devices with actual root and up/down orientation; physical port identities explicit. Supported neutral topology V8 remains bounded 1–4 connected local kernels, 2–4 bands each, <=48 devices/64 fingers (actual 40/64 uniform tested), distinct logical net vs physical occurrence and real same-net U/CUT joins. Unsupported graph/route/profile HOLD/FAIL.

## What physically changes

For each actual band, derive its gap-zone height from maximum **used drawn L in that band**, not largest allowed profile L. Electrode level j+1 base = current base + electrode band thickness + actual maximum used gap. Every finger receives its own exact drawn L centered inside that zone (integer-grid opposite parity results in at most 0.5µm center displacement, never changing L). Source SD face rectangles extend from one actual shared trunk to their specific lower/upper channel edge, rather than blanket face or gap spanning. Consequently branches in same band may have different physical gap lengths, actual Wf, NF, mapped D/G/S unchanged. Per-band actual geometry, centers and pitches are verified.

Gate overlap per actual L = max(explicit gate_overlap_min, ceil((ordinary metal_width-L)/2),0). This is an explicit synthetic minimum geometry rule, not guessed etch/overlay margin. Shared same-net G strap in channel gap only when intersection of actual gaps physically fits min G width; otherwise use legal shared SD electrode strap/outboard G closure of V8 or HOLD. Gate branch center per finger uses its own exact gap. For opposing G straps on a central rail maintain independent G sublevels with actual continuous SD trunk. Via-to-channel rules use actual extracted gap boxes individually, strict > if profile specifies. Repeated SD rail islands are joined physically via verified outboard U and cuts, local SD-G and repeated gate closures real, no U on any actual channel.

Ordinary SD spacing can be exempted only for projected Y-facing portions fully contained in independently extracted **and declared** exact intended gap whose L is actually allowed. Unrelated narrow and nonadjacent gated gaps remain errors even if their numerical length happens to be permitted elsewhere. Verify actual shape lists by separate native and KLayout readers, exact source W/L/NF and literal terminal map, per-finger exact declared length order, actual mixed band max/pitch/centers, registered gate coverage, physical electrode clustering, actual same net rail closure and effective vias, shorts/opens and perpendicular/extra channels. No blanket gap exemption.

Legacy uniform-L profiles have identical old budget schema and behavior. V9 verifier independently re-read all seven original actual V8 positive GDS/contract pairs (read-only) with native and KLayout PASS; new uniform 12 and 40/64 cases regenerated dual PASS. Mixed profile fixtures are separately invented neutral review-only numeric inputs:
- mixed_profile.json: allowed L3/9, ordinary metal width4/space6, gate min overlap2. Actual 12-device opposing 2×4-band example uses L3 and L9 in same band, both exact at source and readback; side-packed and side-grouped comparisons actual geometry.
- mixed_parity_profile.json: allowed L3/10, min metal width8/space8, explicit gate min overlap2 gives derived registration overlap3 and2 respectively, via size/space/enclosure3, strict channel clearance>7, three cuts. Example opposing 12 device with 13 fingers, explicit literal source physical aliases, per-finger [3,10] test, local SD-G tie and repeated rail/nonlocal G joins. Odd parity centers are integer-pixel bounded and no scaling of gaps.

## Source adapter

source_adapter.py independently verifies actual source GDS and supplied source contract native+KLayout. Extracts exact literal W_drawn,L_drawn (including list), NF,D/G/S and explicit aliases; caller supplies source kernel lists and local port identities. SHA provenance retained. No guessed device extraction from arbitrary polygons or source circuit simulation.

    python source_adapter.py --gds evidence_final/explicit_per_finger/EXPLICIT_PER_FINGER.gds --contract evidence_final/explicit_per_finger/EXPLICIT_PER_FINGER.json --kernels fixtures/adapter_kernels.json --ports fixtures/adapter_ports.json --name ADAPTED_MIXED --out new_spec.json
    python cli.py build --spec new_spec.json --profile fixtures/mixed_parity_profile.json --out new_actual

Actual adapter roundtrip preserves list and exact mixed geometry; partition_suggest.py remains a source-edge partition proposal tool, not a placement guarantee. Explicit source physical aliases and repeated rails retain complete electrical closure.

## Evidence

Primary 7 actual dual-read positives: L3/9 stacked, compact-side and side-grouped; L3/10 parity/NF+alias and explicit per-finger list; uniform12 and uniform40/64. Adapter extra actual dual PASS. Negative actual misdrawn L, nonadjacent phantom G gap, blocked via (physical G too near CUT), U over channel, repeated rail opened, false explicit finger order and incorrect band pitch; six invalid numeric/profile/source/input HOLD. Existing V8 uniform readback independent checks. Actual figures, per-band plans and histograms in evidence_final. REPORT.md exact geometry/tradeoff. No design or electrical noninferiority/fabrication claim, no live skill change.
