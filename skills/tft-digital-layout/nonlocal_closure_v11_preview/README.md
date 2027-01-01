# V11 bounded mixed-layer physical occurrence closure
**SYNTHETIC REVIEW / NOFAB.** Derived from V10, which remains unchanged. No production process, benchmark, real design, external network, or simulation used.

V10 could HOLD on a G component without an adjacent matching SD occurrence. V11 recognizes logical SD/G identity across levels and banks, preserves actual source electrode occurrence IDs, and joins individually extracted physical G components and actual SD trunks. It does not connect by metadata. Every route consists of lower-layer access rectangles, physical lower/U landing metal, profile-defined valid CUTs and a continuous U route. G components already physically connected by the inherited direct gate geometry are one component. Reused U sites are real cut groups allocated by the preceding join, not duplicate contacts.

## Design
- Before packing, classify mixed-layer nets, list source SD occurrence and G finger obligations, and reserve a profile-derived lateral via access lane in the variable width constraints (including each independent bank if the mixed identity is cross-bank). Reservation is conservative; the exact cut location is chosen from actual trial electrode geometry BEFORE the closure is committed. A lane reservation does not prove a legal cut.
- Candidate lower landing sites use actual trunk or connected G rectangles, central or lateral access, exact profile enclosure and minimum cuts. Cuts must clear **all** opposite conductor geometry, even same-name nets; all existing cuts; and actual channel gaps. Later access candidates must also clear previously installed opposite-layer cuts. Candidate additions are independently scanned for new or lost gated gaps on both axes and merged-run gaps/necks. No channel spacing waiver is extended to ordinary routing.
- Generate candidate U paths using real channel and other-net U obstacle coordinates. Compare direct/L/three-segment orthogonal alternatives by actual Manhattan centerline plus access cost. Test merged U run clearance including existing conductors and candidate landing pads. Same-net physical U site reuse is preferred implicitly by its lower cost. Outside routing is permitted only where actual geometries clear the same rules; no global pin escape claim.
- Greedy nearest legal connected-component growth, with at most 16 candidate sites per physical component. This algorithm is deterministic and finite given the inherited bound (1–4 explicit kernels, 2–4 bands each, 64 fingers). It does not perform global backtracking or a general maze search; a failed bounded closure is HOLD, not a proof that arbitrary routing is impossible. Longer orthogonal maze paths, diagonal geometry, unsupported stacks, matching/PEX, real process offsets and actual externally accessible pin strips remain out of scope. The existing native and KLayout independent extraction must PASS before a GDS candidate is reused.
- Existing external port claims are explicitly limited to contained local conductor metal. No invented extension or same-side external access claim. Geometry may not have physical space for a wirebond probe or another cell's routes.
- Dual independent native and KLayout readers verify actual source D/G/S/W/L/NF identity, actual Y and phantom X/Y gaps, ordinary spacing, valid cut geometry and count, all anchored net opens/shorts, physical port metal and the exact stream geometry. V11 additionally identifies actual closure route/pad/cut rectangles and records actual route rectangular spans. A rectangle centerline sum is a geometry proxy, not a resistance or electrical performance claim.

## Run
Python 3.10+ with SciPy MILP and locally installed KLayout Python module. No network necessary.
    
    python cli.py build --spec fixtures/opposing_compete.json --profile fixtures/variable_profile.json --policy exact_stacked --out new_stack
    python cli.py build --spec fixtures/opposing_compete.json --profile fixtures/variable_profile.json --policy exact_side_by_side --out new_side
    python cli.py verify new_stack/OPPOSING_COMPETE.gds new_stack/OPPOSING_COMPETE.json --backend native
    python regression11.py fresh_evidence

KLayout may be supplied through PYTHONPATH pointing to an independently installed local dependency directory; no dependency source or benchmark case file is included. Keep each output directory new. Evidence is read-only versioned production. Neither generated plan nor source ledger is sufficient alone.

## Results
Six positive actual GDS builds PASS both independent readers (chain, mixed-finger branch, opposing cross-ties in two arrangements, competing-gate opposing cross-ties in two arrangements). Four negative actual GDS mutations fail both readers with geometry-specific findings: blocked ambiguous via/open, newly gated gap, removed closure/open Z, physical requested gate port removed. Full reports and coordinates are preserved in evidence_final; comparison.csv is generated from the independently read actual GDS.

| Same-source fixture | arrangement | bbox area (um²) | U route centerline (um) | actual closure U rectangular span (um) | cuts |
|---|---|---:|---:|---:|---:|
| Opposing cross | stacked | 24244 | 496 | 528 | 16 |
| Opposing cross | separate banks | 12168 | 401 | 441 | 16 |
| Opposing compete | stacked | 24940 | 475 | 511 | 16 |
| Opposing compete | separate banks | 22464 | 487 | 519 | 16 |

The separate bank is smaller for both sources, but in the competing-gate case has longer U routing: the compact arrangement must be compared under the same frozen source and rules rather than universally preferred. Both alternatives contain four real mixed-layer joins (8 effective via groups with two cuts per site). Opposing competing G fragments that become a single physical G component by the direct links are not given needless cuts.

Progress: V11 complete as a bounded synthetic preview, not a released manufacturing skill. Next: independent review of source and real process-specific application only when authorized; actual net-driven preplacement landing slots and backtracking over mutually obstructing nets remain engineering improvements.
