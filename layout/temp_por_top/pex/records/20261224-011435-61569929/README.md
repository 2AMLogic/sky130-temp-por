# `reltol=1e-4` block PEX ramp grid from the discharged-node start -- issue #454 (2026-12-24)

**The grid did not run.** This record was to re-run the three per-rail ramp
requests of the discharged-node control
([`../20261223-203840-fcec3c14/`](../20261223-203840-fcec3c14/README.md)) on
the batch fleet with `reltol=1e-4` added to the testbench's `.options` line
and nothing else changed. The inputs are ready and checked, the one-corner
local pre-flight is complete, and the comparison harness is written. The fleet
refused the launch of every job but one with `batch_no_capacity` over 37
minutes, in twelve submit attempts. One unit of the grid's 90 was admitted and
collected. **No class table exists for this tolerance**: which release classes
change, how the four always-failing corners behave, and whether the
schematic leg is unchanged across the grid are all still open. Roadmap item 7
stays `unmet`; the manifest and the signoff report are not changed.

What the two corners that did run show, both from the discharged-node start:

- **The tighter tolerance is effective on both legs.** Both generated decks
  carry `.options method=gear trtol=50 reltol=1e-4`, and ngspice-47, loading
  each deck, reports `reltol = 0.0001`, `Integration Method = GEAR` and
  `trtol = 50`.
- **RESETn's release and end state stay within 0.5 %.** At `tt/3.300V/27C`
  the release moves by +0.45 % on the schematic leg and +0.21 % on the
  extracted leg; at `tt/3.630V/-40C` the schematic leg's moves by +0.002 %.
  All three legs release and hold under both tolerances.
- **PTAT and CTAT at 30 ms do not stay.** On the schematic leg PTAT moves
  from 1.41402 V to 15.2 uV at `tt/3.300V/27C` and from +1.09943 V to
  -2.09758 V at `tt/3.630V/-40C`; on the extracted leg it moves from 1.4074 V
  to 1.61444 V at `tt/3.300V/27C`.
- **The transient keeps about a hundred times more rows.** 281 483 on the
  schematic leg and 451 134 on the extracted leg at `tt/3.300V/27C`, against
  3 040 on the control's schematic leg at its own pre-flight corner.

Two corners and three legs cannot say how the grid behaves. One tighter
setting does not establish numerical convergence, and the causes the issue
lists stay open.

| file | what |
|---|---|
| [`pextb-grid/`](pextb-grid/) | the inputs. [`tb-ramp.spice`](pextb-grid/tb-ramp.spice) is the control's testbench with `reltol=1e-4` appended to its `.options` line (`sha256:c0dc93f0...`). The three `request-ramp-<rail>.json` are the control's, byte for byte |
| [`preflight/`](preflight/) | the one-corner local pre-flight at `tt/3.300V/27C`: its request, the two decks `klt` generated, the two per-leg testbenches, the two ngspice logs (`.txt`: the repo ignores `*.log`), an options probe per leg, and the wall times |
| [`fleet/`](fleet/) | what the fleet did: [`submits.tsv`](fleet/submits.tsv), every submit attempt with its result; [`klt-stderr-3p630-attempt1.txt`](fleet/klt-stderr-3p630-attempt1.txt) and [`klt-stderr-3p630-attempt2.txt`](fleet/klt-stderr-3p630-attempt2.txt), the client's stderr for the 3.630 V rail; [`submit-error-3p630-attempt1.json`](fleet/submit-error-3p630-attempt1.json), one refusal envelope in full |
| [`fleet/schematic-3p630/`](fleet/schematic-3p630/) | the one admitted unit: the `klt sim` report of the 3.630 V schematic leg as collected (1 corner `pass`, 14 `lost_shard`), the leg's request and testbench as generated, its shard map, and the collector's stderr |
| [`comparison/compare_reltol.py`](comparison/compare_reltol.py) | the comparison harness for the grid: joins the `reltol=1e-4` reports with the control and fails closed on the inputs, the reports and the pre-flight. It has not been run on the grid: there are no grid reports. `--selftest` runs synthetic inputs; `--exercise-on-control` runs the derive path with the control's own reports standing in, which is not evidence |

The extraction is not copied here: the four local extractions of this record
(the pre-flight and the three rail submits) produced the control's committed
netlist (`sha256:bd495bf5...`,
[`../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice`](../20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice)),
and `compare_reltol.py` refuses a report whose extraction is anything else.

## Inputs: one line changed

`diff` of the testbench against the control's is one line:

```
< .options method=gear trtol=50
> .options method=gear trtol=50 reltol=1e-4
```

The three requests are byte-identical to the control's, so `uic`, the
stimulus, the thresholds, the 30 ms window, the nine measurement cards, the
3000 s unit timeout and `keep_artifacts` are the control's. `compare_reltol.py`
refuses a testbench that differs in any other line and a request that differs
in any field.

## The pre-flight: the tolerance is effective, and the transient grows

Layout `sha256:ca234a2c71...`, the post-#467 stream (`main` @ `61569929`).
Client klt `0.10.1.dev489+gae519b7923a1` (`ae519b7923a1`, the `layout/pdk.json`
pin), KLayout 0.30.14, `--pdk-root ~/.ciel` (open_pdks `f6eeac7dad08...`),
`--deck sky130 --pdk sky130A --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
--rename-declared-pins --flatten-schematic`, backend `local`, one corner.
Local time, 01:15:17 to 01:42:18 UTC on 2026-12-24, one thread on a shared
host.

- **The decks.** The two generated corner decks
  ([`schematic.corner.cir`](preflight/schematic.corner.cir),
  [`extracted.corner.cir`](preflight/extracted.corner.cir)) differ in their
  DUT include only and both carry `tran 1u 0.03 0 1e-05 uic` and no `.ic` or
  `.nodeset`. Each includes a per-leg testbench
  ([`schematic.dut-testbench.spice`](preflight/schematic.dut-testbench.spice),
  [`extracted.dut-testbench.spice`](preflight/extracted.dut-testbench.spice))
  that is the committed testbench with its DUT include rewritten and nothing
  else, so both legs carry `.options method=gear trtol=50 reltol=1e-4`.
- **The effective tolerance.** ngspice's `options` command lists the simulator
  settings in force. Run before any analysis it prints the defaults, because
  the `.options` card takes effect when the first analysis starts; so each
  probe ([`schematic.options-probe.cir`](preflight/schematic.options-probe.cir),
  [`extracted.options-probe.cir`](preflight/extracted.options-probe.cir)) is the
  leg's corner deck with its control block replaced by a 1 us `uic` transient,
  `options` and `quit`. Both outputs
  ([`schematic`](preflight/schematic.options-probe.txt),
  [`extracted`](preflight/extracted.options-probe.txt)) read
  `Integration Method = GEAR`, `reltol (current) = 0.0001` and
  `trtol = 50.000000`. The probes' own `.meas` cards fail `out of interval`,
  as a 1 us window must; they are not a result.
- **The logs.** Both
  ([`schematic`](preflight/schematic.ngspice.log.txt),
  [`extracted`](preflight/extracted.ngspice.log.txt)) state `Operating point
  simulation skipped by 'uic'` and end `ngspice-47 done`.

The pre-flight corner is not the control's. `tt/3.630V/125C` took 862 s on the
fleet and 1170 s locally from the discharged start at the default tolerance,
so `tt/3.300V/27C`, the nominal point, was used. The client was stopped at
1500 s, after the schematic leg had finished; the extracted leg's `ngspice`
ran on and completed, and both logs are whole. No `klt pex` report was
assembled for the pre-flight, so its values are read from the two logs and
compared here with the control's fleet rows at the same corner.

| Card | Schematic, control | Schematic, `reltol=1e-4` | Extracted, control | Extracted, `reltol=1e-4` |
|---|---:|---:|---:|---:|
| `t_release_v_ih` | 2.70439 ms | 2.71656 ms (+0.450 %) | 2.79848 ms | 2.80445 ms (+0.213 %) |
| `v_resetn_at_30ms` | 3.01385 V | 3.01385 V | 2.9625 V | 2.96251 V |
| `v_resetn_max` | 3.01385 V | 3.02223 V | 2.9625 V | 2.96267 V |
| `v_ptat_at_30ms` | 1.41402 V | **15.1785 uV** | 1.4074 V | 1.61444 V |
| `v_ctat_at_30ms` | 0.658261 V | **0.336246 V** | 0.658634 V | 0.663738 V |
| `t_first_fall_v_il` | none | none | none | 2.80440 ms |
| Data rows | not kept | 281 483 | not kept | 451 134 |
| Wall | | 501 s | | 1120 s |

The control's columns are its fleet row at this corner, run at the default
`reltol` (1e-3). The extracted leg's `t_first_fall_v_il`, 2.80440 ms, is
50 ns before its `t_release_v_ih`: RESETn dipped through V_IL and rose through
V_IH within 50 ns. `release_stability.py` reads a re-assertion only when a
fall follows the release, so it would classify this leg `sustained_release`,
as the control does.

**Where PTAT lands.** On the control's schematic leg, PTAT and CTAT at 30 ms
sit on one level per temperature at 38 of 45 corners: about 1.099 V and
0.782 V at -40 C, 1.414 V and 0.658 V at 27 C, 1.876 V and 0.466 V at 125 C.
Under `reltol=1e-4` the two schematic legs measured here leave that level:
`tt/3.300V/27C` reads 15.2 uV and 0.336 V, which is the state the control's
schematic leg shows at `ff/2.970V/27C` (15 uV, 0.331 V), and `tt/3.630V/-40C`
reads -2.09758 V and 0.529283 V, which is its state at `ff/3.300V/-40C`
(-2.09747 V, 0.525874 V). RESETn releases and holds on both.

**Run time.** The local wall times are 501 s and 1120 s at one thread on a
loaded host and are an upper bound, not a fleet estimate. The row counts are
the comparison that does not depend on the host: the control's schematic leg
kept 3 040 rows at its pre-flight corner, and these legs keep 93 and 149 times
that. The issue's expectation holds: a `reltol=1e-4` unit is not a
seconds-long unit, and one unit per job is the right shape for the grid.

## The fleet: twelve submit attempts, one unit admitted

Every submit used the pinned client with `--backend batch --wait-for-capacity
600`; the rails with `--max-units-per-job 1`, one unit per job. Each attempt
waited out its 600 s capacity budget on its first launch and failed with
`batch_no_capacity` ([`submits.tsv`](fleet/submits.tsv)), 01:46 to 02:23 UTC.

| Target | Attempts (UTC) | Result |
|---|---|---|
| 2.970 V rail | 01:46:22, 01:59:10, 02:12:55 | `batch_no_capacity` each time; no job launched |
| 3.300 V rail | 01:46:22, 01:59:10, 02:12:55 | `batch_no_capacity` each time; no job launched |
| 3.630 V rail | 01:46:22, 01:59:10 | `batch_no_capacity` each time; on the second attempt the schematic leg's first shard launched (02:04:10) and completed before the next launch was refused |
| `sf/2.970V/-40C`, `fs/3.300V/-40C`, `sf/3.630V/-40C`, `sf/3.630V/125C`, one corner each | 02:07:45 | `batch_no_capacity` each time; no job launched |

The four one-corner requests were an addition to the issue's method, made
when the rails stalled, to reach the four corners that fail under every start
tried. None was admitted, so none is committed: a request without a report is
not evidence.

The provisioner's refusal, the first attempt on the 3.630 V rail
([`submit-error-3p630-attempt1.json`](fleet/submit-error-3p630-attempt1.json)):

```
batch-fleet-provision.sh launch failed (exit 75): error: 64 vCPU already running
+ 256 vCPU in flight (launches admitted but not yet in the inventory, 2am#9936)
+ 1 instance(s) of up to 32 vCPU exceeds BATCH_MAX_VCPU=224, and only 0 type(s)
fit the -96 vCPU left (floor 2) — the spot quota is shared with ci-spot
(batch-fleet.md §vCPU budget) (capacity wait budget of 600s exhausted after
6 launch attempt(s))
```

The figures moved between attempts, 32 or 64 vCPU running with 192 to 320 vCPU
in flight, and the budget was never above zero. `klt sim --list-jobs` at
01:49 to 02:11 UTC showed 3 to 4 instances of 50 and 48 to 64 vCPU of 224 in
use. The fleet had free instances and no admission budget: launches admitted
by other jobs and not yet in its inventory held the whole vCPU ceiling. That
is the fleet's condition, not this record's, and it is recorded here because
it is why the grid is missing. Nothing was run locally in its place.

**The one unit.** `klt-sim-de27bd804c63`, the schematic leg of
`tt/3.630V/-40C`: launched 02:04:10 UTC on a Spot `c7i.4xlarge` in
`us-east-1a`, AMI `ami-001472b34c8e75632` (the image both controls ran on),
runner klt `0.10.0` (`runner_compatibility: match`), ngspice-47, PDK stamp
`open_pdks f6eeac7...` (`match`). Job state `done`, exit 0, 59 s elapsed,
27.412 s of engine time. Its leg's submit was then refused on the next shard,
so `klt pex` wrote no `pex-submit.json` and `klt pex --attach` had nothing to
attach to. The shard was collected instead with `klt sim --attach <shard map>
--collect-partial` on the leg's own request, which reads each shard once and
re-launches nothing:
[`fleet/schematic-3p630/klt-sim.report.json`](fleet/schematic-3p630/klt-sim.report.json),
`status: error`, 1 of 15 corners `pass` and 14 `lost_shard`. The same attach
without `--max-units-per-job 1` is refused `resume_fingerprint_mismatch`
(differing field `batch.max_units_per_job`): the flag must match the submit.

| Card | Schematic, control (fleet, default `reltol`) | Schematic, `reltol=1e-4` (fleet) |
|---|---:|---:|
| `t_release_v_ih` | 3.00501 ms | 3.00508 ms (+0.002 %) |
| `v_resetn_at_30ms` | 3.26389 V | 3.26389 V |
| `v_resetn_max` | 3.26389 V | 3.26824 V |
| `v_ptat_at_30ms` | +1.09943 V | **-2.09758 V** |
| `v_ctat_at_30ms` | 0.78247 V | **0.529283 V** |

The control's whole 15-unit schematic job on this rail took 26 s; this one
unit took 27.4 s of engine time. The leg's request and testbench as submitted
are beside the report: the testbench
([`schematic-dut-testbench.spice`](fleet/schematic-3p630/schematic-dut-testbench.spice))
is the committed one with its DUT include rewritten, and carries the
`reltol=1e-4` line. The report is a `klt sim` report, which carries no
testbench hash; that the fleet ran this file rests on the shard map, whose
job id and unit the report repeats.

## What this establishes

1. **`reltol=1e-4` on the testbench's `.options` line reaches both legs and is
   the tolerance ngspice runs with.** Shown on the generated decks and by
   ngspice's own listing of its settings, on the pinned build.
2. **At two corners the release does not depend on it; the sensor output
   does.** RESETn's release time moves by 0.002 % to 0.45 % and its end state
   not at all, on three legs. PTAT at 30 ms moves by 1.414 V, 3.197 V and
   0.207 V on those legs.
3. **The transient keeps two orders of magnitude more rows.** A `reltol=1e-4`
   grid is 90 jobs of minutes, not seconds.
4. **The grid itself is not run.** The fleet refused 11 of 12 submit attempts
   outright and the twelfth after one unit.

## What stays open

- **Every question the issue puts to the grid**: which release classes change,
   how `sf/2.970V/-40C`, `fs/3.300V/-40C`, `sf/3.630V/-40C` and
  `sf/3.630V/125C` behave, whether extracted PTAT stays between ground and the
  rail at 30 ms, and whether the schematic leg releases and holds at 45 of 45.
- **Whether the two corners here represent the grid.** Two corners cannot say
  so, and one tolerance step does not show convergence either way.
- **Why the schematic leg's sensor output moves under the tighter tolerance**
  while RESETn does not. Not measured here.

The inputs, the submit commands and the harness are ready; the grid needs a
fleet with admission budget.

## Disclosure

- **No `klt pex` report exists in this record**, so it has no `body_bias` or
  `extraction` block of its own. The control's reports it is compared with
  read `body_bias.status: biased` (0 unbiased devices, nets or PMOS body
  nets) and the lumped-RC `extraction.model` quoted in the control's README.
  The four local extractions here produced the control's netlist byte for
  byte, with the same pinned build.
- **The one fleet report is a `klt sim` report of the schematic leg**: no
  extraction and no body bias apply to it.
- **Client against pin.** The client is the pinned build; its stderr warns
  that the engine it resolved, KLayout 0.30.14, is not the 0.30.13 the build
  was tested against ([`klt-stderr-3p630-attempt1.txt`](fleet/klt-stderr-3p630-attempt1.txt)),
  as in every earlier record.
- **Fleet against client.** The admitted unit ran the image and runner both
  controls ran on. This record has no client-to-fleet comparison at one
  corner: the pre-flight corner was never submitted as its own unit before
  the rail that holds it was refused.
- **Local wall times are not fleet estimates**: one thread on a shared host.
- **Nothing here is graded.**

## Not committed

The pre-flight's `klt pex` run directory (the flattened schematic DUT, the
extracted copy), the rail submits' run directories and extraction copies, the
refusal envelopes of the other eleven attempts and the shard maps of the two
rails that never launched stayed in the run's scratch directory. All five
extraction copies are byte-identical to the committed one.

## Reproduce

From the repository root, with the pinned build and `~/.ciel`:

```bash
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt "$@"; }
record=layout/temp_por_top/pex/records/20261224-011435-61569929
scratch=$(mktemp -d)
common=(--deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel"
        --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
        --rename-declared-pins --flatten-schematic --format json)

# the pre-flight (local, one corner; about half an hour at one thread)
klt pex layout/temp_por_top/temp_por_top.gds "$record/preflight/request-preflight-tt-3p300-27c.json" \
  "${common[@]}" --backend local -o "$scratch/preflight.pex.spice" --outdir "$scratch/preflight"

# the grid: one unit per job, as the issue asks
for rail in 2p970 3p300 3p630; do
  klt pex layout/temp_por_top/temp_por_top.gds "$record/pextb-grid/request-ramp-$rail.json" "${common[@]}" \
    --backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only \
    -o "$scratch/ramp-$rail.pex.spice" --outdir "$scratch/ramp-$rail" --envelope-out "$scratch/ramp-$rail.submit.json"
done
for rail in 2p970 3p300 3p630; do
  klt pex --attach "$scratch/ramp-$rail/pex-submit.json" --format json > "$scratch/ramp-$rail.json"
done
```

The input diff against the control, which `compare_reltol.py` also enforces:

```bash
control=layout/temp_por_top/pex/records/20261223-203840-fcec3c14
diff "$control/pextb-grid/tb-ramp.spice" "$record/pextb-grid/tb-ramp.spice"   # one line: reltol=1e-4
for rail in 2p970 3p300 3p630; do
  cmp "$control/pextb-grid/request-ramp-$rail.json" "$record/pextb-grid/request-ramp-$rail.json"   # identical
done
sha256sum layout/temp_por_top/pex/records/20261223-132003-c70cdfd1/grid/temp_por_top.pex.spice   # bd495bf5...
```

The harness needs no fleet access and no SPICE:

```bash
cd layout/temp_por_top/pex/records/20261224-011435-61569929
python3 -I comparison/compare_reltol.py --selftest
python3 -I comparison/compare_reltol.py --exercise-on-control   # the derive path on the control's reports; not evidence
```

Once the grid's three reports are collected into `grid-<rail>/klt-pex.report.json`
and each rail's `fleet-jobs.json` is written from its shard maps,
`compare_reltol.py` derives `comparison/reltol-comparison.tsv`,
`comparison/release-stability.tsv` and `comparison/summary.json`, and
`--check` re-derives and byte-compares them.

Fleet jobs of this record: `klt-sim-de27bd804c63` (the admitted unit,
collected); `klt-sim-a5337ea2ed84`, `klt-sim-f73f5444a8a3` and
`klt-sim-aca47567e8bf` (uploaded, launch refused, never started).

## Scope

`reltol=1e-4` was added to the control's testbench; no DUT, stimulus, solver
method, `trtol`, window, threshold, spec row or manifest entry was changed,
and `release_stability.py` was used unchanged. The only SPICE run on this host
is the one-corner pre-flight and its two 1 us options probes. No grid was run
locally, none was adopted as the harness of record, and nothing is graded:
roadmap item 7 stays `unmet`.
