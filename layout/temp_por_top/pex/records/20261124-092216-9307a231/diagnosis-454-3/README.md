# MOS-model-only reproduction of the ss/3.300V/27C startup abort -- issue #454 (2026-11-29)

**New appended evidence.** Nothing in `../diagnosis-454/`, `../diagnosis-454-2/`,
`../grid/`, the pilot or any earlier record is edited. This directory answers
the "Remaining work after #524" increment of issue #454: one controlled
comparison at `ss/3.300V/27C` between the original schematic, the schematic
with the 114 MOS model substitutions, and the original extracted ramp deck,
under identical stimulus, solver settings and measurement cards. All runs are
local, one `ngspice -b` each, sequential, single corner (no grid; the fleet
grid stays the graded authority). Item 7 stays `unmet`.

| where | what |
|---|---|
| `inputs/` | the three decks exactly as run (paths written `<repo>` / `~`, like `../diagnosis-454/inputs/`; substitute a checkout root and a PDK root to rerun) and the testbench copy |
| `runs/` | the ngspice-47 run logs (`.txt` because the repo `.gitignore` excludes `*.log` outside `sim/*/corners/`) |

## The three decks differ in one line

`deck-ss-ext.cir` is a byte-identical copy of `../diagnosis-454/inputs/deck_ss.cir`
(the archived extracted reference). `deck-ss-sch.cir` and `deck-ss-sch-01v8swap.cir`
are that file with only line 3, the DUT `.include`, repointed:

| run | DUT netlist (line 3) | MOS models |
|---|---|---|
| `ss-ext` | `../../grid/temp_por_top.pex.spice` | 61 `nfet_01v8` + 53 `pfet_01v8`, with parasitics |
| `ss-sch` | `../../grid/artifacts/schematic-dut.flat.spice` | 61 `nfet_g5v0d10v5` + 53 `pfet_g5v0d10v5`, no parasitics |
| `ss-sch-01v8swap` | `../../diagnosis-454-2/inputs/schematic-dut.flat.01v8swap.spice` | the same 114 MOS as `01v8`, no parasitics |

Stimulus, solver settings and measurement cards are therefore identical across
the three: `.lib ... sky130.lib.spice ss`, `.temp 27`, the testbench's
`V(VDD) = min(3.3 V, 10000 V/s * t)` ramp, `set ng_nomodcheck`, the
`tran 1u 0.03 0 1e-05` window, the `.meas tran t_release_v_ih WHEN v(resetn)=2.64 RISE=1`
card and the seven `meas tran` probes. No other option is set and no
`.spiceinit` was present, so the solver is the ngspice default (the logs read
`Using SPARSE 1.3 as Direct Linear Solver`), as in the archived runs.

Input checks made before running:

- The two schematic DUTs differ in exactly 114 lines, all of them
  `sky130_fd_pr__nfet_g5v0d10v5` -> `sky130_fd_pr__nfet_01v8` (61) or
  `sky130_fd_pr__pfet_g5v0d10v5` -> `sky130_fd_pr__pfet_01v8` (53); applying that
  substitution to the original reproduces the swapped file byte for byte
  (`../diagnosis-454-2/inputs/derive-variants.sh`, variant `01v8swap`). The
  remaining devices (19 `pnp_05v5_W3p40L3p40`, 12 `res_xhigh_po`,
  1 `nfet_05v0_nvt`, `cap_mim_m3_1`) are the same models in both.
- The extracted netlist instantiates that same `01v8` set (61 + 53) and the
  same non-MOS models; it adds the parasitic `R`/`C` cards and the
  `cap_mim` subcircuit cards.
- All three DUTs declare `.subckt temp_por_top VDD VSS PTAT CTAT RESETn`, so the
  testbench's positional `XDUT VDD 0 PTAT CTAT RESETn temp_por_top` maps the
  same way on every leg. `tb.spice` is byte-identical to
  `../diagnosis-454/inputs/tb.spice` and `../diagnosis-454-2/inputs/tb.spice`.

## Results at ss/3.300V/27C

| run | initial operating point | transient time advanced | RESETn crossed 2.64 V within 30 ms | run status |
|---|---|---|---|---|
| `ss-ext` | **not converged**: `singular matrix` at `xdut.ptat_trim__t0`; dynamic gmin, true gmin and source stepping all fail; `Transient op failed, timestep too small` | **no**: `No. of Data Rows : 0`, `tran simulation(s) aborted` | not measurable | **incomplete** (aborted at the first stage, the initial operating point) |
| `ss-sch` | converged directly (no gmin stepping attempted) | **yes**: 3040 rows to 30 ms | **yes**: `t_release_v_ih = 2.86202e-03` s; RESETn 3.01087 V at 10, 20 and 30 ms | complete |
| `ss-sch-01v8swap` | **not converged**: `singular matrix` at `xdut.x.xtemp.xr2.t2`; dynamic gmin, true gmin and source stepping all fail; `Transient op failed, timestep too small` | **no**: `No. of Data Rows : 0`, `tran simulation(s) aborted` | not measurable | **incomplete** (aborted at the first stage, the initial operating point) |

The two aborts are incomplete runs, not completed transients without a
crossing: ngspice never took a transient step, so every `meas` reports
`scale vector time ... has no data` (or `out of interval` for `vmax`). In both
abort logs the only non-`nan` entries of the last-node-voltage table are
`vsetn = 3.3`, `vdd = 0` and `vset#branch = 0`.

Other measurements of the complete run (`ss-sch`): `vdd30 = 3.30000 V`,
`ptat30 = -2.02436 V`, `ctat30 = 0.658612 V`, `vmax = 3.01089 V` at 2.86317 ms.

## Reconciliation with the references

- **Schematic vs the archived grid (2.86202 ms at 3.300 V).** The original
  schematic crosses at `2.86202e-03` s here, the value in
  `../grid/klt-pex.report.json` for `request-ramp.t_release_v_ih` at
  `ss/3.300V/27C` (`schematic_value = 0.00286202`, `schematic_status = pass`).
  No discrepancy. The grid also records `request-ramp.vdd_at_release = 3.3`
  and `request-iq-por.iq_por_settled = -7.29743e-05` on the schematic side at
  this corner; neither measurement is in this deck's card set, so neither is
  re-measured here.
- **Extracted vs the archived abort (`../diagnosis-454/inputs/ss-run.txt`).**
  The rerun reproduces it: the sorted non-blank line sets of the two 733-line
  logs are identical except for one `nan` token that stdout/stderr
  interleaving splits across two lines in the new log. Same first singular node
  (`xdut.ptat_trim__t0`), same second singular node during source stepping
  (`xdut.nz$1`), same failing strategies in the same order, same trouble
  instance (`xdut.x$116`), 0 data rows. Wall time 2.5 s here, 3.3 s archived.

## The two aborts share one signature

The message sequence is the same in `runs/ss-ext-run.txt` and
`runs/ss-sch-01v8swap-run.txt`, and the netlist-specific names map onto the same
devices:

| ngspice report | extracted (`ss-ext`) | swapped schematic (`ss-sch-01v8swap`) | same device? |
|---|---|---|---|
| first `singular matrix` node | `xdut.ptat_trim__t0` = `X$150 PTAT__t0 PTAT_TRIM__t0 VSS__t26 res_xhigh_po l=2652.6` | `xdut.x.xtemp.xr2.t2` = `X.xtemp.XR2 PTAT xtemp.PTAT_TRIM VSS res_xhigh_po L=2652.6` | **yes**: the `PTAT_TRIM`-side terminal of `xtemp` resistor XR2 (L = 2652.6 um) |
| `singular matrix` during source stepping | `xdut.nz$1` (`RNZ_dup1_t0/t1`, `CNZ_dup1`, `Ccc_NZ_PG`: an extraction-only duplicated segment of net `NZ`) | `xdut.xbias.nb` | no: different nets, both reported only after the first failure |
| `trouble with` instance | `xdut.x$116 VSS__t0 VSS__t96 NA__t0 pnp_05v5_W3p40L3p40` | `xdut.x.xbias.xq1 VSS VSS xbias.NA pnp_05v5_W3p40L3p40` | **yes**: the diode-connected PNP in `xbias` (collector and base at VSS, emitter at `NA`) |

## What this establishes

1. **Changing only the MOS models reproduces the extracted startup failure at
   this point.** The schematic with the 114 model names changed to the
   extractor's `01v8` set, with no parasitic element present, aborts at the same
   stage (the initial operating point), with the same strategy failures in the
   same order, the first singular matrix on the same resistor terminal and the
   trouble report on the same PNP, as the extracted deck. The original
   schematic, identical except for those 114 names, converges and releases at
   the grid's 2.86202 ms.
2. **The parasitic network is not required for the abort.** The `../diagnosis-454`
   attribution "solver limitation on the extracted netlist (with its parasitic
   `R`/`C` cards and the BJT substrate wiring)" is superseded at this corner:
   the model substitution of #467 (`model_mismatch` in
   `../grid/klt-pex.report.json`: `nfet/pfet_g5v0d10v5` in the reference,
   `nfet/pfet_01v8` in the extracted, 61 + 53 devices) is sufficient on its own.
   The substitution is the one the grid already reports, so this is a
   demonstrated cause of the 27 group-B rows at `ss/3.300V/27C` and a candidate
   cause at the other eight `ss` corners, where it is inferred, not measured.
3. **The group-B failure is an incomplete run, and the grid's `error` on those
   27 rows is the correct reading.** Nothing was simulated on the extracted side
   at this corner; the rows carry no design information either way.

A prediction that follows, for the first grid run after #467: an extracted
netlist with the `g5v0d10v5` models carries the same device set as the
schematic leg that passes here, so if its `ss` rows still abort, the cause is in
the parasitics or the extraction and not in the models; if they pass, the
model mismatch was the whole cause of group B.

## Observation: the original schematic's own operating point at ss is non-physical in xtemp

The `ss-sch` run converged, but not to the all-zero state that a 0 V rail
implies. Its initial transient solution has `vdd = 0` and
`bvdd#branch = -2.02e-12 A`, yet `ptat = -2.02444 V`,
`xdut.x.xtemp.xr2.t1 = -2.37087 V`, `xdut.x.xtemp.xr2.t2 = -7119.4 V` and
`xdut.xtemp.ptat_trim = -7119.74 V`, and `ptat30 = -2.02436 V` at 30 ms on the
3.30 V rail. RESETn is unaffected in this run: it releases at 2.86202 ms and
holds 3.01087 V. The grid does not measure PTAT, so this state was not recorded
by it. It shows that the non-physical PTAT state described in
`../diagnosis-454-2/` is not exclusive to the `01v8` models or to the
extracted netlist: at `ss` it appears in the original `g5v0d10v5` schematic as
well, with the same `res_xhigh_po` element (XR2) involved. Whether the POR's
release time at this corner is physically meaningful with PTAT at -2.02 V is a
design question this increment does not address. Single point; not generalized.

## What remains open, and the next comparisons

Demonstrated: the abort needs the model substitution and nothing else from the
extraction. Not demonstrated: why the `01v8` device set has no reachable
operating point at `ss` when the `g5v0d10v5` set does. A circuit-model property
(the substituted devices make a different circuit with no usable DC solution
at a 0 V rail) and an ngspice conditioning failure (a solution exists that the
default strategies cannot reach from the trivial guess) are not separated by
these runs. The relation to #153 remains untested. In order of cost, each one
single-point schematic run:

1. **Per-block swap.** Apply the `01v8` substitution to one subcircuit at a
   time (`xbias`, `xtemp`, `xcmp`, `xpor`, the output chain) and find the
   smallest set whose swap alone aborts. The first singular node is in `xtemp`
   and the trouble instance in `xbias`, so those two are the candidates.
2. **Seed the trivial solution.** Repeat `ss-sch-01v8swap` with a 0 V
   `.nodeset` on every node, or with the `res_xhigh_po` instances replaced by
   ideal resistors in a diagnostic copy. Convergence under either would show a
   solver start-point or behavioural-model conditioning problem; a persistent
   failure would point at the device models themselves.
3. **The original schematic's xtemp state.** Establish whether the
   `-7119 V` `ptat_trim` solution in `ss-sch` is the common root: e.g. the
   same ideal-resistor substitution on the original schematic, reading `ptat`.

None of these is needed to grade item 7, and none was run here.

## klt gaps

No new upstream tool defect is demonstrated by these runs. They do not involve
`klt`: the decks are hand-derived from committed netlists and the model swap is
a text substitution. The substitution that suffices to reproduce the abort is
the #467 mismatch already filed upstream (klayout-tools#1912, #2402, #6185) and
tracked here by the klt pin bump and `hvi` re-render in #467. klayout-tools#7904
and #7905 from `../diagnosis-454/` stand unchanged. Whether ngspice-47 should
find the operating point of the swapped circuit is not shown by these runs, so
no ngspice issue is filed.

## Reproducibility

- Engine: ngspice-47 (`~/.local/opt/ngspice-47p1`, banner creation date
  2026-11-13, "Compiled with KLU Direct Linear Solver"; the runs used the
  default SPARSE 1.3 solver). The fleet jobs behind the grid rows also ran
  ngspice-47 (`worker_environment.simulator` in `../grid/klt-pex.report.json`).
- PDK: `~/.ciel/sky130A/libs.tech/combined/sky130.lib.spice` (the `sim/pdk.json`
  pin, open_pdks `f6eeac7d`), section `.lib ss` (lines 163-189:
  `continuous/parameters_fet_ss.spice`, nominal resistor and capacitor
  parameters, `continuous/models_*`, `corners/ss.spice`,
  `corners/ss/specialized_cells.spice`, typical rescap).
- Substitutions: `<repo>` -> `/home/ubuntu/GitHub/sky130-temp-por` (checkout at
  `6ea84c33`; the record tree is byte-identical to `33e70bba`, the commit the
  issue pins); `~` -> `/home/ubuntu`. Each substituted deck was copied to a
  scratch directory as `deck-<run>.run.cir` beside `tb.spice`.
- Command, from that directory, one at a time:
  `ngspice -b deck-<run>.run.cir > <run>-run.txt 2>&1`. All three exited 0.
- Wall times: `ss-ext` 2.5 s, `ss-sch` 2.9 s, `ss-sch-01v8swap` 2.4 s.
- Input digests (sha256): `grid/temp_por_top.pex.spice`
  `27086204bda4ba1c65b87aac54d4545fa2c5395f92fc99a17ef1a3e3f410bb47`;
  `grid/artifacts/schematic-dut.flat.spice`
  `c2e8f53d755f4cab03abc77466f701ba2f29c7d4a64f36ed1ad846bcf1793e2c`;
  `diagnosis-454-2/inputs/schematic-dut.flat.01v8swap.spice`
  `90a85cccf02109a996fc704b7826682f512bd0a34665019ea9791b4713a211a2`;
  `tb.spice` `d11836aa0418bf90d5f984c51924bb0eb92e588c55f7980eb3c977832cfd7865`;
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
  (61 + 53 devices). This is the substitution the `ss-sch-01v8swap` deck
  reproduces by hand, and the one shown here to be sufficient for the abort.

## Correction note (2026-11-29, issue #550)

**Appended correction.** Nothing above is edited, nor is any earlier record.
Two sentences are inaccurate as written; neither changes a measured value or
the conclusion, and the three-leg comparison stands, because `tb.spice` is
byte-identical on all three legs (the "Reproducibility" digest).

1. **"No other option is set ... so the solver is the ngspice default"**
   ("The three decks differ in one line"). The testbench this record ships
   sets two solver options, `inputs/tb.spice` line 24:
   `.options method=gear trtol=50`. All three decks include that file (line 2
   of each), so the option is identical on all three legs, and no other
   `.options` card is in the decks or the three DUT netlists. Neither value
   is ngspice's default: on this record's engine (ngspice-47), a two-element
   scratch deck (not committed), run on 2026-11-29 with `op` then `option`
   in its control block, prints `Integration Method = TRAPEZOIDAL` and
   `trtol = 7.000000` with no `.options` card, and `Integration Method = GEAR`
   and `trtol = 50.000000` with this one. The "ngspice default" claim holds
   for the **linear solver** only: all three logs read `Using SPARSE 1.3 as
   Direct Linear Solver` (`runs/ss-ext-run.txt` line 28,
   `runs/ss-sch-run.txt` line 9, `runs/ss-sch-01v8swap-run.txt` line 56), and
   the same probe prints `Sparse 1.3` with and without the card. The
   comparison is unaffected: the three legs are identically configured, both
   aborts occur at the initial operating point (`Transient op failed`,
   `No. of Data Rows : 0`) before any transient step is integrated, and the
   same option is in the grid's committed testbenches
   (`../grid/artifacts/00-request-ramp.schematic-dut-testbench.spice` and
   `00-request-ramp.extracted-dut-testbench.spice`: this `tb.spice` plus one
   `.include` line), so the grid row the `ss-sch` run matches (`2.86202 ms`)
   carries it too.
2. **"a demonstrated cause of the 27 group-B rows at `ss/3.300V/27C`"**
   ("What this establishes", item 2). That corner carries 3 of the 27 rows,
   and this deck re-measures the ramp testbench only. The three
   `ss/3.300V/27C` rows in `../grid/klt-pex.report.json` are:

   | spec_row | error code | singular node |
   |---|---|---|
   | `request-ramp.t_release_v_ih` | `singular_matrix` | `xdut.ptat_trim__t0` |
   | `request-ramp.vdd_at_release` | `singular_matrix` | `xdut.ptat_trim__t0` |
   | `request-iq-por.iq_por_settled` | `singular_matrix` | `xdut.sns` |

   Restated: the model substitution is a **demonstrated** cause of the two
   `request-ramp` rows at `ss/3.300V/27C`. The `request-iq-por` row at that
   corner (a different testbench with a different reported singular node; not
   re-measured here, as "Reconciliation with the references" already says)
   and the 24 rows at the other eight `ss` corners are a **candidate** cause,
   inferred, not measured.
