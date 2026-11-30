# The #467 prediction measured on the extracted netlist: restoring `g5v0d10v5` removes the ss/3.300V/27C abort on both testbenches -- issue #454 (2026-11-29)

**New appended evidence.** Nothing in `../diagnosis-454/`, `../diagnosis-454-2/`,
`../diagnosis-454-3/`, `../diagnosis-454-4/`, `../grid/`, the pilot or any earlier
record is edited. `../diagnosis-454-4/README.md` closed the abort's cause on the
schematic side (one device's model, `X.xpor.XMN1`) and left the extracted side as
a prediction: "an extracted netlist with `g5v0d10v5` on `XMN1` (the `hvi`
re-render) cannot meet the failing cell; if its `ss` rows still abort after it,
that is a different cause". This directory runs that comparison on the committed
extracted netlist itself: the extracted DUT with `XMN1`'s counterpart restored to
`g5v0d10v5`, and with all 114 MOS model names restored (the set the #467 `hvi`
re-render would extract), on both grid testbenches. Every run is single-point and
local (one `ngspice -b` per run, sequential, `ss/3.300V/27C`; no grid, no fleet
job). Item 7 stays `unmet`.

| where | what |
|---|---|
| `inputs/derive-extracted-variants.sh` | derives both extracted DUT variants from `../grid/temp_por_top.pex.spice` (its default source path, `../../grid/temp_por_top.pex.spice`, is relative to `inputs/`) |
| `inputs/temp_por_top.pex.xmn1-5v.spice` | the extracted netlist with only `X$32`'s model name changed, as run |
| `inputs/temp_por_top.pex.all-5v.spice` | the extracted netlist with all 114 `01v8` model names changed, as run |
| `inputs/tb.spice` | byte-identical to `../diagnosis-454/inputs/tb.spice` (the ramp testbench) |
| `inputs/tb-iq-por.spice` | `../grid/artifacts/01-request-iq-por.extracted-dut-testbench.spice` minus its DUT `.include` line, the way `../diagnosis-454/inputs/tb.spice` was derived from the ramp artifact |
| `inputs/tb-modcheck.spice` | `tb.spice` minus its `.control` / `set ng_nomodcheck` / `.endc` block |
| `inputs/deck-*.cir` | the block decks as run (paths written `<repo>` / `~`, like the earlier records); line 3 of each names its DUT |
| `inputs/dev-nvt-{ss,tt}.cir` | one `nfet_05v0_nvt` at `X.xpor.XMASSIST`'s geometry, parameter check on |
| `runs/*-run.txt` | the ngspice-47 run logs (`.txt` because the repo `.gitignore` excludes `*.log` outside `sim/*/corners/`) |

## Summary

| question left open by `../diagnosis-454-4/` | answer (measured here, `ss/3.300V/27C`) |
|---|---|
| Is the extracted abort `XMN1`'s model, on the extracted netlist itself? | **Yes, at this corner.** Changing only `X$32`'s model name to `g5v0d10v5`, with the parasitic network and the other 113 `01v8` devices in place, gives an operating point and a 30 ms transient on both testbenches. The unmodified deck still aborts with the archived signature (`ss-ext`, `ss-iq-ext`). |
| Does that make the `ss` rows pass? | **No.** With 113 `01v8` devices left the circuit has an operating point but never starts: PTAT and CTAT at 1.1e-7 V at 30 ms, RESETn max 31.4 mV at 10.24 us and 86 nV at 30 ms. A completed transient without a crossing, not an abort. |
| Does the #467 model set start and release? | **Yes, at this corner.** All 114 model names restored: both decks converge directly and all three grid measurements take values: crossing 2.95411 ms (schematic 2.86202 ms), `vdd_at_release` 3.3 V, `iq_por_settled` -6.51981e-05 A (schematic -7.29743e-05 A). |
| Can ngspice's parameter check enumerate the invalid models on this deck? | **No.** With the check on, both legs stop at the first device it checks, `XMASSIST`'s `nfet_05v0_nvt` (`pdits` negative at `ss` and `tt`), before any `01v8` instance (#560). |

## The decks

`derive-extracted-variants.sh <spec> <out>` rewrites MOS model names in
`../grid/temp_por_top.pex.spice` and nothing else. Each spec fails (exit 1)
unless it rewrote exactly the lines it expects, and both committed variants
regenerate from it byte for byte (`cmp`).

| spec | lines changed | MOS models afterwards |
|---|---|---|
| `xmn1-5v` | 1: `X$32`'s model name, `nfet_01v8` -> `nfet_g5v0d10v5` | 60 `nfet_01v8`, 1 `nfet_g5v0d10v5`, 53 `pfet_01v8`, 1 `nfet_05v0_nvt` |
| `all-5v` | 114: every `nfet_01v8` (61) -> `nfet_g5v0d10v5`, every `pfet_01v8` (53) -> `pfet_g5v0d10v5` | 61 `nfet_g5v0d10v5`, 53 `pfet_g5v0d10v5`, 1 `nfet_05v0_nvt`: the schematic DUT's model multiset |

`X$32 PDN__t0 IBIAS|ibias__t5 VSS__t110 VSS__t83 ... L=20 W=0.42` is
`X.xpor.XMN1 xpor.PDN IBIAS VSS VSS ... L=20 W=0.42`'s counterpart (same
terminals and geometry), the only W = 0.42 um MOS in the extracted netlist, as
`../diagnosis-454-4/README.md` records. Instance order, node names, geometry, the
parasitic `R`/`C` cards and every other byte are the extracted netlist's own.
The instance parameters are the extractor's, not the schematic's (see the
`nrd`/`nrs` observation below).

Block decks:

- The ramp variants (`deck-ss-ext-xmn1-5v.cir`, `deck-ss-ext-all-5v.cir`) are the
  archived `../diagnosis-454/inputs/deck_ss.cir` with line 3 repointed and one
  card appended after `t_release_v_ih`: the grid's own
  `.meas tran vdd_at_release FIND v(vdd) WHEN v(resetn)=2.64 RISE=1`
  (post-processing only; the archived deck did not carry it). The two differ from
  each other in line 3 only. The ramp control is the archived deck itself,
  verbatim.
- The Iq decks (`deck-ss-iq-*.cir`) have no archived predecessor. Each is the
  archived deck's form with the Iq testbench (`tb-iq-por.spice`), the grid's
  `.meas tran iq_por_settled AVG i(bvdd) FROM=0.025 TO=0.03` card in place of the
  crossing card, and the DUT on line 3: `ss-iq-sch` ->
  `../grid/artifacts/schematic-dut.flat.spice`, `ss-iq-ext` ->
  `../grid/temp_por_top.pex.spice`, the two variants -> the files above. The
  `ss-iq-sch` run anchors this deck form to the grid: it reproduces the grid's
  schematic `iq_por_settled` at this corner to all six digits (-7.29743e-05 A).
- The `*-modcheck` decks are the archived ramp deck (`ss-ext-modcheck`) and
  `../diagnosis-454-3/inputs/deck-ss-sch.cir` (`ss-sch-modcheck`) with
  `set ng_nomodcheck` removed and `tb.spice` swapped for `tb-modcheck.spice`, so
  ngspice's parameter check stays on.

## Results -- ramp testbench (`tb.spice`)

| run | DUT | initial operating point | transient time advanced | RESETn crossed 2.64 V within 30 ms | run status |
|---|---|---|---|---|---|
| `ss-ext` | extracted, as committed | **not converged**: `singular matrix` at `xdut.ptat_trim__t0`; dynamic gmin, true gmin and source stepping all fail; `Transient op failed, timestep too small` | **no**: `No. of Data Rows : 0`, `tran simulation(s) aborted` | not measurable | **incomplete** (aborted at the initial operating point) |
| `ss-ext-xmn1-5v` | `X$32` restored | direct NR: `singular matrix` at `xdut.ptat_trim__t0`; **dynamic gmin completed** -> the all-zero solution (PTAT -1.9e-102 V) | **yes**: 3035 rows to 30 ms | **no**: RESETn max 31.3986 mV at 10.24 us, 86.452 nV at 30 ms | complete, no crossing |
| `ss-ext-all-5v` | all 114 restored | **converged directly** (no singular-matrix line, no gmin stepping); PTAT **-3.39363 V** at t = 0 (the false operating point, below) | **yes**: 3060 rows to 30 ms | **yes**: `t_release_v_ih = 2.95411e-03` s, `vdd_at_release = 3.30000` V | complete |

| run | PTAT at 30 ms | CTAT at 30 ms | RESETn at 10 / 20 / 30 ms | RESETn max |
|---|---|---|---|---|
| `ss-ext-xmn1-5v` | 1.11822e-07 V | 1.13637e-07 V | 8.64608e-08 / 8.64527e-08 / 8.64520e-08 V | 3.13986e-02 V at 1.02400e-05 s |
| `ss-ext-all-5v` | **-3.39342 V** | 6.58969e-01 V | 2.96250 V at all three | 2.96250 V at 2.96318e-03 s |
| `../diagnosis-454-3/runs/ss-sch-run.txt` (the schematic, for reference) | -2.02436 V | 6.58612e-01 V | 3.01087 V at all three | 3.01089 V at 2.86317e-03 s |

- `ss-ext` reproduces the archived abort: the sorted non-blank line sets of its
  733-line log and `../diagnosis-454/inputs/ss-run.txt` are identical except for
  the `Circuit:` line (`~` expanded here) and one `nan` token that stdout/stderr
  interleaving splits across two lines. Same first singular node, same fallback
  order, same trouble instance (`xdut.x$116`), 0 data rows.
- `ss-ext-xmn1-5v` is a completed transient without a crossing, not an abort:
  ngspice took every step to 30 ms (`vdd30 = 3.30000 V`) and only the two
  crossing-dependent measurements fail (`out of interval`). The analog core never
  starts: PTAT and CTAT stay at 1e-7 V for the whole run.

## Results -- Iq testbench (`tb-iq-por.spice`)

| run | DUT | initial operating point | transient time advanced | `iq_por_settled`, mean of `i(bvdd)` over [25, 30] ms | run status |
|---|---|---|---|---|---|
| `ss-iq-sch` | schematic | converged directly | **yes**: 3012 rows | **-7.29743e-05 A** (the grid's schematic value) | complete |
| `ss-iq-ext` | extracted, as committed | **not converged**: dynamic gmin, true gmin and source stepping all fail (`singular matrix` at `xdut.sns` during source stepping; the direct NR prints no singular-matrix line); `Transient op failed, timestep too small` | **no**: `No. of Data Rows : 0`, aborted | not measurable | **incomplete** |
| `ss-iq-ext-xmn1-5v` | `X$32` restored | converged directly (all-zero) | **yes**: 3019 rows | -2.09050e-06 A | complete, of a circuit that never starts |
| `ss-iq-ext-all-5v` | all 114 restored | converged directly (all-zero) | **yes**: 3013 rows | **-6.51981e-05 A** | complete |

RESETn is forced to 0 V by `VRST` in this testbench, so there is no crossing to
measure, and PTAT and CTAT sit at 1.7e-8 V in the schematic run too (the forced-low
state disables `temp_core`; that is the state the row is defined on). The
-2.09050e-06 A of `ss-iq-ext-xmn1-5v` is the same dead state as its ramp run
(identical PTAT and CTAT at 30 ms, 1.11822e-07 / 1.13637e-07 V), not a settled
POR current. Both aborts report the same trouble instance (`xdut.x$116`) and
`Timestep too small; initial timepoint`; as `../diagnosis-454-4/` found, the
singular-matrix node is not a stable signature.

## The three grid rows at ss/3.300V/27C

| grid measurement | schematic (grid = rerun) | extracted, as committed | extracted, `X$32` restored | extracted, all 114 restored |
|---|---|---|---|---|
| `request-ramp.t_release_v_ih` | 2.86202e-03 s | error (abort) | no value: no crossing in 30 ms | **2.95411e-03 s** (+3.2 %) |
| `request-ramp.vdd_at_release` | 3.3 V | error (abort) | no value | **3.30000 V** |
| `request-iq-por.iq_por_settled` | -7.29743e-05 A | error (abort) | -2.09050e-06 A (dead circuit) | **-6.51981e-05 A** (10.7 % smaller magnitude) |

The grid recorded all three as `error` on the extracted side
(`../diagnosis-454/error-rows.tsv` rows 31, 40 and 49: `singular_matrix` +
`timestep_too_small` + `nonconvergence` + `analysis_aborted`), and the two
control reruns reproduce that class on both testbenches. The percentages in the
last column are arithmetic on the two values; whether they fall inside the pex
tolerance is the grid's grading, not this record's, and no tolerance is stated in
`../pextb-grid/request-*.json`.

## What this establishes

1. **On the extracted netlist, the abort is one model name.** Changing `X$32`'s
   model name alone turns the abort into a completed transient on both
   testbenches, with the parasitic network, the extractor's instance parameters
   and the other 113 `01v8` devices in place. `../diagnosis-454-4/`'s inference
   for the extracted side ("the 27 `ss` abort rows have one cause") is thereby
   measured at `ss/3.300V/27C`; for the other eight `ss` corners it stays an
   inference (the parameter check that flags the cell depends on (L, W) and the
   corner section only, not on temperature, supply or bias).
2. **Restoring it alone does not make the rows pass.** With the other 113 `01v8`
   devices the circuit reaches an operating point but never starts, so the ramp
   rows would read as a completed transient without a crossing and the Iq row
   would carry a dead circuit's current. This is consistent with
   `../diagnosis-454-4/`'s `block-xcmp` result on the schematic (the comparator's
   18 devices swapped alone: complete, no crossing, PTAT 16.6 nV); which devices
   keep it from starting is not isolated here.
3. **The #467 model set neither aborts nor fails to start at this corner.** With
   all 114 names restored both decks converge directly, without gmin stepping,
   and all three measurements take values: the crossing is 92.1 us later than the
   schematic's (+3.2 %), `vdd_at_release` is 3.3 V on both sides, and the settled
   Iq is 10.7 % smaller in magnitude. So the `../diagnosis-454-4/` prediction
   holds here in its strong form: with the model set restored, nothing aborts.
   If the post-#467 extraction still aborts at this corner, the model names are
   not the cause. This is the committed extracted netlist with model names
   restored, not the post-#467 extraction: the re-render is made at a new klt pin
   and its netlist may differ in geometry, instance parameters and parasitics.
   It does not establish the post-#467 grid, and item 7 needs that grid.

## The parameter check cannot enumerate on this deck

| run | DUT | first model ngspice checks | outcome |
|---|---|---|---|
| `ss-ext-modcheck` | extracted, as committed, `set ng_nomodcheck` removed | `xdut.x$115:nhvnative_model.11` | `Fatal: pdits = -1.16352e-06 is negative.`; `tran simulation(s) aborted`; no data |
| `ss-sch-modcheck` | schematic, `set ng_nomodcheck` removed | `xdut.x.xpor.xmassist:nhvnative_model.11` | the same `Fatal` line; aborted; no data |
| `dev-nvt-ss` | one `nfet_05v0_nvt`, L = 25 um, W = 1 um, `.lib ss` | `xd:nhvnative_model.11` | `Fatal: pdits = -1.16352e-06 is negative.`; `run simulation(s) aborted` |
| `dev-nvt-tt` | the same device, `.lib tt` | `xd:nhvnative_model.11` | `Fatal: pdits = -2.40727e-10 is negative.`; aborted |

The probe was meant to list every invalid `01v8` cell in the extracted netlist.
It cannot: ngspice stops at the first invalid model, and the first one it
checks is not an `01v8` device but `XMASSIST`'s `nfet_05v0_nvt` (extracted
`X$115`), which both legs instantiate. The check therefore refuses the schematic
leg -- which the grid passes at this corner -- on the same line as the extracted
one, and is not a pass/fail discriminator for this block. Standalone, the device
fails at `tt` as well as `ss`, so unlike the #553 `Pclm` cell this one is not
corner-specific. The card's bin 11 carries a negative nominal `pdits`
(`pdits = -2.630332e-3`, `lpdits = 6.539373e-8`, `lmin = 8 um`, `lmax = 25.25 um`,
`wmin = 0.42 um`, `wmax = 1 um` in
`libs.tech/combined/continuous/models_fet/sky130_fd_pr__nfet_05v0_nvt.spice`) and no
corner file sets `pdits`; by the binning sum that sign holds for bin 11 below
Leff = 24.86 um at any corner (an inference from the formula; only the
L = 25 um, W = 1 um cell at 27 C is measured). This is a second sky130 model-card
finding of the #553 class and bears on the harness question #553 left open:
enabling the check on `temp_por_top` refuses both legs at this device before the
`01v8` cell is reached. Tracked as #560; not acted on here.

## Observation: the false PTAT operating point is on the extracted leg too

`ss-ext-all-5v` converged directly to a non-physical operating point. At t = 0,
with `vdd = 0` and `bvdd#branch = -3.39e-12 A`, `ptat = -3.39363 V` and
`xdut.x$150.t1` / `xdut.x$150.t2` (the `xtemp` XR2 counterpart) sit at
-5.68758 / -7108.35 V. PTAT is still -3.39342 V at 30 ms on the 3.30 V rail
while CTAT sits at 0.659 V and RESETn releases at 2.954 ms. This is the class
`../diagnosis-454-4/` recorded on the schematic (`ss-sch`: PTAT -2.02444 V at
t = 0 and -2.02436 V at 30 ms); here it is on the extracted leg with the models
restored. The grid does not measure PTAT. Whether the state exists on the
extracted leg at the other corners, and its relation to the 24 ramp rows and to
#153, is not tested.

## Observation: the extracted instances carry no `nrd`/`nrs`

The extracted netlist's 115 MOS instances carry no `nrd`/`nrs` (0 occurrences in
`../grid/temp_por_top.pex.spice`); the schematic DUT sets both on all 115
(`X.xpor.XMN1`: `nrd = nrs = 0.6905`; `X.xpor.XMASSIST`: 0.29; `X.xpor.XMPD`:
0.145). So even with the model names restored the extracted deck differs from the
schematic in its instance parameters as well as in its parasitics, and the
+3.2 % / 10.7 % deltas above compare the two across that difference. How much of
each delta the absent parameters, the parasitics and the extractor's own
`AS`/`AD`/`PS`/`PD` values each contribute is not established. Tracked as #561;
not acted on here.

## What remains open

- The other eight `ss` corners: the same cell by inference, not measured.
- Which of the other 113 `01v8` devices keeps the circuit from starting
  (`xcmp` by `../diagnosis-454-4/`'s schematic result; not isolated on the
  extracted netlist).
- Whether the three deltas pass the pex tolerance, and the post-#467 extraction
  itself: the post-#467 grid decides both, and item 7 needs it.
- Group A (the 24 ramp rows) is untouched: #521 owns the threshold.
- The false PTAT operating point is now shown on the extracted leg at one
  corner; the Iq-total leg, the other corners and the #153 relation stay
  untested.
- Upstream: the #553 report (negative `Pclm`) and #560 (negative `pdits`) are
  human filing steps; the harness ruling on `ng_nomodcheck` stays open with two
  concrete refusals as input.

## klt gaps

None demonstrated by this increment. The runs do not involve `klt`: the decks
are hand-derived from committed netlists and the variants are text substitutions.
The parameter-check outcome is ngspice refusing an invalid model with its check
on, which is the check working (the reading #553 gave). The absent `nrd`/`nrs`
on extracted instances is recorded as an observation (#561), not demonstrated as
a tool defect. klayout-tools#7904 and #7905 from `../diagnosis-454/` and the
#467 mismatch (klayout-tools#1912, #2402, #6185) stand unchanged.

## Reproducibility

- Engine: ngspice-47 via the `ngspice` wrapper on `PATH` (`~/.local/opt/ngspice-47p1`;
  the wrapper exports `SPICE_LIB_DIR` so that `spinit` is found). Default SPARSE 1.3
  solver; integration method and `trtol` as the testbench's own
  `.options method=gear trtol=50` line sets them, unchanged from the earlier
  records.
- PDK: `~/.ciel/sky130A` (the `sim/pdk.json` pin, open_pdks `f6eeac7d`),
  `.lib ss` of `libs.tech/combined/sky130.lib.spice` (`dev-nvt-tt`: `.lib tt`), 27 C.
- Substitutions: `<repo>` ->
  `/home/ubuntu/GitHub/sky130-temp-por/.loom/worktrees/issue-454` (checkout at
  `e91fa139`); `~` -> `/home/ubuntu`. Each deck was copied to a scratch directory
  as `<run>.run.cir` beside `tb.spice`, `tb-iq-por.spice` and `tb-modcheck.spice`.
- Command, one at a time: `ngspice -b <run>.run.cir > <run>-run.txt 2>&1`. The 11
  committed logs are one pass over the committed inputs after the last edit.
  Exit status 0 for the nine block decks and 1 for the two device decks
  (`run simulation(s) aborted`). Wall times in run order (`ss-ext`,
  `ss-ext-xmn1-5v`, `ss-ext-all-5v`, `ss-iq-sch`, `ss-iq-ext`, `ss-iq-ext-xmn1-5v`,
  `ss-iq-ext-all-5v`, `ss-ext-modcheck`, `ss-sch-modcheck`, `dev-nvt-ss`,
  `dev-nvt-tt`): 4.8, 7.8, 7.9, 6.4, 5.6, 6.8, 16.0, 5.2, 4.8, 4.1, 3.8 s.
- Input checks made before reading the results: both variants regenerate byte for
  byte; `xmn1-5v` differs from the extracted netlist in exactly line 111; `all-5v`
  differs in 114 lines, each naming an `01v8` model, and its model multiset equals
  the schematic DUT's; `derive-extracted-variants.sh xmn1-5v` exits 1 on an input
  without the `X$32` line; `tb.spice` is `cmp`-identical to
  `../diagnosis-454/inputs/tb.spice`; `tb-iq-por.spice` differs from the grid's Iq
  testbench artifact in its DUT `.include` line only; `ss-ext` reproduces the
  archived abort; `ss-iq-sch` reproduces the grid's schematic Iq value.
- Input digests (sha256): `grid/temp_por_top.pex.spice`
  `27086204bda4ba1c65b87aac54d4545fa2c5395f92fc99a17ef1a3e3f410bb47`;
  `temp_por_top.pex.xmn1-5v.spice`
  `e986f2add20b10d5756f1bfcf00161ee3aced8a8ecec3fbc547f0a06fe533c04`;
  `temp_por_top.pex.all-5v.spice`
  `5f22e72220e05e0460a7614f5d71934ffc6dc248a63fde436705675ae42fd05d`;
  `grid/artifacts/schematic-dut.flat.spice`
  `c2e8f53d755f4cab03abc77466f701ba2f29c7d4a64f36ed1ad846bcf1793e2c`;
  `tb.spice` `d11836aa0418bf90d5f984c51924bb0eb92e588c55f7980eb3c977832cfd7865`;
  `tb-iq-por.spice`
  `9ba2b2b0c7dd2b4147d4ef4d21247ff6ec48111303b94d186d666361e29e1009`;
  `sky130.lib.spice`
  `48de7c677e2c6e7d09b2559279de9f818be71010a4aa933d728eb4db3b133c84`.

## Disclosure for the cited report

`../grid/klt-pex.report.json` (klt `0.9.2`, grid `status: error`, 84/135 pass,
51 error, 45 corners) is the only report cited; it is unchanged and, like the
pilot, not cited as item 7 in the manifest.

- **`body_bias.status`: `biased`** (`unbiased_device_count: 0`, no unbiased
  nets, no unbiased PMOS body nets).
- **`extraction.model`**: net-to-ground capacitance for every net's own
  (non-coupled) area/perimeter, plus a direct capacitor between the two hub
  nodes of each vertically-overlapping net pair; lateral same-layer coupling
  only for pairs naming a declared `--critical-net`; fringe shielding not
  modelled; one lumped series resistance per net, star-distributed across its
  device terminals, not a per-segment RC ladder unless `--distributed-rc` names
  the net.
- **`model_mismatch`**: `kind: model_set`, `reference_only`
  `sky130_fd_pr__nfet_g5v0d10v5` / `sky130_fd_pr__pfet_g5v0d10v5`,
  `extracted_only` `sky130_fd_pr__nfet_01v8` / `sky130_fd_pr__pfet_01v8`
  (61 + 53 devices). The `all-5v` variant undoes this substitution by hand; the
  `xmn1-5v` variant undoes it on one device.
