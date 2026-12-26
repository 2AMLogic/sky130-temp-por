# `reltol=1e-4` block PEX ramp grid from the discharged-node start, fourth submit window -- issue #454 (2026-12-26)

**The grid did not run whole. Of its 90 units the fleet admitted 7, and
the three corners that fail under every start tried and were unmeasured at
this tolerance all ran on the extracted leg.** This record is the fourth
attempt to run the three per-rail ramp requests of the discharged-node
control ([`../20261223-203840-fcec3c14/`](../20261223-203840-fcec3c14/README.md))
on the batch fleet with `reltol=1e-4` on the testbench's `.options` line and
nothing else changed. The inputs are the third attempt's
([`../20261226-022900-eb1de212/`](../20261226-022900-eb1de212/README.md)),
byte for byte, and were read from that record's `pextb-grid/`. With the fleet
still refusing most launches, the window spent its admissions on the three
one-corner requests of the always-failing corners that the third window did
not reach, one client per corner, and resumed the 3.630 V rail for the rest.
**Extracted `sf/3.630V/125C` releases and holds at `reltol=1e-4` where the
control never releases it. Extracted `sf/2.970V/-40C` and `fs/3.300V/-40C` are
`no_release` at `reltol=1e-4` as at the default tolerance: both complete the
30 ms transient without crossing V_IH, and RESETn's peak over 1 ms to 30 ms
(`v_resetn_max`; the first 1 ms is not in that window) is under 20 mV.** Together with the
third window's recovered `sf/3.630V/-40C`, the four corners that fail under
every start tried no longer read as one group: two were observed to release at
the tighter setting and two do not release at a tolerance ten times tighter
either. The
schematic leg releases and holds at all four corners that ran, within 0.33 %
of the control, while PTAT at 30 ms moves by more than 1 V at all four. Roadmap
item 7 stays `unmet`; the manifest and the signoff report are not changed.

What the seven units show, all from the discharged-node start:

- **The fleet ran the tighter testbench.** Each leg's `netlist_sha256` is the
  sha256 of the testbench klt generated for it, which is the committed
  testbench with only the DUT include rewritten and carries `.options
  method=gear trtol=50 reltol=1e-4`. Each worker reports the digests of the
  deck and DUT it staged (`runner_netlist_closure`): on every measured leg
  they are the committed testbench with its include renamed to the staged DUT,
  and the committed flattened schematic DUT or extraction. The copied
  pre-flight shows ngspice-47 reading `reltol = 0.0001` off the same deck.
- **A second always-failing corner recovers.** Extracted `sf/3.630V/125C` is
  `no_release` under `uic` at the default tolerance (RESETn at most 2.4 mV over
  1 ms to 30 ms, 2.4 mV at 30 ms) and `sustained_release` here: release 2.47427 ms, no V_IL
  fall at all, RESETn 3.3045 V at 30 ms, PTAT +2.071 V, CTAT 0.459817 V. Its
  release is 3.30 % after its schematic leg's, and it completed in 893 s.
- **Two do not.** Extracted `sf/2.970V/-40C` is `no_release` under both
  tolerances, RESETn at most 19.8 mV over 1 ms to 30 ms and -9.5 mV
  at 30 ms (the control: 1.1 mV and -15.0 mV); extracted `fs/3.300V/-40C`
  likewise, at most 7.5 mV over the same window and -35.6 mV at 30 ms (the
  control: 1.3 mV and +1.3 mV). Both complete 30 ms
  with no abort code, in 131 s and 17 s. At `fs/3.300V/-40C` PTAT at 30 ms
  reads 3.32 V below ground where the control reads it 0.7 mV above.
- **On the schematic leg the release does not move.** All four schematic
  units are `sustained_release` under both tolerances; the release time moves
  by +0.002 % to +0.322 % and RESETn's end value by at most 20 uV.
- **PTAT at 30 ms does not stay on the schematic leg.** It moves by more than
  1 V at all four corners: to 10 uV from 1.09987 V at `fs/3.300V/-40C`, to
  4.7057 V from 1.09815 V at `sf/2.970V/-40C` (above the 2.97 V rail), and to
  -2.09758 V from 1.09943 V at `tt/3.630V/-40C`. At `sf/3.630V/125C` it moves
  from -1.91034 V to +1.79009 V.
- **The rail's one unit is a fleet repeat of a third-window unit.**
  Schematic `tt/3.630V/-40C` reads release 3.00508 ms, RESETn 3.26389 V, PTAT
  -2.09758 V and CTAT 0.52928 V at 30 ms, the values the third window
  recorded for the same unit, in 78 s against 41 s.
- **A unit at this tolerance takes 17 s to 893 s on the fleet.** The two
  extracted legs that never release are the fastest (131 s and 17 s); the one
  that releases takes 893 s and its schematic leg 760 s, against 18 s and 15 s
  for the same legs in the control, on a different CPU (see below).

Seven units cannot say how the grid behaves, and one tighter setting does
not establish numerical convergence.

| file | what |
|---|---|
| [`pextb-grid/`](pextb-grid/) | the inputs, byte for byte the third window's: [`tb-ramp.spice`](pextb-grid/tb-ramp.spice) is the control's testbench with `reltol=1e-4` appended to its `.options` line (`sha256:c0dc93f0...`); the three `request-ramp-<rail>.json` are the control's; the four `request-ramp-<rail>-<corner>.json` are the second attempt's one-corner requests |
| [`preflight/`](preflight/) | the first attempt's one-corner local pre-flight at `tt/3.300V/27C`, **copied, not re-run**: same pinned build, same inputs, same corner, so the same deck |
| [`grid-2p970-sfn40c/`](grid-2p970-sfn40c/), [`grid-3p300-fsn40c/`](grid-3p300-fsn40c/), [`grid-3p630-sf125c/`](grid-3p630-sf125c/) | the three one-corner requests, both legs each, as `klt pex --attach` wrote them: `klt-pex.report.json`, the submit manifest `pex-submit.json` (`complete: true`) and, per leg, the request and testbench klt generated |
| [`grid-3p630/`](grid-3p630/), [`grid-3p630-schematic.klt-sim.report.json`](grid-3p630-schematic.klt-sim.report.json) | the 3.630 V rail's schematic leg as `klt sim --attach <shard map> --collect-partial` read it (1 unit read, the other 14 `lost_shard`), with the leg's request, generated testbench and shard map. The rail has no `klt pex` report: its submit did not finish, so no manifest was written. The 2.970 V and 3.300 V rails launched no unit and have no report |
| [`comparison/compare_partial.py`](comparison/compare_partial.py) | the harness for a grid the fleet did not admit whole, the third window's, changed in two places: a report's `request.path` may name this record's `pextb-grid/` or the third window's, since this record's inputs are byte-identical to that record's and its submits read them from there (the request's content is still checked against this record's committed file by sha256); and a job that a submit manifest, shard map or launch receipt shows as launched but that no report answers for is refused by name, as is a request with fewer reported jobs than [`fleet/submits.tsv`](fleet/submits.tsv) records, instead of its legs being listed `not_run`; a sharded report whose slots do not name the shard map's jobs is refused too. Checks the inputs, the reports and the pre-flight, classifies every leg that ran with `release_stability.py` (#748, unchanged), and lists every other leg `not_run`. Derives [`partial-comparison.tsv`](comparison/partial-comparison.tsv), [`release-stability.tsv`](comparison/release-stability.tsv) and [`summary.json`](comparison/summary.json); `--check` re-derives and byte-compares |
| [`comparison/compare_reltol.py`](comparison/compare_reltol.py) | the first attempt's whole-grid harness, changed in one place from the third window's: its report validator, which both harnesses use, accepts a request path under this record's `pextb-grid/` or the third window's. It has not been run on a whole grid: the three rails have no `klt pex` report. `--selftest` passes |
| [`fleet/`](fleet/) | what the fleet did and how it was driven: [`submits.tsv`](fleet/submits.tsv), every attempt that ended on its own with its result; `submit-error-*.json`, the first refusal of each request in full and the `sf/3.630V/125C` request's last; [`fleet-condition.txt`](fleet/fleet-condition.txt), the inventory about once a minute from 08:53 to 10:18 UTC; and the submit, stop, collect and placing scripts. [`fleet/merge_receipts.py`](fleet/merge_receipts.py) copies the one-corner requests' launch receipts into the directory `build_submits.py` reads; [`fleet/status.py`](fleet/status.py) prints one line per unit of a scratch directory |

## Inputs: unchanged

`diff` of the testbench against the control's is one line:

```
< .options method=gear trtol=50
> .options method=gear trtol=50 reltol=1e-4
```

The three rail requests are byte-identical to the control's, so `uic`, the
stimulus, the thresholds, the 30 ms window, the nine measurement cards, the
3000 s unit timeout and `keep_artifacts` are the control's. Each one-corner
request is its rail's narrowed in `process` and `temperature_c` alone. Every
extraction of this run (the 3.630 V rail's submit and the three one-corner
requests) produced the control's committed netlist (`sha256:bd495bf5...`,
[`../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice`](../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice)),
and each one-corner report's own `extraction.netlist_sha256` and
`provenance.input.content_hash` (`sha256:ca234a2c...`, the committed stream)
are the control's.

## The fleet: 7 of 90 units admitted in 83 minutes

Client klt `0.10.1.dev489+gae519b7923a1` (`ae519b7923a1`, the
`layout/pdk.json` pin, via `uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7"`),
KLayout 0.30.14, `--pdk-root ~/.ciel` (open_pdks `f6eeac7dad08...`), `--deck
sky130 --pdk sky130A --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
--rename-declared-pins --flatten-schematic`,
`--backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only`,
one unit per job. On the fleet: runner klt `0.10.0`
(`runner_compatibility: match` on every job), ngspice 47, PDK stamp
`open_pdks f6eeac7...`, Spot `m6i.4xlarge`, AMI `ami-001472b34c8e75632`.

Every refusal has the shape the third window recorded. The
`sf/3.630V/125C` request's fourth, at 09:58:06 UTC
([`fleet/submit-error-3p630-sf125c-attempt4.json`](fleet/submit-error-3p630-sf125c-attempt4.json)):

```
16 vCPU already running + 192 vCPU in flight (launches admitted but not yet
in the inventory, 2am#9936) + 64 vCPU of it under 2 durable request(s) of
finished job(s) — diagnostic only, still counted (2am#10251) + 128 vCPU
held by 4 other launch(es) with unconfirmed admission, counted here
(2am#10327) + 1 instance(s) of up to 32 vCPU exceeds BATCH_MAX_VCPU=224, and
only 0 type(s) fit the -112 vCPU left (floor 2) — the spot quota is shared
with ci-spot (batch-fleet.md §vCPU budget) (capacity wait budget of 600s
exhausted after 5 launch attempt(s))
```

Across the 9 refusals the provisioner named 16 to 96 vCPU already running
and 128 to 192 vCPU in flight; all 9 name the 64 vCPU under two durable
requests of finished jobs, 5 also name 32 to 128 vCPU held by 1 to 4 other
launches with unconfirmed admission, and the vCPU left for a launch was -112
to 0, never positive. Three of the nine were refused with exactly 0 vCPU
left. Each refusal came after 5 or 6 launch attempts across its 600 s budget.
The inventory itself ([`fleet/fleet-condition.txt`](fleet/fleet-condition.txt),
54 reads) stood at 1 to 6 instances, 16 to 96 vCPU, against a 224 vCPU budget,
while the reservations counted against it ranged 128 to 1248 vCPU; the
headroom was positive in 3 reads. The refusals cite 2AMLogic/2am#10251
(finished jobs' durable requests still counted) and 2AMLogic/2am#10327
(unconfirmed admissions counted), both closed since 2026-12-26 05:38 UTC, as
is 2AMLogic/2am#10334; the holds they describe outlived them. This host's
IAM user is not authorised to list the admission ledger, so unlike the third
window this record has no ledger listing; the inventory's own
`vcpus_reserved` and `reservation_count` are recorded instead.

| Request | Attempts (UTC) | Result |
|---|---|---|
| `ramp-3p630` | 3: 08:55:33, 09:06:39, 10:02:02 | 1 unit launched (`tt/3.630V/-40C`, schematic, 09:13:48); `batch_no_capacity` at all 3 |
| `ramp-3p630-sf125c` | 5: 09:09:28, 09:20:37, 09:31:47, 09:46:35, 09:58:21 | **both units launched**: schematic `klt-sim-501dc6777b12` at 09:35:13, extracted `klt-sim-9611260c1d91` at 10:00:58; `batch_no_capacity` at the first 4, the 5th `submitted` |
| `ramp-3p300-fsn40c` | 2: 09:23:44, 09:45:05 | **both units launched**: schematic `klt-sim-6cf2bbb97278` at 09:33:55, extracted `klt-sim-753370b1a9b5` at 09:57:05; `batch_no_capacity` at the first, the 2nd `submitted` |
| `ramp-2p970-sfn40c` | 2: 09:23:44, 09:38:13 | **both units launched**: schematic `klt-sim-ca23c5c12c9e` at 09:27:09, extracted `klt-sim-85efeaa105a8` at 09:42:52; `batch_no_capacity` at the first, the 2nd `submitted` |
| `ramp-3p300`, `ramp-2p970` | none | not reached: the three rails were chained one client at a time and the chain stopped at the 3.630 V rail |

**How the window was run.** The 3.630 V rail was submitted alone at 08:55:33
and admitted one unit at 09:13:48; its second attempt was refused at 09:25:28
and a `STOP` file, written at 09:08, then ended it: the rail launches its
schematic leg first, and its first four schematic shards repeat units the
third window already measured, so with admissions this scarce they were the
wrong units to spend them on. The three one-corner requests of the
always-failing corners the third window did not reach were started at 09:09:28
(`sf/3.630V/125C`) and 09:23:44 (`fs/3.300V/-40C`, `sf/2.970V/-40C`), side by
side, so that each had its own launch attempts; from 09:23:44 to 10:00:58 two
to three of this run's clients were deciding at once, and the refusals that
name other launches' holds, up to 128 vCPU, count some of this run's own
among them. `klt pex` submits a request's schematic leg before its extracted
leg, so each request's extracted unit waited for its schematic unit to be
admitted first. Once `sf/2.970V/-40C` had both legs (09:42:53) the rail was
resumed at 10:02:02 for the rest of the window and refused once more. Every
re-run resumed its request without a second job for a recorded shard or leg.
Nothing ran locally in place of the fleet, and no tolerance, window or
request was changed to finish anything. Nothing was written or released on
the fleet by this run.

## Result: one more always-failing corner recovers, two do not

`uic` start, `reltol=1e-4` beside the control's default. Release is
`t_release_v_ih`; PTAT and CTAT are at 30 ms; the control row is the same
corner's leg in the `uic` grid at the default tolerance.

**The extracted leg.** Three units ran: the three always-failing corners the
third window did not reach.

| Corner | Fleet job | Job wall, s | `uic` class | `reltol=1e-4` class | Change | `uic` release, ms | `reltol` release, ms | `uic` first / last V_IL fall, ms | `reltol` first / last V_IL fall, ms | `uic` RESETn at 30 ms | `reltol` RESETn at 30 ms | `uic` PTAT, V | `reltol` PTAT, V | `uic` CTAT, V | `reltol` CTAT, V |
|---|---|---:|---|---|---|---:|---:|---|---|---:|---:|---:|---:|---:|---:|---:|
| `sf/2.970V/-40C` | `klt-sim-85efeaa105a8` | 131 | `no_release` | **`no_release`** | unchanged | - | - | - / - | - / - | -0.01503 | -0.00950 | -0.00771 | +0.10020 | -0.01980 | +0.02197 |
| `fs/3.300V/-40C` | `klt-sim-753370b1a9b5` | 17 | `no_release` | **`no_release`** | unchanged | - | - | - / - | - / - | +0.00132 | -0.03557 | +0.00066 | -3.31573 | +0.00170 | +0.00835 |
| `sf/3.630V/125C` | `klt-sim-9611260c1d91` | 893 | `no_release` | **`sustained_release`** | `recovered` | - | 2.47427 | - / - | - / - | +0.00235 | +3.30450 | +0.00169 | +2.07100 | +0.00434 | +0.45982 |

Under `uic` at the default tolerance `sf/3.630V/125C`'s RESETn peaks at
2.4 mV over 1 ms to 30 ms (`v_resetn_max`; the first 1 ms is not in that
window) and ends at 2.4 mV with PTAT at 1.7 mV. At `reltol=1e-4` it
rises through V_IH at 2.47427 ms, never falls, and ends at 3.3045 V with PTAT
at +2.071 V and CTAT at 0.459817 V. The leg carries only the two optional
rows' `measurement_absent` (no V_IL fall to time), and the report's 9 delta
rows all `pass`. Its release is 3.30 % after its schematic leg's; the third
window measured 2.59 % for `sf/3.630V/-40C` and 2.01 % to 4.50 % across the
control where the release holds. It completed in 893 s, inside the 3000 s
unit timeout.

Over 1 ms to 30 ms (`v_resetn_max`), RESETn stays below 20 mV at
`sf/2.970V/-40C` at both tolerances, and below 8 mV at `fs/3.300V/-40C`. Their required cards
`t_release_v_ih` and `vdd_at_release` error with "the analysis completed but
the target was never reached inside the analysis window", which is what a
completed transient with no crossing reads as; the legs carry no abort code.
At `fs/3.300V/-40C` PTAT at 30 ms moves from 0.7 mV above ground to 3.32 V
below it.

**The schematic leg.** Four units ran: the same three corners' schematic
legs and the rail's first unit.

| Corner | Fleet job | Job wall, s | `uic` class | `reltol=1e-4` class | `uic` release, ms | `reltol=1e-4` release, ms | Change | `uic` RESETn at 30 ms | `reltol` RESETn at 30 ms | `uic` PTAT, V | `reltol` PTAT, V | `uic` CTAT, V | `reltol` CTAT, V |
|---|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `fs/3.300V/-40C` | `klt-sim-6cf2bbb97278` | 28 | `sustained_release` | `sustained_release` | 3.96277 | 3.97012 | +0.185 % | 2.99773 | 2.99773 | +1.09987 | +0.00001 | +0.78334 | +0.52674 |
| `sf/2.970V/-40C` | `klt-sim-ca23c5c12c9e` | 25 | `sustained_release` | `sustained_release` | 1.80215 | 1.80251 | +0.020 % | 2.63828 | 2.63828 | +1.09815 | +4.70570 | +0.78021 | +0.78021 |
| `sf/3.630V/125C` | `klt-sim-501dc6777b12` | 760 | `sustained_release` | `sustained_release` | 2.38744 | 2.39512 | +0.322 % | 3.34705 | 3.34707 | -1.91034 | +1.79009 | +0.46452 | +0.47273 |
| `tt/3.630V/-40C` | `klt-sim-66494504d785` | 78 | `sustained_release` | `sustained_release` | 3.00501 | 3.00508 | +0.002 % | 3.26389 | 3.26389 | +1.09943 | -2.09758 | +0.78247 | +0.52928 |

| Class (`release_stability.py`) | Extracted, legs that ran | Schematic, legs that ran | Control `uic`, same legs | Control `uic`, all 45 |
|---|---:|---:|---|---|
| `sustained_release` | **1** | **4** | 0 extracted, 4 schematic | 28 extracted, 45 schematic |
| `no_release` | **2** | 0 | 3 extracted | 11 extracted |
| `not_run` | 42 | 41 | | |

**Legs that did not complete: none of the seven.** Every unit ended with the
transient run to 30 ms, `engine_killed_by_signal` null, inside the 3000 s unit
timeout, and carries no `timestep_too_small`, `singular_matrix`,
`nonconvergence` or `analysis_aborted` code. The two extracted `no_release`
legs ended `failed` with exit 4, which is the required card's error for a
crossing the completed transient never reached, not a simulator failure. The
other 83 legs of the grid are `not_run`: 28 at 2.970 V, 28 at 3.300 V and 27
at 3.630 V. One of them, `tt/3.630V/27C` schematic, was uploaded as
`klt-sim-33d1d5b85709` and refused at every launch; `sf/3.630V/-40C`'s two ran
in the third window and were not re-submitted. They are listed in
[`comparison/summary.json`](comparison/summary.json) under `not_run_by_leg`. A
`not_run` leg is not a result and is classified nothing.

- **Where the release holds, it is the control's release.** The largest move
  on the schematic leg is +0.322 % (`sf/3.630V/125C`); the control's own
  schematic leg moved by up to 0.55 % between its starts. The recovered
  extracted release sits 3.30 % after its schematic leg's, as the third
  window's recovered corner sits 2.59 % after its.
- **PTAT's 30 ms end value is sensitive to the tolerance.** The control reads
  it outside ground and the rail at 12 of 45 extracted corners; of the three
  extracted legs here, two read it inside at the tighter tolerance
  (`sf/2.970V/-40C` +0.100 V, `sf/3.630V/125C` +2.071 V) and one outside
  (`fs/3.300V/-40C`, -3.32 V) where the control reads it inside. On the
  schematic leg it moves by more than 1 V at all four corners: to 10 uV at
  one, 1.74 V above the rail at another, 2.10 V below ground at a third, and
  from below ground to +1.79 V at the fourth. CTAT's change there ranges from
  0 (`sf/2.970V/-40C`, 0.780208 V in both) to 0.257 V in magnitude.
- **Wall time differs widely between corners.** 17 s at `fs/3.300V/-40C`
  and 893 s at `sf/3.630V/125C` for the same leg, both complete. Against the
  same corner and leg of the control, whose 3.630 V rail ran one job per
  unit: `sf/3.630V/125C` schematic 15 s to 760 s and extracted 18 s to 893 s,
  `tt/3.630V/-40C` schematic 26 s to 78 s. The control ran the 2.970 V and
  3.300 V rails as one 15-unit job per leg (21 s and 23 s), so
  `sf/2.970V/-40C` and `fs/3.300V/-40C` have no per-corner control time.
- **The runs differ in more than the tolerance.** At `sf/3.630V/125C` the
  archived worker environments show a Xeon 8488C for the control and a Xeon
  8375C here. At both cold corners the control also records `set
  num_threads=1` and these reports record no thread pin. These runs alone
  therefore isolate neither the tolerance as the cause of the hot corner's
  recovery nor the switching as the cause of its 893 s.

## What this establishes

1. **A second of the four corners that fail under every start tried was
   observed to release at the tighter setting.** Extracted `sf/3.630V/125C` goes from
   `no_release` to `sustained_release` at `reltol=1e-4`, with PTAT at 30 ms
   inside ground and the rail, as `sf/3.630V/-40C` did in the third window.
2. **Two of the four do not release at `reltol=1e-4`.** Extracted
   `sf/2.970V/-40C` and `fs/3.300V/-40C` are `no_release` under both
   tolerances with RESETn under 20 mV from 1 ms to 30 ms. A tolerance ten times
   tighter does not remove their failure; whether a tighter one would, or
   whether it is the circuit or the extraction, is not measured.
3. **On the schematic leg the release class and time do not depend on
   `reltol` at these four corners.** 4 of 4 `sustained_release` under both
   tolerances, within 0.33 %, matching the third window's 6 of 6.
4. **On the schematic leg PTAT at 30 ms does move.** By more than 1 V at all
   four. CTAT moves by 0 to 0.257 V in magnitude.
5. **The grid's question is still open.** Three extracted legs of 45 ran in
   this window (four with the third window's); which classes change across
   the 41 corners with no fleet result, and whether extracted PTAT stays inside ground
   and the rail across the grid, are unmeasured. (One of the 41,
   `tt/3.300V/27C`, has a local pre-flight measurement at this tolerance, release at 2.80445 ms.)

## What stays open

- **The other 41 extracted legs.** The inputs are unchanged and ready; the
  fleet admitted 7 of 90 in this window as 7 of 90 in the last. None of the 41
  has a fleet result at this tolerance; one, `tt/3.300V/27C`, has a local pre-flight measurement at this tolerance, release at 2.80445 ms.
- **Why `sf/2.970V/-40C` and `fs/3.300V/-40C` do not release.** Both fail at
  the default tolerance and at `reltol=1e-4`, from the discharged start, and
  both failed under the default start and the fixed seed as well. The issue
  rules further tolerance steps out of this increment; what would distinguish
  the circuit from the extraction at these two corners is not measured here.
- **Whether the two recoveries are convergence.** One tighter setting is one
  point; whether `sf/3.630V/125C` and `sf/3.630V/-40C` stay released at
  `reltol=1e-5`, or whether the default tolerance's failure is the artifact,
  is not measured.
- **Whether the schematic leg is unchanged at 45 of 45.** Four corners here
  and six in the third window say its class is; they cannot say the grid's is.
- **What the 30 ms PTAT value means**, as in the third window: it moves by
  volts on the same netlist, bench and start between the two tolerances, and
  a record that measures it would compare PTAT over the window.
- **Whether the fleet admits a 90-launch submit.** No. The refusals' cited
  causes (2AMLogic/2am#10251, #10327, #10334) are closed; the durable holds
  and the in-flight counts they describe are still in every refusal.

## Disclosure

- **`body_bias.status`: `biased`** in all three `klt pex` reports: 0 unbiased
  devices, 0 unbiased nets, 0 unbiased PMOS body nets.
- **`extraction.model`**, the lumped-RC text, is the control's word for word:
  net-to-ground capacitance from each net's own area and perimeter plus
  net-to-net capacitance for vertical-overlap coupling; lateral coupling only
  for a pair naming a declared `--critical-net` (none declared), and no fringe
  shielding; one lumped series resistance per net as a star over its terminals;
  quasi-static. `extraction.parasitic_integrity`: 0 open nets, 0 island
  components, 0 orphan nodes, 0 suspicious resistors, 0 short candidates, 0
  capacitance mismatches over 71 nets; 154 devices.
- **`model_mismatch` is `count_only`:** both legs instantiate
  `sky130_fd_pr__nfet_g5v0d10v5` x61, `..._pfet_g5v0d10v5` x53 and
  `..._nfet_05v0_nvt` x1; no `01v8` model on either side. The MIM capacitor
  count is 5 on the schematic leg and 8 on the extracted, as in the control's
  reports.
- **The rail leg has no `klt pex` report**, so there is no `body_bias` or
  `extraction` block for it; its submit's extraction produced the control's
  netlist, `sha256:bd495bf5...`, and its worker's closure digest for the DUT
  is the committed flattened schematic.
- **Client against pin.** Every submit and every collection used the pinned
  build: each report's `provenance.klt_git_commit` is `ae519b7923a1`, and the
  harness refuses a report whose collector is anything else. The shell
  function that wraps `uvx --from ... klt` was used for every call; the host's
  `klt` was not.
- **Fleet against client.** Every job ran runner klt `0.10.0`
  (`runner_compatibility: match`), ngspice 47, PDK stamp `open_pdks
  f6eeac7...`, AMI `ami-001472b34c8e75632`: the image the control ran on.
- **The pre-flight is a copy.** The 12 files under `preflight/` are the first
  attempt's, byte for byte. They were not produced by this run.
- **The one-corner requests are the second attempt's addition** to the
  issue's three rails, read by the harness as `SUPPLEMENTARY`. Their result is
  the corner's own; no rail leg ran beside them to repeat it.
- **Job shape differs from the control's.** The control ran the 2.970 V and
  3.300 V rails as one 15-unit job per leg; this run, one unit per job
  throughout. Where a unit runs does not change what it runs.
- **Nothing here is graded.** A `not_run` leg is not a failing one, and a
  `pass` means the card produced a value; the requests declare no tolerance.

## Not committed

The per-corner decks and `ngspice.log` files (`options.keep_artifacts`
collected them into the scratch directory), the batch receipts of the rail's
launched shard, the run directories of the submits (the flattened schematic
DUT and extracted copies each produced, all byte-identical to the committed
ones), the stdout and stderr of every attempt, and the capacity refusals
after the first of each request (they differ from the first in their figures
only; every attempt's full message is in [`fleet/submits.tsv`](fleet/submits.tsv))
stayed in the run's scratch directory. The fleet job ids of this record are
in [`comparison/summary.json`](comparison/summary.json) under `fleet` and
`fleet_sim` and in the tables above.

Fleet jobs of this record that produced none of the committed reports: one,
`klt-sim-33d1d5b85709` (the 3.630 V rail's `tt/3.630V/27C` schematic shard,
uploaded at 09:13 and refused at every launch in the rail's second and third
attempts). The other 82 unrun units were never uploaded.

## Reproduce

From the repository root, with the pinned build and `~/.ciel`. The inputs
are this record's (byte-identical to the third window's, which this window's
submits read); a re-run submits into a fresh `--outdir`, as the `mktemp -d`
does:

```bash
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt "$@"; }
record=layout/temp_por_top/pex/records/20261226-085533-bdb01a69
scratch=$(mktemp -d)
common=(--deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel"
        --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
        --rename-declared-pins --flatten-schematic --format json)

# one unit per job, each request its own client
for name in ramp-3p630-sf125c ramp-3p300-fsn40c ramp-2p970-sfn40c ramp-3p630; do
  klt pex layout/temp_por_top/temp_por_top.gds "$record/pextb-grid/request-$name.json" "${common[@]}" \
    --backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only \
    -o "$scratch/$name.pex.spice" --outdir "$scratch/$name" --envelope-out "$scratch/$name.submit.json" &
done
wait
# a request whose submit finished is collected whole
for name in ramp-3p630-sf125c ramp-3p300-fsn40c ramp-2p970-sfn40c; do
  klt pex --attach "$scratch/$name/pex-submit.json" --format json
done
```

The input checks, which `compare_partial.py` also enforces:

```bash
control=layout/temp_por_top/pex/records/20261223-203840-fcec3c14
third=layout/temp_por_top/pex/records/20261226-022900-eb1de212
diff "$control/pextb-grid/tb-ramp.spice" "$record/pextb-grid/tb-ramp.spice"   # one line: reltol=1e-4
diff -qr "$third/pextb-grid" "$record/pextb-grid"   # identical
sha256sum layout/temp_por_top/pex/records/20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice   # bd495bf5...
```

A rail whose submit does not finish has no `klt pex` report; its legs are
collected one by one with `klt sim --attach <shard map> --collect-partial`,
and what did not run reads `lost_shard`
([`fleet/collect-legs.sh`](fleet/collect-legs.sh) does this, then
[`fleet/install-collected.py`](fleet/install-collected.py) places the files
as the harness reads them. The collector differs from the third window's in one
way: before reading any request it forwards every submit manifest (complete or
not), shard map and launch receipt, so no job id stays behind in the scratch
directory. The installer differs in three ways. A retry may restore a missing
report of a launched job, so completeness is required of the record with the collection
applied. And every job the record or the collection knows of (a report, a
manifest, a shard map or a launch receipt) must have a report answering for it
afterwards, or nothing is placed: a retry may fill in the same job's result,
but another job cannot replace an earlier attempt, aborted ones included. And
the result is validated with [`fleet/submits.tsv`](fleet/submits.tsv) beside it,
so one collection has to restore every launch the record lacks.
A rail is placed leg by leg whether or not its submit manifest is complete (its
sharded legs name a shard map there, not a job), and an incoming leg report that
ran as a job no placed report answers for refuses the collection. In both the
installer and the harness, each slot of a sharded report must name the shard
map's job for that slot, and a slot the report calls unlaunched must not be
launched in the map.
`python3 -I fleet/install-collected.py --selftest` replays these cases on
copies of this record. The third window's
[`fleet/test_collect.py`](../20261226-022900-eb1de212/fleet/test_collect.py)
replays that record's own two scripts on its archived files):

```bash
klt sim "$scratch/ramp-3p630/00-request-ramp-3p630.schematic-request.json" --backend batch \
  --hosts 15 --max-units-per-job 1 \
  --attach "$scratch/ramp-3p630/00-request-ramp-3p630/schematic/batch-shards.json" --collect-partial --format json
```

The harness needs no fleet access and no SPICE:

```bash
cd layout/temp_por_top/pex/records/20261226-085533-bdb01a69
python3 -I comparison/compare_partial.py --check              # re-derive and byte-compare
python3 -I comparison/compare_partial.py --selftest
python3 -I fleet/install-collected.py --selftest              # retry and job accounting
python3 -I ../../release_stability.py --check comparison/release-stability.tsv \
  grid-2p970-sfn40c/klt-pex.report.json grid-3p300-fsn40c/klt-pex.report.json \
  grid-3p630-sf125c/klt-pex.report.json schematic=grid-3p630-schematic.klt-sim.report.json
python3 -I comparison/compare_reltol.py --selftest             # the whole-grid harness, for the re-run
python3 -I fleet/build_submits.py <scratch> .                  # fleet/submits.tsv
```

`compare_reltol.py` derives the whole grid's three files once the three
rails' `klt pex` reports are collected into `grid-<rail>/klt-pex.report.json`.

## Scope

Nothing in the circuit, testbench, requests, tolerance, window or manifest
was changed from the earlier attempts, `release_stability.py` was used
unchanged, and no SPICE ran on this host in this record. The adds are the
collected reports, the harness changes named above and the fleet evidence.
No grid was run locally, none was adopted as the harness of record, and
nothing is graded: roadmap item 7 stays `unmet`.
