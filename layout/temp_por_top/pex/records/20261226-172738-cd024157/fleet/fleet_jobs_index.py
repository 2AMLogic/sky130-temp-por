#!/usr/bin/env python3
"""Write each rail's ``grid-<rail>/fleet-jobs.json`` from the run's shard maps.

usage: fleet_jobs_index.py <scratch> <record>

One entry per shard of both legs, in shard order: the job id, the leg, its unit, the state the shard map
records and the launch time. The harness (``comparison/compare_reltol.py``) reads the index to name the job
that ran each leg and checks it against the report's own job records; a shard that never launched keeps its
entry with the state the map gives it. Read-only on the scratch directory.
"""
import json
import sys
from pathlib import Path

scratch = Path(sys.argv[1])
record = Path(sys.argv[2])
for rail in ("2p970", "3p300", "3p630"):
    name = f"ramp-{rail}"
    entries = []
    for side in ("schematic", "extracted"):
        shard_map = scratch / name / f"00-request-{name}" / side / "batch-shards.json"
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
    out = record / f"grid-{rail}" / "fleet-jobs.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(entries, indent=2) + "\n")
    print(f"{out.relative_to(record)}: {len(entries)} shards")
