#!/usr/bin/env python3
"""A corner that ran but produced no usable waveform is graded, not crashed on (issue #675).

Under the re-qualified pin the fleet returned `reltol 2e-4` corners whose raw waveform is
gigabytes and whose JSON waveform is absent.  `load_results()` used to hand `None` to
`load_wave()` -- a `TypeError` outside its except -- so one such corner aborted the whole
record.  It is now a `nonconverged` point that names what klt reported, and the per-point
verdict says "produced no usable waveform" instead of calling it a failure without the
non-physical signature.

Issue #688 closes the two gaps that left (`BoundedWaveformVectorsTest`, `WaveShapeTest`,
`ReusedGradesTest`, `RecordWithReuseTest`): `run --waveform-vectors` bounds the exported
artifact so those corners come back gradable, `wave_shape()` states how a waveform sampled
its run, and `record --reuse` takes the grades of every combo a run did not collect from a
committed record's twin, marked `reused_from` -- never re-read, re-graded or re-stamped.

Stdlib only: no SPICE, no PDK, no fleet, no record written.

Run: python3 -I sim/temp-core-startup-solver/test_ungradable_point.py
"""
from __future__ import annotations

import gzip
import io
import argparse
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_solver_sweep as rss  # noqa: E402

COMBO, POINT = "en-high__reltol2e-4", "tt_27c_3.30v"
PASS = {"status": "pass", "m": {"ptat": 1.4, "ctat": 0.66, "na": 0.66, "nb": 0.66, "isup": 7e-06, "bias_ok": 3.3,
                                "ptat_settled": 1e-10, "ctat_settled": 1e-10}, "fails": []}


def corner(proc, art, status="pass"):
    return {"process": proc, "temperature_c": 27, "supply_v": {"vset": 3.3}, "status": status, "artifacts": art}


class UngradablePointTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        build = Path(tmp.name)
        self.build = build
        self.old_build, rss.BUILD = rss.BUILD, build
        self.addCleanup(setattr, rss, "BUILD", self.old_build)
        d = build / "run" / COMBO
        d.mkdir(parents=True)
        (d / "report.json").write_text(json.dumps({"environment": {"remote": {}}, "corners": [
            corner("tt", {"waveform": None, "raw_bytes": 3175479697}),
            corner("ss", None, status="error"),
            corner("ff", {"waveform": str(d / "missing.json")}),
        ]}))

    def test_a_corner_without_a_waveform_is_graded_not_crashed(self):
        pts = rss.load_results(self.build / "run")[COMBO]["points"]
        self.assertEqual({c: g["status"] for c, g in pts.items() if g["status"] != "missing"},
                         {f"{p}_27c_3.30v": "nonconverged" for p in ("tt", "ss", "ff")})
        self.assertEqual(len(pts), len(rss.grid()))  # every omitted corner of the declared grid is kept, as `missing`
        self.assertIn("no waveform artifact named in the report (klt status pass, raw 3175479697 bytes)", pts[POINT]["reason"])
        self.assertIn("klt status error", pts["ss_27c_3.30v"]["reason"])
        self.assertEqual(rss.graded_point(pts[POINT]), {"status": "nonconverged", "reason": pts[POINT]["reason"]})

    def test_an_omitted_corner_is_ungraded_not_absent(self):
        pts = rss.load_results(self.build / "run")[COMBO]["points"]
        gone = "fs_125c_3.63v"
        self.assertEqual(pts[gone]["status"], "missing")
        self.assertIn("absent from the returned report", pts[gone]["reason"])
        # one omitted corner among otherwise passing ones: 449 of 450-style coverage must not be `complete`
        self.assertEqual(rss.acceptance([], sum(g["status"] not in ("pass", "fail") for g in pts.values())), "partial")

    def test_the_point_verdict_names_the_ungradable_variants(self):
        res = {f"{s}__{v}": {"report": None, "points": {}} for s in rss.SCENARIOS for v in rss.VARIANTS}
        for v in rss.VARIANTS:
            res[f"en-high__{v}"].update(report={"corners": []}, points={POINT: dict(PASS)})
        res[COMBO]["points"][POINT] = {"status": "nonconverged", "reason": "waveform unreadable: no waveform artifact"}
        d = rss.verdict_for_point(POINT, "en-high", res)
        self.assertEqual((d["verdict"], d["n_pass"]), ("MIXED", 4))
        self.assertEqual(d["why"], "produced no usable waveform in reltol2e-4; needs a look")
        res[COMBO]["points"][POINT] = {"status": "fail", "m": {**PASS["m"], "isup": -1e-03}, "fails": ["isup"]}
        d = rss.verdict_for_point(POINT, "en-high", res)
        self.assertEqual((d["verdict"], d["n_pass"]), ("SOLVER-ARTIFACT", 4))


class UngradedVerdictTest(unittest.TestCase):
    """Review of #687: an ungraded corner is never read as a circuit failure."""

    def res(self, point_by_variant):
        out = {f"{sc}__{v}": {"report": {}, "points": {}} for sc in rss.SCENARIOS for v in rss.VARIANTS}
        for v, g in point_by_variant.items():
            out[f"en-high__{v}"]["points"][POINT] = g
        return out

    def test_one_missing_waveform_and_nothing_else_is_not_a_real_failure(self):
        res = self.res({"base": {"status": "nonconverged", "reason": "no waveform"}})
        self.assertEqual(rss.verdict_for_point(POINT, "en-high", res, rss.matrix_context(res))["verdict"], "UNGRADED")

    def test_graded_failure_plus_missing_waveform_is_partial_not_real(self):
        bad = dict(PASS, status="fail", m=dict(PASS["m"], isup=-1e-3), fails=["isup"])
        res = self.res({"base": bad, "ramp1u": {"status": "nonconverged", "reason": "x"}})
        self.assertEqual(rss.verdict_for_point(POINT, "en-high", res, rss.matrix_context(res))["verdict"], "UNGRADED-PARTIAL")

    def test_repeats_hold_graded_failures_only(self):
        res = self.res({"base": {"status": "nonconverged", "reason": "x"}, "ramp1u": {"status": "nonconverged", "reason": "x"}})
        self.assertEqual(rss.repeats_across_combos(res), {})

    def test_a_pass_a_nonphysical_failure_and_a_missing_waveform_is_a_solver_artifact(self):
        bad = dict(PASS, status="fail", m=dict(PASS["m"], isup=-1e-3), fails=["isup"])
        res = self.res({"base": dict(PASS), "ramp1u": bad, "trtol7": {"status": "nonconverged", "reason": "x"}})
        d = rss.verdict_for_point(POINT, "en-high", res, rss.matrix_context(res))
        self.assertEqual(d["verdict"], "SOLVER-ARTIFACT")
        self.assertIn("no usable waveform in trtol7 (ungraded, not counted as a failure)", d["why"])
        self.assertNotIn("without the non-physical signature", d["why"])

    def test_a_physical_failure_beside_a_missing_waveform_names_only_the_graded_variant(self):
        bad = dict(PASS, status="fail", m=dict(PASS["m"], isup=1e-3), fails=["ptat"])
        res = self.res({"base": dict(PASS), "ramp1u": bad, "trtol7": {"status": "nonconverged", "reason": "x"}})
        d = rss.verdict_for_point(POINT, "en-high", res, rss.matrix_context(res))
        self.assertEqual(d["verdict"], "MIXED")
        self.assertIn("fails in ramp1u without the non-physical signature", d["why"])

    def test_matrix_context_keeps_ungraded_corners_out_of_failure_sets_and_repeats(self):
        bad = dict(PASS, status="fail", m=dict(PASS["m"], isup=-1e-3), fails=["isup"])
        res = self.res({"base": bad, "ramp1u": {"status": "nonconverged", "reason": "x"},
                        "trtol7": {"status": "nonconverged", "reason": "x"}})
        sc = rss.matrix_context(res)["en-high"]
        self.assertEqual({v: c for v, c in sc["failing_sets"].items() if c}, {"base": [POINT]})
        self.assertEqual(sc["ungraded_sets"]["ramp1u"], [POINT])
        self.assertEqual(sc["repeats_within_scenario"], {})
        self.assertTrue(sc["all_failures_nonphysical"])


class AcceptanceTest(unittest.TestCase):
    def test_missing_grades_keep_acceptance_partial(self):
        """Review of #687: a returned report with ungraded corners is still an incomplete measurement."""
        self.assertEqual(rss.acceptance([], 13), "partial")
        self.assertEqual(rss.acceptance(["en-delayed__trtol7"], 0), "partial")
        self.assertEqual(rss.acceptance([], 0), "complete")


REUSE = "20261219-205806-3d78c75b"  # the committed 9-of-10 successor whose two gaps issue #688 closes
GAP_COMBOS = ["en-delayed__trtol7", "en-delayed__reltol2e-4"]
PIN = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"  # the open_pdks commit REUSE's runners stamped


def wave_doc(n=25, ptat=1.4, isup=7e-06, extra=()):
    """A passing waveform of `n` samples over 0..tstop (i(bvdd) is signed so that `isup = -i(bvdd)`)."""
    t = [rss.TSTOP * i / (n - 1) for i in range(n)]
    doc = {"variables": [{"name": "time"}, {"name": "v(ptat)"}, {"name": "v(ctat)"}, {"name": "v(xdut.na)"}, {"name": "v(xdut.nb)"},
                         {"name": "i(bvdd)"}, {"name": "v(bias_ok)"}],
           "points": [[x, ptat, 0.66, 0.66, 0.66, -isup, 3.3] for x in t]}
    for name in extra:  # columns a runner that ignored `options.waveform_vectors` would also have exported
        doc["variables"].append({"name": name})
        for row in doc["points"]:
            row.append(0.0)
    return doc


def twin(combo, points, fleet=None):
    """One `summary` entry of a committed record, in the shape `cmd_record` writes it."""
    failing = {c: {"status": "fail", "nonphysical": True, "fails": g["fails"], **{k: g["m"][k] for k in ("ptat", "ctat", "na", "nb", "isup")}}
               for c, g in points.items() if g["status"] == "fail"}
    ungraded = {c: {"status": g["status"], "reason": g["reason"]} for c, g in points.items() if g["status"] not in ("pass", "fail")}
    return {"status": "ran", "n_points": len(points), "n_pass": sum(g["status"] == "pass" for g in points.values()),
            "failing": failing, "ungraded": ungraded,
            "points": {c: rss.graded_point(g) for c, g in sorted(points.items())},
            "fleet": fleet or {"job_id": "klt-sim-old", "runner_klt_version": "0.10.0", "client_klt_version": "0.10.8"},
            "ngspice_engine_version": "47"}


class BoundedWaveformVectorsTest(unittest.TestCase):
    """Issue #688: a corner whose full rawfile is gigabytes is made gradable by bounding what is exported, not what is solved."""

    def test_the_flag_alone_selects_the_default_and_every_graded_signal_stays(self):
        self.assertEqual(rss.DEFAULT_WAVEFORM_VECTORS, rss.TRACE_SIGNALS + rss.WAVE_SIGNALS)
        self.assertEqual(rss.parse_waveform_vectors(""), rss.DEFAULT_WAVEFORM_VECTORS)
        self.assertEqual(rss.parse_waveform_vectors(" V(PTAT), i(BVDD),v(ptat) ," + ",".join(rss.DEFAULT_WAVEFORM_VECTORS)),
                         ["v(ptat)", "i(bvdd)", "v(vdd)", "v(en)", "v(ctat)", "v(xdut.na)", "v(xdut.nb)", "v(bias_ok)"])  # folded, de-duplicated, order kept

    def test_a_list_that_drops_a_graded_signal_or_is_not_a_vector_is_refused(self):
        with self.assertRaises(SystemExit):
            rss.parse_waveform_vectors("v(vdd),v(ptat)")
        with self.assertRaises(SystemExit):
            rss.parse_waveform_vectors(",".join(rss.DEFAULT_WAVEFORM_VECTORS) + ",ptat")

    def test_the_request_carries_the_option_and_nothing_else_changes(self):
        plain, bounded = rss.build_request("batch", capacity_wait_s=600), rss.build_request("batch", capacity_wait_s=600, waveform_vectors=rss.DEFAULT_WAVEFORM_VECTORS)
        self.assertNotIn("waveform_vectors", plain["options"])
        self.assertEqual(bounded["options"].pop("waveform_vectors"), rss.DEFAULT_WAVEFORM_VECTORS)
        self.assertEqual(plain, bounded)

    def test_the_default_request_follows_the_scenario_deck(self):
        # EN-high ties the DUT enable to VDD: no v(en) node exists, and asking for it voids the whole export
        high, delayed = rss.vectors_for("en-high", rss.DEFAULT_WAVEFORM_VECTORS), rss.vectors_for("en-delayed", rss.DEFAULT_WAVEFORM_VECTORS)
        self.assertNotIn("v(en)", high)
        self.assertEqual(delayed, rss.DEFAULT_WAVEFORM_VECTORS)
        self.assertTrue(set(rss.WAVE_SIGNALS) <= set(high))  # every graded signal stays
        self.assertIn("VDD", [ln for ln in rss.build_netlist("en-high", "base").splitlines() if ln.startswith("XDUT")][0].split())
        self.assertNotIn("v(en)", rss.build_request("local", waveform_vectors=high)["options"]["waveform_vectors"])

    def test_a_run_requests_each_scenario_s_own_vectors(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, rss.BUILD = rss.BUILD, Path(tmp)
            self.addCleanup(setattr, rss, "BUILD", old)
            args = mock.Mock(resume=False, run_id=None, dut_snapshot=None, allow_dirty=False, scenario=None,
                             variant=["base"], jobs=1, wait_for_capacity=600, waveform_vectors="", corner=None)
            git = {"sha": "abc1234", "branch": "b", "dirty": False}
            with mock.patch.object(rss.evidence_store, "preflight_or_exit"), mock.patch.object(rss.cr, "git_state", return_value=git), \
                 mock.patch.object(rss.sim_common, "refuse_unsubmittable"), mock.patch.object(rss.sim_common, "klt_version", return_value="x"), \
                 mock.patch.object(rss.sim_common, "submit_prepared", return_value={"exit": 0, "status": "pass"}) as sub:
                rss.cmd_run(args)
            sent = {c.args[3].split(":")[0]: c.args[2]["options"]["waveform_vectors"] for c in sub.call_args_list}
            self.assertNotIn("v(en)", sent["en-high__base"])
            self.assertIn("v(en)", sent["en-delayed__base"])
            self.assertEqual(rss.submitted_waveform_vectors(json.loads((next(rss.BUILD.iterdir()) / "run.json").read_text()))["en-high__base"],
                             sent["en-high__base"])

    def test_a_run_records_the_vectors_per_submitted_combo(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, rss.BUILD = rss.BUILD, Path(tmp)
            self.addCleanup(setattr, rss, "BUILD", old)
            args = mock.Mock(resume=False, run_id=None, dut_snapshot=None, allow_dirty=False, scenario=["en-delayed"],
                             variant=["trtol7", "reltol2e-4"], jobs=1, wait_for_capacity=600, waveform_vectors="", corner=None)
            git = {"sha": "abc1234", "branch": "b", "dirty": False}
            with mock.patch.object(rss.evidence_store, "preflight_or_exit"), mock.patch.object(rss.cr, "git_state", return_value=git), \
                 mock.patch.object(rss.sim_common, "refuse_unsubmittable"), mock.patch.object(rss.sim_common, "klt_version", return_value="x"), \
                 mock.patch.object(rss.sim_common, "submit_prepared", return_value={"exit": 0, "status": "pass"}) as sub:
                self.assertEqual(rss.cmd_run(args), 0)
            run_dir = next(rss.BUILD.iterdir())
            meta = json.loads((run_dir / "run.json").read_text())
            self.assertEqual(rss.submitted_waveform_vectors(meta), {c: rss.DEFAULT_WAVEFORM_VECTORS for c in GAP_COMBOS})
            for call in sub.call_args_list:
                self.assertEqual(call.args[2]["options"]["waveform_vectors"], rss.DEFAULT_WAVEFORM_VECTORS)
            # a resumed invocation that skips a combo (usable report) claims nothing for it
            meta["resumes"] = [{"started_utc": "2026-12-20T07:00:00Z", "git": meta["git"], "klt_client": "klt 0.10.8", "submit_results": [{"combo": "en-delayed__trtol7", "skipped": "usable report exists"},
                                                    {"combo": "en-delayed__reltol2e-4", "exit": 0, "waveform_vectors": ["v(vdd)", *rss.WAVE_SIGNALS]}]}]
            self.assertEqual(rss.submitted_waveform_vectors(meta)["en-delayed__trtol7"], rss.DEFAULT_WAVEFORM_VECTORS)
            self.assertEqual(rss.submitted_waveform_vectors(meta)["en-delayed__reltol2e-4"], ["v(vdd)", *rss.WAVE_SIGNALS])


TARGET = "ff_-40c_2.97v"  # the one en-delayed__trtol7 corner the engine could not integrate in PR #713


class TargetedCornerRunTest(unittest.TestCase):
    """Issue #688: the one corner a 45-point combo could not integrate is re-run on the fleet alone."""

    def test_corners_are_parsed_and_a_corner_off_the_grid_is_refused(self):
        self.assertIsNone(rss.parse_corners(None))
        self.assertEqual(rss.parse_corners(["ff_-40c_2.97v", "tt_27c_3.30v", "ff_-40c_2.97v"]), [("ff", -40, 2.97), ("tt", 27, 3.3)])
        for bad in (["ff_-41c_2.97v"], ["xx_-40c_2.97v"], ["ff_-40c_3.0v"], ["ff_-40c_2.97v", "nonsense"], ["ff_-40c_2.97v", ""],
                    ["ff_-400_2.975"], ["ff_-40_2.97v"], ["ff_-40c_2.97"], ["ff_-40cc_2.97v"], ["ff_-40c_2.97vv"]):
            with self.assertRaises(SystemExit):
                rss.parse_corners(bad)

    def test_the_request_declares_the_listed_corners_and_nothing_else_changes(self):
        req = rss.build_request("batch", corners=(["ff"], [-40], [2.97]), capacity_wait_s=600)
        self.assertEqual(req["corners"], {"process": ["ff"], "supply_v": {"vset": [2.97]}, "temperature_c": [-40]})
        self.assertEqual(req["analysis"], rss.build_request("batch")["analysis"])
        self.assertEqual(req["measurements"], rss.build_request("batch")["measurements"])
        self.assertEqual(rss.build_request("batch")["corners"], {"process": rss.PROCS, "supply_v": {"vset": rss.SUPPLIES}, "temperature_c": rss.TEMPS})
        self.assertEqual(rss.corner_axes([("ff", -40, 2.97), ("tt", 27, 3.3), ("ff", 27, 2.97)]), (["ff", "tt"], [-40, 27], [2.97, 3.3]))
        two = rss.build_request("batch", corners=rss.corner_axes([("ff", -40, 2.97), ("tt", 27, 3.3)]))["corners"]
        self.assertEqual(two, {"process": ["ff", "tt"], "supply_v": {"vset": [2.97, 3.3]}, "temperature_c": [-40, 27]})

    def test_a_targeted_run_submits_the_listed_corners_only_and_records_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, rss.BUILD = rss.BUILD, Path(tmp)
            self.addCleanup(setattr, rss, "BUILD", old)
            args = mock.Mock(resume=False, run_id="corner-run", dut_snapshot="20261010-200708-47b96e5", allow_dirty=False, scenario=["en-delayed"],
                             variant=["trtol7"], jobs=1, wait_for_capacity=600, waveform_vectors="", corner=[TARGET])
            git = {"sha": "abc1234", "branch": "b", "dirty": False}
            staged = {}

            def fake_submit(d, netlist, req, msg, name):  # what submit_prepared writes ahead of the klt run
                d.mkdir(parents=True, exist_ok=True)
                (d / "netlist.spice").write_text(netlist)
                (d / "request.json").write_text(json.dumps(req))
                staged[name] = (netlist, req, msg)
                return {"exit": 0, "status": "pass"}
            with mock.patch.object(rss.evidence_store, "preflight_or_exit"), mock.patch.object(rss.cr, "git_state", return_value=git), \
                 mock.patch.object(rss.sim_common, "refuse_unsubmittable"), mock.patch.object(rss.sim_common, "klt_version", return_value="x"), \
                 mock.patch.object(rss.sim_common, "submit_prepared", side_effect=fake_submit) as sub:
                self.assertEqual(rss.cmd_run(args), 0)
            self.assertEqual(sub.call_count, 1)
            self.assertEqual(sub.call_args.args[0], rss.BUILD / "corner-run" / "en-delayed__trtol7")
            netlist, req, msg = staged["en-delayed__trtol7"]
            self.assertEqual(req["corners"], {"process": ["ff"], "supply_v": {"vset": [2.97]}, "temperature_c": [-40]})
            self.assertEqual(msg, "en-delayed__trtol7: 1 point -> batch fleet")
            self.assertIn(".options wnflag=1 method=gear trtol=7", netlist)  # the committed trtol7 deck, unchanged
            self.assertEqual(netlist, rss.build_netlist("en-delayed", "trtol7", rss.dut_from_snapshot("20261010-200708-47b96e5")))
            d = rss.BUILD / "corner-run" / "en-delayed__trtol7"
            self.assertEqual(json.loads((d / "request.json").read_text()), req)
            meta = json.loads((rss.BUILD / "corner-run" / "run.json").read_text())
            self.assertEqual(meta["corners"], [TARGET])
            self.assertEqual(meta["submit_results"], [{"combo": "en-delayed__trtol7", "exit": 0, "status": "pass",
                                                       "waveform_vectors": rss.DEFAULT_WAVEFORM_VECTORS, "corners": [TARGET]}])
            self.assertEqual(rss.requested_corners(rss.BUILD / "corner-run", "en-delayed__trtol7"), {TARGET})

    def _resume(self, tmp, corner, report=False, saved=(["ff"], [-40], [2.97])):
        old, rss.BUILD = rss.BUILD, Path(tmp)
        self.addCleanup(setattr, rss, "BUILD", old)
        d = rss.BUILD / "corner-run" / "en-delayed__trtol7"
        d.mkdir(parents=True)
        (rss.BUILD / "corner-run" / "run.json").write_text(json.dumps({"run_id": "corner-run", "dut": None, "combos": [], "corners": [TARGET]}))
        (d / "request.json").write_text(json.dumps(rss.build_request("batch", corners=saved)))
        if report:
            (d / "report.json").write_text(json.dumps({"environment": {}, "corners": [{"status": "pass"}]}))
        args = mock.Mock(resume=True, run_id="corner-run", dut_snapshot=None, allow_dirty=False, scenario=["en-delayed"], variant=["trtol7"],
                         jobs=1, wait_for_capacity=600, waveform_vectors="", corner=corner)
        git = {"sha": "abc1234", "branch": "b", "dirty": False}
        return args, git

    def test_a_resume_without_a_selection_resubmits_the_saved_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            args, git = self._resume(tmp, None)
            with mock.patch.object(rss.evidence_store, "preflight_or_exit"), mock.patch.object(rss.cr, "git_state", return_value=git), \
                 mock.patch.object(rss.sim_common, "refuse_unsubmittable"), mock.patch.object(rss.sim_common, "klt_version", return_value="x"), \
                 mock.patch.object(rss.sim_common, "submit_prepared", return_value={"exit": 0, "status": "pass"}) as sub:
                self.assertEqual(rss.cmd_run(args), 0)
            self.assertEqual(sub.call_args.args[2]["corners"], {"process": ["ff"], "supply_v": {"vset": [2.97]}, "temperature_c": [-40]})
            self.assertEqual(sub.call_args.args[3], "en-delayed__trtol7: 1 point -> batch fleet")

    def _interrupted(self, tmp, earlier):
        """A targeted run interrupted after its first combo (en-delayed__trtol7, request written) and before its second (base)."""
        args, git = self._resume(tmp, None)
        meta = json.loads((rss.BUILD / "corner-run" / "run.json").read_text())
        meta["combos"] = [["en-delayed", "trtol7"], ["en-delayed", "base"]]
        meta["resumes"] = earlier
        (rss.BUILD / "corner-run" / "run.json").write_text(json.dumps(meta))
        args.variant = ["trtol7", "base"]
        return args, git

    def _run_resume(self, args, git):
        with mock.patch.object(rss.evidence_store, "preflight_or_exit"), mock.patch.object(rss.cr, "git_state", return_value=git), \
             mock.patch.object(rss.sim_common, "refuse_unsubmittable"), mock.patch.object(rss.sim_common, "klt_version", return_value="x"), \
             mock.patch.object(rss.sim_common, "submit_prepared", return_value={"exit": 0, "status": "pass"}) as sub:
            rss.cmd_run(args)
        return sub

    def test_a_resume_between_combos_keeps_the_run_s_selection_for_the_combo_never_reached(self):
        with tempfile.TemporaryDirectory() as tmp:
            args, git = self._interrupted(tmp, [])
            (rss.BUILD / "corner-run" / "en-delayed__trtol7" / "report.json").write_text(json.dumps({"environment": {}, "corners": [{"status": "pass"}]}))
            sub = self._run_resume(args, git)
            self.assertEqual(sub.call_count, 1)  # trtol7 keeps its usable report
            self.assertEqual(sub.call_args.args[2]["corners"], {"process": ["ff"], "supply_v": {"vset": [2.97]}, "temperature_c": [-40]})
            self.assertEqual(sub.call_args.args[3], "en-delayed__base: 1 point -> batch fleet")
            # a further resume reads the same selection from the one that inherited it
            meta = json.loads((rss.BUILD / "corner-run" / "run.json").read_text())
            self.assertEqual(meta["resumes"][-1]["inherited_corners"], {"en-delayed__base": [TARGET]})

    def test_a_resume_with_conflicting_earlier_selections_refuses_before_submitting(self):
        with tempfile.TemporaryDirectory() as tmp:
            earlier = [{"combos": [["en-delayed", "base"]], "corners": ["tt_27c_3.30v"]}]
            args, git = self._interrupted(tmp, earlier)
            (rss.BUILD / "corner-run" / "en-delayed__trtol7" / "report.json").write_text(json.dumps({"environment": {}, "corners": [{"status": "pass"}]}))
            before = (rss.BUILD / "corner-run" / "run.json").read_text()
            with mock.patch.object(rss.sim_common, "submit_prepared") as sub:
                with self.assertRaises(SystemExit) as cm:
                    self._run_resume(args, git)
            self.assertIn("en-delayed__base", str(cm.exception))
            sub.assert_not_called()
            self.assertEqual((rss.BUILD / "corner-run" / "run.json").read_text(), before)

    def test_a_resume_naming_another_corner_than_a_kept_report_refuses_and_submits_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            args, git = self._resume(tmp, ["tt_27c_3.30v"], report=True)
            before = (rss.BUILD / "corner-run" / "run.json").read_text()
            with mock.patch.object(rss.evidence_store, "preflight_or_exit"), mock.patch.object(rss.cr, "git_state", return_value=git), \
                 mock.patch.object(rss.sim_common, "refuse_unsubmittable"), mock.patch.object(rss.sim_common, "klt_version", return_value="x"), \
                 mock.patch.object(rss.sim_common, "submit_prepared") as sub:
                with self.assertRaises(SystemExit) as cm:
                    rss.cmd_run(args)
            self.assertIn("en-delayed__trtol7", str(cm.exception))
            sub.assert_not_called()
            self.assertEqual((rss.BUILD / "corner-run" / "run.json").read_text(), before)  # no successful resume is recorded

    def test_without_a_selection_the_run_still_declares_the_whole_grid(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, rss.BUILD = rss.BUILD, Path(tmp)
            self.addCleanup(setattr, rss, "BUILD", old)
            args = mock.Mock(resume=False, run_id="grid-run", dut_snapshot=None, allow_dirty=False, scenario=None, variant=["base"], jobs=1,
                             wait_for_capacity=600, waveform_vectors="", corner=None)
            with mock.patch.object(rss.evidence_store, "preflight_or_exit"), mock.patch.object(rss.cr, "git_state", return_value={"sha": "abc1234", "branch": "b", "dirty": False}), \
                 mock.patch.object(rss.sim_common, "refuse_unsubmittable"), mock.patch.object(rss.sim_common, "klt_version", return_value="x"), \
                 mock.patch.object(rss.sim_common, "submit_prepared", return_value={"exit": 0, "status": "pass"}) as sub:
                self.assertEqual(rss.cmd_run(args), 0)
            self.assertEqual(sub.call_args_list[0].args[2]["corners"]["process"], rss.PROCS)
            self.assertEqual(sub.call_args_list[0].args[2]["corners"]["temperature_c"], rss.TEMPS)
            self.assertTrue(all(c.args[2]["corners"] == sub.call_args_list[0].args[2]["corners"] for c in sub.call_args_list))
            self.assertEqual(sub.call_args_list[0].args[3], "en-high__base: 45 points -> batch fleet")
            meta = json.loads((rss.BUILD / "grid-run" / "run.json").read_text())
            self.assertIsNone(meta["corners"])
            self.assertNotIn("corners", meta["submit_results"][0])
            self.assertIsNone(rss.parse_corners(None))

    def test_an_unreadable_or_absent_request_declares_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "a").mkdir()
            self.assertIsNone(rss.requested_corners(run, "a"))  # no request.json: the whole grid is what was asked for
            (run / "b").mkdir()
            (run / "b" / "request.json").write_text("{not json")
            self.assertIsNone(rss.requested_corners(run, "b"))
            (run / "b" / "request.json").write_text(json.dumps({"corners": {"process": ["ff"]}}))
            self.assertIsNone(rss.requested_corners(run, "b"))


class EarlyEndingWaveformTest(unittest.TestCase):
    """The retry of the one corner PR #713 could not grade: a waveform that stops before tstop stays ungraded, and keeps how it stopped."""

    def test_an_early_ending_waveform_is_ungraded_and_keeps_its_end_and_the_engine_diagnostic(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            d = build / "run" / "en-delayed__trtol7"
            d.mkdir(parents=True)
            doc = wave_doc(n=25)
            doc["points"] = [[r[0] * 0.55946, *r[1:]] for r in doc["points"]]
            w = d / f"{TARGET}.json"
            rss.sim_common.write_wave_fixture(w, doc)
            graded = d / "tt_27c_3.30v.json"
            rss.sim_common.write_wave_fixture(graded, wave_doc())
            (d / "report.json").write_text(json.dumps({"environment": {"remote": {}}, "corners": [
                {"process": "ff", "temperature_c": -40, "supply_v": {"vset": 2.97}, "status": "error", "diagnostics": ABORT,
                 "artifacts": {"waveform": str(w), "raw_bytes": 94186249, "log": None, "deck": None}},
                {"process": "tt", "temperature_c": 27, "supply_v": {"vset": 3.3}, "status": "pass", "diagnostics": ABORT,
                 "artifacts": {"waveform": str(graded), "raw_bytes": 1, "log": None, "deck": None}}]}))
            pts = rss.load_results(build / "run")["en-delayed__trtol7"]["points"]
            g = pts[TARGET]
            self.assertEqual(g["status"], "nonconverged")
            self.assertEqual(g["reason"], "ended at 0.005595s < tstop; engine diagnostic: timestep_too_small at 0.0055946 s, timestep 1.25e-17 s, "
                             "node ben#branch; measurement; analysis_aborted")
            self.assertEqual(g["klt_status"], "error")
            self.assertEqual(g["end"]["n_rows"], 25)
            self.assertAlmostEqual(g["end"]["t_end"], 0.0055946, places=15)
            self.assertAlmostEqual(g["end"]["min_dt"], 0.0055946 / 24, places=12)
            self.assertEqual(g["end"]["last"], {"ptat": 1.4, "ctat": 0.66, "na": 0.66, "nb": 0.66, "isup": 7e-06, "bias_ok": 3.3})
            self.assertEqual(pts["tt_27c_3.30v"]["status"], "pass")  # a graded corner is graded: klt's diagnostics do not touch it
            self.assertNotIn("end", pts["tt_27c_3.30v"])
            self.assertNotIn("engine diagnostic", rss.graded_point(pts["tt_27c_3.30v"]).get("reason", ""))


class WaveShapeTest(unittest.TestCase):
    def test_a_flat_run_and_a_chattering_run_read_differently(self):
        flat = wave_doc(200)
        flat["points"] = [[i * 5e-5, 1.4, 0.66, 0.66, 0.66, -7e-06, 3.3] for i in range(200)]  # 10 ms at 50 us
        s = rss.wave_shape(rss.sim_common.load_wave(_wave_file(flat)), "reltol2e-4")
        self.assertEqual(s["n_rows"], 200)
        self.assertAlmostEqual(s["min_dt"], 5e-5)
        self.assertTrue(0 < s["min_dt_at"] <= rss.TSTOP)
        self.assertEqual(s["rows_by_phase"], {"ramp": 3, "en_low": 4, "en_release": 1, "settled": 192})  # every row in exactly one phase
        self.assertEqual({k: v["reversals_after_en_release"] for k, v in s["loop_nodes_after_en_release"].items()}, {"ptat": 0, "na": 0, "nb": 0})
        self.assertEqual(s["isup_after_en_release"], {"min": 7e-06, "max": 7e-06, "fraction_nonpositive": 0.0})
        nonphysical = wave_doc(50, isup=-2e-3)
        s = rss.wave_shape(rss.sim_common.load_wave(_wave_file(nonphysical)), "reltol2e-4")
        self.assertEqual(s["isup_after_en_release"]["fraction_nonpositive"], 1.0)
        chat = wave_doc(400)
        chat["points"] = [[i * 2.5e-5, 1.4 + (0.01 if (i > 30 and i % 2) else 0.0), 0.66, 0.66, 0.66, -7e-06, 3.3] for i in range(400)]
        s = rss.wave_shape(rss.sim_common.load_wave(_wave_file(chat)), "reltol2e-4")
        self.assertGreater(s["loop_nodes_after_en_release"]["ptat"]["reversals_after_en_release"], 300)
        self.assertAlmostEqual(s["loop_nodes_after_en_release"]["ptat"]["span_after_en_release"], 0.01)

    def test_the_grade_keeps_its_quantities_and_adds_the_earlier_sample_and_the_shape(self):
        g = rss.grade_wave(rss.sim_common.load_wave(_wave_file(wave_doc())), "en-delayed", "base")
        self.assertEqual((g["status"], set(g["m"])), ("pass", set(rss.WINDOWS)))
        self.assertEqual(g["one_ms_earlier"], {"ptat": 1.4, "ctat": 0.66, "na": 0.66, "nb": 0.66, "isup": 7e-06, "bias_ok": 3.3})
        self.assertEqual(g["shape"]["n_rows"], 25)

    def test_a_bounded_combo_that_was_not_collected_stages_no_trace_and_no_sampling(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            uncollected = {"report": None, "points": {}, "refusal": {"code": "batch_job_interrupted"}}
            rss.store_traces(Path(tmp), "en-delayed__trtol7", uncollected, list(rss.DEFAULT_WAVEFORM_VECTORS), Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])
            self.assertEqual(rss.sampling_block("en-delayed__trtol7", uncollected, list(rss.DEFAULT_WAVEFORM_VECTORS)), {})


def _wave_file(doc):
    f = Path(tempfile.mkdtemp()) / "w.json"
    rss.sim_common.write_wave_fixture(f, doc)
    return f


class ReusedGradesTest(unittest.TestCase):
    """Issue #688: the eight combos a gap-closing run did not collect come from the committed record, marked as such."""

    POINTS = {"tt_27c_3.30v": {"status": "pass", "m": {k: 1.5 for k in rss.WINDOWS}, "fails": []},
              "ss_27c_3.30v": {"status": "fail", "m": {**{k: 1.5 for k in rss.WINDOWS}, "isup": -1e-3}, "fails": ["isup"]},
              "ff_27c_3.30v": {"status": "nonconverged", "reason": "no waveform artifact"}}
    DOC = {"windows": rss.WINDOWS, "variants": {k: {"options": v[0], "tramp_s": v[1]} for k, v in rss.VARIANTS.items()},
           "dut": {"snapshot": "20261010-200708-47b96e5"}, "pdk": {"fleet_pdk": "open_pdks " + "a" * 40, "fleet_pdk_jobs": 9, "fleet_pdk_reporting": 9, "fleet_matches_pin": "match"},
           "summary": {"en-delayed__base": twin("en-delayed__base", POINTS), "en-delayed__trtol7": {"status": "NOT-RUN", "refusal": {}}},
           "links": {"artifact_manifest": "manifests/artifacts/old.manifest.json"}}

    def test_every_grade_crosses_at_its_recorded_precision_and_names_its_source(self):
        ent = rss.reused_entry(self.DOC, REUSE, "en-delayed", "base")
        self.assertEqual(ent["reused_from"], REUSE)
        self.assertEqual(ent["report"]["environment"]["remote"]["job_id"], "klt-sim-old")
        self.assertEqual({c: g["status"] for c, g in ent["points"].items()},
                         {"tt_27c_3.30v": "pass", "ss_27c_3.30v": "fail", "ff_27c_3.30v": "nonconverged"})
        for c, g in ent["points"].items():
            self.assertEqual(g["reused_from"], REUSE)
            if "m" in g:
                self.assertEqual(g["m"], self.POINTS[c]["m"])  # repr -> float round-trips exactly
        self.assertEqual(ent["points"]["ss_27c_3.30v"]["fails"], ["isup"])
        self.assertEqual(ent["points"]["ff_27c_3.30v"]["reason"], "no waveform artifact")
        self.assertIsNone(rss.reused_entry(self.DOC, REUSE, "en-delayed", "trtol7"))  # NOT-RUN is not evidence

    def test_a_combo_the_run_did_not_collect_comes_from_the_record_and_nothing_else_does(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            d = build / "run" / "en-delayed__reltol2e-4"
            d.mkdir(parents=True)
            (d / "report.json").write_text(json.dumps({"environment": {"remote": {}}, "corners": []}))
            res = rss.load_results(build / "run", {"record": REUSE, "doc": self.DOC})
            self.assertEqual(res["en-delayed__base"]["reused_from"], REUSE)
            self.assertEqual(res["en-delayed__base"]["points"]["tt_27c_3.30v"]["status"], "pass")
            self.assertEqual(res["en-delayed__reltol2e-4"]["points"]["tt_27c_3.30v"]["status"], "missing")  # the run's own (empty) report wins
            self.assertNotIn("reused_from", res["en-delayed__reltol2e-4"])
            self.assertEqual(res["en-delayed__trtol7"]["report"], None)  # neither the run nor the record ran it
            self.assertEqual(res["en-high__base"]["report"], None)
            self.assertEqual(rss.load_results(build / "run")["en-delayed__base"]["report"], None)  # no --reuse: as before

    def test_the_reused_jobs_are_not_counted_as_this_record_s_fleet_pdk_evidence(self):
        own = {"report": {"environment": {"remote": {"worker_environment": {"pdk": {"stamp_text": "open_pdks " + "a" * 40}}}}}}
        reused = rss.reused_entry(self.DOC, REUSE, "en-delayed", "base")
        fleet = {"runner_klt_version": "0.10.0", "client_klt_version": "0.10.0"}
        summary = {c: {"status": "ran", "fleet": dict(fleet), "ngspice_engine_version": "47"} for c in ("en-delayed__reltol2e-4", "en-delayed__base")}
        prov = rss.observed_provenance(summary, {"en-delayed__reltol2e-4": own, "en-delayed__base": reused},
                                       {"open_pdks_commit": "a" * 40, "ngspice_lib": "x"})
        self.assertEqual((prov["fleet_pdk_jobs"], prov["fleet_pdk_reporting"], prov["fleet_matches_pin"]), (1, 1, "match"))

    def test_reuse_refuses_a_record_that_is_not_like_for_like(self):
        import copy
        with tempfile.TemporaryDirectory() as tmp:
            old, rss.SIM_DIR = rss.SIM_DIR, Path(tmp)
            self.addCleanup(setattr, rss, "SIM_DIR", old)
            (rss.SIM_DIR / rss.SLUG / "records").mkdir(parents=True)
            def put(doc, rid="r"):
                (rss.SIM_DIR / rss.SLUG / "records" / f"{rid}.json").write_text(json.dumps(doc))
                return rss.load_reuse(rid, {"snapshot": "20261010-200708-47b96e5"})
            self.assertEqual(put(self.DOC)["record"], "r")
            for path, val in (("windows", {}), ("variants", {}), ("dut", {"snapshot": "other"})):
                doc = copy.deepcopy(self.DOC)
                doc[path] = val
                with self.assertRaises(SystemExit):
                    put(doc)

    def test_the_reused_deck_is_the_one_that_ran_and_a_live_difference_refuses(self):
        reuse = {"record": REUSE}
        ran = rss.build_netlist("en-delayed", "base", rss.dut_from_snapshot("20261010-200708-47b96e5"))
        got, same = rss.reused_deck(reuse, "en-delayed__base", ran)
        self.assertEqual((got, same), (ran, True))
        commented = ran.replace("* Same circuit", "* A changed comment\n* Same circuit", 1)
        got, same = rss.reused_deck(reuse, "en-delayed__base", commented)
        self.assertEqual((got, same), (ran, False))
        with self.assertRaises(SystemExit):
            rss.reused_deck(reuse, "en-delayed__base", ran.replace(".param tramp=0.0001", ".param tramp=0.0002"))
        with mock.patch.object(rss, "SIM_DIR", Path(tempfile.mkdtemp())):
            with self.assertRaises(FileNotFoundError):  # no committed deck for that combo: nothing is invented
                rss.reused_deck(reuse, "en-delayed__base", ran)

    def test_reuse_refuses_a_source_on_another_pdk_pin_or_without_per_point_grades(self):
        import copy
        with tempfile.TemporaryDirectory() as tmp:
            old, rss.SIM_DIR = rss.SIM_DIR, Path(tmp)
            self.addCleanup(setattr, rss, "SIM_DIR", old)
            (rss.SIM_DIR / rss.SLUG / "records").mkdir(parents=True)
            def put(doc, pin):
                (rss.SIM_DIR / rss.SLUG / "records" / "r.json").write_text(json.dumps(doc))
                return rss.load_reuse("r", {"snapshot": "20261010-200708-47b96e5"}, pin)
            pin = {"open_pdks_commit": "a" * 40}
            self.assertEqual(put(self.DOC, pin)["record"], "r")
            with self.assertRaisesRegex(SystemExit, "runner PDK"):
                put(self.DOC, {"open_pdks_commit": "b" * 40})  # same-record verdict `match` is relative to its own pin only
            nopdk = copy.deepcopy(self.DOC)
            nopdk["pdk"] = {}
            with self.assertRaisesRegex(SystemExit, "runner PDK"):
                put(nopdk, pin)
            # the aggregate verdict covers only the jobs that stamped: one stamp among nine jobs is no single-pin evidence
            partial = copy.deepcopy(self.DOC)
            partial["pdk"]["fleet_pdk_reporting"] = 1
            with self.assertRaisesRegex(SystemExit, r"only 1 of 9 fleet jobs of r reported"):
                put(partial, pin)
            unstated = copy.deepcopy(self.DOC)
            del unstated["pdk"]["fleet_pdk_reporting"]  # a record that never stated its coverage cannot show it was complete
            with self.assertRaisesRegex(SystemExit, "reported a runner PDK stamp"):
                put(unstated, pin)
            oldschema = copy.deepcopy(self.DOC)
            del oldschema["summary"]["en-delayed__base"]["points"]
            with self.assertRaisesRegex(SystemExit, r"r is not a reusable source.*en-delayed__base.*points"):
                put(oldschema, pin)

    def test_a_reused_row_carries_its_source_marker_in_the_summary(self):
        g = rss.reused_entry(self.DOC, REUSE, "en-delayed", "base")["points"]["tt_27c_3.30v"]
        self.assertEqual(rss.graded_point(g)["reused_from"], REUSE)
        self.assertEqual(rss.graded_point(g)["status"], "pass")
        self.assertNotIn("reused_from", rss.graded_point(PASS))
        nc = rss.reused_entry(self.DOC, REUSE, "en-delayed", "base")["points"]["ff_27c_3.30v"]
        self.assertEqual(rss.graded_point(nc)["reused_from"], REUSE)

    def test_a_reused_grade_supplies_no_sampling_block(self):
        ent = rss.reused_entry(self.DOC, REUSE, "en-delayed", "base")
        self.assertEqual(rss.sampling_block("en-delayed__base", ent, ["v(ptat)"]), {})

    def test_submitted_vectors_follow_the_latest_real_submission_only(self):
        vec = ["v(ptat)", "v(ctat)"]
        failed = {"combo": "c", "waveform_vectors": vec}
        retry = {"combo": "c", "waveform_vectors": []}
        skipped = {"combo": "c", "skipped": "already collected"}
        self.assertEqual(rss.submitted_waveform_vectors({"submit_results": [failed], "resumes": [{"submit_results": [retry]}]}), {})
        self.assertEqual(rss.submitted_waveform_vectors({"submit_results": [failed], "resumes": [{"submit_results": [skipped]}]}), {"c": vec})
        self.assertEqual(rss.submitted_waveform_vectors({"submit_results": [retry], "resumes": [{"submit_results": [failed]}]}), {"c": vec})


class StoreTracesTest(unittest.TestCase):
    def test_a_thinned_trace_keeps_the_final_row_once_within_the_cap(self):
        for n in (rss.TRACE_MAX_ROWS + 1, 199_999, 200_000, 1_000_003):
            rows = [(float(i),) for i in range(n)]
            with tempfile.TemporaryDirectory() as tmp:
                w = Path(tmp) / "w.json"
                w.write_text("{}")
                ent = {"report": {"corners": [{"process": "tt", "temperature_c": 27, "supply_v": {"vset": 3.3}, "artifacts": {"waveform": str(w)}}]},
                       "points": {"tt_27c_3.30v": PASS}}
                got = {}
                with mock.patch.object(rss.sim_common, "load_wave", return_value={"time": [0], "v(ptat)": [0]}), \
                     mock.patch.object(rss.sim_common, "decimate", return_value=rows), \
                     mock.patch.object(rss.sim_common, "write_gz_rows", side_effect=lambda path, hdr, r, **kw: got.setdefault("rows", r)):
                    rss.store_traces(Path(tmp), "c", ent, ["v(ptat)"], Path(tmp))
            out = got["rows"]
            self.assertLessEqual(len(out), rss.TRACE_MAX_ROWS, n)
            self.assertEqual((out[0], out[-1]), (rows[0], rows[-1]), n)
            self.assertEqual(len({r[0] for r in out}), len(out), n)  # no timestamp twice


class InterruptedRunAndTracePrecisionTest(unittest.TestCase):
    def test_a_combo_that_finished_before_an_interruption_keeps_its_bounded_claim(self):
        vec = ["v(vdd)", *rss.WAVE_SIGNALS]
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            for combo, v in (("c1", vec), ("c2", None)):
                (run_dir / combo).mkdir()
                opts = {"waveform_vectors": v} if v else {}
                (run_dir / combo / "request.json").write_text(json.dumps({"options": opts}))
            (run_dir / "c3").mkdir()  # no request.json: nothing claimed
            meta = {"combos": []}  # submit_results never saved: the run was interrupted
            self.assertEqual(rss.submitted_waveform_vectors(meta), {})
            self.assertEqual(rss.submitted_waveform_vectors(meta, run_dir), {"c1": vec})
            # a later real unbounded submission (its request.json) replaces an earlier saved bounded claim
            meta = {"submit_results": [{"combo": "c2", "exit": 0, "waveform_vectors": vec}]}
            self.assertEqual(rss.submitted_waveform_vectors(meta, run_dir), {"c1": vec})

    def test_trace_times_a_nanosecond_apart_survive_serialization(self):
        import gzip
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "t.csv.gz"
            rss.sim_common.write_gz_rows(p, "time,v", [(0.009100000, 1.40), (0.009100001, 1.42)], time_fmt=".12g")
            lines = gzip.open(p, "rt").read().split("\n")
            self.assertEqual(lines[1:3], ["0.0091,1.4", "0.009100001,1.42"])
            rss.sim_common.write_gz_rows(p, "time,v", [(0.009100001, 1.42)])  # default unchanged for other callers
            self.assertEqual(gzip.open(p, "rt").read().split("\n")[1], "0.0091,1.42")


OBSERVED = [n for n in rss.DEFAULT_WAVEFORM_VECTORS if n in rss.WAVE_SIGNALS]  # what the fixture waveform carries


class RecordWithReuseTest(unittest.TestCase):
    """`record --reuse` end to end on a tree of committed evidence: two collected combos, eight reused, ten accounted for."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        real = rss.REPO_ROOT
        root = Path(tmp.name)
        self.exp = root / "sim" / rss.SLUG
        self.exp.mkdir(parents=True)
        for sub in ("records", "netlist-snapshots"):
            shutil.copytree(real / "sim" / rss.SLUG / sub, self.exp / sub)
        for rel in ("design", "sim/temp-core-startup", "sim/temp-core-startup-en-delayed"):
            (root / rel).symlink_to(real / rel)
        self.build = root / "build"
        for name, val in (("BUILD", self.build), ("SIM_DIR", root / "sim"), ("REPO_ROOT", root)):
            self.addCleanup(setattr, rss, name, getattr(rss, name))
            setattr(rss, name, val)

    def _run(self, wavevec, extra=(), extra_ss=()):
        run = self.build / "gap-run"
        run.mkdir(parents=True)
        _, info = rss.dut_from_snapshot("20261010-200708-47b96e5")
        submitted = [{"combo": c, "exit": 0, "status": "pass", "waveform_vectors": wavevec} for c in GAP_COMBOS]
        (run / "run.json").write_text(json.dumps({"run_id": "gap-run", "klt_client": "klt 0.10.8", "klt_sim_backend_env": "batch",
                                                  "git": {"sha": "abc1234", "branch": "b", "dirty": False}, "dut": info,
                                                  "combos": [["en-delayed", v] for v in ("trtol7", "reltol2e-4")], "submit_results": submitted}))
        for combo in GAP_COMBOS:
            d = run / combo
            d.mkdir()
            (d / "netlist.spice").write_text(rss.build_netlist("en-delayed", combo.split("__")[1], rss.dut_from_snapshot(info["snapshot"])))
            corners = []
            for proc, ptat, isup in (("tt", 1.4, 7e-06), ("ss", 3.6, -2e-3)):
                cid = f"{proc}_27c_3.30v"
                w = d / f"{cid}.json"
                rss.sim_common.write_wave_fixture(w, wave_doc(ptat=ptat, isup=isup, extra=(*extra, *(extra_ss if proc == "ss" else ()))))
                corners.append({"process": proc, "temperature_c": 27, "supply_v": {"vset": 3.3}, "status": "pass",
                                "artifacts": {"waveform": str(w), "raw_bytes": 1, "log": None, "deck": None}})
            (d / "report.json").write_text(json.dumps({"environment": {
                "engine_version": "47", "remote": {"job_id": f"klt-sim-{combo[-6:]}", "instance_type": "m6i.4xlarge", "lifecycle": "spot",
                                                    "runner_klt_version": "0.10.0", "client_klt_version": "0.10.8",
                                                    "worker_environment": {"pdk": {"stamp_text": "open_pdks " + PIN}}}},
                "corners": corners}))
        return run

    def _record(self, run, rid_of_run="gap-run", reuse=REUSE):
        class Pdk:
            variant, installed_commit, matches_pin = "sky130A", PIN, True
            pin = {"open_pdks_commit": PIN, "ngspice_lib": "lib"}
        with mock.patch.object(rss.evidence_store, "preflight_or_exit"), \
             mock.patch.object(rss.evidence_store, "stage_dir_for", side_effect=lambda s, r: self.build / "stage" / r), \
             mock.patch.object(rss.evidence_store, "manifest_path", side_effect=lambda s, r: self.build / "manifest" / f"{r}.json"), \
             mock.patch.object(rss.evidence_store, "store_or_exit", return_value=(None, None)), \
             mock.patch.object(rss.cr, "resolve_pdk", return_value=Pdk()), mock.patch.object(rss.cr, "load_pin", return_value=Pdk.pin), \
             mock.patch.object(rss.cr, "default_author", return_value="tester"), \
             mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            self.assertEqual(rss.cmd_record(mock.Mock(run_id=rid_of_run, supersedes=reuse, reuse=reuse)), 0)
            return out.getvalue().strip()

    def test_ten_combos_are_accounted_for_and_the_eight_reused_ones_say_so(self):
        rid = self._record(self._run(list(rss.DEFAULT_WAVEFORM_VECTORS)))
        rec = json.loads((self.exp / "records" / f"{rid}.json").read_text())
        ran = [c for c, s in rec["summary"].items() if s["status"] == "ran"]
        self.assertEqual(len(ran), 10)
        self.assertEqual(rec["not_run_combos"], [])
        self.assertEqual(sorted(rec["reuse"]["combos"]), sorted(c for c in ran if c not in GAP_COMBOS))
        self.assertEqual(rec["reuse"]["n_points"], 8 * 45)
        self.assertEqual(rec["reuse"]["fleet_matches_pin"], "match")
        self.assertEqual(rec["pdk"]["fleet_pdk_jobs"], 2)  # only this run's two jobs carry a stamp this record read
        self.assertEqual(rec["pdk"]["reused_fleet_pdk"]["fleet_pdk_jobs"], 9)  # the nine of the reused record are its statement
        for c in rec["reuse"]["combos"]:
            self.assertEqual(rec["summary"][c]["reused_from"], REUSE)
            self.assertEqual(rec["all_failures"][0].get("reused_from"), REUSE)  # a reused failure is marked where it is listed too
        for c in GAP_COMBOS:
            self.assertNotIn("reused_from", rec["summary"][c])
            # the exported columns, not the request: the fixture waveform carries the six graded signals only
            self.assertEqual(rec["summary"][c]["waveform_vectors"], OBSERVED)
            self.assertEqual(rec["bounded_waveforms"]["requested"][c], rss.DEFAULT_WAVEFORM_VECTORS)
            with gzip.open(next(self.build.glob(f"stage/*/{c}/tt_27c_3.30v.trace.csv.gz")), "rt") as fh:
                self.assertEqual(fh.readline().strip().split(","), ["time", *OBSERVED])  # trace header = JSON = Markdown
            self.assertEqual(len(rec["summary"][c]["points"]), 45)  # 2 graded + 43 `missing`: the run's own rows are not padded from the record
        self.assertEqual(sorted(rec["bounded_waveforms"]["sampling"]), sorted(GAP_COMBOS))
        six = rec["six_points"]["en-delayed:tt_125c_3.63v"]
        # the two gap combos report only their own two synthetic rows: a corner they omit is `missing`, never padded from the record
        self.assertEqual({v: (g or {}).get("status") for v, g in six["variants"].items()},
                         {"base": "pass", "trtol7": "missing", "reltol2e-4": "missing", "ramp1u": "pass", "ramp2m": "pass"})
        self.assertEqual(six["variants"]["base"]["reused_from"], REUSE)
        md = (self.exp / "records" / f"{rid}.md").read_text()
        self.assertIn("grades reused from `" + REUSE + "`", md)
        self.assertIn("## Bounded waveform artifacts and sampling", md)
        self.assertIn("this record's own jobs: ", md)
        self.assertIn("requested but not exported: `v(vdd)`, `v(en)`", md)
        for c in GAP_COMBOS:
            self.assertIn(f"`{c}`: time, " + ", ".join(OBSERVED), md)  # per-combo trace columns, as in the JSON and the trace header
        self.assertEqual(len(list((self.exp / "netlist-snapshots" / rid).glob("*.spice"))), 10)  # every combo's deck, copied or collected
        self.assertTrue(all(rec["reuse"]["decks_identical_to_current_generator"].values()))

    def _no_waveform(self, run, combo, cids=None):
        """The report of `combo` as klt returns it when the bounded export came back without a waveform artifact."""
        rp = run / combo / "report.json"
        rep = json.loads(rp.read_text())
        for c in rep["corners"]:
            if cids is None or f"{c['process']}_27c_3.30v" in cids:
                c["artifacts"] = {"waveform": None, "raw_bytes": 2047347560, "log": None, "deck": None}
        rp.write_text(json.dumps(rep))

    def test_a_requested_export_that_returned_no_waveform_is_missing_evidence_not_unrequested(self):
        run = self._run(list(rss.DEFAULT_WAVEFORM_VECTORS))
        self._no_waveform(run, GAP_COMBOS[0])
        rid = self._record(run)
        rec = json.loads((self.exp / "records" / f"{rid}.json").read_text())
        bw = rec["bounded_waveforms"]
        asked = list(rss.DEFAULT_WAVEFORM_VECTORS)
        self.assertEqual(bw["requested"][GAP_COMBOS[0]], asked)  # the request survives in JSON
        # the report carried two of the 45 corners and the runner supplied no artifact for either: the 43 it omitted are
        # a different fact from the two it reported without a waveform, so the combo is not "no waveform for any corner"
        self.assertEqual(bw["no_waveform_returned"], {})
        self.assertEqual(sorted(bw["missing_waveforms"][GAP_COMBOS[0]]), ["ss_27c_3.30v", "tt_27c_3.30v"])
        oc = bw["waveform_outcomes"][GAP_COMBOS[0]]
        self.assertEqual((len(oc["omitted"]), oc["no_artifact"], oc["reported"], oc["of"]),
                         (43, ["ss_27c_3.30v", "tt_27c_3.30v"], 2, 45))
        self.assertNotIn("unreadable", oc)
        self.assertNotIn(GAP_COMBOS[0], bw["combos"])
        self.assertEqual(sorted(bw["combos"]), [GAP_COMBOS[1]])  # the other combo still exported
        md = (self.exp / "records" / f"{rid}.md").read_text()
        self.assertNotIn("no bounded waveform artifact was requested", md)
        self.assertIn(f"`{GAP_COMBOS[0]}`: 43 corner(s) the report omitted entirely (it carried 2 of 45)", md)
        self.assertIn("2 corner(s) for which the runner supplied no waveform artifact (ungraded): `ss_27c_3.30v`, `tt_27c_3.30v`", md)
        self.assertNotIn("returned no waveform for any corner of", md)

    def test_every_combo_without_a_waveform_says_so_in_both_outputs(self):
        run = self._run(list(rss.DEFAULT_WAVEFORM_VECTORS))
        for c in GAP_COMBOS:
            self._no_waveform(run, c)
        rid = self._record(run)
        md = (self.exp / "records" / f"{rid}.md").read_text()
        self.assertEqual(json.loads((self.exp / "records" / f"{rid}.json").read_text())["bounded_waveforms"]["combos"], {})
        self.assertNotIn("no bounded waveform artifact was requested", md)
        self.assertIn("the report omitted entirely (it carried 2 of 45)", md)

    def test_a_corner_that_returned_no_waveform_is_listed_beside_the_corners_that_did(self):
        run = self._run(list(rss.DEFAULT_WAVEFORM_VECTORS))
        self._no_waveform(run, GAP_COMBOS[0], {"ss_27c_3.30v"})
        rid = self._record(run)
        bw = json.loads((self.exp / "records" / f"{rid}.json").read_text())["bounded_waveforms"]
        self.assertEqual(bw["missing_waveforms"], {GAP_COMBOS[0]: ["ss_27c_3.30v"]})
        self.assertEqual(bw["no_waveform_returned"], {})
        self.assertEqual(sorted(bw["trace_columns"][GAP_COMBOS[0]]), ["tt_27c_3.30v"])  # no trace, no columns, for the missing corner
        self.assertIn("no trace staged for 1 corner(s) for which the runner supplied no waveform artifact (ungraded): `ss_27c_3.30v`",
                      (self.exp / "records" / f"{rid}.md").read_text())

    def test_each_trace_s_columns_are_published_when_the_corners_differ(self):
        rid = self._record(self._run(list(rss.DEFAULT_WAVEFORM_VECTORS), extra_ss=("v(en)",)))
        rec = json.loads((self.exp / "records" / f"{rid}.json").read_text())
        md = (self.exp / "records" / f"{rid}.md").read_text()
        for c in GAP_COMBOS:
            own = rec["bounded_waveforms"]["trace_columns"][c]
            self.assertNotEqual(own["tt_27c_3.30v"], own["ss_27c_3.30v"])
            self.assertNotIn("v(en)", own["tt_27c_3.30v"])
            self.assertIn("v(en)", rec["summary"][c]["waveform_vectors"])  # the combo list is the union
            for cid, cols in own.items():  # the decompressed header of each trace is the published list
                with gzip.open(next(self.build.glob(f"stage/*/{c}/{cid}.trace.csv.gz")), "rt") as fh:
                    self.assertEqual(fh.readline().strip().split(","), ["time", *cols])
        self.assertIn("the corners' traces differ in their columns; each carries: ", md)
        self.assertIn("(the union over the graded corners)", md)

    def test_corners_with_the_same_columns_say_so(self):
        rid = self._record(self._run(list(rss.DEFAULT_WAVEFORM_VECTORS)))
        md = (self.exp / "records" / f"{rid}.md").read_text()
        self.assertIn("every graded corner's trace carries all of those columns", md)
        self.assertNotIn("traces differ in their columns", md)

    def test_reusing_a_combo_whose_corners_returned_no_waveform_is_not_called_full(self):
        run = self._run(list(rss.DEFAULT_WAVEFORM_VECTORS))
        (run / GAP_COMBOS[1] / "report.json").write_text(json.dumps({"error": {"code": "batch_no_capacity", "message": "x"}}))
        rid = self._record(run)
        rec = json.loads((self.exp / "records" / f"{rid}.json").read_text())
        ex = rec["reuse"]["by_origin"][REUSE]["waveform_export"]
        pred = json.loads((self.exp / "records" / f"{REUSE}.json").read_text())["summary"][GAP_COMBOS[1]]
        want = sorted(c for c, g in pred["points"].items() if (g.get("reason") or "").startswith("waveform unreadable"))
        self.assertEqual(len(want), 13)
        self.assertEqual(ex[GAP_COMBOS[1]], {"unattributed_waveforms": want, "reported_corners": 45, "grid_corners": 45})  # older record: no request block; its legacy reason cannot say who lacked the file, so it is not put on the runner
        self.assertEqual(rec["reuse"]["by_origin"][REUSE]["waveform_export"].get("en-high__base"), "full")
        md = (self.exp / "records" / f"{rid}.md").read_text()
        self.assertIn(f"`{GAP_COMBOS[1]}` no bounded export was recorded for the corners that returned a waveform; 13 corner(s) with no waveform available to the driver, the record not saying whether the report named none or the named file was missing (ungraded)", md)
        self.assertNotIn("13 corner(s) for which the runner supplied no waveform artifact", md)
        self.assertNotIn(f"`{GAP_COMBOS[1]}` exported in full", md)

    def _unreadable(self, run, combo):
        """Both corners' waveform files arrive but hold invalid JSON."""
        rp = run / combo / "report.json"
        for c in json.loads(rp.read_text())["corners"]:
            Path(c["artifacts"]["waveform"]).write_text("{not json")

    def test_files_that_arrive_unreadable_are_not_reported_as_no_waveform_returned(self):
        run = self._run(list(rss.DEFAULT_WAVEFORM_VECTORS))
        self._unreadable(run, GAP_COMBOS[0])
        rid = self._record(run)
        bw = json.loads((self.exp / "records" / f"{rid}.json").read_text())["bounded_waveforms"]
        oc = bw["waveform_outcomes"][GAP_COMBOS[0]]
        self.assertEqual(oc["unreadable"], ["ss_27c_3.30v", "tt_27c_3.30v"])
        self.assertNotIn("no_artifact", oc)
        self.assertEqual((len(oc["omitted"]), oc["reported"]), (43, 2))
        self.assertEqual(bw["missing_waveforms"], {})  # the runner did supply them
        self.assertEqual(bw["no_waveform_returned"], {})
        md = (self.exp / "records" / f"{rid}.md").read_text()
        self.assertIn("2 corner(s) whose waveform file arrived but failed to load (ungraded)", md)
        self.assertNotIn("returned no waveform for any corner of", md)

    def _chain(self, run):
        """Record `run`, then a second run that collects nothing of the gap combos and reuses them from the first record."""
        first = self._record(run)
        run2 = self.build / "second-run"
        shutil.copytree(self.build / "gap-run", run2)
        (run2 / "run.json").write_text((run2 / "run.json").read_text().replace("gap-run", "second-run").replace("abc1234", "def5678"))
        for c in GAP_COMBOS:
            (run2 / c / "report.json").write_text(json.dumps({"error": {"code": "batch_no_capacity", "message": "x"}}))
        second = self._record(run2, "second-run", reuse=first)
        return first, second, json.loads((self.exp / "records" / f"{second}.json").read_text()), (self.exp / "records" / f"{second}.md").read_text()

    def test_a_reused_bounded_export_keeps_the_request_and_each_trace_s_columns(self):
        req = list(rss.DEFAULT_WAVEFORM_VECTORS)
        first, _, rec, md = self._chain(self._run(req, extra_ss=("v(en)",)))
        ex = rec["reuse"]["by_origin"][first]["waveform_export"][GAP_COMBOS[1]]
        src = json.loads((self.exp / "records" / f"{first}.json").read_text())["bounded_waveforms"]
        self.assertEqual(ex["requested"], req)  # the request survives next to the observed selection
        self.assertEqual(ex["bounded"], src["combos"][GAP_COMBOS[1]])
        self.assertEqual(ex["trace_columns"], src["trace_columns"][GAP_COMBOS[1]])
        self.assertNotEqual(ex["trace_columns"]["tt_27c_3.30v"], ex["trace_columns"]["ss_27c_3.30v"])
        self.assertIn("(the union over the graded corners; each trace carries: `ss_27c_3.30v`: ", md)
        self.assertIn("`tt_27c_3.30v`: ", md)
        if set(req) != set(ex["bounded"]):
            self.assertIn("; requested " + ", ".join(f"`{v}`" for v in req), md)

    def _move_waveforms(self, run, combo):
        """The report still names both waveform files, but this host no longer holds them."""
        for c in json.loads((run / combo / "report.json").read_text())["corners"]:
            Path(c["artifacts"]["waveform"]).unlink()

    def test_a_named_waveform_this_host_lacks_is_not_blamed_on_the_runner(self):
        run = self._run(list(rss.DEFAULT_WAVEFORM_VECTORS))
        self._move_waveforms(run, GAP_COMBOS[0])
        rid = self._record(run)
        pts = json.loads((self.exp / "records" / f"{rid}.json").read_text())["summary"][GAP_COMBOS[0]]["points"]
        self.assertIn("named by the report but not available locally", pts["tt_27c_3.30v"]["reason"])
        bw = json.loads((self.exp / "records" / f"{rid}.json").read_text())["bounded_waveforms"]
        oc = bw["waveform_outcomes"][GAP_COMBOS[0]]
        self.assertEqual(oc["unavailable"], ["ss_27c_3.30v", "tt_27c_3.30v"])
        self.assertNotIn("no_artifact", oc)
        self.assertEqual(bw["missing_waveforms"], {})
        self.assertEqual(bw["no_waveform_returned"], {})
        md = (self.exp / "records" / f"{rid}.md").read_text()
        self.assertIn("2 corner(s) whose waveform the report named but this host does not hold", md)
        self.assertNotIn("the runner supplied no waveform artifact", md)

    def test_reuse_carries_an_unavailable_waveform_as_such(self):
        run = self._run(list(rss.DEFAULT_WAVEFORM_VECTORS))
        self._move_waveforms(run, GAP_COMBOS[1])
        first, _, rec, md = self._chain(run)
        ex = rec["reuse"]["by_origin"][first]["waveform_export"][GAP_COMBOS[1]]
        self.assertEqual(ex["unavailable_waveforms"], ["ss_27c_3.30v", "tt_27c_3.30v"])
        self.assertNotIn("missing_waveforms", ex)
        self.assertIn("whose waveform the report named but this host does not hold", md)
        self.assertNotIn(f"`{GAP_COMBOS[1]}` exported in full", md)

    def test_a_reused_combo_keeps_omitted_and_unreadable_corners_apart_from_a_full_export(self):
        run = self._run(list(rss.DEFAULT_WAVEFORM_VECTORS))
        self._unreadable(run, GAP_COMBOS[1])
        first = self._record(run)
        run2 = self.build / "second-run"
        shutil.copytree(self.build / "gap-run", run2)
        (run2 / "run.json").write_text((run2 / "run.json").read_text().replace("gap-run", "second-run").replace("abc1234", "def5678"))
        (run2 / GAP_COMBOS[1] / "report.json").write_text(json.dumps({"error": {"code": "batch_no_capacity", "message": "x"}}))
        second = self._record(run2, "second-run", reuse=first)
        rec = json.loads((self.exp / "records" / f"{second}.json").read_text())
        ex = rec["reuse"]["by_origin"][first]["waveform_export"][GAP_COMBOS[1]]
        self.assertNotEqual(ex, "full")
        self.assertEqual(ex["unreadable_waveforms"], ["ss_27c_3.30v", "tt_27c_3.30v"])
        self.assertEqual((len(ex["omitted_corners"]), ex["reported_corners"], ex["grid_corners"]), (43, 2, 45))
        md = (self.exp / "records" / f"{second}.md").read_text()
        self.assertNotIn(f"`{GAP_COMBOS[1]}` exported in full", md)
        self.assertIn("43 corner(s) the report omitted entirely (it carried 2 of 45)", md)
        self.assertIn("2 corner(s) whose waveform file arrived but failed to load", md)

    def test_a_reused_full_export_despite_a_request_keeps_the_observed_column_count(self):
        run = self._run(list(rss.DEFAULT_WAVEFORM_VECTORS), extra=("i(ben)", "i(venr)"))  # asked bounded, got everything
        first = self._record(run)
        src = json.loads((self.exp / "records" / f"{first}.json").read_text())["bounded_waveforms"]["full_despite_request"][GAP_COMBOS[1]]
        run2 = self.build / "second-run"
        shutil.copytree(self.build / "gap-run", run2)
        (run2 / "run.json").write_text((run2 / "run.json").read_text().replace("gap-run", "second-run").replace("abc1234", "def5678"))
        (run2 / GAP_COMBOS[1] / "report.json").write_text(json.dumps({"error": {"code": "batch_no_capacity", "message": "x"}}))
        second = self._record(run2, "second-run", reuse=first)
        rec = json.loads((self.exp / "records" / f"{second}.json").read_text())
        ex = rec["reuse"]["by_origin"][first]["waveform_export"][GAP_COMBOS[1]]
        self.assertEqual(ex["observed_columns"], src)
        self.assertEqual(ex["requested"], list(rss.DEFAULT_WAVEFORM_VECTORS))
        md = (self.exp / "records" / f"{second}.md").read_text()
        self.assertIn(f"`{GAP_COMBOS[1]}` asked to bound to", md)
        self.assertIn(f"but the runner returned every column ({src} columns)", md)

    def test_an_unbounded_run_reusing_a_gappy_record_still_renders_the_reused_export(self):
        run = self._run([])  # nothing requested for this run's own jobs
        rid = self._record(run)  # reuses REUSE, whose en-delayed__reltol2e-4 combo has 13 corners with no waveform artifact
        run2 = self.build / "second-run"
        shutil.copytree(self.build / "gap-run", run2)
        (run2 / "run.json").write_text((run2 / "run.json").read_text().replace("gap-run", "second-run").replace("abc1234", "def5678"))
        for c in GAP_COMBOS:
            (run2 / c / "report.json").write_text(json.dumps({"error": {"code": "batch_no_capacity", "message": "x"}}))
        second = self._record(run2, "second-run")
        rec = json.loads((self.exp / "records" / f"{second}.json").read_text())
        self.assertEqual(rec["bounded_waveforms"]["combos"], {})
        md = (self.exp / "records" / f"{second}.md").read_text()
        self.assertIn("## Bounded waveform artifacts and sampling", md)
        self.assertIn("13 corner(s) with no waveform available to the driver, the record not saying whether the report named none", md)
        self.assertNotIn("13 corner(s) for which the runner supplied no waveform artifact", md)
        self.assertNotIn(f"`{GAP_COMBOS[1]}` exported in full", md)

    def test_without_bounding_and_without_reuse_the_record_is_as_before(self):
        rid = self._record(self._run([]))
        rec = json.loads((self.exp / "records" / f"{rid}.json").read_text())
        self.assertEqual(rec["bounded_waveforms"], {"combos": {}, "requested": {}, "full_despite_request": {}, "missing_waveforms": {},
                                                    "no_waveform_returned": {}, "waveform_outcomes": {}, "trace_columns": {}, "sampling": {}})
        self.assertNotIn("## Bounded waveform artifacts", (self.exp / "records" / f"{rid}.md").read_text())

    def test_a_refused_bounded_submission_whose_grades_are_reused_records_without_sampling(self):
        run = self._run(list(rss.DEFAULT_WAVEFORM_VECTORS))
        (run / "en-delayed__reltol2e-4" / "report.json").write_text(json.dumps(
            {"error": {"code": "batch_no_capacity", "message": "no capacity"}}))
        rid = self._record(run)
        rec = json.loads((self.exp / "records" / f"{rid}.json").read_text())
        self.assertEqual(rec["summary"]["en-delayed__reltol2e-4"]["reused_from"], REUSE)
        self.assertNotIn("waveform_vectors", rec["summary"]["en-delayed__reltol2e-4"])
        self.assertEqual(sorted(rec["bounded_waveforms"]["combos"]), ["en-delayed__trtol7"])
        self.assertEqual(sorted(rec["bounded_waveforms"]["sampling"]), ["en-delayed__trtol7"])

    def test_every_reused_row_names_its_source_in_the_twin(self):
        rid = self._record(self._run(list(rss.DEFAULT_WAVEFORM_VECTORS)))
        rec = json.loads((self.exp / "records" / f"{rid}.json").read_text())
        for c in rec["reuse"]["combos"]:
            self.assertTrue(all(p.get("reused_from") == REUSE for p in rec["summary"][c]["points"].values()), c)

    def test_a_second_reuse_keeps_each_combo_s_original_source_and_evidence(self):
        first = self._record(self._run(list(rss.DEFAULT_WAVEFORM_VECTORS)))  # collects both gap combos, reuses eight from REUSE
        # the second run collects only trtol7: reltol2e-4 comes from `first`, whose own bounded export it was
        run = self.build / "second-run"
        shutil.copytree(self.build / "gap-run", run)
        (run / "run.json").write_text((run / "run.json").read_text().replace("gap-run", "second-run").replace("abc1234", "def5678"))  # a distinct record id
        (run / "en-delayed__reltol2e-4" / "report.json").write_text(json.dumps({"error": {"code": "batch_no_capacity", "message": "x"}}))
        second = self._record(run, "second-run", reuse=first)
        rec = json.loads((self.exp / "records" / f"{second}.json").read_text())
        self.assertEqual(len(rec["reuse"]["combos"]), 9)
        self.assertEqual(rec["reuse"]["record"], first)
        for c in rec["reuse"]["combos"]:  # the eight keep the December record, the ninth is `first`'s own
            want = first if c == "en-delayed__reltol2e-4" else REUSE
            self.assertEqual(rec["summary"][c]["reused_from"], want, c)
            self.assertTrue(all(p.get("reused_from") == want for p in rec["summary"][c]["points"].values()), c)
        by = rec["reuse"]["by_origin"]
        self.assertEqual(sorted(by), sorted([REUSE, first]))
        self.assertEqual(by[first]["combos"], ["en-delayed__reltol2e-4"])
        self.assertEqual(len(by[REUSE]["combos"]), 8)
        self.assertEqual(by[REUSE]["fleet_pdk_jobs"], 9)
        self.assertEqual(by[first]["fleet_pdk_jobs"], 2)
        # per combo the manifest is that of the record that collected it, never the successor's alone
        old = json.loads((self.exp / "records" / f"{REUSE}.json").read_text())["links"]["artifact_manifest"]
        self.assertEqual(by[REUSE]["artifact_manifest"], old)
        self.assertEqual(by[first]["artifact_manifest"], json.loads((self.exp / "records" / f"{first}.json").read_text())["links"]["artifact_manifest"])
        self.assertEqual(rec["links"]["reused_artifact_manifests"], [by[REUSE]["artifact_manifest"], by[first]["artifact_manifest"]])
        # the export claim comes from the record that holds the combo: bounded for `first`'s own, full for the December ones
        ex1 = by[first]["waveform_export"]["en-delayed__reltol2e-4"]  # bounded for the two corners it reported; 43 omitted
        self.assertEqual({k: v for k, v in ex1.items() if k != "omitted_corners"},
                         {"bounded": OBSERVED, "requested": list(rss.DEFAULT_WAVEFORM_VECTORS), "reported_corners": 2, "grid_corners": 45})
        self.assertEqual(len(ex1["omitted_corners"]), 43)
        self.assertEqual(set(by[REUSE]["waveform_export"].values()), {"full"})
        md = (self.exp / "records" / f"{second}.md").read_text()
        self.assertIn(f"`{first}`: `en-delayed__reltol2e-4` bounded to", md)
        self.assertNotIn("their waveforms were exported in full", md)
        self.assertEqual(rec["pdk"]["reused_fleet_pdk"]["by_origin"][REUSE]["fleet_pdk_reporting"], 9)

    def test_a_runner_that_ignored_the_request_is_not_credited_with_a_bounded_export(self):
        vec = list(rss.DEFAULT_WAVEFORM_VECTORS)
        run = self._run(vec, extra=("i(ben)", "i(venr)"))  # asked for six+two vectors, got the full export back
        rid = self._record(run)
        rec = json.loads((self.exp / "records" / f"{rid}.json").read_text())
        self.assertEqual(rec["bounded_waveforms"]["combos"], {})
        self.assertNotIn("waveform_vectors", rec["summary"][GAP_COMBOS[0]])
        self.assertEqual(rec["bounded_waveforms"]["sampling"], {})
        # the request is kept apart from the observation, and the Markdown says what happened rather than "not requested"
        self.assertEqual(sorted(rec["bounded_waveforms"]["requested"]), sorted(GAP_COMBOS))
        self.assertEqual(set(rec["bounded_waveforms"]["full_despite_request"]), set(GAP_COMBOS))
        md = (self.exp / "records" / f"{rid}.md").read_text()
        self.assertNotIn("no bounded waveform artifact was requested", md)
        self.assertIn("requested but the runner returned every column", md)
        self.assertIn("the runner returned every column (the full export)", md)
        self.assertIn("not recorded as bounded", md)

    def test_evidence_decides_bounded_not_the_request(self):
        req = ["v(vdd)", *rss.WAVE_SIGNALS]
        self.assertTrue(rss.bounded_by_evidence({"wave_columns": {"a": sorted(rss.WAVE_SIGNALS), "b": sorted(req[:3] + req[3:])}}, req))
        self.assertFalse(rss.bounded_by_evidence({"wave_columns": {"a": [*rss.WAVE_SIGNALS, "i(ben)"]}}, req))
        self.assertFalse(rss.bounded_by_evidence({"wave_columns": {}}, req))  # nothing collected: no export claim
        self.assertFalse(rss.bounded_by_evidence({}, req))

    def test_a_retried_timed_out_submission_still_records_and_keeps_the_bounded_combo(self):
        vec = list(rss.DEFAULT_WAVEFORM_VECTORS)
        run = self._run(vec)
        for combo in GAP_COMBOS:  # each combo's own request is written before its submit
            (run / combo / "request.json").write_text(json.dumps({"options": {"waveform_vectors": vec}}))
        meta = json.loads((run / "run.json").read_text())
        # the first invocation's pool saved the second combo's TimeoutExpired as an error-only entry (no `combo`);
        # the resume skipped the finished combo and collected the other
        meta["submit_results"] = [{"combo": GAP_COMBOS[0], "exit": 0, "status": "pass", "waveform_vectors": vec},
                                  {"error": "TimeoutExpired(['klt', 'sim'], 600)"}]
        meta["resumes"] = [{"started_utc": "2026-12-20T07:00:00Z", "git": meta["git"], "klt_client": "klt 0.10.8", "submit_results": [{"combo": GAP_COMBOS[0], "skipped": "usable report exists"},
                                               {"combo": GAP_COMBOS[1], "exit": 0, "status": "pass", "waveform_vectors": vec}]}]
        (run / "run.json").write_text(json.dumps(meta))
        self.assertEqual(rss.submitted_waveform_vectors(meta), {c: vec for c in GAP_COMBOS})
        rid = self._record(run)
        rec = json.loads((self.exp / "records" / f"{rid}.json").read_text())
        self.assertEqual(sorted(rec["bounded_waveforms"]["combos"]), sorted(GAP_COMBOS))

    def test_a_later_reused_deck_that_refuses_leaves_no_successor_snapshot(self):
        run = self._run(list(rss.DEFAULT_WAVEFORM_VECTORS))
        snaps = self.exp / "netlist-snapshots"
        before = sorted(p.name for p in snaps.iterdir())
        reused = [f"{s}__{v}" for s in rss.SCENARIOS for v in rss.VARIANTS if f"{s}__{v}" not in GAP_COMBOS]
        last_s, last_v = reused[-1].split("__")
        real = rss.build_netlist

        def drifted(scen, var, dut):
            text = real(scen, var, dut)
            return text + "\n.options reltol=1e-9\n" if (scen, var) == (last_s, last_v) else text
        with mock.patch.object(rss, "build_netlist", side_effect=drifted), self.assertRaises(SystemExit):
            self._record(run)
        self.assertEqual(sorted(p.name for p in snaps.iterdir()), before)

    def test_a_source_on_another_pin_is_refused_before_anything_is_written(self):
        run = self._run([])
        before = sorted(p.name for p in (self.exp / "records").glob("*.json"))
        class Other:
            variant, installed_commit, matches_pin = "sky130A", "f" * 40, True
            pin = {"open_pdks_commit": "f" * 40, "ngspice_lib": "lib"}
        with mock.patch.object(rss.evidence_store, "preflight_or_exit"), \
             mock.patch.object(rss.cr, "resolve_pdk", return_value=Other()), mock.patch.object(rss.cr, "load_pin", return_value=Other.pin):
            with self.assertRaisesRegex(SystemExit, "runner PDK"):
                rss.cmd_record(mock.Mock(run_id="gap-run", supersedes=REUSE, reuse=REUSE))
        self.assertEqual(sorted(p.name for p in (self.exp / "records").glob("*.json")), before)


SRC = "20261220-061605-7aca1f60"  # the PR #713 successor: 10 combos, 449 grades, this one corner ungraded
ABORT = [{"code": "timestep_too_small", "time_s": 0.0055946, "timestep_s": 1.25e-17, "node": "ben#branch"},
         {"code": "measurement"}, {"code": "analysis_aborted"}]


class TargetedCornerRecordTest(unittest.TestCase):
    """Issue #688: one corner re-run on the fleet is recorded inside the 45-point combo it belongs to, the other 44 kept with their provenance."""

    COMBO = "en-delayed__trtol7"
    OTHERS = sorted(rss.corner_id(p, t, v) for p, t, v in rss.grid() if rss.corner_id(p, t, v) != TARGET)
    setUp = RecordWithReuseTest.setUp

    def _corner_run(self, outcome, corner=TARGET):
        """A targeted fleet re-run of TARGET: the combo's request declares that one corner and its report carries that one row."""
        proc, temp, vset = rss.parse_corners([corner])[0]
        run = self.build / "corner-run"
        run.mkdir(parents=True)
        _, info = rss.dut_from_snapshot("20261010-200708-47b96e5")
        submitted = {"combo": self.COMBO, "exit": 0, "status": "pass", "waveform_vectors": list(rss.DEFAULT_WAVEFORM_VECTORS), "corners": [corner]}
        (run / "run.json").write_text(json.dumps({"run_id": "corner-run", "klt_client": "klt 0.10.8", "klt_sim_backend_env": "batch",
                                                  "git": {"sha": "abc1234", "branch": "b", "dirty": False}, "dut": info,
                                                  "combos": [["en-delayed", "trtol7"]], "corners": [TARGET], "submit_results": [submitted]}))
        d = run / self.COMBO
        d.mkdir()
        (d / "netlist.spice").write_text(rss.build_netlist("en-delayed", "trtol7", rss.dut_from_snapshot(info["snapshot"])))
        (d / "request.json").write_text(json.dumps(rss.build_request("batch", corners=([proc], [temp], [vset]), capacity_wait_s=600,
                                                                      waveform_vectors=rss.DEFAULT_WAVEFORM_VECTORS)))
        row = {"process": proc, "temperature_c": temp, "supply_v": {"vset": vset}, "status": "pass"}
        if outcome == "early":
            doc = wave_doc(n=25)  # the bounded export of an aborted transient: every column, but only to 56 % of tstop
            doc["points"] = [[r[0] * 0.55946, *r[1:]] for r in doc["points"]]
            w = d / f"{corner}.json"
            rss.sim_common.write_wave_fixture(w, doc)
            row.update(status="error", artifacts={"waveform": str(w), "raw_bytes": 94186249, "log": None, "deck": None}, diagnostics=ABORT)
        elif outcome == "aborted":
            (d / f"{corner}.log").write_text("No. of Data Rows : 435686\ndoAnalyses: TRAN:  Timestep too small; time = 0.0055946, timestep = 1.25e-17: "
                                             'trouble with node "ben#branch"\n')
            row.update(status="error", artifacts={"waveform": None, "raw_bytes": 94186249, "log": str(d / f"{corner}.log"), "deck": None},
                       diagnostics=ABORT)
        else:
            w = d / f"{corner}.json"
            rss.sim_common.write_wave_fixture(w, wave_doc(ptat=1.9, isup=-2e-3 if outcome == "fail" else 7e-06))
            row["artifacts"] = {"waveform": str(w), "raw_bytes": 1, "log": None, "deck": None}
        (d / "report.json").write_text(json.dumps({"environment": {
            "engine_version": "47", "remote": {"job_id": "klt-sim-corner", "instance_type": "c7i.4xlarge", "lifecycle": "spot",
                                                "runner_klt_version": "0.10.0", "client_klt_version": "0.10.8",
                                                "worker_environment": {"pdk": {"stamp_text": "open_pdks " + PIN}}}},
            "corners": [row]}))
        return run

    def _record(self, run, reuse=SRC):
        return RecordWithReuseTest._record(self, run, rid_of_run="corner-run", reuse=reuse)

    def _rec(self, run, reuse=SRC):
        rid = self._record(run, reuse)
        return rid, json.loads((self.exp / "records" / f"{rid}.json").read_text()), (self.exp / "records" / f"{rid}.md").read_text()

    def test_a_graded_corner_replaces_the_ungraded_one_and_the_other_44_keep_their_source(self):
        src = json.loads((self.exp / "records" / f"{SRC}.json").read_text())
        rid, rec, md = self._rec(self._corner_run("pass"))
        s = rec["summary"][self.COMBO]
        self.assertEqual((s["status"], s["n_points"], s["n_pass"], len(s["failing"])), ("ran", 45, 2, 43))
        self.assertNotIn("reused_from", s)  # the combo ran for this record: a later reuse must not re-attribute it wholesale
        self.assertEqual(s["reused_points"], {"reused_from": SRC, "n": 44, "corners": self.OTHERS, "collected": [TARGET], "requested": [TARGET]})
        self.assertEqual(s["points"][TARGET], {"status": "pass", "graded": s["points"][TARGET]["graded"]})
        self.assertEqual(s["points"][TARGET]["graded"], rss.graded_point({"status": "pass", "m": rss.grade_wave(
            rss.sim_common.load_wave(self.build / "corner-run" / self.COMBO / f"{TARGET}.json"), "en-delayed", "trtol7")["m"]})["graded"])
        for c in self.OTHERS:  # every other grade is the source's own number, at its recorded precision, named as such
            self.assertEqual(s["points"][c], {**src["summary"][self.COMBO]["points"][c], "reused_from": SRC})
        self.assertEqual((rec["n_ungraded_corners"], rec["acceptance"], rec["not_run_combos"]), (0, "complete", []))
        self.assertEqual(sum(len(x["points"]) for x in rec["summary"].values()), 450)
        self.assertEqual(rec["reuse"]["record"], SRC)
        self.assertEqual(sorted(rec["reuse"]["combos"]), sorted(c for c in rec["summary"] if c != self.COMBO))  # the other nine, whole
        self.assertEqual(rec["reuse"]["n_points"], 9 * 45 + 44)  # 449 reused grades and 1 collected: 450 accounted for
        self.assertEqual(rec["pdk"]["reused_fleet_pdk"]["fleet_pdk_jobs"], 11)  # SRC's two jobs and the December record's nine
        self.assertEqual(s["targeted"], {"requested": [TARGET], "of": 45})
        self.assertEqual(rec["reuse"]["points"], {self.COMBO: {"reused_from": SRC, "n": 44, "corners": self.OTHERS, "collected": [TARGET], "requested": [TARGET]}})
        self.assertEqual(rec["bounded_waveforms"]["targeted"], {self.COMBO: [TARGET]})
        self.assertEqual(sorted(rec["reuse"]["by_origin"]), sorted(["20261219-205806-3d78c75b", SRC]))
        self.assertEqual(rec["reuse"]["by_origin"][SRC]["point_combos"], {self.COMBO: self.OTHERS})
        self.assertNotIn(self.COMBO, rec["reuse"]["fleet"])  # only whole-reused combos stand there, with their own records' jobs
        self.assertEqual(rec["pdk"]["fleet_pdk_jobs"], 1)  # only this run's one job carries a stamp this record read
        self.assertEqual(s["fleet"]["job_id"], "klt-sim-corner")
        self.assertEqual((s["ngspice_engine_version"], rec["pdk"]["fleet_ngspice"]), ("47", "ngspice-47"))
        self.assertTrue(rec["reuse"]["decks_identical_to_current_generator"][self.COMBO])  # the 44 reused grades were earned on this deck
        self.assertEqual(rec["all_failures_nonphysical_signature"], src["all_failures_nonphysical_signature"])
        self.assertEqual({k: v["verdict"] for k, v in rec["six_points"].items()}, {k: v["verdict"] for k, v in src["six_points"].items()})
        self.assertTrue(all(f.get("reused_from") == SRC for f in rec["all_failures"] if f["combo"] == self.COMBO))
        self.assertEqual(sorted(rec["bounded_waveforms"]["sampling"]), [self.COMBO])
        self.assertEqual(sorted(rec["bounded_waveforms"]["sampling"][self.COMBO]), [TARGET])  # a reused grade supplies no sampling block
        self.assertEqual(rec["bounded_waveforms"]["trace_columns"], {self.COMBO: {TARGET: OBSERVED}})
        staged = sorted(p.name for p in (self.build / "stage" / rid / self.COMBO).iterdir())
        self.assertEqual(staged, [f"{TARGET}.log", f"{TARGET}.trace.csv.gz"])  # the 44 reused corners stage nothing: their logs are SRC's
        self.assertIn("- the bounded combos' change-triggered traces (`<scenario>__<variant>/<corner>.trace.csv.gz`; columns per combo, the union over its "
                      "corners -- `bounded_waveforms.trace_columns` in the `.json` twin and the sampling section give each corner's own: "
                      f"`{self.COMBO}`: time, ", md)
        self.assertEqual((self.exp / "netlist-snapshots" / rid / f"{self.COMBO}.spice").read_text(),
                         (self.exp / "netlist-snapshots" / SRC / f"{self.COMBO}.spice").read_text())  # this run's deck = the deck the 44 ran on
        self.assertIn(f"`{self.COMBO}` ran for this record as a targeted submission of 1 corner(s) of its 45 (`{TARGET}`); of its other 44 corner(s), 44 grade(s) are reused unchanged from `{SRC}`", md)
        self.assertIn(f"{self.COMBO}=klt-sim-corner (targeted: 1 of 45 corner(s) requested)", md)
        self.assertIn(f"2/45 PASS; 44 grades reused from `{SRC}` (targeted submission of 1 corner(s))", md)
        self.assertEqual(rec["supersedes"], SRC)
        self.assertIn(f"Supersedes**: {SRC}", md)
        self.assertIn("in `en-delayed__trtol7` only 1 corner(s) ran for this record and the other 44 grades are the superseded record's own", md)

    def test_an_early_ending_retry_stays_ungraded_and_the_record_says_how_it_ended(self):
        rid, rec, md = self._rec(self._corner_run("early"))
        s = rec["summary"][self.COMBO]
        self.assertEqual((s["points"][TARGET]["status"], rec["n_ungraded_corners"], rec["acceptance"]), ("nonconverged", 1, "partial"))
        self.assertNotIn("reused_from", s["points"][TARGET])
        self.assertEqual(s["points"][TARGET]["reason"], "ended at 0.005595s < tstop; engine diagnostic: timestep_too_small at 0.0055946 s, "
                         "timestep 1.25e-17 s, node ben#branch; measurement; analysis_aborted")
        end = s["ungraded"][TARGET]["waveform_end"]
        self.assertEqual((end["n_rows"], end["last"]), (25, {"ptat": 1.4, "ctat": 0.66, "na": 0.66, "nb": 0.66, "isup": 7e-06, "bias_ok": 3.3}))
        self.assertAlmostEqual(end["t_end"], 0.0055946, places=15)
        self.assertAlmostEqual(end["min_dt"], 0.0055946 / 24, places=12)
        self.assertEqual(rec["ungraded_corners"], [{"combo": self.COMBO, "corner": TARGET, "status": "nonconverged", "reason": s["points"][TARGET]["reason"],
                                                    "waveform_end": end}])
        self.assertEqual(rec["bounded_waveforms"]["sampling"], {self.COMBO: {}})  # ungraded: no sampling block
        self.assertEqual(rec["bounded_waveforms"]["early_end"], {self.COMBO: {TARGET: end}})
        self.assertIn("ungraded: `ff_-40c_2.97v` (nonconverged: ended at 0.005595s < tstop; engine diagnostic: timestep_too_small at 0.0055946 s", md)
        self.assertIn("- `ff_-40c_2.97v` ended early: its waveform stops at 0.0055946 s of 0.01 s (25 rows, smallest timestep 0.000233 s at 0.00466217 s)", md)
        self.assertIn("last sample ptat 1.4 V, ctat 0.66 V, na 0.66 V, nb 0.66 V, isup 7e-06 A, bias_ok 3.3 V; ungraded, and no trace is staged for it", md)
        self.assertEqual(sorted(p.name for p in (self.build / "stage" / rid / self.COMBO).iterdir()), [f"{TARGET}.log"])
        self.assertEqual(md.count("ended early: its waveform stops"), 1)
        self.assertIn("- `en-delayed__trtol7` returned a bounded waveform artifact but staged no trace: every corner this run collected in it is "
                      "ungraded (see Bounded waveform artifacts and sampling)", md)
        self.assertNotIn("change-triggered traces", md)  # nothing is claimed to be in the store that is not

    def test_a_graded_failure_is_recorded_as_graded_never_as_ungraded(self):
        rid, rec, _ = self._rec(self._corner_run("fail"))
        s = rec["summary"][self.COMBO]
        self.assertEqual((s["points"][TARGET]["status"], s["n_pass"], rec["n_ungraded_corners"]), ("fail", 1, 0))
        self.assertEqual(s["failing"][TARGET]["nonphysical"], True)
        self.assertNotIn("reused_from", s["failing"][TARGET])

    def test_an_aborted_retry_stays_ungraded_and_names_the_engine_diagnostic(self):
        rid, rec, md = self._rec(self._corner_run("aborted"))
        s = rec["summary"][self.COMBO]
        self.assertEqual((s["points"][TARGET]["status"], s["n_pass"], len(s["failing"])), ("nonconverged", 1, 43))
        self.assertIn("no waveform artifact named in the report (klt status error, raw 94186249 bytes)", s["points"][TARGET]["reason"])
        self.assertIn('engine diagnostic: timestep_too_small at 0.0055946 s, timestep 1.25e-17 s, node ben#branch; measurement; analysis_aborted', s["points"][TARGET]["reason"])
        self.assertEqual((rec["n_ungraded_corners"], rec["acceptance"]), (1, "partial"))
        self.assertEqual(rec["ungraded_corners"], [{"combo": self.COMBO, "corner": TARGET, "status": "nonconverged", "reason": s["points"][TARGET]["reason"]}])
        self.assertEqual(rec["bounded_waveforms"]["missing_waveforms"], {self.COMBO: [TARGET]})
        self.assertEqual(rec["bounded_waveforms"]["waveform_outcomes"][self.COMBO], {"no_artifact": [TARGET], "reported": 1, "of": 45})
        self.assertEqual(rec["bounded_waveforms"]["trace_columns"], {})  # no waveform, so no trace and no bounded export
        self.assertNotIn(self.COMBO, rec["bounded_waveforms"]["combos"])
        self.assertIn("the runner returned no waveform for any corner of `en-delayed__trtol7` (1 corners)", md)
        self.assertNotIn("this run's submission of the combo did not ask for (ungraded)", md)  # the 44 it did not ask for are reused grades, not a gap
        self.assertIn(f"Supersedes**: {SRC}", md)
        self.assertIn("in `en-delayed__trtol7` only 1 corner(s) ran for this record and the other 44 grades are the superseded record's own", md)
        self.assertEqual(sorted(p.name for p in (self.build / "stage" / rid / self.COMBO).iterdir()), [f"{TARGET}.log"])
        staged = (self.build / "stage" / rid / self.COMBO / f"{TARGET}.log").read_text()  # the engine's own words travel with the grade
        self.assertIn("verdict-input status=nonconverged", staged)
        self.assertIn("graded: waveform unreadable: no waveform artifact named in the report (klt status error, raw 94186249 bytes)", staged)
        self.assertIn("--- ngspice log ---\nNo. of Data Rows : 435686", staged)
        self.assertIn("1 corner(s) have no usable waveform (ungraded), so the measurements are incomplete and this record is PARTIAL", md)

    def test_without_a_reuse_source_the_corners_not_asked_for_are_said_apart_from_the_omitted_ones(self):
        rid, rec, md = self._rec(self._corner_run("pass"), reuse=None)
        s = rec["summary"][self.COMBO]
        self.assertEqual(s["points"][TARGET]["status"], "pass")
        self.assertNotIn("reused_points", s)
        self.assertTrue(all(s["points"][c] == {"status": "missing", "reason": rss.NOT_REQUESTED_REASON} for c in self.OTHERS))
        self.assertEqual(rec["bounded_waveforms"]["waveform_outcomes"][self.COMBO], {"not_requested": self.OTHERS, "reported": 1, "of": 45})
        self.assertEqual(rec["bounded_waveforms"]["reused_points"], {})
        self.assertEqual(rec["summary"][self.COMBO]["targeted"], {"requested": [TARGET], "of": 45})
        self.assertIn("44 corner(s) this run's submission of the combo did not ask for (ungraded)", md)
        self.assertNotIn("omitted entirely", md)
        self.assertEqual((rec["n_ungraded_corners"], rec["acceptance"], rec["reuse"]), (44, "partial", None))

    def _refuses_untouched(self, run):
        before = sorted(p.name for p in (self.exp / "records").glob("*.json"))
        snaps = sorted(p.name for p in (self.exp / "netlist-snapshots").iterdir())
        with self.assertRaises(SystemExit):
            self._record(run)
        self.assertEqual(sorted(p.name for p in (self.exp / "records").glob("*.json")), before)
        self.assertEqual(sorted(p.name for p in (self.exp / "netlist-snapshots").iterdir()), snaps)

    def test_a_submitted_deck_that_differs_from_the_reused_one_refuses_even_when_this_checkout_builds_the_old_one(self):
        run = self._corner_run("pass")
        nl = run / self.COMBO / "netlist.spice"
        self.assertIn(".param tramp=0.0001", nl.read_text())
        nl.write_text(nl.read_text().replace(".param tramp=0.0001", ".param tramp=0.0002"))  # the generator here still builds the old deck
        self._refuses_untouched(run)

    def test_a_targeted_record_without_the_submitted_deck_refuses(self):
        run = self._corner_run("pass")
        (run / self.COMBO / "netlist.spice").unlink()
        self._refuses_untouched(run)

    def test_a_second_reuse_keeps_naming_the_record_that_collected_each_grade(self):
        rid, rec, _ = self._rec(self._corner_run("pass"))
        shutil.rmtree(self.build / "corner-run")
        time.sleep(1.1)  # a record id is stamped to the second
        rid2, rec2, md2 = self._rec(self._corner_run("pass"), reuse=rid)
        s = rec2["summary"][self.COMBO]
        self.assertEqual({p["reused_from"] for c, p in s["points"].items() if c != TARGET}, {SRC})  # not the successor, which holds one log
        self.assertNotIn("reused_from", s["points"][TARGET])
        self.assertEqual(s["reused_points"], {"reused_from": SRC, "n": 44, "corners": self.OTHERS, "collected": [TARGET], "requested": [TARGET]})
        self.assertEqual(rec2["reuse"]["by_origin"][SRC]["point_combos"], {self.COMBO: self.OTHERS})
        self.assertNotIn(self.COMBO, rec2["reuse"]["by_origin"].get(rid, {}).get("point_combos", {}))
        self.assertTrue(rec2["reuse"]["decks_identical_to_current_generator"][self.COMBO])

    def test_a_retry_without_a_report_is_not_credited_as_having_run(self):
        run = self._corner_run("pass")
        (run / self.COMBO / "report.json").unlink()
        rid, rec, md = self._rec(run)
        s = rec["summary"][self.COMBO]
        src = json.loads((self.exp / "records" / f"{SRC}.json").read_text())["summary"][self.COMBO]
        self.assertEqual(s["reused_from"], SRC)
        self.assertNotIn("targeted", s)
        self.assertEqual(s["fleet"]["job_id"], src["fleet"]["job_id"])  # the predecessor's job, at its own coverage
        self.assertNotIn("targeted", rec["bounded_waveforms"])
        self.assertNotIn("ran for this record as a targeted submission", md)
        self.assertNotIn("targeted: 1 of 45", md)

    def test_a_source_s_ungraded_placeholders_are_not_inherited_as_grades(self):
        rid_a, rec_a, _ = self._rec(self._corner_run("pass"), reuse=None)  # one grade, 44 corners it never asked for
        shutil.rmtree(self.build / "corner-run")
        time.sleep(1.1)  # a record id is stamped to the second
        rid_b, rec_b, md = self._rec(self._corner_run("pass"), reuse=rid_a)
        s = rec_b["summary"][self.COMBO]
        self.assertNotIn("reused_points", s)
        self.assertTrue(all(s["points"][c] == {"status": "missing", "reason": rss.NOT_REQUESTED_REASON} for c in self.OTHERS))
        self.assertEqual(rec_b["bounded_waveforms"]["reused_points"], {})
        self.assertNotIn("44 reused", md)

    def test_distinct_one_corner_records_count_one_new_one_inherited_and_the_rest_uncovered(self):
        other = "tt_27c_3.30v"
        rid_a, rec_a, _ = self._rec(self._corner_run("pass"), reuse=None)  # FF: one grade, 44 corners nobody asked for
        shutil.rmtree(self.build / "corner-run")
        time.sleep(1.1)  # a record id is stamped to the second
        rid_b, rec_b, md_b = self._rec(self._corner_run("pass", other), reuse=rid_a)
        s = rec_b["summary"][self.COMBO]
        gaps = sorted(set(self.OTHERS) - {other})
        self.assertEqual(len(gaps), 43)
        self.assertEqual(s["reused_points"], {"reused_from": rid_a, "n": 1, "corners": [TARGET], "collected": [other], "requested": [other]})
        self.assertEqual(rec_b["bounded_waveforms"]["reused_points"][self.COMBO]["collected"], [other])
        self.assertTrue(all(s["points"][c] == {"status": "missing", "reason": rss.NOT_REQUESTED_REASON} for c in gaps))
        self.assertEqual(rec_b["reuse"]["n_points"], 1)
        self.assertEqual(rec_b["reuse"]["by_origin"][rid_a]["point_combos"], {self.COMBO: [TARGET]})
        self.assertIn("requested 1 of the 45 corners", md_b)
        self.assertNotIn("44 grade", md_b)
        self.assertIn("43 corner(s) are covered by no job", md_b)
        shutil.rmtree(self.build / "corner-run")
        time.sleep(1.1)
        run = self._corner_run("pass", other)
        (run / self.COMBO / "report.json").unlink()  # the third record reuses the second whole
        rid_c, rec_c, md_c = self._rec(run, reuse=rid_b)
        s = rec_c["summary"][self.COMBO]
        self.assertEqual(s["reused_by_origin"], {rid_a: [TARGET], rid_b: [other]})
        self.assertEqual(sorted(s["fleet_by_origin"]), sorted([rid_a, rid_b]))
        self.assertEqual(rec_c["reuse"]["n_points"], 2)
        self.assertTrue(all("reused_from" not in s["points"][c] for c in gaps))
        self.assertEqual(rec_c["reuse"]["by_origin"][rid_a]["point_combos"][self.COMBO], [TARGET])
        self.assertEqual(rec_c["reuse"]["by_origin"][rid_b]["point_combos"][self.COMBO], [other])
        self.assertIn(f"klt-sim-corner (`{rid_a}`: 1 corner(s))", md_c)
        self.assertIn(f"(`{rid_b}`: 1 corner(s))", md_c)

    def test_a_mixed_source_combo_reused_whole_keeps_naming_each_collecting_record(self):
        rid, rec, _ = self._rec(self._corner_run("pass"))
        shutil.rmtree(self.build / "corner-run")
        time.sleep(1.1)  # a record id is stamped to the second
        run = self._corner_run("pass")
        (run / self.COMBO / "report.json").unlink()  # nothing of this request ran: the combo is reused whole from the successor
        rid2, rec2, md2 = self._rec(run, reuse=rid)
        s = rec2["summary"][self.COMBO]
        src = json.loads((self.exp / "records" / f"{SRC}.json").read_text())["summary"][self.COMBO]
        self.assertEqual(s["reused_from"], rid)
        self.assertEqual(s["reused_by_origin"], {SRC: self.OTHERS, rid: [TARGET]})
        by = rec2["reuse"]["by_origin"]
        self.assertEqual(by[SRC]["point_combos"][self.COMBO], self.OTHERS)  # the 44 stay SRC's, not the successor's
        self.assertEqual(by[rid]["point_combos"][self.COMBO], [TARGET])
        self.assertNotIn(self.COMBO, by[rid]["combos"])
        self.assertEqual(sorted(rec2["reuse"]["fleet"][self.COMBO]), sorted([SRC, rid]))
        self.assertEqual(rec2["reuse"]["fleet"][self.COMBO][SRC]["job_id"], src["fleet"]["job_id"])
        self.assertEqual(rec2["reuse"]["fleet"][self.COMBO][rid]["job_id"], "klt-sim-corner")
        self.assertIn(f"{self.COMBO}=klt-sim-corner (`{rid}`: 1 corner(s)) + {src['fleet']['job_id']} (`{SRC}`: 44 corner(s))", md2)
        self.assertIn(f"{self.COMBO} (44 of its 45 grades)", md2)
        self.assertEqual({p["reused_from"] for c, p in s["points"].items() if c != TARGET}, {SRC})

    def test_the_reported_count_of_a_reused_export_matches_the_record_s_own(self):
        rid, rec, _ = self._rec(self._corner_run("aborted"))
        self.assertEqual(rec["bounded_waveforms"]["waveform_outcomes"][self.COMBO]["reported"], 1)
        self.assertEqual(rss.reused_export(rec, self.COMBO)["reported_corners"], 1)  # not the 45 of the combo's grid
        self.assertEqual(rss.reused_export(rec, self.COMBO)["grid_corners"], 45)
        rec.get("bounded_waveforms", {}).clear()
        self.assertEqual(rss.reused_export(rec, self.COMBO)["reported_corners"], 1)  # an older record: read from its own points
        shutil.rmtree(self.build / "corner-run")
        time.sleep(1.1)
        run = self._corner_run("aborted")
        (run / self.COMBO / "report.json").unlink()  # reused whole from the successor: its one reported row is still one
        rid2, rec2, _ = self._rec(run, reuse=rid)
        self.assertEqual(rec2["reuse"]["by_origin"][rid]["waveform_export"][self.COMBO]["reported_corners"], 1)

    def _endpoint_case(self, edit):
        run = self._corner_run("pass")
        doc = wave_doc(ptat=1.9)
        edit(doc)
        rss.sim_common.write_wave_fixture(run / self.COMBO / f"{TARGET}.json", doc)
        rid, rec, md = self._rec(run)
        self.assertEqual(rec["summary"][self.COMBO]["points"][TARGET]["status"], "nonconverged")
        self.assertEqual(rec["acceptance"], "partial")
        self.assertTrue((self.exp / "records" / f"{rid}.md").is_file())  # the pair is complete: the twin and the Markdown
        return rec, md

    def test_a_one_sample_waveform_is_ungraded_and_the_pair_is_written(self):
        rec, md = self._endpoint_case(lambda d: d.update(points=d["points"][:1]))
        self.assertIsNone(rec["summary"][self.COMBO]["ungraded"][TARGET]["waveform_end"]["min_dt"])
        self.assertIn("no timestep: fewer than two rows", md)

    def test_a_waveform_without_a_time_column_is_ungraded_and_the_pair_is_written(self):
        def no_time(d):
            d["variables"] = d["variables"][1:]
            d["points"] = [r[1:] for r in d["points"]]
        rec, md = self._endpoint_case(no_time)
        self.assertNotIn("waveform_end", rec["summary"][self.COMBO]["ungraded"][TARGET])
        self.assertNotIn("ended early", md)

    def test_an_interior_nan_with_a_finite_end_at_tstop_is_not_called_an_early_end(self):
        rec, md = self._endpoint_case(lambda d: d["points"][5].__setitem__(1, float("nan")))
        self.assertNotIn("waveform_end", rec["summary"][self.COMBO]["ungraded"][TARGET])
        self.assertIn("non-finite samples", rec["summary"][self.COMBO]["points"][TARGET]["reason"])
        self.assertNotIn("ended early", md)

    def _widen_request(self, run, **axes):
        """Rewrite the saved request's corner axes (the report keeps its one returned row)."""
        req_path = run / self.COMBO / "request.json"
        req = json.loads(req_path.read_text())
        req["corners"].update(axes)
        req_path.write_text(json.dumps(req))

    def test_a_requested_corner_the_report_omits_is_not_credited_as_collected(self):
        run = self._corner_run("pass")
        self._widen_request(run, temperature_c=[-40, 27])
        omitted = "ff_27c_2.97v"
        rid_a, rec, md = self._rec(run)
        s = rec["summary"][self.COMBO]
        self.assertEqual(s["targeted"]["requested"], sorted([TARGET, omitted]))  # both stay in requested coverage
        self.assertEqual(s["reused_points"]["collected"], [TARGET])  # only the returned row is collected
        self.assertEqual(s["reused_points"]["requested"], sorted([TARGET, omitted]))
        self.assertEqual(s["points"][omitted]["status"], "missing")
        self.assertNotIn("reused_from", s["points"][omitted])
        self.assertEqual(rec["bounded_waveforms"]["waveform_outcomes"][self.COMBO]["reported"], 1)
        self.assertIn("came back with no row", md)
        # a later whole-combo reuse of that record keeps the omission: no job is credited with the omitted corner
        shutil.rmtree(self.build / "corner-run")
        time.sleep(1.1)  # a record id is stamped to the second
        _, rec_b, _ = self._rec(self._corner_run("pass"), reuse=rid_a)
        self.assertEqual(rec_b["summary"][self.COMBO]["points"][omitted]["status"], "missing")
        self.assertNotIn("reused_from", rec_b["summary"][self.COMBO]["points"][omitted])

    def test_a_row_for_a_corner_the_request_never_declared_is_refused(self):
        run = self._corner_run("pass")  # the report row is ff / -40 C / 2.97 V
        self._widen_request(run, process=["tt"], temperature_c=[27], supply_v={"vset": [3.3]})
        with self.assertRaises(SystemExit) as cm:
            self._record(run)
        self.assertIn(TARGET, str(cm.exception))
        self.assertIn("did not declare", str(cm.exception))

    def _reuse_whole(self, prev):
        """A record of a run whose report is gone, so the combo is reused whole from `prev`."""
        shutil.rmtree(self.build / "corner-run", ignore_errors=True)
        time.sleep(1.1)  # a record id is stamped to the second
        run = self._corner_run("pass")
        (run / self.COMBO / "report.json").unlink()
        return self._rec(run, reuse=prev)

    def test_two_whole_combo_reuses_keep_an_omitted_corner_uncovered(self):
        run = self._corner_run("pass")
        self._widen_request(run, temperature_c=[-40, 27])
        omitted = "ff_27c_2.97v"
        rid_a, _, _ = self._rec(run)
        rid_b, rec_b, _ = self._reuse_whole(rid_a)
        rid_c, rec_c, md_c = self._reuse_whole(rid_b)
        for rec in (rec_b, rec_c):
            pt = rec["summary"][self.COMBO]["points"][omitted]
            self.assertEqual(pt["status"], "missing")
            self.assertNotIn("reused_from", pt)
        self.assertEqual(rec_c["reuse"]["n_points"], rec_b["reuse"]["n_points"])  # the omitted corner is never counted as inherited
        self.assertEqual(rec_c["summary"][self.COMBO]["reused_by_origin"], rec_b["summary"][self.COMBO]["reused_by_origin"])
        self.assertNotIn(omitted, sum(rec_c["summary"][self.COMBO]["reused_by_origin"].values(), []))

    def test_a_retry_that_returned_no_rows_is_not_named_as_the_job_behind_the_inherited_grades(self):
        src = json.loads((self.exp / "records" / f"{SRC}.json").read_text())
        run = self._corner_run("pass")
        rp = run / self.COMBO / "report.json"
        rep = json.loads(rp.read_text())
        rep["corners"] = []
        rp.write_text(json.dumps(rep))
        rid_a, rec_a, _ = self._rec(run)
        self.assertEqual(rec_a["summary"][self.COMBO]["reused_points"]["n"], 44)
        _, rec_b, md_b = self._reuse_whole(rid_a)
        s = rec_b["summary"][self.COMBO]
        job = src["summary"][self.COMBO]["fleet"]["job_id"]
        self.assertEqual(s["fleet_by_origin"][SRC]["job_id"], job)  # the record that collected the 44 grades, not the empty retry
        self.assertNotIn("klt-sim-corner", md_b)
        self.assertIn(job, md_b)

    def test_a_returned_row_off_the_declared_supply_is_refused_though_its_display_id_matches(self):
        run = self._corner_run("pass")
        rp = run / self.COMBO / "report.json"
        rep = json.loads(rp.read_text())
        rep["corners"][0]["supply_v"]["vset"] = 2.974  # displays as `2.97v`, the declared corner's id
        rp.write_text(json.dumps(rep))
        with self.assertRaises(SystemExit) as cm:
            self._record(run)
        self.assertIn("coordinates are not the declared ones", str(cm.exception))

    def test_a_saved_request_off_the_declared_supply_is_refused_though_row_and_request_agree(self):
        run = self._corner_run("pass")
        for name in ("request.json", "report.json"):
            p = run / self.COMBO / name
            doc = json.loads(p.read_text())
            if name == "request.json":
                doc["corners"]["supply_v"]["vset"] = [2.974]  # displays as `2.97v`
            else:
                doc["corners"][0]["supply_v"]["vset"] = 2.974
            p.write_text(json.dumps(doc))
        with self.assertRaises(SystemExit) as cm:
            self._record(run)
        self.assertIn("off the declared grid", str(cm.exception))
        self.assertEqual(sorted((self.exp / "records").glob("*corner*")), [])

    def test_inherited_jobs_and_engines_are_listed_beside_the_new_one(self):
        other = "tt_27c_3.30v"
        rid_a, _, _ = self._rec(self._corner_run("pass"), reuse=None)  # FF on ngspice-47, job klt-sim-corner
        shutil.rmtree(self.build / "corner-run")
        time.sleep(1.1)
        run = self._corner_run("pass", other)
        rp = run / self.COMBO / "report.json"
        rep = json.loads(rp.read_text())
        rep["environment"]["engine_version"] = "48"
        rep["environment"]["remote"]["job_id"] = "klt-sim-second"
        rp.write_text(json.dumps(rep))
        rid_b, rec_b, md_b = self._rec(run, reuse=rid_a)
        self.assertIn("ngspice-47", md_b)
        self.assertIn("ngspice-48", md_b)
        self.assertIn(f"klt-sim-second (targeted: 1 of 45 corner(s) requested); inherited from klt-sim-corner (`{rid_a}`: 1 corner(s))", md_b)
        self.assertEqual(rec_b["summary"][self.COMBO]["inherited_jobs"]["engine_by_origin"], {rid_a: "47"})

    def test_a_retry_with_no_rows_does_not_set_the_reused_combos_engine_or_job(self):
        run = self._corner_run("pass")
        rp = run / self.COMBO / "report.json"
        rep = json.loads(rp.read_text())
        rep["corners"] = []
        rep["environment"]["engine_version"] = "48"
        rep["environment"]["remote"]["runner_klt_version"] = "9.9.9"
        rp.write_text(json.dumps(rep))
        rid_a, _, _ = self._rec(run)
        _, rec_b, md_b = self._reuse_whole(rid_a)
        s = rec_b["summary"][self.COMBO]
        self.assertNotEqual(s["fleet"]["job_id"], "klt-sim-corner")
        self.assertNotEqual(s["ngspice_engine_version"], "48")
        self.assertNotIn("ngspice-48", rec_b["pdk"].get("fleet_ngspice", ""))
        self.assertNotIn("ngspice-48", md_b)
        self.assertNotIn("9.9.9", md_b)

    def test_a_resume_of_a_whole_grid_submission_refuses_a_corner_even_without_its_request_file(self):
        run = self.build / "history-run"
        (run / self.COMBO).mkdir(parents=True)
        (run / "run.json").write_text(json.dumps({"run_id": "history-run", "combos": [["en-delayed", "trtol7"]], "corners": None,
                                                  "submit_results": [{"combo": self.COMBO, "exit": 0, "status": "pass"}]}))
        (run / self.COMBO / "report.json").write_text(json.dumps({"corners": [{"process": "ff", "temperature_c": -40,
                                                                                 "supply_v": {"vset": 2.97}, "status": "pass"}]}))
        self.assertIsNone(rss.requested_corners(run, self.COMBO))
        with mock.patch.object(rss.sim_common, "report_usable", return_value=True), \
                mock.patch.object(rss.sim_common, "open_run", return_value=("history-run", run, rss.datetime.now(rss.timezone.utc))), \
                mock.patch.object(rss.evidence_store, "preflight_or_exit"), \
                mock.patch.object(rss.sim_common, "refuse_unsubmittable"), \
                mock.patch.object(rss.cr, "git_state", return_value={"sha": "abc1234", "branch": "b", "dirty": False}):
            args = argparse.Namespace(run_id="history-run", resume=True, scenario=["en-delayed"], variant=["trtol7"], jobs=1,
                                      allow_dirty=False, dut_snapshot=None, waveform_vectors=None, corner=["tt_27c_3.3v"],
                                      wait_for_capacity=600)
            with self.assertRaises(SystemExit) as cm:
                rss.cmd_run(args)
        self.assertIn("nothing is submitted", str(cm.exception))

    def test_a_resume_naming_a_corner_absent_from_the_retained_report_is_not_skipped_when_history_is_interrupted(self):
        run = self.build / "interrupted-run"
        (run / self.COMBO).mkdir(parents=True)
        (run / "run.json").write_text(json.dumps({"run_id": "interrupted-run", "combos": [["en-delayed", "trtol7"]], "corners": None}))  # no submit_results
        (run / self.COMBO / "report.json").write_text(json.dumps({"corners": [{"process": "ff", "temperature_c": -40,
                                                                                 "supply_v": {"vset": 2.97}, "status": "pass"}]}))
        with mock.patch.object(rss.sim_common, "report_usable", return_value=True), \
                mock.patch.object(rss.sim_common, "open_run", return_value=("interrupted-run", run, rss.datetime.now(rss.timezone.utc))), \
                mock.patch.object(rss.evidence_store, "preflight_or_exit"), \
                mock.patch.object(rss.sim_common, "refuse_unsubmittable"), \
                mock.patch.object(rss.cr, "git_state", return_value={"sha": "abc1234", "branch": "b", "dirty": False}):
            args = argparse.Namespace(run_id="interrupted-run", resume=True, scenario=["en-delayed"], variant=["trtol7"], jobs=1,
                                      allow_dirty=False, dut_snapshot=None, waveform_vectors=None, corner=["tt_27c_3.30v"],
                                      wait_for_capacity=600)
            with self.assertRaises(SystemExit) as cm:
                rss.cmd_run(args)
        self.assertIn("nothing is submitted", str(cm.exception))
        self.assertIn("tt_27c_3.30v", str(cm.exception))

    def test_a_resume_of_a_historical_run_with_a_matching_retained_report_refuses_before_touching_run_json(self):
        """Skipping would append a targeted invocation with no submission history, which `record` then refuses; a 2.974 V row
        must not pass for the 2.97 V target through the rounded display id either."""
        for vset in (2.97, 2.974):
            with self.subTest(vset=vset):
                run = self.build / f"hist-{vset}"
                (run / self.COMBO).mkdir(parents=True)
                (run / "run.json").write_text(json.dumps({"run_id": run.name, "combos": [["en-delayed", "trtol7"]], "corners": None}))
                (run / self.COMBO / "report.json").write_text(json.dumps({"corners": [{"process": "ff", "temperature_c": -40,
                                                                                         "supply_v": {"vset": vset}, "status": "pass"}]}))
                before = (run / "run.json").read_text()
                with mock.patch.object(rss.sim_common, "report_usable", return_value=True), \
                        mock.patch.object(rss.sim_common, "open_run", return_value=(run.name, run, rss.datetime.now(rss.timezone.utc))), \
                        mock.patch.object(rss.evidence_store, "preflight_or_exit"), \
                        mock.patch.object(rss.sim_common, "refuse_unsubmittable"), \
                        mock.patch.object(rss.cr, "git_state", return_value={"sha": "abc1234", "branch": "b", "dirty": False}):
                    args = argparse.Namespace(run_id=run.name, resume=True, scenario=["en-delayed"], variant=["trtol7"], jobs=1,
                                              allow_dirty=False, dut_snapshot=None, waveform_vectors=None, corner=[TARGET],
                                              wait_for_capacity=600)
                    with self.assertRaises(SystemExit) as cm:
                        rss.cmd_run(args)
                self.assertIn("nothing is submitted", str(cm.exception))
                self.assertEqual((run / "run.json").read_text(), before)

    def test_a_missing_request_is_recovered_from_the_run_history(self):
        run = self._corner_run("pass")
        (run / self.COMBO / "request.json").unlink()
        _, rec, _ = self._rec(run)
        s = rec["summary"][self.COMBO]
        self.assertEqual(s["reused_points"]["n"], 44)  # the one-corner target is still one corner, not the whole grid
        self.assertEqual(s["targeted"]["requested"], [TARGET])

    def test_a_targeted_run_whose_selection_cannot_be_recovered_is_refused(self):
        run = self._corner_run("pass")
        (run / self.COMBO / "request.json").unlink()
        meta = json.loads((run / "run.json").read_text())
        meta.pop("submit_results")
        (run / "run.json").write_text(json.dumps(meta))
        with self.assertRaises(SystemExit) as cm:
            self._record(run)
        self.assertIn("targeted specific corners", str(cm.exception))

    def _interrupted_retarget(self, older_corners, newer):
        """An older completed submission of the combo, then an invocation with another target interrupted before it saved submit_results."""
        shutil.rmtree(self.build / "corner-run", ignore_errors=True)  # one run per subtest
        run = self._corner_run("pass")
        (run / self.COMBO / "request.json").unlink()
        meta = json.loads((run / "run.json").read_text())
        meta["submit_results"][0].pop("corners")
        if older_corners:
            meta["submit_results"][0]["corners"] = older_corners
        meta["resumes"] = [{"started_utc": "2026-12-20T12:00:00Z", "git": meta["git"], "klt_client": "klt 0.10.8", "combos": [["en-delayed", "trtol7"]], "corners": newer}]  # no submit_results: interrupted
        (run / "run.json").write_text(json.dumps(meta))
        return run

    def test_an_interrupted_retarget_after_an_older_submission_is_refused_not_read_as_the_older_target(self):
        """The retained report may be the interrupted invocation's: taking the older entry could publish a complete record."""
        for older, newer in (([TARGET], [TARGET, "tt_27c_2.97v"]), (None, [TARGET])):
            with self.subTest(older=older, newer=newer):
                run = self._interrupted_retarget(older, newer)
                with self.assertRaises(SystemExit) as cm:
                    rss.history_corners(run, self.COMBO)
                self.assertIn("which attempt produced the retained report", str(cm.exception))
                with self.assertRaises(SystemExit):
                    self._record(run)

    def test_an_interrupted_invocation_with_the_same_target_keeps_the_older_submission_s_selection(self):
        run = self._interrupted_retarget([TARGET], [TARGET])
        self.assertEqual(rss.history_corners(run, self.COMBO), {TARGET})

    def test_an_errored_later_attempt_after_an_older_submission_is_refused_not_read_as_the_older_target(self):
        """The errored attempt may have published its report before the receipt write failed: its target is uncertain."""
        run = self._interrupted_retarget([TARGET], [TARGET, "tt_27c_2.97v"])
        meta = json.loads((run / "run.json").read_text())
        meta["resumes"][0]["submit_results"] = [{"combo": self.COMBO, "error": "OSError('receipt')"}]
        (run / "run.json").write_text(json.dumps(meta))
        with self.assertRaises(SystemExit) as cm:
            rss.history_corners(run, self.COMBO)
        self.assertIn("which attempt produced the retained report", str(cm.exception))
        with self.assertRaises(SystemExit):
            self._record(run)

    def test_an_errored_later_attempt_with_the_same_target_keeps_the_older_selection(self):
        run = self._interrupted_retarget([TARGET], [TARGET])
        meta = json.loads((run / "run.json").read_text())
        meta["resumes"][0]["submit_results"] = [{"combo": self.COMBO, "error": "OSError('receipt')"}]
        (run / "run.json").write_text(json.dumps(meta))
        self.assertEqual(rss.history_corners(run, self.COMBO), {TARGET})

    def test_a_wholly_inherited_combo_does_not_consult_an_ambiguous_history_and_leaves_no_orphans(self):
        run = self._interrupted_retarget([TARGET], [TARGET, "tt_27c_2.97v"])
        (run / self.COMBO / "report.json").unlink()
        rid = self._record(run)  # the whole combo is the predecessor's: no request of this run is read, nothing refuses
        rec = json.loads((self.exp / "records" / f"{rid}.json").read_text())
        self.assertEqual(rec["summary"][self.COMBO]["reused_from"], SRC)
        self.assertTrue((self.exp / "records" / f"{rid}.md").is_file())

    def test_a_full_grid_run_with_no_saved_request_is_still_read_as_the_whole_grid(self):
        self.assertIsNone(rss.history_corners(self.build / "nowhere", self.COMBO))
        self.assertFalse(rss.unrecoverable_target(self.build / "nowhere", self.COMBO))


if __name__ == "__main__":
    unittest.main()
