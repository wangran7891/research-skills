# Process profile template (portable, project-local configuration)

This template contains no actual process parameters or source paths. Populate a **private project-side profile** referenced by the project's AGENTS.md or README before drawing. Do not embed project identifiers, people, absolute paths, process NDA documents, layer numbers or experimental data in the shared skill. If a value is unknown, mark UNKNOWN and state its effect; never invent a rule.

|Field|Project-specific source / value|
|---|---|
|Process family / device polarity|[actual technology, e.g. p-type or n-type TFT]| 
|Process split / fabrication rule release|[verified edition/version/date, local path or relative reference]| 
|Original accepted GDS / template|[project-relative source and SHA-256]| 
|Mask layer map|[layer/purpose/datatype and DBU from actual old GDS and rule document]| 
|Device W/L meaning|[drawn vs expected finished; finger width and count; legal W/L range; model range separately]| 
|Channel and overlap|[rule limits; drawn and DOM; CD/etch-bias tolerances and setup; overlay budget]| 
|Contacts/vias|[size, enclosure, pitch, metallurgy; stack and contact access]| 
|Spacing/line-width|[per-layer rules, same-net exceptions, orientation and manufacturing margin]| 
|Capacitor stack|[layer pair, dielectric thickness/permittivity or measured density; uncertainty, voltage rule]| 
|Pad, pin and mother-die context|[verified latest pad master, stack, opening, terminal and label layer; pin shape; boundary/current routing; test access]|
|Width quantization and finger library|[nominal W grid, smallest viable single channel, standard finger widths, min physical finger, ratio tolerance, separate L and mean CD compensation]|
|External fanout and alignment|[original contact/pin order and independent physical orientation witness, trace min/target widths, allowed routing angles, nonmanufacturing frame purpose/actual origin/diameter and marker keepout/baseline]| 
|Current density & reliability|[actual sheet resistance, via/current constraints and maximum stack voltage if known]| 
|Matching / routing acceptance|[DBU or engineering tolerance; equal-device groups, parasitic priorities, user tradeoffs]| 
|Verification scope|[authorized tools/decks, source netlist, empirical evidence, DRC/LVS/PEX status]| 
|Known rule conflict or hold|[literal conflicting rules and source; owner/factory clarification; no fabrication without resolved constraints]| 
|Current task authorizations|[read/write scope, approved output directory, any simulation or fabrication restrictions]| 

## How to use
- Identify the project through its existing local documentation. Resolve all paths relative to the project root, or use a user-authorized source path supplied at runtime. Do not assume a previous project's layout context applies.
- Maintain verified local process maps separately for different technology stacks. A layer number from one process is not a universal layer mapping; geometry valid in one stack may cause shorts or omissions in another. Treat model-validity bounds separately from manufacturing dimensions. Require verified rule evidence before signoff.
- When raw process docs cannot be shared, record non-sensitive rule identifiers or placeholders in public artifacts; keep source PDFs and empirical data local. The transferable skill is the procedure, measurement schemas and checker, not proprietary rule values.
- Maintain project-specific history, exact task IDs, known past failures and validated layout examples in the project-side profile/decision log. Do not hardcode them into shared Skill instructions. If taking the skill to another workspace, fill a new profile; preserve current project files and authored data.

## Additional physical profile fields
Record whole-mask channel axis; native printed text layer/font/size and separate non-circuit lettering versus paired optical alignment-mark process rules; minimum via count per layer pair, via-to-unrelated-metal and via-to-channel clearances; permitted interconnect-over-channel policy; ordinary width/spacing and local true-gated channel exception; netlist equivalence for legal device orientation; required pad position; per-bank process-loop outer contacts and meaningful FPC use target; digital common row height, site quantum, fixed three-rail net identities/width/offset and signal access strips if the architecture requires three rails. Values and source evidence are project-local; independent marking thresholds without evidence remain UNKNOWN, not silently approved.
