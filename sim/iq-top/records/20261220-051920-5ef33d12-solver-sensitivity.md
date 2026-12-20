# Record 20261220-051920-5ef33d12-solver-sensitivity

- **Record ID**: 20261220-051920-5ef33d12-solver-sensitivity
- **Experiment**: `iq-top` — Solver-sensitivity follow-up of the natural-release iq-total state (45-point grid; fresh baseline, trtol7, reltol2e-4 joined to 20261011-073715-9d8605a-solver-sensitivity)
- **Claim**: PDK re-qualification of `20261219-212441-5ef33d12-solver-sensitivity` (issue #679): solver settings baseline, trtol7, reltol2e-4 on the DUT as committed at `df855239502ae41723ba4b5c0563ab1986f77231` (sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11`, the revision selected with `--dut-revision`; whether it equals the superseded record's circuit is established by the deck comparison, not assumed); versus `20261219-212441-5ef33d12-solver-sensitivity` its provenance blocks show changed: nothing (unchanged: host ngspice, fleet ngspice, xschem, open_pdks); solver settings versus `20261219-212441-5ef33d12-solver-sensitivity` (variants it ran: baseline, old_baseline, old_reltol2e-4, old_trtol7, reltol2e-4, trtol7): `baseline` (method=gear trtol=50) has the same effective options as its `baseline`; `trtol7` (method=gear trtol=7) has the same effective options as its `trtol7`; `reltol2e-4` (method=gear trtol=50 reltol=2e-4) has the same effective options as its `reltol2e-4`; whether the circuit is unchanged is stated only by the deck comparison. Issue #679 / DR-006. Compare natural-release iq-total for baseline, trtol7, reltol2e-4 on the DUT as committed at `df855239502ae41723ba4b5c0563ab1986f77231` (sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11`, the revision selected with `--dut-revision`) under the predeclared 1 % rule. Historical columns come from E10 and `20261011-073715-9d8605a-solver-sensitivity`. The specification decision is recorded separately.
- **Netlist provenance**: schematic (`sim/iq-top/testbench/tb_temp_por_iq_total.sch`; DUT `design/netlist/temp_por_top.spice`, sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11`, read with `git show` at committed revision `df855239502ae41723ba4b5c0563ab1986f77231` -- not the working tree's copy (issue #679; versus `20261219-212441-5ef33d12-solver-sensitivity` its provenance blocks show changed: nothing (unchanged: host ngspice, fleet ngspice, xschem, open_pdks); the circuit is held: each saved deck's DUT section is byte-identical to the superseded record's committed snapshot))
- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches sim/pdk.json pin); models `libs.tech/combined/sky130.lib.spice (resolved on the runner as /opt/pdk/sky130A/...)`
- **Tools**: ngspice-47 : Circuit level simulation program (host; the grid ran on the fleet); XSCHEM V3.4.7; Linux 7.0.0-44-generic x86_64
- **Repo state**: `4c3b2807` on `feature/issue-679` (clean working tree)
- **Deck vs. the superseded record's committed snapshot** (same DUT section is the like-for-like check, issue #679):
  - `baseline.netlist.spice`: DUT section **byte-identical**; testbench section identical.
  - `reltol2e-4.netlist.spice`: DUT section **byte-identical**; testbench section identical.
  - `trtol7.netlist.spice`: DUT section **byte-identical**; testbench section identical.
- **Source revision of the first submissions**: `5ef33d12` on `feature/issue-679` (working tree dirty at submit time: False); record written at `4c3b2807` (dirty: False); `capacity_wait_s=600.0` on initial submit. Each deck/request is identified by the sha256 values below.
- **Fleet PDK commit**: The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin); the verdict is recorded as `pdk.fleet_matches_pin`. That comparison is of commits only, so an equal open_pdks commit is not proof that the runner's model library is byte-identical to this host's -- it identifies the open_pdks build, not a hash of the `sky130.lib.spice` the runner loaded, and the only model-library hash a klt report carries (`environment.models_lib_sha256`) is client-scope (`models_lib_sha256_scope: "client"`), taken on the submitting host, so it is not fleet-side evidence about the runner's library; the host pin is f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7.
- **Fleet**: fresh jobs {'baseline': {'tt': 'klt-sim-8fd8ab5bbb47', 'ss': 'klt-sim-28e52c1ca5a0', 'ff': 'klt-sim-f3e7f5f6bd7a', 'sf': 'klt-sim-b99611d54fc6', 'fs': 'klt-sim-e28bf8063455'}, 'trtol7': {'tt': 'klt-sim-fd154c15c832', 'ss': 'klt-sim-8ffd44a429b2', 'ff': 'klt-sim-c8939ea70d9b', 'sf': 'klt-sim-9570f19958de', 'fs': 'klt-sim-9e756442f374'}, 'reltol2e-4': {'tt': 'klt-sim-6a19a66e5ad3', 'ss': 'klt-sim-f24263a137f1', 'ff': 'klt-sim-073d621c2599', 'sf': 'klt-sim-e1a4b7fd1a8d', 'fs': 'klt-sim-39d60b5bd765'}}; runner klt 0.10.0; fleet ngspice ngspice-47; client klt 0.10.8.dev231+g8dc62a87db67; capacity_wait_s=600.0; batch.runner_version_check=warn
- **Control record joined by corner ID**: `20261011-073715-9d8605a-solver-sensitivity` (`sim/iq-top/records/20261011-073715-9d8605a-solver-sensitivity.json`; DUT sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11`; host PDK pin `c6d73a35f524070e85faff4a6a9eef49553ebc2b`; fleet ngspice `ngspice-46`; loaded variants {'old_baseline': 'baseline', 'old_reltol2e-4': 'reltol2e-4', 'old_trtol7': 'trtol7'})
- **Statistical convention**: N/A (corner-matrix measurement)
- **Citation lineage**: cite this record together with the append-only corrections that stand for `20261219-212441-5ef33d12-solver-sensitivity` and for the original record's other successor(s) (`20261219-190229-5ef33d12`): `20261219-224000-5ef33d12-correction`, `20261219-224001-5ef33d12-solver-sensitivity-correction`; their text corrections carry over.

## Variants (only the testbench `.options` line differs within a campaign)
| variant | source | `.options` | deck sha256 | request sha256 | outcome | job id |
|---|---|---|---|---|---|---|
| old_baseline | control `20261011-073715-9d8605a-solver-sensitivity` (baseline) | `inherited testbench line (not recorded)` | `85714bdbfdea78eb7b08c74c632288e9ead07f85167b425be7a69eccfc2f290e` | `aa01f8185f124452c3df8cfd8874ff9d93afea75dae62e8b4257b5eaadf383ae` | pass | klt-sim-d3e4430a7592 |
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
| baseline | fleet run directory `iq-e12-recovery-679-20261220-031708`, wait=600s | `method=gear trtol=50 (inherited testbench line)` | `-` | `-` | {'ff': 'pass', 'fs': 'pass', 'sf': 'pass', 'ss': 'pass', 'tt': 'pass'} | {'ff': 'klt-sim-f3e7f5f6bd7a', 'fs': 'klt-sim-e28bf8063455', 'sf': 'klt-sim-b99611d54fc6', 'ss': 'klt-sim-28e52c1ca5a0', 'tt': 'klt-sim-8fd8ab5bbb47'} |
|  |  | baseline/split-ff (45-point grid split into one request per MOS corner) | `58b973fed57c2bfa75a6012e4f59625effc67dbf0a43dd977cac4ac07b9755f1` | `bd2cd4c8f823ec233c4f83633896457890840cfca72e3d68ddae557c64d247f9` | | |
|  |  | baseline/split-fs (45-point grid split into one request per MOS corner) | `58b973fed57c2bfa75a6012e4f59625effc67dbf0a43dd977cac4ac07b9755f1` | `077e37328681e19939b697f758bd6e8f7a1f9a7521b84f328b63325a8f6fd5a3` | | |
|  |  | baseline/split-sf (45-point grid split into one request per MOS corner) | `58b973fed57c2bfa75a6012e4f59625effc67dbf0a43dd977cac4ac07b9755f1` | `500e3bff8c910b5af765df8357b1d0ccf4254bf09fb594769552c60ad9517629` | | |
|  |  | baseline/split-ss (45-point grid split into one request per MOS corner) | `58b973fed57c2bfa75a6012e4f59625effc67dbf0a43dd977cac4ac07b9755f1` | `13c97c0156819c2e79dbd5d4be9465bd6c04d37d82240fac493fd247fe2b94af` | | |
|  |  | baseline/split-tt (45-point grid split into one request per MOS corner) | `58b973fed57c2bfa75a6012e4f59625effc67dbf0a43dd977cac4ac07b9755f1` | `f2a8d0fba56cf228a421f07554a5513edab6a6c14cb8e6ff43ca601508742d7b` | | |
| trtol7 | fleet run directory `iq-e12-recovery-679-20261220-031708`, wait=600s | `method=gear trtol=7` | `-` | `-` | {'ff': 'pass', 'fs': 'pass', 'sf': 'pass', 'ss': 'pass', 'tt': 'pass'} | {'ff': 'klt-sim-c8939ea70d9b', 'fs': 'klt-sim-9e756442f374', 'sf': 'klt-sim-9570f19958de', 'ss': 'klt-sim-8ffd44a429b2', 'tt': 'klt-sim-fd154c15c832'} |
|  |  | trtol7/split-ff (45-point grid split into one request per MOS corner) | `9f2d1a02f9730c91d9530c8062b54eeeb60a57bc687eb7628eaca970d47da8bc` | `bd2cd4c8f823ec233c4f83633896457890840cfca72e3d68ddae557c64d247f9` | | |
|  |  | trtol7/split-fs (45-point grid split into one request per MOS corner) | `9f2d1a02f9730c91d9530c8062b54eeeb60a57bc687eb7628eaca970d47da8bc` | `077e37328681e19939b697f758bd6e8f7a1f9a7521b84f328b63325a8f6fd5a3` | | |
|  |  | trtol7/split-sf (45-point grid split into one request per MOS corner) | `9f2d1a02f9730c91d9530c8062b54eeeb60a57bc687eb7628eaca970d47da8bc` | `500e3bff8c910b5af765df8357b1d0ccf4254bf09fb594769552c60ad9517629` | | |
|  |  | trtol7/split-ss (45-point grid split into one request per MOS corner) | `9f2d1a02f9730c91d9530c8062b54eeeb60a57bc687eb7628eaca970d47da8bc` | `13c97c0156819c2e79dbd5d4be9465bd6c04d37d82240fac493fd247fe2b94af` | | |
|  |  | trtol7/split-tt (45-point grid split into one request per MOS corner) | `9f2d1a02f9730c91d9530c8062b54eeeb60a57bc687eb7628eaca970d47da8bc` | `f2a8d0fba56cf228a421f07554a5513edab6a6c14cb8e6ff43ca601508742d7b` | | |
| reltol2e-4 | fleet run directory `iq-e12-recovery-679-20261220-031708`, wait=600s | `method=gear trtol=50 reltol=2e-4` | `-` | `-` | {'ff': 'pass', 'fs': 'pass', 'sf': 'pass', 'ss': 'pass', 'tt': 'pass'} | {'ff': 'klt-sim-073d621c2599', 'fs': 'klt-sim-39d60b5bd765', 'sf': 'klt-sim-e1a4b7fd1a8d', 'ss': 'klt-sim-f24263a137f1', 'tt': 'klt-sim-6a19a66e5ad3'} |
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
| old_baseline | {'non-physical-branch': 17, 'ok': 28} |
| old_trtol7 | {'non-physical-branch': 9, 'nonconverged': 16, 'ok': 20} |
| old_reltol2e-4 | {'non-physical-branch': 17, 'nonconverged': 6, 'ok': 19, 'unsettled': 3} |
| baseline | {'non-physical-branch': 17, 'ok': 28} |
| trtol7 | {'non-physical-branch': 26, 'ok': 17, 'unsettled': 2} |
| reltol2e-4 | {'non-physical-branch': 22, 'ok': 18, 'unsettled': 5} |

- Corners with >= 2 `ok` landings: 34; of those agree within 1%: 34; disagree: none.
- Corners `ok` in all 6 runs: 2.
- Corners whose status differs between runs: 39 (tt_-40c_3.30v, tt_-40c_3.63v, tt_27c_2.97v, tt_27c_3.30v, tt_27c_3.63v, tt_125c_2.97v, tt_125c_3.30v, tt_125c_3.63v, ss_-40c_2.97v, ss_-40c_3.30v, ss_-40c_3.63v, ss_27c_2.97v, ss_27c_3.63v, ss_125c_2.97v, ss_125c_3.30v, ss_125c_3.63v, ff_-40c_2.97v, ff_-40c_3.30v, ff_-40c_3.63v, ff_125c_2.97v, ff_125c_3.30v, ff_125c_3.63v, sf_-40c_2.97v, sf_-40c_3.30v, sf_-40c_3.63v, sf_27c_2.97v, sf_27c_3.63v, sf_125c_2.97v, sf_125c_3.30v, sf_125c_3.63v, fs_-40c_2.97v, fs_-40c_3.30v, fs_-40c_3.63v, fs_27c_2.97v, fs_27c_3.30v, fs_27c_3.63v, fs_125c_2.97v, fs_125c_3.30v, fs_125c_3.63v).
- Newly failing (`ok` in the original record, not `ok` in some run here): 26; `tt_-40c_3.30v` {'trtol7': 'non-physical-branch'}; `tt_-40c_3.63v` {'trtol7': 'non-physical-branch'}; `tt_27c_2.97v` {'old_trtol7': 'nonconverged', 'trtol7': 'non-physical-branch'}; `tt_125c_2.97v` {'old_reltol2e-4': 'unsettled', 'old_trtol7': 'nonconverged', 'trtol7': 'non-physical-branch'}; `tt_125c_3.30v` {'old_trtol7': 'nonconverged', 'reltol2e-4': 'unsettled', 'trtol7': 'unsettled'}; `tt_125c_3.63v` {'old_reltol2e-4': 'unsettled', 'old_trtol7': 'nonconverged', 'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `ss_-40c_2.97v` {'baseline': 'non-physical-branch'}; `ss_125c_2.97v` {'old_reltol2e-4': 'nonconverged', 'old_trtol7': 'nonconverged', 'reltol2e-4': 'unsettled', 'trtol7': 'unsettled'}; `ss_125c_3.30v` {'old_reltol2e-4': 'nonconverged', 'old_trtol7': 'nonconverged', 'reltol2e-4': 'unsettled', 'trtol7': 'non-physical-branch'}; `ss_125c_3.63v` {'old_reltol2e-4': 'nonconverged', 'old_trtol7': 'nonconverged', 'reltol2e-4': 'unsettled', 'trtol7': 'non-physical-branch'}; `ff_-40c_3.30v` {'baseline': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `ff_-40c_3.63v` {'old_reltol2e-4': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'}; `ff_125c_2.97v` {'reltol2e-4': 'non-physical-branch'}; `ff_125c_3.30v` {'reltol2e-4': 'non-physical-branch'}; `ff_125c_3.63v` {'old_reltol2e-4': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'}; `sf_-40c_3.30v` {'old_trtol7': 'non-physical-branch'}; `sf_27c_2.97v` {'old_reltol2e-4': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `sf_27c_3.63v` {'old_reltol2e-4': 'nonconverged', 'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `sf_125c_2.97v` {'old_reltol2e-4': 'nonconverged'}; `sf_125c_3.30v` {'old_reltol2e-4': 'nonconverged', 'reltol2e-4': 'non-physical-branch'}; `sf_125c_3.63v` {'old_trtol7': 'non-physical-branch', 'reltol2e-4': 'unsettled'}; `fs_-40c_2.97v` {'old_reltol2e-4': 'non-physical-branch'}; `fs_27c_2.97v` {'old_reltol2e-4': 'non-physical-branch', 'old_trtol7': 'nonconverged', 'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `fs_27c_3.30v` {'old_trtol7': 'nonconverged', 'trtol7': 'non-physical-branch'}; `fs_27c_3.63v` {'old_reltol2e-4': 'non-physical-branch', 'old_trtol7': 'nonconverged', 'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `fs_125c_2.97v` {'old_trtol7': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}.
- Same-campaign fresh runs (baseline, trtol7, reltol2e-4) only: >= 2 `ok` at 20 corner(s); agree within 1%: 20; disagree: none; all fresh `ok`: 6.
- Newly failing in fresh runs only (`ok` in E10, not `ok` in baseline, trtol7, reltol2e-4): 23; `tt_-40c_3.30v` {'trtol7': 'non-physical-branch'}; `tt_-40c_3.63v` {'trtol7': 'non-physical-branch'}; `tt_27c_2.97v` {'trtol7': 'non-physical-branch'}; `tt_125c_2.97v` {'trtol7': 'non-physical-branch'}; `tt_125c_3.30v` {'reltol2e-4': 'unsettled', 'trtol7': 'unsettled'}; `tt_125c_3.63v` {'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `ss_-40c_2.97v` {'baseline': 'non-physical-branch'}; `ss_125c_2.97v` {'reltol2e-4': 'unsettled', 'trtol7': 'unsettled'}; `ss_125c_3.30v` {'reltol2e-4': 'unsettled', 'trtol7': 'non-physical-branch'}; `ss_125c_3.63v` {'reltol2e-4': 'unsettled', 'trtol7': 'non-physical-branch'}; `ff_-40c_3.30v` {'baseline': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `ff_-40c_3.63v` {'reltol2e-4': 'non-physical-branch'}; `ff_125c_2.97v` {'reltol2e-4': 'non-physical-branch'}; `ff_125c_3.30v` {'reltol2e-4': 'non-physical-branch'}; `ff_125c_3.63v` {'reltol2e-4': 'non-physical-branch'}; `sf_27c_2.97v` {'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `sf_27c_3.63v` {'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `sf_125c_3.30v` {'reltol2e-4': 'non-physical-branch'}; `sf_125c_3.63v` {'reltol2e-4': 'unsettled'}; `fs_27c_2.97v` {'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `fs_27c_3.30v` {'trtol7': 'non-physical-branch'}; `fs_27c_3.63v` {'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; `fs_125c_2.97v` {'reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch'}.
- Fresh physical, settled ID sets differ at 31 corners (tt_-40c_3.30v, tt_-40c_3.63v, tt_27c_2.97v, tt_27c_3.30v, tt_27c_3.63v, tt_125c_2.97v, tt_125c_3.30v, tt_125c_3.63v, ss_-40c_2.97v, ss_-40c_3.30v, ss_125c_2.97v, ss_125c_3.30v, ss_125c_3.63v, ff_-40c_2.97v, ff_-40c_3.30v, ff_-40c_3.63v, ff_125c_2.97v, ff_125c_3.30v, ff_125c_3.63v, sf_-40c_2.97v, sf_-40c_3.63v, sf_27c_2.97v, sf_27c_3.63v, sf_125c_3.30v, sf_125c_3.63v, fs_-40c_3.30v, fs_-40c_3.63v, fs_27c_2.97v, fs_27c_3.30v, fs_27c_3.63v, fs_125c_2.97v).

| setting | -40 C `ok` / 15 | 125 C `ok` / 15 | 27 C `ok` / 15 | `ok` / 45 | graded | status counts |
|---|---|---|---|---|---|---|
| baseline | 8 | 13 | 7 | 28 | 45 | {'non-physical-branch': 17, 'ok': 28} |
| trtol7 | 9 | 6 | 2 | 17 | 45 | {'non-physical-branch': 26, 'ok': 17, 'unsettled': 2} |
| reltol2e-4 | 12 | 2 | 4 | 18 | 45 | {'non-physical-branch': 22, 'ok': 18, 'unsettled': 5} |


## Failure onset (where each fresh non-physical landing is first visible)

The first stored sample of a transient is the engine's initial solution at VDD = 0 V, taken before any integration step. A landing is *born out of bounds* when a saved node is already outside the checker's node bounds at that sample, and *departs later* when every saved node starts inside and one leaves during the run. Descriptive only: no status depends on it.

| setting | non-physical landings | born out of bounds | clean start, departed later | physical landings | of those, clean at the first sample |
|---|---|---|---|---|---|
| baseline | 17 | 8 | 9 | 28 | 24 |
| trtol7 | 26 | 11 | 15 | 19 | 18 |
| reltol2e-4 | 22 | 11 | 11 | 23 | 22 |

- Born out of bounds at the first sample, `baseline` (8): `ss_27c_2.97v`, `ss_27c_3.30v`, `ss_27c_3.63v`, `ff_27c_2.97v`, `ff_27c_3.30v`, `ff_27c_3.63v`, `fs_125c_3.30v`, `fs_125c_3.63v`.
- Born out of bounds at the first sample, `trtol7` (11): `ss_27c_2.97v`, `ss_27c_3.30v`, `ss_27c_3.63v`, `ff_27c_2.97v`, `ff_27c_3.30v`, `ff_27c_3.63v`, `sf_27c_2.97v`, `sf_27c_3.63v`, `fs_125c_2.97v`, `fs_125c_3.30v`, `fs_125c_3.63v`.
- Born out of bounds at the first sample, `reltol2e-4` (11): `ss_27c_2.97v`, `ss_27c_3.30v`, `ss_27c_3.63v`, `ff_27c_2.97v`, `ff_27c_3.30v`, `ff_27c_3.63v`, `sf_27c_2.97v`, `sf_27c_3.63v`, `fs_125c_2.97v`, `fs_125c_3.30v`, `fs_125c_3.63v`.
- Clean start, departed later, `baseline` (9): `tt_27c_3.30v`, `tt_27c_3.63v`, `ss_-40c_2.97v`, `ss_-40c_3.30v`, `ff_-40c_2.97v`, `ff_-40c_3.30v`, `sf_-40c_2.97v`, `sf_-40c_3.63v`, `fs_-40c_3.63v`.
- Clean start, departed later, `trtol7` (15): `tt_-40c_3.30v`, `tt_-40c_3.63v`, `tt_27c_2.97v`, `tt_27c_3.63v`, `tt_125c_2.97v`, `tt_125c_3.63v`, `ss_125c_3.30v`, `ss_125c_3.63v`, `ff_-40c_3.30v`, `sf_-40c_3.63v`, `fs_-40c_3.30v`, `fs_-40c_3.63v`, `fs_27c_2.97v`, `fs_27c_3.30v`, `fs_27c_3.63v`.
- Clean start, departed later, `reltol2e-4` (11): `tt_27c_3.30v`, `tt_125c_3.63v`, `ff_-40c_3.63v`, `ff_125c_2.97v`, `ff_125c_3.30v`, `ff_125c_3.63v`, `sf_-40c_2.97v`, `sf_125c_3.30v`, `fs_-40c_3.30v`, `fs_27c_2.97v`, `fs_27c_3.63v`.
- Corners born out of bounds under at least one fresh setting: 11; of those, physical under another setting: `fs_125c_2.97v` (baseline), `sf_27c_2.97v` (baseline), `sf_27c_3.63v` (baseline).
- 6 physical landing(s) under the fresh settings started with a saved node out of bounds and recovered.
- First stored sample differs across the fresh settings (baseline, trtol7, reltol2e-4) at 3 corner(s): `fs_125c_2.97v`, `fs_125c_3.30v`, `fs_125c_3.63v`.
- Corners lacking comparable onset data across every fresh setting (0): none.
- Graded without an onset block: none.
- No complete pair of fresh grids: `baseline` 28/45 `ok`; `trtol7` 17/45 `ok`; `reltol2e-4` 18/45 `ok`; `ok` in every fresh setting: 6. The predeclared rule releases no maximum and no ceiling is proposed.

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
- `ff_-40c_3.63v`: original ok (36.504 uA); joined by corner ID: `old_baseline` ok 36.504; `old_trtol7` ok 36.504; `old_reltol2e-4` non-physical-branch -1144.061; `baseline` ok 36.504; `trtol7` ok 36.504; `reltol2e-4` non-physical-branch -1144.061.
- `tt_27c_3.30v`: original non-physical-branch (-1547.102 uA); joined by corner ID: `old_baseline` non-physical-branch -1547.102; `old_trtol7` nonconverged -; `old_reltol2e-4` non-physical-branch -3201.600; `baseline` non-physical-branch -1547.102; `trtol7` ok 23.243; `reltol2e-4` non-physical-branch -3201.600.

**`ff_-40c_3.63v`**

- `baseline`: `ok`, 36.504 uA; window-to-window drift 1.06e-13, trailing pk-pk 1.93e-10, VDD 3.63 V, RESETn 3.266 V.
  - First stored sample (t = 0 s): every saved node inside the bounds; `-i(BVDD)` there = 5.887e-37 A; sha256 `5cba7fe6030b5e11df71656886dee9c2c780133168a91dfe1d49897f76d3e0e7`.
- `reltol2e-4`: `non-physical-branch`, -1144.061 uA; window-to-window drift 1.24e-05, trailing pk-pk 1.01e-05, VDD 3.63 V, RESETn 3.266 V.
  - non-physical: v(ptat) in [-2.097, -2.097] V outside [-0.30, 4.13]
  - non-physical: v(xdut.xtemp.n2) in [-1.023, -1.023] V outside [-0.30, 4.13]
  - non-physical: v(xdut.xtemp.nz) in [1.779e+08, 2.18e+08] V outside [-0.30, 4.13]
  - non-physical: v(xdut.xtemp.pg) in [4.821, 4.821] V outside [-0.30, 4.13]
  - non-physical: v(xdut.xtemp.ptat_trim) in [-7120, -7120] V outside [-0.30, 4.13]
  - ... 7 more in the JSON twin.
  - First stored sample (t = 0 s): every saved node inside the bounds; `-i(BVDD)` there = 5.887e-37 A; sha256 `5cba7fe6030b5e11df71656886dee9c2c780133168a91dfe1d49897f76d3e0e7`.
  - Out of bounds in the trailing window after starting or returning inside (10): `v(ptat)`, `v(xdut.xtemp.n2)`, `v(xdut.xtemp.nz)`, `v(xdut.xtemp.pg)`, `v(xdut.xtemp.ptat_trim)`, `v(xdut.xtemp.xr2.t1)`, `v(xdut.xtemp.xr2.t2)`, `v(xdut.xtemp.xr2trim.t1)`, `v(xdut.xtemp.xrz.t1)`, `v(xdut.xtemp.xrz.t2)`.
  - Earliest final departure: `v(ptat)` at t = 0.002794 s (-1.216 V).
- `trtol7`: `ok`, 36.504 uA; window-to-window drift 7.82e-13, trailing pk-pk 2.00e-10, VDD 3.63 V, RESETn 3.266 V.
  - First stored sample (t = 0 s): every saved node inside the bounds; `-i(BVDD)` there = 5.887e-37 A; sha256 `5cba7fe6030b5e11df71656886dee9c2c780133168a91dfe1d49897f76d3e0e7`.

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
- `trtol7`: `ok`, 23.243 uA; window-to-window drift 2.04e-12, trailing pk-pk 2.95e-10, VDD 3.3 V, RESETn 3.014 V.
  - First stored sample (t = 0 s): every saved node inside the bounds; `-i(BVDD)` there = -4.787e-30 A; sha256 `a55fb8bc604af7837b073bc52ca1b02d89c2e16350ee7f3012ab789a2e5623c6`.

## Classification of the original iq-total exclusions
Counts: {'recovered-solver-sensitive': 9, 'reproduced-non-physical': 4, 'unresolved': 4}
Same-campaign fresh-runs counts: {'recovered-solver-sensitive': 9, 'reproduced-non-physical': 8}

A `recovered` label records that a physical settled landing exists under a solver setting; it does not prove the original artifact's cause. Unknowns and physical disagreements are preserved.

| point | prior record class | fresh-runs class | combined class | why |
|---|---|---|---|---|
| ff_-40c_2.97v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['old_reltol2e-4', 'old_trtol7', 'reltol2e-4', 'trtol7']; not ok: {'old_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| ff_27c_2.97v | reproduced-non-physical | reproduced-non-physical | **reproduced-non-physical** | non-physical-branch in every run |
| ff_27c_3.30v | reproduced-non-physical | reproduced-non-physical | **reproduced-non-physical** | non-physical-branch in every run |
| ff_27c_3.63v | reproduced-non-physical | reproduced-non-physical | **reproduced-non-physical** | non-physical-branch in every run |
| fs_-40c_3.30v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['baseline', 'old_trtol7']; not ok: {'old_baseline': 'non-physical-branch', 'old_reltol2e-4': 'non-physical-branch', 'trtol7': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| fs_-40c_3.63v | reproduced-non-physical | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['reltol2e-4']; not ok: {'old_baseline': 'non-physical-branch', 'old_trtol7': 'non-physical-branch', 'old_reltol2e-4': 'non-physical-branch', 'baseline': 'non-physical-branch', 'trtol7': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| fs_125c_3.30v | unresolved | reproduced-non-physical | **unresolved** | no run is ok and no graded result from: old_trtol7 |
| fs_125c_3.63v | unresolved | reproduced-non-physical | **unresolved** | no run is ok and no graded result from: old_trtol7 |
| sf_-40c_2.97v | reproduced-non-physical | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['trtol7']; not ok: {'old_baseline': 'non-physical-branch', 'old_trtol7': 'non-physical-branch', 'old_reltol2e-4': 'non-physical-branch', 'baseline': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| sf_-40c_3.63v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['old_reltol2e-4', 'old_trtol7', 'reltol2e-4']; not ok: {'old_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch', 'trtol7': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| ss_-40c_3.30v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['old_reltol2e-4', 'old_trtol7', 'reltol2e-4', 'trtol7']; not ok: {'old_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| ss_-40c_3.63v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['baseline', 'old_reltol2e-4', 'old_trtol7', 'reltol2e-4', 'trtol7']; not ok: {'old_baseline': 'non-physical-branch'} (existence only; cause of the original artifact not established) |
| ss_27c_2.97v | unresolved | reproduced-non-physical | **unresolved** | no run is ok and no graded result from: old_trtol7 |
| ss_27c_3.30v | reproduced-non-physical | reproduced-non-physical | **reproduced-non-physical** | non-physical-branch in every run |
| ss_27c_3.63v | unresolved | reproduced-non-physical | **unresolved** | no run is ok and no graded result from: old_trtol7 |
| tt_27c_3.30v | unresolved | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['trtol7']; not ok: {'old_baseline': 'non-physical-branch', 'old_reltol2e-4': 'non-physical-branch', 'baseline': 'non-physical-branch', 'reltol2e-4': 'non-physical-branch'}; no result: ['old_trtol7'] (existence only; cause of the original artifact not established) |
| tt_27c_3.63v | recovered-solver-sensitive | recovered-solver-sensitive | **recovered-solver-sensitive** | physical settled landing in ['old_reltol2e-4', 'reltol2e-4']; not ok: {'old_baseline': 'non-physical-branch', 'baseline': 'non-physical-branch', 'trtol7': 'non-physical-branch'}; no result: ['old_trtol7'] (existence only; cause of the original artifact not established) |

## Per-corner baseline-versus-variant table (uA; * = originally excluded)
| point | original | old_baseline | old_trtol7 | old_reltol2e-4 | baseline | trtol7 | reltol2e-4 | ok-landings agree | max rel diff | old_baseline vs baseline | old_trtol7 vs baseline | old_reltol2e-4 vs baseline | trtol7 vs baseline | reltol2e-4 vs baseline |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| tt_-40c_2.97v | ok 24.427 | ok 24.427 | ok 24.427 | ok 24.427 | ok 24.427 | ok 24.427 | ok 24.427 | agree | 1.59e-11 | 2.04e-12 | 8.45e-12 | 2.00e-12 | 2.51e-12 | 7.45e-12 |
| tt_-40c_3.30v | ok 29.237 | ok 29.237 | ok 29.237 | ok 29.237 | ok 29.237 | non-physical-branch -6076.531 | ok 29.237 | agree | 3.62e-12 | 4.58e-13 | 3.62e-12 | 2.90e-12 | - | 3.07e-12 |
| tt_-40c_3.63v | ok 34.515 | ok 34.515 | ok 34.515 | ok 34.515 | ok 34.515 | non-physical-branch -5882.152 | ok 34.515 | agree | 5.60e-12 | 1.52e-12 | 4.59e-12 | 6.51e-13 | - | 1.01e-12 |
| tt_27c_2.97v | ok 19.878 | ok 19.878 | nonconverged - | ok 19.878 | ok 19.878 | non-physical-branch -6397.203 | ok 19.878 | agree | 5.05e-12 | 2.55e-12 | - | 2.50e-12 | - | 2.32e-12 |
| tt_27c_3.30v* | non-physical-branch -1547.102 | non-physical-branch -1547.102 | nonconverged - | non-physical-branch -3201.600 | non-physical-branch -1547.102 | ok 23.243 | non-physical-branch -3201.600 | n/a (<2 ok) | - | - | - | - | - | - |
| tt_27c_3.63v* | non-physical-branch -7776.200 | non-physical-branch -7776.200 | nonconverged - | ok 26.925 | non-physical-branch -7776.200 | non-physical-branch -1382.570 | ok 26.925 | agree | 3.41e-12 | - | - | - | - | - |
| tt_125c_2.97v | ok 17.111 | ok 17.111 | nonconverged - | unsettled 16.877 | ok 17.111 | non-physical-branch -4882.635 | ok 17.111 | agree | 4.86e-12 | 4.86e-12 | - | - | - | 1.41e-12 |
| tt_125c_3.30v | ok 19.362 | ok 19.362 | nonconverged - | ok 19.362 | ok 19.362 | unsettled 19.179 | unsettled 19.112 | agree | 4.14e-12 | 4.14e-12 | - | 2.04e-12 | - | - |
| tt_125c_3.63v | ok 21.813 | ok 21.813 | nonconverged - | unsettled 21.560 | ok 21.813 | non-physical-branch -1598.188 | non-physical-branch -1598.054 | agree | 2.62e-12 | 2.62e-12 | - | - | - | - |
| ss_-40c_2.97v | ok 23.094 | ok 23.094 | ok 23.094 | ok 23.094 | non-physical-branch 23.097 | ok 23.094 | ok 23.094 | agree | 1.13e-11 | - | - | - | - | - |
| ss_-40c_3.30v* | non-physical-branch -4666.624 | non-physical-branch -4666.624 | ok 27.638 | ok 27.638 | non-physical-branch -6199.616 | ok 27.638 | ok 27.638 | agree | 5.09e-12 | - | - | - | - | - |
| ss_-40c_3.63v* | non-physical-branch -1232.266 | non-physical-branch -1232.266 | ok 32.629 | ok 32.629 | ok 32.629 | ok 32.629 | ok 32.629 | agree | 6.58e-12 | - | 5.47e-12 | 4.97e-13 | 1.63e-13 | 6.08e-12 |
| ss_27c_2.97v* | non-physical-branch -4675.618 | non-physical-branch -4675.618 | nonconverged - | non-physical-branch 18.913 | non-physical-branch -4675.618 | non-physical-branch 3345.142 | non-physical-branch 18.913 | n/a (<2 ok) | - | - | - | - | - | - |
| ss_27c_3.30v* | non-physical-branch 22.097 | non-physical-branch 22.097 | non-physical-branch -1582.147 | non-physical-branch -1582.144 | non-physical-branch 22.097 | non-physical-branch -1582.159 | non-physical-branch -1582.144 | n/a (<2 ok) | - | - | - | - | - | - |
| ss_27c_3.63v* | non-physical-branch -4668.941 | non-physical-branch -4668.941 | nonconverged - | non-physical-branch 25.586 | non-physical-branch -4668.941 | non-physical-branch -1421.247 | non-physical-branch 25.586 | n/a (<2 ok) | - | - | - | - | - | - |
| ss_125c_2.97v | ok 16.424 | ok 16.424 | nonconverged - | nonconverged - | ok 16.424 | unsettled 16.232 | unsettled 16.165 | agree | 6.00e-12 | 6.00e-12 | - | - | - | - |
| ss_125c_3.30v | ok 18.554 | ok 18.554 | nonconverged - | nonconverged - | ok 18.554 | non-physical-branch -1755.800 | unsettled 18.303 | agree | 4.04e-12 | 4.04e-12 | - | - | - | - |
| ss_125c_3.63v | ok 20.875 | ok 20.875 | nonconverged - | nonconverged - | ok 20.875 | non-physical-branch -1630.117 | unsettled 20.619 | agree | 1.24e-13 | 1.24e-13 | - | - | - | - |
| ff_-40c_2.97v* | non-physical-branch -5276.614 | non-physical-branch -5276.614 | ok 25.827 | ok 25.827 | non-physical-branch -4668.476 | ok 25.827 | ok 25.827 | agree | 5.86e-12 | - | - | - | - | - |
| ff_-40c_3.30v | ok 30.919 | ok 30.919 | ok 30.919 | ok 30.919 | non-physical-branch 30.927 | non-physical-branch -973.850 | ok 30.919 | agree | 9.16e-12 | - | - | - | - | - |
| ff_-40c_3.63v | ok 36.504 | ok 36.504 | ok 36.504 | non-physical-branch -1144.061 | ok 36.504 | ok 36.504 | non-physical-branch -1144.061 | agree | 2.16e-12 | 1.15e-13 | 1.78e-12 | - | 3.73e-13 | - |
| ff_27c_2.97v* | non-physical-branch -6206.566 | non-physical-branch -6206.566 | non-physical-branch -12591.611 | non-physical-branch -6206.566 | non-physical-branch -6206.566 | non-physical-branch -6206.566 | non-physical-branch -6206.566 | n/a (<2 ok) | - | - | - | - | - | - |
| ff_27c_3.30v* | non-physical-branch -7737.648 | non-physical-branch -7737.648 | non-physical-branch -6202.885 | non-physical-branch -11573.251 | non-physical-branch -7737.648 | non-physical-branch -6202.885 | non-physical-branch -6202.885 | n/a (<2 ok) | - | - | - | - | - | - |
| ff_27c_3.63v* | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -6198.869 | non-physical-branch -12262.791 | n/a (<2 ok) | - | - | - | - | - | - |
| ff_125c_2.97v | ok 17.863 | ok 17.863 | ok 17.863 | ok 17.863 | ok 17.863 | ok 17.863 | non-physical-branch -6209.881 | agree | 7.52e-12 | 4.88e-12 | 1.98e-12 | 7.52e-12 | 4.49e-12 | - |
| ff_125c_3.30v | ok 20.256 | ok 20.256 | ok 20.256 | ok 20.256 | ok 20.256 | ok 20.256 | non-physical-branch -4674.525 | agree | 4.15e-12 | 1.92e-12 | 2.21e-12 | 1.94e-12 | 1.78e-12 | - |
| ff_125c_3.63v | ok 22.861 | ok 22.861 | ok 22.861 | non-physical-branch -4671.952 | ok 22.861 | ok 22.861 | non-physical-branch -1565.554 | agree | 4.43e-12 | 2.85e-12 | 2.52e-12 | - | 4.43e-12 | - |
| sf_-40c_2.97v* | non-physical-branch -6202.218 | non-physical-branch -6202.218 | non-physical-branch -6202.218 | non-physical-branch 25.154 | non-physical-branch -6202.218 | ok 25.150 | non-physical-branch 25.154 | n/a (<2 ok) | - | - | - | - | - | - |
| sf_-40c_3.30v | ok 30.043 | ok 30.043 | non-physical-branch -963.144 | ok 30.043 | ok 30.043 | ok 30.043 | ok 30.043 | agree | 7.49e-12 | 1.51e-13 | - | 3.48e-12 | 4.01e-12 | 1.60e-12 |
| sf_-40c_3.63v* | non-physical-branch -2703.334 | non-physical-branch -2703.334 | ok 35.403 | ok 35.403 | non-physical-branch -2703.334 | non-physical-branch -2071.483 | ok 35.403 | agree | 4.41e-12 | - | - | - | - | - |
| sf_27c_2.97v | ok 20.405 | ok 20.405 | ok 20.405 | non-physical-branch -6207.070 | ok 20.405 | non-physical-branch -6357.002 | non-physical-branch -6207.070 | agree | 5.18e-12 | 5.18e-12 | 3.41e-12 | - | - | - |
| sf_27c_3.30v | ok 23.826 | ok 23.826 | ok 23.826 | ok 23.826 | ok 23.826 | ok 23.826 | ok 23.826 | agree | 5.58e-12 | 2.44e-12 | 1.56e-12 | 4.02e-12 | 2.18e-12 | 7.51e-13 |
| sf_27c_3.63v | ok 27.565 | ok 27.565 | ok 27.565 | nonconverged - | ok 27.565 | non-physical-branch -1337.658 | non-physical-branch -6031.014 | agree | 1.12e-12 | 1.12e-12 | 1.63e-13 | - | - | - |
| sf_125c_2.97v | ok 17.491 | ok 17.491 | ok 17.491 | nonconverged - | ok 17.491 | ok 17.491 | ok 17.491 | agree | 5.13e-12 | 3.70e-13 | 3.68e-12 | - | 1.45e-12 | 1.45e-12 |
| sf_125c_3.30v | ok 19.780 | ok 19.780 | ok 19.780 | nonconverged - | ok 19.780 | ok 19.780 | non-physical-branch -1694.148 | agree | 6.51e-12 | 2.14e-12 | 3.16e-12 | - | 4.37e-12 | - |
| sf_125c_3.63v | ok 22.267 | ok 22.267 | non-physical-branch -4672.049 | ok 22.267 | ok 22.267 | ok 22.267 | unsettled 22.004 | agree | 1.41e-12 | 6.44e-13 | - | 3.05e-13 | 1.41e-12 | - |
| fs_-40c_2.97v | ok 23.695 | ok 23.695 | ok 23.695 | non-physical-branch -3076.684 | ok 23.695 | ok 23.695 | ok 23.695 | agree | 5.46e-12 | 2.42e-12 | 1.92e-12 | - | 1.47e-12 | 3.04e-12 |
| fs_-40c_3.30v* | non-physical-branch -6124.676 | non-physical-branch -6124.676 | ok 28.421 | non-physical-branch -2901.407 | ok 28.421 | non-physical-branch 28.424 | non-physical-branch -6198.832 | agree | 1.09e-11 | - | 1.09e-11 | - | - | - |
| fs_-40c_3.63v* | non-physical-branch -1239.155 | non-physical-branch -1239.155 | non-physical-branch -6193.523 | non-physical-branch -2717.870 | non-physical-branch -2717.885 | non-physical-branch 33.631 | ok 33.616 | n/a (<2 ok) | - | - | - | - | - | - |
| fs_27c_2.97v | ok 19.344 | ok 19.344 | nonconverged - | non-physical-branch -6436.512 | ok 19.344 | non-physical-branch -3824.204 | non-physical-branch -1361.752 | agree | 0.00e+00 | 0.00e+00 | - | - | - | - |
| fs_27c_3.30v | ok 22.651 | ok 22.651 | nonconverged - | ok 22.651 | ok 22.651 | non-physical-branch -6282.491 | ok 22.651 | agree | 9.17e-12 | 1.61e-12 | - | 3.65e-12 | - | 5.52e-12 |
| fs_27c_3.63v | ok 26.277 | ok 26.277 | nonconverged - | non-physical-branch 26.290 | ok 26.277 | non-physical-branch -1045.465 | non-physical-branch 26.290 | agree | 5.09e-12 | 5.09e-12 | - | - | - | - |
| fs_125c_2.97v | ok 16.732 | ok 16.732 | non-physical-branch -3550.570 | ok 16.732 | ok 16.732 | non-physical-branch -3550.570 | non-physical-branch -1880.431 | agree | 5.36e-12 | 5.36e-12 | - | 3.66e-12 | - | - |
| fs_125c_3.30v* | non-physical-branch -1760.862 | non-physical-branch -1760.862 | nonconverged - | unsettled 18.699 | non-physical-branch -1760.862 | non-physical-branch -6454.239 | non-physical-branch -1760.928 | n/a (<2 ok) | - | - | - | - | - | - |
| fs_125c_3.63v* | non-physical-branch -6327.092 | non-physical-branch -6327.092 | nonconverged - | non-physical-branch -1633.766 | non-physical-branch -6327.092 | non-physical-branch -7860.708 | non-physical-branch -1633.766 | n/a (<2 ok) | - | - | - | - | - | - |

## Baseline replicate vs original record
- 26 corners are `ok` in both (`baseline` vs E10); max relative current difference 5.996e-12; status differs from the original record at 4 corner(s): ss_-40c_2.97v, ss_-40c_3.63v, ff_-40c_3.30v, fs_-40c_3.30v.

## Re-covered evidence (issue #679)
- **Run directory assembled; nothing re-submitted for its re-collected splits**: `2026-12-20T03:17:10Z`, from record `20261219-212441-5ef33d12-solver-sensitivity` and run directories `iq-e12-trtol7-fs-679-20261220-030445`, `iq-e12-reltol-ff-679-`, `iq-e12-trtol7-fs-679-20261220-040313`, `iq-e12-reltol-ff-679-20261220-040313`. Each split's saved deck and request were checked against the campaign's recorded sha256 values before its fleet job was re-collected with `klt sim --attach`. Jobs: `baseline/split-ff` -> `klt-sim-f3e7f5f6bd7a`, `baseline/split-fs` -> `klt-sim-e28bf8063455`, `baseline/split-sf` -> `klt-sim-b99611d54fc6`, `baseline/split-ss` -> `klt-sim-28e52c1ca5a0`, `baseline/split-tt` -> `klt-sim-8fd8ab5bbb47`, `reltol2e-4/split-ff` -> `klt-sim-073d621c2599`, `reltol2e-4/split-fs` -> `klt-sim-39d60b5bd765`, `reltol2e-4/split-sf` -> `klt-sim-e1a4b7fd1a8d`, `reltol2e-4/split-ss` -> `klt-sim-f24263a137f1`, `reltol2e-4/split-tt` -> `klt-sim-6a19a66e5ad3`, `trtol7/split-ff` -> `klt-sim-c8939ea70d9b`, `trtol7/split-fs` -> `klt-sim-9e756442f374`, `trtol7/split-sf` -> `klt-sim-9570f19958de`, `trtol7/split-ss` -> `klt-sim-8ffd44a429b2`, `trtol7/split-tt` -> `klt-sim-fd154c15c832`.
- Collect history of the run directory (in order; a killed attach is kept as that split's `attemptN/`, its refusal as its `klt.stderr`):
  - `baseline/split-ff`: job `klt-sim-f3e7f5f6bd7a`, exit -9, NO-JSON
  - `baseline/split-fs`: job `klt-sim-e28bf8063455`, exit -9, NO-JSON
  - `baseline/split-sf`: job `klt-sim-b99611d54fc6`, exit 0, pass
  - `baseline/split-ss`: job `klt-sim-28e52c1ca5a0`, exit 0, pass
  - `baseline/split-tt`: job `klt-sim-8fd8ab5bbb47`, exit 0, pass
  - `reltol2e-4/split-fs`: job `klt-sim-39d60b5bd765`, exit 0, pass
  - `reltol2e-4/split-sf`: job `klt-sim-e1a4b7fd1a8d`, exit 0, pass
  - `reltol2e-4/split-ss`: job `klt-sim-f24263a137f1`, exit 0, pass
  - `reltol2e-4/split-tt`: job `klt-sim-6a19a66e5ad3`, exit 0, pass
  - `trtol7/split-ff`: job `klt-sim-c8939ea70d9b`, exit 0, pass
  - `trtol7/split-sf`: job `klt-sim-9570f19958de`, exit 0, pass
  - `trtol7/split-ss`: job `klt-sim-8ffd44a429b2`, exit 0, pass
  - `trtol7/split-tt`: job `klt-sim-fd154c15c832`, exit 0, pass
  - `baseline/split-ff`: job `klt-sim-f3e7f5f6bd7a`, exit 0, pass
  - `baseline/split-fs`: job `klt-sim-e28bf8063455`, exit 0, pass
  - `reltol2e-4/split-ff`: job none, exit None, NOT SUBMITTED / no report
  - `trtol7/split-fs`: job none, exit None, NOT SUBMITTED / no report
  - `reltol2e-4/split-ff`: job none, exit None, NOT SUBMITTED / no report
  - `trtol7/split-fs`: job none, exit None, NOT SUBMITTED / no report
  - `reltol2e-4/split-ff`: job `klt-sim-073d621c2599`, exit 0, pass
  - `trtol7/split-fs`: job `klt-sim-9e756442f374`, exit 0, pass
- **21 point(s) graded from the runner's ASCII rawfile** (`graded_from: rawfile-stream`): klt skipped the JSON conversion of a rawfile over `options.waveform_max_bytes` (1 GiB; diagnostic `waveform_too_large`), so the rawfile the job kept was streamed once with bounded memory, every sample validated as `load_wave` + `validate_wave` would, and `grade` run on the first points, the settling windows and the last point; each point carries the rawfile's sha256, size and point count.
| variant | point | status | settled I (uA) | raw bytes | raw points |
|---|---|---|---|---|---|
| trtol7 | ff_-40c_3.30v | non-physical-branch | -973.850 | 7735472287 | 744839 |
| trtol7 | fs_125c_3.30v | non-physical-branch | -6454.239 | 3161141145 | 305511 |
| trtol7 | fs_27c_2.97v | non-physical-branch | -3824.204 | 8212825308 | 791806 |
| trtol7 | fs_27c_3.30v | non-physical-branch | -6282.491 | 2263321396 | 218348 |
| trtol7 | fs_27c_3.63v | non-physical-branch | -1045.465 | 1916939287 | 184623 |
| trtol7 | ss_125c_2.97v | unsettled | 16.232 | 4965433972 | 480071 |
| trtol7 | ss_125c_3.63v | non-physical-branch | -1630.117 | 3878720804 | 375070 |
| trtol7 | ss_27c_3.63v | non-physical-branch | -1421.247 | 2324068272 | 224383 |
| trtol7 | tt_-40c_3.30v | non-physical-branch | -6076.531 | 3230701428 | 311652 |
| trtol7 | tt_125c_2.97v | non-physical-branch | -4882.635 | 4133269418 | 399761 |
| trtol7 | tt_125c_3.30v | unsettled | 19.179 | 4846276016 | 468712 |
| trtol7 | tt_125c_3.63v | non-physical-branch | -1598.188 | 3133390482 | 303076 |
| trtol7 | tt_27c_2.97v | non-physical-branch | -6397.203 | 2523911773 | 243809 |
| reltol2e-4 | ff_125c_2.97v | non-physical-branch | -6209.881 | 1154499825 | 111690 |
| reltol2e-4 | ff_125c_3.30v | non-physical-branch | -4674.525 | 7336787500 | 708969 |
| reltol2e-4 | fs_125c_3.30v | non-physical-branch | -1760.928 | 1860195822 | 179949 |
| reltol2e-4 | sf_125c_3.63v | unsettled | 22.004 | 3994412814 | 386258 |
| reltol2e-4 | ss_125c_2.97v | unsettled | 16.165 | 4037333205 | 390352 |
| reltol2e-4 | ss_125c_3.30v | unsettled | 18.303 | 3945727238 | 381553 |
| reltol2e-4 | ss_125c_3.63v | unsettled | 20.619 | 3976230123 | 384542 |
| reltol2e-4 | tt_125c_3.30v | unsettled | 19.112 | 3915008224 | 378666 |
- **Equivalence of the rawfile-stream grade, live on this run**: 114 of 114 corner(s) that klt converted and also kept the rawfile for give the identical grade dict (`onset` included); worst relative settled-current difference 0.00e+00.
- **Delta against the superseded record `20261219-212441-5ef33d12-solver-sensitivity`** (its fresh points; agreement rule 1%):
| variant | points | graded before | graded now | graded in both | max rel diff |
|---|---|---|---|---|---|
| baseline | 45 | 45 | 45 | 45 | 0.00e+00 |
| reltol2e-4 | 45 | 30 | 45 | 30 | 0.00e+00 |
| trtol7 | 45 | 27 | 45 | 27 | 0.00e+00 |
- Graded now, no value before (recovered): 33: `ff_-40c_3.30v` `trtol7` -> non-physical-branch -973.850 uA; `fs_-40c_2.97v` `trtol7` -> ok 23.695 uA; `fs_-40c_3.30v` `trtol7` -> non-physical-branch 28.424 uA; `fs_-40c_3.63v` `trtol7` -> non-physical-branch 33.631 uA; `fs_125c_2.97v` `trtol7` -> non-physical-branch -3550.570 uA; `fs_125c_3.30v` `trtol7` -> non-physical-branch -6454.239 uA; `fs_125c_3.63v` `trtol7` -> non-physical-branch -7860.708 uA; `fs_27c_2.97v` `trtol7` -> non-physical-branch -3824.204 uA; `fs_27c_3.30v` `trtol7` -> non-physical-branch -6282.491 uA; `fs_27c_3.63v` `trtol7` -> non-physical-branch -1045.465 uA; `ss_125c_2.97v` `trtol7` -> unsettled 16.232 uA; `ss_125c_3.63v` `trtol7` -> non-physical-branch -1630.117 uA; `ss_27c_3.63v` `trtol7` -> non-physical-branch -1421.247 uA; `tt_-40c_3.30v` `trtol7` -> non-physical-branch -6076.531 uA; `tt_125c_2.97v` `trtol7` -> non-physical-branch -4882.635 uA; `tt_125c_3.30v` `trtol7` -> unsettled 19.179 uA; `tt_125c_3.63v` `trtol7` -> non-physical-branch -1598.188 uA; `tt_27c_2.97v` `trtol7` -> non-physical-branch -6397.203 uA; `ff_-40c_2.97v` `reltol2e-4` -> ok 25.827 uA; `ff_-40c_3.30v` `reltol2e-4` -> ok 30.919 uA; `ff_-40c_3.63v` `reltol2e-4` -> non-physical-branch -1144.061 uA; `ff_125c_2.97v` `reltol2e-4` -> non-physical-branch -6209.881 uA; `ff_125c_3.30v` `reltol2e-4` -> non-physical-branch -4674.525 uA; `ff_125c_3.63v` `reltol2e-4` -> non-physical-branch -1565.554 uA; `ff_27c_2.97v` `reltol2e-4` -> non-physical-branch -6206.566 uA; `ff_27c_3.30v` `reltol2e-4` -> non-physical-branch -6202.885 uA; `ff_27c_3.63v` `reltol2e-4` -> non-physical-branch -12262.791 uA; `fs_125c_3.30v` `reltol2e-4` -> non-physical-branch -1760.928 uA; `sf_125c_3.63v` `reltol2e-4` -> unsettled 22.004 uA; `ss_125c_2.97v` `reltol2e-4` -> unsettled 16.165 uA; `ss_125c_3.30v` `reltol2e-4` -> unsettled 18.303 uA; `ss_125c_3.63v` `reltol2e-4` -> unsettled 20.619 uA; `tt_125c_3.30v` `reltol2e-4` -> unsettled 19.112 uA.
- Verdict changes where both records graded the point: 0.
- Still without a value (unknown, not a measured landing): 0.
- Graded before, no value now: 0.
- Settled currents beyond the agreement rule: 0.

## Current sign and units check (independent `-i(BVDD)` integration over 25-30 ms)
- `baseline` / `ff_-40c_3.63v` (`ok`, 501 samples in [0.025, 0.03] s): independent trapezoid mean of `-i(BVDD)` = `3.650437412e-05` A, `iq_checker.grade` = `3.650437412e-05` A (|diff| = `0.000e+00` A), rendered = `36.504` uA (`A * 1e6`); klt envelope `iq_trail_neg` = `-3.65044e-05` A (opposite sign: True; relative diff vs `-iq_trail_neg`: `7.089e-07`).
- `trtol7` / `tt_27c_3.30v` (`ok`, 501 samples in [0.025, 0.03] s): independent trapezoid mean of `-i(BVDD)` = `2.324263653e-05` A, `iq_checker.grade` = `2.324263653e-05` A (|diff| = `0.000e+00` A), rendered = `23.243` uA (`A * 1e6`); klt envelope `iq_trail_neg` = `-2.32426e-05` A (opposite sign: True; relative diff vs `-iq_trail_neg`: `1.572e-06`).
- `reltol2e-4` / `ff_-40c_2.97v` (`ok`, 501 samples in [0.025, 0.03] s): independent trapezoid mean of `-i(BVDD)` = `2.582658722e-05` A, `iq_checker.grade` = `2.582658722e-05` A (|diff| = `0.000e+00` A), rendered = `25.827` uA (`A * 1e6`); klt envelope `iq_trail_neg` = `-2.58266e-05` A (opposite sign: True; relative diff vs `-iq_trail_neg`: `4.949e-07`).

## Limitations (stated, not hidden)
- Natural-release iq-total only; forced-low por-iq contention and the definition of incremental temp-iq (DR-006 blockers) are not addressed.
- 6 compared solver runs (3 fresh in this campaign) are a bounded sample, not an exhaustive sweep; a point that is non-physical in all runs is `reproduced-non-physical` for THESE settings only.
- A passing variant shows that a physical settled landing exists under that setting; it does not by itself prove the cause of the original artifact.
- The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin); the verdict is recorded as `pdk.fleet_matches_pin`. That comparison is of commits only, so an equal open_pdks commit is not proof that the runner's model library is byte-identical to this host's -- it identifies the open_pdks build, not a hash of the `sky130.lib.spice` the runner loaded, and the only model-library hash a klt report carries (`environment.models_lib_sha256`) is client-scope (`models_lib_sha256_scope: "client"`), taken on the submitting host, so it is not fleet-side evidence about the runner's library; the fleet model library itself is therefore still assumed, not verified, to match this host's.
- Constant-VDD settled current only (supply-ramp behavior is out of scope); no mismatch Monte Carlo; no ll/hh axis; no ceiling is proposed.
- 0 of 135 fresh point-runs (22 of 270 including joined controls) produced no settled-window value (see the table; these are explicit unknowns).
- The failure-onset split says where a non-physical state is first visible in the saved waveform. A first stored sample that is already out of bounds is an observation about the transient's starting point, not a demonstrated cause of the landing: no other starting point was tried, so whether a physical initial solution would land physically is untested.
- PDK re-qualification of `20261219-212441-5ef33d12-solver-sensitivity` (issue #679): the circuit is the DUT as committed at `df855239502ae41723ba4b5c0563ab1986f77231` (sha256 `19a74ebf016da641cb286890b50cfa1d174d2c69ff8128a0df2f6c2d72b74e11`, the revision selected with `--dut-revision`; whether it equals the superseded record's circuit is established by the deck comparison, not assumed), so a difference from that record may come from the PDK pin, the tool versions, the solver settings or the DUT (versus `20261219-212441-5ef33d12-solver-sensitivity` its provenance blocks show changed: nothing (unchanged: host ngspice, fleet ngspice, xschem, open_pdks); solver settings versus `20261219-212441-5ef33d12-solver-sensitivity` (variants it ran: baseline, old_baseline, old_reltol2e-4, old_trtol7, reltol2e-4, trtol7): `baseline` (method=gear trtol=50) has the same effective options as its `baseline`; `trtol7` (method=gear trtol=7) has the same effective options as its `trtol7`; `reltol2e-4` (method=gear trtol=50 reltol=2e-4) has the same effective options as its `reltol2e-4`); the DUT section of each saved deck is compared with the predecessor's in the deck comparison, and only a byte-identical result lets the circuit be treated as held; the working tree's current DUT export (sha256 `24adbcf0a0e9907ee159e6d148dcaad5c2c44120d3ab30258799e190020a5c36`) differs from the one run here, so these figures are not a measurement of the working tree's design.
- 21 point(s) are graded from the runner's ASCII rawfile, not from klt's JSON waveform (klt skipped the conversion over 1 GiB): `grade_raw` is the same grading on the same samples (live equivalence above), but no JSON waveform exists for them in the evidence envelope, and the rawfiles themselves (82.5 GB) are not stored -- each point's `raw_sha256` identifies the bytes in its fleet job's kept artifacts.

## Links
- artifact_manifest: `manifests/artifacts/iq-top-20261220-051920-5ef33d12-solver-sensitivity.manifest.json`
- artifact_summary: `manifests/artifacts/iq-top-20261220-051920-5ef33d12-solver-sensitivity.summary.md`
- control_record: `sim/iq-top/records/20261011-073715-9d8605a-solver-sensitivity.md`
- driver: `sim/iq-top/run_iq_sensitivity.py`
- json: `sim/iq-top/records/20261220-051920-5ef33d12-solver-sensitivity.json`
- lineage_20261219-190229-5ef33d12: `sim/iq-top/records/20261219-190229-5ef33d12.md`
- lineage_20261219-212441-5ef33d12-solver-sensitivity: `sim/iq-top/records/20261219-212441-5ef33d12-solver-sensitivity.md`
- lineage_20261219-224000-5ef33d12-correction: `sim/iq-top/records/20261219-224000-5ef33d12-correction.md`
- lineage_20261219-224001-5ef33d12-solver-sensitivity-correction: `sim/iq-top/records/20261219-224001-5ef33d12-solver-sensitivity-correction.md`
- manifest: `sim/iq-top/netlist-snapshots/20261220-051920-5ef33d12-solver-sensitivity/experiment.json`
- netlist_snapshots: `sim/iq-top/netlist-snapshots/20261220-051920-5ef33d12-solver-sensitivity/`
- original_record: `sim/iq-top/records/20261009-191705-df85523.md`
- record: `sim/iq-top/records/20261220-051920-5ef33d12-solver-sensitivity.md`
- **Timestamp / author**: 2026-12-20T05:19:20Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: 20261219-212441-5ef33d12-solver-sensitivity

Written by `sim/iq-top/run_iq_sensitivity.py record`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
