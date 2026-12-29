# Derived fields: equations and choices

What `packages/core/src/atmo3d/core/fields.py` and the CM1 pressure decomposition compute, and
why. Every equation has been reviewed. A new field joins `fields.CONFIRMED` after the
same review; until then it is hidden and labelled "(unverified)". The analytic answers are in
`tests/core/test_derived_analytic.py`. How to add one: [DEVELOPING.md](../DEVELOPING.md).

**Inputs** are named by role (`core/catalog.py`), so one equation serves every data type.
`hyd` below is every liquid and ice species in the output, CM1's qh and qi1–qi3 included.

**Constants** are CM1's: g = 9.81, Rd = 287.04, Rv = 461.5, cp = 1005.7, Lv = 2.501e6,
ε = Rd/Rv. κ is the model's own: Rd/cp for CM1, 2/7 for WoFS (WRF).

**Base state.** For WoFS it is the member's first time, so every "′" is the change since then,
diurnal and synoptic trends included. Horizontal means were considered; the first time stays
closest to the output.

## Thermodynamics

| Field | Equation | Choices |
|---|---|---|
| `thpert`, `prspert` | θ − θ0; 0.01 (p − p0) hPa | The file's own is listed first when CM1 wrote it |
| `buoy` | g [θ′/θ0 + (Rv/Rd − 1) qv′ − (Σ hyd − qc0 − qi0)] | CM1's form (`pdcomp.F`, `solve2.F`). No p′ term. qc0, qi0 only where the files have them |
| `thrho`, `thrhopert` | θ (1 + qv/ε) / (1 + qv + Σ hyd), and minus the base state's | |
| `thetae` | Bolton (1980) eq. 43, TL from eq. 15 | Td is over liquid and held at or below T |
| `tempc` | θ (p/10⁵)^κ − 273.15 | |
| `dewc`, `rh` | Bolton (1980) eq. 10 | Over liquid at every temperature. RH is e/es, not capped at 100 % |

Against MetPy 1.7 at four points: Td equal to 0.001 K, θe within 0.15 K, RH within 0.3 %.

## Kinematics and vorticity

| Field | Equation | Choices |
|---|---|---|
| `wspd3d` | \|(u + umove, v + vmove)\| | Horizontal wind only |
| `hdiv` | 10³ (∂u/∂x + ∂v/∂y) | No map factor |
| `bgen_x`, `bgen_y` | 10⁴ (∂B/∂y, −∂B/∂x) | From the derivatives of B's inputs; B as `buoy` |
| `xvort`, `yvort`, `zvort` | ∂w/∂y − ∂v/∂z, ∂u/∂z − ∂w/∂x, ∂v/∂x − ∂u/∂y | Only where the files have none. WoFS's `REL_VORT` is ζ (confirmed by the dataset's creator) |
| `hvort` | hypot(ξ, η) | |
| `wstream`, `wcross` | ξ sx + η sy; −ξ sy + η sx, with s the storm-relative wind direction | Crosswise is positive to the left of the wind (Davies-Jones 1984) |
| `qcloud`, `qprecip` | 1000 (qc + qi); 1000 (qr + qs + qg + qhl) | Snow counts as precipitation |
| `zstretch` | −10⁴ (ζ + f) ∇h·V | Anelastic. f is the run's (`Run.fcor`), or the `fcor` role (WoFS's F). A CM1 beta plane would need that role mapped |
| `ztilt` | 10⁴ (ξ ∂w/∂x + η ∂w/∂y) | |
| `ztend` | the sum of the two | Not the full tendency: advection, mixing and solenoidal terms are left out |
| `okubo` | s_n² + s_s² − ω² | ω from the winds. Strain > 0, rotation < 0 |

**Derivatives** (`ddx.X ddy.X ddz.X gradh.X`) are per metre, on the real grid spacing, centred
inside and one-sided at the edges. On terrain-following levels the horizontal ones are corrected
to constant height: ∂a/∂x|z = ∂a/∂x|level − (∂z/∂x|level) ∂a/∂z. WoFS's map factor (1 ± 0.02) is
left out. A curvilinear grid would need its spacing at each point from its data type; none has one yet.

## Columns and soundings

A layer sum weights each model level by the thickness of its cell inside the layer, which matches
CM1's own. Heights are AGL.

| Field | Equation | Choices |
|---|---|---|
| `uh25`, `uh01` | ∫ w ζ dz where w > 0 and ζ > 0 | As CM1. The file's own 2–5 km UH is used when there is one |
| `shear…` | \|V(top) − V(bottom)\| | From the 10 m winds when the output has them, else the lowest level |
| `srh…` | Σ (u₊ − cx)(v − cy) − (u − cx)(v₊ − cy) | The same bottom. The title shows the storm motion used |
| CAPE, CIN, LCL | Pseudoadiabatic lift, virtual-temperature correction | Liquid only, no condensate loading. CAPE is the net area from LFC to EL. ML: lowest 100 hPa; MU: most θe in the lowest 300 hPa |
| `stp` | (sbCAPE/1500) · clip((2000 − LCL)/1000, 0, 1) · (SRH₀₋₁/150) · S | Thompson et al. (2003), fixed layer, no CIN term. S = 0 below 12.5 m/s, else min(BWD₀₋₆, 30)/20 |
| `scp` | (muCAPE/1000) · (SRH₀₋₃/50) · S · C | Thompson et al. (2004), fixed layer. S = 0 below 10 m/s, else min(BWD₀₋₆, 20)/20. C = 1 for muCIN > −40, else −40/muCIN |

Against MetPy 1.7 on Weisman–Klemp soundings: CAPE 1–3 % higher, LCL within 3 m, SB and MU CIN
within 1.6 J/kg. ML CIN lies between MetPy's two ways of computing it.

## Pressure decomposition (CM1)

`atmo3d_cm1/pdecomp/cm1_pdecomp.py` is CM1's own method (`pdcomp.F`, `poiss.F`); its docstring has
the equations. `acc_x` is −cp θv0 ∂π_x/∂z, which does not depend on π's arbitrary constant.

- **Sums:** `p_dyn` = p_l + p_nl + p_c; `acc_dyn` likewise; `acc_tot` = acc_b + acc_dyn. The rest of
  w's equation (turbulence, damping, compressibility) is left out.
- **"Linear" is CM1's one copy** of the linear term; the second copy is in the nonlinear part. In the
  older `pdecomp_solver.py` the linear part holds both, so it is twice CM1's.
- **Checked** on a 125 m supercell (2026-11-18): CM1's four parts give back the model's p′ to 3 %, and
  the two methods' accelerations agree within about 5 % around the updraft, once the factor 2 is
  allowed for.
- **Limits:** uniform horizontal grid, no terrain. Without staggered winds they are rebuilt from the
  interpolated ones, an approximation.

### Bands in acc_b

`acc_b` adds B and its pressure gradient **at the w levels**, then averages to the scalar levels. The
solver's source is B at the w levels. Adding the scalar-level B to an already averaged gradient leaves
B's level-to-level structure behind, seen as horizontal bands above 12 km, where the two nearly
cancel. So `acc_b` equals `buoy` + pgrad_b only to within that structure. Files written by
cm1_pdecomp 1.0 have the bands and need a recompute.
