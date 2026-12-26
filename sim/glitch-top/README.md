# sim/glitch-top — glitch immunity of the assembled block, two separate classes (issue #117)

Completes `spec/porting-plan.md` §3.5 next to `sim/brownout-top/` (#116). Two
**structurally different** disturbances are stimulated, graded and recorded
**separately** (separate record files, summaries, tables), because a deglitch
dwell can only filter what is presented at `POR_RAW`; it cannot reject a rail
disturbance, and a VDD result says nothing about the dwell in isolation.

This is **not a spec claim**: no numeric glitch envelope is ratified (DR-003 §8)
and no gf180mcu number is used. Every threshold below is an exploratory
measurement definition (`experiment.json` `grading`).

| Class | Stimulus | Evidence kind |
|---|---|---|
| `por_raw_inject` (A) | clean power-up ramp; a pulse is injected into the `POR_RAW` node through a finite resistor | **INSTRUMENTED** assembly (two spliced instrument lines). Not as-drawn evidence. |
| `vdd_level` (B) | one symmetric-edge VDD dip (`sf = sr`) after the baseline has settled | **UNMODIFIED** assembly; DUT netlist spliced byte-identical |

Both run on the committed `design/netlist/temp_por_top.spice` (bias_core +
temp_core + por_comparator + por_output_chain, real shared IBIAS node, real
RESETn -> temp_core.EN feedback). Nothing is replaced by an ideal bias or sensor,
PTAT/CTAT are open, RESETn is unloaded, committed XMN1 is `L=20 W=0.42`, and the
retired `diag-mn1-l20` edit is not used. The comparator is never disconnected.

## Class A injection (disclosed instrument)

Spliced just before `.ends` of `temp_por_top` (the control keeps both lines with
`gen = 0`, so topology is identical and the element is idle):

```
BINJ INJD VSS V=v(POR_RAW)*(1-v(ginj))
RINJ INJD POR_RAW <rinj>
```

`GINJ` is a global node driven by the testbench trapezoid
`g(t) = gen*(clip01((t-t0)/te) - clip01((t-t0-te-tw)/te))`: rise `te`, **flat
width `tw`**, fall `te` (full base width `tw + 2te`, half-amplitude width
`tw + te`). At `g = 0` the source equals the node voltage, so no idle current
flows. At `g = 1` `POR_RAW` is pulled toward VSS through `RINJ` while the comparator
output stage keeps driving it, so the achieved level is a **divider** of `RINJ`
against the comparator pull-up (measured per point, not assumed). `RINJ`
(1 kohm deep, 30 kohm shallow) is the amplitude axis. No capacitance or charge
is added. If injection prevents a physically meaningful operating point (nonphysical
node, never crossing V_MID, ...) the point is NONPHYSICAL/UNRESOLVED and no as-drawn
immunity is claimed from it. The injection current is saved as
`@r.xdut.rinj[i]` (ngspice sign: positive INJD -> POR_RAW, so pull-down reads negative).

## Class B stimulus

`V(VDD) = min(vf, rup*t) - ex*(clip01((t-t0)*s/ex) - clip01((t-t0-ex/s-th)*s/ex))`,
`ex = max(vf - vlow, 0)`: the brown-out source with equal edges `sf = sr = s`.
Edge duration is derived (`ex/s`), so the swept supply does not couple into a slew.
Control: `vlow = 99`.

## Grid (exploratory, bounded; expansion policy in `experiment.json`)

* Class A: `RINJ` {1k, 30k} x flat width {20 us, 200 us, 2 ms} at 20 us edges (6) +
  edges {10 us, 200 us} at the center (2) + control (1) = 9 requests.
* Class B: floor {2.0, 1.2, 0.4} V x hold {20 us, 200 us} at 50 kV/s (6) + slews
  {20, 200} kV/s at the center (2) + control (1) = 9 requests.
* Each request is 5 process x 3 temperature x 3 starting-supply = 45 PVT points:
  **18 requests, 810 declared points** (405 per class). No subset is declared.
* Baseline: glitch at `t0` = 8 ms; the checker requires exactly one release, RESETn
  and POR_RAW high, and the delivered bias settled over the last 2 ms, else UNRESOLVED.
  Observation: 8 ms after the glitch ends. `tmax = min(10 us, width/8, edge/8)`.

## Grading

`ERROR` (missing waveform/channel, non-finite data, convergence/model/backend error,
deck not attributable to this class/DUT) > `NONPHYSICAL` > `UNRESOLVED` (unviable baseline,
sample gap too coarse for the requested width/edge, drive not as declared, truncated
window, injection never exercised the dwell) > `FAIL` (resolved physical failure) > `PASS`.
`NOT_COVERED` = never submitted/refused/no report; never counted as coverage.
A completed simulation (klt status) is not a PASS.

What each stimulus **calls for** is stated per point: class A from the measured
POR_RAW dwell below V_MID (`< 50 us` rejection, `>= 1 ms` assertion required, else
optional but must release); class B from the VDD dwell below V_MUST. Failure codes
include `unwanted_assertion`, `missed_assertion`, `no_recovery`, `premature_release`
(spurious release), `reassert_chatter`, `reassert_after_recovery`, `not_high_at_end`,
`bias_not_recovered`, `spurious_assertion_control`.

**Delivered bias** is `+id` of bias_core `XMPIB` (PMOS whose drain is the IBIAS
node), saved as `@m.xdut.xbias.xmpib.msky130_fd_pr__pfet_g5v0d10v5[id]`; BSIM4 `[id]`
is positive for normal conduction, so it must be positive at baseline (else
NONPHYSICAL). The IBIAS **node voltage** is recorded separately and never used as a
current.

## Files

| File | Role |
|---|---|
| `experiment.json` | manifest: both classes, PVT axes, stimulus, grids, injection disclosure, grading |
| `testbench/tb_temp_por_glitch.sch` | assembled-DUT testbench (BVDD + BGINJ from `.param`s) |
| `glitch_checker.py` | pure-stdlib grader for both classes + synthetic cases (reuses `brownout_checker` primitives) |
| `run_glitch_campaign.py` | `plan` / `run` / `collect` / `probe` / `record` / `selftest`; `run --netlist-snapshot` is the like-for-like re-run of a superseded class record |
| `selftest/test_glitch.py`, `selftest/*.wave.json.gz` | unit tests and committed synthetic fixtures |
| `compare_records.py` | predecessor-to-successor mapping of two records of one class: verdict changes and old/new measured values per point |
| `run_glitch_solver.py` | `plan` / `run` / `collect` / `record`: the numerical-setting (solver) disposition of a record pair's verdict moves, each moved point's own archived deck re-submitted under the default solver and under variants that differ in the deck's `.options` line only (issue #698) |
| `selftest/test_glitch_solver.py` | unit tests of the solver-disposition driver (no simulation) |
| `records/`, `corners/`, `netlist-snapshots/` | append-only evidence (one record per class) |

## Cold start

```bash
python3 -I sim/glitch-top/glitch_checker.py            # synthetic verdict cases
python3 -I sim/glitch-top/selftest/test_glitch.py
python3 sim/glitch-top/run_glitch_campaign.py plan
python3 sim/glitch-top/run_glitch_campaign.py probe --tag vdd_control --tstop 9e-3   # ONE local corner, validation only
# commit + push first (run refuses a dirty/unpushed tree), then
KLT_SIM_BACKEND=batch python3 sim/glitch-top/run_glitch_campaign.py run --run-id <id>
python3 sim/glitch-top/run_glitch_campaign.py run --run-id <id> --retry-failed --wait-for-capacity 600
python3 sim/glitch-top/run_glitch_campaign.py record --run-id <id>    # writes both class records
python3 sim/glitch-top/run_glitch_campaign.py record --run-id <id> --only-class <class> --supersedes <that class's predecessor record>   # one class's successor record
python3 sim/glitch-top/run_glitch_campaign.py selftest
```

A blocking `run` submits two requests at a time and waits for each (about 5-30 min per
request on the fleet). `run --submit-only` instead launches every selected request and
returns at once, so the requests run on the fleet in parallel and outlive the session that
launched them; `collect --run-id <id>` then attaches to each launched job (`klt sim
--attach`, which never launches anything) and writes its report before `record`. A retry
launches again only the requests that hold no report and no uncollected launch receipt: a
request launched but not collected yet is kept for `collect`, never launched twice.

A blocking run keeps no launch receipt. When its report is only a `batch_poll_timeout` (klt's
poll budget ran out), `run --retry-failed` first attaches to the job id that report names,
submitting nothing. The report is replaced only by that job's terminal answer; until then it
stays, so the next retry attaches again. That includes an answer that could not be written
(a full disk): the command fails and the report still names the job.

`report.json` is always klt's JSON document alone, from the first submit, an attach, or
`collect`: its readers parse it strictly, and a report they cannot parse reads as "no
report", which a retry answers by submitting the job again. A notice klt prints on stdout
ahead of the document is logged and kept beside the report as `klt.stdout-notice`, and is
archived with it (`attemptN/`). A blocking report that an earlier revision wrote with the
notice inside it is republished the same way by `run --retry-failed` before it selects
anything; a `--submit-only` request in that state is attached to again by `collect`.

### Like-for-like re-run of a superseded record

```bash
python3 sim/glitch-top/run_glitch_campaign.py run --netlist-snapshot <old-class-record-id> --submit-only --wait-for-capacity 600
python3 sim/glitch-top/run_glitch_campaign.py collect --run-id <id>
python3 sim/glitch-top/run_glitch_campaign.py record --run-id <id> --supersedes <old-class-record-id>
```

`run --netlist-snapshot <record-id>` re-qualifies one class under a new PDK pin without
mixing in a circuit change: every declared request of that record's class is submitted on
the netlist the superseded record itself archived under
`netlist-snapshots/<record-id>/<request>.netlist.spice`, and the live testbench and
`design/netlist/temp_por_top.spice` are not netlisted. The predecessor's record, its
snapshots and their requests are read from `HEAD` (never the index or the working copy,
which must still equal that commit); the predecessor's own record must show it submitted
exactly those bytes and had the fleet report them back; and the request built from today's
`experiment.json` must equal the one it ran, apart from the two transport guards
(`batch.capacity_wait_s`, `options.timeout_s`) -- otherwise nothing is submitted. A retry
cannot change a run's netlist source, `record` refuses a like-for-like run recorded under
any other `--supersedes` or as the class that was not run, and the record's **Netlist
source** line states how many submitted netlists are byte-identical to the archived ones.

The grid goes to the Spot fleet as `klt sim` requests; never hand-launch `ngspice -b`
loops. A refused/failed submit is recorded and its points stay `NOT_COVERED`; there
is no local fallback. Raw outputs live in git-ignored `sim/build/glitch-top/<run-id>/`.
Spec/design are never edited to improve results; a failing cell is evidence.

## Results (run `20261012-014941-25e2978`, records `20261012-113515-25e2978-*`)

All 18 declared requests / 810 points were submitted to the Spot fleet and graded
(0 `NOT_COVERED`). The two classes are reported in separate records; a simulation
`pass` from `klt` is not a verdict.

| Class | PASS | FAIL | ERROR | NONPHYSICAL | UNRESOLVED |
|---|---|---|---|---|---|
| `por_raw_inject` (instrumented) | 152 | 0 | 0 | 172 | 81 |
| `vdd_level` (unmodified) | 67 | 5 | 45 | 288 | 0 |

* The large NONPHYSICAL counts are the default-deck solver-branch signature already seen in
  `sim/brownout-top/` (e.g. `singular_matrix` at the `temp_core` PNP emitter in a local
  probe). They are retained, not graded for behaviour, and give no immunity claim; the
  tightened-solver re-run is the declared follow-on (see `experiment.json` `not_covered`).
* `vdd_slew_v1.2_h0.0002_s200000` returned a fleet report with status `error`; its 45
  points are `ERROR`. Two other requests (`por_raw_edge_r1000_w0.0002_e1em05`,
  `vdd_cube_v1.2_h0.0002_s50000`) hung client-side until the driver's 4 h cap, were
  recorded as failed submits and were re-submitted once with `--retry-failed` (same run id).
* Re-run of `vdd_slew_v1.2_h0.0002_s200000` (record `20261113-082829-da28d31-vdd_level-rerun181`,
  fleet job `klt-sim-5ec0d877dd8b`, request `options.timeout_s` lowered from 7200 to 3480 via
  `run --timeout-s`): the job completed in about 7.7 min, so the original `batch_job_timeout` was a
  request-configuration artifact, not slow decks. All 45 points are now `NONPHYSICAL`: all 45 rows
  carry a saved-node range violation (`pre-dip` or `post-dip` tag), and 9 of the 45 additionally
  show supply current reversed at the end (the record's breakdown line also counts 5 reversed at
  baseline; its node-violation counters read 0 although the rows tag all 45, so the breakdown
  line under-reports node violations and the per-row tags are the measured data). This record
  was not compared point-by-point with the other `NONPHYSICAL` cells of the campaign:
  **still not covered**, no behavioural verdict and no immunity claim. The original record is
  unchanged. The record is a subset record (`NOT_COVERED` for every other request).
* The 5 class-B FAILs and the class-A UNRESOLVED cells are per-point in the records; no
  numeric envelope is claimed.

## Like-for-like re-qualification under open_pdks `f6eeac7` (records `20261220-003725-7dd3d970-por_raw_inject`, `20261220-010140-be5276e9-vdd_level`)

Both October class records were re-run by `run --netlist-snapshot` on the decks they themselves
committed, so the circuit revision is theirs (`design/netlist` at `25e2978`, before the #455
`bias_core` OK-detector resize) and the live design was not simulated. Each successor: 9 requests
/ 405 points, 9 fleet jobs, every runner stamp `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`
(`fleet_matches_pin: match`, `stamp_scope: executed`), 9 of 9 submitted netlists byte-identical to
the archived ones, 9 of 9 requests equal to the archived ones apart from the capacity wait.

| Class | Record | PASS | FAIL | ERROR | NONPHYSICAL | UNRESOLVED |
|---|---|---|---|---|---|---|
| `por_raw_inject` | predecessor `20261012-113515-25e2978-por_raw_inject` | 152 | 0 | 0 | 172 | 81 |
| | successor `20261220-003725-7dd3d970-por_raw_inject` | 153 | 0 | 0 | 171 | 81 |
| `vdd_level` | predecessor `20261012-113515-25e2978-vdd_level` | 67 | 5 | 45 | 288 | 0 |
| | successor `20261220-010140-be5276e9-vdd_level` | 65 | 5 | 0 | 335 | 0 |

* On the points PASS in both records of a class (130 class A, 57 class B) the graded
  measurements agree: stimulus dwell and POR_RAW minimum within 0.41 % and 3 uV (A), VDD
  dwell and minimum identical (B), baseline delivered bias within 2e-9 uA, release before t0
  within 0.09 %, release after t0 within 0.04 % (A; one class-B point, `vdd_slew_v1.2_h0.0002_s20000`
  `ss_-40c_2.97v`, moves 9.24 to 10.76 ms).
* Verdicts move only between PASS, NONPHYSICAL and UNRESOLVED except one class-B point:
  class A 22 PASS to NONPHYSICAL, 23 NONPHYSICAL to PASS, 3 NONPHYSICAL to UNRESOLVED, 3
  UNRESOLVED to NONPHYSICAL; class B 9 PASS to NONPHYSICAL, 7 NONPHYSICAL to PASS, 1 PASS to FAIL
  (`vdd_cube_v2_h2em05_s50000` `sf_-40c_3.30v`, `reassert_after_recovery`), 1 FAIL to PASS
  (`vdd_slew_v1.2_h0.0002_s20000` `ff_-40c_2.97v`), and the 45 points the predecessor lost to the
  fleet's whole-job ceiling are graded NONPHYSICAL. Every NONPHYSICAL point carries the default-deck
  solver-landing signature (supply current reversed, a node outside the rails band); the moved sets
  are per-point in the records and the `compare_records.py` mapping, with no immunity claim.
* `vdd_slew_v1.2_h0.0002_s200000` ran to completion this time (555 s on the fleet) with the
  predecessor's own `options.timeout_s` 7200, which klt flags as above the fleet's 3600 s job
  ceiling.
* The checker self-test successor `20261219-190111-c1be0003-checker-selftest` supersedes
  `20261011-182542-8895cf0-checker-selftest`: the same 29 synthetic cases (no simulation) give the
  same verdicts and failure codes after the checker's grading blocks were shared with
  `brownout_checker`.


## Disposition of the verdict moves (issue #698; records `20261220-085751-8c67d6ec-*-solver-disposition`)

The question the re-qualification above left open: of the points whose verdict moved between the October
predecessor records and their `f6eeac7` successors -- 22 class-A and 9 class-B PASS to NONPHYSICAL, and the
45 class-B corners of `vdd_slew_v1.2_h0.0002_s200000` that went ERROR to NONPHYSICAL -- is the non-physical
landing a solver artifact or the circuit? `run_glitch_solver.py` answers it from live fleet runs only: each
moved point's own committed deck (the successor's archived netlist, sha256-identical to the predecessor's) was
re-submitted unchanged under the default solver (the control) and under two numerical variants that differ from
that deck in its single `.options` line -- `klu` (the linear solver) and `trap` (the integration method) -- and
every returned waveform graded with the unchanged checker. 11 request tags x 3 settings = 33 fleet jobs of 45
corners each, every runner stamped `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (klt 0.10.0 runner,
ngspice-47); stimulus, circuit, corner matrix, `tstop`/`tmax` and every grading definition held fixed.
`reltol2e-4-klu` is declared but was not submitted (48x the default runtime on the driver's local probe; the
`sim/brownout-top` #153 pilots at that tolerance hit the fleet's 3600 s job ceiling), so a tightened-tolerance
re-run of the points left unresolved here is a follow-up. No measurement definition in `experiment.json` changed.

| Class | Record | moved points | SOLVER-ARTIFACT | PHYSICAL-LANDING-DISAGREES | NONPHYSICAL-IN-EVERY-RUN | control / `klu` / `trap` PASS-NONPHYSICAL over all 45-corner units |
|---|---|---|---:|---:|---:|---|
| `por_raw_inject` | `20261220-085751-8c67d6ec-por_raw_inject-solver-disposition` | 22 | 20 | 0 | 2 | 153-117 / 202-68 / 7-262 |
| `vdd_level` | `20261220-085751-8c67d6ec-vdd_level-solver-disposition` | 54 (9 + 45) | 3 | 2 | 49 | 65-155 / 84-133 / 20-204 |

* **The control reproduces the move.** Under the default solver all 76 points re-land NONPHYSICAL today
  (`klt` job ids, per-point settled supply-current sign and saved-node rail checks are in each record's
  disposition table), so each move is stable run-to-run on the pinned execution path, not run-to-run noise.
* **Class A: solver artifact at 20 of 22 points.** KLU alone -- a linear-solver change only -- lands them
  physical and PASSing within the agreement bands of the predecessor's PASS reading, while the control and
  `trap` land them non-physical. The 2 others (`por_raw_cube_r1000_w0.0002_e2em05` `fs_27c_3.30v`,
  `por_raw_cube_r1000_w2em05_e2em05` `sf_-40c_3.63v`) are non-physical under all three settings and stay
  unresolved.
* **Class B: 3 solver artifacts, 2 disagreeing physical landings, 49 non-physical under every setting.**
  The 45 formerly-ERROR corners of `vdd_slew_v1.2_h0.0002_s200000` are non-physical under `default`, `klu`
  and `trap` alike: the October outcome there was ERROR with no physicality result, so
  what the October runs would have landed is unknown; today's landing is non-physical and its cause is unresolved. Two points land physical and PASS under `klu` but read differently
  from the predecessor (`vdd_cube_v2_h2em05_s50000` `ss_125c_3.30v`: no release after t0 where the predecessor
  read 8.537 ms; `vdd_slew_v1.2_h0.0002_s20000` `sf_125c_3.63v`: release before t0 2.147 ms against 2.176 ms).
* **`trap` is reported, not interpreted**: trapezoidal integration at the default `reltol` lands non-physical on
  nearly every corner of both classes and does not discriminate.
* One unit returned klt status `error`: `por_raw_edge_r1000_w0.0002_e0.0002` under `klu`, whose corner
  `ss_-40c_2.97v` aborted with `timestep_too_small` at 12.64 ms (node `xdut.ibias`); its other 44 corners are graded.

**The two named class-B points**, each run on the byte-identical historical successor deck
(`20261220-051314-4f257961-vdd_level-deckrepeat-698`, an independent repeat through `run --netlist-snapshot`), on
a deck netlisted from the current design including the #455 OK-detector resize
(`20261220-051959-7c13b5bc-vdd_level-current-design-698`), and under each sweep setting (rows and fleet job ids
in the `vdd_level` record's "two named class-B points" table):

| point | saved reading | historical deck, default solver (3 fleet jobs: saved successor, repeat, sweep control) | historical deck, `klu` | current design, default solver | call |
|---|---|---|---|---|---|
| `vdd_cube_v2_h2em05_s50000` `sf_-40c_3.30v` | FAIL `reassert_after_recovery`, RESETn asserts 0.92 us after VDD recovered (8.0707 ms) | reproduces every time, to the digit | PASS, no assertion | PASS, no assertion | reproduces on the historical deck under the default solver; in the runs observed it did not appear on the current-design deck at this corner (a single corner and setting: **not shown to be a numerical artifact in general, nor ruled out elsewhere**) |
| `vdd_slew_v1.2_h0.0002_s20000` `ss_-40c_2.97v` | release after t0 9.235 ms (predecessor) -> 10.762 ms (successor) | 10.762 ms every time, to the digit | NONPHYSICAL (asserts at 8.0028 ms, never releases; inconclusive) | NONPHYSICAL (two assertions); first release after t0 8.361181 ms, -0.874027 ms from the predecessor and -2.400847 ms from the successor, as measured; inconclusive | the successor value reproduces on the historical deck under the default solver; the predecessor's 9.235 ms is recovered by no run observed, and the two non-physical landings (`klu`, current design) are inconclusive rather than negative |

A SOLVER-ARTIFACT call says a physical, agreeing landing exists at the point today and names every setting
that landed it non-physical; it does not predict which landing a later default-deck run takes, and no behavioural
verdict, immunity claim or coverage is added to the class records. The shared report and signoff-manifest
reconciliation is left to #683.

**The tightened-tolerance re-run of the 53 unresolved points (#811).** `reltol2e-4-klu` was then submitted on the same
archived decks, one corner per fleet job, graded with the unchanged checker (plan and stop rule `unresolved-rerun-plan.md`,
driver `run_glitch_unresolved.py`, records `20261226-164328-97159a83-por_raw_inject-unresolved-rerun` and
`20261226-164329-97159a83-vdd_level-unresolved-rerun`, which supersede the `20261226-162244`, `20261226-103711`, `20261226-101225`/`101227` and `20261226-093308-d42b89f5` pairs with the same
measurements and corrected metadata). The
fleet refused most launches (`batch_no_capacity`), so three of the 53 points have a reading and 50 are listed not run with
the reason for each (44 behind a closed gate, 2 refused at launch, 4 never submitted). Runtime did not limit the five
measured jobs (other points are unmeasured; one unsubmitted slew point already took 620 s under `klu`): four of the five corners simulated in 9 to 15 s (corner runtime; `klu` alone: 10 to 18 s), the fifth in 236 s; the five fleet jobs took 22 to 252 s (job elapsed, which the 3600 s limit applies to). The setting moves
non-physicality instead of removing it: the class-A pilot `por_raw_cube_r1000_w0.0002_e2em05` `fs_27c_3.30v` lands physical
PASS where all three settings above landed it non-physical; the `por_raw` negative control `sf_-40c_3.30v`, PASS under `klu`,
lands NONPHYSICAL with `xtemp.na`/`xtemp.nb` at -0.46/-0.69 V; the `slew` pilot `tt_27c_3.30v` stays NONPHYSICAL; and
`vdd_cube_v2_h2em05_s50000` `ss_125c_3.30v` lands PASS on the `klu` reading, still not on the predecessor's. Because one
control did not reproduce, no point is marked resolved. The records' notes name the next discriminator: what excites the
post-event node undershoot, not the tolerance.

```bash
python3 sim/glitch-top/run_glitch_solver.py plan                    # the moved points and the declared units
python3 sim/glitch-top/run_glitch_solver.py run --variant default --variant klu --variant trap --jobs 2
python3 sim/glitch-top/run_glitch_solver.py collect --run-id <id> --jobs 2
python3 sim/glitch-top/run_glitch_solver.py record --run-id <id> --notes-file <notes> \
    --named-record "<label>=<class-B campaign record>"            # one record per class; appends, never overwrites
```
