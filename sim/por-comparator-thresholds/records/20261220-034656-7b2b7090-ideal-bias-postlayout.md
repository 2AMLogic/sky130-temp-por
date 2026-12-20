# Record 20261220-034656-7b2b7090-ideal-bias-postlayout

- **Record ID**: 20261220-034656-7b2b7090-ideal-bias-postlayout
- **Experiment**: `por-comparator-thresholds` — por_comparator VPOR-up / VPOR-down / hysteresis over process x temperature (quasi-static VDD sweep)
- **Claim**: Issue #102 -- NOT a spec claim. Evidence for DR-003 rows 4/5 ([TBD-2] VPOR-up/VPOR-down, [TBD-3] hysteresis): records, for the unchanged design/por_comparator.sch, the VDD at which POR_RAW changes state on a quasi-static constant-dVDD/dt UP sweep (VPOR-up) and DOWN sweep (VPOR-down), their difference (hysteresis), and the margin of VPOR-up against the DR-001 2.97 V low rail, across {tt, ss, ff, sf, fs} x {-40, 27, 125 C}. Each primary sweep rate is paired with a half-rate quasi-staticity guard. A mismatch Monte Carlo supplement (run --axis mc, issue #348) adds per-corner mismatch distributions for the real-bias-core variant on tt/ss; see the monte_carlo block. Numbers are PROPOSALS for a follow-on DR-003 amendment; spec/ is not edited and nothing here relaxes the ratified spec.
- **Variant**: `ideal-bias-postlayout` -- POST-LAYOUT (issue #124, T1 item 7) counterpart of ideal-bias: identical testbench, stimulus, corner grid and rates; only the por_comparator DUT is replaced by the klt-extracted (lumped RC) netlist of layout/por_comparator/por_comparator.gds.
- **Bias treatment**: IDEAL, identical to ideal-bias (1 uA IBIAS, min(1.25 V, v(VDD)) VREF, BIAS_OK = v(VDD)).
- **Netlist provenance**: post-layout extraction (klt extract --parasitics --deck sky130, lumped RC), derived by layout/por_comparator/pex/make_sim_netlist.py (pin-order wrapper + 01v8->g5v0d10v5 MOS model rewrite; see that script and layout/por_comparator/pex/README.md) (testbench `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds.sch`; DUT spliced from `layout/por_comparator/pex/por_comparator.pex.sim.spice`)
- **Netlist source**: REPLAY of `sim/por-comparator-thresholds/netlist-snapshots/20261010-011227-e2e3fff-ideal-bias-postlayout/` -- the archived decks of `20261010-011227-e2e3fff-ideal-bias-postlayout` ran unchanged; the live testbench `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds.sch` was NOT netlisted (see Predecessor comparison)
- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches sim/pdk.json pin); models `$PDK_ROOT/sky130A/libs.tech/combined/sky130.lib.spice (fleet: models.pdk=sky130A, models.lib=libs.tech/combined/sky130.lib.spice)`
- **Tools**: ngspice-47 : Circuit level simulation program (host; the grid ran on the fleet); XSCHEM V3.4.7; Linux 7.0.0-1018-aws x86_64
- **Repo state**: `7b2b7090` on `feature/issue-678` (clean working tree)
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
| 100 | 72.6 | pass | klt-sim-0edf9469d70b | 0.10.0 | done | 1aa9b57b (clean) | 0 / 0 |
| 50 | 145.2 | pass | klt-sim-db70bb3f1c9a | 0.10.0 | done | 1aa9b57b (clean) | 0 / 0 |

## Fleet PDK provenance (the machines that executed this grid)
- The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin); the verdict is recorded as `pdk.fleet_matches_pin`. That comparison is of commits only, so an equal open_pdks commit is not proof that the runner's model library is byte-identical to this host's -- it identifies the open_pdks build, not a hash of the `sky130.lib.spice` the runner loaded, and the report-level hash (`environment.models_lib_sha256`) is client-scope (`models_lib_sha256_scope: "client"`), taken on the submitting host, so it is not fleet-side evidence about the runner's library; 2 of 2 fleet jobs reported the runner's own hash of the model library it loaded; klt's runner-vs-client library comparison was reported on 2 of 2 fleet jobs: `match` (`runner_pdk`, `models_lib_comparison` and `runner_models_lib_sha256` per job in the twin).

## Per-corner results (primary rate 100 V/s; all 15 process x temperature points)
| corner | VPOR-up (V) | VPOR-down (V) | hysteresis (mV) | up edge | down edge | half-rate guard (up/down delta, mV) | status |
|---|---|---|---|---|---|---|---|
| tt_-40c | 2.6990 | 2.5484 | 150.7 | edge | edge | consistent (+0.73/-0.66) | OK |
| tt_27c | 2.6949 | 2.5454 | 149.5 | edge | edge | consistent (+1.36/-1.15) | OK |
| tt_125c | 2.6855 | 2.5450 | 140.5 | edge | edge | consistent (+0.03/+0.60) | OK |
| ss_-40c | 2.7010 | 2.5496 | 151.5 | edge | edge | consistent (+1.52/-1.26) | OK |
| ss_27c | 2.6970 | 2.5466 | 150.3 | edge | edge | consistent (+1.47/-1.01) | OK |
| ss_125c | 2.6890 | 2.5450 | 144.1 | edge | edge | consistent (+1.20/+0.48) | OK |
| ff_-40c | 2.6970 | 2.5476 | 149.5 | edge | edge | consistent (+0.58/-0.09) | OK |
| ff_27c | 2.6912 | 2.5438 | 147.3 | edge | edge | consistent (-0.20/-0.77) | OK |
| ff_125c | 2.6830 | 2.5437 | 139.3 | edge | edge | consistent (+0.54/-0.90) | OK |
| sf_-40c | 2.6970 | 2.5476 | 149.4 | edge | edge | consistent (+0.43/-0.87) | OK |
| sf_27c | 2.6930 | 2.5450 | 148.1 | edge | edge | consistent (+0.77/-0.55) | OK |
| sf_125c | 2.6850 | 2.5470 | 138.0 | edge | edge | consistent (+1.35/-0.65) | OK |
| fs_-40c | 2.6990 | 2.5490 | 150.0 | edge | edge | consistent (+0.50/-0.67) | OK |
| fs_27c | 2.6950 | 2.5455 | 149.5 | edge | edge | consistent (+0.54/-1.13) | OK |
| fs_125c | 2.6872 | 2.5426 | 144.6 | edge | edge | consistent (+0.75/-0.02) | OK |

## Binding-corner table (EVIDENCE for a follow-on DR-003 amendment; not ratified, `spec/` untouched)
Computed over the 15 of 15 corners with a clean, rate-consistent result.
| metric | min (V or mV) | corner setting the min | max (V or mV) | corner setting the max |
|---|---|---|---|---|
| VPOR-up | 2.6830 V | ff_125c | 2.7010 V | ss_-40c |
| VPOR-down | 2.5426 V | fs_125c | 2.5496 V | ss_-40c |
| hysteresis | 138.0 mV | sf_125c | 151.5 mV | ss_-40c |

Margin vs the DR-001 low rail (2.97 V): VPOR-up,max = 2.7010 V (ss_-40c) -> margin = rail - max(VPOR-up) = **+269 mV** (a positive number means the rail clears the worst-case-high rising threshold; a NEGATIVE number means VPOR-up exceeds the rail at that corner and the block would not release at the low rail). VPOR-up,min = 2.6830 V (ff_125c), i.e. +287 mV below the rail; the DR-001 high rail (3.63 V) is +929 mV above max(VPOR-up). The binding side for 'release at the low rail' is max(VPOR-up); the binding side for 'not tripping inside the operating range' is VPOR-down,min.

## Predecessor comparison (replay of `20261010-011227-e2e3fff-ideal-bias-postlayout`)

- **Deck source**: archived snapshot replayed byte-for-byte; the live testbench and DUT exports were not netlisted. Each request re-submitted one deck of `20261010-011227-e2e3fff-ideal-bias-postlayout` from `sim/por-comparator-thresholds/netlist-snapshots/20261010-011227-e2e3fff-ideal-bias-postlayout/` (sha256 below); the live testbench `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds.sch` and the DUT exports were NOT netlisted, so the circuit revision is the predecessor's own and the comparison below is like-for-like. What differs is stated under Provenance -- the PDK and the tool versions, never claimed to be the PDK alone.
- **Decks the fleet ran**: every job's worker-verified netlist closure (`remote.runner_netlist_closure`, `netlist_closure_verified_by: worker`) equals the archived deck's sha256, and every request is the predecessor's own simulation inputs.

| rate (V/s) | archived deck (sha256) | submitted = archived | runner ran archived | job id | outcome | request vs predecessor |
|---|---|---|---|---|---|---|
| 100 | `sim/por-comparator-thresholds/netlist-snapshots/20261010-011227-e2e3fff-ideal-bias-postlayout/ideal-bias-postlayout_r100.spice` (`e024f5354f567e7b...`) | yes | yes (worker closure) | klt-sim-0edf9469d70b | pass | equivalent |
| 50 | `sim/por-comparator-thresholds/netlist-snapshots/20261010-011227-e2e3fff-ideal-bias-postlayout/ideal-bias-postlayout_r50.spice` (`c680f799de08014a...`) | yes | yes (worker closure) | klt-sim-db70bb3f1c9a | pass | equivalent |

- **Corner matrix**: held -- axis, process list, temperatures, sweep peak, rates and point count equal the predecessor's.
- **Definitions and tolerances**: held -- every measurement-definition text (which states the 10 mV edge-resolution and half-rate-guard tolerances) equals the predecessor's, and the same extractor and grading code graded both records.
- **Provenance, open_pdks**: client-resolved pin `c6d73a35f524070e85faff4a6a9eef49553ebc2b` -> `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`; this record's runners: The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin).
- **Provenance, tools**: changed -- fleet_ngspice `ngspice-46` -> `ngspice-47`; fleet_runner_klt `0.5.0` -> `0.10.0`; klt_client `klt 0.7.0+g5e5b55992a7f` -> `klt 0.10.8.dev231+g8dc62a87db67`.
- **Provenance, model library**: the model library file (`sky130.lib.spice`) the two submitting clients resolved is byte-identical (sha256 `48de7c677e2c6e7d09b2559279de9f818be71010a4aa933d728eb4db3b133c84` in both records' klt reports); every job's runner library sha256 equals its client's (klt's `models_lib_comparison` per request is in the `.json` twin). The per-device include files carry no hash in either report: for them the reproduction below is the evidence.
- **Predecessor's own fleet PDK**: The fleet runners that executed the grid reported no PDK stamp (verdict: no open_pdks commit reported, so not compared with sim/pdk.json pin), derived from the per-job reports committed under `sim/por-comparator-thresholds/corners/20261010-011227-e2e3fff-ideal-bias-postlayout/`.

### Per-corner old / new (primary rate 100 V/s; delta = successor - predecessor, mV)
| corner | VPOR-up old (V) | new (V) | delta (mV) | VPOR-down old (V) | new (V) | delta (mV) | hysteresis old (mV) | new (mV) | delta (mV) | guard old | new | status old | new |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c | 2.6990 | 2.6990 | +0.00 | 2.5484 | 2.5484 | +0.00 | 150.7 | 150.7 | +0.00 | consistent | consistent | OK | OK |
| tt_27c | 2.6949 | 2.6949 | +0.00 | 2.5454 | 2.5454 | +0.00 | 149.5 | 149.5 | +0.00 | consistent | consistent | OK | OK |
| tt_125c | 2.6855 | 2.6855 | +0.00 | 2.5450 | 2.5450 | +0.00 | 140.5 | 140.5 | +0.00 | consistent | consistent | OK | OK |
| ss_-40c | 2.7010 | 2.7010 | +0.00 | 2.5496 | 2.5496 | +0.00 | 151.5 | 151.5 | +0.00 | consistent | consistent | OK | OK |
| ss_27c | 2.6970 | 2.6970 | +0.00 | 2.5466 | 2.5466 | +0.00 | 150.3 | 150.3 | +0.00 | consistent | consistent | OK | OK |
| ss_125c | 2.6890 | 2.6890 | +0.00 | 2.5450 | 2.5450 | +0.00 | 144.1 | 144.1 | +0.00 | consistent | consistent | OK | OK |
| ff_-40c | 2.6970 | 2.6970 | +0.00 | 2.5476 | 2.5476 | +0.00 | 149.5 | 149.5 | +0.00 | consistent | consistent | OK | OK |
| ff_27c | 2.6912 | 2.6912 | +0.00 | 2.5438 | 2.5438 | +0.00 | 147.3 | 147.3 | +0.00 | consistent | consistent | OK | OK |
| ff_125c | 2.6830 | 2.6830 | +0.00 | 2.5437 | 2.5437 | +0.00 | 139.3 | 139.3 | +0.00 | consistent | consistent | OK | OK |
| sf_-40c | 2.6970 | 2.6970 | +0.00 | 2.5476 | 2.5476 | +0.00 | 149.4 | 149.4 | -0.00 | consistent | consistent | OK | OK |
| sf_27c | 2.6930 | 2.6930 | +0.00 | 2.5450 | 2.5450 | +0.00 | 148.1 | 148.1 | +0.00 | consistent | consistent | OK | OK |
| sf_125c | 2.6850 | 2.6850 | +0.00 | 2.5470 | 2.5470 | +0.00 | 138.0 | 138.0 | +0.00 | consistent | consistent | OK | OK |
| fs_-40c | 2.6990 | 2.6990 | +0.00 | 2.5490 | 2.5490 | +0.00 | 150.0 | 150.0 | +0.00 | consistent | consistent | OK | OK |
| fs_27c | 2.6950 | 2.6950 | +0.00 | 2.5455 | 2.5455 | +0.00 | 149.5 | 149.5 | +0.00 | consistent | consistent | OK | OK |
| fs_125c | 2.6872 | 2.6872 | +0.00 | 2.5426 | 2.5426 | +0.00 | 144.6 | 144.6 | +0.00 | consistent | consistent | OK | OK |

### Deltas, verdicts and tolerance
- **Largest absolute delta** (over the corner-and-rate points with a value in both records): VPOR-up 0.00 mV at ff_-40c (100 V/s), VPOR-down 0.00 mV at sf_-40c (100 V/s), hysteresis 0.00 mV at sf_-40c (100 V/s).
- **Status changes**: none -- every corner carries the predecessor's status.
- **Half-rate guard grade changes**: none.
- **Against the campaign's stated tolerance** (10 mV, the half-rate guard's -- the one tolerance this campaign states, quoted here as the reference scale of the cross-PDK delta, not a ratified VPOR window): **none** -- no (corner, rate) point's old-to-new delta of VPOR-up, VPOR-down or hysteresis, at either swept rate, exceeds it.

### Binding corners and low-rail margin, old / new
Clean, rate-consistent corners: 15 of 15 (predecessor) -> 15 of 15 (successor).

| metric | min old | min new | delta (mV) | min corner old -> new | max old | max new | delta (mV) | max corner old -> new |
|---|---|---|---|---|---|---|---|---|
| VPOR-up V | 2.6830 | 2.6830 | +0.00 | ff_125c -> ff_125c | 2.7010 | 2.7010 | +0.00 | ss_-40c -> ss_-40c |
| VPOR-down V | 2.5426 | 2.5426 | +0.00 | fs_125c -> fs_125c | 2.5496 | 2.5496 | +0.00 | ss_-40c -> ss_-40c |
| hysteresis mV | 138.0 | 138.0 | +0.00 | sf_125c -> sf_125c | 151.5 | 151.5 | +0.00 | ss_-40c -> ss_-40c |

Margin vs the DR-001 low rail (2.97 V): +269 mV (ss_-40c) -> +269 mV (ss_-40c), delta +0 mV; the sign is unchanged.

## Absent coverage (stated, not hidden)
- The passive-skew (ll/hh) axis is covered only as a separately-recorded supplement on tt MOS (ll/hh x 3 temperatures); combined MOS-corner x resistor-skew points (e.g. ss MOS with res_high) are NOT run -- sky130.lib.spice has no such combined section and no multi-section bundle was built for this campaign.
- Mismatch Monte Carlo is run only as the `--axis mc` supplement: the real-bias-core variant, tt/ss sections, -40/27/125 C, at the 100 V/s primary rate, N = 20 per corner (see the monte_carlo block). NOT sampled by it: the ideal-bias variant, the ff/sf/fs sections, the ll/hh passive-skew axis, global process MC, and mismatch on the post-layout extracted netlist. The corner-matrix numbers remain corner values of the nominal drawn circuit.
- Sweep rates other than 100 V/s (and its 50 V/s guard) are not simulated; supply-ramp-rate sensitivity of the assembled block is covered by sim/supply-ramp-top.
- The ideal-bias variant uses a constant 1 uA IBIAS and a 1.25 V VREF at every corner; real bias_core spread is only shown by the separately-reported real-bias-core variant.
- Post-layout scope: only por_comparator is extracted (lumped RC star per net, vertical-overlap coupling only, no lateral coupling, no distributed RC); the MOS models are rewritten 01v8 -> g5v0d10v5 because the layout lacks the hvi marker; bias_core and the testbench stimulus are schematic-level.

## Links
- archived_netlist: `sim/por-comparator-thresholds/netlist-snapshots/20261010-011227-e2e3fff-ideal-bias-postlayout/`
- artifact_manifest: `manifests/artifacts/por-comparator-thresholds-20261220-034656-7b2b7090-ideal-bias-postlayout.manifest.json`
- artifact_summary: `manifests/artifacts/por-comparator-thresholds-20261220-034656-7b2b7090-ideal-bias-postlayout.summary.md`
- driver: `sim/por-comparator-thresholds/run_thresholds_campaign.py`
- extractor: `sim/por-comparator-thresholds/threshold_extractor.py`
- json: `sim/por-comparator-thresholds/records/20261220-034656-7b2b7090-ideal-bias-postlayout.json`
- manifest: `sim/por-comparator-thresholds/experiment.json`
- netlist_snapshots: `sim/por-comparator-thresholds/netlist-snapshots/20261220-034656-7b2b7090-ideal-bias-postlayout/`
- record: `sim/por-comparator-thresholds/records/20261220-034656-7b2b7090-ideal-bias-postlayout.md`
- testbench: `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds.sch`
- **Timestamp / author**: 2026-12-20T03:46:56Z, loom-fleet-dispatch
- **Supersedes**: 20261010-011227-e2e3fff-ideal-bias-postlayout

Written by `sim/por-comparator-thresholds/run_thresholds_campaign.py`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
