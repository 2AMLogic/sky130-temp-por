#!/usr/bin/env python3
"""Tests of the live fleet helpers of the reltol=1e-4 submit window (issue #845). Stdlib only, no SPICE, no klt, no
fleet, no AWS access, no PDK: the client is a stand-in on PATH that records its command line.

The fleet helpers under ``layout/temp_por_top/pex/reltol/fleet/`` are the one copy every submit window runs; before
#845 each window committed its own copy under its record, with that window's scratch path, client commit and corner
table written into it, and CI ran none of them. These tests hold the live copy to:

* its parameters: no helper runs without ``SCRATCH``, ``RECORD`` and ``KLT_PIN`` (``PROVISIONER`` for
  ``fleet-holds.sh``), no helper source holds a record name, a scratch path, a client commit or a corner table, and
  evidence of a request the record does not declare is refused;
* ``install-collected.py --selftest`` against the sixth window, the newest record with reports, writing nothing
  under ``records/`` (its collector cases run ``collect-legs.sh`` with the stand-in client);
* ``collect-legs.sh`` and ``submit-request.sh`` end to end on a synthetic scratch with the stand-in client;
* ``build_submits.py`` on a synthetic scratch: every refusal leaves the record untouched, and the seventh window's
  committed ledger and refusal envelopes are reproduced byte for byte from its committed timelines and client stderr;
* the small helpers on a synthetic scratch: ``status.py``, ``merge_scratch.py``, ``fleet_jobs_index.py`` and ``stop-rail.py``.

Run: python3 -I layout/temp_por_top/pex/reltol/test_fleet_helpers.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
FLEET = HERE / "fleet"
RECORDS = HERE.parent / "records"
SIXTH, SIXTH_ORIGIN = "20261226-195408-8c162f5e", "20261226-172738-cd024157"
SEVENTH = "20261226-225259-231d6e00"
PIN = "0123456789ab"
SOURCE = f"git+https://github.com/2AMLogic/klayout-tools@{PIN}"
RAILS = ("ramp-2p970", "ramp-3p300", "ramp-3p630")
CORNERS = ("ramp-2p970-ff27c", "ramp-3p630-tt125c")
MESSAGE = "testbench '00-request-ramp-2p970': batch backend failed: error: 96 vCPU already running"
ENVELOPE = {"schema_version": 1, "error": {"command": "pex", "message": MESSAGE, "code": "batch_no_capacity"}}

#: The stand-in client: ``uvx`` on PATH. It records the klt command line it was given and answers as the fleet would.
STUB = f'''#!{sys.executable}
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
assert args[0] == "--from" and args[2] == "klt", args
Path(os.environ["STUB_LOG"]).open("a").write(json.dumps([args[1], *args[3:]]) + "\\n")
cmd = args[3:]
report = Path(os.environ["STUB_REPORT"]).read_text()
if cmd[0] == "pex" and "--submit-only" in cmd:
    calls = Path(os.environ["STUB_CALLS"])
    calls.mkdir(exist_ok=True)
    attempt = len(list(calls.glob("submit-*"))) + 1
    (calls / f"submit-{{attempt}}").touch()
    if os.environ.get("STUB_REFUSE_FIRST") and attempt == 1:
        refusal = {{"schema_version": 1, "error": {{"command": "pex", "message": "refused", "code": "batch_no_capacity"}}}}
        Path(cmd[cmd.index("--envelope-out") + 1]).write_text(json.dumps(refusal, indent=2) + "\\n")
        sys.stderr.write("klt: batch job klt-sim-stub submitting\\n" + json.dumps(refusal) + "\\n")
        sys.exit(1)
    Path(cmd[cmd.index("--envelope-out") + 1]).write_text(json.dumps({{"schema_version": 1}}) + "\\n")
    outdir = Path(cmd[cmd.index("--outdir") + 1])
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "pex-submit.json").write_text(json.dumps({{"complete": True, "legs": [{{"side": "schematic", "attach": "klt-sim-stub-s"}}, {{"side": "extracted", "attach": "klt-sim-stub-e"}}]}}) + "\\n")
elif cmd[0] == "pex":
    sys.stdout.write(report)
elif cmd[0] == "sim" and "--report-out" in cmd:
    Path(cmd[cmd.index("--report-out") + 1]).write_text(report)
elif cmd[0] == "sim" and "--job-status" in cmd:
    print(json.dumps({{"state": os.environ.get("STUB_JOB_STATE", "done")}}))
else:
    sys.exit(3)
'''


def run(helper: str, *args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    """Run a helper as its user does: bash for a shell helper, this python with -I for a python one."""
    argv = ["bash", str(FLEET / helper), *args] if helper.endswith(".sh") else [sys.executable, "-I", str(FLEET / helper), *args]
    return subprocess.run(argv, capture_output=True, text=True, env={**os.environ, **(env or {})})


class StandIn:
    """A synthetic window: a record that declares the rails and two one-corner requests, a scratch directory and the
    stand-in client on PATH. ``env()`` is the environment a helper needs."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.record, self.scratch, self.calls = tmp / "record", tmp / "scratch", tmp / "calls"
        (self.record / "pextb-grid").mkdir(parents=True)
        self.scratch.mkdir()
        for name in (*RAILS, *CORNERS):
            self.declare(name)
        self.bin = tmp / "bin"
        self.bin.mkdir()
        (self.bin / "uvx").write_text(STUB)
        (self.bin / "sleep").write_text("#!/bin/sh\nexit 0\n")
        for p in self.bin.iterdir():
            p.chmod(0o755)
        self.report = tmp / "report.json"
        self.report.write_text(json.dumps({"testbenches": [{"sides": {}}], "delta": [], "corners": [{}], "environment": {"remote": {"job_id": "klt-sim-stub"}}}))

    def declare(self, name: str) -> None:
        (self.record / "pextb-grid" / f"request-{name}.json").write_text("{}\n")

    def env(self, **extra) -> dict:
        return {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "SCRATCH": str(self.scratch), "RECORD": str(self.record), "KLT_PIN": PIN, "STUB_LOG": str(self.tmp / "stub.log"), "STUB_REPORT": str(self.report), "STUB_CALLS": str(self.calls), **extra}

    def calls_made(self) -> list[list[str]]:
        return [json.loads(line) for line in (self.tmp / "stub.log").read_text().splitlines()] if (self.tmp / "stub.log").exists() else []


def timeline(name: str, *attempts: tuple[int, str, str, str]) -> str:
    """A submit-request.sh timeline: ``(attempt, start, exit, end)`` per attempt."""
    lines = [f"runner pid=1 name={name} start {attempts[0][1]}"]
    for attempt, start, code, end in attempts:
        lines += [f"submit attempt {attempt} start {start}", f"submit attempt {attempt} exit={code} {end}"]
    return "\n".join(lines) + "\n"


def scratch_window(tmp: Path) -> tuple[Path, Path]:
    """A synthetic record (the rails and two one-corner requests) and its scratch: a rail refused once, a one-corner
    request refused then submitted with a complete manifest. Returns (record, scratch)."""
    record, scratch = tmp / "record", tmp / "scratch"
    (record / "pextb-grid").mkdir(parents=True)
    (scratch / "att").mkdir(parents=True)
    for name in (*RAILS, *CORNERS):
        (record / "pextb-grid" / f"request-{name}.json").write_text("{}\n")
    (scratch / "ramp-2p970.timeline").write_text(timeline("ramp-2p970", (1, "2026-12-27T00:00:00Z", "1", "2026-12-27T00:10:00Z")))
    (scratch / "att" / "ramp-2p970.attempt1.err").write_text("klt: batch job klt-sim-1 submitting\n" + json.dumps(ENVELOPE, indent=2) + "\n")
    (scratch / "ramp-2p970-ff27c.timeline").write_text(timeline("ramp-2p970-ff27c", (1, "2026-12-27T00:00:00Z", "1", "2026-12-27T00:10:00Z"), (2, "2026-12-27T00:10:10Z", "0", "2026-12-27T00:10:20Z")) + "attach start 2026-12-27T00:10:20Z\nattach exit=0 2026-12-27T00:10:30Z\n")
    (scratch / "att" / "ramp-2p970-ff27c.attempt1.err").write_text(json.dumps(ENVELOPE) + "\n")
    (scratch / "att" / "ramp-2p970-ff27c.attempt2.err").write_text("")
    (scratch / "ramp-2p970-ff27c").mkdir()
    (scratch / "ramp-2p970-ff27c" / "pex-submit.json").write_text(json.dumps({"complete": True, "legs": [{"side": "schematic", "attach": "klt-sim-a"}, {"side": "extracted", "attach": "klt-sim-b"}]}))
    return record, scratch


LEDGER = (
    "target\trequest\tattempt\tstart_utc\tend_utc\texit_code\tcode\tshards_launched_by_request_after_attempt\tmessage\n"
    f"2.970V rail\tramp-2p970\t1\t2026-12-27T00:00:00Z\t2026-12-27T00:10:00Z\t1\tbatch_no_capacity\t0\t{MESSAGE}\n"
    f"one corner ff/2.970V/27C\tramp-2p970-ff27c\t1\t2026-12-27T00:00:00Z\t2026-12-27T00:10:00Z\t1\tbatch_no_capacity\t0\t{MESSAGE}\n"
    "one corner ff/2.970V/27C\tramp-2p970-ff27c\t2\t2026-12-27T00:10:10Z\t2026-12-27T00:10:20Z\t0\tsubmitted\t2\t\n"
)


class ParametersAreNotDefaults(unittest.TestCase):
    """No helper runs without its window's values, and none holds them as a literal."""

    def test_shell_helpers_refuse_to_run_without_their_parameters(self):
        """Each shell helper names the parameter it lacks and exits 2 before reading or writing anything; with every
        parameter it runs past the check (the runners stop at once at a deadline, the monitors' loop at END_EPOCH)."""
        with tempfile.TemporaryDirectory() as tmp:
            provisioner = Path(tmp) / "batch-fleet-provision.sh"
            provisioner.write_text("#!/bin/sh\nexit 0\n")
            provisioner.chmod(0o755)
            good = {"PATH": os.environ["PATH"], "SCRATCH": tmp, "RECORD": str(RECORDS / SEVENTH), "KLT_PIN": PIN, "PROVISIONER": str(provisioner), "END_EPOCH": "1", "DEADLINE_EPOCH": "1"}
            #: helper -> (arguments, the parameters it needs, its exit code with every parameter set)
            cases = {"submit-request.sh": (["ramp-2p970"], ["SCRATCH", "RECORD", "KLT_PIN"], 2), "chain-requests.sh": ([str(Path(tmp) / "log"), "ramp-2p970"], ["SCRATCH", "RECORD", "KLT_PIN"], None), "collect-legs.sh": ([str(Path(tmp) / "dest")], ["SCRATCH", "RECORD", "KLT_PIN"], 0), "fleet-condition.sh": ([], ["SCRATCH", "KLT_PIN"], 0), "fleet-holds.sh": ([], ["SCRATCH", "PROVISIONER"], 0)}
            for helper, (args, needed, complete) in cases.items():
                with self.subTest(helper=helper, without="every parameter"):
                    proc = run(helper, *args, env={"PATH": os.environ["PATH"]})
                    self.assertEqual(proc.returncode, 2, proc.stderr)
                    self.assertIn(needed[0] + "=<", proc.stderr)
                    self.assertIn("no default", proc.stderr)
                for missing in needed:
                    with self.subTest(helper=helper, without=missing):
                        proc = run(helper, *args, env={k: v for k, v in good.items() if k != missing})
                        self.assertEqual(proc.returncode, 2, proc.stderr)
                        self.assertIn(missing + "=<", proc.stderr)
                if complete is not None:
                    with self.subTest(helper=helper, with_every_parameter=True):
                        proc = run(helper, *args, env=good)
                        self.assertEqual(proc.returncode, complete, proc.stderr)
            self.assertEqual((Path(tmp) / "ramp-2p970.timeline").read_text().splitlines()[-1].split(" before ")[0], "deadline/STOP reached")
            self.assertEqual(re.sub(r"^\S+ ", "", (Path(tmp) / "dest" / "collect.log").read_text().splitlines()[-1]), "collect end failed=0")
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["att", "batch-fleet-provision.sh", "dest", "ramp-2p970.timeline"])  # no monitor wrote a read

    def test_a_malformed_value_is_refused_not_fallen_back_from(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"PATH": os.environ["PATH"], "SCRATCH": tmp, "RECORD": str(RECORDS / SEVENTH), "KLT_PIN": PIN}
            self.assertIn("KLT_PIN=<commit> is required", run("collect-legs.sh", str(Path(tmp) / "d"), env={**env, "KLT_PIN": "latest"}).stderr)
            self.assertIn("holds no pextb-grid/", run("collect-legs.sh", str(Path(tmp) / "d"), env={**env, "RECORD": tmp}).stderr)
            self.assertIn("is not a directory", run("collect-legs.sh", str(Path(tmp) / "d"), env={**env, "RECORD": str(Path(tmp) / "nowhere")}).stderr)
            self.assertFalse((Path(tmp) / "d").exists())

    def test_python_helpers_require_the_record_and_the_scratch(self):
        for helper in ("build_submits.py", "fleet_jobs_index.py", "status.py", "merge_scratch.py"):
            with self.subTest(helper=helper):
                for args in ([], ["--record", SIXTH], ["--scratch", "/tmp"]):
                    proc = run(helper, *args)
                    self.assertEqual(proc.returncode, 2, proc.stderr)
                    self.assertIn("required", proc.stderr)
        self.assertEqual(run("install-collected.py", "x").returncode, 1)
        self.assertIn("--record DIR is required", run("install-collected.py", "x").stderr)

    def test_no_helper_holds_a_record_name_a_scratch_path_a_client_commit_or_a_corner_table(self):
        fixed = {"a record name": re.compile(r"\b[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\b"), "a scratch path": re.compile(r"/tmp/"), "a client commit": re.compile(r"\b[0-9a-f]{12,40}\b"), "a corner table": re.compile(r"^\s*(CORNERS|RAILS)\s*=", re.M)}
        for helper in sorted(FLEET.iterdir()):
            if helper.suffix in (".py", ".sh"):
                for what, pattern in fixed.items():
                    with self.subTest(helper=helper.name, holds=what):
                        self.assertIsNone(pattern.search(helper.read_text()), helper.name)


class InstallCollectedSelftest(unittest.TestCase):
    """The installer's retry and job-accounting cases on the newest record with reports, run from the live location."""

    def test_selftest_passes_against_the_sixth_window_and_writes_nothing_under_records(self):
        before = {p: p.stat().st_mtime_ns for p in RECORDS.rglob("*") if p.is_file()}
        proc = run("install-collected.py", "--record", SIXTH, "--input-origin", SIXTH_ORIGIN, "--selftest")
        after = {p: p.stat().st_mtime_ns for p in RECORDS.rglob("*") if p.is_file()}
        self.assertEqual((proc.returncode, after == before), (0, True), proc.stderr)
        self.assertIn("selftest: ok", proc.stdout)

    def test_a_record_name_is_resolved_and_a_missing_one_refused(self):
        proc = run("install-collected.py", "--record", "nope", "--selftest")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("is not a record name", proc.stderr)
        proc = run("install-collected.py", "--record", SEVENTH, "--input-origin", SIXTH, "--selftest")  # the seventh window ran no unit
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("no complete one-corner report in this record; its restore cases are skipped", proc.stdout)
        self.assertIn("no rail leg klt-sim report in this record; the rail cases are skipped", proc.stdout)
        self.assertTrue(proc.stdout.endswith("selftest: ok\n"))


class BuildSubmits(unittest.TestCase):
    """build_submits.py on a synthetic scratch, and on the seventh window's committed evidence."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.record, self.scratch = scratch_window(self.tmp)

    def build(self, scratch: Path | None = None) -> subprocess.CompletedProcess:
        return run("build_submits.py", "--record", str(self.record), "--scratch", str(scratch or self.scratch))

    def test_the_ledger_and_the_envelopes_are_written_and_a_rerun_is_byte_for_byte(self):
        proc = self.build()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        fleet = self.record / "fleet"
        self.assertEqual((fleet / "submits.tsv").read_text(), LEDGER)
        for name in ("2p970", "2p970-ff27c"):
            self.assertEqual((fleet / f"submit-error-{name}-attempt1.json").read_text(), json.dumps(ENVELOPE, indent=2) + "\n")
        self.assertEqual(sorted(p.name for p in fleet.iterdir()), ["submit-error-2p970-attempt1.json", "submit-error-2p970-ff27c-attempt1.json", "submits.tsv"])
        self.assertIn("| `ramp-2p970-ff27c` | 2: 00:00:00, 00:10:10 |", proc.stderr)
        self.assertEqual(proc.stdout, "3 attempts, 2 distinct units launched\n")  # the complete manifest's two legs
        was = self.snapshot()
        self.assertEqual(self.build().returncode, 0)
        self.assertEqual(self.snapshot(), was)

    def snapshot(self) -> dict:
        return {p.relative_to(self.record): p.read_bytes() for p in self.record.rglob("*") if p.is_file()}

    def refusals(self) -> tuple[dict, dict]:
        """The refusals on a scratch that is not the window's, and the record as it was before any of them."""
        was = self.snapshot()
        cases = {}
        proc = self.build(self.tmp / "missing")
        cases["missing scratch"] = (proc, f"scratch directory {self.tmp / 'missing'} does not exist")
        empty = self.tmp / "empty"
        (empty / "att").mkdir(parents=True)
        cases["no attempt"] = (self.build(empty), f"{empty} holds no submit attempt")
        (self.scratch / "att" / "ramp-2p970.attempt1.err").unlink()
        cases["failed attempt without error output"] = (self.build(), f"ramp-2p970 attempt 1 exited 1 and {self.scratch} holds no error output for it")
        (self.scratch / "att" / "ramp-2p970.attempt1.err").write_text(json.dumps(ENVELOPE) + "\n")
        return cases, was

    def test_every_refusal_leaves_the_record_untouched(self):
        cases, was = self.refusals()
        for what, (proc, message) in cases.items():
            with self.subTest(refusal=what):
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertEqual(proc.stderr.splitlines()[-1], f"refusing to write: {message}")
                self.assertEqual(proc.stdout, "")
        self.assertEqual(self.snapshot(), was)
        self.assertEqual(self.build().returncode, 0)
        ledger = self.snapshot()
        extra = LEDGER + f"one corner tt/3.630V/125C\tramp-3p630-tt125c\t1\t2026-12-27T00:00:00Z\t2026-12-27T00:10:00Z\t1\tbatch_no_capacity\t0\t{MESSAGE}\n"
        changed = LEDGER.replace("2026-12-27T00:10:20Z", "2026-12-27T00:10:21Z")
        for what, table, named in (("a dropped recorded row", extra, "ramp-3p630-tt125c attempt 1"), ("a changed recorded row", changed, "ramp-2p970-ff27c attempt 2")):
            with self.subTest(refusal=what):
                (self.record / "fleet" / "submits.tsv").write_text(table)
                before = self.snapshot()
                proc = self.build()
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertIn(f"refusing to write: {self.scratch} does not reproduce 1 recorded attempt(s): {named}", proc.stderr)
                self.assertEqual(self.snapshot(), before)
        (self.record / "fleet" / "submits.tsv").write_text(LEDGER)
        self.assertEqual(self.snapshot(), ledger)

    def test_evidence_of_an_undeclared_request_is_refused(self):
        was = self.snapshot()
        refusal = "refusing to write: " + str(self.scratch) + " holds evidence of a request the record does not declare: "
        for what, path, make, unmake in (
            ("a timeline", self.scratch / "ramp-x.timeline", lambda p: p.write_text(""), Path.unlink),
            ("a run directory", self.scratch / "ramp-x", Path.mkdir, Path.rmdir),
            ("an attempt file", self.scratch / "att" / "ramp-x.attempt1.err", lambda p: p.write_text(""), Path.unlink),
        ):
            with self.subTest(evidence=what):
                make(path)
                proc = self.build()
                self.assertEqual(proc.returncode, 1, proc.stderr)
                self.assertEqual(proc.stderr, refusal + "ramp-x\n")
                unmake(path)
        (self.record / "pextb-grid" / "request-ramp-x.json").write_text("{}\n")  # a file the harness refuses too
        proc = self.build()
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("refusing to write: pextb-grid/request-ramp-x.json names neither a rail request nor a one-corner request", proc.stderr)
        (self.record / "pextb-grid" / "request-ramp-x.json").unlink()
        self.assertEqual(self.snapshot(), was)

    def test_a_request_the_ledger_attempted_keeps_its_file(self):
        self.assertEqual(self.build().returncode, 0)
        (self.record / "pextb-grid" / "request-ramp-2p970-ff27c.json").unlink()
        proc = self.build()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("records an attempt for a request with no file under pextb-grid/: ramp-2p970-ff27c", proc.stderr)

    def test_the_seventh_windows_ledger_is_reproduced_from_its_committed_evidence(self):
        """The timelines under fleet/timelines/ and the client's stderr under fleet/klt-stderr/ are all the window
        committed of its scratch; placed in a throwaway scratch they give the committed ledger byte for byte."""
        seventh = RECORDS / SEVENTH
        record, scratch = self.tmp / "seventh-record", self.tmp / "seventh-scratch"
        shutil.copytree(seventh / "pextb-grid", record / "pextb-grid")
        (scratch / "att").mkdir(parents=True)
        for path in (seventh / "fleet" / "timelines").glob("*.timeline"):
            shutil.copy2(path, scratch / path.name)
        for path in (seventh / "fleet" / "klt-stderr").glob("*.txt"):
            stem = path.stem
            shutil.copy2(path, scratch / "att" / f"ramp-{stem.split('-attempt')[0]}.attempt{stem.split('-attempt')[1]}.err")
        before = {p: p.stat().st_mtime_ns for p in RECORDS.rglob("*") if p.is_file()}
        proc = run("build_submits.py", "--record", str(record), "--scratch", str(scratch))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "12 attempts, 0 distinct units launched\n")
        self.assertEqual((record / "fleet" / "submits.tsv").read_bytes(), (seventh / "fleet" / "submits.tsv").read_bytes())
        committed = sorted(p.name for p in (seventh / "fleet").glob("submit-error-*.json"))
        self.assertEqual(sorted(p.name for p in (record / "fleet").iterdir()), [*committed, "submits.tsv"])
        for name in committed:
            self.assertEqual((record / "fleet" / name).read_bytes(), (seventh / "fleet" / name).read_bytes(), name)
        self.assertEqual({p: p.stat().st_mtime_ns for p in RECORDS.rglob("*") if p.is_file()}, before)


class CollectLegs(unittest.TestCase):
    """collect-legs.sh on a synthetic scratch with the stand-in client; nothing reaches the fleet."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.w = StandIn(self.tmp)
        self.dest = self.tmp / "collected"
        self.run_dir = self.w.scratch / "ramp-2p970-ff27c"
        (self.run_dir / "00-request-ramp-2p970-ff27c" / "extracted").mkdir(parents=True)
        for side in ("schematic", "extracted"):
            (self.run_dir / f"00-request-ramp-2p970-ff27c.{side}-request.json").write_text("{}\n")
            (self.run_dir / f"00-request-ramp-2p970-ff27c.{side}-dut-testbench.spice").write_text("* deck\n")
        (self.run_dir / "pex-submit.json").write_text(json.dumps({"complete": True, "legs": [{"side": "schematic", "attach": "klt-sim-s"}, {"side": "extracted", "attach": "klt-sim-e"}]}))
        (self.run_dir / "00-request-ramp-2p970-ff27c" / "extracted" / "batch-receipt.json").write_text(json.dumps({"job_id": "klt-sim-e"}))
        self.rail = self.w.scratch / "ramp-2p970" / "00-request-ramp-2p970"
        (self.rail / "schematic").mkdir(parents=True)
        (self.rail / "schematic" / "batch-shards.json").write_text(json.dumps({"hosts": 1, "shards": [{"index": 0, "job_id": "klt-sim-shard", "units": ["tt/2.970V/27C"], "state": "done", "launched_at": "2026-12-27T00:00:00Z"}]}))
        (self.w.scratch / "ramp-2p970" / "00-request-ramp-2p970.schematic-request.json").write_text("{}\n")
        (self.w.scratch / "ramp-2p970" / "00-request-ramp-2p970.schematic-dut-testbench.spice").write_text("* deck\n")

    def collect(self, *args: str, **env) -> subprocess.CompletedProcess:
        return run("collect-legs.sh", str(self.dest), *args, env=self.w.env(**env))

    def test_a_complete_one_corner_request_and_a_rail_leg_are_collected_with_the_pinned_client(self):
        proc = self.collect()
        self.assertEqual((proc.returncode, proc.stdout), (0, ""), proc.stderr)
        rail_request = self.w.scratch / "ramp-2p970" / "00-request-ramp-2p970.schematic-request.json"
        rail_report = self.dest / "ramp-2p970-schematic.klt-sim.report.json"
        self.assertEqual(self.w.calls_made(), [
            [SOURCE, "sim", str(rail_request), "--backend", "batch", "--hosts", "15", "--max-units-per-job", "1", "--attach", str(self.rail / "schematic" / "batch-shards.json"), "--collect-partial", "--format", "json", "--report-out", str(rail_report), "-o", str(self.dest / ".artifacts-ramp-2p970-schematic")],
            [SOURCE, "pex", "--attach", str(self.run_dir / "pex-submit.json"), "--format", "json"],
        ])
        self.assertEqual((self.dest / "ramp-2p970-ff27c.attach.json").read_text(), self.w.report.read_text())
        self.assertEqual(rail_report.read_text(), self.w.report.read_text())
        self.assertEqual(sorted(p.name for p in self.dest.iterdir() if p.is_file() and p.suffix in (".json", ".spice")), sorted([
            "ramp-2p970-ff27c.pex-submit.json", "ramp-2p970-ff27c.extracted.batch-receipt.json", "ramp-2p970.schematic.batch-shards.json",  # the launch evidence, forwarded first
            "ramp-2p970.schematic-request.json", "ramp-2p970.schematic-dut-testbench.spice", "ramp-2p970-ff27c.attach.json", rail_report.name,
        ]))
        self.assertEqual(sorted(p.name for p in (self.dest / "ramp-2p970-ff27c").iterdir()), sorted(p.name for p in self.run_dir.glob("00-request-ramp-2p970-ff27c.*")))
        log = (self.dest / "collect.log").read_text()
        self.assertRegex(log.splitlines()[0], r"^\S+ collect start mode=now$")
        self.assertIn(" ramp-2p970 schematic: klt sim --attach --collect-partial rc=0 -> ramp-2p970-schematic.klt-sim.report.json\n", log)
        self.assertIn(" ramp-2p970 extracted: no shard map\n", log)
        self.assertIn(" ramp-2p970-ff27c: manifest complete; klt pex --attach\n", log)
        self.assertIn(" ramp-2p970-ff27c: klt pex --attach rc=0\n", log)
        self.assertRegex(log.splitlines()[-1], r"^\S+ collect end failed=0$")
        self.assertEqual(len(log.splitlines()), 6)

    def test_a_launch_evidence_without_its_request_fails_the_collection(self):
        self.assertEqual(self.collect().returncode, 0)
        (self.w.scratch / "ramp-2p970" / "00-request-ramp-2p970.schematic-request.json").unlink()
        proc = self.collect()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("ramp-2p970 schematic: COLLECTION FAILED, shard map without its request", (self.dest / "collect.log").read_text())
        self.assertFalse((self.dest / "ramp-2p970-schematic.klt-sim.report.json").exists())

    def test_an_incomplete_manifest_collects_leg_by_leg_and_a_receipt_without_its_request_fails(self):
        (self.run_dir / "pex-submit.json").write_text(json.dumps({"complete": False, "legs": []}))
        for side in ("schematic", "extracted"):
            (self.run_dir / "00-request-ramp-2p970-ff27c" / side).mkdir(exist_ok=True)
            (self.run_dir / "00-request-ramp-2p970-ff27c" / side / "batch-receipt.json").write_text(json.dumps({"job_id": f"klt-sim-{side}"}))
        (self.run_dir / "00-request-ramp-2p970-ff27c.schematic-request.json").unlink()
        proc = self.collect()
        self.assertEqual(proc.returncode, 1)
        log = (self.dest / "collect.log").read_text()
        self.assertIn("ramp-2p970-ff27c: manifest incomplete (pex-submit.json present); legs collected one by one", log)
        self.assertIn("ramp-2p970-ff27c schematic: COLLECTION FAILED, job klt-sim-schematic without its request", log)
        self.assertIn("ramp-2p970-ff27c extracted: klt sim --attach rc=0", log)
        self.assertIn([SOURCE, "sim", "--job-status", "klt-sim-extracted", "--format", "json"], self.w.calls_made())
        self.assertEqual((self.dest / "ramp-2p970-ff27c-extracted.klt-sim.report.json").read_text(), self.w.report.read_text())

    def test_an_undeclared_request_or_a_missing_pin_stops_before_any_read(self):
        (self.w.scratch / "ramp-x").mkdir()
        proc = self.collect()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("holds evidence of a request", proc.stderr)
        self.assertEqual(self.w.calls_made(), [])
        (self.w.scratch / "ramp-x").rmdir()
        proc = self.collect(KLT_PIN="")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("KLT_PIN=<commit> is required", proc.stderr)
        self.assertEqual(self.w.calls_made(), [])


class SubmitRequest(unittest.TestCase):
    """submit-request.sh and chain-requests.sh with the stand-in client: the retry loop, the attach and the stop."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.w = StandIn(self.tmp)
        self.name = "ramp-2p970-ff27c"

    def submit(self, name: str | None = None, **env) -> subprocess.CompletedProcess:
        return run("submit-request.sh", name or self.name, env=self.w.env(STUB_REFUSE_FIRST="1", **env))

    def test_a_refused_submit_is_retried_then_attached_as_the_pinned_client(self):
        proc = self.submit()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        calls = self.w.calls_made()
        self.assertEqual([c[0] for c in calls], [SOURCE, SOURCE, SOURCE])
        first = calls[0]
        self.assertEqual(first[1:4], ["pex", "layout/temp_por_top/temp_por_top.gds", str(self.w.record / "pextb-grid" / f"request-{self.name}.json")])
        self.assertEqual(first[first.index("--backend"):], ["--backend", "batch", "--max-units-per-job", "1", "--wait-for-capacity", "600", "--submit-only", "-o", str(self.w.scratch / f"{self.name}.pex.spice"), "--outdir", str(self.w.scratch / self.name), "--envelope-out", str(self.w.scratch / "att" / f"{self.name}.attempt1.env.json")])
        self.assertEqual(calls[2][1:], ["pex", "--attach", str(self.w.scratch / self.name / "pex-submit.json"), "--format", "json"])
        self.assertEqual((self.w.scratch / f"{self.name}.attach.json").read_text(), self.w.report.read_text())
        lines = (self.w.scratch / f"{self.name}.timeline").read_text().splitlines()
        stamp = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
        self.assertRegex(lines[0], rf"^runner pid=\d+  name={self.name} start {stamp}$")
        self.assertEqual([re.sub(stamp, "T", line) for line in lines[1:]], [f"submit attempt 1 start T", f"submit attempt 1 exit=1 T", f"submit attempt 2 start T", f"submit attempt 2 exit=0 T", "attach start T", "attach exit=0 T"])
        self.assertEqual((self.w.scratch / "att" / f"{self.name}.attempt1.err").read_text(), "klt: batch job klt-sim-stub submitting\n" + json.dumps({"schema_version": 1, "error": {"command": "pex", "message": "refused", "code": "batch_no_capacity"}}) + "\n")
        self.assertEqual(json.loads((self.w.scratch / "att" / f"{self.name}.attempt1.env.json").read_text())["error"]["code"], "batch_no_capacity")
        self.assertEqual(json.loads((self.w.scratch / "att" / f"{self.name}.attempt2.env.json").read_text()), {"schema_version": 1})
        self.assertEqual(json.loads((self.w.scratch / f"{self.name}" / "pex-submit.json").read_text())["complete"], True)

    def test_stop_and_an_undeclared_request_prevent_every_attempt(self):
        (self.w.scratch / "STOP").write_text("")
        proc = self.submit()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("deadline/STOP reached before attempt 1", (self.w.scratch / f"{self.name}.timeline").read_text())
        (self.w.scratch / "STOP").unlink()
        proc = self.submit("ramp-x")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("request ramp-x is not declared", proc.stderr)
        self.assertEqual(self.w.calls_made(), [])

    def test_a_chain_refuses_an_undeclared_request_before_starting_a_runner(self):
        log = self.tmp / "chain.log"
        proc = run("chain-requests.sh", str(log), self.name, "ramp-x", env=self.w.env())
        self.assertEqual(proc.returncode, 2)
        self.assertIn("request ramp-x is not declared", proc.stderr)
        self.assertFalse(log.exists())
        self.assertEqual(self.w.calls_made(), [])


class SmallHelpers(unittest.TestCase):
    """status.py, merge_scratch.py, fleet_jobs_index.py and stop-rail.py on a synthetic scratch."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.record, self.scratch = scratch_window(self.tmp)
        (self.scratch / "ramp-2p970" / "00-request-ramp-2p970" / "schematic").mkdir(parents=True)
        (self.scratch / "ramp-2p970" / "00-request-ramp-2p970" / "schematic" / "batch-shards.json").write_text(json.dumps({"hosts": 2, "shards": [{"index": 0, "job_id": "klt-sim-0", "units": ["tt/2.970V/27C"], "state": "done", "launched_at": "2026-12-27T00:00:00Z"}, {"index": 1, "job_id": "klt-sim-1", "units": ["tt/2.970V/125C"], "state": "pending", "launched_at": None}]}))

    def test_status_lists_the_declared_requests_with_evidence_and_refuses_an_undeclared_one(self):
        proc = run("status.py", "--record", str(self.record), "--scratch", str(self.scratch))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines()[:4], ["== ramp-2p970: submit attempt 1 exit=1 2026-12-27T00:10:00Z", "   schematic shards: {'done': 1, 'pending': 1}", "      done       klt-sim-0 tt/2.970V/27C 00:00:00", "== ramp-2p970-ff27c: attach exit=0 2026-12-27T00:10:30Z"])
        self.assertNotIn("== ramp-3p300:", proc.stdout)
        (self.scratch / "ramp-x.timeline").write_text("")
        proc = run("status.py", "--record", str(self.record), "--scratch", str(self.scratch))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("does not declare: ramp-x", proc.stderr)

    def test_fleet_jobs_index_writes_each_rails_shard_index(self):
        proc = run("fleet_jobs_index.py", "--record", str(self.record), "--scratch", str(self.scratch))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        index = json.loads((self.record / "grid-2p970" / "fleet-jobs.json").read_text())
        self.assertEqual(index, [{"index": 0, "job_id": "klt-sim-0", "side": "schematic", "units": ["tt/2.970V/27C"], "state": "done", "launched_at": "2026-12-27T00:00:00Z"}, {"index": 1, "job_id": "klt-sim-1", "side": "schematic", "units": ["tt/2.970V/125C"], "state": "pending", "launched_at": None}])
        self.assertEqual(proc.stdout, "grid-2p970/fleet-jobs.json: 2 shards\ngrid-3p300/fleet-jobs.json: 0 shards\ngrid-3p630/fleet-jobs.json: 0 shards\n")
        self.assertEqual(json.loads((self.record / "grid-3p300" / "fleet-jobs.json").read_text()), [])

    def test_merge_scratch_copies_the_declared_requests_and_replaces_nothing(self):
        into = self.tmp / "into"
        into.mkdir()
        (into / "ramp-2p970-ff27c").mkdir()
        (into / "ramp-2p970-ff27c" / "pex-submit.json").write_text("kept")
        proc = run("merge_scratch.py", "--record", str(self.record), str(self.scratch), str(into))
        self.assertEqual((proc.returncode, proc.stdout), (0, f"copied 6 entries from {self.scratch} into {into}\n"), proc.stderr)  # the rail's directory and timeline, the corner's timeline and three attempt files
        self.assertEqual((into / "ramp-2p970-ff27c" / "pex-submit.json").read_text(), "kept")
        self.assertEqual((into / "ramp-2p970-ff27c.timeline").read_bytes(), (self.scratch / "ramp-2p970-ff27c.timeline").read_bytes())
        self.assertEqual((into / "att" / "ramp-2p970.attempt1.err").stat().st_mtime_ns, (self.scratch / "att" / "ramp-2p970.attempt1.err").stat().st_mtime_ns)
        self.assertFalse((into / "ramp-3p300").exists())
        (self.scratch / "ramp-x.timeline").write_text("")
        proc = run("merge_scratch.py", "--record", str(self.record), str(self.scratch), str(into))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("does not declare: ramp-x", proc.stderr)

    def test_stop_rail_writes_the_stop_file(self):
        proc = run("stop-rail.py", str(self.scratch))
        self.assertEqual((proc.returncode, (self.scratch / "STOP").exists()), (0, True))
        self.assertEqual(run("stop-rail.py", str(self.tmp / "missing")).returncode, 1)


if __name__ == "__main__":
    unittest.main()
