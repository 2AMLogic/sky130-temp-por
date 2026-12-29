# Record 20261221-225231-999676dc-real-bias-core-mismatch-mc

- **Record ID**: 20261221-225231-999676dc-real-bias-core-mismatch-mc
- **Experiment**: `por-comparator-thresholds` — por_comparator VPOR-up / VPOR-down / hysteresis over process x temperature (quasi-static VDD sweep)
- **Claim**: Issue #102 -- NOT a spec claim. Evidence for DR-003 rows 4/5 ([TBD-2] VPOR-up/VPOR-down, [TBD-3] hysteresis): records, for the unchanged design/por_comparator.sch, the VDD at which POR_RAW changes state on a quasi-static constant-dVDD/dt UP sweep (VPOR-up) and DOWN sweep (VPOR-down), their difference (hysteresis), and the margin of VPOR-up against the DR-001 2.97 V low rail, across {tt, ss, ff, sf, fs} x {-40, 27, 125 C}. Each primary sweep rate is paired with a half-rate quasi-staticity guard. A mismatch Monte Carlo supplement (run --axis mc, issue #348) adds per-corner mismatch distributions for the real-bias-core variant on tt/ss/ff/sf/fs (run override); see the monte_carlo block. Numbers are PROPOSALS for a follow-on DR-003 amendment; spec/ is not edited and nothing here relaxes the ratified spec.
- **Variant**: `real-bias-core` -- SECOND, separately-reported variant: the real design/bias_core drives IBIAS, VREF and BIAS_OK.
- **Bias treatment**: REAL bias_core (design/netlist/bias_core.spice) on the same VDD supplies IBIAS, VREF and BIAS_OK, so the actual VREF(P,T,VDD) and delivered IBIAS move the edges. Never mixed with the ideal-bias table; shows how far the real reference dependence displaces the thresholds.
- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches sim/pdk.json pin); models `$PDK_ROOT/sky130A/libs.tech/combined/sky130.lib.spice (fleet: models.pdk=sky130A, models.lib=libs.tech/combined/sky130.lib.spice)`
- **Tools**: ngspice-47 : Circuit level simulation program (host; the grid ran on the fleet); XSCHEM V3.4.7; Linux 7.0.0-1018-aws x86_64
- **Repo state**: `999676dc` on `feature/issue-749` (clean working tree)
- **Fleet runner**: klt `0.10.0` / `ngspice-47` (client klt `klt 0.10.11.dev33+gcaa7195755de`); client/runner klt skew accepted with batch.runner_version_check=warn; the runner ignores options.ngspice_init so a netlist-carried `set ng_nomodcheck` is used
- **Corner axis**: `mc` (mismatch Monte Carlo supplement, issue #348) -- one request per (process, temperature), process sections `tt_mm, ss_mm, ff_mm, sf_mm, fs_mm` (local mismatch only, never MC_PR_SWITCH global process MC), temperature -40 C, 27 C, 125 C; VDD is the swept variable (0 -> 3.63 V -> 0), no separate supply axis, at the primary 100 V/s only.
- **Statistical convention**: Per corner: mean and sample sigma (Bessel, n-1) of VPOR-up, VPOR-down and hysteresis over the valid Monte Carlo samples; hysteresis is computed PER SAMPLE (VPOR-up - VPOR-down of ONE realisation), never combined from the two marginal sigmas (comparator offset moves both edges of one realisation in the same direction, so the marginal combination overstates the hysteresis spread). The statistical resolution of a corner's sigma is stated as 1/sqrt(2(N_valid - 1)) of its valid N (16.2% at N = 20). Samples graded no_transition, multiple_transitions, unresolved or wrong_direction are excluded AND counted, never silently dropped; an all-invalid corner renders a three-state NO-RESULT, never sigma = 0. NOT sampled: global process Monte Carlo (MC_PR_SWITCH), the 50 V/s half-rate guard (the MC points are unguarded), the ideal-bias variant, the ll/hh passive-skew axis, and post-layout parasitics. Temperatures draw INDEPENDENT realisation sets (one transient per temperature, one realisation set per request), so per-corner statistics are valid and NO per-sample temperature-drift or temperature-correlation claim is made.
- **Transient startup**: `.tran ... uic` (all-zero initial state; the DC operating point at VDD=0 is skipped, issue #474)

## Request sizing and seeds (why this grid cannot be bigger)
- One klt sim request per (process, temperature) = 15 requests, N = 20 mismatch samples each, at the primary 100 V/s rate. Sizing arithmetic: the measured worst-corner cost of the real-bias-core 100 V/s grid is 142 s (corners/20261009-054331-79eebd4-real-bias-core/r100/klt-report.json, per-corner runtime_s; the 15-corner request summed to 1924 s), so one request is 20 x 142 s = 2840 s of serial fleet wall clock, 21% under the fleet's 3600 s per-job ceiling; N = 24 would sit at 3408 s inside the same ceiling and N = 20 is the recorded choice with the larger headroom (the sigma resolution at N = 20 is 16.2%). Folding the three temperatures into one request would be 60 x 142 s = 8520 s -> batch_job_timeout, the exact failure sim/temp-core-accuracy-mc recorded for its first 3000-unit requests. [Run override: sections tt/ss/ff/sf/fs, base seed 20270101; the manifest default is tt/ss, base seed 20261114.] [Run override: N = 1000 mismatch samples per request; the manifest default is N = 20. One request holds all N draws of its corner: the fleet worker runs the samples on its local-parallel pool, so the serial bound the default sizing quotes does not apply (issue #749).]
- Seed offsets: Seed for request k = seed + k, k = 1..15 in (process, temperature) order: tt/-40C -> 20270102, tt/27C -> 20270103, tt/125C -> 20270104, ss/-40C -> 20270105, ss/27C -> 20270106, ss/125C -> 20270107, ff/-40C -> 20270108, ff/27C -> 20270109, ff/125C -> 20270110, sf/-40C -> 20270111, sf/27C -> 20270112, sf/125C -> 20270113, fs/-40C -> 20270114, fs/27C -> 20270115, fs/125C -> 20270116. klt derives each sample's seed from the corner index (0 inside every one-corner request here), so a shared base seed across the 15 requests would re-draw the SAME realisations in each; the distinct offsets keep the 15 realisation sets independent. Each sample's own derived seed is recorded per sample in the record. [Run override: sections tt/ss/ff/sf/fs, base seed 20270101; the manifest default is tt/ss, base seed 20261114.] [Run override: N = 1000 mismatch samples per request; the manifest default is N = 20. One request holds all N draws of its corner: the fleet worker runs the samples on its local-parallel pool, so the serial bound the default sizing quotes does not apply (issue #749).]

## Fleet submissions (one request per (process, temperature))
| request | N | seed (base + offset) | outcome | job id | runner klt | state | submitted at commit | earlier attempts (refused / not established) |
|---|---|---|---|---|---|---|---|---|
| tt/-40C | 1000 | 20270102 (20270101 + 1) | pass | klt-sim-9f773072e0a0 | 0.10.0 | done | d04a241a (DIRTY) | 0 / 2 |
| tt/27C | 1000 | 20270103 (20270101 + 2) | pass | klt-sim-78b1a01ea82b | 0.10.0 | done | f8c58301 (clean) | 0 / 0 |
| tt/125C | 1000 | 20270104 (20270101 + 3) | pass | klt-sim-95800a6f555c | 0.10.0 | done | f8c58301 (clean) | 0 / 0 |
| ss/-40C | 1000 | 20270105 (20270101 + 4) | pass | klt-sim-c9b43e2be736 | 0.10.0 | done | f8c58301 (clean) | 0 / 0 |
| ss/27C | 1000 | 20270106 (20270101 + 5) | pass | klt-sim-28665c26487e | 0.10.0 | done | d04a241a (clean) | 0 / 1 |
| ss/125C | 1000 | 20270107 (20270101 + 6) | pass | klt-sim-47dae72f01ed | 0.10.0 | done | f8c58301 (clean) | 0 / 0 |
| ff/-40C | 1000 | 20270108 (20270101 + 7) | pass | klt-sim-ee4cee255a9a | 0.10.0 | done | d04a241a (clean) | 0 / 1 |
| ff/27C | 1000 | 20270109 (20270101 + 8) | pass | klt-sim-b9bf611543f6 | 0.10.0 | done | d04a241a (DIRTY) | 0 / 2 |
| ff/125C | 1000 | 20270110 (20270101 + 9) | pass | klt-sim-3a3f3d2b3abd | 0.10.0 | done | d04a241a (clean) | 0 / 1 |
| sf/-40C | 1000 | 20270111 (20270101 + 10) | pass | klt-sim-251e4600ace2 | 0.10.0 | done | d04a241a (clean) | 0 / 1 |
| sf/27C | 1000 | 20270112 (20270101 + 11) | pass | klt-sim-37e628937f69 | 0.10.0 | done | f8c58301 (clean) | 0 / 0 |
| sf/125C | 1000 | 20270113 (20270101 + 12) | pass | klt-sim-ba1f3ec387dd | 0.10.0 | done | f8c58301 (clean) | 0 / 0 |
| fs/-40C | 1000 | 20270114 (20270101 + 13) | pass | klt-sim-a9f7ae0b38e3 | 0.10.0 | done | d04a241a (clean) | 0 / 1 |
| fs/27C | 1000 | 20270115 (20270101 + 14) | pass | klt-sim-a5d871be2082 | 0.10.0 | done | 03db4b80 (clean) | 0 / 2 |
| fs/125C | 1000 | 20270116 (20270101 + 15) | pass | klt-sim-368b5b4287e4 | 0.10.0 | done | d04a241a (clean) | 0 / 1 |

## Per-corner mismatch distributions (N = 1000 samples per corner, Bessel (n-1) sigmas)
Hysteresis is per sample (VPOR-up - VPOR-down of ONE realisation). `resolution` is the statistical resolution of that corner's sigma, 1/sqrt(2(N-1)) of its valid N -- the number a future amendment must quote with any sigma from this table.
| corner | N valid/N run | VPOR-up mean ± sigma (V) | VPOR-down mean ± sigma (V) | hysteresis mean ± sigma (mV) | sigma resolution | excluded (of N) |
|---|---|---|---|---|---|---|
| tt/-40C | 1000/1000 | 2.7055 ± 0.1184 | 2.5496 ± 0.1123 | 155.9 ± 6.2 | 2.2% | 0 (unconditional) |
| tt/27C | 1000/1000 | 2.7100 ± 0.1193 | 2.5547 ± 0.1132 | 155.3 ± 6.2 | 2.2% | 0 (unconditional) |
| tt/125C | 1000/1000 | 2.7054 ± 0.1204 | 2.5551 ± 0.1148 | 150.3 ± 5.7 | 2.2% | 0 (unconditional) |
| ss/-40C | 1000/1000 | 2.7026 ± 0.1219 | 2.5467 ± 0.1157 | 155.9 ± 6.4 | 2.2% | 0 (unconditional) |
| ss/27C | 1000/1000 | 2.7132 ± 0.1220 | 2.5574 ± 0.1157 | 155.8 ± 6.4 | 2.2% | 0 (unconditional) |
| ss/125C | 1000/1000 | 2.7081 ± 0.1227 | 2.5556 ± 0.1168 | 152.5 ± 6.0 | 2.2% | 0 (unconditional) |
| ff/-40C | 1000/1000 | 2.6989 ± 0.1198 | 2.5435 ± 0.1137 | 155.4 ± 6.2 | 2.2% | 0 (unconditional) |
| ff/27C | 1000/1000 | 2.7025 ± 0.1250 | 2.5481 ± 0.1187 | 154.4 ± 6.3 | 2.2% | 0 (unconditional) |
| ff/125C | 1000/1000 | 2.6976 ± 0.1229 | 2.5505 ± 0.1173 | 147.1 ± 5.7 | 2.2% | 0 (unconditional) |
| sf/-40C | 1000/1000 | 2.6971 ± 0.1208 | 2.5417 ± 0.1147 | 155.4 ± 6.2 | 2.2% | 0 (unconditional) |
| sf/27C | 1000/1000 | 2.7038 ± 0.1200 | 2.5495 ± 0.1140 | 154.3 ± 6.0 | 2.2% | 0 (unconditional) |
| sf/125C | 1000/1000 | 2.7001 ± 0.1233 | 2.5544 ± 0.1178 | 145.7 ± 5.6 | 2.2% | 0 (unconditional) |
| fs/-40C | 1000/1000 | 2.7091 ± 0.1210 | 2.5529 ± 0.1148 | 156.2 ± 6.3 | 2.2% | 0 (unconditional) |
| fs/27C | 1000/1000 | 2.7168 ± 0.1213 | 2.5608 ± 0.1151 | 155.9 ± 6.3 | 2.2% | 0 (unconditional) |
| fs/125C | 1000/1000 | 2.7092 ± 0.1186 | 2.5565 ± 0.1129 | 152.7 ± 5.8 | 2.2% | 0 (unconditional) |

`unconditional` in the last column marks corners where **every** run sample carried both edges (0 exclusions): the mean/sigma of that corner are over ALL N run samples, not a releasing subset (issue #455 acceptance: unconditional sigmas, stated as such rather than inferred from the N valid/N run column).

## Draw accounting (planned against returned, per corner)

requested = planned N (run.json, fixed before submission); returned = samples in the fleet's report; measured = a clean rising and falling edge (numeric VPOR-up); failed_release = no_transition (reset never released); excluded_other = any other exclusion; missing = requested - returned. Excluded draws are failures to the yield grading, never dropped; missing draws are disclosed, never imputed.

**nominal population**:

| corner | requested | returned | measured | failed-release | excluded (other) | missing |
|---|---|---|---|---|---|---|
| tt/-40C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| tt/27C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| tt/125C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| ss/-40C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| ss/27C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| ss/125C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| ff/-40C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| ff/27C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| ff/125C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| sf/-40C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| sf/27C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| sf/125C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| fs/-40C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| fs/27C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| fs/125C | 1000 | 1000 | 1000 | 0 | 0 | 0 |
| **all corners** | **15000** | **15000** | **15000** | **0** | **0** | **0** |

**known-bad control population** (mismatch_scale 2.5 x nominal sigma, base seed 20271101):

| corner | requested | returned | measured | failed-release | excluded (other) | missing |
|---|---|---|---|---|---|---|
| tt/-40C | 200 | 200 | 197 | 1 | 2 | 0 |
| tt/27C | 200 | 200 | 197 | 2 | 1 | 0 |
| tt/125C | 200 | 200 | 199 | 1 | 0 | 0 |
| ss/-40C | 200 | 200 | 194 | 1 | 5 | 0 |
| ss/27C | 200 | 200 | 196 | 3 | 1 | 0 |
| ss/125C | 200 | 200 | 199 | 1 | 0 | 0 |
| ff/-40C | 200 | 200 | 191 | 3 | 6 | 0 |
| ff/27C | 200 | 200 | 199 | 1 | 0 | 0 |
| ff/125C | 200 | 200 | 200 | 0 | 0 | 0 |
| sf/-40C | 200 | 200 | 194 | 1 | 5 | 0 |
| sf/27C | 200 | 200 | 200 | 0 | 0 | 0 |
| sf/125C | 200 | 200 | 198 | 2 | 0 | 0 |
| fs/-40C | 200 | 200 | 196 | 0 | 4 | 0 |
| fs/27C | 200 | 200 | 198 | 1 | 1 | 0 |
| fs/125C | 200 | 200 | 200 | 0 | 0 | 0 |
| **all corners** | **3000** | **3000** | **2958** | **17** | **25** | **0** |

## Negative control: the known-bad comparator (issue #749)
- **What it is**: negative control (issue #749): a known-bad variant of the SAME real-bias comparator, stimulus, corners and extraction path.
- **The one deliberate difference**: `monte_carlo.mismatch_scale = 2.5` -- mc_mm_switch (sky130 local-mismatch switch; klt writes it after the .lib in every sample's deck, so it wins over the section's own value of 1). Every other field of the request (testbench deck, DUT, stimulus, rate, `uic`, section, temperature, `vary`) is the nominal request's.
- **Expected direction**: lower yield against the same 2.97 V reference: a wider VPOR-up spread puts more draws over the reference and more realisations fail to release at all.
- **Seeds**: base seed 20271101 (request k = seed + k), independent of the nominal population's (base seed 20270101); N = 200 per corner.
- **Kept separate**: the control's draws are never pooled into the nominal populations; `klt yield` grades them as each measurement's `negative_control` against the same 2.97 V reference (see the yield report that cites this record).
- **Detection is the report's verdict, not this record's**: `detected` needs the control's empirical yield lower than the nominal's with non-overlapping Clopper-Pearson intervals; an undetected control is kept as such.

| corner | N valid/N run | VPOR-up mean ± sigma (V) | draws over 2.97 V (valid draws) | job id | runner klt | outcome |
|---|---|---|---|---|---|---|
| tt/-40C | 197/200 | 2.7205 ± 0.3004 | 41 | klt-sim-e9e0e54d65f1 | 0.10.0 | pass |
| tt/27C | 197/200 | 2.7049 ± 0.2854 | 39 | klt-sim-18ab9d137e96 | 0.10.0 | pass |
| tt/125C | 199/200 | 2.6885 ± 0.3031 | 40 | klt-sim-a3bb75622ed8 | 0.10.0 | pass |
| ss/-40C | 194/200 | 2.7158 ± 0.2907 | 38 | klt-sim-f28f38a2405c | 0.10.0 | pass |
| ss/27C | 196/200 | 2.7305 ± 0.3005 | 46 | klt-sim-8f06636b24df | 0.10.0 | pass |
| ss/125C | 199/200 | 2.7325 ± 0.2893 | 42 | klt-sim-80ab033b203d | 0.10.0 | pass |
| ff/-40C | 191/200 | 2.7149 ± 0.2923 | 45 | klt-sim-66eedde5183a | 0.10.0 | pass |
| ff/27C | 199/200 | 2.7239 ± 0.3002 | 44 | klt-sim-bccb489c91fb | 0.10.0 | pass |
| ff/125C | 200/200 | 2.7048 ± 0.2951 | 39 | klt-sim-e6b1490bed16 | 0.10.0 | pass |
| sf/-40C | 194/200 | 2.6942 ± 0.2964 | 34 | klt-sim-1d3432ca123e | 0.10.0 | pass |
| sf/27C | 200/200 | 2.6815 ± 0.2631 | 28 | klt-sim-126ba2dd07c8 | 0.10.0 | pass |
| sf/125C | 198/200 | 2.7470 ± 0.3119 | 51 | klt-sim-a8a89698aede | 0.10.0 | pass |
| fs/-40C | 196/200 | 2.7175 ± 0.2957 | 33 | klt-sim-1299dd3fcc44 | 0.10.0 | pass |
| fs/27C | 198/200 | 2.7224 ± 0.3182 | 46 | klt-sim-fd7057b89685 | 0.10.0 | pass |
| fs/125C | 200/200 | 2.7209 ± 0.3098 | 40 | klt-sim-f89db6bdd6d3 | 0.10.0 | pass |

The nominal VPOR-up distribution of the same corners is in the table above; the reference is the DR-004 section 2b provisional 2.97 V low rail (proposed, not ratified). The count of control draws over it is stated here for reading; the graded comparison, with both intervals, is in the yield report.

- **Per-sample storage**: compact (issue #749): a valid draw keeps its seeds, status and the three extracted edges; the enable/clamp-path diagnostics are kept for every excluded draw; a per-sample log and a change-triggered trace are staged for every excluded draw and for the first 20 valid draws of each corner. The klt report of each request (every draw's own seeds and status) is staged in full beside them, and each corner's samples.csv lists every draw.

## Statistical disclosures (stated, not hidden)
- **NOT a spec claim.** This record supplies a distribution as evidence; it proposes no threshold. `spec/` is untouched and DR-004 is not edited.
- **Independent realisation sets per temperature**: each temperature is its own transient run and its own request, so temperatures draw independent mismatch realisations. Per-corner statistics are valid; this record makes NO per-sample temperature-drift or temperature-correlation claim.
- **Unguarded points**: the MC grid runs the primary 100 V/s rate only, WITHOUT the half-rate quasi-staticity guard. That guard is what makes the corner-matrix results quasi-static evidence; the MC points inherit the rate choice the nominal campaign established 15/15 at every corner and are disclosed as unguarded.
- **Not sampled**: global process Monte Carlo (MC_PR_SWITCH), the 50 V/s half-rate guard, the ideal-bias variant, the ll/hh passive-skew axis, and post-layout parasitics.

## Margin context (evidence toward a possible future amendment; no proposal)
DR-004's margin `2.97 V - max(VPOR-up)` = +257 mV (real-bias-core, ss, 27 C) is a CORNER number with no sigma attached; the distributions below put a mismatch spread beside it. This is evidence toward a possible future amendment of that recommendation. It is NOT a spec claim: no threshold is proposed or ratified here, `spec/` is untouched and DR-004 is not edited.
Beside it: the ss/27 C mismatch distribution of VPOR-up is 2.7132 ± 0.1220 V over N = 1000 (sigma resolution 2.2%). No number here amends or replaces DR-004's corner margin.

## Absent coverage (stated, not hidden)
- The passive-skew (ll/hh) axis is covered only as a separately-recorded supplement on tt MOS (ll/hh x 3 temperatures); combined MOS-corner x resistor-skew points (e.g. ss MOS with res_high) are NOT run -- sky130.lib.spice has no such combined section and no multi-section bundle was built for this campaign.
- Mismatch Monte Carlo is run only as the `--axis mc` supplement: the real-bias-core variant, tt/ss/ff/sf/fs sections, -40/27/125 C, at the 100 V/s primary rate, N = 20 per corner (see the monte_carlo block). NOT sampled by it: the ideal-bias variant, the ll/hh passive-skew axis, global process MC, and mismatch on the post-layout extracted netlist. The corner-matrix numbers remain corner values of the nominal drawn circuit.
- Sweep rates other than 100 V/s (and its 50 V/s guard) are not simulated; supply-ramp-rate sensitivity of the assembled block is covered by sim/supply-ramp-top.
- Post-layout parasitics are not included (schematic-level netlist).
- The ideal-bias variant uses a constant 1 uA IBIAS and a 1.25 V VREF at every corner; real bias_core spread is only shown by the separately-reported real-bias-core variant.

## Links
- artifact_manifest: `manifests/artifacts/por-comparator-thresholds-20261221-225231-03db4b80-real-bias-core-mismatch-mc.manifest.json`
- artifact_summary: `manifests/artifacts/por-comparator-thresholds-20261221-225231-03db4b80-real-bias-core-mismatch-mc.summary.md`
- driver: `sim/por-comparator-thresholds/run_thresholds_campaign.py`
- extractor: `sim/por-comparator-thresholds/threshold_extractor.py`
- json: `sim/por-comparator-thresholds/records/20261221-225231-999676dc-real-bias-core-mismatch-mc.json`
- manifest: `sim/por-comparator-thresholds/experiment.json`
- netlist_snapshots: `sim/por-comparator-thresholds/netlist-snapshots/20261221-225231-999676dc-real-bias-core-mismatch-mc/`
- record: `sim/por-comparator-thresholds/records/20261221-225231-999676dc-real-bias-core-mismatch-mc.md`
- testbench: `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds_realbias.sch`
- **Timestamp / author**: 2026-12-21T22:52:31Z, loom-fleet-dispatch
- **Supersedes**: (none)

Written by `sim/por-comparator-thresholds/run_thresholds_campaign.py run --axis mc`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
