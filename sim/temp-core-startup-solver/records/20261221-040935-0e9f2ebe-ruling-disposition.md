# Record 20261221-040935-0e9f2ebe-ruling-disposition

- **Record ID**: 20261221-040935-0e9f2ebe-ruling-disposition
- **Experiment**: `temp-core-startup-solver` -- solver / ramp-rate discrimination of the six temp_core cold-start FAILs (issue #86)
- **Kind**: operator-ruling disposition of record `20261220-105549-45a02052` (issue #688). Nothing ran for this record: no submission, no fleet job, no re-grade, no re-staged artifact. Its 450 corner-grades, their provenance and the six issue-point verdicts are record `20261220-105549-45a02052`'s, carried forward unchanged, and this record adds the operator's disposition of that evidence: ruling `d21-f20` accepts 449 of the 450 and records `en-delayed__trtol7` / `ff_-40c_2.97v` as ungraded (unknown) -- never as a pass.
- **Ruling**: `d21-f20` (rjwalters, 2026-12-21; `/fleet:decide` round `decide-20261221T022858Z`), https://github.com/2AMLogic/sky130-temp-por/issues/688#issuecomment-7900741400:

> Operator ruling (@rjwalters, 2026-12-21, attended `/fleet:decide` round `decide-20261221T022858Z`, `d21-f20`; the operator approved the round's recommendation): accept 449 of 450 corner grades. The `en-delayed__trtol7` / `ff_-40c_2.97v` corner is recorded as ungraded (unknown), never as a pass, with the reproduced engine abort (a non-physical solver branch, 'Timestep too small' at 5.5946 ms) as its evidence. Record the disposition in both record chains.

- **Claim**: NOT a spec claim. The evidence is the sweep record `20261220-105549-45a02052` states -- whether each of the six Overall-FAIL points of `sim/temp-core-startup/` and `sim/temp-core-startup-en-delayed/` (record `ee63b45`, dirty tree) is a solver artifact (non-physical branch landing that moves with integration settings) or a real failure, from the FULL 45-point PVT matrix under five solver/ramp variants for each of the two EN scenarios with the physicality guards (isup > 0, loop nodes inside the rails +1 V) and the unchanged `experiment.json` windows. This record adds no measurement and changes no verdict.
- **Netlist provenance**: the 10 committed decks of `sim/temp-core-startup-solver/netlist-snapshots/20261220-105549-45a02052/` copied byte-for-byte into `sim/temp-core-startup-solver/netlist-snapshots/20261221-040935-0e9f2ebe-ruling-disposition/` (per-deck sha256 in the `.json` twin under `disposition.decks`; the source snapshot's digest, sha256 over its sorted `<sha256>  <name>` lines, is `ed4448ffd0b2a78f33d3b9ebbeb88ee499b523f00d034a3b25987d55b676e11b`); the DUT subcircuits are those the source record states: frozen snapshot `20261010-200708-47b96e5` (the historical circuit revision, held fixed across the PDK re-pin), per-DUT sha256 in the `.json` twin. No deck was netlisted for this record.
- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` -- the stamp every fleet runner behind these grades reported, as record `20261220-105549-45a02052` states it (verdict match over its own 1 job(s), 1 reporting; its reused grades': `match` over 11 job(s) of `20261219-205806-3d78c75b` (match, 9 of 9 reporting), `20261220-061605-7aca1f60` (match, 2 of 2 reporting)). Nothing ran for this record: the pin was not re-resolved on the host that wrote it, and that comparison is of commits only, as the source record says.
- **Tools**: none ran for this record (its own `klt`, `backend` and `run_id` are null). The jobs and engines behind every grade are those of the records that collected them, as `20261220-105549-45a02052` states them: fleet `ngspice-47`, runner klt `0.10.0`, instances `c7i.4xlarge, m6i.4xlarge`; the source's own run was client `klt 0.10.8.dev279+gfb14bda6818d`, backend `batch`, run `20261220-102510-45a02052-trtol7-corner`, at `45a02052` on `feature/issue-688` (2026-12-20T10:55:49Z).
- **Repo state**: `0e9f2ebe` on `feature/issue-688` (working tree clean when this record was written)
- **Coverage**: 10 of 10 (scenario, variant) combos accounted for; 450 corners: 449 graded (357 PASS, 92 FAIL) and 1 ungraded (`en-delayed__trtol7` / `ff_-40c_2.97v`); 0 collected for this record. The measurement is PARTIAL (one corner ungraded), and ruling `d21-f20` accepts the evidence as it stands, with that corner recorded as ungraded (unknown), never as a pass.
- **Corner matrix accounted**: process tt, ss, ff, sf, fs x -40/27/125 C x 2.97/3.30/3.63 V = 45 points per (scenario, variant); every corner is listed with its grade and its collector below
- **Statistical convention**: N/A (corner-matrix check)

## Disposition

- **What the ruling decides.** Ruling `d21-f20` accepts 449 of the 450 corner grades of `20261220-105549-45a02052` and records `en-delayed__trtol7` / `ff_-40c_2.97v` as **ungraded (unknown)**, never as a pass. Its evidence is the reproduced engine abort: the `trtol7` integration of the committed deck lands on a non-physical solver branch and stops with `Timestep too small` at 5.5946 ms, 4.4 ms before tstop.
- **What this record does.** It appends that disposition to this evidence chain as the successor of `20261220-105549-45a02052` (`Supersedes`, below): the superseded record is untouched and remains the evidence for its own run. Every one of the 450 corner-grades below is `20261220-105549-45a02052`'s, at the resolution it holds them, each still marked `reused_from` the record that collected it, and the six issue-point verdicts are its. The only marks added are the ones listed under `disposition.added_marks` in the `.json` twin: the one corner `20261220-105549-45a02052` collected itself now names `20261220-105549-45a02052` as its collector, as every later reuse of a collected grade does.
- **What this record does not do.** It grades nothing. The ungraded corner stays `nonconverged`; it is counted in no pass count, in no failure count and in no issue-point verdict, and `acceptance` stays `partial`. A record that counted it as a pass, a fail or a recovery would contradict the ruling.
- **Why no run can change it.** The corner was re-run alone on the fleet with the frozen historical DUT `20261010-200708-47b96e5`, open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` and the committed `trtol7` deck (job `klt-sim-ff1a3a02f8e4`), and the abort reproduced: the retry ends at 0.0055946 s, the same end time as the first job `klt-sim-99cad360a7b0`, with the diagnostic `timestep_too_small at 0.0055946 s, timestep 1.25e-17 s, node ben#branch; measurement; analysis_aborted`. The ruling resolves the experimental decision on that existing fleet evidence (issue #688's scope: no further re-run of this deck, no solver experiment, and a changed solver configuration does not stand in for `trtol7` evidence).

## The accepted gap: `en-delayed__trtol7` / `ff_-40c_2.97v`

- recorded as: **ungraded (unknown), never as a pass**
- status: `nonconverged`
- reason, as recorded: `ended at 0.005595s < tstop; engine diagnostic: timestep_too_small at 0.0055946 s, timestep 1.25e-17 s, node ben#branch; measurement; analysis_aborted`
- engine diagnostic: `timestep_too_small at 0.0055946 s, timestep 1.25e-17 s, node ben#branch; measurement; analysis_aborted`
- waveform end: 0.0055946 s of the 10 ms transient (435686 rows; smallest timestep 9.97e-17 s at 0.0055946 s); last sample ptat 0.0796082 V, ctat 32674.8 V, na -2485.31 V, nb 4.56587 V, isup 0.00212027 A, bias_ok 2.97 V
- fleet retry, the evidence: `klt-sim-ff1a3a02f8e4` (c7i.4xlarge spot, 322 s, runner klt 0.10.0, ngspice-47)
- first job, same end time: `klt-sim-99cad360a7b0` (record `20261220-061605-7aca1f60`, whose job supplied the combo's other 44 grades)
- committed evidence: record `sim/temp-core-startup-solver/records/20261220-105549-45a02052.md` and `sim/temp-core-startup-solver/records/20261220-105549-45a02052.json`; manifest `manifests/artifacts/temp-core-startup-solver-20261220-105549-45a02052.manifest.json`, summary `manifests/artifacts/temp-core-startup-solver-20261220-105549-45a02052.summary.md` (check with `klt artifact verify manifests/artifacts/temp-core-startup-solver-20261220-105549-45a02052.manifest.json`); the retry's per-point log is the stored object `sim/.work/.stage/temp-core-startup-solver/20261220-105549-45a02052/en-delayed__trtol7/ff_-40c_2.97v.log` (1299 bytes, sha256 `5a759217de153683953116b41c48b9187a53aceab45356f904190a5d8091f293`)

## Accounting of all 450 corners (10 combos)

Every grade is `20261220-105549-45a02052`'s. `PASS` / `FAIL` / `ungraded` are counted from the points themselves; `grades collected by` counts each point's `reused_from`, which names the record that collected it and is never re-attributed by a later carry; the fleet job is the one `20261220-105549-45a02052` states for the combo.

| combo | corners | PASS | FAIL | ungraded | grades collected by (`reused_from`) | fleet job, as `20261220-105549-45a02052` states it |
|---|---:|---:|---:|---:|---|---|
| en-high__base | 45 | 41 | 4 | 0 | `20261219-205806-3d78c75b` (45) | `klt-sim-321a5897d6ad` |
| en-high__trtol7 | 45 | 44 | 1 | 0 | `20261219-205806-3d78c75b` (45) | `klt-sim-f8b1a53c8511` |
| en-high__reltol2e-4 | 45 | 40 | 5 | 0 | `20261219-205806-3d78c75b` (45) | `klt-sim-af7e4c4d5ac9` |
| en-high__ramp1u | 45 | 44 | 1 | 0 | `20261219-205806-3d78c75b` (45) | `klt-sim-b5dc3e59f40c` |
| en-high__ramp2m | 45 | 45 | 0 | 0 | `20261219-205806-3d78c75b` (45) | `klt-sim-ace114706fa4` |
| en-delayed__base | 45 | 39 | 6 | 0 | `20261219-205806-3d78c75b` (45) | `klt-sim-a1559771c0c7` |
| en-delayed__trtol7 | 45 | 1 | 43 | 1 | `20261220-061605-7aca1f60` (44), `20261220-105549-45a02052` (1) | `klt-sim-ff1a3a02f8e4` -- the retry; the combo's other 44 grades are `20261220-061605-7aca1f60`'s, from job `klt-sim-99cad360a7b0` |
| en-delayed__reltol2e-4 | 45 | 20 | 25 | 0 | `20261220-061605-7aca1f60` (45) | `klt-sim-6f096e0a1afb` |
| en-delayed__ramp1u | 45 | 42 | 3 | 0 | `20261219-205806-3d78c75b` (45) | `klt-sim-6cc2d1c8dfc1` |
| en-delayed__ramp2m | 45 | 41 | 4 | 0 | `20261219-205806-3d78c75b` (45) | `klt-sim-6fe456e5c9da` |
| **total** | **450** | **357** | **92** | **1** | `20261219-205806-3d78c75b` (360), `20261220-061605-7aca1f60` (89), `20261220-105549-45a02052` (1) | 10 jobs as `20261220-105549-45a02052` states them |

`en-delayed__trtol7` is 1 PASS / 43 FAIL / 1 ungraded as recorded: the ungraded corner is in no count of `20261220-105549-45a02052`'s but its own.

## Six issue points (carried unchanged from `20261220-105549-45a02052`)

| issue point | verdict in `20261220-105549-45a02052` | verdict here |
|---|---|---|
| `en-high:tt_-40c_3.30v` | NOT-REPRODUCED | NOT-REPRODUCED |
| `en-high:tt_125c_3.30v` | NOT-REPRODUCED | NOT-REPRODUCED |
| `en-high:ff_-40c_3.30v` | NOT-REPRODUCED | NOT-REPRODUCED |
| `en-delayed:tt_27c_3.63v` | SOLVER-ARTIFACT | SOLVER-ARTIFACT |
| `en-delayed:tt_125c_3.63v` | MIXED | MIXED |
| `en-delayed:sf_-40c_2.97v` | SOLVER-ARTIFACT | SOLVER-ARTIFACT |

## Variants (unchanged)

| variant | `.options` | supply ramp time |
|---|---|---|
| `base` | `method=gear trtol=50` | 100 us |
| `trtol7` | `method=gear trtol=7` | 100 us |
| `reltol2e-4` | `method=gear trtol=50 reltol=2e-4` | 100 us |
| `ramp1u` | `method=gear trtol=50` | 1 us |
| `ramp2m` | `method=gear trtol=50` | 2000 us |

## Links

- disposition driver: `sim/temp-core-startup-solver/record_ruling_disposition.py`; json twin `records/20261221-040935-0e9f2ebe-ruling-disposition.json`; decks `netlist-snapshots/20261221-040935-0e9f2ebe-ruling-disposition/`
- source record: `sim/temp-core-startup-solver/records/20261220-105549-45a02052.md`, `sim/temp-core-startup-solver/records/20261220-105549-45a02052.json`; its decks `sim/temp-core-startup-solver/netlist-snapshots/20261220-105549-45a02052/`; its per-point evidence: manifest `manifests/artifacts/temp-core-startup-solver-20261220-105549-45a02052.manifest.json`, summary `manifests/artifacts/temp-core-startup-solver-20261220-105549-45a02052.summary.md`
- ruling `d21-f20`: https://github.com/2AMLogic/sky130-temp-por/issues/688#issuecomment-7900741400
- comparison: `python3 -I sim/temp-core-startup-solver/compare_records.py --predecessor 20261220-105549-45a02052 --successor 20261221-040935-0e9f2ebe-ruling-disposition` (inputs equivalent; no grade change; the six verdicts unchanged)
- nothing was staged for this record, so it has no artifact manifest of its own (`links.artifact_manifest` is null)
- windows are the source record's (copied unchanged from the two `experiment.json` files; no relaxation)

- **Timestamp**: 2026-12-21T04:09:35Z
- **Author**: 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: 20261220-105549-45a02052 -- appends the operator's disposition (`d21-f20`) to that record's evidence; nothing re-run, nothing re-graded: the superseded record is untouched and remains the evidence for its own run, and every grade here is its own, marked `reused_from` per point in the `.json` twin
