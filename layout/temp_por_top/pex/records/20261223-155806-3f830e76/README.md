# Fixed-seed block PEX ramp grid on the `hvi`-marked top -- issue #454 (2026-12-23)

**New appended diagnostic evidence.** Nothing in
[`../20261223-132003-c70cdfd1/`](../20261223-132003-c70cdfd1/README.md) or any
earlier record is edited. This record re-runs the three per-rail ramp requests
of that record on the batch fleet with one change to the testbench: the
`.nodeset v(ptat)=1.87649 v(ctat)=0.46613` line its single-corner probe used,
the schematic leg's own unseeded operating point at `tt/3.630V/125C`. Each
request also gains the probe's three `optional` rows (`v_resetn_max`,
`v_ptat_at_30ms`, `v_ctat_at_30ms`). Stimulus, pins, deck options, solver
settings, thresholds and the 30 ms window are the control's. The committed
unseeded grid is the control; the starting guess is the only difference.

**Measured result.** The seed recovers 9 of the 14 probed extracted legs, and
breaks 10 that released and held without it. At 22 of 45 corners the extracted
leg's release class depends on this one starting guess; the count of corners
that do not release and hold goes from 14 to 15. The schematic leg is
unchanged: `sustained_release` at all 45 corners on both runs. Five probed
corners are not recovered by this seed and stay open. The three reports read
`status: error`; roadmap item 7 stays `unmet`, and the manifest and signoff
report are not changed.

| file | what |
|---|---|
| [`pextb-grid/`](pextb-grid/) | the seeded testbench and the three seeded requests. [`tb-ramp.nodeset.spice`](pextb-grid/tb-ramp.nodeset.spice) is the control's `tb-ramp.spice` plus the one `.nodeset` line, byte-identical to the control record's `probe/tb-ramp.nodeset.spice`; each request is the control's with `netlist` redirected to it and the three rows appended |
| [`grid-2p970/`](grid-2p970/klt-pex.report.json), [`grid-3p300/`](grid-3p300/klt-pex.report.json), [`grid-3p630/`](grid-3p630/klt-pex.report.json) | the fleet reports, one per rail (15 corners x 9 cards): `status: error`, 127 / 124 / 112 rows pass and 8 / 11 / 23 error |
| [`comparison/compare_seed.py`](comparison/compare_seed.py) | joins the seeded reports with the control's; `--check` re-derives the two files below and byte-compares with the committed ones, `--selftest` runs synthetic reports |
| [`comparison/seed-comparison.tsv`](comparison/seed-comparison.tsv) | the 90 legs (45 corners x 2 legs): control class, seeded class, the change, both release times, the seeded release against the seeded schematic leg, RESETn at 30 ms on both runs, the seeded RESETn maximum, PTAT and CTAT at 30 ms, the fall and re-rise rows, the diagnostic codes |
| [`comparison/release-stability.tsv`](comparison/release-stability.tsv) | `release_stability.py` over the three seeded reports: one class per corner and leg |
| [`comparison/summary.json`](comparison/summary.json) | the counts quoted below, the 14 probed corners, every leg whose class differs from the control, and every fleet job of both runs |

The extraction is not copied here: all three runs extracted the control's
committed netlist (`sha256:bd495bf5...`,
[`../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice`](../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice)),
and `compare_seed.py` refuses a report whose extraction is anything else.

## Run

Layout `sha256:ca234a2c71...`, the post-#467 stream (`main` @ `3f830e76`). Client
klt `0.10.1.dev489+gae519b7923a1` (`ae519b7923a1`, the `layout/pdk.json`
pin, via `uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7"`),
KLayout 0.30.14, `--pdk-root ~/.ciel` (open_pdks `f6eeac7dad08...`), `--deck
sky130 --pdk sky130A --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
--rename-declared-pins --flatten-schematic`.

- **Pre-flight (local, one corner), 15:59 UTC.** The seeded 3.630 V request at `tt/3.630V/125C` alone, 15 s wall, before any fleet submission: the extracted leg releases at 5.91841 ms and holds 3.3249 V, PTAT -3.22908 V, CTAT 0.466619 V. These are the control record's probe values to all digits and this record's own fleet row for that corner. Its report is not committed; the fleet row in `grid-3p630/` carries the same values.
- **Grid (fleet), submitted 15:59 to 16:10 UTC, collected 16:11 UTC.** Three `klt pex` calls, one per request, each `--backend batch --max-units-per-job 9 --wait-for-capacity 600 --submit-only`, then `klt pex --attach`. 12 fleet jobs, 18 to 71 s each, on the fleet's `sim` image profile, Spot `m6i.4xlarge` (one `c7i.4xlarge`), AMI `ami-001472b34c8e75632`, runner klt `0.10.0` (`runner_compatibility: match`), ngspice 47 (built 2026-12-07), PDK stamp `open_pdks f6eeac7...` (`match`): the image the control ran on. No capacity refusal was reported. `backend_failure` is null and `unfinished` is empty in all three reports.

| Request | Schematic-leg jobs | Extracted-leg jobs |
|---|---|---|
| [`request-ramp-2p970.json`](pextb-grid/request-ramp-2p970.json) | `klt-sim-a045118ad88e`, `klt-sim-c090c54814eb` | `klt-sim-4d9e5414f9c2`, `klt-sim-274d1bb26cc5` |
| [`request-ramp-3p300.json`](pextb-grid/request-ramp-3p300.json) | `klt-sim-015230afd39c`, `klt-sim-dd4c4d7afae9` | `klt-sim-989395cb69d2`, `klt-sim-300c014feafb` |
| [`request-ramp-3p630.json`](pextb-grid/request-ramp-3p630.json) | `klt-sim-2af45505accd`, `klt-sim-f4c4bf12ff6d` | `klt-sim-bef4ae3a2ce3`, `klt-sim-4cc228254806` |

Every schematic-leg job ended `done` (exit 0). All six extracted-leg jobs
ended `failed` with exit 4, the verdict exit code for units that errored;
each one's `exit_reason` states it is neither a runner crash nor the
whole-job ceiling.

Checks on the three reports. `compare_seed.py` performs all of them and
exits 1, writing nothing, if any fails:

- The seeded testbench is the control's plus one inserted line, and that line is the probe's `.nodeset`; the file equals the control record's `probe/tb-ramp.nodeset.spice`.
- Each seeded request equals its control request after `netlist` is redirected and exactly the three named rows are appended, each `optional`, with the control record's probe card text. Nothing else differs.
- `backend_failure` is null and `unfinished` is empty; every leg of both runs records fleet jobs with ids.
- Each report's `request_sha256` equals the sha256 of its committed request, and its `netlist_sha256` equals the sha256 of the committed testbench it was run with: the fleet ran these files.
- Each report holds one rail, its 15 corners and 135 rows (the control's 6 cards and the 3 added at each corner), and the three rails cover the control's 45 corners.
- The classifier's table over the control's three reports equals the control record's committed `comparison/release-stability.tsv`, and the control's failing extracted legs are exactly the 14 corners this issue names.
- The three runs and the three control reports extracted one netlist (`sha256:bd495bf5...`, the committed copy), and `provenance.input.content_hash` equals the sha256 of `../../../temp_por_top.gds`.
- No leg carries an error-severity abort diagnostic, and the MOS model counts of the two legs are equal with no `01v8` model present.

## Result: the seed moves which corners fail

The two required rows per corner, `t_release_v_ih` and `vdd_at_release`, over
45 corners: **66 pass, 24 error** under the seed, against 72 and 18 in the
control. The 24 errors are the two rows at the 12 `no_release` corners; the 3
`reasserted` corners pass both, because the first release exists.

| Class (`release_stability.py`) | Control, extracted | Seeded, extracted | Control, schematic | Seeded, schematic |
|---|---:|---:|---:|---:|
| `sustained_release` | 31 | **30** | 45 | **45** |
| `reasserted` | 5 | **3** | 0 | 0 |
| `no_release` | 9 | **12** | 0 | 0 |

Every leg of every corner completes the 30 ms window on both runs. The
extracted leg's class changes at 22 corners and the schematic leg's at none:

| Change, extracted leg | Corners | Count |
|---|---|---:|
| `recovered` (failed, now `sustained_release`) | `ss/2.970V/-40C`, `ff/2.970V/27C`, `sf/2.970V/27C`, `sf/3.300V/27C`, `tt/3.630V/-40C`, `tt/3.630V/125C`, `ff/3.630V/27C`, `sf/3.630V/27C`, `fs/3.630V/125C` | 9 |
| `regressed` (`sustained_release`, now failing) | `tt/2.970V/-40C`, `ff/2.970V/-40C`, `ss/3.300V/-40C`, `ff/3.300V/125C`, `sf/3.300V/-40C`, `tt/3.630V/27C`, `ff/3.630V/-40C`, `ff/3.630V/125C`, `fs/3.630V/-40C`, `fs/3.630V/27C` | 10 |
| `still_failing`, other failing class | `sf/2.970V/-40C`, `ss/3.630V/27C`, `sf/3.630V/125C` | 3 |
| `unchanged` | 21 `sustained_release` on both runs; `fs/3.300V/-40C` and `sf/3.630V/-40C` `no_release` on both | 23 |

## The 14 probed corners

Extracted leg. `t_release` is the first rising V_IH crossing under the seed;
`schematic` is the seeded schematic leg's release at the same corner, and
the offset is the extracted leg against it. `v_resetn_max` is over 1 to
30 ms. All values are from `grid-*/klt-pex.report.json`; the classes are from
`release_stability.py`.

| Corner | Control class | Seeded class | `t_release` | schematic | offset | `v_resetn_max` | `v_ptat_at_30ms` | `v_ctat_at_30ms` | `v_resetn_at_30ms` |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `ss/2.970V/-40C` | `no_release` | **`sustained_release`** | 2.74358 ms | 2.64773 ms | +3.62 % | 2.61044 V | 1.09448 V | 0.783177 V | 2.61043 V |
| `ff/2.970V/27C` | `no_release` | **`sustained_release`** | 2.36292 ms | 2.32519 ms | +1.62 % | 2.66862 V | 0.298772 V | 0.617409 V | 2.66857 V |
| `sf/2.970V/27C` | `reasserted` | **`sustained_release`** | 1.90924 ms | 1.86416 ms | +2.42 % | 2.63895 V | 1.40642 V | 0.656692 V | 2.63892 V |
| `sf/3.300V/27C` | `reasserted` | **`sustained_release`** | 2.13487 ms | 2.06459 ms | +3.40 % | 2.93463 V | 1.40643 V | 0.656692 V | 2.93462 V |
| `tt/3.630V/-40C` | `no_release` | **`sustained_release`** | 3.09907 ms | 3.01276 ms | +2.86 % | 3.17587 V | 1.09423 V | 0.78276 V | 3.17586 V |
| `tt/3.630V/125C` (the probe, repeated) | `no_release` | **`sustained_release`** | **5.91841 ms** | 2.98599 ms | **+98.2 %** | 3.3249 V | **-3.22908 V** | 0.466619 V | 3.32489 V |
| `ff/3.630V/27C` | `reasserted` | **`sustained_release`** | **5.52748 ms** | 2.79347 ms | **+97.9 %** | 3.25252 V | **-3.34176 V** | 0.615922 V | 3.25248 V |
| `sf/3.630V/27C` | `no_release` | **`sustained_release`** | 2.33028 ms | 2.25143 ms | +3.50 % | 3.22619 V | 1.40644 V | 0.656692 V | 3.22619 V |
| `fs/3.630V/125C` | `no_release` | **`sustained_release`** | 3.96552 ms | 3.81024 ms | +4.08 % | 3.34363 V | 1.86817 V | 0.467212 V | 3.34363 V |
| `sf/2.970V/-40C` | `reasserted` | `no_release` | no value | 1.80436 ms | | 22.1 mV | 0.043592 V | 0.0240691 V | -3.7 mV |
| `fs/3.300V/-40C` | `no_release` | `no_release` | no value | 3.9668 ms | | 21.1 mV | -3.3382 V | 0.0235476 V | -5.1 mV |
| `ss/3.630V/27C` | `reasserted` | `no_release` | no value | 3.09643 ms | | 30.0 mV | -2.39141 V | 0.00155909 V | 1.0 mV |
| `sf/3.630V/-40C` | `no_release` | `no_release` | no value | 2.19138 ms | | 5.5 nV | -0.00619565 V | -0.0159573 V | -13.9 mV |
| `sf/3.630V/125C` | `no_release` | `reasserted` | 12.5486 ms | 2.39047 ms | +425 % | 3.30338 V | -0.00247684 V | -0.00633653 V | -3.4 mV |

**Recovered under the seed: 9.** The control released at 1.90825, 2.11475 and
2.85618 ms at the three `reasserted` corners `sf/2.970V/27C`,
`sf/3.300V/27C` and `ff/3.630V/27C` before falling back; under the seed they
hold. At `tt/3.630V/125C` the fleet repeats the control record's probe: the
same 5.91841 ms, PTAT and CTAT to all digits. The nine split in two:

- **Seven release 1.6 % to 4.1 % after their schematic leg**, inside the 1.7 % to 4.1 % band the control measured where its block starts and holds, with PTAT at +0.30 V to +1.87 V at 30 ms: `ss/2.970V/-40C`, `ff/2.970V/27C`, `sf/2.970V/27C`, `sf/3.300V/27C`, `tt/3.630V/-40C`, `sf/3.630V/27C`, `fs/3.630V/125C`.
- **Two release 98 % late with PTAT 3.2 V to 3.3 V below ground**: `tt/3.630V/125C` and `ff/3.630V/27C`. Their first release lands at 5.5 ms to 5.9 ms, where the supply has long been at its final value, and it holds.

**Not recovered by this seed: 5.** Recorded as open; one seed cannot show
that parasitics cause them, or that no other starting point would release
them.

- `sf/2.970V/-40C` moves the other way: from a 1.85028 ms release that fell back to no release at all, RESETn peaking at 22.1 mV.
- `ss/3.630V/27C` likewise: a 4.67594 ms release that fell back becomes no release, RESETn peaking at 30.0 mV.
- `fs/3.300V/-40C` and `sf/3.630V/-40C` do not release on either run. Under the seed RESETn peaks at 21.1 mV and at 5.5 nV.
- `sf/3.630V/125C` releases for the first time, at 12.5486 ms, and falls through V_IL 2.5 us later; it ends at -3.4 mV.

## The 10 corners that regress

All ten are `sustained_release` in the control and fail under the seed. Their
control release times are the control grid's own values.

| Corner | Control release | Seeded class | Seeded trace | `v_resetn_max` | `v_ptat_at_30ms` | `v_ctat_at_30ms` |
|---|---|---:|---|---:|---:|---:|
| `tt/2.970V/-40C` | 2.57171 ms | `no_release` | ends -7.0 mV | 24.2 mV | -0.00370 V | -0.00949 V |
| `ff/2.970V/-40C` | 2.40713 ms | `reasserted` | releases 15.2024 ms, falls 57 us later, rises 16.228 ms, falls for the last time 2 us after that, ends -12.1 mV | 2.58 V | **11.04 V** | 0.0205 V |
| `ss/3.300V/-40C` | 3.03902 ms | `no_release` | ends 0.9 mV | 39.8 mV | -3.35 V | 0.00114 V |
| `ff/3.300V/125C` | 2.70811 ms | `reasserted` | releases 12.1892 ms, falls 2.0 us later, no second rise, ends 12 uV | 3.015 V | 9.1 uV | 23.3 uV |
| `sf/3.300V/-40C` | 2.05584 ms | `no_release` | ends -2.0 mV | 23.2 mV | 0.0228 V | 0.0207 V |
| `tt/3.630V/27C` | 3.02467 ms | `no_release` | ends 11.7 mV | 0.58031 V | 0.00663 V | 0.01707 V |
| `ff/3.630V/-40C` | 10.42 ms | `no_release` | ends -14.3 mV | 5.3 nV | **11.31 V** | -0.0161 V |
| `ff/3.630V/125C` | 2.9329 ms | `no_release` | ends -35.0 mV | 15.5 uV | -0.0246 V | -0.0627 V |
| `fs/3.630V/-40C` | 4.47326 ms | `no_release` | ends -0.8 mV | 5.1 nV | **11.29 V** | -0.00098 V |
| `fs/3.630V/27C` | 4.15823 ms | `no_release` | ends 13.7 mV | 13.7 mV | **11.69 V** | 0.0205 V |

The control's one late release, `ff/3.630V/-40C` at +271 %, is among them: it
does not release at all under the seed.

**One corner keeps its class and loses its trajectory.** `fs/2.970V/125C` is
`sustained_release` on both runs, but its extracted release moves from
3.36182 ms to 11.7285 ms, +263 % after its schematic leg, and its PTAT reads
**14.69 V on a 2.97 V rail** at 30 ms. Its class is unchanged, so it is not in
the change table above; the comparison table carries it.

**The other corners are not disturbed.** At the 20 remaining `sustained_release` corners the seed leaves the extracted release within 1.2 % to 4.4 % of the schematic leg, as in the control, and within 1 % of the control's own release time at all 20: within 0.5 % at 19, 8 of them to all digits.

## The schematic leg

All 45 schematic legs are `sustained_release` on both runs. Under the seed
their release times move by 0.50 % at most (`ff/3.300V/27C`, 2.56066 ms to
2.57344 ms) and by less than 0.1 % at 28 corners. Their PTAT at 30 ms ranges
from -2.10 V to +5.36 V: negative at `fs/2.970V/-40C`, `tt/3.630V/125C` and
`fs/3.630V/-40C`, and above the rail at the three `tt/*/-40C` corners (4.70 V,
5.03 V, 5.36 V). All 45 release and hold. The control's `singular_matrix`
warning on the three `tt/-40C` schematic legs is not present under the seed.

## What this establishes

1. **At 9 of the 14 probed corners the missing release depends on where the solver starts.** The same extracted netlist, the same corner and the same stimulus, given one starting guess, releases and holds. #783 measured this at one corner; it holds at nine.
2. **The dependence is not only at the failing corners.** Ten corners that release and hold from the default start do not from this one. Across the grid the extracted leg's release class follows the starting guess at 22 of 45 corners, and the seed leaves 23 unchanged. The seed is not a fix: it exchanges 9 failing corners for 10 others.
3. **The schematic leg shows no such dependence.** 45 of 45 release and hold with and without the seed, and the release times move by at most 0.50 %. The same bench, stimulus and seed leave the schematic netlist's class unchanged everywhere and move the extracted netlist's at 22 corners, so the start-point sensitivity is measured on the extraction and not on the bench. One caveat is measured with it: the seed is the schematic leg's own unseeded value at one corner, so this run does not test the schematic leg under some other guess.
4. **Five corners are not recovered by this seed**, and their cause stays open: `sf/2.970V/-40C`, `fs/3.300V/-40C`, `ss/3.630V/27C`, `sf/3.630V/-40C` and `sf/3.630V/125C`. This seed shows neither that parasitics cause them nor that no other starting point would release them.
5. **A negative PTAT at 30 ms neither prevents a release nor guarantees one.** On the extracted leg under the seed, 28 of the 30 `sustained_release` legs read PTAT at or above 0 V and 2 read it at -3.2 V to -3.3 V; 6 of the 12 `no_release` legs read it at or above 0 V and 6 below. The control's finding at one corner extends to the grid.
6. **PTAT above the rail is on both legs.** Five extracted legs read PTAT between +11.0 V and +14.7 V on a 2.97 V to 3.63 V rail at 30 ms (`ff/2.970V/-40C`, `fs/2.970V/125C`, `ff/3.630V/-40C`, `fs/3.630V/-40C`, `fs/3.630V/27C`); three of them sit within 14 mV of ground on RESETn. The schematic leg reads +4.7 V to +5.4 V at its three `tt/*/-40C` corners and releases. #519 recorded 12.79 V at cold `tt` on the `01v8` extraction; non-physical `temp_core` operating points are still on this netlist, below ground and above the rail.

Diagnostics on the extracted legs are narration only: `measurement`
x24 (the two required cards at the 12 `no_release` corners),
`measurement_absent` x96 and `dc_homotopy_recovery` x9. On the
schematic legs, `measurement_absent` x90 and `dc_homotopy_recovery` x9.

## What stays open

- **Which start-up state the silicon has.** A `.nodeset` is a solver aid. Which operating point the block physically starts from is a question for the spec and the startup check (DR-003); #616 covers the schematic-side endpoint check. Until it is answered, neither the control's 14 nor this record's 15 is the set of corners the part would fail.
- **The five unrecovered corners**, each one comparison away from a cause. A release under a different, stated start would make them solver-branch cases too; a release under none would be the first parasitic-driven startup failure.
- **A ramp harness whose result does not depend on the solver's start** is a harness question, not a measurement this record can make. Item 7 stays `unmet` on a grid that reports `error` with or without the seed.

## Disclosure

- **`body_bias.status`: `biased`** in all three reports: 0 unbiased devices, 0 unbiased nets, 0 unbiased PMOS body nets.
- **`extraction.model`**, the report's lumped-RC text: net-to-ground capacitance from each net's own area and perimeter plus net-to-net capacitance for vertical-overlap coupling; lateral coupling only for a pair naming a declared `--critical-net` (none declared), and no fringe shielding; one lumped series resistance per net as a star over its terminals; quasi-static. `extraction.parasitic_integrity`: 0 open nets, 0 island components, 0 orphan nodes, 0 suspicious resistors, 0 short candidates, 0 capacitance mismatches over 71 nets.
- **`model_mismatch` is `count_only`:** both legs instantiate `sky130_fd_pr__nfet_g5v0d10v5` x61, `..._pfet_g5v0d10v5` x53 and `..._nfet_05v0_nvt` x1; no `01v8` model on either side. The one count difference is `cap_mim_m3_1`, 5 reference cards against 8 extracted cards, the timer capacitor's unit-versus-card count that the control record discloses.
- **Client against pin.** The client is the pinned build; its stderr warns that the engine it resolved, KLayout 0.30.14, is not the 0.30.13 the build was tested against (the control record's [`pilot/klt-stderr.txt`](../20261223-132003-c70cdfd1/pilot/klt-stderr.txt) carries the same text).
- **Fleet against client.** The fleet ran the control's image: runner klt `0.10.0` on `ami-001472b34c8e75632` with the ngspice 47 built on 2026-12-07. Each job records `engine_build_comparison: mismatch` on the banner digest and `pdk_stamp_comparison: match`, as the control's jobs do. The pre-flight is the client-to-fleet check at one corner: the pinned client, run locally on the seeded inputs at `tt/3.630V/125C`, returns the same release, RESETn maximum, RESETn at 30 ms, PTAT and CTAT as that corner's fleet row, on both legs.
- **Nothing here is graded.** A delta row's `pass` means both legs produced a value; the requests declare no tolerance. A seeded release is a diagnostic, not a measurement of the part.

## Not committed

The per-corner decks and `ngspice.log` files, the batch receipts, the
pre-flight's report and the three grid runs' extraction copies stayed in the
run's scratch directory. The repo keeps raw run bytes out of git, and the
three copies are byte-identical to the control's committed netlist.

## Reproduce

From the repository root, with the pinned build and `~/.ciel`:

```bash
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt "$@"; }
record=layout/temp_por_top/pex/records/20261223-155806-3f830e76
scratch=$(mktemp -d)
common=(--deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel"
        --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
        --rename-declared-pins --flatten-schematic --format json)

# the grid: submit each request, then collect it
for rail in 2p970 3p300 3p630; do
  klt pex layout/temp_por_top/temp_por_top.gds "$record/pextb-grid/request-ramp-$rail.json" "${common[@]}" \
    --backend batch --max-units-per-job 9 --wait-for-capacity 600 --submit-only \
    -o "$scratch/ramp-$rail.pex.spice" --outdir "$scratch/ramp-$rail" --envelope-out "$scratch/ramp-$rail.submit.json"
done
for rail in 2p970 3p300 3p630; do
  klt pex --attach "$scratch/ramp-$rail/pex-submit.json" --format json > "$scratch/ramp-$rail.json"
done
```

The input diff against the control, which `compare_seed.py --check` also
enforces:

```bash
control=layout/temp_por_top/pex/records/20261223-132003-c70cdfd1
diff "$control/pextb-grid/tb-ramp.spice" "$record/pextb-grid/tb-ramp.nodeset.spice"   # one added line
for rail in 2p970 3p300 3p630; do
  diff "$control/pextb-grid/request-ramp-$rail.json" "$record/pextb-grid/request-ramp-$rail.json"  # netlist, three rows
done
sha256sum "$control/grid/temp_por_top.pex.spice"   # bd495bf5..., every report's extraction
```

The comparison needs no fleet access and no SPICE:

```bash
cd layout/temp_por_top/pex/records/20261223-155806-3f830e76
python3 -I comparison/compare_seed.py --selftest
python3 -I comparison/compare_seed.py --check    # re-derive and byte-compare
```

The classifier table can also be re-derived directly, from this directory;
it is the same bytes as `comparison/release-stability.tsv`:

```bash
python3 -I ../../release_stability.py --check comparison/release-stability.tsv \
  grid-2p970/klt-pex.report.json grid-3p300/klt-pex.report.json grid-3p630/klt-pex.report.json
```

## Scope

One `.nodeset` line and three `optional` measurement rows were added to the
control's inputs; no DUT, stimulus, solver setting, window, tolerance, spec
row or manifest entry was changed, and `release_stability.py` was used
unchanged. No grid ran locally: the fleet ran the 12 grid jobs, and the
pre-flight is one corner. No further seed was tried. Nothing here is graded,
and roadmap item 7 stays `unmet` until a passing block-level report is cited.
