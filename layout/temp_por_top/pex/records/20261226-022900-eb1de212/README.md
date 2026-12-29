# `reltol=1e-4` block PEX ramp grid from the discharged-node start, third submit window -- issue #454 (2026-12-26)

**The grid did not run whole; 7 of its 90 units did, one of them on the
extracted leg.** This record is the third attempt to run the three per-rail
ramp requests of the discharged-node control
([`../20261223-203840-fcec3c14/`](../20261223-203840-fcec3c14/README.md)) on
the batch fleet with `reltol=1e-4` on the testbench's `.options` line and
nothing else changed. The inputs are the first attempt's
([`../20261224-011435-61569929/`](../20261224-011435-61569929/README.md)),
byte for byte, beside the second attempt's four one-corner requests
([`../20261224-072800-b2f711a8/`](../20261224-072800-b2f711a8/README.md)).
Between 02:50 and 04:19 UTC the fleet admitted **7 of the grid's 90 units**
and refused every other launch with `batch_no_capacity`; all 7 completed and
are classified here beside their control rows. **One extracted leg ran: the
`sf/3.630V/-40C` corner, which re-asserts from the discharged start at the
default tolerance, releases and holds at `reltol=1e-4`, with PTAT at 30 ms
inside ground and the rail where the control reads it 3.33 V below ground.**
The other three corners that fail under every start tried so far, the other
44 extracted legs, and the grid's classes at this tolerance are unmeasured.
Roadmap item 7 stays `unmet`; the manifest and the signoff report are not
changed.

What the seven units show, all from the discharged-node start:

- **The fleet ran the tighter testbench.** Each leg's `netlist_sha256` is
  the sha256 of the testbench klt generated for it, which is the committed
  testbench with only the DUT include rewritten and carries `.options
  method=gear trtol=50 reltol=1e-4`. Each worker also reports the digests of
  the deck and DUT it staged (`runner_netlist_closure`): on every measured
  leg they are the committed testbench with its include renamed to the staged
  DUT, and the committed flattened schematic DUT or extraction.
  [`compare_partial.py`](comparison/compare_partial.py) refuses a report
  where any of these is anything else. The copied pre-flight shows
  ngspice-47 reading `reltol = 0.0001` off the same deck.
- **One of the four always-failing corners recovers.** Extracted
  `sf/3.630V/-40C` is `reasserted` under `uic` at the default tolerance
  (release 2.24129 ms, taken back 2.2 ms later, RESETn 2.1 mV at 30 ms,
  PTAT -3.33263 V) and `sustained_release` here: release 2.25015 ms (+0.39 %),
  RESETn 3.14066 V at 30 ms, PTAT +1.24467 V, CTAT 0.771886 V, no V_IL fall
  after the release. Its release is 2.59 % after its schematic leg's, inside
  the 2.01 % to 4.50 % band both controls measured where the release holds.
- **On the schematic leg the release does not move.** All six schematic
  units are `sustained_release` under both tolerances, the release time
  moves by +0.002 % to +0.29 %, and RESETn's end value by at most 20 uV.
- **PTAT at 30 ms does not stay on the schematic leg.** It moves by volts at
  4 of the 6 corners: to -2.09758 V from +1.09943 V at `tt/3.630V/-40C`, to
  36.6 uV from 1.87649 V at `tt/3.630V/125C` (CTAT to 13.3 mV), to 15.1 uV
  from 1.09828 V at `sf/3.630V/-40C`, and to 1.91828 V from 1.41410 V at
  `tt/3.630V/27C`. At `ss/3.630V/-40C` and `tt/3.300V/-40C` it stays within
  0.11 V.
- **A unit at this tolerance takes 41 s to 1209 s on the fleet.** At
  `sf/3.630V/-40C` the extracted leg's job took 807 s against 20 s for the
  same corner and leg in the control, and the schematic leg's 366 s against
  18 s (the other corners are under "Wall time" below). One unit per job was
  the right shape.

Seven units cannot say how the grid behaves, and one tighter setting does
not establish numerical convergence.

| file | what |
|---|---|
| [`pextb-grid/`](pextb-grid/) | the inputs. [`tb-ramp.spice`](pextb-grid/tb-ramp.spice) is the control's testbench with `reltol=1e-4` appended to its `.options` line (`sha256:c0dc93f0...`); the three `request-ramp-<rail>.json` are the control's, byte for byte; the four `request-ramp-<rail>-<corner>.json` are the second attempt's, each its rail's request narrowed to one of the corners that fail under every start tried |
| [`preflight/`](preflight/) | the first attempt's one-corner local pre-flight at `tt/3.300V/27C`, **copied, not re-run**: same pinned build, same inputs, same corner, so the same deck. Its README section there says what it shows |
| [`grid-3p630-sfn40c/klt-pex.report.json`](grid-3p630-sfn40c/klt-pex.report.json) | the `sf/3.630V/-40C` one-corner request, both legs, as `klt pex --attach` wrote it once its submit finished: status `error` (7 delta rows `pass`, the two V_IL fall rows `error` on the schematic side, where RESETn never falls), `unfinished` empty, `backend_failure` null. [`grid-3p630-sfn40c/`](grid-3p630-sfn40c/) also holds its manifest and the requests and testbenches klt generated per leg |
| [`grid-3p630-schematic.klt-sim.report.json`](grid-3p630-schematic.klt-sim.report.json), [`grid-3p300-schematic.klt-sim.report.json`](grid-3p300-schematic.klt-sim.report.json) | the two rails' schematic legs with `klt sim --attach <shard map> --collect-partial` (4 and 1 units read, the other 11 and 14 `lost_shard`). The rails have no `klt pex` report: neither rail's `--submit-only` finished, so their manifests read `complete: false` |
| [`grid-3p630/`](grid-3p630/), [`grid-3p300/`](grid-3p300/) | per leg: the request and the testbench klt generated (`<side>-request.json`, `<side>-dut-testbench.spice`) and the leg's shard map (`<side>.batch-shards.json`) |
| [`comparison/compare_partial.py`](comparison/compare_partial.py) | the harness for a grid the fleet did not admit whole: checks the inputs, the reports and the pre-flight as [`compare_reltol.py`](comparison/compare_reltol.py) does, classifies every leg that ran with `release_stability.py` (#748, unchanged), and lists every other leg `not_run`. Derives [`partial-comparison.tsv`](comparison/partial-comparison.tsv), [`release-stability.tsv`](comparison/release-stability.tsv) and [`summary.json`](comparison/summary.json); `--check` re-derives and byte-compares |
| [`comparison/compare_reltol.py`](comparison/compare_reltol.py) | the first attempt's harness for the whole grid, changed only in how it finds the one-corner reports (`grid-<rail>-<corner>/`, where the installer places them; a committed request with no report is a planned run). It has not been run: the three rails have no `klt pex` report. `--selftest` passes; `--exercise-on-control` shows the derive path runs |
| [`fleet/`](fleet/) | what the fleet did and how it was driven: [`submits.tsv`](fleet/submits.tsv), every attempt that ended on its own with its result (its launch column is cumulative per request, so rows do not add; attempt 5 of `ramp-3p630-sfn40c` was corrected from 1 to 2 from the two job ids in its submit manifest, the scratch directory being gone), and `submit-error-*.json`, the first refusal of each request in full and the `sf/3.630V/-40C` request's last; [`fleet-condition.txt`](fleet/fleet-condition.txt), the inventory about once a minute from 02:53 to 04:40 UTC; [`admission-ledger.tsv`](fleet/admission-ledger.tsv), the ledger at 04:40 UTC; the submit, chain, stop and collect scripts, and the two that build the table and place the collected legs. The submit, chain and collect scripts are as run except that they now take the scratch directory as a parameter; `stop-rail.py` is replaced (see below), and the collect, placing and table scripts have since had their failure handling and counting fixed |

## Inputs: one line changed

`diff` of the testbench against the control's is one line:

```
< .options method=gear trtol=50
> .options method=gear trtol=50 reltol=1e-4
```

The three rail requests are byte-identical to the control's, so `uic`, the
stimulus, the thresholds, the 30 ms window, the nine measurement cards, the
3000 s unit timeout and `keep_artifacts` are the control's. Each one-corner
request is its rail's narrowed in `process` and `temperature_c` alone.
`compare_partial.py` refuses a testbench that differs in any other line, a
rail request that differs in any field, and a one-corner request that is not
its rail's so narrowed. Every extraction of this run (the three rails and
the `sf/3.630V/-40C` request) produced the control's committed netlist
(`sha256:bd495bf5...`,
[`../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice`](../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice)),
as read from each submit's `-o`, and the one-corner report's own
`extraction.netlist_sha256` and `provenance.input.content_hash`
(`sha256:ca234a2c...`, the committed stream) are the control's.

## The fleet: 7 of 90 units admitted in 89 minutes, every launch contested

Client klt `0.10.1.dev489+gae519b7923a1` (`ae519b7923a1`, the
`layout/pdk.json` pin, via `uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7"`),
KLayout 0.30.14, `--pdk-root ~/.ciel` (open_pdks `f6eeac7dad08...`), `--deck
sky130 --pdk sky130A --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
--rename-declared-pins --flatten-schematic`,
`--backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only`,
one unit per job. On the fleet: runner klt `0.10.0`
(`runner_compatibility: match` on every job), ngspice 47, PDK stamp
`open_pdks f6eeac7...`, Spot `m6i.4xlarge`, AMI `ami-001472b34c8e75632`.

Every refusal has the same shape; the `sf/3.630V/-40C` request's last, at
04:08:46 UTC
([`fleet/submit-error-3p630-sfn40c-attempt4.json`](fleet/submit-error-3p630-sfn40c-attempt4.json)):

```
96 vCPU already running + 96 vCPU in flight (launches admitted but not yet
in the inventory, 2am#9936) + 64 vCPU of it under 2 durable request(s) of
finished job(s) -- diagnostic only, still counted (2am#10251) + 320 vCPU
held by 10 other launch(es) with unconfirmed admission, counted here
(2am#10327) + 1 instance(s) of up to 32 vCPU exceeds BATCH_MAX_VCPU=224, and
only 0 type(s) fit the -288 vCPU left (floor 2) -- the spot quota is shared
with ci-spot (batch-fleet.md §vCPU budget) (capacity wait budget of 600s
exhausted after 6 launch attempt(s))
```

Across the 12 refusals the provisioner named 32 to 128 vCPU already running
and 96 to 192 vCPU in flight; all 12 name 64 vCPU under two durable
requests of finished jobs, 7 also name 1 to 10 other launches with unconfirmed
admission holding 32 to 320 vCPU, and the vCPU left for a launch was -288 to
0, never positive. Each refusal came after 5 or 6 launch attempts across its
600 s budget. The inventory itself
([`fleet/fleet-condition.txt`](fleet/fleet-condition.txt), 69 reads) stood at
2 to 8 instances, 32 to 128 vCPU, against a 224 vCPU budget. The 7
admissions came in the moments between other submitters' bursts: two in the
first four minutes, four more by 03:41 while the inventory stood at 3 to 6
instances, and the seventh, the `sf/3.630V/-40C` extracted leg, at 04:19:29
after 55 minutes of waiting, when a read-only dry run at 03:50:56 UTC had
counted 8 other launches holding 256 vCPU against 112 vCPU running.

| Request | Attempts (UTC) | Result |
|---|---|---|
| `ramp-3p630` | 6: 02:49:18, 03:03:56, 03:15:46, 03:21:18, 03:24:14, 03:37:39 | 4 units launched, all schematic (`tt/3.630V/-40C`, `tt/3.630V/27C`, `tt/3.630V/125C`, `ss/3.630V/-40C`); `batch_no_capacity` at the 3 attempts that ended on their own |
| `ramp-3p300` | 2: 02:53:45, 03:04:39 | 1 unit launched (`tt/3.300V/-40C`, schematic); `batch_no_capacity` at the attempt that ended on its own |
| `ramp-2p970` | 2: 02:54:10, 03:05:10 | 0 units; `batch_no_capacity` at the attempt that ended on its own |
| `ramp-3p630-sfn40c` | 5: 03:21:10, 03:34:58, 03:45:57, 03:56:57, 04:09:04 | **both units launched**: schematic `klt-sim-af3d4dca8ec8` at 03:24:25, extracted `klt-sim-a9a51db71dde` at 04:19:29; `batch_no_capacity` at the first 4 attempts, the 5th `submitted` |
| `ramp-3p630-sf125c` | 3: 04:00:52, 04:12:16, 04:23:39 | 0 units; `batch_no_capacity` at all 3, the refusals naming 32 to 80 vCPU running and 160 to 192 vCPU in flight; stopped at its 04:30 UTC deadline before a fourth attempt |
| `ramp-3p300-fsn40c`, `ramp-2p970-sfn40c` | none | not reached: queued behind `ramp-3p630-sf125c` |

**How the window was run, and what was undone.** The three rails were
first submitted side by side at 02:49 to 02:54. By 02:53:16 two units had
been admitted, both of the 3.630 V rail, and each refusal counted the other
two clients' deciding launches against the first (the second attempt's record
saw the same), so the 3.300 V and 2.970 V clients were stopped and the 3.630 V
rail was left alone; the one 3.300 V unit launched at 03:07:22. At
03:19 the rail client was stopped too and the four one-corner requests were
started instead, one client at a time, so that the few admissions the fleet
would give would fall on the corners that fail under every start tried; the
rail client was resumed once, from 03:21 to 03:41, and a second one-corner
client ran from 04:00. Each stop was aimed between a client's launch
attempts, while its shard read `submitted`
(the script used checked the shard map and the process list, then signalled
the client. That check is not atomic with the signal, so it did not rule out
cutting a launch that started in between; the archived rail shard maps show no
shard left `launching`, and one-corner legs keep no shard map to show it.
[`fleet/stop-rail.py`](fleet/stop-rail.py) as committed is the replacement
for re-runs: it writes a `STOP` file the runners read between attempts). Every
re-run resumed its request without a second job for a recorded shard. The five
attempts without an `exit` line in their timelines (the 3.630 V rail's
third, fourth and sixth, the 3.300 V and 2.970 V rails' second) were stopped
this way and are not in [`fleet/submits.tsv`](fleet/submits.tsv), which
lists attempts that ended on their own. An unsharded leg keeps no shard map,
so each re-run of a one-corner request uploaded its legs again under new job
ids: the `sf/3.630V/-40C` extracted leg was uploaded five times and
launched on the fifth, `klt-sim-a9a51db71dde`; the other four uploads were
refused and never launched. Nothing ran locally in
place of the fleet, and no tolerance, window or request was changed to
finish anything.

**The ledger as read**, at 03:42 and 04:40 UTC
([`fleet/admission-ledger.tsv`](fleet/admission-ledger.tsv)): three durable
`request-` holds from 2026-12-25 (`klt-sim-462908d2e9bc`, `simlong`, 02:06;
`klt-sim-6fae6101b8f5`, `cmos5l`, 13:23; `klt-sim-afdb52ff84a3`, `sim`,
21:51) and one written minutes before the read (`klt-sim-4150cd041657`,
04:39), none this run's, beside the minute's dated holds, 15 at the read and
up to 13 at the 03:51 burst, from other submitters' deciding launches. The provisioner counted two of the
durable ones, 64 vCPU, at every refusal that names them: 160 of the fleet's
224 vCPU were free for everything running and every launch deciding. This run
only read the ledger and the inventory (`klt sim --list-jobs`, `s3api
list-objects-v2`, and `launch` dry runs with no `--apply`); nothing was
written or released by it. The earlier blockers named in the second
attempt's record are closed (2AMLogic/2am#10172, 2AMLogic/2am#10101,
2AMLogic/2am#10289). The refusal messages cite 2AMLogic/2am#10251
(finished jobs' durable requests still counted) and 2AMLogic/2am#10327
(unconfirmed admissions counted). As of 2026-12-26 05:38 UTC both are closed,
as is 2AMLogic/2am#10334 (whether admission under-uses free vCPU; closed
05:23 UTC). No launch was attempted after those closures, so whether the
fleet now admits this grid is not known.

## Result: one extracted corner recovers, six schematic releases do not move

`uic` start, `reltol=1e-4` beside the control's default. Release is
`t_release_v_ih`; PTAT and CTAT are at 30 ms; the control row is the same
corner's leg in the `uic` grid at the default tolerance.

**The extracted leg.** One unit ran.

| Corner | Fleet job | Job wall, s | `uic` class | `reltol=1e-4` class | Change | `uic` release, ms | `reltol` release, ms | `uic` first / last V_IL fall, ms | `reltol` first / last V_IL fall, ms | `uic` RESETn at 30 ms | `reltol` RESETn at 30 ms | `uic` PTAT, V | `reltol` PTAT, V | `uic` CTAT, V | `reltol` CTAT, V |
|---|---|---:|---|---|---|---:|---:|---|---|---:|---:|---:|---:|---:|---:|---:|
| `sf/3.630V/-40C` | `klt-sim-a9a51db71dde` | 807 | `reasserted` | **`sustained_release`** | `recovered` | 2.24129 | 2.25015 | 4.44742 / 4.44742 | 2.25010 / 2.25010 | 2.1 mV | 3.14066 | -3.33263 | +1.24467 | 0.00245024 | 0.771886 |

Under `uic` at the default tolerance this corner's RESETn rises through
V_IH at 2.24129 ms, peaks, and falls through V_IL at 4.44742 ms, ending at
2.1 mV with PTAT on the negative branch. At `reltol=1e-4` it rises through
V_IH at 2.25015 ms, 0.39 % later, and never falls after: the one V_IL fall
is 50 ns *before* the release, a dip on the way up, and RESETn ends at
3.14066 V with PTAT at +1.24467 V and CTAT at 0.771886 V. The leg carries no
diagnostic. It completed in 807 s, inside the 3000 s unit timeout.

**The schematic leg.** Six units ran.

| Corner | Report | Fleet job | Job wall, s | `uic` release, ms | `reltol=1e-4` release, ms | Change | `uic` RESETn at 30 ms | `reltol` RESETn at 30 ms | `uic` PTAT, V | `reltol` PTAT, V | `uic` CTAT, V | `reltol` CTAT, V |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `tt/3.300V/-40C` | `3p300-schematic` | `klt-sim-1870f15b2b66` | 742 | 2.75482 | 2.75527 | +0.016 % | 2.96978 | 2.96979 | +1.09937 | +0.98813 | +0.78247 | +0.72309 |
| `tt/3.630V/-40C` | `3p630-schematic` | `klt-sim-6cf2aa7a8606` | 41 | 3.00501 | 3.00508 | +0.002 % | 3.26389 | 3.26389 | +1.09943 | -2.09758 | +0.78247 | +0.52928 |
| `tt/3.630V/27C` | `3p630-schematic` | `klt-sim-881444640152` | 1209 | 2.94820 | 2.95654 | +0.283 % | 3.31497 | 3.31499 | +1.41410 | +1.91828 | +0.65826 | +0.69046 |
| `tt/3.630V/125C` | `3p630-schematic` | `klt-sim-7895b6f47447` | 649 | 2.97905 | 2.98775 | +0.292 % | 3.36603 | 3.36603 | +1.87649 | +0.00004 | +0.46613 | +0.01334 |
| `ss/3.630V/-40C` | `3p630-schematic` | `klt-sim-becbd92dae85` | 74 | 3.17794 | 3.18381 | +0.185 % | 3.26137 | 3.26137 | +1.09965 | +1.09965 | +0.78289 | +0.78289 |
| `sf/3.630V/-40C` | `3p630-sfn40c` (schematic leg) | `klt-sim-af3d4dca8ec8` | 366 | 2.19139 | 2.19346 | +0.094 % | 3.23267 | 3.23267 | +1.09828 | +0.00002 | +0.78021 | +0.52816 |

| Class (`release_stability.py`) | Extracted, legs that ran | Schematic, legs that ran | Control `uic`, same legs | Control `uic`, all 45 |
|---|---:|---:|---:|---:|
| `sustained_release` | **1** | **6** | 0 extracted, 6 schematic | 28 extracted, 45 schematic |
| `reasserted` | 0 | 0 | 1 extracted | 6 |
| `no_release`, `incomplete` | 0 | 0 | 0 | 11 |

**Legs that did not complete: none of the seven.** Every unit ended `done`
with exit 0, `engine_killed_by_signal` null, inside the 3000 s unit timeout,
and carries no `timestep_too_small`, `singular_matrix`, `nonconvergence` or
`analysis_aborted` code. The other 83 legs of the grid are `not_run`: 80
were never uploaded (their leg's submit was not reached) and 3 were uploaded
and never launched, under 5 job ids (`klt-sim-9046f546c287`,
`klt-sim-5d3ee898ca14` and `klt-sim-65b0a4fea852`, the `sf/3.630V/125C`
schematic leg's three; `klt-sim-b9f419ee7541` and `klt-sim-2bd4f72eab4b`,
the 2.970 V rail's first and the 3.300 V rail's second schematic shard). The
`sf/3.630V/-40C` extracted leg also had four refused uploads before the one
that ran; it is a measured leg, not one of the 83. The legs are listed in
[`comparison/summary.json`](comparison/summary.json) under `not_run_by_leg`
and in the Reproduce section. A `not_run` leg is not a result and is
classified nothing.

- **Where the release holds, it is the control's release.** The largest
  move on the schematic leg is +0.292 % (`tt/3.630V/125C`); the control's
  own schematic leg moved by up to 0.55 % between its starts. The recovered
  extracted release moves by +0.39 % and sits 2.59 % after its schematic
  leg's.
- **PTAT's 30 ms end value is sensitive to the tolerance.** The control
  reads it from -3.3475 V to +15.028 V at 30 ms on the extracted leg,
  outside ground and the rail at 12 of 45 corners, and from -2.097 V to
  +4.705 V on the schematic leg, outside at 3. At the tighter tolerance the
  one extracted leg reads it inside ground and the rail where the control
  reads it 3.33 V below, while two of the six schematic legs read 36.6 uV
  and 15.1 uV where the control reads 1.87649 V and 1.09828 V, and one reads
  2.10 V below ground where the control reads 1.09943 V above. `ss/3.630V/-40C`
  and `tt/3.300V/-40C` keep it to within 0.11 V.
- **Wall time follows the corner, not the class.** 41 s at `tt/3.630V/-40C`
  and 1209 s at `tt/3.630V/27C` for the same leg of the same rail, each
  ending `sustained_release`. Against the same corner and leg of the control,
  whose 3.630 V rail ran one job per unit: schematic `tt/3.630V/-40C` 26 s to
  41 s, `tt/3.630V/27C` 17 s to 1209 s, `tt/3.630V/125C` 17 s to 649 s,
  `ss/3.630V/-40C` 18 s to 74 s, `sf/3.630V/-40C` 18 s to 366 s; extracted
  `sf/3.630V/-40C` 20 s to 807 s. `tt/3.300V/-40C` (742 s) has no per-corner
  control time: the control ran that leg as one 15-unit job of 23 s. The transient at `reltol=1e-4` kept a
  peak RSS of 3.65 GB at `tt/3.630V/27C`, against 269 MB at `tt/3.630V/-40C`.

## What this establishes

1. **The fleet admits this grid one unit at a time, when it admits it.** 7
   of 90 units in 89 minutes, against 30 in 24 minutes for the control on
   2026-12-23 at 21:10 UTC. Two durable holds of finished jobs (64 vCPU)
   are counted in all 12 refusals; other submitters' deciding launches (up to
   320 vCPU) are also counted in the 7 that name them. The refusals are the
   fleet's, not the grid's.
2. **One of the four corners that fail under every start tried releases and
   holds at `reltol=1e-4`.** Extracted `sf/3.630V/-40C` goes from
   `reasserted` to `sustained_release`, with PTAT at 30 ms inside ground and
   the rail. Its failure at the default tolerance depends on the solver's
   accuracy, not only on the circuit or the extraction.
3. **On the schematic leg the release class and time do not depend on
   `reltol` at these six corners.** 6 of 6 `sustained_release` under both
   tolerances, within 0.3 %.
4. **On the schematic leg PTAT and CTAT at 30 ms do.** Volts at 4 of 6
   corners, two of them to a few tens of microvolts.
5. **The grid's question is still open.** One extracted leg of 45 ran; which
   other classes change, how the other three always-failing corners behave,
   and whether extracted PTAT stays inside ground and the rail across the
   grid are unmeasured.

## What stays open

- **The other 44 extracted legs**, and the other three corners that fail
  under every start tried: `sf/2.970V/-40C`, `fs/3.300V/-40C` and
  `sf/3.630V/125C`. Their one-corner requests are committed here unchanged
  and have not run.
- **Whether the recovery is convergence.** One tighter setting is one
  point; whether `sf/3.630V/-40C` stays released at `reltol=1e-5`, or
  whether the default tolerance's re-assertion is the artifact, is not
  measured. The issue rules further tolerance steps out of this increment.
- **Whether the schematic leg is unchanged at 45 of 45.** Six corners say
  its class is; they cannot say the grid's is.
- **What the 30 ms PTAT value means.** It reads 1.9 V at the default
  tolerance and 37 uV at the tighter one on the same netlist, bench and
  start. Whether the sensor output has not settled by 30 ms, or the two
  trajectories leave the ramp on different operating points, is not measured
  here; a record that measures it would compare PTAT over the window, not at
  its end.
- **Whether the fleet now admits a 90-launch submit.** The inputs are
  unchanged and ready. 2AMLogic/2am#10251, #10327 and #10334 were all closed
  as of 2026-12-26 05:38 UTC; no launch has been attempted since.

## Disclosure

- **`body_bias.status`: `biased`** in the one `klt pex` report: 0 unbiased
  devices, 0 unbiased nets, 0 unbiased PMOS body nets.
- **`extraction.model`**, the report's lumped-RC text, is the control's word
  for word: net-to-ground capacitance from each net's own area and perimeter
  plus net-to-net capacitance for vertical-overlap coupling; lateral coupling
  only for a pair naming a declared `--critical-net` (none declared), and no
  fringe shielding; one lumped series resistance per net as a star over its
  terminals; quasi-static. `extraction.parasitic_integrity`: 0 open nets, 0
  island components, 0 orphan nodes, 0 suspicious resistors, 0 short
  candidates, 0 capacitance mismatches over 71 nets; 154 devices.
- **`model_mismatch` is `count_only`:** both legs instantiate
  `sky130_fd_pr__nfet_g5v0d10v5` x61, `..._pfet_g5v0d10v5` x53 and
  `..._nfet_05v0_nvt` x1; no `01v8` model on either side.
- **The rail legs have no `klt pex` report**, so there is no `body_bias` or
  `extraction` block for them; their submits' extractions produced the
  control's netlist, `sha256:bd495bf5...`, and the one report's is the
  control's model text.
- **Client against pin.** Every submit and every collection used the pinned
  build: each report's `provenance.klt_git_commit` is `ae519b7923a1`, and
  `compare_partial.py` refuses a report whose collector is anything else.
  One collection pass was made with the host's `klt` (`0.10.11.dev1015`) by
  mistake, because `timeout` ran the command from `PATH` and not the pinned
  shell function; the harness refused those reports on this check and they
  were replaced. No committed file was produced by the host build.
- **Fleet against client.** Every job ran runner klt `0.10.0`
  (`runner_compatibility: match`), ngspice 47, PDK stamp `open_pdks
  f6eeac7...`, AMI `ami-001472b34c8e75632`: the image the control ran on.
  The rail leg reports' top-level `runner_compatibility` reads `unknown`
  because a partial collection merges no whole job; their per-job records
  read `match`.
- **The pre-flight is a copy.** The 12 files under `preflight/` are the
  first attempt's, byte for byte. They were not produced by this run.
- **The one-corner requests are the second attempt's addition** to the
  issue's three rails, accepted by `compare_reltol.py` as `SUPPLEMENTARY`.
  Their result is the corner's own; there is no rail leg beside them to
  repeat it, and the `sf/3.630V/-40C` schematic leg is the same unit run
  once (`klt-sim-af3d4dca8ec8`, collected both ways, byte-equal cards).
- **Job shape differs from the control's.** The control ran the
  2.970 V and 3.300 V rails as one 15-unit job per leg (3.630 V one per unit); this run, one unit
  per job throughout. Where a unit runs does not change what it runs.
- **Nothing here is graded.** A `not_run` leg is not a failing one, and a
  `pass` means the card produced a value; the requests declare no tolerance.

## Not committed

The per-corner decks and `ngspice.log` files (`options.keep_artifacts`
collected them into the scratch directory), the batch receipts of the rails'
launched shards, the raw ledger listing (about 1 500 keys), the run
directories of the submits (the flattened schematic DUT and extracted copies
each produced, all byte-identical to the committed ones), the stdout of
every attempt (empty) and the stderr and envelopes of every attempt after
the first of each request (they differ from the first in their figures only;
every attempt's full message is in `fleet/submits.tsv`) stayed in the run's
scratch directory. The fleet job ids of this record are in
[`comparison/summary.json`](comparison/summary.json) under `fleet` and
`fleet_sim` and in the Reproduce section.

## Reproduce

From the repository root, with the pinned build and `~/.ciel`. The inputs
are the first attempt's and the second attempt's; a re-run submits into a
fresh `--outdir`, as the `mktemp -d` does:

```bash
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt "$@"; }
record=layout/temp_por_top/pex/records/20261226-022900-eb1de212
scratch=$(mktemp -d)
common=(--deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel"
        --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
        --rename-declared-pins --flatten-schematic --format json)

# one unit per job; one client at a time, since a deciding launch counts the others' holds
for name in ramp-3p630 ramp-3p300 ramp-2p970 ramp-3p630-sfn40c; do
  klt pex layout/temp_por_top/temp_por_top.gds "$record/pextb-grid/request-$name.json" "${common[@]}" \
    --backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only \
    -o "$scratch/$name.pex.spice" --outdir "$scratch/$name" --envelope-out "$scratch/$name.submit.json"
done
# a request whose submit finished is collected whole
klt pex --attach "$scratch/ramp-3p630-sfn40c/pex-submit.json" --format json
```

The input checks, which `compare_partial.py` also enforces:

```bash
control=layout/temp_por_top/pex/records/20261223-203840-fcec3c14
diff "$control/pextb-grid/tb-ramp.spice" "$record/pextb-grid/tb-ramp.spice"   # one line: reltol=1e-4
for rail in 2p970 3p300 3p630; do
  cmp "$control/pextb-grid/request-ramp-$rail.json" "$record/pextb-grid/request-ramp-$rail.json"   # identical
done
sha256sum layout/temp_por_top/pex/records/20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice   # bd495bf5...
```

A rail whose submit does not finish has no `klt pex` report; its legs are
collected one by one, and what did not run reads `lost_shard`
([`fleet/collect-legs.sh`](fleet/collect-legs.sh) does both, then
[`fleet/install-collected.py`](fleet/install-collected.py) places the files
as the harness reads them). A launched leg left without a usable report makes
the first exit 1 and the second place nothing and name the job. The second
also replaces nothing until the harness accepts the collection on a copy of
the record's reports, and refuses a retry that drops a leg already there or
reads a measured one differently. A complete
collection retires the leg reports placed earlier for its request, and its
manifest's job ids must match the ones each side of the report ran as;
[`fleet/test_collect.py`](fleet/test_collect.py) replays both scripts on the
archived files with a stand-in for the fleet client:

```bash
for leg in schematic extracted; do
  klt sim "$scratch/ramp-3p630/00-request-ramp-3p630.$leg-request.json" --backend batch \
    --hosts 15 --max-units-per-job 1 \
    --attach "$scratch/ramp-3p630/00-request-ramp-3p630/$leg/batch-shards.json" --collect-partial --format json
done
```

The harness needs no fleet access and no SPICE:

```bash
cd layout/temp_por_top/pex/records/20261226-022900-eb1de212
python3 -I comparison/compare_partial.py --check              # re-derive and byte-compare
python3 -I comparison/compare_partial.py --selftest
python3 -I comparison/compare_partial.py --exercise-on-control   # the derive path on the control's report; not evidence
python3 -I ../../release_stability.py --check comparison/release-stability.tsv \
  grid-3p630-sfn40c/klt-pex.report.json \
  schematic=grid-3p300-schematic.klt-sim.report.json schematic=grid-3p630-schematic.klt-sim.report.json
python3 -I comparison/compare_reltol.py --selftest             # the whole-grid harness, for the re-run
python3 -I fleet/test_collect.py                               # collection replay, success and failed attach
python3 -I fleet/build_submits.py <scratch> .                  # fleet/submits.tsv
```

`compare_reltol.py` derives the whole grid's three files once the three
rails' `klt pex` reports are collected into `grid-<rail>/klt-pex.report.json`
and whichever one-corner reports were collected are in
`grid-<rail>-<corner>/`, as `fleet/install-collected.py` places them.

Fleet jobs of this record that produced none of the committed reports, all
uploaded, refused and never launched, nine in all. Four are earlier uploads of
the `sf/3.630V/-40C` extracted leg, which ran on its fifth:
`klt-sim-864f22cf5c72`, `klt-sim-98196696e6d8`, `klt-sim-5eb5843580cf` and
`klt-sim-83c3f897c41b` (03:24 to 04:09 UTC). Five belong to three legs that did
not run: `klt-sim-9046f546c287`, `klt-sim-5d3ee898ca14` and
`klt-sim-65b0a4fea852` (the `sf/3.630V/125C` schematic leg's three, 04:01 to
04:24), `klt-sim-b9f419ee7541` (the 2.970 V rail's first schematic shard,
02:54) and `klt-sim-2bd4f72eab4b` (the 3.300 V rail's second schematic shard,
03:05). The other 80 of the grid's 90 units were never uploaded.

## Scope

Nothing in the circuit, testbench, requests, tolerance, window or manifest
was changed from the first two attempts, `release_stability.py` was used
unchanged, and no SPICE ran on this host in this record. The adds are the
collected reports, `compare_partial.py` and the fleet evidence. No grid was
run locally, none was adopted as the harness of record, and nothing is
graded: roadmap item 7 stays `unmet`.
