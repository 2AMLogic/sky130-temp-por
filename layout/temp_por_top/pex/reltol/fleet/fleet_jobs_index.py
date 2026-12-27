#!/usr/bin/env python3
"""Write each rail's ``grid-<rail>/fleet-jobs.json`` of a record from the run's shard maps.

usage: fleet_jobs_index.py --record DIR --scratch DIR

One entry per shard of both legs, in shard order: the job id, the leg, its unit, the state the shard map
records and the launch time. The harness (``compare_reltol.py``) reads the index to name the job
that ran each leg and checks it against the report's own job records; a shard that never launched keeps its
entry with the state the map gives it. The rails are the record's declared ones. Read-only on the scratch directory.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


declared = load("declared", HERE / "declared.py")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    declared.window_args(parser)
    args = parser.parse_args(argv)
    scratch = Path(args.scratch)
    try:
        if not scratch.is_dir():
            raise declared.Refused(f"scratch directory {scratch} does not exist")
        record = declared.record_path(args.record)
        rails, _ = declared.declared(record)
    except declared.Refused as e:
        print(f"refusing to write: {e}", file=sys.stderr)
        return 1
    for rail in rails:
        entries = []
        for side in ("schematic", "extracted"):
            shard_map = scratch / rail / f"00-request-{rail}" / side / "batch-shards.json"
            if not shard_map.exists():
                continue
            for shard in json.loads(shard_map.read_text())["shards"]:
                entries.append(
                    {
                        "index": shard["index"],
                        "job_id": shard["job_id"],
                        "side": side,
                        "units": shard["units"],
                        "state": shard.get("state"),
                        "launched_at": shard.get("launched_at"),
                    }
                )
        out = record / f"grid-{rail.removeprefix('ramp-')}" / "fleet-jobs.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(entries, indent=2) + "\n")
        print(f"{out.relative_to(record)}: {len(entries)} shards")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
