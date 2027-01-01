# Topology-driven floorplanning

Read after the frozen schematic and process profile are available. Geometry follows circuit intent, not a generic row placement. The reusable topology rules below are starting patterns, not an inferred netlist or proof of circuit operation.

## 1. Extract a constraint graph before drawing

Enumerate real devices, exact D/G/S and capacitor terminals, external and internal nets and supply/bias references from the frozen netlist. Identify node roles from the circuit analysis: high-Z (including bootstrap gates), differential +/−, common-mode, current reference, power/return, intentional feedback, clock/aggressor. Assign every device to a functional block. A matched group must be declared before seeing the layout; do not omit a group just because it is difficult.

Enter a project-specific copy of `assets/intent.synthetic.json` as a starting schema. `scripts/layout_intent.py plan CONTRACT` checks explicit device terminal equalities and the declared topology/role inventory; it emits a placement brief by motif. It is not a universal SPICE parser. For an unrecognized or hybrid topology, inspect the actual schematic, declare the real relations and use a custom role description rather than forcing a familiar template. Preserve distinction between direct nets and capacitive/controlled paths. Never silently merge the two outputs or a split tail.

## 2. Placement patterns (choose only applicable ones)

| Motif | Core placement | Route and matching priorities |
|---|---|---|
| Input differential pair, shared or split tail | Adjacent same-orientation matched units around axis; shared tail on axis if actually shared, split tails matched in equivalent environments | Short matched source access, matched each drain, input pins toward quiet side; avoid output/input coupling; no forced merge of split-tail nets |
| Current mirror / ratioed bias | Reference and output units in compact array, same unit W/L and orientation if topology permits; reference diode branch and bias distribution near gates | Source rail voltage drop, contact access and drain-voltage mismatch; current ratio is not guaranteed by W ratio. Preserve reference terminal identity, use proportional unit counts |
| Cross-coupled load | Locate matching loads close to differential outputs, equivalent access; crossing at symmetry axis if permitted | Keep reciprocal feedback paths matched in R/C, direct vs capacitive links exactly as schematic; output path not accidentally tied to opposite phase |
| Bootstrap / capacitive feedback | Put paired C near actual sensitive terminal; choose plate geometry and port orientation from stack | Short floating gate connection, match intended C and parasitic paths; route apart from unrelated output and input. A bootstrap cap is open at DC, not a DC wire |
| CMFB | Place sensing devices symmetrically near sampled outputs; reference device near pair; correction node near actual actuator | Equal sensing loading, high-Z control local, no extra sensing via unintended pad, preserve common-mode loop vs differential loop |
| Cascode / cascade / buffer | Place each stage by signal flow; nest local branch stacks or use separate stage corridors; buffer near load/pad | Short high-Z interstage nodes; low-Z/high-current route to load; matched branch access, independently verify feedback loops; raw and buffered output are separate nets |
| Intentional input neutralization | Keep matched neutralization capacitors near actual input and specified feedback endpoints | Avoid uncontrolled IP/OP overlap that changes target capacitance. Do not substitute buffered endpoints for raw output; pair and baseline comparison |
| Capacitor pair or array | Equal unit plates with consistent orientation, paired edges, identical landing/contact and spacing | Match upper/lower plate parasitics, fringe/pads and common buses; use split/dummy only if supported by process |

## 3. Candidate placement and routing

1. Choose symmetry axis, unit device library, pins, quiet corridor and supply/return paths. Cluster strong local connectivity, but keep input/output aggressors separated. Define block order and reserve capacitor/via and escape area.
2. Sketch two credible placements for critical groups (e.g. close mirror vs two-dimensional common centroid). Compare *terminal access*, not just bounding-box size. Larger common-centroid arrays may add unwanted resistance and capacitance. Only demand mirrored geometry for electrically homologous roles.
3. Route matched first, then high-Z feedback, supply/current, bias and peripheral fanout; adjust placement instead of routing long meanders. Use same metal where short and legal; crossings at explicit legal vias/alternate layers. At each iteration route in the context of neighboring conductors. Pin/marker/guard constraints are hard constraints.
4. Freeze the real matched-net paths and expected groups; compare the generated GDS using independent readback, then run the budget and matching checks. A visually attractive plan, a passing plan JSON or an equal centerline length is not layout evidence.
5. Select only candidates with all hard geometry/connectivity requirements satisfied; compare matched errors, worst-case RC/voltage budgets and area. Never balance a process violation with a smaller area. If no feasible member exists, report the offending constraint; do not hallucinate a favorable result.

For proportional matching use [ratio-matching.md](ratio-matching.md); for routing RC and sensitivity [parasitic-budget.md](parasitic-budget.md); for actual geometry [verification-contract.md](verification-contract.md).
