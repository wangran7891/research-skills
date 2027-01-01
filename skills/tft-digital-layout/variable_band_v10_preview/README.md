# V10 variable-width layered electrode occurrence packer

**SYNTHETIC REVIEW / NOFAB.** Separate source-neutral engineering preview.
V9 and installed skills unchanged. No protected graph, real fabrication
process, transistor simulation, official foundry verification or electrical
performance claim.

## What is new

V9 fixed maximum-width pitch and a narrow candidate-order beam can reject a
valid local multiband topology. V10 does not just enlarge that beam.

1. Each source D/S finger belongs to two independent physical electrode
   occurrences, not abstract rail labels. Enumerate every **consecutive
   endpoint-block order** on each face (leave no endpoint block unfinished).
2. At each shared electrode level, enumerate topological interleavings of
   opposite face orders, respecting the common subsequence. One interval per
   physical occurrence: distinct nets may not interlace. Missing groups on one
   face do not force an arbitrary slot assignment on the other face.
3. Each horizontal separation is a physical integer difference constraint,
   using the earlier actual Wf plus metal clearance and reserved gate access.
   Longest paths yield the least enclosing width for a complete feasible order.
   A positive directed cycle is infeasible. This is not a fixed-pitch slot grid.
4. At that minimum width, integer linear optimization minimizes total
   projected local electrode-trunk span with independent opposite-face
   widths. The solver uses validated integer coordinates; if the optimizer
   fails or times out, the already feasible longest-path solution is retained.
5. For opposing kernels compare a physical stacked arrangement with an
   independent bank arrangement. The latter evaluates all kernel orders,
   and rejects merged same-level occurrences if their actual projected
   intervals overlap another net. Existing proven V9 SD face geometry, exact
   mixed per-finger L and gate/route construction remain in use. Same-role
   repeated rail occurrences are only connected through actual independently
   verified U/CUT joins (or an actual continuous common SD island).
6. Compare actual geometries, not just order scores. A placement solver
   success is not a routing or fabrication guarantee. If gate closure or
   via access fails, try visibly different candidate rank or explicit bank
   arrangement; preserve the HOLD rather than relaxing a rule.

The exact ordering search is **bounded**: explicit 1–4 kernels, 2–4 bands per
kernel, 64 total fingers, up to 12 simultaneous fingers per exact local band;
50000 DFS states for per-band order enumeration, 20000 overall transition
visits and up to 16 compact finalists per kernel. A truncated search is
marked nonexhaustive. Per-order minimum width is exact for the conservative
separation inequalities, not an all-geometry global optimum. Trunk MILP has a
3-second per-candidate time limit; "trunk_optimal" is true only for solved
fixed-width finalist. Separate banks optimize each local kernel then check
actual common rail projection. Neither independent bank solve nor retained
finalists guarantee global area/route optimum. No generic global router,
nonadjacent SD-G gate closure, arbitrary folded SD topology, all process
layers or multi-cell pin-strip accessibility claim.

## Run

Requires Python 3.10+, SciPy with milp, and locally available KLayout Python
module for dual-reader evidence. No network access needed when packages exist.

    python cli.py build --spec fixtures/branch8.json --profile fixtures/variable_profile.json --policy exact_stacked --out new_branch8
    python cli.py build --spec fixtures/opposing_branches.json --profile fixtures/variable_profile.json --policy exact_side_by_side --candidate-rank 1 --out new_side
    python cli.py verify new_branch8/BRANCH8.gds new_branch8/BRANCH8.json --backend native
    python regression10.py --out fresh_regression

Legacy V9 baseline policies preserved: stacked, side_by_side, side_grouped.
New policies: exact_stacked (default), exact_side_by_side. For old very wide
uniform designs use the original bounded fixed policy if exact search HOLDs.
A build writes into a new output directory; use a new directory for each
alternative. Check both native and KLayout report status before reuse.

Required source schema identical to V9: name, D/G/S, W_drawn, L_drawn (scalar
or explicitly ordered list per NF), NF. The kernel lists must partition all
source devices exactly once and declare root and orientation; aliases must
be explicit. Literal D/G/S source terminals preserved, never exchanged for
symmetry. W/NF must be an exact integer-grid division; preserve W and exact
L for each finger. Explicit synthetic process profile, not real PDK. All
lengths must be explicitly allowed. Uniform and mixed profiles supported.
Gate overlap is calculated per actual L using the profile rule, not model
or fabricated etch guesses.

## Evidence and independent verification

evidence_v10_final has the primary 11 actual/dual-read positives, 7 negatives,
2 expected bounded/invalid HOLD outcomes and complete source geometry plans,
actual SVGs and reports. Verifier compares independently read actual GDS
extracts (not merely optimizer coordinates), verifies source identity and
literal terminal map including the independently recovered W/L/NF per finger,
projected occurrence interval order/trunk span, exact intended Y gaps,
nonadjacent phantom X gaps, U exclusion, valid cut enclosure/count/spacing,
electrical components/opens/shorts and real local port metal. The report
does not imply globally routable, fixed-height standard-cell access.
Negative GDS mutations exercise actual missing/changed metal and a
false per-finger ledger; the verifier must reject both native and KLayout.

See REPORT.md and comparison.csv. In particular, V10 rescues a V9 HOLD and
reduces area in some cases, but is not uniformly better. Preserve the
actual smaller verified alternative when comparing real source candidates.

Original V9 source retained as read-only origin. No live skill files changed.
The package excludes transient trial directories and old run evidence; they
remain in the working version directory for traceability. Hash manifest is
for the curated portable package, not the transient trials.
