# `reltol=1e-4` block PEX ramp grid, second submit window -- issue #454 (2026-12-24)

**The grid did not run.** This record is the second attempt to run the
three per-rail ramp requests of the discharged-node control
([`../20261223-203840-fcec3c14/`](../20261223-203840-fcec3c14/README.md)) on
the batch fleet with `reltol=1e-4` on the testbench's `.options` line and
nothing else changed. The inputs are the first attempt's
([`../20261224-011435-61569929/`](../20261224-011435-61569929/README.md)),
byte for byte. From 07:49:06 to 09:30:25 UTC every launch the client
requested was refused with `batch_no_capacity`: in 49 attempts over seven
requests no unit of the grid's 90 was admitted, and none of the eight
one-corner units beside it. **No class
table exists for this tolerance.** Which release classes change, how the
four always-failing corners behave, whether extracted PTAT stays between
ground and the rail at 30 ms and whether the schematic leg is unchanged
are all still open, as they were after the first attempt. Roadmap item 7
stays `unmet`; the manifest and the signoff report are not changed.

What is new here is the reason. The refusals are not a full fleet: in 40
of the 49 the provisioner counted **0 vCPU already running**, which is
every refusal from 08:34:46 UTC on. The batch fleet's admission
ledger is the cause, and it is tracked outside this repository:
**2AMLogic/2am#10172** (waiting launches refuse each other) and
**2AMLogic/2am#10101** (stale admission holds that were never released).
Section "The fleet's admission ledger" below gives the ledger as this
run read it. Issue #454 is parked on those two.

| file | what |
|---|---|
| [`pextb-grid/`](pextb-grid/) | the inputs. [`tb-ramp.spice`](pextb-grid/tb-ramp.spice) and the three `request-ramp-<rail>.json` are the first attempt's, byte for byte. The four `request-ramp-<rail>-<corner>.json` are new: each rail's request narrowed to one of the four corners that fail under every start tried, so that a fleet admitting few launches would spend them on those corners first. `compare_reltol.py` accepts each as a `SUPPLEMENTARY` run when its report is committed beside it |
| [`preflight/`](preflight/) | the first attempt's one-corner local pre-flight at `tt/3.300V/27C`, **copied, not re-run**: same pinned build, same inputs, same corner, so the same deck. Its README section there says what it shows |
| [`fleet/`](fleet/) | what the fleet did: [`submits.tsv`](fleet/submits.tsv), every attempt with its result; `submit-error-*.json`, the first refusal's envelope per request in full, and `klt-stderr-*-attempt1.txt`, the client's stderr for the same; [`admission-ledger.tsv`](fleet/admission-ledger.tsv), the ledger at 09:31:44 UTC; [`shard-maps/`](fleet/shard-maps/), the three rails' maps as last written, 0 of 15 shards launched on each; the scripts that derive the table and the ledger summary, and the submit loop and fleet-condition collector as run (the collector's output is [not committed](#not-committed)) |
| [`comparison/compare_reltol.py`](comparison/compare_reltol.py) | the first attempt's harness, unchanged. It has not been run on the grid: there are no grid reports. `--selftest` passes; `--exercise-on-control` shows the derive path runs |

## The submit window: every launch refused, none admitted

Client klt `0.10.1.dev489+gae519b7923a1` (`ae519b7923a1`, the
`layout/pdk.json` pin), KLayout 0.30.14, `--pdk-root ~/.ciel` (open_pdks
`f6eeac7dad08...`), `--deck sky130 --pdk sky130A --top temp_por_top
--pins VDD,VSS,PTAT,CTAT,RESETn --rename-declared-pins --flatten-schematic`,
`--backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only`,
one unit per job. Each attempt of the three rails waited out its 600 s
budget on the launch of its first shard and failed `batch_no_capacity`
after five or six launch attempts (eight and 41 of the 49); the first
shard is `tt/<rail>/-40C` on the schematic leg, and no rail got past it.
The four one-corner requests, two units each, failed the same way on
their schematic leg. All 49 refusals name the schematic side: no
extracted leg was ever submitted.

| Request | Attempts (UTC) | Result |
|---|---|---|
| `ramp-2p970` | 9: 07:49:06, 07:59:43, 08:10:30, 08:23:41, 08:35:12, 08:46:21, 08:57:25, 09:08:21, 09:19:15 | `batch_no_capacity` at each of 9 attempts; 0 unit(s) launched by the request; the refusal named 0/16 vCPU running and 256 to 800 vCPU in flight |
| `ramp-3p300` | 9: 07:49:08, 07:59:45, 08:10:32, 08:23:53, 08:35:17, 08:46:22, 08:57:37, 09:08:34, 09:19:31 | `batch_no_capacity` at each of 9 attempts; 0 unit(s) launched by the request; the refusal named 0/16 vCPU running and 256 to 832 vCPU in flight |
| `ramp-3p630` | 9: 07:49:10, 07:59:47, 08:10:34, 08:24:05, 08:35:42, 08:46:36, 08:57:47, 09:08:29, 09:19:31 | `batch_no_capacity` at each of 9 attempts; 0 unit(s) launched by the request; the refusal named 0/16 vCPU running and 288 to 768 vCPU in flight |
| `ramp-2p970-sfn40c` | 6: 08:24:17, 08:35:43, 08:46:58, 08:58:27, 09:09:01, 09:19:56 | `batch_no_capacity` at each of 6 attempts; 0 unit(s) launched by the request; the refusal named 0 vCPU running and 544 to 864 vCPU in flight |
| `ramp-3p300-fsn40c` | 6: 08:24:29, 08:35:55, 08:47:08, 08:57:39, 09:08:42, 09:19:36 | `batch_no_capacity` at each of 6 attempts; 0 unit(s) launched by the request; the refusal named 0 vCPU running and 480 to 992 vCPU in flight |
| `ramp-3p630-sfn40c` | 5: 08:24:41, 08:36:02, 08:47:27, 08:59:03, 09:10:04 | `batch_no_capacity` at each of 5 attempts; 0 unit(s) launched by the request; the refusal named 0 vCPU running and 448 to 864 vCPU in flight |
| `ramp-3p630-sf125c` | 5: 08:24:53, 08:36:12, 08:47:40, 08:59:17, 09:10:19 | `batch_no_capacity` at each of 5 attempts; 0 unit(s) launched by the request; the refusal named 0 vCPU running and 704 to 1024 vCPU in flight |

Every refusal has the same shape; the first, at 07:59:23 UTC
([`fleet/submit-error-2p970-attempt1.json`](fleet/submit-error-2p970-attempt1.json)):

```
16 vCPU already running + 352 vCPU in flight (launches admitted but not yet
in the inventory, 2am#9936) + 1 instance(s) of up to 32 vCPU exceeds
BATCH_MAX_VCPU=224, and only 0 type(s) fit the -144 vCPU left (floor 2)
(capacity wait budget of 600s exhausted after 6 launch attempt(s))
```

Across the 49 refusals the provisioner named 0 to 16 vCPU running and 256
to 1024 vCPU in flight; the vCPU it reported left for a launch was -48 to
-800, never positive.

**How the window was run.** The first three rounds (07:49 to 08:21) ran
the three rails side by side. Because three clients started within four
seconds of each other poll the budget together, and a launch counts the
other waiting launches' holds, the loops were restarted at 08:23 with
twelve seconds between clients and the four one-corner requests added:
seven clients, each on its own request, each attempt waiting 600 s. One
client was stopped by hand at 08:21:3x UTC between its reservation and its
refusal: the 3.630 V rail's first shard was left marked `launching` with
no launch made (the ledger shows its hold released at 08:21:34 and no
`request-` record, and the job has no status). Its map entry was returned
to the `submitted` state the map had held at 08:21:05, from the copy taken
then, so that the re-run could launch it. That shard was then refused
like the others. No unit ran locally in place of the fleet, and no
tolerance, window or request was changed to finish anything.

## The fleet's admission ledger

The provisioner admits a launch when the vCPU running, plus the vCPU
held by every other launch that is deciding or has not yet appeared in
the inventory (2am#9936), plus its own request fits `BATCH_MAX_VCPU=224`.
A hold is 32 vCPU whatever the instance requested. This run only read
the ledger and the inventory (`klt sim --list-jobs`, `s3api
list-objects-v2`, and `launch` dry runs with no `--apply`); nothing was
written or released by it.

**Nothing running, by the refusals' own count.** Each refusal names the
vCPU the provisioner found running
([`fleet/submits.tsv`](fleet/submits.tsv), `message` column). It was 16
in the 9 refusals that ended by 08:21:02 UTC and **0 in all 40 that ended
from 08:34:46 UTC on**, across all seven requests, while the same messages
name 256 to 1024 vCPU in flight. These are readings at the moments of
refusal, not a continuous inventory: no inventory time series is committed
with this record.

**Five holds a day old never released.** At 09:31:44 UTC, after the last
attempt, the ledger held 23 holds with no `released` twin
([`fleet/admission-ledger.tsv`](fleet/admission-ledger.tsv)): five durable
`request-` holds from 2026-12-23 and eighteen dated holds written in the
seconds before the read. The five are

| job | hold written (UTC) | age at 09:31:44 |
|---|---|---:|
| `klt-sim-4ea24eae8993` | 2026-12-23 06:20:08 | 27.2 h |
| `klt-sim-b5ae88a7b177` | 2026-12-23 11:23:18 | 22.1 h |
| `klt-sim-aed787c617b3` | 2026-12-23 15:23:46 | 18.1 h |
| `klt-sim-9a48109ac36a` | 2026-12-23 16:19:53 | 17.2 h |
| `klt-sim-c8b56128979b` | 2026-12-23 22:42:54 | 10.8 h |

These are the five the 2am#10172 thread named at 02:45 UTC the same day. A durable hold has
no TTL; together they reserve 160 of the 224 vCPU, so 64 vCPU remain for
everything running and every waiting launch. With at most two waiting
launches able to fit and 18 asking, each refused the others, and none was
admitted: by the provisioner's own count nothing was running in the later
refusals, and launches were refused all the same. None of the 23
holds was this run's: its clients had exited. That is the condition
2AMLogic/2am#10172 describes, on top of the unreleased holds
2AMLogic/2am#10100 closed and **2AMLogic/2am#10101** (open,
`loom:operator`) is to release.

**A dry run at an open moment** (observed during the window; the dry-run
output is not committed). At 08:16:07 UTC a read-only `launch`
of this record's `klt-sim-3fac3bf05d9d` (no `--apply`) found 16 vCPU
running and 192 vCPU in flight and would have been admitted, narrowed to
the four 16-vCPU types that fit the 16 vCPU left; at 08:15:51 and
08:17:02 the same read was refused with 384 and 448 vCPU in flight. The
window for a launch is a few seconds wide and closes when two others
are deciding. This run's clients, polling at the provisioner's 15 to 60 s
backoff, did not land in one.

## What this establishes

1. **The `reltol=1e-4` grid is still not run**, after a second window of
   101 minutes and 49 attempts over seven requests: 0 of 90 units
   admitted, 0 of the 8 one-corner units.
2. **The refusals are the batch fleet's admission ledger, not this grid.**
   40 of the 49 refusals counted 0 vCPU already running;
   160 of its 224 vCPU are reserved by five holds 10 to 27 hours old that
   were never released, and waiting launches' holds refuse each other in
   the remaining 64. Tracked at 2AMLogic/2am#10172 and
   2AMLogic/2am#10101.
3. **The inputs are unchanged and ready.** `diff` against the first
   attempt's testbench and requests is empty; the extraction of each
   submit produced the control's committed netlist (`sha256:bd495bf5...`),
   as read from the submits' run directories, which are
   [not committed](#not-committed).

## What stays open

- **Every question the issue puts to the grid**: which release classes
  change, how `sf/2.970V/-40C`, `fs/3.300V/-40C`, `sf/3.630V/-40C` and
  `sf/3.630V/125C` behave, whether extracted PTAT stays between ground and
  the rail at 30 ms, and whether the schematic leg releases and holds at
  45 of 45.
- **Whether the two corners of the first attempt represent the grid.**
  Two corners cannot say so, and one tolerance step does not show
  convergence either way.
- **When the fleet admits a 90-launch submit again.** The discharged-node
  control's 30 launches were admitted over 24 minutes on 2026-12-23 at
  21:10 UTC, with four of these five holds already in the ledger, when no
  other sweep was submitting. So the ledger alone does not make the grid
  impossible; it makes it impossible while other launches are waiting.
  Whether that recurs is the fleet's condition to clear.

## Disclosure

- **No `klt pex` or `klt sim` report exists in this record**: no unit
  ran, so there is no `body_bias` or `extraction` block to disclose for it.
  The control's reports it would be compared with read
  `body_bias.status: biased` (0 unbiased devices, nets or PMOS body nets)
  and the lumped-RC `extraction.model` quoted in its README.
- **Client against pin.** The client is the pinned build: `klt version
  --format json` reads `0.10.1.dev489+gae519b7923a1`, git commit
  `ae519b7923a1`, KLayout 0.30.14, the `layout/pdk.json` pins. The
  committed stderr of each first attempt
  (for example [`fleet/klt-stderr-3p630-attempt1.txt`](fleet/klt-stderr-3p630-attempt1.txt))
  holds the split notice, the job upload line and the refusal envelope, and
  no engine warning.
- **Fleet against client.** Nothing ran on the fleet, so there is no
  fleet-to-client comparison in this record. The runner the one admitted
  unit of the first attempt used (klt `0.10.0`, `match`, ngspice-47) is the
  image any later run will use.
- **The pre-flight is a copy.** The 12 files under `preflight/` are the
  first attempt's, byte for byte, and their values are quoted there. They
  were not produced by this run.
- **Ledger reads.** The ledger was
  read with the `batch-runner-submit` profile from this host, through
  `s3api list-objects-v2` and `klt sim --list-jobs`. The bucket name is
  redacted in the committed files, as the client redacts it.
- **Nothing here is graded.**

## Not committed

The output of [`fleet/fleet-condition.sh`](fleet/fleet-condition.sh), a
`fleet-condition.log` of the inventory and the ledger about once a minute,
was never committed (`.gitignore` excludes `*.log`) and was not recovered
from the scratch directory, so nothing in this record rests on it. The
outputs of the `launch` dry runs are not committed either. The raw ledger
listings (about 33 000 keys each), the per-minute
reservation key files, the run directories of the seven submits (the
flattened schematic DUT and extracted copies each produced, all
byte-identical to the committed ones), the stdout of every attempt
(empty) and the stderr and envelopes of every attempt after the first of
each request, which differ from the first in their figures only (every
attempt's full message is in `fleet/submits.tsv`), stayed in the run's
scratch directory. The
job ids of this run are the three rails' first shards
(`klt-sim-3fac3bf05d9d`, `klt-sim-b6accbf609c8`, `klt-sim-1860faf7b8ae`),
uploaded at 07:26 UTC by a builder step that was stopped before its first
launch answered and reused by this run (uploaded, launch refused, never
started), and the four one-corner schematic legs' jobs
(`klt-sim-69bda1a9c8ac`, `klt-sim-3496e7ad3ae5`, `klt-sim-e6704fbe6fa9`,
`klt-sim-f3815ba4e947`: the same). The other 87 shards of the rails were
never uploaded. After the window all seven were cancelled with `klt sim
--cancel` (09:38 UTC) so that no later launch could start them: each now
reads `cancelled` in its status. A later run submits into a fresh
`--outdir`, as the Reproduce section's `mktemp -d` does; a shard map
pre-records its job ids, so a re-run from this run's scratch directory
would meet the cancelled jobs.

## Reproduce

The inputs are the first attempt's; its Reproduce section's commands
apply unchanged with `record` set to this directory. The submit loop as
run is [`fleet/submit-loop.sh`](fleet/submit-loop.sh) (`DEADLINE_EPOCH`
stops new attempts). The table and the ledger summary need no fleet
access:

```bash
cd layout/temp_por_top/pex/records/20261224-072800-b2f711a8
python3 -I comparison/compare_reltol.py --selftest
python3 -I comparison/compare_reltol.py --exercise-on-control   # not evidence
# from the run's scratch directory, after the attempts:
python3 -I fleet/build_submits.py <scratch> .                  # fleet/submits.tsv
aws s3api list-objects-v2 --bucket <bucket> --prefix _records/_admission/inflight/ \
  --query 'Contents[].[Key,LastModified]' --output text \
  | python3 -I fleet/ledger_summary.py --cutoff <now - 600 s>  # fleet/admission-ledger.tsv
```

Once the grid's reports are collected into `grid-<rail>/klt-pex.report.json`
(the rails) and `grid-<name>/klt-pex.report.json` (the four one-corner
runs), each rail's `fleet-jobs.json` written from its shard maps,
`compare_reltol.py` derives `comparison/reltol-comparison.tsv`,
`comparison/release-stability.tsv` and `comparison/summary.json`, and
`--check` re-derives and byte-compares them. Until then its derive mode
exits 1 on the missing report, as it should.

## Scope

Nothing in the circuit, testbench, requests, tolerance, window or
manifest was changed from the first attempt, `release_stability.py` was
used unchanged, and no SPICE ran on this host in this record. The only
adds are the four one-corner requests, which are the rails' own requests
narrowed to the corners the issue names. No grid was run locally, none
was adopted as the harness of record, and nothing is graded: roadmap
item 7 stays `unmet`.
