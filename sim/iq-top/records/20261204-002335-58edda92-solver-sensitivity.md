# Record 20261204-002335-58edda92-solver-sensitivity

- **Record ID**: 20261204-002335-58edda92-solver-sensitivity
- **Experiment**: `iq-top` — Solver-sensitivity follow-up of the natural-release iq-total state (45-point grid; fresh baseline, trtol20 joined to E12 controls)
- **Claim**: EVIDENCE ONLY, NOT a spec claim and NOT a proposed ceiling. Issue #608 / DR-006: run baseline, trtol20 over the whole 45-point iq-total grid on the current as-drawn DUT, join by corner ID to the committed E10/E12 controls, and compare physical settled landings under the predeclared 1 % rule; no Iq ceiling is proposed and no ratified row is changed.
- **Netlist provenance**: schematic (`sim/iq-top/testbench/tb_temp_por_iq_total.sch`; DUT `design/netlist/temp_por_top.spice`, sha256 `24adbcf0a0e9907ee159e6d148dcaad5c2c44120d3ab30258799e190020a5c36`)
- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches sim/pdk.json pin); models `libs.tech/combined/sky130.lib.spice (resolved on the runner as /opt/pdk/sky130A/...)`
- **Tools**: ngspice-47 : Circuit level simulation program (host; the grid ran on the fleet); XSCHEM V3.4.7; Linux 7.0.0-1018-aws x86_64
- **Repo state**: `4eb35279` on `feature/issue-608` (clean working tree)
- **Source revision of the first submissions**: `58edda92` on `feature/issue-608` (working tree dirty at submit time: False); record written at `4eb35279` (dirty: False); `capacity_wait_s=600.0` on initial submit. Each deck/request is identified by the sha256 values below.
- **Fleet PDK commit**: The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin); the verdict is recorded as `pdk.fleet_matches_pin`. That comparison is of commits only, so an equal open_pdks commit is not proof that the runner's model library is byte-identical to this host's -- it identifies the open_pdks build, not a hash of the `sky130.lib.spice` the runner loaded, and the only model-library hash a klt report carries (`environment.models_lib_sha256`) is client-scope (`models_lib_sha256_scope: "client"`), taken on the submitting host, so it is not fleet-side evidence about the runner's library; the host pin is f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7.
- **Fleet**: fresh jobs {'baseline': 'klt-sim-746427b92c36', 'trtol20': 'klt-sim-fdd929253774'}; runner klt 0.9.0; fleet ngspice ngspice-47; client klt 0.10.1.dev84+ge2ea3018a6a6; capacity_wait_s=600.0; batch.runner_version_check=warn
- **Control record joined by corner ID**: `20261011-073715-9d8605a-solver-sensitivity` (`sim/iq-top/records/20261011-073715-9d8605a-solver-sensitivity.json`; DUT sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11`; host PDK pin `c6d73a35f524070e85faff4a6a9eef49553ebc2b`; fleet ngspice `ngspice-46`; loaded variants {'e12_baseline': 'baseline', 'e12_trtol7': 'trtol7', 'e12_reltol2e-4': 'reltol2e-4'})
- **Statistical convention**: N/A (corner-matrix measurement)

## Variants (only the testbench `.options` line differs within a campaign)
| variant | source | `.options` | deck sha256 | request sha256 | outcome | job id |
|---|---|---|---|---|---|---|
| e12_baseline | control `20261011-073715-9d8605a-solver-sensitivity` (baseline) | `method=gear trtol=50 (unchanged control)` | `85714bdbfdea78eb7b08c74c632288e9ead07f85167b425be7a69eccfc2f290e` | `aa01f8185f124452c3df8cfd8874ff9d93afea75dae62e8b4257b5eaadf383ae` | pass | klt-sim-d3e4430a7592 |
| e12_trtol7 | control `20261011-073715-9d8605a-solver-sensitivity` (trtol7) | `method=gear trtol=7` | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `aa01f8185f124452c3df8cfd8874ff9d93afea75dae62e8b4257b5eaadf383ae` | whole-grid attempt: error (error/batch_job_timeout: batch job klt-sim-246b817b2933 finished 'timeout' without a usable report: job exceeded 3600s [output recovery: collected report.json is not valid JSON: Expecting value: line ); resubmitted split by MOS corner: {'ff': 'pass', 'fs': 'error', 'sf': 'pass', 'ss': 'error', 'tt': 'error'} | whole-grid klt-sim-246b817b2933; split {'ff': 'klt-sim-1687d2ed1d65', 'fs': 'klt-sim-292ab960efca', 'sf': 'klt-sim-d785000d5d81', 'ss': 'klt-sim-23db5435745e', 'tt': 'klt-sim-542f251938fb'} |
|  |  | e12_trtol7/split-ff (45-point grid split into one request per MOS corner) | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `257c80dc9ae92403e833e753ed75a898c8947744fa51d606fad923ef0a15a560` | | |
|  |  | e12_trtol7/split-fs (45-point grid split into one request per MOS corner) | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `421de82be5c612524411c1f2fc5702eaf94080b7c7efe88230a7b51c03f50875` | | |
|  |  | e12_trtol7/split-sf (45-point grid split into one request per MOS corner) | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `40fb9a9052b581e43439087e1f8fc82c3911b52a8efcc570f3ef2adcf9bcc16a` | | |
|  |  | e12_trtol7/split-ss (45-point grid split into one request per MOS corner) | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `99e8b942ff19add6e77785f1e23a5cacb8db045c7dfd8ab0ae6bbb40a3fbb7d0` | | |
|  |  | e12_trtol7/split-tt (45-point grid split into one request per MOS corner) | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `0ba1bdb632cac0fdd962968a95ce3e6734a960c7ee50fb0fc07c3e141f7b37ab` | | |
| e12_reltol2e-4 | control `20261011-073715-9d8605a-solver-sensitivity` (reltol2e-4) | `method=gear trtol=50 reltol=2e-4` | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `aa01f8185f124452c3df8cfd8874ff9d93afea75dae62e8b4257b5eaadf383ae` | whole-grid attempt: error (error/batch_job_timeout: batch job klt-sim-a8983626ed9d finished 'timeout' without a usable report: job exceeded 3600s [output recovery: collected report.json is not valid JSON: Expecting value: line ); resubmitted split by MOS corner: {'ff': 'pass', 'fs': 'pass', 'sf': 'error', 'ss': 'error', 'tt': 'pass'} | whole-grid klt-sim-a8983626ed9d; split {'ff': 'klt-sim-24ff8e005c2f', 'fs': 'klt-sim-8d3f5e9f5d34', 'sf': 'klt-sim-a36a15b5e39e', 'ss': 'klt-sim-d886dc6f75b0', 'tt': 'klt-sim-b039438495fe'} |
|  |  | e12_reltol2e-4/split-ff (45-point grid split into one request per MOS corner) | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `257c80dc9ae92403e833e753ed75a898c8947744fa51d606fad923ef0a15a560` | | |
|  |  | e12_reltol2e-4/split-fs (45-point grid split into one request per MOS corner) | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `421de82be5c612524411c1f2fc5702eaf94080b7c7efe88230a7b51c03f50875` | | |
|  |  | e12_reltol2e-4/split-sf (45-point grid split into one request per MOS corner) | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `40fb9a9052b581e43439087e1f8fc82c3911b52a8efcc570f3ef2adcf9bcc16a` | | |
|  |  | e12_reltol2e-4/split-ss (45-point grid split into one request per MOS corner) | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `99e8b942ff19add6e77785f1e23a5cacb8db045c7dfd8ab0ae6bbb40a3fbb7d0` | | |
|  |  | e12_reltol2e-4/split-tt (45-point grid split into one request per MOS corner) | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `0ba1bdb632cac0fdd962968a95ce3e6734a960c7ee50fb0fc07c3e141f7b37ab` | | |
| baseline | fleet run `20261203-233657-58edda92`, wait=600s | `method=gear trtol=50 (unchanged control)` | `4cb0225c96f865a6d6032ffdd3d1e203c3450cb2edc7ab0b33012fe9b15cc49b` | `03c4ae3eb90e83dc103d1b9d74416a77dc625e3a94c151553570eaba4a0edf80` | pass | klt-sim-746427b92c36 |
| trtol20 | fleet run `20261203-233657-58edda92`, wait=600s | `method=gear trtol=20` | `bab9627b19335973c44ee4c1e4e3f18d08d6b68175316a978ba3734d24aa8d57` | `03c4ae3eb90e83dc103d1b9d74416a77dc625e3a94c151553570eaba4a0edf80` | pass | klt-sim-fdd929253774 |

Unchanged across variants: DUT, testbench, supply source, analysis card (1u step, 30 ms, tmax 10 us), measurement windows, all settling/physicality thresholds (the `measurement` block above), and the grid grading code (iq_checker.grade on the full-resolution waveform).

## Predeclared comparison criterion (fixed before any result; see `experiment.json` `solver_sensitivity`)
- Two physical (`ok`) settled currents at the same corner AGREE iff |I_a - I_b| / min(I_a, I_b) <= 0.01 (1 %). A corner with >= 2 `ok` landings among the compared solver variants (E12: {baseline, trtol7, reltol2e-4}; issue #608 follow-up joins the fresh baseline and trtol20 runs to those E12 controls by corner ID) AGREES iff the max pairwise relative difference is <= 0.01.
- Rationale: Fixed before any result was seen and independent of observed outcomes: 0.01 is the existing `settling.max_window_to_window_drift`, i.e. the repo's own definition of 'the same settled current' for one run; two solver settings that land on the same physical branch should reproduce a settled current at least as well as one run reproduces itself between adjacent windows. It is a measurement-equivalence band, not a spec limit. The smallest current is never selected and no variant is treated as authoritative.

## Accounting (all 45 points per variant)
| variant | status counts |
|---|---|
| e12_baseline | {'ok': 28, 'non-physical-branch': 17} |
| e12_trtol7 | {'ok': 20, 'nonconverged': 16, 'non-physical-branch': 9} |
| e12_reltol2e-4 | {'ok': 19, 'non-physical-branch': 17, 'unsettled': 3, 'nonconverged': 6} |
| baseline | {'ok': 24, 'non-physical-branch': 21} |
| trtol20 | {'ok': 24, 'non-physical-branch': 19, 'nonconverged': 2} |

- Corners with >= 2 `ok` landings: 34; of those agree within 1%: 34; disagree: none.
- Corners `ok` in all 5 runs: 4.
- Corners whose status differs between runs: 37 (tt_-40c_3.30v, tt_27c_2.97v, tt_27c_3.30v, tt_27c_3.63v, tt_125c_2.97v, tt_125c_3.30v, tt_125c_3.63v, ss_-40c_2.97v, ss_-40c_3.30v, ss_-40c_3.63v, ss_27c_2.97v, ss_27c_3.63v, ss_125c_2.97v, ss_125c_3.30v, ss_125c_3.63v, ff_-40c_2.97v, ff_-40c_3.30v, ff_-40c_3.63v, ff_125c_3.63v, sf_-40c_2.97v, sf_-40c_3.30v, sf_-40c_3.63v, sf_27c_2.97v, sf_27c_3.30v, sf_27c_3.63v, sf_125c_2.97v, sf_125c_3.30v, sf_125c_3.63v, fs_-40c_2.97v, fs_-40c_3.30v, fs_-40c_3.63v, fs_27c_2.97v, fs_27c_3.30v, fs_27c_3.63v, fs_125c_2.97v, fs_125c_3.30v, fs_125c_3.63v).
- Newly failing (`ok` in the original record, not `ok` in some run here): 24; `tt_-40c_3.30v` {'trtol20': 'non-physical-branch'}; `tt_27c_2.97v` {'e12_trtol7': 'nonconverged', 'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `tt_125c_2.97v` {'e12_trtol7': 'nonconverged', 'e12_reltol2e-4': 'unsettled'}; `tt_125c_3.30v` {'e12_trtol7': 'nonconverged'}; `tt_125c_3.63v` {'e12_trtol7': 'nonconverged', 'e12_reltol2e-4': 'unsettled'}; `ss_-40c_2.97v` {'baseline': 'non-physical-branch'}; `ss_125c_2.97v` {'e12_trtol7': 'nonconverged', 'e12_reltol2e-4': 'nonconverged'}; `ss_125c_3.30v` {'e12_trtol7': 'nonconverged', 'e12_reltol2e-4': 'nonconverged'}; `ss_125c_3.63v` {'e12_trtol7': 'nonconverged', 'e12_reltol2e-4': 'nonconverged'}; `ff_-40c_3.30v` {'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `ff_-40c_3.63v` {'e12_reltol2e-4': 'non-physical-branch', 'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `ff_125c_3.63v` {'e12_reltol2e-4': 'non-physical-branch'}; `sf_-40c_3.30v` {'e12_trtol7': 'non-physical-branch'}; `sf_27c_2.97v` {'e12_reltol2e-4': 'non-physical-branch', 'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `sf_27c_3.30v` {'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `sf_27c_3.63v` {'e12_reltol2e-4': 'nonconverged', 'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `sf_125c_2.97v` {'e12_reltol2e-4': 'nonconverged'}; `sf_125c_3.30v` {'e12_reltol2e-4': 'nonconverged'}; `sf_125c_3.63v` {'e12_trtol7': 'non-physical-branch'}; `fs_-40c_2.97v` {'e12_reltol2e-4': 'non-physical-branch'}; `fs_27c_2.97v` {'e12_trtol7': 'nonconverged', 'e12_reltol2e-4': 'non-physical-branch', 'baseline': 'non-physical-branch', 'trtol20': 'nonconverged'}; `fs_27c_3.30v` {'e12_trtol7': 'nonconverged', 'baseline': 'non-physical-branch', 'trtol20': 'nonconverged'}; `fs_27c_3.63v` {'e12_trtol7': 'nonconverged', 'e12_reltol2e-4': 'non-physical-branch', 'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `fs_125c_2.97v` {'e12_trtol7': 'non-physical-branch'}.
- Same-campaign fresh runs (baseline, trtol20) only: >= 2 `ok` at 21 corner(s); agree within 1%: 21; disagree: none; all fresh `ok`: 21.
- Newly failing in fresh runs only (`ok` in E10, not `ok` in baseline, trtol20): 11; `tt_-40c_3.30v` {'trtol20': 'non-physical-branch'}; `tt_27c_2.97v` {'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `ss_-40c_2.97v` {'baseline': 'non-physical-branch'}; `ff_-40c_3.30v` {'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `ff_-40c_3.63v` {'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `sf_27c_2.97v` {'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `sf_27c_3.30v` {'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `sf_27c_3.63v` {'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; `fs_27c_2.97v` {'baseline': 'non-physical-branch', 'trtol20': 'nonconverged'}; `fs_27c_3.30v` {'baseline': 'non-physical-branch', 'trtol20': 'nonconverged'}; `fs_27c_3.63v` {'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}.

## Nominal corner (`tt_27c_3.30v`)
- E10 original: `non-physical-branch` (-1547.102 uA).
- Prior E12 classification: **unresolved**.
- `e12_baseline`: `non-physical-branch` (-1547.102 uA) — v(ptat) in [-2.024, -2.024] V outside [-0.30, 3.80]; settled total supply current -0.001547 A <= 0; sub-cell temp_core settled supply current -0.001567 A < -1e-09
- `e12_trtol7`: `nonconverged` (- uA) — no waveform retrieved: klt:measurement,timeout
- `e12_reltol2e-4`: `non-physical-branch` (-3201.600 uA) — settled total supply current -0.003202 A <= 0; sub-cell temp_core settled supply current -0.003221 A < -1e-09
- `baseline`: `non-physical-branch` (23.236 uA) — v(ptat) in [-2.024, -2.024] V outside [-0.30, 3.80]; v(xdut.xtemp.ptat_trim) in [-7120, -7120] V outside [-0.30, 3.80]; v(xdut.xtemp.xr2.t1) in [-2.371, -2.371] V outside [-0.30, 3.80]; v(xdut.xtemp.xr2.t2) in [-7119, -7119] V outside [-0.30, 3.80]; v(xdut.xtemp.xr2trim.t1) in [-7120, -7120] V outside [-0.30, 3.80]
- `trtol20`: `non-physical-branch` (-3185.786 uA) — v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#body) in [4.554, 4.554] V outside [-0.30, 3.80]; v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#dbody) in [4.554, 4.554] V outside [-0.30, 3.80]; v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#sbody) in [4.554, 4.554] V outside [-0.30, 3.80]; v(m.xdut.xtemp.xmi2.msky130_fd_pr__pfet_g5v0d10v5#body) in [4.594, 4.594] V outside [-0.30, 3.80]; v(m.xdut.xtemp.xmi2.msky130_fd_pr__pfet_g5v0d10v5#dbody) in [4.653, 4.653] V outside [-0.30, 3.80]; v(m.xdut.xtemp.xmi2.msky130_fd_pr__pfet_g5v0d10v5#sbody) in [4.574, 4.574] V outside [-0.30, 3.80]; v(ptat) in [-2.021, -2.021] V outside [-0.30, 3.80]; v(xdut.xtemp.n1) in [3.881, 3.881] V outside [-0.30, 3.80]; v(xdut.xtemp.n2) in [5.771, 5.771] V outside [-0.30, 3.80]; v(xdut.xtemp.nt) in [4.554, 4.554] V outside [-0.30, 3.80]; v(xdut.xtemp.nz) in [-2.195e+08, -1.793e+08] V outside [-0.30, 3.80]; v(xdut.xtemp.pg) in [-0.8394, -0.8394] V outside [-0.30, 3.80]; v(xdut.xtemp.ptat_trim) in [-7120, -7120] V outside [-0.30, 3.80]; v(xdut.xtemp.xr2.t1) in [-2.368, -2.368] V outside [-0.30, 3.80]; v(xdut.xtemp.xr2.t2) in [-7119, -7119] V outside [-0.30, 3.80]; v(xdut.xtemp.xr2trim.t1) in [-7120, -7120] V outside [-0.30, 3.80]; v(xdut.xtemp.xrz.t1) in [-2.195e+08, -1.793e+08] V outside [-0.30, 3.80]; v(xdut.xtemp.xrz.t2) in [5.997, 5.997] V outside [-0.30, 3.80]; settled total supply current -0.003186 A <= 0; sub-cell temp_core settled supply current -0.003205 A < -1e-09
- Combined classification: **unresolved** (no run is ok and no graded result from: e12_trtol7).
- Same-campaign fresh-runs classification: **reproduced-non-physical** (non-physical-branch in every run).

## Classification of the original iq-total exclusions
Counts: {'unresolved': 3, 'recovered-solver-sensitive': 10, 'reproduced-non-physical': 4}
Same-campaign fresh-runs counts: {'reproduced-non-physical': 9, 'recovered-solver-sensitive': 8}

A `recovered` label records that a physical settled landing exists under a solver setting; it does not prove the original artifact's cause. Unknowns and physical disagreements are preserved.

| point | prior E12 class | fresh-runs class | combined class | why |
|---|---|---|---|---|
| tt_27c_3.30v | unresolved | reproduced-non-physical | **unresolved** | no run is ok and no graded result from: e12_trtol7 |
| tt_27c_3.63v | recovered-solver-sensitive | reproduced-non-physical | **recovered-solver-sensitive** | physical settled landing in ['e12_reltol2e-4']; not ok: {'e12_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'}; no result: ['e12_trtol7'] (existence only; cause of the original artifact not established) |
| ss_-40c_3.30v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['e12_reltol2e-4', 'e12_trtol7', 'trtol20']; not ok: {'e12_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| ss_-40c_3.63v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['baseline', 'e12_reltol2e-4', 'e12_trtol7']; not ok: {'e12_baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| ss_27c_2.97v | unresolved | reproduced-non-physical | **unresolved** | no run is ok and no graded result from: e12_trtol7 |
| ss_27c_3.30v | reproduced-non-physical | reproduced-non-physical | **reproduced-non-physical** | non-physical-branch in every run |
| ss_27c_3.63v | unresolved | reproduced-non-physical | **unresolved** | no run is ok and no graded result from: e12_trtol7 |
| ff_-40c_2.97v | recovered-solver-sensitive | reproduced-non-physical | **recovered-solver-sensitive** | physical settled landing in ['e12_reltol2e-4', 'e12_trtol7']; not ok: {'e12_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch', 'trtol20': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| ff_27c_2.97v | reproduced-non-physical | reproduced-non-physical | **reproduced-non-physical** | non-physical-branch in every run |
| ff_27c_3.30v | reproduced-non-physical | reproduced-non-physical | **reproduced-non-physical** | non-physical-branch in every run |
| ff_27c_3.63v | reproduced-non-physical | reproduced-non-physical | **reproduced-non-physical** | non-physical-branch in every run |
| sf_-40c_2.97v | reproduced-non-physical | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['baseline']; not ok: {'e12_baseline': 'non-physical-branch', 'e12_trtol7': 'non-physical-branch', 'e12_reltol2e-4': 'non-physical-branch', 'trtol20': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| sf_-40c_3.63v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['e12_reltol2e-4', 'e12_trtol7', 'trtol20']; not ok: {'e12_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| fs_-40c_3.30v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['baseline', 'e12_trtol7', 'trtol20']; not ok: {'e12_baseline': 'non-physical-branch', 'e12_reltol2e-4': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| fs_-40c_3.63v | reproduced-non-physical | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['baseline', 'trtol20']; not ok: {'e12_baseline': 'non-physical-branch', 'e12_trtol7': 'non-physical-branch', 'e12_reltol2e-4': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| fs_125c_3.30v | unresolved | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['baseline', 'trtol20']; not ok: {'e12_baseline': 'non-physical-branch', 'e12_reltol2e-4': 'unsettled'}; no result: ['e12_trtol7'] (existence only; cause of the original artifact not established) |
| fs_125c_3.63v | unresolved | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['baseline', 'trtol20']; not ok: {'e12_baseline': 'non-physical-branch', 'e12_reltol2e-4': 'non-physical-branch'}; no result: ['e12_trtol7'] (existence only; cause of the original artifact not established) |

## Per-corner baseline-versus-variant table (uA; * = originally excluded)
| point | original | e12_baseline | e12_trtol7 | e12_reltol2e-4 | baseline | trtol20 | ok-landings agree | max rel diff | e12_baseline vs baseline | e12_trtol7 vs baseline | e12_reltol2e-4 vs baseline | trtol20 vs baseline |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | ok 24.427 | ok 24.427 | ok 24.427 | ok 24.427 | ok 24.411 | ok 24.411 | agree | 6.42e-04 | 6.42e-04 | 6.42e-04 | 6.42e-04 | 2.49e-12 |
| tt_-40c_3.30v | ok 29.237 | ok 29.237 | ok 29.237 | ok 29.237 | ok 29.221 | non-physical-branch -4665.039 | agree | 5.38e-04 | 5.38e-04 | 5.38e-04 | 5.38e-04 | - |
| tt_-40c_3.63v | ok 34.515 | ok 34.515 | ok 34.515 | ok 34.515 | ok 34.499 | ok 34.499 | agree | 4.52e-04 | 4.52e-04 | 4.52e-04 | 4.52e-04 | 1.23e-11 |
| tt_27c_2.97v | ok 19.878 | ok 19.878 | nonconverged - | ok 19.878 | non-physical-branch -4674.662 | non-physical-branch -1703.808 | agree | 5.05e-12 | - | - | - | - |
| tt_27c_3.30v* | non-physical-branch -1547.102 | non-physical-branch -1547.102 | nonconverged - | non-physical-branch -3201.600 | non-physical-branch 23.236 | non-physical-branch -3185.786 | n/a (<2 ok) | - | - | - | - | - |
| tt_27c_3.63v* | non-physical-branch -7776.200 | non-physical-branch -7776.200 | nonconverged - | ok 26.925 | non-physical-branch -7759.342 | non-physical-branch 26.925 | n/a (<2 ok) | - | - | - | - | - |
| tt_125c_2.97v | ok 17.111 | ok 17.111 | nonconverged - | unsettled 16.877 | ok 17.101 | ok 17.101 | agree | 5.83e-04 | 5.83e-04 | - | - | 3.57e-12 |
| tt_125c_3.30v | ok 19.362 | ok 19.362 | nonconverged - | ok 19.362 | ok 19.352 | ok 19.352 | agree | 5.08e-04 | 5.08e-04 | - | 5.08e-04 | 3.08e-12 |
| tt_125c_3.63v | ok 21.813 | ok 21.813 | nonconverged - | unsettled 21.560 | ok 21.804 | ok 21.804 | agree | 4.31e-04 | 4.31e-04 | - | - | 5.31e-12 |
| ss_-40c_2.97v | ok 23.094 | ok 23.094 | ok 23.094 | ok 23.094 | non-physical-branch -6298.029 | ok 23.077 | agree | 7.23e-04 | - | - | - | - |
| ss_-40c_3.30v* | non-physical-branch -4666.624 | non-physical-branch -4666.624 | ok 27.638 | ok 27.638 | non-physical-branch -6199.633 | ok 27.621 | agree | 6.10e-04 | - | - | - | - |
| ss_-40c_3.63v* | non-physical-branch -1232.266 | non-physical-branch -1232.266 | ok 32.629 | ok 32.629 | ok 32.612 | non-physical-branch -4661.644 | agree | 5.19e-04 | - | 5.19e-04 | 5.19e-04 | - |
| ss_27c_2.97v* | non-physical-branch -4675.618 | non-physical-branch -4675.618 | nonconverged - | non-physical-branch 18.913 | non-physical-branch 18.899 | non-physical-branch 18.899 | n/a (<2 ok) | - | - | - | - | - |
| ss_27c_3.30v* | non-physical-branch 22.097 | non-physical-branch 22.097 | non-physical-branch -1582.147 | non-physical-branch -1582.144 | non-physical-branch -5327.086 | non-physical-branch 22.083 | n/a (<2 ok) | - | - | - | - | - |
| ss_27c_3.63v* | non-physical-branch -4668.941 | non-physical-branch -4668.941 | nonconverged - | non-physical-branch 25.586 | non-physical-branch 25.573 | non-physical-branch 25.573 | n/a (<2 ok) | - | - | - | - | - |
| ss_125c_2.97v | ok 16.424 | ok 16.424 | nonconverged - | nonconverged - | ok 16.414 | ok 16.414 | agree | 5.80e-04 | 5.80e-04 | - | - | 3.50e-12 |
| ss_125c_3.30v | ok 18.554 | ok 18.554 | nonconverged - | nonconverged - | ok 18.544 | ok 18.544 | agree | 5.12e-04 | 5.12e-04 | - | - | 3.13e-12 |
| ss_125c_3.63v | ok 20.875 | ok 20.875 | nonconverged - | nonconverged - | ok 20.865 | ok 20.865 | agree | 4.46e-04 | 4.46e-04 | - | - | 2.18e-12 |
| ff_-40c_2.97v* | non-physical-branch -5276.614 | non-physical-branch -5276.614 | ok 25.827 | ok 25.827 | non-physical-branch 25.801 | non-physical-branch 25.801 | agree | 5.86e-12 | - | - | - | - |
| ff_-40c_3.30v | ok 30.919 | ok 30.919 | ok 30.919 | ok 30.919 | non-physical-branch 30.894 | non-physical-branch 30.894 | agree | 8.71e-12 | - | - | - | - |
| ff_-40c_3.63v | ok 36.504 | ok 36.504 | ok 36.504 | non-physical-branch -1144.061 | non-physical-branch 36.482 | non-physical-branch -2663.798 | agree | 1.67e-12 | - | - | - | - |
| ff_27c_2.97v* | non-physical-branch -6206.566 | non-physical-branch -6206.566 | non-physical-branch -12591.611 | non-physical-branch -6206.566 | non-physical-branch -8002.486 | non-physical-branch -4673.694 | n/a (<2 ok) | - | - | - | - | - |
| ff_27c_3.30v* | non-physical-branch -7737.648 | non-physical-branch -7737.648 | non-physical-branch -6202.885 | non-physical-branch -11573.251 | non-physical-branch -7873.227 | non-physical-branch -4670.143 | n/a (<2 ok) | - | - | - | - | - |
| ff_27c_3.63v* | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -7736.686 | non-physical-branch -4666.258 | n/a (<2 ok) | - | - | - | - | - |
| ff_125c_2.97v | ok 17.863 | ok 17.863 | ok 17.863 | ok 17.863 | ok 17.835 | ok 17.835 | agree | 1.58e-03 | 1.58e-03 | 1.58e-03 | 1.58e-03 | 5.89e-13 |
| ff_125c_3.30v | ok 20.256 | ok 20.256 | ok 20.256 | ok 20.256 | ok 20.224 | ok 20.224 | agree | 1.60e-03 | 1.60e-03 | 1.60e-03 | 1.60e-03 | 6.70e-13 |
| ff_125c_3.63v | ok 22.861 | ok 22.861 | ok 22.861 | non-physical-branch -4671.952 | ok 22.825 | ok 22.825 | agree | 1.59e-03 | 1.59e-03 | 1.59e-03 | - | 8.01e-13 |
| sf_-40c_2.97v* | non-physical-branch -6202.218 | non-physical-branch -6202.218 | non-physical-branch -6202.218 | non-physical-branch 25.154 | ok 25.135 | non-physical-branch -6202.232 | n/a (<2 ok) | - | - | - | - | - |
| sf_-40c_3.30v | ok 30.043 | ok 30.043 | non-physical-branch -963.144 | ok 30.043 | ok 30.028 | ok 30.028 | agree | 4.86e-04 | 4.86e-04 | - | 4.86e-04 | 5.11e-13 |
| sf_-40c_3.63v* | non-physical-branch -2703.334 | non-physical-branch -2703.334 | ok 35.403 | ok 35.403 | non-physical-branch -6191.750 | ok 35.388 | agree | 4.07e-04 | - | - | - | - |
| sf_27c_2.97v | ok 20.405 | ok 20.405 | ok 20.405 | non-physical-branch -6207.070 | non-physical-branch -4674.127 | non-physical-branch -4674.127 | agree | 1.77e-12 | - | - | - | - |
| sf_27c_3.30v | ok 23.826 | ok 23.826 | ok 23.826 | ok 23.826 | non-physical-branch -4670.699 | non-physical-branch -4670.699 | agree | 5.58e-12 | - | - | - | - |
| sf_27c_3.63v | ok 27.565 | ok 27.565 | ok 27.565 | nonconverged - | non-physical-branch -4666.954 | non-physical-branch -4666.954 | agree | 9.60e-13 | - | - | - | - |
| sf_125c_2.97v | ok 17.491 | ok 17.491 | ok 17.491 | nonconverged - | ok 17.482 | ok 17.482 | agree | 5.18e-04 | 5.18e-04 | 5.18e-04 | - | 1.81e-12 |
| sf_125c_3.30v | ok 19.780 | ok 19.780 | ok 19.780 | nonconverged - | ok 19.771 | ok 19.771 | agree | 4.51e-04 | 4.51e-04 | 4.51e-04 | - | 7.07e-13 |
| sf_125c_3.63v | ok 22.267 | ok 22.267 | non-physical-branch -4672.049 | ok 22.267 | ok 22.259 | ok 22.259 | agree | 3.80e-04 | 3.80e-04 | - | 3.80e-04 | 1.47e-12 |
| fs_-40c_2.97v | ok 23.695 | ok 23.695 | ok 23.695 | non-physical-branch -3076.684 | ok 23.678 | ok 23.678 | agree | 7.03e-04 | 7.03e-04 | 7.03e-04 | - | 7.17e-13 |
| fs_-40c_3.30v* | non-physical-branch -6124.676 | non-physical-branch -6124.676 | ok 28.421 | non-physical-branch -2901.407 | ok 28.404 | ok 28.404 | agree | 5.89e-04 | - | 5.89e-04 | - | 5.09e-13 |
| fs_-40c_3.63v* | non-physical-branch -1239.155 | non-physical-branch -1239.155 | non-physical-branch -6193.523 | non-physical-branch -2717.870 | ok 33.600 | ok 33.600 | agree | 5.55e-13 | - | - | - | 5.55e-13 |
| fs_27c_2.97v | ok 19.344 | ok 19.344 | nonconverged - | non-physical-branch -6436.512 | non-physical-branch -4675.205 | nonconverged - | n/a (<2 ok) | - | - | - | - | - |
| fs_27c_3.30v | ok 22.651 | ok 22.651 | nonconverged - | ok 22.651 | non-physical-branch -4671.891 | nonconverged - | agree | 5.25e-12 | - | - | - | - |
| fs_27c_3.63v | ok 26.277 | ok 26.277 | nonconverged - | non-physical-branch 26.290 | non-physical-branch -4668.259 | non-physical-branch -7767.321 | n/a (<2 ok) | - | - | - | - | - |
| fs_125c_2.97v | ok 16.732 | ok 16.732 | non-physical-branch -3550.570 | ok 16.732 | ok 16.721 | ok 16.721 | agree | 6.52e-04 | 6.52e-04 | - | 6.52e-04 | 2.92e-12 |
| fs_125c_3.30v* | non-physical-branch -1760.862 | non-physical-branch -1760.862 | nonconverged - | unsettled 18.699 | ok 18.937 | ok 18.937 | agree | 1.92e-12 | - | - | - | 1.92e-12 |
| fs_125c_3.63v* | non-physical-branch -6327.092 | non-physical-branch -6327.092 | nonconverged - | non-physical-branch -1633.766 | ok 21.356 | ok 21.356 | agree | 2.96e-12 | - | - | - | 2.96e-12 |

## Baseline replicate vs original record
- 18 corners are `ok` in both (`baseline` vs E10); max relative current difference 1.598e-03; status differs from the original record at 16 corner(s): tt_27c_2.97v, ss_-40c_2.97v, ss_-40c_3.63v, ff_-40c_3.30v, ff_-40c_3.63v, sf_-40c_2.97v, sf_27c_2.97v, sf_27c_3.30v, sf_27c_3.63v, fs_-40c_3.30v, fs_-40c_3.63v, fs_27c_2.97v, fs_27c_3.30v, fs_27c_3.63v, fs_125c_3.30v, fs_125c_3.63v.

## Current sign and units check (independent `-i(BVDD)` integration over 25-30 ms)
- `baseline` / `ff_125c_2.97v` (`ok`, 501 samples in [0.025, 0.03] s): independent trapezoid mean of `-i(BVDD)` = `1.783526042e-05` A, `iq_checker.grade` = `1.783526042e-05` A (|diff| = `0.000e+00` A), rendered = `17.835` uA (`A * 1e6`); klt envelope `iq_trail_neg` = `-1.78353e-05` A (opposite sign: True; relative diff vs `-iq_trail_neg`: `2.219e-06`).
- `trtol20` / `ff_125c_2.97v` (`ok`, 501 samples in [0.025, 0.03] s): independent trapezoid mean of `-i(BVDD)` = `1.783526042e-05` A, `iq_checker.grade` = `1.783526042e-05` A (|diff| = `0.000e+00` A), rendered = `17.835` uA (`A * 1e6`); klt envelope `iq_trail_neg` = `-1.78353e-05` A (opposite sign: True; relative diff vs `-iq_trail_neg`: `2.219e-06`).

## Limitations (stated, not hidden)
- Natural-release iq-total only; forced-low por-iq contention and the definition of incremental temp-iq (DR-006 blockers) are not addressed.
- 5 compared solver runs (2 fresh in this campaign) are a bounded sample, not an exhaustive sweep; a point that is non-physical in all runs is `reproduced-non-physical` for THESE settings only.
- A passing variant shows that a physical settled landing exists under that setting; it does not by itself prove the cause of the original artifact.
- The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin); the verdict is recorded as `pdk.fleet_matches_pin`. That comparison is of commits only, so an equal open_pdks commit is not proof that the runner's model library is byte-identical to this host's -- it identifies the open_pdks build, not a hash of the `sky130.lib.spice` the runner loaded, and the only model-library hash a klt report carries (`environment.models_lib_sha256`) is client-scope (`models_lib_sha256_scope: "client"`), taken on the submitting host, so it is not fleet-side evidence about the runner's library; the fleet model library itself is therefore still assumed, not verified, to match this host's.
- Constant-VDD settled current only (supply-ramp behavior is out of scope); no mismatch Monte Carlo; no ll/hh axis; no ceiling is proposed.
- 2 of 90 fresh point-runs (24 of 225 including joined controls) produced no settled-window value (see the table; these are explicit unknowns).
- DUT and PDK vintage difference vs joined control `20261011-073715-9d8605a-solver-sensitivity`: E10/E12 ran on pre-#455 DUT sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11` under the earlier open_pdks pin (`c6d73a35f524070e85faff4a6a9eef49553ebc2b`) and fleet ngspice `ngspice-46`, whereas this run uses the current as-drawn DUT sha256 `24adbcf0a0e9907ee159e6d148dcaad5c2c44120d3ab30258799e190020a5c36` (#455 bias_core OK-detector update), open_pdks pin `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, and fleet ngspice `ngspice-47`. Same-campaign agreement between fresh variants is therefore reported alongside the combined comparison.

## Links
- record: `sim/iq-top/records/20261204-002335-58edda92-solver-sensitivity.md`
- json: `sim/iq-top/records/20261204-002335-58edda92-solver-sensitivity.json`
- artifact_manifest: `manifests/artifacts/iq-top-20261204-002335-58edda92-solver-sensitivity.manifest.json`
- artifact_summary: `manifests/artifacts/iq-top-20261204-002335-58edda92-solver-sensitivity.summary.md`
- netlist_snapshots: `sim/iq-top/netlist-snapshots/20261204-002335-58edda92-solver-sensitivity/`
- driver: `sim/iq-top/run_iq_sensitivity.py`
- manifest: `sim/iq-top/experiment.json`
- original_record: `sim/iq-top/records/20261009-191705-df85523.md`
- control_record: `sim/iq-top/records/20261011-073715-9d8605a-solver-sensitivity.md`
- **Timestamp / author**: 2026-12-04T00:23:35Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: (none)

Written by `sim/iq-top/run_iq_sensitivity.py record`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
