# The live `reltol=1e-4` submit-window harness -- issue #845

One copy of the harness of the `reltol=1e-4` block PEX ramp grid (issue #454),
pointed at a record instead of copied into it. Before #845 every submit window
committed its own copy of `compare_reltol.py` and `compare_partial.py` under
its record's `comparison/` (about 3,000 lines a window) and of the fleet
helpers under its `fleet/` (about 1,000 lines a window), and edited a few: a
fix could only land in the newest copy, the older copies could never receive
it, and CI ran none of their `--selftest` or `--check`. From the next window on
a record commits its inputs, reports, run evidence, derived tables and README,
and nothing of the harness or the helpers.

| file | what |
|---|---|
| `compare_reltol.py` | the whole-grid harness: the three per-rail `klt pex` reports against the discharged-node control, every fail-closed input and report check, and the one-corner requests (`SUPPLEMENTARY`), read off the record. Derives `comparison/reltol-comparison.tsv`, `release-stability.tsv` and `summary.json` |
| `compare_partial.py` | the harness for a grid the fleet did not admit whole: what exists under the record, every other leg `not_run`, and the launch accounting against `fleet/submits.tsv`. Loads `compare_reltol.py` beside it for the shared checks. Derives `comparison/partial-comparison.tsv`, `release-stability.tsv` and `summary.json` |
| `fleet/` | the fleet helpers that drive a window and place its results: submit, chain, collect, install, ledger, monitors ([below](#fleet-helpers)) |
| `test_reltol_harness.py` | what CI holds the harness to: both selftests, both `--exercise-on-control` paths on the seventh window's inputs, and the port against the sixth window's committed files (below) |
| `test_fleet_helpers.py` | what CI holds the helpers to: their parameters, `install-collected.py --selftest` on the sixth window, `collect-legs.sh` and `submit-request.sh` with a stand-in client, `build_submits.py`'s refusals and its reproduction of the seventh window's ledger ([below](#fleet-helpers)) |

## Use

From the repository root. Every mode but `--selftest` names the record:

```bash
h=layout/temp_por_top/pex/reltol
r=layout/temp_por_top/pex/records/<record>

python3 -I $h/compare_partial.py --record $r --input-origin <previous-record>            # derive the three files into $r/comparison/
python3 -I $h/compare_partial.py --record $r --input-origin <previous-record> --check    # re-derive and byte-compare; exit 1 on drift
python3 -I $h/compare_reltol.py  --record $r --input-origin <previous-record> --check    # the whole grid, once a rail is admitted whole
python3 -I $h/compare_reltol.py  --selftest
python3 -I $h/compare_partial.py --selftest
python3 -I $h/test_reltol_harness.py
```

* `--record` is the record directory, or its name alone. Only an argument with
  no path separator is looked up as a name: a missing `./<record>` is refused.
* `--input-origin` names the record whose `pextb-grid/` this record's inputs
  were copied from. A report's `request.path` may name that record's copy of a
  request only when it is byte-identical to this record's; the request's
  content is always checked against this record's committed file by sha256.
  Omit it when the inputs are not a copy.
* `--control` names the control record; the default is the discharged-node
  `uic` run, `20261223-203840-fcec3c14`.

The one-corner requests are not a table in the harness. Every
`pextb-grid/request-ramp-<rail>-<corner>.json` that is not a rail request is
read as that corner's one-corner request, and `check_inputs` then verifies the
corner is on the control's grid and the file is its rail's request narrowed to
it. They are taken in the order `fleet/submits.tsv` first attempts them, any
never attempted following in name order. A request the ledger attempted, even
one that launched nothing, must have its file. A file under `pextb-grid/` that
names neither a rail nor a corner is refused, and so is a `grid-*` file or
directory that no request declares. A `klt sim` report must name exactly its
request's corners.

Reports are held to the collector pin (`layout/pdk.json`) and layout stream of
the revision that produced the record, not today's. The first derivation of a
record writes both to `comparison/replay-binding.json`, which is committed with
the tables; the sixth and seventh windows, which predate it, are listed in
`compare_reltol.HISTORICAL_BINDINGS`.

## What a new record commits

Its `pextb-grid/`, `preflight/`, the collected `grid-*` reports, the derived
`comparison/` tables, a README, and under `fleet/` its run evidence and nothing
else: `submits.tsv`, `submit-error-*.json`, `klt-stderr/`, `fleet-condition.txt`,
`fleet-holds.txt`, `fleet-status/` and `timelines/`. It commits no helper and no
harness file; its README states which harness revision ran the window and
derived its files: the commit that `layout/temp_por_top/pex/reltol/` was at, or
the `sha256sum` of the files under it. The harness and the helpers are
read-only on a record in `--check`, `--selftest` and `--exercise-on-control`;
the derive mode writes into the record's `comparison/`, and the helpers that
build a record (`build_submits.py`, `fleet_jobs_index.py`,
`install-collected.py`) into its `fleet/` and `grid-*` only.

The PR that adds the record adds one step to
`.github/workflows/self-checks.yml` running its `--check`, so the committed
tables are re-derived on every CI run from then on.

## Harness revision

Each harness or helper change is a commit to this directory. A record's README
names the revision that derived its tables; `git log -- layout/temp_por_top/pex/reltol/`
lists them. The committed records before #845 carry their own copies and are
not affected: nothing under `records/` was edited, moved or deleted.

## Fleet helpers

Every helper takes the window's values as parameters and none has a default,
so no helper can run against an earlier window's scratch directory, record or
client build. A missing or malformed one exits 2 (shell) or 1 (Python) before
anything is read or written, naming it.

| parameter | what it is | read by |
|---|---|---|
| `SCRATCH` | the window's scratch directory, where the submits write and the monitors read | every shell helper; `--scratch` of the Python helpers |
| `RECORD` | the record directory under `layout/temp_por_top/pex/records/`, or its name for a Python helper; its `pextb-grid/` declares the requests | every helper but the two monitors and `stop-rail.py` |
| `KLT_PIN` | the klayout-tools commit the client runs as, the `klt_commit_pin` of `layout/pdk.json`; the client is `uvx --from git+https://github.com/2AMLogic/klayout-tools@$KLT_PIN klt` | `submit-request.sh`, `chain-requests.sh`, `collect-legs.sh`, `fleet-condition.sh` |
| `PROVISIONER` | the provisioner's `batch-fleet-provision.sh`, from a checkout of 2AMLogic/2am | `fleet-holds.sh` |
| `--input-origin`, `--control` | as the harness takes them | `install-collected.py` |

The request set is the record's: `pextb-grid/request-ramp-<rail>.json` for a
rail and `request-ramp-<rail>-<corner>.json` for a one-corner request, read by
the rule `compare_reltol.derive_supplementary` uses. No helper carries a corner
table. A run directory, a timeline or an attempt file under the scratch for a
request the record does not declare is refused, never skipped, and so is a
request named on a command line that the record does not declare.

A window, from the repository root:

```bash
f=layout/temp_por_top/pex/reltol/fleet
r=layout/temp_por_top/pex/records/<record>
export SCRATCH=<scratch> RECORD=$r KLT_PIN=$(python3 -c 'import json; print(json.load(open("layout/pdk.json"))["klt_commit_pin"])')

setsid nohup bash $f/chain-requests.sh "$SCRATCH/chainA.log" ramp-2p970-ff27c ramp-3p300-ffn40c > "$SCRATCH/chainA.out" 2>&1 &   # one client at a time per chain
bash $f/submit-request.sh ramp-<rail>-<corner>          # one request on its own: submit (retries a refusal), then --attach
setsid nohup bash $f/fleet-condition.sh > /dev/null 2>&1 &   # read-only monitors: the inventory about once a minute,
PROVISIONER=<path>/batch-fleet-provision.sh setsid nohup bash $f/fleet-holds.sh > /dev/null 2>&1 &   # the provisioner's about once every five minutes
python3 -I $f/status.py --record $r --scratch "$SCRATCH"   # one line per unit, read-only
python3 -I $f/stop-rail.py "$SCRATCH"                      # STOP: each runner exits before its next attempt
bash $f/collect-legs.sh "$SCRATCH/collected"               # read-only on the fleet: every unit with a result
python3 -I $f/install-collected.py --record $r --input-origin <previous-record> "$SCRATCH/collected"   # validated on a copy, then placed
python3 -I $f/build_submits.py --record $r --scratch "$SCRATCH"   # fleet/submits.tsv and the refusal envelopes; a README table on stderr
python3 -I $f/fleet_jobs_index.py --record $r --scratch "$SCRATCH"   # grid-<rail>/fleet-jobs.json, once a rail ran
python3 -I $f/merge_scratch.py --record $r <rails-scratch> <chains-scratch>   # two scratch directories into one, for the three above
h=layout/temp_por_top/pex/reltol
python3 -I $h/compare_partial.py --record $r --input-origin <previous-record>   # then the harness derives the tables
```

`SCRATCH`, `MONITOR_STOP` and `END_EPOCH` stop the monitors; `STOP` and
`DEADLINE_EPOCH` stop the runners at their next boundary. `collect-legs.sh`
exits 1 when a launched leg has no report, and `install-collected.py` then
refuses to place the collection, naming the job: nothing is placed until the
harness has derived the record's files from a copy holding the collection.
`build_submits.py` writes nothing until the whole ledger is built and checked:
a scratch that is missing, holds no attempt, holds a failed attempt without
error output, or does not reproduce every row already recorded is refused and
the record is left as it was.

CI (`test_fleet_helpers.py`, found by the `test_*.py` discovery) runs the
helpers with a stand-in client on `PATH`, so no test reaches the fleet or needs
AWS access or the PDK: `install-collected.py --selftest` on the sixth window
(`20261226-195408-8c162f5e`, the newest record with reports) with its collector
cases through `collect-legs.sh`; `collect-legs.sh` and `submit-request.sh` end
to end on a synthetic scratch; `build_submits.py`'s refusals on a synthetic
scratch (no committed scratch exists to replay), and, from the seventh window's
committed timelines and client stderr, its `submits.tsv` and three
`submit-error-*.json` byte for byte into a throwaway record. A test also reads
every helper's source and refuses a record name, a scratch path, a client
commit or a corner table in it.

## Verification of the port (issue #845)

Against the sixth submit window, `records/20261226-195408-8c162f5e/`, the
newest record with reports and derived files (the seventh ran no unit and
holds no table):

* `compare_partial.py --check` passes: `partial-comparison.tsv`,
  `release-stability.tsv` and `summary.json` re-derive byte for byte.
* That record's `summary.json` `classifier_command` lists the reports in name
  order, so it prints the same rows as the committed
  `release-stability.tsv` with the rows of two one-corner reports swapped. Those
  historical bytes are kept; a new record's command lists the reports in the
  table's order.
* `compare_reltol.py` has never run on a whole grid (no rail has a `klt pex`
  report); its `--selftest` and `--exercise-on-control` pass on the seventh
  window's inputs.

`test_reltol_harness.py` holds the byte-for-byte check, and CI runs it with
every other `test_*.py`.

For the fleet helpers, started from the seventh window's copies (the newest)
and checked against the same two records:

* `install-collected.py --selftest --record 20261226-195408-8c162f5e
  --input-origin 20261226-172738-cd024157` passes from here and prints the
  same stdout and stderr as the sixth window's own copy did from its record.
* `build_submits.py`, given the seventh window's committed timelines
  (`fleet/timelines/`) and the client's stderr of every attempt
  (`fleet/klt-stderr/`) as a scratch, writes that record's `submits.tsv` and
  its three `submit-error-*.json` byte for byte into a throwaway record: the
  live ledger of a window that launched nothing is its committed evidence.
  No earlier ledger can be replayed: the seventh window was the first to
  commit its timelines and the client's stderr, and a window that launched
  units counted them from shard maps and launch receipts kept only in its scratch.

`test_fleet_helpers.py` holds both, and CI runs it with every other
`test_*.py`.
