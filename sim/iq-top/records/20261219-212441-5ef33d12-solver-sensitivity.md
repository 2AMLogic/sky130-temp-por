# Record 20261219-212441-5ef33d12-solver-sensitivity

- **Record ID**: 20261219-212441-5ef33d12-solver-sensitivity
- **Experiment**: `iq-top` — Solver-sensitivity follow-up of the natural-release iq-total state (45-point grid; fresh baseline, trtol7, reltol2e-4 joined to 20261011-073715-9d8605a-solver-sensitivity)
- **Claim**: PDK re-qualification of `20261011-073715-9d8605a-solver-sensitivity` (issue #679): the same solver settings on the DUT as committed at `df855239502ae41723ba4b5c0563ab1986f77231` (sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11`, the superseded record's circuit revision), so only the PDK differs from the superseded record. Issue #679 / DR-006. Compare natural-release iq-total for baseline, trtol7, reltol2e-4 on the DUT as committed at `df855239502ae41723ba4b5c0563ab1986f77231` (sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11`, the superseded record's circuit revision) under the predeclared 1 % rule. Historical columns come from E10 and `20261011-073715-9d8605a-solver-sensitivity`. The specification decision is recorded separately.
- **Netlist provenance**: schematic (`sim/iq-top/testbench/tb_temp_por_iq_total.sch`; DUT `design/netlist/temp_por_top.spice`, sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11`, read with `git show` at committed revision `df855239502ae41723ba4b5c0563ab1986f77231` -- not the working tree's copy, so only the PDK differs from the superseded record (like-for-like, issue #679))
- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches sim/pdk.json pin); models `libs.tech/combined/sky130.lib.spice (resolved on the runner as /opt/pdk/sky130A/...)`
- **Tools**: ngspice-47 : Circuit level simulation program (host; the grid ran on the fleet); XSCHEM V3.4.7; Linux 7.0.0-1018-aws x86_64
- **Repo state**: `ad1e7c27` on `feature/issue-679` (clean working tree)
- **Deck vs. the superseded record's committed snapshot** (same DUT section is the like-for-like check, issue #679):
  - `baseline.netlist.spice`: DUT section **byte-identical**; testbench section differs at 4 line(s) (banner and the testbench section the submitting host netlists; the DUT section excluded).
    - `+* DUT source: committed revision df855239502ae41723ba4b5c0563ab1986f77231 (sha256 19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11), not the working tree's copy`
    - `+** klt-netlist-inputs: {"pdk_variant": "sky130A", "rcfile": "xschemrc", "xschem_version": "3.4.7"}`
    - `-BVDD VDD 0 V = min(v(VSETN), {rate}*time)`
    - `+BVDD VDD 0 V = min(v(VSETN), {rate}*time) m=1`
  - `trtol7.netlist.spice`: DUT section **byte-identical**; testbench section differs at 4 line(s) (banner and the testbench section the submitting host netlists; the DUT section excluded).
    - `+* DUT source: committed revision df855239502ae41723ba4b5c0563ab1986f77231 (sha256 19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11), not the working tree's copy`
    - `+** klt-netlist-inputs: {"pdk_variant": "sky130A", "rcfile": "xschemrc", "xschem_version": "3.4.7"}`
    - `-BVDD VDD 0 V = min(v(VSETN), {rate}*time)`
    - `+BVDD VDD 0 V = min(v(VSETN), {rate}*time) m=1`
  - `reltol2e-4.netlist.spice`: DUT section **byte-identical**; testbench section differs at 4 line(s) (banner and the testbench section the submitting host netlists; the DUT section excluded).
    - `+* DUT source: committed revision df855239502ae41723ba4b5c0563ab1986f77231 (sha256 19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11), not the working tree's copy`
    - `+** klt-netlist-inputs: {"pdk_variant": "sky130A", "rcfile": "xschemrc", "xschem_version": "3.4.7"}`
    - `-BVDD VDD 0 V = min(v(VSETN), {rate}*time)`
    - `+BVDD VDD 0 V = min(v(VSETN), {rate}*time) m=1`
- **Source revision of the first submissions**: `5ef33d12` on `feature/issue-679` (working tree dirty at submit time: False); record written at `ad1e7c27` (dirty: False); `capacity_wait_s=600.0` on initial submit. Each deck/request is identified by the sha256 values below.
- **Fleet PDK commit**: The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin); the verdict is recorded as `pdk.fleet_matches_pin`. That comparison is of commits only, so an equal open_pdks commit is not proof that the runner's model library is byte-identical to this host's -- it identifies the open_pdks build, not a hash of the `sky130.lib.spice` the runner loaded, and the only model-library hash a klt report carries (`environment.models_lib_sha256`) is client-scope (`models_lib_sha256_scope: "client"`), taken on the submitting host, so it is not fleet-side evidence about the runner's library; the host pin is f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7.
- **Fleet**: fresh jobs {'baseline': {'tt': 'klt-sim-8fd8ab5bbb47', 'ss': 'klt-sim-28e52c1ca5a0', 'ff': 'klt-sim-f3e7f5f6bd7a', 'sf': 'klt-sim-b99611d54fc6', 'fs': 'klt-sim-e28bf8063455'}, 'trtol7': {'tt': 'klt-sim-fd154c15c832', 'ss': 'klt-sim-8ffd44a429b2', 'ff': 'klt-sim-c8939ea70d9b', 'sf': 'klt-sim-9570f19958de', 'fs': None}, 'reltol2e-4': {'tt': 'klt-sim-6a19a66e5ad3', 'ss': 'klt-sim-f24263a137f1', 'ff': None, 'sf': 'klt-sim-e1a4b7fd1a8d', 'fs': 'klt-sim-39d60b5bd765'}}; runner klt 0.10.0; fleet ngspice ngspice-47; client klt 0.10.7.dev147+g8a1ee24b5fdf; capacity_wait_s=600.0; batch.runner_version_check=warn
- **Control record joined by corner ID**: `20261011-073715-9d8605a-solver-sensitivity` (`sim/iq-top/records/20261011-073715-9d8605a-solver-sensitivity.json`; DUT sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11`; host PDK pin `c6d73a35f524070e85faff4a6a9eef49553ebc2b`; fleet ngspice `ngspice-46`; loaded variants {'old_baseline': 'baseline', 'old_trtol7': 'trtol7', 'old_reltol2e-4': 'reltol2e-4'})
- **Statistical convention**: N/A (corner-matrix measurement)

## Variants (only the testbench `.options` line differs within a campaign)
| variant | source | `.options` | deck sha256 | request sha256 | outcome | job id |
|---|---|---|---|---|---|---|
| old_baseline | control `20261011-073715-9d8605a-solver-sensitivity` (baseline) | `method=gear trtol=50 (unchanged control)` | `85714bdbfdea78eb7b08c74c632288e9ead07f85167b425be7a69eccfc2f290e` | `aa01f8185f124452c3df8cfd8874ff9d93afea75dae62e8b4257b5eaadf383ae` | pass | klt-sim-d3e4430a7592 |
| old_trtol7 | control `20261011-073715-9d8605a-solver-sensitivity` (trtol7) | `method=gear trtol=7` | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `aa01f8185f124452c3df8cfd8874ff9d93afea75dae62e8b4257b5eaadf383ae` | whole-grid attempt: error (error/batch_job_timeout: batch job klt-sim-246b817b2933 finished 'timeout' without a usable report: job exceeded 3600s [output recovery: collected report.json is not valid JSON: Expecting value: line ); resubmitted split by MOS corner: {'ff': 'pass', 'fs': 'error', 'sf': 'pass', 'ss': 'error', 'tt': 'error'} | whole-grid klt-sim-246b817b2933; split {'ff': 'klt-sim-1687d2ed1d65', 'fs': 'klt-sim-292ab960efca', 'sf': 'klt-sim-d785000d5d81', 'ss': 'klt-sim-23db5435745e', 'tt': 'klt-sim-542f251938fb'} |
|  |  | old_trtol7/split-ff (45-point grid split into one request per MOS corner) | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `257c80dc9ae92403e833e753ed75a898c8947744fa51d606fad923ef0a15a560` | | |
|  |  | old_trtol7/split-fs (45-point grid split into one request per MOS corner) | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `421de82be5c612524411c1f2fc5702eaf94080b7c7efe88230a7b51c03f50875` | | |
|  |  | old_trtol7/split-sf (45-point grid split into one request per MOS corner) | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `40fb9a9052b581e43439087e1f8fc82c3911b52a8efcc570f3ef2adcf9bcc16a` | | |
|  |  | old_trtol7/split-ss (45-point grid split into one request per MOS corner) | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `99e8b942ff19add6e77785f1e23a5cacb8db045c7dfd8ab0ae6bbb40a3fbb7d0` | | |
|  |  | old_trtol7/split-tt (45-point grid split into one request per MOS corner) | `e5399183efff83e70fb5b45ceda66315c3b99d4e2000188b344044466c2b0def` | `0ba1bdb632cac0fdd962968a95ce3e6734a960c7ee50fb0fc07c3e141f7b37ab` | | |
| old_reltol2e-4 | control `20261011-073715-9d8605a-solver-sensitivity` (reltol2e-4) | `method=gear trtol=50 reltol=2e-4` | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `aa01f8185f124452c3df8cfd8874ff9d93afea75dae62e8b4257b5eaadf383ae` | whole-grid attempt: error (error/batch_job_timeout: batch job klt-sim-a8983626ed9d finished 'timeout' without a usable report: job exceeded 3600s [output recovery: collected report.json is not valid JSON: Expecting value: line ); resubmitted split by MOS corner: {'ff': 'pass', 'fs': 'pass', 'sf': 'error', 'ss': 'error', 'tt': 'pass'} | whole-grid klt-sim-a8983626ed9d; split {'ff': 'klt-sim-24ff8e005c2f', 'fs': 'klt-sim-8d3f5e9f5d34', 'sf': 'klt-sim-a36a15b5e39e', 'ss': 'klt-sim-d886dc6f75b0', 'tt': 'klt-sim-b039438495fe'} |
|  |  | old_reltol2e-4/split-ff (45-point grid split into one request per MOS corner) | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `257c80dc9ae92403e833e753ed75a898c8947744fa51d606fad923ef0a15a560` | | |
|  |  | old_reltol2e-4/split-fs (45-point grid split into one request per MOS corner) | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `421de82be5c612524411c1f2fc5702eaf94080b7c7efe88230a7b51c03f50875` | | |
|  |  | old_reltol2e-4/split-sf (45-point grid split into one request per MOS corner) | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `40fb9a9052b581e43439087e1f8fc82c3911b52a8efcc570f3ef2adcf9bcc16a` | | |
|  |  | old_reltol2e-4/split-ss (45-point grid split into one request per MOS corner) | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `99e8b942ff19add6e77785f1e23a5cacb8db045c7dfd8ab0ae6bbb40a3fbb7d0` | | |
|  |  | old_reltol2e-4/split-tt (45-point grid split into one request per MOS corner) | `b42df767fd6ae2be1cf7bb80bf19c12c9a6944f7280a8063af0c906831925028` | `0ba1bdb632cac0fdd962968a95ce3e6734a960c7ee50fb0fc07c3e141f7b37ab` | | |
| baseline | fleet run `iq-e12-679-20261219-185543`, wait=600s | `method=gear trtol=50 (unchanged control)` | `-` | `-` | {'tt': 'pass', 'ss': 'pass', 'ff': 'pass', 'sf': 'pass', 'fs': 'pass'} | {'tt': 'klt-sim-8fd8ab5bbb47', 'ss': 'klt-sim-28e52c1ca5a0', 'ff': 'klt-sim-f3e7f5f6bd7a', 'sf': 'klt-sim-b99611d54fc6', 'fs': 'klt-sim-e28bf8063455'} |
|  |  | baseline/split-ff (45-point grid split into one request per MOS corner) | `58b973fed57c2bfa75a6012e4f59625effc67dbf0a43dd977cac4ac07b9755f1` | `bd2cd4c8f823ec233c4f83633896457890840cfca72e3d68ddae557c64d247f9` | | |
|  |  | baseline/split-fs (45-point grid split into one request per MOS corner) | `58b973fed57c2bfa75a6012e4f59625effc67dbf0a43dd977cac4ac07b9755f1` | `077e37328681e19939b697f758bd6e8f7a1f9a7521b84f328b63325a8f6fd5a3` | | |
|  |  | baseline/split-sf (45-point grid split into one request per MOS corner) | `58b973fed57c2bfa75a6012e4f59625effc67dbf0a43dd977cac4ac07b9755f1` | `500e3bff8c910b5af765df8357b1d0ccf4254bf09fb594769552c60ad9517629` | | |
|  |  | baseline/split-ss (45-point grid split into one request per MOS corner) | `58b973fed57c2bfa75a6012e4f59625effc67dbf0a43dd977cac4ac07b9755f1` | `13c97c0156819c2e79dbd5d4be9465bd6c04d37d82240fac493fd247fe2b94af` | | |
|  |  | baseline/split-tt (45-point grid split into one request per MOS corner) | `58b973fed57c2bfa75a6012e4f59625effc67dbf0a43dd977cac4ac07b9755f1` | `f2a8d0fba56cf228a421f07554a5513edab6a6c14cb8e6ff43ca601508742d7b` | | |
| trtol7 | fleet run `iq-e12-679-20261219-185543`, wait=600s | `method=gear trtol=7` | `-` | `-` | {'tt': 'pass', 'ss': 'pass', 'ff': 'pass', 'sf': 'pass', 'fs': 'NO JSON (klt failed before a report existed): elapsed=647s\nklt sim: batch job klt-sim-10303e1dc0b4 state=running elapsed=956s\nklt sim: batch job klt-sim-10303e1dc0b4 state=running elapsed=1272s\nklt sim: client terminated by SIGTERM while waiting on job klt-sim-10303e1dc0b4 (region us-east-1); the remote job is left running -- the fleet has no cancel\n{\n  "schema_version": 1,\n  "error": {\n    "command": "sim",\n    "message": "batch backend failed: client terminated by SIGTERM while waiting on job klt-sim-10303e1dc0b4 (region us-east-1); the remote job is left running -- the fleet has no cancel",\n    "code": "batch_client_interrupted"\n  }\n}\n'} | {'tt': 'klt-sim-fd154c15c832', 'ss': 'klt-sim-8ffd44a429b2', 'ff': 'klt-sim-c8939ea70d9b', 'sf': 'klt-sim-9570f19958de', 'fs': None} |
|  |  | trtol7/split-ff (45-point grid split into one request per MOS corner) | `9f2d1a02f9730c91d9530c8062b54eeeb60a57bc687eb7628eaca970d47da8bc` | `bd2cd4c8f823ec233c4f83633896457890840cfca72e3d68ddae557c64d247f9` | | |
|  |  | trtol7/split-fs (45-point grid split into one request per MOS corner) | `9f2d1a02f9730c91d9530c8062b54eeeb60a57bc687eb7628eaca970d47da8bc` | `077e37328681e19939b697f758bd6e8f7a1f9a7521b84f328b63325a8f6fd5a3` | | |
|  |  | trtol7/split-sf (45-point grid split into one request per MOS corner) | `9f2d1a02f9730c91d9530c8062b54eeeb60a57bc687eb7628eaca970d47da8bc` | `500e3bff8c910b5af765df8357b1d0ccf4254bf09fb594769552c60ad9517629` | | |
|  |  | trtol7/split-ss (45-point grid split into one request per MOS corner) | `9f2d1a02f9730c91d9530c8062b54eeeb60a57bc687eb7628eaca970d47da8bc` | `13c97c0156819c2e79dbd5d4be9465bd6c04d37d82240fac493fd247fe2b94af` | | |
|  |  | trtol7/split-tt (45-point grid split into one request per MOS corner) | `9f2d1a02f9730c91d9530c8062b54eeeb60a57bc687eb7628eaca970d47da8bc` | `f2a8d0fba56cf228a421f07554a5513edab6a6c14cb8e6ff43ca601508742d7b` | | |
| reltol2e-4 | fleet run `iq-e12-679-20261219-185543`, wait=600s | `method=gear trtol=50 reltol=2e-4` | `-` | `-` | {'tt': 'pass', 'ss': 'pass', 'ff': 'NO JSON (klt failed before a report existed): im-a16f13145510 submitting to s3://<bucket>/jobs/klt-sim-a16f13145510\nklt sim: batch job klt-sim-a16f13145510: submitted\n{\n  "schema_version": 1,\n  "error": {\n    "command": "sim",\n    "message": "batch backend failed: batch-fleet-provision.sh launch failed (exit 75): error: 240 vCPU already running + 1 instance(s) of up to 32 vCPU exceeds BATCH_MAX_VCPU=224, and only 0 type(s) fit the -16 vCPU left (floor 2) \\u2014 the spot quota is shared with ci-spot (batch-fleet.md \\u00a7vCPU budget) (capacity wait budget of 600s exhausted after 6 launch attempt(s))",\n    "code": "batch_no_capacity"\n  }\n}\n', 'sf': 'pass', 'fs': 'pass'} | {'tt': 'klt-sim-6a19a66e5ad3', 'ss': 'klt-sim-f24263a137f1', 'ff': None, 'sf': 'klt-sim-e1a4b7fd1a8d', 'fs': 'klt-sim-39d60b5bd765'} |
|  |  | reltol2e-4/split-ff (45-point grid split into one request per MOS corner) | `013e08d885e517002344157c8917d133a7f80028f3000a695a853d60e63048e7` | `bd2cd4c8f823ec233c4f83633896457890840cfca72e3d68ddae557c64d247f9` | | |
|  |  | reltol2e-4/split-fs (45-point grid split into one request per MOS corner) | `013e08d885e517002344157c8917d133a7f80028f3000a695a853d60e63048e7` | `077e37328681e19939b697f758bd6e8f7a1f9a7521b84f328b63325a8f6fd5a3` | | |
|  |  | reltol2e-4/split-sf (45-point grid split into one request per MOS corner) | `013e08d885e517002344157c8917d133a7f80028f3000a695a853d60e63048e7` | `500e3bff8c910b5af765df8357b1d0ccf4254bf09fb594769552c60ad9517629` | | |
|  |  | reltol2e-4/split-ss (45-point grid split into one request per MOS corner) | `013e08d885e517002344157c8917d133a7f80028f3000a695a853d60e63048e7` | `13c97c0156819c2e79dbd5d4be9465bd6c04d37d82240fac493fd247fe2b94af` | | |
|  |  | reltol2e-4/split-tt (45-point grid split into one request per MOS corner) | `013e08d885e517002344157c8917d133a7f80028f3000a695a853d60e63048e7` | `f2a8d0fba56cf228a421f07554a5513edab6a6c14cb8e6ff43ca601508742d7b` | | |

Unchanged across variants: DUT, testbench, supply source, analysis card (1u step, 30 ms, tmax 10 us), measurement windows, all settling/physicality thresholds (the `measurement` block above), and the grid grading code (iq_checker.grade on the full-resolution waveform).

## Predeclared comparison criterion (fixed before any result; see `experiment.json` `solver_sensitivity`)
- Two physical (`ok`) settled currents at the same corner AGREE iff |I_a - I_b| / min(I_a, I_b) <= 0.01 (1 %). A corner with >= 2 `ok` landings among the compared solver variants (E12: {baseline, trtol7, reltol2e-4}; issue #608 follow-up joins the fresh baseline and trtol20 runs to those E12 controls by corner ID) AGREES iff the max pairwise relative difference is <= 0.01.
- Rationale: Fixed before any result was seen and independent of observed outcomes: 0.01 is the existing `settling.max_window_to_window_drift`, i.e. the repo's own definition of 'the same settled current' for one run; two solver settings that land on the same physical branch should reproduce a settled current at least as well as one run reproduces itself between adjacent windows. It is a measurement-equivalence band, not a spec limit. The smallest current is never selected and no variant is treated as authoritative.

## Accounting (all 45 points per variant)
| variant | status counts |
|---|---|
| old_baseline | {'ok': 28, 'non-physical-branch': 17} |
| old_trtol7 | {'ok': 20, 'nonconverged': 16, 'non-physical-branch': 9} |
| old_reltol2e-4 | {'ok': 19, 'non-physical-branch': 17, 'unsettled': 3, 'nonconverged': 6} |
| baseline | {'ok': 28, 'non-physical-branch': 17} |
| trtol7 | {'ok': 16, 'nonconverged': 18, 'non-physical-branch': 11} |
| reltol2e-4 | {'ok': 16, 'non-physical-branch': 14, 'nonconverged': 15} |

- Corners with >= 2 `ok` landings: 34; of those agree within 1%: 34; disagree: none.
- Corners `ok` in all 6 runs: 2.
- Corners whose status differs between runs: 42 (tt_-40c_3.30v, tt_-40c_3.63v, tt_27c_2.97v, tt_27c_3.30v, tt_27c_3.63v, tt_125c_2.97v, tt_125c_3.30v, tt_125c_3.63v, ss_-40c_2.97v, ss_-40c_3.30v, ss_-40c_3.63v, ss_27c_2.97v, ss_27c_3.63v, ss_125c_2.97v, ss_125c_3.30v, ss_125c_3.63v, ff_-40c_2.97v, ff_-40c_3.30v, ff_-40c_3.63v, ff_27c_2.97v, ff_27c_3.30v, ff_27c_3.63v, ff_125c_2.97v, ff_125c_3.30v, ff_125c_3.63v, sf_-40c_2.97v, sf_-40c_3.30v, sf_-40c_3.63v, sf_27c_2.97v, sf_27c_3.63v, sf_125c_2.97v, sf_125c_3.30v, sf_125c_3.63v, fs_-40c_2.97v, fs_-40c_3.30v, fs_-40c_3.63v, fs_27c_2.97v, fs_27c_3.30v, fs_27c_3.63v, fs_125c_2.97v, fs_125c_3.30v, fs_125c_3.63v).
- Newly failing (`ok` in the original record, not `ok` in some run here): 26; `tt_-40c_3.30v` {'trtol7': 'nonconverged'}; `tt_-40c_3.63v` {'trtol7': 'non-physical-branch'}; `tt_27c_2.97v` {'old_trtol7': 'nonconverged', 'trtol7': 'nonconverged'}; `tt_125c_2.97v` {'old_trtol7': 'nonconverged', 'old_reltol2e-4': 'unsettled', 'trtol7': 'nonconverged'}; `tt_125c_3.30v` {'old_trtol7': 'nonconverged', 'trtol7': 'nonconverged', 'reltol2e-4': 'nonconverged'}; `tt_125c_3.63v` {'old_trtol7': 'nonconverged', 'old_reltol2e-4': 'unsettled', 'trtol7': 'nonconverged', 'reltol2e-4': 'non-physical-branch'}; `ss_-40c_2.97v` {'baseline': 'non-physical-branch'}; `ss_125c_2.97v` {'old_trtol7': 'nonconverged', 'old_reltol2e-4': 'nonconverged', 'trtol7': 'nonconverged', 'reltol2e-4': 'nonconverged'}; `ss_125c_3.30v` {'old_trtol7': 'nonconverged', 'old_reltol2e-4': 'nonconverged', 'trtol7': 'non-physical-branch', 'reltol2e-4': 'nonconverged'}; `ss_125c_3.63v` {'old_trtol7': 'nonconverged', 'old_reltol2e-4': 'nonconverged', 'trtol7': 'nonconverged', 'reltol2e-4': 'nonconverged'}; `ff_-40c_3.30v` {'baseline': 'non-physical-branch', 'trtol7': 'nonconverged', 'reltol2e-4': 'nonconverged'}; `ff_-40c_3.63v` {'old_reltol2e-4': 'non-physical-branch', 'reltol2e-4': 'nonconverged'}; `ff_125c_2.97v` {'reltol2e-4': 'nonconverged'}; `ff_125c_3.30v` {'reltol2e-4': 'nonconverged'}; `ff_125c_3.63v` {'old_reltol2e-4': 'non-physical-branch', 'reltol2e-4': 'nonconverged'}; `sf_-40c_3.30v` {'old_trtol7': 'non-physical-branch'}; `sf_27c_2.97v` {'old_reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'}; `sf_27c_3.63v` {'old_reltol2e-4': 'nonconverged', 'trtol7': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'}; `sf_125c_2.97v` {'old_reltol2e-4': 'nonconverged'}; `sf_125c_3.30v` {'old_reltol2e-4': 'nonconverged', 'reltol2e-4': 'non-physical-branch'}; `sf_125c_3.63v` {'old_trtol7': 'non-physical-branch', 'reltol2e-4': 'nonconverged'}; `fs_-40c_2.97v` {'old_reltol2e-4': 'non-physical-branch', 'trtol7': 'nonconverged'}; `fs_27c_2.97v` {'old_trtol7': 'nonconverged', 'old_reltol2e-4': 'non-physical-branch', 'trtol7': 'nonconverged', 'reltol2e-4': 'non-physical-branch'}; `fs_27c_3.30v` {'old_trtol7': 'nonconverged', 'trtol7': 'nonconverged'}; `fs_27c_3.63v` {'old_trtol7': 'nonconverged', 'old_reltol2e-4': 'non-physical-branch', 'trtol7': 'nonconverged', 'reltol2e-4': 'non-physical-branch'}; `fs_125c_2.97v` {'old_trtol7': 'non-physical-branch', 'trtol7': 'nonconverged', 'reltol2e-4': 'non-physical-branch'}.
- Same-campaign fresh runs (baseline, trtol7, reltol2e-4) only: >= 2 `ok` at 19 corner(s); agree within 1%: 19; disagree: none; all fresh `ok`: 5.
- Newly failing in fresh runs only (`ok` in E10, not `ok` in baseline, trtol7, reltol2e-4): 24; `tt_-40c_3.30v` {'trtol7': 'nonconverged'}; `tt_-40c_3.63v` {'trtol7': 'non-physical-branch'}; `tt_27c_2.97v` {'trtol7': 'nonconverged'}; `tt_125c_2.97v` {'trtol7': 'nonconverged'}; `tt_125c_3.30v` {'trtol7': 'nonconverged', 'reltol2e-4': 'nonconverged'}; `tt_125c_3.63v` {'trtol7': 'nonconverged', 'reltol2e-4': 'non-physical-branch'}; `ss_-40c_2.97v` {'baseline': 'non-physical-branch'}; `ss_125c_2.97v` {'trtol7': 'nonconverged', 'reltol2e-4': 'nonconverged'}; `ss_125c_3.30v` {'trtol7': 'non-physical-branch', 'reltol2e-4': 'nonconverged'}; `ss_125c_3.63v` {'trtol7': 'nonconverged', 'reltol2e-4': 'nonconverged'}; `ff_-40c_3.30v` {'baseline': 'non-physical-branch', 'trtol7': 'nonconverged', 'reltol2e-4': 'nonconverged'}; `ff_-40c_3.63v` {'reltol2e-4': 'nonconverged'}; `ff_125c_2.97v` {'reltol2e-4': 'nonconverged'}; `ff_125c_3.30v` {'reltol2e-4': 'nonconverged'}; `ff_125c_3.63v` {'reltol2e-4': 'nonconverged'}; `sf_27c_2.97v` {'trtol7': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'}; `sf_27c_3.63v` {'trtol7': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'}; `sf_125c_3.30v` {'reltol2e-4': 'non-physical-branch'}; `sf_125c_3.63v` {'reltol2e-4': 'nonconverged'}; `fs_-40c_2.97v` {'trtol7': 'nonconverged'}; `fs_27c_2.97v` {'trtol7': 'nonconverged', 'reltol2e-4': 'non-physical-branch'}; `fs_27c_3.30v` {'trtol7': 'nonconverged'}; `fs_27c_3.63v` {'trtol7': 'nonconverged', 'reltol2e-4': 'non-physical-branch'}; `fs_125c_2.97v` {'trtol7': 'nonconverged', 'reltol2e-4': 'non-physical-branch'}.
- Fresh physical, settled ID sets differ at 31 corners (tt_-40c_3.30v, tt_-40c_3.63v, tt_27c_2.97v, tt_27c_3.30v, tt_27c_3.63v, tt_125c_2.97v, tt_125c_3.30v, tt_125c_3.63v, ss_-40c_2.97v, ss_-40c_3.30v, ss_125c_2.97v, ss_125c_3.30v, ss_125c_3.63v, ff_-40c_2.97v, ff_-40c_3.63v, ff_125c_2.97v, ff_125c_3.30v, ff_125c_3.63v, sf_-40c_2.97v, sf_-40c_3.63v, sf_27c_2.97v, sf_27c_3.63v, sf_125c_3.30v, sf_125c_3.63v, fs_-40c_2.97v, fs_-40c_3.30v, fs_-40c_3.63v, fs_27c_2.97v, fs_27c_3.30v, fs_27c_3.63v, fs_125c_2.97v).

| setting | -40 C `ok` / 15 | 27 C `ok` / 15 | 125 C `ok` / 15 | `ok` / 45 | graded | status counts |
|---|---|---|---|---|---|---|
| baseline | 8 | 7 | 13 | 28 | 45 | {'ok': 28, 'non-physical-branch': 17} |
| trtol7 | 8 | 2 | 6 | 16 | 27 | {'ok': 16, 'nonconverged': 18, 'non-physical-branch': 11} |
| reltol2e-4 | 10 | 4 | 2 | 16 | 30 | {'ok': 16, 'non-physical-branch': 14, 'nonconverged': 15} |


## Failure onset (where each fresh non-physical landing is first visible)

The first stored sample of a transient is the engine's initial solution at VDD = 0 V, taken before any integration step. A landing is *born out of bounds* when a saved node is already outside the checker's node bounds at that sample, and *departs later* when every saved node starts inside and one leaves during the run. Descriptive only: no status depends on it.

| setting | non-physical landings | born out of bounds | clean start, departed later | physical landings | of those, clean at the first sample |
|---|---|---|---|---|---|
| baseline | 17 | 8 | 9 | 28 | 24 |
| trtol7 | 11 | 7 | 4 | 16 | 15 |
| reltol2e-4 | 14 | 7 | 7 | 16 | 15 |

- Born out of bounds at the first sample, `baseline` (8): `ss_27c_2.97v`, `ss_27c_3.30v`, `ss_27c_3.63v`, `ff_27c_2.97v`, `ff_27c_3.30v`, `ff_27c_3.63v`, `fs_125c_3.30v`, `fs_125c_3.63v`.
- Born out of bounds at the first sample, `trtol7` (7): `ss_27c_2.97v`, `ss_27c_3.30v`, `ff_27c_2.97v`, `ff_27c_3.30v`, `ff_27c_3.63v`, `sf_27c_2.97v`, `sf_27c_3.63v`.
- Born out of bounds at the first sample, `reltol2e-4` (7): `ss_27c_2.97v`, `ss_27c_3.30v`, `ss_27c_3.63v`, `sf_27c_2.97v`, `sf_27c_3.63v`, `fs_125c_2.97v`, `fs_125c_3.63v`.
- Clean start, departed later, `baseline` (9): `tt_27c_3.30v`, `tt_27c_3.63v`, `ss_-40c_2.97v`, `ss_-40c_3.30v`, `ff_-40c_2.97v`, `ff_-40c_3.30v`, `sf_-40c_2.97v`, `sf_-40c_3.63v`, `fs_-40c_3.63v`.
- Clean start, departed later, `trtol7` (4): `tt_-40c_3.63v`, `tt_27c_3.63v`, `ss_125c_3.30v`, `sf_-40c_3.63v`.
- Clean start, departed later, `reltol2e-4` (7): `tt_27c_3.30v`, `tt_125c_3.63v`, `sf_-40c_2.97v`, `sf_125c_3.30v`, `fs_-40c_3.30v`, `fs_27c_2.97v`, `fs_27c_3.63v`.
- Corners born out of bounds under at least one fresh setting: 11; of those, physical under another setting: `fs_125c_2.97v` (baseline), `sf_27c_2.97v` (baseline), `sf_27c_3.63v` (baseline).
- 6 physical landing(s) under the fresh settings started with a saved node out of bounds and recovered.
- First stored sample differs across the fresh settings (baseline, trtol7, reltol2e-4) at 2 corner(s): `fs_125c_2.97v`, `fs_125c_3.63v`.
- Corners lacking comparable onset data across every fresh setting (28): `tt_-40c_3.30v` (missing trtol7), `tt_27c_2.97v` (missing trtol7), `tt_125c_2.97v` (missing trtol7), `tt_125c_3.30v` (missing trtol7, reltol2e-4), `tt_125c_3.63v` (missing trtol7), `ss_27c_3.63v` (missing trtol7), `ss_125c_2.97v` (missing trtol7, reltol2e-4), `ss_125c_3.30v` (missing reltol2e-4), `ss_125c_3.63v` (missing trtol7, reltol2e-4), `ff_-40c_2.97v` (missing reltol2e-4), `ff_-40c_3.30v` (missing trtol7, reltol2e-4), `ff_-40c_3.63v` (missing reltol2e-4), `ff_27c_2.97v` (missing reltol2e-4), `ff_27c_3.30v` (missing reltol2e-4), `ff_27c_3.63v` (missing reltol2e-4), `ff_125c_2.97v` (missing reltol2e-4), `ff_125c_3.30v` (missing reltol2e-4), `ff_125c_3.63v` (missing reltol2e-4), `sf_125c_3.63v` (missing reltol2e-4), `fs_-40c_2.97v` (missing trtol7), `fs_-40c_3.30v` (missing trtol7), `fs_-40c_3.63v` (missing trtol7), `fs_27c_2.97v` (missing trtol7), `fs_27c_3.30v` (missing trtol7), `fs_27c_3.63v` (missing trtol7), `fs_125c_2.97v` (missing trtol7), `fs_125c_3.30v` (missing trtol7, reltol2e-4), `fs_125c_3.63v` (missing trtol7).
- Graded without an onset block: none.
- No complete pair of fresh grids: `baseline` 28/45 `ok`; `trtol7` 16/45 `ok`; `reltol2e-4` 16/45 `ok`; `ok` in every fresh setting: 5. The predeclared rule releases no maximum and no ceiling is proposed.

## Nominal corner (`tt_27c_3.30v`)
- E10 original: `non-physical-branch` (-1547.102 uA).
- Prior record classification: **unresolved**.
- `old_baseline`: `non-physical-branch` (-1547.102 uA) — v(ptat) in [-2.024, -2.024] V outside [-0.30, 3.80]; settled total supply current -0.001547 A <= 0; sub-cell temp_core settled supply current -0.001567 A < -1e-09
- `old_trtol7`: `nonconverged` (- uA) — no waveform retrieved: klt:measurement,timeout
- `old_reltol2e-4`: `non-physical-branch` (-3201.600 uA) — settled total supply current -0.003202 A <= 0; sub-cell temp_core settled supply current -0.003221 A < -1e-09
- `baseline`: `non-physical-branch` (-1547.102 uA) — v(ptat) in [-2.024, -2.024] V outside [-0.30, 3.80]; v(xdut.xtemp.n2) in [-0.935, -0.935] V outside [-0.30, 3.80]; v(xdut.xtemp.nz) in [1.787e+08, 2.187e+08] V outside [-0.30, 3.80]; v(xdut.xtemp.pg) in [4.445, 4.445] V outside [-0.30, 3.80]; v(xdut.xtemp.ptat_trim) in [-7120, -7120] V outside [-0.30, 3.80]; v(xdut.xtemp.xr2.t1) in [-2.371, -2.371] V outside [-0.30, 3.80]; v(xdut.xtemp.xr2.t2) in [-7119, -7119] V outside [-0.30, 3.80]; v(xdut.xtemp.xr2trim.t1) in [-7120, -7120] V outside [-0.30, 3.80]; v(xdut.xtemp.xrz.t1) in [1.787e+08, 2.187e+08] V outside [-0.30, 3.80]; v(xdut.xtemp.xrz.t2) in [-1.16, -1.16] V outside [-0.30, 3.80]; settled total supply current -0.001547 A <= 0; sub-cell temp_core settled supply current -0.001567 A < -1e-09
- `trtol7`: `ok` (23.243 uA)
- `reltol2e-4`: `non-physical-branch` (-3201.600 uA) — v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#body) in [4.554, 4.554] V outside [-0.30, 3.80]; v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#dbody) in [4.554, 4.554] V outside [-0.30, 3.80]; v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#sbody) in [4.554, 4.554] V outside [-0.30, 3.80]; v(m.xdut.xtemp.xmi2.msky130_fd_pr__pfet_g5v0d10v5#body) in [4.594, 4.594] V outside [-0.30, 3.80]; v(m.xdut.xtemp.xmi2.msky130_fd_pr__pfet_g5v0d10v5#dbody) in [4.653, 4.653] V outside [-0.30, 3.80]; v(m.xdut.xtemp.xmi2.msky130_fd_pr__pfet_g5v0d10v5#sbody) in [4.574, 4.574] V outside [-0.30, 3.80]; v(xdut.xtemp.n1) in [3.881, 3.881] V outside [-0.30, 3.80]; v(xdut.xtemp.n2) in [5.771, 5.771] V outside [-0.30, 3.80]; v(xdut.xtemp.nt) in [4.554, 4.554] V outside [-0.30, 3.80]; v(xdut.xtemp.nz) in [-2.195e+08, -1.793e+08] V outside [-0.30, 3.80]; v(xdut.xtemp.pg) in [-0.8394, -0.8394] V outside [-0.30, 3.80]; v(xdut.xtemp.xrz.t1) in [-2.195e+08, -1.793e+08] V outside [-0.30, 3.80]; v(xdut.xtemp.xrz.t2) in [5.997, 5.997] V outside [-0.30, 3.80]; settled total supply current -0.003202 A <= 0; sub-cell temp_core settled supply current -0.003221 A < -1e-09
- Combined classification: **recovered-solver-sensitive** (physical settled landing in ['trtol7']; not ok: {'old_baseline': 'non-physical-branch', 'old_reltol2e-4': 'non-physical-branch', 'baseline': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'}; no result: ['old_trtol7'] (existence only; cause of the original artifact not established)).
- Same-campaign fresh-runs classification: **recovered-solver-sensitive** (physical settled landing in ['trtol7']; not ok: {'baseline': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'} (existence only; cause of the original artifact not established)).

## Inspected corners

- Largest `ok` current of the original record: `ff_-40c_3.63v` (36.504 uA).
- `tt_27c_3.30v`: original non-physical-branch (-1547.102 uA); joined by corner ID: `old_baseline` non-physical-branch -1547.102; `old_trtol7` nonconverged -; `old_reltol2e-4` non-physical-branch -3201.600; `baseline` non-physical-branch -1547.102; `trtol7` ok 23.243; `reltol2e-4` non-physical-branch -3201.600.
- `ff_-40c_3.63v`: original ok (36.504 uA); joined by corner ID: `old_baseline` ok 36.504; `old_trtol7` ok 36.504; `old_reltol2e-4` non-physical-branch -1144.061; `baseline` ok 36.504; `trtol7` ok 36.504; `reltol2e-4` nonconverged -.

**`tt_27c_3.30v`**

- `baseline`: `non-physical-branch`, -1547.102 uA; window-to-window drift 9.17e-06, trailing pk-pk 7.39e-06, VDD 3.3 V, RESETn 3.014 V.
  - non-physical: v(ptat) in [-2.024, -2.024] V outside [-0.30, 3.80]
  - non-physical: v(xdut.xtemp.n2) in [-0.935, -0.935] V outside [-0.30, 3.80]
  - non-physical: v(xdut.xtemp.nz) in [1.787e+08, 2.187e+08] V outside [-0.30, 3.80]
  - non-physical: v(xdut.xtemp.pg) in [4.445, 4.445] V outside [-0.30, 3.80]
  - non-physical: v(xdut.xtemp.ptat_trim) in [-7120, -7120] V outside [-0.30, 3.80]
  - ... 7 more in the JSON twin.
  - First stored sample (t = 0 s): every saved node inside the bounds; `-i(BVDD)` there = -4.787e-30 A; sha256 `a55fb8bc604af7837b073bc52ca1b02d89c2e16350ee7f3012ab789a2e5623c6`.
  - Out of bounds in the trailing window after starting or returning inside (10): `v(ptat)`, `v(xdut.xtemp.n2)`, `v(xdut.xtemp.nz)`, `v(xdut.xtemp.pg)`, `v(xdut.xtemp.ptat_trim)`, `v(xdut.xtemp.xr2.t1)`, `v(xdut.xtemp.xr2.t2)`, `v(xdut.xtemp.xr2trim.t1)`, `v(xdut.xtemp.xrz.t1)`, `v(xdut.xtemp.xrz.t2)`.
  - Earliest final departure: `v(ptat)` at t = 0.002711 s (-1.176 V).
- `trtol7`: `ok`, 23.243 uA; window-to-window drift 2.04e-12, trailing pk-pk 2.95e-10, VDD 3.3 V, RESETn 3.014 V.
  - First stored sample (t = 0 s): every saved node inside the bounds; `-i(BVDD)` there = -4.787e-30 A; sha256 `a55fb8bc604af7837b073bc52ca1b02d89c2e16350ee7f3012ab789a2e5623c6`.
- `reltol2e-4`: `non-physical-branch`, -3201.600 uA; window-to-window drift 7.35e-06, trailing pk-pk 5.84e-06, VDD 3.3 V, RESETn 3.014 V.
  - non-physical: v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#body) in [4.554, 4.554] V outside [-0.30, 3.80]
  - non-physical: v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#dbody) in [4.554, 4.554] V outside [-0.30, 3.80]
  - non-physical: v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#sbody) in [4.554, 4.554] V outside [-0.30, 3.80]
  - non-physical: v(m.xdut.xtemp.xmi2.msky130_fd_pr__pfet_g5v0d10v5#body) in [4.594, 4.594] V outside [-0.30, 3.80]
  - non-physical: v(m.xdut.xtemp.xmi2.msky130_fd_pr__pfet_g5v0d10v5#dbody) in [4.653, 4.653] V outside [-0.30, 3.80]
  - ... 10 more in the JSON twin.
  - First stored sample (t = 0 s): every saved node inside the bounds; `-i(BVDD)` there = -4.787e-30 A; sha256 `a55fb8bc604af7837b073bc52ca1b02d89c2e16350ee7f3012ab789a2e5623c6`.
  - Out of bounds in the trailing window after starting or returning inside (13): `v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#body)`, `v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#dbody)`, `v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#sbody)`, `v(m.xdut.xtemp.xmi2.msky130_fd_pr__pfet_g5v0d10v5#body)`, `v(m.xdut.xtemp.xmi2.msky130_fd_pr__pfet_g5v0d10v5#dbody)`, `v(m.xdut.xtemp.xmi2.msky130_fd_pr__pfet_g5v0d10v5#sbody)`, `v(xdut.xtemp.n1)`, `v(xdut.xtemp.n2)`, `v(xdut.xtemp.nt)`, `v(xdut.xtemp.nz)`, `v(xdut.xtemp.pg)`, `v(xdut.xtemp.xrz.t1)`, `v(xdut.xtemp.xrz.t2)`.
  - Earliest final departure: `v(m.xdut.xtemp.xmi1.msky130_fd_pr__pfet_g5v0d10v5#body)` at t = 0.002717 s (4.853 V).

**`ff_-40c_3.63v`**

- `baseline`: `ok`, 36.504 uA; window-to-window drift 1.06e-13, trailing pk-pk 1.93e-10, VDD 3.63 V, RESETn 3.266 V.
  - First stored sample (t = 0 s): every saved node inside the bounds; `-i(BVDD)` there = 5.887e-37 A; sha256 `5cba7fe6030b5e11df71656886dee9c2c780133168a91dfe1d49897f76d3e0e7`.
- `trtol7`: `ok`, 36.504 uA; window-to-window drift 7.82e-13, trailing pk-pk 2.00e-10, VDD 3.63 V, RESETn 3.266 V.
  - First stored sample (t = 0 s): every saved node inside the bounds; `-i(BVDD)` there = 5.887e-37 A; sha256 `5cba7fe6030b5e11df71656886dee9c2c780133168a91dfe1d49897f76d3e0e7`.
- `reltol2e-4`: `nonconverged`, - uA; window-to-window drift -, trailing pk-pk -, VDD - V, RESETn - V.

## Classification of the original iq-total exclusions
Counts: {'recovered-solver-sensitive': 9, 'unresolved': 7, 'reproduced-non-physical': 1}
Same-campaign fresh-runs counts: {'recovered-solver-sensitive': 9, 'reproduced-non-physical': 2, 'unresolved': 6}

A `recovered` label records that a physical settled landing exists under a solver setting; it does not prove the original artifact's cause. Unknowns and physical disagreements are preserved.

| point | prior record class | fresh-runs class | combined class | why |
|---|---|---|---|---|
| tt_27c_3.30v | unresolved | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['trtol7']; not ok: {'old_baseline': 'non-physical-branch', 'old_reltol2e-4': 'non-physical-branch', 'baseline': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'}; no result: ['old_trtol7'] (existence only; cause of the original artifact not established) |
| tt_27c_3.63v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['old_reltol2e-4', 'reltol2e-4']; not ok: {'old_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; no result: ['old_trtol7'] (existence only; cause of the original artifact not established) |
| ss_-40c_3.30v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['old_reltol2e-4', 'old_trtol7', 'reltol2e-4', 'trtol7']; not ok: {'old_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| ss_-40c_3.63v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['baseline', 'old_reltol2e-4', 'old_trtol7', 'reltol2e-4', 'trtol7']; not ok: {'old_baseline': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| ss_27c_2.97v | unresolved | reproduced-non-physical | **unresolved** | no run is ok and no graded result from: old_trtol7 |
| ss_27c_3.30v | reproduced-non-physical | reproduced-non-physical | **reproduced-non-physical** | non-physical-branch in every run |
| ss_27c_3.63v | unresolved | unresolved | **unresolved** | no run is ok and no graded result from: old_trtol7, trtol7 |
| ff_-40c_2.97v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['old_reltol2e-4', 'old_trtol7', 'trtol7']; not ok: {'old_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch'}; no result: ['reltol2e-4'] (existence only; cause of the original artifact not established) |
| ff_27c_2.97v | reproduced-non-physical | unresolved | **unresolved** | no run is ok and no graded result from: reltol2e-4 |
| ff_27c_3.30v | reproduced-non-physical | unresolved | **unresolved** | no run is ok and no graded result from: reltol2e-4 |
| ff_27c_3.63v | reproduced-non-physical | unresolved | **unresolved** | no run is ok and no graded result from: reltol2e-4 |
| sf_-40c_2.97v | reproduced-non-physical | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['trtol7']; not ok: {'old_baseline': 'non-physical-branch', 'old_trtol7': 'non-physical-branch', 'old_reltol2e-4': 'non-physical-branch', 'baseline': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| sf_-40c_3.63v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['old_reltol2e-4', 'old_trtol7', 'reltol2e-4']; not ok: {'old_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch', 'trtol7': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| fs_-40c_3.30v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['baseline', 'old_trtol7']; not ok: {'old_baseline': 'non-physical-branch', 'old_reltol2e-4': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'}; no result: ['trtol7'] (existence only; cause of the original artifact not established) |
| fs_-40c_3.63v | reproduced-non-physical | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['reltol2e-4']; not ok: {'old_baseline': 'non-physical-branch', 'old_trtol7': 'non-physical-branch', 'old_reltol2e-4': 'non-physical-branch', 'baseline': 'non-physical-branch'}; no result: ['trtol7'] (existence only; cause of the original artifact not established) |
| fs_125c_3.30v | unresolved | unresolved | **unresolved** | no run is ok and no graded result from: old_trtol7, trtol7, reltol2e-4 |
| fs_125c_3.63v | unresolved | unresolved | **unresolved** | no run is ok and no graded result from: old_trtol7, trtol7 |

## Per-corner baseline-versus-variant table (uA; * = originally excluded)
| point | original | old_baseline | old_trtol7 | old_reltol2e-4 | baseline | trtol7 | reltol2e-4 | ok-landings agree | max rel diff | old_baseline vs baseline | old_trtol7 vs baseline | old_reltol2e-4 vs baseline | trtol7 vs baseline | reltol2e-4 vs baseline |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | ok 24.427 | ok 24.427 | ok 24.427 | ok 24.427 | ok 24.427 | ok 24.427 | ok 24.427 | agree | 1.59e-11 | 2.04e-12 | 8.45e-12 | 2.00e-12 | 2.51e-12 | 7.45e-12 |
| tt_-40c_3.30v | ok 29.237 | ok 29.237 | ok 29.237 | ok 29.237 | ok 29.237 | nonconverged - | ok 29.237 | agree | 3.62e-12 | 4.58e-13 | 3.62e-12 | 2.90e-12 | - | 3.07e-12 |
| tt_-40c_3.63v | ok 34.515 | ok 34.515 | ok 34.515 | ok 34.515 | ok 34.515 | non-physical-branch -5882.152 | ok 34.515 | agree | 5.60e-12 | 1.52e-12 | 4.59e-12 | 6.51e-13 | - | 1.01e-12 |
| tt_27c_2.97v | ok 19.878 | ok 19.878 | nonconverged - | ok 19.878 | ok 19.878 | nonconverged - | ok 19.878 | agree | 5.05e-12 | 2.55e-12 | - | 2.50e-12 | - | 2.32e-12 |
| tt_27c_3.30v* | non-physical-branch -1547.102 | non-physical-branch -1547.102 | nonconverged - | non-physical-branch -3201.600 | non-physical-branch -1547.102 | ok 23.243 | non-physical-branch -3201.600 | n/a (<2 ok) | - | - | - | - | - | - |
| tt_27c_3.63v* | non-physical-branch -7776.200 | non-physical-branch -7776.200 | nonconverged - | ok 26.925 | non-physical-branch -7776.200 | non-physical-branch -1382.570 | ok 26.925 | agree | 3.41e-12 | - | - | - | - | - |
| tt_125c_2.97v | ok 17.111 | ok 17.111 | nonconverged - | unsettled 16.877 | ok 17.111 | nonconverged - | ok 17.111 | agree | 4.86e-12 | 4.86e-12 | - | - | - | 1.41e-12 |
| tt_125c_3.30v | ok 19.362 | ok 19.362 | nonconverged - | ok 19.362 | ok 19.362 | nonconverged - | nonconverged - | agree | 4.14e-12 | 4.14e-12 | - | 2.04e-12 | - | - |
| tt_125c_3.63v | ok 21.813 | ok 21.813 | nonconverged - | unsettled 21.560 | ok 21.813 | nonconverged - | non-physical-branch -1598.054 | agree | 2.62e-12 | 2.62e-12 | - | - | - | - |
| ss_-40c_2.97v | ok 23.094 | ok 23.094 | ok 23.094 | ok 23.094 | non-physical-branch 23.097 | ok 23.094 | ok 23.094 | agree | 1.13e-11 | - | - | - | - | - |
| ss_-40c_3.30v* | non-physical-branch -4666.624 | non-physical-branch -4666.624 | ok 27.638 | ok 27.638 | non-physical-branch -6199.616 | ok 27.638 | ok 27.638 | agree | 5.09e-12 | - | - | - | - | - |
| ss_-40c_3.63v* | non-physical-branch -1232.266 | non-physical-branch -1232.266 | ok 32.629 | ok 32.629 | ok 32.629 | ok 32.629 | ok 32.629 | agree | 6.58e-12 | - | 5.47e-12 | 4.97e-13 | 1.63e-13 | 6.08e-12 |
| ss_27c_2.97v* | non-physical-branch -4675.618 | non-physical-branch -4675.618 | nonconverged - | non-physical-branch 18.913 | non-physical-branch -4675.618 | non-physical-branch 3345.142 | non-physical-branch 18.913 | n/a (<2 ok) | - | - | - | - | - | - |
| ss_27c_3.30v* | non-physical-branch 22.097 | non-physical-branch 22.097 | non-physical-branch -1582.147 | non-physical-branch -1582.144 | non-physical-branch 22.097 | non-physical-branch -1582.159 | non-physical-branch -1582.144 | n/a (<2 ok) | - | - | - | - | - | - |
| ss_27c_3.63v* | non-physical-branch -4668.941 | non-physical-branch -4668.941 | nonconverged - | non-physical-branch 25.586 | non-physical-branch -4668.941 | nonconverged - | non-physical-branch 25.586 | n/a (<2 ok) | - | - | - | - | - | - |
| ss_125c_2.97v | ok 16.424 | ok 16.424 | nonconverged - | nonconverged - | ok 16.424 | nonconverged - | nonconverged - | agree | 6.00e-12 | 6.00e-12 | - | - | - | - |
| ss_125c_3.30v | ok 18.554 | ok 18.554 | nonconverged - | nonconverged - | ok 18.554 | non-physical-branch -1755.800 | nonconverged - | agree | 4.04e-12 | 4.04e-12 | - | - | - | - |
| ss_125c_3.63v | ok 20.875 | ok 20.875 | nonconverged - | nonconverged - | ok 20.875 | nonconverged - | nonconverged - | agree | 1.24e-13 | 1.24e-13 | - | - | - | - |
| ff_-40c_2.97v* | non-physical-branch -5276.614 | non-physical-branch -5276.614 | ok 25.827 | ok 25.827 | non-physical-branch -4668.476 | ok 25.827 | nonconverged - | agree | 5.86e-12 | - | - | - | - | - |
| ff_-40c_3.30v | ok 30.919 | ok 30.919 | ok 30.919 | ok 30.919 | non-physical-branch 30.927 | nonconverged - | nonconverged - | agree | 8.71e-12 | - | - | - | - | - |
| ff_-40c_3.63v | ok 36.504 | ok 36.504 | ok 36.504 | non-physical-branch -1144.061 | ok 36.504 | ok 36.504 | nonconverged - | agree | 2.16e-12 | 1.15e-13 | 1.78e-12 | - | 3.73e-13 | - |
| ff_27c_2.97v* | non-physical-branch -6206.566 | non-physical-branch -6206.566 | non-physical-branch -12591.611 | non-physical-branch -6206.566 | non-physical-branch -6206.566 | non-physical-branch -6206.566 | nonconverged - | n/a (<2 ok) | - | - | - | - | - | - |
| ff_27c_3.30v* | non-physical-branch -7737.648 | non-physical-branch -7737.648 | non-physical-branch -6202.885 | non-physical-branch -11573.251 | non-physical-branch -7737.648 | non-physical-branch -6202.885 | nonconverged - | n/a (<2 ok) | - | - | - | - | - | - |
| ff_27c_3.63v* | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -6198.869 | nonconverged - | n/a (<2 ok) | - | - | - | - | - | - |
| ff_125c_2.97v | ok 17.863 | ok 17.863 | ok 17.863 | ok 17.863 | ok 17.863 | ok 17.863 | nonconverged - | agree | 7.52e-12 | 4.88e-12 | 1.98e-12 | 7.52e-12 | 4.49e-12 | - |
| ff_125c_3.30v | ok 20.256 | ok 20.256 | ok 20.256 | ok 20.256 | ok 20.256 | ok 20.256 | nonconverged - | agree | 4.15e-12 | 1.92e-12 | 2.21e-12 | 1.94e-12 | 1.78e-12 | - |
| ff_125c_3.63v | ok 22.861 | ok 22.861 | ok 22.861 | non-physical-branch -4671.952 | ok 22.861 | ok 22.861 | nonconverged - | agree | 4.43e-12 | 2.85e-12 | 2.52e-12 | - | 4.43e-12 | - |
| sf_-40c_2.97v* | non-physical-branch -6202.218 | non-physical-branch -6202.218 | non-physical-branch -6202.218 | non-physical-branch 25.154 | non-physical-branch -6202.218 | ok 25.150 | non-physical-branch 25.154 | n/a (<2 ok) | - | - | - | - | - | - |
| sf_-40c_3.30v | ok 30.043 | ok 30.043 | non-physical-branch -963.144 | ok 30.043 | ok 30.043 | ok 30.043 | ok 30.043 | agree | 7.49e-12 | 1.51e-13 | - | 3.48e-12 | 4.01e-12 | 1.60e-12 |
| sf_-40c_3.63v* | non-physical-branch -2703.334 | non-physical-branch -2703.334 | ok 35.403 | ok 35.403 | non-physical-branch -2703.334 | non-physical-branch -2071.483 | ok 35.403 | agree | 4.41e-12 | - | - | - | - | - |
| sf_27c_2.97v | ok 20.405 | ok 20.405 | ok 20.405 | non-physical-branch -6207.070 | ok 20.405 | non-physical-branch -6357.002 | non-physical-branch -6207.070 | agree | 5.18e-12 | 5.18e-12 | 3.41e-12 | - | - | - |
| sf_27c_3.30v | ok 23.826 | ok 23.826 | ok 23.826 | ok 23.826 | ok 23.826 | ok 23.826 | ok 23.826 | agree | 5.58e-12 | 2.44e-12 | 1.56e-12 | 4.02e-12 | 2.18e-12 | 7.51e-13 |
| sf_27c_3.63v | ok 27.565 | ok 27.565 | ok 27.565 | nonconverged - | ok 27.565 | non-physical-branch -1337.658 | non-physical-branch -6031.014 | agree | 1.12e-12 | 1.12e-12 | 1.63e-13 | - | - | - |
| sf_125c_2.97v | ok 17.491 | ok 17.491 | ok 17.491 | nonconverged - | ok 17.491 | ok 17.491 | ok 17.491 | agree | 5.13e-12 | 3.70e-13 | 3.68e-12 | - | 1.45e-12 | 1.45e-12 |
| sf_125c_3.30v | ok 19.780 | ok 19.780 | ok 19.780 | nonconverged - | ok 19.780 | ok 19.780 | non-physical-branch -1694.148 | agree | 6.51e-12 | 2.14e-12 | 3.16e-12 | - | 4.37e-12 | - |
| sf_125c_3.63v | ok 22.267 | ok 22.267 | non-physical-branch -4672.049 | ok 22.267 | ok 22.267 | ok 22.267 | nonconverged - | agree | 1.41e-12 | 6.44e-13 | - | 3.05e-13 | 1.41e-12 | - |
| fs_-40c_2.97v | ok 23.695 | ok 23.695 | ok 23.695 | non-physical-branch -3076.684 | ok 23.695 | nonconverged - | ok 23.695 | agree | 5.46e-12 | 2.42e-12 | 1.92e-12 | - | - | 3.04e-12 |
| fs_-40c_3.30v* | non-physical-branch -6124.676 | non-physical-branch -6124.676 | ok 28.421 | non-physical-branch -2901.407 | ok 28.421 | nonconverged - | non-physical-branch -6198.832 | agree | 1.09e-11 | - | 1.09e-11 | - | - | - |
| fs_-40c_3.63v* | non-physical-branch -1239.155 | non-physical-branch -1239.155 | non-physical-branch -6193.523 | non-physical-branch -2717.870 | non-physical-branch -2717.885 | nonconverged - | ok 33.616 | n/a (<2 ok) | - | - | - | - | - | - |
| fs_27c_2.97v | ok 19.344 | ok 19.344 | nonconverged - | non-physical-branch -6436.512 | ok 19.344 | nonconverged - | non-physical-branch -1361.752 | agree | 0.00e+00 | 0.00e+00 | - | - | - | - |
| fs_27c_3.30v | ok 22.651 | ok 22.651 | nonconverged - | ok 22.651 | ok 22.651 | nonconverged - | ok 22.651 | agree | 9.17e-12 | 1.61e-12 | - | 3.65e-12 | - | 5.52e-12 |
| fs_27c_3.63v | ok 26.277 | ok 26.277 | nonconverged - | non-physical-branch 26.290 | ok 26.277 | nonconverged - | non-physical-branch 26.290 | agree | 5.09e-12 | 5.09e-12 | - | - | - | - |
| fs_125c_2.97v | ok 16.732 | ok 16.732 | non-physical-branch -3550.570 | ok 16.732 | ok 16.732 | nonconverged - | non-physical-branch -1880.431 | agree | 5.36e-12 | 5.36e-12 | - | 3.66e-12 | - | - |
| fs_125c_3.30v* | non-physical-branch -1760.862 | non-physical-branch -1760.862 | nonconverged - | unsettled 18.699 | non-physical-branch -1760.862 | nonconverged - | nonconverged - | n/a (<2 ok) | - | - | - | - | - | - |
| fs_125c_3.63v* | non-physical-branch -6327.092 | non-physical-branch -6327.092 | nonconverged - | non-physical-branch -1633.766 | non-physical-branch -6327.092 | nonconverged - | non-physical-branch -1633.766 | n/a (<2 ok) | - | - | - | - | - | - |

## Baseline replicate vs original record
- 26 corners are `ok` in both (`baseline` vs E10); max relative current difference 5.996e-12; status differs from the original record at 4 corner(s): ss_-40c_2.97v, ss_-40c_3.63v, ff_-40c_3.30v, fs_-40c_3.30v.

## Current sign and units check (independent `-i(BVDD)` integration over 25-30 ms)
- `baseline` / `ff_-40c_3.63v` (`ok`, 501 samples in [0.025, 0.03] s): independent trapezoid mean of `-i(BVDD)` = `3.650437412e-05` A, `iq_checker.grade` = `3.650437412e-05` A (|diff| = `0.000e+00` A), rendered = `36.504` uA (`A * 1e6`); klt envelope `iq_trail_neg` = `-3.65044e-05` A (opposite sign: True; relative diff vs `-iq_trail_neg`: `7.089e-07`).
- `trtol7` / `tt_27c_3.30v` (`ok`, 501 samples in [0.025, 0.03] s): independent trapezoid mean of `-i(BVDD)` = `2.324263653e-05` A, `iq_checker.grade` = `2.324263653e-05` A (|diff| = `0.000e+00` A), rendered = `23.243` uA (`A * 1e6`); klt envelope `iq_trail_neg` = `-2.32426e-05` A (opposite sign: True; relative diff vs `-iq_trail_neg`: `1.572e-06`).
- `reltol2e-4` / `fs_-40c_2.97v` (`ok`, 501 samples in [0.025, 0.03] s): independent trapezoid mean of `-i(BVDD)` = `2.369510959e-05` A, `iq_checker.grade` = `2.369510959e-05` A (|diff| = `0.000e+00` A), rendered = `23.695` uA (`A * 1e6`); klt envelope `iq_trail_neg` = `-2.36951e-05` A (opposite sign: True; relative diff vs `-iq_trail_neg`: `4.048e-07`).

## Limitations (stated, not hidden)
- Natural-release iq-total only; forced-low por-iq contention and the definition of incremental temp-iq (DR-006 blockers) are not addressed.
- 6 compared solver runs (3 fresh in this campaign) are a bounded sample, not an exhaustive sweep; a point that is non-physical in all runs is `reproduced-non-physical` for THESE settings only.
- A passing variant shows that a physical settled landing exists under that setting; it does not by itself prove the cause of the original artifact.
- The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin); the verdict is recorded as `pdk.fleet_matches_pin`. That comparison is of commits only, so an equal open_pdks commit is not proof that the runner's model library is byte-identical to this host's -- it identifies the open_pdks build, not a hash of the `sky130.lib.spice` the runner loaded, and the only model-library hash a klt report carries (`environment.models_lib_sha256`) is client-scope (`models_lib_sha256_scope: "client"`), taken on the submitting host, so it is not fleet-side evidence about the runner's library; the fleet model library itself is therefore still assumed, not verified, to match this host's.
- Constant-VDD settled current only (supply-ramp behavior is out of scope); no mismatch Monte Carlo; no ll/hh axis; no ceiling is proposed.
- 33 of 135 fresh point-runs (55 of 270 including joined controls) produced no settled-window value (see the table; these are explicit unknowns).
- The failure-onset split says where a non-physical state is first visible in the saved waveform. A first stored sample that is already out of bounds is an observation about the transient's starting point, not a demonstrated cause of the landing: no other starting point was tried, so whether a physical initial solution would land physically is untested.
- PDK re-qualification of `20261011-073715-9d8605a-solver-sensitivity` (issue #679): the circuit is the DUT as committed at `df855239502ae41723ba4b5c0563ab1986f77231` (sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11`, the superseded record's circuit revision), so a difference from that record is the PDK (and engine) change alone; the as-drawn DUT has since moved on (#455), and these figures are not a measurement of the working tree's design.

## Links
- record: `sim/iq-top/records/20261219-212441-5ef33d12-solver-sensitivity.md`
- json: `sim/iq-top/records/20261219-212441-5ef33d12-solver-sensitivity.json`
- artifact_manifest: `manifests/artifacts/iq-top-20261219-212441-5ef33d12-solver-sensitivity.manifest.json`
- artifact_summary: `manifests/artifacts/iq-top-20261219-212441-5ef33d12-solver-sensitivity.summary.md`
- netlist_snapshots: `sim/iq-top/netlist-snapshots/20261219-212441-5ef33d12-solver-sensitivity/`
- driver: `sim/iq-top/run_iq_sensitivity.py`
- manifest: `sim/iq-top/netlist-snapshots/20261219-212441-5ef33d12-solver-sensitivity/experiment.json`
- original_record: `sim/iq-top/records/20261009-191705-df85523.md`
- control_record: `sim/iq-top/records/20261011-073715-9d8605a-solver-sensitivity.md`
- **Timestamp / author**: 2026-12-19T21:24:41Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: 20261011-073715-9d8605a-solver-sensitivity

Written by `sim/iq-top/run_iq_sensitivity.py record`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
