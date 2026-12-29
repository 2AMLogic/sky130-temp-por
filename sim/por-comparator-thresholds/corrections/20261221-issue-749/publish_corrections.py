#!/usr/bin/env python3
"""Store the corrected per-draw CSVs of record 999676dc, and the fleet job inputs, as new artifacts.

The record's own `samples.csv` entries have blank VPOR-up / VPOR-down / hysteresis cells on
valid rows (the writer read a field compact storage drops).  This regenerates the 30 files
from the committed record with the fixed writer, checks every cell of the three columns
against the record JSON, and stores them under a new run id: the record and its manifest are
append-only and stay as they are.

Usage: publish_corrections.py <dir>, where <dir> is the download described in
reconcile_fleet_inputs.py.
"""
import csv
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH = HERE.parents[1]
sys.path.insert(0, str(BENCH))
sys.path.insert(0, str(BENCH.parent / "bin"))
import run_thresholds_campaign as campaign  # noqa: E402
import evidence_store  # noqa: E402

RECORD = "20261221-225231-999676dc-real-bias-core-mismatch-mc"
RUN_ID = "20261221-225231-999676dc-issue-749-corrections"


def check(path: Path, samples: list[dict]) -> int:
    rows = list(csv.DictReader(path.open()))
    assert len(rows) == len(samples), path
    for row, s in zip(rows, samples):
        assert row["sample"] == str(s["sample"]), path
        for col, key in (("vpor_up_v", "vup"), ("vpor_down_v", "vdn"), ("hysteresis_v", "hys")):
            want = "" if s.get(key) is None else f"{s[key]:.7g}"
            assert row[col] == want, (path, s["sample"], col, row[col], want)
            assert not (s["valid"] and not row[col]), (path, s["sample"], col)
    return sum(s["valid"] for s in samples)


def main(inputs: Path) -> int:
    evidence_store.preflight_or_exit()
    record = json.loads((BENCH / "records" / f"{RECORD}.json").read_text())
    stage = evidence_store.stage_dir_for(campaign.SLUG, RUN_ID)
    valid = 0
    for prefix, corners in (("", record["corners"]), ("control_", record["control"]["corners"])):
        for c in corners:
            path = stage / "samples-csv" / f"{prefix}{c['process']}_{campaign.cr.fmt_temp(c['temperature_c'])}c" / "samples.csv"
            path.parent.mkdir(parents=True, exist_ok=True)
            campaign.mc_per_sample_csv(path, c["samples"], c["process"], c["temperature_c"])
            valid += check(path, c["samples"])
    for q in record["requests"] + record["control"]["requests"]:
        dest = stage / "fleet-inputs" / q["tag"]
        dest.mkdir(parents=True, exist_ok=True)
        # netlist.cir is not stored again: it is byte-identical to the committed snapshot (fleet-inputs.json)
        for name in ("request.json", "job.json"):
            shutil.copyfile(inputs / q["tag"] / name, dest / name)
    manifest, summary = evidence_store.store_or_exit(campaign.SLUG, RUN_ID, stage)
    print(f"{valid} valid rows checked against the record; stored {manifest} and {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
