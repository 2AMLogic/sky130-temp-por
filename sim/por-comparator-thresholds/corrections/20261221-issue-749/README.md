# Corrections to record `20261221-225231-999676dc-real-bias-core-mismatch-mc` (issue #749)

The record, its netlist snapshots and its artifact manifest are append-only and unchanged.
This directory adds to them.

## Per-draw CSVs

The 30 `samples.csv` files stored with the record have blank `vpor_up_v`, `vpor_down_v` and
`hysteresis_v` cells on all 17,958 valid rows: compact storage keeps those numbers as
`vup` / `vdn` / `hys`, and the CSV writer read the dropped `extract` object. The record JSON,
the sample set and the yield report were never affected.

**Cite instead** the `samples-csv/` entries of
[the corrections artifact manifest](../../../../manifests/artifacts/por-comparator-thresholds-20261221-225231-999676dc-issue-749-corrections.manifest.json),
regenerated from the record by `publish_corrections.py`, which checks all three columns of
every row against the record JSON.

## Five requests submitted from a dirty tree

`mc_tt_-40c` and `mc_ff_27c` (`d04a241a`), and `mc-control_tt_125c`, `mc-control_ff_-40c` and
`mc-control_ff_27c` (`310eb93b`), are stamped `DIRTY`. The submit revision alone does not
identify their inputs, so the inputs the fleet itself holds for each job
(`inputs/netlist.cir`, `inputs/request.json`, `job.json`) were compared with the committed
plan for all 30 jobs. `fleet-inputs.json` has the per-job digests;
`reconcile_fleet_inputs.py` reproduces it from a download of those objects. `request.json` and
`job.json` are also stored under `fleet-inputs/` in the manifest above; `netlist.cir` is the
committed snapshot's bytes and is not stored twice.

- **Netlist**: one digest across all 30 jobs, byte-identical to each committed snapshot.
- **Request**: each nominal request equals its snapshot apart from the transport fields
  (`netlist`, `backend`, `batch`). Each control request is the client's per-sample expansion of
  its snapshot: 200 points at the planned corner and `mismatch_scale`, with every seed
  re-derived from the planned base seed.
- **Job command**: identical across all 30 jobs once the submitting client's klt version
  string is masked. Two client builds appear (`0.10.11.dev33+gcaa7195755de` and
  `0.10.11.dev49+g1eeaac579d13`); clean and dirty submissions are not told apart by anything else.

**Why the five jobs are accepted**: a job reads only these three objects from the submitting
host. The worker supplies klt and the PDK, and both are stamped in each report. The netlist,
request and command of the five jobs match the clean plan, so whatever was uncommitted in the
tree at submit time did not reach what they executed. What this does not establish: which
files were uncommitted. Later reduction of the reports ran from the clean tree `999676dc`.
