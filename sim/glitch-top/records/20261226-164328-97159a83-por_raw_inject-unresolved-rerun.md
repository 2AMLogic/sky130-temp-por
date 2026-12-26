# Record 20261226-164328-97159a83-por_raw_inject-unresolved-rerun

- **Record ID**: 20261226-164328-97159a83-por_raw_inject-unresolved-rerun
- **Experiment**: `glitch-top` — Assembled temp_por_top glitch immunity as two separately reported classes: POR_RAW-domain pulse injection (instrumented) and VDD-level supply glitches (unmodified), over the PVT grid
- **Kind**: tightened-tolerance re-run of the unresolved points of `20261220-085751-8c67d6ec-por_raw_inject-solver-disposition` (issue #811), class `por_raw_inject`, one corner per fleet job. A companion of that record, not a replacement.
- **What varies**: the deck's `.options` line (`.options method=gear trtol=50` to `.options method=gear trtol=50 reltol=2e-4 klu`), on the archived netlists of `20261220-003725-7dd3d970-por_raw_inject` (pre-#455 circuit). Each request is the archived one narrowed from 45 corners to one.
- **Grading**: the unchanged `sim/glitch-top/glitch_checker.py`. No immunity claim is added.
- **Carried forward**: the measurements, traces, artifact manifest and grading provenance are those of `20261226-162244-f52b27c3-por_raw_inject-unresolved-rerun`, unchanged and not re-graded. Only the control job ids, the units' earlier-attempt histories and the wording of the notes and table labels differ.
- **Timing**: `corner runtime s` is the corner's simulation time; `job elapsed s` is the whole fleet job, which the 3600 s job limit applies to.

## Result

| status | points |
|---|---:|
| not run | 1 |
| resolved | 0 |
| still unresolved | 1 |

## Pilot gate

| group | pilot | outcome | rest of group eligible |
|---|---|---|---|
| cube | `vdd_cube_v2_h2em05_s50000 ss_125c_3.30v` | PASS | yes |
| por_raw | `por_raw_cube_r1000_w0.0002_e2em05 fs_27c_3.30v` | PASS | yes |
| slew | `vdd_slew_v1.2_h0.0002_s200000 tt_27c_3.30v` | NONPHYSICAL | no |

## Negative controls (physical under `klu` in the #698 record; both classes)

| request | corner | `klu` verdict | this run | corner runtime s | differences beyond the agreement bands | reproduces |
|---|---|---|---|---:|---|---|
| `por_raw_cube_r1000_w0.0002_e2em05` | sf_-40c_3.30v | PASS | NONPHYSICAL | 11.582 | none | NO |
| `vdd_cube_v2_h2em05_s50000` | tt_27c_3.30v | PASS | PASS | 9.329 | none | yes |

## Every point

| request | corner | earlier disposition | this run | corner runtime s | job elapsed s | status |
|---|---|---|---|---:|---:|---|
| `por_raw_cube_r1000_w0.0002_e2em05` | fs_27c_3.30v | NONPHYSICAL-IN-EVERY-RUN | PASS | 11.132 | 23 | **still unresolved** |
| `por_raw_cube_r1000_w2em05_e2em05` | sf_-40c_3.63v | NONPHYSICAL-IN-EVERY-RUN | NOT_COVERED | - | - | **not run** |

## Reason per point

- `por_raw_cube_r1000_w0.0002_e2em05` fs_27c_3.30v: **still unresolved** -- a physical, passing, agreeing landing, but a negative control did not reproduce: physical in reltol2e-4-klu, PASSing and within the agreement bands of the predecessor's PASS reading
- `por_raw_cube_r1000_w2em05_e2em05` sf_-40c_3.63v: **not run** -- no fleet job answered for it: LAUNCH REFUSED (batch_no_capacity): batch backend failed: batch-fleet-provision.sh launch failed (exit 75): error: 48 vCPU already running + 192 vCPU in flight (launches admitted but not yet in the in

## Deck check: submitted netlist against the archived one

| request | corner | job id | lines differing | submitted sha256 = fleet-reported | other request differences |
|---|---|---|---|---|---|
| `por_raw_cube_r1000_w0.0002_e2em05` | fs_27c_3.30v | klt-sim-c2d6951526c4 | `.options method=gear trtol=50` to `.options method=gear trtol=50 reltol=2e-4 klu` | yes | batch.capacity_wait_s, options.save_mode (plus `corners.*`) |
| `por_raw_cube_r1000_w0.0002_e2em05` | sf_-40c_3.30v | klt-sim-bbd86d5c81e7 | `.options method=gear trtol=50` to `.options method=gear trtol=50 reltol=2e-4 klu` | yes | batch.capacity_wait_s, options.save_mode (plus `corners.*`) |
| `por_raw_cube_r1000_w2em05_e2em05` | sf_-40c_3.63v | None | `.options method=gear trtol=50` to `.options method=gear trtol=50 reltol=2e-4 klu` | no report | batch.capacity_wait_s, options.save_mode (plus `corners.*`) |

## Provenance

- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches sim/pdk.json pin); models `libs.tech/combined/sky130.lib.spice (resolved on the runner as /opt/pdk/sky130A/...)`
- **Tools**: ngspice-47 : Circuit level simulation program (host; the grid ran on the fleet); XSCHEM V3.4.7; Linux 7.0.0-1018-aws x86_64
- **Repo state**: `d42b89f5` on `feature/issue-811` (clean working tree)
- **Simulation source commit**: `8f0301227e4100bbb3111c874cc44296fb4e475a` (dirty at submit: False)
- **Fleet runner**: klt `0.10.0` / `ngspice-47`

## Notes
**What this run establishes.**

- Runtime did not stop any of the five measured jobs: the corners simulated in 9.3 to 236 s (corner runtime) and the fleet jobs took 22 to 252 s (job elapsed), all within the 3600 s job limit. This says nothing about the runtime of the other points: the unsubmitted slew point `vdd_slew_v1.2_h0.0002_s20000` `sf_125c_3.63v` already took 620 s under `klu`. With KLU, `reltol=2e-4` cost 9 to 15 s on four of the five pilot-stage units (`klu` alone: 10 to 18 s), and 236 s on the disagreeing cube point (`klu`: 15.8 s). The 48x figure quoted in the #698 README was a local probe of `reltol=2e-4` without KLU. The runtime of a 45-corner job, and of any unmeasured point, at this setting is unknown.
- The tightening moves non-physicality between points instead of removing it. The class A pilot `por_raw_cube_r1000_w0.0002_e2em05` `fs_27c_3.30v`, non-physical in every run of #698, lands physical PASS. The `por_raw` negative control `sf_-40c_3.30v`, physical PASS under `klu`, lands NONPHYSICAL: after the glitch the checker sees `v(xdut.xtemp.na)` and `v(xdut.xtemp.nb)` at -0.46 V and -0.69 V. The `slew` pilot `vdd_slew_v1.2_h0.0002_s200000` `tt_27c_3.30v` stays NONPHYSICAL with `v(xdut.xbias.na)` at -0.61 V after the dip, so its group's 44 points were not run (closed gate).
- Because one control did not reproduce, the plan's rule marks no point resolved. The disagreeing cube point `vdd_cube_v2_h2em05_s50000` `ss_125c_3.30v` lands physical PASS, and it lands where `klu` lands: within the agreement bands of the `klu` reading, and still apart from the predecessor's PASS reading, which has a release after t0 that this run does not observe. The tightened tolerance repeats the `klu` reading; it does not decide between the two.
- Each non-physical landing carries a `singular matrix` warning from the DC operating point (the control at `xdut.xbias.nb`, the slew pilot at `xdut.xtemp.ptat_trim`) and recovers through gmin stepping. Whether the physical landings carry the same warnings was not compared here.

**What the fleet allowed.** The fleet refused most launches (`batch_no_capacity`: the shared vCPU budget was oversubscribed by launches in flight and unconfirmed admissions), so each unit needed several 600 s capacity waits. The per-point reasons above say which points were refused and which were never submitted when the session's launch window closed.

**Next discriminator.** A tighter `reltol` is not it. The signature to explain is an internal node driven several hundred mV below ground after the event, on a different set of points for each solver setting. Vary what excites and damps that excursion rather than the tolerance: a shorter window around the event with a bounded maximum step, and the integration controls (`trtol`, method order). In parallel, look at the nodes the DC solve reports singular (`xbias.nb`, `xtemp.ptat_trim`): in both non-physical landings of this run the violating node belongs to the other of those two blocks. The remaining points need a session in which the fleet admits launches; `run --stage rest` and `--retry` resume this run only with its run directory restored (`run.json` with each launched job's receipt and report); otherwise start a fresh `run --stage pilot`.

**Correction.** `failed_earlier_attempts` of each unit is now read from the submits in `run.json`. The superseded record counted the archive an attach leaves as a further attempt of unknown result, one on each answered unit. No measured value or status changed. The two earlier timing figures are now labelled: the job limit applies to job elapsed time, not to the corner runtime.

## Links
- artifact_manifest: `manifests/artifacts/glitch-top-20261226-093308-d42b89f5-por_raw_inject-unresolved-rerun.manifest.json`
- artifact_summary: `manifests/artifacts/glitch-top-20261226-093308-d42b89f5-por_raw_inject-unresolved-rerun.summary.md`
- checker: `sim/glitch-top/glitch_checker.py`
- driver: `sim/glitch-top/run_glitch_unresolved.py`
- json: `sim/glitch-top/records/20261226-164328-97159a83-por_raw_inject-unresolved-rerun.json`
- netlist_snapshots: `sim/glitch-top/netlist-snapshots/20261226-164328-97159a83-por_raw_inject-unresolved-rerun/`
- plan: `sim/glitch-top/unresolved-rerun-plan.md`
- record: `sim/glitch-top/records/20261226-164328-97159a83-por_raw_inject-unresolved-rerun.md`
- source_disposition: `sim/glitch-top/records/20261220-085751-8c67d6ec-por_raw_inject-solver-disposition.json`
- **Timestamp / author**: 2026-12-26T16:43:28Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: 20261226-162244-f52b27c3-por_raw_inject-unresolved-rerun

Written by `sim/glitch-top/run_glitch_unresolved.py`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
