#!/usr/bin/env python3
"""Tests for the shared archived-attempt reader (issue #293). Stdlib only, no SPICE.

``submit_prepared`` archives each superseded submit as ``attemptN/report.json`` (klt's stdout)
plus ``attemptN/klt.stderr``, and klt writes its JSON error envelope to *stderr* when
it refuses before producing a report.  Every campaign runner used to carry its own
reader of those directories; the copies had drifted apart (three read only
``report.json``, five sorted lexically).  These tests pin the consolidated behaviour.

Run: python3 -I sim/bin/test_sim_common_attempts.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
import sim_common as sc  # noqa: E402

CAP_MSG = "8 instance(s) already running + 1 requested exceeds BATCH_MAX_CONCURRENT_INSTANCES=8"


def _attempt(d: Path, n: int, report: str | None = None, stderr: str | None = None) -> Path:
    ad = d / f"attempt{n}"
    ad.mkdir(parents=True, exist_ok=True)
    if report is not None:
        (ad / "report.json").write_text(report)
    if stderr is not None:
        (ad / "klt.stderr").write_text(stderr)
    return ad


class OnLockedRunsOnlyOncePreparedTest(unittest.TestCase):
    """`on_locked` publishes "this request was submitted" only after the request is in place (issue #679)."""

    def test_a_preparation_failure_never_publishes_the_request_and_never_launches_klt(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "request.json").write_text('{"old": true}')
            (d / "report.json").write_text("{}")
            published = []
            with mock.patch.object(sc, "_archive_attempt", side_effect=PermissionError("read-only")), \
                    mock.patch.object(sc.subprocess, "run") as run:
                with self.assertRaises(PermissionError):
                    sc.submit_prepared(d, "* deck\n", {"new": True}, "s", "done", on_locked=lambda: published.append(1))
            self.assertEqual(published, [])  # the previous job's recorded hash is never replaced by a request that was not placed
            run.assert_not_called()
            self.assertEqual(json.loads((d / "request.json").read_text()), {"old": True})

    def test_a_failure_after_the_archive_restores_the_previous_attempt_as_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "request.json").write_text('{"old": true}')
            (d / "netlist.spice").write_text("* old\n")
            (d / "report.json").write_text('{"status": "fail"}')
            (d / "job.json").write_text('{"job_id": "A"}')
            published = []
            with mock.patch.object(sc, "_write_atomic", side_effect=PermissionError("read-only")), \
                    mock.patch.object(sc.subprocess, "run") as run:
                with self.assertRaises(PermissionError):
                    sc.submit_prepared(d, "* new\n", {"new": True}, "s", "done", on_locked=lambda: published.append(1))
            run.assert_not_called()
            self.assertEqual(published, [])
            self.assertEqual(json.loads((d / "job.json").read_text()), {"job_id": "A"})  # A's receipt and outcome stay current
            self.assertEqual(json.loads((d / "report.json").read_text()), {"status": "fail"})
            self.assertEqual((d / "netlist.spice").read_text(), "* old\n")  # the deck A ran is not replaced
            self.assertEqual(json.loads((d / "request.json").read_text()), {"old": True})
            self.assertFalse((d / "attempt1").exists())

    def test_the_callback_runs_with_the_new_request_in_place_before_klt(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            seen = []
            done = subprocess.CompletedProcess([], 0, stdout='{"status": "pass"}', stderr="")
            def on_locked():
                seen.append((json.loads((d / "request.json").read_text()), sc.subprocess.run.call_count))
            with mock.patch.object(sc.subprocess, "run", return_value=done):
                sc.submit_prepared(d, "* deck\n", {"new": True}, "s", "done", on_locked=on_locked)
            self.assertEqual(seen, [({"new": True}, 0)])

    def test_a_raising_callback_stops_the_submit_before_klt(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            with mock.patch.object(sc.subprocess, "run") as run:
                with self.assertRaises(OSError):
                    sc.submit_prepared(d, "* deck\n", {"new": True}, "s", "done", on_locked=mock.Mock(side_effect=OSError("meta")))
            run.assert_not_called()


class RetryKeepsArchivedRefusalIdentityTest(unittest.TestCase):
    """A retry archives a replayed refusal with the code and occurrence mark it carries (issue #679)."""

    def test_a_retry_that_fails_in_transport_does_not_inherit_the_archived_capacity_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "report.json").write_text("")
            (d / "klt.stderr").write_text("x" * 5000)  # a long wording that cannot hold the envelope
            (d / sc.ERROR_CODE_NAME).write_text(json.dumps({"code": "batch_no_capacity"}))
            (d / sc.CURRENT_MARK).write_text("k|occ:run/k#attempt1|")
            self.assertEqual(sc._error_code(d), "batch_no_capacity")
            done = subprocess.CompletedProcess([], 1, stdout="", stderr="transport disconnected")
            with mock.patch.object(sc.subprocess, "run", return_value=done):
                sc.submit_prepared(d, "* deck\n", {"a": 1}, "s", "done")
            old = d / "attempt1"
            self.assertEqual(sc._error_code(old), "batch_no_capacity")  # the archived refusal keeps its identity and code
            self.assertEqual((old / sc.IMPORT_MARK).read_text(), "k|occ:run/k#attempt1|")  # its occurrence marker moved with it
            self.assertFalse((d / sc.CURRENT_MARK).exists())
            self.assertIsNone(sc._error_code(d))  # the new attempt is a transport error: unknown, not a confirmed refusal
            self.assertEqual(sc.refused_attempt_count(d), 1)


class AttemptMessagesTest(unittest.TestCase):
    def test_envelope_only_in_stderr_is_read(self):
        """The drift this consolidation fixes: a cap refusal's envelope goes to stderr."""
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            _attempt(d, 1, report="", stderr=json.dumps({"error": {"message": CAP_MSG}}))
            self.assertEqual(sc.attempt_messages(d, Path(td), Path(td)), [CAP_MSG])

    def test_report_json_wins_over_stderr(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            _attempt(d, 1, report=json.dumps({"error": {"message": "from report"}}),
                     stderr=json.dumps({"error": {"message": "from stderr"}}))
            self.assertEqual(sc.attempt_messages(d, Path(td), Path(td)), ["from report"])

    def test_status_only_report(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            _attempt(d, 1, report=json.dumps({"status": "fail", "corners": []}))
            self.assertEqual(sc.attempt_messages(d, Path(td), Path(td)), ["report status fail"])

    def test_envelope_after_leading_noise(self):
        """klt can print a plain-text line ahead of its JSON error document."""
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            _attempt(d, 1, stderr='klt: submit failed\n{"error": {"message": "' + CAP_MSG + '"}}\n')
            self.assertEqual(sc.attempt_messages(d, Path(td), Path(td)), [CAP_MSG])

    def test_unparseable_falls_back_to_stderr_tail(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            _attempt(d, 1, report="not json at all", stderr="traceback: boom\n")
            self.assertEqual(sc.attempt_messages(d, Path(td), Path(td)),
                             ["unparseable report: traceback: boom"])

    def test_unparseable_with_no_stderr(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            _attempt(d, 1, report="{")
            self.assertEqual(sc.attempt_messages(d, Path(td), Path(td)), ["unparseable report"])

    def test_empty_report_and_empty_stderr(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            _attempt(d, 1, report="", stderr="   \n")
            self.assertEqual(sc.attempt_messages(d, Path(td), Path(td)), ["unparseable report"])

    def test_no_attempt_dirs_is_empty_list(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            d.mkdir()
            self.assertEqual(sc.attempt_messages(d, Path(td), Path(td)), [])

    def test_missing_request_dir_is_empty_list(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(sc.attempt_messages(Path(td) / "never-submitted", Path(td), Path(td)), [])

    def test_eleven_attempts_sort_numerically(self):
        """Lexical sort put attempt10/attempt11 ahead of attempt2 in five of the six copies."""
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            for n in range(1, 12):
                _attempt(d, n, report=json.dumps({"error": {"message": f"try {n}"}}))
            self.assertEqual(sc.attempt_messages(d, Path(td), Path(td)),
                             [f"try {n}" for n in range(1, 12)])

    def test_non_numeric_attempt_dir_is_tolerated(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            _attempt(d, 2, report=json.dumps({"error": {"message": "two"}}))
            (d / "attempt-scratch").mkdir()
            msgs = sc.attempt_messages(d, Path(td), Path(td))
            self.assertEqual(len(msgs), 2)
            self.assertEqual(msgs[-1], "two")  # the unnumbered dir sorts first, never crashes

    def test_message_is_scrubbed_and_capped(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir, repo_root = Path(td) / "build", Path(td)
            d = run_dir / "r"
            long_msg = f"deck at {run_dir}/tag/netlist.spice failed: " + "x" * 500
            _attempt(d, 1, report=json.dumps({"error": {"message": long_msg}}))
            got = sc.attempt_messages(d, run_dir, repo_root)[0]
            self.assertEqual(len(got), 400)
            self.assertIn("<build>/tag/netlist.spice", got)
            self.assertNotIn(str(run_dir), got)

    def test_cap_is_overridable(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            _attempt(d, 1, report=json.dumps({"error": {"message": "y" * 900}}))
            self.assertEqual(len(sc.attempt_messages(d, Path(td), Path(td), cap=700)[0]), 700)


RECLAIMED = {"job_id": "klt-sim-abc", "state": "interrupted", "terminal": False, "detail": "spot reclamation notice received; job did not complete",
             "updated_at": "2026-12-08T16:33:35Z", "elapsed_seconds": 281, "stale": True, "stale_seconds": 5200.3}


class ArchiveInterruptedTest(unittest.TestCase):
    """A Spot-reclaimed launch is archived as the attempt it was: its receipt plus the fleet's status, never a fabricated report."""

    def test_receipt_and_status_land_in_one_attempt_dir(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            d.mkdir()
            (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": "klt-sim-abc"}))
            (d / "klt.stderr").write_text("klt: batch job klt-sim-abc submitting to s3://<bucket>/jobs/klt-sim-abc\n")
            (d / "netlist.spice").write_text("* deck\n")
            ad = sc.archive_interrupted(d, RECLAIMED)
            self.assertEqual((ad, ad.name), (d / "attempt1", "attempt1"))
            self.assertEqual(sorted(p.name for p in ad.iterdir()), ["fleet-status.json", "job.json", "klt.stderr"])
            self.assertEqual(json.loads((ad / "fleet-status.json").read_text()), RECLAIMED)
            self.assertEqual(sorted(p.name for p in d.iterdir()), ["attempt1", "netlist.spice"])  # as never submitted: a retry launches it again
            self.assertEqual(sc.attempt_messages(d, Path(td), Path(td)),
                             ["fleet job klt-sim-abc interrupted: spot reclamation notice received; job did not complete "
                              "(281 s before the reclaim; 2026-12-08T16:33:35Z; no report: klt sim --job-status)"])
            # without a receipt (the status alone) the status is still kept, as its own attempt
            ad2 = sc.archive_interrupted(d, dict(RECLAIMED, job_id="klt-sim-def"))
            self.assertEqual((ad2.name, sorted(p.name for p in ad2.iterdir())), ("attempt2", ["fleet-status.json"]))
            self.assertEqual([m.split(":")[0] for m in sc.attempt_messages(d, Path(td), Path(td))], ["fleet job klt-sim-abc interrupted", "fleet job klt-sim-def interrupted"])

    def test_a_real_report_still_wins_in_attempt_order(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "r"
            _attempt(d, 1, report=json.dumps({"error": {"message": "cap"}}))
            sc.archive_interrupted(d, RECLAIMED)
            self.assertEqual(len(sc.attempt_messages(d, Path(td), Path(td))), 2)
            self.assertEqual(sc.attempt_messages(d, Path(td), Path(td))[0], "cap")


POLLED = json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": "running"}}, "corners": [{"diagnostics": [{"code": "batch_poll_timeout"}]}]})
ANSWER = json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": "done"}}, "corners": [{"status": "pass"}], "status": "pass"})


class ReattachPolledPublishTest(unittest.TestCase):
    """A blocking run's poll-timeout report is the only record of its fleet job: it stays in place until the job's answer replaces it."""

    def _polled(self, td: str) -> Path:
        d = Path(td) / "r"
        d.mkdir()
        (d / "report.json").write_text(POLLED)
        (d / "klt.stderr").write_text("polling\n")
        (d / sc.SUBMISSION_NAME).write_text('{"outcome": "returned", "exit": 1}\n')
        (d / sc.CURRENT_MARK).write_text("run0\n")
        return d

    @staticmethod
    def _files(d: Path) -> dict:
        return {str(p.relative_to(d)): p.read_text() for p in sorted(d.rglob("*")) if p.is_file() and p.name != sc.SUBMIT_LOCK_NAME}

    def _attach(self, d: Path, stdout: str, stderr: str = "attached\n"):
        with mock.patch.object(sc.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout, stderr)), mock.patch.object(sc, "say"):
            return sc.reattach_polled(d)

    def test_the_answer_replaces_the_report_and_the_polled_outcome_is_archived_whole(self):
        with tempfile.TemporaryDirectory() as td:
            d = self._polled(td)
            self.assertEqual(self._attach(d, ANSWER), "answered")
            self.assertEqual(self._files(d), {"report.json": ANSWER, "klt.stderr": "attached\n", "attempt1/report.json": POLLED, "attempt1/klt.stderr": "polling\n",
                                              f"attempt1/{sc.SUBMISSION_NAME}": '{"outcome": "returned", "exit": 1}\n', f"attempt1/{sc.IMPORT_MARK}": "run0\n"})
            self.assertIsNone(sc.reattach_polled(d))  # answered: nothing left to attach to

    def test_a_failure_at_any_step_up_to_the_swap_leaves_the_directory_as_it_was(self):
        replace = sc.os.replace

        def only_the_report(src, dst):
            if Path(dst).name == "report.json":
                raise OSError(28, "No space left on device")
            return replace(src, dst)

        faults = {"staging": mock.patch.object(sc.Path, "write_text", side_effect=OSError(28, "No space left on device")),
                  "archive copy": mock.patch.object(sc.shutil, "copy2", side_effect=OSError(28, "No space left on device")),
                  "report swap": mock.patch.object(sc.os, "replace", side_effect=only_the_report)}
        for step, fault in faults.items():
            with self.subTest(step), tempfile.TemporaryDirectory() as td:
                d = self._polled(td)
                before = self._files(d)
                with fault, self.assertRaises(OSError):
                    self._attach(d, ANSWER)
                self.assertEqual(self._files(d), before)  # the report that names the job, and no attemptN/ or staged file beside it
                self.assertTrue(sc.report_poll_timeout(d / "report.json"))
                self.assertEqual(self._attach(d, ANSWER), "answered")  # the fault has cleared: the same job answers
                self.assertEqual((d / "report.json").read_text(), ANSWER)
                self.assertEqual(sorted(p.name for p in d.glob("attempt*")), ["attempt1"])

    def test_only_the_json_document_of_an_accepted_answer_is_published(self):
        with tempfile.TemporaryDirectory() as td:
            d = self._polled(td)
            with mock.patch.object(sc.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "notice: attached\n" + ANSWER, "")), \
                    mock.patch.object(sc, "say") as said:
                self.assertEqual(sc.reattach_polled(d), "answered")
            self.assertEqual((d / "report.json").read_text(), ANSWER)
            self.assertTrue(sc.report_usable(d / "report.json", require_corner_result=True))
            self.assertEqual(sc.load_request_report(d, Path(td), Path(td)), (json.loads(ANSWER), None))
            log = [c.args[0] for c in said.call_args_list]
            self.assertTrue(any("notice: attached" in line for line in log), log)  # the notice is logged, not dropped silently
            self.assertTrue(any("report status pass" in line for line in log), log)

    def test_a_reply_that_is_not_a_terminal_answer_keeps_the_polled_report(self):
        for reply in ("notice: attached\n" + POLLED, 'notice: attached\n{"error": {"code": "x"}}', ANSWER + "\ntrailing", "klt sim: boom", ""):
            with self.subTest(reply=reply), tempfile.TemporaryDirectory() as td:
                d = self._polled(td)
                self.assertEqual(self._attach(d, reply), "outstanding")
                self.assertEqual((d / "report.json").read_text(), POLLED)
                self.assertEqual(sorted(p.name for p in d.glob("attempt*")), [])


class JobStatusTest(unittest.TestCase):
    def test_state_is_read_and_an_envelope_is_not_a_state(self):
        cmds = []
        answers = {"--job-status": json.dumps(RECLAIMED)}

        def fake_run(cmd, capture_output, text, timeout):
            cmds.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, answers["--job-status"], "")
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "job"
            with mock.patch.object(sc.subprocess, "run", side_effect=fake_run):
                self.assertEqual(sc.job_status(d, "klt-sim-abc"), RECLAIMED)
            self.assertEqual(cmds, [["klt", "sim", str(d / "request.json"), "--backend", "batch", "--job-status", "klt-sim-abc", "--format", "json"]])
            answers["--job-status"] = json.dumps({"schema_version": 1, "error": {"code": "batch_job_not_found", "message": "no batch job"}})
            with mock.patch.object(sc.subprocess, "run", side_effect=fake_run):
                self.assertIsNone(sc.job_status(d, "klt-sim-zzz"))
            answers["--job-status"] = "klt sim: boom"
            with mock.patch.object(sc.subprocess, "run", side_effect=fake_run):
                self.assertIsNone(sc.job_status(d, "klt-sim-zzz"))


class ClassifyErrorTest(unittest.TestCase):
    def test_model_not_found_from_log(self):
        self.assertEqual(sc.classify_error({}, "could not find a valid modelname for ..."),
                         "model_not_found")

    def test_timeout_beats_other_codes(self):
        corner = {"diagnostics": [{"code": "sim_error"}, {"code": "run_timeout"}]}
        self.assertEqual(sc.classify_error(corner, ""), "timeout")

    def test_codes_are_sorted_and_deduped(self):
        corner = {"diagnostics": [{"code": "b"}, {"code": "a"}, {"code": "b"}, {"code": None}]}
        self.assertEqual(sc.classify_error(corner, ""), "error:a,b")

    def test_no_diagnostics(self):
        self.assertEqual(sc.classify_error({}, ""), "error")
        self.assertEqual(sc.classify_error({"diagnostics": []}, ""), "error")

    def test_all_codes_none(self):
        self.assertEqual(sc.classify_error({"diagnostics": [{"code": None}]}, ""), "error:")

    def test_timestep_too_small_from_log(self):
        self.assertEqual(sc.classify_error({}, "TRAN: timestep too small; trouble with node vdd"),
                         "timestep_too_small")

    def test_timestep_branch_sits_between_model_and_codes(self):
        # iq's own precedence, preserved on consolidation: model_not_found wins
        # when the log carries both strings, and a diagnostic code cannot
        # out-rank the timestep branch.
        self.assertEqual(sc.classify_error({}, "could not find a valid modelname ... timestep too small"),
                         "model_not_found")
        corner = {"diagnostics": [{"code": "measurement,timeout"}]}
        self.assertEqual(sc.classify_error(corner, "timestep too small"), "timestep_too_small")


class PointLogTest(unittest.TestCase):
    def test_sections_and_missing_artifacts(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir, repo_root = Path(td) / "build", Path(td)
            run_dir.mkdir()
            (run_dir / "deck.spice").write_text("* deck\n.end\n")
            corner = {"artifacts": {"deck": str(run_dir / "deck.spice")},
                      "diagnostics": [{"severity": "error", "code": "c1", "message": "bad"}]}
            out = sc.point_log(corner, ["# point: x"], run_dir, repo_root)
            self.assertIn("# ==== klt sim deck (exact input given to ngspice on the runner) ====", out)
            self.assertIn("| * deck", out)
            self.assertIn("| error/c1: bad", out)
            self.assertIn("(no ngspice log retrieved)", out)

    def test_no_artifacts_at_all(self):
        with tempfile.TemporaryDirectory() as td:
            out = sc.point_log({}, ["# h"], Path(td), Path(td))
            self.assertIn("(no deck retrieved)", out)
            self.assertIn("(no ngspice log retrieved)", out)


class NoRunnerOpenCodesTheseHelpersTest(unittest.TestCase):
    """Source-level guard: the copies #293 hoisted must not grow back open-coded.

    #293 enumerated its duplicates as named ``def``s, so the sweep could not see the two
    copies that were open-coded in the middle of ``run_thresholds_campaign.py``'s record
    loop -- they survived the very commit that consolidated everything else and then
    drifted (that ``error_class`` could only ever answer ``no waveform retrieved``, never
    ``timeout``; issue #365).  Name-based detection cannot catch that shape, so these two
    assertions are positional instead: they look for the *text* of the open-coded bodies
    anywhere under ``sim/``, which is what a reintroduced inline copy would look like.
    """

    #: Runners that turn a fleet corner into graded points; each writes per-point `.log`s.
    RUNNERS = sorted((REPO_ROOT / "sim").glob("*/run_*.py"))

    def test_runners_exist(self):
        """Guard the guard: a glob that silently matched nothing would assert nothing."""
        self.assertGreaterEqual(len(self.RUNNERS), 7, "campaign-runner glob matched too few files")

    def test_point_log_body_is_assembled_in_exactly_one_place(self):
        """The `.log` deck section is written by `sim_common.point_log` and nowhere else.

        `run_thresholds_campaign.py` used to hand-assemble the same sections, in the same
        order, with the same `| ` prefix and the same final `scrub`, under the pre-unified
        header `# ==== klt sim deck ====`.
        """
        offenders = [str(f.relative_to(REPO_ROOT)) for f in self.RUNNERS
                     if "==== klt sim deck" in f.read_text()]
        self.assertEqual(offenders, [], "a campaign runner open-codes the per-point `.log` "
                                        "deck section; call sim_common.point_log instead")
        # ...and the one legitimate home still has it, so this guard cannot pass vacuously.
        self.assertIn("==== klt sim deck", (REPO_ROOT / "sim/bin/sim_common.py").read_text())

    def test_no_runner_derives_error_class_from_the_log_itself(self):
        """An `error_class` read off the log text must come from `sim_common.classify_error`.

        A runner may still assign a bare literal for a distinct named case it alone knows
        about (glitch's `deck_attribution`); what it may not do is re-derive the shared
        classification by inspecting `log_text` inline, which is how the thresholds copy
        lost `timeout` and `error:<codes>`.
        """
        offenders = []
        for f in self.RUNNERS:
            for n, line in enumerate(f.read_text().splitlines(), 1):
                if "error_class" not in line or "classify_error" in line:
                    continue
                if "log_text" in line or "could not find a valid modelname" in line:
                    offenders.append(f"{f.relative_to(REPO_ROOT)}:{n}")
        self.assertEqual(offenders, [], "a campaign runner derives `error_class` from the "
                                        "log inline; call sim_common.classify_error instead")


if __name__ == "__main__":
    unittest.main()
