# Electrode-access interval planning

For local same-net SD contacts within a functional analog module (also applicable
to gate-local digital contacts), solve electrode access *before* assigning
upper-metal routes. Do not replace rectangular contacts with their centers.
Evaluate legal orientations/PCell placements first; for each placement, derive
safe contact windows from actual SD polygons, process grid and channel/keepout
geometry. Width and spacing remain hard rules. Do not exchange S/D unless
electrical equivalence and process orientation are confirmed.

## Executable bounded planner
Use scripts/plan_sd_intervals.py for rectangular windows. It enumerates
straight horizontal/vertical bridges across overlapping transverse access
intervals; the longitudinal ends overlap each electrode by the specified
positive amount. It can choose a noncentral access, prefer widened supply
paths when requested, handle already shared contacts, and jointly select
bridges that do not collide with each other or foreign SD. Predeclare
matched pairs and solve each pair atomically with exact reflection; an
unmatched half-pair is not a valid alternative. Candidate ranking maximizes
resolved targets, then minimizes added span and access eccentricity within
the finite candidate family. If a common electrode or route is impossible,
reposition/rotate the module, or use legal layer transitions after accounting
for landing width, contacts and parasitic costs. Do not shrink clearance to
gain area.

Run:
    python scripts/plan_sd_intervals.py contract.json --out plan.json

Input is explicit integer database units with all physical rules converted
consistently; no technology defaults. Example values are neutral test units,
not real TFT manufacturing dimensions.

    {
      "grid": 2, "min_width": 4, "min_spacing": 4, "join_overlap": 2,
      "electrodes": [
        {"id":"A.D","net":"N","box":[0,0,8,12]},
        {"id":"B.S","net":"N","box":[16,8,24,20]}
      ],
      "other_sd": [{"net":"P","box":[0,30,8,40]}],
      "keepouts": [],
      "targets": [{"id":"local-N","ends":["A.D","B.S"],"width":4}],
      "mirror_pairs": [],
      "max_states": 200000, "max_candidates_per_target": 10000
    }

- Supply every foreign SD conductor or conservative decomposition in
  electrodes/other_sd; keepouts contains explicit {box, clearance}
  records for forbidden channel, gate, via-landing, pad, or route regions.
  Zero-clearance explicit keepouts still reject touching. A rectangle
  must be a verified usable electrode access window, not a bbox of an
  arbitrary L-shaped polygon. Existing conductor geometry is not certified.
- A mirror record has targets (two target IDs), axis ("X" reflects the
  x coordinate, "Y" reflects y), and twice_axis (twice the mirror
  coordinate, in DBU). The source access windows and required widths
  must reflect exactly; net labels may differ. A pair is assigned together.
- PLAN_COMPLETE means only that every declared target has a finite legal
  bridge candidate under the supplied conservative rectangle model and
  the bounded search was completed. HOLD includes blocked windows,
  incompatible pairs, conflicts, insufficient search budget and unresolved
  local groups. Do not erase targets to obtain a pass.
- Use the returned boxes as *candidate added* SD polygons. Draw them
  into their actual circuit cell; route unresolved connections on legal
  layers without changing source nets. Before promotion, independently
  reopen actual GDS, map terminal D/S from extraction to actual SD
  components via audit_sd_locality.py, check true polygon widths/gaps,
  extra channels, vias, hierarchy and pad isolation, matched physical
  path layer/width/bends, unintended overlaps, plus applicable formal
  DRC/LVS and process corners. Compare complete macro area, routes and
  matching to at least one other floorplan. The finite bridge optimum
  does not establish the global layout optimum, nor electrical/PEX
  performance. The planner cannot yet solve diagonal, arbitrary-polygons,
  general multi-layer, full netlist-to-place-and-route, or process-corner DRC.

Regression: python -B tests/test_plan_sd_intervals.py (KLayout Python
needed for the actual GDS readback test). Includes offset intervals,
blocked center, widened paths, pair reflection, conflicting targets,
budget failure, independent exhaustive random single-target oracle,
and actual GDS open/short controls. No manufacturing assets or
private process geometry are included.

