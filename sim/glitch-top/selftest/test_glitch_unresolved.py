#!/usr/bin/env python3
"""Targeted tests for sim/glitch-top/run_glitch_unresolved.py (issue #811).  No simulation, no fleet, standard library only.

    python3 -I sim/glitch-top/selftest/test_glitch_unresolved.py
"""

from __future__ import annotations

import contextlib
import errno
import fcntl
import gzip
import io
import json
import sys
import tempfile
import threading
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import run_glitch_unresolved as ru  # noqa: E402

HEAD = ru.cr.git("rev-parse", "--verify", "HEAD^{commit}")
MAN = ru.sim_common.load_manifest(ru.rs.MANIFEST)
P = {"group": "cube"}
ANSWERED = {"info": {"job_id": "j"}}


DECK = "* corner deck\n.end\n"


def launched_request(tag, cid, wait):
    req = ru.archives([ru.gc.CLASS_A])[ru.gc.CLASS_A]["requests"][tag]
    return json.dumps(ru.rs.variant_request(ru.narrowed(req, ru.corner_of(MAN, cid)), wait, None))


def replaced(path: Path, *bodies: str):
    """A patch under which reading `path` hands out `bodies` one read at a time (the last one on every later read): a report replaced
    between two reads.  Every other file reads as it is.  ``patch, reads = replaced(p, a, b)``; under ``patch``, ``reads`` lists each
    read of `path` in order."""
    read, reads = Path.read_text, []

    def read_text(self, *a, **kw):
        if self != path:
            return read(self, *a, **kw)
        reads.append(self)
        return bodies[min(len(reads), len(bodies)) - 1]

    return mock.patch.object(Path, "read_text", read_text), reads


class Points(unittest.TestCase):
    def test_the_53_points_and_their_groups(self):
        pts = ru.points(HEAD)
        unresolved = [p for p in pts if p["role"] != "control"]
        self.assertEqual(len(unresolved), 53)
        self.assertEqual(Counter(p["group"] for p in unresolved), {"slew": 45, "cube": 6, "por_raw": 2})
        self.assertEqual({(p["tag"], p["id"]) for p in pts if p["role"] == "pilot"}, set(ru.PILOTS.values()))
        self.assertTrue(all(p["klu"]["verdict"] == "PASS" for p in pts if p["role"] == "control"))

    def test_narrowing_changes_the_corner_matrix_only(self):
        archived = {"corners": {"process": ["tt", "ss"], "supply_v": {"vset": [2.97, 3.3]}, "temperature_c": [-40, 27]}, "analysis": 1}
        one = ru.narrowed(archived, ru.corner_of(MAN, "ss_125c_3.30v"))
        self.assertEqual(one["corners"], {"process": ["ss"], "supply_v": {"vset": [3.3]}, "temperature_c": [125]})
        self.assertEqual(one["analysis"], 1)
        self.assertEqual(archived["corners"]["process"], ["tt", "ss"])

    def test_at_most_keeps_the_first_units_in_order_and_leaves_the_list(self):
        todo = [{"name": "a"}, {"name": "b"}, {"name": "c"}]
        self.assertIs(ru.at_most(todo, 0), todo)
        self.assertEqual(ru.at_most(todo, 2), [{"name": "a"}, {"name": "b"}])
        self.assertEqual(ru.at_most(todo, 9), todo)
        self.assertEqual(todo, [{"name": "a"}, {"name": "b"}, {"name": "c"}])


class Status(unittest.TestCase):
    def status(self, disposition, res=ANSWERED, control_ok=True):
        return ru.status_of(P, {"disposition": disposition, "basis": "b"}, res, control_ok, {})[0]

    def test_only_an_agreeing_physical_pass_with_good_controls_resolves(self):
        self.assertEqual(self.status("SOLVER-ARTIFACT"), "resolved")
        self.assertEqual(self.status("SOLVER-ARTIFACT", control_ok=False), "still unresolved")
        for d in ("PHYSICAL-LANDING-DISAGREES", "NONPHYSICAL-IN-EVERY-RUN", "UNRESOLVED", "UNGRADED"):
            self.assertEqual(self.status(d), "still unresolved")

    def test_a_point_without_a_fleet_job_is_not_run(self):
        self.assertEqual(self.status("UNGRADED", res=None), "not run")
        self.assertEqual(self.status("UNGRADED", res={"info": {"job_id": None}}), "not run")

    def test_a_job_without_a_corner_result_is_not_claimed_as_not_run(self):
        res = {"info": {"job_id": "j"}, "points": [{"outcome": "NOT_COVERED", "reason": "reclaimed"}]}
        self.assertEqual(self.status("UNGRADED", res=res), "still unresolved")

    def test_the_reason_separates_a_closed_gate_from_a_closed_session(self):
        row = {"disposition": "UNGRADED", "basis": "b"}
        gated = ru.status_of(P, row, None, True, {"cube": {"proceed": False, "pilot": "p", "outcome": "NONPHYSICAL"}})[1]
        unattempted = ru.status_of(P, row, None, True, {"cube": {"proceed": True, "pilot": "p", "outcome": "PASS"}})[1]
        self.assertIn("kept it closed: NONPHYSICAL", gated)
        self.assertIn("never submitted", unattempted)
        self.assertNotIn("kept it closed", unattempted)


class Retry(unittest.TestCase):
    U = {"name": "u", "dir": "u"}

    def refusal(self, job_id=None, state=None, code=None, archived_reclaim=False, submits=(), stderr=None, report_job="j"):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "u"
            d.mkdir()
            reclaimed = {"corners": [{}], "environment": {"remote": {"state": "interrupted", "job_id": report_job}}}
            done = {"corners": [{}], "environment": {"remote": {"job_id": report_job}}}
            if code:  # a real launch always leaves klt's stderr beside its stdout
                (d / "klt.stderr").write_text("")
            if job_id or code:
                (d / "job.json").write_text(json.dumps({"job_id": job_id} if job_id else {"error": {"code": code}}))
            if state:
                (d / "report.json").write_text(json.dumps(reclaimed if state == "interrupted" else done))
            if archived_reclaim:
                (d / "attempt1").mkdir()
                (d / "attempt1" / "report.json").write_text(json.dumps(reclaimed))
                (d / "attempt1" / "job.json").write_text(json.dumps({"job_id": "i"}))
            if stderr:
                (d / "klt.stderr").write_text(json.dumps({"error": {"code": stderr}}))
            return ru.retry_refusal({"submits": list(submits)}, Path(td), self.U)

    @staticmethod
    def saved(*results):
        return [{"units": ["u"], "results": [r] if r else []} for r in results]

    def test_only_affirmative_evidence_of_no_job_allows_a_retry(self):
        lost = {"unit": "u", "job_id": None, "error_envelopes": [{"code": "batch_submit_failed", "message": "lost the launch response"}]}
        refused = {"unit": "u", "job_id": None, "error_envelopes": [{"code": "batch_no_capacity"}]}
        unstarted = {"unit": "u", "error": "OSError()", "klt_invoked": False}
        for results in ((lost,), (None,), (lost, unstarted), ({"unit": "u", "error": "x", "klt_invoked": True},), ({"error": "x"},)):
            self.assertIn("may have started", self.refusal(submits=self.saved(*results)), results)
        for results in ((refused,), (unstarted,), (refused, unstarted)):
            self.assertIsNone(self.refusal(submits=self.saved(*results)), results)
        self.assertIn("may have started", self.refusal(code="batch_submit_failed"))
        self.assertIn("may have started", self.refusal(code="batch_no_capacity", stderr="batch_submit_failed"))
        self.assertIn("may have started", self.refusal())

    def test_a_refused_launch_and_one_reclaim_are_retried(self):
        self.assertIsNone(self.refusal(code="batch_no_capacity"))
        self.assertIsNone(self.refusal(job_id="j", state="interrupted"))

    def test_results_outstanding_jobs_and_a_second_reclaim_are_kept(self):
        self.assertIn("result", self.refusal(job_id="j", state="done"))
        self.assertIn("outstanding", self.refusal(job_id="j"))
        self.assertIn("spent", self.refusal(job_id="j", state="interrupted", archived_reclaim=True))
        launched = self.saved({"unit": "u", "job_id": "j"})
        self.assertIn("missing", self.refusal(submits=launched))
        both = self.saved({"unit": "u", "job_id": "i"}, {"unit": "u", "job_id": "j"})
        self.assertIn("spent", self.refusal(job_id="j", state="interrupted", submits=both))  # archive not restored

    def test_an_archived_report_without_a_receipt_spends_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "u"
            (d / "attempt1").mkdir(parents=True)
            report = {"corners": [{}], "environment": {"remote": {"state": "interrupted", "job_id": "j"}}}
            (d / "job.json").write_text(json.dumps({"job_id": "j"}))
            (d / "report.json").write_text(json.dumps(report))
            (d / "attempt1" / "report.json").write_text(json.dumps(report))
            self.assertIsNone(ru.retry_refusal({"submits": []}, Path(td), self.U))

    def test_a_stdout_receipt_without_stderr_is_only_part_of_the_answer(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "u"
            d.mkdir()
            (d / "job.json").write_text(json.dumps({"error": {"code": "batch_no_capacity"}}))
            meta = {"submits": self.saved(None)}
            self.assertIn("may have started", ru.retry_refusal(meta, Path(td), self.U))
            (d / "klt.stderr").write_text("")
            self.assertIsNone(ru.retry_refusal(meta, Path(td), self.U))

    def test_another_jobs_report_neither_spends_nor_grants_a_retry(self):
        for state in ("done", "interrupted"):
            self.assertIn("answers job other", self.refusal(job_id="j", state=state, report_job="other"))

    def test_the_concurrency_cap_is_a_refusal_and_a_partial_answer_is_not(self):
        self.assertIsNone(self.refusal(code="batch_concurrency_cap"))
        self.assertIn("not saved", self.refusal(stderr="batch_no_capacity", submits=self.saved(None)))

    def test_an_archived_reclaim_is_judged_on_one_read_of_each_attempt(self):
        """Issue #842: the archived check used to parse an attempt's report three times, for usability, interruption and job id.  A report
        replaced before the third read credited one document's reclaim to the other's job, and the retry of a launch whose receipt is
        missing went through.  Here the first two reads give an interrupted report of job b and the third a normal report of job a: the
        first read decides every question, so the normal report is never reached.  With job a's receipt gone and only job b's reclaim
        archived, the retry of job a is refused."""
        u = {"name": "u", "dir": "u"}
        interrupted = json.dumps({"corners": [{}], "environment": {"remote": {"state": "interrupted", "job_id": "b"}}})
        normal = json.dumps({"corners": [{}], "environment": {"remote": {"job_id": "a"}}})
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "u"
            (d / "attempt1").mkdir(parents=True)
            (d / "attempt1" / "job.json").write_text(json.dumps({"job_id": "a"}))
            meta = {"submits": self.saved({"unit": "u", "job_id": "a"}, {"unit": "u", "error": "OSError()", "klt_invoked": False})}
            rp = d / "attempt1" / "report.json"
            rp.write_text(interrupted)
            for job in ("a", "b"):
                patch, reads = replaced(rp, interrupted, interrupted, normal)
                with patch:
                    self.assertIs(ru.reclaim_saved(d, job), job == "b", job)
                self.assertEqual(reads, [rp])
            patch, reads = replaced(rp, interrupted, interrupted, normal)
            with patch:
                self.assertIn("restore it first", ru.retry_refusal(meta, Path(td), u))
            self.assertEqual(reads, [rp])

    def test_the_current_job_is_judged_on_the_document_that_passed_the_usability_test(self):
        """Issue #842: retry and preflight used to test one read of the report for usability, then read it again for the job it answers,
        its interruption and its corners, so a report replaced under those reads lent one document's job id and another's reclaim.  Here
        the first two reads give job j's normal report, whose waveform is gone, and every later read a reclaim of job other: the retry
        used to be allowed and the unit to read as settled.  `pending_launch` (the campaign's own read) is held False so the reads counted are
        this module's."""
        u = {"name": "u", "dir": "u", "deck_sha256": ru.rs.sha256("{}")}
        art = {k: f"/nowhere/{k}" for k in ("waveform", "deck", "log")}
        normal = json.dumps({"corners": [{"status": "pass", "artifacts": art}], "environment": {"remote": {"job_id": "j"}}})
        other = json.dumps({"corners": [{}], "environment": {"remote": {"state": "interrupted", "job_id": "other"}}})
        meta = {"units": [u], "submits": [{"units": ["u"], "results": [{"unit": "u", "job_id": "j"}]}]}
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "u"
            d.mkdir()
            for name in ("netlist.spice", "request.json"):
                (d / name).write_text("{}")
            (d / "job.json").write_text(json.dumps({"job_id": "j"}))
            rp = d / "report.json"
            rp.write_text(normal)
            with mock.patch.object(ru, "request_is_launched", return_value=True), mock.patch.object(ru.rg, "pending_launch", return_value=False):
                patch, reads = replaced(rp, normal, normal, other)
                with patch:
                    refused, unsettled = ru.retry_refusal(meta, Path(td), u), ru.unsettled(meta, Path(td), u)
            self.assertIn("returned a result or a timeout", refused)
            self.assertIn("missing", unsettled)
            self.assertIn(art["waveform"], unsettled)
            self.assertEqual(reads, [rp, rp])


class Restored(unittest.TestCase):
    def test_a_collected_job_missing_its_files_is_not_graded(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "u"
            d.mkdir()
            u = {"name": "u", "dir": "u", "deck_sha256": ru.rs.sha256("{}")}
            for name in ("netlist.spice", "request.json"):
                (d / name).write_text("{}")
            (d / "job.json").write_text(json.dumps({"job_id": "j"}))
            art = {k: str(d / k) for k in ("waveform", "deck", "log")}
            (d / "report.json").write_text(json.dumps({"corners": [{"artifacts": art}], "environment": {"remote": {"job_id": "j"}}}))
            meta = {"units": [u], "submits": [{"units": ["u"], "results": [{"unit": "u", "job_id": "j"}]}]}
            patch = mock.patch.object(ru, "request_is_launched", return_value=True)  # `u` is no real point
            patch.start()
            self.addCleanup(patch.stop)
            why = ru.unsettled(meta, Path(td), u)
            self.assertIn("missing", why)
            self.assertIn(art["waveform"], why)
            for f in art.values():
                Path(f).write_text(json.dumps({"variables": [{"name": "time"}], "points": [[0.0]]}))
            Path(art["deck"]).write_text(DECK)
            self.assertIsNone(ru.unsettled(meta, Path(td), u))

    def test_an_unreadable_waveform_of_a_successful_corner_is_incomplete_collection(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for name in ("netlist.spice", "request.json", "deck", "log"):
                (d / name).write_text("{}")
            (d / "deck").write_text(DECK)
            art = {k: str(d / k) for k in ("waveform", "deck", "log")}
            whole = json.dumps({"variables": [{"name": "time"}], "points": [[0.0], [1.0]]})
            for text, status, n in ((whole, "pass", 0), (whole[:20], "pass", 1), ("", "fail", 1), (whole[:20], "error", 0)):
                (d / "waveform").write_text(text)
                (d / "report.json").write_text(json.dumps({"corners": [{"status": status, "artifacts": art}]}))
                gone = ru.missing_inputs(d, ru.sim_common.usable_report(d / "report.json"))
                self.assertEqual(len(gone), n, (text, status, gone))

    def test_a_damaged_prepared_file_is_named_and_restoring_it_recovers(self):
        with tempfile.TemporaryDirectory() as td:
            tag, cid = ru.PILOTS["por_raw"]
            u = {**ru.unit_of({"tag": tag, "id": cid, "class": ru.gc.CLASS_A}), "deck_sha256": ru.rs.sha256("* deck\n")}
            d = Path(td) / u["dir"]
            d.mkdir(parents=True)
            (d / "job.json").write_text(json.dumps({"job_id": "j"}))
            (d / "report.json").write_text(json.dumps({"corners": [{"status": "error", "artifacts": {}}],
                                                       "environment": {"remote": {"job_id": "j"}}}))
            meta = {"units": [u], "submits": [{"units": [u["name"]], "results": [{"unit": u["name"], "job_id": "j"}]}]}
            whole = launched_request(tag, cid, 600)
            control = launched_request(*ru.CONTROLS[0], 600)  # the same deck, another corner
            for damaged, text in (("netlist.spice", "* de"), ("request.json", '{"corn'), ("request.json", "{}"),
                                  ("request.json", control)):
                (d / "netlist.spice").write_text("* deck\n")
                (d / "request.json").write_text(whole)
                self.assertIsNone(ru.unsettled(meta, Path(td), u))
                (d / damaged).write_text(text)
                self.assertIn(damaged, ru.unsettled(meta, Path(td), u))
                with self.assertRaisesRegex(SystemExit, damaged):
                    ru.gate(meta, MAN, Path(td), {})
            (d / "request.json").write_text(launched_request(tag, cid, 900))  # a resumed run's own capacity wait
            self.assertIsNone(ru.unsettled(meta, Path(td), u))

    def test_earlier_attempts_come_from_the_submits_not_the_attaches(self):
        refused = {"unit": "u", "job_id": None, "error_envelopes": [{"code": "batch_no_capacity", "message": "full"}]}
        taken = {"unit": "u", "job_id": "j"}
        for results, lines in (((taken,), []), ((refused, taken), ["full"])):
            meta = {"submits": [{"units": ["u"], "results": [r]} for r in results]}
            self.assertEqual(ru.earlier_failures(meta, "u", "j", Path("/nowhere")), lines)

    def test_an_empty_or_cut_off_corner_deck_or_log_is_incomplete_collection(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for name in ("netlist.spice", "request.json"):
                (d / name).write_text("{}")
            art = {k: str(d / k) for k in ("waveform", "deck", "log")}
            (d / "waveform").write_text('{"variables": [{"name": "time"}], "points": [[0.0]]}')
            (d / "report.json").write_text(json.dumps({"corners": [{"status": "pass", "artifacts": art}]}))
            for deck, log, why in ((DECK, "log", []), ("", "log", ["(empty)"]), (DECK[:-3], "log", ["(truncated"]),
                                   (DECK, "", ["(empty)"])):
                (d / "deck").write_text(deck)
                (d / "log").write_text(log)
                gone = ru.missing_inputs(d, ru.sim_common.usable_report(d / "report.json"))
                self.assertEqual(len(gone), len(why), (deck, log, gone))
                self.assertTrue(all(w in g for w, g in zip(why, gone)), gone)

    def test_a_successful_corner_must_name_its_waveform(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            for name in ("netlist.spice", "request.json", "deck", "log"):
                (d / name).write_text("{}")
            (d / "deck").write_text(DECK)
            art = {k: str(d / k) for k in ("deck", "log")}
            for status, n in (("pass", 1), ("error", 0)):
                (d / "report.json").write_text(json.dumps({"corners": [{"status": status, "artifacts": art}]}))
                gone = ru.missing_inputs(d, ru.sim_common.usable_report(d / "report.json"))
                self.assertEqual(len(gone), n, gone)


class Run(unittest.TestCase):
    """`run` against a fake submitter: nothing reaches the fleet."""

    @staticmethod
    def accepted(d, deck, req, *a, **kw):
        d.mkdir(parents=True, exist_ok=True)
        (d / "job.json").write_text(json.dumps({"job_id": "j"}))
        return {"exit": 0, "status": "submitted", "job_id": "j"}

    def run_cli(self, build, *argv, submit=None, cmd="run"):
        gi = {"sha": HEAD[:8], "sha_full": HEAD, "dirty": False, "branch": "b", "pushed_to_remote": True}
        with mock.patch.object(ru, "BUILD", build), mock.patch.object(ru.sim_common, "submit_prepared", submit or self.accepted), \
                mock.patch.object(ru.sim_common, "refuse_unsubmittable"), mock.patch.object(ru.sim_common, "klt_version", return_value="x"), \
                mock.patch.object(ru.rg, "source_state", return_value=gi), mock.patch.object(ru.cr, "resolve_pdk"), \
                mock.patch.object(ru.evidence_store, "preflight_or_exit"), contextlib.redirect_stdout(io.StringIO()):
            return ru.main([cmd, *argv, *([] if cmd == "restate" else ["--run-id", "paced"])])

    def test_a_paced_pilot_stage_resumes_and_locks_the_run(self):
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1")
            rp = build / "paced" / "run.json"
            first = json.loads(rp.read_text())["units"]
            self.assertEqual(len(first), 1)
            with open(build / "paced" / ".submit.lock", "w") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                with self.assertRaisesRegex(SystemExit, "in progress"):
                    self.run_cli(build, "--stage", "pilot")
            self.run_cli(build, "--stage", "pilot")
            units = json.loads(rp.read_text())["units"]
            self.assertEqual(units[:1], first)
            self.assertEqual(len({u["name"] for u in units}), len(ru.PILOTS) + len(ru.CONTROLS))

    def test_a_missing_ledger_is_not_recreated_over_launch_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1")
            (build / "paced" / "run.json").unlink()
            with self.assertRaisesRegex(SystemExit, "restore run.json"):
                self.run_cli(build, "--stage", "pilot", submit=mock.Mock(side_effect=AssertionError("submitted")))

    def test_an_interrupted_batch_resumes_only_the_queued_units(self):
        class Stop(BaseException):
            pass

        def stopped(d, deck, req, *a, before_launch, **kw):
            d.mkdir(parents=True, exist_ok=True)  # as preparation does, ahead of `before_launch`
            before_launch()
            raise Stop

        def one_at_a_time(fn, units, jobs):
            return [fn(u) for u in units]

        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            with mock.patch.object(ru.sim_common, "fan_out", one_at_a_time), self.assertRaises(Stop):
                self.run_cli(build, "--stage", "pilot", submit=stopped)
            rp = build / "paced" / "run.json"
            meta = json.loads(rp.read_text())
            first, *queued = [u["name"] for u in meta["units"]]
            self.assertEqual(meta["submits"][0]["entered"], [first])
            self.assertEqual(ru.unlaunched_reason(meta, build / "paced", meta["units"][1]), "it was queued and never handed to klt")
            with self.assertRaisesRegex(SystemExit, "may have started"):
                self.run_cli(build, "--stage", "pilot", "--retry", first)
            self.run_cli(build, "--stage", "pilot")
            after = json.loads(rp.read_text())
            self.assertEqual(after["submits"][-1]["units"], queued)
            self.assertEqual(after["units"], meta["units"])

    def test_collect_needs_the_receipt_of_every_job_the_ledger_accepted(self):
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1")
            meta = json.loads((build / "paced" / "run.json").read_text())
            (build / "paced" / meta["units"][0]["dir"] / "job.json").write_text(json.dumps({"error": {"code": "batch_no_capacity"}}))
            with mock.patch.object(ru.sim_common, "attach_submitted", side_effect=AssertionError("attached")):
                with self.assertRaisesRegex(SystemExit, "restore the receipt of job j"):
                    self.run_cli(build, cmd="collect")

    def test_one_recorder_publishes_at_a_time(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(ru, "BUILD", Path(td)):
            with ru.publishing(), self.assertRaisesRegex(SystemExit, "is publishing"):
                with ru.publishing():
                    pass

    def test_restating_keeps_an_attributed_control_job_id(self):
        units = [ru.unit_of({"tag": t, "id": i, "class": c}) for c, t, i in
                 ((ru.gc.CLASS_A, *ru.PILOTS["por_raw"]), ("vdd_level", *ru.PILOTS["cube"]))]
        old = {"kind": "unresolved-rerun", "class": "vdd_level", "controls": [{**units[0], "job_id": "kept"}, {**units[1], "job_id": None}],
               "units": [{"name": units[1]["name"], "job_id": "graded"}], "run_meta": {"submits": []}, "links": {}}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out"
            (out / "records").mkdir(parents=True)
            notes = Path(td) / "notes"
            notes.write_text("n")
            git = ru.cr.git

            def ls(*a):
                return f"{out.name}/netlist-snapshots/old/run.json" if a[0] == "ls-tree" else git(*a)

            with mock.patch.object(ru, "HERE", out), mock.patch.object(ru.rs, "REPO_ROOT", Path(td)), \
                    mock.patch.object(ru.rs, "committed_record", return_value=old), mock.patch.object(ru.cr, "git", ls), \
                    mock.patch.object(ru.cr, "committed_blob", return_value=b"{}"), mock.patch.object(ru, "render_md", return_value=""):
                self.run_cli(Path(td) / "build", "--supersedes", "old", "--notes-file", str(notes), cmd="restate")
            [path] = (out / "records").glob("*.json")
            self.assertEqual([c["job_id"] for c in json.loads(path.read_text())["controls"]], ["kept", "graded"])

    def test_an_older_ledger_submits_nothing_over_a_later_launch(self):
        never = mock.Mock(side_effect=AssertionError("submitted"))
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            rp = build / "paced" / "run.json"
            self.run_cli(build, "--stage", "pilot", "--at-most", "1")
            older = rp.read_text()
            self.run_cli(build, "--stage", "pilot", "--at-most", "1")
            rp.write_text(older)
            with self.assertRaisesRegex(SystemExit, "receipt of job j"):
                self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=never)
            self.assertEqual(rp.read_text(), older)
            with self.assertRaisesRegex(SystemExit, "restore the current"):
                self.run_cli(build, cmd="record")

    def test_an_older_ledger_does_not_retry_over_a_later_unanswered_launch(self):
        def refused(d, *a, **kw):
            d.mkdir(parents=True, exist_ok=True)
            (d / "job.json").write_text(json.dumps({"error": {"code": "batch_no_capacity"}}))
            (d / "klt.stderr").write_text("")
            return {"exit": 1, "status": "NO-JSON", "job_id": None, "error_envelopes": [{"code": "batch_no_capacity"}]}

        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=refused)
            u = json.loads((build / "paced" / "run.json").read_text())["units"][0]
            d = build / "paced" / u["dir"]
            (d / "attempt1").mkdir()  # what a later, interrupted retry leaves behind
            (d / "job.json").rename(d / "attempt1" / "job.json")
            (d / ru.sim_common.SUBMISSION_NAME).write_text(json.dumps({"outcome": "submitting"}))
            with self.assertRaisesRegex(SystemExit, "unanswered launch"):
                self.run_cli(build, "--stage", "pilot", "--retry", u["name"], submit=mock.Mock(side_effect=AssertionError("submitted")))

    def collectable(self, build):
        """A collected unit of run `paced` whose report names a waveform that is gone."""
        d = build / "paced" / "u"
        d.mkdir(parents=True)
        for name in ("netlist.spice", "request.json", "deck", "log"):
            (d / name).write_text("{}")
        (d / "deck").write_text(DECK)
        (d / "job.json").write_text(json.dumps({"job_id": "j"}))
        report = {"corners": [{"status": "pass", "artifacts": {k: str(d / k) for k in ("waveform", "deck", "log")}}],
                  "environment": {"remote": {"job_id": "j"}}}
        (d / "report.json").write_text(json.dumps(report))
        u = {"name": "u", "dir": "u"}
        (build / "paced" / "run.json").write_text(json.dumps({"run_id": "paced", "units": [u], "submits": [{"units": ["u"], "results": [{"unit": "u", "job_id": "j"}]}]}))
        return d, u

    def test_a_collector_decides_under_the_unit_lock(self):
        with tempfile.TemporaryDirectory() as td:
            d, u = self.collectable(Path(td))
            lock = ru.rg.request_lock

            @contextlib.contextmanager
            def after_another_collector(run_dir, name):
                (d / "waveform").write_text('{"variables": [{"name": "time"}], "points": [[0.0]]}')  # published between this collector's start and its lock
                with lock(run_dir, name) as held:
                    yield held

            with mock.patch.object(ru.rg, "request_lock", after_another_collector), \
                    mock.patch.object(ru.sim_common, "attach_submitted", side_effect=AssertionError("attached")):
                self.assertIn("skipped", ru.collect_unit(Path(td) / "paced", u))

    def test_collect_reports_a_unit_another_collector_holds_only_once_its_job_is_collected(self):
        """A unit this collect skipped because another collect holds its lock.  While its job is outstanding (`rg.pending_launch`) it is
        that collector's to settle and nothing is reported; once its report is there, a waveform the report names and that is gone is
        the caller's to restore."""
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            d, _ = self.collectable(build)
            collected = (d / "report.json").read_text()
            with ru.rg.request_lock(build / "paced", "u") as held, \
                    mock.patch.object(ru.sim_common, "attach_submitted", side_effect=AssertionError("attached")):
                self.assertTrue(held)
                (d / "report.json").unlink()  # launched, not collected yet
                self.assertEqual(self.run_cli(build, cmd="collect"), 0)
                (d / "report.json").write_text(collected)
                with self.assertRaisesRegex(SystemExit, "collected units that cannot be graded:\n  u: job j was collected and these files are missing"):
                    self.run_cli(build, cmd="collect")

    def test_a_failed_attach_fails_collect(self):
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            d, _ = self.collectable(build)

            def failed(d, job):
                (d / "report.json").write_text(json.dumps({"error": {"code": "batch_attach_failed"}}))
                return {"job_id": job, "exit": 1, "status": "?"}

            with mock.patch.object(ru.sim_common, "attach_submitted", failed), self.assertRaisesRegex(SystemExit, "did not settle"):
                self.run_cli(build, cmd="collect")

    def test_an_unanswered_latest_attempt_does_not_borrow_an_earlier_refusal(self):
        u = {"name": "u", "dir": "u"}
        row = {"unit": "u", "job_id": None, "error_envelopes": [{"code": "batch_no_capacity"}]}
        meta = {"units": [u], "submits": [{"id": "a", "units": ["u"], "results": [row]},
                                          {"id": "b", "units": ["u"], "entered": ["u"]}]}
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "u"
            d.mkdir()
            (d / "job.json").write_text(json.dumps({"error": {"code": "batch_no_capacity"}}))
            (d / "klt.stderr").write_text("")
            for mark in (None, "a"):  # an older unit directory restored: from a markerless driver, then a marking one
                if mark:
                    (d / ru.LAUNCH_MARK).write_text(json.dumps({"submit": mark}))
                self.assertIn("may have started", ru.launch_state(meta, Path(td), u)[1])
                self.assertIsNotNone(ru.retry_refusal(meta, Path(td), u))
                self.assertIsNotNone(ru.unsettled(meta, Path(td), u))
            (d / ru.LAUNCH_MARK).write_text(json.dumps({"submit": "b"}))  # the refusal is that attempt's own
            self.assertIsNone(ru.retry_refusal(meta, Path(td), u))

    def test_a_later_in_flight_submission_over_a_preparation_failure_is_a_conflict(self):
        u = {"name": "u", "dir": "u"}
        meta = {"units": [u], "submits": [{"id": "a", "units": ["u"], "results": [{"unit": "u", "klt_invoked": False}]}]}
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "u"
            d.mkdir()
            (d / ru.sim_common.SUBMISSION_NAME).write_text(json.dumps({"outcome": "submitting"}))
            (d / "klt.stderr").write_text("")
            self.assertIn("unanswered launch", ru.ledger_conflict(meta, Path(td), u))

    def test_collect_does_not_call_a_lost_response_a_refusal(self):
        def lost(d, *a, before_launch, **kw):
            d.mkdir(parents=True, exist_ok=True)
            before_launch()
            error = {"code": "batch_submit_failed", "message": "lost launch response"}
            (d / "job.json").write_text(json.dumps({"error": error}))
            (d / "klt.stderr").write_text("")
            return {"exit": 1, "status": "NO-JSON", "job_id": None, "error_envelopes": [error]}

        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=lost)
            name = json.loads((build / "paced" / "run.json").read_text())["units"][0]["name"]
            with mock.patch.object(ru.sim_common, "attach_submitted", side_effect=AssertionError("attached")):
                with self.assertRaisesRegex(SystemExit, f"unknown outcome.*\n  {name}: "):
                    self.run_cli(build, cmd="collect")

    def test_only_affirmative_evidence_makes_a_placeholder_not_run(self):
        def unrun(code, message="before this corner started", **corner):
            return {"corners": [{"status": "error", "runtime_s": 0, "engine_exit_code": None, "artifacts": {},
                                 "diagnostics": [{"code": code, "message": message}], **corner}]}

        aborted = "batch job j finished 'failed' without a usable report [ngspice.log tail: Timestep too small; time = 0.0126404]"
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)

            def read(report):
                (d / "report.json").write_text(json.dumps(report))
                return ru.no_result(ru.sim_common.usable_report(d / "report.json"))

            empty = "batch job j finished 'failed' without a usable report [ngspice.log tail: ]"
            status, why = read(unrun("batch_job_failed", empty))
            self.assertIn("whether its corner ran is unknown", why)
            for code in ("budget_exceeded", "batch_launch_credentials", "orphaned"):
                status, why = read(unrun(code))
                self.assertEqual(status, "not run", code)
                self.assertIn(f"never ran: {code}", why)
            for code in ("batch_job_failed", "batch_job_timeout"):
                status, why = read(unrun(code, aborted))
                self.assertEqual(status, "still unresolved", code)
                self.assertIn("simulator ran", why)
                self.assertIn("Timestep too small", why)
            for code in ("batch_job_failed", "batch_job_timeout", "batch_job_interrupted", "lost_shard"):
                status, why = read(unrun(code))
                self.assertEqual(status, "still unresolved", code)
                self.assertIn("whether its corner ran is unknown", why)
            self.assertIsNone(read(unrun("unknown", runtime_s=4.0, engine_exit_code=1)))

    def test_a_client_that_never_started_can_be_retried_and_recorded(self):
        run = ru.sim_common.subprocess.run

        def no_klt(cmd, *a, **kw):
            if cmd[0] != "klt":
                return run(cmd, *a, **kw)
            raise BlockingIOError(errno.EAGAIN, "Resource temporarily unavailable", "klt")

        with tempfile.TemporaryDirectory() as td, mock.patch.object(ru.sim_common.subprocess, "run", no_klt):
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=ru.sim_common.submit_prepared)
            meta = json.loads((build / "paced" / "run.json").read_text())
            u = meta["units"][0]
            self.assertIs(meta["submits"][0]["results"][0]["klt_invoked"], False)
            self.assertIsNone(ru.unsettled(meta, build / "paced", u))
            self.assertIsNone(ru.retry_refusal(meta, build / "paced", u))
            self.run_cli(build, cmd="collect")
            self.run_cli(build, "--stage", "pilot", "--retry", u["name"])

    def test_collect_refuses_a_ledger_that_omits_an_accepted_job(self):
        def accepted(d, deck, req, *a, before_launch, **kw):
            d.mkdir(parents=True, exist_ok=True)
            before_launch()
            return self.accepted(d, deck, req)

        def refused(d, *a, before_launch, **kw):
            d.mkdir(parents=True, exist_ok=True)
            before_launch()
            (d / "job.json").write_text(json.dumps({"error": {"code": "batch_no_capacity"}}))
            (d / "klt.stderr").write_text("")
            return {"exit": 1, "status": "NO-JSON", "job_id": None, "error_envelopes": [{"code": "batch_no_capacity"}]}

        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            rp = build / "paced" / "run.json"
            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=refused)
            older = rp.read_text()
            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=accepted)
            omitted = json.loads(rp.read_text())["units"][-1]["name"]
            rp.write_text(older)
            with mock.patch.object(ru.sim_common, "attach_submitted", side_effect=AssertionError("attached")):
                with self.assertRaisesRegex(SystemExit, f"nothing was attached:\n  {omitted}: .*run.json does not record"):
                    self.run_cli(build, cmd="collect")

    def test_record_counts_a_never_started_corner_as_not_run(self):
        def accepted(d, deck, req, *a, before_launch, **kw):
            d.mkdir(parents=True, exist_ok=True)
            before_launch()
            (d / "netlist.spice").write_text(deck)
            (d / "request.json").write_text(json.dumps(req))
            (d / "job.json").write_text(json.dumps({"job_id": "j"}))
            c = req["corners"]
            corner = {"process": c["process"][0], "temperature_c": c["temperature_c"][0], "supply_v": {"vset": c["supply_v"]["vset"][0]},
                      "status": "error", "runtime_s": 0, "engine_exit_code": None, "artifacts": {},
                      "diagnostics": [{"code": "budget_exceeded", "message": "budget expired before this corner started"}]}
            (d / "report.json").write_text(json.dumps({"corners": [corner], "environment": {"remote": {"job_id": "j"}}}))
            return {"exit": 0, "status": "submitted", "job_id": "j"}

        with tempfile.TemporaryDirectory() as td:
            build, out = Path(td) / "build", Path(td) / "out"
            (out / "records").mkdir(parents=True)
            self.run_cli(build, "--stage", "pilot", submit=accepted)
            with mock.patch.object(ru, "HERE", out), mock.patch.object(ru.rg, "deck_drift", return_value={}), \
                    mock.patch.object(ru.sim_common, "refuse_unrecordable"), \
                    mock.patch.object(ru.evidence_store, "stage_dir_for", lambda slug, rid: out / "stage" / rid), \
                    mock.patch.object(ru.evidence_store, "store_or_exit", return_value=(ru.rs.REPO_ROOT / "m", ru.rs.REPO_ROOT / "s")):
                self.run_cli(build, "--class", "por_raw_inject", cmd="record")
            [path] = (out / "records").glob("*.json")
            rec = json.loads(path.read_text())
            [row] = [r for r in rec["comparison"] if r["role"] == "pilot"]
            self.assertEqual(row["status"], "not run")
            self.assertIn("never ran: budget_exceeded", row["reason"])
            self.assertIn("never ran: budget_exceeded", rec["gate"]["por_raw"]["outcome"])

    def record_pilot(self, corner_report, **environment):
        """Submit one POR_RAW pilot answered by `corner_report(request corner)`, record it, and return the record."""
        def accepted(d, deck, req, *a, before_launch, **kw):
            d.mkdir(parents=True, exist_ok=True)
            before_launch()
            (d / "netlist.spice").write_text(deck)
            (d / "request.json").write_text(json.dumps(req))
            (d / "job.json").write_text(json.dumps({"job_id": "j"}))
            c = req["corners"]
            at = {"process": c["process"][0], "temperature_c": c["temperature_c"][0], "supply_v": {"vset": c["supply_v"]["vset"][0]}}
            (d / "report.json").write_text(json.dumps({"corners": [corner_report(at)],
                                                       "environment": {"remote": {"job_id": "j", **environment}}}))
            return {"exit": 0, "status": "submitted", "job_id": "j"}

        return self.record_one(accepted)

    def record_one(self, submit, then=lambda build: None):
        """Submit one POR_RAW pilot with `submit`, call `then(build)`, record the class and return the record."""
        with tempfile.TemporaryDirectory() as td:
            build, out = Path(td) / "build", Path(td) / "out"
            (out / "records").mkdir(parents=True)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=submit)
            then(build)
            with mock.patch.object(ru, "HERE", out), mock.patch.object(ru.rg, "deck_drift", return_value={}), \
                    mock.patch.object(ru.sim_common, "refuse_unrecordable"), \
                    mock.patch.object(ru.evidence_store, "stage_dir_for", lambda slug, rid: out / "stage" / rid), \
                    mock.patch.object(ru.evidence_store, "store_or_exit", return_value=(ru.rs.REPO_ROOT / "m", ru.rs.REPO_ROOT / "s")):
                self.run_cli(build, "--class", "por_raw_inject", cmd="record")
            [path] = (out / "records").glob("*.json")
            return json.loads(path.read_text())

    def test_an_attach_archive_is_not_recorded_as_a_failed_attempt(self):
        def accepted(d, deck, req, *a, before_launch, **kw):
            d.mkdir(parents=True, exist_ok=True)
            before_launch()
            (d / "netlist.spice").write_text(deck)
            (d / "request.json").write_text(json.dumps(req))
            (d / "job.json").write_text(json.dumps({"job_id": "j"}))
            c = req["corners"]
            at = {"process": c["process"][0], "temperature_c": c["temperature_c"][0], "supply_v": {"vset": c["supply_v"]["vset"][0]}}
            (d / "report.json").write_text(json.dumps({"corners": [self.placeholder(at, "budget_exceeded")],
                                                       "environment": {"remote": {"job_id": "j"}}}))
            return {"exit": 0, "status": "submitted", "job_id": "j"}

        def attached(build):  # what `attach_submitted` leaves behind: the submit's receipt status, archived
            [job] = build.glob("paced/*/*/job.json")
            (job.parent / "attempt1").mkdir()
            (job.parent / "attempt1" / "submission.json").write_text(json.dumps({"outcome": "returned", "exit": 0}))

        [unit] = self.record_one(accepted, attached)["units"]
        self.assertNotIn("failed_earlier_attempts", unit)

    @staticmethod
    def placeholder(at, code):
        return {**at, "status": "error", "runtime_s": 0, "engine_exit_code": None, "artifacts": {},
                "diagnostics": [{"code": code, "message": "before this corner started"}]}

    def test_another_corners_diagnostic_does_not_decide_this_one(self):
        rec = self.record_pilot(lambda at: self.placeholder({**at, "process": "tt", "temperature_c": 27}, "budget_exceeded"))
        [row] = [r for r in rec["comparison"] if r["role"] == "pilot"]
        self.assertEqual(row["status"], "still unresolved")
        self.assertIn("corner_attribution", row["reason"])
        self.assertIn("corner_attribution", rec["gate"]["por_raw"]["outcome"])
        self.assertNotIn("never ran", rec["gate"]["por_raw"]["outcome"])

    def test_a_supply_that_only_shares_the_display_id_is_not_the_requested_corner(self):
        def nearby(at):
            return self.placeholder({**at, "supply_v": {"vset": at["supply_v"]["vset"] + 0.004}}, "budget_exceeded")

        rec = self.record_pilot(nearby)
        [row] = [r for r in rec["comparison"] if r["role"] == "pilot"]
        self.assertEqual(row["status"], "still unresolved")
        self.assertIn("corner_attribution", row["reason"])
        self.assertFalse(rec["gate"]["por_raw"]["proceed"])
        self.assertIn("corner_attribution", rec["gate"]["por_raw"]["outcome"])

    def test_a_client_timeout_holds_submissions_until_its_receipt_is_restored(self):
        calls, run = [], ru.sim_common.subprocess.run

        def slow_klt(cmd, *a, stderr=None, **kw):
            if cmd[0] != "klt":
                return run(cmd, *a, stderr=stderr, **kw) if stderr is not None else run(cmd, *a, **kw)
            calls.append(cmd)
            raise ru.sim_common.subprocess.TimeoutExpired(cmd, 1)

        real = ru.sim_common.submit_prepared
        with tempfile.TemporaryDirectory() as td, mock.patch.object(ru.sim_common.subprocess, "run", slow_klt):
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=real)
            meta = json.loads((build / "paced" / "run.json").read_text())
            [u], [result] = meta["units"], meta["submits"][0]["results"]
            self.assertEqual(result["status"], "CLIENT-TIMEOUT")
            with self.assertRaisesRegex(SystemExit, "may have started"):
                self.run_cli(build, "--stage", "pilot", "--retry", u["name"], submit=real)
            (build / "paced" / u["dir"] / "job.json").write_text(json.dumps({"job_id": "j"}))
            self.assertIsNone(ru.ledger_conflict(meta, build / "paced", u))
            self.assertEqual(ru.launch_state(meta, build / "paced", u), ("job", "j"))
            attached = []
            with mock.patch.object(ru.sim_common, "attach_submitted", lambda d, job: attached.append(job) or {}), \
                    mock.patch.object(ru, "BUILD", build), contextlib.suppress(SystemExit):  # the fake attach settles nothing
                ru.main(["collect", "--run-id", "paced"])
            self.assertEqual(attached, ["j"])
            self.assertEqual(len(calls), 1)

    def test_a_reclaim_reads_as_unknown_execution_everywhere(self):
        rec = self.record_pilot(lambda at: self.placeholder(at, "batch_job_interrupted"), state="interrupted")
        [row] = [r for r in rec["comparison"] if r["role"] == "pilot"]
        [point] = [p for p in rec["points"] if p["id"] == row["id"] and p["tag"] == row["tag"]]
        [unit] = rec["units"]
        for text in (row["reason"], point["reason"], unit["outcome"], rec["gate"]["por_raw"]["outcome"]):
            self.assertIn("whether its corner ran is unknown", text)
            self.assertNotIn("no corner ran", text)

    def test_a_confirmed_non_start_survives_a_batch_stopped_on_a_sibling(self):
        first_done = threading.Event()

        def stopped(d, deck, req, *a, before_launch, on_not_started, **kw):
            d.mkdir(parents=True, exist_ok=True)
            before_launch()
            if not first_done.is_set():
                first_done.set()
                on_not_started()
                raise BlockingIOError(errno.EAGAIN, "Resource temporarily unavailable", "klt")
            raise KeyboardInterrupt

        def one_at_a_time(fn, units, jobs):
            return [fn(u) for u in units]

        with tempfile.TemporaryDirectory() as td, mock.patch.object(ru.sim_common, "fan_out", one_at_a_time):
            build = Path(td)
            with self.assertRaises(KeyboardInterrupt):
                self.run_cli(build, "--stage", "pilot", "--at-most", "2", submit=stopped)
            meta = json.loads((build / "paced" / "run.json").read_text())
            first, second = meta["units"][:2]
            self.assertIsNone(ru.retry_refusal(meta, build / "paced", first))
            self.assertIn("job may have started", ru.retry_refusal(meta, build / "paced", second))

    def test_a_pilot_opens_its_group_only_within_the_job_limit(self):
        def landed(**info):
            return ru.landed_physical({"info": info, "points": [{"outcome": "PASS", "runtime_s": 11.0}]})

        self.assertEqual(landed(elapsed_seconds=3600), (True, "PASS"))
        self.assertIn("over the 3600 s", landed(elapsed_seconds=3601)[1])
        for info in ({"elapsed_seconds": 3601}, {}, {"elapsed_seconds": None}, {"elapsed_seconds": float("nan")}):
            self.assertFalse(landed(**info)[0], info)

    def test_a_failure_before_klt_keeps_the_unit_and_stays_retryable(self):
        def broken(d, *a, **kw):
            raise OSError("disk")

        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=broken)
            meta = json.loads((build / "paced" / "run.json").read_text())
            name = meta["units"][0]["name"]
            self.assertEqual(meta["submits"][0]["results"], [{"unit": name, "error": "OSError('disk')", "klt_invoked": False}])
            self.run_cli(build, "--stage", "pilot", "--retry", name)
            self.assertEqual(json.loads((build / "paced" / "run.json").read_text())["submits"][-1]["results"][0]["job_id"], "j")

    def interrupted_retry_over(self, build, first):
        """Run `first`, save run.json, interrupt a retry inside the klt client, restore the saved ledger; returns (unit, class)."""
        def interrupted(d, *a, before_launch, **kw):
            before_launch()
            (d / ru.sim_common.SUBMISSION_NAME).write_text(json.dumps({"outcome": "submitting"}))
            (d / "klt.stderr").write_text("")
            raise KeyboardInterrupt

        rp = build / "paced" / "run.json"
        self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=first)
        saved = rp.read_text()
        u = json.loads(saved)["units"][0]
        with self.assertRaises(KeyboardInterrupt):
            self.run_cli(build, "--stage", "pilot", "--retry", u["name"], submit=interrupted)
        rp.write_text(saved)
        return u

    def test_an_interrupted_retry_over_a_restored_ledger_is_neither_retried_nor_recorded(self):
        def broken(d, *a, **kw):  # preparation failed: klt never invoked
            d.mkdir(parents=True, exist_ok=True)
            raise OSError("disk")

        def refused(d, *a, before_launch, **kw):
            d.mkdir(parents=True, exist_ok=True)
            before_launch()
            (d / "job.json").write_text(json.dumps({"error": {"code": "batch_no_capacity"}}))
            (d / "klt.stderr").write_text("")
            return {"exit": 1, "status": "NO-JSON", "job_id": None, "error_envelopes": [{"code": "batch_no_capacity"}]}

        never = mock.Mock(side_effect=AssertionError("submitted"))
        for first in (broken, refused):
            with self.subTest(first=first.__name__), tempfile.TemporaryDirectory() as td:
                build = Path(td)
                u = self.interrupted_retry_over(build, first)
                with self.assertRaisesRegex(SystemExit, "run.json does not record"):
                    self.run_cli(build, "--stage", "pilot", "--retry", u["name"], submit=never)
                with self.assertRaisesRegex(SystemExit, "run.json does not record"):
                    self.run_cli(build, "--class", u["class"], cmd="record")

    def test_a_full_disk_keeps_the_whole_answer_and_the_launch_outstanding(self):
        calls = []

        run = ru.sim_common.subprocess.run

        def fake_klt(cmd, *a, stderr=None, **kw):
            if cmd[0] != "klt":  # `subprocess.run` is shared with the git calls
                return run(cmd, *a, stderr=stderr, **kw) if stderr is not None else run(cmd, *a, **kw)
            calls.append(cmd)
            stderr.write(json.dumps({"error": {"code": "batch_no_capacity"}}).encode())
            return ru.sim_common.subprocess.CompletedProcess(cmd, 1, json.dumps({"error": {"code": "batch_submit_failed"}}))

        write = ru.sim_common._write_atomic

        def full(path, text):
            if path.name == "job.json":
                raise OSError("ENOSPC")
            write(path, text)

        real = ru.sim_common.submit_prepared
        with tempfile.TemporaryDirectory() as td, mock.patch.object(ru.sim_common.subprocess, "run", fake_klt), \
                mock.patch.object(ru.sim_common, "_write_atomic", full):
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=real)
            name = json.loads((build / "paced" / "run.json").read_text())["units"][0]["name"]
            with self.assertRaisesRegex(SystemExit, "may have started"):
                self.run_cli(build, "--stage", "pilot", "--retry", name, submit=real)
            self.assertEqual(len(calls), 1)

    def test_a_proven_refusal_stays_retryable_after_its_receipt_write_fails(self):
        calls, run, write = [], ru.sim_common.subprocess.run, ru.sim_common._write_atomic

        def fake_klt(cmd, *a, stderr=None, **kw):
            if cmd[0] != "klt":
                return run(cmd, *a, stderr=stderr, **kw) if stderr is not None else run(cmd, *a, **kw)
            calls.append(cmd)
            return ru.sim_common.subprocess.CompletedProcess(cmd, 1, json.dumps({"error": {"code": "batch_no_capacity"}}))

        def full(path, text):
            if path.name == "job.json":
                raise OSError("ENOSPC")
            write(path, text)

        real = ru.sim_common.submit_prepared
        with tempfile.TemporaryDirectory() as td, mock.patch.object(ru.sim_common.subprocess, "run", fake_klt), \
                mock.patch.object(ru.sim_common, "_write_atomic", full):
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=real)
            name = json.loads((build / "paced" / "run.json").read_text())["units"][0]["name"]
            self.run_cli(build, "--stage", "pilot", "--retry", name, submit=real)
            self.assertEqual(len(calls), 2)

    def test_a_unit_that_never_reached_klt_has_a_not_run_reason(self):
        def broken(d, *a, **kw):
            raise OSError("disk")

        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=broken)
            meta = json.loads((build / "paced" / "run.json").read_text())
            u = meta["units"][0]
            self.assertIn("disk", ru.unlaunched_reason(meta, build / "paced", u))
            arch = ru.archives(ru.rg.CLASSES)
            self.assertFalse(any(g["proceed"] for g in ru.gate(meta, MAN, build / "paced", arch).values()))

    def test_a_refused_pilot_ignores_a_report_and_keeps_its_reason(self):
        def refused(d, *a, **kw):
            d.mkdir(parents=True, exist_ok=True)
            return {"exit": 1, "status": "NO-JSON", "job_id": None, "error_envelopes": [{"code": "batch_no_capacity"}]}

        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            self.run_cli(build, "--stage", "pilot", submit=refused)
            meta = json.loads((build / "paced" / "run.json").read_text())
            for u in meta["units"]:  # another run's report, restored beside a refused launch
                (build / "paced" / u["dir"] / "report.json").write_text(json.dumps({"corners": [{}]}))
            with mock.patch.object(ru, "grade", side_effect=AssertionError("graded")):
                gates = ru.gate(meta, MAN, build / "paced", {})
            self.assertFalse(any(g["proceed"] for g in gates.values()))
            self.assertIn("batch_no_capacity", gates["cube"]["outcome"])
            for s in meta["submits"]:  # rows written before results carried their unit
                for r in s["results"]:
                    r.pop("unit", None)
            self.assertIn("batch_no_capacity", ru.unlaunched_reason(meta, build / "paced", meta["units"][0]))

    def test_record_refuses_an_active_or_unrestored_launch(self):
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            seen = []

            def record_while_launching(d, *a, **kw):
                with self.assertRaisesRegex(SystemExit, "in progress"):
                    self.run_cli(build, cmd="record")
                seen.append(True)
                return self.accepted(d, *a, **kw)

            self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=record_while_launching)
            self.assertEqual(seen, [True])
            with self.assertRaisesRegex(SystemExit, "not collected"):
                self.run_cli(build, cmd="record")
            meta = json.loads((build / "paced" / "run.json").read_text())
            (build / "paced" / meta["units"][0]["dir"] / "job.json").unlink()
            with self.assertRaisesRegex(SystemExit, "restore it first"):
                self.run_cli(build, cmd="record")
            with self.assertRaisesRegex(SystemExit, "restore it first"):
                ru.gate(meta, MAN, build / "paced", {})

    def test_a_receipt_that_contradicts_the_ledger_stops_everything(self):
        refused = {"unit": "u", "job_id": None, "error_envelopes": [{"code": "batch_no_capacity"}]}
        for saved in (refused, {"unit": "u", "job_id": "a"}):
            with tempfile.TemporaryDirectory() as td:
                build = Path(td)
                d = build / "paced" / "u"
                d.mkdir(parents=True)
                (d / "job.json").write_text(json.dumps({"job_id": "b"}))
                meta = {"run_id": "paced", "units": [{"name": "u", "dir": "u"}], "submits": [{"units": ["u"], "results": [saved]}]}
                (build / "paced" / "run.json").write_text(json.dumps(meta))
                self.assertEqual(ru.launch_state(meta, build / "paced", meta["units"][0])[0], "unknown")
                with mock.patch.object(ru.sim_common, "attach_submitted", side_effect=AssertionError("attached")):
                    with self.assertRaisesRegex(SystemExit, "names job b"):
                        self.run_cli(build, cmd="collect")

    def test_a_replacement_that_never_started_keeps_the_reclaimed_job_unknown(self):
        jobs = iter(("first", "second"))

        def accepted(d, deck, req, *a, before_launch, **kw):
            d.mkdir(parents=True, exist_ok=True)
            ru.sim_common._archive_attempt(d)
            before_launch()
            job = next(jobs)
            (d / "netlist.spice").write_text(deck)
            (d / "request.json").write_text(json.dumps(req))
            (d / "job.json").write_text(json.dumps({"job_id": job}))
            c = req["corners"]
            at = {"process": c["process"][0], "temperature_c": c["temperature_c"][0], "supply_v": {"vset": c["supply_v"]["vset"][0]}}
            code, state = ("batch_job_interrupted", {"state": "interrupted"}) if job == "first" else ("budget_exceeded", {})
            (d / "report.json").write_text(json.dumps({"corners": [Run.placeholder(at, code)],
                                                       "environment": {"remote": {"job_id": job, **state}}}))
            return {"exit": 0, "status": "submitted", "job_id": job}

        def retry(build):
            name = json.loads((build / "paced" / "run.json").read_text())["units"][0]["name"]
            self.run_cli(build, "--stage", "pilot", "--retry", name, submit=accepted)

        rec = self.record_one(accepted, retry)
        [row] = [r for r in rec["comparison"] if r["role"] == "pilot"]
        self.assertEqual(row["status"], "still unresolved")
        [unit] = rec["units"]
        self.assertEqual([e["job_id"] for e in unit["earlier_jobs"]], ["first"])
        for text in (row["reason"], unit["outcome"], rec["gate"]["por_raw"]["outcome"]):
            self.assertIn("earlier fleet job first was reclaimed", text)
            self.assertIn("whether its corner ran is unknown", text)
            self.assertIn("replacement job second", text)

    def test_a_foreign_corner_stages_no_derived_evidence(self):
        staged, analyze = [], ru.rs.analyze_unit

        def spy(u, req, man, run_dir, corners_dir, archived, write, **kw):
            res = analyze(u, req, man, run_dir, corners_dir, archived, write, **kw)
            staged.append((write, [pt["id"] for pt in res["points"]] == [u["id"]]))
            return res

        with mock.patch.object(ru.rs, "analyze_unit", spy):
            self.record_pilot(lambda at: self.placeholder({**at, "process": "tt", "temperature_c": 27}, "budget_exceeded"))
            self.assertNotIn(True, [write for write, _ in staged])
            staged.clear()
            self.record_pilot(lambda at: self.placeholder(at, "budget_exceeded"))
            self.assertIn((True, True), staged)

    def test_a_failed_launch_marker_write_leaves_the_unit_retryable(self):
        run, write, calls = ru.sim_common.subprocess.run, ru.write_meta, []

        def fake_klt(cmd, *a, stderr=None, **kw):
            if cmd[0] != "klt":
                return run(cmd, *a, stderr=stderr, **kw) if stderr is not None else run(cmd, *a, **kw)
            calls.append(cmd)
            return ru.sim_common.subprocess.CompletedProcess(cmd, 1, json.dumps({"error": {"code": "batch_no_capacity"}}))

        def full(path, meta):
            if path.name == ru.LAUNCH_MARK:
                raise OSError(errno.ENOSPC, "No space left on device")
            write(path, meta)

        real = ru.sim_common.submit_prepared
        with tempfile.TemporaryDirectory() as td, mock.patch.object(ru.sim_common.subprocess, "run", fake_klt):
            build = Path(td)
            with mock.patch.object(ru, "write_meta", full):
                self.run_cli(build, "--stage", "pilot", "--at-most", "1", submit=real)
            meta = json.loads((build / "paced" / "run.json").read_text())
            u = meta["units"][0]
            self.assertEqual(calls, [])
            self.assertIsNone(ru.unsettled(meta, build / "paced", u))
            self.run_cli(build, cmd="collect")
            self.run_cli(build, "--stage", "pilot", "--retry", u["name"], submit=real)
            self.assertEqual(len(calls), 1)

    def test_a_reclaim_survives_an_unsuccessful_replacement(self):
        u = {"name": "u", "dir": "u"}
        first = {"unit": "u", "job_id": "a"}
        for second in ({"unit": "u", "error": "OSError()", "klt_invoked": False},
                       {"unit": "u", "job_id": None, "error_envelopes": [{"code": "batch_no_capacity", "message": "full"}]}):
            with tempfile.TemporaryDirectory() as td:
                d = Path(td) / "u"
                (d / "attempt1").mkdir(parents=True)
                (d / "attempt1" / "job.json").write_text(json.dumps({"job_id": "a"}))
                meta = {"submits": Retry.saved(first, second)}
                self.assertIn("restore it first", ru.retry_refusal(meta, Path(td), u))  # no reclaim report yet
                (d / "attempt1" / "report.json").write_text(
                    json.dumps({"corners": [{}], "environment": {"remote": {"state": "interrupted", "job_id": "a"}}}))
                self.assertIsNone(ru.retry_refusal(meta, Path(td), u))
                why = ru.unlaunched_reason(meta, Path(td), u)
                self.assertIn("job a was accepted and reclaimed", why)
                self.assertIn("OSError" if "error" in second else "batch_no_capacity", why)

    def test_a_refused_launch_keeps_its_deck_check(self):
        tag, cid = ru.PILOTS["por_raw"]
        arch = ru.archives(ru.rg.CLASSES)[ru.gc.CLASS_A]
        u = ru.unit_of({"tag": tag, "id": cid, "class": ru.gc.CLASS_A})
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td) / "run"
            d = run_dir / u["dir"]
            d.mkdir(parents=True)
            (d / "netlist.spice").write_text(ru.rs.variant_deck(arch["netlists"][tag], ru.VARIANT))
            (d / "request.json").write_text(json.dumps(
                ru.rs.variant_request(ru.narrowed(arch["requests"][tag], ru.corner_of(MAN, cid)), 600, None)))
            (d / "job.json").write_text(json.dumps({"error": {"code": "batch_no_capacity"}}))
            (d / "report.json").write_text("not this launch's report")
            res = ru.grade_refused(u, MAN, run_dir, None, arch, None)
        self.assertIsNone(res["info"].get("job_id"))
        self.assertTrue(res["info"]["deck_is_archived_with_this_options_line"])
        self.assertEqual(len(res["info"]["netlist_lines_differing"]), 1)

    def test_record_of_refused_launches_keeps_snapshots_and_deck_rows(self):
        def refused(d, deck, req, *a, **kw):
            d.mkdir(parents=True, exist_ok=True)
            (d / "netlist.spice").write_text(deck)
            (d / "request.json").write_text(json.dumps(req))
            (d / "job.json").write_text(json.dumps({"error": {"code": "batch_no_capacity"}}))
            return {"exit": 1, "status": "NO-JSON", "job_id": None, "error_envelopes": [{"code": "batch_no_capacity"}]}

        with tempfile.TemporaryDirectory() as td:
            build, out = Path(td) / "build", Path(td) / "out"
            (out / "records").mkdir(parents=True)
            self.run_cli(build, "--stage", "pilot", submit=refused)
            with mock.patch.object(ru, "HERE", out), mock.patch.object(ru.rg, "deck_drift", return_value={}), \
                    mock.patch.object(ru.sim_common, "refuse_unrecordable"), \
                    mock.patch.object(ru.evidence_store, "stage_dir_for", lambda slug, rid: out / "stage" / rid):
                self.run_cli(build, "--class", "por_raw_inject", cmd="record")
            [path] = (out / "records").glob("*.json")
            rec = json.loads(path.read_text())
            self.assertEqual(rec["class"], "por_raw_inject")
            self.assertEqual({u["deck_is_archived_with_this_options_line"] for u in rec["units"]}, {True})
            snap = out / "netlist-snapshots" / rec["record_id"]
            self.assertEqual(len(list(snap.glob("*.netlist.spice"))), len(rec["units"]))
            self.assertEqual(len(rec["units"]), 2)
            self.assertIn("batch_no_capacity", path.with_suffix(".md").read_text())

    def test_superseding_takes_one_class_and_checks_it(self):
        old = "20261226-103711-4012b8d2-por_raw_inject-unresolved-rerun"
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            (build / "paced").mkdir()
            (build / "paced" / "run.json").write_text(json.dumps({"run_id": "paced", "units": [], "submits": [],
                                                                 "source": {"sha_full": HEAD}}))
            with self.assertRaisesRegex(SystemExit, "give --class"):
                self.run_cli(build, "--supersedes", old, cmd="record")
            with mock.patch.object(ru.rg, "deck_drift", return_value={}), mock.patch.object(ru.sim_common, "refuse_unrecordable"), \
                    mock.patch.object(ru.cr, "load_pin"):
                with self.assertRaisesRegex(SystemExit, "is a record of class"):
                    self.run_cli(build, "--supersedes", old, "--class", "vdd_level", cmd="record")
                source = ru.SOURCES[ru.gc.CLASS_A]  # same class, but the record this re-run is a companion of
                for record, why in ((source, "not an unresolved-rerun"), (old, "not run paced")):
                    with self.assertRaisesRegex(SystemExit, why):
                        self.run_cli(build, "--supersedes", record, "--class", "por_raw_inject", cmd="record")
                with self.assertRaisesRegex(SystemExit, "not an unresolved-rerun"):
                    ru.predecessor(source, HEAD, None, None)

    def graded_pilot(self, said, alters):
        """Grade and stage the POR_RAW pilot with a measured waveform, engine log solver `said` and corner-deck `alters`."""
        tag, cid = ru.PILOTS["por_raw"]
        u = ru.unit_of({"tag": tag, "id": cid, "class": ru.gc.CLASS_A})
        proc, temp, vf = ru.corner_of(MAN, cid)
        r = next(r for r in ru.rg.plan_requests(MAN, ru.gc.CLASS_A) if r["tag"] == tag)
        arch = ru.archives([ru.gc.CLASS_A])[ru.gc.CLASS_A]
        with tempfile.TemporaryDirectory() as td:
            run, out = Path(td) / "run", Path(td) / "corners"
            d = run / u["dir"]
            d.mkdir(parents=True)
            deck = ru.rs.variant_deck(arch["netlists"][tag], ru.VARIANT)
            (d / "netlist.spice").write_text(deck)
            (d / "request.json").write_text(launched_request(tag, cid, 600))
            (d / "ng.log").write_text(f"Using {said} as Direct Linear Solver\n" if said else "done\n")
            (d / "corner.spice").write_text(f".lib /p/sky130.lib.spice {proc}\n.temp {temp:g}\n.include netlist.spice\n"
                                            + "".join(f"{a}\n" for a in alters) + ".end\n")
            with gzip.open(HERE / "A_required_assertion_recovers.wave.json.gz", "rt") as fh:
                wave = json.load(fh)
            (d / "wave.json").write_text(json.dumps(wave))
            art = {"waveform": str(d / "wave.json"), "log": str(d / "ng.log"), "deck": str(d / "corner.spice")}
            corner = {"process": proc, "temperature_c": temp, "supply_v": {"vset": vf}, "status": "pass", "artifacts": art}
            (d / "report.json").write_text(json.dumps({"corners": [corner], "environment": {
                "netlist_sha256": ru.rs.sha256(deck), "remote": {"job_id": "j", "elapsed_seconds": 9}}}))
            res = ru.grade(u, MAN, run, out, arch, True)
            staged = {f.name: f.read_text() if f.suffix == ".log" else "" for f in out.rglob("*") if f.is_file()}
        return res, staged

    def assert_evidence_follows_verdict(self, res, staged, error_class):
        cid = ru.PILOTS["por_raw"][1]
        pt = res["points"][0]
        self.assertEqual(pt["outcome"] == "ERROR", error_class is not None)
        if error_class:
            self.assertFalse(ru.landed_physical(res)[0])
        self.assertIn(f"outcome: {pt['outcome']}", staged[f"{cid}.log"])
        self.assertEqual(f"{cid}.trace.csv.gz" in staged, error_class is None)
        self.assertEqual("stored_trace" in pt, error_class is None)
        self.assertEqual(pt["check"].get("error_class"), error_class)

    def test_only_a_log_that_announces_klu_attributes_a_measurement(self):
        for said, error in (("KLU", None), ("SPARSE 1.3", "solver_attribution"), (None, "solver_attribution")):
            with self.subTest(said=said):
                self.assert_evidence_follows_verdict(*self.graded_pilot(said, ["alter vset=3.3"]), error)

    def test_only_a_corner_deck_that_sets_the_requested_supply_attributes_a_measurement(self):
        for alters in (["alter vset=3.304"], [], ["alter vset=3.3", "alter vset=2.97"], ["alter vset=x"]):
            with self.subTest(alters=alters):
                self.assert_evidence_follows_verdict(*self.graded_pilot("KLU", alters), "deck_attribution")

    def test_a_run_has_one_id_and_every_command_checks_its_published_history(self):
        never = mock.Mock(side_effect=AssertionError("acted"))
        with tempfile.TemporaryDirectory() as td:
            build, out = Path(td) / "build", Path(td) / "out"
            (out / "records").mkdir(parents=True)
            (build / "paced").mkdir(parents=True)
            past = [{"id": "a", "units": []}, {"id": "b", "units": []}]
            was = {"run_id": "paced", "started_utc": "t", "head": HEAD, "submits": past}
            (out / "records" / "r-unresolved-rerun.json").write_text(json.dumps({"run_meta": was}))
            meta = {**was, "submits": past[:1], "units": [], "source": {"sha_full": HEAD}}
            (build / "paced" / "run.json").write_text(json.dumps(meta))
            (build / "alias").symlink_to(build / "paced")
            with mock.patch.object(ru, "HERE", out), mock.patch.object(ru, "BUILD", build), \
                    mock.patch.object(ru.rg, "source_state", return_value={"sha": HEAD[:8], "sha_full": HEAD}), \
                    mock.patch.object(ru.sim_common, "submit_prepared", never), mock.patch.object(ru.sim_common, "attach_submitted", never), \
                    mock.patch.object(ru.sim_common, "refuse_unsubmittable"), mock.patch.object(ru.cr, "resolve_pdk"), \
                    mock.patch.object(ru.evidence_store, "preflight_or_exit"):
                for argv in (["run", "--stage", "pilot"], ["collect"], ["record"]):
                    for spelled, why in (("paced", "does not continue it"), ("paced/", "not the plain name"),
                                         ("./paced", "not the plain name"), ("alias", "not the plain name")):
                        with self.subTest(argv=argv[0], run_id=spelled), self.assertRaisesRegex(SystemExit, why):
                            ru.main([*argv, "--run-id", spelled])

    def test_a_published_run_is_not_resumed_or_superseded_over_a_history_that_does_not_continue_it(self):
        never = mock.Mock(side_effect=AssertionError("submitted"))
        past = [{"id": "a", "units": [], "results": []}, {"id": "b", "units": [], "results": []}]
        was = {"run_id": "paced", "started_utc": "t", "head": HEAD, "submits": past}
        with tempfile.TemporaryDirectory() as td:
            build, out = Path(td) / "build", Path(td) / "out"
            (out / "records").mkdir(parents=True)
            (out / "records" / "r-unresolved-rerun.json").write_text(json.dumps({"run_meta": was}))
            snap = out / "netlist-snapshots" / "r-unresolved-rerun" / "run.json"
            snap.parent.mkdir(parents=True)
            meta = {"run_id": "paced", "started_utc": "t", "head": HEAD, "units": [], "submits": past, "source": {"sha_full": HEAD}}
            snap.write_text(json.dumps(meta))
            with mock.patch.object(ru, "HERE", out):
                with self.assertRaisesRegex(SystemExit, "is missing; restore .*r-unresolved-rerun/run.json"):
                    self.run_cli(build, "--stage", "pilot", submit=never)
                rp = build / "paced" / "run.json"
                for stale in ({**meta, "submits": past[:1]}, {**meta, "started_utc": "later"}):
                    rp.write_text(json.dumps(stale))
                    for argv, cmd in ((("--stage", "pilot"), "run"), ((), "record")):
                        with self.assertRaisesRegex(SystemExit, "does not continue it"):
                            self.run_cli(build, *argv, submit=never, cmd=cmd)
                    self.assertEqual(json.loads(rp.read_text()), stale)
                self.assertIsNone(ru.history_conflict("paced", {**meta, "submits": [*past, {"id": "c", "units": []}]}))
                self.assertIsNone(ru.history_conflict("unused", None))

    def test_a_report_for_another_corner_does_not_open_a_gate(self):
        tag, cid = ru.PILOTS["por_raw"]
        u = ru.unit_of({"tag": tag, "id": cid, "class": ru.gc.CLASS_A})
        for ids in (["tt_27c_3.30v", cid], [cid, cid], ["tt_27c_3.30v"]):
            at = dict(zip(("process", "temperature_c", "supply_v"), ru.corner_of(MAN, cid)))
            res = {"info": {"job_id": "j"}, "points": [{"id": i, "outcome": "PASS", **at} for i in ids]}
            with mock.patch.object(ru.rs, "analyze_unit", return_value=res), mock.patch.object(ru.rg, "plan_requests", return_value=[{"tag": tag}]):
                got = ru.grade(u, MAN, Path("unused"), None, {"requests": {tag: {}}}, False)
            self.assertEqual([p["id"] for p in got["points"]], [cid])
            self.assertEqual(ru.landed_physical(got), (False, "ERROR (corner_attribution)"))

    def test_an_unsubmitted_pilot_keeps_its_group_closed(self):
        got = ru.gate({"units": []}, MAN, Path("unused"), {})
        self.assertEqual({g["proceed"] for g in got.values()}, {False})
        self.assertIn("never submitted", got["cube"]["outcome"])


if __name__ == "__main__":
    unittest.main()
