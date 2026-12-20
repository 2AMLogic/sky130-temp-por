# Record 20261220-041658-80b9dc0d-reassert-diagnosis

- **Record ID**: 20261220-041658-80b9dc0d-reassert-diagnosis
- **Experiment**: `supply-ramp-top` -- re-assertion diagnosis (issue #142); cites source record `20261220-033253-662609a0`
- **Claim**: Issue #142, re-qualified for #677 -- NOT a spec claim and NOT a ratified ramp envelope (DR-003 Sec8). Diagnoses the RESETn re-assertion recorded in 20261220-033253-662609a0 (as-drawn, the frozen decks of 20261010-015905-fbd6329 replayed under open_pdks f6eeac7) by re-running exactly that PVT/rate point on the source campaign's own frozen deck with solver discriminators and adjacent-rate controls, as single-corner klt sim requests on the Spot batch fleet, graded from full-resolution waveforms with extra internal nodes saved for event ordering. A per-point verdict (solver/nonphysical artifact | physical design-level re-assertion | unresolved) is assigned mechanically by run_reassert_diagnosis.py under the issue's evidence rules. Supersedes the diagnosis of the predecessor campaign (20261010-115058-392ad30-reassert-diagnosis), whose second point (ss, -40 C, 3.63 V, 500 kV/s) did not re-assert in the new campaign and is therefore not in this matrix.
- **Netlist provenance**: archived netlist snapshot `sim/supply-ramp-top/netlist-snapshots/20261220-033253-662609a0/` -- the source campaign record `20261220-033253-662609a0`'s own frozen decks (circuit revision as committed then); each case's deck is that base byte-for-byte plus only the disclosed diagnostic additions (the deck bytes are the campaign's; the pin and the runner toolchain are not asserted to be the only differences); decks under `netlist-snapshots/20261220-041658-80b9dc0d-reassert-diagnosis/`
- **Spliced decks match the snapshot base**: True (of 13 declared cases: 4 deck(s) prepared on disk -- the submitter writes the deck before calling klt, so a prepared deck is not a submission; 2 case(s) with a submission attempt evidenced by a klt result or klt failure; 0 case(s) measured, i.e. with a retrieved waveform)
- **PDK**: client-resolved sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches pin: True) -- this is the submitting client's own install, not a worker observation; worker PDK: unobserved (no case returned a report from a worker, so no worker stamp was read)
- **Tools**: klt client `klt 0.10.8.dev231+g8dc62a87db67`; fleet runner klt `unknown`, `unknown`; backend batch (explicit `--backend batch`; `KLT_SIM_BACKEND=batch`)
- **Repo state**: `80b9dc0d` on `feature/issue-677` (clean working tree); run id `20261220-034345-defbaa9c`
- **Statistical convention**: N/A (diagnostic cases, not a distribution claim)
- **Status**: EXPLORATORY. No ratified ramp envelope exists (DR-003 Sec8); nothing here is a spec claim, no gf180 numeric limit is used, `spec/` and circuit geometry are untouched.

## Matrix (all declared cases, none dropped)

| case | role | point | rate (V/s) | variant | outcome | job id | state |
|---|---|---|---|---|---|---|---|
| B_fs_27c_2p97v_5kVs__base__r5000 | exact | B_fs_27c_2p97v_5kVs | 5000 | base | NO JSON (klt failed before a report existed): m-a66941c16420 submitting to s3://<bucket>/j | None | None |
| B_fs_27c_2p97v_5kVs__trtol7__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | trtol7 | NO JSON (klt failed before a report existed): m-bb0e07375c52 submitting to s3://<bucket>/j | None | None |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | reltol2e-4 | NOT SUBMITTED / no report | None | None |
| B_fs_27c_2p97v_5kVs__trap__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | trap | NOT SUBMITTED / no report | None | None |
| B_fs_27c_2p97v_5kVs__tmax1u__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | tmax1u | NOT SUBMITTED / no report | None | None |
| B_fs_27c_2p97v_5kVs__reltol1e-4__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | reltol1e-4 | NOT SUBMITTED / no report | None | None |
| B_fs_27c_2p97v_5kVs__reltol2e-4-tmax1u__r5000 | solver | B_fs_27c_2p97v_5kVs | 5000 | reltol2e-4-tmax1u | NOT SUBMITTED / no report | None | None |
| B_fs_27c_2p97v_5kVs__base__r2500 | adjacent-rate | B_fs_27c_2p97v_5kVs | 2500 | base | NOT SUBMITTED / no report | None | None |
| B_fs_27c_2p97v_5kVs__trtol7__r2500 | adjacent-rate | B_fs_27c_2p97v_5kVs | 2500 | trtol7 | NOT SUBMITTED / no report | None | None |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r2500 | adjacent-rate | B_fs_27c_2p97v_5kVs | 2500 | reltol2e-4 | NOT SUBMITTED / no report | None | None |
| B_fs_27c_2p97v_5kVs__base__r10000 | adjacent-rate | B_fs_27c_2p97v_5kVs | 10000 | base | NOT SUBMITTED / no report | None | None |
| B_fs_27c_2p97v_5kVs__trtol7__r10000 | adjacent-rate | B_fs_27c_2p97v_5kVs | 10000 | trtol7 | NOT SUBMITTED / no report | None | None |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r10000 | adjacent-rate | B_fs_27c_2p97v_5kVs | 10000 | reltol2e-4 | NOT SUBMITTED / no report | None | None |

Variants:

- `base`: Same solver settings as the source campaign (testbench `.options method=gear trtol=50`, tmax 5 us); only extra .save cards for internal nodes are added. Reproduction control for the original case.
- `trtol7`: Trailing `.options method=gear trtol=7` (tighter local-truncation-error acceptance; the #86 discriminator of the same name).
- `reltol2e-4`: Trailing `.options method=gear trtol=50 reltol=2e-4` (tighter relative tolerance; the #86 discriminator of the same name). Also used as an adjacent-rate control (variant use ADDED AFTER the first batch, so that adjacent-rate controls include a physical-branch candidate).
- `trap`: Trailing `.options method=trap trtol=7` (trapezoidal integration instead of gear).
- `tmax1u`: Same options as base but maximum time step 1 us (5x finer than the source campaign).
- `reltol1e-4`: ADDED AFTER the first 18-case batch was inspected (that batch gave only one physical, resolved exact-rate run for point A, too few to judge physical-branch stability): trailing `.options method=gear trtol=50 reltol=1e-4`.
- `reltol2e-4-tmax1u`: ADDED AFTER the first batch (same reason): `reltol2e-4` options combined with maximum time step 1 us.

## Per-case grading (full-resolution waveforms)

| case | physical | resolved | n_rel | n_re | t_rel (ms) | POR_RAW rises/falls | IBIAS step (mV) | settled isup (A) | first nonphys. node (t ms) | first isup<0 (ms) | stored trace agrees |
|---|---|---|---|---|---|---|---|---|---|---|---|
| B_fs_27c_2p97v_5kVs__base__r5000 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__trtol7__r5000 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r5000 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__trap__r5000 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__tmax1u__r5000 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__reltol1e-4__r5000 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__reltol2e-4-tmax1u__r5000 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__base__r2500 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__trtol7__r2500 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r2500 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__base__r10000 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__trtol7__r10000 | - | - | - | - | - | - | - | - | - | - | - |
| B_fs_27c_2p97v_5kVs__reltol2e-4__r10000 | - | - | - | - | - | - | - | - | - | - | - |

## Event order around RESETn transitions (measured from the trace)

Each line is a V_MID crossing (0.5 x final supply) of the listed internal node within +-200 us of a RESETn release / re-assert, in time order. Only listed, measured orderings are claimed; any mechanism beyond them is UNVERIFIED.

## Per-point verdicts

**Disclosure (matrix extension)**: The predecessor matrix (issue #142) was extended post hoc with reltol1e-4, reltol2e-4-tmax1u and the reltol2e-4 adjacent-rate controls; this re-run declares that full 13-case matrix for its point before any result, so nothing here is post hoc. The predecessor's point A (ss, -40 C, 3.63 V, 500 kV/s) is not in this matrix because the source campaign did not re-assert RESETn there: its only transition FAIL at 500 kV/s is fs / 27 C / 3.30 V (no_release within window, nonphysical), so at A there is no re-assertion to diagnose.

### B_fs_27c_2p97v_5kVs: **unresolved**

no run in this matrix reproduced the re-assertion (not even the original case), so there is no re-assertion whose disappearance could be shown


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
- netlist_snapshots: `sim/supply-ramp-top/netlist-snapshots/20261220-041658-80b9dc0d-reassert-diagnosis/`
- archived_netlist: `sim/supply-ramp-top/netlist-snapshots/20261220-033253-662609a0/`
- artifact_manifest: none
- artifact_summary: none
- json: `sim/supply-ramp-top/records/20261220-041658-80b9dc0d-reassert-diagnosis.json`
- record: `sim/supply-ramp-top/records/20261220-041658-80b9dc0d-reassert-diagnosis.md`
- **Timestamp / author**: 2026-12-20T04:16:58Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: 20261010-115058-392ad30-reassert-diagnosis

Written by `sim/supply-ramp-top/run_reassert_diagnosis.py`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
