# Record 20261220-040738-55c8db71-real-bias-core-postlayout

- **Record ID**: 20261220-040738-55c8db71-real-bias-core-postlayout
- **Experiment**: `por-comparator-thresholds` — por_comparator VPOR-up / VPOR-down / hysteresis over process x temperature (quasi-static VDD sweep)
- **Claim**: Issue #102 -- NOT a spec claim. Evidence for DR-003 rows 4/5 ([TBD-2] VPOR-up/VPOR-down, [TBD-3] hysteresis): records, for the unchanged design/por_comparator.sch, the VDD at which POR_RAW changes state on a quasi-static constant-dVDD/dt UP sweep (VPOR-up) and DOWN sweep (VPOR-down), their difference (hysteresis), and the margin of VPOR-up against the DR-001 2.97 V low rail, across {tt, ss, ff, sf, fs} x {-40, 27, 125 C}. Each primary sweep rate is paired with a half-rate quasi-staticity guard. A mismatch Monte Carlo supplement (run --axis mc, issue #348) adds per-corner mismatch distributions for the real-bias-core variant on tt/ss; see the monte_carlo block. Numbers are PROPOSALS for a follow-on DR-003 amendment; spec/ is not edited and nothing here relaxes the ratified spec.
- **Variant**: `real-bias-core-postlayout` -- POST-LAYOUT counterpart of real-bias-core: the por_comparator DUT is the klt-extracted netlist; bias_core stays the schematic export (bias_core layout is a separate cell and is not extracted here).
- **Bias treatment**: REAL bias_core schematic export drives IBIAS, VREF and BIAS_OK, identical to real-bias-core.
- **Netlist provenance**: post-layout extraction of por_comparator only (see ideal-bias-postlayout); bias_core is schematic-level (testbench `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds_realbias.sch`; DUT spliced from `layout/por_comparator/pex/por_comparator.pex.sim.spice`, `design/netlist/bias_core.spice`)
- **Netlist source**: REPLAY of `sim/por-comparator-thresholds/netlist-snapshots/20261010-011229-e2e3fff-real-bias-core-postlayout/` -- the archived decks of `20261010-011229-e2e3fff-real-bias-core-postlayout` ran unchanged; the live testbench `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds_realbias.sch` was NOT netlisted (see Predecessor comparison)
- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches sim/pdk.json pin); models `$PDK_ROOT/sky130A/libs.tech/combined/sky130.lib.spice (fleet: models.pdk=sky130A, models.lib=libs.tech/combined/sky130.lib.spice)`
- **Tools**: ngspice-47 : Circuit level simulation program (host; the grid ran on the fleet); XSCHEM V3.4.7; Linux 7.0.0-1018-aws x86_64
- **Repo state**: `55c8db71` on `feature/issue-678` (clean working tree)
- **Repo state at fleet-submit time**: `1aa9b57b` on `feature/issue-678` (clean working tree) -- the commit whose netlists the fleet simulated; the line above is the commit that extracted and wrote this record
- **Fleet runner**: klt `0.10.0` / `ngspice-47` (client klt `klt 0.10.8.dev231+g8dc62a87db67`); client/runner klt skew accepted with batch.runner_version_check=warn; the runner ignores options.ngspice_init so a netlist-carried `set ng_nomodcheck` is used
- **Corner axis**: `main` -- main = the 5 MOS process corners (the issue's 5x3 grid). Never merged with the other axis's table.
- **Corner matrix run**: process tt, ss, ff, sf, fs; temperature -40 C, 27 C, 125 C; VDD is the swept variable (0 -> 3.63 V -> 0), no separate supply axis; sweep rates 100, 50 V/s (primary + half-rate guard). 15 process x temperature points; full matrix, no subset.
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
| 100 | 72.6 | pass | klt-sim-c6ce85eeba01 | 0.10.0 | done | 1384d7c0 (clean) | 1 / 0 |
| 50 | 145.2 | pass | klt-sim-3e607428575c | 0.10.0 | done | 1aa9b57b (clean) | 0 / 0 |

## Fleet PDK provenance (the machines that executed this grid)
- The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin); the verdict is recorded as `pdk.fleet_matches_pin`. That comparison is of commits only, so an equal open_pdks commit is not proof that the runner's model library is byte-identical to this host's -- it identifies the open_pdks build, not a hash of the `sky130.lib.spice` the runner loaded, and the report-level hash (`environment.models_lib_sha256`) is client-scope (`models_lib_sha256_scope: "client"`), taken on the submitting host, so it is not fleet-side evidence about the runner's library; 2 of 2 fleet jobs reported the runner's own hash of the model library it loaded; klt's runner-vs-client library comparison was reported on 2 of 2 fleet jobs: `match` (`runner_pdk`, `models_lib_comparison` and `runner_models_lib_sha256` per job in the twin).

## Per-corner results (primary rate 100 V/s; all 15 process x temperature points)
| corner | VPOR-up (V) | VPOR-down (V) | hysteresis (mV) | up edge | down edge | half-rate guard (up/down delta, mV) | status |
|---|---|---|---|---|---|---|---|
| tt_-40c | 2.6970 | 2.5410 | 156.1 | edge | edge | consistent (+2.52/-1.90) | OK |
| tt_27c | 2.7090 | 2.5530 | 156.1 | edge | edge | consistent (+2.42/-2.10) | OK |
| tt_125c | 2.7031 | 2.5527 | 150.4 | edge | edge | consistent (+1.64/-2.71) | OK |
| ss_-40c | 2.6997 | 2.5430 | 156.8 | edge | edge | consistent (+1.70/-2.90) | OK |
| ss_27c | 2.7129 | 2.5552 | 157.7 | edge | edge | consistent (+3.27/-2.40) | OK |
| ss_125c | 2.7070 | 2.5548 | 152.3 | edge | edge | consistent (+1.65/-2.73) | OK |
| ff_-40c | 2.6930 | 2.5377 | 155.3 | edge | edge | consistent (+1.55/-2.62) | OK |
| ff_27c | 2.7050 | 2.5510 | 154.1 | edge | edge | consistent (+2.47/-1.31) | OK |
| ff_125c | 2.6991 | 2.5530 | 146.1 | edge | edge | consistent (+1.77/-2.52) | OK |
| sf_-40c | 2.6890 | 2.5340 | 155.1 | edge | edge | consistent (+1.53/-2.49) | OK |
| sf_27c | 2.7029 | 2.5474 | 155.5 | edge | edge | consistent (+3.17/-2.10) | OK |
| sf_125c | 2.6972 | 2.5530 | 144.3 | edge | edge | consistent (+1.70/-1.65) | OK |
| fs_-40c | 2.7008 | 2.5438 | 157.0 | edge | edge | consistent (+3.26/-2.65) | OK |
| fs_27c | 2.7110 | 2.5553 | 155.7 | edge | edge | consistent (+1.53/-2.26) | OK |
| fs_125c | 2.7056 | 2.5529 | 152.7 | edge | edge | consistent (+1.97/-2.69) | OK |

## Binding-corner table (EVIDENCE for a follow-on DR-003 amendment; not ratified, `spec/` untouched)
Computed over the 15 of 15 corners with a clean, rate-consistent result.
| metric | min (V or mV) | corner setting the min | max (V or mV) | corner setting the max |
|---|---|---|---|---|
| VPOR-up | 2.6890 V | sf_-40c | 2.7129 V | ss_27c |
| VPOR-down | 2.5340 V | sf_-40c | 2.5553 V | fs_27c |
| hysteresis | 144.3 mV | sf_125c | 157.7 mV | ss_27c |

Margin vs the DR-001 low rail (2.97 V): VPOR-up,max = 2.7129 V (ss_27c) -> margin = rail - max(VPOR-up) = **+257 mV** (a positive number means the rail clears the worst-case-high rising threshold; a NEGATIVE number means VPOR-up exceeds the rail at that corner and the block would not release at the low rail). VPOR-up,min = 2.6890 V (sf_-40c), i.e. +281 mV below the rail; the DR-001 high rail (3.63 V) is +917 mV above max(VPOR-up). The binding side for 'release at the low rail' is max(VPOR-up); the binding side for 'not tripping inside the operating range' is VPOR-down,min.

## Predecessor comparison (replay of `20261010-011229-e2e3fff-real-bias-core-postlayout`)

- **Deck source**: archived snapshot replayed byte-for-byte; the live testbench and DUT exports were not netlisted. Each request re-submitted one deck of `20261010-011229-e2e3fff-real-bias-core-postlayout` from `sim/por-comparator-thresholds/netlist-snapshots/20261010-011229-e2e3fff-real-bias-core-postlayout/` (sha256 below); the live testbench `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds_realbias.sch` and the DUT exports were NOT netlisted, so the circuit revision is the predecessor's own and the comparison below is like-for-like. What differs is stated under Provenance -- the PDK and the tool versions, never claimed to be the PDK alone.
- **Decks the fleet ran**: every job's worker-verified netlist closure (`remote.runner_netlist_closure`, `netlist_closure_verified_by: worker`) equals the archived deck's sha256, and every request is the predecessor's own simulation inputs.

| rate (V/s) | archived deck (sha256) | submitted = archived | runner ran archived | job id | outcome | request vs predecessor |
|---|---|---|---|---|---|---|
| 100 | `sim/por-comparator-thresholds/netlist-snapshots/20261010-011229-e2e3fff-real-bias-core-postlayout/real-bias-core-postlayout_r100.spice` (`ed9d39a7c060693b...`) | yes | yes (worker closure) | klt-sim-c6ce85eeba01 | pass | equivalent |
| 50 | `sim/por-comparator-thresholds/netlist-snapshots/20261010-011229-e2e3fff-real-bias-core-postlayout/real-bias-core-postlayout_r50.spice` (`ffa812d333ec6d23...`) | yes | yes (worker closure) | klt-sim-3e607428575c | pass | equivalent |

- **Corner matrix**: held -- axis, process list, temperatures, sweep peak, rates and point count equal the predecessor's.
- **Definitions and tolerances**: held -- every measurement-definition text (which states the 10 mV edge-resolution and half-rate-guard tolerances) equals the predecessor's, and the same extractor and grading code graded both records.
- **Provenance, open_pdks**: client-resolved pin `c6d73a35f524070e85faff4a6a9eef49553ebc2b` -> `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`; this record's runners: The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin).
- **Provenance, tools**: changed -- fleet_ngspice `ngspice-46` -> `ngspice-47`; fleet_runner_klt `0.5.0` -> `0.10.0`; klt_client `klt 0.7.0+g5e5b55992a7f` -> `klt 0.10.8.dev231+g8dc62a87db67`.
- **Provenance, model library**: the model library file (`sky130.lib.spice`) the two submitting clients resolved is byte-identical (sha256 `48de7c677e2c6e7d09b2559279de9f818be71010a4aa933d728eb4db3b133c84` in both records' klt reports); every job's runner library sha256 equals its client's (klt's `models_lib_comparison` per request is in the `.json` twin). The per-device include files carry no hash in either report: for them the reproduction below is the evidence.
- **Predecessor's own fleet PDK**: The fleet runners that executed the grid reported no PDK stamp (verdict: no open_pdks commit reported, so not compared with sim/pdk.json pin), derived from the per-job reports committed under `sim/por-comparator-thresholds/corners/20261010-011229-e2e3fff-real-bias-core-postlayout/`.

### Per-corner old / new (primary rate 100 V/s; delta = successor - predecessor, mV)
| corner | VPOR-up old (V) | new (V) | delta (mV) | VPOR-down old (V) | new (V) | delta (mV) | hysteresis old (mV) | new (mV) | delta (mV) | guard old | new | status old | new |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c | 2.6970 | 2.6970 | -0.00 | 2.5410 | 2.5410 | -0.00 | 156.1 | 156.1 | +0.00 | consistent | consistent | OK | OK |
| tt_27c | 2.7090 | 2.7090 | -0.00 | 2.5530 | 2.5530 | -0.00 | 156.1 | 156.1 | -0.00 | consistent | consistent | OK | OK |
| tt_125c | 2.7031 | 2.7031 | +0.00 | 2.5527 | 2.5527 | +0.00 | 150.4 | 150.4 | +0.00 | consistent | consistent | OK | OK |
| ss_-40c | 2.6997 | 2.6997 | +0.00 | 2.5430 | 2.5430 | +0.00 | 156.8 | 156.8 | +0.00 | consistent | consistent | OK | OK |
| ss_27c | 2.7129 | 2.7129 | +0.00 | 2.5570 | 2.5552 | -1.75 | 155.9 | 157.7 | +1.75 | consistent | consistent | OK | OK |
| ss_125c | 2.7070 | 2.7070 | +0.00 | 2.5548 | 2.5548 | +0.00 | 152.3 | 152.3 | +0.00 | consistent | consistent | OK | OK |
| ff_-40c | 2.6930 | 2.6930 | -0.00 | 2.5377 | 2.5377 | -0.00 | 155.3 | 155.3 | +0.00 | consistent | consistent | OK | OK |
| ff_27c | 2.7050 | 2.7050 | +0.00 | 2.5510 | 2.5510 | +0.00 | 154.1 | 154.1 | +0.00 | consistent | consistent | OK | OK |
| ff_125c | 2.6991 | 2.6991 | +0.00 | 2.5530 | 2.5530 | +0.00 | 146.1 | 146.1 | +0.00 | consistent | consistent | OK | OK |
| sf_-40c | 2.6890 | 2.6890 | +0.00 | 2.5340 | 2.5340 | -0.00 | 155.1 | 155.1 | +0.00 | consistent | consistent | OK | OK |
| sf_27c | 2.7029 | 2.7029 | +0.00 | 2.5474 | 2.5474 | +0.00 | 155.5 | 155.5 | +0.00 | consistent | consistent | OK | OK |
| sf_125c | 2.6972 | 2.6972 | -0.00 | 2.5527 | 2.5530 | +0.25 | 144.5 | 144.3 | -0.25 | consistent | consistent | OK | OK |
| fs_-40c | 2.7008 | 2.7008 | +0.00 | 2.5438 | 2.5438 | +0.00 | 157.0 | 157.0 | +0.00 | consistent | consistent | OK | OK |
| fs_27c | 2.7110 | 2.7110 | +0.00 | 2.5554 | 2.5553 | -0.03 | 155.7 | 155.7 | +0.03 | consistent | consistent | OK | OK |
| fs_125c | 2.7056 | 2.7056 | +0.00 | 2.5529 | 2.5529 | +0.00 | 152.7 | 152.7 | +0.00 | consistent | consistent | OK | OK |

### Deltas, verdicts and tolerance
- **Largest absolute delta** (over the corner-and-rate points with a value in both records): VPOR-up 0.00 mV at ss_27c (100 V/s), VPOR-down 1.75 mV at ss_27c (100 V/s), hysteresis 1.75 mV at ss_27c (100 V/s).
- **Status changes**: none -- every corner carries the predecessor's status.
- **Half-rate guard grade changes**: none.
- **Against the campaign's stated tolerance** (10 mV, the half-rate guard's -- the one tolerance this campaign states, quoted here as the reference scale of the cross-PDK delta, not a ratified VPOR window): **none** -- no (corner, rate) point's old-to-new delta of VPOR-up, VPOR-down or hysteresis, at either swept rate, exceeds it.

### Binding corners and low-rail margin, old / new
Clean, rate-consistent corners: 15 of 15 (predecessor) -> 15 of 15 (successor).

| metric | min old | min new | delta (mV) | min corner old -> new | max old | max new | delta (mV) | max corner old -> new |
|---|---|---|---|---|---|---|---|---|
| VPOR-up V | 2.6890 | 2.6890 | +0.00 | sf_-40c -> sf_-40c | 2.7129 | 2.7129 | +0.00 | ss_27c -> ss_27c |
| VPOR-down V | 2.5340 | 2.5340 | -0.00 | sf_-40c -> sf_-40c | 2.5570 | 2.5553 | -1.62 | ss_27c -> fs_27c |
| hysteresis mV | 144.5 | 144.3 | -0.25 | sf_125c -> sf_125c | 157.0 | 157.7 | +0.66 | fs_-40c -> ss_27c |

Margin vs the DR-001 low rail (2.97 V): +257 mV (ss_27c) -> +257 mV (ss_27c), delta -0 mV; the sign is unchanged.

## Absent coverage (stated, not hidden)
- The passive-skew (ll/hh) axis is covered only as a separately-recorded supplement on tt MOS (ll/hh x 3 temperatures); combined MOS-corner x resistor-skew points (e.g. ss MOS with res_high) are NOT run -- sky130.lib.spice has no such combined section and no multi-section bundle was built for this campaign.
- Mismatch Monte Carlo is run only as the `--axis mc` supplement: the real-bias-core variant, tt/ss sections, -40/27/125 C, at the 100 V/s primary rate, N = 20 per corner (see the monte_carlo block). NOT sampled by it: the ideal-bias variant, the ff/sf/fs sections, the ll/hh passive-skew axis, global process MC, and mismatch on the post-layout extracted netlist. The corner-matrix numbers remain corner values of the nominal drawn circuit.
- Sweep rates other than 100 V/s (and its 50 V/s guard) are not simulated; supply-ramp-rate sensitivity of the assembled block is covered by sim/supply-ramp-top.
- The ideal-bias variant uses a constant 1 uA IBIAS and a 1.25 V VREF at every corner; real bias_core spread is only shown by the separately-reported real-bias-core variant.
- Post-layout scope: only por_comparator is extracted (lumped RC star per net, vertical-overlap coupling only, no lateral coupling, no distributed RC); the MOS models are rewritten 01v8 -> g5v0d10v5 because the layout lacks the hvi marker; bias_core and the testbench stimulus are schematic-level.

## Links
- archived_netlist: `sim/por-comparator-thresholds/netlist-snapshots/20261010-011229-e2e3fff-real-bias-core-postlayout/`
- artifact_manifest: `manifests/artifacts/por-comparator-thresholds-20261220-040738-55c8db71-real-bias-core-postlayout.manifest.json`
- artifact_summary: `manifests/artifacts/por-comparator-thresholds-20261220-040738-55c8db71-real-bias-core-postlayout.summary.md`
- driver: `sim/por-comparator-thresholds/run_thresholds_campaign.py`
- extractor: `sim/por-comparator-thresholds/threshold_extractor.py`
- json: `sim/por-comparator-thresholds/records/20261220-040738-55c8db71-real-bias-core-postlayout.json`
- manifest: `sim/por-comparator-thresholds/experiment.json`
- netlist_snapshots: `sim/por-comparator-thresholds/netlist-snapshots/20261220-040738-55c8db71-real-bias-core-postlayout/`
- record: `sim/por-comparator-thresholds/records/20261220-040738-55c8db71-real-bias-core-postlayout.md`
- testbench: `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds_realbias.sch`
- **Timestamp / author**: 2026-12-20T04:07:38Z, loom-fleet-dispatch
- **Supersedes**: 20261010-011229-e2e3fff-real-bias-core-postlayout

Written by `sim/por-comparator-thresholds/run_thresholds_campaign.py`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
