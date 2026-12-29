# Contact-Resistance-Aware $g_m/I_D$ Sizing Methodology

> Check if existing effective-terminal model already incorporates contacts. Do not double-add: define total versus per-terminal normalized resistance, unit conversions, physical total width versus per-finger wrappers, and calibration range. A fixed Rc cannot repair arbitrary bias-dependent contact/threshold/worst low-current model error; compare independent I–V/gm/gds across bias/geometry, report uncertainty, and do not predict off-state/low-frequency numerically if uncalibrated. Example bias/size thresholds below are historical, not portable process defaults. Do not generate or run decks while project simulations are paused.

Standard silicon CMOS $g_m/I_D$ tables assume channel resistance dominates. In unipolar OTFT / pTFT technologies, **width-normalized contact resistance $R_c\cdot W$ does not scale down with channel length $L$**. At short channels ($L \le 5\,\mu\text{m}$) and high current density, source degeneration ($g_m R_S$) and drain voltage drop fundamentally change optimal sizing.

## 1. Core Physics with $R_c\cdot W$

With symmetric external source/drain contact resistances $R_S = R_D = \frac{1}{2} R_c^{\text{total}} \propto \frac{R_c\cdot W}{W}$:

- **Effective transconductance**:
  $$g_{m,\text{eff}} = \frac{g_m}{1 + g_m R_S + (R_S + R_D)/r_o}$$
  As current density $I_D/W$ increases, $g_m R_S$ rises and $g_{m,\text{eff}}/W$ **saturates** — pumping more current through fixed $W$ yields diminishing $g_{m,\text{eff}}$ while inflating overdrive voltage and diode-load headroom loss!
- **Effective diode-loaded 5T stage gain**:
  $$A_v = \frac{g_{m,\text{eff,in}}}{g_{m,\text{eff,L}} + g_{ds,\text{eff,in}} + g_{ds,\text{eff,L}}}$$
  If you double $I_{\text{tail}}$ at fixed `VA` without scaling $W_{\text{in}}$ proportionally, the diode load `V_SD` rises and forces $W_L$ to grow `2×–3×` just to preserve input-pair saturation — **destroying $W_{\text{in}}/W_L$ and collapsing multi-stage gain by > 10×**.
- **Effective switch on-resistance**:
  $$R_{\text{on,eff}}\cdot W = R_{\text{ch}}(L, V_{GS})\cdot W + R_{c,\text{total}}\cdot W$$
  Once $R_{\text{ch}}\cdot W \ll R_{c,\text{total}}\cdot W$, shrinking $L$ further gives almost no speed gain while worsening off-state leakage and mismatch.

## 2. Generating the Normalized LUT Inside the EDA Environment

Run `scripts/extract_gm_id_rc.py` **strictly inside the EDA simulation guest**, pointing CLI flags at the local PDK model wrapper (never hardcode model paths inside scripts or skills):

```bash
python scripts/extract_gm_id_rc.py \
  --model-include "<GUEST_MODEL_WRAPPER_PATH>" \
  --model-name "<MODEL_NAME>" --polarity <p_or_n> \
  --wf-um <verified_W_um> --lengths <verified_L_csv> \
  --rc-values <verified_total_RcW_csv> --vsup <rail_V> \
  --vds-mag <validated_VDS_mag> --vgs-start <start> \
  --vgs-stop <stop> --vgs-step <step> --ac-freq <freq_Hz> \
  --out-dir <new_guest_work_directory> --dry-run
```

The default now generates decks only; when simulations are explicitly authorized and the model/geometry/conditions are checked, specify `--run` instead of `--dry-run`. There is no `--corners` or `--out-csv` option: choose validated corner-specific models and parse exported terminal currents separately using the metric helper. The tool does not automatically parse a normalized CSV.

The normalized metrics to compute and review from actual measured/parsed terminal currents (do not export model cards or raw private waveforms):

| Column | Engineering Meaning | Primary Design Use |
|---|---|---|
| `id_per_w_nA_um` | Normalized current density $I_D / W$ | Sets bias operating point & headroom |
| `gm_eff_per_id_invV` | Effective transconductance efficiency $g_{m,\text{eff}} / I_D$ | Locates $R_c$ degeneration knee & subthreshold boundary |
| `gm_eff_ro_eff` | Effective intrinsic gain $g_{m,\text{eff}} r_{o,\text{eff}}$ | Caps single-stage active-load / feedforward op-amp gain |
| `vov_eff_V` / `vsd_diode_V` | Diode-connected voltage drop at `(I_D/W, L, R_c)` | Guarantees saturation headroom across `VA ±5%` and all 5 corners |
| `ron_w_kohm_cm` | Total width-normalized switch resistance (channel + $R_c$) | Sizes C-DAC, AZ, and TG switches accurately |
| `cgg_per_w_fF_um`, `cgd_per_w_fF_um` | Gate capacitance per unit width | Computes capacitive divider attenuation (`CIN / (CIN + C_g)`) and kickback |
| `ft_eff_kHz` | Effective transit frequency $g_{m,\text{eff}} / (2\pi C_{gg})$ | Picks speed-vs-power sweet spot |
| `ioff_per_w_pA_um` | Off-state leakage at `V_GS = 0` vs `V_DS` | Flags short-channel DIBL / model-artifact zones |

## 3. Step-by-Step Inverse Sizing Workflow Using the LUT

1. **Locate the $R_c$ degeneration knee first**: Plot `gm_eff / W` vs `I_D / W` at the worst corner (`SS`, `R_c = nominal`). Stay **below** the saturation knee so every nanoamp buys real bandwidth.
2. **Size diode-loaded 5T preamp stages inversely**:
   - From `system_spec.yml`, set target per-stage gain $A_{v,k}$ (e.g., `2.5–3.0×` per stage) and worst-corner saturation margin (`>= +250 mV` at `SS / LH`, `VA - 5%`).
   - From `vsd_diode_V(I_D/W)` at `SS`, read the maximum allowable load current density $(I_D/W)_L^{\max}$ that keeps output DC voltage below `V_CM + |V_th| - margin`.
   - Choose input current density $(I_D/W)_{\text{in}}$ below the $R_c$ knee such that $g_{m,\text{eff}}((I_D/W)_{\text{in}}) / g_{m,\text{eff}}((I_D/W)_L) \ge A_{v,k}$.
   - That fixes the exact ratio $W_{\text{in}} / W_L = (I_D/W)_L / (I_D/W)_{\text{in}}$.
   - Choose total width $W_{\text{in}}$ from the `C_in / (C_in + C_gg)` attenuation budget and Pelgrom mismatch area budget (`W·L`), then compute $I_{\text{tail}} = 2 \cdot W_{\text{in}} \cdot (I_D/W)_{\text{in}}$.
   - **Rule**: Whenever increasing $I_{\text{tail}}$ for speed, scale **$W_{\text{in}}$ and $W_L$ together** (or raise `VA` proportionally) so $W_{\text{in}}/W_L$ never collapses.
3. **Size switches from `ron_w_kohm_cm`**:
   - Compute required $R_{\text{on}}$ from settling time (`τ = R_on · C_load <= T_settle / N_tau`), then $W = (R_{\text{on,eff}}\cdot W) / R_{\text{on}}$.
   - Check charge injection `ΔQ ∝ W·L·ΔV_G` against top-plate common-mode and kickback budgets before widening further.
4. **Seamless recalibration when measured device curves arrive**:
   - When real silicon `I_D-V_GS` / `I_D-V_DS` data replaces an initial harsh model (e.g., removing artificial short-channel DIBL or LTPS kink), simply re-run `extract_gm_id_rc.py` on the calibrated model inside EDA. Every sizing step, ratio check, and headroom calculation updates automatically with zero workflow rewrite.
