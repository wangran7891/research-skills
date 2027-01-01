# V12 neutral bottom signal access-track packer (REVIEW / NOFAB)
A narrow geometry-routing utility for source-defined TFT cell access. This is a source-neutral demonstration, not a production PDK, device PCell, standard-cell library, global router, electrical improvement or manufacturing signoff.

## Contract
A flat rectangle source (fixtures/varied.json) supplies literal net IDs on existing SD/G/U source rectangles, lower-layer pin points inside actual source rectangles, bounded candidate landings and local access windows, registered actual channel-gap rectangles, explicit descending horizontal track Y coordinates and overall bounds. Explicit integer-coordinate process parameters include DBU, complete layer/datatype map, wire width, spacing, cut size, cut separation, enclosure, foreign via clearance, max channel gap, and all search limits. Geometry uses square-end Manhattan wires and paired cuts directly between SD-U or G-U (distinct via layers). Use only with a stack where those pairwise via types and rectangles are physically valid. All coordinate units are the supplied DBU; the fixture uses 1 µm DBU. The 8 µm neutral illustration is NOT the user's process rule.

The source fixture has 12 varied literal signal nets and 25 physical pins, including a 3-pin net, four nested/disjoint interval groups, mixed SD/G accesses, an actual U obstruction compelling a shifted SD landing (DATA_Q from x=20 to x=38), and an actual isolated SD/G/SD device channel. The source rectangles, independent obstacle net and device terminal names remain unchanged. Tracks carry only the span needed to connect their selected drops. Local lower-metal L segments and paired-cut pads join actual source conductors to U stems; horizontal U only runs from first to last drop. Both alternatives route the same netlist/geometry/obstruction.

## Allocation
- exact_intervals is sorted start/end coloring on fixed swept interval envelopes expanded by clearance: assign to a free track or open one. This yields the optimum count for unconstrained independent identical tracks with a one-dimensional conflict relation. 80 tiny independent random interval sets checked against brute-force chromatic feasibility.
- The actual constrained solver does not trust that answer as a universal routing solution. It enumerates supplied landing combinations at each track, builds actual lower L/landing/U vertical and horizontal rectangles, two cuts per pin, checks foreign metal and cut clearance, explicit windows and bounds, U versus real channels, and registered S/D face gaps under G. It tries increasing top-prefix sizes and backtracks with deterministic most-constrained-net selection and literal-name tiebreaking. Dedicated mode uses a unique track per net. Shared mode can put disjoint legal footprints at the same Y. Search caps and absent solutions are HOLD; they are not global infeasibility claims.
- The interval-color result in allocation JSON is for conservative fixed first-landing envelopes only, not a claimed lower bound under arbitrary alternative landings. Constrained track-prefix optimum applies only inside this finite candidate grid if exhaustive search completed below caps. No maze detours, lower-layer crossings around obstacles, arbitrary via arrays, nonrectangular geometry, cross-layer dielectric/active/ESL models, differential matching, PEX or timing. This tool does not place transistors, certify channel widths or derive a circuit netlist. Production layout must use its own process and source data.
- Clearance is rectangular L-infinity separation. Same connected net geometry may merge/touch; arbitrary same-net notch/min-area rules, etch/overlay process corners and via resistance are outside this check. Channel detection is an explicit rectangular face-gap check within the stated maximum, not general transistor extraction.

## Reproduce
Python 3 + klayout Python package (no hardcoded local paths in executable). From this directory:

    python make_fixtures.py
    python packer.py fixtures/varied.json packed evidence/packed
    python packer.py fixtures/varied.json dedicated evidence/dedicated
    python independent.py fixtures/varied.json evidence/packed/layout.gds evidence/packed/readback.json
    python independent.py fixtures/varied.json evidence/dedicated/layout.gds evidence/dedicated/readback.json
    python packer.py fixtures/blocked.json packed evidence/blocked
    python regression.py
    python preview.py

Use a new output directory for a different input; do not interpret stale layouts as current. Reader is a separately implemented KLayout GDS re-read; it does not import the allocator or depend on allocation JSON for connectivity. It builds real connected components from touching same-layer boxes and enclosed CUT transitions, seeds net identities from frozen source rectangles, checks opens/shorts, foreign metal/cut clearance, source preservation, exact two-cut landing groups, actual G-covered gap set, and absence of U over real channel. Not a foundry LVS/DRC. Source-only blocked negative has no completed layout.

## Actual independent readback results
| Metric (geometry only) | 12 dedicated tracks | 3 packed tracks |
|---|---:|---:|
| Signals / pins | 12 / 25 | 12 / 25 |
| Actual components incl. obstruction/device terminals | 16 | 16 |
| actual cut rectangles | 50 | 50 |
| registered channel gaps | 1 | 1 |
| bbox (µm) | 1500 × 251 | 1500 × 107 |
| bbox area (µm²) | 376500 | 160500 |
| merged U metal area (µm²) | 46804 | 31956 |
| independent readback | PASS | PASS |
BBox area fell 57.37%; U metal union area fell 31.72%. Track count fell 75%. These are geometry metrics, not extracted parasitic/electrical effects. SVG is a same-scale visualization of actual GDS. Independent negative GDS mutations detect shorts, one missing cut (despite surviving connectivity), U over real channel, and an added phantom S/D gap under G. A physically blocking U bar gives bounded HOLD; search-cap injection also gives HOLD. See evidence/regression.json. All fixtures were newly invented, with no project or benchmark data; no simulations or network access.
