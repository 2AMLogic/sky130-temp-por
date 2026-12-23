# Discharged-node (`uic`) block PEX ramp grid on the `hvi`-marked top -- issue #454 (2026-12-23)

**New appended diagnostic evidence.** Nothing in
[`../20261223-132003-c70cdfd1/`](../20261223-132003-c70cdfd1/README.md),
[`../20261223-155806-3f830e76/`](../20261223-155806-3f830e76/README.md) or any
earlier record is edited. This record re-runs the three per-rail ramp requests
of the unseeded control on the batch fleet from a stated initial condition:
every node discharged, the transient started with `uic` so that no
operating-point solve chooses the start. The testbench is the control's file,
byte-identical. Each request is the control's with `uic` appended to the
transient and the three `optional` rows the fixed-seed run added. There is no
`.nodeset`, no `.ic`, and no change to the stimulus, the pins, the deck
options, the solver settings, the thresholds or the 30 ms window.

**Measured result.** Every one of the 90 legs completes the 30 ms transient;
none aborts and none times out. On the extracted leg RESETn releases and
holds at 28 of 45 corners, is taken back at 6 and never releases at 11. The
class differs from the default-start control at 17 corners and from the
fixed-seed run at 21. Extracted PTAT at 30 ms is outside ground and the rail
at 12 of 45 corners. Of the five corners the seed did not recover, one
releases and holds and four do not. The schematic leg is unchanged: 45 of 45
release and hold. The three reports read `status: error`; roadmap item 7
stays `unmet`, and the manifest and signoff report are not changed.

| file | what |
|---|---|
| [`pextb-grid/`](pextb-grid/) | the inputs. [`tb-ramp.spice`](pextb-grid/tb-ramp.spice) is the control's testbench, byte for byte (`sha256:21fe3c48...`). Each `request-ramp-<rail>.json` is the control's with `uic` and the three rows. [`request-ramp-3p630-fs125c.json`](pextb-grid/request-ramp-3p630-fs125c.json) is the 3.630 V request narrowed to `fs` and 125 C, for the one leg whose fleet launch was interrupted (below) |
| [`preflight/`](preflight/) | the one-corner local pre-flight at `tt/3.630V/125C`: its request, the two decks `klt` generated, the two ngspice logs (`.txt`: the repo ignores `*.log`), and the wall time of the extracted leg against `tstop` |
| [`grid-2p970/`](grid-2p970/klt-pex.report.json), [`grid-3p300/`](grid-3p300/klt-pex.report.json) | the fleet reports, one per rail (15 corners x 9 cards): `status: error`, 121 and 122 rows pass, 14 and 13 error |
| [`grid-3p630/`](grid-3p630/klt-pex.report.json) | the 3.630 V fleet report: `status: error`, 108 rows pass and 27 error. Its extracted leg holds 14 corners; the 15th, `fs/3.630V/125C`, is recorded `lost_shard` and named in `unfinished` |
| [`grid-3p630-fs125c/`](grid-3p630-fs125c/klt-pex.report.json) | that leg on the fleet: the 3.630 V request at `fs/3.630V/125C` only, both legs, `status: pass`, 9 of 9 rows. Its schematic leg repeats the rail report's values exactly |
| [`comparison/compare_uic.py`](comparison/compare_uic.py) | joins the `uic` reports with both controls; `--check` re-derives the three files below, byte-compares with the committed ones and runs two incomplete-leg cases on in-memory copies of the reports, `--selftest` runs synthetic inputs |
| [`comparison/uic-comparison.tsv`](comparison/uic-comparison.tsv) | the 90 legs (45 corners x 2 legs): the unseeded, seeded and `uic` classes, whether the `uic` leg completed, its first failing diagnostic, the three release times, and the `uic` RESETn at 30 ms, RESETn maximum, PTAT and CTAT at 30 ms, fall and re-rise rows and diagnostic codes |
| [`comparison/release-stability.tsv`](comparison/release-stability.tsv) | `release_stability.py` over the four `uic` reports: one line per corner, leg and report |
| [`comparison/summary.json`](comparison/summary.json) | the counts quoted below, every leg whose class differs from either control, and every fleet job |
| [`klt-stderr.txt`](klt-stderr.txt) | the client's stderr for the 3.300 V submission: the engine-version warning both earlier records carry, and the job-bound warning of the first 3.630 V submission |

The extraction is not copied here: all four runs extracted the control's
committed netlist (`sha256:bd495bf5...`,
[`../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice`](../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice)),
and `compare_uic.py` refuses a report whose extraction is anything else.

## How the pinned klt expresses the start

Traced in the pinned source (`ae519b7923a1`) and then measured. `klt pex`
deep-copies the request for each leg and rewrites only the DUT include and,
on the extracted leg, `netlist_source` (`pex.py`, the leg's request builder);
the deck's analysis line is `<kind> <analysis.args>` (`sim.py`,
`_corner_deck_control_lines`). So `uic` is spelled in the request, as the
last token of `analysis.args`, and reaches both legs: `"args": "1u 0.03 0
1e-05 uic"`. klt's own grammar is `tran tstep tstop tstart tmax [uic]`
(`sim_regrade.py`). The other form, `options.initial_conditions`, writes
`.ic` cards as well and is not what this record wants. No klt gap was found.

## Run

Layout `sha256:ca234a2c71...`, the post-#467 stream (`main` @ `fcec3c14`). Client
klt `0.10.1.dev489+gae519b7923a1` (`ae519b7923a1`, the `layout/pdk.json`
pin, via `uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7"`),
KLayout 0.30.14, `--pdk-root ~/.ciel` (open_pdks `f6eeac7dad08...`), `--deck
sky130 --pdk sky130A --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
--rename-declared-pins --flatten-schematic`.

- **Pre-flight (local, one corner), 21:02 to 21:22 UTC.** The 3.630 V request
  at `tt/3.630V/125C` alone with the pinned client. The two generated decks
  ([`preflight/schematic.corner.cir`](preflight/schematic.corner.cir),
  [`preflight/extracted.corner.cir`](preflight/extracted.corner.cir); they
  differ in their DUT include only) both carry `tran 1u 0.03 0 1e-05 uic` and
  no `.ic` or `.nodeset` card, and both logs state `Operating point
  simulation skipped by 'uic', now using transient initial conditions.`
  The schematic leg finished in seconds. The extracted leg did not: the
  client run was stopped at 900 s, and the same generated deck, run on its
  own with `ngspice -b`, completed in 1169.92 s. Both legs' values equal that
  corner's fleet row to every digit (`compare_uic.py` checks it).
- **Grid (fleet), 21:02 to 21:49 UTC.** Each `klt pex` call with `--backend
  batch --wait-for-capacity 600`; runner klt `0.10.0` (`runner_compatibility:
  match`), ngspice 47, PDK stamp `open_pdks f6eeac7...` (`match`), Spot
  `c7i.4xlarge` or `m6i.4xlarge`, AMI `ami-001472b34c8e75632`: the image both
  controls ran on. No launch was refused for capacity in a submitted run.
  `backend_failure` is null in all four reports.

| Request | Schematic-leg jobs | Extracted-leg jobs |
|---|---|---|
| [`request-ramp-2p970.json`](pextb-grid/request-ramp-2p970.json) | `klt-sim-0029acd5fea9` (15 units, 21 s) | `klt-sim-fb9d86eca96e` (15 units, 43 s) |
| [`request-ramp-3p300.json`](pextb-grid/request-ramp-3p300.json) | `klt-sim-e4cce7d7922d` (15 units, 23 s) | `klt-sim-c8367d715946` (15 units, 41 s) |
| [`request-ramp-3p630.json`](pextb-grid/request-ramp-3p630.json), one unit per job | `klt-sim-32a951c45a48`, `klt-sim-2a71f739945b`, `klt-sim-17304608e419`, `klt-sim-46a485312f6f`, `klt-sim-8eb67ae07cc7`, `klt-sim-2feb66208b1e`, `klt-sim-445478641b90`, `klt-sim-4e0bc3b4a3f4`, `klt-sim-571335dcc76e`, `klt-sim-a336bd98982d`, `klt-sim-149e35e80dbc`, `klt-sim-7a9d1af5ff16`, `klt-sim-b06d787e3855`, `klt-sim-92cde3dbb44d`, `klt-sim-dcc1f1a92400` (15 to 39 s) | `klt-sim-ab3daaf29917`, `klt-sim-60e17b624bc4`, `klt-sim-360c2d116f15`, `klt-sim-fd590c7089c0`, `klt-sim-25d768f81815`, `klt-sim-f33fb823b390`, `klt-sim-5c3ca4759d08`, `klt-sim-643aac4f68fe`, `klt-sim-833f27818436`, `klt-sim-3b3d62c61207`, `klt-sim-bd904a329614`, `klt-sim-2448224df9a2`, `klt-sim-dc2abd93d4c5`, `klt-sim-fa919526c8de` (17 to 38 s, except `klt-sim-360c2d116f15` at 862 s) |
| [`request-ramp-3p630-fs125c.json`](pextb-grid/request-ramp-3p630-fs125c.json) | `klt-sim-55524f521753` (18 s) | `klt-sim-8bf6db9c75ea` (18 s) |

Every schematic-leg job and both jobs of the one-corner report ended `done`
(exit 0). The extracted-leg jobs that ended `failed` carry exit 4, the
verdict exit code for units that errored on a measurement row, as in both
controls.

**How the 3.630 V rail was submitted, and what it cost.** The first
submission of each rail went out as one 15-unit job per leg, with no
`--max-units-per-job`. klt warned on each that the job's serial bound
(45 120 s: `timeout_s` 3000 s x 15 units) exceeds the fleet's 3600 s
whole-job ceiling ([`klt-stderr.txt`](klt-stderr.txt)). That is harmless
while a unit takes seconds, which is what the 2.970 V and 3.300 V jobs did.
The pre-flight had already shown that one 3.630 V extracted unit takes a
quarter of an hour, so the 3.630 V extracted-leg job,
`klt-sim-e2fd8442216d`, was cancelled at 21:08 UTC before any unit of it was
collected, and the rail was resubmitted at 21:10 with `--max-units-per-job 1`:
one unit per job, each inside the ceiling. The fleet admitted those 30 jobs
over 24 minutes. The client submitting them was stopped before the last one
launched, so shard 14, the extracted leg of `fs/3.630V/125C`
(`klt-sim-42b3361b8203`), never started; it was cancelled so that `--attach`
could finish, and klt recorded it `lost_shard`. That leg was then run on the
fleet in a one-corner `klt pex` of the same request narrowed to `fs` and
125 C. A `klt pex --resume` tried first did not re-attach: it announced 15
new schematic-leg jobs, all refused `batch_no_capacity` and none launched
([2AMLogic/klayout-tools#10846](https://github.com/2AMLogic/klayout-tools/issues/10846)).
Those 15, the two cancelled jobs and the first submission's schematic-leg job
`klt-sim-1c6ac26e83d1` (never collected) are the runs of this record without
a result; their ids are in the Reproduce section. The 3.630 V report is
committed as klt wrote it, `unfinished` and all.

Checks on the inputs and the four reports. `compare_uic.py` performs all of
them and exits 1, writing nothing, if any fails:

- The testbench is byte-identical to the control's, and each request equals
  the control's after `uic` is appended to `analysis.args` and exactly the
  three named rows are appended, each `optional`, with the fixed-seed record's
  card text. Nothing else differs. The one-corner request is the 3.630 V
  request with `process` and `temperature_c` narrowed.
- The classifier's tables over the two controls' reports equal the tables
  committed in their records, so `release_stability.py` reproduces both.
- `backend_failure` is null. `unfinished` is empty in three reports and, in
  the 3.630 V report, names exactly the extracted leg of `fs/3.630V/125C` as
  resumable; that leg's diagnostics are one `lost_shard` and it carries no
  value. No other leg carries `lost_shard`.
- Every leg of every report records fleet jobs with ids, and each report's
  `request_sha256` and `netlist_sha256` equal the sha256 of its committed
  request and testbench: the fleet ran these files.
- Each report holds its own corners and the 9 cards at each; the three rails
  cover the control's 45 corners.
- **No `uic` leg carries an operating-point diagnostic.** `dc_homotopy_recovery`
  appears 27 times in the unseeded control and 18 times in the fixed-seed run;
  it appears on no leg here. A leg that skipped the operating point cannot
  produce it.
- The one-corner report's schematic leg equals the rail report's at that
  corner, card for card (largest relative difference 0).
- The four runs extracted one netlist (`sha256:bd495bf5...`, the committed
  copy) and `provenance.input.content_hash` equals the sha256 of
  `../../../temp_por_top.gds`.
- Both pre-flight decks carry `tran 1u 0.03 0 1e-05 uic` and no start-state
  card, both pre-flight logs state that the operating point was skipped, and
  each local leg equals its fleet row at `tt/3.630V/125C` in the cards it
  holds and the cards it lacks.
- The MOS model counts of the two legs are equal, with no `01v8` model.

## Result: a stated start does not make the block release and hold

The two required rows per corner, `t_release_v_ih` and `vdd_at_release`, over
45 corners: **68 pass, 22 error** under `uic`, against 72 and 18 in the
unseeded control and 66 and 24 under the seed. The 22 errors are the two rows
at the 11 `no_release` corners; the 6 `reasserted` corners pass both.

| Class (`release_stability.py`) | Unseeded, extracted | Seeded, extracted | `uic`, extracted | Schematic, all three runs |
|---|---:|---:|---:|---:|
| `sustained_release` | 31 | 30 | **28** | 45 |
| `reasserted` | 5 | 3 | **6** | 0 |
| `no_release` | 9 | 12 | **11** | 0 |

**Legs that did not complete: none.** All 90 `uic` legs reach 30 ms. No leg
carries `timestep_too_small`, `singular_matrix`, `nonconvergence` or
`analysis_aborted` at any severity, and no leg is `incomplete`. Every failing
leg below is a completed transient. At the 11 `no_release` legs the only error
diagnostic is `measurement` on the two required cards: V_IH was not crossed.
The 6 `reasserted` legs crossed V_IH, have a release time and carry no
diagnostic code.

The extracted leg's class changes at 17 corners against the unseeded control
and at 21 against the seed. Over the three starts, **16 corners release and
hold every time, 4 never do, and the other 25 depend on the start.**

| Change, extracted leg | Corners | Count |
|---|---|---:|
| `recovered` (failed unseeded, now `sustained_release`) | `sf/2.970V/27C`, `sf/3.300V/27C`, `ss/3.630V/27C`, `ff/3.630V/27C`, `fs/3.630V/125C` | 5 |
| `regressed` (`sustained_release`, now failing) | `ff/2.970V/-40C`, `tt/2.970V/125C`, `ff/3.300V/-40C`, `ff/3.300V/27C`, `sf/3.300V/-40C`, `ss/3.300V/125C`, `ss/3.630V/-40C`, `ff/3.630V/-40C` | 8 |
| `still_failing`, other failing class | `sf/2.970V/-40C`, `tt/3.630V/-40C`, `tt/3.630V/125C`, `sf/3.630V/-40C` | 4 |
| `unchanged` | 23 `sustained_release`; `ss/2.970V/-40C`, `ff/2.970V/27C`, `fs/3.300V/-40C`, `sf/3.630V/27C`, `sf/3.630V/125C` `no_release` | 28 |

The 11 `no_release` corners, extracted leg: `ss/2.970V/-40C`,
`ff/2.970V/-40C`, `ff/2.970V/27C`, `sf/2.970V/-40C`, `ff/3.300V/-40C`,
`sf/3.300V/-40C`, `fs/3.300V/-40C`, `ss/3.630V/-40C`, `ff/3.630V/-40C`,
`sf/3.630V/27C`, `sf/3.630V/125C`. RESETn peaks between -7.6 mV and 32.2 mV
on all eleven.

The 6 `reasserted` corners, extracted leg:

| Corner | Release | First V_IL fall | Last V_IL fall | RESETn at 30 ms |
|---|---:|---:|---:|---:|
| `sf/3.630V/-40C` | 2.24129 ms | 4.44742 ms | 4.44742 ms | 2.1 mV |
| `ss/3.300V/125C` | 2.97999 ms | 2.98069 ms | 2.98069 ms | 3.0228 V |
| `tt/3.630V/-40C` | 3.10463 ms | 3.10467 ms | 19.7858 ms | -2.0 mV |
| `ff/3.300V/27C` | 11.8946 ms | 11.9478 ms | 11.9478 ms | -2.1 mV |
| `tt/2.970V/125C` | 13.5298 ms | 13.5336 ms | 13.5336 ms | 1.0 mV |
| `tt/3.630V/125C` | 14.1123 ms | 14.1164 ms | 14.1164 ms | 1.5 mV |

- **Where the release holds, it is the control's release.** At 26 of the 28
  `sustained_release` corners the extracted release is 2.01 % to 4.50 % after
  the schematic leg's, the band both controls measured, and at 23 of the 25
  that released unseeded it is within 1 % of the unseeded release time. The
  two others release late and hold: `tt/3.300V/125C` at 10.166 ms (+269.8 %)
  and `fs/3.300V/125C` at 20.016 ms (+467.8 %).
- **All six re-assertions are new to this start.** None of the five corners
  that re-asserted unseeded does so now. `sf/3.630V/-40C` and the two
  `tt/3.630V` corners never released unseeded; they release now and are taken
  back 40 ns to 2.2 ms later. `ff/3.300V/27C`, `ss/3.300V/125C` and
  `tt/2.970V/125C` released and held unseeded; they release now and fall.
- **The control's one late release is gone.** `ff/3.630V/-40C`, +271 %
  unseeded, does not release.

## The five corners the seed did not recover

Extracted leg. PTAT is at 30 ms.

| Corner | Unseeded | Seeded | `uic` | `uic` release | PTAT |
|---|---|---|---|---:|---:|
| `ss/3.630V/27C` | `reasserted`, 4.6759 ms | `no_release` | **`sustained_release`** | 3.1989 ms (+3.40 %) | 1.4076 V |
| `sf/3.630V/-40C` | `no_release` | `no_release` | `reasserted` | 2.2413 ms, falls 4.4474 ms | -3.3326 V |
| `sf/2.970V/-40C` | `reasserted`, 1.8503 ms | `no_release` | `no_release` | no value | -7.7 mV |
| `fs/3.300V/-40C` | `no_release` | `no_release` | `no_release` | no value | 0.66 mV |
| `sf/3.630V/125C` | `no_release` | `reasserted`, 12.5486 ms | `no_release` | no value | 1.7 mV |

**One releases and holds: `ss/3.630V/27C`**, 3.40 % after its schematic leg,
with PTAT at 1.41 V. **Four do not.** `sf/2.970V/-40C`, `fs/3.300V/-40C`,
`sf/3.630V/-40C` and `sf/3.630V/125C` do not release and hold under any of
the three starts tried; their cause stays open. Three starts cannot show that
parasitics cause them, or that no other start would release them.

## PTAT does not stay between ground and the rail

On the extracted leg at 30 ms, from an all-zero start:

| PTAT at 30 ms | Corners | Count |
|---|---|---:|
| between 0 V and the rail | 26 `sustained_release`, 5 `reasserted`, 2 `no_release` | **33** |
| below ground | `ff/2.970V/-40C` (-3.3475 V), `ff/2.970V/27C` (-3.2722 V), `ss/3.630V/-40C` (-3.3037 V), `ff/3.630V/27C` (-3.3416 V), `sf/3.630V/-40C` (-3.3326 V), `sf/2.970V/-40C` (-7.7 mV), `sf/3.300V/-40C` (-3.6 mV), `sf/3.630V/27C` (-0.5 mV) | 8 |
| above the rail | `ss/2.970V/-40C` (11.65 V on 2.97 V), `tt/3.300V/125C` (15.028 V on 3.30 V), `ff/3.300V/-40C` (11.195 V on 3.30 V), `ff/3.630V/-40C` (8.9723 V on 3.63 V) | 4 |

The range is -3.3475 V to +15.028 V. The start states every node at 0 V, so
these operating points are reached along the transient, not only chosen by
an operating-point solve. `ff/3.630V/27C` releases and holds with PTAT 3.34 V
below ground; `tt/3.300V/125C` with PTAT at 15.028 V, 11.728 V above its
3.30 V rail.

The schematic leg reads PTAT from -2.097 V to +4.705 V at 30 ms, outside
ground and the rail at 3 corners (`fs/2.970V/-40C` 4.705 V, `ff/3.300V/-40C`
-2.097 V, `sf/3.630V/125C` -1.910 V). At the pre-flight corner it settles at
PTAT 1.87649 V and CTAT 0.46613 V, the values the control record's probe used
as its `.nodeset`: from a discharged start the schematic leg reaches the same
operating point the solver found without `uic`.

## One corner crawls

`tt/3.630V/125C`, the pre-flight corner. Its extracted unit took 862 s on the
fleet and 1169.92 s locally, against 17 to 38 s for the other individually
timed extracted jobs (the rest of the 3.630 V rail and the one-corner report),
and inside the 3000 s unit timeout. The 2.970 V and 3.300 V rails report only
whole 15-unit job times, 43 s and 41 s. The deck's own `tstep` would give
30 000 rows; this transient kept 256 637, against 3 040 on the schematic leg
of the same corner. [`preflight/wall-time.tsv`](preflight/wall-time.tsv) is
the same deck with `tstop` shortened:

| `tstop` | 0.5 ms | 5 ms | 6 ms | 8 ms | 10 ms | 12 ms | 15 ms | 20 ms | 30 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| wall, s | 3.80 | 4.33 | 20.03 | 21.24 | 21.57 | 27.90 | 114.19 | > 240 | 1169.92 |

The time goes in between 12 and 20 ms, after the release at 14.1123 ms. The
leg ends `reasserted`: RESETn rises through V_IH at 14.1123 ms, peaks at
3.32801 V and falls through V_IL at 14.1164 ms, 4.1 us later, then stays low
(1.5 mV at 30 ms). The same netlist at the same corner is `no_release`
unseeded and `sustained_release` at 5.91841 ms under the seed: three starts,
three outcomes.

## The schematic leg

All 45 schematic legs are `sustained_release` on all three runs. Under `uic`
their release times move by 0.55 % at most against the unseeded run
(`fs/3.630V/27C`) and by less than 0.1 % at 20 corners. The same bench,
stimulus and start leave the schematic netlist's class unchanged everywhere
and move the extracted netlist's at 17 corners against the unseeded run.

## What this establishes

1. **The pinned klt can state a discharged-node start**, and the fleet ran it: `uic` in `analysis.args` reaches both legs' decks, both pre-flight logs say the operating point was skipped, and no `uic` leg carries an operating-point diagnostic where the controls carry 27 and 18.
2. **From a discharged start every leg completes 30 ms.** No abort and no timeout at any of the 90 legs. The missing releases are completed transients in which RESETn stays low or is taken back, not solver failures.
3. **Stating the initial condition does not make the extracted block release and hold across the grid.** 17 of 45 corners fail from the discharged start, against 14 from the default operating point and 15 from the seed. The class follows the start at 17 corners against the default and 21 against the seed; 16 corners hold under all three starts and 4 under none.
4. **Extracted PTAT does not stay between ground and the rail.** 12 of 45 corners read it outside at 30 ms, 8 below ground and 4 above the rail, from a start at 0 V.
5. **One of the five seed-unrecovered corners releases and holds** from the discharged start (`ss/3.630V/27C`); the other four do not, and their cause is open.
6. **The schematic leg is unchanged**, 45 of 45, within 0.55 %.
7. **The transient can crawl.** One corner takes a quarter of an hour from the discharged start. A harness that adopts a stated start should expect long units and size jobs for them.

## What stays open

- **Which start-up state the silicon has.** This record adds a third start and a third set of failing corners (17). Which one the part has is a question for the spec and the startup check (DR-003); #616 covers the schematic-side endpoint check.
- **The four corners that fail under all three starts**, and the other 25 that fail under at least one start but not all three. Each is one comparison away from a cause; this record does not make it.
- **A ramp harness whose result does not depend on the start** is a harness question. Item 7 stays `unmet` on a grid that reports `error` under every start tried.

## Disclosure

- **`body_bias.status`: `biased`** in all four reports: 0 unbiased devices, 0 unbiased nets, 0 unbiased PMOS body nets.
- **`extraction.model`**, the report's lumped-RC text: net-to-ground capacitance from each net's own area and perimeter plus net-to-net capacitance for vertical-overlap coupling; lateral coupling only for a pair naming a declared `--critical-net` (none declared), and no fringe shielding; one lumped series resistance per net as a star over its terminals; quasi-static. `extraction.parasitic_integrity`: 0 open nets, 0 island components, 0 orphan nodes, 0 suspicious resistors, 0 short candidates, 0 capacitance mismatches over 71 nets.
- **`model_mismatch` is `count_only`:** both legs instantiate `sky130_fd_pr__nfet_g5v0d10v5` x61, `..._pfet_g5v0d10v5` x53 and `..._nfet_05v0_nvt` x1; no `01v8` model on either side.
- **Client against pin.** The client is the pinned build; its stderr warns that the engine it resolved, KLayout 0.30.14, is not the 0.30.13 the build was tested against ([`klt-stderr.txt`](klt-stderr.txt)), as in both controls.
- **Fleet against client.** The fleet ran both controls' image. The pre-flight is the client-to-fleet check at one corner: both local legs equal their fleet rows to every digit, including the 862 s leg.
- **Job shape differs between rails.** The 2.970 V and 3.300 V rails ran as one 15-unit job per leg and the 3.630 V rail as one unit per job. The job shape changes where a unit runs, not what it runs: all three requests are the control's plus `uic` and the three rows.
- **Nothing here is graded.** A delta row's `pass` means both legs produced a value; the requests declare no tolerance. A discharged-node release is a diagnostic, not a measurement of the part.

## Not committed

The per-corner decks and `ngspice.log` files, the batch receipts, the shard
maps and the four grid runs' extraction copies stayed in the run's scratch
directory. The repo keeps raw run bytes out of git, and the four copies are
byte-identical to the committed one. The 3.630 V report is 2.0 MB because klt
embeds the job record in each errored row; it is committed as written.

## Reproduce

From the repository root, with the pinned build and `~/.ciel`:

```bash
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt "$@"; }
record=layout/temp_por_top/pex/records/20261223-203840-fcec3c14
scratch=$(mktemp -d)
common=(--deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel"
        --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
        --rename-declared-pins --flatten-schematic --format json)

# one unit per job: a discharged-start extracted unit can run for a quarter of an hour
for rail in 2p970 3p300 3p630; do
  klt pex layout/temp_por_top/temp_por_top.gds "$record/pextb-grid/request-ramp-$rail.json" "${common[@]}" \
    --backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only \
    -o "$scratch/ramp-$rail.pex.spice" --outdir "$scratch/ramp-$rail" --envelope-out "$scratch/ramp-$rail.submit.json"
done
for rail in 2p970 3p300 3p630; do
  klt pex --attach "$scratch/ramp-$rail/pex-submit.json" --format json > "$scratch/ramp-$rail.json"
done
```

The input diff against the control, which `compare_uic.py --check` also
enforces:

```bash
control=layout/temp_por_top/pex/records/20261223-132003-c70cdfd1
cmp "$control/pextb-grid/tb-ramp.spice" "$record/pextb-grid/tb-ramp.spice"   # identical
for rail in 2p970 3p300 3p630; do
  diff "$control/pextb-grid/request-ramp-$rail.json" "$record/pextb-grid/request-ramp-$rail.json"  # uic, three rows
done
sha256sum "$control/grid/temp_por_top.pex.spice"   # bd495bf5..., every report's extraction
```

The comparison needs no fleet access and no SPICE:

```bash
cd layout/temp_por_top/pex/records/20261223-203840-fcec3c14
python3 -I comparison/compare_uic.py --selftest
python3 -I comparison/compare_uic.py --check    # re-derive and byte-compare
```

The classifier table can also be re-derived directly, from this directory;
it is the same bytes as `comparison/release-stability.tsv`:

```bash
python3 -I ../../release_stability.py --check comparison/release-stability.tsv \
  grid-2p970/klt-pex.report.json grid-3p300/klt-pex.report.json \
  grid-3p630/klt-pex.report.json grid-3p630-fs125c/klt-pex.report.json
```

Fleet jobs of this record that produced none of the committed reports:
`klt-sim-e2fd8442216d` (the first 3.630 V extracted-leg submission, 15
units, cancelled before collection), `klt-sim-1c6ac26e83d1` (that
submission's schematic-leg job, not collected), `klt-sim-42b3361b8203` (the
lost shard, never started, cancelled), and the `--resume` attempt's 15:
`klt-sim-203b98e69235`, `klt-sim-23b506e54a5f`, `klt-sim-41e4558f94e4`,
`klt-sim-446cb07ae577`, `klt-sim-5e529bfc30fd`, `klt-sim-8eba5e02e7e1`,
`klt-sim-a604544b91fb`, `klt-sim-ae7fb9eec1bd`, `klt-sim-b1af53f7ef78`,
`klt-sim-b510ee439153`, `klt-sim-dabc5f7c5cf0`, `klt-sim-de4cd8fec41e`,
`klt-sim-e396654cd986`, `klt-sim-e545a62e2373`, `klt-sim-e9dd833393e8`
(all cancelled).

## Scope

`uic` and three `optional` measurement rows were added to the control's
inputs; no DUT, stimulus, solver setting, window, tolerance, spec row or
manifest entry was changed, and `release_stability.py` was used unchanged.
The grid ran on the fleet; the only local runs are the one-corner pre-flight
and its `tstop` brackets on the same generated deck. No grid was adopted as
the harness of record and nothing is graded: roadmap item 7 stays `unmet`
until a passing block-level report is cited.
