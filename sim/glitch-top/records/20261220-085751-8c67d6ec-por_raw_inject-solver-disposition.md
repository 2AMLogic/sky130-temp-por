# Record 20261220-085751-8c67d6ec-por_raw_inject-solver-disposition

- **Record ID**: 20261220-085751-8c67d6ec-por_raw_inject-solver-disposition
- **Experiment**: `glitch-top` — Assembled temp_por_top glitch immunity as two separately reported classes: POR_RAW-domain pulse injection (instrumented) and VDD-level supply glitches (unmodified), over the PVT grid
- **Kind**: numerical-setting (solver) disposition of the verdict moves between two saved class records (issue #698); class `por_raw_inject` only. A companion of the two class records it reads, not a replacement of either.
- **What this record is**: for every point whose saved verdict moved PASS to NONPHYSICAL or ERROR to NONPHYSICAL between the two records below: today's verdict and physicality evidence under the default solver and under numerical variants of the same committed deck, and a disposition (solver artifact; a disagreeing physical landing; non-physical under every setting; ungraded).
- **Grading**: the unchanged `sim/glitch-top/glitch_checker.py` and the measurement definitions of `sim/glitch-top/experiment.json` as written. A PASS below re-grades one point under one numerical setting; no immunity claim is made.

## The two saved records this disposition reads

| | predecessor | successor |
|---|---|---|
| record | `20261012-113515-25e2978-por_raw_inject` | `20261220-003725-7dd3d970-por_raw_inject` |
| recorded | 2026-10-12T11:35:15Z | 2026-12-20T00:37:25Z |
| open_pdks (client) | `c6d73a35f524` | `f6eeac7dad08` |
| runner PDK stamps | `(client-side report, not a runner stamp) open_pdks c6d73a35f524070e85faff4a6a9eef49553ebc2b` | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` |
| fleet stamps vs pin | None | match |
| fleet ngspice | `ngspice-46` | `ngspice-47` |
| fleet runner klt | `0.5.0` | `0.10.0` |
| totals | PASS 152 NONP 172 UNRE 81 | PASS 153 NONP 171 UNRE 81 |
| deck | live testbench at `25e2978dd7ea` | predecessor_snapshot: the predecessor's committed decks |

Verdict moves predecessor to successor over 405 paired points: PASS to NONPHYSICAL: 22, NONPHYSICAL to PASS: 23, NONPHYSICAL to UNRESOLVED: 3, UNRESOLVED to NONPHYSICAL: 3.

## Investigation set

Every point whose saved verdict moved PASS to NONPHYSICAL or ERROR to NONPHYSICAL: **22 point(s) in 6 request(s)** (PASS to NONPHYSICAL: 22). A fleet request covers all 45 PVT corners of its request; the disposition rows name the investigation points by exact (request tag, corner id) and every other corner is graded and counted in the unit table only.

| request | moved | corners |
|---|---|---|
| `por_raw_control` | PASS to NONPHYSICAL 2 | PASS to NONPHYSICAL: sf_-40c_3.30v, tt_-40c_2.97v |
| `por_raw_cube_r1000_w0.0002_e2em05` | PASS to NONPHYSICAL 4 | PASS to NONPHYSICAL: fs_27c_3.30v, sf_-40c_3.30v, sf_-40c_3.63v, tt_-40c_2.97v |
| `por_raw_cube_r1000_w0.002_e2em05` | PASS to NONPHYSICAL 7 | PASS to NONPHYSICAL: ff_-40c_3.30v, fs_-40c_3.63v, fs_27c_2.97v, sf_-40c_3.30v, sf_-40c_3.63v, tt_-40c_2.97v, tt_-40c_3.30v |
| `por_raw_cube_r1000_w2em05_e2em05` | PASS to NONPHYSICAL 4 | PASS to NONPHYSICAL: sf_-40c_3.30v, sf_-40c_3.63v, tt_-40c_2.97v, tt_27c_2.97v |
| `por_raw_edge_r1000_w0.0002_e0.0002` | PASS to NONPHYSICAL 1 | PASS to NONPHYSICAL: tt_-40c_2.97v |
| `por_raw_edge_r1000_w0.0002_e1em05` | PASS to NONPHYSICAL 4 | PASS to NONPHYSICAL: fs_-40c_2.97v, sf_-40c_2.97v, ss_-40c_2.97v, tt_27c_3.30v |

## Deck source and what varies

- **Deck**: the archived netlists of record `20261220-003725-7dd3d970-por_raw_inject` (`sim/glitch-top/netlist-snapshots/20261220-003725-7dd3d970-por_raw_inject/<request>.netlist.spice`, read at launch from commit `8c67d6ec5b40cd6ba700c4d6dae3c257ec5a3172`), the circuit revision `25e2978dd7ea61de60f190cd1e0f98962bcd828c` of the saved records; the live testbench and `design/netlist` were not netlisted.
- **What varies**: the deck's single `.options` line only. 18 of 18 submitted decks are exactly the archived deck with their variant's options line, and no request differs from the archived one outside the declared transport/export keys.
- **Export**: every unit's request carries `options.save_mode = "netlist"` (the saved set is the deck's own 21-vector .save set, exactly the vectors the checker reads, instead of klt's `save all` widening; a transport setting that reaches no numerics, identical on the control and every variant).
- **Local probe** behind the two settings not submitted (this host's ngspice, `vdd_cube_v2_h2em05_s50000` `tt_27c_3.30v`): `default` 9975 points, 8.6 s; `trtol7` 9975 points, 8.6 s; `reltol2e-4` 173263 points, 417.6 s.

| variant | `.options` line | what changes | units | fleet jobs | PASS | FAIL | ERROR | NONPHYSICAL | UNRESOLVED | NOT_COVERED |
|---|---|---|---:|---:|---|---|---|---|---|---|
| `default` | `.options method=gear trtol=50` | the archived deck unchanged: the control | 6 | 6 | 153 | 0 | 0 | 117 | 0 | 0 |
| `klu` | `.options method=gear trtol=50 klu` | linear solver only: KLU in place of the fleet's default (SPARSE); method, reltol and trtol unchanged | 6 | 6 | 202 | 0 | 0 | 68 | 0 | 0 |
| `trap` | `.options method=trap trtol=50` | integration method only: trapezoidal in place of gear; solver, reltol and trtol unchanged | 6 | 6 | 7 | 0 | 0 | 262 | 1 | 0 |

Verdicts of the saved successor against today's result under each setting over the points both carry (a set that moves when only the `.options` line changes is the signature this sweep looks for):

- successor to `default`: no verdict changed
- successor to `klu`: PASS to NONPHYSICAL: 21, NONPHYSICAL to PASS: 70
- successor to `trap`: PASS to NONPHYSICAL: 149, NONPHYSICAL to PASS: 3, NONPHYSICAL to UNRESOLVED: 1

## Provenance

- **PDK**: sky130A @ open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches sim/pdk.json pin); models `libs.tech/combined/sky130.lib.spice (resolved on the runner as /opt/pdk/sky130A/...)`
- **Tools**: ngspice-47 : Circuit level simulation program (host; the grid ran on the fleet); XSCHEM V3.4.7; Linux 7.0.0-1018-aws x86_64
- **Repo state**: `8c67d6ec` on `feature/issue-698` (clean working tree)
- **Simulation source commit** (grid submitted from): `8c67d6ec5b40cd6ba700c4d6dae3c257ec5a3172` (dirty at submit: False; pushed to a remote branch at submit: True)
- **Grading source commit**: `8c67d6ec5b40cd6ba700c4d6dae3c257ec5a3172` (dirty at grading: False; pushed: True)
- **Deck inputs between the two commits** (`design/netlist`, `sim/glitch-top/testbench`, `sim/spiceinit`, `sim/pdk.json`): identical
- **Submitted netlist vs fleet report sha256**: 18 of 18 compared pair(s) match
- **Fleet runner**: klt `0.10.0` / `ngspice-47` (client klt `klt 0.10.8.dev262+g14bbcde2cadf`); client/runner klt skew accepted with batch.runner_version_check=warn; the runner ignores options.ngspice_init so a netlist-carried `set ng_nomodcheck` is used
- **Corner matrix**: process tt, ss, ff, sf, fs; temperature -40 C, 27 C, 125 C; starting supply 2.97 V, 3.30 V, 3.63 V
- **Agreement bands** (two readings count as one when |new - old| <= max(relative x |old|, absolute), in each measurement's printed unit): POR_RAW dwell < V_MID 1% or 0; VDD dwell < V_MUST 1% or 0; POR_RAW min 1% or 0.001; peak injected current 1% or 0; VDD min after t0 0% or 0.001; baseline delivered bias 1% or 1e-05; release before t0 1% or 0; release after t0 1% or 0.001; recovery delay 1% or 0.001.

## Units: fleet submissions and outcome counts

| unit (request / variant) | deck sha256 submitted / reported | archived modulo options | request differences [archived, submitted] | runner PDK stamp | fleet outcome | job id | instance | elapsed s | PASS | FAIL | ERROR | NONPHYSICAL | UNRESOLVED | NOT_COVERED |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `por_raw_control` / `default` | `e2d6d87740ac` / `e2d6d87740ac` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-a506c28ff564 | m6i.4xlarge | 71 | 30 | 0 | 0 | 15 | 0 | 0 |
| `por_raw_cube_r1000_w0.0002_e2em05` / `default` | `02f8d98a600d` / `02f8d98a600d` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-faa02d6ed24e | m6i.4xlarge | 74 | 26 | 0 | 0 | 19 | 0 | 0 |
| `por_raw_cube_r1000_w0.002_e2em05` / `default` | `f6aa174dfb7d` / `f6aa174dfb7d` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-5a5ae8308f68 | m6i.4xlarge | 78 | 24 | 0 | 0 | 21 | 0 | 0 |
| `por_raw_cube_r1000_w2em05_e2em05` / `default` | `f5256650f574` / `f5256650f574` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-58ad32db4559 | m6i.4xlarge | 97 | 27 | 0 | 0 | 18 | 0 | 0 |
| `por_raw_edge_r1000_w0.0002_e0.0002` / `default` | `151136d178fe` / `151136d178fe` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-31d1d7cef650 | m6i.4xlarge | 43 | 19 | 0 | 0 | 26 | 0 | 0 |
| `por_raw_edge_r1000_w0.0002_e1em05` / `default` | `9c93c2f546f6` / `9c93c2f546f6` | yes | batch.capacity_wait_s [1800.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-954575498ee9 | m6i.4xlarge | 111 | 27 | 0 | 0 | 18 | 0 | 0 |
| `por_raw_control` / `klu` | `d7594e86a80f` / `d7594e86a80f` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-d72b9bcf059e | m6i.4xlarge | 106 | 39 | 0 | 0 | 6 | 0 | 0 |
| `por_raw_cube_r1000_w0.0002_e2em05` / `klu` | `6966d9b5faea` / `6966d9b5faea` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-24c357c80be3 | m6i.4xlarge | 174 | 35 | 0 | 0 | 10 | 0 | 0 |
| `por_raw_cube_r1000_w0.002_e2em05` / `klu` | `c5dba4dde1fe` / `c5dba4dde1fe` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-4e16573bd156 | m6i.4xlarge | 162 | 34 | 0 | 0 | 11 | 0 | 0 |
| `por_raw_cube_r1000_w2em05_e2em05` / `klu` | `fb5d3cdf3224` / `fb5d3cdf3224` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-7f3065ffcd19 | m6i.4xlarge | 112 | 35 | 0 | 0 | 10 | 0 | 0 |
| `por_raw_edge_r1000_w0.0002_e0.0002` / `klu` | `59f191d7334e` / `59f191d7334e` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | error | klt-sim-6d36cb7ad166 | m6i.4xlarge | 163 | 24 | 0 | 0 | 21 | 0 | 0 |
| `por_raw_edge_r1000_w0.0002_e1em05` / `klu` | `8ae7f801d39f` / `8ae7f801d39f` | yes | batch.capacity_wait_s [1800.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-14dc11fa8c68 | m6i.4xlarge | 154 | 35 | 0 | 0 | 10 | 0 | 0 |
| `por_raw_control` / `trap` | `7ec6a197b0c3` / `7ec6a197b0c3` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-2c0d926ca9fe | m6i.4xlarge | 98 | 0 | 0 | 0 | 45 | 0 | 0 |
| `por_raw_cube_r1000_w0.0002_e2em05` / `trap` | `5552d968a751` / `5552d968a751` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-bc8ddfa5f56a | m6i.4xlarge | 101 | 1 | 0 | 0 | 44 | 0 | 0 |
| `por_raw_cube_r1000_w0.002_e2em05` / `trap` | `0b65e63dd843` / `0b65e63dd843` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-b236375d5ef5 | m6i.4xlarge | 108 | 0 | 0 | 0 | 45 | 0 | 0 |
| `por_raw_cube_r1000_w2em05_e2em05` / `trap` | `de851a88d9ad` / `de851a88d9ad` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-2e65cdd1be71 | m6i.4xlarge | 108 | 0 | 0 | 0 | 45 | 0 | 0 |
| `por_raw_edge_r1000_w0.0002_e0.0002` / `trap` | `cd32fa0a39d8` / `cd32fa0a39d8` | yes | batch.capacity_wait_s [900.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-0c398d7fb79c | m6i.4xlarge | 53 | 6 | 0 | 0 | 38 | 1 | 0 |
| `por_raw_edge_r1000_w0.0002_e1em05` / `trap` | `ec193b6509c9` / `ec193b6509c9` | yes | batch.capacity_wait_s [1800.0, 600.0]; options.save_mode [None, 'netlist'] | `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` | pass | klt-sim-5a3244aad169 | m6i.4xlarge | 165 | 0 | 0 | 0 | 45 | 0 | 0 |

Failure codes (graded points): none
NONPHYSICAL breakdown (a point may count in several rows): {"NONPHYSICAL total": 447, "post-glitch node violation": 102, "pre-glitch node violation": 295, "supply current reversed at baseline": 292, "supply current reversed at end": 365}

## Disposition of the investigation points

Verdicts per setting (`default` is the control). The physicality rows then give, per point and setting, the checker's own evidence: the settled supply current `-i(BVDD)`, its reversal at the end or at baseline, and the saved nodes outside the rails band with their min/max.

| request | corner | move | saved predecessor | saved successor | default | klu | trap | disposition |
|---|---|---|---|---|---|---|---|---|
| `por_raw_control` | sf_-40c_3.30v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_control` | tt_-40c_2.97v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w0.0002_e2em05` | fs_27c_3.30v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | NONPHYS | NONPHYS | **NONPHYSICAL-IN-EVERY-RUN** |
| `por_raw_cube_r1000_w0.0002_e2em05` | sf_-40c_3.30v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w0.0002_e2em05` | sf_-40c_3.63v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w0.0002_e2em05` | tt_-40c_2.97v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w0.002_e2em05` | ff_-40c_3.30v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w0.002_e2em05` | fs_-40c_3.63v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w0.002_e2em05` | fs_27c_2.97v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w0.002_e2em05` | sf_-40c_3.30v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w0.002_e2em05` | sf_-40c_3.63v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w0.002_e2em05` | tt_-40c_2.97v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w0.002_e2em05` | tt_-40c_3.30v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w2em05_e2em05` | sf_-40c_3.30v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w2em05_e2em05` | sf_-40c_3.63v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | NONPHYS | NONPHYS | **NONPHYSICAL-IN-EVERY-RUN** |
| `por_raw_cube_r1000_w2em05_e2em05` | tt_-40c_2.97v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_cube_r1000_w2em05_e2em05` | tt_27c_2.97v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_edge_r1000_w0.0002_e0.0002` | tt_-40c_2.97v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_edge_r1000_w0.0002_e1em05` | fs_-40c_2.97v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_edge_r1000_w0.0002_e1em05` | sf_-40c_2.97v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_edge_r1000_w0.0002_e1em05` | ss_-40c_2.97v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |
| `por_raw_edge_r1000_w0.0002_e1em05` | tt_27c_3.30v | PASS to NONPHYSICAL | PASS | NONPHYS | NONPHYS | PASS | NONPHYS | **SOLVER-ARTIFACT** |

### Physicality evidence per point and setting

| request | corner | saved successor | default | klu | trap |
|---|---|---|---|---|---|
| `por_raw_control` | sf_-40c_3.30v | non-physical; pre-glitch: v(xdut.xbias.nb) [-1.99e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A) | non-physical; pre-glitch: v(xdut.xbias.nb) [-1.99e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A) | physical; settled supply current 3e-05 A | non-physical; pre-glitch: v(ctat) [-0.332, -0.328] V, v(xdut.xtemp.na) [-0.333, -0.301] V; supply current reversed at end (-0.00289 A); reversed at baseline (-0.00289 A) |
| `por_raw_control` | tt_-40c_2.97v | non-physical; pre-glitch: v(ctat) [3.46e+04, 3.99e+04] V, v(xdut.xtemp.na) [-2.75e+03, -1.97e+03] V, v(xdut.xtemp.nb) [-0.605, -0.51] V | non-physical; pre-glitch: v(ctat) [3.46e+04, 3.99e+04] V, v(xdut.xtemp.na) [-2.75e+03, -1.97e+03] V, v(xdut.xtemp.nb) [-0.605, -0.51] V | physical; settled supply current 2.44e-05 A | non-physical; pre-glitch: v(xdut.xtemp.nb) [4.56, 4.57] V; supply current reversed at end (-0.00778 A); reversed at baseline (-0.00778 A) |
| `por_raw_cube_r1000_w0.0002_e2em05` | fs_27c_3.30v | non-physical; supply current reversed at end (-0.00321 A) | non-physical; supply current reversed at end (-0.00321 A) | non-physical; supply current reversed at end (-0.00159 A) | non-physical; post-glitch: v(xdut.xtemp.nb) [-0.33, -0.3] V; supply current reversed at end (-0.00159 A); reversed at baseline (-0.000415 A) |
| `por_raw_cube_r1000_w0.0002_e2em05` | sf_-40c_3.30v | non-physical; pre-glitch: v(xdut.xbias.nb) [-2.01e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A) | non-physical; pre-glitch: v(xdut.xbias.nb) [-2.01e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A) | physical; settled supply current 3e-05 A | non-physical; pre-glitch: v(ctat) [-0.332, -0.328] V, v(xdut.xtemp.na) [-0.333, -0.301] V; supply current reversed at end (-0.00289 A); reversed at baseline (-0.00289 A) |
| `por_raw_cube_r1000_w0.0002_e2em05` | sf_-40c_3.63v | non-physical; supply current reversed at end (-0.00114 A) | non-physical; supply current reversed at end (-0.00114 A) | physical; settled supply current 3.54e-05 A | non-physical; pre-glitch: v(ptat) [4.95, 5.39] V, v(xdut.xtemp.nb) [-0.36, -0.304] V; supply current reversed at end (-0.00736 A); reversed at baseline (-0.00725 A) |
| `por_raw_cube_r1000_w0.0002_e2em05` | tt_-40c_2.97v | non-physical; pre-glitch: v(ctat) [-1.06, 3.99e+04] V, v(xdut.xtemp.na) [-3.19e+03, -90.2] V, v(xdut.xtemp.nb) [-2.58, -0.33] V; supply current reversed at end (-0.00157 A) | non-physical; pre-glitch: v(ctat) [-1.06, 3.99e+04] V, v(xdut.xtemp.na) [-3.19e+03, -90.2] V, v(xdut.xtemp.nb) [-2.58, -0.33] V; supply current reversed at end (-0.00157 A) | physical; settled supply current 2.44e-05 A | non-physical; pre-glitch: v(xdut.xtemp.nb) [4.56, 4.57] V; supply current reversed at end (-0.00778 A); reversed at baseline (-0.00778 A) |
| `por_raw_cube_r1000_w0.002_e2em05` | ff_-40c_3.30v | non-physical; post-glitch: v(xdut.xtemp.nb) [4.9, 4.91] V; supply current reversed at end (-0.00466 A) | non-physical; post-glitch: v(xdut.xtemp.nb) [4.9, 4.91] V; supply current reversed at end (-0.00466 A) | physical; settled supply current 3.09e-05 A | non-physical; pre-glitch: v(ptat) [-2.41, -1.26] V, v(xdut.xtemp.nb) [-0.311, -0.3] V; supply current reversed at end (-0.00134 A); reversed at baseline (-0.00134 A) |
| `por_raw_cube_r1000_w0.002_e2em05` | fs_-40c_3.63v | non-physical; post-glitch: v(xdut.xbias.na) [-2.26, -0.649] V, v(xdut.xbias.nb) [-1.48e+08, -2.36e+03] V; supply current reversed at end (-0.00552 A) | non-physical; post-glitch: v(xdut.xbias.na) [-2.26, -0.649] V, v(xdut.xbias.nb) [-1.48e+08, -2.36e+03] V; supply current reversed at end (-0.00552 A) | physical; settled supply current 3.36e-05 A | non-physical; pre-glitch: v(ptat) [4.92, 5.37] V, v(xdut.xtemp.nb) [5.22, 5.23] V; supply current reversed at end (-0.0122 A); reversed at baseline (-0.0122 A) |
| `por_raw_cube_r1000_w0.002_e2em05` | fs_27c_2.97v | non-physical; post-glitch: v(xdut.xtemp.nb) [4.5, 4.51] V; supply current reversed at end (-0.00468 A) | non-physical; post-glitch: v(xdut.xtemp.nb) [4.5, 4.51] V; supply current reversed at end (-0.00468 A) | physical; settled supply current 1.93e-05 A | non-physical; post-glitch: v(xdut.xtemp.nb) [-0.359, -0.3] V; supply current reversed at end (-0.00174 A); reversed at baseline (-0.00174 A) |
| `por_raw_cube_r1000_w0.002_e2em05` | sf_-40c_3.30v | non-physical; pre-glitch: v(xdut.xbias.nb) [-2.22e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A) | non-physical; pre-glitch: v(xdut.xbias.nb) [-2.22e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A) | physical; settled supply current 3e-05 A | non-physical; pre-glitch: v(ctat) [-0.332, -0.328] V, v(xdut.xtemp.na) [-0.333, -0.301] V; supply current reversed at end (-0.00289 A); reversed at baseline (-0.00289 A) |
| `por_raw_cube_r1000_w0.002_e2em05` | sf_-40c_3.63v | non-physical; supply current reversed at end (-0.00114 A) | non-physical; supply current reversed at end (-0.00114 A) | physical; settled supply current 3.54e-05 A | non-physical; pre-glitch: v(ptat) [4.95, 5.39] V, v(xdut.xtemp.nb) [-0.36, -0.3] V; supply current reversed at end (-0.00736 A); reversed at baseline (-0.00725 A) |
| `por_raw_cube_r1000_w0.002_e2em05` | tt_-40c_2.97v | non-physical; pre-glitch: v(ctat) [-1.06, 3.99e+04] V, v(xdut.xtemp.na) [-3.19e+03, -90.2] V, v(xdut.xtemp.nb) [-2.58, -0.33] V; supply current reversed at end (-0.00157 A) | non-physical; pre-glitch: v(ctat) [-1.06, 3.99e+04] V, v(xdut.xtemp.na) [-3.19e+03, -90.2] V, v(xdut.xtemp.nb) [-2.58, -0.33] V; supply current reversed at end (-0.00157 A) | physical; settled supply current 2.44e-05 A | non-physical; pre-glitch: v(xdut.xtemp.nb) [4.56, 4.57] V; supply current reversed at end (-0.00778 A); reversed at baseline (-0.00778 A) |
| `por_raw_cube_r1000_w0.002_e2em05` | tt_-40c_3.30v | non-physical; post-glitch: v(xdut.xbias.nb) [-2.06e+08, -1.02e+04] V, v(xdut.xbias.pg) [-1.61, -1.01] V; supply current reversed at end (-0.00321 A) | non-physical; post-glitch: v(xdut.xbias.nb) [-2.06e+08, -1.02e+04] V, v(xdut.xbias.pg) [-1.61, -1.01] V; supply current reversed at end (-0.00321 A) | physical; settled supply current 2.92e-05 A | non-physical; post-glitch: v(ptat) [3.85, 4.2] V, v(xdut.xtemp.nb) [-0.433, -0.433] V; supply current reversed at end (-0.00138 A) |
| `por_raw_cube_r1000_w2em05_e2em05` | sf_-40c_3.30v | non-physical; pre-glitch: v(xdut.xbias.nb) [-1.99e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A) | non-physical; pre-glitch: v(xdut.xbias.nb) [-1.99e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A) | physical; settled supply current 3e-05 A | non-physical; pre-glitch: v(ctat) [-0.332, -0.328] V, v(ptat) [-2.11, -1.21] V, v(xdut.xtemp.na) [-0.333, -0.301] V; supply current reversed at end (-0.00288 A); reversed at baseline (-0.00289 A) |
| `por_raw_cube_r1000_w2em05_e2em05` | sf_-40c_3.63v | non-physical; supply current reversed at end (-0.00114 A) | non-physical; supply current reversed at end (-0.00114 A) | non-physical; post-glitch: v(ptat) [-2.13, -1.33] V; supply current reversed at end (-0.00114 A) | non-physical; pre-glitch: v(ptat) [4.95, 5.39] V, v(xdut.xtemp.nb) [-0.36, -0.308] V; supply current reversed at end (-0.00736 A); reversed at baseline (-0.00725 A) |
| `por_raw_cube_r1000_w2em05_e2em05` | tt_-40c_2.97v | non-physical; pre-glitch: v(ctat) [-0.719, 3.99e+04] V, v(ptat) [-2.15, -1.68] V, v(xdut.xtemp.na) [-2.75e+03, -78.4] V, v(xdut.xtemp.nb) [-1.31, -0.51] V; supply current reversed at end (-0.00157 A) | non-physical; pre-glitch: v(ctat) [-0.719, 3.99e+04] V, v(ptat) [-2.15, -1.68] V, v(xdut.xtemp.na) [-2.75e+03, -78.4] V, v(xdut.xtemp.nb) [-1.31, -0.51] V; supply current reversed at end (-0.00157 A) | physical; settled supply current 2.44e-05 A | non-physical; pre-glitch: v(ptat) [4.27, 4.72] V, v(xdut.xtemp.nb) [4.56, 4.57] V; supply current reversed at end (-0.014 A); reversed at baseline (-0.00778 A) |
| `por_raw_cube_r1000_w2em05_e2em05` | tt_27c_2.97v | non-physical; post-glitch: v(xdut.xtemp.nb) [4.5, 4.53] V; supply current reversed at end (-0.00467 A) | non-physical; post-glitch: v(xdut.xtemp.nb) [4.5, 4.53] V; supply current reversed at end (-0.00467 A) | physical; settled supply current 1.99e-05 A | non-physical; post-glitch: v(xdut.xtemp.nb) [-0.336, -0.3] V; supply current reversed at end (-0.00333 A); reversed at baseline (-0.00333 A) |
| `por_raw_edge_r1000_w0.0002_e0.0002` | tt_-40c_2.97v | non-physical; post-glitch: v(ptat) [4.24, 4.71] V, v(xdut.xtemp.nb) [4.57, 4.58] V; supply current reversed at end (-0.0109 A) | non-physical; post-glitch: v(ptat) [4.24, 4.71] V, v(xdut.xtemp.nb) [4.57, 4.58] V; supply current reversed at end (-0.0109 A) | physical; settled supply current 2.44e-05 A | non-physical; post-glitch: v(xdut.xtemp.nb) [-0.319, -0.3] V; supply current reversed at end (-0.00157 A); reversed at baseline (-0.00157 A) |
| `por_raw_edge_r1000_w0.0002_e1em05` | fs_-40c_2.97v | non-physical; pre-glitch: v(ctat) [13.1, 4.86e+04] V, v(xdut.xtemp.na) [-3.18e+03, -2.03e+03] V, v(xdut.xtemp.nb) [-0.541, 4.58] V; supply current reversed at end (-0.00127 A) | non-physical; pre-glitch: v(ctat) [13.1, 4.86e+04] V, v(xdut.xtemp.na) [-3.18e+03, -2.03e+03] V, v(xdut.xtemp.nb) [-0.541, 4.58] V; supply current reversed at end (-0.00127 A) | physical; settled supply current 2.37e-05 A | non-physical; pre-glitch: v(ctat) [-0.686, -0.36] V, v(xdut.xtemp.na) [-0.799, -0.357] V, v(xdut.xtemp.nb) [4.56, 4.58] V; supply current reversed at end (-0.00631 A); reversed at baseline (-0.00631 A) |
| `por_raw_edge_r1000_w0.0002_e1em05` | sf_-40c_2.97v | non-physical; supply current reversed at end (-0.00307 A); reversed at baseline (-0.00307 A) | non-physical; supply current reversed at end (-0.00307 A); reversed at baseline (-0.00307 A) | physical; settled supply current 2.51e-05 A | non-physical; pre-glitch: v(xdut.xtemp.nb) [-0.804, -0.304] V; supply current reversed at end (-0.00152 A); reversed at baseline (-0.00152 A) |
| `por_raw_edge_r1000_w0.0002_e1em05` | ss_-40c_2.97v | non-physical; post-glitch: v(xdut.xbias.nb) [-3.03e+08, -1.2e+04] V; supply current reversed at end (-0.00729 A) | non-physical; post-glitch: v(xdut.xbias.nb) [-3.03e+08, -1.2e+04] V; supply current reversed at end (-0.00729 A) | physical; settled supply current 2.31e-05 A | non-physical; pre-glitch: v(ctat) [-0.417, -0.403] V, v(ptat) [4.24, 4.71] V, v(xdut.xtemp.na) [-0.412, -0.403] V, v(xdut.xtemp.nb) [4.57, 4.57] V; supply current reversed at end (-0.0125 A); reversed at baseline (-0.0125 A) |
| `por_raw_edge_r1000_w0.0002_e1em05` | tt_27c_3.30v | non-physical; supply current reversed at end (-0.00155 A) | non-physical; supply current reversed at end (-0.00155 A) | physical; settled supply current 2.32e-05 A | non-physical; supply current reversed at end (-0.0032 A); reversed at baseline (-0.0032 A) |

### Basis of each disposition

- `por_raw_control` sf_-40c_3.30v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; pre-glitch: v(xdut.xbias.nb) [-1.99e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A)]; trap [non-physical; pre-glitch: v(ctat) [-0.332, -0.328] V, v(xdut.xtemp.na) [-0.333, -0.301] V; supply current reversed at end (-0.00289 A); reversed at baseline (-0.00289 A)]
- `por_raw_control` tt_-40c_2.97v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; pre-glitch: v(ctat) [3.46e+04, 3.99e+04] V, v(xdut.xtemp.na) [-2.75e+03, -1.97e+03] V, v(xdut.xtemp.nb) [-0.605, -0.51] V]; trap [non-physical; pre-glitch: v(xdut.xtemp.nb) [4.56, 4.57] V; supply current reversed at end (-0.00778 A); reversed at baseline (-0.00778 A)]
- `por_raw_cube_r1000_w0.0002_e2em05` fs_27c_3.30v: **NONPHYSICAL-IN-EVERY-RUN** -- no setting that produced a result landed this point physical (default, klu, trap); non-physical in default, klu, trap: default [non-physical; supply current reversed at end (-0.00321 A)]; klu [non-physical; supply current reversed at end (-0.00159 A)]; trap [non-physical; post-glitch: v(xdut.xtemp.nb) [-0.33, -0.3] V; supply current reversed at end (-0.00159 A); reversed at baseline (-0.000415 A)]; the solver-artifact reading is NOT established at this point
- `por_raw_cube_r1000_w0.0002_e2em05` sf_-40c_3.30v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; pre-glitch: v(xdut.xbias.nb) [-2.01e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A)]; trap [non-physical; pre-glitch: v(ctat) [-0.332, -0.328] V, v(xdut.xtemp.na) [-0.333, -0.301] V; supply current reversed at end (-0.00289 A); reversed at baseline (-0.00289 A)]
- `por_raw_cube_r1000_w0.0002_e2em05` sf_-40c_3.63v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; supply current reversed at end (-0.00114 A)]; trap [non-physical; pre-glitch: v(ptat) [4.95, 5.39] V, v(xdut.xtemp.nb) [-0.36, -0.304] V; supply current reversed at end (-0.00736 A); reversed at baseline (-0.00725 A)]
- `por_raw_cube_r1000_w0.0002_e2em05` tt_-40c_2.97v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; pre-glitch: v(ctat) [-1.06, 3.99e+04] V, v(xdut.xtemp.na) [-3.19e+03, -90.2] V, v(xdut.xtemp.nb) [-2.58, -0.33] V; supply current reversed at end (-0.00157 A)]; trap [non-physical; pre-glitch: v(xdut.xtemp.nb) [4.56, 4.57] V; supply current reversed at end (-0.00778 A); reversed at baseline (-0.00778 A)]
- `por_raw_cube_r1000_w0.002_e2em05` ff_-40c_3.30v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; post-glitch: v(xdut.xtemp.nb) [4.9, 4.91] V; supply current reversed at end (-0.00466 A)]; trap [non-physical; pre-glitch: v(ptat) [-2.41, -1.26] V, v(xdut.xtemp.nb) [-0.311, -0.3] V; supply current reversed at end (-0.00134 A); reversed at baseline (-0.00134 A)]
- `por_raw_cube_r1000_w0.002_e2em05` fs_-40c_3.63v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; post-glitch: v(xdut.xbias.na) [-2.26, -0.649] V, v(xdut.xbias.nb) [-1.48e+08, -2.36e+03] V; supply current reversed at end (-0.00552 A)]; trap [non-physical; pre-glitch: v(ptat) [4.92, 5.37] V, v(xdut.xtemp.nb) [5.22, 5.23] V; supply current reversed at end (-0.0122 A); reversed at baseline (-0.0122 A)]
- `por_raw_cube_r1000_w0.002_e2em05` fs_27c_2.97v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; post-glitch: v(xdut.xtemp.nb) [4.5, 4.51] V; supply current reversed at end (-0.00468 A)]; trap [non-physical; post-glitch: v(xdut.xtemp.nb) [-0.359, -0.3] V; supply current reversed at end (-0.00174 A); reversed at baseline (-0.00174 A)]
- `por_raw_cube_r1000_w0.002_e2em05` sf_-40c_3.30v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; pre-glitch: v(xdut.xbias.nb) [-2.22e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A)]; trap [non-physical; pre-glitch: v(ctat) [-0.332, -0.328] V, v(xdut.xtemp.na) [-0.333, -0.301] V; supply current reversed at end (-0.00289 A); reversed at baseline (-0.00289 A)]
- `por_raw_cube_r1000_w0.002_e2em05` sf_-40c_3.63v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; supply current reversed at end (-0.00114 A)]; trap [non-physical; pre-glitch: v(ptat) [4.95, 5.39] V, v(xdut.xtemp.nb) [-0.36, -0.3] V; supply current reversed at end (-0.00736 A); reversed at baseline (-0.00725 A)]
- `por_raw_cube_r1000_w0.002_e2em05` tt_-40c_2.97v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; pre-glitch: v(ctat) [-1.06, 3.99e+04] V, v(xdut.xtemp.na) [-3.19e+03, -90.2] V, v(xdut.xtemp.nb) [-2.58, -0.33] V; supply current reversed at end (-0.00157 A)]; trap [non-physical; pre-glitch: v(xdut.xtemp.nb) [4.56, 4.57] V; supply current reversed at end (-0.00778 A); reversed at baseline (-0.00778 A)]
- `por_raw_cube_r1000_w0.002_e2em05` tt_-40c_3.30v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; post-glitch: v(xdut.xbias.nb) [-2.06e+08, -1.02e+04] V, v(xdut.xbias.pg) [-1.61, -1.01] V; supply current reversed at end (-0.00321 A)]; trap [non-physical; post-glitch: v(ptat) [3.85, 4.2] V, v(xdut.xtemp.nb) [-0.433, -0.433] V; supply current reversed at end (-0.00138 A)]
- `por_raw_cube_r1000_w2em05_e2em05` sf_-40c_3.30v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; pre-glitch: v(xdut.xbias.nb) [-1.99e+08, -4.19e+03] V; supply current reversed at end (-0.00557 A); reversed at baseline (-0.00557 A)]; trap [non-physical; pre-glitch: v(ctat) [-0.332, -0.328] V, v(ptat) [-2.11, -1.21] V, v(xdut.xtemp.na) [-0.333, -0.301] V; supply current reversed at end (-0.00288 A); reversed at baseline (-0.00289 A)]
- `por_raw_cube_r1000_w2em05_e2em05` sf_-40c_3.63v: **NONPHYSICAL-IN-EVERY-RUN** -- no setting that produced a result landed this point physical (default, klu, trap); non-physical in default, klu, trap: default [non-physical; supply current reversed at end (-0.00114 A)]; klu [non-physical; post-glitch: v(ptat) [-2.13, -1.33] V; supply current reversed at end (-0.00114 A)]; trap [non-physical; pre-glitch: v(ptat) [4.95, 5.39] V, v(xdut.xtemp.nb) [-0.36, -0.308] V; supply current reversed at end (-0.00736 A); reversed at baseline (-0.00725 A)]; the solver-artifact reading is NOT established at this point
- `por_raw_cube_r1000_w2em05_e2em05` tt_-40c_2.97v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; pre-glitch: v(ctat) [-0.719, 3.99e+04] V, v(ptat) [-2.15, -1.68] V, v(xdut.xtemp.na) [-2.75e+03, -78.4] V, v(xdut.xtemp.nb) [-1.31, -0.51] V; supply current reversed at end (-0.00157 A)]; trap [non-physical; pre-glitch: v(ptat) [4.27, 4.72] V, v(xdut.xtemp.nb) [4.56, 4.57] V; supply current reversed at end (-0.014 A); reversed at baseline (-0.00778 A)]
- `por_raw_cube_r1000_w2em05_e2em05` tt_27c_2.97v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; post-glitch: v(xdut.xtemp.nb) [4.5, 4.53] V; supply current reversed at end (-0.00467 A)]; trap [non-physical; post-glitch: v(xdut.xtemp.nb) [-0.336, -0.3] V; supply current reversed at end (-0.00333 A); reversed at baseline (-0.00333 A)]
- `por_raw_edge_r1000_w0.0002_e0.0002` tt_-40c_2.97v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; post-glitch: v(ptat) [4.24, 4.71] V, v(xdut.xtemp.nb) [4.57, 4.58] V; supply current reversed at end (-0.0109 A)]; trap [non-physical; post-glitch: v(xdut.xtemp.nb) [-0.319, -0.3] V; supply current reversed at end (-0.00157 A); reversed at baseline (-0.00157 A)]
- `por_raw_edge_r1000_w0.0002_e1em05` fs_-40c_2.97v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; pre-glitch: v(ctat) [13.1, 4.86e+04] V, v(xdut.xtemp.na) [-3.18e+03, -2.03e+03] V, v(xdut.xtemp.nb) [-0.541, 4.58] V; supply current reversed at end (-0.00127 A)]; trap [non-physical; pre-glitch: v(ctat) [-0.686, -0.36] V, v(xdut.xtemp.na) [-0.799, -0.357] V, v(xdut.xtemp.nb) [4.56, 4.58] V; supply current reversed at end (-0.00631 A); reversed at baseline (-0.00631 A)]
- `por_raw_edge_r1000_w0.0002_e1em05` sf_-40c_2.97v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; supply current reversed at end (-0.00307 A); reversed at baseline (-0.00307 A)]; trap [non-physical; pre-glitch: v(xdut.xtemp.nb) [-0.804, -0.304] V; supply current reversed at end (-0.00152 A); reversed at baseline (-0.00152 A)]
- `por_raw_edge_r1000_w0.0002_e1em05` ss_-40c_2.97v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; post-glitch: v(xdut.xbias.nb) [-3.03e+08, -1.2e+04] V; supply current reversed at end (-0.00729 A)]; trap [non-physical; pre-glitch: v(ctat) [-0.417, -0.403] V, v(ptat) [4.24, 4.71] V, v(xdut.xtemp.na) [-0.412, -0.403] V, v(xdut.xtemp.nb) [4.57, 4.57] V; supply current reversed at end (-0.0125 A); reversed at baseline (-0.0125 A)]
- `por_raw_edge_r1000_w0.0002_e1em05` tt_27c_3.30v: **SOLVER-ARTIFACT** -- physical in klu, PASSing and within the agreement bands of the predecessor's PASS reading; non-physical in default, trap: default [non-physical; supply current reversed at end (-0.00155 A)]; trap [non-physical; supply current reversed at end (-0.0032 A); reversed at baseline (-0.0032 A)]

### Readings of today's physical landings against the predecessor's

The measurements the grading reads (`compare_records.py` fields, printed units); `vs saved` lists the ones outside the agreement bands.

| request | corner | setting | verdict | POR_RAW dwell < V_MID | POR_RAW min | peak injected current | baseline delivered bias | release before t0 | release after t0 | recovery delay | vs saved |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `por_raw_control` | sf_-40c_3.30v | saved predecessor | PASS | 0 | 3.3 | 0 | 0.6036 | 1.73 | n/a | n/a | - |
| `por_raw_control` | sf_-40c_3.30v | klu | PASS | 0 | 3.3 | 0 | 0.6036 | 1.732 | n/a | n/a | within bands |
| `por_raw_control` | tt_-40c_2.97v | saved predecessor | PASS | 0 | 2.97 | 0 | 0.5971 | 2.221 | n/a | n/a | - |
| `por_raw_control` | tt_-40c_2.97v | klu | PASS | 0 | 2.97 | 0 | 0.5971 | 2.22 | n/a | n/a | within bands |
| `por_raw_cube_r1000_w0.0002_e2em05` | sf_-40c_3.30v | saved predecessor | PASS | 233.2 | 0.3049 | 304.9 | 0.6036 | 1.73 | 9.944 | 1.704 | - |
| `por_raw_cube_r1000_w0.0002_e2em05` | sf_-40c_3.30v | klu | PASS | 233.3 | 0.3049 | 304.9 | 0.6036 | 1.732 | 9.942 | 1.702 | within bands |
| `por_raw_cube_r1000_w0.0002_e2em05` | sf_-40c_3.63v | saved predecessor | PASS | 232.7 | 0.3738 | 373.8 | 0.6144 | 1.939 | 10.13 | 1.895 | - |
| `por_raw_cube_r1000_w0.0002_e2em05` | sf_-40c_3.63v | klu | PASS | 232.6 | 0.3738 | 373.8 | 0.6144 | 1.94 | 10.14 | 1.895 | within bands |
| `por_raw_cube_r1000_w0.0002_e2em05` | tt_-40c_2.97v | saved predecessor | PASS | 233.6 | 0.2627 | 262.7 | 0.5971 | 2.221 | 10.43 | 2.185 | - |
| `por_raw_cube_r1000_w0.0002_e2em05` | tt_-40c_2.97v | klu | PASS | 233.5 | 0.2627 | 262.7 | 0.5971 | 2.22 | 10.43 | 2.186 | within bands |
| `por_raw_cube_r1000_w0.002_e2em05` | ff_-40c_3.30v | saved predecessor | PASS | 2032 | 0.3566 | 356.6 | 0.6111 | 2.301 | 12.31 | 2.273 | - |
| `por_raw_cube_r1000_w0.002_e2em05` | ff_-40c_3.30v | klu | PASS | 2032 | 0.3566 | 356.6 | 0.6111 | 2.3 | 12.31 | 2.272 | within bands |
| `por_raw_cube_r1000_w0.002_e2em05` | fs_-40c_3.63v | saved predecessor | PASS | 2031 | 0.4267 | 426.7 | 0.6232 | 4.049 | 14.06 | 4.021 | - |
| `por_raw_cube_r1000_w0.002_e2em05` | fs_-40c_3.63v | klu | PASS | 2032 | 0.4267 | 426.7 | 0.6232 | 4.049 | 14.06 | 4.02 | within bands |
| `por_raw_cube_r1000_w0.002_e2em05` | fs_27c_2.97v | saved predecessor | PASS | 2034 | 0.2591 | 259.1 | 0.778 | 3.1 | 13.09 | 3.051 | - |
| `por_raw_cube_r1000_w0.002_e2em05` | fs_27c_2.97v | klu | PASS | 2034 | 0.2591 | 259.1 | 0.778 | 3.101 | 13.09 | 3.051 | within bands |
| `por_raw_cube_r1000_w0.002_e2em05` | sf_-40c_3.30v | saved predecessor | PASS | 2033 | 0.3049 | 304.9 | 0.6036 | 1.73 | 11.74 | 1.703 | - |
| `por_raw_cube_r1000_w0.002_e2em05` | sf_-40c_3.30v | klu | PASS | 2033 | 0.3049 | 304.9 | 0.6036 | 1.732 | 11.74 | 1.702 | within bands |
| `por_raw_cube_r1000_w0.002_e2em05` | sf_-40c_3.63v | saved predecessor | PASS | 2033 | 0.3738 | 373.8 | 0.6144 | 1.939 | 11.93 | 1.895 | - |
| `por_raw_cube_r1000_w0.002_e2em05` | sf_-40c_3.63v | klu | PASS | 2033 | 0.3738 | 373.8 | 0.6144 | 1.94 | 11.94 | 1.895 | within bands |
| `por_raw_cube_r1000_w0.002_e2em05` | tt_-40c_2.97v | saved predecessor | PASS | 2034 | 0.2627 | 262.7 | 0.5971 | 2.221 | 12.23 | 2.186 | - |
| `por_raw_cube_r1000_w0.002_e2em05` | tt_-40c_2.97v | klu | PASS | 2034 | 0.2627 | 262.7 | 0.5971 | 2.22 | 12.22 | 2.184 | within bands |
| `por_raw_cube_r1000_w0.002_e2em05` | tt_-40c_3.30v | saved predecessor | PASS | 2033 | 0.3299 | 329.9 | 0.6081 | 2.486 | 12.5 | 2.455 | - |
| `por_raw_cube_r1000_w0.002_e2em05` | tt_-40c_3.30v | klu | PASS | 2033 | 0.3299 | 329.9 | 0.6081 | 2.486 | 12.5 | 2.455 | within bands |
| `por_raw_cube_r1000_w2em05_e2em05` | sf_-40c_3.30v | saved predecessor | PASS | 53.18 | 0.3049 | 304.9 | 0.6036 | 1.73 | 9.754 | 1.694 | - |
| `por_raw_cube_r1000_w2em05_e2em05` | sf_-40c_3.30v | klu | PASS | 53.35 | 0.3049 | 304.9 | 0.6036 | 1.732 | 9.753 | 1.693 | within bands |
| `por_raw_cube_r1000_w2em05_e2em05` | tt_-40c_2.97v | saved predecessor | PASS | 53.5 | 0.2627 | 262.7 | 0.5971 | 2.221 | 10.24 | 2.177 | - |
| `por_raw_cube_r1000_w2em05_e2em05` | tt_-40c_2.97v | klu | PASS | 53.47 | 0.2627 | 262.7 | 0.5971 | 2.22 | 10.24 | 2.178 | within bands |
| `por_raw_cube_r1000_w2em05_e2em05` | tt_27c_2.97v | saved predecessor | PASS | 54.11 | 0.2377 | 237.7 | 0.7738 | 2.203 | 10.22 | 2.156 | - |
| `por_raw_cube_r1000_w2em05_e2em05` | tt_27c_2.97v | klu | PASS | 54.11 | 0.2377 | 237.7 | 0.7738 | 2.203 | 10.22 | 2.156 | within bands |
| `por_raw_edge_r1000_w0.0002_e0.0002` | tt_-40c_2.97v | saved predecessor | PASS | 537 | 0.2627 | 262.7 | 0.5971 | 2.221 | 10.73 | 2.128 | - |
| `por_raw_edge_r1000_w0.0002_e0.0002` | tt_-40c_2.97v | klu | PASS | 537.3 | 0.2627 | 262.7 | 0.5971 | 2.221 | 10.73 | 2.129 | within bands |
| `por_raw_edge_r1000_w0.0002_e1em05` | fs_-40c_2.97v | saved predecessor | PASS | 216.4 | 0.2869 | 286.9 | 0.6012 | 3.342 | 11.53 | 3.306 | - |
| `por_raw_edge_r1000_w0.0002_e1em05` | fs_-40c_2.97v | klu | PASS | 216.5 | 0.2869 | 286.9 | 0.6012 | 3.343 | 11.53 | 3.306 | within bands |
| `por_raw_edge_r1000_w0.0002_e1em05` | sf_-40c_2.97v | saved predecessor | PASS | 217 | 0.2391 | 239.1 | 0.5926 | 1.534 | 9.723 | 1.503 | - |
| `por_raw_edge_r1000_w0.0002_e1em05` | sf_-40c_2.97v | klu | PASS | 217.1 | 0.2391 | 239.1 | 0.5926 | 1.536 | 9.724 | 1.504 | within bands |
| `por_raw_edge_r1000_w0.0002_e1em05` | ss_-40c_2.97v | saved predecessor | PASS | 217 | 0.2397 | 239.7 | 0.5942 | 2.4 | 10.58 | 2.36 | - |
| `por_raw_edge_r1000_w0.0002_e1em05` | ss_-40c_2.97v | klu | PASS | 217 | 0.2397 | 239.7 | 0.5942 | 2.4 | 10.58 | 2.36 | within bands |
| `por_raw_edge_r1000_w0.0002_e1em05` | tt_27c_3.30v | saved predecessor | PASS | 216.8 | 0.2968 | 296.8 | 0.7855 | 2.459 | 10.64 | 2.416 | - |
| `por_raw_edge_r1000_w0.0002_e1em05` | tt_27c_3.30v | klu | PASS | 216.8 | 0.2968 | 296.8 | 0.7855 | 2.458 | 10.64 | 2.417 | within bands |

### Disposition totals

| disposition | PASS to NONPHYSICAL | total |
|---|---|---|
| NONPHYSICAL-IN-EVERY-RUN | 2 | 2 |
| SOLVER-ARTIFACT | 20 | 20 |
## Absent coverage (stated, not hidden)
- Only the `.options` tokens of the declared variants vary. Not varied: tstep/tmax (declared per request and part of the checker's resolution contract), the DC operating-point continuation, gmin/abstol/vntol, the power-up rate (a stimulus axis), the corner matrix, tstop, the stimulus and every grading definition of `sim/glitch-top/experiment.json`.
- `trtol=7` (a sim/temp-core-startup-solver variant) is not submitted: on a local single-corner probe of `vdd_cube_v2_h2em05_s50000` (tt_27c_3.30v) it produced the same 9975-point trajectory as the default deck (9975 points; the step is tmax-limited), so it cannot move a landing.
- `reltol=2e-4` on the fleet's default SPARSE solver is not submitted: on the same probe it took 173263 points and 417.6 s against 8.6 s for the default deck, which projects a 45-corner job at or past the fleet's 3600 s whole-job ceiling (the wall the sim/brownout-top issue-#153 pilots hit). A point that stays non-physical under every setting that ran is left unresolved for that reason.
- A disposition rests on today's fleet runs only: a SOLVER-ARTIFACT call says a physical, agreeing landing exists at the point and names every setting that landed it non-physical; it does not predict which landing a later default-deck run takes.
- Every other corner of the submitted requests is graded and counted but carries no disposition row; no behavioural verdict, immunity claim or coverage is added to the class records.
- Shared report and signoff-manifest reconciliation is left to #683.

## Notes
Scope (issue #698): the 76 points whose saved verdict moved PASS->NONPHYSICAL (22 class A, 9 class B) or ERROR->NONPHYSICAL (45 class B, all of `vdd_slew_v1.2_h0.0002_s200000`) between the October predecessor records (open_pdks c6d73a35) and their f6eeac7 successors, re-submitted today on the successors' own committed decks at the pinned PDK: the archived deck unchanged (`default`, the control) and two numerical variants that differ from it in the deck's single `.options` line only (`klu`: the linear solver; `trap`: the integration method). 11 request tags x 3 settings = 33 fleet jobs, each covering all 45 PVT corners of its tag; the investigation points are reported by exact (request tag, corner id) key. Stimulus, circuit, corner matrix, tstop/tmax and grading are unchanged within every comparison.

`reltol2e-4-klu` is declared but NOT submitted: the driver's local single-corner probe puts `reltol2e-4` at 48x the default runtime (417.6 s against 8.6 s, 17x the time steps), and the `sim/brownout-top` issue-#153 `reltol2e-4-klu` pilots hit the fleet's 3600 s whole-job ceiling, so a 45-corner unit at that tolerance is expected to be killed rather than graded. A split-job tightened re-run of the points left unresolved here is a follow-up, not this record.

Reading of the comparison rows:
- Control: under the default solver every one of the 76 points re-lands NONPHYSICAL today, so each move is stable run-to-run on the pinned execution path (open_pdks f6eeac7, klt 0.10.0 runner, ngspice-47), not run-to-run noise.
- Class A: KLU alone (a linear-solver change only) lands 20 of the 22 points physical and PASSing within the agreement bands of the predecessor's PASS reading: SOLVER-ARTIFACT. The other 2 are non-physical under all three settings and stay unresolved.
- Class B: 3 SOLVER-ARTIFACT (`vdd_control` `fs_-40c_3.30v` and `ss_-40c_3.30v`, `vdd_cube_v2_h2em05_s50000` `tt_27c_3.30v`); 2 PHYSICAL-LANDING-DISAGREES (`vdd_cube_v2_h2em05_s50000` `ss_125c_3.30v`: PASS under `klu` but with no release after t0 where the predecessor read 8.537 ms; `vdd_slew_v1.2_h0.0002_s20000` `sf_125c_3.63v`: PASS under `klu` but its release before t0 reads 2.147 ms against the predecessor's 2.176 ms, outside the 1 % band); 49 NONPHYSICAL-IN-EVERY-RUN. The 45 formerly-ERROR corners of `vdd_slew_v1.2_h0.0002_s200000` are non-physical under `default`, `klu` AND `trap` (settled supply current reversed, or a saved node outside the rails band, per point in the table): the October outcome at those points was ERROR with no physicality result, so what the October runs would have landed is unknown; today's landing is non-physical under all three settings and its cause is unresolved.
- `trap` lands non-physical on nearly every corner of both classes (262 of 270 class A, 204 of 225 class B): trapezoidal integration at the default `reltol` is not a usable discriminator on this stiff deck and is reported, not interpreted.
- One unit returned klt status `error`: `por_raw_edge_r1000_w0.0002_e0.0002` under `klu`, where corner `ss_-40c_2.97v` aborted with `timestep_too_small` at 12.64 ms (node `xdut.ibias`); its other 44 corners are graded.

Named class-B points (the two fleet records of this change are set beside the sweep):
- `vdd_cube_v2_h2em05_s50000` `sf_-40c_3.30v`: the saved FAIL `reassert_after_recovery` reproduces on every default-solver run of the historical deck (the saved successor, the independent deck repeat and the sweep control: three fleet jobs, RESETn asserting 0.92 us after VDD recovered at 8.0707 ms). In the runs observed it did not reproduce at this corner under `klu` on the same deck (PASS, no assertion) nor on the current-design deck (#455 resize included) under the default solver (PASS, no assertion); the `trap` run is NONPHYSICAL and inconclusive. The assertion is seen only on the historical deck under the default solver; this record does not show it to be a numerical artifact in general, nor rule it out for the current design at other corners or settings.
- `vdd_slew_v1.2_h0.0002_s20000` `ss_-40c_2.97v`: release after t0 10.762 ms on every default-solver run of the historical deck (three fleet jobs, equal to the saved successor value to the printed digit); the predecessor's 9.235 ms has not been reproduced on the pinned PDK in any run. Under `klu` on the same deck the point lands NONPHYSICAL (RESETn asserts at 8.0028 ms, before VDD recovered, and never releases), a non-physical landing, so inconclusive rather than a negative result; the predecessor's value is not recovered by that run. On the current design the point is NONPHYSICAL (two assertions); its first release after t0 measures 8.361181 ms (-0.874027 ms from the predecessor, -2.400847 ms from the successor), recorded as measured, and the reproduction call there is inconclusive because the waveform is non-physical.

Follow-ups (not this record): a tightened-tolerance (`reltol` 2e-4) run split into fleet jobs small enough to stay under the ceiling, for the points left NONPHYSICAL-IN-EVERY-RUN; #683 owns the shared report and signoff-manifest reconciliation.

## Links
- testbench: `sim/glitch-top/testbench/tb_temp_por_glitch.sch`
- manifest: `sim/glitch-top/experiment.json`
- driver: `sim/glitch-top/run_glitch_solver.py`
- checker: `sim/glitch-top/glitch_checker.py`
- comparer: `sim/glitch-top/compare_records.py`
- predecessor_record: `sim/glitch-top/records/20261012-113515-25e2978-por_raw_inject.json`
- successor_record: `sim/glitch-top/records/20261220-003725-7dd3d970-por_raw_inject.json`
- named_current_design: `sim/glitch-top/records/20261220-051959-7c13b5bc-vdd_level-current-design-698.json`
- named_historical_deck_repeat: `sim/glitch-top/records/20261220-051314-4f257961-vdd_level-deckrepeat-698.json`
- netlist_snapshots: `sim/glitch-top/netlist-snapshots/20261220-085751-8c67d6ec-por_raw_inject-solver-disposition/`
- artifact_manifest: `manifests/artifacts/glitch-top-20261220-085751-8c67d6ec-por_raw_inject-solver-disposition.manifest.json`
- artifact_summary: `manifests/artifacts/glitch-top-20261220-085751-8c67d6ec-por_raw_inject-solver-disposition.summary.md`
- json: `sim/glitch-top/records/20261220-085751-8c67d6ec-por_raw_inject-solver-disposition.json`
- record: `sim/glitch-top/records/20261220-085751-8c67d6ec-por_raw_inject-solver-disposition.md`
- **Timestamp / author**: 2026-12-20T08:57:51Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: (none)

Written by `sim/glitch-top/run_glitch_solver.py`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
