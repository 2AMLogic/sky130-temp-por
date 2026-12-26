#!/usr/bin/env python3
"""Place the collected leg reports of the reltol=1e-4 run into this record's layout, as compare_partial.py reads it.

usage: install-collected.py <collected-dir> <record>
  <collected-dir>  what fleet/collect-legs.sh wrote: <request>.<side>-request.json, <request>.<side>-dut-testbench.spice,
                   <request>.<side>.batch-shards.json or .batch-receipt.json, <request>-<side>.klt-sim.report.json
                   and a completed one-corner request's pex-submit.json beside it (collected with klt pex --attach).
For each request the files go to grid-<name>/ and grid-<name>-<side>.klt-sim.report.json (name = request without
`ramp-`). A request whose complete `klt pex --attach` report is present (`<request>.attach.json` beside a complete
`pex-submit.json`) is placed as grid-<name>/klt-pex.report.json with both legs, and its leg reports are not placed:
compare_partial.py refuses a leg held by two reports. A directory that already holds a report is replaced whole, so
a later collection supersedes an earlier one.
"""
import json
import shutil
import sys
from pathlib import Path

src = Path(sys.argv[1])
record = Path(sys.argv[2])
names = set()
for path in src.glob("ramp-*.*"):
    names.add(path.name.split(".")[0])
for path in src.glob("ramp-*-*.klt-sim.report.json"):
    names.add(path.name.split("-")[0] + "-" + path.name.split("-")[1])
for path in src.glob("*.pex-submit.json"):
    names.add(path.name.split(".")[0])
for request in sorted(names):
    name = request.replace("ramp-", "")
    grid = record / f"grid-{name}"
    placed = []
    pex_manifest = src / f"{request}.pex-submit.json"
    pex_report = src / f"{request}.attach.json"
    whole = pex_manifest.exists() and pex_report.exists() and json.loads(pex_manifest.read_text()).get("complete") is True
    for side in (() if whole else ("schematic", "extracted")):
        report = src / f"{request}-{side}.klt-sim.report.json"
        if not report.exists():
            continue
        doc = json.loads(report.read_text())
        remote = (doc.get("environment") or {}).get("remote") or {}
        fleet = remote.get("fleet") if remote.get("fleet") is not None else [remote]
        if not any(job and job.get("job_id") for job in fleet):
            print(f"{request} {side}: no unit ran; its report is not placed")
            continue
        grid.mkdir(exist_ok=True)
        shutil.copy2(report, record / f"grid-{name}-{side}.klt-sim.report.json")
        for suffix in ("-request.json", "-dut-testbench.spice", ".batch-shards.json", ".batch-receipt.json"):
            path = src / f"{request}.{side}{suffix}"
            if path.exists():
                shutil.copy2(path, grid / f"{side}{suffix}")
        placed.append(side)
    if whole:
        grid.mkdir(exist_ok=True)
        shutil.copy2(pex_report, grid / "klt-pex.report.json")
        shutil.copy2(pex_manifest, grid / "pex-submit.json")
        for path in src.glob(f"{request}/00-request-{request}.*"):
            shutil.copy2(path, grid / path.name.replace(f"00-request-{request}.", ""))
        for side in ("schematic", "extracted"):
            leg_dir = src / request / f"00-request-{request}" / side
            for path in leg_dir.glob("batch-*.json"):
                shutil.copy2(path, grid / f"{side}.{path.name}")
        placed.append("pex")
    print(f"{request}: {', '.join(placed) or 'nothing collected'}")
