# Pre-Simulation Static Audit & Fast Probe Gate

> Scope: historical project-specific audit examples, not universal mandatory numeric thresholds. Use static_audit.py only for supported zero-resistor DUT conventions; it has no `--spec` parameter and cannot measure operating regions. Current user/project role-specific criteria and simulation pause override any old mandatory probe.

Never burn hours of multi-corner PVT or Monte Carlo compute on a netlist that has a static structural bug, broken DC operating point, or insufficient auto-zero depth. Every candidate must clear **Gate A** (local `< 2 s`) and **Gate B** (remote `< 30 s`) before any full sweep.

## Gate A · Local Zero-Simulation Static Audit (`scripts/static_audit.py`)

Run:

```bash
python scripts/static_audit.py <candidate_dut.scs> --top <actual_top_name>
```

The audit enforces five hard checks:

1. **Security & Zero-Resistor Check**
   - Fails immediately if any `resistor` primitive exists inside a DUT subcircuit.
   - Fails immediately if any forbidden restricted keyword (model card definition, PDK include path, compact-model parameter name, license, password, secret token) appears in public netlists or reports.
2. **Hierarchy & Connectivity Integrity**
   - Verifies every subcircuit instance matches its master pin count and zero dangling/misnamed masters exist.
   - Reports expanded transistor count, explicit capacitor count, total explicit capacitance, and total transistor area (`Σ W·L·m`).
3. **Unipolar Gate & Input-Isolator Pull-Up/Pull-Down Ratio Check**
   - Scans ratioed unipolar inverters, NAND/NOR gates, and snapshot input buffers where a signal-gated pull-up (`|V_GS| ≈ VLOGIC`) fights a diode/bias pull-down tied to `VTUNE` (`|V_GS| ≈ VLOGIC - VTUNE`, typically `2×–2.5×` larger gate overdrive!).
   - Flags any stage whose `(W/L)_drive / (W/L)_bias` falls below the safe minimum ratio (default `>= 8.0` warning, `< 5.0` hard fail). This catches single-polarity stuck-high/stuck-low bugs (such as a `2.3:1` shrunk input isolator) in 1 second before simulation.
4. **Analog 5T / Differential Gain & Matching Ratio Check**
   - Checks that every differential pair and its diode load share identical channel length `L` and finger width `W_f` (integer `m` scaling only).
   - Flags any 5T diode-loaded stage whose `W_in / W_L` drops below its target gain floor (e.g., `< 50` for high-gain comparator preamps), preventing accidental 10× gain collapse when scaling bias current.
   - Checks `COOS` vs `CFB` coupling/feedback ratios and verifies dummy switches match `~0.5×` main switch width.
5. **Switch & Level-Shifter Polarity / Stack Audit**
   - Verifies p-type switch drivers output `VTUNE` (ON) and `VLOGIC` (OFF) with consistent inversion parity across complementary pairs (`p/b`, `reg/dreg`, `gin/ghold`).
   - Warns when a high-speed pull-up path uses `>= 3` series stacked switches (which multiplies `R_on` and contact resistance `R_c` by `3×`).

## Gate B · Remote 3-Corner DC OP + 1-Slot Fast Probe (`< 30 s`)

Only after Gate A exits `0`:

1. **3-Corner DC Operating Point (`SS` low-V high-T, `FF` high-V low-T, `LH` high-T)**:
   - Check actual device roles and stated acceptance criteria. For true G=D diode-connected loads, check conduction/current/voltage headroom but do not impose an independent saturation gate when the project explicitly exempts them. For operational input pairs, non-diode current sources and other intended saturation-region devices, verify role-appropriate conduction and intrinsic positive saturation margin. Deliberately linear source-degeneration or switch devices are checked for intended operating region; model-specific region flags and thresholds must be consistent. Numeric margins are engineering examples, not universal rules.
   - Confirm every ratioed digital gate and snapshot input stage achieves full DC VTC rail swing (`VOL < 0.08·VLOGIC`, `VOH > 0.95·VLOGIC`) before testing dynamic windows.
2. **1-Slot Worst-Corner (`SS` low-V high-T) Transient Probe**:
   - Check **auto-zero switch drive depth**: `ialz_min_V <= -6.0 V` (for `VTUNE = -8 V`), confirming full switch conduction.
   - Check **residual offset before evaluation**: `az_before_p0_max_mV < 0.5 mV`.
   - Check **per-stage gain progression & latch seed**: `±1 LSB` latch gate half-difference `>= 4×` latch offset budget (and `±0.5 LSB >= 2×`).
   - Check **phase deadtime hygiene**: confirm zero accidental overlap (`reset` off before `track` off before `eval` on) AND flag any idle gap `> 15–20 µs` wasting bit-slot time.
   - Check **snapshot bidirectional write**: test BOTH `0 -> 1` and `1 -> 0` transitions plus forced post-close reversal on the worst corner before expanding to 45-corner PVT.

If **any** Gate B check fails, fix the root cause immediately. Do **not** launch 45-corner PVT or 100-sample MC on a broken probe.
