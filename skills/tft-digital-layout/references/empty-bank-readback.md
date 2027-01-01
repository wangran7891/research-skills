# Empty one-sided signal bank, before placement

Apply only to a single standalone master with a common cut, rectangular Y channels, no patterned active, one top interconnect U and vertical SD or expressly authorized G access stems. Use the approved process file and a signed terminal table. Handle other stacks separately and keep this result on HOLD. Never infer supply roles from screen position or derive a new reference by relabeling extracted wires.

## Order of work

1. Freeze all terminal identities, W per finger, L, count, orientation, allowed shared plates, independent biases, row pitch candidates and complete swept track rectangles. Separately retain the SHA and history of the schematic and process input. Treat a master and a placed routing witness as different contracts.
2. Intersect reachable electrode intervals before placing bridges. Face shared electrodes toward one another, distribute networks across the intermediate rail, and put a select terminal near its consuming branch. For a compound gate remove access extensions from internalized child pins. Close local networks above the reserved corridor. Compare feasible orientations and contact sites on actual cells. Reduce an upper rail gap only where enclosure, access, channel and spacing checks still pass. Use the hardest member when setting the common row frame.
3. Keep every external track clear across the master including edge clearance. Only vertical signed lower-layer ports and straight feeds to the facing rail enter this bank. Do not preplace external cuts or U. Do not expose an internalized pin. Never route a signal on unauthorized gate material.
4. Read the saved master and run the screen below. Then extract every channel independently, compare its signed terminal faces and counts, and run actual process checks. Apply mirrored transforms to physical ports. Only overlay identical-role rails. Place real transmitters and receivers, route through occupied masters, access all local pins at once and check actual pair landings and adjacent tracks. Repeat after removing one landing, shifting a mirror and inserting a wrong-net bridge on disposable test copies.
5. Separately report empty lanes, parallel through signals, simultaneous local stubs, independent edge exits and cross-row connections. Compare area, actual internal paths by net, contact count, foreign overlap and the worst observed detour with the same frozen baseline. A shorter total can conceal a longer control path. Do not infer delay or yield from geometry.

## Contract extension

Use [the conductor contract](row-bank-geometry-gate.md) with a single row, exact drawn bbox, one common cut and no witnesses. Use KLayout Python bindings. Keep signals as full-height rectangles across the bank. List all internal nets and set internal_forbidden_layers to SD, G and U. Require min_free_tracks equal to the full number of signed tracks. Declare the following additional fields inside an object named empty_bank. Dimensions are positive integer DBU unless marked otherwise.

| Field | Meaning |
| --- | --- |
| expected_tracks, expected_fingers | Complete frozen counts |
| channels | List of id, axis Y, box_um [x,y,X,Y] for every finger, in physical micrometers |
| no_patterned_active | Must be true for this applicability |
| cut, cut_pitch, cut_axis | Square access cut side, pair center separation and X or Y direction. This variant expects an existing neighbour at that pitch along one axis for each body cut. |
| min_cut, min_gap, via_channel | Cut side minimum, minimum edge gap and strictly exceeded channel clearance |
| landing | [width,height] of the paired upper landing fully supported within the lower port |
| wire_min, stem_min, stem_space | Wire minimum, vertical strip minimum width and clearance |
| gate_signal_nets | Explicit approved list, empty by default in the design process. The key is required. |

Provide exactly three signed anchors per id. Append _lo and _hi for opposite SD faces and _gate for the controlling G within the gap. Take anchor net names from the frozen schematic and signed orientation. Enclosures, valid pairs, U spacing and foreign-via clearance come from the parent contract. Use on-grid symmetric templates.

~~~text
python scripts/audit_empty_bank.py master.gds master_contract.json --out new_report.json
python -m unittest discover -s tests
~~~

Exit zero and PASS_EMPTY_MASTER_SCREEN cover this master screen only. HOLD returns code 2 for a rejected contract or geometry. Use a new report path. Inspect every reported issue including upstream issues before selecting a new layout. Clearance expansion is conservative at diagonal corners. Neighbour presence does not prove same-landing coverage. The process checker must still verify each physical landing group, all applicable widths and spacing, ordered plate orientation, mask stack and every potential uncontrolled channel. Pair tests place landing templates independently on each track and check coexistence with neighbouring straight tracks. They do not connect distinct pins to a common wire. Separate simultaneous routing readback is mandatory. Unit tests are dimensionless regressions. No private GDS or process is distributed with this checker.

## Bare mirrored rail interface

A shared rail can coincide exactly while nearby internal U polygons touch across rows or distinct cut arrays collapse into each other. Screen every intended orientation and placement. If a pair fails, try another legal order or offset at fixed pitches and repeat on the saved GDS. A matched pair in one direction provides no evidence for the opposite edge. Require a separate graph and physical rules check even when the interface is clear.

~~~text
python scripts/audit_rail_interface.py masters.gds bare_pair.gds pair_contract.json --out fresh_pair_report.json
~~~

Use a bare pair with individual direct R0/MX master references and no added parent metal. A placed routing witness is a separate test. The contract requires master_sha256, pair_sha256, dbu_um, cell (pair top), layers with distinct G, SD, U, CUT layer/datatype pairs, and spacing with positive integer DBU clearances for G, U and CUT. Supply the named shared net in net, the common role in role and a shared rectangle [x,y,X,Y] in shared. Provide faces keyed by master name. Each face contains its rail name, role and full local SD rectangle in box. Supply lower and upper lists of instances in increasing x order with cell, orient, x, y, port and net. The instance port is the signed rail name mapped to the global net. Origins and bounds use integer DBU. Freeze those fields independently of the test drawing.

PASS_RAIL_INTERFACE_SCREEN checks the literal transforms, union of child metal, full-width SD seam and non-SD cross-row spacing, including lost cuts. Other layers are conservatively isolated even when both are on the shared rail. It does not infer voltage equivalence or check internal SD connections outside the seam. Reject a failed contract, ambiguous rail role or collapsed via group. Confirm each unique net, all other cut clearances, devices and real routed signals separately.


