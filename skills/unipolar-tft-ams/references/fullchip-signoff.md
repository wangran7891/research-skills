# Full-Chip Sign-Off & Holistic Acceptance Standard

> Historical multi-rail SAR/digital or mixed-signal examples. Apply only to the actual architecture; numbers, rail sets, bit-slot timing, thresholds, corner names, device-area assumptions and fixed knob counts below are illustrative prior-project constraints, not universal TFT requirements. Current model/data, approved project specifications and user role-specific rules take priority. Do not run any simulation or probe while paused.

Block-level passes are necessary but **never sufficient** to declare a chip frozen. Whole-chip sign-off must evaluate static linearity, dynamic spectrum, three-rail power, holistic FoM, statistical yield, silicon rescue margin, and OA deliverable parity together.

## 1. Five-Pillar Full-Chip Scorecard (Mandatory in Final Report)

Every full-chip release must include an A/B table comparing **Baseline vs New Revision** across all five pillars:

| Pillar | Required Metrics | Pass / Freeze Principle |
|---|---|---|
| **1. Static Linearity & Redundancy** | Full-code or structured-sweep closed-loop **INL / DNL**, missing-code count (`DNL > -1 LSB`), redundant error-correction margin; combined with C-DAC `σ = 1% / 2%` cap mismatch + `±15%` bridge parasitic MC and comparator `P95` offset MC | Zero missing codes across worst-case combined yield target; redundancy window covers `>= 2×–3×` worst-corner `P95` offset |
| **2. Dynamic Spectrum (FFT)** | Coherent-sampling sine-wave closed-loop transient simulation extracting **ENOB / SNDR / SFDR / THD** under both ideal clock reference and real on-chip `1×CLK` | Confirm no hidden dynamic error (kickback, incomplete reset, writeback crosstalk, reference droop) degrades AC performance relative to DC |
| **3. Power, Speed & Holistic FoM** | Real conversion rate $f_s$ (S/s), 3-rail power breakdown $P_{\text{total}} = P_{VA} + P_{VLOGIC} + P_{VTUNE}$, explicit total capacitance, silicon area, and **Walden FoM**: $\text{FoM}_W = \frac{P_{\text{total}}}{f_s \cdot 2^{\text{ENOB}}}$ | Net improvement in $\text{FoM}_W$ **and** no hidden regression in stability/yield; report exact residual gap honestly if a target is not met |
| **4. Multi-Dimensional Robustness** | 5-corner (`TT/SS/FF/HL/LH`) × 3-temp × `±5%` supply × multi-`V_CM`; `R_c·W` boundary sweep (`0.5× / 1.0× / 1.5×`); paired engineering MC (same seeds as baseline) with 100% saturation and strict `0 LSB` zero-hysteresis | No cherry-picked corners; every failure explicitly reported and root-caused |
| **5. Post-Silicon 5-Knob Rescue Envelope** | Without changing a single transistor size, verify that extreme global drift (e.g., `μ` `-30%`, `ΔV_th` `±1.0 V`, `R_c` `+50%`) can still be brought to full closed-loop operation solely by tuning external `(VA, VLOGIC, VTUNE, I_REF, f_CLK)` | Quantify exact safe tuning window per knob for lab bring-up |

## 2. Coherent-Sampling Dynamic FFT Setup (Practical Guide for Low-Speed TFT ADCs)

Because full-chip transistor-level transient simulations in Spectre are expensive:
- Use **coherent prime-bin sampling**: choose $M_{\text{pts}} = 32$ or $64$ samples (power of 2) and odd prime cycles $J_{\text{fin}}$ (e.g., $J = 5, 7, 11, 13$ with $\gcd(J, M) = 1$) so $f_{\text{in}} = f_s \cdot (J / M)$, avoiding spectral leakage without windowing distortion.
- Run at least 1 warm-up conversion before recording the $M$-sample FFT window so initial acquisition transients are excluded.
- Extract:
  - Fundamental bin power $P_{\text{sig}}$;
  - Noise + harmonic distortion power $P_{N+D}$ (excluding DC and fundamental);
  - $\text{SNDR} = 10\log_{10}(P_{\text{sig}} / P_{N+D})$, $\text{ENOB} = (\text{SNDR} - 1.76) / 6.02$;
  - $\text{SFDR}$ from fundamental to highest spur (dBc).
- Cross-check dynamic `ENOB` against the static INL/DNL + comparator offset budget: if dynamic `ENOB` drops `> 0.5 bit` below static expectation, inspect top-plate acquisition settling, comparator memory tail, and snapshot/writeback crosstalk.

## 3. OA & Deliverable Parity Gate

Before marking a full-chip issue complete:
1. Run `scripts/static_audit.py` on the final frozen public netlist (`0` DUT resistors, `0` restricted tokens).
2. Verify Virtuoso OA schematic/symbol build passes with **0 errors / 0 warnings** and **100% SHA-256 round-trip parity** between public source netlist and exported OA netlist.
3. Verify every chart visually (readable labels, zero garbled characters, honest status annotations).
4. Archive all unrestricted deliverables (report, public netlists, SHA-256 manifests, scripts, CSVs, figures) to `<PROJECT_ARCHIVE_DIR>/<ISSUE_ID>/` and clean temporary guest work copies.
