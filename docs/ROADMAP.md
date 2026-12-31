# Roadmap

sky130-temp-por is a temperature sensor + power-on-reset block on sky130, ported
from [gf180-temp-por](https://github.com/2AMLogic/gf180-temp-por) and built with
[klayout-tools](https://github.com/2AMLogic/klayout-tools) (`klt`), xschem and ngspice.
It is driving toward T1 (sim-validated) on the klayout-tools design-evidence
ladder, tracked in #4: all 11 T1 items graded `met` in
[`manifests/signoff-report.json`](../manifests/signoff-report.json) for the
block's own layout, against a target specification whose every row is ratified
through the two-key process. Today that report reads 7 of 11, and two of the
eight target rows are ratified.

Status as of 2026-12-21, `main` @ `4565da46`. This page is hand-written and
re-anchored only when a roadmap pass runs — no cadence is promised between
passes, so it is expected to lag the tracker in between. It orders the work;
it is not evidence. The live queue is [`WORK_PLAN.md`](../WORK_PLAN.md)
(generated from labels), the verdict of record for the T1 checklist is
`manifests/signoff-report.json`, and the per-experiment findings are in
[`docs/characterization-report.md`](characterization-report.md).

## Where it stands

The signoff report grades `layout/temp_por_top/` at **7 of 11 T1 items met**
(rendered by klt `0.9.2`). The count has not moved since the previous pass
(2026-11-15); two reason codes have (#458).

| Item | Status | Evidence or gap |
|---|---|---|
| 1 Design sources | met | `design/` (four leaf cells and `temp_por_top`), attested in `manifests/attestations/` |
| 2 Layout | met | `layout/temp_por_top/temp_por_top.gds` |
| 3 DRC clean | met | `layout/temp_por_top/drc.json` |
| 4 LVS clean | met | `layout/temp_por_top/lvs.json`: `match` 154/154 devices, 71/71 nets, native-Vt `XMASSIST` included, no exclusion (#453, #643). It compares MOS flavour since the 5 V devices' `hvi` marker was drawn (#467) |
| 5 Corner verification vs a ratified spec | unmet (`no_limits_checked`) | Eight rows declared (#458): two ratified, six not. The report grades fourteen item 5 citations. Nine are observation-only `klt sim` envelopes (one comparator, eight supply-ramp), so `por-thresholds` and `supply-ramp` fail; the DR-003 checks for `bias_core` and the POR signal path (DR-012 #614) are `met`; the sensor and assembled-block endpoint checks (DR-011 #615, DR-013 #616) are `unmet` (`check_failed`), the assembled one at 15 of 20 endpoints. `temperature-error`, `por-hysteresis` and `iq` are uncovered. The report's `unratified_rows` lists five rows; the sixth unratified row, `sensor-output`, is listed separately as a declared gap. The two ratified rows are credited as `derived` from the `bias_core` (DR-009, #605) and POR-chain (DR-012, #614) checks; the sensor and assembled-block checks (DR-011 #615, DR-013 #616) are cited as FAILs beside them (1 of its 5 failing endpoints is a solver/nonphysical artifact, 4 are unresolved) |
| 6 Monte Carlo for statistical claims | unmet (`undersized_sample`) | One `klt yield` report cited for `por-thresholds` (`manifests/yield/por-thresholds-vup-a21a8ca0/`): 20 draws at each of 15 corners is insufficient and no negative control is declared. `temperature-error` and `por-hysteresis` are uncovered; all three rows unratified |
| 7 Post-layout verification | unmet (`no_evidence`) | No passing block-level `klt pex` grid, and the manifest cites no pex report. On the `hvi`-marked top (`layout/temp_por_top/pex/records/20261223-132003-c70cdfd1/`) the por-Iq grid passes 45 of 45 rows and the ramp grid 72 of 90: no `ss` leg aborts, and on the extracted leg RESETn does not release at 9 corners and is taken back at 5. Re-run with one fixed `.nodeset` (`layout/temp_por_top/pex/records/20261223-155806-3f830e76/`): 9 of those 14 legs release and hold, 10 that held without it no longer do, and the schematic leg is unchanged at all 45; the release class follows the solver's starting point at 22 of 45 extracted corners (#454). Re-run from a discharged-node start with `uic` (`layout/temp_por_top/pex/records/20261223-203840-fcec3c14/`): all 90 legs complete 30 ms and none aborts; 28 extracted corners release and hold, 6 are taken back and 11 never release, the class moves at 17 corners from the default start and at 21 from the seed, and extracted PTAT is outside ground and the rail at 12 of 45 corners at 30 ms (#454). A `reltol=1e-4` re-run of the discharged-node grid is prepared and pre-flighted (`layout/temp_por_top/pex/records/20261224-011435-61569929/`): at the two corners that ran the release moves by at most 0.45 % while PTAT at 30 ms moves by volts on the schematic leg; the fleet refused the grid (`batch_no_capacity`), so no class table exists for the tighter tolerance (#454). A second submit window (`layout/temp_por_top/pex/records/20261224-072800-b2f711a8/`, 07:49 to 09:30 UTC, 49 attempts over seven requests) was refused the same way and admitted no unit, 40 of the refusals counting 0 vCPU already running: five admission holds a day old still reserve 160 of its 224 vCPU and waiting launches refuse each other in the rest (2AMLogic/2am#10172, 2AMLogic/2am#10101); #454 is parked on those. A third window on 2026-12-26 (`layout/temp_por_top/pex/records/20261226-022900-eb1de212/`) admitted 7 of 90 units between 02:50 and 04:19 UTC; all 12 refusals counted two durable holds of finished jobs and 7 of them also 1 to 10 other launches with unconfirmed admission (2AMLogic/2am#10251, 2AMLogic/2am#10327). Six are schematic legs that release and hold within 0.3 % of the control while PTAT at 30 ms moves by volts at four of them; the seventh is the extracted leg of `sf/3.630V/-40C`, which re-asserts from the discharged start at the default tolerance and releases and holds at `reltol=1e-4` with PTAT at 30 ms inside ground and the rail. A fourth window on 2026-12-26 (`layout/temp_por_top/pex/records/20261226-085533-bdb01a69/`) ran the three always-failing corners that window did not reach, as one-corner requests: the fleet admitted 7 of 90 units again. Extracted `sf/3.630V/125C` goes from `no_release` to `sustained_release` at `reltol=1e-4`, and extracted `sf/2.970V/-40C` and `fs/3.300V/-40C` stay `no_release` with RESETn under 20 mV from 1 ms to 30 ms of a complete transient. Two of the four corners that fail under every start tried were therefore observed to release at the tighter setting (the runs also differ in worker CPU and, at the cold corners, thread pin) and two do not release at a tolerance ten times tighter either; the other 41 extracted legs have no fleet result at this tolerance (one, `tt/3.300V/27C`, has a local pre-flight measurement at this tolerance, release at 2.80445 ms). A fifth window on 2026-12-26 (`layout/temp_por_top/pex/records/20261226-172738-cd024157/`) submitted the rails and thirteen one-corner requests for the corners whose `uic` class on the extracted leg is not `sustained_release` and which had no result at this tolerance: the fleet admitted 4 of 90 units, all schematic legs, which release and hold within 0.34 % of the control while PTAT at 30 ms moves at all four; no extracted leg ran, and a schematic unit took 245 s to 1069 s (#454). A sixth window on 2026-12-26 (`layout/temp_por_top/pex/records/20261226-195408-8c162f5e/`) submitted the rails and then the one-corner requests in two rounds of two-client chains: the fleet admitted 18 of 90 units between 19:55 and 21:38 UTC, 8 of them extracted legs. **The tighter tolerance splits those eight**: extracted `tt/3.630V/-40C`, `tt/3.630V/125C`, `sf/3.630V/27C` and `ff/3.300V/27C` were observed to release and hold with RESETn 2.96 V to 3.32 V and PTAT +1.13 V to +2.02 V at 30 ms where the control reads both at ground (at the last two the worker CPU changed as well as the tolerance, so the cause of their change of class is open); `ss/2.970V/-40C` and `ff/3.630V/-40C` release and are taken back; `sf/3.300V/-40C` and `ff/2.970V/-40C` stay `no_release`, the latter with PTAT +11.04 V on a 2.97 V rail. 12 of the 45 extracted corners now have a fleet result at this tolerance, 6 recover, 2 re-assert and 4 do not, 5 of the 6 recoveries on the 3.630 V rail and none at 2.970 V. The ten schematic units release and hold within 0.34 % while PTAT at 30 ms falls to microvolts or below ground at six corners and is the control's to every digit at three; the four always-failing corners did not run, and the other 33 extracted legs have no fleet result (#454). A seventh window on 2026-12-26 and 27 (`layout/temp_por_top/pex/records/20261226-225259-231d6e00/`) added twenty-eight one-corner requests for the corners whose `uic` class is `sustained_release`, so that every corner but the four always-failing ones has a one-corner request on file; the fleet admitted 0 of 90 units (12 attempts, 11 refused `batch_no_capacity` and one ended by the run); read-only ledger reads from 23:56 show four recurring armed `request-` holds, 128 vCPU, job states `done`, `failed` and twice `unknown`, three of them in 2AMLogic/2am#10366); no leg has a new fleet result (#454) |
| 8 Characterization report | unmet (`no_evidence`) | `docs/characterization-report.md` records FAILs and gaps; the item-8 inventory exists (`manifests/inventories/item-8.json`, #459) but rows such as `iq` have no envelope to cite (#606) |
| 9 Testbenches shipped | met | `manifests/attestations/`, item 9 |
| 10 Repo hygiene | met | `manifests/attestations/`, item 10 |
| 11 Power delivery (structural) | met | `layout/temp_por_top/erc.json` against the block supply spec (#260) |

- **Spec.** Two records are ratified: DR-003 (operating temperature and
  supply, in [`spec/target-spec.md`](../spec/target-spec.md)) and DR-004 (POR
  hysteresis only; it releases no numeric limit, and its POR-threshold and
  supply-ramp recommendations remain `proposed`).
  DR-001, DR-002 and DR-005 to DR-013 are `proposed`
  ([`spec/README.md`](../spec/README.md)); six target rows are still `[TBD]`
  in the README. DR-006 releases no Iq limit; DR-010 records the operator
  ruling of 2026-12-06 on the por-iq condition and the temp-iq definition
  (#618) and proposes no value.
- **Simulation.** Eighteen experiment directories under `sim/`, indexed with
  their FAILs in the characterization report (E1 to E20). Its section 6 lists
  the open gaps: non-physical solver branches in the whole-block Iq, brown-out
  and glitch campaigns; `temp_core` startup failures; row-tagged checks of the
  ratified rows on `bias_core` and the sensor, and at 15 of 20 endpoints on the
  assembled block (four endpoints unresolved); no ratified target for six rows.
- **Since the last pass (PRs #384 to #746).** The three evidence gaps that
  were in flight closed: the POR-threshold mismatch Monte Carlo (#348), the
  `por_output_chain` cell-level record (#349) and the store-routed live record
  (#335). That Monte Carlo found a design defect in the `bias_core` OK
  detector, which was fixed and re-laid-out (#401, #455, #473, #474, #495).
  The item 5 and 6 row sets were declared and cited (#458), the item-8
  inventory written (#459), the pad-load bench run (#598), and the DR-003 rows
  declared to `klt` (#605, DR-009). The item-7 `ss` abort was isolated at one
  corner, `ss/3.300V/27C`, to an invalid PDK model parameter that the
  extractor's `01v8` substitution puts on one device (#553); at the other
  eight `ss` corners that cause is inferred, not measured. The grid re-run on
  the `hvi`-marked top, which removes that substitution, shows no `ss` abort
  at any of the nine corners (#454). A second invalid
  parameter, in the native-Vt model, stops ngspice's parameter check before
  it reaches any `01v8` device, so the check cannot list the affected models
  (#560). Eight of the ten re-qualification campaigns under the current PDK
  pin `f6eeac7` landed (#673 to #678, #681, #682).

## Now

| What | Done when | Issue |
|---|---|---|
| Land the last two re-qualification campaigns under open_pdks `f6eeac7` | the brown-out campaign has superseding records (#680; PR #691 is approved and under a Champion merge-risk hold until the stored fleet reports are independently verified) and the Iq campaign's live-fleet verification criterion is settled (#679, operator hold). The parent #189 is not done at that point: it closes only after the citation audit (#683, under Next) | #680, #679 (children of #189) |
| Tightened-solver brown-out re-run, split into smaller requests per the operator ruling of 2026-12-06 | the NONPHYSICAL points of the 945-point grid are re-graded in a new record | #153 (in flight; PR #667) |
| DR-007 chopped-amplifier + degenerated-mirror `temp_core` sim variant, with a measured chopper residual offset | the variant and its record are merged | #461 (PR #472, changes requested, operator hold) |

## Next

Each is unblocked by a named item above, or is a proposal not yet approved.

- **Reconcile citations after re-qualification** (#683): re-derive every
  record cited by the characterization report, `spec/` and the manifest
  against the `f6eeac7` pin. Waits on #679 and #680. It is the final child of
  #189, which closes only when this audit is done.
- **Post-change accuracy Monte Carlo** (#462, parent #456): N >= 100 per
  corner on the DR-007 variant. Waits on #461. DR-007 requires this run
  before any ratification of `temperature-error`.
- **Item 6, POR rising-threshold yield** (#749, proposed): a larger seeded
  campaign with a deterministic negative control, sized from the grader's own
  estimates in `manifests/yield/por-thresholds-vup-a21a8ca0/README.md`.
- **Item 7, re-assertion detection** (#748, proposed): the PEX ramp
  measurements take the first rising crossing and so can report a release on a
  trajectory where RESETn later falls.
- **Item 5, limits-bearing envelopes**: every committed envelope for the
  threshold, ramp and Iq rows is observation-only. They need `klt sim`
  requests whose measurements carry `limits` and `spec_row`, as DR-009 did for
  the two ratified rows. No single issue owns this for the unratified rows;
  the limits themselves wait on ratification.
- **Runner maintenance** (#747 and #733, both proposed). #733 is still parked
  on #679: the pull request it would have conflicted with (#711) has merged,
  but #679 was reopened on 2026-12-20 after the blocker-cleared notice was
  posted, so the park stands until #679 closes.

## Later (direction, with the question to answer first)

- **Temperature accuracy (`[TBD-1]`).** *Does the measured chopper residual
  (#461) and the post-change Monte Carlo (#462) support DR-007's budget?* Then
  the schematic change and DR-007's ratification.
- **Iq rows (`[TBD-4..6]`).** Each row has its own reopening condition
  (DR-006 §6.4, DR-010):
  - iq-total (`[TBD-6]`): *in one campaign on the current as-drawn DUT, do
    two predeclared solver settings each give a physical, settled current at
    the same 45 corner IDs, with the two currents agreeing within 1% at
    every ID (#619)?* One setting reaching 45/45 does not meet it: if the
    second setting loses corners, `[TBD-6]` stays open. No ceiling is
    proposed before that.
  - temp-iq (`[TBD-5]`): a physical released grid (#619), plus an
    independent verification of the ammeter figure.
  - por-iq (`[TBD-4]`): not reopened by #619. *Once the integrator supplies
    the fixed in-reset VDD (#618), is the reset current physical and settled
    at every process and temperature corner at that supply?* The measured
    grid has no physical landing at any 27 C point or at ff / -40 C.

  Meeting a row's condition reopens its decision; it does not release a
  limit. For iq-total that condition is both settings, not one 45/45 grid.
  A limit is released by a superseding decision record that proposes the
  value and by its two-key ratification PR (DR-006 §6.4, #610). Only then is
  it measured in the fleet envelope and cited (#610, #606).
- **Brown-out envelope.** *Do the NONPHYSICAL points of the brown-out grid
  resolve under the tightened solver (#153)?* Only then can a brown-out
  envelope be proposed. #153 re-grades brown-out points only.
- **Glitch envelope.** Separate evidence
  ([`sim/glitch-top/`](../sim/glitch-top/README.md), E14) with its own
  unresolved points, which #153 does not grade. Of the 76 points whose
  verdict moved under re-qualification, 51 are non-physical under every
  solver setting tried and two land physical but disagree with their
  predecessors (#698). The tightened-tolerance re-run (#811) gave three of
  the 53 points a reading: the five jobs measured (those points and the
  controls, one corner each, `reltol2e-4-klu`) simulated their corners in 9 to
  236 s and took 22 to 252 s as fleet jobs, which does not bound the runtime
  of the others; the setting lands the class-A pilot physical, but it
  turns a `klu`-physical control non-physical and leaves the `slew` pilot
  non-physical, so no point is resolved; the other 50 are recorded not run
  (the fleet refused most launches). *What excites the post-event node
  undershoot that makes these landings non-physical, and does bounding it
  resolve them?* No open issue owns that.
- **Block-level post-layout verification (item 7).** The nominal pilot
  passes; the 45-corner grid does not, with 51 error rows. The 27 `ss` rows
  (nine corners) abort on the extracted side. The cause is measured at one
  corner, `ss/3.300V/27C`: the extractor's `01v8` model substitution puts one
  device on a model cell with an invalid parameter (#553), and restoring the
  5 V model names removes the abort there. At the other eight `ss` corners
  the same cause is inferred, not measured. The 24 ramp rows miss the fixed
  2.64 V crossing (per-rail thresholds were measured under #521). The ramp
  harness now also reports release stability per leg (#748): four `optional`
  rows beside `t_release_v_ih`, read into one verdict per leg by
  `layout/temp_por_top/pex/release_stability.py` (`sustained_release`,
  `reasserted`, `no_release`, `incomplete`), so a re-run can tell a release
  that holds from the release-then-re-assert trajectory `diagnosis-454-2/`
  recorded; the rows are checked on the archived cold control, the nominal
  pilot and synthetic traces
  (`layout/temp_por_top/pex/records/20261221-193604-4565da46/`). The
  committed streams now carry the `hvi` marker (#467), and the comparator alone
  extracts with no model mismatch
  (`layout/por_comparator/pex/klt-pex.hvi.report.json`). The grid has been
  re-run on the marked top
  (`layout/temp_por_top/pex/records/20261223-132003-c70cdfd1/`): no `ss` leg
  aborts and the por-Iq grid passes 45 of 45, but the ramp grid passes 72 of
  90 rows. On the extracted leg RESETn never reaches 0.8 x rail at 9 corners,
  two of them `tt` at 3.63 V, and falls back after releasing at 5 more; every
  leg completes the 30 ms window, and the schematic leg releases and holds
  at all 45. At a probed corner the extracted leg ends on the negative-PTAT
  branch with RESETn at 11.7 mV, and the same netlist releases and holds
  once it is given a `.nodeset` on `ptat` and `ctat`. The three ramp
  requests have since been re-run with that one `.nodeset` at every corner
  (`layout/temp_por_top/pex/records/20261223-155806-3f830e76/`): 9 of the
  14 failing extracted legs release and hold under it and 5 do not, while
  10 legs that released and held without it no longer do. The extracted
  leg's release class follows the solver's starting point at 22 of 45
  corners, and the failing count goes from 14 to 15; the schematic leg
  releases and holds at all 45 with and without the seed. The three ramp
  requests have then been re-run from a stated start, every node discharged
  and the transient run with `uic` so that no operating-point solve chooses
  it (`layout/temp_por_top/pex/records/20261223-203840-fcec3c14/`). Every
  leg completes the 30 ms window and none aborts. On the extracted leg 28
  corners release and hold, 6 are taken back and 11 never release: the class
  moves at 17 corners from the default start and at 21 from the seed, and 16
  corners release and hold under all three starts while 4 never do. Extracted
  PTAT at 30 ms is outside ground and the rail at 12 of 45 corners, from a
  start at 0 V. One of the five seed-unrecovered corners releases and holds
  from the discharged start and four do not. The schematic leg releases and
  holds at all 45 under all three starts. The ramp
  harness therefore does not yet measure one release per corner on the extracted
  netlist. Which start-up state the silicon has, and what keeps the four
  corners that fail under all three starts from releasing, are the open
  questions (#454). A tighter-tolerance re-run of the discharged-node grid,
  `reltol=1e-4` on the testbench's `.options` line
  (`layout/temp_por_top/pex/records/20261224-011435-61569929/`), is prepared
  and pre-flighted at one corner: ngspice reports the tolerance effective on
  both legs, the release stays within 0.5 % of the default-tolerance run at
  the two corners that ran, and PTAT at 30 ms moves by volts on the schematic
  leg. The fleet refused every submit attempt but one unit with
  `batch_no_capacity`, and a second window on 2026-12-24
  (`layout/temp_por_top/pex/records/20261224-072800-b2f711a8/`) admitted
  none of its 49 attempts (40 of them refused with 0 vCPU counted as
  already running), so the grid has not run and its classes are unknown. Those refusals are the batch fleet's admission
  ledger, not this grid: five holds a day old reserve 160 of its 224 vCPU
  and waiting launches refuse each other in the rest (2AMLogic/2am#10172,
  2AMLogic/2am#10101). A third window on 2026-12-26
  (`layout/temp_por_top/pex/records/20261226-022900-eb1de212/`) admitted
  7 of 90 units between 02:50 and 04:19 UTC, with the earlier blockers
  closed: each of the 12 refusals counting two durable holds of finished jobs
  and 7 of them also 1 to 10 other launches with unconfirmed admission
  (2AMLogic/2am#10251, 2AMLogic/2am#10327). Six are schematic legs: each releases and holds
  within 0.3 % of the control's release while PTAT at 30 ms moves by volts
  at four of them, to 37 uV and 15 uV at two. The seventh is the extracted
  leg of `sf/3.630V/-40C`, `reasserted` under `uic` at the default
  tolerance and `sustained_release` at `reltol=1e-4`: release 0.39 % later,
  no V_IL fall after it, RESETn 3.14 V at 30 ms and PTAT +1.24 V where the
  control reads -3.33 V. One of the four corners that fail under every
  start tried therefore depends on the solver's accuracy, one setting does
  not show convergence, and a unit at this tolerance takes 41 s to 1209 s on
  the fleet. A fourth window on 2026-12-26
  (`layout/temp_por_top/pex/records/20261226-085533-bdb01a69/`) spent the
  fleet's 7 admissions of 90 on the three always-failing corners the third
  window did not reach, as one-corner requests. Extracted `sf/3.630V/125C`
  releases and holds at `reltol=1e-4` (release 2.474 ms, RESETn 3.30 V at
  30 ms, PTAT +2.07 V) where the control never releases it. Extracted
  `sf/2.970V/-40C` and `fs/3.300V/-40C` are `no_release` at the tighter
  tolerance as at the default, RESETn under 20 mV from 1 ms to 30 ms of a
  complete transient; at the latter PTAT at 30 ms moves to 3.3 V below ground. Two of the
  four corners were therefore observed to release at the tighter setting and
  two do not release at a tolerance ten times tighter either; the fourth
  window's runs also differ from the control in worker CPU and, at the cold
  corners, thread pin, so they do not isolate the tolerance as the cause. The four schematic legs
  release and hold within 0.33 % of the control while PTAT at 30 ms moves by
  more than 1 V at all four; the other 41 extracted legs have no fleet result at this
  tolerance (one, `tt/3.300V/27C`, has a local pre-flight measurement at this tolerance, release at 2.80445 ms), and the grid's class table is still unknown.
  A fifth window on 2026-12-26
  (`layout/temp_por_top/pex/records/20261226-172738-cd024157/`) submitted the
  rails and then thirteen one-corner requests for the corners whose `uic`
  class on the extracted leg is not `sustained_release` and which had no
  result at this tolerance. The fleet admitted 4 of 90 units between 17:28
  and 19:00 UTC, all schematic legs: three `tt` rail shards and
  `sf/3.630V/27C`. Each releases and holds within 0.34 % of the control
  while PTAT at 30 ms falls to 13 uV and 14 uV at the two 2.970 V `tt`
  corners and to 2.02 V below ground at `sf/3.630V/27C`, and one of them,
  `tt/3.300V/-40C`, repeats the third window's unit exactly. **No extracted
  leg ran in the fifth window**, so the fourth window's reading of the four
  always-failing corners stands: two recover at `reltol=1e-4`, two do not.
  A schematic unit took 245 s to 1069 s there, against 15 s to 39 s in the
  control. The thirteen one-corner requests are committed and ready for the
  re-run; with the earlier windows, 16 distinct units of the grid have a
  fleet result at this tolerance.
  A sixth window on 2026-12-26
  (`layout/temp_por_top/pex/records/20261226-195408-8c162f5e/`) submitted the
  rails first and, once this run's own launches appeared to be holding
  capacity against each other, the one-corner requests in two rounds of
  two-client chains. The
  fleet admitted 18 of 90 units between 19:55 and 21:38 UTC, 8 of them
  extracted legs. **The tighter tolerance splits those eight.**
  `tt/3.630V/-40C`, `tt/3.630V/125C`, `sf/3.630V/27C` and `ff/3.300V/27C`
  were observed to release and hold where the `uic` control re-asserts the
  first two and the fourth and never releases the third; at the last two the
  worker CPU changed as well as the tolerance, so the cause of their change
  of class is open, and at the two `tt` corners it is the control's; at `tt/3.630V/125C` and `ff/3.300V/27C` the control releases at
  14.11 ms and 11.89 ms and takes RESETn back, and at the tighter tolerance
  RESETn releases at 3.096 ms and 2.650 ms and holds. `ss/2.970V/-40C` and
  `ff/3.630V/-40C` release and are taken back at 26.6 ms and 18.4 ms.
  `sf/3.300V/-40C` and `ff/2.970V/-40C` do not release, the latter with
  PTAT at 30 ms +11.04 V on a 2.97 V rail. With the third and fourth
  windows, **12 of the 45 extracted corners have a fleet result at this
  tolerance: 6 release and hold, 2 release and are taken back and 4 do not
  release**; 5 of the 6 recoveries are on the 3.630 V rail, one on 3.300 V
  and none at 2.970 V. Of the 17 extracted corners that fail under `uic`,
  12 are measured. The ten schematic units release and hold within 0.34 %
  and RESETn's end value is the control's to every digit; PTAT at 30 ms
  falls to 13 uV to 37 uV or 2.02 V to 2.10 V below ground at six corners,
  is the control's to every digit at three, and moves from 2.96 V to 1.10 V
  at one. Five are exact fleet repeats of earlier windows' units across a
  change of worker CPU, so at those corners the values do not depend on the
  worker; one tighter setting still does not show convergence. The four
  always-failing corners did not run, the other 33 extracted legs have no
  fleet result, and with the earlier windows 29 distinct units of the grid
  have one: 17 schematic corners and 12 extracted legs. In the second round
  five of six requests were admitted on their first attempt.
  A seventh window on 2026-12-26 and 27
  (`layout/temp_por_top/pex/records/20261226-225259-231d6e00/`) added
  twenty-eight one-corner requests for the 28 corners whose `uic` class is
  `sustained_release`, so that with the thirteen every corner but the four
  always-failing ones has a one-corner request on file. **The fleet admitted
  none of its 90 units**: 12 attempts over three requests between 22:53 and
  00:19 UTC, 11 refused `batch_no_capacity` and one ended by the run. A
  read-only ledger read, taken six times from 23:56, shows four recurring
  `armed` `request-` holds, 128 vCPU, job states `done`, `failed` and twice
  `unknown`, the oldest from 2026-12-25 02:06 UTC, three of them those of
  2AMLogic/2am#10366 (open, operator-held) and a fourth not in its table.
  While they are held the budget is full
  at 96 vCPU running; the inventory read that or more in 65 of 84 reads while
  the fleet listed nineteen other clients' sim jobs for the first time. No
  leg has a new fleet result: 33 extracted legs and 28 schematic legs still
  have none.
- **Remaining ladder rungs** from the README: post-layout re-verification,
  shuttle seat, measured silicon (`measurements/` is empty by design).

## Blocked and waiting

- **#137, ratification of DR-004 and DR-005**: waits on the two independent
  keys (operator triage of 2026-10-15). The ratification pull requests can be
  prepared; they merge only when both keys are recorded. Gates items 5 and 6,
  and #599 (citing the sensor-output pad-load evidence).
- **#454, block-level pex grid (item 7)**: waits on the batch fleet admitting
  the rest of the grid. Status as of 2026-12-27 00:20 UTC: the blockers its
  refusals cite, 2AMLogic/2am#10251 and 2AMLogic/2am#10327, are closed (05:38
  UTC on 2026-12-26); the third window below (7 of 90 units) ran before that and the fourth
  to seventh (7, 4, 18 and 0) after it. 2AMLogic/2am#10334 closed at
  05:23:58 UTC that day, so those four have tested admission since; #10172, #10101 and #10289 are closed
  too. The holds the refusals count are not released: 2AMLogic/2am#10366, open
  and operator-held, tracks them.
  The `hvi` marker re-render (#467) is delivered and
  the grid has been re-run on it. The item is unmet on its own evidence:
  the ramp grid reports `error` with or without the fixed `.nodeset` and
  from a discharged-node start (`uic`): 14 failing extracted corners
  unseeded, 15 seeded, 17 discharged. The `reltol=1e-4` re-run is prepared;
  the fleet refused it on 2026-12-24 in two windows (01:46 to 02:23 UTC,
  one unit of 90 ran; 07:49 to 09:30, none), admitted 7 of 90 units on
  2026-12-26 (02:50 to 04:19 UTC), and 7 of 90 again in a fourth window
  (08:55 to 10:19 UTC, `layout/temp_por_top/pex/records/20261226-085533-bdb01a69/`)
  that spent them on the three always-failing corners the third window did
  not reach, with `batch_no_capacity` at every other launch: all 9 refusals
  counted two durable holds of finished jobs (64 of the 224 vCPU) and 128 to
  192 vCPU of launches in flight, and 3 were refused with exactly 0 vCPU
  left. Of the four corners that fail under every start tried, two now
  release and hold at `reltol=1e-4` on the extracted leg (`sf/3.630V/-40C`,
  third window; `sf/3.630V/125C`, fourth) and two stay `no_release` with
  RESETn under 20 mV from 1 ms to 30 ms (`sf/2.970V/-40C`, `fs/3.300V/-40C`); the other 41
  extracted legs have no fleet result (one, `tt/3.300V/27C`, has a local pre-flight measurement at this tolerance, release at 2.80445 ms). A fifth
  window (17:28 to 19:00 UTC,
  `layout/temp_por_top/pex/records/20261226-172738-cd024157/`) admitted 4 of
  90 units, all schematic legs, with every refusal counting the same durable
  holds and launches in flight; it committed thirteen one-corner requests for
  the `uic`-failing corners that had no result at this tolerance, and one of
  them launched a schematic unit. A sixth window (19:54 to 21:44 UTC,
  `layout/temp_por_top/pex/records/20261226-195408-8c162f5e/`) admitted 18 of
  90 units in two rounds, 8 of them extracted legs: `tt/3.630V/-40C`, `tt/3.630V/125C`, `sf/3.630V/27C` and
  `ff/3.300V/27C` release and hold at `reltol=1e-4`; `ss/2.970V/-40C` and
  `ff/3.630V/-40C` release and are taken back; `sf/3.300V/-40C` and
  `ff/2.970V/-40C` do not release. Of the 17 extracted corners whose `uic`
  class is not `sustained_release`, 12 are now measured at this tolerance:
  6 release and hold, 2 re-assert and 4 do not; 5 are unmeasured, and so
  are the 28 whose `uic` class is `sustained_release`. Its 10 refusals all
  counted the same 64 vCPU under two durable requests of finished jobs
  (2AMLogic/2am#10251, closed) and 128 to 160 vCPU in flight, whose owners
  the envelopes do not name; in the second round five of six requests were
  admitted on their first attempt and the sixth was refused.
  A seventh window (22:53 to 00:19 UTC,
  `layout/temp_por_top/pex/records/20261226-225259-231d6e00/`) admitted none
  of 90 units in 12 attempts over three requests and committed twenty-eight
  one-corner requests for the `sustained_release` corners, so that 41
  one-corner requests now cover every corner but the four always-failing
  ones. All 11 refusals counted 64 vCPU under two durable requests of
  finished jobs and 128 to 160 vCPU in flight (the twelfth attempt was
  ended by the run). The provisioner's read-only `status` read, from 23:56,
  shows four recurring `armed` `request-` holds, 128 of 224 vCPU, job states
  `done`, `failed` and twice `unknown`, the oldest from 2026-12-25 02:06 UTC:
  the three of 2AMLogic/2am#10366 (open, operator-held) and a fourth written
  on 2026-12-26 07:05 UTC. The reads do not attribute the further 32 vCPU
  that two earlier refusals counted.
  In the same hours the fleet listed nineteen other
  clients' sim jobs for the first time and none of this run's.
  Nothing in this repository is waiting on a decision.
- **#605, DR-003 rows declared to `klt`**: closed 2026-12-23 (PR #613, 45 of 45
  corners). #615 (the sensor) landed as DR-011 and #616 (the assembled block) as
  DR-013: envelope `fail` at 15 of 20, one solver/nonphysical artifact, four
  endpoints unresolved (`ss`, `ff` and `tt` at -40 °C). #614 (the POR chain)
  landed as DR-012: envelope `pass` at 20 of 20.
- **#679, Iq re-qualification**: PR #711 merged; the issue was reopened and
  is held for the operator on a live-fleet verification criterion. With #680
  it gates #683, and through it #189. #733 is parked on it too.
- **#619, iq-total two-setting campaign**: waits on #634, the placement of its
  Builder run on a batch-submit worker. That decision is made: on 2026-12-06
  the operator ruled that every crew worker gets batch-submit placement, and
  #634 is parked on that provisioning work (2AMLogic/2am#9353, open). No
  further worker-selection decision is pending. #610 and #606 wait on a
  released Iq limit.
- **#618, por-iq value**: condition ruled (DR-010); waits on the integrator
  supplying the fixed in-reset VDD. A value can be proposed only if the reset
  current is then physical and settled at every process and temperature
  corner at that supply.
- **#399, item-9 attestation conflicts**: parked by the operator ruling of
  2026-11-15 on a mergeable record format (klayout-tools#5945).
- #3 is a standing hold unrelated to the design.

Nothing on the path to the four unmet items is ready to draw beyond the Now
list. Items 5 and 6 wait on ratification. Item 7 waits on the extracted
corners whose release depends on the solver's starting point (#454): 14
fail unseeded and 10 others fail under the fixed seed; 17 fail from a
discharged-node start, and 4 fail under all three starts. No layout
work or tool release is outstanding for it. The prepared `reltol=1e-4` grid
waits on the batch fleet admitting it, not on a decision (the cited ledger
issues are closed, though the holds they describe are not: 2AMLogic/2am#10366 is
open; the latest five windows admitted 7, 7, 4, 18 and 0 of its 90
units, the last four after those issues had closed): 29 distinct units
of it have run, 17 schematic and 12 extracted, and two of the four
corners that fail under every
start tried, `sf/3.630V/-40C` and `sf/3.630V/125C`, release and hold at the
tighter tolerance while the other two, `sf/2.970V/-40C` and
`fs/3.300V/-40C`, do not release at either tolerance.

## Not planned

- Relaxing a spec row or a harness window to make a result pass
  ([`CLAUDE.md`](../CLAUDE.md)). A moved result becomes an issue; a spec
  change needs a decision record.
- Carrying POR thresholds or hysteresis numerically from the gf180 spec; they
  are re-derived against sky130 models (README, "Why this block, on this PDK").
- A plain-NMOS stand-in for `XMASSIST`, or editing the LVS reference to match
  the layout.
- Running SPICE campaigns, layout composition or DRC/LVS in CI
  ([`manifests/README.md`](../manifests/README.md#what-ci-covers-and-does-not)).
- Local multi-corner or Monte Carlo grids (those go through `klt sim`), or
  edits to the append-only records under `sim/**/records/`.
- Replacing `layout/bin/attest-layout.py` with `klt signoff --attest 2` (#308,
  closed not planned, 2026-11-18).

## Open direction questions

1. DR-008 and DR-009 are `proposed`, and each leaves it to the ratification
   lane to decide whether it needs the two-key ceremony. No issue tracks that
   decision (#137 covers only DR-004 and DR-005). Do they go through the
   ceremony, and should issues be opened for them? DR-010 is not part of this
   question: it rejects a ratification PR for the ruling itself, and the keys
   rule once an Iq value is proposed.
2. DR-010 leaves the fixed in-reset VDD for por-iq to "the integrator" (#618).
   Who supplies that value for this block, and when?
3. The README ladder ends at shuttle seat and measured silicon, and nothing in
   the repository says whether a seat is planned. Is T1 the end goal for this
   block, or should work beyond T1 be planned?
