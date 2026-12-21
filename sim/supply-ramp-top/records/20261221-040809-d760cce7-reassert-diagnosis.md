# Record 20261221-040809-d760cce7-reassert-diagnosis

- **Record ID**: 20261221-040809-d760cce7-reassert-diagnosis
- **Experiment**: `supply-ramp-top` -- re-assertion diagnosis (issue #142); cites source record `20261220-033253-662609a0`
- **Claim**: Issue #142, re-qualified for #677 -- NOT a spec claim and NOT a ratified ramp envelope (DR-003 Sec8). Diagnoses the RESETn re-assertion recorded in 20261220-033253-662609a0 (as-drawn, the frozen decks of 20261010-015905-fbd6329 replayed under open_pdks f6eeac7) by re-running exactly that PVT/rate point on the source campaign's own frozen deck with solver discriminators and adjacent-rate controls, as single-corner klt sim requests on the Spot batch fleet, graded from full-resolution waveforms with extra internal nodes saved for event ordering. A per-point verdict (solver/nonphysical artifact | physical design-level re-assertion | unresolved) is assigned mechanically by run_reassert_diagnosis.py under the issue's evidence rules. Supersedes the diagnosis of the predecessor campaign (20261010-115058-392ad30-reassert-diagnosis), whose second point (ss, -40 C, 3.63 V, 500 kV/s) did not re-assert in the new campaign and is therefore not in this matrix.
- **Netlist provenance**: archived netlist snapshot `sim/supply-ramp-top/netlist-snapshots/20261220-033253-662609a0/` -- the source campaign record `20261220-033253-662609a0`'s own frozen decks (circuit revision as committed then); each case's deck is that base byte-for-byte plus only the disclosed diagnostic additions (the deck bytes are the campaign's; the pin and the runner toolchain are not asserted to be the only differences); decks under `netlist-snapshots/20261221-040809-d760cce7-reassert-diagnosis/`
- **Spliced decks match the snapshot base**: True (of the 2 case(s) this run re-graded -- the other 11 of the 13 case(s) this record covers are reused from `20261220-133952-d81c4953-reassert-diagnosis`, whose own record states its decks' provenance: 2 deck(s) prepared on disk -- the submitter writes the deck before calling klt, so a prepared deck is not a submission; 2 case(s) with a submission attempt evidenced by a klt result or klt failure; 2 case(s) measured, i.e. with a retrieved waveform)
- **Grades reused**: 11 of the 13 case(s) are the published grades of record `20261220-133952-d81c4953-reassert-diagnosis` (run `20261220-125048-604b257d`, git `d81c4953`; evidence bytes in its artifact manifest `manifests/artifacts/supply-ramp-top-20261220-133952-d81c4953-reassert-diagnosis.manifest.json`), copied verbatim with their job ids, worker PDK stamps and traces; the other 2 case(s) (`B_fs_27c_2p97v_5kVs__reltol1e-4__r5000`, `B_fs_27c_2p97v_5kVs__trtol7__r10000`) were re-graded by this run on decks sha256-identical to that record's (original job(s) `klt-sim-b0ba1f262316`, `klt-sim-7e1549cf3f94`), their requests differing from its archived ones only in `options.waveform_vectors`. The per-point verdicts and the event ordering below are recomputed over all 13 case(s) by the unchanged rules.
- **Waveform export**: `options.waveform_vectors` limited the waveform of 2 of the 13 case(s) (`B_fs_27c_2p97v_5kVs__reltol1e-4__r5000`, `B_fs_27c_2p97v_5kVs__trtol7__r10000`) to its deck's own `.save` set (30 vectors, echoed by the worker), which is every vector the grading reads (30: `ramp_checker.analyze`'s CORE and PHYS_NODES and end values, the stored trace, the first-violation and timeline nodes); the run, its resident saved set and its measurements are unchanged, and the physicality rule sees exactly the nodes it saw in the unfiltered waveforms. The other 11 case(s)' waveforms carried every vector of the plot.
- **PDK**: client-resolved sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches pin: True) -- this is the submitting client's own install, not a worker observation; the fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin); the verdict is recorded as `pdk.fleet_matches_pin`. That comparison is of commits only, so an equal open_pdks commit is not proof that the runner's model library is byte-identical to this host's -- it identifies the open_pdks build, not a hash of the `sky130.lib.spice` the runner loaded, and the only model-library hash a klt report carries (`environment.models_lib_sha256`) is client-scope (`models_lib_sha256_scope: "client"`), taken on the submitting host, so it is not fleet-side evidence about the runner's library; this record has no evidence on the runner's model library itself.
- **Tools**: klt client `klt 0.10.10.dev18+g2522b78a3791`; fleet runner klt `0.10.0`, `ngspice-47`; backend batch (explicit `--backend batch`; `KLT_SIM_BACKEND=batch`)
- **Repo state**: `d760cce7` on `feature/issue-724` (clean working tree); run id `20261221-035216-94868b7c`
- **Statistical convention**: N/A (diagnostic cases, not a distribution claim)
- **Status**: EXPLORATORY. No ratified ramp envelope exists (DR-003 Sec8); nothing here is a spec claim, no gf180 numeric limit is used, `spec/` and circuit geometry are untouched.

## Matrix (all declared cases, none dropped)

| case | role | point | rate (V/s) | variant | outcome | job id | state | graded by |
|---|---|---|---|---|---|---|---|---|
| B_fs_27c_2p97v_5kVs__base__r5000 | exact | B_fs_27c_2p97v_5kVs | 5000 | base | FAIL | klt-sim-e811f7f62c76 | done | reused from `20261220-133952-d81c4953-reassert-diagnosis` |
| B_fs_27c_2p97v_5kVs__trtol7__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | trtol7 | FAIL | klt-sim-50a157e34f91 | done | reused from `20261220-133952-d81c4953-reassert-diagnosis` |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | reltol2e-4 | FAIL | klt-sim-bdd2d5a3cba3 | done | reused from `20261220-133952-d81c4953-reassert-diagnosis` |
| B_fs_27c_2p97v_5kVs__trap__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | trap | FAIL | klt-sim-6d73435312a2 | done | reused from `20261220-133952-d81c4953-reassert-diagnosis` |
| B_fs_27c_2p97v_5kVs__tmax1u__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | tmax1u | PASS | klt-sim-a593c7a3e13a | done | reused from `20261220-133952-d81c4953-reassert-diagnosis` |
| B_fs_27c_2p97v_5kVs__reltol1e-4__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | reltol1e-4 | FAIL | klt-sim-cfe157f04f77 | done | this run |
| B_fs_27c_2p97v_5kVs__reltol2e-4-tmax1u__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | reltol2e-4-tmax1u | PASS | klt-sim-d0d23e212a8e | done | reused from `20261220-133952-d81c4953-reassert-diagnosis` |
| B_fs_27c_2p97v_5kVs__base__r2500 | adjacent-rate | B_fs_27c_2p97v_5kVs | 2500 | base | PASS | klt-sim-20076e725ab8 | done | reused from `20261220-133952-d81c4953-reassert-diagnosis` |
| B_fs_27c_2p97v_5kVs__trtol7__r2500 | adjacent-rate | B_fs_27c_2p97v_5kVs | 2500 | trtol7 | FAIL | klt-sim-9ed3224ecea2 | done | reused from `20261220-133952-d81c4953-reassert-diagnosis` |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r2500 | adjacent-rate | B_fs_27c_2p97v_5kVs | 2500 | reltol2e-4 | FAIL | klt-sim-6cc9778ea509 | done | reused from `20261220-133952-d81c4953-reassert-diagnosis` |
| B_fs_27c_2p97v_5kVs__base__r10000 | adjacent-rate | B_fs_27c_2p97v_5kVs | 10000 | base | PASS | klt-sim-e7b581c021b0 | done | reused from `20261220-133952-d81c4953-reassert-diagnosis` |
| B_fs_27c_2p97v_5kVs__trtol7__r10000 | adjacent-rate | B_fs_27c_2p97v_5kVs | 10000 | trtol7 | FAIL | klt-sim-92b4296e74b5 | done | this run |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r10000 | adjacent-rate | B_fs_27c_2p97v_5kVs | 10000 | reltol2e-4 | PASS | klt-sim-4263bce3e030 | done | reused from `20261220-133952-d81c4953-reassert-diagnosis` |

Variants:

- `base`: Same solver settings as the source campaign (testbench `.options method=gear trtol=50`, tmax 5 us); only extra .save cards for internal nodes are added. Reproduction control for the original case.
- `trtol7`: Trailing `.options method=gear trtol=7` (tighter local-truncation-error acceptance; the #86 discriminator of the same name).
- `reltol2e-4`: Trailing `.options method=gear trtol=50 reltol=2e-4` (tighter relative tolerance; the #86 discriminator of the same name). Also used as an adjacent-rate control (variant use ADDED AFTER the first batch, so that adjacent-rate controls include a physical-branch candidate).
- `trap`: Trailing `.options method=trap trtol=7` (trapezoidal integration instead of gear).
- `tmax1u`: Same options as base but maximum time step 1 us (5x finer than the source campaign).
- `reltol1e-4`: ADDED AFTER the first 18-case batch was inspected (that batch gave only one physical, resolved exact-rate run for point A, too few to judge physical-branch stability): trailing `.options method=gear trtol=50 reltol=1e-4`.
- `reltol2e-4-tmax1u`: ADDED AFTER the first batch (same reason): `reltol2e-4` options combined with maximum time step 1 us.

## Grade provenance (this run's re-grades beside the record it reuses)

- **This run** (`20261221-035216-94868b7c`, git `d760cce7`) re-graded 2 case(s):
  - `B_fs_27c_2p97v_5kVs__reltol1e-4__r5000`: job `klt-sim-cfe157f04f77` (done), deck sha256 `160fd80c7c660c80`... identical to the one `20261220-133952-d81c4953-reassert-diagnosis` froze for it; original job `klt-sim-b0ba1f262316` (ERROR (no waveform retrieved)); request vs that record's archived one: `options.waveform_vectors`: absent -> 30 vectors
  - `B_fs_27c_2p97v_5kVs__trtol7__r10000`: job `klt-sim-92b4296e74b5` (done), deck sha256 `62bdaacb5ac0d470`... identical to the one `20261220-133952-d81c4953-reassert-diagnosis` froze for it; original job `klt-sim-7e1549cf3f94` (ERROR (no waveform retrieved)); request vs that record's archived one: `options.waveform_vectors`: absent -> 30 vectors
- **Reused verbatim** from `20261220-133952-d81c4953-reassert-diagnosis` (run `20261220-125048-604b257d`, git `d81c4953`): 11 case(s), `B_fs_27c_2p97v_5kVs__base__r5000`, `B_fs_27c_2p97v_5kVs__trtol7__r5000`, `B_fs_27c_2p97v_5kVs__reltol2e-4__r5000`, `B_fs_27c_2p97v_5kVs__trap__r5000`, `B_fs_27c_2p97v_5kVs__tmax1u__r5000`, `B_fs_27c_2p97v_5kVs__reltol2e-4-tmax1u__r5000`, `B_fs_27c_2p97v_5kVs__base__r2500`, `B_fs_27c_2p97v_5kVs__trtol7__r2500`, `B_fs_27c_2p97v_5kVs__reltol2e-4__r2500`, `B_fs_27c_2p97v_5kVs__base__r10000`, `B_fs_27c_2p97v_5kVs__reltol2e-4__r10000`; their `.klt-report.json`, `.log` and `.trace.csv.gz` are that record's evidence bytes, under its artifact manifest `manifests/artifacts/supply-ramp-top-20261220-133952-d81c4953-reassert-diagnosis.manifest.json`.

## Per-case grading (full-resolution waveforms)

| case | physical | resolved | n_rel | n_re | t_rel (ms) | POR_RAW rises/falls | IBIAS step (mV) | settled isup (A) | first nonphys. node (t ms) | first isup<0 (ms) | stored trace agrees |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B_fs_27c_2p97v_5kVs__base__r5000 | NONPHYSICAL | yes | 1 | 1 | 3.629 | 2/1 | -328 | -0.00557 | v(xdut.xbias.nb) @ 3.629 | 3.629 | True |
| B_fs_27c_2p97v_5kVs__trtol7__r5000 | NONPHYSICAL | yes | 1 | 0 | 3.633 | 1/0 | -40.9 | -0.00174 | - | 7.342 | True |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r5000 | NONPHYSICAL | yes | 1 | 0 | 3.632 | 1/0 | -40.9 | 0.0019 | v(ctat) @ 3.632 | 3.632 | True |
| B_fs_27c_2p97v_5kVs__trap__r5000 | NONPHYSICAL | yes | 1 | 0 | 3.637 | 1/0 | -41 | -0.00174 | - | 6.683 | True |
| B_fs_27c_2p97v_5kVs__tmax1u__r5000 | ok | yes | 1 | 0 | 3.634 | 1/0 | -40.9 | 1.93e-05 | - | n/a | True |
| B_fs_27c_2p97v_5kVs__reltol1e-4__r5000 | NONPHYSICAL | yes | 1 | 0 | 3.631 | 1/0 | -40.9 | -0.00467 | v(xdut.xtemp.nb) @ 9.245 | 9.245 | True |
| B_fs_27c_2p97v_5kVs__reltol2e-4-tmax1u__r5000 | ok | yes | 1 | 0 | 3.633 | 1/0 | -40.9 | 1.93e-05 | - | n/a | True |
| B_fs_27c_2p97v_5kVs__base__r2500 | ok | yes | 1 | 0 | 4.173 | 1/0 | -40.9 | 1.93e-05 | - | n/a | True |
| B_fs_27c_2p97v_5kVs__trtol7__r2500 | NONPHYSICAL | yes | 1 | 0 | 4.175 | 1/0 | -40.9 | -0.0029 | v(ctat) @ 5.032 | 5.032 | True |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r2500 | NONPHYSICAL | yes | 1 | 0 | 4.176 | 1/0 | -40.9 | -0.00644 | v(xdut.xtemp.nb) @ 4.179 | 4.179 | True |
| B_fs_27c_2p97v_5kVs__base__r10000 | ok | yes | 1 | 0 | 3.356 | 1/0 | -40.9 | 1.93e-05 | - | n/a | True |
| B_fs_27c_2p97v_5kVs__trtol7__r10000 | NONPHYSICAL | yes | 1 | 0 | 3.355 | 1/0 | -40.9 | -0.00259 | v(xdut.xtemp.nb) @ 14.83 | 14.83 | True |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r10000 | ok | yes | 1 | 0 | 3.355 | 1/0 | -40.9 | 1.93e-05 | - | n/a | True |

## Event order around RESETn transitions (measured from the trace)

Each line is a V_MID crossing (0.5 x final supply) of the listed internal node within +-200 us of a RESETn release / re-assert, in time order. Only listed, measured orderings are claimed; any mechanism beyond them is UNVERIFIED.

### B_fs_27c_2p97v_5kVs__base__r5000
- **release** at 3.6289 ms; IBIAS (V) at t{-200,-20,0,+20,+200} us = 0.9076, 0.9076, 1.184, 0.7282, 0.58
  - 3.615 ms  v(xdut.xpor.nd1)  V_MID fall
  - 3.62847 ms  v(xdut.xpor.trip)  V_MID rise
  - 3.62855 ms  v(xdut.xbias.nb)  FIRST out-of-window sample (-797 V)
  - 3.62872 ms  v(xdut.por_raw)  V_MID fall
  - 3.62872 ms  v(xdut.xcmp.n1)  V_MID rise
  - 3.62873 ms  v(xdut.xcmp.cmpo)  V_MID fall
  - 3.62876 ms  v(xdut.xpor.rstb)  V_MID fall
  - 3.62884 ms  v(resetn)  V_MID rise
  - 3.62886 ms  v(resetn)  RELEASE (V_IH rise)
  - 3.63071 ms  v(xdut.xpor.tim)  V_MID fall
  - 3.63074 ms  v(xdut.xpor.pgdg)  V_MID fall
  - 3.63075 ms  v(resetn)  V_MID fall
  - 3.63078 ms  v(xdut.xpor.rstb)  V_MID rise
  - 3.63078 ms  v(xdut.xpor.pgdgb)  V_MID rise
  - 3.63078 ms  v(xdut.xpor.nd1)  V_MID rise
  - 3.63078 ms  v(xdut.xpor.trip)  V_MID fall
  - 3.63095 ms  v(resetn)  RE-ASSERT (V_IL fall)
  - 3.63401 ms  v(xdut.xpor.ndg)  V_MID rise
  - 3.63848 ms  v(xdut.xcmp.cmpo)  V_MID rise
  - 3.6396 ms  v(xdut.xpor.ndg)  V_MID fall
  - 3.6397 ms  v(xdut.xcmp.n1)  V_MID fall
  - 3.63997 ms  v(xdut.por_raw)  V_MID rise
  - 3.64362 ms  v(xdut.xpor.pgdgb)  V_MID fall
  - 3.64375 ms  v(xdut.xpor.pgdg)  V_MID rise
- **reassert** at 3.631 ms; IBIAS (V) at t{-200,-20,0,+20,+200} us = 0.9076, 0.9076, 0.9741, 0.721, 0.5793
  - 3.615 ms  v(xdut.xpor.nd1)  V_MID fall
  - 3.62847 ms  v(xdut.xpor.trip)  V_MID rise
  - 3.62855 ms  v(xdut.xbias.nb)  FIRST out-of-window sample (-797 V)
  - 3.62872 ms  v(xdut.por_raw)  V_MID fall
  - 3.62872 ms  v(xdut.xcmp.n1)  V_MID rise
  - 3.62873 ms  v(xdut.xcmp.cmpo)  V_MID fall
  - 3.62876 ms  v(xdut.xpor.rstb)  V_MID fall
  - 3.62884 ms  v(resetn)  V_MID rise
  - 3.62886 ms  v(resetn)  RELEASE (V_IH rise)
  - 3.63071 ms  v(xdut.xpor.tim)  V_MID fall
  - 3.63074 ms  v(xdut.xpor.pgdg)  V_MID fall
  - 3.63075 ms  v(resetn)  V_MID fall
  - 3.63078 ms  v(xdut.xpor.rstb)  V_MID rise
  - 3.63078 ms  v(xdut.xpor.pgdgb)  V_MID rise
  - 3.63078 ms  v(xdut.xpor.nd1)  V_MID rise
  - 3.63078 ms  v(xdut.xpor.trip)  V_MID fall
  - 3.63095 ms  v(resetn)  RE-ASSERT (V_IL fall)
  - 3.63401 ms  v(xdut.xpor.ndg)  V_MID rise
  - 3.63848 ms  v(xdut.xcmp.cmpo)  V_MID rise
  - 3.6396 ms  v(xdut.xpor.ndg)  V_MID fall
  - 3.6397 ms  v(xdut.xcmp.n1)  V_MID fall
  - 3.63997 ms  v(xdut.por_raw)  V_MID rise
  - 3.64362 ms  v(xdut.xpor.pgdgb)  V_MID fall
  - 3.64375 ms  v(xdut.xpor.pgdg)  V_MID rise
- first out-of-window sample per node: v(xdut.xbias.nb) @ 3.629 ms (-797 V)

### B_fs_27c_2p97v_5kVs__tmax1u__r5000
- **release** at 3.6342 ms; IBIAS (V) at t{-200,-20,0,+20,+200} us = 0.9076, 0.9076, 0.8679, 0.8667, 0.8667
  - 3.61862 ms  v(xdut.xpor.nd1)  V_MID fall
  - 3.63301 ms  v(xdut.xpor.trip)  V_MID rise
  - 3.63313 ms  v(xdut.xpor.rstb)  V_MID fall
  - 3.63377 ms  v(resetn)  V_MID rise
  - 3.63424 ms  v(resetn)  RELEASE (V_IH rise)

## Per-point verdicts

**Disclosure (matrix extension)**: The predecessor matrix (issue #142) was extended post hoc with reltol1e-4, reltol2e-4-tmax1u and the reltol2e-4 adjacent-rate controls; this re-run declares that full 13-case matrix for its point before any result, so nothing here is post hoc. The predecessor's point A (ss, -40 C, 3.63 V, 500 kV/s) is not in this matrix because the source campaign did not re-assert RESETn there: its only transition FAIL at 500 kV/s is fs / 27 C / 3.30 V (no_release within window, nonphysical), so at A there is no re-assertion to diagnose.

### B_fs_27c_2p97v_5kVs: **solver/nonphysical artifact**

re-assertion exhibited only on nonphysical run(s) B_fs_27c_2p97v_5kVs__base__r5000; 2 physical+resolved exact-rate runs (B_fs_27c_2p97v_5kVs__tmax1u__r5000, B_fs_27c_2p97v_5kVs__reltol2e-4-tmax1u__r5000) show one clean release with release-time spread 0.03%; no physical+resolved run in the matrix re-asserts

- `B_fs_27c_2p97v_5kVs__base__r5000`: RESETn V_MID rise at 3.62884 ms (release V_IH at 3.62886 ms); TRIP V_MID rise -0.372 us; first out-of-window sample (v(xdut.xbias.nb), -797 V) -0.287 us; POR_RAW V_MID fall -0.123 us; RE-ASSERT (V_IL fall) +2.11 us (all offsets relative to the release V_MID crossing); IBIAS release step -327.7 mV
- physical-branch exact-rate runs, IBIAS step across the release: tmax1u: -40.93 mV, reltol2e-4-tmax1u: -40.93 mV

Mechanism statement (UNVERIFIED beyond the measured orderings above): the traces show WHEN the out-of-window state appears relative to the release; they do not by themselves prove which element of the RESETn -> temp_core.EN -> IBIAS path is responsible, and no per-device current attribution was done.

Verdict rules (issue #142, applied mechanically by `run_reassert_diagnosis.py`):

- `physical design-level re-assertion`: a re-assertion (or repeated release / runt) on a run that passes both the physicality guard and the resolution guard.
- `solver/nonphysical artifact`: re-assertion appears only on nonphysical run(s); at least two physical+resolved exact-rate runs show one clean release agreeing within 5%; no physical+resolved run in the point's matrix (adjacent rates included) re-asserts.
- `unresolved`: anything else.

## Absent coverage (stated, not hidden)
- Only one PVT point (and its listed solver/rate neighbours) is simulated; this is a focused diagnosis of the source campaign's single re-assertion, not a re-run of the 360-point campaign, and it does not re-grade any other point.
- The orthogonal ll/hh passive-skew axis and mismatch Monte Carlo are not exercised.
- No ratified ramp envelope exists (DR-003 Sec8); adjacent rates are a factor of 2 either side of each target and are exploratory controls only.
- Solver variants change integration settings only; none changes the circuit, and none removes the temp_core startup nonphysical-branch behaviour of #86 by construction, so a 'no physical-branch run exists' outcome is possible and is reported as unresolved.

## Links
- manifest: `sim/supply-ramp-top/experiment.json`
- driver: `sim/supply-ramp-top/run_reassert_diagnosis.py`
- source_record: `sim/supply-ramp-top/records/20261220-033253-662609a0.md`
- netlist_snapshots: `sim/supply-ramp-top/netlist-snapshots/20261221-040809-d760cce7-reassert-diagnosis/`
- archived_netlist: `sim/supply-ramp-top/netlist-snapshots/20261220-033253-662609a0/`
- artifact_manifest: `manifests/artifacts/supply-ramp-top-20261221-040809-d760cce7-reassert-diagnosis.manifest.json`
- artifact_summary: `manifests/artifacts/supply-ramp-top-20261221-040809-d760cce7-reassert-diagnosis.summary.md`
- json: `sim/supply-ramp-top/records/20261221-040809-d760cce7-reassert-diagnosis.json`
- record: `sim/supply-ramp-top/records/20261221-040809-d760cce7-reassert-diagnosis.md`
- reused_record: `sim/supply-ramp-top/records/20261220-133952-d81c4953-reassert-diagnosis.md`
- reused_json: `sim/supply-ramp-top/records/20261220-133952-d81c4953-reassert-diagnosis.json`
- reused_artifact_manifest: `manifests/artifacts/supply-ramp-top-20261220-133952-d81c4953-reassert-diagnosis.manifest.json`
- reused_netlist_snapshots: `sim/supply-ramp-top/netlist-snapshots/20261220-133952-d81c4953-reassert-diagnosis/`
- **Timestamp / author**: 2026-12-21T04:08:09Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: 20261220-133952-d81c4953-reassert-diagnosis

Written by `sim/supply-ramp-top/run_reassert_diagnosis.py`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
