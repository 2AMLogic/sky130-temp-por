# sim/iq-top -- assembled temp_por_top Iq (issue #107)

Evidence for DR-003 row 7 `[TBD-4]` por-iq, `[TBD-5]` temp-iq, `[TBD-6]` iq-total,
measured on the assembled, as-drawn `design/netlist/temp_por_top.spice`.
**Evidence only: no numeric ceiling is proposed here**; a follow-on decision
record would use the records. No change to `design/` or `spec/`.

## States

`temp_por_top` has no sensor-enable pin (`temp_core.EN` is driven internally by
`RESETn`), so the states are defined by `RESETn`:

| state | how it is produced | measured |
|---|---|---|
| por-iq | RESETn asserted (low), forced by a 0 V source `VRST` on `RESETn` in the **testbench** (DUT netlist untouched) | directly |
| iq-total | natural released state, temp_core enabled by RESETn | directly, own simulation (never a sum) |
| temp-iq | `iq-total - por-iq` per corner, labelled **incremental** | derived |
| por-iq-natural | RESETn asserted because VDD is held below the rising threshold; **no force source in the deck** (issue #618) | directly, own run and record |

`RESETn` is a DUT output that releases on its own above VPOR-rise, so holding it
low at a valid VDD needs a force. `VRST`'s own current is not in the VDD
measurement; the output stage's contention against it (MOP pushing RESETn high)
flows VDD -> MOP -> RESETn -> VRST, **is** inside `-i(BVDD)`, and is reported
separately as `i(VRST)` (por-iq is also given less that contention). That
contention is a testbench artifact, which is why the operator ruling of
2026-12-06 (issue #618, `/fleet:decide` r27 slate F, option `fixed-core`) moved
the por-iq quoting condition to a **fixed in-reset VDD with natural reset**, and
redefined temp-iq as the **released `temp_core` supply current**; see
[Natural-reset por-iq](#natural-reset-por-iq-issue-618) and
[DR-010](../../spec/decision-records/DR-010-por-iq-quoting-condition-and-temp-iq-definition.md).

## Measurement

Transient from a physical 0 V start (the branch-selecting method used by
`sim/supply-ramp-top` and `sim/temp-core-startup`), fast ramp then constant VDD
to 30 ms; `I = -i(BVDD)` averaged over the trailing 25-30 ms window. Settling is
**checked, not assumed**: the trailing mean must be within 1 % of the 20-25 ms
window mean, the trailing pk-pk within 2 %, VDD on target, and the intended
state holding; otherwise the point is `unsettled`. Thresholds are exploratory
measurement definitions in `experiment.json`, not spec limits.

Per-point status is one of `ok`, `non-physical-branch` (the issue #19/#22/#86
signature in `design/temp_core.md`), `unsettled`, `nonconverged`. All 45 points
per state appear in every record; statistics are given for `ok` points and for
all points that produced a value (flagged ones included).

Per-sub-cell attribution uses four 0 V ammeters inserted by the driver in series
with each sub-cell's VDD pin in the generated deck (electrically ideal, same deck
for both states). Attribution is never summed into iq-total; the direct vs
attribution-sum discrepancy is reported (it checks the instrumentation, KCL).

## Files

| file | role |
|---|---|
| `experiment.json` | claim, grid, state definitions, measurement/settling/physicality definitions; `natural_reset` (issue #618): the ruled condition, the in-reset supply axis, the temp-iq definition and the records its released figures are read from |
| `testbench/tb_temp_por_iq_{por,total}.sch` | the two historical testbenches |
| `testbench/tb_temp_por_iq_por_nat.sch` | the natural-reset testbench (no `VRST`) |
| `run_iq_campaign.py` | `run` (batch fleet), `crosscheck` (one local corner), `record`, `selftest`; `--state por-iq-natural` is its own run and record kind |
| `iq_checker.py` | settling/physicality grading + synthetic selftest cases; the force-current vector is required only of the forced bench |
| `run_iq_sensitivity.py`, `test_solver_sensitivity.py` | issue #160 iq-total solver-sensitivity replicate (`run`, `record`) and its stdlib unit tests |
| `test_campaign_isolation.py`, `test_natural_reset.py` | stdlib unit tests: one bad waveform does not lose the matrix; the natural-reset checker, grid, campaign and record |
| `selftest/` | committed synthetic settled / drifting waveforms |
| `records/`, `corners/`, `netlist-snapshots/` | append-only evidence; a correction is a new record with `Supersedes` |

## Running

```
python3 sim/iq-top/run_iq_campaign.py selftest
python3 sim/iq-top/run_iq_campaign.py run                     # 2 klt sim requests x 45 corners, --backend batch
python3 sim/iq-top/run_iq_campaign.py run --run-id ID --retry-failed --wait-for-capacity 1800
python3 sim/iq-top/run_iq_campaign.py crosscheck --run-id ID  # single local corner tt/27C/3.30V
python3 sim/iq-top/run_iq_campaign.py record --run-id ID
```

The grid is never run locally. A fleet refusal is recorded verbatim in the
record and the issue stays open.

Both recorders' `<state>.traces.json.gz` / `<variant>.traces.json.gz` (the
artifact-store object the record's manifest names) hold, per graded corner,
the fixed columns `run_iq_campaign.TRACE_KEEP` and the `.ic` nodes at a
uniform stride of about 400 samples, plus every node the corner's record
names (`nonphysical_reasons`, `onset`, `initial_sample`) and the exact sample
of each dated `onset.first_exit` / `initial_sample.first_later_excursion`, so
every node, time and voltage a record cites can be looked up in its trace
(issue #821). `time_s` keeps the first sample, is strictly increasing, and is
every column's length. This holds from a klt waveform JSON and from a rawfile
graded by `iq_checker.grade_raw`; records from before the change stay as they
are.

## Re-qualifying a record under a new PDK pin (`--dut-revision`, issue #679)

A successor that must answer "did the PDK re-pin move this result?" has to hold
everything else still, the circuit included. `run` (both drivers) and `crosscheck`
(`run_iq_campaign.py` only; the sensitivity driver has just `run` and `record`)
take `--dut-revision REV [--dut-sha256 HEX]`: the DUT is then read with
`git show REV:design/netlist/temp_por_top.spice` instead of from the working
tree, `--dut-sha256` refuses bytes that are not the hash the superseded record
states, and nothing in the tree is written. `record` takes no DUT flags: it reads the
selection from the run's `run.json` and takes `--supersedes`. A `--retry-failed` run
(or a `crosscheck` on an existing run) defaults to the run's recorded revision; a named
revision or hash must reproduce the recorded bytes. The working tree's own copy stays
the default, so an ordinary campaign's decks are unchanged byte for byte.

```
python3 sim/iq-top/run_iq_campaign.py run --dut-revision df85523 \
    --dut-sha256 19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11 \
    --wait-for-capacity 600
python3 sim/iq-top/run_iq_campaign.py record --run-id ID --supersedes <old-record-id>
```

The deck then carries a `* DUT source:` banner line naming the revision, and
`record --supersedes` compares each saved deck with the superseded record's
committed snapshot: the DUT sections must be byte-identical (the like-for-like
check), and the testbench sections' differing lines are listed, because that
part is netlisted by the submitting host's xschem and may not reproduce an older
netlister's bytes. The record's `Variant` bullet, its claim and a limitation say
which revision ran. The as-drawn DUT keeps moving (#455), so such a record
re-qualifies its predecessor; it is not a measurement of the working tree's
design.

### Standing of the cited records under the current pin (issue #679)

`sim/pdk.json` pins open_pdks `f6eeac7…`. Shared report and signoff-manifest
citations are left to the reconciliation issue; this table is where each cited
`iq-top` record stands.

| cited record | standing | successor / verification |
|---|---|---|
| `20261009-191705-df85523` (por-iq, iq-total, incremental temp-iq) | old pin, runner stamp not reported | superseded by `20261219-190229-5ef33d12`: DUT held at `df85523`, both fleet jobs stamp the pin |
| `20261011-073715-9d8605a-solver-sensitivity` (E12) | old pin, runner stamp not reported | superseded by `20261219-212441-5ef33d12-solver-sensitivity` (102 of 135 fresh points graded), itself superseded by `20261220-051920-5ef33d12-solver-sensitivity`: DUT held at `df85523`, 135 of 135 fresh points graded, all 15 fleet runners stamp the pin; see the recovery note below |
| `20261204-002335-58edda92-solver-sensitivity` (E12b) | new pin | reused: both stored fleet reports re-read from the artifact store, both runners stamp the pin |
| `20261204-085238-5366e271-solver-sensitivity` (E12c) | new pin | reused: 10 of 10 stored fleet reports re-read, every runner stamps the pin |
| `20261206-212751-d4cda11a` (natural reset) | new pin | reused: its stored fleet report re-read, the runner stamps the pin |
| `20261009-182935-cf99f67-checker-selftest`, `20261009-191705-cb8343e-checker-selftest`, `20261206-210947-9e57e446-checker-selftest` | PDK-independent (synthetic currents) | superseded by `20261219-185500-…`, `20261219-185502-…` and `20261219-185505-8a0c4fad-checker-selftest`: every cited case re-run with the same expected and got verdict |

**Tools changed with the PDK.** Both successors also moved the fleet ngspice
(46 to 47) and the host xschem (3.4.4 to 3.4.7); the DUT sections of the saved
decks are byte-identical to the predecessors' (5 of 5), the testbench sections
are not asserted. So a difference is not attributable to the PDK alone. The
append-only corrections `records/20261219-224000-5ef33d12-correction` (E10) and
`records/20261219-224001-5ef33d12-solver-sensitivity-correction` (E12) replace
the "only the PDK differs" claim and separate the E12 assembly directory from
per-variant submission provenance (split job IDs kept, run-to-job mapping
unknown). Cite each successor together with its correction.

**E12 recovery (record `20261220-051920-5ef33d12-solver-sensitivity`, 2026-12-20).** The 33 fresh points of
`20261219-212441-5ef33d12-solver-sensitivity` that had no settled-window value are
recovered; none of them is a change in circuit behavior. (1) The 15 whose runner
passed but whose waveform klt could not convert are graded from the rawfiles the
same fleet jobs kept (`graded_from: rawfile-stream`): none is `ok` -- 8 `non-physical-branch`,
7 `unsettled`. (2) The 18 of `trtol7/fs` and `reltol2e-4/ff` come from two fresh fleet jobs
(`trtol7/fs` `klt-sim-9e756442f374`, `reltol2e-4/ff` `klt-sim-073d621c2599`) that the fleet accepted on
2026-12-20 after refusing the splits (`batch_no_capacity`) eight times on 2026-12-19 and
twice more on 2026-12-20; 12 of them grade from klt's JSON waveform and
6 needed the rawfile grade too. Across the record 21 points
(1.2-8.2 GB rawfiles, 83 GB in all) are graded from rawfiles:
none is `ok` -- 14 `non-physical-branch`, 7 `unsettled`. The rawfile-stream grade equals the JSON grade on 114 of 114
corners of this run that carry both (`recovery.raw_equivalence`). The predecessor's 102
graded points are re-read from the same 13 fleet jobs: identical status and current at
every one of them (max rel diff 0.0e+00);
verdict changes 0, points still without a value 0,
currents beyond the predeclared 1 % rule 0. Per variant, graded
before -> now: `baseline` 45 -> 45, `reltol2e-4` 30 -> 45, `trtol7` 27 -> 45.
Everything else is as the predecessor had it: the 13 re-collected splits are the same jobs,
decks and requests (hash-checked before re-collection), and the two new splits were
submitted with decks byte-identical to the campaign's recorded ones. Cite
`20261219-212441-…` only together with `20261220-051920-5ef33d12-solver-sensitivity` and the corrections
`20261219-224000-5ef33d12-correction` (E10) and
`20261219-224001-5ef33d12-solver-sensitivity-correction` (E12),
`20261220-075729-5ef33d12-correction` and `20261220-080706-5ef33d12-correction` (the last two correct
the record's timestamps: none of its 15 jobs has a recorded submission time); the record's
`citation_lineage` lists the two 2026-12-19 corrections, and the 2026-12-20 `080706` correction names the
four-record citation chain; the `115118` correction identifies the four `NOT SUBMITTED / no report`
rows of its collect history as import summaries, and the `133000` correction (which supersedes its
pointer to scratch files) cites the durable evidence: the 2026-12-19 refusals and the client interruption
of `klt-sim-10303e1dc0b4` are in the predecessor `20261219-212441-…` record's `failed_earlier_attempts` and
outcomes, and their original stderr in its artifact manifest -- distinct from the 2026-12-20 attempts.

`--dut-revision` / `--dut-sha256`: `crosscheck` and `run --retry-failed` bind to the
DUT the run recorded; a run from before `dut_source` existed declines a revision
override and accepts the working tree only if it reproduces its saved decks' DUT
section. A supplied `--dut-sha256` is checked on every path.

A runner stamp is read from `environment.remote.worker_environment.pdk` of
the stored klt report, never from the submitting client's PDK resolution.

## Natural-reset por-iq (issue #618)

**Ruling** (operator, 2026-12-06, attended `/fleet:decide` r27, slate F):
option `fixed-core` -- por-iq is quoted at a **fixed in-reset VDD** with natural
reset, and temp-iq is redefined as a **released `temp_core` supply-current
ceiling**. The ruling fixes the condition's form, not its VDD: the single
in-reset VDD is the integrator's to supply and has not been supplied.

**What is run.** The as-drawn DUT from a 0 V start with **no** reset clamp
(`tb_temp_por_iq_por_nat.sch`), VSET over the predeclared in-reset axis
`experiment.json` `natural_reset.supply_v` = {2.2, 2.4, 2.5, 2.6, 2.68} V -- every
point below DR-004's provisional VPOR-up,min (2.6908 V, sf/-40 C) -- crossed
with the shared process and temperature axes (75 points), as ONE fleet request
in its own run:

```
run_id="iq-nat-618-$(date -u +%Y%m%d-%H%M%S)"
python3 sim/iq-top/run_iq_campaign.py run --state por-iq-natural --run-id "$run_id" --wait-for-capacity 600
python3 sim/iq-top/run_iq_campaign.py run --state por-iq-natural --run-id "$run_id" --retry-failed --wait-for-capacity 600   # only if a request has no usable report
python3 sim/iq-top/run_iq_campaign.py crosscheck --state por-iq-natural --run-id "$run_id"   # one local corner at the top in-reset supply
python3 sim/iq-top/run_iq_campaign.py record --run-id "$run_id"
```

**How it is graded.** `iq_checker.grade` treats `por-iq-natural` like the forced
bench except that it needs **no** `i(vrst)` vector (there is no force source to
read) and `ok` requires RESETn to stay below 50 mV for the whole trailing
(measurement) window -- a corner that releases inside the window is `unsettled`
whatever its current. The settling, VDD-on-target and physicality checks are
unchanged, and `v(xdut.por_raw)` is reported per point as description only.

**What the record says.** Every point with its process, temperature, supply and
status; per-VDD and overall `ok`-only / all-with-value statistics; the largest
RESETn and POR_RAW maxima over the `ok` points; the explicit statement that the
quoting VDD is **not** chosen and **no ceiling is proposed**; and, for the ruled
temp-iq definition, the released `temp_core` supply current read from the
committed iq-total records named in `experiment.json` (`released_sources`), with
its shared-bias boundary (the `vstemp` ammeter closes on `temp_core` alone;
`bias_core` is excluded and drawn by `vsbias`) and the DR-005 (b) loads. That
sensor figure is not re-simulated here: whole-block released-current coverage is
issue #619, and TBD-6 (iq-total) stays with DR-006.

## Solver-sensitivity replicate (issue #160)

DR-006 requires a solver-sensitivity replicate of the natural-release `iq-total`
state before the 17 non-physical points can support an Iq recommendation.
`run_iq_sensitivity.py` re-runs the **whole** 45-point `iq-total` grid (not only
the 17 exclusions: a solver change can move the failure set) as one fleet
request per variant: `baseline` (the unchanged control deck), `trtol7` and
`reltol2e-4` (the #86/#142 discriminators). Only the testbench `.options` line
differs; the DUT, analysis card, windows, guards and grading code are shared.
The comparison criterion (agreement within 1 %) and the classification of the 17
exclusions are predeclared in `experiment.json` `solver_sensitivity`. If one
45-corner job exceeds the fleet's per-job wall-clock ceiling, `--split-process`
resubmits it as one fleet request per MOS corner; timeouts stay explicit
unknowns and nothing is ever run locally.

```
python3 -I sim/iq-top/test_solver_sensitivity.py
python3 sim/iq-top/run_iq_sensitivity.py run --run-id ID [--wait-for-capacity 1800]
python3 sim/iq-top/run_iq_sensitivity.py run --run-id ID --retry-failed --variant trtol7 --split-process
python3 sim/iq-top/run_iq_sensitivity.py record --run-id ID
```

### Re-collecting a finished campaign and grading an unconverted rawfile (issue #679)

klt skips the JSON conversion of a `waveform.raw` over
`options.waveform_max_bytes` (1 GiB) and keeps the rawfile
(`waveform_too_large`). Such a corner has no `waveform.raw.json`, so `record`
used to fall back to its `nonconverged` unknown while the runner had passed.
`iq_checker.grade_raw` now streams that rawfile once with bounded memory and
hands `grade` the first points, the settling windows, the last point and the
point at which each saved node voltage that ends out of bounds last left them,
so every status-bearing number comes from the samples the JSON would have
carried (`onset` is tracked while the same pass streams: per saved node
voltage, whether it was ever inside the bounds and the row where it last left
them). A point graded this way carries
`graded_from: rawfile-stream` with the rawfile's sha256, size and point count;
the rawfiles themselves are not stored. On an assembled run the recorder also
grades every corner klt did convert from its rawfile and records whether the
two grades are identical (`recovery.raw_equivalence`); a streamed grade is kept
per rawfile under `<split>/iq-total/grade-cache/`, keyed by the file's
content sha256, the grading inputs and the grading modules' bytes.

```sh
# Re-collect a finished split campaign's fleet jobs (klt sim --attach; nothing is submitted):
python3 sim/iq-top/run_iq_sensitivity.py assemble --run-id ID \
  --from-record sim/iq-top/records/RECORD.json
# Add splits from sibling run directories of the same campaign (a resubmitted split by its own job id,
# a refused attempt by its klt.stderr); --variant / --process select, --jobs 1 attaches one at a time:
python3 sim/iq-top/run_iq_sensitivity.py assemble --run-id ID --add --jobs 1 --from-run sim/build/iq-top/sensitivity/SIBLING
python3 sim/iq-top/run_iq_sensitivity.py record --run-id ID --supersedes RECORD
```

Every saved deck and request is checked against the campaign's recorded sha256
values before anything is downloaded. A split already in the run directory with
a usable report is refused; one whose attach died is re-collected and its dead
attempt is archived as `attemptN/`. A record from before 2026-12-20 does not
identify its refused attempts, so it cannot be combined with the run it was
recorded from (or a copy assembled from that run): import either one alone,
preferably the run directory. Pass the fresh `--variant` names to
`record`: a record's `variants` list also names the control columns it joined.

## Current-DUT integration-method comparison (issue #619)

The predeclared pair is `baseline` (Gear) and `trap50` (trapezoidal), both at
`trtol=50`. Run five disjoint nine-point requests per setting on a fleet
submit worker configured for the artifact store. Use a new run ID for each
campaign. The recorder joins E10 and the five named E12/E12b columns by corner
ID and grades the two new settings independently over 25–30 ms.

```sh
run_id="iq-total-619-$(date -u +%Y%m%d-%H%M%S)"
python3 sim/iq-top/run_iq_sensitivity.py run --run-id "$run_id" \
  --variant baseline --variant trap50 --split-process --wait-for-capacity 600
# Retry any splits without a usable report, retaining the campaign layout and inputs.
# python3 sim/iq-top/run_iq_sensitivity.py run --run-id "$run_id" --retry-failed --wait-for-capacity 600
python3 sim/iq-top/run_iq_sensitivity.py record --run-id "$run_id" --issue 619 \
  --control-record sim/iq-top/records/20261204-002335-58edda92-solver-sensitivity.json \
  --control-prefix prior_
```

To restrict a retry to one failed split, add `--variant trap50 --process fs`
for the `trap50/fs` request. The driver checks the regenerated deck and request
against the saved campaign inputs before submitting. A timeout report with
errors at every corner is eligible for retry. A split with any non-error
corner keeps its results.

The recorder grades with the `experiment.json` saved at submission and
includes that file with the deck snapshots. For older runs it recovers the
manifest from the checkout or the submission commit by its recorded SHA-256.

Inspect `tt_27c_3.30v` and `ff_-40c_3.63v` under each fresh setting for
RESETn release, excursions beyond the checker’s node bounds, window-to-window
drift and trailing ripple. A `waveform_too_large` diagnostic leaves the
corner unresolved even if a scalar current was returned. Compare the first
departure of the saved internal nodes at a failing and a recovered landing
of the same corner before attributing a mechanism to the solver.

Two 45/45 fresh grids with pairwise current agreement within 1% at every ID
qualify for a measured maximum when the saved decks match apart from the
declared solver option and the saved inputs match their recorded hashes.
Verify the common runner PDK, saved request waits and the binding waveform’s
independent `-i(BVDD)` mean before citing that maximum in the superseding
decision record for #609. When the binding corner kept only a rawfile (no JSON
waveform), that mean is integrated by streaming the rawfile; a binding corner
with neither leaves the maximum unqualified, stated in the record's limitations. Otherwise TBD-6 stays open.

Run `iq-total-619-20261204-042832` (record
`20261204-085238-5366e271-solver-sensitivity`, ten fleet jobs, all with a
600 s wait) gave `baseline` 24/45 `ok`, identical to the E12b fresh `baseline`,
and `trap50` 0/45 `ok`: 32 non-physical landings and 13 physical landings that
fail only the trailing pk-pk check (2.4-9.5 %). The `ok` sets differ at all 24
`baseline`-`ok` corners, so no maximum was released and TBD-6 stays open. At
the 18 corners non-physical under both settings (all 15 points at 27 C and
`ff_-40c`), the first stored sample, the engine's initial solution at VDD = 0 V,
is already outside the node bounds and is identical under both settings. That is
an observation about the starting point, not a demonstrated cause; the E12c
physical-start diagnostic below is its controlled test.

## E12c physical-start diagnostic (issue #619)

The `physical-start` variant adds the `.ic` line in `experiment.json` to the
E12c Gear deck. During the initial operating-point solve, ngspice holds the
nine PTAT and temperature-core nodes that violated the E12c first-sample
bounds at 0 V. It releases those constraints for the transient. The five
process splits cover all three supplies at 27 °C, plus all three at −40 °C
for `ff` (18 distinct corners). Submission and recording compare each deck
and request with its archived E12c Gear input.

On a batch submit worker with the artifact broker configured, run

```sh
run_id="iq-total-619-physical-start-$(date -u +%Y%m%d-%H%M%S)"
python3 sim/iq-top/run_iq_sensitivity.py run --run-id "$run_id" \
  --variant physical-start --split-process --wait-for-capacity 600
# For a failed split, use the same run ID and add --retry-failed --process ff, for example.
python3 sim/iq-top/run_iq_sensitivity.py record --run-id "$run_id"
```

The recorder joins each target to its E12c Gear grade and retrieves the
digest-verified control trace for its measured first time and VDD. It checks
the fresh DUT voltages against the rails at zero supply and reports the
25–30 ms RESETn mean and settled-current grade. VSETN sets the ramp endpoint
and is independently driven throughout. Each pair requires both waveforms,
every saved DUT voltage and every initialized node. Both split receipts must
identify matching executed PDK stamps and confirm use of the unstaged models.
Missing evidence or an image-only stamp leaves the pair unassessable. Even
18 recoveries would leave the two complete agreeing grids required for a
TBD-6 ceiling outstanding.

Run `iq-total-619-physical-start-20261226-030150` (record
`20261226-032515-eb1de212-solver-sensitivity`; five fleet jobs, each with a
600 s wait; the first `fs` launch was refused `batch_no_capacity` after six
attempts and its retry under the same run ID ran) established a physical start
at all 18 IDs: at t = 0 with VDD = 0 V every initialized node reads 0 V and no
saved DUT voltage is outside the unpowered rails, where the E12c first sample
had 5 or 7 nodes outside the bounds. Every pair is assessable: matching
executed PDK stamps, `ngspice-47` on both sides and no comparison error.

Twelve corners then landed `ok` at 18.896-28.340 µA: `tt_27c_{2.97,3.63}v`,
`ss_27c_2.97v` and all three supplies of `ff`, `sf` and `fs` at 27 °C. The
checker's node bounds are fixed per corner, from −0.30 V to the final VDD plus
0.50 V. Eleven of the twelve first cross the lower bound at RESETn release
(`v(xdut.xtemp.nz)` or `v(xdut.xtemp.nd)` to −0.30 ... −0.63 V at 1.9-4.0 ms)
and return. At `tt_27c_3.63v` every evaluated sample stays within −0.30 to
+4.13 V; this does not say that no node went above the instantaneous supply
during the ramp. At `ss_27c_2.97v` the recovered 18.896 µA agrees with the
E12c current (18.899 µA, non-physical there) within 0.02 %. For these twelve
the engine's VDD = 0 V operating point was the cause: deck, solver, stimulus
and checker are unchanged and only the start differs.

Six corners start inside the bounds and leave them later, so a bad starting
point alone does not explain their departures:

- `ff_-40c_{2.97,3.30,3.63}v`: `v(ptat)` leaves the bounds at t = 80.2 µs, as
  the ramp reaches 0.80 V. `v(xdut.bias_ok)`, which had followed the ramp
  (0.29 V at VDD = 0.40 V), falls to zero in the same interval and returns at
  ≈250 µs; RESETn releases at 2.3-2.8 ms. `v(ptat)` settles at −2.097 V with
  `ptat_trim`, `xr2.*` and `xr2trim.t1` at −2.44 V and −7.12 kV. All three
  share this early departure, but the startup paths differ from E12c, where
  those nodes were never inside the bounds. The settled total current is a
  separate outcome: at 3.30 V and 3.63 V it matches E12c to the displayed
  precision (30.894 and 36.482 µA), while at 2.97 V it changes from +25.801 µA
  to −1.532 mA.
- `tt_27c_3.30v`, `ss_27c_{3.30,3.63}v`: at RESETn release (2.69-3.10 ms) the
  temperature core runs away (`nb` and `xr1.t1` to 4.8-5.4 V, `nc` and
  `xr1.t2` to −5.9e8 V) and settles at −4.67 ... −6.24 mA, all of it
  `temp_core`. The E12c currents at these IDs were +23.236 µA, −5.327 mA and
  +25.573 µA in that order. Nominal `tt_27c_3.30v` is in this group and no run
  on the current DUT has a physical settled landing there. (The E12
  requalification, record `20261220-051920-5ef33d12-solver-sensitivity`, did
  land `ok` at 23.243 µA under `trtol7` on the earlier `df855239` DUT.)

No ceiling follows: this subset cannot supply a grid maximum, and the `.ic`
has not been run at the 24 IDs E12c already lands `ok`. Three further E12c
non-physical corners, `ss_-40c_{2.97,3.30}v` and `sf_-40c_3.63v`, had a first
sample inside the bounds, are outside this diagnostic and remain unexplained.

Not all of the detail above can be re-derived from committed evidence. The
recorder graded the full waveforms, but `physical-start.traces.json.gz` keeps a
column subset thinned to about 400 samples per corner, and the rawfiles are not
in the artifact manifest (issue #821). The `v(xdut.xtemp.nz)` / `nd`
excursions of the eleven corners, and the exact first-departure times (such as
80.2 µs), rest on the record's values computed from waveform data not retained.
The trace only brackets the `ff_-40c` departure of `v(ptat)` between 40.2 and
110.2 µs.

Two observations would resolve the six that start physically. For the
`ff_-40c` group, whether the departure at VDD ≈ 0.8 V is a second DC solution of the core or a ramp-rate
artifact: the same deck at a tenth of the ramp rate at `ff_-40c_3.63v` leaves
at the same VDD in the first case and at the same time in the second. For the
release-time group, whether the runaway survives a finer step at the RESETn
edge: a run with `tmax` at 0.1 µs across 2.4-3.4 ms at `tt_27c_3.30v` (E12's
whole-run `trtol7` timed out there, so the tightening has to be windowed).

## Physical-start pair over all 45 corners (issue #619)

The two settings are declared in `experiment.json` `solver_sensitivity.physical_start_pair`
and were fixed before this campaign was submitted.

| | setting A `physical-start-trtol50` | setting B `physical-start-trtol20` |
|---|---|---|
| `.options` | `method=gear trtol=50` (the E12c testbench line) | `method=gear trtol=20` |
| `.ic` card | the nine-node zero-volt card of the diagnostic above | the same card |
| corners | all 45, five nine-point process requests | all 45, five nine-point process requests |

Everything else is shared: the as-drawn DUT, the PDK pin, the 10 kV/s ramp, the `.tran 1u 0.03 0 1e-05`
card, the 25–30 ms window, the settling and physicality checks and the grading code. Each saved deck
must equal the archived E12c Gear split of its process once its options line is restored and the `.ic`
card removed, and each request must equal that split's request. `trtol` 20 is the second setting
because it and `trtol` 50 are the two settings that returned settled physical currents on this DUT
(E12b: 24 `ok` each, currents equal to 1.2e-11 relative at the 21 common `ok` IDs); the trapezoidal
setting of the earlier pair landed 0/45 `ok` in E12c, and `trtol7` and `reltol2e-4` timed out in E12.

Two changed-stimulus diagnostics run in the same campaign and are recorded beside setting A, never
as grid settings:

- `ramp-tenth`: setting A's deck at `ff_-40c_3.63v` with `.param rate=1000`. The first departure
  from the checker's node bounds tracks supply if its VDD is within 10 % of the control's, and time
  if its time is within 10 % of the control's; anything else, a departure at another node or a missing
  run leaves the question open.
- `release-fine`: setting A's deck at `tt_27c_3.30v` with `.tran 1u 0.03 0 1e-07`. klt writes one
  analysis card, so the finer step covers the whole run. The runaway persists if this run also lands
  outside the bounds. The request saves the testbench's vectors plus every `temp_core` node an E12c or
  E12b run reported outside the bounds (`save_vectors`), because a whole run at 0.1 µs is about
  300,000 samples; this run's node-bounds check therefore covers that set and not the control's
  `save all` set.

```sh
run_id="iq-total-619-pair-$(date -u +%Y%m%d-%H%M%S)"
python3 sim/iq-top/run_iq_sensitivity.py run --run-id "$run_id" \
  --variant release-fine --variant ramp-tenth \
  --variant physical-start-trtol50 --variant physical-start-trtol20 \
  --split-process --wait-for-capacity 600
# python3 sim/iq-top/run_iq_sensitivity.py run --run-id "$run_id" --retry-failed --wait-for-capacity 600
python3 sim/iq-top/run_iq_sensitivity.py record --run-id "$run_id" --issue 619 \
  --control-record sim/iq-top/records/20261204-085238-5366e271-solver-sensitivity.json \
  --control-prefix prior_
```

E12c is the control record because it already carries the E12 and E12b columns beside its own, so the
record joins E10 (original), E12, E12b and E12c by corner ID; the 18-corner diagnostic of record
`20261226-032515-eb1de212-solver-sensitivity` shares setting A's deck and is compared by ID in the
record's `physical_start_replicate` block.

A diagnostic and its control keep the samples inside the corner's evidence window in
`<variant>.traces.json.gz` (`dense_window_s`, strided beyond 20000 samples; a rawfile-only
result is re-read for the window), so a first departure can be re-read at the
simulator's resolution; the rest of each trace is thinned as before. Records written by the current driver state each
run's actual coverage and source (`evidence_window`): a run with no waveform keeps nothing.
The record's `diagnostics` block carries, for each corner, both landings with first departure (node, time,
VDD), RESETn release time, 25–30 ms RESETn mean, grade and current, the onset verdict under the
rule above, and the input-verification errors. Each trace also keeps the RESETn release sample and
the one before it, whether or not they fall in the window. A comparison stays open when an input
fails verification or a needed observation is missing (VDD, RESETn, a saved vector, or a control
node the diagnostic did not check). The pair releases no maximum unless every grid split reports the
same executed PDK stamp. The pair qualifies only if each setting is `ok` at
45/45 IDs and the currents agree within 1 % at every ID. Otherwise the record publishes the
failing IDs with their reasons and TBD-6 stays open.

### What the campaign showed (run `iq-total-619-pair-20261226-0956`)

Record `20261226-121452-d7766033-solver-sensitivity` (`d7766033` at submit), re-recorded from
the same run directory with no new jobs. It supersedes
`20261226-114142-d7766033-solver-sensitivity`, whose traces did not keep the slow ramp's RESETn
release sample and whose driver did not check the comparisons for missing observations; grid
statuses and currents are unchanged. `114142` in turn supersedes
`20261226-112351-d7766033-solver-sensitivity`, written before `release-fine` ran. Twelve fleet jobs ran, the ten grid splits, `ramp-tenth` and
`release-fine`, each with a 600 s capacity wait. Setting A's `ff` split and four of setting
B's splits were refused `batch_no_capacity` once or twice under the same run ID and ran on a
retry; `release-fine` was refused on its second and third submit (six launch attempts each)
and ran on its fourth. Its first submit was interrupted on the submitting host while it was
still waiting for capacity. Every executed runner reports the pinned open_pdks commit and
`ngspice-47`.

- Setting A (`gear trtol=50` + `.ic`): 36/45 `ok`, 16.721-35.388 uA. Setting B
  (`gear trtol=20` + `.ic`): 34/45 `ok`, 16.414-36.467 uA. `ok` in both: 26, agreeing within
  1.3e-11 relative at every common ID. `ok` in A alone (10): `tt_-40c_2.97v`,
  `tt_27c_2.97v`, `tt_27c_3.63v`, `ss_-40c_3.30v`, `ss_27c_2.97v`, `ss_125c_3.30v`,
  `ss_125c_3.63v`, `sf_-40c_2.97v`, `fs_27c_2.97v`, `fs_27c_3.63v`; in B alone (8):
  `tt_27c_3.30v`, `ss_27c_3.30v`, `ss_27c_3.63v`, `ss_125c_2.97v`, `ff_-40c_{2.97,3.30,3.63}v`,
  `fs_-40c_3.63v`. The `ok` set moves between the two settings, so the pair does not qualify
  and TBD-6 stays open without a numeric ceiling.
- One ID, `fs_-40c_2.97v`, lands non-physical under both settings (-14.009 mA in each).
- Setting A reproduces the 18-corner diagnostic of record
  `20261226-032515-eb1de212-solver-sensitivity` exactly: the same saved decks, the same 12
  `ok` IDs and equal currents.
- The zero-volt start is not a neutral repair. Against the E12c Gear control (no `.ic`, same
  DUT and PDK) setting A recovers 15 IDs and loses 3 that E12c landed `ok`:
  `ss_125c_2.97v` (-1.875 mA; first departure `v(xdut.xtemp.n2)` at 2.628 ms, the release
  edge), `fs_-40c_2.97v` and `fs_-40c_3.63v` (-5.932 mA under A, `ok` at 33.600 uA under B).
  Setting B recovers 15 and loses 5: `tt_-40c_2.97v`, `ss_125c_3.30v`, `ss_125c_3.63v`,
  `sf_-40c_2.97v`, `fs_-40c_2.97v`.
- Nominal `tt_27c_3.30v` has its first physical settled landing on this DUT under setting B,
  23.230 uA (independently checked against the 25-30 ms mean of `-i(BVDD)`), and is
  non-physical under A (-6.240 mA), where `v(ptat)` leaves the bounds at 2.694 ms, 14 us
  before RESETn releases. `tt_27c_{2.97,3.63}v` are the reverse.
- `ramp-tenth` at `ff_-40c_3.63v`: under the 10 kV/s control `v(ptat)` leaves the bounds at
  t = 80.24 us, VDD = 0.802 V and the run lands non-physical at 36.482 uA. At 1 kV/s
  `v(ptat)` never leaves the bounds, RESETn releases at 5.272 ms and the run is `ok` at
  36.467 uA, the current setting B lands at the same corner. By the declared rule the
  onset verdict is open, because the two runs first depart at different nodes (the slow run's
  first departure is the `v(xdut.xtemp.nz)` undershoot at its release); the control's
  departing node does not reproduce. These runs do not say why. The departure may belong to
  the integration (step or `trtol`), to the faster stimulus, or to a second solution that the
  slower ramp happens not to reach. Repeating `ff_-40c_3.63v` at the control's 10 kV/s with a
  finer maximum step would separate the first from the other two: if the departure vanishes,
  it depends on the integration. If it stays, a sweep of intermediate ramp rates at that finer
  step would show whether it follows the stimulus. One corner and one other rate were tested;
  the other two `ff_-40c` supplies and intermediate rates are untested, and a changed ramp is
  not the normal VDD stimulus, so this is diagnostic evidence only.
- `release-fine` at `tt_27c_3.30v` (job `klt-sim-7b6f65ce8608`, 252 s): the release-time
  runaway does not survive the finer step. Under the 10 us control 14 of the 28 checked
  `v(xdut.xtemp.*)` nodes leave the bounds (`v(xdut.xtemp.na)` is among those that stay
  inside), the first `v(ptat)` departure is at 2.694 ms, 14 us before RESETn releases, and the
  run settles at -6.240 mA. At
  a 0.1 us step the sustained runaway does not occur. Two saved nodes still leave the bounds
  briefly at the 2.717 ms release and return: `v(xdut.xtemp.nz)` and `v(xdut.xtemp.xrz.t1)`
  both undershoot to about -0.605 V (bound -0.30 V), from 2.7173 to 2.7176 ms. The
  25-30 ms mean of `-i(BVDD)` is 23.051 uA over 50,001 samples, independently integrated.
  The run grades `unsettled`, not `ok`: its trailing pk-pk is 17 %, above the unchanged 2 %
  check (the control's is 2e-6 on its flat non-physical branch), so the finer step exposes
  a trailing ripple at this corner that a coarse-step mean would hide. Whether that ripple
  is physical or numerical is not established. The run's node-bounds check covers its saved
  vector set (the testbench's own and every `temp_core` node E12c or E12b reported outside
  the bounds), not the control's `save all` set.
