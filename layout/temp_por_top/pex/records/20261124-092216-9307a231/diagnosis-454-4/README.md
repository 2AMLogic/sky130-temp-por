# One device's model causes the ss startup abort: negative `Pclm` in the ss corner of `nfet_01v8` bin 41 -- issue #454 (2026-11-29)

**New appended evidence.** Nothing in `../diagnosis-454/`, `../diagnosis-454-2/`,
`../diagnosis-454-3/`, `../grid/`, the pilot or any earlier record is edited.
This directory runs the three "next comparisons" that `../diagnosis-454-3/README.md`
named, each one single-point and local (one `ngspice -b` per run, sequential,
`ss/3.300V/27C` unless stated; no grid, no fleet job), and follows them to a
standalone device-level reproducer. Item 7 stays `unmet`.

| where | what |
|---|---|
| `inputs/tb.spice` | byte-identical to `../diagnosis-454-3/inputs/tb.spice` |
| `inputs/derive-variants.sh` | derives every DUT variant in `inputs/dut/` from `../../grid/artifacts/schematic-dut.flat.spice` |
| `inputs/dut/*.spice` | the DUT variants exactly as run (name -> spec in "The variants") |
| `inputs/deck-*.cir` | the block decks as run; line 3 differs from `../diagnosis-454-3/inputs/deck-ss-sch-01v8swap.cir` only where the README says so (paths written `<repo>`) |
| `inputs/res-rnom.cir` | zero-bias resistance of each `res_xhigh_po` (W, L) pair at ss / 27 C, for `+idealr` |
| `inputs/dev-*.cir` | standalone single-device decks (`X.xpor.XMN1`'s geometry, both models) |
| `inputs/dev-grid-check.sh` | parameter-check scan over an explicit (W, L) grid, one model and corner per call |
| `runs/*-run.txt` | the ngspice-47 run logs (`.txt` because the repo `.gitignore` excludes `*.log` outside `sim/*/corners/`) |
| `runs/search-xpor-minimize.txt` | the greedy 1-minimization search over the 28 `xpor` MOS (29 runs; sets and outcomes) |
| `runs/dev-grid-check-run.txt` | output of `dev-grid-check.sh` over the grids listed in "The defect's extent" |

## Summary

| question left open by `../diagnosis-454-3/` | answer (measured here) |
|---|---|
| Which devices' swap is needed for the abort? | **One**: `X.xpor.XMN1` (NMOS, L = 20 um, W = 0.42 um). Swapping only it aborts with the full signature; swapping whole other blocks does not. Across all 29 greedy-minimization runs, every set containing `XMN1` aborts (28/28) and the one set excluding it (run 3, 26 `xpor` devices without `XMBD` and `XMN1`) completes. |
| Does seeding the trivial solution rescue the swapped schematic? | **No.** A 0 V `.nodeset` on every DUT-scope node, ideal resistors, `uic`, and nodeset + ideal resistors all still abort at the first stage. With the nodeset the singular matrix sits on `XMN1`'s internal drain node in all four strategy stages. |
| Is the original schematic's `-7119 V` `ptat_trim` operating point the common root? | **No.** It is a separate solver artifact of the unseeded schematic operating point, present at `tt` too, and removed by any of the three seedings: the original then runs with PTAT at **+1.414 V**, RESETn at the same release. It does not cause the swapped abort. |
| Then what does? | **The model.** One `sky130_fd_pr__nfet_01v8` instance at `XMN1`'s geometry at `ss`, alone in a deck, has no solvable operating point (8 of 10 biases abort, ngspice-42 and -47). With ngspice's parameter check enabled, ngspice reports `Fatal: Pclm = -0.00432268 is not positive` for `nshort_model.41`. The block testbench carries `set ng_nomodcheck`, which suppresses that check. |

## The variants

All are `../../grid/artifacts/schematic-dut.flat.spice` (the 114-MOS `g5v0d10v5`
schematic, byte-identical to `../diagnosis-454-3`'s `ss-sch` DUT) with one change:
`derive-variants.sh <spec> <out>`, spec = base + modifiers.

| spec | change | MOS as `01v8` |
|---|---|---|
| `orig` | none | 0 |
| `swap-all` | all `nfet/pfet_g5v0d10v5` -> `nfet/pfet_01v8` (== `../diagnosis-454-2/inputs/schematic-dut.flat.01v8swap.spice`, `cmp`-identical) | 114 |
| `swap-block:xbias` | only instances named `X.xbias.*` | 35 |
| `swap-block:xcmp` | only `X.xcmp.*` | 18 |
| `swap-block:xpor` | only `X.xpor.*` | 28 |
| `swap-block:xtemp` | only `X.xtemp.*` | 33 |
| `swap-inst:X.xpor.XMN1` (file `dut/swap-inst-xpor-xmn1.spice`) | only `X.xpor.XMN1` | 1 |
| `+idealr` | every `sky130_fd_pr__res_xhigh_po` instance replaced by an ideal resistor between the same two terminals (body dropped), value = `res-rnom.cir` | -- |
| `+ns0` | a 0 V `.nodeset` on all 70 DUT-scope nodes (every node the flat DUT names except `VSS`), inserted inside the subckt | -- |

No block variant was combined with a modifier; the committed set is what the
tables below cite. The 70 nodeset nodes are the whole DUT scope; the internal nodes of
PDK subcircuits (the `res_xhigh_po` `t1`/`t2`, the PNP and `cap_mim` internals) cannot
be named from the DUT scope and are left at ngspice's default.

`res-rnom.cir` measures, at `.lib ss`, 27 C, each (W = 2, L) pair with a 1 nA
current source (largest drop 8.1 mV, across the 8.12 MOhm `XRTOP`, where the
model's voltage coefficient still multiplies the resistance by 1 + 5e-12): L = 350.0 -> 360.1335 kOhm
(`xbias.XRT`, `xbias.XR1`), 4104.0 -> 4.222273 MOhm, 1016.0 -> 1.045319 MOhm,
7897.44 -> 8.124989 MOhm, 6769.23 -> 6.964280 MOhm, 775.0 -> 797.3763 kOhm,
1000 -> 1.028858 MOhm, 119.47 -> 122.9627 kOhm, 2652.6 -> 2.729064 MOhm,
450.88 -> 463.9195 kOhm, 111.05 -> 114.3002 kOhm (`runs/res-rnom-run.txt`).

## Comparison 1 -- per-block swap (archived deck form: the 7 original cards, no probes)

| run (`inputs/deck-ss-swap-*`) | DUT | initial operating point | transient | RESETn crossing 2.64 V | PTAT at 30 ms |
|---|---|---|---|---|---|
| `block-xbias` | `xbias` swapped (35) | direct NR: `singular matrix` at `xdut.x.xtemp.xr2.t2`; **dynamic gmin completed** | 3049 rows | yes, 2.72559 ms; 3.01087 V at 10/20/30 ms | **+1.41424 V** |
| `block-xcmp` | `xcmp` swapped (18) | direct NR: `Error: 2.39769e+234, 2 out of range for ^`; **dynamic gmin completed** | 3012 rows | **no crossing**: RESETn max 14.15 mV at 5.12 us, 0.77 nV at 30 ms | 16.6 nV (CTAT 16.6 nV: the analog core never starts) |
| `block-xpor` | `xpor` swapped (28) | **aborts**: singular at `xr2.t2`, dynamic gmin, true gmin and source stepping all fail | **0 rows** | not measurable | -- |
| `block-xtemp` | `xtemp` swapped (33) | direct NR: `Error: 3.05124e+229, 2 out of range for ^`; **dynamic gmin completed** | 3039 rows | yes, 2.86190 ms | **+1.41446 V** |
| `inst-xmn1` | **`X.xpor.XMN1` only (1)** | **aborts**: direct NR fails without a singular-matrix line; dynamic gmin, true gmin, source stepping fail (singular at `xbias.xrz.t1`) | **0 rows** | not measurable | -- |

- The two aborts end at the same place as `../diagnosis-454-3`'s: `Transient op
  failed, timestep too small`, `Timestep too small; initial timepoint`, trouble
  with `xdut.x.xbias.xq1` (the diode-connected PNP in `xbias`), every `meas`
  without a scale vector. Incomplete runs, not transients without a crossing.
- **The first singular-matrix node is not a stable signature.** Across the 28
  aborting search runs (`runs/search-xpor-minimize.txt`), `gmin` is
  `Dynamic gmin stepping failed` in all 28 while `sing` varies across
  `xtemp.xr2.t2` (6x), `xcmp.sns` (6x), `xbias.xrz.t1` (4x),
  `xtemp.xrz.t1` (4x), `xbias.nb` (4x), `ibias` (2x) and two `xtemp` PNP
  emitters (`xq8d`, `xq8a`, 1x each). The full fallback order and the
  `xdut.x.xbias.xq1` trouble instance match at the two committed endpoints
  (`ss-swap-block-xpor-run.txt`, `ss-swap-inst-xmn1-run.txt`; per-run logs for
  the 26 intermediate search steps were scratch and not committed). `sing`
  marks where a diverging iteration first met a zero conductance, not a circuit
  location.
- **Monotone in `XMN1` across the search.** In `runs/search-xpor-minimize.txt`,
  run 3 (all 28 `xpor` MOS except `XMBD` and `XMN1`, n = 26) is the only
  tested set that excludes `XMN1` and the only one that completes (dynamic gmin
  completed, RESETn releases at 2.17029 ms, PTAT +1.41423 V). Run 4 (all 28
  `xpor` MOS except `XMBD` and `XMPD`, also n = 26, differing from run 3 only
  in swapping `XMN1` instead of `XMPD`) aborts, as do all 28 runs whose set
  contains `XMN1` (runs 1-2 and 4-29, down to `XMN1` alone in run 29).
- The three complete block runs land on the all-zero operating point only after
  dynamic gmin stepping, and their transient then reaches a physical PTAT. The
  original schematic instead "converges directly" to a non-physical point
  (comparison 3).

## Comparison 2 -- seed the trivial solution on the fully swapped schematic

Deck: `deck-ss-swap-all-*` = the `../diagnosis-454-3` deck with appended probe
cards (the original 7 cards first, unchanged); `uic` adds the `uic` flag to the
unchanged `tran 1u 0.03 0 1e-05` line.

| run | seeding | initial operating point | transient | RESETn crossing | PTAT |
|---|---|---|---|---|---|
| `swap-all-ns0` | 0 V `.nodeset`, 70 nodes | aborts: `singular matrix` at `m.xdut.x.xpor.xmn1.msky130_fd_pr__nfet_01v8#drain` in the direct NR and in all three fallbacks | 0 rows | not measurable | -- |
| `swap-all-idealr` | 12 ideal resistors | aborts (direct NR fails, three fallbacks fail) | 0 rows | not measurable | -- |
| `swap-all-uic` | `uic`: no operating point at all | `Operating point simulation skipped by 'uic'`; the **first transient timepoint** fails: `Timestep too small; initial timepoint`, trouble with `xbias.xq1` | 0 rows | not measurable | -- |
| `swap-all-idealr-ns0` | both | aborts; singular at `xmn1 ... #drain` in every stage | 0 rows | not measurable | -- |

No seeding rescues the swapped schematic, and the one that pins every DUT-scope
node moves the singular matrix onto the internal drain node of `X.xpor.XMN1`'s
`01v8` wrapper -- the same device the search had just isolated. By the decision
rule of `../diagnosis-454-3` ("a persistent failure would point at the device
models themselves"), the question moves to the device.

## Comparison 3 -- the original schematic's `xtemp` operating point

Deck: `deck-ss-orig-*`, `deck-tt-orig-probe` (same appended probes).

| run | operating point (t = 0) | PTAT 1 ms | 2 ms | 5 ms | 30 ms | `ptat_trim` 30 ms | `t_release_v_ih` |
|---|---|---|---|---|---|---|---|
| `ss-orig-probe` (archived form, `g5v0d10v5`) | converged directly; PTAT **-2.02444 V**, `ptat_trim` **-7119.74 V**, every other node ~0 | -2.01628 | -2.01628 | -2.02436 | **-2.02436 V** | -7119.74 V | 2.86202 ms (the grid's value) |
| `ss-orig-ns0` | all-zero | 18 nV | 17 nV | 1.41423 | **+1.41423 V** | 0.20550 V | 2.86188 ms |
| `ss-orig-idealr` | all-zero | 18 nV | 17 nV | 1.41391 | **+1.41391 V** | 0.20543 V | 2.83593 ms |
| `ss-orig-uic` | no operating point | 18 nV | 17 nV | 1.41423 | **+1.41423 V** | 0.20550 V | 2.85825 ms |
| `tt-orig-probe` (tt / 3.300 V / 27 C, archived form) | converged directly; PTAT **-2.02436 V**, `ptat_trim` **-7119.74 V** | -2.01573 | -2.01573 | -2.02427 | **-2.02427 V** | -7119.74 V | 2.70377 ms (the grid's tt value) |

- `ss-orig-probe` reproduces `../diagnosis-454-3/runs/ss-sch-run.txt` (same release,
  `ptat30`, `ctat30`, `r_end`), so the probes change nothing.
- The -2.02 V state is not the `ss` corner's: the unseeded original reaches it
  at `tt/3.300V/27C` as well, a corner the grid passes. It is not a property of
  the `01v8` models or of the extraction (none here).
- It is not KCL-consistent. In `ss-orig-probe` `ptat` is at -2.02444 V and
  `xdut.x.xtemp.xr2.t1` (the far end of XR2's 56 Ohm head resistor) at
  -2.37087 V: 0.35 V, about 6 mA, across a node whose only other connections
  are the PMOS `XMPC3` (Vsg = 0) and the 1 um x 1 um NMOS `XMENPT`, with
  `bvdd#branch` at -2.02e-12 A. The node-voltage convergence test allows
  reltol x |v| = 7 V at a -7119 V node, which is consistent with ngspice
  declaring convergence there; the mechanism of that declaration is not
  shown by these runs.
- Any of the three seedings replaces it with the all-zero operating point, and
  the transient then settles PTAT at **+1.414 V** (between 2 and 5 ms).
  The first-order expectation for this cell is (kT/q) ln 8 / R_XR1 x
  (R_XR2 + R_XR2TRIM) = 0.05376 V / 122.96 kOhm x 3.193 MOhm = 1.395 V at 27 C
  (XQ1 against the eight XQ8 devices across XR1, into the XR2 + XR2TRIM chain,
  ss resistor values; the estimate ignores the PNP current gain and the resistor
  voltage coefficient), and `ptat_trim` = I x R_XR2TRIM = 0.203 V against
  0.2055 V measured: +1.414 V is the physical PTAT, within about 1.3 %.
- The state is frozen for the whole 30 ms run: PTAT stays at -2.02 V while
  `ibias`, `vref`, `bias_ok` and CTAT take their normal values (0.8356 V,
  1.2584 V, 3.300 V, 0.6586 V) and RESETn releases. RESETn's release is
  insensitive to it at this corner: 2.83593 - 2.86202 ms across the four runs.
  The grid does not measure PTAT, so its schematic legs at `ss` and `tt` carry
  this state unrecorded; the seeded `tt` case was not run.

So the `-7119 V` solution is **not** the common root of the abort: the seedings
that remove it from the original leave the swapped abort in place. Two distinct
solver artifacts share the PTAT chain as their visible location.

## The device: `X.xpor.XMN1` standalone

`inputs/dev-*.cir`: one `sky130_fd_pr__nfet_<model>` instance with `XMN1`'s exact
instance parameters (L = 20 um, W = 0.42 um, nf = 1, ad = as = 0.1218 um2,
pd = ps = 1.42 um, nrd = nrs = 0.6905), Vgs = Vbs = 0, ten operating points:
one at Vds = 0, then Vds = 0, +/-1 uV, +/-1 mV, +/-10 mV, +/-100 mV.

| run | model | corner | `set ng_nomodcheck` | ops solved / aborted | first singular node |
|---|---|---|---|---|---|
| `dev-5v-ss-xmn1` | `g5v0d10v5` | ss | yes | **10 / 0** | -- |
| `dev-01v8-ss-xmn1` | `01v8` | ss | yes | **2 / 8** (the two at +/-100 mV solve) | `m.xd.msky130_fd_pr__nfet_01v8#source` |
| `dev-01v8-tt-xmn1`, `-ff-`, `-sf-`, `-fs-` | `01v8` | tt, ff, sf, fs | yes | 10 / 0 each | -- |
| `dev-01v8-ss-xmn1-nrd0` | `01v8`, nrd = nrs = 0 | ss | yes | 4 / 6 | none printed |
| `dev-01v8-ss-xmn1-modcheck` | `01v8` | ss | **no** | 2 / 8; **`Fatal: Pclm = -0.00432268 is not positive`**, model `xd:nshort_model.41` | `#source` |
| `dev-01v8-ss-xmn1-ngspice42`, `dev-01v8-ss-xmn1-modcheck-ngspice42` | same two decks on the host's `/usr/bin/ngspice` (ngspice-42, not the pin) | ss | | 2 / 8 each; the same Fatal line | `#source` |

`dev-xmn1-probe.cir` is the first probe (both models in one deck); its `01v8`
device aborts all 12 operating points and its `@`-queries of the inner BSIM4
device are not resolved by ngspice, which is why the per-device decks read the
terminal currents instead.

Off-state drain current where it solves (Vds = +1 mV): `g5v0d10v5` 1.00e-15 A,
`01v8` at tt 1.53e-15 A, `01v8` at ss 1.10e-13 A at +100 mV.

A single `01v8` device at this geometry and corner has no operating point for
most biases, on both engines, with or without series resistances. Nothing of
the design, the extractor or klt is in these decks.

## The root cause: a negative `Pclm`

With the parameter check enabled (`dev-01v8-ss-xmn1-modcheck`), ngspice names the
fault itself:

```
Checking parameters for BSIM 4.5 model xd:nshort_model.41
Fatal: Pclm = -0.00432268 is not positive.
Fatal error: detected during BSIM4v5.5.0 parameter checking for
    model xd:nshort_model.41 of device instance m.xd.msky130_fd_pr__nfet_01v8
```

`nshort_model.41` is the `sky130_fd_pr__nfet_01v8` bin for
L in [8, 20.2] um and W in [0.42, 0.55) um (`lmin = 8e-6`, `lmax = 2.02e-5`,
`wmin = 4.2e-7`, `wmax = 5.5e-7` in
`libs.tech/combined/continuous/models_fet/sky130_fd_pr__nfet_01v8.spice`,
`binunit = 2`; the file's top L bin). Its binning is `pclm = 0.300893`, `lpclm = -2.5617e-6`,
`wpclm = -1.2354e-7`, `ppclm = 1.2970e-12`, evaluated by BSIM4 per instance
from the effective (Leff, Weff) as `pclm + lpclm/Leff + wpclm/Weff +
ppclm/(Leff*Weff)`: at the narrowest width the two negative terms nearly
cancel `pclm` at long L. The corner file
(`corners/ss.spice` -> `sky130_fd_pr__nfet_01v8__ss.corner.spice`) sets
`pclm_diff_41` to 0.0, so the coefficients do not change at `ss`; the sign
change can therefore only enter through the corner's effective-geometry
parameters (`lint_diff`, `wint_diff`, `dlc_diff`, `dwc_diff`), which is
consistent with the measured extent but is not traced further here.
A negative channel-length-modulation coefficient is an invalid BSIM4 model;
with `set ng_nomodcheck` the check is skipped, the invalid model is used, and
the device's own conductances make the matrix singular.

### The defect's extent (`dev-grid-check.sh`, `runs/dev-grid-check-run.txt`)

One device per cell at Vgs = Vds = Vbs = 0, parameter check enabled, 27 C:

| model | corner | grid | cells failing the check |
|---|---|---|---|
| `nfet_01v8` | ss | W in {0.42, 0.43, 0.45, 0.48, 0.5, 0.55, 0.6} x L in {8, 10, 12, 14, 16, 18, 19, 20} | **W = 0.42, L = 19** (`Pclm = -0.000756835`) and **W = 0.42, L = 20** (`-0.00432268`), 2 of 56 |
| `nfet_01v8` | ss | W = 0.42 x L in {0.15, 0.21, 0.3, 0.7, 1.5, 3, 6}; W in {0.7, 1, 3, 7} x L in {8, 20} | 0 of 15 |
| `nfet_01v8` | tt, ff, sf, fs | W = 0.42 x L in {8, 20} | 0 of 8 |
| `pfet_01v8` | ss | W in {0.42, 0.5, 0.7, 1, 3} x L in {0.15, 0.3, 0.7, 1.5, 3, 6, 14, 20} | **W = 0.42, L = 20** (`pshort_model.41`, `Pclm = -0.00102272`), 1 of 40 |
| `nfet_g5v0d10v5`, `pfet_g5v0d10v5` | ss | W in {0.42, 0.5, 1, 3, 10, 20} x L in {0.5, 1, 2, 5, 10, 20} | 0 of 36 each |
| `nfet_01v8`, `pfet_01v8` | tt | W in {0.42, 0.5, 1, 3} x L in {0.15, 0.5, 1, 2, 5, 14, 20} | 0 of 28 each |

So: both `01v8` devices, the `ss` corner only, bin 41 only (`lmin = 8 um`,
`lmax = 20.2 um`), at the minimum width 0.42 um at the top of the tested L
grid (19-20 um, toward the 20.2 um bin edge). Cells not on these grids are
not covered; within the failing region the op fails at some (L, W, bias) and
solves at others (L = 18 um, W = 0.43 um solve with the check off), which is
not evidence of a valid model there.

## What this establishes

1. **The 27 `ss` abort rows have one cause: an invalid model cell that the
   #467 substitution puts on one device.** In `../../grid/temp_por_top.pex.spice`
   `XMN1`'s counterpart is `X$32 PDN__t0 IBIAS|ibias__t5 VSS__t110 VSS__t83
   sky130_fd_pr__nfet_01v8 L=20 W=0.42`, the only W = 0.42 um MOS in the
   netlist; at `ss` that model
   has a negative `Pclm`; the device has no operating point; the block's
   initial operating point fails on every ngspice strategy; both testbenches
   error. The schematic leg uses `g5v0d10v5` there and passes. Measured at
   `ss/3.300V/27C`; the parameter check depends on (L, W) and the corner
   section only, not on temperature, supply or bias, so the same negative
   `Pclm` holds at the other eight `ss` corners (an inference: the grid's 27
   rows, 9 `ss` corners x 3 measurements, all carry `singular matrix` on the
   extracted side, consistent with it).
2. **It is not a circuit-model property of the `01v8` circuit and not an
   ngspice conditioning failure of the block.** The circuit is not needed:
   one device reproduces it, and seeding does not rescue it. `../diagnosis-454-3`'s
   "circuit-model property vs ngspice conditioning" question closes with
   "neither": an invalid model parameter.
3. **The `#467` prediction now has its mechanism.** An extracted netlist with
   `g5v0d10v5` on `XMN1` (the `hvi` re-render) cannot meet this cell; if its
   `ss` rows still abort, that is a different cause.
4. **The original schematic's `ss` operating point is a false convergence**,
   not the root of the abort, present at `tt` as well, and replaced by the
   physical +1.414 V PTAT by a 0 V nodeset, ideal resistors or `uic`. It does
   not move RESETn's release at `ss`. Whether this is the mechanism behind
   #153's non-physical branch is not tested here (#153 is operator-held).

## What remains open

- **Upstream.** A model-card defect in the sky130 `01v8` devices at `ss`
  (negative `Pclm` in bin 41 at W = 0.42 um, long L), hidden by
  `set ng_nomodcheck`, which the PDK's own `libs.tech/ngspice/spinit` and this
  repo's `sim/spiceinit` and block testbench all carry. Tracked at #553. The
  fleet token cannot search third-party trackers, so an existing report at
  google/skywater-pdk, RTimothyEdwards/open_pdks or ngspice/ngspice is neither
  found nor ruled out; the reproducer is `inputs/dev-01v8-ss-xmn1-modcheck.cir`,
  whose 8-line minimal form is in #553.
- **`ng_nomodcheck` in the harness.** Dropping it would surface this class of
  fault at the cost of refusing every sky130 model the check already rejects;
  that is a harness decision, out of scope here.
- **Group A** (the 24 ramp rows) is untouched: #521 owns the threshold, and
  the four late crossings among passing rows stay as recorded.
- **The unseeded schematic operating point.** The grid's schematic legs at
  `ss` and `tt` run with PTAT frozen at -2.02 V. It did not move the release
  at `ss`; the other corners and the Iq leg are not measured here.
- Item 7 needs a passing block-level grid; nothing here is one.

## klt gaps

None demonstrated by this increment. The runs do not involve `klt`: the decks
are hand-derived from committed netlists and the device probes use the PDK
library directly. The substitution that carries the defect onto the block is
the #467 `model_mismatch` already filed upstream (klayout-tools#1912, #2402,
#6185). klayout-tools#7904 and #7905 from `../diagnosis-454/` stand unchanged.
The defect is in the PDK model, not in ngspice (both engines report the same
Fatal with the check on), so no ngspice issue is filed.

## Reproducibility

- Engine: ngspice-47 via the `ngspice` wrapper on `PATH`
  (`~/.local/opt/ngspice-47p1`; the wrapper exports `SPICE_LIB_DIR` so that
  `spinit` is found -- running the bare binary only adds a spinit warning).
  Default SPARSE 1.3 linear solver; integration method and `trtol` as the
  testbench's own `.options method=gear trtol=50` line sets them, unchanged
  from `../diagnosis-454-3`. The two `-ngspice42` logs are the host's `/usr/bin/ngspice`
  (ngspice-42), run on the same decks from the same scratch directory.
- PDK: `~/.ciel/sky130A` (the `sim/pdk.json` pin, open_pdks `f6eeac7d`), `.lib
  ss` or `.lib tt` of `libs.tech/combined/sky130.lib.spice`, 27 C.
- Substitutions: `<repo>` -> `/home/ubuntu/GitHub/sky130-temp-por/.loom/worktrees/issue-454`
  (checkout at `0a6640c8`); `~` -> `/home/ubuntu`. Each deck was copied to a
  scratch directory as `<run>.run.cir` beside `tb.spice` (the block decks).
- Command, one at a time: `ngspice -b <run>.run.cir > <run>-run.txt 2>&1`.
  Wall times: block runs 2.1 - 3.1 s, device decks 1.7 - 3.0 s.
- `derive-variants.sh` regenerates every `inputs/dut/*.spice` byte for byte
  (`cmp`), and `swap-all` from it is `cmp`-identical to
  `../diagnosis-454-2/inputs/schematic-dut.flat.01v8swap.spice`.
- `runs/search-xpor-minimize.txt`: the 29 search runs were generated by
  `derive-variants.sh swap-inst:<list>` with the lists in the log and the
  archived deck form; their decks and logs were scratch and are not committed;
  the two decisive sets, `swap-block:xpor` and `swap-inst:X.xpor.XMN1`, are
  re-run from committed inputs as `ss-swap-block-xpor` and `ss-swap-inst-xmn1`.
- `dev-grid-check.sh`: the calls are the `## model ... corner ... W=[...] L=[...]`
  header lines of `runs/dev-grid-check-run.txt`; about 7.5 minutes single core.
