#!/usr/bin/env python3
"""Tests for the submit's stderr receipt (issue #773). Stdlib only, no SPICE.

``submit_prepared`` captured klt's stderr in a pipe and wrote ``klt.stderr`` only
once klt returned.  A driver stopped inside the call (its caller's time limit, during
klt's capacity wait) took the pipe with it and left a staged fleet job that no log
named.  klt now writes straight into the receipt, so the ``klt: batch job <id>
submitting to ...`` line it prints ahead of its upload survives the driver.

One test does the real thing: a separate process submits through the tracked
``klt`` stub that prints its job id and then waits, and the test kills that process
mid-call.  The rest pin what a submit that answers does, which the change must leave
as it was.

Run: python3 -I sim/bin/test_sim_common_submit_stderr.py
"""
from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sim_common as sc  # noqa: E402
from klt_fixture import klt_first  # noqa: E402

HANG_KLT = HERE / "fixtures" / "submit-hang" / "klt"
JOB_ID = "klt-sim-0a1b2c3d4e5f"
LINE = f"klt: batch job {JOB_ID} submitting to s3://<bucket>/jobs/{JOB_ID}\n"

# The driver, a process of its own so the test can stop it inside the call exactly as a caller's time limit does.
DRIVER = textwrap.dedent("""
    import sys
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    import sim_common
    sim_common.submit_prepared(Path(sys.argv[2]), "* deck\\n", {"netlist": "netlist.spice"}, "s", "done",
                               submit_only=sys.argv[3] == "1")
""")


class InterruptedSubmitTest(unittest.TestCase):
    def test_a_driver_stopped_after_klt_printed_its_job_id_leaves_the_id_in_the_receipt(self):
        for submit_only in (False, True):
            with self.subTest(submit_only=submit_only), tempfile.TemporaryDirectory() as td:
                d, pidfile, log = Path(td) / "r", Path(td) / "klt.pid", Path(td) / "driver.log"
                env = dict(os.environ, PATH=klt_first(HANG_KLT, os.environ["PATH"]),
                           STUB_KLT_PIDFILE=str(pidfile), STUB_KLT_JOB_ID=JOB_ID)
                with open(log, "w") as sink:
                    driver = subprocess.Popen([sys.executable, "-I", "-c", DRIVER, str(HERE), str(d), "1" if submit_only else "0"],
                                              cwd=td, env=env, stdin=subprocess.DEVNULL, stdout=sink, stderr=sink)
                    try:
                        self._await_the_line(d / "klt.stderr", log)
                        driver.kill()
                        driver.wait(timeout=60)
                    finally:
                        self._end(driver, pidfile)
                self.assertEqual(driver.returncode, -signal.SIGKILL)
                self.assertIn(LINE, (d / "klt.stderr").read_text())
                self.assertEqual(json.loads((d / sc.SUBMISSION_NAME).read_text()), {"outcome": "submitting"})  # stopped inside the call

    @staticmethod
    def _await_the_line(receipt: Path, log: Path, cap_s: float = 30.0) -> None:
        deadline = time.monotonic() + cap_s
        while time.monotonic() < deadline:
            if receipt.is_file() and LINE in receipt.read_text(errors="replace"):
                return
            time.sleep(0.05)
        raise AssertionError(f"klt never printed its job id into {receipt}; driver log:\n{log.read_text()}")

    @staticmethod
    def _end(driver: subprocess.Popen, pidfile: Path) -> None:
        if driver.poll() is None:
            driver.kill()
        driver.wait()
        if pidfile.is_file():  # the stub outlives its driver: end it here, by the pid it recorded
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(pidfile.read_text()), signal.SIGKILL)


ANSWER = json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": "done"}}, "corners": [{"status": "pass"}], "status": "pass"})
NOTICE = "notice: submitted\n"
ENVELOPE = json.dumps({"error": {"code": "batch_no_capacity", "message": "fleet full"}}) + "\n"


class StderrReceiptTest(unittest.TestCase):
    """A submit that answers writes and returns what it wrote and returned when stderr was a captured pipe."""

    @staticmethod
    def _submit(d: Path, stdout: str, stderr: str = "", effect=None, **kw) -> tuple[dict, dict]:
        seen = {}

        def run(cmd, **call):
            seen.update(call)
            call["stderr"].write(stderr.encode())  # as klt does: into the receipt it was handed, as it goes
            if effect is not None:
                effect()
            return subprocess.CompletedProcess(cmd, 0, stdout, None)  # `stderr` was a file: nothing comes back

        with mock.patch.object(sc.subprocess, "run", side_effect=run) as klt, mock.patch.object(sc, "say"):
            res = sc.submit_prepared(d, "* deck\n", {"netlist": "netlist.spice"}, "s", "done", **kw)
        seen["calls"] = klt.call_count
        return res, seen

    def test_klt_writes_into_the_receipt_it_is_handed_and_the_published_result_is_as_before(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            opened = []
            res, seen = self._submit(d, NOTICE + ANSWER, LINE, before_launch=lambda: opened.append((d / "klt.stderr").is_file()))
            self.assertEqual(res, {"exit": 0, "status": "pass", "job_id": "klt-sim-1"})
            receipt = {name: (d / name).read_text() for name in ("report.json", "klt.stderr", sc.STDOUT_NOTICE_NAME, sc.SUBMISSION_NAME)}
            self.assertEqual(receipt, {"report.json": ANSWER, "klt.stderr": LINE, sc.STDOUT_NOTICE_NAME: NOTICE,
                                       sc.SUBMISSION_NAME: json.dumps({"outcome": "returned", "exit": 0}, indent=2) + "\n"})
            # the call: stdout is klt's report on a pipe, stderr is the receipt itself -- never a captured pipe
            self.assertEqual((seen["stdout"], Path(seen["stderr"].name), seen["stderr"].closed, seen["calls"]),
                             (subprocess.PIPE, d / "klt.stderr", True, 1))
            self.assertNotIn("capture_output", seen)
            self.assertEqual(opened, [True])  # the receipt exists before a caller records that the fleet may hold a job

    def test_a_submit_only_receipt_is_kept_as_klt_printed_it(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            receipt = json.dumps({"status": "submitted", "job_id": "klt-sim-1"})
            res, _ = self._submit(d, receipt, LINE, submit_only=True)
            self.assertEqual(res, {"exit": 0, "status": "submitted", "job_id": "klt-sim-1"})
            self.assertEqual((d / "job.json").read_text(), receipt)
            self.assertEqual((d / "klt.stderr").read_text(), LINE)

    def test_an_envelope_klt_prints_to_stderr_is_returned_with_the_answer(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            res, _ = self._submit(d, "", ENVELOPE)
            self.assertEqual(res, {"exit": 0, "status": "NO-JSON", "error_envelopes": [json.loads(ENVELOPE)["error"]]})

    def test_a_client_timeout_keeps_the_receipt_as_klt_left_it(self):
        for submit_only in (False, True):
            with self.subTest(submit_only=submit_only), tempfile.TemporaryDirectory() as td:
                d = Path(td) / "r"
                def timed_out():  # the client gives up: klt is killed, after what it already wrote
                    raise subprocess.TimeoutExpired("klt", sc.SUBMIT_TIMEOUT_S)

                def the_receipt_klt_left():  # what klt had written when it was killed, not an empty receipt
                    self.assertEqual((d / "klt.stderr").read_text(), LINE)
                    self.assertEqual(json.loads((d / sc.SUBMISSION_NAME).read_text()),
                                     {"outcome": "client_timeout", "timeout_s": sc.SUBMIT_TIMEOUT_S})
                    self.assertFalse((d / "report.json").exists())

                res, _ = self._submit(d, "", LINE, effect=timed_out, submit_only=submit_only, return_client_timeout=True)
                self.assertEqual(res, {"exit": None, "status": "CLIENT-TIMEOUT", "job_id": None} if submit_only else
                                 {"exit": None, "status": "CLIENT-TIMEOUT"})
                the_receipt_klt_left()
                with self.assertRaises(subprocess.TimeoutExpired):  # without `return_client_timeout` the timeout is re-raised, receipt kept
                    self._submit(d, "", LINE, effect=timed_out, submit_only=submit_only)
                the_receipt_klt_left()

    def test_a_receipt_that_cannot_be_created_stops_ahead_of_before_launch_and_klt(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            d.mkdir()
            (d / "klt.stderr").mkdir()  # a file that cannot be created
            before_launch = mock.Mock()
            with mock.patch.object(sc.subprocess, "run") as klt, mock.patch.object(sc, "say"), self.assertRaises(OSError):
                sc.submit_prepared(d, "* deck\n", {"netlist": "netlist.spice"}, "s", "done", before_launch=before_launch)
            before_launch.assert_not_called()  # no in-flight record is ever made for a submit that never reached klt
            klt.assert_not_called()
            self.assertFalse((d / sc.SUBMISSION_NAME).exists())  # never `submitting`: klt was not invoked


if __name__ == "__main__":
    unittest.main()
