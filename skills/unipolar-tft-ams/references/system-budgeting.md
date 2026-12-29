# Whole-Chip System Budgeting & Coupling Discipline

> Historical multi-rail SAR/digital or mixed-signal examples. Apply only to the actual architecture; numbers, rail sets, bit-slot timing, thresholds, corner names, device-area assumptions and fixed knob counts below are illustrative prior-project constraints, not universal TFT requirements. Current model/data, approved project specifications and user role-specific rules take priority. Do not run any simulation or probe while paused.

A local sub-block improvement that breaks a neighbor or wastes system budget is a **net regression**. Follow this decomposition contract before editing any schematic or netlist.

## 1. Decompose the 6 Global Ledgers First

Copy `templates/system_spec.yml` into the task directory and fill concrete numbers (or inherit the frozen baseline's ledger and record deltas):

1. **Timing Ledger (Critical-Path First)**
   - Break one bit-slot `T_slot` into sequential phases plus overlapped phases:
     - `T_slot >= T_AZ + T_dead + max(T_DAC, T_preamp_start) + T_preamp_tail + T_regen + T_snap + T_wb`.
   - **Dead-window audit**: Inspect actual waveforms/CSVs for idle gaps between phases (e.g., `T_AZ` ending far before `evaluate` begins). Reclaiming dead idle time is free speed with **zero** power or gain penalty — always reclaim dead time before pushing bias currents up.
   - **Digital-to-analog frequency headroom**: Keep worst-corner (`SS`, low `VLOGIC`, high `T`) digital clock limit at least **`1.4×`** above target `1×CLK` frequency so digital timing never becomes a cliff.

2. **Three-Rail Power Ledger (`VA`, `VLOGIC`, `VTUNE`)**
   - Always measure all three supply rails together on the **same circuit boundary** when running A/B comparisons.
   - Identify the dominant power sink first. In unipolar TFT systems, static ratioed digital gates, duplicated decoders, and static level shifters (`VLOGIC` + `VTUNE`) frequently consume **80–98%** of total chip power while analog front-end (`VA`) uses `< 5%`.
   - Optimize the `90%` rail via architecture (shared decoder, polarity-reused differential shifters, dynamic-assist low-static level shifters, transmission-gate latches/DFFs) instead of starving analog bias current.

3. **Accuracy & Error Ledger**
   - Allocate error across independent physical mechanisms rather than over-designing one while ignoring another:
     - Static C-DAC capacitor area mismatch (`σ = 1% / 2%`) + split/bridge node parasitic sensitivity (`±15%`);
     - Comparator random offset (`SS` conservative `P95`) + residual hysteresis (`0 LSB` target);
     - Dynamic settling error (`< 0.1 LSB` on DAC top-plate, `±5%` on preamp) + charge-injection / kickback.
   - Verify that worst-case total error fits cleanly inside the digital redundancy window (with `≥ 2×–3×` safety factor on `P95`).

4. **Orthogonal Off-Chip Knob Intersection Ledger**
   - Every block must operate inside a **non-empty shared intersection** of `(VA, VLOGIC, VTUNE, I_REF, f_CLK)`.
   - Never lower `VLOGIC` or shallow `VTUNE` to save digital power without checking BOTH:
     - Digital `NM_L / NM_H` across `ΔV_th = ±0.5 V` and `±5%` supply;
     - Analog/C-DAC switch `R_on` degradation (`|V_GS| = V_top - VTUNE`).

5. **Inter-Block Interface Contract**
   - Define exact electrical handoff between every adjacent pair:
     - `C-DAC ↔ Preamp`: top-plate common-mode envelope (`[V_CM_min, V_CM_max]`) across the **entire** slot (including Slot 0 acquisition pre-clamp!), input capacitance attenuation `C_in / (C_in + C_g)`.
     - `Preamp ↔ Regen Latch`: minimum seed half-difference at `±1 LSB` (`≥ 4×` latch offset budget) and `±0.5 LSB` (`≥ 2×` budget); capacitive coupling ratio `C_OOS / (C_OOS + C_FB + C_in_latch)` and positive feedback ratio `C_FB / (C_OOS + C_FB + C_in_latch)`.
     - `Comparator ↔ Snapshot ↔ Bit-Cell`: real output driver impedance, input kickback cap (`≤ 0.15 V`), forced post-close input reversal immunity, and isolated writeback under dual-zero metastability.

6. **Area, Capacitance & Pin Redlines**
   - Track explicit total capacitance, transistor area, external timing pins (drive toward `1×CLK + RST`), and `0` on-chip resistors.

## 2. Cross-Block Veto Checklist (Mandatory Before Every Sweep)

Answer these four questions in `iteration_log.yml` before running a batch:
1. Does this edit solve the **actual bottleneck** shown in the current timing/power/error ledger?
2. If I increase bias current or change a supply rail, what happens to `V_sat`, `W_in/W_L` gain, `R_c` degeneration, and downstream common-mode?
3. If I shrink a transistor to reduce kickback or power, does its pull-up/pull-down ratio stay valid across all 5 corners and does its Pelgrom mismatch area `W·L` stay acceptable?
4. Does the net change improve the **whole-chip FoM** (`speed × yield / power`), not just one isolated sub-metric?

If any answer is "no" or "unknown", stop and resolve the coupled trade-off with a hand calculation or 1-point probe before launching a full batch.
