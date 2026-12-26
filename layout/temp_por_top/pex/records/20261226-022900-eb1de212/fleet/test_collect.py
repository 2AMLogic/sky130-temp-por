#!/usr/bin/env python3
"""Replay collect-legs.sh and install-collected.py on this record's archived files, with a local stand-in for the
fleet client (no fleet access, no SPICE; everything is written under a temporary directory).

usage: python3 -I fleet/test_collect.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FLEET = Path(__file__).resolve().parent
RECORD = FLEET.parent
ONE = "ramp-3p630-sfn40c"
RAILS = ("ramp-3p300", "ramp-3p630")

# Stands in for `uvx --from <pin> klt ...`: answers each attach from the archived report.
FAKE = """#!/usr/bin/env python3
import os, shutil, sys
args = sys.argv[1:]
record = os.environ["RECORD"]
target = next((a for a in args if a.endswith("-request.json") or a.endswith("pex-submit.json")), "")
if os.environ.get("FAIL_ATTACH") and os.environ["FAIL_ATTACH"] in target:
    sys.exit(1)
if "pex" in args:
    sys.stdout.write(open(record + "/grid-3p630-sfn40c/klt-pex.report.json").read())
else:
    name, side = os.path.basename(target)[len("00-request-ramp-"):-len("-request.json")].split(".")
    shutil.copy(f"{record}/grid-{name}-{side}.klt-sim.report.json", args[args.index("--report-out") + 1])
"""


def scratch_from_record(scratch: Path) -> None:
    for request in RAILS:
        grid = RECORD / request.replace("ramp-", "grid-")
        leg = scratch / request / f"00-request-{request}" / "schematic"
        leg.mkdir(parents=True)
        shutil.copy(grid / "schematic.batch-shards.json", leg / "batch-shards.json")
        for suffix in ("-request.json", "-dut-testbench.spice"):
            shutil.copy(grid / f"schematic{suffix}", scratch / request / f"00-request-{request}.schematic{suffix}")
    (scratch / ONE).mkdir()
    for path in (RECORD / "grid-3p630-sfn40c").glob("*"):
        if path.name != "klt-pex.report.json":
            shutil.copy(path, scratch / ONE / path.name)


def replay(tmp: Path, fail: str) -> tuple:
    bin_dir, scratch, dest, out = tmp / "bin", tmp / "scratch", tmp / "collected", tmp / "record"
    for d in (bin_dir, scratch, out):
        d.mkdir(parents=True)
    (bin_dir / "uvx").write_text(FAKE)
    (bin_dir / "uvx").chmod(0o755)
    scratch_from_record(scratch)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "RECORD": str(RECORD), "FAIL_ATTACH": fail}
    collected = subprocess.run(["bash", str(FLEET / "collect-legs.sh"), str(scratch), str(dest)], env=env, capture_output=True, text=True)
    installed = subprocess.run([sys.executable, "-I", str(FLEET / "install-collected.py"), str(dest), str(out)], capture_output=True, text=True)
    return collected, installed, out


def inventory(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.glob("grid-*/**/*") if p.is_file()} | {p.name: p.read_bytes() for p in root.glob("grid-*.json")}


def table_counts(tmp: Path) -> list:
    """build_submits.py on two launch receipts, one written fractionally into the attempt's logged end second,
    after an earlier attempt that had launched one of them: distinct jobs, not a sum over rows."""
    scratch, out, name = tmp / "scratch", tmp / "record", ONE
    (scratch / "att").mkdir(parents=True)
    end = 1798258772  # 2026-12-26T04:19:32Z
    for side, job, mtime in (("schematic", "klt-sim-a", end - 3300), ("extracted", "klt-sim-b", end + 0.4)):
        leg = scratch / name / f"00-request-{name}" / side
        leg.mkdir(parents=True)
        (leg / "batch-receipt.json").write_text(json.dumps({"job_id": job}))
        os.utime(leg / "batch-receipt.json", (mtime, mtime))
    lines = []
    for attempt, rc, when in ((1, 1, "2026-12-26T03:34:48Z"), (2, 0, "2026-12-26T04:19:32Z")):
        lines.append(f"submit attempt {attempt} exit={rc} {when}")
        (scratch / "att" / f"{name}.attempt{attempt}.err").write_text("")
    (scratch / f"{name}.timeline").write_text("\n".join(lines) + "\n")
    ran = subprocess.run([sys.executable, "-I", str(FLEET / "build_submits.py"), str(scratch), str(out)], capture_output=True, text=True)
    rows = (out / "fleet" / "submits.tsv").read_text().splitlines()[1:]
    return [r.split("\t")[7] for r in rows] + [ran.stdout.strip()]


def main() -> int:
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        collected, installed, out = replay(Path(tmp) / "ok", "")
        if collected.returncode or installed.returncode:
            failures.append(f"full replay: exit {collected.returncode}/{installed.returncode}: {installed.stderr}")
        got, want = inventory(out), inventory(RECORD)
        if got != want:
            differing = sorted(k for k in set(got) | set(want) if got.get(k) != want.get(k))
            failures.append(f"full replay: installed files differ from the record: {differing}")
        jobs = {ONE: json.loads((RECORD / "grid-3p630-sfn40c" / "pex-submit.json").read_text())["legs"][0]["attach"], "ramp-3p300": "klt-sim-1870f15b2b66"}
        for request, fail in (("ramp-3p300", "00-request-ramp-3p300."), (ONE, f"{ONE}/pex-submit.json")):
            collected, installed, out = replay(Path(tmp) / request, fail)
            if not collected.returncode or not installed.returncode or jobs[request] not in installed.stderr:
                failures.append(f"failed {request} attach: exit {collected.returncode}/{installed.returncode}: {installed.stderr}")
            if inventory(out):
                failures.append(f"failed {request} attach: files were placed")
    with tempfile.TemporaryDirectory() as tmp:
        got = table_counts(Path(tmp))
        if got != ["1", "2", "2 attempts, 2 distinct units launched"]:
            failures.append(f"submit table counts: {got}")
    print("\n".join(failures) or "test_collect: ok")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
