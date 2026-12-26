# `reltol=1e-4` block PEX ramp grid from the discharged-node start, fifth submit window -- issue #454 (2026-12-26)

**The grid did not run whole. Of its 90 units the fleet admitted 4 in
92 minutes, all schematic legs, and none of them changes class: each releases
and holds at `reltol=1e-4` within 0.34 % of the control's release while PTAT
at 30 ms moves at all four.** This record is the fifth
attempt to run the three per-rail ramp requests of the discharged-node
control ([`../20261223-203840-fcec3c14/`](../20261223-203840-fcec3c14/README.md))
on the batch fleet with `reltol=1e-4` on the testbench's `.options` line and
nothing else changed. The testbench and the three rail requests are the fourth
attempt's ([`../20261226-085533-bdb01a69/`](../20261226-085533-bdb01a69/README.md)),
byte for byte. The rails were submitted first and the fleet admitted three of
their units, all schematic shards of `tt` corners; the rails were then stopped
at their next attempt boundary, and thirteen one-corner requests were
submitted for the thirteen corners whose control class on the extracted leg is
not `sustained_release` and which had no fleet result at this tolerance (the
four always-failing corners ran in the third and fourth windows). Of those,
one schematic leg was admitted, of `sf/3.630V/27C`; its extracted leg, the
unit this window wanted, was refused at every launch. **No extracted leg ran
in this window, so the class of every one of the 45 extracted corners is
unmeasured here, and the fourth window's reading of the four always-failing
corners stands unchanged.** Roadmap item 7 stays `unmet`; the manifest and the
signoff report are not changed.

What the units show, all from the discharged-node start:

- **The fleet ran the tighter testbench.** Each leg's `netlist_sha256` is the
  sha256 of the testbench klt generated for it, which is the committed
  testbench with only the DUT include rewritten and carries `.options
  method=gear trtol=50 reltol=1e-4`. Each worker reports the digests of the
  deck and DUT it staged (`runner_netlist_closure`): on every measured leg
  they are the committed testbench with its include renamed to the staged DUT,
  and the committed flattened schematic DUT or extraction. The copied
  pre-flight shows ngspice-47 reading `reltol = 0.0001` off the same deck.
- **On the schematic leg the release does not move.** All four units are
  `sustained_release` under both tolerances; the release time moves by -0.16 %
  to -0.34 % at the two 2.970 V `tt` corners and by +0.016 % and +0.30 % at
  `tt/3.300V/-40C` and `sf/3.630V/27C`, and RESETn's end value by at most
  10 uV. With the third and fourth windows' ten units at nine corners, that
  is 14 schematic units at 12 corners, all unchanged in class, within 0.34 %.
- **One unit is a fleet repeat of a third-window unit.** Schematic
  `tt/3.300V/-40C` reads release 2.75527 ms, RESETn 2.96979 V, PTAT
  0.988131 V and CTAT 0.723092 V at 30 ms, the values the third window
  recorded for the same unit, in 747 s against 742 s. So this corner's PTAT
  reading at the tighter tolerance, 0.111 V below the control's, is
  reproducible across two fleet runs.
- **PTAT's 30 ms end value does not stay on the schematic leg.** At the two
  2.970 V `tt` corners it falls from 1.09931 V and 1.41393 V to 13 uV and
  14 uV; at `sf/3.630V/27C` from 1.41308 V to -2.02422 V, below ground; at
  `tt/3.300V/-40C` by 0.111 V, to 0.988131 V. CTAT's change is 0.059 V to
  0.326 V in magnitude.
- **A schematic unit at this tolerance took 245 s to 1069 s on the fleet**,
  against 19 s for the same corner's own unit at `sf/3.630V/27C` in the
  control and 21 s to 23 s for each of the control's whole 2.970 V and 3.300 V
  schematic legs. Two of the four exceed 600 s; none reached the 3000 s unit
  timeout.

Four units cannot say how the grid behaves, and one tighter setting does
not establish numerical convergence.

| file | what |
|---|---|
| [`pextb-grid/`](pextb-grid/) | the inputs: [`tb-ramp.spice`](pextb-grid/tb-ramp.spice) is the control's testbench with `reltol=1e-4` appended to its `.options` line (`sha256:c0dc93f0...`); the three `request-ramp-<rail>.json` are the control's, byte for byte the fourth window's; the thirteen `request-ramp-<rail>-<corner>.json` are new, each its rail's request narrowed in `process` and `temperature_c` alone |
| [`preflight/`](preflight/) | the first attempt's one-corner local pre-flight at `tt/3.300V/27C`, **copied, not re-run**: same pinned build, same inputs, same corner, so the same deck |
| [`grid-2p970/`](grid-2p970/), [`grid-2p970-schematic.klt-sim.report.json`](grid-2p970-schematic.klt-sim.report.json), [`grid-3p300/`](grid-3p300/), [`grid-3p300-schematic.klt-sim.report.json`](grid-3p300-schematic.klt-sim.report.json) | the 2.970 V and 3.300 V rails' schematic legs as `klt sim --attach <shard map> --collect-partial` read them (2 and 1 unit read, the other 13 and 14 `lost_shard`), with each leg's request, generated testbench and shard map. Neither rail has a `klt pex` report: its submit did not finish, so no manifest was written. The 3.630 V rail launched no unit and has no report |
| [`grid-3p630-sf27c/`](grid-3p630-sf27c/), [`grid-3p630-sf27c-schematic.klt-sim.report.json`](grid-3p630-sf27c-schematic.klt-sim.report.json) | the `sf/3.630V/27C` one-corner request's schematic leg as `klt sim --attach <job id>` read it, with the leg's request, generated testbench, launch receipt and the request's incomplete submit manifest. The extracted leg was never launched, so the request has no `klt pex` report. The other twelve one-corner requests launched no unit and have no report |
| [`comparison/compare_partial.py`](comparison/compare_partial.py) | the harness for a grid the fleet did not admit whole, the fourth window's, changed in two places: its one-corner requests are the thirteen this record commits (through `compare_reltol.SUPPLEMENTARY`), and a report's `request.path` may name this record's `pextb-grid/` or the fourth window's, the record the inputs were copied from (the request's content is still checked against this record's committed file by sha256). Checks the inputs, the reports and the launch evidence, classifies every leg that ran with `release_stability.py` (#748, unchanged), and lists every other leg `not_run`. Derives [`partial-comparison.tsv`](comparison/partial-comparison.tsv), [`release-stability.tsv`](comparison/release-stability.tsv) and [`summary.json`](comparison/summary.json); `--check` re-derives and byte-compares |
| [`comparison/compare_reltol.py`](comparison/compare_reltol.py) | the whole-grid harness, changed from the fourth window's in its `SUPPLEMENTARY` table (the thirteen one-corner requests) and its input-origin record. It has not been run on a whole grid: no rail has a `klt pex` report. `--selftest` and `--exercise-on-control` pass |
| [`fleet/`](fleet/) | what the fleet did and how it was driven: [`submits.tsv`](fleet/submits.tsv), every attempt that ended on its own with its result; `submit-error-*.json`, the first refusal of each request in full; [`fleet-condition.txt`](fleet/fleet-condition.txt), the inventory about once a minute; and the submit, stop, collect, place and index scripts. [`fleet/merge_scratch.py`](fleet/merge_scratch.py) folds the rails' scratch directory into the chains'; [`fleet/fleet_jobs_index.py`](fleet/fleet_jobs_index.py) writes each rail's `fleet-jobs.json`; [`fleet/status.py`](fleet/status.py) prints one line per unit of the scratch directory |

## Inputs: the testbench and rails unchanged, thirteen one-corner requests added

`diff` of the testbench against the control's is one line:

```
< .options method=gear trtol=50
> .options method=gear trtol=50 reltol=1e-4
```

The three rail requests are byte-identical to the control's, so `uic`, the
stimulus, the thresholds, the 30 ms window, the nine measurement cards, the
3000 s unit timeout and `keep_artifacts` are the control's. Each one-corner
request is its rail's narrowed in `process` and `temperature_c` alone; the
harness checks every one of the thirteen against its rail, whether or not it
ran. The thirteen corners, by rail:

| Rail | Corners | Control class on the extracted leg |
|---|---|---|
| 2.970 V | `ff/-40C`, `ff/27C`, `ss/-40C`, `tt/125C` | `no_release` x3, `reasserted` (`tt/125C`) |
| 3.300 V | `ff/-40C`, `ff/27C`, `sf/-40C`, `ss/125C` | `no_release` x2, `reasserted` x2 |
| 3.630 V | `ff/-40C`, `ss/-40C`, `sf/27C`, `tt/-40C`, `tt/125C` | `no_release` x3, `reasserted` x2 |

Every extraction of this run (the three rails' submits and the one-corner
submits that reached it) produced the control's committed netlist
(`sha256:bd495bf5...`,
[`../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice`](../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice)),
and each one-corner report's own `extraction.netlist_sha256` and
`provenance.input.content_hash` (`sha256:ca234a2c...`, the committed stream)
are the control's.

## The fleet: 4 of 90 units admitted in 92 minutes

Client klt `0.10.1.dev489+gae519b7923a1` (`ae519b7923a1`, the
`layout/pdk.json` pin, via `uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7"`),
KLayout 0.30.14, `--pdk-root ~/.ciel` (open_pdks `f6eeac7dad08...`), `--deck
sky130 --pdk sky130A --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
--rename-declared-pins --flatten-schematic`,
`--backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only`,
one unit per job. On the fleet: runner klt `0.10.0`
(`runner_compatibility: match` on every job), ngspice 47, PDK stamp
`open_pdks f6eeac7...`, Spot `m6i.4xlarge`, AMI `ami-001472b34c8e75632`.

Every refusal has the shape the earlier windows recorded. The
`sf/3.630V/27C` request's first, at 17:54:36 UTC
([`fleet/submit-error-3p630-sf27c-attempt1.json`](fleet/submit-error-3p630-sf27c-attempt1.json)):

```
96 vCPU already running + 128 vCPU in flight (launches admitted but not yet
in the inventory, 2am#9936) + 64 vCPU of it under 2 durable request(s) of
finished job(s) — diagnostic only, still counted (2am#10251) + 128 vCPU held
by 4 other launch(es) with unconfirmed admission, counted here (2am#10327) +
1 instance(s) of up to 32 vCPU exceeds BATCH_MAX_VCPU=224, and only 0 type(s)
fit the -128 vCPU left (floor 2) — the spot quota is shared with ci-spot
(batch-fleet.md §vCPU budget) (capacity wait budget of 600s exhausted after 6
launch attempt(s))
```

Across the 26 refusals the provisioner named 48 to 96 vCPU already running
and 128 to 192 vCPU in flight; all 26 name the 64 vCPU under two durable
requests of finished jobs, 20 also name 32 to 192 vCPU held by 1 to 6 other
launches with unconfirmed admission, and the vCPU left for a launch was -192
to 0, never positive. Five were refused with exactly 0 vCPU left. Each
refusal came after 5 or 6 launch attempts across its 600 s budget. The
inventory itself ([`fleet/fleet-condition.txt`](fleet/fleet-condition.txt),
71 reads) stood at 3 to 6 instances, 48 to 96 vCPU, against a 224 vCPU
budget, and its headroom was positive in one read of 70. The refusals cite
2AMLogic/2am#10251 and 2AMLogic/2am#10327, closed since 2026-12-26 05:38 UTC,
as the third and fourth windows' did; the holds they describe outlived them.
The "other launches with unconfirmed admission" a refusal names are in part
this run's own: from 17:43 four chains decided at once, each of their waiting
launches holding 32 vCPU against the others. This host's IAM user is not
authorised to list the admission ledger, so the inventory's own
`vcpus_reserved` and `reservation_count` are recorded instead.

| Request | Attempts (UTC) | Result |
|---|---|---|
| `ramp-3p630` | 2: 17:28:15, 17:39:54 | `batch_no_capacity` at both; no unit launched |
| `ramp-3p300` | 1: 17:28:17 | 1 unit launched (`tt/3.300V/-40C`, schematic, 17:35:03); `batch_no_capacity` |
| `ramp-2p970` | 2: 17:28:19, 17:39:46 | 2 units launched (`tt/2.970V/-40C`, schematic, 17:41:38; `tt/2.970V/27C`, schematic, 17:53:16); `batch_no_capacity` at both |
| `ramp-3p630-sf27c` | 6: 17:43:34, 17:54:49, 18:05:37, 18:24:07, 18:38:47, 18:49:29 | 1 unit launched (schematic, 18:13:24); the extracted leg refused at every launch; `batch_no_capacity` at all 6 |
| `ramp-3p300-sfn40c` | 5: 17:43:37, 17:54:46, 18:05:14, 18:16:07, 18:26:56 | `batch_no_capacity` at all 5; no unit launched |
| `ramp-3p630-ttn40c` | 5: 17:43:36, 17:54:51, 18:05:40, 18:16:32, 18:27:21 | `batch_no_capacity` at all 5; no unit launched |
| `ramp-3p630-tt125c` | 5: 17:43:35, 17:54:53, 18:05:44, 18:16:34, 18:27:21 | `batch_no_capacity` at all 5; no unit launched |
| the other nine one-corner requests | none | not reached: each chain starts its next request only when the previous one's submit has exited 0, and none of the four first requests did |

**How the window was run.** The three rails were submitted alone, one client
each, at 17:28:15 to 17:28:19 UTC, as the issue's method says. After 14
minutes the fleet had admitted one of their units, and the next 27 of each
rail were its remaining schematic shards, all corners whose extracted leg
either already has a result at this tolerance or is not one of the 17 that
fail under `uic`; so a `STOP` file was written at 17:42 and each rail's runner
ended at its next attempt boundary (17:45:50, 17:50:46 and, after a second
admission at 17:53:16, 18:03:56). The thirteen one-corner requests were
started at 17:43:34 to 17:43:37 in four chains, so that each chain had its own
launch attempts. `klt pex` submits a request's schematic leg before its
extracted leg, so every extracted unit waited for a schematic unit to be
admitted first; at `sf/3.630V/27C` that took 30 minutes, and the extracted
leg was then refused through four attempts. A `STOP` file ended the chains at
their next boundary (18:34:45 to 18:37:49), and the `sf/3.630V/27C` request
alone was resumed for its extracted leg; its last two attempts, the second
started a minute before the window's deadline, ended at 18:49:18 and
19:00:09 with refusals, the second closing the window. Every re-run resumed
its request without a second job for a recorded leg. Nothing ran locally in place of the fleet, and no tolerance,
window or request was changed to finish anything. Nothing was written or
released on the fleet by this run.

## Result: four schematic legs, unchanged in class

`uic` start, `reltol=1e-4` beside the control's default. Release is
`t_release_v_ih`; PTAT and CTAT are at 30 ms; the control row is the same
corner's leg in the `uic` grid at the default tolerance.

**The extracted leg.** No unit ran: 45 `not_run`.

**The schematic leg.** Four units ran: three rail shards and one one-corner
leg.

| Corner | Fleet job | Job wall, s | `uic` class | `reltol=1e-4` class | `uic` release, ms | `reltol=1e-4` release, ms | Change | `uic` RESETn at 30 ms | `reltol=1e-4` RESETn at 30 ms | `uic` PTAT, V | `reltol=1e-4` PTAT, V | `uic` CTAT, V | `reltol=1e-4` CTAT, V |
|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `tt/2.970V/-40C` | `klt-sim-fcb31c2340b9` | 245 | `sustained_release` | `sustained_release` | 2.48917 | 2.48522 | -0.159 % | 2.67169 | 2.67169 | +1.09931 | +0.000013 | +0.782468 | +0.521705 |
| `tt/2.970V/27C` | `klt-sim-9b974ef00b34` | 461 | `sustained_release` | `sustained_release` | 2.46228 | 2.45394 | -0.339 % | 2.71005 | 2.71005 | +1.41393 | +0.000014 | +0.658260 | +0.331990 |
| `tt/3.300V/-40C` | `klt-sim-8668e51f5f05` | 747 | `sustained_release` | `sustained_release` | 2.75482 | 2.75527 | +0.016 % | 2.96978 | 2.96979 | +1.09937 | +0.988131 | +0.782469 | +0.723092 |
| `sf/3.630V/27C` | `klt-sim-d781b3d43e6d` | 1069 | `sustained_release` | `sustained_release` | 2.24875 | 2.25547 | +0.299 % | 3.28996 | 3.28996 | +1.41308 | -2.02422 | +0.656317 | +0.331192 |

No leg carries a V_IL fall: each unit is `sustained_release` with no
re-assertion from its release to 30 ms, and its only diagnostics are the two
optional rows' `measurement_absent` (no fall to time).

| Class (`release_stability.py`) | Extracted, legs that ran | Schematic, legs that ran | Control `uic`, all 45 |
|---|---:|---:|---|
| `sustained_release` | **0** | **4** | 28 extracted, 45 schematic |
| `not_run` | 45 | 41 | |

**Legs that did not complete: none of the four.** Every unit ended with the
transient run to 30 ms, `engine_killed_by_signal` null, inside the 3000 s unit
timeout, and carries no `timestep_too_small`, `singular_matrix`,
`nonconvergence` or `analysis_aborted` code. The other 86 legs of the grid are
`not_run`: 45 extracted and 41 schematic. They are listed in
[`comparison/summary.json`](comparison/summary.json) under `not_run_by_leg`.
A `not_run` leg is not a result and is classified nothing.

- **Where the release holds, it is the control's release.** The largest move
  is 0.339 % (`tt/2.970V/27C`); the control's own schematic leg moved by up
  to 0.55 % between its starts.
- **PTAT's 30 ms end value is sensitive to the tolerance.** Of the four
  schematic legs, two read it at ground (13 uV and 14 uV from 1.099 V and
  1.414 V), one 2.02 V below ground from 1.414 V, and one 0.111 V lower than
  the control. CTAT moves by 0.059 V to 0.326 V.
- **Wall time is far above the control's.** 245 s to 1069 s for one
  schematic unit, where the control ran `sf/3.630V/27C`'s own unit in 19 s
  and each whole 15-unit 2.970 V and 3.300 V schematic leg in 21 s to 23 s,
  on a different CPU and with a thread pin (see below). The control's 3.630 V
  rail, the one it ran one unit per job, took 15 s to 39 s per schematic unit.
- **The runs differ in more than the tolerance.** The control's workers are
  Xeon 8488C with `threads_per_worker: 1`; these are Xeon 8375C with no
  thread pin. These runs alone therefore isolate neither the tolerance as the
  cause of any difference nor the switching as the cause of the wall time.

## What this establishes

1. **No extracted leg ran in this window.** Which classes change across the
   45 extracted corners at `reltol=1e-4`, how the four always-failing corners
   behave beyond the third and fourth windows' two recoveries and two
   `no_release`, and whether extracted PTAT at 30 ms stays inside ground and
   the rail, are as unmeasured as before. Four extracted legs of 45 have a
   fleet result at this tolerance, all from the earlier windows.
2. **On the schematic leg the release class and time do not depend on
   `reltol` at these four corners.** 4 of 4 `sustained_release` under both
   tolerances, within 0.34 %, matching the third window's 6 of 6 and the
   fourth's 4 of 4.
3. **On the schematic leg PTAT at 30 ms does move.** By more than 1 V at three
   of the four, to within 15 uV of ground at two and 2.02 V below ground at
   one; CTAT moves by 0.059 V to 0.326 V.
4. **A schematic unit at this tolerance runs far longer than the control's.**
   245 s to 1069 s, against 19 s for the same corner's own unit at
   `sf/3.630V/27C` and 15 s to 39 s for the control's 3.630 V schematic units,
   with 2 of 4 over 600 s and none at the 3000 s timeout.
5. **The grid's question is still open, and the fleet still does not admit
   the grid.** 4 of 90 units in 92 minutes, every refusal counting the same
   durable holds and in-flight launches as the two windows before it.

## What stays open

- **The other 41 extracted legs**, and the 13 one-corner requests' own
  extracted legs. The inputs are unchanged and ready: the three rails and the
  thirteen one-corner requests, of which one launched a unit. Twelve of the
  thirteen were never launched, and `sf/3.630V/27C`'s extracted leg, which
  follows two recoveries at its own corner's -40C and 125C siblings, was
  refused at every launch. None of the 41 has a fleet result at this
  tolerance; one, `tt/3.300V/27C`, has a local pre-flight measurement, release
  at 2.80445 ms.
- **Why `sf/2.970V/-40C` and `fs/3.300V/-40C` do not release**, as in the fourth
  window: both fail at the default tolerance and at `reltol=1e-4`, from the
  discharged start, and both failed under the default start and the fixed seed
  as well. The issue rules further tolerance steps out of this increment.
- **Whether the two recoveries are convergence.** One tighter setting is one
  point; whether `sf/3.630V/125C` and `sf/3.630V/-40C` stay released at
  `reltol=1e-5`, or whether the default tolerance's failure is the artifact,
  is not measured.
- **Whether the schematic leg is unchanged at 45 of 45.** Fourteen corners here and in the earlier windows say its class is; they cannot say the grid's is.
- **What the 30 ms PTAT value means**: it moves by volts on the same netlist, bench and start between the two tolerances, and a record that measures it would compare PTAT over the window.
- **Whether the fleet admits a 90-launch submit.** No. Every refusal of this window counts two durable holds of finished jobs (2AMLogic/2am#10251) and the launches in flight (2AMLogic/2am#9936), as the third and fourth windows' did; both issues are closed.

## Disclosure

- **No `klt pex` report was collected in this window**, so no report of this
  record carries a `body_bias` or `extraction` block. Every leg is a `klt sim`
  report of a testbench whose DUT is the committed flattened schematic
  (`runner_netlist_closure`); the submits' extractions, where they ran,
  produced the control's netlist, and the control's reports read
  `body_bias.status: biased` (0 unbiased devices, nets, PMOS body nets) over
  the `extraction.model` text quoted below.
- **`extraction.model`**, the lumped-RC text, is the control's word for word:
  net-to-ground capacitance from each net's own area and perimeter plus
  net-to-net capacitance for vertical-overlap coupling; lateral coupling only
  for a pair naming a declared `--critical-net` (none declared), and no fringe
  shielding; one lumped series resistance per net as a star over its terminals;
  quasi-static. `extraction.parasitic_integrity`: 0 open nets, 0 island
  components, 0 orphan nodes, 0 suspicious resistors, 0 short candidates, 0
  capacitance mismatches over 71 nets; 154 devices.
- **`model_mismatch`**, in the control's reports this run reproduces the inputs of, `count_only`: both legs instantiate
  `sky130_fd_pr__nfet_g5v0d10v5` x61, `..._pfet_g5v0d10v5` x53 and
  `..._nfet_05v0_nvt` x1; no `01v8` model on either side. The MIM capacitor
  count is 5 on the schematic leg and 8 on the extracted, as in the control's
  reports.
- **Client against pin.** Every submit and every collection used the pinned
  build: each report's `provenance.klt_git_commit` is `ae519b7923a1`, and the
  harness refuses a report whose collector is anything else. The shell
  function that wraps `uvx --from ... klt` was used for every call; the host's
  `klt` was not.
- **Fleet against client.** Every job ran runner klt `0.10.0`
  (`runner_compatibility: match`), ngspice 47, PDK stamp `open_pdks
  f6eeac7...`, AMI `ami-001472b34c8e75632`: the image the control ran on.
  Each worker reports `engine_build_comparison: mismatch` (its ngspice banner
  differs from the client's local binary), as the control's workers did.
- **The pre-flight is a copy.** The 12 files under `preflight/` are the first
  attempt's, byte for byte. They were not produced by this run.
- **The runs differ from the control in worker and job shape.** The control
  ran the 2.970 V and 3.300 V rails as one 15-unit job per leg on `c7i.4xlarge`
  (Xeon 8488C) with `threads_per_worker: 1`; this run, one unit per job on
  `m6i.4xlarge` (Xeon 8375C) with no thread pin. These runs therefore do not
  isolate the tolerance as the cause of any difference in wall time.
- **Nothing here is graded.** A `not_run` leg is not a failing one, and a
  `pass` means the card produced a value; the requests declare no tolerance.

## Not committed

The per-corner decks and `ngspice.log` files (`options.keep_artifacts`
collected them into the scratch directory), the batch receipts of the rails'
launched shards, the run directories of the submits (the flattened schematic
DUT and extracted copies each produced, all byte-identical to the committed
ones), the stdout and stderr of every attempt, and the capacity refusals
after the first of each request (they differ from the first in their figures
only; every attempt's full message is in [`fleet/submits.tsv`](fleet/submits.tsv))
stayed in the run's scratch directory. The fleet job ids of this record are
in [`comparison/summary.json`](comparison/summary.json) under `fleet` and
`fleet_sim` and in the tables above.

Fleet jobs of this record that were uploaded and never launched: the 3.630 V
rail's first schematic shard (`klt-sim-ab072cd69f8d`), the 3.300 V rail's
second (`klt-sim-ef5a4474bbc2`) and the 2.970 V rail's third
(`klt-sim-cd04d1e6f501`), each refused at every launch; and the `sf/3.630V/27C`
request's extracted leg, whose receipt was never written. The other 82 unrun
units were never uploaded.

## Reproduce

From the repository root, with the pinned build and `~/.ciel`. The inputs
are this record's; a re-run submits into a fresh `--outdir`, as the `mktemp -d`
does:

```bash
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt "$@"; }
record=layout/temp_por_top/pex/records/20261226-172738-cd024157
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
once a minute. The input checks, which `compare_partial.py` also enforces:

```bash
control=layout/temp_por_top/pex/records/20261223-203840-fcec3c14
fourth=layout/temp_por_top/pex/records/20261226-085533-bdb01a69
diff "$control/pextb-grid/tb-ramp.spice" "$record/pextb-grid/tb-ramp.spice"   # one line: reltol=1e-4
for rail in 2p970 3p300 3p630; do cmp "$control/pextb-grid/request-ramp-$rail.json" "$record/pextb-grid/request-ramp-$rail.json"; done   # identical
diff -qr "$fourth/pextb-grid" "$record/pextb-grid"   # the three rails identical; only one-corner requests differ
sha256sum layout/temp_por_top/pex/records/20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice   # bd495bf5...
```

A rail whose submit does not finish has no `klt pex` report; its legs are
collected one by one with `klt sim --attach <shard map> --collect-partial`,
and what did not run reads `lost_shard`
([`fleet/collect-legs.sh`](fleet/collect-legs.sh) does this, then
[`fleet/install-collected.py`](fleet/install-collected.py) places the files
as the harness reads them. The installer is the fourth window's; its selftest
now takes its fixtures from the record it sits in (the first complete
one-corner report and the first rail leg report) instead of naming the fourth
window's, and says which cases it skips when a fixture is absent. In this
record there is no complete one-corner report, so `--selftest` runs the rail
cases on the 2.970 V schematic leg and reports the one-corner restore cases
as skipped. Nothing is placed until the collection has been validated on a
copy of the record by the harness, every job the record or the collection
knows of must have a report answering for it afterwards, and a retry may
restore a missing report only of the same job.

```bash
klt sim "$scratch/ramp-3p300/00-request-ramp-3p300.schematic-request.json" --backend batch \
  --hosts 15 --max-units-per-job 1 \
  --attach "$scratch/ramp-3p300/00-request-ramp-3p300/schematic/batch-shards.json" --collect-partial --format json
```

The harness needs no fleet access and no SPICE:

```bash
cd layout/temp_por_top/pex/records/20261226-172738-cd024157
python3 -I comparison/compare_partial.py --check              # re-derive and byte-compare
python3 -I comparison/compare_partial.py --selftest
python3 -I fleet/install-collected.py --selftest              # retry and job accounting
python3 -I ../../release_stability.py --check comparison/release-stability.tsv \
  schematic=grid-2p970-schematic.klt-sim.report.json schematic=grid-3p300-schematic.klt-sim.report.json \
  schematic=grid-3p630-sf27c-schematic.klt-sim.report.json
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
collected reports, the thirteen one-corner requests, the harness changes named
above and the fleet evidence. No grid was run locally, none was adopted as the
harness of record, and nothing is graded: roadmap item 7 stays `unmet`.
