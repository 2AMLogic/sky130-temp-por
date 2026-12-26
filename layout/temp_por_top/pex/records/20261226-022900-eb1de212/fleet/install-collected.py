#!/usr/bin/env python3
"""Place the collected leg reports of the reltol=1e-4 run into this record's layout, as compare_partial.py reads it.

usage: install-collected.py <collected-dir> <record>
  <collected-dir>  what fleet/collect-legs.sh wrote: <request>.<side>-request.json, <request>.<side>-dut-testbench.spice,
                   <request>.<side>.batch-shards.json or .batch-receipt.json, <request>-<side>.klt-sim.report.json
                   and, for a completed one-corner request (collected with klt pex --attach), <request>.pex-submit.json,
                   <request>.attach.json and the generated requests and testbenches under <request>/.
For each request the files go to grid-<name>/ and grid-<name>-<side>.klt-sim.report.json (name = request without
`ramp-`). A request with a complete `pex-submit.json` is placed as grid-<name>/klt-pex.report.json with both legs,
and its leg reports are not placed: compare_partial.py refuses a leg held by two reports. So a complete collection
retires the leg reports an earlier one placed for the same request, and a leg-by-leg collection is refused where
a complete one is already placed. Each leg of a complete collection must report the job its manifest names.

A launched leg (a launched shard, a launch receipt, or a complete manifest) must come with a usable report.
Otherwise every such leg is listed with its job ids, the exit code is 1 and nothing is placed: a failed collection
must not read as a unit that never ran.
"""
import json
import re
import shutil
import sys
from pathlib import Path

SIDES = ("schematic", "extracted")
#: Shard states of a unit that was never launched (as compare_partial.py reads them).
UNLAUNCHED_STATES = ("pending", "submitted")
LEG_SUFFIXES = ("-request.json", "-dut-testbench.spice", ".batch-shards.json", ".batch-receipt.json")
REQUEST_NAME = re.compile(r"ramp-\dp\d{3}(-[fst]{2}n?\d+c)?(?=[.-])")


def load(path: Path) -> dict:
    """The JSON object at `path`, or {} when it is absent or is not one."""
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def reported_jobs(report: dict) -> list:
    """The job ids of a usable `klt sim` report; [] for a missing, unreadable or error report."""
    if not report.get("corners"):
        return []
    remote = (report.get("environment") or {}).get("remote") or {}
    fleet = remote.get("fleet") if remote.get("fleet") is not None else [remote]
    return [job["job_id"] for job in fleet if job and job.get("job_id")]


def pex_job_problems(manifest: dict, report: dict) -> list:
    """Where the manifest's job of a side is not the job that side of the `klt pex` report says it ran as."""
    attach = {leg.get("side"): leg.get("attach") for leg in manifest.get("legs", [])}
    benches = report.get("testbenches") or [{}]
    problems = []
    for side in SIDES:
        env = ((benches[0].get("sides") or {}).get(side) or {}).get("environment") or {}
        ran = (env.get("remote") or {}).get("job_id")
        if not ran or ran != attach.get(side):
            problems.append(f"{side} report ran as {ran}, the manifest says {attach.get(side)}")
    return problems


def launched_jobs(src: Path, request: str, side: str) -> list:
    """The job ids this leg's shard map or launch receipt shows as launched."""
    path = src / f"{request}.{side}.batch-shards.json"
    if path.exists():
        shards = json.loads(path.read_text())["shards"]
        return [s["job_id"] for s in shards if s.get("launched_at") or s.get("state") not in UNLAUNCHED_STATES]
    path = src / f"{request}.{side}.batch-receipt.json"
    return [json.loads(path.read_text())["job_id"]] if path.exists() else []


def pex_inputs(request: str) -> list:
    return [f"00-request-{request}.{side}-{kind}" for side in SIDES for kind in ("request.json", "dut-testbench.spice")]


def main(src: Path, record: Path) -> int:
    names = sorted({m.group(0) for m in (REQUEST_NAME.match(p.name) for p in src.iterdir()) if m})
    plan, problems = [], []
    for request in names:
        manifest = load(src / f"{request}.pex-submit.json")
        if manifest.get("complete") is True:
            jobs = ", ".join(str(leg.get("attach")) for leg in manifest.get("legs", []))
            report = load(src / f"{request}.attach.json")
            if not report.get("delta"):
                problems.append(f"{request}: collection failed, no usable klt pex report; launched job(s) {jobs}")
            else:
                problems += [f"{request}: {p}; launched job(s) {jobs}" for p in pex_job_problems(manifest, report)]
            missing = [n for n in pex_inputs(request) if not (src / request / n).exists()]
            if missing:
                problems.append(f"{request}: collection lacks {', '.join(missing)}; launched job(s) {jobs}")
            plan.append((request, None))
            continue
        sides = []
        placed = (record / f"grid-{request.replace('ramp-', '')}" / "klt-pex.report.json").exists()
        for side in SIDES:
            launched = launched_jobs(src, request, side)
            if reported_jobs(load(src / f"{request}-{side}.klt-sim.report.json")):
                sides.append(side)
            elif launched:
                problems.append(f"{request} {side}: collection failed, no usable report; launched job(s) {', '.join(launched)}")
        if placed and sides:
            problems.append(f"{request}: a complete klt pex report is already placed; this collection holds only {', '.join(sides)}")
        plan.append((request, sides))
    if problems:
        print("\n".join(problems), file=sys.stderr)
        print("nothing placed", file=sys.stderr)
        return 1
    for request, sides in plan:
        name = request.replace("ramp-", "")
        grid = record / f"grid-{name}"
        if sides is None:
            grid.mkdir(exist_ok=True)
            shutil.copy2(src / f"{request}.attach.json", grid / "klt-pex.report.json")
            shutil.copy2(src / f"{request}.pex-submit.json", grid / "pex-submit.json")
            for filename in pex_inputs(request):
                shutil.copy2(src / request / filename, grid / filename)
            for side in SIDES:
                (record / f"grid-{name}-{side}.klt-sim.report.json").unlink(missing_ok=True)
                for suffix in LEG_SUFFIXES:
                    (grid / f"{side}{suffix}").unlink(missing_ok=True)
            print(f"{request}: pex")
            continue
        for side in sides:
            grid.mkdir(exist_ok=True)
            shutil.copy2(src / f"{request}-{side}.klt-sim.report.json", record / f"grid-{name}-{side}.klt-sim.report.json")
            for suffix in LEG_SUFFIXES:
                path = src / f"{request}.{side}{suffix}"
                if path.exists():
                    shutil.copy2(path, grid / f"{side}{suffix}")
        print(f"{request}: {', '.join(sides) or 'no unit launched'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), Path(sys.argv[2])))
