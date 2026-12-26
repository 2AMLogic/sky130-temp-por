#!/usr/bin/env python3
"""Replay collect-legs.sh and install-collected.py on this record's archived files, with a local stand-in for the
fleet client (no fleet access, no SPICE; everything is written under a temporary directory).

usage: python3 -I fleet/test_collect.py
"""
import copy
import hashlib
import importlib.util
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


def install(src: Path, record: Path):
    return subprocess.run([sys.executable, "-I", str(FLEET / "install-collected.py"), str(src), str(record)], capture_output=True, text=True)


def replay(tmp: Path, fail: str, drop: str = "", receipt: tuple = None) -> tuple:
    bin_dir, scratch, dest, out = tmp / "bin", tmp / "scratch", tmp / "collected", tmp / "record"
    for d in (bin_dir, scratch, out):
        d.mkdir(parents=True)
    (bin_dir / "uvx").write_text(FAKE)
    (bin_dir / "uvx").chmod(0o755)
    scratch_from_record(scratch)
    if receipt:  # an unfinished one-corner submit: no manifest, one launch receipt
        manifest, path, job = receipt
        (scratch / manifest).unlink()
        (scratch / path).parent.mkdir(parents=True)
        (scratch / path).write_text(json.dumps({"job_id": job}))
    if drop:
        (scratch / drop).unlink()
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "RECORD": str(RECORD), "FAIL_ATTACH": fail}
    collected = subprocess.run(["bash", str(FLEET / "collect-legs.sh"), str(scratch), str(dest)], env=env, capture_output=True, text=True)
    return collected, install(dest, out), out


def inventory(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.glob("grid-*/**/*") if p.is_file()} | {p.name: p.read_bytes() for p in root.glob("grid-*.json")}


def one_leg(src: Path, partial: Path) -> str:
    """A leg-by-leg collection of the one-corner schematic leg, as a `klt sim` report built from that side of the
    archived `klt pex` report; returns its job id."""
    pex = json.loads((src / f"{ONE}.attach.json").read_text())
    side = pex["testbenches"][0]["sides"]["schematic"]
    bench = src / ONE / f"00-request-{ONE}.schematic-dut-testbench.spice"
    digest = hashlib.sha256(bench.read_bytes()).hexdigest()
    report = json.loads((RECORD / "grid-3p630-schematic.klt-sim.report.json").read_text())
    remote = side["environment"]["remote"]
    report["environment"] = {**report["environment"], "netlist_sha256": digest, "remote": remote}
    report["provenance"]["input"]["content_hash"] = f"sha256:{digest}"
    # a `klt pex` report keeps the cards on its delta rows
    report["corners"] = [
        {**corner, "measurements": [{"name": r["measurement"], "value": r["schematic_value"], "status": r["schematic_status"]} for r in pex["delta"] if r["corner_id"] == corner["corner_id"]]}
        for corner in side["corners"]
    ]
    (partial / f"{ONE}-schematic.klt-sim.report.json").write_text(json.dumps(report))
    (partial / f"{ONE}.schematic.batch-receipt.json").write_text(json.dumps({"job_id": remote["job_id"]}))
    shutil.copy(bench, partial / f"{ONE}.schematic-dut-testbench.spice")
    shutil.copy(src / ONE / f"00-request-{ONE}.schematic-request.json", partial / f"{ONE}.schematic-request.json")
    return remote["job_id"]


def rail_retries(tmp: Path) -> list:
    """A retry over an already placed rail leg that reads less, or with another collector, replaces nothing."""
    failures = []
    name = "ramp-3p630-schematic.klt-sim.report.json"
    _, _, out = replay(tmp / "full", "")
    src = tmp / "full" / "collected"
    good = json.loads((src / name).read_text())
    before = inventory(out)
    lost = json.loads((src / name).read_text())
    victim = next(c for c in lost["corners"] if c["corner_id"] == "tt/3.630V/27C")
    gone = next(c for c in lost["corners"] if any(d.get("code") == "lost_shard" for d in c.get("diagnostics") or []))
    victim.update({k: v for k, v in gone.items() if k != "corner_id"})
    unpinned = copy.deepcopy(good)
    unpinned["provenance"]["klt_git_commit"] = "0" * 40
    for label, report, want in (("lost shard", lost, "already measured"), ("unpinned collector", unpinned, "collecting client")):
        (src / name).write_text(json.dumps(report))
        refused = install(src, out)
        if not refused.returncode or want not in refused.stderr or inventory(out) != before:
            failures.append(f"rail retry, {label}: not refused: {refused.stderr}")
    _, _, out = replay(tmp / "pex", "")
    src = tmp / "pex" / "collected"
    attach = json.loads((src / f"{ONE}.attach.json").read_text())
    attach["provenance"]["klt_git_commit"] = "0" * 40
    (src / f"{ONE}.attach.json").write_text(json.dumps(attach))
    before = inventory(out)
    refused = install(src, out)
    if not refused.returncode or "collecting client" not in refused.stderr or inventory(out) != before:
        failures.append(f"pex retry, unpinned collector: not refused: {refused.stderr}")
    # the generated inputs of a complete collection are checked too
    _, _, _ = replay(tmp / "uic", "")
    src = tmp / "uic" / "collected"
    request = src / ONE / f"00-request-{ONE}.extracted-request.json"
    doc = json.loads(request.read_text())
    doc["analysis"]["args"] = doc["analysis"]["args"].removesuffix(" uic")
    request.write_text(json.dumps(doc))
    empty = tmp / "uic-record"
    empty.mkdir()
    refused = install(src, empty)
    if not refused.returncode or "request differs" not in refused.stderr or inventory(empty):
        failures.append(f"generated request without uic: not refused: {refused.stderr}")
    return failures


def retries(tmp: Path) -> list:
    """Retries into one destination: a schematic leg alone, then the complete collection, then the leg alone again;
    and a manifest whose job ids are swapped against the report."""
    failures = []
    _, installed, full = replay(tmp / "full", "")
    src = tmp / "full" / "collected"
    partial, out = tmp / "partial", tmp / "record"
    partial.mkdir()
    out.mkdir()
    job = one_leg(src, partial)
    stale = out / "grid-3p630-sfn40c-schematic.klt-sim.report.json"
    first = install(partial, out)
    if first.returncode or not stale.exists():
        failures.append(f"partial install: {first.stderr}")
    second = install(src, out)
    if second.returncode or stale.exists() or (out / "grid-3p630-sfn40c" / "schematic.batch-receipt.json").exists():
        failures.append(f"complete over partial: exit {second.returncode}, earlier leg left behind: {second.stderr}")
    third = install(partial, out)
    if not third.returncode or stale.exists():
        failures.append(f"partial over complete: not refused: {third.stderr}")
    manifest = json.loads((src / f"{ONE}.pex-submit.json").read_text())
    a, b = manifest["legs"]
    a["attach"], b["attach"] = b["attach"], a["attach"]
    (src / f"{ONE}.pex-submit.json").write_text(json.dumps(manifest))
    swapped = tmp / "swapped"
    swapped.mkdir()
    refused = install(src, swapped)
    if not refused.returncode or "the manifest says" not in refused.stderr or inventory(swapped):
        failures.append(f"swapped manifest ids: not refused: {refused.stderr}")
    return failures


def rerun_discovery(tmp: Path) -> list:
    """The whole-grid harness on what the documented re-run leaves: three rail reports and the one one-corner
    report the installer placed. The other three committed requests are planned runs, not missing reports."""
    spec = importlib.util.spec_from_file_location("compare_reltol", RECORD / "comparison" / "compare_reltol.py")
    cr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cr)
    _, installed, out = replay(tmp / "full", "")
    for rail in cr.RAILS:  # the control's reports, only so that discovery has something to load
        (out / f"grid-{rail}").mkdir(exist_ok=True)
        shutil.copy(cr.PEX / "records" / cr.CONTROL_RECORD / cr.report_name(rail), out / cr.report_name(rail))
    paths = cr.default_paths(out)
    missing = [str(p) for p in [*paths["run"].values(), *paths["supp"].values()] if not p.exists()]
    if installed.returncode or missing or list(paths["supp"]) != [ONE]:
        return [f"re-run discovery: supplementary {list(paths['supp'])}, missing {missing}: {installed.stderr}"]
    cr.load_docs(paths)
    return []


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
        unfinished = (f"{ONE}/pex-submit.json", f"{ONE}/00-request-{ONE}/schematic/batch-receipt.json", jobs[ONE])
        for request, drop in (("ramp-3p300", "ramp-3p300/00-request-ramp-3p300.schematic-request.json"), (ONE, f"{ONE}/00-request-{ONE}.schematic-request.json")):
            collected, installed, out = replay(Path(tmp) / f"missing-{request}", "", drop, unfinished if request == ONE else None)
            if not collected.returncode or not installed.returncode or jobs[request] not in installed.stderr:
                failures.append(f"missing {request} request: exit {collected.returncode}/{installed.returncode}: {installed.stderr}")
            if inventory(out):
                failures.append(f"missing {request} request: files were placed")
    with tempfile.TemporaryDirectory() as tmp:
        failures += retries(Path(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        failures += rail_retries(Path(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        failures += rerun_discovery(Path(tmp))
    with tempfile.TemporaryDirectory() as tmp:
        got = table_counts(Path(tmp))
        if got != ["1", "2", "2 attempts, 2 distinct units launched"]:
            failures.append(f"submit table counts: {got}")
    print("\n".join(failures) or "test_collect: ok")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
