# `reltol=1e-4` block PEX ramp grid from the discharged-node start, sixth submit window -- issue #454 (2026-12-26)

**The grid did not run whole. Of its 90 units the fleet admitted 18 between
19:55 and 21:38 UTC, 8 of them extracted legs of corners that fail from the
discharged start, and the tighter tolerance splits them: 4 release and hold,
2 release and are taken back, and 2 never release.** This record is the sixth
attempt to run the three per-rail ramp requests of the discharged-node
control ([`../20261223-203840-fcec3c14/`](../20261223-203840-fcec3c14/README.md))
on the batch fleet with `reltol=1e-4` on the testbench's `.options` line and
nothing else changed. The inputs are the fifth attempt's
([`../20261226-172738-cd024157/`](../20261226-172738-cd024157/README.md)),
byte for byte, all seventeen files. The three rails were submitted first, as
the issue's method says; the fleet admitted two of the 2.970 V rail's
schematic shards. The rails were stopped at 20:01 UTC, before any of their attempts
had ended (the other two were later refused), and the one-corner requests for
the corners whose control class on the extracted leg is not `sustained_release`
were submitted instead, in two rounds. Eight of
the thirteen ran whole, both legs. **With the earlier windows 12 of the 45
extracted corners have a fleet result at this tolerance, 6 of them release
and hold, and the other 33 have none; the four always-failing corners did not
run in this window, so the fourth window's reading of them stands.** Roadmap
item 7 stays `unmet`; the manifest and the signoff report are not changed.

What the units show, all from the discharged-node start:

- **The fleet ran the tighter testbench.** The committed testbench is the
  control's with `reltol=1e-4` appended to its `.options` line
  (`sha256:c0dc93f0...`), and each leg's `netlist_sha256` is the sha256 of
  the testbench klt generated for it, which is that file with only the DUT
  include rewritten. Each worker reports the digests of the deck and DUT it
  staged (`runner_netlist_closure`): on every measured leg they are the
  committed testbench with its include renamed to the staged DUT, and the
  committed flattened schematic DUT or the committed extraction. The copied
  pre-flight shows ngspice-47 reading `reltol = 0.0001` off the same deck on
  both legs.
- **Four extracted corners that fail under `uic` release and hold at
  `reltol=1e-4`.** `tt/3.630V/-40C`, `tt/3.630V/125C` and `ff/3.300V/27C`,
  `reasserted` in the control, and `sf/3.630V/27C`, `no_release` in it, are
  `sustained_release` (at `sf/3.630V/27C` and `ff/3.300V/27C` the worker CPU
  changed as well as the tolerance, so the cause of that change of class is
  open): RESETn is not taken back to 30 ms and ends at 2.96 V
  to 3.32 V where the control ends it within 2.2 mV of ground. PTAT at 30 ms
  moves from ground (+36 mV at most) to +1.13 V to +2.02 V, inside ground and
  the rail. At `tt/3.630V/125C` and `ff/3.300V/27C` the release itself moves,
  from 14.11 ms and 11.89 ms in the control to 3.096 ms and 2.650 ms.
- **Two release and are taken back.** `ss/2.970V/-40C` and `ff/3.630V/-40C`,
  `no_release` in the control, release at 2.750 ms and 2.893 ms and fall
  below V_IL once, at 26.60 ms and 18.39 ms, ending at -15 mV and -2 mV. They
  read `reasserted`, the class `tt/3.630V/-40C` and `tt/3.630V/125C` have in
  the control.
- **Two do not release.** `sf/3.300V/-40C` and `ff/2.970V/-40C` are
  `no_release` at the tighter tolerance as at the default, RESETn never above
  29 mV from 1 ms to 30 ms (the `v_resetn_max` card's window), on complete
  30 ms transients. PTAT at 30 ms reads -6 mV at the first
  and **+11.04 V on a 2.97 V rail at the second**; at `ff/3.630V/-40C` it
  reads -3.33 V. So of the eight extracted legs, PTAT at 30 ms is outside
  ground and the rail at four: below ground at three (`ff/3.630V/-40C`,
  -3.33 V; `ss/2.970V/-40C`, -8.6 mV; `sf/3.300V/-40C`, -6.0 mV) and above the
  rail at one (`ff/2.970V/-40C`).
- **On the schematic leg the release does not move, and PTAT's end value is
  corner-dependent.** All ten schematic units are `sustained_release` under
  both tolerances, the release time within 0.34 % and RESETn's end value the
  control's to every digit at all ten. PTAT and CTAT at 30 ms change at seven
  of the ten and match at three. At six corners PTAT at 30 ms falls to
  13 uV to 37 uV or 2.02 V to 2.10 V below ground; at three (`ff/3.300V/27C`,
  `sf/3.300V/-40C`, `ff/3.630V/-40C`) PTAT and CTAT at 30 ms are the control's
  to every digit; at `ff/2.970V/-40C` PTAT moves from 2.96 V to 1.10 V without
  falling to ground.
- **Five schematic units are fleet repeats of earlier windows' units, across a
  change of worker.** `tt/2.970V/-40C`, `tt/2.970V/27C` and `sf/3.630V/27C`
  reproduce the fifth window's units and `tt/3.630V/-40C` and `tt/3.630V/125C`
  the third window's: release, RESETn, PTAT and CTAT agree to every digit. The
  earlier units ran on `m6i.4xlarge` (Xeon 8375C) and these on `c7i.4xlarge`
  (Xeon 8488C), so at these five corners the values at this tolerance do not
  depend on the worker CPU. `tt/3.630V/-40C` has now run four times, in the
  first, third, fourth and this window, and read the same release time every
  time. With the earlier windows, 29 distinct units of the grid have a fleet result at this
  tolerance: 17 schematic corners and 12 extracted legs.
- **Wall time.** A schematic unit took 16 s to 1058 s and an extracted unit
  26 s to 842 s; none reached the 3000 s unit timeout. The two units that
  never release and one that is taken back were the quickest extracted units
  (26 s, 367 s, 480 s) and the four that hold took 634 s to 842 s. The
  control's `tt/3.630V/125C` extracted unit took 862 s at the default
  tolerance.

Eighteen units cannot say how the grid behaves, and one tighter setting does
not establish numerical convergence.

| file | what |
|---|---|
| [`pextb-grid/`](pextb-grid/) | the inputs, the fifth window's byte for byte: [`tb-ramp.spice`](pextb-grid/tb-ramp.spice) is the control's testbench with `reltol=1e-4` appended to its `.options` line (`sha256:c0dc93f0...`); the three `request-ramp-<rail>.json` are the control's; the thirteen `request-ramp-<rail>-<corner>.json` are the fifth window's one-corner requests, each its rail's request narrowed in `process` and `temperature_c` alone |
| [`preflight/`](preflight/) | the first attempt's one-corner local pre-flight at `tt/3.300V/27C`, **copied, not re-run**: same pinned build, same inputs, same corner, so the same deck |
| [`grid-2p970/`](grid-2p970/), [`grid-2p970-schematic.klt-sim.report.json`](grid-2p970-schematic.klt-sim.report.json) | the 2.970 V rail's schematic leg as `klt sim --attach <shard map> --collect-partial` read it (2 unit read, the other 13 `lost_shard`), with the leg's request, generated testbench and shard map. The rail has no `klt pex` report: its submit did not finish, so no manifest was written. The 3.300 V and 3.630 V rails launched no unit and have no report |
| `grid-3p630-ttn40c/`, `grid-3p630-tt125c/`, `grid-3p630-sf27c/`, `grid-3p630-ffn40c/`, `grid-3p300-sfn40c/`, `grid-3p300-ff27c/`, `grid-2p970-ssn40c/`, [`grid-2p970-ffn40c/`](grid-2p970-ffn40c/) | the eight one-corner requests that ran whole, each with its `klt-pex.report.json` (both legs), its complete submit manifest, and the generated requests and testbenches of both legs. The other five one-corner requests launched no unit and have no report |
| [`comparison/compare_partial.py`](comparison/compare_partial.py) | the harness for a grid the fleet did not admit whole, the fifth window's, changed in its input-origin record and its launch accounting (a `submits.tsv` that omits a launch the reports show is refused): a report's `request.path` may name this record's `pextb-grid/` or the fifth window's, the record the inputs were copied from (the request's content is still checked against this record's committed file by sha256). Checks the inputs, the reports and the launch evidence, classifies every leg that ran with `release_stability.py` (#748, unchanged), and lists every other leg `not_run`. Derives [`partial-comparison.tsv`](comparison/partial-comparison.tsv), [`release-stability.tsv`](comparison/release-stability.tsv) and [`summary.json`](comparison/summary.json); `--check` re-derives and byte-compares |
| [`comparison/compare_reltol.py`](comparison/compare_reltol.py) | the whole-grid harness, changed from the fifth window's in its `INPUT_ORIGIN_RECORD` alone. It has not been run on a whole grid: no rail has a `klt pex` report. `--selftest` and `--exercise-on-control` pass |
| [`fleet/`](fleet/) | what the fleet did and how it was driven: [`submits.tsv`](fleet/submits.tsv), every attempt with its result; `submit-error-*.json`, the first refusal of each refused request in full; [`fleet-condition.txt`](fleet/fleet-condition.txt), the inventory about once a minute; and the submit, stop, collect, place and index scripts |

## Inputs: the fifth window's, unchanged

`diff` of the testbench against the control's is one line:

```
< .options method=gear trtol=50
> .options method=gear trtol=50 reltol=1e-4
```

`diff -qr` of this record's `pextb-grid/` against the fifth window's is empty,
so `uic`, the stimulus, the thresholds, the 30 ms window, the nine
measurement cards, the 3000 s unit timeout and `keep_artifacts` are the
control's, and each of the thirteen one-corner requests is its rail's narrowed
in `process` and `temperature_c` alone. The harness checks every one of the
thirteen against its rail, whether or not it ran. The thirteen corners, by
rail, with their control class on the extracted leg and whether they ran:

| Rail | Corners | Control class on the extracted leg | Ran here |
|---|---|---|---|
| 2.970 V | `ff/-40C`, `ff/27C`, `ss/-40C`, `tt/125C` | `no_release` x3, `reasserted` (`tt/125C`) | `ff/-40C`, `ss/-40C` |
| 3.300 V | `ff/-40C`, `ff/27C`, `sf/-40C`, `ss/125C` | `no_release` x2, `reasserted` x2 | `ff/27C`, `sf/-40C` |
| 3.630 V | `ff/-40C`, `ss/-40C`, `sf/27C`, `tt/-40C`, `tt/125C` | `no_release` x3, `reasserted` x2 | `ff/-40C`, `sf/27C`, `tt/-40C`, `tt/125C` |

Every extraction of this run (the three rails' submits and the one-corner
submits that reached it) produced the control's committed netlist
(`sha256:bd495bf5...`,
[`../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice`](../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice)),
and each one-corner report's own `extraction.netlist_sha256` and
`provenance.input.content_hash` (`sha256:ca234a2c...`, the committed stream)
are the control's.

## The fleet: 18 of 90 units admitted between 19:55 and 21:38 UTC

Client klt `0.10.1.dev489+gae519b7923a1` (`ae519b7923a1`, the
`layout/pdk.json` pin, via `uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7"`),
KLayout 0.30.14, `--pdk-root ~/.ciel` (open_pdks `f6eeac7dad08...`), `--deck
sky130 --pdk sky130A --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
--rename-declared-pins --flatten-schematic`,
`--backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only`,
one unit per job. On the fleet: runner klt `0.10.0`
(`runner_compatibility: match` on every job), ngspice 47, PDK stamp
`open_pdks f6eeac7...`, AMI `ami-001472b34c8e75632`.

The fleet admitted the 2.970 V
rail's first shard 63 s after its submit. The first archived inventory read,
at 19:54:53 UTC, shows -32 vCPU of headroom and the highest of all 94 reads
is +48; the headroom was positive in 20 of the 94 reads and negative in 44,
the provisioner counted 4 to 14 reservations at a time, and the oldest
reservation it saw dates from 2026-12-25 02:06 UTC. Every one of the ten refusals has the shape
the earlier windows recorded. The `ramp-3p300` rail's, at 20:05:07 UTC
([`fleet/submit-error-3p300-attempt1.json`](fleet/submit-error-3p300-attempt1.json)):

```
80 vCPU already running + 160 vCPU in flight (launches admitted but not yet
in the inventory, 2am#9936) + 64 vCPU of it under 2 durable request(s) of
finished job(s) — diagnostic only, still counted (2am#10251) + 1 instance(s)
of up to 32 vCPU exceeds BATCH_MAX_VCPU=224, and only 0 type(s) fit the -16
vCPU left (floor 2) — the spot quota is shared with ci-spot (batch-fleet.md
§vCPU budget) (capacity wait budget of 600s exhausted after 6 launch
attempt(s))
```

Across the ten refusals the provisioner named 80 to 96 vCPU already running
and 128 to 160 vCPU in flight; all ten name the 64 vCPU under two durable
requests of finished jobs, which 2AMLogic/2am#10251 describes and which has
been closed since 2026-12-26 05:38 UTC; eight name no other launch, one 32
vCPU under one other launch and one 256 vCPU under eight. The vCPU left for a
launch was -256 to 0, never positive, and each refusal came after six launch
attempts across its 600 s budget. The envelopes give the
in-flight vCPU and hold counts only in aggregate, with no owner for a
reservation, so how much of the in-flight figure was this run's own waiting
launches is not measured. What was observed: the 2.970 V
rail's second shard was admitted at 20:04:13 while the two rails beside it
were still waiting, and they were refused a minute later; the one-corner
chains were admitted at 20:15:29, 20:20:28, 20:34:32, 20:45:51, 20:50:26 and
20:55:56, the last four after the chains had been cut from three to two; and
in the second round, started at 21:27 with two chains, **10 units between
21:28:55 and 21:37:38 in five requests, each admitted on its first attempt**.
The round's one refusal, `ss/3.630V/-40C`, waited its full 600 s beside one
other client and launched nothing.

| Request | Attempts (UTC) | Result |
|---|---|---|
| `ramp-2p970` | 1: 19:54:37 | 2 units launched (`tt/2.970V/-40C`, schematic, 19:55:40; `tt/2.970V/27C`, schematic, 20:04:13); `batch_no_capacity` at 20:14:37 |
| `ramp-3p300` | 1: 19:54:40 | `batch_no_capacity` at 20:05:07; no unit launched |
| `ramp-3p630` | 1: 19:54:43 | `batch_no_capacity` at 20:05:10; no unit launched |
| `ramp-3p630-ttn40c` | 1: 20:06:44 | 2 units launched (schematic 20:15:29, extracted 20:20:28); complete at 20:20:28 |
| `ramp-3p630-sf27c` | 3: 20:06:40, 20:17:26, 20:29:30 | `batch_no_capacity` at the first two; the third launched 2 units (20:34:32, 20:45:51) and completed at 20:45:51 |
| `ramp-3p630-tt125c` | 4: 20:06:48, 20:17:35, 20:29:34, 20:40:16 | `batch_no_capacity` at the first three; the fourth launched 2 units (20:50:26, 20:55:56) and completed at 20:55:56 |
| `ramp-2p970-ffn40c` | 2: 20:45:55, 21:27:45 | `batch_no_capacity` at the first; the second launched 2 units (21:29:00, 21:30:52) and completed at 21:30:52 |
| `ramp-3p300-sfn40c` | 1: 21:27:41 | 2 units launched (21:28:55, 21:29:57); complete at 21:29:57 |
| `ramp-2p970-ssn40c` | 1: 21:30:06 | 2 units launched (21:31:17, 21:34:38); complete at 21:34:38 |
| `ramp-3p300-ff27c` | 1: 21:31:00 | 2 units launched (21:32:09, 21:33:17); complete at 21:33:17 |
| `ramp-3p630-ffn40c` | 1: 21:34:41 | 2 units launched (21:35:44, 21:37:38); complete at 21:37:38 |
| `ramp-3p630-ssn40c` | 1: 21:33:25 | `batch_no_capacity` at 21:43:49; no unit launched |
| the other four one-corner requests | none | not reached: each chain starts its next request only when the previous one's submit has exited 0, and the chains stopped starting attempts at their deadlines |

**How the window was run.** The three rails were submitted alone, one client
each, at 19:54:37 to 19:54:43 UTC. A `STOP` file was written at 20:01, when
the fleet had admitted one of their units and none of the three attempts had
ended; the 2.970 V rail's next shards were the `tt` schematic corners the
fifth window had already measured. Each rail ended at its next refusal
(20:05:21, 20:05:26 and, after a second admission at 20:04:13, 20:14:47), so
the two refusals of the other rails came after the `STOP` and did not prompt it.
Three chains of one-corner requests started at 20:06:40 to 20:06:48, ordered
so that the corners the fifth window reached for came first. `klt pex`
submits a request's schematic leg before its extracted leg, so every
extracted unit waited for a schematic unit to be admitted first; at 20:17 two
of the three chains had been refused, on refusals counting up to 160 vCPU in
flight, and, suspecting the chains were holding capacity against each other,
the chains were stopped and restarted as two at 20:29:30 with the
twelve remaining requests, the two refused ones resuming first. No new attempt
was started after 20:55 in that round; the last in-flight attempt ended at
20:56:28, and the two runners whose submits had completed collected their
requests with `--attach`. **A second round followed at 21:27**, two chains on
the ten requests that had not launched, the 2.970 V and 3.300 V corners first
so that the rail of the recoveries could be tested; its attempts were
admitted on the first attempt five times, at no more than two concurrent submit
attempts from this run; the sixth request (`ss/3.630V/-40C`) was refused at
21:43:49, and no new attempt was started after 21:36. Every re-run resumed its
request without a second job for a recorded leg. Nothing ran locally in place
of the fleet, and no tolerance, window or request was changed to finish
anything. Nothing was written or released on the fleet by this run.

## Result: four extracted legs recover, two are taken back, two do not release

`uic` start, `reltol=1e-4` beside the control's default. The control's units
ran on Xeon 8488C. Here the `tt/3.630V/-40C` and `tt/3.630V/125C` extracted
units, and the `sf/3.300V/-40C`, `ff/2.970V/-40C` and `ff/3.630V/-40C`
extracted units, ran on that CPU model; the `sf/3.630V/27C` extracted unit
(`klt-sim-74e1bf51c1bc`, `c6i.4xlarge`), the `ff/3.300V/27C` pair (`m6i.4xlarge`)
and the `ss/2.970V/-40C` pair (`c6i.4xlarge`) ran on a Xeon 8375C, so at those
three corners both the CPU and the tolerance differ from the control. Release is
`t_release_v_ih`; PTAT and CTAT are at 30 ms; the control row is the same
corner's leg in the `uic` grid at the default tolerance.

**The extracted leg.** Eight units ran, all one-corner legs; the other 37 are
`not_run`.

| Corner | Fleet job | Job wall, s | `uic` class | `reltol=1e-4` class | `uic` release, ms | `reltol=1e-4` release, ms | `uic` RESETn at 30 ms | `reltol=1e-4` RESETn at 30 ms | `uic` PTAT, V | `reltol=1e-4` PTAT, V | `uic` CTAT, V | `reltol=1e-4` CTAT, V |
|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `tt/3.630V/-40C` | `klt-sim-e1b0b395be48` | 634 | `reasserted` | `sustained_release` | 3.10463 | 3.10167 | -0.00204 | 3.17588 | +0.0242 | +1.22328 | +0.0208 | +0.792486 |
| `tt/3.630V/125C` | `klt-sim-0f860645dc89` | 647 | `reasserted` | `sustained_release` | 14.1123 | 3.09617 | +0.00150 | 3.32494 | +0.0011 | +2.0167 | +0.0028 | +0.410791 |
| `sf/3.630V/27C` | `klt-sim-74e1bf51c1bc` | 842 | `no_release` | `sustained_release` | none | 2.3232 | -0.00083 | 3.22609 | -0.00046 | +1.13493 | -0.0012 | +0.566922 |
| `ff/3.300V/27C` | `klt-sim-0ba19191e76b` | 816 | `reasserted` | `sustained_release` | 11.8946 | 2.6498 | -0.00212 | 2.96235 | +0.0360 | +1.365 | +0.0239 | +0.589029 |
| `ss/2.970V/-40C` | `klt-sim-234a7d2f3d32` | 670 | `no_release` | `reasserted` | none | 2.75029 | -0.00645 | -0.01546 | +11.65 | -0.00858 | -0.00916 | -0.02200 |
| `ff/3.630V/-40C` | `klt-sim-c7d937a0fff5` | 367 | `no_release` | `reasserted` | none | 2.8928 | -0.00557 | -0.00204 | +8.97 | -3.33113 | +0.0200 | -0.00230 |
| `sf/3.300V/-40C` | `klt-sim-f5280338a6dd` | 480 | `no_release` | `no_release` | none | none | -0.00762 | -0.01274 | -0.0036 | -0.00604 | -0.00928 | -0.01554 |
| `ff/2.970V/-40C` | `klt-sim-932a71fcac09` | 26 | `no_release` | `no_release` | none | none | -0.00083 | -0.00927 | -3.35 | +11.04 | -0.00107 | +0.02186 |

**The schematic leg.** Ten units ran: two rail shards and eight one-corner
legs.

| Corner | Fleet job | Job wall, s | `uic` release, ms | `reltol=1e-4` release, ms | Change | `uic` RESETn at 30 ms | `reltol=1e-4` RESETn at 30 ms | `uic` PTAT, V | `reltol=1e-4` PTAT, V | `uic` CTAT, V | `reltol=1e-4` CTAT, V |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `tt/2.970V/-40C` | `klt-sim-0659cf2ce963` | 211 | 2.48917 | 2.48522 | -0.159 % | 2.67169 | 2.67169 | +1.09931 | +0.000013 | +0.782468 | +0.521705 |
| `tt/2.970V/27C` | `klt-sim-f26082a99f57` | 471 | 2.46228 | 2.45394 | -0.339 % | 2.71005 | 2.71005 | +1.41393 | +0.000014 | +0.658260 | +0.331990 |
| `tt/3.630V/-40C` | `klt-sim-34cd5ae78010` | 43 | 3.00501 | 3.00508 | +0.002 % | 3.26389 | 3.26389 | +1.09943 | -2.09758 | +0.782470 | +0.529283 |
| `tt/3.630V/125C` | `klt-sim-22c9e909c042` | 536 | 2.97905 | 2.98775 | +0.292 % | 3.36603 | 3.36603 | +1.87649 | +0.000037 | +0.466130 | +0.0133405 |
| `sf/3.630V/27C` | `klt-sim-00173421e8c7` | 1058 | 2.24875 | 2.25547 | +0.299 % | 3.28996 | 3.28996 | +1.41308 | -2.02422 | +0.656317 | +0.331192 |
| `ff/2.970V/-40C` | `klt-sim-9024f6ffdd05` | 31 | 2.32244 | 2.32299 | +0.024 % | 2.67564 | 2.67564 | +2.95816 | +1.09908 | +0.854043 | +0.782031 |
| `ss/2.970V/-40C` | `klt-sim-c8309542d658` | 110 | 2.64813 | 2.65182 | +0.139 % | 2.66745 | 2.66745 | +1.09953 | +0.000013 | +0.782884 | +0.522578 |
| `ff/3.300V/27C` | `klt-sim-a2d4666aa1c2` | 73 | 2.56012 | 2.56383 | +0.145 % | 3.01669 | 3.01669 | +1.41381 | +1.41381 | +0.657892 | +0.657892 |
| `sf/3.300V/-40C` | `klt-sim-04706a135244` | 65 | 2.00044 | 2.00456 | +0.206 % | 2.93792 | 2.93792 | +1.09822 | +1.09822 | +0.780209 | +0.780209 |
| `ff/3.630V/-40C` | `klt-sim-e1aee66e23d0` | 16 | 2.80802 | 2.80269 | -0.190 % | 3.26630 | 3.26630 | +1.09920 | +1.09920 | +0.782033 | +0.782033 |

All ten schematic units are `sustained_release` under both tolerances. On the
extracted leg no unit carries a V_IL fall after its last rise except the two
`reasserted` ones, whose single fall is named above; `tt/3.630V/-40C`'s two
optional fall rows each read 3.1016 ms, 70 ns before its 3.10167 ms release:
RESETn crossed V_IL downward once at the release edge and V_IH upward 70 ns
later, and the control's row, which falls from 3.10467 ms to 19.7858 ms, is
above. The classifier counts that leg `sustained_release` because no fall
follows its last rise, and the row is in the table.

| Class (`release_stability.py`) | Extracted, legs that ran | Schematic, legs that ran | Control `uic`, all 45 |
|---|---:|---:|---:|
| `sustained_release` | **4** | **10** | 28 extracted, 45 schematic |
| `reasserted` | **2** | 0 | 6 extracted |
| `no_release` | **2** | 0 | 11 extracted |
| `not_run` | 37 | 35 | |

**Legs that did not complete: none of the eighteen.** Every unit ended with the
transient run to 30 ms, `engine_killed_by_signal` null, inside the 3000 s unit
timeout, and carries no `timestep_too_small`, `singular_matrix`,
`nonconvergence` or `analysis_aborted` code. The two `no_release` extracted
units ended with ngspice exit 4, their required cards `t_release_v_ih` and
`vdd_at_release` reading `out of interval` because RESETn never crossed V_IH;
the analysis itself completed. The other 72 legs of the grid are `not_run`:
37 extracted and 35 schematic. They are listed in
[`comparison/summary.json`](comparison/summary.json) under `not_run_by_leg`.
A `not_run` leg is not a result and is classified nothing.

- **On the extracted leg the eight classes that ran split three ways.**
  `change_counts.extracted` is `recovered: 4, still_failing: 2, unchanged: 2`:
  four go to `sustained_release`, two from `no_release` to `reasserted`, and
  two stay `no_release`. The control's PTAT and CTAT at 30 ms at the four
  recovered corners are within 36 mV of ground and its RESETn within 2.2 mV;
  at `reltol=1e-4` each ends with RESETn high and PTAT at +1.13 V to +2.02 V,
  inside ground and the rail.
- **The recoveries are not on one rail.** Five of the six recovered extracted
  corners across the windows are at 3.630 V (`sf/-40C`, `sf/125C`, `sf/27C`,
  `tt/-40C`, `tt/125C`) and one at 3.300 V (`ff/27C`); none at 2.970 V, where
  `ss/-40C` is taken back and `ff/-40C` and `sf/-40C` do not release. At
  3.630 V `ff/-40C` is taken back too.
- **On the schematic leg no class changes**, at 10 of 10 here and at every
  schematic unit of the six windows: 25 units at 17 corners, all
  `sustained_release` under both tolerances, within 0.34 %.
- **Wall time tracks the outcome on the extracted leg.** The units that hold
  took 634 s to 842 s; the ones that never release or are taken back took
  26 s to 670 s. A schematic unit took 16 s to 1058 s, where the control's
  one-unit-per-job 3.630 V rail took 15 s to 39 s per schematic unit.

## What this establishes

1. **Six extracted corners that fail from the discharged start were observed
   to release and hold at `reltol=1e-4`**, four of them in this window:
   `tt/3.630V/-40C`, `tt/3.630V/125C`, `sf/3.630V/27C` and `ff/3.300V/27C`,
   with PTAT at 30 ms inside ground and the rail. For the two `tt` corners the
   worker CPU model is the control's. For `sf/3.630V/27C` and `ff/3.300V/27C`
   both the CPU and the tolerance changed, so the cause of their change of
   class is open. With the third and fourth windows, **12 of the
   45 extracted corners have a fleet result at this tolerance: 6 release and
   hold, 2 release and are taken back and 4 do not release.**
2. **The tighter tolerance does not release every corner.** `sf/3.300V/-40C`
   and `ff/2.970V/-40C` do not release at `reltol=1e-4` as at the default, and
   `ss/2.970V/-40C` and `ff/3.630V/-40C` release and are taken back. Of the 17
   extracted corners that fail under `uic`, 12 are measured: 6 recover, 2
   re-assert, 4 do not release.
3. **The four always-failing corners are as the fourth window left them.**
   None ran here: `sf/3.630V/-40C` and `sf/3.630V/125C` release and hold at
   `reltol=1e-4`, `sf/2.970V/-40C` and `fs/3.300V/-40C` do not.
4. **Whether extracted PTAT at 30 ms stays inside ground and the rail depends
   on the corner, not on the tolerance alone.** It does at the 6 recovered
   corners across the windows; at `ff/2.970V/-40C` it reads +11.04 V on a
   2.97 V rail at `reltol=1e-4` (the control reads -3.35 V), at
   `ff/3.630V/-40C` -3.33 V, and at the two other legs that do not hold it
   is below ground by less than 9 mV. At the other 33 extracted corners there is no
   fleet result. One of those 33, `tt/3.300V/27C`, has a local pre-flight
   measurement at this tolerance, 1.61444 V at 30 ms
   ([`preflight/extracted.ngspice.log.txt`](preflight/extracted.ngspice.log.txt)),
   inside ground and the rail; the other 32 are not measured.
5. **On the schematic leg the release class and time do not depend on
   `reltol`**, here at 10 of 10 within 0.34 %, and PTAT's and CTAT's end
   values at 30 ms do not depend on the worker CPU at the five repeated
   corners; whether they move at the tighter tolerance is corner-dependent (7
   of 10 move, 3 do not).
6. **The fleet did not admit this grid whole.** It admitted 18 of 90 units in
   two rounds and refused 10 submit attempts, every refusal counting the same
   durable holds as the five windows before it; in the second round five of
   six requests were admitted on their first attempt.

## What stays open

- **The 33 extracted legs with no fleet result at this tolerance**: the five
  `uic`-failing corners whose one-corner requests never launched (`ff/27C`
  and `tt/125C` at 2.970 V; `ff/-40C` and `ss/125C` at 3.300 V; `ss/-40C` at
  3.630 V) and the 28 extracted corners whose control class is
  `sustained_release`, whose only inputs are the rails. The inputs
  are unchanged and ready, and the second round shows the fleet admits a
  two-client chain.
- **Whether the six recoveries are convergence.** One tighter setting is one
  point; whether the six stay released at `reltol=1e-5`, or whether the
  default tolerance's failure is the artifact, is not measured. The issue
  rules further tolerance steps out of this increment.
- **Why `sf/2.970V/-40C`, `fs/3.300V/-40C`, `sf/3.300V/-40C` and
  `ff/2.970V/-40C` do not release**, and why `ss/2.970V/-40C` and
  `ff/3.630V/-40C` are taken back: all six fail at the default tolerance and
  at `reltol=1e-4` from the discharged start.
- **Why the 2.970 V rail recovers nowhere** while 3.630 V recovers at five of
  its six measured `uic`-failing corners: not asked of the grid yet.
- **Whether the schematic leg is unchanged at 45 of 45.** Twenty-five units at
  17 corners say its class is; they cannot say the grid's is.
- **What the 30 ms PTAT value means**: on the extracted leg it moves from
  ground to +1 V to +2 V where the leg recovers and by volts at legs that do
  not, on the same netlist, bench and start; a record that measures it would
  compare PTAT over the window.
- **Whether the fleet admits a 90-launch submit.** No. Every refusal of this
  window counts two durable holds of finished jobs (2AMLogic/2am#10251, closed
  since 05:38 UTC) and the launches in flight (2AMLogic/2am#9936).

## Disclosure

- **`body_bias.status`: `biased`** on all eight `klt pex` reports of this
  record: 0 unbiased devices, nets, PMOS body nets. The 2.970 V rail's
  schematic leg is a `klt sim` report of a testbench whose DUT is the
  committed flattened schematic (`runner_netlist_closure`), and its submit's
  extraction produced the control's netlist.
- **`extraction.model`**, on all eight reports the lumped-RC text: net-to-ground
  capacitance from each net's own area and perimeter plus net-to-net
  capacitance for vertical-overlap coupling; lateral coupling only for a pair
  naming a declared `--critical-net` (none declared), and no fringe
  shielding; one lumped series resistance per net as a star over its terminals
  unless `--distributed-rc` names the net (none declared); quasi-static.
  `extraction.parasitic_integrity`: 0 open nets, 0 island components, 0
  orphan nodes, 0 suspicious resistors, 0 short candidates, 0 capacitance
  mismatches over 71 nets; 154 devices.
- **`model_mismatch`**, `count_only` on all eight reports: both legs
  instantiate `sky130_fd_pr__nfet_g5v0d10v5` x61, `..._pfet_g5v0d10v5` x53,
  `..._nfet_05v0_nvt` x1, `..._pnp_05v5_W3p40L3p40` x19 and
  `..._res_xhigh_po` x12; no `01v8` model on either side. The MIM capacitor
  count is 5 on the schematic leg and 8 on the extracted, the timer
  capacitor's card count, as in the control's reports.
- **Report status.** Three reports read `status: pass`, 9 of 9 delta rows:
  `sf/3.630V/27C`, `tt/3.630V/125C` and `ff/3.300V/27C`, the one-corner
  reports whose extracted leg holds with no fall. The other five read
  `status: error`:
  the two `no_release` reports with their required cards `out of interval`
  (6 of 9 rows pass), and the three whose extracted leg carries a fall the
  schematic leg does not, the optional fall cards reading `measurement_absent`
  on the schematic side (7 of 9). A `pass` means the card produced a value;
  the requests declare no tolerance, and nothing here is graded.
- **Client against pin.** Every submit and every collection used the pinned
  build: each report's `provenance.klt_git_commit` is `ae519b7923a1`, and the
  harness refuses a report whose collector is anything else. The read-only
  inventory reads (`fleet-condition.txt`) are the exception: they ran the
  `klt` on the host's `PATH` (see Reproduce).
- **Fleet against client.** Every job ran runner klt `0.10.0`
  (`runner_compatibility: match`), ngspice 47, PDK stamp `open_pdks
  f6eeac7...`, AMI `ami-001472b34c8e75632`: the image the control ran on.
  Each worker reports `engine_build_comparison: mismatch` (its ngspice banner
  differs from the client's local binary), as the control's workers did.
- **The workers are of three types.** `c7i.4xlarge` (Xeon 8488C), the control's
  2.970 V and 3.300 V rail worker, ran 12 units; `c6i.4xlarge` (Xeon 8375C)
  4 and `m6i.4xlarge` (Xeon 8375C), the fifth window's worker, 2; none with a
  thread pin, where the control's rails pin one thread per worker. The five
  schematic repeats match earlier windows' `m6i.4xlarge` units to every digit,
  so the values do not depend on the worker at those corners; these runs
  still do not isolate the tolerance as the cause of the wall time.
- **The pre-flight is a copy.** The 12 files under `preflight/` are the first
  attempt's, byte for byte. They were not produced by this run.
- **Nothing here is graded.** A `not_run` leg is not a failing one.

## Not committed

The per-corner decks and `ngspice.log` files (`options.keep_artifacts`
collected them into the scratch directory), the run directories of the
submits (the flattened schematic DUT and extracted copies each produced, all
byte-identical to the committed ones), the stdout and stderr of every attempt,
and the capacity refusals after the first of each request (they differ from
the first in their figures only; every attempt's full message is in
[`fleet/submits.tsv`](fleet/submits.tsv)) stayed in the run's scratch
directory. The 3.300 V and 3.630 V rails' leg reports, each 15 `lost_shard`,
are not placed: a leg that launched no unit has no result to hold. The fleet
job ids of this record are in [`comparison/summary.json`](comparison/summary.json)
under `fleet` and `fleet_sim` and in the tables above.

Fleet jobs of this record that were uploaded and never launched: the 2.970 V
rail's third schematic shard (`klt-sim-9562af8ec1a6`), the 3.300 V rail's
first (`klt-sim-e26d2c6c12f4`), the 3.630 V rail's first
(`klt-sim-3900c2cba0a4`) and the `ss/3.630V/-40C` request's schematic leg,
each refused at every launch. The other 68 unrun units were never uploaded.

## Reproduce

From the repository root, with the pinned build and `~/.ciel`. The inputs
are this record's; a re-run submits into a fresh `--outdir`, as the `mktemp -d`
does:

```bash
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt "$@"; }
record=layout/temp_por_top/pex/records/20261226-195408-8c162f5e
scratch=$(mktemp -d)
common=(--deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel"
        --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
        --rename-declared-pins --flatten-schematic --format json)

# the rails, one client each; a chain of one-corner requests, one client per chain
for rail in 2p970 3p300 3p630; do
  klt pex layout/temp_por_top/temp_por_top.gds "$record/pextb-grid/request-ramp-$rail.json" "${common[@]}" \
    --backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only \
    -o "$scratch/ramp-$rail.pex.spice" --outdir "$scratch/ramp-$rail" --envelope-out "$scratch/ramp-$rail.submit.json" &
done
wait
# a request whose submit finished is collected whole
klt pex --attach "$scratch/ramp-<name>/pex-submit.json" --format json
```

`fleet/submit-request.sh` is the loop around one submit (retry a refused
request, then `--attach`), `fleet/chain-requests.sh` runs requests one client
at a time per chain, and `fleet/fleet-condition.sh` reads the inventory about
once a minute. The window's inventory reads ran an earlier copy whose
`timeout 90 klt` passed the pinned shell function by and ran the `klt` on
`PATH`, whose version was not recorded; the copy here puts the pinned command
inside the timeout. `fleet/build_submits.py` likewise now refuses to replace
`submits.tsv` when the scratch directory does not reproduce every recorded
attempt, and `fleet/submit-request.sh` now exits non-zero when `--attach`
leaves no usable report. The input checks, which `compare_partial.py` also enforces:

```bash
control=layout/temp_por_top/pex/records/20261223-203840-fcec3c14
fifth=layout/temp_por_top/pex/records/20261226-172738-cd024157
diff "$control/pextb-grid/tb-ramp.spice" "$record/pextb-grid/tb-ramp.spice"   # one line: reltol=1e-4
for rail in 2p970 3p300 3p630; do cmp "$control/pextb-grid/request-ramp-$rail.json" "$record/pextb-grid/request-ramp-$rail.json"; done   # identical
diff -qr "$fifth/pextb-grid" "$record/pextb-grid"   # empty: all seventeen files identical
sha256sum layout/temp_por_top/pex/records/20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice   # bd495bf5...
```

A rail whose submit does not finish has no `klt pex` report; its legs are
collected one by one with `klt sim --attach <shard map> --collect-partial`,
and what did not run reads `lost_shard`
([`fleet/collect-legs.sh`](fleet/collect-legs.sh) does this, then
[`fleet/install-collected.py`](fleet/install-collected.py) places the files
as the harness reads them. Nothing is placed until the collection has been
validated on a copy of the record by the harness, every job the record or the
collection knows of must have a report answering for it afterwards, and a
retry may restore a missing report only of the same job.

```bash
klt sim "$scratch/ramp-2p970/00-request-ramp-2p970.schematic-request.json" --backend batch \
  --hosts 15 --max-units-per-job 1 \
  --attach "$scratch/ramp-2p970/00-request-ramp-2p970/schematic/batch-shards.json" --collect-partial --format json
```

The harness needs no fleet access and no SPICE:

```bash
cd layout/temp_por_top/pex/records/20261226-195408-8c162f5e
python3 -I comparison/compare_partial.py --check              # re-derive and byte-compare
python3 -I comparison/compare_partial.py --selftest
python3 -I fleet/install-collected.py --selftest              # retry and job accounting
python3 -I ../../release_stability.py --check comparison/release-stability.tsv \
  grid-2p970-ffn40c/klt-pex.report.json grid-2p970-ssn40c/klt-pex.report.json \
  grid-3p300-ff27c/klt-pex.report.json grid-3p300-sfn40c/klt-pex.report.json \
  grid-3p630-ffn40c/klt-pex.report.json grid-3p630-sf27c/klt-pex.report.json \
  grid-3p630-ttn40c/klt-pex.report.json grid-3p630-tt125c/klt-pex.report.json \
  schematic=grid-2p970-schematic.klt-sim.report.json      # the reports in the table's order
python3 -I comparison/compare_reltol.py --selftest             # the whole-grid harness, for the re-run
python3 -I fleet/build_submits.py <scratch> .                 # fleet/submits.tsv
```

`compare_reltol.py` derives the whole grid's three files once the three
rails' `klt pex` reports are collected into `grid-<rail>/klt-pex.report.json`
and each rail's `fleet-jobs.json` is written with `fleet/fleet_jobs_index.py`.

## Scope

Nothing in the circuit, testbench, requests, tolerance, window or manifest
was changed from the earlier attempts, `release_stability.py` was used
unchanged, and no SPICE ran on this host in this record. The adds are the
collected reports, the two harness changes named above and the fleet
evidence. No grid was run locally, none was adopted as the harness of record,
and nothing is graded: roadmap item 7 stays `unmet`.
