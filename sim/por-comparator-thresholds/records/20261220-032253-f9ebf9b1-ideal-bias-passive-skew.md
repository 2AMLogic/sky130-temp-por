# Record 20261220-032253-f9ebf9b1-ideal-bias-passive-skew

- **Record ID**: 20261220-032253-f9ebf9b1-ideal-bias-passive-skew
- **Experiment**: `por-comparator-thresholds` — por_comparator VPOR-up / VPOR-down / hysteresis over process x temperature (quasi-static VDD sweep)
- **Claim**: Issue #102 -- NOT a spec claim. Evidence for DR-003 rows 4/5 ([TBD-2] VPOR-up/VPOR-down, [TBD-3] hysteresis): records, for the unchanged design/por_comparator.sch, the VDD at which POR_RAW changes state on a quasi-static constant-dVDD/dt UP sweep (VPOR-up) and DOWN sweep (VPOR-down), their difference (hysteresis), and the margin of VPOR-up against the DR-001 2.97 V low rail, across {tt, ss, ff, sf, fs} x {-40, 27, 125 C}. Each primary sweep rate is paired with a half-rate quasi-staticity guard. A mismatch Monte Carlo supplement (run --axis mc, issue #348) adds per-corner mismatch distributions for the real-bias-core variant on tt/ss; see the monte_carlo block. Numbers are PROPOSALS for a follow-on DR-003 amendment; spec/ is not edited and nothing here relaxes the ratified spec.
- **Variant**: `ideal-bias` -- PRIMARY. Comparator + divider + hysteresis switch isolated from bias_core.
- **Bias treatment**: IDEAL: IBIAS = ideal 1 uA current source into the mirror-input node; VREF = ideal 1.25 V clipped to v(VDD); BIAS_OK = v(VDD) (asserted at every supply). Chosen because the primary question is the divider ratio, the comparator offset and the XRHYS/XMHSW hysteresis network; an ideal VREF/IBIAS removes the bias_core's own process/temperature/startup behavior (issue #86 open items) from the threshold numbers. 1 uA / 1.25 V are the bias_core intended-branch values (sim/bias-core-startup).
- **Netlist provenance**: schematic (testbench `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds.sch`; DUT spliced from `design/netlist/por_comparator.spice`)
- **Netlist source**: REPLAY of `sim/por-comparator-thresholds/netlist-snapshots/20261009-062844-09eb234-ideal-bias-passive-skew/` -- the archived decks of `20261009-062844-09eb234-ideal-bias-passive-skew` ran unchanged; the live testbench `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds.sch` was NOT netlisted (see Predecessor comparison)
- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches sim/pdk.json pin); models `$PDK_ROOT/sky130A/libs.tech/combined/sky130.lib.spice (fleet: models.pdk=sky130A, models.lib=libs.tech/combined/sky130.lib.spice)`
- **Tools**: ngspice-47 : Circuit level simulation program (host; the grid ran on the fleet); XSCHEM V3.4.7; Linux 7.0.0-1018-aws x86_64
- **Repo state**: `f9ebf9b1` on `feature/issue-678` (clean working tree)
- **Repo state at fleet-submit time**: `1aa9b57b` on `feature/issue-678` (clean working tree) -- the commit whose netlists the fleet simulated; the line above is the commit that extracted and wrote this record
- **Fleet runner**: klt `0.10.0` / `ngspice-47` (client klt `klt 0.10.8.dev231+g8dc62a87db67`); client/runner klt skew accepted with batch.runner_version_check=warn; the runner ignores options.ngspice_init so a netlist-carried `set ng_nomodcheck` is used
- **Corner axis**: `passive-skew` -- SUPPLEMENT, recorded separately (run --axis passive-skew; record ids end in -passive-skew). sky130's ll/hh .lib sections are tt MOS/BJT with parameters_res_low/high + cap_low/high; per sim/pdk.json they are the ONLY sections that move sky130_fd_pr__res_xhigh_po sheet resistance (tt/ss/ff/sf/fs all include parameters_res_nom). klt passes a bare process string through as `.lib <models.lib> <process>`, so the axis is reachable. The divider (XRTOP/XRBOT/XRHYS) is all xhigh_po, so a ratio cancellation is expected to first order; this axis measures it rather than assuming it. Never merged with the other axis's table.
- **Corner matrix run**: process ll, hh; temperature -40 C, 27 C, 125 C; VDD is the swept variable (0 -> 3.63 V -> 0), no separate supply axis; sweep rates 100, 50 V/s (primary + half-rate guard). 6 process x temperature points; full matrix, no subset.
- **Statistical convention**: N/A (corner-matrix check; no mismatch Monte Carlo)

## Measurement definitions (this campaign; none is a ratified bound)
- **VPOR-up / VPOR-down**: interpolated VDD at which POR_RAW crosses 0.5*VDD (POR_RAW high = above half the instantaneous supply) during the UP / DOWN segment; segments split at the VDD maximum; state evaluated only for VDD >= 1.0 V
- **binding corner**: the process/temperature point that sets the minimum or maximum of each metric over the corners with a clean, rate-consistent result
- **edge extraction**: VDD sample step <= 10 mV around an edge, linear interpolation inside the bracket; POR_RAW state evaluated for VDD >= 1 V only
- **hysteresis**: VPOR-up - VPOR-down at the same process/temperature
- **no transition**: a segment in which POR_RAW does not change state is reported as no_transition (with the state it stayed in), not omitted; hysteresis is then NO_RESULT
- **quasi-static guard**: VPOR-up and VPOR-down at the primary rate must agree with the half-rate sweep within 10 mV (stated tolerance, chosen for this campaign, not ratified); otherwise the corner is reported RATE-DEPENDENT and excluded from the binding-corner table
- **rates**: dVDD/dt is constant and derived from the rate; each rate gets one klt request covering all 15 process x temperature points.
- **resolution**: an edge is accepted only if the two samples bracketing it differ by <= 10 mV of VDD; otherwise UNRESOLVED
- **sweep**: V(VDD) = min(peak, rate*t, max(0, 2*peak - rate*t)): UP from a physical 0 V start at +rate V/s to the 3.63 V peak (the DR-001 high rail), then DOWN at -rate V/s to 0 V. Total sweep time 2*peak/rate is derived from the rate, never a fixed duration (gf180 DR-021 confound). VDD is the swept variable, so there is no separate supply axis; the klt corners.supply_v axis carries only the single sweep-peak value. Maximum time step 20 us = 2 mV of VDD at 100 V/s (1 mV at the 50 V/s half-rate guard).

## Fleet submissions
| rate (V/s) | tstop (ms) | outcome | job id | runner klt | state | submitted at commit | earlier attempts (refused / not established) |
|---|---|---|---|---|---|---|---|
| 100 | 72.6 | pass | klt-sim-847b847400b0 | 0.10.0 | done | 1aa9b57b (clean) | 0 / 0 |
| 50 | 145.2 | pass | klt-sim-899a0cb3cbb2 | 0.10.0 | done | 1aa9b57b (clean) | 1 / 0 |

## Fleet PDK provenance (the machines that executed this grid)
- The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin); the verdict is recorded as `pdk.fleet_matches_pin`. That comparison is of commits only, so an equal open_pdks commit is not proof that the runner's model library is byte-identical to this host's -- it identifies the open_pdks build, not a hash of the `sky130.lib.spice` the runner loaded, and the report-level hash (`environment.models_lib_sha256`) is client-scope (`models_lib_sha256_scope: "client"`), taken on the submitting host, so it is not fleet-side evidence about the runner's library; 2 of 2 fleet jobs reported the runner's own hash of the model library it loaded; klt's runner-vs-client library comparison was reported on 2 of 2 fleet jobs: `match` (`runner_pdk`, `models_lib_comparison` and `runner_models_lib_sha256` per job in the twin).

## Per-corner results (primary rate 100 V/s; all 6 process x temperature points)
| corner | VPOR-up (V) | VPOR-down (V) | hysteresis (mV) | up edge | down edge | half-rate guard (up/down delta, mV) | status |
|---|---|---|---|---|---|---|---|
| ll_-40c | 2.6990 | 2.5490 | 150.1 | edge | edge | consistent (+0.54/-1.40) | OK |
| ll_27c | 2.6949 | 2.5460 | 148.9 | edge | edge | consistent (+1.42/-0.63) | OK |
| ll_125c | 2.6868 | 2.5450 | 141.8 | edge | edge | consistent (+1.25/+0.48) | OK |
| hh_-40c | 2.6990 | 2.5487 | 150.3 | edge | edge | consistent (+0.52/-0.87) | OK |
| hh_27c | 2.6950 | 2.5455 | 149.6 | edge | edge | consistent (+0.60/-0.84) | OK |
| hh_125c | 2.6870 | 2.5430 | 144.1 | edge | edge | consistent (+0.68/-0.65) | OK |

## Binding-corner table (EVIDENCE for a follow-on DR-003 amendment; not ratified, `spec/` untouched)
Computed over the 6 of 6 corners with a clean, rate-consistent result.
| metric | min (V or mV) | corner setting the min | max (V or mV) | corner setting the max |
|---|---|---|---|---|
| VPOR-up | 2.6868 V | ll_125c | 2.6990 V | hh_-40c |
| VPOR-down | 2.5430 V | hh_125c | 2.5490 V | ll_-40c |
| hysteresis | 141.8 mV | ll_125c | 150.3 mV | hh_-40c |

Margin vs the DR-001 low rail (2.97 V): VPOR-up,max = 2.6990 V (hh_-40c) -> margin = rail - max(VPOR-up) = **+271 mV** (a positive number means the rail clears the worst-case-high rising threshold; a NEGATIVE number means VPOR-up exceeds the rail at that corner and the block would not release at the low rail). VPOR-up,min = 2.6868 V (ll_125c), i.e. +283 mV below the rail; the DR-001 high rail (3.63 V) is +931 mV above max(VPOR-up). The binding side for 'release at the low rail' is max(VPOR-up); the binding side for 'not tripping inside the operating range' is VPOR-down,min.

## Predecessor comparison (replay of `20261009-062844-09eb234-ideal-bias-passive-skew`)

- **Deck source**: archived snapshot replayed byte-for-byte; the live testbench and DUT exports were not netlisted. Each request re-submitted one deck of `20261009-062844-09eb234-ideal-bias-passive-skew` from `sim/por-comparator-thresholds/netlist-snapshots/20261009-062844-09eb234-ideal-bias-passive-skew/` (sha256 below); the live testbench `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds.sch` and the DUT exports were NOT netlisted, so the circuit revision is the predecessor's own and the comparison below is like-for-like. What differs is stated under Provenance -- the PDK and the tool versions, never claimed to be the PDK alone.
- **Decks the fleet ran**: every job's worker-verified netlist closure (`remote.runner_netlist_closure`, `netlist_closure_verified_by: worker`) equals the archived deck's sha256, and every request is the predecessor's own simulation inputs.

| rate (V/s) | archived deck (sha256) | submitted = archived | runner ran archived | job id | outcome | request vs predecessor |
|---|---|---|---|---|---|---|
| 100 | `sim/por-comparator-thresholds/netlist-snapshots/20261009-062844-09eb234-ideal-bias-passive-skew/ideal-bias_r100.spice` (`cd02abd441f9dba8...`) | yes | yes (worker closure) | klt-sim-847b847400b0 | pass | equivalent (only `batch.capacity_wait_s` absent -> 600 s: a queue wait, never a simulation input) |
| 50 | `sim/por-comparator-thresholds/netlist-snapshots/20261009-062844-09eb234-ideal-bias-passive-skew/ideal-bias_r50.spice` (`4658d47075356e0f...`) | yes | yes (worker closure) | klt-sim-899a0cb3cbb2 | pass | equivalent (only `batch.capacity_wait_s` absent -> 2700 s: a queue wait, never a simulation input) |

- **Corner matrix**: held -- axis, process list, temperatures, sweep peak, rates and point count equal the predecessor's.
- **Definitions and tolerances**: held -- every measurement-definition text (which states the 10 mV edge-resolution and half-rate-guard tolerances) equals the predecessor's, and the same extractor and grading code graded both records.
- **Provenance, open_pdks**: client-resolved pin `c6d73a35f524070e85faff4a6a9eef49553ebc2b` -> `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`; this record's runners: The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin).
- **Provenance, tools**: changed -- fleet_ngspice `ngspice-46` -> `ngspice-47`; fleet_runner_klt `0.5.0` -> `0.10.0`; klt_client `klt 0.7.0+g4cbdfa769875` -> `klt 0.10.8.dev231+g8dc62a87db67`.
- **Provenance, model library**: the model library file (`sky130.lib.spice`) the two submitting clients resolved is byte-identical (sha256 `48de7c677e2c6e7d09b2559279de9f818be71010a4aa933d728eb4db3b133c84` in both records' klt reports); every job's runner library sha256 equals its client's (klt's `models_lib_comparison` per request is in the `.json` twin). The per-device include files carry no hash in either report: for them the reproduction below is the evidence.
- **Predecessor's own fleet PDK**: The fleet runners that executed the grid reported no PDK stamp (verdict: no open_pdks commit reported, so not compared with sim/pdk.json pin), derived from the per-job reports committed under `sim/por-comparator-thresholds/corners/20261009-062844-09eb234-ideal-bias-passive-skew/`.

### Per-corner old / new (primary rate 100 V/s; delta = successor - predecessor, mV)
| corner | VPOR-up old (V) | new (V) | delta (mV) | VPOR-down old (V) | new (V) | delta (mV) | hysteresis old (mV) | new (mV) | delta (mV) | guard old | new | status old | new |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ll_-40c | 2.6990 | 2.6990 | +0.00 | 2.5490 | 2.5490 | +0.00 | 150.1 | 150.1 | +0.00 | consistent | consistent | OK | OK |
| ll_27c | 2.6949 | 2.6949 | +0.00 | 2.5460 | 2.5460 | +0.00 | 148.9 | 148.9 | +0.00 | consistent | consistent | OK | OK |
| ll_125c | 2.6868 | 2.6868 | +0.00 | 2.5450 | 2.5450 | +0.00 | 141.8 | 141.8 | +0.00 | consistent | consistent | OK | OK |
| hh_-40c | 2.6990 | 2.6990 | +0.00 | 2.5487 | 2.5487 | +0.00 | 150.3 | 150.3 | +0.00 | consistent | consistent | OK | OK |
| hh_27c | 2.6950 | 2.6950 | +0.00 | 2.5455 | 2.5455 | +0.00 | 149.6 | 149.6 | +0.00 | consistent | consistent | OK | OK |
| hh_125c | 2.6870 | 2.6870 | +0.00 | 2.5430 | 2.5430 | +0.00 | 144.1 | 144.1 | +0.00 | consistent | consistent | OK | OK |

### Deltas, verdicts and tolerance
- **Largest absolute delta** (over the corner-and-rate points with a value in both records): VPOR-up 0.00 mV at hh_-40c (100 V/s), VPOR-down 0.00 mV at hh_-40c (100 V/s), hysteresis 0.00 mV at hh_-40c (100 V/s).
- **Status changes**: none -- every corner carries the predecessor's status.
- **Half-rate guard grade changes**: none.
- **Against the campaign's stated tolerance** (10 mV, the half-rate guard's -- the one tolerance this campaign states, quoted here as the reference scale of the cross-PDK delta, not a ratified VPOR window): **none** -- no (corner, rate) point's old-to-new delta of VPOR-up, VPOR-down or hysteresis, at either swept rate, exceeds it.

### Binding corners and low-rail margin, old / new
Clean, rate-consistent corners: 6 of 6 (predecessor) -> 6 of 6 (successor).

| metric | min old | min new | delta (mV) | min corner old -> new | max old | max new | delta (mV) | max corner old -> new |
|---|---|---|---|---|---|---|---|---|
| VPOR-up V | 2.6868 | 2.6868 | +0.00 | ll_125c -> ll_125c | 2.6990 | 2.6990 | +0.00 | hh_-40c -> hh_-40c |
| VPOR-down V | 2.5430 | 2.5430 | +0.00 | hh_125c -> hh_125c | 2.5490 | 2.5490 | +0.00 | ll_-40c -> ll_-40c |
| hysteresis mV | 141.8 | 141.8 | +0.00 | ll_125c -> ll_125c | 150.3 | 150.3 | +0.00 | hh_-40c -> hh_-40c |

Margin vs the DR-001 low rail (2.97 V): +271 mV (hh_-40c) -> +271 mV (hh_-40c), delta +0 mV; the sign is unchanged.

## Absent coverage (stated, not hidden)
- The passive-skew (ll/hh) axis is covered only as a separately-recorded supplement on tt MOS (ll/hh x 3 temperatures); combined MOS-corner x resistor-skew points (e.g. ss MOS with res_high) are NOT run -- sky130.lib.spice has no such combined section and no multi-section bundle was built for this campaign.
- Mismatch Monte Carlo is run only as the `--axis mc` supplement: the real-bias-core variant, tt/ss sections, -40/27/125 C, at the 100 V/s primary rate, N = 20 per corner (see the monte_carlo block). NOT sampled by it: the ideal-bias variant, the ff/sf/fs sections, the ll/hh passive-skew axis, global process MC, and mismatch on the post-layout extracted netlist. The corner-matrix numbers remain corner values of the nominal drawn circuit.
- Sweep rates other than 100 V/s (and its 50 V/s guard) are not simulated; supply-ramp-rate sensitivity of the assembled block is covered by sim/supply-ramp-top.
- Post-layout parasitics are not included (schematic-level netlist).
- The ideal-bias variant uses a constant 1 uA IBIAS and a 1.25 V VREF at every corner; real bias_core spread is only shown by the separately-reported real-bias-core variant.

## Links
- archived_netlist: `sim/por-comparator-thresholds/netlist-snapshots/20261009-062844-09eb234-ideal-bias-passive-skew/`
- artifact_manifest: `manifests/artifacts/por-comparator-thresholds-20261220-032253-f9ebf9b1-ideal-bias-passive-skew.manifest.json`
- artifact_summary: `manifests/artifacts/por-comparator-thresholds-20261220-032253-f9ebf9b1-ideal-bias-passive-skew.summary.md`
- driver: `sim/por-comparator-thresholds/run_thresholds_campaign.py`
- extractor: `sim/por-comparator-thresholds/threshold_extractor.py`
- json: `sim/por-comparator-thresholds/records/20261220-032253-f9ebf9b1-ideal-bias-passive-skew.json`
- manifest: `sim/por-comparator-thresholds/experiment.json`
- netlist_snapshots: `sim/por-comparator-thresholds/netlist-snapshots/20261220-032253-f9ebf9b1-ideal-bias-passive-skew/`
- record: `sim/por-comparator-thresholds/records/20261220-032253-f9ebf9b1-ideal-bias-passive-skew.md`
- testbench: `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds.sch`
- **Timestamp / author**: 2026-12-20T03:22:53Z, loom-fleet-dispatch
- **Supersedes**: 20261009-062844-09eb234-ideal-bias-passive-skew

Written by `sim/por-comparator-thresholds/run_thresholds_campaign.py`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
