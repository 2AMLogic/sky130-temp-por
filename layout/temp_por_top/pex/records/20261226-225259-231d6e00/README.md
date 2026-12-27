# `reltol=1e-4` block PEX ramp grid from the discharged-node start, seventh submit window -- issue #454 (2026-12-26 to 2026-12-27)

**The grid did not run.** This record is the seventh attempt to run the three
per-rail ramp requests of the discharged-node control
([`../20261223-203840-fcec3c14/`](../20261223-203840-fcec3c14/README.md)) on
the batch fleet with `reltol=1e-4` on the testbench's `.options` line and
nothing else changed. From 22:53 to 00:19 UTC every launch the client
completed submit attempt was refused with `batch_no_capacity`: of 12 attempts
over three requests, 11 ended in a refusal and one was ended by this run, and
no unit of the grid's 90 was admitted. **No leg has a fleet result
from this window**, so the sixth window's reading stands
([`../20261226-195408-8c162f5e/`](../20261226-195408-8c162f5e/README.md)):
12 of the 45 extracted corners have a fleet result at this tolerance, 6
release and hold, 2 release and are taken back and 4 do not release, and the
other 33 have none. Which release classes change at those 33, whether
extracted PTAT stays between ground and the rail at 30 ms there, and whether
the schematic leg is unchanged beyond its 17 measured corners are all still
open. Roadmap item 7 stays `unmet`; the manifest and the signoff report are
not changed.

What is new here is on two sides.

- **Inputs.** Twenty-eight one-corner requests for the corners whose control
  class on the extracted leg is `sustained_release`, each its rail's request
  narrowed in `process` and `temperature_c` alone, as the fifth window's
  thirteen are. With those thirteen, every corner but the four always-failing
  ones, which ran in the third and fourth windows, now has a one-corner
  request on file, so no corner of the grid depends on the fleet admitting a
  rail whole.
- **Holds in the ledger.** The provisioner's read-only `status` read, taken
  six times between 23:56 and 00:18 UTC, shows **the same four `armed`
  `request-` holds in every read, 32 vCPU each, 128 of the 224 vCPU budget**,
  the oldest written on 2026-12-25 02:06 UTC. Their job states read `done`,
  `failed`, `unknown` and `unknown`. Three are those of 2AMLogic/2am#10366
  (open, operator-held); the fourth was written on 2026-12-26 07:05 UTC and is
  not in that issue's table. While those four are held, a launch fits only
  when 64 vCPU or less is running and no other launch is counted; the
  inventory read 96 or 112 vCPU in use in 65 of its 84 reads and 64 in 3, and
  in the same hours the fleet listed nineteen other clients' sim jobs for the
  first time and none of this run's. The refusals give the in-flight vCPU in
  aggregate, so the reads do not attribute all of it (below). The six windows
  before this one cited 2AMLogic/2am#10251, closed, for the holds their
  refusals counted.

| file | what |
|---|---|
| [`pextb-grid/`](pextb-grid/) | the inputs: [`tb-ramp.spice`](pextb-grid/tb-ramp.spice) is the control's testbench with `reltol=1e-4` appended to its `.options` line (`sha256:c0dc93f0...`), the three `request-ramp-<rail>.json` are the control's, the thirteen `request-ramp-<rail>-<corner>.json` of the fifth and sixth windows are byte-identical copies, and twenty-eight more `request-ramp-<rail>-<corner>.json` are new: each its rail's request narrowed in `process` and `temperature_c` alone |
| [`preflight/`](preflight/) | the first attempt's one-corner local pre-flight at `tt/3.300V/27C`, **copied, not re-run**: same pinned build, same inputs, same corner, so the same deck. Its README section there says what it shows |
| [`comparison/compare_partial.py`](comparison/compare_partial.py) | the harness for a grid the fleet did not admit whole, the sixth window's, changed in its docstrings alone. It derives nothing here: it refuses a record with no report (`no report to read`). `--selftest` and `--exercise-on-control` pass |
| [`comparison/compare_reltol.py`](comparison/compare_reltol.py) | the whole-grid harness, the sixth window's, changed in its `SUPPLEMENTARY` table (the forty-one one-corner requests), its input-origin record, its request-path check (the sixth window's path is accepted only for a byte-identical file there), its docstring and its selftest. It has not been run on a whole grid. `--selftest` and `--exercise-on-control` pass |
| [`fleet/`](fleet/) | what the fleet did and how it was driven: [`submits.tsv`](fleet/submits.tsv), every attempt with its result; `submit-error-*.json`, the first refusal of each request in full; [`klt-stderr/`](fleet/klt-stderr/), the client's stderr of every attempt, envelope included; [`fleet-condition.txt`](fleet/fleet-condition.txt), the `klt sim --list-jobs` inventory about once a minute; [`fleet-holds.txt`](fleet/fleet-holds.txt) and [`fleet-status/`](fleet/fleet-status/), the provisioner's `status --json` about once every five minutes, each read whole; [`timelines/`](fleet/timelines/), every request's timeline and the four chain logs; and the submit, chain and monitor scripts |

## Inputs: the sixth window's seventeen unchanged, twenty-eight one-corner requests added

`diff` of the testbench against the control's is one line:

```
24c24
< .options method=gear trtol=50
---
> .options method=gear trtol=50 reltol=1e-4
```

The three `request-ramp-<rail>.json` are the control's (`cmp` is silent on
each), and `diff -qr` of this record's `pextb-grid/` against the sixth
window's is twenty-eight lines, each `Only in` naming one new
`request-ramp-<rail>-<corner>.json`: nothing the sixth window committed
differs, so `uic`, `method=gear`, `trtol=50`, the stimulus, the thresholds,
the 30 ms window, the nine measurement cards, the 3000 s unit timeout and
`keep_artifacts` are the control's. **The twenty-eight new requests are the
corners whose control class on the extracted leg is `sustained_release`**,
which until now had no input but a whole rail: each is its rail's request
narrowed in `process` and `temperature_c` alone, as the fifth window's
thirteen are, and the harness checks every one of the forty-one against its
rail, ran or not (`check_inputs`, shared by both harnesses; a missing file is
refused by name). With the thirteen, the forty-one cover every corner but the
four always-failing ones, which ran in the third and fourth windows and are
not re-submitted.

The twenty-eight, by rail:

| Rail | Corners whose control class on the extracted leg is `sustained_release` |
|---|---|
| 2.970 V | `ff/125C`, `fs/-40C`, `fs/27C`, `fs/125C`, `sf/27C`, `sf/125C`, `ss/27C`, `ss/125C`, `tt/-40C`, `tt/27C` |
| 3.300 V | `ff/125C`, `fs/27C`, `fs/125C`, `sf/27C`, `sf/125C`, `ss/-40C`, `ss/27C`, `tt/-40C`, `tt/27C`, `tt/125C` |
| 3.630 V | `ff/27C`, `ff/125C`, `fs/-40C`, `fs/27C`, `fs/125C`, `ss/27C`, `ss/125C`, `tt/27C` |

One of them, `tt/3.300V/27C`, is the corner whose only measurement at this
tolerance is the first window's local pre-flight, copied under
[`preflight/`](preflight/).

Every submit of this window ran the extraction on this host before uploading,
and each of the three produced the control's committed netlist
(`sha256:bd495bf5...`,
[`../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice`](../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice));
the flattened schematic DUT each staged is the committed one, and each
generated deck is the committed testbench with its DUT include rewritten and
nothing else. No worker staged either: no unit was launched.

## The fleet: 0 of 90 units admitted between 22:53 and 00:19 UTC

Client klt `0.10.1.dev489+gae519b7923a1` (`ae519b7923a1`, the
`layout/pdk.json` pin, via `uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7"`),
`--pdk-root ~/.ciel`, `--deck sky130 --pdk sky130A --top temp_por_top --pins
VDD,VSS,PTAT,CTAT,RESETn --rename-declared-pins --flatten-schematic`,
`--backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only`,
one unit per job. Nothing ran on a worker, so there is no runner version,
AMI or PDK stamp of this window to report.

**Every refusal has the same shape.** Eleven attempts ended in a refusal,
each after six launch attempts across its 600 s budget. All eleven name
**64 vCPU under 2 durable request(s) of finished job(s)**. The provisioner
named 80 or 96 vCPU already running and 128 or 160 vCPU in flight; six
refusals name no other launch and five name 1 to 4 (32 to 128 vCPU); the vCPU
left for a launch was -144 to 0, never positive, and exactly 0 in five. The
two refusals of `tt/2.970V/-40C`, at 00:07:58 and 00:18:40 UTC, the last of
the window, read alike; the first is committed in full as
[`fleet/submit-error-2p970-ttn40c-attempt1.json`](fleet/submit-error-2p970-ttn40c-attempt1.json):

```
96 vCPU already running + 128 vCPU in flight (launches admitted but not yet
in the inventory, 2am#9936) + 64 vCPU of it under 2 durable request(s) of
finished job(s) — diagnostic only, still counted (2am#10251) + 1 instance(s)
of up to 32 vCPU exceeds BATCH_MAX_VCPU=224, and only 0 type(s) fit the 0
vCPU left (floor 2) — the spot quota is shared with ci-spot (batch-fleet.md
§vCPU budget) (capacity wait budget of 600s exhausted after 6 launch
attempt(s))
```

**Four armed holds in the sampled interval.** The envelopes give the in-flight
vCPU only in aggregate; the one owner they name is the 64 vCPU under two
durable requests of finished jobs. The provisioner's own `status --json`
lists reservations: in each of the six reads under
[`fleet/fleet-status/`](fleet/fleet-status/) (23:56:28 to 00:18:08 UTC) the
reservations that are not waiting launches are these four, with the same ids,
jobs and states every time, and nothing else except in the last read one
`request-` hold twenty seconds old:

| request hold, written | job | job state | gate | vCPU |
|---|---|---|---|---:|
| `request-2026-12-25T02:06:26Z...`, 2026-12-25 02:06:28 UTC | `klt-sim-462908d2e9bc` | `unknown` | `armed` | 32 |
| `request-2026-12-25T13:23:23Z...`, 2026-12-25 13:23:27 UTC | `klt-sim-6fae6101b8f5` | `done` | `armed` | 32 |
| `request-2026-12-25T21:51:31Z...`, 2026-12-25 21:51:35 UTC | `klt-sim-afdb52ff84a3` | `failed` | `armed` | 32 |
| `request-2026-12-26T07:05:28Z...`, 2026-12-26 07:05:38 UTC | `klt-sim-1d2a010f62be` | `unknown` | `armed` | 32 |

The oldest reservation each read reports is the first of these,
`2026-12-25T02:06:28Z`. The first three rows are the table of
2AMLogic/2am#10366; the fourth is not in it. The job states are as the reads
give them: one `done`, one `failed` and two `unknown`, and whether the
`unknown` jobs have ended is not established here. While the four are held,
96 vCPU running fills the budget exactly (96 + 128 = 224), and a launch fits
only when 64 vCPU or less is running and no other launch is counted.

**What the reads do not cover.** They begin at 23:56:28 UTC. Two refusals
before that, at 23:25:39 and 23:36:29 UTC, counted 160 vCPU in flight, 32
more than the four holds; the second names no other launch with unconfirmed
admission. That 32 vCPU is not attributed here, and nothing shows what made
up the in-flight figure of any refusal before the first read.

**The inventory.** The 84 reads of
[`fleet/fleet-condition.txt`](fleet/fleet-condition.txt), 22:53:32 to
00:19:31 UTC, read 112 vCPU in use in the first nine (to 23:01:44 UTC), 96 in
56, 80 in 16 and 64 in 3 (23:18:45, 23:19:53 and 23:32:55 UTC), on 4 to 6
instances of the cap of 50. That summary's headroom (224 less the vCPU in
use) does not count the reservations; the provisioner's read does, and read
`vcpus_reserved` 128 to 256 against the same budget.

**Other clients were admitted throughout.** The same ledger shows other
clients' launches waiting in the same hours: four, four, two and one
`klt-sim` jobs of other clients were waiting reservations in the reads at
23:58:36, 00:08:22, 00:13:14 and 00:18:08 UTC, one of them
(`klt-sim-d12976607951`) in the first and the last of those, and another
(`klt-sim-f137debe8ec6`) waiting at 23:58:36 and a hold twenty seconds old
at 00:18:08. The `klt sim --list-jobs` inventory first lists nineteen other
sim jobs between 23:19:53 and 00:18:32 UTC, and the six `status` reads hold
nine sim instances of other clients with launch times from 23:33:33 to
00:17:07 UTC. No job of this record appears in any read's reservations, and
none of the 66 launch attempts counted by this run's eleven refusals was
admitted.

| Request | Attempts (UTC) | Result |
|---|---|---|
| `ramp-2p970-ff27c` | 2: 22:53:17, 23:04:00 | `batch_no_capacity` at both (23:03:44, 23:14:32 UTC); no unit launched |
| `ramp-2p970-tt125c` | 8: 22:53:17, 23:04:00, 23:15:00, 23:25:54, 23:36:41, 23:47:30, 23:58:12, 00:08:48 | attempt 2 ended by this run at 23:05:57 UTC (below); `batch_no_capacity` at the other seven (23:03:44, 23:25:39, 23:36:29, 23:47:13, 23:57:54, 00:08:38, 00:19:11 UTC); no unit launched |
| `ramp-2p970-ttn40c` | 2: 23:57:35, 00:08:14 | `batch_no_capacity` at both (00:07:58, 00:18:40 UTC); no unit launched |
| the other 41 requests | none | not reached: each chain starts its next request only when the previous one's submit has exited 0, and none did |

**How the window was run.** Two chains started at 22:53:17 UTC, one client
each: `ff/2.970V/27C`, then `ff/3.300V/-40C` and `ss/3.630V/-40C` in the
first; `tt/2.970V/125C`, then `ss/3.300V/125C` in the second. Both clients
started in the same second, and both were refused at 23:03:44 after 627 s
with the same figures. Suspecting that two clients waiting at once counted
each other's launch, this run wrote a `STOP` file at 23:05:51 and ended the
second chain's client at 23:05:57 with `SIGTERM` to the pinned client's
process tree, 117 s into its second attempt; its runner logged `exit=143`,
it launched nothing, and both scripts then recorded their own stops (the
runner at 23:06:16, the chain loop at 23:05:57). The first chain's second
attempt ran on alone to its refusal at 23:14:32 and stopped at the `STOP`
boundary at 23:14:46; its two later requests were never started.

The `STOP` was removed at 23:14:50 and one chain started at 23:15:00, on
`tt/2.970V/125C` first and then the other three `uic`-failing corners with no
fleet result, then the twenty-eight. At 23:56 the first `status` read showed
the four armed holds and no reservation of this run: 128 vCPU was held by
others, so the suspicion was judged unsupported (the read does not cover the
refusals at 23:03), and a second
chain was started at 23:57:35 from the far end of the list, `tt/2.970V/-40C`
first, so that the two could not reach the same request. A `STOP` was
written at 00:12:37 UTC; each runner stopped at its next boundary after its
attempt in flight had ended (00:18:57 and 00:19:23 UTC), and no new attempt
was started after 00:08:48. **Twelve attempts, no launch.** Whether one
client or two changes a launch's chance is not measured: two were refused
for 627 s, one for the next 52 minutes and two again for the last 22.

The rails were not submitted in this window. A rail's fifteen schematic
shards precede its first extracted unit, the fleet has not admitted a rail
whole in six windows, and under this budget a rail would have spent its
admissions, if any, on schematic legs of corners already measured or now
covered by a one-corner request. Nothing ran locally in place of the fleet,
and no tolerance, window or request was changed to finish anything. Nothing
was written or released on the fleet by this run.

## Result: none

Every leg of the grid is `not_run` in this window. No `klt pex` and no `klt
sim` report was collected, so [`comparison/`](comparison/) holds no table:
`compare_partial.py` refuses to derive from a record without a report. The
cross-window state is the sixth window's
[`partial-comparison.tsv`](../20261226-195408-8c162f5e/comparison/partial-comparison.tsv)
and is not changed here. Of the grid's 90 units, 29 distinct ones have a
fleet result at this tolerance, all from earlier windows: 17 schematic
corners and 12 extracted legs.

## What this establishes

1. **The inputs of a one-corner re-run are complete.** Forty-one one-corner
   requests are committed, each checked by both harnesses against its rail,
   and with the third and fourth windows' they cover all 45 corners. The
   next window needs no rail to be admitted whole.
2. **Four holds occupy more than half the budget.** The inventory read 4 to 6
   instances of a cap of 50 all window. In the sampled interval, 23:56 to
   00:18 UTC, four `armed` `request-` holds reserve 128 of 224 vCPU, the oldest
   written on 2026-12-25 02:06 UTC; while they are held, 96 vCPU of running
   jobs exhaust the budget. The fleet went on admitting other clients' jobs
   in the same hours (above); what it did not do in this window is admit one
   of this run's. 2AMLogic/2am#10366, open and operator-held, tracks three of
   the holds.
3. **Nothing about the circuit is measured here.** No deck ran. The sixth
   window's findings and their limits stand as written.

## What stays open

- **The 33 extracted legs with no fleet result at this tolerance**: the five
  `uic`-failing corners whose requests never launched (`ff/27C` and
  `tt/125C` at 2.970 V; `ff/-40C` and `ss/125C` at 3.300 V; `ss/-40C` at
  3.630 V) and the 28 whose control class is `sustained_release`. All 33 now
  have a one-corner request on file.
- **The release of the four holds**, and why a fourth followed the three
  that #10366 lists: outside this repository.
- **What gives a launch its turn.** In the same ledger other clients'
  launches were admitted throughout the window, and one kept a waiting
  reservation for at least twenty minutes, while none of this run's was.
  This run's attempts were each a fresh launch with a 600 s budget, as the
  issue and the host rule specify, and each held six launch attempts. Whether
  a longer wait, or a different retry cadence, would change a launch's turn
  is not measured here, and this run did not change the budget.
- **Whether one client or two matters** (above).
- Everything the sixth window left open about the classes, the recoveries
  and PTAT at 30 ms.

## Disclosure

- **No `klt pex` report was collected in this window**, so this record has no
  `body_bias.status` or `extraction.model` of its own to disclose. The
  inputs are the sixth window's; its reports' disclosure holds for any run
  of them: `body_bias.status: biased` and the lumped-RC `extraction.model`
  text, as its README quotes them. This window's three extractions produced
  the control's committed netlist.
- **Client against pin.** Every submit ran the pinned build. No collection
  ran, so no report carries a collector's commit.
- **Inventory reads.** `fleet/fleet-condition.sh` ran the pinned `klt` inside
  its `timeout`. `fleet/fleet-holds.sh`, and the first `status` read taken by
  hand, ran the host's checkout of the provisioner
  (`batch-fleet-provision.sh status --json`, read-only) at 2AMLogic/2am
  `e3c1bff0c`. Neither monitor writes to the fleet.
- **The pre-flight is a copy.** The 12 files under `preflight/` are the first
  attempt's, byte for byte. They were not produced by this run.
- **Nothing here is graded.**

## Not committed

The run directories of the three submits (the flattened schematic DUT and
extracted copies each produced, byte-identical to the committed ones), the
stdout of every attempt (empty), the `--envelope-out` files of the attempts
after the first of each request (each attempt's envelope is in its stderr
under `fleet/klt-stderr/` and its message in `fleet/submits.tsv`), and the
monitors' stderr stayed in the run's scratch directory.

Fleet jobs of this record that were uploaded and never launched, one per
attempt: `klt-sim-957acac77b54` and `klt-sim-30dbc2d041c3` (`ff/2.970V/27C`);
`klt-sim-c2bd8ecc2b6a`, `klt-sim-d08a376cc76a`, `klt-sim-6c1a67b48aed`,
`klt-sim-6f6456565fc6`, `klt-sim-14a28733a19a`, `klt-sim-f6f6b438a743`,
`klt-sim-52e243ac9da0` and `klt-sim-b040662dea0e` (`tt/2.970V/125C`);
`klt-sim-039cb80080b4` and `klt-sim-2af7bf3dbb0c` (`tt/2.970V/-40C`). Each
attempt uploads its job afresh, so these are twelve jobs for three units,
the schematic legs of those corners; the other 87 units were never uploaded.

## Reproduce

From the repository root, with the pinned build and `~/.ciel`. The inputs
are this record's; a re-run submits into a fresh `--outdir`, as the `mktemp -d`
does:

```bash
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt "$@"; }
record=layout/temp_por_top/pex/records/20261226-225259-231d6e00
scratch=$(mktemp -d)
common=(--deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel"
        --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
        --rename-declared-pins --flatten-schematic --format json)

# one corner, both legs, one unit per job; a request whose submit finishes is collected whole
klt pex layout/temp_por_top/temp_por_top.gds "$record/pextb-grid/request-ramp-<rail>-<corner>.json" "${common[@]}" \
  --backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only \
  -o "$scratch/ramp-<rail>-<corner>.pex.spice" --outdir "$scratch/ramp-<rail>-<corner>" \
  --envelope-out "$scratch/ramp-<rail>-<corner>.submit.json"
klt pex --attach "$scratch/ramp-<rail>-<corner>/pex-submit.json" --format json
```

`fleet/submit-request.sh` is the loop around one submit (retry a refused
request, then `--attach`), `fleet/chain-requests.sh` runs requests one client
at a time per chain, `fleet/fleet-condition.sh` reads the inventory about
once a minute and `fleet/fleet-holds.sh` the provisioner's inventory about
once every five minutes. `fleet/build_submits.py` derives the ledger from the
scratch directory, labels an attempt only for a request it names and refuses
to replace a recorded attempt. The input checks, which `compare_partial.py`
also enforces:

```bash
control=layout/temp_por_top/pex/records/20261223-203840-fcec3c14
sixth=layout/temp_por_top/pex/records/20261226-195408-8c162f5e
diff "$control/pextb-grid/tb-ramp.spice" "$record/pextb-grid/tb-ramp.spice"   # one line: reltol=1e-4
for rail in 2p970 3p300 3p630; do cmp "$control/pextb-grid/request-ramp-$rail.json" "$record/pextb-grid/request-ramp-$rail.json"; done   # identical
diff -qr "$sixth/pextb-grid" "$record/pextb-grid"   # twenty-eight lines, each "Only in" a new one-corner request
sha256sum layout/temp_por_top/pex/records/20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice   # bd495bf5...
```

The harness needs no fleet access and no SPICE:

```bash
cd layout/temp_por_top/pex/records/20261226-225259-231d6e00
python3 -I comparison/compare_partial.py            # FAIL: no report to read
python3 -I comparison/compare_partial.py --selftest
python3 -I comparison/compare_partial.py --exercise-on-control
python3 -I comparison/compare_reltol.py --selftest     # the whole-grid harness, for the day a rail is admitted whole
python3 -I comparison/compare_reltol.py --exercise-on-control
python3 -I fleet/install-collected.py --selftest      # retry and job accounting; its restore cases are skipped, no fixture
python3 -I fleet/build_submits.py <scratch> .         # fleet/submits.tsv
```

`compare_partial.py` derives the three files once a one-corner request's
`klt pex` report is placed as `grid-<name>/klt-pex.report.json` with its
submit manifest, as `fleet/collect-legs.sh` and `fleet/install-collected.py`
do, and `--check` then re-derives and byte-compares them.

## Scope

Nothing in the circuit, testbench, rail requests, tolerance, window or manifest
was changed from the earlier attempts, `release_stability.py` was used
unchanged, and no SPICE ran on this host in this record. The adds are the
twenty-eight one-corner requests, the two harnesses with the changes named
above, and the fleet evidence. No grid was run locally, none was adopted as
the harness of record, and nothing is graded: roadmap item 7 stays `unmet`.
