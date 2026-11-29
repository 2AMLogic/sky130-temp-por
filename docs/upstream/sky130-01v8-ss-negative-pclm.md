# Upstream report: negative `Pclm` in the sky130 `nfet_01v8` / `pfet_01v8` `ss` corner (bin 41)

**Status: draft, ready to file. Nothing has been filed.** The defect is in the
sky130 `01v8` model cards, not in this repository or in ngspice. Filing it on a
third-party tracker is a human step (section 9). Found while attributing the
`ss`-corner aborts in #454; everything below is design-independent and was
re-derived here from an 8-line, one-device deck, so it does not depend on the
#454 records.

## 1. Summary

At the `ss` process corner, the installed sky130 model library gives
`sky130_fd_pr__nfet_01v8` and `sky130_fd_pr__pfet_01v8` a **negative
channel-length-modulation coefficient `Pclm`** for instances in the
longest-length, minimum-width bin of the `01v8` devices (bin 41,
`nshort_model.41` / `pshort_model.41`: `lmin = 8E-6 lmax = 2.02E-5 wmin = 4.2E-7
wmax = 5.5E-7`). No negative number is on the card: the value is BSIM4's
per-instance binning of `pclm`/`lpclm`/`wpclm`/`ppclm` evaluated at the `ss`
effective geometry (section 7), and it lands on the wrong side of zero only for
the narrowest widths at the longest lengths.

Two consequences, both reproduced here against the pinned PDK:

- With ngspice's BSIM4 parameter check **enabled**, the simulator refuses the
  device: `Fatal: Pclm = -0.00432268 is not positive.` and the run exits 1.
- With the check **disabled** (`set ng_nomodcheck`, which the PDK's own
  `libs.tech/ngspice/spinit` sets and this repo's `sim/spiceinit` inherits), the
  device loads and its operating point is
  **singular**: at all terminals at 0 V, a single device fails dynamic gmin,
  true gmin and source stepping and aborts. Nothing in the log names the model
  parameter; the failure looks like a circuit problem.

Any sky130 design that draws `nfet_01v8` or `pfet_01v8` at W = 0.42 um with a
long L and simulates the `ss` corner has an invalid model on that device, and
under an init that sets `ng_nomodcheck` nothing in the log says so.

## 2. Where to file

| Tracker | Why |
|---|---|
| `google/skywater-pdk` | The model cards and their corner skew parameters are authored there. |
| `RTimothyEdwards/open_pdks` | Packages the cards into `libs.tech/combined/` as installed here; may want to track or carry a fix. |
| ngspice | **Not** a destination. ngspice behaves correctly with its check on (it refuses an invalid parameter) and does what it is told with the check off. |

**Duplicate status: unknown.** No existing report was found *or ruled out* for
this defect on either tracker: the fleet token cannot search third-party
trackers. Whoever files it should search `pclm`, `nomodcheck` and
`nshort_model.41` / bin 41 first, and add a link here either way.

## 3. Environment (as re-run here, 2026-11-29)

| Item | Value |
|---|---|
| PDK pin | open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, variant `sky130A` (this repo's `sim/pdk.json`), installed by ciel 2.6.1 |
| Library | `libs.tech/combined/sky130.lib.spice`, section `ss` (includes `continuous/models_fet.spice`, `continuous/parameters_fet_ss.spice`) |
| Simulator | ngspice-47 (`ngspice-47 : Circuit level simulation program`, Linux x86_64) |
| ngspice-42 | The same failure is reported there by the #454 diagnosis; **not re-run here** (no ngspice-42 on the re-run host). The check-enabled `Fatal` and the check-disabled abort are both expected to be version-independent, since they come from the model card, but only ngspice-47 was exercised for this report. |
| Temperature | 27 C (`.temp 27`) |

## 4. Reproducer (8 lines, parameter check enabled)

```spice
.lib ~/.ciel/sky130A/libs.tech/combined/sky130.lib.spice ss
.temp 27
XD d g s b sky130_fd_pr__nfet_01v8 L=20 W=0.42
VG g 0 0
VS s 0 0
VB b 0 0
VD d 0 0
.op
.end
```

Command (the `-n` flag stops ngspice from reading any `.spiceinit`, so the
parameter check is on; there is no `.spiceinit` in the home directory or the
scratch directory on the re-run host either):

```bash
ngspice -b -n repro.spice      # exit status 1
```

Output, verbatim except that blank lines and the timing/resource trailer are
dropped:

```
Checking parameters for BSIM 4.5 model xd:nshort_model.41
Fatal: Pclm = -0.00432268 is not positive.
Fatal error: detected during BSIM4v5.5.0 parameter checking for 
    model xd:nshort_model.41 of device instance m.xd.msky130_fd_pr__nfet_01v8
doAnalyses: no such parameter on this device or parameter is missing
run simulation(s) aborted
Note: No compatibility mode selected!
Circuit: *lib ~/.ciel/sky130A/libs.tech/combined/sky130.lib.spice ss
Doing analysis at TEMP = 27.000000 and TNOM = 27.000000
Using SPARSE 1.3 as Direct Linear Solver
```

The deck has no title line, so ngspice shows the `.lib` line as the circuit
name (with the leading `.` printed as `*`) and still processes it: the bin
lookup succeeds, which is what makes the check fire. A copy with an explicit
title line in front gives the same output apart from the `Circuit:` line. The
failed check is also written to a `bsim4v5.out` file in the current directory
(overwritten by each later failed check), which is worth knowing before running
the reproducer inside a repository checkout.

## 5. The same deck under the standard sky130 ngspice init

### 5a. Only `set ng_nomodcheck` added

Same deck with a title line and a `.control` / `set ng_nomodcheck` / `.endc`
block in front of the `.lib` line (the form this repo's harness carries in its
netlists), run the same way (`ngspice -b -n`, exit status 1):

```
Warning: singular matrix:  check node m.xd.msky130_fd_pr__nfet_01v8#source
Note: Starting dynamic gmin stepping
Warning: singular matrix:  check node m.xd.msky130_fd_pr__nfet_01v8#source
Warning: Dynamic gmin stepping failed
Note: Starting true gmin stepping
Warning: singular matrix:  check node m.xd.msky130_fd_pr__nfet_01v8#drain
Warning: True gmin stepping failed
Note: Starting source stepping
Warning: singular matrix:  check node m.xd.msky130_fd_pr__nfet_01v8#source
Warning: source stepping failed
Note: Transient op started
Error: Transient op failed, timestep too small
Error: The operating point could not be simulated successfully.
    Any of the following steps may fail.!
…
DC solution failed -
Last Node Voltages
------------------
Node                                   Last Voltage        Previous Iter
----                                   ------------        -------------
d                                                 0                    0
g                          doAnalyses: OP:  Timestep too small; cause unrecorded.
run simulation(s) aborted
                       0                    0
s                                                 0                    0
b                                                 0                    0
vd#branch                                      -nan                 -nan
vb#branch                                      -nan                 -nan
vs#branch                                      -nan                 -nan
vg#branch                                       nan                 -nan
```

(stdout and stderr are interleaved as ngspice wrote them, so `run
simulation(s) aborted` lands inside the node table.) The terminal voltages stay
at 0 V and every branch current is NaN: the model evaluates to nothing usable,
and no line of this log mentions a model parameter. That is the "nothing in the
log says so" in section 1.

### 5b. This repo's `sim/spiceinit` as `./.spiceinit`

`cp sim/spiceinit ./.spiceinit` (the hand-driven path `sim/README.md`
documents: `ngbehavior=hsa`, `set skywaterpdk`, `set ng_nomodcheck`, `option
noinit`, `option klu`), then `ngspice -b` on the section-4 deck, exit status 1:
the same four strategies fail in the same order, with the singular node reported
as `m.xd.msky130_fd_pr__nfet_01v8#drain` each time, then `Error: Transient op
failed, timestep too small` and `run simulation(s) aborted`.

### 5c. Not re-run here

The #454 diagnosis reports that the check-disabled device fails at 8 of 10
terminal biases from 0 to +/-100 mV. Only the all-0 V bias above was re-run for
this report.

## 6. Extent

One device per deck, all terminals at 0 V, `.temp 27`, parameter check
**enabled** (`ngspice -b -n`), run one at a time on the re-run host. Each row
is a separate `ngspice -b`; "passes" means the `.op` solved (exit status 0).

### Re-run here

| Model | Corner | L (um) | W (um) | Result |
|---|---|---|---|---|
| `sky130_fd_pr__nfet_01v8` | `ss` | 20 | 0.42 | `Fatal: Pclm = -0.00432268 is not positive.` (`nshort_model.41`) |
| `sky130_fd_pr__nfet_01v8` | `ss` | 19.5 | 0.42 | `Fatal: Pclm = -0.0025855 is not positive.` (`nshort_model.41`) |
| `sky130_fd_pr__nfet_01v8` | `ss` | 19 | 0.42 | `Fatal: Pclm = -0.000756835 is not positive.` (`nshort_model.41`) |
| `sky130_fd_pr__nfet_01v8` | `ss` | 18 | 0.42 | passes |
| `sky130_fd_pr__nfet_01v8` | `ss` | 20 | 0.43 | passes |
| `sky130_fd_pr__nfet_01v8` | `tt`, `ff`, `sf`, `fs` | 20 | 0.42 | passes at each of the four corners |
| `sky130_fd_pr__pfet_01v8` | `ss` | 20 | 0.42 | `Fatal: Pclm = -0.00102272 is not positive.` (`pshort_model.41`) |
| `sky130_fd_pr__pfet_01v8` | `ss` | 19 | 0.42 | passes, with a non-fatal `Warning: A2 = 1.09159 is larger than 1. A2 is set to 1 and A1 is set to 0.` |
| `sky130_fd_pr__nfet_g5v0d10v5` | `ss` | 20 | 0.42 | passes |
| `sky130_fd_pr__pfet_g5v0d10v5` | `ss` | 20 | 0.42 | passes |

The `pfet_01v8` `ss`/20 um/0.42 um cell also prints the non-fatal `A2` warning
(`A2 = 1.1022`) between its `Fatal: Pclm` line and the fatal-error summary.

### From the #454 diagnosis, not re-run here

- `pfet_01v8` at `tt`, `ff`, `sf`, `fs`: no failing cell on that grid.
- `nfet_g5v0d10v5`, `pfet_g5v0d10v5` at `ss`: no failing cell on that grid
  (the two 20 um/0.42 um cells above are the only ones re-run).
- ngspice-42 reproduces both behaviours.
- The bias sweep of section 5c.

Those records are **not on `main` as of `0a6640c8`**; this report cites them as
the origin of the finding, not as a dependency.

## 7. Why the value is negative

### Observed

In the installed `libs.tech/combined/continuous/models_fet/`:

- `sky130_fd_pr__nfet_01v8.spice`, `.model nshort_model.41 nmos`:
  `pclm = 0.300893230860127`, `lpclm = -2.561722779571456E-6`,
  `wpclm = -1.23542037956327E-7`, `ppclm = 1.296954132286996E-12`,
  `lint = {1.1932E-8-sw_polycd}`, `wint = {2.1859E-8+sw_activecd}`,
  `dlc = 9.87908E-9`, `dwc = 0`, `binunit = 2`.
- `sky130_fd_pr__pfet_01v8.spice`, `.model pshort_model.41 pmos`:
  `pclm = 1.285152216388717`, `lpclm = -2.560425569186176E-5`,
  `wpclm = -6.871287645432993E-7`, `ppclm = 1.370831878422839E-11`,
  `lint = {-1.3994E-8-sw_polycd}`, `wint = {7.3039E-9+sw_activecd}`,
  `dlc = -3E-9`, `dwc = 0`, `binunit = 2`.
- Each device file has 48 bins. All 48 set `pclm`, `lint` and `wint`; the
  `lpclm`/`wpclm`/`ppclm` companions appear in 43/39/36 NFET bins and
  42/39/35 PFET bins (grep counts), so bin 41's four-term form is common but
  not universal. No bin other than 41 was simulated for this report.
- `continuous/parameters_fet_ss.spice`:
  `.param sw_polycd = {0.0+corner_factor*5.5e-09} + ...` and
  `.param sw_activecd = {0.0+corner_factor*2.25e-08} + ...`.
  `parameters_fet_tt.spice`, `_sf.spice` and `_fs.spice` set both to
  `corner_factor*0.0`; `parameters_fet_ff.spice` uses `-5.5e-09` and
  `-2.25e-08`. With `corner_factor = 1` and no Monte Carlo switch, `ss` is the
  only one of the five corners whose two `sw_*` values are positive, and the
  only one at which any re-run cell fails.
- The #454 note cites `pclm_diff_41`, `lint_diff`, `wint_diff`, `dlc_diff` and
  `dwc_diff`. These are namespaced identifiers in the installed tree (e.g.
  `sky130_fd_pr__nfet_01v8__pclm_diff_41 = 0.0` at
  `libs.tech/ngspice/parameters/invariant.spice:2397`), so the note's
  "`pclm_diff_41` is 0.0" is correct and checkable. They do not occur under
  `libs.tech/combined/` (`grep -rn pclm_diff_41` there: 0 hits), the tree the
  `ss` section of `combined/sky130.lib.spice` reads; that section does not
  include `parameters/invariant.spice`, which belongs to the separate legacy
  per-device flow. (`lint_diff`/`dlc_diff`/`dwc_diff` variants do appear under
  `combined/corners/*/specialized_cells.spice`, for special cells only.) In the
  cards the reproducer reads, the only corner-dependent terms are the two
  `{...}` expressions above.

### Derived, and checked against the simulator

BSIM4 bins a card parameter per instance as
`P = p0 + pl/Leff + pw/Weff + pp/(Leff*Weff)`. Taking
`Leff = L - 2*lint` and `Weff = W - 2*wint` with the `ss` values
(`lint = 6.432e-9 m`, `wint = 4.4359e-8 m` for the NFET), the formula gives,
at L = 20 um, W = 0.42 um (`Leff = 19.98714 um`, `Weff = 0.331282 um`):

```
pclm                 =  0.300893
lpclm / Leff         = -0.128169
wpclm / Weff         = -0.372921
ppclm / (Leff*Weff)  =  0.195874
                       ---------
Pclm                 = -0.00432268
```

The same arithmetic reproduces every value ngspice printed, to the six
significant digits ngspice prints:

| Cell (`ss`) | Formula | ngspice printed |
|---|---|---|
| `nfet_01v8`, L = 20 um, W = 0.42 um | -0.00432268 | `-0.00432268` |
| `nfet_01v8`, L = 19.5 um, W = 0.42 um | -0.0025855 | `-0.0025855` |
| `nfet_01v8`, L = 19 um, W = 0.42 um | -0.000756835 | `-0.000756835` |
| `pfet_01v8`, L = 20 um, W = 0.42 um | -0.00102272 | `-0.00102272` |

How this was obtained, so a reader can weigh it: the `lint`/`wint` form of
`Leff`/`Weff` was picked by trying a handful of candidate definitions against
the three values that the #454 cells print; the 19.5 um row was then computed
**before** it was simulated and matched. At the passing cells the formula is
positive (`nfet_01v8` `ss` 18 um/0.42 um: +0.0032055; `ss` 20 um/0.43 um:
+0.000865; `tt` 20 um/0.42 um: +0.016875; `pfet_01v8` `ss` 19 um/0.42 um:
+0.031565), where only the sign is observable.

From the formula (not simulated): at `ss`, bin 41's `Pclm` is zero at
W = 0.4283 um for L = 20 um and at L = 18.80 um for W = 0.42 um (`nfet_01v8`),
and at L = 19.97 um for W = 0.42 um (`pfet_01v8`). So the negative region is
the minimum-width, longest-length corner of the bin, consistent with the
simulated cells: 18 um passes, 19 um and 20 um fail, and 0.43 um passes. With
the raw L and W (no `lint`/`wint`) the same card gives +0.033059, and with the
`tt` skew (both `sw_*` zero) +0.016875: the coefficients themselves are not
negative at the drawn geometry; the `ss` shift of the effective width is what
carries `wpclm/Weff` past the other two terms. `pfet_01v8` bin 41 is close to
zero even at `tt` (+0.000141 by the formula), which is why only its 20 um cell
fails.

### Not claimed

- That the BSIM4 reference defines `Leff`/`Weff` exactly this way; it is the
  definition that reproduces ngspice-47's output, nothing more.
- Any boundary other than the simulated cells; the 0.4283 um, 18.80 um and
  19.97 um figures are formula evaluations.
- That the bins outside 41, other corners than the five standard ones, other
  temperatures, or the `sky130B` variant are clean; they were not simulated.
- Which side the maintainers should fix (the bin-41 coefficients, the `ss`
  `sw_activecd` skew, or both). This report only locates the cause.

## 8. Why it matters beyond one deck

- `set ng_nomodcheck` is in the PDK's own `libs.tech/ngspice/spinit` (line 4)
  and in every init derived from it, so by default the check never runs and the
  first symptom is an unexplained `singular matrix` on a device whose model is
  invalid.
- The failing geometry (W = 0.42 um, L >= 19 um) is a plain drawn size, not an
  out-of-range one: the bin exists precisely for it.
- The simulator cannot help once the check is off: the check-disabled log of
  section 5a names a node, not a parameter.

## 9. Human step

1. Search the two trackers for an existing report (section 2).
2. File this report upstream, adapting section 1 as the issue body and attaching
   sections 4-7 as the reproduction. The Builder does not file anything on a
   third-party tracker.
3. Record the upstream issue URL(s) here, under this heading, and on #553.

## 10. What this repository does about it

- This report, and one caveat sentence in `sim/README.md` pointing here.
  `sim/spiceinit` is deliberately not edited: its hash is attested in
  `manifests/attestations/item-9.json`.
- **Not** changed: whether any `sim/` campaign should run with the parameter
  check enabled. That is a harness policy ruling, out of scope for #553 and to
  be filed and routed separately. Note for that ruling: with the check on, the
  `pfet_01v8` bin-41 cells above also emit the non-fatal `A2` clamp warning, so
  the check is not silent elsewhere either.
- **Not** changed: the PDK model cards, ngspice, or any design W/L.
