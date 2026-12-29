# Record 20261226-032515-eb1de212-solver-sensitivity

- **Record ID**: 20261226-032515-eb1de212-solver-sensitivity
- **Experiment**: `iq-top` — Effect of zero-volt initialization on the 18 initially out-of-bounds E12c Gear corners
- **Claim**: Test whether the initial operating point explains the 18 E12c Gear failures that already violate node bounds at zero supply. DR-006 TBD-6 remains open.
- **Netlist provenance**: schematic, `design/netlist/temp_por_top.spice` (SHA-256 `24adbcf0a0e9907ee159e6d148dcaad5c2c44120d3ab30258799e190020a5c36`)
- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches sim/pdk.json pin); models `libs.tech/combined/sky130.lib.spice (resolved on the runner as /opt/pdk/sky130A/...)`
- **Tools**: ngspice-47 : Circuit level simulation program (host; the grid ran on the fleet); XSCHEM V3.4.7; Linux 7.0.0-1018-aws x86_64
- **Repo state**: `eb1de212` on `feature/issue-619` (clean working tree)
- **Statistical convention**: N/A for a corner matrix.

E12c Gear control: `sim/iq-top/records/20261204-085238-5366e271-solver-sensitivity.json`.
Submitted initialization: `.ic v(ptat)=0 v(xdut.xtemp.nb)=0 v(xdut.xtemp.nc)=0 v(xdut.xtemp.ptat_trim)=0 v(xdut.xtemp.xr1.t1)=0 v(xdut.xtemp.xr1.t2)=0 v(xdut.xtemp.xr2.t1)=0 v(xdut.xtemp.xr2.t2)=0 v(xdut.xtemp.xr2trim.t1)=0`.

`eb1de212` on `feature/issue-619` (working tree dirty at submit time: False); record written at `eb1de212` (dirty: False); `capacity_wait_s=600.0` on initial submit; 1 retry submission(s) recorded in run.json. Each deck/request is identified by the sha256 values below.
The fleet runners that executed the grid reported PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (verdict: matches sim/pdk.json pin); the verdict is recorded as `pdk.fleet_matches_pin`. That comparison is of commits only, so an equal open_pdks commit is not proof that the runner's model library is byte-identical to this host's -- it identifies the open_pdks build, not a hash of the `sky130.lib.spice` the runner loaded, and the only model-library hash a klt report carries (`environment.models_lib_sha256`) is client-scope (`models_lib_sha256_scope: "client"`), taken on the submitting host, so it is not fleet-side evidence about the runner's library; the host pin is f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7.

| Split | Job ID | Capacity wait (s) | Deck SHA-256 | Request SHA-256 |
|---|---|---:|---|---|
| tt | klt-sim-926e9e6af9e2 | 600 | 0814ffb44dafb36ec2c22119edd5101a6fedff1cd2a15be385b53965efff1af9 | 5021bfbad12f837809d0a7087c0ab97ad6ce6e88d05cd4844ab781cda632ca99 |
| ss | klt-sim-1b1533d4fc9c | 600 | 0814ffb44dafb36ec2c22119edd5101a6fedff1cd2a15be385b53965efff1af9 | 9495a76fb4dfd569371a40c3bba9b465d003c0b97344850f4de040e3823d0ac8 |
| ff | klt-sim-9e1ff75d9e92 | 600 | 0814ffb44dafb36ec2c22119edd5101a6fedff1cd2a15be385b53965efff1af9 | 66b535269f723369357bb7f87a7ed53fc86542135e65d55ed9bd5fe1c69721dd |
| sf | klt-sim-990561e10c46 | 600 | 0814ffb44dafb36ec2c22119edd5101a6fedff1cd2a15be385b53965efff1af9 | e8e8b7039b7540bdc9e53f23c041ddb14f67468baafb42fe8bbb8aa00af6dead |
| fs | klt-sim-e238ec27591d | 600 | 0814ffb44dafb36ec2c22119edd5101a6fedff1cd2a15be385b53965efff1af9 | d627972c801edaee430a7c2678bf9a243b439d682a8de9a86f50a6a7eb13432b |

A recovery requires a verified zero-supply start and an `ok` natural-release grade at the same corner. The two RESETn columns give the 25–30 ms means in volts (released above 0.8 × final supply). TBD-6 remains open. This 18-corner diagnostic cannot supply a grid maximum.

| Corner | E12c start (s / V) | E12c initial violations | E12c RESETn / grade | Fresh start (s / V) | Fresh initial violations | Fresh RESETn / grade | Fresh Iq (µA) | Outcome |
|---|---|---|---|---|---|---|---|---|
| tt_27c_2.97v | 0 / 0 | v(ptat), v(xdut.xtemp.nb), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t1), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 2.71 / non-physical-branch | 0 / 0 | none | 2.71 / ok | 19.865 | recovered-after-excursion |
| tt_27c_3.30v | 0 / 0 | v(ptat), v(xdut.xtemp.nb), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t1), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 3.014 / non-physical-branch | 0 / 0 | none | 3.014 / non-physical-branch | -6240.440 | physical-start-nonphysical-landing |
| tt_27c_3.63v | 0 / 0 | v(ptat), v(xdut.xtemp.nb), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t1), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 3.315 / non-physical-branch | 0 / 0 | none | 3.315 / ok | 26.912 | recovered |
| ss_27c_2.97v | 0 / 0 | v(ptat), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 2.707 / non-physical-branch | 0 / 0 | none | 2.707 / ok | 18.896 | recovered-after-excursion |
| ss_27c_3.30v | 0 / 0 | v(ptat), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 3.011 / non-physical-branch | 0 / 0 | none | 3.011 / non-physical-branch | -4672.446 | physical-start-nonphysical-landing |
| ss_27c_3.63v | 0 / 0 | v(ptat), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 3.313 / non-physical-branch | 0 / 0 | none | 3.313 / non-physical-branch | -6114.513 | physical-start-nonphysical-landing |
| ff_-40c_2.97v | 0 / 0 | v(ptat), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 2.676 / non-physical-branch | 0 / 0 | none | 2.676 / non-physical-branch | -1531.720 | physical-start-nonphysical-landing |
| ff_-40c_3.30v | 0 / 0 | v(ptat), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 2.973 / non-physical-branch | 0 / 0 | none | 2.973 / non-physical-branch | 30.894 | physical-start-nonphysical-landing |
| ff_-40c_3.63v | 0 / 0 | v(ptat), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 3.266 / non-physical-branch | 0 / 0 | none | 3.266 / non-physical-branch | 36.482 | physical-start-nonphysical-landing |
| ff_27c_2.97v | 0 / 0 | v(ptat), v(xdut.xtemp.nc), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t2), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 2.713 / non-physical-branch | 0 / 0 | none | 2.713 / ok | 20.880 | recovered-after-excursion |
| ff_27c_3.30v | 0 / 0 | v(ptat), v(xdut.xtemp.nc), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t2), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 3.017 / non-physical-branch | 0 / 0 | none | 3.017 / ok | 24.443 | recovered-after-excursion |
| ff_27c_3.63v | 0 / 0 | v(ptat), v(xdut.xtemp.nc), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t2), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 3.317 / non-physical-branch | 0 / 0 | none | 3.317 / ok | 28.340 | recovered-after-excursion |
| sf_27c_2.97v | 0 / 0 | v(ptat), v(xdut.xtemp.nc), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t2), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 2.684 / non-physical-branch | 0 / 0 | none | 2.684 / ok | 20.393 | recovered-after-excursion |
| sf_27c_3.30v | 0 / 0 | v(ptat), v(xdut.xtemp.nc), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t2), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 2.988 / non-physical-branch | 0 / 0 | none | 2.988 / ok | 23.814 | recovered-after-excursion |
| sf_27c_3.63v | 0 / 0 | v(ptat), v(xdut.xtemp.nc), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t2), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 3.29 / non-physical-branch | 0 / 0 | none | 3.29 / ok | 27.553 | recovered-after-excursion |
| fs_27c_2.97v | 0 / 0 | v(ptat), v(xdut.xtemp.nc), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t2), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 2.733 / non-physical-branch | 0 / 0 | none | 2.733 / ok | 19.330 | recovered-after-excursion |
| fs_27c_3.30v | 0 / 0 | v(ptat), v(xdut.xtemp.nc), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t2), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 3.037 / non-physical-branch | 0 / 0 | none | 3.037 / ok | 22.637 | recovered-after-excursion |
| fs_27c_3.63v | 0 / 0 | v(ptat), v(xdut.xtemp.nc), v(xdut.xtemp.ptat_trim), v(xdut.xtemp.xr1.t2), v(xdut.xtemp.xr2.t1), v(xdut.xtemp.xr2.t2), v(xdut.xtemp.xr2trim.t1) | 3.338 / non-physical-branch | 0 / 0 | none | 3.338 / ok | 26.263 | recovered-after-excursion |

## Effect of initialization

- recovered-after-excursion (11): tt_27c_2.97v, ss_27c_2.97v, ff_27c_2.97v, ff_27c_3.30v, ff_27c_3.63v, sf_27c_2.97v, sf_27c_3.30v, sf_27c_3.63v, fs_27c_2.97v, fs_27c_3.30v, fs_27c_3.63v.
- physical-start-nonphysical-landing (6): tt_27c_3.30v, ss_27c_3.30v, ss_27c_3.63v, ff_-40c_2.97v, ff_-40c_3.30v, ff_-40c_3.63v.
- recovered (1): tt_27c_3.63v.

The recovered groups identify where changing the initial operating point recovered the settled landing. A physical start followed by failure leaves the later startup trajectory to explain. Other unresolved pairs require a measured physical start and comparable waveforms.
## Links
- record: `sim/iq-top/records/20261226-032515-eb1de212-solver-sensitivity.md`
- json: `sim/iq-top/records/20261226-032515-eb1de212-solver-sensitivity.json`
- artifact_manifest: `manifests/artifacts/iq-top-20261226-032515-eb1de212-solver-sensitivity.manifest.json`
- artifact_summary: `manifests/artifacts/iq-top-20261226-032515-eb1de212-solver-sensitivity.summary.md`
- netlist_snapshots: `sim/iq-top/netlist-snapshots/20261226-032515-eb1de212-solver-sensitivity/`
- driver: `sim/iq-top/run_iq_sensitivity.py`
- manifest: `sim/iq-top/netlist-snapshots/20261226-032515-eb1de212-solver-sensitivity/experiment.json`
- original_record: `sim/iq-top/records/20261009-191705-df85523.md`
- control_record: `sim/iq-top/records/20261204-085238-5366e271-solver-sensitivity.md`
- **Timestamp / author**: 2026-12-26T03:25:15Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: (none)

Written by `sim/iq-top/run_iq_sensitivity.py record`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
