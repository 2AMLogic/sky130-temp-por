# The live `reltol=1e-4` submit-window harness -- issue #845

One copy of the comparison harness of the `reltol=1e-4` block PEX ramp grid
(issue #454), pointed at a record instead of copied into it. Before #845 every
submit window committed its own copy of `compare_reltol.py` and
`compare_partial.py` (with the fleet helpers) under its record's
`comparison/`, about 3,000 lines a window, and edited a few: a fix could only
land in the newest copy, the older copies could never receive it, and CI ran
none of their `--selftest` or `--check`. From the next window on a record
commits its inputs, reports, derived tables and README, and nothing of the
harness.

| file | what |
|---|---|
| `compare_reltol.py` | the whole-grid harness: the three per-rail `klt pex` reports against the discharged-node control, every fail-closed input and report check, and the one-corner requests (`SUPPLEMENTARY`), read off the record. Derives `comparison/reltol-comparison.tsv`, `release-stability.tsv` and `summary.json` |
| `compare_partial.py` | the harness for a grid the fleet did not admit whole: what exists under the record, every other leg `not_run`, and the launch accounting against `fleet/submits.tsv`. Loads `compare_reltol.py` beside it for the shared checks. Derives `comparison/partial-comparison.tsv`, `release-stability.tsv` and `summary.json` |
| `test_reltol_harness.py` | what CI holds the harness to: both selftests, both `--exercise-on-control` paths on the seventh window's inputs, and the port against the sixth window's committed files (below) |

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

Its `pextb-grid/`, `preflight/`, the collected `grid-*` reports, `fleet/` (the
submit ledger and the window's run evidence, including the fleet driver
scripts it ran), the derived `comparison/` tables, and a README that says
which harness revision derived them: the commit that
`layout/temp_por_top/pex/reltol/` was at, or the `sha256sum` of the two
harness files. The harness is read-only on a record in `--check`,
`--selftest` and `--exercise-on-control`; only the derive mode writes, into
the record's `comparison/`.

The PR that adds the record adds one step to
`.github/workflows/self-checks.yml` running its `--check`, so the committed
tables are re-derived on every CI run from then on.

## Harness revision

Each harness change is a commit to this directory. A record's README names the
revision that derived its tables; `git log -- layout/temp_por_top/pex/reltol/`
lists them. The committed records before #845 carry their own copies and are
not affected: nothing under `records/` was edited, moved or deleted.

## Scope: what is still per-window

This is a partial implementation of #845, which stays open: only the two
comparison harnesses are live. The fleet helpers (`fleet/submit-request.sh`,
`chain-requests.sh`, `collect-legs.sh`, `fleet-condition.sh`, `fleet-holds.sh`,
`install-collected.py`, `build_submits.py`, `fleet_jobs_index.py`,
`merge_scratch.py`, `stop-rail.py`, `status.py`) are still copied per window.
That includes the reusable collection logic in `install-collected.py` and the
separate corner table `build_submits.py` accepts submit timelines against;
moving those here is the remaining work. A window that wants the live harness
from its copied `install-collected.py` changes that copy's `load_harness()` to
load `../../reltol/compare_partial.py` and call its `configure(record)`.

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
