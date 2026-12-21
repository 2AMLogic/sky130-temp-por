# Upstream report: negative `pdits` in the sky130 `nfet_05v0_nvt` model (bin 11 and its long-length twins)

**Status: draft, ready to file. Nothing has been filed.** The defect is in the
sky130 `nfet_05v0_nvt` model card, not in this repository or in ngspice. Filing it on a
third-party tracker is a human step (section 9). Found while testing a #467 prediction
in #454; the finding's own evidence is
`layout/temp_por_top/pex/records/20261124-092216-9307a231/diagnosis-454-5/` on `main`
(#562, merged while this report was being written). Everything below was re-derived
here from an 8-line, one-device deck plus a 270-run grid and a card scan, so it does
not depend on those records.

This is the second sky130 model-card finding of the #553 class (a parameter the
standard sky130 ngspice init never checks); the first is
[`sky130-01v8-ss-negative-pclm.md`](sky130-01v8-ss-negative-pclm.md).

## 1. Summary

The installed sky130 library gives `sky130_fd_pr__nfet_05v0_nvt` a **negative
per-instance DITS coefficient `pdits`** in the last quarter-micron of its
long-length range. The card itself carries the negative number: bins 1, 6 and 11
(`nhvnative_model.1` / `.6` / `.11`, the three `lmin = 8E-6 lmax = 2.525E-5` bins
for wide, medium and narrow W) all set `pdits = -2.630332E-3` with
`lpdits = 6.539373E-8`, and BSIM4 evaluates the two as `pdits + lpdits / Leff`.
That sum is positive only while `Leff < 24.861 um`, which leaves the failing strip
at the **long** end of the bin: drawn L above 24.989 um (`ss`), 25.000 um (`tt`) or
25.011 um (`ff`), at every W, up to the bin's `lmax` of 25.25 um.

With ngspice's BSIM4 parameter check **enabled**, the simulator refuses such a
device:

- `ss`: `Fatal: pdits = -1.16352e-06 is negative.` (L = 25 um, W = 1 um, 27 C)
- `tt`: `Fatal: pdits = -2.40727e-10 is negative.` (same cell; 2.3 pm inside the strip)
- `ff`: passes at L = 25 um and fails from 25.011 um up (`-2.40727e-10` at 25.011 um).

The strip's position moves with the corner only through the poly-CD skew in
`lint` (`sw_polycd` = +5.5 / 0 / -5.5 nm at `ss` / `tt` / `ff`), so the three edges
are exactly 11 nm of drawn L apart, and the value at the first failing cell of each
corner is the same number. W does not enter: the bins set no `wpdits` / `ppdits`,
and the grid prints byte-identical values at W = 0.42 um and W = 1.0 um.

The block's `XMASSIST` (`L = 25 W = 1`, `design/netlist/temp_por_top.spice:216`) is
drawn 11 nm inside the strip at `ss` and 2.3 pm inside it at `tt`, and 11 nm
outside it at `ff`.

One correction and one clarification of the originating issue's text (#560),
both measured in section 6:

- It said the check "fails for bin 11 below that Leff". The sign is the other way:
  the check fails for `Leff` **above** 24.861 um.
- It said the failure is "at any corner". Each corner has a failing strip, but the
  block's cell is refused at `ss` and `tt` and accepted at `ff`.

A scan of all 373 BSIM4 `.model` blocks in the 22 `sky130_fd_pr__*` cards
(section 7) finds every non-zero `lpdits` / `wpdits` / `ppdits` and every negative
`pdits` in this one card. Six of its 15 bins carry a negative nominal `pdits`, and
the per-instance value goes negative somewhere in 7 of the 15 at `ss`, `tt` or
`ff`. Besides the long-length strip, three bins (4, 9, 14) go negative at **`ff`**
near L = 1 um, the opposite corner, and bin 10 at `ss` near W = 1 um. Each of
those was confirmed at one cell per corner in ngspice.

## 2. Where to file

| Tracker | Why |
|---|---|
| `google/skywater-pdk` | The card is headed "Copyright 2020 The SkyWater PDK Authors"; the DITS coefficients and the `sw_polycd` / `sw_activecd` skew parameters are authored there. |
| `RTimothyEdwards/open_pdks` | Packages the cards into `libs.tech/combined/continuous/models_fet/` as installed here (its `libs.tech/combined/README` says the directory "replace[s] the models from the original skywater-pdk repository"); may want to track or carry a fix. |
| ngspice | **Not** a destination. ngspice behaves correctly with its check on (it refuses a negative parameter) and does what it is told with the check off. |

**Duplicate status: unknown.** No existing report was found *or ruled out* for
this defect on either tracker: the fleet token cannot search third-party trackers.
Whoever files it should search `pdits`, `lpdits`, `nomodcheck` and
`nhvnative_model` / `nfet_05v0_nvt` first, and add a link here either way.

## 3. Environment (as re-run here, 2026-11-30)

| Item | Value |
|---|---|
| PDK pin | open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, variant `sky130A` (this repo's `sim/pdk.json`; the installed tree's `SOURCES` file says the same), `~/.ciel/sky130A` resolving to `~/.ciel/ciel/sky130/versions/f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7/sky130A` |
| Library | `libs.tech/combined/sky130.lib.spice`, sections `ss`, `tt`, `ff` (each includes `continuous/models_fet.spice`, which includes all 22 `sky130_fd_pr__*.spice` cards) |
| Card | `libs.tech/combined/continuous/models_fet/sky130_fd_pr__nfet_05v0_nvt.spice`, `.model nhvnative_model.11 nmos` at lines 1027-1118 (`pdits` / `lpdits` at 1072-1073; the same two numbers at 88-89 for bin 1 and 549-550 for bin 6) |
| Simulator | ngspice-47 (`ngspice-47 : Circuit level simulation program`, `Compiled with KLU Direct Linear Solver`, Linux x86_64); no other version was exercised |
| Origin of the finding | `layout/temp_por_top/pex/records/20261124-092216-9307a231/diagnosis-454-5/` on `main`: `inputs/dev-nvt-{ss,tt}.cir` is the deck of section 4 and `runs/dev-nvt-{ss,tt}-run.txt` carry the same two `Fatal` lines (ngspice-47); `runs/ss-{ext,sch}-modcheck-run.txt` are the two block legs stopped at `xdut.x$115` and `xdut.x.xpor.xmassist`, both on `nhvnative_model.11`. Cited, **not re-run here**. |
| Temperature | 27 C (`.temp 27`), except the six runs of section 6c |
| Host rule | Every run is a single `ngspice -b -n` on one device; no grid was sent to a batch backend. |

## 4. Reproducer (8 lines, parameter check enabled)

```spice
.lib ~/.ciel/sky130A/libs.tech/combined/sky130.lib.spice ss
.temp 27
XD d g s b sky130_fd_pr__nfet_05v0_nvt L=25 W=1
VG g 0 0
VS s 0 0
VB b 0 0
VD d 0 0
.op
.end
```

Command (the `-n` flag stops ngspice from reading any `.spiceinit`, so the
parameter check is on; the re-run host has no `.spiceinit` in the home or scratch
directory either):

```bash
ngspice -b -n repro.spice      # exit status 1
```

Output at `ss`, verbatim except that blank lines and the timing/resource trailer are
dropped:

```
Checking parameters for BSIM 4.5 model xd:nhvnative_model.11
Fatal: pdits = -1.16352e-06 is negative.
Fatal error: detected during BSIM4v5.5.0 parameter checking for 
    model xd:nhvnative_model.11 of device instance m.xd.msky130_fd_pr__nfet_05v0_nvt
doAnalyses: no such parameter on this device or parameter is missing
run simulation(s) aborted
Note: No compatibility mode selected!
Circuit: *lib ~/.ciel/sky130A/libs.tech/combined/sky130.lib.spice ss
Doing analysis at TEMP = 27.000000 and TNOM = 27.000000
Using SPARSE 1.3 as Direct Linear Solver
```

With `tt` in the `.lib` line the output is identical except for two lines:

```
Fatal: pdits = -2.40727e-10 is negative.
Circuit: *lib ~/.ciel/sky130A/libs.tech/combined/sky130.lib.spice tt
```

With `ff` the deck runs to completion (exit status 0; by the card's numbers the
value there is +1.164072e-06, section 6b). As in the #553 report, the deck has no
title line, so ngspice shows the `.lib` line as the circuit name; a failed check is
also written to a `bsim4v5.out` file in the current directory, so run the
reproducer outside a repository checkout.

Under the standard sky130 ngspice init (`set ng_nomodcheck`, which the PDK's own
`libs.tech/ngspice/spinit` sets and this repo's `sim/spiceinit` inherits) the same
two decks do **not** abort: the single device's operating point solves at all
terminals at 0 V (exit status 0 at both `ss` and `tt`). What the negative
coefficient then does to the device's currents is not characterised here (section
7, "Not claimed").

## 5. What the check computes, and how it was pinned down

### The card

`.model nhvnative_model.11 nmos` (lines 1027-1118 of the card):

- `lmin = 8E-6 lmax = 2.525E-5 wmin = 4.2E-7 wmax = 1E-6`, `level = 54`,
  `version = 4.5`, `binunit = 2`
- `lint = {6.93E-8-sw_polycd}`, `wint = {4.5E-8+sw_activecd}`, `xl = 0`, `xw = 0`,
  `dlc = 6.0712E-8`, `dwc = 0`
- `pdits = -2.630332E-3`, `lpdits = 6.539373E-8`, `pditsl = 0`, `pditsd = 0`;
  `wpdits` and `ppdits` are not set (BSIM4's default 0; ngspice's `show` prints 0
  for both)
- `continuous/parameters_fet_<corner>.spice`:
  `.param sw_polycd = {0.0+corner_factor*5.5e-09} + ...` and
  `.param sw_activecd = {0.0+corner_factor*2.25e-08} + ...` at `ss`; both
  `corner_factor*0.0` at `tt`, `sf` and `fs`; `-5.5e-09` and `-2.25e-08` at `ff`.
  With `corner_factor = 1` and the Monte Carlo switch off, `lint` is 63.8 nm at
  `ss`, 69.3 nm at `tt` and 74.8 nm at `ff`; `wint` is 67.5, 45.0 and 22.5 nm.
- No file under `libs.tech/combined/corners/` or `parameters/` sets `pdits`.

### Observed

The value ngspice refuses is

```
pdits + lpdits / Leff          with Leff = L - 2 * lint
```

- `Leff` and `Weff` were read from ngspice itself, with the check off and a
  `.control` / `set ng_nomodcheck` / `run` / `show <instance>` / `.endc` block in
  front of the deck of section 4: at `ss`, `leff = 2.48724e-05` and
  `weff = 8.65e-07` (25 - 2 x 0.0638 = 24.8724 um; 1 - 2 x 0.0675 = 0.865 um); at
  `tt`, `leff = 2.48614e-05` and `weff = 9.1e-07`. Two more cells read the same
  way agree: bin 10 at `ss`, L = 0.95 um, W = 1.001 um prints `leff = 8.224e-07`,
  `weff = 8.66e-07`; bin 14 at `ff`, L = 1.001 um, W = 0.43 um prints
  `leff = 8.514e-07`, `weff = 3.85e-07`.
- With those, the sum reproduces the two quoted lines to all six printed digits:

  | Cell | Formula | ngspice printed |
  |---|---|---|
  | `ss`, L = 25 um, W = 1 um | -1.163524e-06 | `-1.16352e-06` |
  | `tt`, L = 25 um, W = 1 um | -2.407266e-10 | `-2.40727e-10` |

- Across the whole grid of section 6 (270 runs), the formula reproduces the printed
  value of **all 77 refused cells** to the six digits ngspice prints, is
  non-negative at **all 137 accepted cells** in bins whose value varies with
  geometry, and the 51 accepted cells in bins whose value is a non-negative
  constant cannot fail. Bins 9 (`wpdits`, `ppdits`) and 10 (`wpdits`) are among
  the refused cells, so the `wpdits / Weff` and `ppdits / (Leff * Weff)` terms of
  the four-term sum are covered by the same agreement. `pditsl` / `pditsd` are 0 on
  every one of the 373 blocks and were left out.

The ngspice source was not available on the re-run host; the sum above is the one
that reproduces ngspice-47's output, nothing more (the #553 report made the same
caveat for the `Pclm` binning).

### Derived

`pdits + lpdits / Leff` is zero at `Leff = lpdits / |pdits|` = **24.8614 um**, and
since `lpdits` is positive the sum **falls** as `Leff` grows: it is negative for
every `Leff` above that. In drawn L that is

| Corner | `lint` | drawn L above which bin 11 is refused |
|---|---|---|
| `ss` | 63.8 nm | 24.988998 um |
| `tt` | 69.3 nm | 24.999998 um |
| `ff` | 74.8 nm | 25.010998 um |

so the refused strip is 0.261 um (`ss`), 0.250 um (`tt`) or 0.239 um (`ff`) wide
at the top of a 17.25 um bin. Section 6b confirms all three to 0.001 um.

## 6. Extent of bin 11: measured

One device per deck, all terminals at 0 V, parameter check **enabled**
(`ngspice -b -n`), run one at a time on the re-run host. Each row is a separate
`ngspice -b`; "pass" means the `.op` solved (exit status 0); a backticked number is
the value in the deck's `Fatal: pdits = ...` line (exit status 1). Every row of
every table names `nhvnative_model.11` unless the table says otherwise. All 270
rows, with the temperature ngspice reported for each, are in
[`sky130-nvt-bin11-negative-pdits/grid.csv`](sky130-nvt-bin11-negative-pdits/grid.csv).

### 6a. Coarse (W, L) grid, 27 C

Verdicts are identical at `ss`, `tt` and `ff` for every cell, so one column set
serves all three. L = 8.0 um and 8.001 um are named `nhvnative_model.12` by
ngspice (section 6d).

| L (um) \ W (um) | bin named | 0.42 | 0.5 | 0.6 | 0.7 | 0.8 | 0.9 | 1 |
|---|---|---|---|---|---|---|---|---|
| 8 | 12 | pass | pass | pass | pass | pass | pass | pass |
| 8.001 | 12 | pass | pass | pass | pass | pass | pass | pass |
| 12 | 11 | pass | pass | pass | pass | pass | pass | pass |
| 16 | 11 | pass | pass | pass | pass | pass | pass | pass |
| 20 | 11 | pass | pass | pass | pass | pass | pass | pass |
| 24 | 11 | pass | pass | pass | pass | pass | pass | pass |
| 25.25 | 11 | fail | fail | fail | fail | fail | fail | fail |

(147 runs: the 141 of the coarse set, plus the L = 25.25 um runs at W = 0.42 and
1.0 um, which the fine set of 6b also holds.) On the L = 25.25 um row the printed
value is the same at all seven W for a given corner: `-2.73271e-05` at `ss`,
`-2.61869e-05` at `tt`, `-2.50456e-05` at `ff`.

### 6b. Fine L near the flip, 27 C, both W edges of the bin

| L (um) | ss, W = 1 um | ss, W = 0.42 um | tt, W = 1 um | tt, W = 0.42 um | ff, W = 1 um | ff, W = 0.42 um |
|---|---|---|---|---|---|---|
| 24.9 | pass | pass | pass | pass | pass | pass |
| 24.95 | pass | pass | pass | pass | pass | pass |
| 24.98 | pass | pass | pass | pass | pass | pass |
| 24.988 | pass | - | - | - | - | - |
| 24.989 | `-2.40727e-10` | - | - | - | - | - |
| 24.99 | `-1.06036e-07` | `-1.06036e-07` | pass | pass | pass | pass |
| 24.999 | - | - | pass | - | - | - |
| 25 | `-1.16352e-06` | `-1.16352e-06` | `-2.40727e-10` | `-2.40727e-10` | pass | pass |
| 25.001 | - | - | `-1.06036e-07` | - | - | - |
| 25.01 | `-2.22016e-06` | `-2.22016e-06` | `-1.05781e-06` | `-1.05781e-06` | pass | pass |
| 25.011 | - | - | - | - | `-2.40727e-10` | - |
| 25.012 | - | - | - | - | `-1.06036e-07` | - |
| 25.02 | `-3.27595e-06` | `-3.27595e-06` | `-2.11454e-06` | `-2.11454e-06` | `-9.52095e-07` | `-9.52095e-07` |
| 25.05 | `-6.43823e-06` | `-6.43823e-06` | `-5.27961e-06` | `-5.27961e-06` | `-4.11997e-06` | `-4.11997e-06` |
| 25.1 | `-1.16918e-05` | `-1.16918e-05` | `-1.05378e-05` | `-1.05378e-05` | `-9.38284e-06` | `-9.38284e-06` |
| 25.2 | `-2.21361e-05` | `-2.21361e-05` | `-2.09913e-05` | `-2.09913e-05` | `-1.98455e-05` | `-1.98455e-05` |
| 25.25 | `-2.73271e-05` | `-2.73271e-05` | `-2.61869e-05` | `-2.61869e-05` | `-2.50456e-05` | `-2.50456e-05` |

What this establishes:

- **Where the sign flips**: between 24.988 and 24.989 um (`ss`), 24.999 and
  25.000 um (`tt`), 25.010 and 25.011 um (`ff`), to the 0.001 um of the grid,
  which is where section 5 put each edge. The `Leff = 24.861 um` inference of the
  issue stands; its "below" does not (section 1).
- **The three edges are one edge**: 24.989 (`ss`), 25.000 (`tt`) and 25.011 um
  (`ff`) all give `Leff = 24.8614 um` and all print `-2.40727e-10`; 24.99, 25.001
  and 25.012 um all print `-1.06036e-07`. The corner moves the strip by exactly
  2 x 5.5 nm, the poly-CD skew in `lint`, and nothing else.
- **W does not enter**: at every refused L the W = 0.42 um and W = 1.0 um cells
  print the same number, at all three corners.
- **The block's cell**: L = 25 um is refused at `ss` (by 11 nm) and at `tt` (by
  2.3 pm: `-2.40727e-10`), accepted at `ff` (by 11 nm).

The `ff` row at 25.0 um and the `tt` rows at 24.999 and 25.001 um were computed
from the card with `scan_pdits.py --cell` before they were run (predicted
+1.164072e-06, +1.055634e-07 and -1.060363e-07) and came out as predicted.

### 6c. Temperature, at L = 25 um, W = 1 um

| Corner | `.temp` (C) | TEMP / TNOM printed by ngspice | Result |
|---|---|---|---|
| `ss` | -40 | -40.000000 / 27.000000 | `Fatal: pdits = -1.16352e-06` |
| `ss` | 27 | 27.000000 / 27.000000 | `Fatal: pdits = -1.16352e-06` |
| `ss` | 125 | 125.000000 / 27.000000 | `Fatal: pdits = -1.16352e-06` |
| `tt` | -40 | -40.000000 / 27.000000 | `Fatal: pdits = -2.40727e-10` |
| `tt` | 27 | 27.000000 / 27.000000 | `Fatal: pdits = -2.40727e-10` |
| `tt` | 125 | 125.000000 / 27.000000 | `Fatal: pdits = -2.40727e-10` |
| `ff` | -40, 27, 125 | as above | pass at each |

The refused value does not depend on temperature, as the formula of section 5
has no temperature term. (`.temp` moves TEMP and leaves TNOM at 27 C.)

### 6d. Bin edges as ngspice selects them, 27 C

Recorded because they decide what "bin 11" is; not explained here.

| L (um) | W (um) | Bin named by ngspice | Corners run | Result |
|---|---|---|---|---|
| 7.99 | 1 | 12 | 3 | pass |
| 8 | 0.4199, 0.42 ... 1, 1.0001 | 12 | 3 | pass |
| 8.001 | 0.42 ... 1 | 12 | 3 | pass |
| 8.005, 8.01, 8.02, 8.05, 8.1, 8.5 | 0.42 | 11 | `ss` | pass |
| 12 | 0.4199 | 11 | `ss` | pass |
| 12 | 0.415, 0.41 | none (`could not find a valid modelname`) | `ss` | no simulation |
| 12 | 1.0001 | 11 | `ss` | pass |
| 12 | 1.005, 1.01, 1.02, 1.05, 1.1 | 6 | `ss` | pass |
| 25 | 1.0001 | 11 | 3 | refused at `ss`, `tt` with the W = 1 um value; passes at `ff` |
| 25.25 | 0.42 ... 1, 1.0001 | 11 | 3 | refused as in 6b |
| 25.26 | 0.5 | none (`could not find a valid modelname`) | 3 | no simulation |

So L = 8.0 um belongs to bin 12 and L = 25.25 um to bin 11; W = 1.0 um belongs
to bin 11, not to bin 6. The five no-bin cells are the grid's five "other" rows
(exit status 1 with no analysis run); they are refused for a different reason and
are not counted either way.

### 6e. A second, non-fatal warning on the same cells

Two of the 77 refused runs also print a line that does not abort the run:

```
Fatal: pdits = -1.11891e-05 is negative.
Warning: Pdibl2 = -1.11891e-05 is negative.
```

(bin 10, `ss`, L = 0.95 um, W = 1.001 um) and

```
Fatal: pdits = -0.000345456 is negative.
Warning: Pdibl2 = -1.11501e-05 is negative.
```

(bin 14, `ff`, L = 1.001 um, W = 0.43 um). The numbers say `Pdibl2` is the DIBL
coefficient the card spells `pdiblc2`, evaluated the same way as section 5: bin 10
sets `pdiblc2 = 2.202222E-4` and `wpdiblc2 = -2.004022E-10`, the same pair as its
`pdits` / `wpdits`, which is why its warning carries the refused value; bin 14
sets `pdiblc2 = 9.49314E-4` and `lpdiblc2 = -8.177391E-10`, which gives
-1.115006e-05 at the `ff` `Leff` of 0.8514 um. ngspice treats a negative
`pdiblc2` as a warning only; these runs abort on `pdits`. The extent of negative
`pdiblc2` across the cards was **not** scanned; it is recorded as an observation
and belongs in the input to the harness ruling of section 10.

## 7. Extent beyond bin 11: the card scan, and what was confirmed in ngspice

[`scan_pdits.py`](sky130-nvt-bin11-negative-pdits/scan_pdits.py) is a read-only
script (stdlib only, writes nothing) that parses every `.model` with
`level = 54` in the 22 `sky130_fd_pr__*.spice` cards the library includes, and
evaluates the four-term sum of section 5 over each bin's own
`[lmin, lmax] x [wmin, wmax]` at `ss`, `tt` and `ff`, taking `lint` / `wint` from
the installed corner parameter files. Its output against the pinned PDK is
[`scan_pdits.txt`](sky130-nvt-bin11-negative-pdits/scan_pdits.txt). **Everything in
this section is computed from card numbers unless the last column says it was
run.**

### 7a. The whole library

- 22 cards, 373 `.model` blocks, all `level = 54` (372 say `version = 4.5`, the
  `pfet_20v0` card's one block says `4.62`). `sky130_fd_pr__nfet_20v0_base.0`
  is defined in three cards (`nfet_20v0`, `nfet_20v0_iso`, `nfet_20v0_nvt`);
  the scan lists it once per card.
- `lpdits`, `wpdits` or `ppdits` other than 0 occur in **one card**,
  `nfet_05v0_nvt` (15 bins), and that card holds the only negative `pdits`
  values. The other 358 blocks set `pdits` to 0 (307 blocks) or to a positive
  constant with no companions (51: all 40 `nfet_01v8_lvt` bins at +1.4427e-15,
  all 8 `nfet_03v3_nvt` bins at +5.6668e-16, and one block each at +2.0e-4,
  +1.1249e-12 and +3.0411e-13), so their per-instance value cannot be negative.
  A plain `grep 'pdits = -'` over the cards is **not** a scan: it also matches
  `lpdits = -`.
- Bins with a negative nominal `pdits`: **6** (bins 1, 3, 6, 8, 11, 13).
- Bins whose per-instance value is negative somewhere in the bin: **4 at `ss`**
  (1, 6, 10, 11), **4 at `tt`** (1, 6, 11, 14), **6 at `ff`** (1, 4, 6, 9, 11, 14);
  **7** at any of the three (1, 4, 6, 9, 10, 11, 14).

### 7b. The `nfet_05v0_nvt` card, bin by bin

| Bin | L (um) | W (um) | `pdits` | `lpdits` | `wpdits` | `ppdits` | Computed: where the value goes negative | Run in ngspice (27 C) |
|---|---|---|---|---|---|---|---|---|
| 1 | 8-25.25 | 10-101 | -2.6303e-3 | +6.5394e-8 | 0 | 0 | same strip as bin 11, all three corners | L = 25.2, W = 10.1 um: refused at `ss` (`-2.21361e-05`), `tt` (`-2.09913e-05`), `ff` (`-1.98455e-05`) |
| 2 | 4-8 | 10-101 | +4.6145e-3 | +8.4390e-9 | 0 | 0 | nowhere (minimum +5.6880e-3) | not run |
| 3 | 2-4 | 10-101 | -5.4852e-3 | +4.7438e-8 | 0 | 0 | nowhere (minimum +6.8000e-3) | not run |
| 4 | 1-2 | 10-101 | +3.7056e-2 | -3.1748e-8 | 0 | 0 | `ff` only, at the short-L end (minimum -2.7676e-4 at L = 1 um); +2.0e-4 at `tt`, +6.6e-4 at `ss` there | L = 1.001, W = 10.1 um: refused at `ff` (`-0.000232907`); passes at `ss`, `tt` |
| 5 | 0.9-1 | 10-101 | +2.0000e-4 | 0 | 0 | 0 | nowhere | not run |
| 6 | 8-25.25 | 1-10 | -2.6303e-3 | +6.5394e-8 | 0 | 0 | same strip as bin 11 | `ff`: L = 25.2, W = 5 um refused (`-1.98455e-05`); L = 25.0, W = 5 um passes |
| 7 | 4-8 | 1-10 | +4.5060e-3 | +9.2922e-9 | +1.0756e-9 | -8.4559e-15 | nowhere (minimum +5.6880e-3) | not run |
| 8 | 2-4 | 1-10 | -5.6634e-3 | +4.8560e-8 | +1.7655e-9 | -1.1120e-14 | nowhere (minimum +5.6880e-3) | not run |
| 9 | 1-2 | 1-10 | +3.7829e-2 | -3.2396e-8 | -7.6610e-9 | +6.4265e-15 | `ff` only, at short L and narrow W (minimum -3.7502e-4 at L = 1, W = 1 um); +2.2e-8 at `tt` there | L = 1.001, W = 1.001 um: refused at `ff` (`-0.000339448`); passes at `ss`, `tt` |
| 10 | 0.9-1 | 1-10 | +2.2022e-4 | 0 | -2.0040e-10 | 0 | `ss` only, at narrow W (minimum -1.1457e-5 at W = 1 um); +2.2e-12 at `tt` there, i.e. on the boundary | L = 0.95, W = 1.001 um: refused at `ss` (`-1.11891e-05`); passes at `tt`, `ff` |
| 11 | 8-25.25 | 0.42-1 | -2.6303e-3 | +6.5394e-8 | 0 | 0 | the strip of section 6 | the grid of section 6 |
| 12 | 4-8 | 0.42-1 | +5.6880e-3 | 0 | 0 | 0 | nowhere | L = 8.0 and 8.001 um, 7 W, 3 corners: pass |
| 13 | 2-4 | 0.42-1 | -3.7232e-3 | +3.6341e-8 | 0 | 0 | nowhere (minimum +5.6880e-3) | not run |
| 14 | 1-2 | 0.42-1 | +2.9410e-2 | -2.5334e-8 | 0 | 0 | `ff` at the short-L end (minimum -3.8045e-4 at L = 1 um); at `tt` only the bottom edge (minimum -2.3e-8 at L = 1 um; +3.4e-6 at L = 1.0001 um); +3.7e-4 at `ss` there | L = 1.001, W = 0.43 um: refused at `ff` (`-0.000345456`); passes at `ss`, `tt` |
| 15 | 0.9-1 | 0.42-1 | 0 | 0 | 0 | 0 | nowhere | not run |

Every refused value in the last column equals the scan's prediction for that cell
to the six printed digits, and every "passes" is a cell the scan predicted as
positive; those 17 cells were chosen from the scan output before they were run.
Bins 3, 8 and 13 show why the count of negative nominal values (6) is not the
count of refused bins: there `lpdits / Leff` is larger than `|pdits|` over the
whole bin, and the value never reaches zero. The opposite happens in bins 4, 9,
10 and 14, whose nominal `pdits` is positive but whose `lpdits` / `wpdits` carry
it below zero on one side of the bin. At L = 1.0 um, W = 1.0 um, `tt`, the
computed value is +2.2e-8 (bin 9), +2.2e-12 (bin 10) and -2.3e-8 (bin 14): zero
to rounding, so around that geometry the sign is decided by the corner skew, not
by the card.

### Not claimed

- That any bin marked "not run" is clean in ngspice; only the card numbers say so.
- That `sf`, `fs`, the Monte Carlo sections, the `sky130B` variant or any
  temperature other than -40, 27 and 125 C behave as here. (`sf` and `fs` set
  `sw_polycd` and `sw_activecd` to 0 like `tt`, so the card numbers are the `tt`
  ones; they were not run.)
- What the negative `pdits` (or `pdiblc2`) does to the device's currents with the
  check off (section 4); no bias other than all-0 V was run.
- Which side the maintainers should fix (the bin coefficients, the skew, or the
  bin edges). This report only locates the cause.

## 8. Why it matters beyond one deck

- This is not a corner-skew artefact of an otherwise valid card, the shape the
  #553 defect has: the negative number is printed on the card in three bins, and
  the skew only moves a 0.25 um strip by 11 nm.
- The strip is a plain drawn size. `nfet_05v0_nvt` exists in this library for
  long channels (its `lmax` is 25.25 um), and the longest 1.5 % of that range is
  refused at `ss` and `tt`.
- For this block, with the check on, both pex legs of `temp_por_top` stop at
  `XMASSIST` before any `01v8` device is reached (`diagnosis-454-5/` on `main`,
  section 3, not re-run here). So on this block the check cannot be used to
  surface the #553 fault: it refuses the schematic leg, which the grid passes at
  this corner, on the same line as the extracted one.
- Under the standard init none of this is visible: with `ng_nomodcheck` the deck
  of section 4 solves normally.

## 9. Human step

1. Search the two trackers for an existing report (section 2).
2. File this report upstream, adapting section 1 as the issue body and attaching
   sections 4-7 as the reproduction. The Builder does not file anything on a
   third-party tracker.
3. Record the upstream issue URL(s) here, under this heading, and on #560.

## 10. What this repository does about it

- This report, the card scan and its output, and the 270-row grid, all under
  `docs/upstream/`. Nothing under `sim/`, `design/` or `layout/` changed, and
  `sim/spiceinit` is not edited (its hash is attested in
  `manifests/attestations/item-9.json`).
- **Not** changed, and still deferred to #553: whether any `sim/` campaign should
  run with the parameter check enabled. That ruling now has two concrete
  refusals as input, and they point the same way: with the check on,
  `temp_por_top` is refused at `XMASSIST` (`nfet_05v0_nvt` bin 11, this report,
  at `ss` and `tt`) before it can reach the `01v8` bin-41 cell that #553 found
  (refused at `ss` only). Enabling the check wholesale is therefore not a usable
  way to surface either fault on this block. The check's non-fatal output is also
  not empty elsewhere: `A2` clamp warnings at the `01v8` bin-41 cells (#553) and
  `Pdibl2` warnings at two of the cells above (section 6e).
- The caveat on `ng_nomodcheck` in `sim/README.md` names the #553 report only;
  this report does not edit it.

## Evidence files

| File | What it is |
|---|---|
| `sky130-nvt-bin11-negative-pdits/grid.csv` | The 270 `ngspice -b -n` runs of section 6 and the 17 confirmation cells of section 7b: `set` (A coarse grid, B fine L, C flip brackets, D bin edges, E temperature, F`n` scan confirmation in bin `n`), `corner`, `temp_c`, `l_um`, `w_um`, `exit_status`, `verdict` (`pass` = `.op` solved, `fail` = `Fatal: pdits` line, `other` = no bin), `bin` (as named by ngspice), `pdits_printed` (the refused value), `temp_printed` (TEMP / TNOM from the log), `note` (any other `Warning` / `Error` line). |
| `sky130-nvt-bin11-negative-pdits/scan_pdits.py` | The read-only card scan (`python3 -I <path> [--all] [--cell MODEL:CORNER:L:W]`; needs the pinned PDK at `$PDK_ROOT/sky130A` or `~/.ciel/sky130A`). |
| `sky130-nvt-bin11-negative-pdits/scan_pdits.txt` | Its output against the pinned PDK on the re-run host (negative minimums only; `--all` prints all 373 bins). |

The deck of every grid run is the 8 lines of section 4 with the corner, `.temp`,
`L` and `W` of its row; the loop that produced `grid.csv` is a plain sequential
`while read` over a cell list, one `ngspice -b -n` per line, each in a scratch
directory.
