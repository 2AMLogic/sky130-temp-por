#!/usr/bin/env python3
"""Place the collected leg reports of the reltol=1e-4 run into a record's layout, as compare_partial.py reads it.

usage: install-collected.py --record DIR [--input-origin RECORD] [--control RECORD] <collected-dir>
       install-collected.py --record DIR [...] --selftest    (copies of the record in a temporary directory only)
  --record, --input-origin, --control   as compare_partial.py takes them: the record to place into, the record its
                                        inputs were copied from and the control record
  <collected-dir>  what collect-legs.sh wrote: <request>.<side>-request.json, <request>.<side>-dut-testbench.spice,
                   <request>.<side>.batch-shards.json or .batch-receipt.json, <request>-<side>.klt-sim.report.json
                   and, for a completed one-corner request (collected with klt pex --attach), <request>.pex-submit.json,
                   <request>.attach.json and the generated requests and testbenches under <request>/.
This is the live copy (issue #845), pointed at a record: it loads compare_partial.py from the harness directory
above and configures it with the record, so the requests it places are the record's own and the selftest's fixtures
are the record's reports.
A rail (``ramp-<rail>``) is always placed leg by leg from its ``klt sim`` reports, whether or not its submit manifest
is complete: its legs are sharded, the manifest names each one's shard map by path, and the collected map names the
jobs. Only a one-corner request is placed from a ``klt pex`` report.
For each request the files go to grid-<name>/ and grid-<name>-<side>.klt-sim.report.json (name = request without
`ramp-`). A request with a complete `pex-submit.json` is placed as grid-<name>/klt-pex.report.json with both legs,
and its leg reports are not placed: compare_partial.py refuses a leg held by two reports. A leg report of the same job
is thereby redundant; one that ran as a job no placed report answers for refuses the collection. So a complete collection
retires the leg reports an earlier one placed for the same request, and a leg-by-leg collection is refused where
a complete one is already placed. Each leg of a complete collection must report the job its manifest names.

Nothing is replaced until the collection has been validated: it is placed on a copy of the record's reports and
submit table (fleet/submits.tsv) first, compare_partial.py must derive its files from that copy, and every leg the record already holds must still be there,
with the same job, class, cards and values where it had a value. A retry that read less is refused.

Every job the record or the collection knows of (reported, or named by a manifest, shard map or launch receipt) must
have a report answering for it afterwards, and each request must account for as many jobs as the submit table records,
so one collection has to restore every launch the record lacks. So a retry fills in the result of the same job, including one that was
launched without a report or recorded as aborted, and a different job cannot replace it. The record may lack a
report before the collection is applied: completeness is required of the result.

A launched leg (a launched shard, a launch receipt, or a complete manifest) must come with a usable report.
Otherwise every such leg is listed with its job ids, the exit code is 1 and nothing is placed: a failed collection
must not read as a unit that never ran.
"""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
#: The comparison harness this helper places for: the directory above, where compare_partial.py and compare_reltol.py live.
HARNESS = HERE.parent
SIDES = ("schematic", "extracted")
#: Shard states of a unit that was never launched (as compare_partial.py reads them).
UNLAUNCHED_STATES = ("pending", "submitted")
LEG_SUFFIXES = ("-request.json", "-dut-testbench.spice", ".batch-shards.json", ".batch-receipt.json")
REQUEST_NAME = re.compile(r"ramp-\dp\d{3}(-[fst]{2}n?\d+c)?(?=[.-]|$)")
#: The record to place into, the record its inputs were copied from and its control record; ``cli`` sets them.
RECORD: Path | None = None
INPUT_ORIGIN: str | None = None
CONTROL: str | None = None


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cr = _load("compare_reltol", HARNESS / "compare_reltol.py")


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


def ran_as(remote: dict) -> set:
    """The job ids an ``environment.remote`` block says ran (unfinished slots are the shard map's to show)."""
    fleet = remote.get("fleet") if remote.get("fleet") is not None else [remote]
    return {job.get("job_id") for job in fleet if job}


def launched_jobs(src: Path, request: str, side: str) -> list:
    """The job ids this leg's manifest, shard map, launch receipt and incoming reports show as launched: all of them,
    whichever is placed, so none can hide a job from another."""
    jobs = {leg.get("attach") for leg in load(src / f"{request}.pex-submit.json").get("legs", []) if leg.get("side") == side and not leg.get("sharded")}
    jobs |= ran_as((load(src / f"{request}-{side}.klt-sim.report.json").get("environment") or {}).get("remote") or {})
    for bench in load(src / f"{request}.attach.json").get("testbenches") or []:
        jobs |= ran_as((((bench.get("sides") or {}).get(side) or {}).get("environment") or {}).get("remote") or {})
    path = src / f"{request}.{side}.batch-shards.json"
    if path.exists():
        shards = json.loads(path.read_text())["shards"]
        jobs |= {str(s.get("job_id")) for s in shards if s.get("launched_at") or s.get("state") not in UNLAUNCHED_STATES}
    path = src / f"{request}.{side}.batch-receipt.json"
    if path.exists():
        jobs.add(str(json.loads(path.read_text()).get("job_id")))
    return sorted(str(job) for job in jobs if job)


def pex_inputs(request: str) -> list:
    return [f"00-request-{request}.{side}-{kind}" for side in SIDES for kind in ("request.json", "dut-testbench.spice")]


def load_harness():
    """The live compare_partial.py, configured with the record this run was pointed at (``cli``)."""
    module = _load("compare_partial", HARNESS / "compare_partial.py")
    module.configure(RECORD, INPUT_ORIGIN, CONTROL)
    return module


def cp_pin() -> str:
    """The client build the record's reports are held to; the selftest's stand-in client runs as it."""
    return cr.replay_binding()["collector_pin"]


def measured_legs(cp, reports: Path, require_complete: bool = True) -> dict:
    """(corner, leg) -> what the reports under `reports` hold of it."""
    paths = cp.default_paths(reports, require_complete)
    if not paths["supp"] and not paths["sim"]:
        return {}
    found, _ = cp.collect(paths, *cp.load_docs(paths))
    return found


def lost_evidence(old: dict, new: dict) -> list:
    """The legs of `old` that `new` drops, or holds differently although `old` had a value of them."""
    problems = []
    for key, was in sorted(old.items()):
        jobs = ", ".join(str(j.get("job_id")) for j in was["jobs"] if j)
        now = new.get(key)
        if now is None:
            problems.append(f"{' '.join(key)}: already placed, the retry would drop it; job(s) {jobs}")
            continue
        if all(v is None for v in was["values"].values()) and was["class"].get("v_resetn_end_v") is None:
            continue  # the same job may fill in its result; validate() refuses a different job
        kept = lambda leg: (
            {k: v for k, v in leg["class"].items() if k not in ("report", "testbench")},  # where it was read from
            leg["values"],
            leg["cards"],
            [j.get("job_id") for j in leg["jobs"] if j],
        )
        timed = [j.get("elapsed_seconds") for j in was["jobs"] if j and j.get("elapsed_seconds") is not None]
        if kept(was) != kept(now) or (timed and timed != [j.get("elapsed_seconds") for j in now["jobs"] if j]):
            problems.append(f"{' '.join(key)}: already measured, the retry reads it differently; job(s) {jobs}")
    return problems


def validate(plan: list, src: Path, record: Path) -> list:
    """Why the planned files must not be placed; they are tried on a copy of the record's reports and submit table."""
    cp = load_harness()
    with tempfile.TemporaryDirectory() as tmp:
        staged = Path(tmp)
        for path in record.glob("grid-*"):
            (shutil.copytree if path.is_dir() else shutil.copy2)(path, staged / path.name)
        table = record / "fleet" / "submits.tsv"
        if table.exists():  # the comparison reads it beside the reports, so the proposed result must satisfy it too
            (staged / "fleet").mkdir()
            shutil.copy2(table, staged / "fleet" / "submits.tsv")
        try:
            old = measured_legs(cp, staged, require_complete=False)
            # Every job the record or this collection knows of, reported or not (an aborted one has no value to
            # compare), must still be answered for afterwards: placing replaces reports, manifests and launch files.
            known = {(name, side, job) for (name, side), jobs in cp.accounted_jobs(staged).items() for job in jobs}
            known |= set(cp.unreported_launches(staged))
            known |= {(cp.grid_name(request), side, job) for request, _ in plan for side in SIDES for job in launched_jobs(src, request, side)}
            place(plan, src, staged)
            accounted = cp.accounted_jobs(staged)
            dropped = [f"{name} {side}: job {job} is on record or in this collection, and no report would answer for it" for name, side, job in sorted(known) if job not in accounted.get((name, side), set())]
            if dropped:
                return dropped
            paths = cp.default_paths(staged)
            if not paths["supp"] and not paths["sim"]:
                return []
            docs, expect = cp.load_docs(paths)
            cp.build(paths, docs, expect)
            return lost_evidence(old, measured_legs(cp, staged))
        except cp.FAILURES as e:
            return [f"the harness refuses the record with this collection: {type(e).__name__}: {e}"]


def complete_one_corner(cp) -> str | None:
    """The first one-corner request of this record, in ``compare_reltol.SUPPLEMENTARY`` order, that is placed as a
    complete ``klt pex`` report with its submit manifest; None when the record holds none."""
    for name in cp.SUPPLEMENTARY:
        report = cp.RECORD / cp.supp_report_name(name)
        if report.exists() and (report.parent / "pex-submit.json").exists():
            return name
    return None


def collected_rail_leg(cp) -> tuple[str, str] | None:
    """The first (rail, side) of this record whose leg is placed as a ``klt sim`` report; None when none is."""
    for rail in cp.RAILS:
        for side in SIDES:
            if (cp.RECORD / cp.sim_report_name(rail, side)).exists():
                return rail, side
    return None


def selftest() -> int:
    """Restore a withheld one-corner report from the same complete collection. Refuse one under other job ids, one
    with a receipt of a job its report does not answer for (given to the installer, or left in the scratch directory
    fleet/collect-legs.sh reads), one that would replace a recorded abort, and one that leaves a launch of the submit
    table unaccounted for. The fixtures are the first complete one-corner report and the first rail leg report this
    record holds; a case with no fixture in the record is reported as skipped."""
    cp = load_harness()
    request = complete_one_corner(cp)
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        record, src = Path(tmp) / "record", Path(tmp) / "collected"
        record.mkdir()
        if request is not None:
            (src / request).mkdir(parents=True)
        for path in cp.RECORD.glob("grid-*"):
            (shutil.copytree if path.is_dir() else shutil.copy2)(path, record / path.name)
        (record / "fleet").mkdir()
        shutil.copy2(cp.RECORD / "fleet" / "submits.tsv", record / "fleet" / "submits.tsv")
        before = measured_legs(cp, record)
        if request is None and any(cp.RECORD.glob("grid-*/pex-submit.json")):
            # the record holds a one-corner manifest, so a missing fixture is a lookup or placement defect
            print("selftest: the record holds a one-corner submit manifest but no fixture was selected")
            failures += 1
        elif request is None:
            print("selftest: no complete one-corner report in this record; its restore cases are skipped")
        else:
            failures += selftest_one_corner(tmp, record, src, request, cp, before)
        failures += selftest_rail(Path(tmp), cp)
    print("selftest: ok" if not failures else f"selftest: {failures} failure(s)")
    return 1 if failures else 0


def selftest_one_corner(tmp: Path, record: Path, src: Path, request: str, cp, before: dict) -> int:
    """The restore and refusal cases on the record's complete one-corner report ``request``."""
    failures = 0
    grid = (record / cp.supp_report_name(request)).parent
    report = (grid / "klt-pex.report.json").read_text()
    manifest = (grid / "pex-submit.json").read_text()
    (src / f"{request}.attach.json").write_text(report)
    (src / f"{request}.pex-submit.json").write_text(manifest)
    for name in pex_inputs(request):
        shutil.copy2(grid / name, src / request / name)
    (grid / "klt-pex.report.json").unlink()
    # other job ids, consistent with each other, must not replace the unreported ones
    other_report, other_manifest = report, manifest
    for leg in json.loads(manifest)["legs"]:
        other_report = other_report.replace(leg["attach"], leg["attach"] + "-other")
        other_manifest = other_manifest.replace(leg["attach"], leg["attach"] + "-other")
    (src / f"{request}.attach.json").write_text(other_report)
    (src / f"{request}.pex-submit.json").write_text(other_manifest)
    failures += main(src, record) != 1 or (grid / "klt-pex.report.json").exists() or (grid / "pex-submit.json").read_text() != manifest
    (src / f"{request}.attach.json").write_text(report)
    (src / f"{request}.pex-submit.json").write_text(manifest)
    failures += main(src, record) != 0 or measured_legs(cp, record) != before

    def refused() -> int:
        """1 unless the collection is refused and every file of the record is left as it was."""
        was = {p: p.read_bytes() for p in record.rglob("*") if p.is_file()}
        code = main(src, record)
        return int(code != 1 or was != {p: p.read_bytes() for p in record.rglob("*") if p.is_file()})

    # a complete manifest and report must not hide an incoming receipt of another job
    receipt = src / f"{request}.extracted.batch-receipt.json"
    receipt.write_text(json.dumps({"job_id": "klt-sim-fixture-other"}))
    failures += refused()
    receipt.unlink()
    # nor a standalone report of another job; one of the same job is redundant and is retired
    leg = json.loads(manifest)["legs"][0]
    standalone = src / f"{request}-{leg['side']}.klt-sim.report.json"
    standalone.write_text(json.dumps({"corners": [{}], "environment": {"remote": {"job_id": "klt-sim-fixture-other"}}}))
    failures += refused()
    standalone.write_text(json.dumps({"corners": [{}], "environment": {"remote": {"job_id": leg["attach"]}}}))
    failures += main(src, record) != 0 or measured_legs(cp, record) != before
    standalone.unlink()
    # an aborted leg on record, no values: its own job may fill them in, another job may not replace it
    aborted = json.loads(report)
    leg = next(leg for leg in json.loads(manifest)["legs"] if leg["side"] == "extracted")
    for row in aborted["delta"]:
        row["extracted_value"] = None
    tb = aborted["testbenches"][0]["sides"]["extracted"]
    for corner in tb["corners"]:
        corner["diagnostics"] = [{"code": "analysis_aborted", "message": "fixture"}]
        for measurement in corner.get("measurements") or []:
            measurement["value"] = None
    for name, text in (("klt-pex.report.json", json.dumps(aborted)), ("pex-submit.json", manifest)):
        (grid / name).write_text(text.replace(leg["attach"], leg["attach"] + "-aborted"))
    failures += refused()
    (grid / "klt-pex.report.json").write_text(json.dumps(aborted))
    (grid / "pex-submit.json").write_text(manifest)
    failures += main(src, record) != 0 or measured_legs(cp, record) != before
    # another request's report is missing too: the submit table records its launches, this collection lacks them
    others = [p for p in sorted(record.glob("grid-*/klt-pex.report.json")) if p.parent != grid]
    if not others:
        print("selftest: one one-corner report only; the withheld-other case is skipped")
    else:
        other = others[0].parent
        other.rename(Path(tmp) / "withheld")
        (grid / "klt-pex.report.json").unlink()
        failures += refused()
        (Path(tmp) / "withheld").rename(other)
        failures += main(src, record) != 0 or measured_legs(cp, record) != before
    failures += selftest_collector(Path(tmp), record, request, report, manifest)
    return int(failures)

def selftest_collector(tmp: Path, record: Path, request: str, report: str, manifest: str) -> int:
    """Failures of collect-legs.sh followed by the installer: a receipt of another job beside a complete
    manifest, and an incomplete manifest with no receipt, must both reach the installer and be refused. The fleet
    client is a local stand-in that prints the archived report, run as the record's pinned build."""
    scratch, bin_dir = tmp / "scratch" / request, tmp / "bin"
    scratch.mkdir(parents=True)
    bin_dir.mkdir()
    (bin_dir / "uvx").write_text('#!/bin/sh\ncat "$STUB_REPORT"\n')
    (bin_dir / "uvx").chmod(0o755)
    (tmp / "stub-report.json").write_text(report)
    env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", STUB_REPORT=str(tmp / "stub-report.json"), SCRATCH=str(scratch.parent), RECORD=str(RECORD), KLT_PIN=cp_pin())
    for name in pex_inputs(request):
        shutil.copy2(record / f"grid-{request.replace('ramp-', '')}" / name, scratch / name)

    def run(dest: str) -> tuple[int, Path]:
        out = tmp / dest
        script = HERE / "collect-legs.sh"
        return subprocess.run(["bash", str(script), str(out)], env=env).returncode, out

    def snapshot() -> dict:
        return {p: p.read_bytes() for p in record.rglob("*") if p.is_file()}

    was, failures = snapshot(), 0
    (scratch / "pex-submit.json").write_text(manifest)
    leg_dir = scratch / f"00-request-{request}" / "extracted"
    leg_dir.mkdir(parents=True)
    (leg_dir / "batch-receipt.json").write_text(json.dumps({"job_id": "klt-sim-fixture-other"}))
    code, out = run("with-receipt")
    failures += code != 0 or main(out, record) != 1 or snapshot() != was
    (leg_dir / "batch-receipt.json").unlink()
    code, out = run("complete")
    failures += code != 0 or main(out, record) != 0
    was = snapshot()
    other = json.loads(manifest)
    other["complete"] = False
    for leg in other["legs"]:
        leg["attach"] += "-other"
    (scratch / "pex-submit.json").write_text(json.dumps(other))
    _, out = run("incomplete")
    failures += main(out, record) != 1 or snapshot() != was
    return int(failures)


def selftest_rail(tmp: Path, cp) -> int:
    """Failures on a rail collection made of the first rail leg this record holds as a ``klt sim`` report: a
    sharded manifest, incomplete or complete, installs beside the collected map and is refused without it; and a
    report that names an older job in a slot the map shows as launched under another is refused. Skipped when the
    record holds no rail leg report."""
    leg = collected_rail_leg(cp)
    if leg is None:
        print("selftest: no rail leg klt-sim report in this record; the rail cases are skipped")
        return 0
    rail, side = leg
    request = f"ramp-{rail}"
    failures = 0
    for number, complete in enumerate((False, True)):
        src, record = tmp / f"rail-{number}", tmp / f"rail-record-{number}"
        src.mkdir()
        record.mkdir()
        grid = cp.RECORD / f"grid-{rail}"
        shutil.copy2(cp.RECORD / cp.sim_report_name(rail, side), src / f"{request}-{side}.klt-sim.report.json")
        for suffix in LEG_SUFFIXES:
            if (grid / f"{side}{suffix}").exists():
                shutil.copy2(grid / f"{side}{suffix}", src / f"{request}.{side}{suffix}")
        shard_map = src / f"{request}.{side}.batch-shards.json"
        legs = [{"side": side, "sharded": True, "attach": f"/scratch/{side}/batch-shards.json"}]
        (src / f"{request}.pex-submit.json").write_text(json.dumps({"complete": complete, "legs": legs}))
        original = shard_map.read_text()
        newer = json.loads(original)
        newer["shards"][1].update(job_id="klt-sim-fixture-newer", state="launched", launched_at="2026-12-26T10:00:00+00:00")
        shard_map.write_text(json.dumps(newer))
        failures += main(src, record) != 1 or any(record.iterdir())
        shard_map.unlink()
        failures += main(src, record) != 1 or any(record.iterdir())
        shard_map.write_text(original)
        failures += main(src, record) != 0 or not measured_legs(cp, record)
    return int(failures)


def main(src: Path, record: Path) -> int:
    names = sorted({m.group(0) for m in (REQUEST_NAME.match(p.name) for p in src.iterdir()) if m})
    cp = load_harness()
    plan, problems = [], []
    for request in names:
        manifest = load(src / f"{request}.pex-submit.json")
        for leg in manifest.get("legs", []):
            if leg.get("sharded") and not (src / f"{request}.{leg.get('side')}.batch-shards.json").exists():
                problems.append(f"{request} {leg.get('side')}: collection failed, the manifest's shard map {leg.get('attach')} was not collected")
        if manifest.get("complete") is True and cp.grid_name(request) not in cp.RAILS:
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
    problems = problems or validate(plan, src, record)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        print("nothing placed", file=sys.stderr)
        return 1
    place(plan, src, record)
    for request, sides in plan:
        print(f"{request}: {'pex' if sides is None else ', '.join(sides) or 'no unit launched'}")
    return 0


def place(plan: list, src: Path, record: Path) -> None:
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
            continue
        for side in sides:
            grid.mkdir(exist_ok=True)
            shutil.copy2(src / f"{request}-{side}.klt-sim.report.json", record / f"grid-{name}-{side}.klt-sim.report.json")
            for suffix in LEG_SUFFIXES:
                path = src / f"{request}.{side}{suffix}"
                if path.exists():
                    shutil.copy2(path, grid / f"{side}{suffix}")


def cli(argv: list[str] | None = None) -> int:
    """The command line: the record (validated and resolved as the harness does it), then ``--selftest`` or a collection."""
    global RECORD, INPUT_ORIGIN, CONTROL
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("collected", nargs="?", help="what collect-legs.sh wrote")
    parser.add_argument("--selftest", action="store_true", help="copies of the record in a temporary directory only")
    cr.record_args(parser)
    args = parser.parse_args(argv)
    try:
        cr.check(args.record is not None, "--record DIR is required: it names the record to place into")
        RECORD, CONTROL, INPUT_ORIGIN = cr.configure(args.record, args.input_origin, args.control)
    except (cr.CheckError, OSError, ValueError) as e:
        print(f"FAIL {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if args.selftest:
        return selftest()
    if args.collected is None:
        parser.error("a collected directory is required, or --selftest")
    return main(Path(args.collected), RECORD)


if __name__ == "__main__":
    raise SystemExit(cli())
