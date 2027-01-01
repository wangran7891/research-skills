# Reusable template libraries (private geometry, portable tooling)

Create one versioned, immutable single-top base for each approved process/wafer/connector combination. Freeze source file hashes and explicit accepted cell names, layer/datatype/DBU, physical datum, marker placements, pad and connector contract, device/test direction and naming. Keep the exact original local design or native-source-derived GDS; never treat a similarly named stream as proof of the current native file version. If using an existing GDS export, verify the provenance and state that the native editor file was not parsed.

## What is reusable

- Wafer/die outline and alignment markers from the exact accepted source. Distinguish a boundary-only reference from physically conducting mask artwork. If source contains several outlines or unrelated drawings, select only the validated intended frame and record transform/datum.
- Device-test rows and arrays: separate TFT width/length sweeps, TLM, repeated uniformity, capacitors and reference structures; D/G/S or both capacitor electrodes probeable as defined. Preserve local probe layout, IDs, physical orientation and statistics population. Testable edge witnesses and ordinary matching dummies are distinct roles. Labels must be real readable mask glyphs where intended for fabrication, with separate named electrical terminals; native editor export/readback is required before asserting physical labels.
- Pad, via, unit-device and blank carrier/block masters, plus connector/FPC **unassigned** contacts and sample-side coordinates. Keep actual geometry and original names; pin assignment, mating orientation, current capability and routing are separate project checks. Never bake a prior circuit's net assignments, supply shorts or screen into a general base.
- Each reusable module has source hash, native-export provenance, exact roots and geometry, acceptance scope and limitations. Keep the private local GDS out of public repositories and shared skill packages. Provide neutral tooling and synthetic tests only.

## Start each new mask from the base

1. Choose the latest *accepted* base for the matching process. If only a review/no-fab template exists, state the unresolved condition; do not promote it to manufacturing.
2. Use a fresh project/version directory and make a byte-exact copy with source hash and provenance. Add circuitry in a separate child or new top assembly, reuse compatible master cells, and leave the immutable source version untouched. Import individual modules only if matching layer map/DBU, source and pin roles. Never import two different same-name cells into one design; compare real geometry/hierarchy and use a reviewed rename/mapping rather than overwrite.
3. Maintain reserved regions for tests, markers, outline and connector escape. Keep all functional channels aligned to the project direction **after** nested transforms; signed source/drain handedness may require separate checks. Add new structure IDs, intended nets, pad/label geometry and pin assignment; do not merely add a diagram or labels. Check geometry, connectivity, matching, area, current/RC, process rules and final top layout again. Preserve version and previous base for traceability.

## Tool (KLayout Python bindings)

`gds_template.py extract SOURCE.gds SHA256 OUT.gds --cell CELL_A --cell CELL_B` retains the selected master trees and no unrelated cells. Multiple independent roots are a library, not a manufacturing top.

`gds_template.py assemble SOURCE.gds SHA256 OUT.gds --config CONFIG.json` creates a new single top with explicit placements from the same stream. Example neutral config:

```json
{"top":"EXAMPLE_BASE","placements":[
  {"cell":"EXAMPLE_FRAME","xy_um":[0,0],"angle_deg":0,"mirror":false},
  {"cell":"EXAMPLE_TEG","xy_um":[100,200],"angle_deg":0,"mirror":false}
]}
```

It refuses off-grid or duplicate placements and positive-area same-layer intersections between separate components. This is a conservative assembly check, not full DRC: touching, cross-layer connections, via/cut, electrical isolation, overlay and etch are independently checked. Intentional overlapping components need a separately verified assembly, not a bypass. A component's normalized source hierarchy, direct polygon XOR, text and instance transforms are compared after stream-out; equivalent serialization may normalize a singleton array pitch. DBU and names preserved.

`gds_template.py derive BASE.gds BASE_SHA256 NEW_WORKING.gds` requires a single-top immutable base, refuses overwrite and writes a byte-identical new working GDS with receipt. Open this copy in the native editor and add circuit cells. Do not update the library base automatically. If updating the library itself, create a new version, re-audit both original component geometry and new top; do not remove old releases.

Run `python -B tests/test_gds_template.py` with a compatible KLayout Python to verify synthetic source/extract/assemble/derive cases. Tests are not actual native import, circuit simulation or DRC.


## Optional explicit native legacy stream compatibility
A normalized KLayout-generated stream can be valid yet rejected by an older editor. Inspect the exact error offset versus ENDLIB and compare native tool output (header, timestamp convention, block padding, observed record types). Do not automatically change stream metadata for an unrelated process/vendor. For the older header-3, year-offset, zero-padded format confirmed by the local reference, use:

`python scripts/legacy_stream.py INPUT.gds INPUT_SHA256 NATIVE_REFERENCE.gds REFERENCE_SHA256 NEW_COMPAT.gds --block 2048`

This is an explicit profile, not a universal diagnosis. It preserves the original, checks record types are witnessed in reference and modifies only header/year and trailing block padding; all other records remain byte-identical. Read back and compare the actual geometry/hierarchy in an independent parser, then import the candidate with the actual native editor and layer map. Until native import succeeds, state PENDING_NATIVE_TEST. New sources must not overwrite prior versions. If profile is not confirmed or user import fails, preserve log and investigate before further conversion.
