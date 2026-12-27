#!/usr/bin/env python3
"""Targeted tests for sim/brownout-top (issue #116).  No simulation, standard library only.

    python3 sim/brownout-top/selftest/test_brownout.py
"""

from __future__ import annotations

import errno
import fcntl
import argparse
import contextlib
import datetime as _dt
import functools
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import brownout_checker as bc  # noqa: E402
import run_brownout_campaign as rb  # noqa: E402
from klt_fixture import into_receipt  # noqa: E402  -- sim/bin, which the runner just put on sys.path

MAN = json.loads((HERE.parent / "experiment.json").read_text())


def _fake_store():
    """Hermetic stand-in for the artifact store (no broker, no klt) and for the host PDK lookup
    (cmd_record resolves $PDK_ROOT/sky130A, absent on CI). The fail-closed behavior itself
    is tested separately (test_record_fails_closed_without_broker) against the real preflight."""
    def store(bench, record_id, stage_dir):
        return (rb.REPO_ROOT / "manifests" / "artifacts" / f"{bench}-{record_id}.manifest.json",
                rb.REPO_ROOT / "manifests" / "artifacts" / f"{bench}-{record_id}.summary.md")
    stack = contextlib.ExitStack()
    stack.enter_context(mock.patch.object(rb.evidence_store, "preflight_or_exit", return_value=None))
    stack.enter_context(mock.patch.object(rb.evidence_store, "store_or_exit", side_effect=store))
    fake_pdk = SimpleNamespace(variant="sky130A", installed_commit="0" * 40, matches_pin=True)
    stack.enter_context(mock.patch.object(rb.cr, "resolve_pdk", return_value=fake_pdk))
    return stack


class CheckerCases(unittest.TestCase):
    def test_every_synthetic_case(self):
        for r in bc.run_selftest():
            with self.subTest(r["case"]):
                self.assertTrue(r["ok"], r)

    def test_case_coverage_matches_issue_test_plan(self):
        names = {r["case"] for r in bc.run_selftest()}
        for need in ("recovery_ok", "missed_assertion", "premature_release", "truncated_observation", "sparse_samples", "nonphysical_node",
                     "missing_current_channel", "nodip_control_ok", "unready_baseline"):
            self.assertIn(need, names)

    def test_committed_fixtures_regrade_from_disk(self):
        import gzip
        for name, want in (("recovery_ok", "PASS"), ("missed_assertion", "FAIL")):
            with gzip.open(HERE / f"{name}.wave.json.gz", "rt") as fh:
                doc = json.load(fh)
            cols = {v["name"]: [row[i] for row in doc["points"]] for i, v in enumerate(doc["variables"])}
            for n in bc.PHYS_NODES:
                cols.setdefault(n, [0.5] * len(cols["time"]))
            self.assertEqual(bc.analyze(cols, 3.3, doc["stimulus"], bc.T_OBS_REF)["verdict"], want)

    def test_no_waveform_is_error_and_nonphysical_cannot_pass(self):
        self.assertEqual(bc.analyze(None, 3.3, bc.REF_ST, bc.T_OBS_REF)["verdict"], "ERROR")
        w, st = bc.synth(bad_node=("v(xdut.xtemp.nb)", -50.0))
        res = bc.analyze(w, 3.3, st, bc.T_OBS_REF)
        self.assertEqual(res["verdict"], "NONPHYSICAL")

    def test_wrong_bias_sign_is_nonphysical(self):
        w, st = bc.synth()
        w[bc.I_DELIVERED] = [-x for x in w[bc.I_DELIVERED]]  # negative delivered current = sign-convention violation
        self.assertEqual(bc.analyze(w, 3.3, st, bc.T_OBS_REF)["verdict"], "NONPHYSICAL")

    def test_unready_baseline_is_unresolved_not_fail(self):
        w, st = bc.synth(behavior="no_baseline")
        res = bc.analyze(w, 3.3, st, bc.T_OBS_REF)
        self.assertEqual(res["verdict"], "UNRESOLVED")
        self.assertFalse(res["baseline"]["ok"])
        self.assertEqual(res["fail_codes"], [])

    def test_stored_trace_is_the_frozen_six_columns_and_triggers(self):
        """What keeps a committed row (issue #826): time, VDD, RESETn, POR_RAW, the IBIAS node and the delivered bias;
        any voltage >= 2 mV, the bias >= 2 % of its peak absolute value (1e-12 A when it carries none), or 1 ms."""
        def ref(w):
            cols = [w["time"], w["v(vdd)"], w["v(resetn)"], w["v(xdut.por_raw)"], w["v(xdut.ibias)"], list(w[bc.I_DELIVERED])]
            return rb.sim_common.decimate(cols, 1e-3, [None, 2e-3, 2e-3, 2e-3, 2e-3, 0.02 * max(abs(x) for x in cols[5]) or 1e-12])
        for name, (build, _, _) in bc.selftest_cases().items():
            if name != "missing_current_channel":
                w, _ = build()
                with self.subTest(name):
                    self.assertEqual(bc.compress(w), ref(w))
        n = 4000
        flat = {"time": [i * 10e-6 for i in range(n)], "v(vdd)": [3.3] * n, "v(resetn)": [3.3] * n, "v(xdut.por_raw)": [3.3] * n,
                "v(xdut.ibias)": [0.85] * n, bc.I_DELIVERED: [0.0] * n}
        rows = bc.compress(flat)  # no delivered current at all: the fallback trigger keeps the ends and one row per ms, not all 4000
        self.assertEqual((len(rows), rows[0][0], rows[-1][0]), (41, 0.0, flat["time"][-1]))
        self.assertEqual(rows, ref(flat))
        times = [i * 10e-6 for i in range(100)]
        still = {"time": times, "v(vdd)": [3.3] * 100, "v(resetn)": [3.3] * 100, "v(xdut.por_raw)": [3.3] * 100, "v(xdut.ibias)": [0.85] * 100,
                 bc.I_DELIVERED: [5e-6] * 100}
        every_other = [t for i, t in enumerate(times) if i % 2 == 0 or i == 99]
        for label, over in (("vdd", {"v(vdd)": [3.3 - 1.4e-3 * i for i in range(100)]}), ("delivered_bias", {bc.I_DELIVERED: [5e-6 * (1 - 0.012 * i) for i in range(100)]})):
            with self.subTest(label):  # the one moving column reaches its trigger every second sample; nothing else ever does
                w = {**still, **over}
                self.assertEqual(bc.compress(w), ref(w))
                self.assertEqual([r[0] for r in bc.compress(w)], every_other)

    def test_trace_setup_appends_extra_columns_behind_the_six_with_their_triggers(self):
        w, _ = bc.synth()
        g, i = [0.0] * 50 + [0.5] * 50, [1e-6] * 100
        cols, th = bc.trace_setup(w, [(g, 0.01), (i, 4e-8)])
        self.assertEqual(cols, [w["time"], w["v(vdd)"], w["v(resetn)"], w["v(xdut.por_raw)"], w["v(xdut.ibias)"], list(w[bc.I_DELIVERED]), g, i])
        self.assertEqual(th, [None, 2e-3, 2e-3, 2e-3, 2e-3, 0.02 * max(abs(x) for x in w[bc.I_DELIVERED]), 0.01, 4e-8])
        self.assertEqual(bc.trace_setup(w), (cols[:6], th[:6]))


class StimulusAxes(unittest.TestCase):
    base = dict(bc.REF_ST)

    def tl(self, vf=3.3, **kw):
        return bc.timeline(vf, {**self.base, **kw})

    def test_edges_derive_from_excursion_over_slew(self):
        t = self.tl()
        self.assertAlmostEqual(t["t_fall"] * self.base["sf"], 3.3 - self.base["vlow"])
        self.assertAlmostEqual(t["t_rec"] * self.base["sr"], 3.3 - self.base["vlow"])

    def test_axes_are_independent(self):
        ref = self.tl()
        hold = self.tl(th=1e-3)
        self.assertEqual((hold["t_fall"], hold["t_rec"]), (ref["t_fall"], ref["t_rec"]))
        self.assertAlmostEqual(hold["t_rec_start"] - ref["t_rec_start"], 1e-3 - self.base["th"])
        sr = self.tl(sr=1e3)
        self.assertEqual((sr["t_fall"], sr["t_rec_start"]), (ref["t_fall"], ref["t_rec_start"]))
        self.assertNotEqual(sr["t_rec"], ref["t_rec"])
        sf = self.tl(sf=1e3)
        self.assertEqual(sf["t_rec"], ref["t_rec"])
        self.assertNotEqual(sf["t_fall"], ref["t_fall"])

    def test_starting_supply_does_not_couple_into_slew(self):
        st = dict(self.base)
        for vf in (2.97, 3.3, 3.63):
            t0, dt = st["t0"], 1e-7
            slope_fall = (bc.vdd_expected(t0 + 2 * dt, vf, st) - bc.vdd_expected(t0 + dt, vf, st)) / dt
            self.assertAlmostEqual(slope_fall / -st["sf"], 1.0, places=6)
            tr = bc.timeline(vf, st)["t_rec_start"]
            slope_rec = (bc.vdd_expected(tr + 2 * dt, vf, st) - bc.vdd_expected(tr + dt, vf, st)) / dt
            self.assertAlmostEqual(slope_rec / st["sr"], 1.0, places=6)
            tl = bc.timeline(vf, st)
            self.assertAlmostEqual(bc.vdd_expected(tl["t_fall_end"] + st["th"] / 2, vf, st), st["vlow"], places=9)
            self.assertAlmostEqual(bc.vdd_expected(tl["t_rec_end"] + 1e-3, vf, st), vf, places=9)

    def test_control_has_no_dip(self):
        st = {**self.base, "vlow": 99.0}
        self.assertTrue(bc.timeline(3.3, st)["control"])
        for x in (0.0, 0.019, 0.0205, 0.03):
            self.assertAlmostEqual(bc.vdd_expected(x, 3.3, st), min(3.3, st["rup"] * x), places=12)


class Matrix(unittest.TestCase):
    def test_declared_counts(self):
        reqs = rb.plan_requests(MAN)
        g = MAN["grid"]
        cube = len(g["floors_v"]) * len(g["holds_s"]) * len(g["fall_slews_v_per_s"])
        self.assertEqual(len(reqs), cube + len(g["recovery_variants_v_per_s"]) + 1)
        self.assertEqual(rb.declared_counts(MAN), {"requests": 21, "points_per_request": 45, "points": 945})
        self.assertEqual(len(rb.corners_of(MAN)), 45)
        self.assertEqual(sum(1 for r in reqs if r["kind"] == "control"), 1)
        self.assertEqual(len({r["tag"] for r in reqs}), len(reqs))

    def test_each_axis_level_present_and_independent(self):
        cube = [r for r in rb.plan_requests(MAN) if r["kind"] == "cube"]
        g = MAN["grid"]
        self.assertEqual({r["vlow"] for r in cube}, set(g["floors_v"]))
        self.assertEqual({r["th"] for r in cube}, set(g["holds_s"]))
        self.assertEqual({r["sf"] for r in cube}, set(g["fall_slews_v_per_s"]))
        self.assertEqual(len({(r["vlow"], r["th"], r["sf"]) for r in cube}), len(cube))

    def test_request_axes_and_tmax(self):
        for r in rb.plan_requests(MAN):
            req = rb.build_request(r, MAN, "batch")
            self.assertEqual(req["backend"], "batch")
            self.assertEqual(len(req["corners"]["process"]) * len(req["corners"]["supply_v"]["vset"]) * len(req["corners"]["temperature_c"]), 45)
            self.assertLessEqual(rb.tmax_of(r, MAN), 10e-6)
            if r["kind"] != "control":
                self.assertLessEqual(rb.tmax_of(r, MAN), r["th"] / 6 + 1e-15)
                # the simulator step bound must satisfy the checker's sample-gap requirement at every supply
                for vf in MAN["corners"]["supply_v"]:
                    self.assertLess(rb.tmax_of(r, MAN), bc.required_max_dt(vf, rb.stim_of(r)) + 1e-15)

    def test_netlist_carries_only_params_no_design_edits(self):
        r = rb.plan_requests(MAN)[0]
        text = rb.build_netlist("* head\n", r)
        self.assertIn(rb.DUT_NETLIST.read_text().splitlines()[3], text)
        self.assertIn("XMN1 PDN IBIAS VSS VSS sky130_fd_pr__nfet_g5v0d10v5 L=20 W=0.42", text)
        self.assertIn(f"vlow={r['vlow']:g}", text)


class Accounting(unittest.TestCase):
    def test_unsubmitted_points_are_not_covered_never_pass(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            r = rb.plan_requests(MAN)[0]
            res = rb.analyze_request(r, run_dir, MAN, run_dir / "corners", write=False)
            self.assertEqual(len(res["points"]), 45)
            self.assertTrue(all(p["outcome"] == "NOT_COVERED" for p in res["points"]))
            summ = rb.summarize(res["points"])
            self.assertEqual(summ["total"]["NOT_COVERED"], 45)
            self.assertEqual(summ["total"]["PASS"], 0)

    def test_refused_report_without_corners_is_not_covered(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            r = rb.plan_requests(MAN)[0]
            jobs = rb.plan_jobs(MAN, r)
            for j in jobs:  # every declared job of the request was refused by the fleet
                rb.job_dir(run_dir, r, j).mkdir(parents=True)
                (rb.job_dir(run_dir, r, j) / "report.json").write_text(json.dumps({"status": "error", "error": {"message": "fleet capacity refused"}}))
            res = rb.analyze_request(r, run_dir, MAN, run_dir / "corners", write=False)
            self.assertEqual({p["outcome"] for p in res["points"]}, {"NOT_COVERED"})
            self.assertEqual(len(res["info"]["jobs"]), len(jobs))
            self.assertTrue(all("capacity" in j["outcome"] for j in res["info"]["jobs"]))
            self.assertEqual(res["info"]["job_id"], [])  # no job reached the fleet
            fails = rb.submit_failures([res["info"]])
            self.assertEqual(len(fails), len(jobs))
            self.assertEqual({f["job"] for f in fails}, {j["job"] for j in jobs})

    def test_klu_announcement_captured_from_runner_log(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            r = rb.plan_requests(MAN)[0]
            job = next(j for j in rb.plan_jobs(MAN, r) if ("tt", 27, 3.3) in j["corners"])
            d = rb.job_dir(run_dir, r, job)
            d.mkdir(parents=True)
            log = d / "ng.log"
            log.write_text("Circuit: tb\nUsing KLU as Direct Linear Solver\nngspice-46 done\n")
            (d / "report.json").write_text(json.dumps({
                "status": "ok", "environment": {"remote": {"job_id": "j1", "elapsed_seconds": 1.0}},
                "corners": [{"process": "tt", "supply_v": {"vset": 3.3}, "temperature_c": 27, "status": "error", "runtime_s": 1.0,
                             "artifacts": {"log": str(log)}, "diagnostics": [], "measurements": []}]}))
            res = rb.analyze_request(r, run_dir, MAN, run_dir / "corners", write=False)
            graded = [p for p in res["points"] if p["id"] == "tt_27c_3.30v"]
            self.assertEqual(len(graded), 1)
            self.assertEqual(graded[0]["outcome"], "ERROR")  # no waveform: never graded
            self.assertTrue(graded[0]["netlist_klu_announced"])
            self.assertEqual((graded[0]["job"], graded[0]["job_id"]), (job["job"], "j1"))  # provenance: the job that ran it
            self.assertEqual(sum(p["outcome"] == "NOT_COVERED" for p in res["points"]), 44)

    def test_graded_corner_writes_its_trace_and_log_and_the_rest_stay_not_covered(self):
        import gzip
        with gzip.open(HERE / "recovery_ok.wave.json.gz", "rt") as fh:
            r = {**rb.plan_requests(MAN)[0], **json.load(fh)["stimulus"]}  # the fixture's own dip: its waveform grades PASS
        with tempfile.TemporaryDirectory() as td:
            run_dir, corners_dir = Path(td), Path(td) / "corners"
            job = next(j for j in rb.plan_jobs(MAN, r) if ("tt", 27, 3.3) in j["corners"])  # the declared job that owns this point
            d = rb.job_dir(run_dir, r, job)
            d.mkdir(parents=True)
            netlist = rb.build_netlist("* head\n", r)
            (d / "netlist.spice").write_text(netlist)
            deck, log = d / "corner.spice", d / "ng.log"
            deck.write_text(".temp 27\n.include netlist.spice\n")
            log.write_text("Using KLU as Direct Linear Solver\nngspice-46 done\n")
            (d / "report.json").write_text(json.dumps({
                "status": "ok", "environment": {"netlist_sha256": hashlib.sha256(netlist.encode()).hexdigest(), "request_id": "req-1", "remote": {"job_id": "klt-sim-1", "state": "done"}},
                "corners": [{"process": "tt", "supply_v": {"vset": 3.3}, "temperature_c": 27, "status": "ok", "runtime_s": 1.0,
                             "artifacts": {"waveform": str(HERE / "recovery_ok.wave.json.gz"), "log": str(log), "deck": str(deck)},
                             "diagnostics": [{"severity": "warning", "code": "ngspice_warn", "message": f"under {run_dir}"}], "measurements": [{"name": "vdd_min", "value": 1.2}]}]}))
            res = rb.analyze_request(r, run_dir, MAN, corners_dir, write=True)
            row = next(j for j in res["info"]["jobs"] if j["job"] == job["job"])
            self.assertTrue(row["netlist_matches_report"])
            self.assertNotIn("request_id", row)  # the brown-out request record carries no request_id or class key
            self.assertEqual(res["info"]["job_id"], ["klt-sim-1"])
            graded = [p for p in res["points"] if p["id"] == "tt_27c_3.30v"]
            self.assertEqual(len(graded), 1)
            p = graded[0]
            self.assertNotIn("class", p)
            self.assertEqual((p["outcome"], p["netlist_klu_announced"], p["ngspice"], p["measurements"]), ("PASS", True, "ngspice-46", {"vdd_min": 1.2}))
            self.assertEqual(p["diagnostics"], [{"severity": "warning", "code": "ngspice_warn", "message": "under <build>"}])
            self.assertEqual((p["job"], p["job_id"]), (job["job"], "klt-sim-1"))  # provenance: the job that ran it
            self.assertTrue(p["stored_trace"]["agrees_with_full_resolution"])
            rest = [q for q in res["points"] if q["id"] != "tt_27c_3.30v"]
            self.assertEqual(len(rest), 44)
            siblings = [q for q in rest if q["job"] == job["job"]]
            self.assertEqual(len(siblings), len(job["corners"]) - 1)
            self.assertEqual({(q["outcome"], q["reason"], q["job_id"]) for q in siblings}, {("NOT_COVERED", "corner absent from an otherwise returned report", "klt-sim-1")})
            self.assertEqual({(q["outcome"], q["reason"], q["job_id"]) for q in rest if q["job"] != job["job"]}, {("NOT_COVERED", rb.sim_common.NOT_SUBMITTED, None)})
            written = corners_dir / job["job"]
            self.assertEqual(sorted(x.name for x in written.iterdir()), ["tt_27c_3.30v.log", "tt_27c_3.30v.trace.csv.gz"])
            self.assertTrue((written / "tt_27c_3.30v.log").read_text().startswith(
                f"# point: brownout-top {job['job']} tt_27c_3.30v\n# process=tt temp=27C start_supply=3.30V vlow=1.2 hold=0.0001s fall=50000V/s recovery=100000V/s tstop="))
            with gzip.open(written / "tt_27c_3.30v.trace.csv.gz", "rt") as fh:
                self.assertEqual(len(fh.read().splitlines()), p["stored_trace"]["rows"] + 1)
            self.assertFalse((corners_dir / r["tag"]).exists())  # a split request writes under its jobs' names only

    def test_without_a_declared_split_the_request_directory_is_walked_in_place(self):
        man = json.loads(json.dumps(MAN))
        del man["tightened_rerun"]["job_split"]
        with tempfile.TemporaryDirectory() as td:
            run_dir, corners_dir = Path(td), Path(td) / "corners"
            r = rb.plan_requests(man)[0]
            self.assertEqual([j["job"] for j in rb.plan_jobs(man, r)], [None])
            d = run_dir / r["tag"]
            d.mkdir()
            log = d / "ng.log"
            log.write_text("Using KLU as Direct Linear Solver\nngspice-46 done\n")
            (d / "report.json").write_text(json.dumps({
                "status": "ok", "environment": {"remote": {"job_id": "klt-sim-0", "state": "done", "elapsed_seconds": 1.0}},
                "corners": [{"process": "tt", "supply_v": {"vset": 3.3}, "temperature_c": 27, "status": "error", "runtime_s": 1.0,
                             "artifacts": {"log": str(log)}, "diagnostics": [], "measurements": []}]}))
            res = rb.analyze_request(r, run_dir, man, corners_dir, write=False)
            self.assertNotIn("jobs", res["info"])  # the request's own provenance: the layout of every record before the split
            self.assertEqual(res["info"]["job_id"], "klt-sim-0")
            got = {p["id"]: p for p in res["points"]}
            self.assertEqual((len(got), got["tt_27c_3.30v"]["job"], got["tt_27c_3.30v"]["job_id"]), (45, None, "klt-sim-0"))
            self.assertEqual(got["tt_27c_3.30v"]["netlist_klu_announced"], True)
            rest = [q for q in res["points"] if q["id"] != "tt_27c_3.30v"]
            self.assertEqual({(q["outcome"], q["reason"], q["job_id"]) for q in rest}, {("NOT_COVERED", "corner absent from an otherwise returned report", "klt-sim-0")})

    def test_record_id_collision_refuses_overwrite(self):
        fixed = _dt.datetime(2030, 1, 2, 3, 4, 5, tzinfo=_dt.timezone.utc)

        class FixedDT(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            build, here = td / "build", td / "here"
            (build / "run1").mkdir(parents=True)
            (here).mkdir()
            (build / "run1" / "run.json").write_text(json.dumps({"klt_client": "test", "source": {"dirty": False}}))
            gi = {"sha": "abc1234", "sha_full": "abc1234" + "0" * 33, "branch": "t", "dirty": False, "pushed_to_remote": True, "remote_branches": []}
            ns = mock.Mock(run_id="run1", variant=None, compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
            with mock.patch.object(rb, "BUILD", build), mock.patch.object(rb, "HERE", here), mock.patch.object(rb, "datetime", FixedDT), mock.patch.object(rb, "source_state", return_value=gi), _fake_store():
                self.assertEqual(rb.cmd_record(ns), 0)
                rec = json.loads(next((here / "records").glob("*.json")).read_text())
                self.assertEqual(rec["matrix"]["n_points_graded"], 0)
                self.assertEqual(rec["matrix"]["n_points_not_covered"], 945)
                self.assertEqual(rec["summary"]["total"]["PASS"], 0)
                # Fleet PDK: no request reached the fleet, so no job reported a stamp and
                # the record says `unknown` -- never the client-resolved value the old
                # `fleet_pdk_report` key carried (issue #328).
                self.assertEqual(rec["pdk"]["fleet_pdk"], "unknown")
                self.assertEqual((rec["pdk"]["fleet_pdk_jobs"], rec["pdk"]["fleet_pdk_reporting"]), (0, 0))
                self.assertNotIn("fleet_pdk_report", rec["pdk"])
                before = {p: p.read_text() for p in (here / "records").glob("*")}
                with self.assertRaises(SystemExit):
                    rb.cmd_record(ns)
                self.assertEqual(before, {p: p.read_text() for p in (here / "records").glob("*")})

    def _record_env(self, td, gi):
        build, here = td / "build", td / "here"
        (build / "run1").mkdir(parents=True)
        here.mkdir()
        (build / "run1" / "run.json").write_text(json.dumps({"klt_client": "test", "source": {"dirty": False, "sha_full": "a" * 40}}))
        return build, here

    def test_record_refuses_dirty_tree(self):
        with tempfile.TemporaryDirectory() as td:
            gi = {"sha": "abc1234", "sha_full": "b" * 40, "branch": "t", "dirty": True, "pushed_to_remote": True, "remote_branches": []}
            build, here = self._record_env(Path(td), gi)
            ns = mock.Mock(run_id="run1", variant=None, compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
            with mock.patch.object(rb, "BUILD", build), mock.patch.object(rb, "HERE", here), mock.patch.object(rb, "source_state", return_value=gi), _fake_store():
                with self.assertRaises(SystemExit):
                    rb.cmd_record(ns)
            self.assertFalse((here / "records").exists())

    def test_record_refuses_deck_drift_between_submit_and_grading(self):
        with tempfile.TemporaryDirectory() as td:
            gi = {"sha": "abc1234", "sha_full": "b" * 40, "branch": "t", "dirty": False, "pushed_to_remote": True, "remote_branches": []}
            build, here = self._record_env(Path(td), gi)
            ns = mock.Mock(run_id="run1", variant=None, compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
            with mock.patch.object(rb, "BUILD", build), mock.patch.object(rb, "HERE", here), mock.patch.object(rb, "source_state", return_value=gi), \
                    mock.patch.object(rb, "deck_drift", return_value=["design/netlist/temp_por_top.spice"]), _fake_store():
                with self.assertRaises(SystemExit):
                    rb.cmd_record(ns)
            self.assertFalse((here / "records").exists())

    def test_record_fails_closed_without_broker(self):
        with tempfile.TemporaryDirectory() as td:
            gi = {"sha": "abc1234", "sha_full": "b" * 40, "branch": "t", "dirty": False, "pushed_to_remote": True, "remote_branches": []}
            build, here = self._record_env(Path(td), gi)
            ns = mock.Mock(run_id="run1", variant=None, compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
            env = {k: v for k, v in os.environ.items() if k != rb.evidence_store.BROKER_ENV}
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(rb, "BUILD", build), mock.patch.object(rb, "HERE", here), \
                    mock.patch.object(rb, "source_state", return_value=gi):
                with self.assertRaises(SystemExit) as cm:
                    rb.cmd_record(ns)
            self.assertIn(rb.evidence_store.BROKER_ENV, str(cm.exception))
            self.assertFalse((here / "records").exists())

    def test_deck_drift_is_empty_for_identical_commits(self):
        head = subprocess.run(["git", "-C", str(rb.REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.assertEqual(rb.deck_drift(head, head), [])
        self.assertIsNone(rb.deck_drift(None, head))


class SolverVariantDeck(unittest.TestCase):
    """The tightened-deck variant (issue #153): only the declared .options line and the banner may differ."""

    head = "* head\n.options method=gear trtol=50\n.save v(vdd)\n"

    def test_default_variant_leaves_deck_identical(self):
        r = rb.plan_requests(MAN)[0]
        self.assertNotIn("reltol", rb.build_netlist(self.head, r))
        self.assertEqual(rb.build_netlist(self.head, r), rb.build_netlist(self.head, r, MAN, "default"))
        self.assertEqual(rb.build_netlist(self.head, r), rb.build_netlist(self.head, r, MAN, None))

    def test_variant_changes_only_options_line_and_banner(self):
        for key, suffix in (("reltol2e-4", " reltol=2e-4"), ("reltol2e-4-klu", " reltol=2e-4 klu"), ("klu", " klu")):
            r = rb.plan_requests(MAN)[0]
            a = rb.build_netlist(self.head, r)
            b = rb.build_netlist(self.head, r, MAN, key)
            self.assertIn(".options method=gear trtol=50" + suffix, b)
            added = [ln for ln in b.splitlines() if ln not in a.splitlines()]
            self.assertTrue(all(ln.startswith(("*", ".options")) for ln in added), added)
            self.assertIn(f".param rup={r['rup']:g} t0={r['t0']:g} vlow={r['vlow']:g} th={r['th']:g} sf={r['sf']:g} sr={r['sr']:g}", b)
            a_code = [ln for ln in a.splitlines() if not ln.startswith("*")]
            b_code = [ln for ln in b.splitlines() if not ln.startswith("*")]
            self.assertEqual(len(a_code), len(b_code))
            for la, lb in zip(a_code, b_code):
                if la.startswith(".options"):
                    self.assertEqual(lb, la + suffix)
                else:
                    self.assertEqual(la, lb)

    def test_variant_keeps_method_and_trtol(self):
        r = rb.plan_requests(MAN)[0]
        for key in ("reltol2e-4", "reltol2e-4-klu", "klu"):
            b = rb.build_netlist(self.head, r, MAN, key)
            self.assertIn("method=gear trtol=50", b)

    def test_undeclared_variant_refuses(self):
        with self.assertRaises(SystemExit):
            rb.variant_of(MAN, "trtol7")
        with self.assertRaises(SystemExit):
            rb.build_netlist(self.head, rb.plan_requests(MAN)[0], MAN, "trtol7")

    def test_head_without_declared_options_line_refuses(self):
        for key in ("reltol2e-4", "reltol2e-4-klu", "klu"):
            with self.assertRaises(SystemExit):
                rb.build_netlist("* head\n", rb.plan_requests(MAN)[0], MAN, key)

    def test_fleet_request_is_variant_independent(self):
        r = rb.plan_requests(MAN)[0]
        self.assertEqual(rb.build_request(r, MAN, "batch"), rb.build_request(r, MAN, "batch"))

    def test_run_subparser_accepts_variant(self):
        with mock.patch.object(rb, "cmd_run") as run:
            run.return_value = 0
            self.assertEqual(rb.main(["run", "--variant", "reltol2e-4", "--run-id", "x"]), 0)
        self.assertEqual(run.call_args[0][0].variant, "reltol2e-4")


class TightenedRerunDeclared(unittest.TestCase):
    """The predeclared #153 rerun set must be tied to the committed source record."""

    SRC = HERE.parent / "records" / "20261010-222529-41bde9f.json"

    def test_manifest_declares_variant_and_rerun(self):
        self.assertEqual(MAN["solver_variants"]["default"]["options_extra"], [])
        v = MAN["solver_variants"]["reltol2e-4"]
        self.assertEqual(v["options_extra"], ["reltol=2e-4"])
        vk = MAN["solver_variants"]["reltol2e-4-klu"]
        self.assertEqual(vk["options_extra"], ["reltol=2e-4", "klu"])
        self.assertIn("sim/spiceinit", vk["rationale"])
        rr = MAN["tightened_rerun"]
        self.assertEqual(rr["variant"], "reltol2e-4-klu")
        self.assertIn("20261010-222529-41bde9f", rr["source_record"])
        self.assertIn("UNCHANGED", rr["physicality_bounds"])
        self.assertIn("STAYS NONPHYSICAL", rr["physicality_bounds"])

    def test_variant_decision_is_predeclared_and_limit_is_observed(self):
        rr = MAN["tightened_rerun"]
        d = rr["variant_decision"]
        self.assertIn("2026-10-12", d)  # declared date, before any reltol2e-4-klu submission
        self.assertIn("before any submission", d)
        for rejected in ("one corner per job", "longer job limit", "looser tolerance"):
            self.assertIn(rejected, d)
        self.assertEqual(rr["job_limit_s"], 3600)  # the runner-enforced limit, not the declared 7200
        self.assertIn("timeout 3600s", rr["job_limit_note"])
        self.assertIn("ignored", rr["job_limit_note"])

    @unittest.skipUnless(SRC.is_file(), "source record not on disk")
    def test_rerun_set_covers_every_source_nonphysical_point(self):
        src = json.loads(self.SRC.read_text())
        self.assertEqual(len(src["points"]), 945)
        nonphys: dict = {}
        for p in src["points"]:
            if p["outcome"] == "NONPHYSICAL":
                nonphys[p["tag"]] = nonphys.get(p["tag"], 0) + 1
        tags = {r["tag"] for r in rb.plan_requests(MAN)}
        self.assertEqual(sum(nonphys.values()), 673)
        self.assertEqual(set(nonphys), tags)  # every request holds >= 1 target, so whole-request reruns cover the set


class PassToFailDispositionDeclared(unittest.TestCase):
    """The issue #779 disposition of the one PASS to FAIL point: the arms, the unit and the reading are predeclared."""

    PRED = HERE.parent / "records" / "20261010-222529-41bde9f.json"
    SUCC = HERE.parent / "records" / "20261223-105019-c45dd46b.json"
    COMP = HERE.parent / "records" / "20261222-003433-74d42b71.json"
    POINT = ("recovery_v1.2_h0.0001_f2000_r100000", "fs_-40c_2.97v")

    @classmethod
    def _rec(cls, path):
        return json.loads(path.read_text()) if path.is_file() else None

    def _at(self, rec):
        return [p for p in rec["points"] if (p["tag"], p["id"]) == self.POINT]

    def test_klu_is_declared_as_the_linear_solver_alone(self):
        v = MAN["solver_variants"]["klu"]
        self.assertEqual(v["options_extra"], ["klu"])
        self.assertIn("#779", v["rationale"])
        self.assertIn("before any submission", v["rationale"])
        self.assertIn("not a circuit change", v["netlist_application"])
        self.assertIsNone(rb.waveform_cap_of(MAN, "klu"))  # the cap belongs to the rerun variant only

    def test_the_declared_point_is_the_only_pass_to_fail_move(self):
        d = MAN["pass_to_fail_disposition"]
        self.assertEqual((d["point"]["request"], d["point"]["corner"]), self.POINT)
        pred, succ = self._rec(self.PRED), self._rec(self.SUCC)
        self.assertEqual([p["outcome"] for p in self._at(pred)], ["PASS"])
        self.assertEqual([p["outcome"] for p in self._at(succ)], ["FAIL"])
        new = {(p["tag"], p["id"]): p["outcome"] for p in succ["points"]}
        moves = [(p["tag"], p["id"]) for p in pred["points"] if p["outcome"] == "PASS" and new.get((p["tag"], p["id"])) == "FAIL"]
        self.assertEqual(moves, [self.POINT])

    @unittest.skipUnless(COMP.is_file(), "companion record not on disk")
    def test_the_companion_already_lands_the_point_nonphysical(self):
        comp = self._rec(self.COMP)
        p = self._at(comp)[0]
        self.assertEqual(p["outcome"], "NONPHYSICAL")
        self.assertTrue(p["check"]["physical"]["supply_current_reversed_at_end"])
        self.assertFalse(p["check"]["physical"]["supply_current_reversed_at_baseline"])
        self.assertEqual(comp["solver_variant"]["key"], "reltol2e-4-klu")

    def test_every_arm_is_a_declared_setting_on_the_declared_job_that_holds_the_point(self):
        d = MAN["pass_to_fail_disposition"]
        job_id = d["point"]["fleet_job"]
        req = next(r for r in rb.plan_requests(MAN) if r["tag"] == self.POINT[0])
        job = next(j for j in rb.plan_jobs(MAN, req) if j["job"] == job_id)
        self.assertIn(("fs", -40.0, 2.97), job["corners"])
        self.assertEqual(len(job["corners"]), 9)
        self.assertFalse(job["pilot"])
        by = {a["role"]: a for a in d["arms"].values()}
        self.assertEqual(sorted(by), ["conditional", "current design", "current design, klu", "deck repeat"])
        for arm, a in d["arms"].items():
            with self.subTest(arm):
                self.assertEqual(rb.variant_of(MAN, a["variant"])["key"], a["variant"])
        self.assertEqual(by["deck repeat"]["deck"], "frozen:20261010-222529-41bde9f")
        self.assertEqual(by["deck repeat"]["variant"], "default")
        self.assertEqual({by[k]["variant"] for k in ("current design", "current design, klu")}, {"default", "klu"})
        self.assertTrue(all(by[k]["deck"] == "this tree" for k in ("current design", "current design, klu")))
        self.assertEqual(by["conditional"]["variant"], "reltol2e-4")
        self.assertIn("only if", by["conditional"]["when"])

    def test_the_deck_repeat_is_the_predecessors_default_deck_and_carries_no_variant(self):
        req = next(r for r in rb.plan_requests(MAN) if r["tag"] == self.POINT[0])
        deck = rb.frozen_deck("20261010-222529-41bde9f", req)
        self.assertEqual([ln for ln in deck.splitlines() if ln.startswith(".options")], [rb.DEFAULT_OPTIONS_LINE])
        source = {"kind": "frozen", "record": "20261010-222529-41bde9f"}
        rb.refuse_variant_beside_frozen(source, "default")
        with self.assertRaises(SystemExit):
            rb.refuse_variant_beside_frozen(source, "klu")

    def test_the_reading_rule_is_fixed_before_any_result(self):
        d = MAN["pass_to_fail_disposition"]
        self.assertIn("DECLARED", d["status"])
        self.assertIn("before any submission", d["status"])
        rule = d["reading_rule"]
        for token in ("REPRODUCED", "NOT REPRODUCED", "GRADED ON THE CURRENT DESIGN", "UNKNOWN"):
            self.assertIn(token, rule)
        self.assertIn("does not resolve", rule)
        self.assertIn("--allow-unprojected", d["cost_basis"])
        self.assertIn("79 s", d["cost_basis"])
        self.assertIn("517 s", d["cost_basis"])
        self.assertIn("3600", d["cost_basis"])


def _cpt(tag, cid, outcome, runtime=None, phys=None, codes=()):
    pt = {"tag": tag, "id": cid, "process": "tt", "temperature_c": 27, "supply_v": 3.3, "outcome": outcome, "runtime_s": runtime}
    if outcome == "NOT_COVERED":
        pt["reason"] = "fleet refused"
    else:
        pt["check"] = {"physical": {} if phys is None else {"ok": phys}, "fail_codes": list(codes), "unresolved_reasons": []}
    return pt


class Comparison(unittest.TestCase):
    SRC_1 = {"record_id": "src-1", "points": [_cpt("a", "p1", "NONPHYSICAL", 10.0), _cpt("a", "p2", "PASS", 12.0)]}

    def test_every_point_joined_exactly_once(self):
        rerun = [_cpt("a", "p1", "PASS", 20.0, phys=True), _cpt("a", "p2", "NONPHYSICAL", 24.0, phys=False)]
        cmp = rb.build_comparison(self.SRC_1, rerun)
        self.assertEqual(cmp["points_compared"], 2)
        self.assertEqual(cmp["source_record"], "src-1")
        self.assertEqual(cmp["transition_matrix"]["NONPHYSICAL"]["PASS"], 1)
        self.assertEqual(cmp["transition_matrix"]["PASS"]["NONPHYSICAL"], 1)
        self.assertEqual(cmp["targets"]["n"], 1)
        self.assertEqual(cmp["targets"]["transitions"], {"PASS": 1})
        self.assertEqual(cmp["controls"]["n"], 1)
        self.assertEqual(cmp["controls"]["n_changed"], 1)
        self.assertEqual(cmp["runtime_ratio"]["median_ratio"], 2.0)
        self.assertTrue(rb.render_comparison_md(cmp))

    def test_broken_joins_refuse(self):
        with self.assertRaises(SystemExit):  # rerun point absent from source
            rb.build_comparison({"record_id": "s", "points": []}, [_cpt("a", "p1", "PASS")])
        with self.assertRaises(SystemExit):  # source point with no rerun row
            rb.build_comparison({"record_id": "s", "points": [_cpt("a", "p1", "PASS")]}, [])
        with self.assertRaises(SystemExit):  # duplicate source rows
            rb.build_comparison({"record_id": "s", "points": [_cpt("a", "p1", "PASS"), _cpt("a", "p1", "FAIL")]}, [_cpt("a", "p1", "PASS")])

    def test_not_covered_and_error_kept_not_dropped(self):
        rerun = [{"tag": "a", "id": "p1", "process": "tt", "temperature_c": 27, "supply_v": 3.3, "outcome": "NOT_COVERED", "reason": "fleet refused", "runtime_s": None}]
        cmp = rb.build_comparison({"record_id": "s", "points": [_cpt("a", "p1", "NONPHYSICAL", 10.0)]}, rerun)
        self.assertEqual(cmp["transition_matrix"]["NONPHYSICAL"]["NOT_COVERED"], 1)
        self.assertIsNone(cmp["rows"][0]["tightened_physical"])
        self.assertIn("refused", cmp["rows"][0]["tightened_note"])
        ctl = rb.build_comparison({"record_id": "s", "points": [_cpt("a", "p1", "PASS", 10.0, phys=True)]}, [_cpt("a", "p1", "ERROR", runtime=None)])
        self.assertEqual((ctl["controls"]["n_changed"], ctl["controls"]["n_error"]), (0, 1))  # a timed-out control is not a changed verdict
        rerun2 = [_cpt("a", "p1", "ERROR", runtime=None)]
        cmp2 = rb.build_comparison({"record_id": "s", "points": [_cpt("a", "p1", "NONPHYSICAL", 10.0)]}, rerun2)
        self.assertEqual(cmp2["transition_matrix"]["NONPHYSICAL"]["ERROR"], 1)
        self.assertIsNone(cmp2["rows"][0]["tightened_physical"])

    def test_fail_codes_surfaced_in_note(self):
        rerun = [_cpt("a", "p1", "FAIL", 20.0, phys=True, codes=("reassert_chatter",))]
        cmp = rb.build_comparison({"record_id": "s", "points": [_cpt("a", "p1", "NONPHYSICAL", 10.0)]}, rerun)
        self.assertEqual(cmp["rows"][0]["tightened_note"], "reassert_chatter")
        self.assertEqual(cmp["rows"][0]["tightened_fail_codes"], ["reassert_chatter"])

    def test_roles_selection_physical_flags_and_job_provenance(self):
        src = {"record_id": "s", "requests": [{"tag": "a", "job_id": "klt-sim-old-a", "elapsed_seconds": 100}, {"tag": "b", "job_id": "klt-sim-old-b", "elapsed_seconds": 50}],
               "points": [_cpt("a", "p1", "NONPHYSICAL", 10.0, phys=False), _cpt("a", "p2", "PASS", 10.0, phys=True), _cpt("b", "p1", "FAIL", 5.0, phys=True)]}
        rerun = [_cpt("a", "p1", "NONPHYSICAL", 30.0, phys=False), _cpt("a", "p2", "PASS", 30.0, phys=True),
                 {"tag": "b", "id": "p1", "process": "tt", "temperature_c": 27, "supply_v": 3.3, "outcome": "NOT_COVERED", "reason": "not in the rerun set"}]
        reqs = [{"tag": "a", "job_id": "klt-sim-new-a", "elapsed_seconds": 300, "outcome": "pass"}, {"tag": "b", "job_id": None, "outcome": "NOT SUBMITTED / no report"}]
        cmp = rb.build_comparison(src, rerun, reqs, {"key": "reltol2e-4", "options_extra": ["reltol=2e-4"]}, ["a"])
        rows = {(r["tag"], r["id"]): r for r in cmp["rows"]}
        self.assertEqual(rows[("a", "p1")]["role"], "target")
        self.assertEqual(rows[("a", "p2")]["role"], "control")
        self.assertIs(rows[("a", "p1")]["default_physical"], False)  # persistent NONPHYSICAL kept, not dropped
        self.assertIs(rows[("a", "p1")]["tightened_physical"], False)
        self.assertEqual(rows[("a", "p1")]["tightened_job_id"], "klt-sim-new-a")
        self.assertEqual(rows[("a", "p1")]["default_job_id"], "klt-sim-old-a")
        self.assertFalse(rows[("b", "p1")]["selected"])  # excluded point listed, never dropped
        self.assertIsNone(rows[("b", "p1")]["tightened_physical"])
        a = cmp["accounting"]
        self.assertEqual((a["selected_points"], a["selected_targets"], a["excluded_points"], a["unselected_targets"]), (2, 1, 1, 0))
        self.assertEqual(a["tightened_not_covered"], 1)
        self.assertEqual(a["requests_without_job"], [])
        self.assertEqual(cmp["solver"]["tightened"]["options_extra"], ["reltol=2e-4"])
        self.assertEqual(cmp["solver"]["default"]["options_extra"], [])
        q = {r["tag"]: r for r in cmp["requests"]}
        self.assertEqual((q["a"]["default_elapsed_s"], q["a"]["tightened_elapsed_s"]), (100, 300))
        self.assertEqual(q["b"]["tightened_not_covered"], 1)
        md = "\n".join(rb.render_comparison_md(cmp))
        self.assertIn("klt-sim-new-a", md)
        self.assertIn("(excluded)", md)

    def _deck_repo(self, td: Path):
        """A throwaway repository with four commits and the two helpers bound to it.

        c0 and c1 carry the same deck inputs (c1 only adds a file outside them), c2 edits a comment in
        ``sim/spiceinit`` and c3 edits the netlist: enough to tell a submit commit from a later one.
        """
        repo = td / "repo"
        (repo / "design" / "netlist").mkdir(parents=True)
        (repo / "sim").mkdir()

        def git(*a):
            return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *a],
                                  capture_output=True, text=True, check=True).stdout.strip()

        def commit(rel, text, msg):
            (repo / rel).write_text(text)
            git("add", "-A")
            git("commit", "-q", "-m", msg)
            return git("rev-parse", "HEAD")
        git("init", "-q")
        (repo / "sim" / "spiceinit").write_text("* one\nset ngbehavior=hsa\n")
        shas = [commit("design/netlist/a.spice", "R1 a b 1k\n", "c0 decks"), commit("NOTES.md", "not a deck input\n", "c1 notes"),
                commit("sim/spiceinit", "* two\nset ngbehavior=hsa\n", "c2 comment-only spiceinit edit"), commit("design/netlist/a.spice", "R1 a b 2k\n", "c3 netlist edit")]
        return shas, mock.patch.multiple(rb, deck_drift=functools.partial(rb.sim_common.deck_drift, repo, rb.DECK_INPUTS),
                                         deck_commits=functools.partial(rb._deck_commits, repo, rb.DECK_INPUTS))

    def test_source_deck_drift_compares_the_two_submit_commits(self):
        with tempfile.TemporaryDirectory() as td:
            (c0, c1, c2, c3), bound = self._deck_repo(Path(td))
            src = {"record_id": "s", "run_source": {"sha_full": c0}}
            with bound:
                same = rb.source_deck_drift(src, {"sha_full": c1})
                self.assertEqual((same["paths"], same["commits"], same["source_sha"], same["tightened_sha"]), ([], None, c0, c1))
                self.assertEqual((same["tightened_later_submit_shas"], same["tightened_later_submit_unknown"], same["tightened_later_submit_paths"]), ([], 0, []))
                changed = rb.source_deck_drift(src, {"sha_full": c2})
                self.assertEqual(changed["paths"], ["sim/spiceinit"])
                self.assertEqual(len(changed["commits"]), 1)
                self.assertIn("c2 comment-only spiceinit edit", changed["commits"][0])
                # a submit commit that is unknown stays unknown, on either side: no other commit stands in for it
                for unknown in (rb.source_deck_drift(src, None), rb.source_deck_drift(src, {"dirty": False}), rb.source_deck_drift({"record_id": "s"}, {"sha_full": c1}),
                                rb.source_deck_drift(src, {"sha_full": "0" * 40})):
                    self.assertIsNone(unknown["paths"])
                    self.assertIsNone(unknown["commits"])
                    self.assertIn("NOT DETERMINABLE", " ".join(rb.source_drift_md(unknown)))
                self.assertIsNone(rb.source_deck_drift(src, None)["tightened_sha"])
                self.assertIsNone(rb.source_deck_drift(src, None, [{"sha_full": c2}])["tightened_later_submit_paths"])
                # the arm's later submits: each commit once, the first submit never repeated, drift from the first submit measured
                later = rb.source_deck_drift(src, {"sha_full": c1}, [{"sha_full": c1}, {"sha_full": c0}, {"sha_full": c0}])
                self.assertEqual((later["paths"], later["tightened_later_submit_shas"], later["tightened_later_submit_unknown"], later["tightened_later_submit_paths"]),
                                 ([], [c0], 0, []))
                later_md = "\n".join(rb.source_drift_md(later))
                self.assertIn("This run's later jobs were submitted from 1 further commit(s)", later_md)
                self.assertIn("none of the tracked deck inputs differs", later_md)
                self.assertNotIn("recorded no submit commit", later_md)
                mixed = rb.source_deck_drift(src, {"sha_full": c1}, [{"sha_full": c2}, {"sha_full": c3}])
                self.assertEqual(mixed["tightened_later_submit_paths"], ["design/netlist/a.spice", "sim/spiceinit"])
                self.assertIn("does not describe every job", "\n".join(rb.source_drift_md(mixed)))
                lost = rb.source_deck_drift(src, {"sha_full": c1}, [{"sha_full": "0" * 40}])
                self.assertIsNone(lost["tightened_later_submit_paths"])
                self.assertIn("is not determinable", "\n".join(rb.source_drift_md(lost)))

    def test_later_launch_without_a_submit_commit_is_counted_not_dropped(self):
        with tempfile.TemporaryDirectory() as td:
            (c0, c1, c2, _c3), bound = self._deck_repo(Path(td))
            src = {"record_id": "s", "run_source": {"sha_full": c0}}
            with bound:
                # one later launch with a commit and three without (no source, an empty one, one with no sha_full)
                part = rb.source_deck_drift(src, {"sha_full": c1}, [{"sha_full": c0}, None, {}, {"dirty": False}])
                self.assertEqual((part["tightened_later_submit_shas"], part["tightened_later_submit_unknown"], part["tightened_later_submit_paths"]), ([c0], 3, []))
                md = "\n".join(rb.source_drift_md(part))
                self.assertIn("later launches that recorded a submit commit came from 1 further commit(s)", md)
                self.assertNotIn("This run's later jobs were submitted from", md)  # that sentence would cover every later job
                self.assertIn("3 later launch(es) of this run recorded no submit commit, so the sentence above does not cover them", md)
                self.assertIn("Whether every job of this arm was submitted with the first submit's tracked deck inputs is not determinable", md)
                # with no other later commit the unknown launch is still reported, and a measured difference is kept beside it
                only = rb.source_deck_drift(src, {"sha_full": c1}, [None])
                self.assertEqual((only["tightened_later_submit_shas"], only["tightened_later_submit_unknown"]), ([], 1))
                only_md = "\n".join(rb.source_drift_md(only))
                self.assertIn("1 later launch(es) of this run recorded no submit commit. Whether every job", only_md)
                both = rb.source_deck_drift(src, {"sha_full": c1}, [{"sha_full": c2}, None])
                self.assertEqual((both["tightened_later_submit_unknown"], both["tightened_later_submit_paths"]), (1, ["sim/spiceinit"]))
                both_md = "\n".join(rb.source_drift_md(both))
                self.assertIn("does not describe every job", both_md)
                self.assertIn("1 later launch(es) of this run recorded no submit commit", both_md)

    def test_drift_text_claims_only_what_the_path_comparison_measured(self):
        base = {"source_sha": "a" * 40, "tightened_sha": "b" * 40, "deck_inputs": list(rb.DECK_INPUTS)}
        same = "\n".join(rb.source_drift_md({**base, "paths": [], "commits": None}))
        self.assertIn("no path differs", same)
        self.assertIn("does not establish that the solver options are the only difference", same)
        self.assertNotIn("identical", same)
        changed = "\n".join(rb.source_drift_md({**base, "paths": ["sim/spiceinit"], "commits": ["1234567 fix(sim): comments (issue #455)"]}))
        self.assertIn("CHANGED", changed)
        self.assertIn("`sim/spiceinit`", changed)
        self.assertIn("issue #455", changed)
        self.assertIn("comment-only edit is listed too", changed)
        self.assertIn("not attributed to the solver options alone", changed)
        for text in (same, changed):  # a path list is not a statement about the circuit, in either direction
            self.assertNotIn("differ in the circuit", text)
            self.assertNotIn("joint solver + design effect", text)
            self.assertNotIn("so the solver options are the only difference", text)
            self.assertIn("does not cover the simulator or runner version on the fleet", text)
            self.assertIn("a" * 40, text)
            self.assertIn("b" * 40, text)
        self.assertIn("could not be listed", "\n".join(rb.source_drift_md({**base, "paths": ["sim/spiceinit"], "commits": None})))
        self.assertIn("lists no commit", "\n".join(rb.source_drift_md({**base, "paths": ["sim/spiceinit"], "commits": []})))
        md = "\n".join(rb.render_comparison_md(dict(rb.build_comparison(
            {"record_id": "s", "points": [_cpt("a", "p1", "NONPHYSICAL", 10.0)]},
            [{"tag": "a", "id": "p1", "process": "tt", "temperature_c": 27, "supply_v": 3.3, "outcome": "PASS"}]), source_deck_drift={**base, "paths": [], "commits": None})))
        self.assertNotIn("Same circuit", md)
        self.assertNotIn("checker and physicality bounds are the source record's", md)

    def test_fleet_tool_versions_of_both_arms_are_compared(self):
        src = {"record_id": "s", "points": [dict(_cpt("a", "p1", "NONPHYSICAL", 10.0), ngspice="ngspice-46"), dict(_cpt("a", "p2", "PASS", 10.0), ngspice="ngspice-46")],
               "requests": [{"tag": "a", "job_id": "klt-sim-old", "runner_klt_version": "0.5.0"}]}
        rerun = [dict(_cpt("a", "p1", "PASS", 20.0, phys=True), ngspice="ngspice-47"), dict(_cpt("a", "p2", "NOT_COVERED"))]
        reqs = [{"tag": "a", "job_id": "klt-sim-new", "jobs": [{"job": "j1", "job_id": "klt-sim-new", "runner_klt_version": "0.10.0"}, {"job": "j2", "job_id": None}]}]
        cmp = rb.build_comparison(src, rerun, reqs)
        ft = cmp["fleet_tools"]
        self.assertEqual(ft["default"], {"ngspice_points": {"ngspice-46": 2}, "runner_klt_jobs": {"0.5.0": 1}})
        self.assertEqual(ft["tightened"], {"ngspice_points": {"ngspice-47": 1, "not reported": 1}, "runner_klt_jobs": {"0.10.0": 1, "not reported": 1}})
        self.assertEqual((ft["ngspice_same"], ft["runner_klt_same"]), (False, False))
        md = "\n".join(rb.render_comparison_md(dict(cmp, source_deck_drift={"paths": [], "source_sha": "a", "tightened_sha": "b"})))
        self.assertIn("`ngspice-46` on 2 point(s)", md)
        self.assertIn("`ngspice-47` on 1 point(s)", md)
        self.assertIn("ngspice version: DIFFERENT between the arms", md)
        self.assertIn("Runner klt version: DIFFERENT between the arms", md)
        agree = rb.build_comparison(src, [dict(_cpt("a", "p1", "PASS", 20.0), ngspice="ngspice-46"), dict(_cpt("a", "p2", "PASS", 20.0), ngspice="ngspice-46")],
                                    [{"tag": "a", "job_id": "klt-sim-new", "runner_klt_version": "0.5.0"}])["fleet_tools"]
        self.assertEqual((agree["ngspice_same"], agree["runner_klt_same"]), (True, True))
        silent = rb.build_comparison({"record_id": "s", "points": [_cpt("a", "p1", "PASS", 10.0)]}, [_cpt("a", "p1", "PASS", 20.0)])["fleet_tools"]
        self.assertEqual((silent["ngspice_same"], silent["runner_klt_same"]), (None, None))  # an arm that reported nothing is not "the same"
        self.assertIn("not comparable", "\n".join(rb.fleet_tools_md(silent)))

    def _record_with_comparison(self, td: Path, name: str, run_source: dict, gi: dict, src_path: Path | None):
        build, here = td / f"build-{name}", td / f"here-{name}"
        (build / "run1").mkdir(parents=True)
        here.mkdir()
        (build / "run1" / "run.json").write_text(json.dumps({"klt_client": "test", "source": run_source}))
        ns = mock.Mock(run_id="run1", variant=None, compare_source=str(src_path) if src_path else None, notes_file=None, author="t", supersedes=None,
                       allow_dirty=False, allow_deck_drift=True)
        with mock.patch.object(rb, "BUILD", build), mock.patch.object(rb, "HERE", here), mock.patch.object(rb, "source_state", return_value=gi), _fake_store(), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(rb.cmd_record(ns), 0)
        rec_json = next((here / "records").glob("*.json"))
        return json.loads(rec_json.read_text()), rec_json.with_suffix(".md").read_text()

    def test_record_whose_report_commit_differs_from_its_submit_commit(self):
        """A record written after a deck input was edited (``--allow-deck-drift``): the edit is the record's own
        ``deck_drift``, and the comparison still spans the two commits the arms were submitted from."""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (c0, c1, c2, _c3), bound = self._deck_repo(td)

            def gi(sha):
                return {"sha": sha[:8], "sha_full": sha, "branch": "t", "dirty": False, "pushed_to_remote": True, "remote_branches": []}
            with bound:
                first, _ = self._record_with_comparison(td, "src", {"dirty": False, "sha_full": c0}, gi(c0), None)
                src_path = td / "src.json"
                src_path.write_text(json.dumps({"record_id": "src", "run_source": {"sha_full": c0}, "points": first["points"], "requests": []}))
                # submitted at c1 (same deck inputs as the source's c0), written at c2 (sim/spiceinit edited since)
                rec, md = self._record_with_comparison(td, "late", {"dirty": False, "sha_full": c1}, gi(c2), src_path)
                sd = rec["comparison"]["source_deck_drift"]
                self.assertEqual(rec["deck_drift"], ["sim/spiceinit"])  # submit -> grading drift keeps its own field
                self.assertEqual((sd["source_sha"], sd["tightened_sha"], sd["paths"]), (c0, c1, []))
                self.assertNotIn(c2, json.dumps(sd))  # the report commit is not an endpoint of the comparison
                self.assertEqual(rec["source_deck_drift"], sd)
                self.assertIn("**Tracked deck inputs: no path differs**", md)
                self.assertIn(f"CHANGED {rec['deck_drift']}", md)
                # no submit commit on record for this run: unknown, not an answer measured from the report commit
                rec, md = self._record_with_comparison(td, "nosubmit", {"dirty": False}, gi(c2), src_path)
                sd = rec["comparison"]["source_deck_drift"]
                self.assertEqual((sd["source_sha"], sd["tightened_sha"], sd["paths"], sd["commits"]), (c0, None, None, None))
                self.assertNotIn(c2, json.dumps(sd))
                self.assertIn("**Tracked deck inputs: NOT DETERMINABLE**", md)

    def test_selected_request_without_job_is_accounted(self):
        src = {"record_id": "s", "points": [_cpt("a", "p1", "NONPHYSICAL", 10.0, phys=False)]}
        rerun = [{"tag": "a", "id": "p1", "process": "tt", "temperature_c": 27, "supply_v": 3.3, "outcome": "NOT_COVERED", "reason": "fleet refused"}]
        cmp = rb.build_comparison(src, rerun, [{"tag": "a", "job_id": None, "outcome": "klt/fleet error"}], None, ["a"])
        self.assertEqual(cmp["accounting"]["requests_without_job"], ["a"])
        self.assertEqual(cmp["targets"]["transitions"], {"NOT_COVERED": 1})


class TightenedRerunRunner(unittest.TestCase):
    """Rerun-set enforcement, retry provenance and the pilot cost projection (issue #153)."""

    GI = {"sha": "abc1234", "sha_full": "c" * 40, "branch": "t", "dirty": False, "pushed_to_remote": True, "remote_branches": []}

    def test_rerun_tags_are_the_declared_matrix(self):
        tags = rb.selected_rerun_tags(MAN)
        self.assertEqual(tags, [r["tag"] for r in rb.plan_requests(MAN)])
        rr = MAN["tightened_rerun"]
        self.assertEqual(rr["expected_selected_points"], len(tags) * 45)
        self.assertEqual(rr["expected_target_points"] + rr["expected_control_points"], rr["expected_selected_points"])
        self.assertTrue(set(rr["pilot_tags"]) <= set(tags))
        self.assertEqual(rr["job_limit_s"], 3600)  # the runner-enforced limit (variant_decision), not the declared 7200
        self.assertIn("timeout 3600s", rr["job_limit_note"])

    def test_bad_rerun_tags_refuse(self):
        for bad in ([], ["nope"], ["control", "control"]):
            man = json.loads(json.dumps(MAN))
            man["tightened_rerun"]["rerun_tags"] = bad
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                rb.selected_rerun_tags(man)

    def _run(self, td, man, argv):
        with mock.patch.object(rb, "BUILD", Path(td)), mock.patch.object(rb, "HERE", Path(td) / "here"), mock.patch.object(rb.sim_common, "load_manifest", return_value=man), \
                mock.patch.object(rb, "source_state", return_value=self.GI), mock.patch.object(rb.cr, "resolve_pdk"), mock.patch.object(rb.cr, "load_pin"), \
                mock.patch.object(rb, "tb_netlist_head", side_effect=AssertionError("must refuse before netlisting")):
            return rb.main(argv)

    def test_tightened_run_refuses_only_outside_rerun_set(self):
        man = json.loads(json.dumps(MAN))
        man["tightened_rerun"]["rerun_tags"] = ["control"]
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(SystemExit):
                self._run(td, man, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--only", "cube_v2_h1em05_f2000_r10000"])
            self.assertFalse((Path(td) / "r1").exists())  # a refused run leaves no run directory behind

    def test_undeclared_variant_refuses_before_submit(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(SystemExit):
                self._run(td, MAN, ["run", "--variant", "reltol1e-5", "--run-id", "r1"])
            self.assertFalse((Path(td) / "r1").exists())

    def test_continuing_a_run_refuses_deck_drift(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "r1").mkdir()
            (Path(td) / "r1" / "run.json").write_text(json.dumps({"solver_variant": "reltol2e-4", "source": {"sha_full": "a" * 40}}))
            with mock.patch.object(rb, "deck_drift", return_value=["design/netlist/temp_por_top.spice"]), self.assertRaises(SystemExit):
                self._run(td, MAN, ["run", "--variant", "reltol2e-4", "--run-id", "r1", "--retry-failed"])
            with mock.patch.object(rb, "deck_drift", return_value=None), self.assertRaises(SystemExit):
                self._run(td, MAN, ["run", "--variant", "reltol2e-4", "--run-id", "r1", "--retry-failed"])

    def test_continuing_a_run_refuses_a_different_variant(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "r1").mkdir()
            (Path(td) / "r1" / "run.json").write_text(json.dumps({"solver_variant": "default", "source": {"sha_full": "c" * 40}}))
            with self.assertRaises(SystemExit):
                self._run(td, MAN, ["run", "--variant", "reltol2e-4", "--run-id", "r1", "--retry-failed"])

    def test_cost_projection_uses_worst_ratio_and_flags_limit(self):
        src = {"requests": [{"tag": "a", "elapsed_seconds": 100.0}, {"tag": "b", "elapsed_seconds": 3000.0}, {"tag": "c"}],
               "points": [{"tag": "a", "runtime_s": 400.0}, {"tag": "b", "runtime_s": 9000.0}]}
        res = rb.project_cost(src, {"a": {"elapsed_s": 200.0, "corner_runtime_sum_s": 1200.0}}, ["a", "b", "c"], 7200.0)
        self.assertEqual(res["worst_ratio"], 3.0)  # corner-sum ratio 3 > elapsed ratio 2
        p = {x["tag"]: x for x in res["projection"]}
        self.assertEqual(p["b"]["projected_tightened_elapsed_s"], 9000.0)
        self.assertTrue(p["b"]["over_limit"])
        self.assertFalse(p["a"]["over_limit"])
        self.assertIsNone(p["c"]["over_limit"])  # no default elapsed -> not projected, counted, not hidden
        self.assertEqual((res["n_over_limit"], res["n_unprojected"]), (1, 1))
        self.assertFalse(res["lower_bound"])

    def test_cost_projection_from_a_timed_out_pilot_is_a_lower_bound(self):
        src = {"requests": [{"tag": "a", "elapsed_seconds": 450.0}, {"tag": "b", "elapsed_seconds": 2900.0}], "points": [{"tag": "a", "runtime_s": 3400.0}]}
        res = rb.project_cost(src, {"a": {"elapsed_s": 3605.0, "corner_runtime_sum_s": 0.0, "timed_out": True}}, ["a", "b"], 3600.0)
        self.assertTrue(res["lower_bound"])
        self.assertIsNone(res["pilots"][0]["corner_sum_ratio"])  # lost corner runtimes are not a ratio
        self.assertAlmostEqual(res["worst_ratio"], 3605.0 / 450.0)
        self.assertTrue(all(p["over_limit"] for p in res["projection"]))

    @unittest.skipUnless(TightenedRerunDeclared.SRC.is_file(), "source record not on disk")
    def test_tightened_record_without_reports_compares_every_source_point(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            build, here = td / "build", td / "here"
            (build / "run1").mkdir(parents=True)
            here.mkdir()
            split = rb.job_split_of(MAN)
            (build / "run1" / "run.json").write_text(json.dumps(
                {"klt_client": "test", "solver_variant": "reltol2e-4-klu", "source": {"dirty": False, "sha_full": "c" * 40},
                 "job_split": {"groups_per_job": 1, "pilot_groups": split["pilot_groups"]},
                 "retries": [{"at_utc": "2030-01-02T00:00:00Z", "source": {"sha_full": "d" * 40, "dirty": False, "pushed_to_remote": True}, "submitted_tags": ["control"], "submitted_jobs": ["control__ss_27c-125c"],
                              "job_split": {"groups_per_job": 3, "pilot_groups": split["pilot_groups"]}, "deferred_over_limit": []}]}))
            (build / "run1" / "cost-projection-20300101-000000.json").write_text(json.dumps(
                {"at_utc": "2030-01-01T00:00:00Z", "limit_s": 3600, "worst_ratio": 2.0, "n_over_limit": 0,
                 "pilots": [{"tag": "control", "job_id": "klt-sim-x", "default_elapsed_s": 450, "tightened_elapsed_s": 900, "elapsed_ratio": 2.0, "corner_sum_ratio": 1.9}],
                 "projection": [{"tag": "control", "projected_tightened_elapsed_s": 900}]}))
            ns = mock.Mock(run_id="run1", variant="reltol2e-4-klu", compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
            with mock.patch.object(rb, "BUILD", build), mock.patch.object(rb, "HERE", here), mock.patch.object(rb, "source_state", return_value=self.GI), \
                    mock.patch.object(rb, "deck_drift", return_value=[]), _fake_store():
                self.assertEqual(rb.cmd_record(ns), 0)
            rec = json.loads(next((here / "records").glob("*.json")).read_text())
            cmp = rec["comparison"]
            self.assertEqual(cmp["points_compared"], 945)
            self.assertEqual(cmp["targets"]["n"], 673)
            self.assertEqual(cmp["controls"]["n"], 272)
            self.assertEqual((cmp["controls"]["n_changed"], cmp["controls"]["n_not_covered"]), (0, 272))  # uncovered is not "changed"
            self.assertEqual(cmp["targets"]["transitions"], {"NOT_COVERED": 673})
            self.assertEqual(len(cmp["accounting"]["requests_without_job"]), 21)
            # the declared split: every job of every request is listed, none reached the fleet
            n_jobs = sum(len(rb.plan_jobs(MAN, r)) for r in rb.plan_requests(MAN))
            self.assertEqual((rec["matrix"]["n_jobs_declared"], rec["matrix"]["n_jobs_with_fleet_job"]), (n_jobs, 0))
            a = cmp["accounting"]
            self.assertEqual((a["jobs_declared"], a["jobs_with_fleet_job"], len(a["jobs_without_job"])), (n_jobs, 0, n_jobs))
            self.assertEqual(a["jobs_without_job"][0], "cube_v2_h1em05_f2000_r10000/" + rb.plan_jobs(MAN, rb.plan_requests(MAN)[0])[0]["job"])
            self.assertEqual(a["points_lacking_usable_result"], 945)
            self.assertEqual(sum(len(q["tightened_jobs"]) for q in cmp["requests"]), n_jobs)
            self.assertTrue(all(r["tightened_job_id"] is None for r in cmp["rows"]))
            self.assertEqual(rec["companion_of"], "20261010-222529-41bde9f")
            self.assertEqual(rec["solver_variant"]["options_extra"], ["reltol=2e-4", "klu"])
            md = next((here / "records").glob("*.md")).read_text()
            self.assertIn("Companion of", md)
            self.assertIn("Pilot runtime projection", md)
            self.assertIn("3 starting supplies per group", md)
            self.assertIn("Per-job fleet submissions", md)
            self.assertIn("Tightened fleet jobs (the declared split", md)
            # a run re-declared between its pilot batch and its remainder says both values, never just the first
            self.assertIn("declared jobs of at most 1 in the first submit batch and 3 in the later one(s) (process, temperature) group(s)", md)
            self.assertIn("Later submit batches into this run", md)
            self.assertIn("at 3 group(s) per job", md)
            self.assertEqual(rb.groups_per_job_text({"matrix": {"job_split": {"groups_per_job": 3}}, "run_meta": {"retries": [{"job_split": {"groups_per_job": 3}}]}}), "3")
            self.assertEqual(rb.groups_per_job_text({"matrix": {"job_split": {"groups_per_job": 3}}, "run_meta": {}}), "3")
            self.assertEqual(rb.groups_per_job_text({"matrix": {"job_split": {"groups_per_job": 1}}, "run_meta": {"retries": [{}, {"job_split": {"groups_per_job": 3}}, {"job_split": {"groups_per_job": 2}}]}}),
                             "1 in the first submit batch and 2/3 in the later one(s)")
            # the declared waveform cap is in the record, with the pilot jobs' own (default) cap in the per-job table
            self.assertEqual(rec["waveform_cap"]["bytes"], MAN["tightened_rerun"]["waveform_cap"]["bytes"])
            self.assertIn("- **Waveform artifact cap**: `options.waveform_max_bytes` = 4 GiB (4294967296 B)", md)
            self.assertIn("| wave cap | netlist = report |", md)
            self.assertTrue(all(j["waveform_max_bytes"] is None for q in rec["requests"] for j in q.get("jobs") or []))  # no request on disk: klt default, not assumed
            self.assertEqual(len(list((here / "netlist-snapshots").glob("*/run.json"))), 1)
            self.assertTrue(list((here / "netlist-snapshots").glob("*/cost-projection-*.json")))

    @unittest.skipUnless(TightenedRerunDeclared.SRC.is_file(), "source record not on disk")
    def test_source_record_is_unchanged(self):
        # byte-for-byte guard on the default-deck evidence this issue compares against
        got = subprocess.run(["git", "-C", str(rb.REPO_ROOT), "diff", "--quiet", "origin/main", "--",
                              "sim/brownout-top/records/20261010-222529-41bde9f.json", "sim/brownout-top/records/20261010-222529-41bde9f.md"], check=False)
        self.assertIn(got.returncode, (0, 128))  # 128 = no origin/main ref in this checkout (not a diff)


class JobSplit(unittest.TestCase):
    """The declared fleet-job split (issue #153, operator ruling 2026-12-06: fewer points per job, same tolerance)."""

    GI = {"sha": "abc1234", "sha_full": "c" * 40, "branch": "t", "dirty": False, "pushed_to_remote": True, "remote_branches": []}

    @staticmethod
    def _man(**js):
        man = json.loads(json.dumps(MAN))
        man["tightened_rerun"]["job_split"].update(js)
        return man

    def test_declaration_records_the_ruling_and_keeps_the_tolerance(self):
        rr, js = MAN["tightened_rerun"], MAN["tightened_rerun"]["job_split"]
        self.assertIn("2026-12-06", js["decision"])
        self.assertIn("option a", js["decision"])
        self.assertEqual(js["groups_per_job"], 3)  # re-declared from the pilot stage's 1 per sizing_rule, once the pilots had been measured
        self.assertIn("sizing_rule", js["groups_per_job_note"])
        self.assertEqual((rr["variant"], rr["job_limit_s"]), ("reltol2e-4-klu", 3600))
        self.assertEqual(MAN["solver_variants"]["reltol2e-4-klu"]["options_extra"], ["reltol=2e-4", "klu"])
        self.assertIn("UNCHANGED", rr["physicality_bounds"])
        self.assertEqual({g["tag"] for g in js["pilot_groups"]}, {"control", "cube_v1.2_h0.0001_f50000_r10000", "recovery_v1.2_h0.0001_f2000_r100000"})

    def test_jobs_partition_every_request_exactly_once(self):
        n = MAN["tightened_rerun"]["job_split"]["groups_per_job"]
        for r in rb.plan_requests(MAN):
            jobs = rb.plan_jobs(MAN, r)
            flat = [c for j in jobs for c in j["corners"]]
            self.assertEqual(sorted(flat), sorted(rb.corners_of(MAN)))
            self.assertEqual(len(flat), 45)
            self.assertEqual(len({j["job"] for j in jobs}), len(jobs))
            pilots_here = {g["process"] for g in MAN["tightened_rerun"]["job_split"]["pilot_groups"] if g["tag"] == r["tag"]}
            n_t = len(MAN["corners"]["temperature_c"])
            self.assertEqual(len(jobs), sum(1 * (p in pilots_here) + -(-(n_t - (p in pilots_here)) // n) for p in MAN["corners"]["process"]))
            for j in jobs:
                self.assertEqual(len({c[0] for c in j["corners"]}), 1)  # one process corner: exactly a klt corner matrix
                self.assertEqual(sorted({c[2] for c in j["corners"]}), sorted(MAN["corners"]["supply_v"]))  # every starting supply
                self.assertEqual(len(j["corners"]), 3 * len(j["temperatures_c"]))
                self.assertTrue(j["job"].startswith(r["tag"] + "__"))
                self.assertEqual(len(j["temperatures_c"]), 1 if j["pilot"] else n if j["process"] not in pilots_here else n_t - 1)
        pilots = [j for r in rb.plan_requests(MAN) for j in rb.plan_jobs(MAN, r) if j["pilot"]]
        self.assertEqual({(j["tag"], j["process"], j["temperatures_c"][0]) for j in pilots},
                         {("control", "tt", -40), ("cube_v1.2_h0.0001_f50000_r10000", "tt", 27), ("recovery_v1.2_h0.0001_f2000_r100000", "tt", -40)})

    def test_repacking_keeps_pilot_jobs_and_covers_the_rest(self):
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        one, three = rb.plan_jobs(MAN, r), rb.plan_jobs(self._man(groups_per_job=3), r)
        self.assertEqual([j for j in one if j["pilot"]], [j for j in three if j["pilot"]])
        self.assertEqual([len(j["temperatures_c"]) for j in three if not j["pilot"]], [2, 3, 3, 3, 3])  # tt/-40 C is the pilot group
        self.assertEqual(sorted(c for j in three for c in j["corners"]), sorted(rb.corners_of(MAN)))
        self.assertEqual(len(three), 6)

    def test_no_declared_split_is_one_job_per_request(self):
        man = self._man()
        del man["tightened_rerun"]["job_split"]
        r = rb.plan_requests(man)[0]
        jobs = rb.plan_jobs(man, r)
        self.assertEqual(len(jobs), 1)
        self.assertIsNone(jobs[0]["job"])
        self.assertEqual(rb.job_dir(Path("/x"), r, jobs[0]), Path("/x") / r["tag"])
        self.assertEqual(rb.build_job_request(jobs[0], r, man, "batch"), rb.build_request(r, man, "batch"))

    def test_bad_split_refuses(self):
        for bad in ({"groups_per_job": 0}, {"groups_per_job": 4}, {"groups_per_job": 1.5}, {"groups_per_job": True}):
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                rb.plan_jobs(self._man(**bad), rb.plan_requests(MAN)[0])
        for bad in ({"tag": "control", "process": "xx", "temperature_c": 27}, {"tag": "nope", "process": "tt", "temperature_c": 27},
                    {"tag": "control", "process": "tt", "temperature_c": 4}):
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                rb.plan_jobs(self._man(pilot_groups=[bad]), rb.plan_requests(MAN)[0])

    def test_job_request_changes_only_the_corner_matrix(self):
        r = rb.plan_requests(MAN)[0]
        whole = rb.build_request(r, MAN, "batch", 600)
        for j in rb.plan_jobs(MAN, r):
            q = rb.build_job_request(j, r, MAN, "batch", 600)
            self.assertEqual(q["corners"], {"process": [j["process"]], "supply_v": {"vset": MAN["corners"]["supply_v"]}, "temperature_c": j["temperatures_c"]})
            self.assertEqual({k: v for k, v in q.items() if k != "corners"}, {k: v for k, v in whole.items() if k != "corners"})
            self.assertEqual((q["options"]["timeout_s"], q["batch"]["capacity_wait_s"]), (7200, 600))
            # the declared cap adds exactly one options key, nothing else
            capped = rb.build_job_request(j, r, MAN, "batch", 600, waveform_max_bytes=MAN["tightened_rerun"]["waveform_cap"]["bytes"])
            self.assertEqual(capped["corners"], q["corners"])
            self.assertEqual(capped["options"], {**whole["options"], "waveform_max_bytes": MAN["tightened_rerun"]["waveform_cap"]["bytes"]})
            self.assertEqual({k: v for k, v in capped.items() if k not in ("corners", "options")}, {k: v for k, v in whole.items() if k not in ("corners", "options")})
            self.assertEqual(list(capped["options"]), list(whole["options"]) + ["waveform_max_bytes"])  # key order is recorded evidence
        head = "* head\n.options method=gear trtol=50\n"
        deck = rb.build_netlist(head, r, MAN, "reltol2e-4-klu")
        self.assertIn(".options method=gear trtol=50 reltol=2e-4 klu", deck)

    def test_waveform_cap_is_declared_and_carried_only_by_the_rerun_variant(self):
        wc = MAN["tightened_rerun"]["waveform_cap"]
        self.assertEqual((wc["bytes"], wc["bytes"] > 1444725193), (4 * 1024 ** 3, True))  # above the pilot rawfile that motivated it
        for need in ("status", "decision", "evidence", "why_this_value", "what_it_does_not_change", "pilot_jobs"):
            self.assertTrue(wc[need], need)
        self.assertIn("klt-sim-842feeea6ef0", wc["evidence"])
        self.assertIn("before the remainder is submitted", wc["status"])
        # the deck is untouched by the cap: only the request's options differ
        self.assertNotIn("waveform_max_bytes", rb.build_request(rb.plan_requests(MAN)[0], MAN, "batch").get("options", {}))
        self.assertEqual(rb.waveform_cap_of(MAN, "reltol2e-4-klu"), wc["bytes"])
        for other in (None, "default", "reltol2e-4"):
            self.assertIsNone(rb.waveform_cap_of(MAN, other))
        no_cap = self._man()
        del no_cap["tightened_rerun"]["waveform_cap"]
        self.assertIsNone(rb.waveform_cap_of(no_cap, "reltol2e-4-klu"))
        for bad in (0, -1, 1.5, True, "4294967296"):
            broken = self._man()
            broken["tightened_rerun"]["waveform_cap"] = dict(wc, bytes=bad)
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                rb.waveform_cap_of(broken, "reltol2e-4-klu")

    def test_submit_one_carries_the_declared_cap_for_the_rerun_variant_only(self):
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        j = next(x for x in rb.plan_jobs(MAN, r) if x["pilot"])
        seen = {}

        def fake_submit(d, netlist, request, msg, done, files=None, submit_only=False, before_launch=None, on_not_started=None, keep_answer_on_write_error=False):
            seen.update(request=request, netlist=netlist)
            return {"exit": 0, "status": "submitted", "job_id": "klt-sim-x"}
        head = "* head\n.options method=gear trtol=50\n"
        with tempfile.TemporaryDirectory() as td, mock.patch.object(rb.sim_common, "submit_prepared", side_effect=fake_submit):
            rb.submit_one(r, j, head, MAN, Path(td), 600, "reltol2e-4-klu", True)
            self.assertEqual(seen["request"]["options"]["waveform_max_bytes"], MAN["tightened_rerun"]["waveform_cap"]["bytes"])
            self.assertIn("reltol=2e-4 klu", seen["netlist"])
            self.assertNotIn("waveform_max_bytes", seen["netlist"])
            rb.submit_one(r, j, head, MAN, Path(td), 600, "default", True)
            self.assertNotIn("waveform_max_bytes", seen["request"]["options"])
            self.assertNotIn("reltol=2e-4", seen["netlist"])

    def _run(self, td, argv, reports=None):
        """cmd_run with the fleet replaced by a recorder; ``reports`` maps job label -> report klt would have written."""
        calls = []

        def fake_submit(d, netlist, request, msg, done, files=None, submit_only=False, before_launch=None, on_not_started=None, keep_answer_on_write_error=False):
            jid = "klt-sim-" + hashlib.sha1(done.encode()).hexdigest()[:12]
            calls.append({"label": done, "netlist": netlist, "request": request, "dir": d, "submit_only": submit_only})
            d.mkdir(parents=True, exist_ok=True)
            (d / "netlist.spice").write_text(netlist)  # as submit_prepared writes them before klt runs
            (d / "request.json").write_text(json.dumps(request, indent=2) + "\n")
            if before_launch:
                before_launch()  # as submit_prepared does once the inputs are on disk
            if submit_only:
                (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": jid, "unit_count": len(request["corners"]["temperature_c"]) * len(request["corners"]["supply_v"]["vset"])}))
                return {"exit": 0, "status": "submitted", "job_id": jid}
            if reports and done in reports:
                (d / "report.json").write_text(json.dumps(reports[done]))
            else:  # a blocking submit the fleet turned away at capacity: a definitive refusal, so a retry may submit again
                (d / "report.json").write_text(json.dumps({"status": "error", "error": {"code": "batch_no_capacity", "message": "fleet full"}}))
            return {"exit": 0, "status": "pass"}
        with mock.patch.object(rb, "BUILD", Path(td)), mock.patch.object(rb, "HERE", Path(td) / "here"), mock.patch.object(rb, "source_state", return_value=self.GI), \
                mock.patch.object(rb.evidence_store, "preflight_or_exit", return_value=None), mock.patch.object(rb.cr, "resolve_pdk"), \
                mock.patch.object(rb.cr, "load_pin"), mock.patch.object(rb, "tb_netlist_head", return_value="* head\n.options method=gear trtol=50\n"), mock.patch.object(rb, "deck_drift", return_value=[]), \
                mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"), \
                mock.patch.object(rb.sim_common, "submit_prepared", side_effect=fake_submit):
            rb.main(argv)
        return calls

    PILOT = {"cube_v2_h1em05_f2000_r10000": 0}
    USABLE = {"status": "pass", "environment": {"remote": {"job_id": "klt-sim-p", "state": "done", "elapsed_seconds": 900}}, "corners": []}

    def test_pilot_run_submits_only_pilot_jobs_with_the_request_deck(self):
        man = MAN
        pilots = [j for r in rb.plan_requests(man) for j in rb.plan_jobs(man, r) if j["pilot"]]
        with tempfile.TemporaryDirectory() as td:
            calls = self._run(td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--wait-for-capacity", "600"], reports={j["job"]: self.USABLE for j in pilots})
            self.assertEqual({c["label"] for c in calls}, {j["job"] for j in pilots})
            self.assertEqual(len(calls), 3)
            for c, j in zip(sorted(calls, key=lambda c: c["label"]), sorted(pilots, key=lambda j: j["job"])):
                self.assertEqual(c["dir"], Path(td) / "r1" / j["tag"] / j["job"])
                self.assertEqual(len(c["request"]["corners"]["temperature_c"]), 1)
                self.assertEqual(len(j["corners"]), 3)
                self.assertIn(f"request {j['tag']} (", c["netlist"])  # the request's own deck, variant applied
                self.assertIn("reltol=2e-4 klu", c["netlist"])
                self.assertEqual(c["request"]["batch"]["capacity_wait_s"], 600)
                self.assertEqual(c["request"]["options"]["waveform_max_bytes"], MAN["tightened_rerun"]["waveform_cap"]["bytes"])  # the declared cap rides every rerun job
            meta = json.loads((Path(td) / "r1" / "run.json").read_text())
            self.assertEqual(meta["solver_variant"], "reltol2e-4-klu")
            self.assertEqual(meta["job_split"]["groups_per_job"], MAN["tightened_rerun"]["job_split"]["groups_per_job"])
            self.assertEqual(meta["submitted_jobs"], [j["job"] for j in pilots])
            self.assertEqual(sorted(meta["submitted_tags"]), sorted({j["tag"] for j in pilots}))
            self.assertEqual(meta["deferred_over_limit"], [])

    def test_remainder_needs_a_projection_and_defers_over_limit_jobs(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            pilot_jobs = [j["job"] for r in rb.plan_requests(MAN) for j in rb.plan_jobs(MAN, r) if j["pilot"]]
            self._run(td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot"], reports={j: self.USABLE for j in pilot_jobs})
            run = ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed"]
            with self.assertRaises(SystemExit) as cm:
                self._run(td, run)
            self.assertIn("cost projection", str(cm.exception))
            # a projection with one job over the limit: that job is deferred, every other job is submitted once
            all_jobs = [j for r in rb.plan_requests(MAN) for j in rb.plan_jobs(MAN, r)]
            over = next(j["job"] for j in all_jobs if not j["pilot"])
            n_sub = len(all_jobs) - len(pilot_jobs) - 1
            (td / "r1" / "cost-projection-20300101-000000.json").write_text(json.dumps(
                {"scope": "jobs", "limit_s": 3600, "projection": [{"job": j["job"], "over_limit": j["job"] == over} for j in all_jobs]}))  # `cost` projects every declared job
            calls = self._run(td, run)
            labels = [c["label"] for c in calls]
            self.assertEqual(len(labels), n_sub)  # every declared job - the pilot jobs (usable reports) - 1 deferred
            self.assertEqual(len(set(labels)), n_sub)
            self.assertNotIn(over, labels)
            self.assertFalse({j for j in pilot_jobs} & set(labels))
            meta = json.loads((td / "r1" / "run.json").read_text())
            self.assertEqual(meta["retries"][0]["deferred_over_limit"], [over])
            self.assertEqual(len(meta["retries"][0]["submitted_jobs"]), n_sub)
            self.assertEqual(meta["job_split"]["pilot_groups"], MAN["tightened_rerun"]["job_split"]["pilot_groups"])
            # --allow-over-limit submits the deferred job; --only-job selects exactly one declared job
            calls = self._run(td, run + ["--allow-over-limit", "--only-job", over], reports={over: self.USABLE})
            self.assertEqual([c["label"] for c in calls], [over])
            # nothing left without a usable report -> no submit at all
            calls = self._run(td, run + ["--allow-over-limit", "--only-job", over])
            self.assertEqual(calls, [])
            with self.assertRaises(SystemExit):
                self._run(td, run + ["--only-job", "no-such-job"])

    def test_pilot_flags_need_a_declared_split(self):
        man = self._man()
        del man["tightened_rerun"]["job_split"]
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(rb.sim_common, "load_manifest", return_value=man), self.assertRaises(SystemExit):
                self._run(td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot"])
            self.assertFalse((Path(td) / "r1").exists())

    def test_submit_only_launches_and_collect_attaches_without_relaunching(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            pilots = sorted(j["job"] for r in rb.plan_requests(MAN) for j in rb.plan_jobs(MAN, r) if j["pilot"])
            calls = self._run(td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
            self.assertEqual(sorted(c["label"] for c in calls), pilots)
            self.assertTrue(all(c["submit_only"] for c in calls))
            self.assertTrue(all((c["dir"] / "job.json").is_file() and not (c["dir"] / "report.json").exists() for c in calls))
            meta = json.loads((td / "r1" / "run.json").read_text())
            self.assertEqual(meta["submit_mode"], "submit-only")
            ids = {r["job"]: r["job_id"] for r in meta["submit_results"]}
            self.assertEqual((sorted(ids), all(ids.values())), (pilots, True))
            self.assertEqual(rb.read_pilot_jobs(MAN, td / "r1"), {})  # a receipt is not a report: nothing is gradeable until collected
            with self.assertRaises(SystemExit) as cm:  # a retry before collecting would launch the same jobs twice
                self._run(td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed"])
            self.assertIn("collect --run-id r1", str(cm.exception))
            refused = td / "r1" / "control" / "control__zz_27c"  # a launch the fleet refused: a receipt without a job id
            refused.mkdir(parents=True)
            (refused / "job.json").write_text(json.dumps({"status": "error", "error": {"code": "batch_no_capacity"}}))
            argv = []

            real_attach = rb.sim_common.attach_submitted

            def spy_attach(d, job_id, **kw):  # the real attach_submitted (archiving included); only klt itself is faked
                argv.append((d, job_id))
                return real_attach(d, job_id, **kw)

            def fake_klt(cmd, capture_output, text, timeout):  # the report names the fleet job it attached to, as klt's does
                rep = {**self.USABLE, "environment": {"remote": {**self.USABLE["environment"]["remote"], "job_id": cmd[cmd.index("--attach") + 1]}}} if "--attach" in cmd else self.USABLE
                return subprocess.CompletedProcess(cmd, 0, json.dumps(rep), "")
            with mock.patch.object(rb, "BUILD", td), mock.patch.object(rb, "HERE", td / "here"), mock.patch.object(rb.sim_common, "attach_submitted", side_effect=spy_attach) as att, \
                    mock.patch.object(rb.sim_common.subprocess, "run", side_effect=fake_klt), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(rb.main(["collect", "--run-id", "r1"]), 0)
                self.assertEqual(sorted(a[1] for a in argv), sorted(ids.values()))
                self.assertEqual(sorted(a[0] for a in argv), sorted(c["dir"] for c in calls))
                self.assertIn("control__zz_27c: its launch receipt names no job id", out.getvalue())
                self.assertEqual(len(rb.read_pilot_jobs(MAN, td / "r1")), 3)  # collected: the pilot reports are where `cost` reads them
                out.seek(0)
                out.truncate(0)
                rb.main(["collect", "--run-id", "r1"])
                self.assertEqual(att.call_count, 3)
                self.assertIn("nothing to collect", out.getvalue())
                rb.main(["collect", "--run-id", "r1", "--reattach"])
                self.assertEqual(att.call_count, 6)
                self.assertTrue(all((c["dir"] / "job.json").is_file() for c in calls))  # the receipt survives attach: re-collect stays reachable
            meta = json.loads((td / "r1" / "run.json").read_text())
            self.assertEqual([sorted(r["job_id"] for r in c["results"]) for c in meta["collects"]], [sorted(ids.values()), sorted(ids.values())])
            (td / "r2").mkdir()
            (td / "r2" / "run.json").write_text(json.dumps({"run_id": "r2", "submit_mode": "blocking"}))
            with mock.patch.object(rb, "BUILD", td), self.assertRaises(SystemExit):
                rb.main(["collect", "--run-id", "r2"])  # a blocking run has nothing to attach to

    def test_submit_only_and_attach_are_klts_asynchronous_forms(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "job"
            cmds = []

            def fake_run(cmd, **kw):  # the submit hands klt its receipt as `stderr`; the attach still captures
                cmds.append(cmd)
                out = json.dumps({"status": "submitted", "job_id": "klt-sim-abc", "unit_count": 3}) if "--submit-only" in cmd else json.dumps({"status": "pass", "corners": []})
                return subprocess.CompletedProcess(cmd, 0, out, "")
            with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=fake_run):
                res = rb.sim_common.submit_prepared(d, "* head\n", {"backend": "batch"}, "pilot: launch", "pilot", submit_only=True)
                self.assertEqual(res, {"exit": 0, "status": "submitted", "job_id": "klt-sim-abc"})
                self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], "klt-sim-abc")
                self.assertFalse((d / "report.json").exists())
                self.assertEqual((cmds[0][2], cmds[0][-1]), (str(d / "request.json"), "--submit-only"))
                self.assertNotIn("--attach", cmds[0])
                res = rb.sim_common.attach_submitted(d, "klt-sim-abc")
                self.assertEqual(res, {"job_id": "klt-sim-abc", "exit": 0, "status": "pass"})
            self.assertEqual((cmds[1][2], cmds[1][cmds[1].index("--attach") + 1], cmds[1][cmds[1].index("-o") + 1]), (str(d / "request.json"), "klt-sim-abc", str(d / "out")))
            self.assertNotIn("--submit-only", cmds[1])
            self.assertEqual(json.loads((d / "report.json").read_text())["status"], "pass")
            refused = subprocess.CompletedProcess([], 1, json.dumps({"status": "error", "error": {"code": "batch_no_capacity"}}), "fleet full")
            with mock.patch.object(rb.sim_common.subprocess, "run", return_value=refused):
                res = rb.sim_common.submit_prepared(d, "* head\n", {"backend": "batch"}, "pilot: launch", "pilot", submit_only=True)
            self.assertEqual((res["exit"], res["job_id"], res["status"]), (1, None, "error"))
            self.assertEqual(json.loads(sorted(d.glob("attempt*/report.json"))[-1].read_text())["status"], "pass")  # the collected report was archived, not overwritten
            self.assertTrue((d / "job.json").is_file())

    def test_analyze_split_request_joins_jobs_and_keeps_missing_ones(self):
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        jobs = rb.plan_jobs(MAN, r)
        pilot, second, third = jobs[0], next(j for j in jobs if not j["pilot"]), [j for j in jobs if not j["pilot"]][1]
        self.assertTrue(pilot["pilot"])
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            d = rb.job_dir(run_dir, r, pilot)
            d.mkdir(parents=True)
            (d / "report.json").write_text(json.dumps({
                "status": "pass", "environment": {"remote": {"job_id": "klt-sim-p1", "state": "done", "elapsed_seconds": 900.0}}, "corner_count": 3,
                "corners": [{"process": "tt", "supply_v": {"vset": v}, "temperature_c": -40, "status": "error", "runtime_s": 870.0, "artifacts": {}, "diagnostics": [], "measurements": []}
                            for v in (2.97, 3.3, 3.63)]}))
            d2 = rb.job_dir(run_dir, r, second)
            d2.mkdir(parents=True)
            cap = MAN["tightened_rerun"]["waveform_cap"]["bytes"]
            (d / "request.json").write_text(json.dumps({"options": {"timeout_s": 7200, "waveform_max_bytes": cap}}))  # the pilot's own request names its cap
            (d2 / "attempt1").mkdir()
            (d2 / "attempt1" / "report.json").write_text(json.dumps({"status": "error", "error": {"message": "batch_no_capacity"}}))
            (d2 / "report.json").write_text(json.dumps({"status": "error", "error": {"message": "batch_no_capacity: fleet full"}}))
            res = rb.analyze_request(r, run_dir, MAN, run_dir / "corners", write=False)
            pts = res["points"]
            self.assertEqual(len(pts), 45)
            self.assertEqual(len({p["id"] for p in pts}), 45)
            self.assertEqual([p["id"] for p in pts], [rb.corner_id(*c) for c in rb.corners_of(MAN)])
            got = {p["id"]: p for p in pts}
            for _, t, v in pilot["corners"]:
                p = got[rb.corner_id("tt", t, v)]
                self.assertEqual((p["outcome"], p["job"], p["job_id"]), ("ERROR", pilot["job"], "klt-sim-p1"))
                self.assertEqual(p["runtime_s"], 870.0)
            for c in second["corners"]:
                p = got[rb.corner_id(*c)]
                self.assertEqual((p["outcome"], p["job"], p["job_id"]), ("NOT_COVERED", second["job"], None))
                self.assertIn("fleet full", p["reason"])
            self.assertTrue(all(got[rb.corner_id(*c)]["reason"] == rb.sim_common.NOT_SUBMITTED for c in third["corners"]))
            info = res["info"]
            self.assertEqual(len(info["jobs"]), len(jobs))
            self.assertEqual((info["job_id"], info["elapsed_seconds"], info["state"]), (["klt-sim-p1"], 900.0, "done"))
            self.assertEqual(info["outcome"], f"1/{len(jobs)} job(s) pass")
            self.assertEqual(info["jobs"][1]["failed_earlier_attempts"], ["batch_no_capacity"])
            # each job row names the cap its own request carried: the pilot's declared one, None where no request is on disk
            self.assertEqual([j["waveform_max_bytes"] for j in info["jobs"]], [cap] + [None] * (len(jobs) - 1))
            self.assertEqual([f["job"] for f in rb.submit_failures([info])], [j["job"] for j in jobs[1:]])
            summ = rb.summarize(pts)
            self.assertEqual((summ["total"]["ERROR"], summ["total"]["NOT_COVERED"]), (3, 42))

    def test_analyze_refuses_a_corner_reported_twice_or_by_the_wrong_job(self):
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        jobs = rb.plan_jobs(MAN, r)
        a, b = jobs[0], next(j for j in jobs if not j["pilot"])
        corner = lambda p, t, v: {"process": p, "supply_v": {"vset": v}, "temperature_c": t, "status": "error", "artifacts": {}, "diagnostics": [], "measurements": []}  # noqa: E731
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            for j, cs in ((a, a["corners"] + b["corners"][:1]),):
                d = rb.job_dir(run_dir, r, j)
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps({"status": "pass", "corners": [corner(*c) for c in cs]}))
            with self.assertRaises(SystemExit):
                rb.analyze_request(r, run_dir, MAN, run_dir / "corners", write=False)  # a corner outside its own job
            import shutil
            shutil.rmtree(rb.job_dir(run_dir, r, a))
            for j in (a, b):
                d = rb.job_dir(run_dir, r, j)
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps({"status": "pass", "corners": [corner(*c) for c in j["corners"] + [(j["corners"][0])]] * 1}))
            with self.assertRaises(SystemExit):
                rb.analyze_request(r, run_dir, MAN, run_dir / "corners", write=False)  # the same corner twice inside one job

    def test_comparison_carries_job_provenance_and_missing_job_accounting(self):
        src = {"record_id": "s", "requests": [{"tag": "a", "job_id": "klt-sim-old-a", "elapsed_seconds": 100}],
               "points": [_cpt("a", "p1", "NONPHYSICAL", 10.0, phys=False), _cpt("a", "p2", "PASS", 12.0, phys=True), _cpt("a", "p3", "NONPHYSICAL", 10.0, phys=False)]}

        def pt(cid, outcome, job, job_id, runtime=None, phys=None, reason="fleet refused"):
            p = _cpt("a", cid, outcome, runtime, phys)
            p.update(job=job, job_id=job_id)
            if outcome == "NOT_COVERED":
                p["reason"] = reason
            return p
        rerun = [pt("p1", "PASS", "a__tt_-40c", "klt-sim-1", 20.0, phys=True), pt("p2", "FAIL", "a__tt_-40c", "klt-sim-1", 20.0, phys=True, ),
                 pt("p3", "NOT_COVERED", "a__ss_27c", None, reason="NOT SUBMITTED / no report")]
        reqs = [{"tag": "a", "job_id": ["klt-sim-1"], "elapsed_seconds": 900, "outcome": "1/2 job(s) pass", "jobs": [
            {"job": "a__tt_-40c", "pilot": True, "corners": ["p1", "p2"], "job_id": "klt-sim-1", "state": "done", "elapsed_seconds": 900, "outcome": "pass", "failed_earlier_attempts": ["batch_no_capacity"], "waveform_max_bytes": None},
            {"job": "a__ss_27c", "pilot": False, "corners": ["p3"], "job_id": None, "state": None, "elapsed_seconds": None, "outcome": "NOT SUBMITTED / no report", "failed_earlier_attempts": [], "waveform_max_bytes": 4 * 1024 ** 3}]}]
        cmp = rb.build_comparison(src, rerun, reqs, {"key": "reltol2e-4-klu", "options_extra": ["reltol=2e-4", "klu"]}, ["a"])
        rows = {(x["tag"], x["id"]): x for x in cmp["rows"]}
        self.assertEqual((rows[("a", "p1")]["tightened_job"], rows[("a", "p1")]["tightened_job_id"]), ("a__tt_-40c", "klt-sim-1"))
        self.assertEqual(rows[("a", "p3")]["tightened_job_id"], None)  # no fleet job: the point says so
        self.assertEqual(rows[("a", "p2")]["tightened_outcome"], "FAIL")  # a changed control stays visible with its job
        self.assertEqual(cmp["controls"]["changed"][0]["tightened_job_id"], "klt-sim-1")
        a = cmp["accounting"]
        self.assertEqual((a["jobs_declared"], a["jobs_with_fleet_job"], a["jobs_without_job"]), (2, 1, ["a/a__ss_27c"]))
        self.assertEqual((a["points_lacking_usable_result"], a["requests_without_job"]), (1, []))
        q = cmp["requests"][0]
        self.assertEqual(q["tightened_job_id"], "klt-sim-1")
        self.assertEqual([(j["job"], j["n_points"], j["not_covered"], len(j["earlier_attempts"])) for j in q["tightened_jobs"]],
                         [("a__tt_-40c", 2, 0, 1), ("a__ss_27c", 1, 1, 0)])
        self.assertEqual([j["waveform_max_bytes"] for j in q["tightened_jobs"]], [None, 4 * 1024 ** 3])  # each job keeps the cap it ran under
        md = "\n".join(rb.render_comparison_md(cmp))
        self.assertIn("| a__tt_-40c | yes | 2 | klt-sim-1 | done | 900 | pass | klt default | 0 | 0 | 1 |", md)
        self.assertIn("| 4 GiB | 1 | 0 | 0 |", md)
        self.assertIn("Tightened fleet jobs (the declared split", md)
        self.assertIn("| a | a__ss_27c | no | 1 | None |", md)
        self.assertIn("klt-sim-1", md)

    def test_job_cost_projection_uses_worst_corner_ratio_and_flags_unfittable(self):
        src = {"requests": [{"tag": "a", "elapsed_seconds": 100.0}, {"tag": "b", "elapsed_seconds": 400.0}],
               "points": [{"tag": "a", "id": "tt_-40c_2.97v", "runtime_s": 10.0}, {"tag": "a", "id": "tt_-40c_3.30v", "runtime_s": 10.0}, {"tag": "a", "id": "tt_-40c_3.63v", "runtime_s": 10.0},
                          {"tag": "a", "id": "ss_27c_2.97v", "runtime_s": 10.0}, {"tag": "a", "id": "ss_27c_3.30v", "runtime_s": 10.0}, {"tag": "a", "id": "ss_27c_3.63v", "runtime_s": 10.0},
                          {"tag": "b", "id": "tt_-40c_2.97v", "runtime_s": 350.0}, {"tag": "b", "id": "tt_-40c_3.30v", "runtime_s": 350.0}, {"tag": "b", "id": "tt_-40c_3.63v", "runtime_s": 350.0}]}
        src["requests"] = [{"tag": "a", "elapsed_seconds": 10.0}, {"tag": "b", "elapsed_seconds": 400.0}]  # parallelism 60/10 = 6 and 1050/400 = 2.6
        pilots = {"a/a__tt_-40c": {"tag": "a", "job": "a__tt_-40c", "job_id": "klt-sim-1", "state": "done", "elapsed_seconds": 130.0, "timed_out": False,
                                   "corners": {"tt_-40c_2.97v": 100.0, "tt_-40c_3.30v": 100.0, "tt_-40c_3.63v": 90.0}},
                  "b/b__tt_-40c": {"tag": "b", "job": "b__tt_-40c", "job_id": "klt-sim-2", "state": "timeout", "elapsed_seconds": 3605.0, "timed_out": True,
                                   "corners": {"tt_-40c_2.97v": None, "tt_-40c_3.30v": None, "tt_-40c_3.63v": None}}}
        jobs = [{"tag": "a", "job": "a__tt_-40c", "pilot": True, "corners": [("tt", -40, 2.97), ("tt", -40, 3.3), ("tt", -40, 3.63)]},
                {"tag": "a", "job": "a__ss_27c", "pilot": False, "corners": [("ss", 27, 2.97), ("ss", 27, 3.3), ("ss", 27, 3.63)]},
                {"tag": "b", "job": "b__tt_-40c", "pilot": True, "corners": [("tt", -40, 2.97), ("tt", -40, 3.3), ("tt", -40, 3.63)]},
                {"tag": "c", "job": "c__tt_-40c", "pilot": False, "corners": [("tt", -40, 2.97), ("tt", -40, 3.3), ("tt", -40, 3.63)]}]
        res = rb.project_job_cost(src, pilots, jobs, 3600.0)
        self.assertEqual(res["workers"], 2)  # the SMALLEST whole-job parallelism the source record shows (2.6 -> 2)
        self.assertEqual(res["worst_measured_ratio"], 10.0)  # 100/10, 100/10, 90/9 -> the largest measured per-corner ratio
        self.assertTrue(res["lower_bound"])
        self.assertAlmostEqual(res["lower_bound_ratio"], (3605.0 - 30.0) / 350.0)  # a timed-out pilot: (elapsed - overhead) / its slowest default-deck corner
        self.assertAlmostEqual(res["ratio"], res["lower_bound_ratio"])  # the lower bound exceeds the measured ratio, so it governs
        self.assertAlmostEqual(res["overhead_s"], 30.0)  # 130 s elapsed - its longest corner (100 s)
        p = {x["job"]: x for x in res["projection"]}
        self.assertAlmostEqual(p["a__ss_27c"]["projected_elapsed_s"], 2 * 10.0 * res["ratio"] + 30.0)  # 3 corners on 2 runners, + overhead
        self.assertFalse(p["a__ss_27c"]["over_limit"])
        self.assertIsNone(p["c__tt_-40c"]["over_limit"])  # no default-deck runtime in the source: counted, not hidden
        self.assertTrue(p["b__tt_-40c"]["corner_over_limit"])  # one corner alone outruns the limit: no split can fit it
        self.assertTrue(p["b__tt_-40c"]["over_limit"])
        self.assertEqual((res["n_unprojected"], res["n_corner_over_limit"], res["points_no_split_can_fit"]), (1, 1, 3))
        done_only = rb.project_job_cost(src, {"a/a__tt_-40c": pilots["a/a__tt_-40c"]}, jobs, 3600.0)
        self.assertFalse(done_only["lower_bound"])
        self.assertEqual(done_only["ratio"], 10.0)
        none = rb.project_job_cost(src, {}, jobs, 3600.0)  # nothing measured: nothing projected, nothing hidden
        self.assertIsNone(none["ratio"])
        self.assertEqual(none["n_unprojected"], 4)

    def test_read_pilot_jobs_reads_only_declared_pilot_jobs(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
            jobs = rb.plan_jobs(MAN, r)
            for j in (jobs[0], next(x for x in jobs if not x["pilot"])):
                d = rb.job_dir(run_dir, r, j)
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps({"status": "pass", "environment": {"remote": {"job_id": "klt-sim-x", "state": "done", "elapsed_seconds": 5.0}},
                                                           "corners": [{"process": "tt", "supply_v": {"vset": 3.3}, "temperature_c": -40, "status": "pass", "runtime_s": 4.0}]}))
            got = rb.read_pilot_jobs(MAN, run_dir)
            self.assertEqual(list(got), [f"control/{jobs[0]['job']}"])
            self.assertEqual(got[f"control/{jobs[0]['job']}"]["corners"], {"tt_-40c_3.30v": 4.0})
            self.assertFalse(got[f"control/{jobs[0]['job']}"]["timed_out"])

    @unittest.skipUnless(TightenedRerunDeclared.SRC.is_file(), "source record not on disk")
    def test_every_pilot_group_is_the_slowest_default_deck_group_of_its_request(self):
        src = json.loads(TightenedRerunDeclared.SRC.read_text())
        sums: dict = {}
        for p in src["points"]:
            sums[(p["tag"], p["process"], p["temperature_c"])] = sums.get((p["tag"], p["process"], p["temperature_c"]), 0.0) + p["runtime_s"]
        for g in MAN["tightened_rerun"]["job_split"]["pilot_groups"]:
            groups = {k: v for k, v in sums.items() if k[0] == g["tag"]}
            self.assertEqual(max(groups, key=groups.get), (g["tag"], g["process"], g["temperature_c"]))

class LaunchLedger(unittest.TestCase):
    """The launch ledger: every fleet launch's receipt, kept inside the repository (issue #153, the stranded remainder)."""

    GI = JobSplit.GI
    HEAD = "* head\n.options method=gear trtol=50\n"

    def setUp(self):
        self.td = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.td, ignore_errors=True)
        patcher = mock.patch.object(rb, "HERE", self.td / "here")  # the ledger lives under HERE
        patcher.start()
        self.addCleanup(patcher.stop)

    def _patches(self, **extra):
        """restore / adopt / collect outside ``JobSplit._run``: the run root, the host PDK lookup and klt redirected."""
        out = io.StringIO()
        stack = contextlib.ExitStack()
        for p in [mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb.cr, "resolve_pdk"), mock.patch.object(rb.cr, "load_pin"),
                  mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"), contextlib.redirect_stdout(out),
                  *extra.values()]:
            stack.enter_context(p)
        return stack, out

    def _main(self, argv, **extra):
        """``rb.main`` under a fresh patch stack each call (an ExitStack cannot be re-entered)."""
        stack, out = self._patches(**extra)
        with stack:
            rc = rb.main(argv)
        return rc, out.getvalue()

    def _texts(self, run_dir):
        """Deck and request text per job directory, plus the parsed receipt (a restored one adds a ``restored_from_ledger`` note)."""
        return {str(d.relative_to(run_dir)): {"files": {n: (d / n).read_text() for n in ("netlist.spice", "request.json")},
                                              "receipt": {k: v for k, v in json.loads((d / "job.json").read_text()).items() if k != "restored_from_ledger"}}
                for d in sorted([*run_dir.glob("*/"), *run_dir.glob("*/*/")]) if (d / "job.json").is_file()}

    def test_submit_only_run_appends_a_launch_event_per_job(self):
        calls = JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        events = rb.ledger_read("r1")
        self.assertEqual((self.td / "here" / "launch-ledger" / "r1.jsonl").is_file(), True)
        self.assertEqual([e["seq"] for e in events], [1, 2, 3])
        self.assertEqual([e["event"] for e in events], ["launched"] * 3)
        by_key = {f"{e['tag']}/{e['job']}": e for e in events}
        for c in calls:
            e = by_key[str(c["dir"].relative_to(self.td / "r1"))]
            receipt = json.loads((c["dir"] / "job.json").read_text())
            self.assertEqual((e["fleet_job_id"], e["receipt"]), (receipt["job_id"], receipt))
            self.assertEqual((e["netlist_sha256"], e["request_sha256"]), (hashlib.sha256((c["dir"] / "netlist.spice").read_bytes()).hexdigest(),
                                                                     hashlib.sha256((c["dir"] / "request.json").read_bytes()).hexdigest()))
            self.assertEqual((e["source"]["sha_full"], e["capacity_wait_s"], e["waveform_max_bytes"]),
                             (self.GI["sha_full"], 600, MAN["tightened_rerun"]["waveform_cap"]["bytes"]))
            self.assertEqual((e["submit_mode"], e["refusal"], e["host"] != ""), ("submit-only", None, True))
        jobs = rb.ledger_jobs("r1")
        self.assertEqual(sorted(jobs), sorted(str(c["dir"].relative_to(self.td / "r1")) for c in calls))
        self.assertTrue(all(s["pending"] and s["launches"][0] is s["receipt_event"] for s in jobs.values()))  # launched, not collected

    def test_a_client_notice_ahead_of_the_receipt_still_submits_and_collects_the_job(self):
        """klt prints ``notice: submitted`` before its JSON receipt: the ledger must carry the job id and ordinary collect must attach to it."""
        attached = []

        def fake_klt(cmd, **kw):  # takes the submit too, which passes `stderr=` rather than capturing
            if "--submit-only" in cmd:
                jid = "klt-sim-" + hashlib.sha1(cmd[2].encode()).hexdigest()[:8]
                return subprocess.CompletedProcess(cmd, 0, "notice: submitted\n" + json.dumps({"status": "submitted", "job_id": jid, "unit_count": 3}), "")
            if "--job-status" in cmd:
                return subprocess.CompletedProcess(cmd, 0, json.dumps({"job_id": cmd[cmd.index("--job-status") + 1], "state": "done", "elapsed_seconds": 1}), "")
            attached.append(cmd[cmd.index("--attach") + 1])
            report = {"status": "pass", "environment": {"remote": {"job_id": attached[-1], "state": "done", "elapsed_seconds": 1.0},
                                                        "netlist_sha256": hashlib.sha256((Path(cmd[2]).parent / "netlist.spice").read_bytes()).hexdigest()},
                      "corners": []}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(report), "")
        klt = mock.patch.object(rb.sim_common.subprocess, "run", side_effect=fake_klt)
        rc, _ = self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"],
                           tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD), state=mock.patch.object(rb, "source_state", return_value=self.GI),
                           drift=mock.patch.object(rb, "deck_drift", return_value=[]), store=mock.patch.object(rb.evidence_store, "preflight_or_exit", return_value=None), klt=klt)
        self.assertEqual(rc, 0)
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], ["launched"] * 3)
        self.assertTrue(all(e["fleet_job_id"] and e["fleet_job_id"].startswith("klt-sim-") and e["refusal"] is None for e in events))
        self.assertTrue(all(s["pending"] and not s["uncertain"] for s in rb.ledger_jobs("r1").values()))
        rc, out = self._main(["collect", "--run-id", "r1", "--variant", "reltol2e-4-klu"], klt=klt, tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD))
        self.assertEqual(rc, 0)
        self.assertNotIn("nothing to collect", out)
        self.assertEqual(sorted(attached), sorted(e["fleet_job_id"] for e in events))  # one attach per launched job
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["launched"] * 3 + ["collected"] * 3)

    def test_a_refused_launch_is_a_refused_event_without_a_job_id(self):
        def fake_submit(d, netlist, request, msg, done, files=None, submit_only=False, before_launch=None, on_not_started=None, keep_answer_on_write_error=False):
            d.mkdir(parents=True, exist_ok=True)
            if before_launch:
                before_launch()
            (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "error", "error": {"code": "batch_no_capacity", "message": "fleet full"}}))
            return {"exit": 1, "status": "error", "job_id": None}
        stack, _ = self._patches(submit=mock.patch.object(rb.sim_common, "submit_prepared", side_effect=fake_submit),
                                 tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD), state=mock.patch.object(rb, "source_state", return_value=self.GI),
                                 drift=mock.patch.object(rb, "deck_drift", return_value=[]), store=mock.patch.object(rb.evidence_store, "preflight_or_exit", return_value=None))
        with stack:
            rb.main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only"])
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], ["refused"] * 3)
        self.assertTrue(all(e["fleet_job_id"] is None and e["refusal"]["code"] == "batch_no_capacity" and e["klt_exit"] == 1 for e in events))
        self.assertEqual(events[0]["receipt"]["error"]["message"], "fleet full")  # klt's error envelope: the retry's failed_earlier_attempts
        jobs = rb.ledger_jobs("r1")
        self.assertEqual((len(jobs), all(s["fleet_job_id"] is None and not s["pending"] for s in jobs.values())), (3, True))

    def test_restore_rebuilds_a_lost_run_directory_and_the_retry_guard_holds(self):
        calls = JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        texts = self._texts(self.td / "r1")
        ids = {k: v["receipt"]["job_id"] for k, v in texts.items()}
        with self.assertRaises(SystemExit) as cm:  # the receipts are still here: the local guard refuses
            JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed"])
        self.assertIn("3 job(s) were launched with --submit-only and are not collected yet (first: control/control__tt_-40c)", str(cm.exception))
        shutil.rmtree(self.td / "r1")  # the launching host's run directory is gone; only the ledger survives
        HEAD = mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD)
        rc, out = self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"], tb=HEAD)
        self.assertEqual(rc, 0)
        self.assertIn("rebuilt 3 job director(y/ies)", out)
        self.assertIn("3 launched and not collected", out)
        self.assertIn("nothing launched", out)
        self.assertEqual(self._texts(self.td / "r1"), texts)  # deck and request byte-identical to what was launched; the same receipt
        for k in texts:
            receipt = json.loads((self.td / "r1" / k / "job.json").read_text())
            self.assertEqual((receipt["job_id"], receipt["restored_from_ledger"]["seq"] in (1, 2, 3)), (ids[k], True))
        meta = json.loads((self.td / "r1" / "run.json").read_text())
        self.assertEqual((meta["submit_mode"], meta["solver_variant"], meta["source"]["sha_full"]), ("submit-only", "reltol2e-4-klu", self.GI["sha_full"]))
        self.assertEqual((meta["job_split"]["groups_per_job"], meta["restored_from_ledger"]["events"], len(meta["restored_from_ledger"]["sha256"])),
                         (MAN["tightened_rerun"]["job_split"]["groups_per_job"], 3, 64))
        # a retry of a run whose launched jobs are uncollected refuses, on the ledger's word, before anything is launched
        submits = []
        with mock.patch.object(rb.sim_common, "submit_prepared", side_effect=lambda *a, **k: submits.append(a) or {"exit": 0, "status": "pass"}), \
                self.assertRaises(SystemExit) as cm:
            JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed"])
        self.assertIn("a retry would launch them twice", str(cm.exception))
        self.assertEqual(submits, [])
        # a deleted receipt does not open a second launch either: the ledger still holds the job
        (self.td / "r1" / sorted(texts)[0] / "job.json").unlink()
        with self.assertRaises(SystemExit) as cm:
            JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed"])
        self.assertIn("a retry would launch them twice", str(cm.exception))
        self.assertEqual(self._texts(self.td / "r1"), texts)  # the retry restored the receipt it had just refused to launch beside
        # collect restores from the ledger itself and attaches; nothing is launched
        real_attach = rb.sim_common.attach_submitted
        argv = []

        def spy_attach(d, job_id, **kw):
            argv.append(job_id)
            return real_attach(d, job_id, **kw)

        def fake_klt(cmd, capture_output, text, timeout):
            if "--job-status" in cmd:  # collect asks the fleet for the job's state before it attaches
                return subprocess.CompletedProcess(cmd, 0, json.dumps({"job_id": cmd[cmd.index("--job-status") + 1], "state": "done", "elapsed_seconds": 139}), "")
            report = {"status": "pass", "environment": {"remote": {"job_id": cmd[cmd.index("--attach") + 1], "state": "done", "elapsed_seconds": 139.0},
                                                        "netlist_sha256": hashlib.sha256((Path(cmd[2]).parent / "netlist.spice").read_bytes()).hexdigest()},
                      "corners": [{"process": "tt", "supply_v": {"vset": v}, "temperature_c": -40, "status": "pass"} for v in (2.97, 3.3, 3.63)]}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(report), "")
        shutil.rmtree(self.td / "r1")
        rc, out = self._main(["collect", "--run-id", "r1", "--variant", "reltol2e-4-klu"],
                             att=mock.patch.object(rb.sim_common, "attach_submitted", side_effect=spy_attach),
                             klt=mock.patch.object(rb.sim_common.subprocess, "run", side_effect=fake_klt), tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD))
        self.assertEqual(rc, 0)
        self.assertIn("restored 3 launched job(s) of run r1 from", out)
        self.assertIn("corners_match=False", out)  # said at collect time, recorded in the ledger
        self.assertEqual(sorted(argv), sorted(ids.values()))
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], ["launched"] * 3 + ["collected"] * 3)
        col = [e for e in events if e["event"] == "collected"]
        self.assertTrue(all(e["state"] == "done" and e["elapsed_seconds"] == 139.0 and e["netlist_matches_report"] is True for e in col))
        self.assertEqual(sorted(e["corners_match"] for e in col), [False, True, True])  # one fake report names a corner outside its job: said, recorded
        self.assertTrue(all(not s["pending"] for s in rb.ledger_jobs("r1").values()))
        summary = rb.ledger_summary("r1")
        self.assertEqual((summary["events"], summary["event_counts"], summary["pending"], summary["path"]),
                         (6, {"collected": 3, "launched": 3}, [], str(self.td / "here" / "launch-ledger" / "r1.jsonl")))  # outside the repo here: absolute
        # collected: the retry no longer refuses on the ledger's word (it stops at the missing projection instead)
        with mock.patch.object(rb.sim_common, "submit_prepared", side_effect=lambda *a, **k: {"exit": 0, "status": "pass"}), self.assertRaises(SystemExit) as cm:
            JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed"])
        self.assertIn("cost projection", str(cm.exception))

    def test_a_fresh_submit_refuses_a_run_id_that_already_has_a_ledger(self):
        JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        shutil.rmtree(self.td / "r1")  # a fresh host: the ledger is committed, the run directory is not
        with self.assertRaises(SystemExit) as cm:
            JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        self.assertIn("already has a launch ledger", str(cm.exception))
        self.assertIn("restore --run-id r1", str(cm.exception))
        self.assertEqual(len([e for e in rb.ledger_read("r1") if e["event"] == "launched"]), 3)  # nothing was submitted again

    def test_a_run_with_only_definitive_refusals_resumes_on_a_fresh_host(self):
        base = {"tag": "control", "fleet_job_id": None, "submit_mode": "submit-only", "receipt": None, "event": "refused", "solver_variant": "reltol2e-4-klu",
                "source": self.GI, "capacity_wait_s": 600, "refusal": {"code": "batch_no_capacity", "message": "x", "definitive": True}}
        rb.ledger_append("r1", {**base, "job": "control__tt_-40c"})
        self.assertFalse((self.td / "r1").exists())
        rc, _ = self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"], tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD))
        self.assertEqual(rc, 0)
        meta = json.loads((self.td / "r1" / "run.json").read_text())  # rebuilt from the ledger although no receipt was restored
        self.assertEqual((meta["run_id"], meta["solver_variant"]), ("r1", "reltol2e-4-klu"))

    def test_restore_brings_back_the_runs_committed_cost_projections(self):
        """A run directory rebuilt from the ledger lacks the pilot projection `--retry-failed` requires; the run's own record holds it."""
        JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only"])
        here = self.td / "here"
        (here / "records").mkdir()
        (here / "records" / "20261207-171525-abc1234.json").write_text(json.dumps({"record_id": "20261207-171525-abc1234", "run_meta": {"run_id": "r1"}}))
        snap = here / "netlist-snapshots" / "20261207-171525-abc1234"
        snap.mkdir(parents=True)
        proj = {"run_id": "r1", "scope": "jobs", "limit_s": 3600, "projection": []}
        (snap / "cost-projection-20261207-170507.json").write_text(json.dumps(proj))
        (snap / "cost-projection-20261207-170508.json").write_text(json.dumps({**proj, "run_id": "r0"}))  # misfiled under this run's record: not this run's
        (snap / "run.json").write_text("{}")  # the snapshot holds more than projections
        (here / "records" / "20261011-214916-abc1234.json").write_text(json.dumps({"record_id": "20261011-214916-abc1234", "run_meta": {"run_id": "r0"}}))
        (here / "records" / "damaged.json").write_text("{not json")  # said nothing about: skipped, not fatal
        other = here / "netlist-snapshots" / "20261011-214916-abc1234"
        other.mkdir(parents=True)
        (other / "cost-projection-20261011-214812.json").write_text(json.dumps({**proj, "run_id": "r0"}))
        HEAD = mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD)
        rc, out = self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"], tb=HEAD)
        self.assertEqual(rc, 0)
        self.assertIn("restored pilot cost projection cost-projection-20261207-170507.json", out)
        self.assertEqual([p.name for p in (self.td / "r1").glob("cost-projection-*.json")], ["cost-projection-20261207-170507.json"])
        self.assertEqual(json.loads((self.td / "r1" / "cost-projection-20261207-170507.json").read_text()), proj)
        # a projection already in the run directory is never replaced, and nothing is said the second time
        (self.td / "r1" / "cost-projection-20261207-170507.json").write_text("kept")
        rc, out = self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"], tb=HEAD)
        self.assertEqual((rc, "restored pilot cost projection" in out, (self.td / "r1" / "cost-projection-20261207-170507.json").read_text()), (0, False, "kept"))
        # the retry that needed it no longer stops at the missing projection: only the pending launches refuse
        with self.assertRaises(SystemExit) as cm:
            JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed"])
        self.assertIn("a retry would launch them twice", str(cm.exception))

    def test_restore_refuses_a_deck_the_manifest_no_longer_reproduces(self):
        JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only"])
        p = self.td / "here" / "launch-ledger" / "r1.jsonl"
        rows = [json.loads(ln) for ln in p.read_text().splitlines()]
        rows[1]["netlist_sha256"] = "0" * 64
        p.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
        shutil.rmtree(self.td / "r1")
        with self._patches(tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD))[0], self.assertRaises(SystemExit) as cm:
            rb.main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
        self.assertIn("the manifest regenerates netlist.spice with sha256", str(cm.exception))
        self.assertEqual(([p for p in (self.td / "r1").rglob("job.json")], (self.td / "r1" / "run.json").is_file()), ([], False))  # every deck is verified before anything is written
        p.write_text(p.read_text().splitlines()[0] + "\nnot json\n")
        with self.assertRaises(SystemExit) as cm:
            rb.ledger_read("r1")
        self.assertIn("refusing a damaged launch ledger", str(cm.exception))
        with self.assertRaises(SystemExit):  # a ledger naming a job the manifest does not declare
            with mock.patch.object(rb, "HERE", self.td / "elsewhere"):
                p2 = self.td / "elsewhere" / "launch-ledger"
                p2.mkdir(parents=True)
                p2.joinpath("r2.jsonl").write_text(json.dumps({"seq": 1, "at_utc": "t", "event": "launched", "tag": "control", "job": "control__zz_27c", "fleet_job_id": "klt-sim-z",
                                                               "source": {"sha_full": "c" * 40}, "receipt": {"job_id": "klt-sim-z"}}) + "\n")
                rb.restore_needed("r2", self.td / "r2", MAN, "reltol2e-4-klu")
        self.assertEqual(rb.restore_needed("r3", self.td / "nope", MAN, "reltol2e-4-klu"), [])  # no ledger: nothing to rebuild

    RECLAIMED = "cube_v1.2_h0.0001_f50000_r10000__tt_27c"
    RECLAIM_KEY = f"cube_v1.2_h0.0001_f50000_r10000/{RECLAIMED}"
    RECLAIM_DETAIL = "spot reclamation notice received; job did not complete \u2014 re-run it"

    def _pilots(self):
        """A pilot submit-only run: the launch receipts (label -> fleet job id) and each job directory."""
        calls = JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        return {c["label"]: json.loads((c["dir"] / "job.json").read_text())["job_id"] for c in calls}

    @staticmethod
    def _fleet(status_of):
        """A fake klt for ``collect``: ``--job-status`` answered by ``status_of(job id)``, ``--attach`` as a job that ran to done."""
        def fake_klt(cmd, capture_output, text, timeout):
            if "--job-status" in cmd:
                return subprocess.CompletedProcess(cmd, 0, json.dumps(status_of(cmd[cmd.index("--job-status") + 1])), "")
            report = {"status": "pass", "environment": {"remote": {"job_id": cmd[cmd.index("--attach") + 1], "state": "done", "elapsed_seconds": 139.0},
                                                        "netlist_sha256": hashlib.sha256((Path(cmd[2]).parent / "netlist.spice").read_bytes()).hexdigest()},
                      "corners": [{"process": "tt", "supply_v": {"vset": v}, "temperature_c": -40, "status": "pass"} for v in (2.97, 3.3, 3.63)]}
            return subprocess.CompletedProcess(cmd, 0, json.dumps(report), "")
        return fake_klt

    @staticmethod
    def _done(jid):
        return {"job_id": jid, "state": "done", "elapsed_seconds": 139}

    def _reclaimed(self, age_s, **extra):
        seen = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(seconds=age_s)
        return {"state": "interrupted", "terminal": False, "detail": self.RECLAIM_DETAIL, "updated_at": seen.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "elapsed_seconds": 472, "stale": True, "stale_seconds": float(age_s), **extra}

    def _collect(self, status_of, *flags):
        argv, real_attach = [], rb.sim_common.attach_submitted

        def spy_attach(d, job_id, **kw):  # the real attach_submitted; only klt itself is faked
            argv.append(job_id)
            return real_attach(d, job_id, **kw)

        rc, out = self._main(["collect", "--run-id", "r1", "--variant", "reltol2e-4-klu", *flags],
                             att=mock.patch.object(rb.sim_common, "attach_submitted", side_effect=spy_attach),
                             klt=mock.patch.object(rb.sim_common.subprocess, "run", side_effect=self._fleet(status_of)),
                             tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD))
        return rc, out, argv

    def _retry(self):
        """``run --retry-failed --submit-only`` with only klt faked: the real ``submit_prepared`` (archiving included), a new job id per launch."""
        launched = []

        def fake_klt(cmd, **kw):  # takes the submit too, which passes `stderr=` rather than capturing
            launched.append(Path(cmd[2]).parent.name)
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"schema_version": 1, "status": "submitted", "job_id": f"klt-sim-new-{len(launched)}"}), "")
        stack, out = self._patches(klt=mock.patch.object(rb.sim_common.subprocess, "run", side_effect=fake_klt),
                                   tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD), state=mock.patch.object(rb, "source_state", return_value=self.GI),
                                   drift=mock.patch.object(rb, "deck_drift", return_value=[]), store=mock.patch.object(rb.evidence_store, "preflight_or_exit", return_value=None))
        with stack:
            rc = rb.main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        return rc, out.getvalue(), launched

    def test_a_spot_reclaimed_job_is_recorded_from_the_fleet_status_and_submitted_again(self):
        ids = self._pilots()
        gone = ids[self.RECLAIMED]
        rc, out, attached = self._collect(lambda jid: self._reclaimed(3600, job_id=jid) if jid == gone else self._done(jid))
        self.assertEqual(rc, 0)
        self.assertEqual(sorted(attached), sorted(set(ids.values()) - {gone}))  # no attach: it would only poll out klt's grace to print the same state
        self.assertIn(f"[reclaimed] {self.RECLAIM_KEY}: fleet job {gone} was reclaimed by Spot 472 s into its run", out)
        d = self.td / "r1" / self.RECLAIM_KEY
        # the receipt is archived as the attempt it was, the fleet's status beside it; the job directory is a never-submitted one again
        self.assertEqual(sorted(p.name for p in d.iterdir()), ["attempt1", "netlist.spice", "request.json"])
        self.assertEqual(sorted(p.name for p in (d / "attempt1").iterdir()), ["fleet-status.json", "job.json"])
        status = json.loads((d / "attempt1" / "fleet-status.json").read_text())
        self.assertEqual((json.loads((d / "attempt1" / "job.json").read_text())["job_id"], status["state"]), (gone, "interrupted"))
        self.assertEqual(rb.sim_common.attempt_messages(d, self.td / "r1", self.td),
                         [f"fleet job {gone} interrupted: {self.RECLAIM_DETAIL} (472 s before the reclaim; {status['updated_at']}; no report: klt sim --job-status)"])
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], ["launched"] * 3 + ["collected"] * 3)
        ev = next(e for e in events if e["event"] == "collected" and e["fleet_job_id"] == gone)
        self.assertEqual((ev["state"], ev["elapsed_seconds"], ev["report_status"], ev["basis"], ev["fleet_status"]["detail"], ev["netlist_sha256"]),
                         ("interrupted", 472, None, rb.JOB_STATUS_BASIS, self.RECLAIM_DETAIL, hashlib.sha256((d / "netlist.spice").read_bytes()).hexdigest()))
        self.assertTrue(all(e["basis"] == rb.REPORT_BASIS for e in events if e["event"] == "collected" and e["fleet_job_id"] != gone))
        jobs = rb.ledger_jobs("r1")
        self.assertEqual((jobs[self.RECLAIM_KEY]["interrupted"], jobs[self.RECLAIM_KEY]["pending"], jobs[self.RECLAIM_KEY]["fleet_job_id"]),
                         ({"basis": rb.JOB_STATUS_BASIS, "fleet_job_id": gone}, False, gone))
        self.assertEqual(rb.ledger_summary("r1")["jobs"][self.RECLAIM_KEY]["interrupted"], jobs[self.RECLAIM_KEY]["interrupted"])
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [])  # nothing a retry could launch twice
        rc, out, submits = self._retry()
        self.assertEqual((rc, submits), (0, [self.RECLAIMED]))  # the retry submits exactly the reclaimed job, under a new fleet job id
        self.assertIn("retrying 1 job(s) without a usable report (variant reltol2e-4-klu), capacity_wait_s=600.0; 1 of them Spot-reclaimed on their last launch", out)
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], "klt-sim-new-1")
        self.assertTrue((d / "attempt1" / "fleet-status.json").is_file())  # the reclaimed attempt stays on record
        s = rb.ledger_jobs("r1")[self.RECLAIM_KEY]
        self.assertEqual(([e["fleet_job_id"] for e in s["launches"]], s["interrupted"], s["pending"]), ([gone, "klt-sim-new-1"], None, True))
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [self.RECLAIM_KEY])
        with self.assertRaises(SystemExit) as cm:
            self._retry()
        self.assertIn(f"1 job(s) were launched with --submit-only and are not collected yet (first: {self.RECLAIM_KEY})", str(cm.exception))

    def test_a_fresh_host_restores_nothing_for_a_reclaimed_launch_and_never_resubmits_a_collected_job(self):
        ids = self._pilots()
        gone = ids[self.RECLAIMED]
        self._collect(lambda jid: self._reclaimed(3600, job_id=jid) if jid == gone else self._done(jid))
        shutil.rmtree(self.td / "r1")  # the collecting host's run directory is gone; only the ledger survives
        rc, out = self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"], tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD))
        self.assertEqual(rc, 0)
        self.assertIn("rebuilt 2 job director(y/ies)", out)  # the two collected jobs' receipts, so `collect` can attach again; the reclaimed launch has nothing to attach to
        self.assertFalse((self.td / "r1" / self.RECLAIM_KEY).exists())
        self.assertIn("2 launched and not collected", out)
        with self.assertRaises(SystemExit) as cm:  # and until they are attached again, the retry guard holds on the ledger's word
            self._retry()
        self.assertIn("2 job(s) were launched with --submit-only and are not collected yet", str(cm.exception))
        rc, out, attached = self._collect(self._done)
        self.assertEqual(sorted(attached), sorted(set(ids.values()) - {gone}))
        rc, out, launched = self._retry()  # the two are collected: never launched twice; the reclaimed job is submitted again
        self.assertEqual((rc, launched), (0, [self.RECLAIMED]))
        self.assertNotIn("[kept]", out)

    def test_a_job_whose_attach_failed_is_attached_again_never_launched_twice(self):
        ids = self._pilots()
        gone = ids[self.RECLAIMED]
        argv, real_attach = [], rb.sim_common.attach_submitted

        def spy_attach(d, job_id, **kw):
            argv.append(job_id)
            return real_attach(d, job_id, **kw)

        def flaky_klt(cmd, capture_output, text, timeout):  # one attach fails: klt prints no report, its envelope goes to stderr
            if "--attach" in cmd and cmd[cmd.index("--attach") + 1] == gone:
                return subprocess.CompletedProcess(cmd, 1, "", json.dumps({"error": {"code": "outdir_locked", "message": "owned by another run"}}))
            return self._fleet(self._done)(cmd, capture_output, text, timeout)
        rc, out = self._main(["collect", "--run-id", "r1", "--variant", "reltol2e-4-klu"],
                             att=mock.patch.object(rb.sim_common, "attach_submitted", side_effect=spy_attach),
                             klt=mock.patch.object(rb.sim_common.subprocess, "run", side_effect=flaky_klt),
                             tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD))
        self.assertEqual(sorted(argv), sorted(ids.values()))
        ev = next(e for e in rb.ledger_read("r1") if e["event"] == "collected" and e["fleet_job_id"] == gone)
        self.assertEqual((ev["state"], ev["basis"]), (None, rb.REPORT_BASIS))
        # the failed attach accounts for nothing (review of 2416ce62): the job stays outstanding, so a retry is refused until it is attached again
        with self.assertRaises(SystemExit) as cm:
            self._retry()
        self.assertIn("were launched with --submit-only and are not collected yet", str(cm.exception))
        self.assertTrue(rb.ledger_jobs("r1")[self.RECLAIM_KEY]["pending"])
        rc, out, attached = self._collect(self._done)
        self.assertEqual(attached, [gone])

    def test_a_freshly_reclaimed_job_is_attached_and_reattach_attaches_regardless(self):
        ids = self._pilots()
        gone = ids[self.RECLAIMED]
        rc, out, attached = self._collect(lambda jid: self._reclaimed(60, job_id=jid) if jid == gone else self._done(jid))
        self.assertEqual(sorted(attached), sorted(ids.values()))  # inside klt's grace the attach waits for the fleet's reconcile, as klt designs it
        self.assertNotIn("[reclaimed]", out)
        self.assertTrue(all(e["basis"] == rb.REPORT_BASIS for e in rb.ledger_read("r1") if e["event"] == "collected"))
        rc, out, attached = self._collect(lambda jid: self._reclaimed(3600, job_id=jid) if jid == gone else self._done(jid), "--reattach")
        self.assertEqual(sorted(attached), sorted(ids.values()))  # past the grace too, when asked explicitly
        self.assertNotIn("[reclaimed]", out)
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["launched"] * 3 + ["collected"] * 6)
        self.assertTrue(all(not s["interrupted"] for s in rb.ledger_jobs("r1").values()))

    def test_an_unknown_fleet_status_falls_back_to_the_attach(self):
        ids = self._pilots()
        gone = ids[self.RECLAIMED]
        envelope = {"schema_version": 1, "error": {"command": "sim", "code": "batch_job_not_found", "message": "no batch job under jobs/"}}
        rc, out, attached = self._collect(lambda jid: envelope if jid == gone else self._done(jid))
        self.assertEqual(sorted(attached), sorted(ids.values()))  # klt's error envelope is "not known", never a state
        self.assertNotIn("[reclaimed]", out)
        self.assertTrue(all(e["basis"] == rb.REPORT_BASIS for e in rb.ledger_read("r1") if e["event"] == "collected"))

    def test_a_report_that_says_reclaimed_is_submitted_again_and_kept_as_the_earlier_attempt(self):
        ids = self._pilots()
        gone = ids[self.RECLAIMED]
        d = self.td / "r1" / self.RECLAIM_KEY

        def attach_reclaimed(cmd, capture_output, text, timeout):  # the attach klt gives once its grace ran out: every corner batch_job_interrupted
            if "--job-status" in cmd:
                return subprocess.CompletedProcess(cmd, 0, json.dumps(self._reclaimed(60, job_id=cmd[cmd.index("--job-status") + 1])), "")
            report = {"status": "error", "environment": {"remote": {"job_id": cmd[cmd.index("--attach") + 1], "state": "interrupted", "elapsed_seconds": 472.0}},
                      "corners": [{"process": "tt", "supply_v": {"vset": v}, "temperature_c": 27, "status": "error",
                                   "diagnostics": [{"severity": "error", "code": "batch_job_interrupted", "message": "reclaimed"}]} for v in (2.97, 3.3, 3.63)]}
            return subprocess.CompletedProcess(cmd, 4, json.dumps(report), "")
        real_attach = rb.sim_common.attach_submitted
        rc, out = self._main(["collect", "--run-id", "r1", "--variant", "reltol2e-4-klu"],
                             att=mock.patch.object(rb.sim_common, "attach_submitted", side_effect=real_attach),
                             klt=mock.patch.object(rb.sim_common.subprocess, "run", side_effect=attach_reclaimed),
                             tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD))
        self.assertEqual(rc, 0)
        self.assertTrue(rb.report_interrupted(d / "report.json"))
        s = rb.ledger_jobs("r1")[self.RECLAIM_KEY]
        self.assertEqual((s["interrupted"], s["pending"]), ({"basis": rb.REPORT_BASIS, "fleet_job_id": gone}, False))
        self.assertEqual(rb.restore_needed("r1", self.td / "r1", MAN, "reltol2e-4-klu"), [])  # its receipt is here; a report exists, so a fresh host restores it
        rc, out, launched = self._retry()
        self.assertEqual((rc, sorted(launched)), (0, sorted(ids)))  # a report that holds no result: submitted again (every job here), each report archived as the earlier attempt
        self.assertEqual(sorted(p.name for p in (d / "attempt1").iterdir()), ["job.json", "klt.stderr", "report.json"])
        self.assertEqual((json.loads((d / "attempt1" / "report.json").read_text())["environment"]["remote"]["state"],
                          json.loads((d / "job.json").read_text())["job_id"].startswith("klt-sim-new-"), (d / "report.json").is_file()), ("interrupted", True, False))
        self.assertIn("3 of them Spot-reclaimed on their last launch", out)

    def test_collect_only_job_narrows_the_attach_and_leaves_the_rest_pending(self):
        ids = self._pilots()
        rc, out, attached = self._collect(self._done, "--only-job", "control__tt_-40c")
        self.assertEqual((rc, attached), (0, [ids["control__tt_-40c"]]))
        with self.assertRaises(SystemExit) as cm:
            JobSplit._run(self, self.td, ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", "--submit-only"])
        self.assertIn("2 job(s) were launched with --submit-only and are not collected yet", str(cm.exception))
        rc, out, attached = self._collect(self._done, "--only-job", self.RECLAIMED, "--only-job", "recovery_v1.2_h0.0001_f2000_r100000__tt_-40c")
        self.assertEqual(sorted(attached), sorted(set(ids.values()) - {ids["control__tt_-40c"]}))
        self.assertIn("control/control__tt_-40c: already collected", out)
        with self.assertRaises(SystemExit) as cm:
            self._collect(self._done, "--only-job", "no-such-job")
        self.assertIn("--only-job names no declared job of this manifest: ['no-such-job']", str(cm.exception))

    def test_interrupted_predicates(self):
        with tempfile.TemporaryDirectory() as td:
            rp = Path(td) / "report.json"
            self.assertFalse(rb.report_interrupted(rp))
            for rep, want in [({"corners": [{"diagnostics": [{"code": "batch_job_interrupted"}]}]}, True),
                              ({"environment": {"remote": {"state": "interrupted"}}, "corners": []}, True),
                              ({"corners": [{"diagnostics": [{"code": "batch_job_interrupted"}]}, {"diagnostics": [{"code": "batch_job_timeout"}]}]}, False),
                              ({"corners": [{"diagnostics": [{"code": "batch_job_timeout"}]}]}, False), ({"corners": []}, False)]:
                with self.subTest(rep=rep):
                    rp.write_text(json.dumps(rep))
                    self.assertEqual(rb.report_interrupted(rp), want)
        self.assertTrue(rb.interrupted_past_grace(self._reclaimed(3600), {}))
        self.assertFalse(rb.interrupted_past_grace(self._reclaimed(60), {}))
        self.assertFalse(rb.interrupted_past_grace(self._done("x"), {}))
        self.assertFalse(rb.interrupted_past_grace(dict(self._reclaimed(3600), state="running"), {}))
        self.assertTrue(rb.interrupted_past_grace(self._reclaimed(3600, updated_at="not a time"), {}))  # stale_seconds when updated_at does not parse
        self.assertTrue(rb.interrupted_past_grace(self._reclaimed(60), {"batch": {"interrupted_grace_s": 30}}))  # the request's own grace wins
        self.assertFalse(rb.interrupted_past_grace(self._reclaimed(3600), {"batch": {"interrupted_grace_s": 7200}}))
        self.assertFalse(rb.interrupted_past_grace(dict(self._reclaimed(60), updated_at=None, stale_seconds=None), {}))

    def test_job_attribution_predicates_classify_the_document_that_passed_the_usability_test(self):
        """Issue #833: ``report_usable`` used to test one read of report.json and the attribution predicates to classify a second.  A report
        replaced between the two was matched on a document that never passed the test.  Here the first read is a usable old-job report and
        the second a new-job envelope without corners: the same-job predicate used to match the envelope, and now declines it."""
        old_job = {"status": "pass", "corners": [{"process": "tt", "status": "pass"}], "environment": {"remote": {"job_id": "klt-sim-old"}}}
        envelope = {"error": {"code": "batch_no_capacity", "message": "fleet is full"}, "environment": {"remote": {"job_id": "klt-sim-new"}}}
        with tempfile.TemporaryDirectory() as td:
            rp = Path(td) / "report.json"
            rp.write_text(json.dumps(old_job))
            for predicate, fid, want in ((rb.report_of_job, "klt-sim-new", False), (rb.report_of_job, "klt-sim-old", True),
                                         (rb.report_of_other_job, "klt-sim-new", True), (rb.report_of_other_job, "klt-sim-old", False)):
                reads = []

                def read_text(self, first=json.dumps(old_job), then=json.dumps(envelope)):
                    reads.append(self)
                    return first if len(reads) == 1 else then

                with self.subTest(predicate=predicate.__name__, fleet_job_id=fid):
                    with mock.patch.object(Path, "read_text", read_text):
                        self.assertEqual(predicate(rp, fid), want)
                    self.assertEqual(reads, [rp])  # one read: the envelope never took part

    def test_job_attribution_rules_on_a_stable_report(self):
        """Unchanged by issue #833, which moved only where the document comes from: nothing unusable is attributed, a poll-timeout report of
        the job itself is neither collected nor held, and one of another job is an earlier attempt's."""
        timeout = {"status": "error", "environment": {"remote": {"job_id": "klt-sim-1", "state": "running"}},
                   "corners": [{"status": "error", "diagnostics": [{"code": "batch_poll_timeout"}]}]}
        done = {"status": "pass", "environment": {"remote": {"job_id": "klt-sim-1", "state": "SUCCEEDED"}}, "corners": [{"status": "pass"}]}
        with tempfile.TemporaryDirectory() as td:
            rp = Path(td) / "report.json"
            for body, want in ((None, (False, False)), ("not json", (False, False)), ("[]", (False, False)),
                               (json.dumps({"error": {"code": "batch_no_capacity"}}), (False, False)), (json.dumps({"corners": []}), (False, False)),
                               (json.dumps(done), (True, False)), (json.dumps(timeout), (False, False)),
                               (json.dumps({**timeout, "environment": {"remote": {"job_id": "klt-sim-2", "state": "running"}}}), (False, True))):
                with self.subTest(body=body):
                    if body is not None:
                        rp.write_text(body)
                    self.assertEqual((rb.report_of_job(rp, "klt-sim-1"), rb.report_of_other_job(rp, "klt-sim-1")), want)
            rp.write_text(json.dumps(done))
            self.assertEqual((rb.report_of_job(rp, None), rb.report_of_other_job(rp, None)), (False, False))  # no ledger launch to attribute to

    def test_the_archival_predicate_keeps_its_own_policy(self):
        """``report_of_earlier_attempt`` stays apart from the usability predicates (issue #833): a file that cannot be shown to be the current
        launch's is an earlier attempt's, usable or not, and one naming the job is its own even when it carries no corners."""
        with tempfile.TemporaryDirectory() as td:
            rp = Path(td) / "report.json"
            self.assertFalse(rb.report_of_earlier_attempt(rp, "klt-sim-1"))
            for body, want in (("not json", True), ("[]", True), ("null", True), (json.dumps({"error": {"code": "batch_no_capacity"}}), True),
                               (json.dumps({"corners": []}), True),
                               (json.dumps({"environment": {"remote": {"job_id": "klt-sim-2"}}, "corners": []}), True),
                               (json.dumps({"environment": {"remote": {"job_id": "klt-sim-1"}}}), False),
                               (json.dumps({"environment": {"remote": {"job_id": "klt-sim-1"}}, "corners": []}), False)):
                with self.subTest(body=body):
                    rp.write_text(body)
                    self.assertEqual(rb.report_of_earlier_attempt(rp, "klt-sim-1"), want)

    def _fleet_inputs(self, root, units, cap=True, timeout_s=7200):
        """Per fleet job, what klt uploaded: the deck and the runner-side request form; plus the S3 listing's index."""
        inputs = root / "inputs"
        index = {}
        for r, j in units:
            fid = "klt-sim-" + hashlib.sha1(j["job"].encode()).hexdigest()[:12]
            d = inputs / fid
            d.mkdir(parents=True)
            (d / "netlist.cir").write_text(rb.build_netlist(self.HEAD, r, MAN, "reltol2e-4-klu"))
            rq = rb.build_job_request(j, r, MAN, "batch", 600, rb.waveform_cap_of(MAN, "reltol2e-4-klu") if cap else None)
            rq.pop("batch")
            rq.update(netlist="netlist.cir", backend="local-parallel")
            if timeout_s != 7200:
                rq["options"]["timeout_s"] = timeout_s
            (d / "request.json").write_text(json.dumps(rq))
            index[fid] = {"uploaded_at": "2026-12-07T17:23:14Z", "state": "done", "elapsed_seconds": 393}
        (inputs / "index.json").write_text(json.dumps(index))
        return inputs, index

    def _counting_adopt_patches(self):
        """Patches counting ``build_netlist`` calls and ``_sha`` calls on generated deck text (uploaded files are digested separately)."""
        built = set()
        real_build, real_sha = rb.build_netlist, rb._sha
        def build(*a, **k):
            deck = real_build(*a, **k)
            built.add(deck)
            return deck
        builds = mock.Mock(side_effect=build)
        deck_hashes = mock.Mock(side_effect=real_sha)
        def sha(text):
            if isinstance(text, str) and text in built:
                deck_hashes(text)
            return real_sha(text)
        return builds, (lambda: deck_hashes.call_count), (mock.patch.object(rb, "build_netlist", builds), mock.patch.object(rb, "_sha", sha))

    def test_adopt_registers_stranded_fleet_jobs_from_their_uploaded_inputs(self):
        units = [(r, j) for r in rb.plan_requests(MAN) for j in rb.plan_jobs(MAN, r)][:4]  # one request's jobs: the same deck, four corner matrices
        inputs, index = self._fleet_inputs(self.td, units)
        fids = {j["job"]: "klt-sim-" + hashlib.sha1(j["job"].encode()).hexdigest()[:12] for r, j in units}
        sha = subprocess.run(["git", "-C", str(rb.REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        HEAD = mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD)
        abandon = fids[next(j["job"] for r, j in units if j["job"].endswith("sf_-40c-125c"))]
        argv = ["adopt", "--run-id", "r9", "--variant", "reltol2e-4-klu", "--job-inputs", str(inputs), "--source-sha", sha, "--abandon", abandon]
        tags = len(rb.selected_rerun_tags(MAN))  # one deck per declared request tag, however many jobs cut it (issue #729)
        self.assertGreater(len(rb.declared_units(MAN, "reltol2e-4-klu")), tags)
        builds, hashes, counting = self._counting_adopt_patches()
        rc, out = self._main(argv, tb=HEAD, builds=counting[0], hashes=counting[1])
        self.assertEqual(rc, 0)
        self.assertEqual(builds.call_count, tags)
        self.assertEqual(hashes(), tags)  # each generated deck is hashed once, not once per job or per ledger write
        self.assertIn("adopted 3 fleet job(s), 1 abandoned, 0 left as they are", out)
        self.assertIn("nothing launched", out)
        events = rb.ledger_read("r9")
        self.assertEqual(sorted(e["event"] for e in events), ["abandoned", "adopted", "adopted", "adopted"])
        for e in events:
            r, j = next((r, j) for r, j in units if j["job"] == e["job"])
            self.assertEqual((e["source"]["sha_full"], e["source"]["pushed_to_remote"], e["launched_at"]), (sha, True, "2026-12-07T17:23:14Z"))
            self.assertEqual(e["fleet_inputs"]["index"], index[e["fleet_job_id"]])
            d = rb.job_dir(self.td / "r9", r, j)
            if e["event"] == "adopted":
                self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], e["fleet_job_id"])
                uploaded = inputs / e["fleet_job_id"] / "netlist.cir"
                self.assertEqual((d / "netlist.spice").read_text(), uploaded.read_text())  # the deck that matched is the deck written
                self.assertEqual(rb._sha((d / "netlist.spice").read_text()), hashlib.sha256(uploaded.read_bytes()).hexdigest())  # ... and it is the uploaded one's digest
                self.assertEqual((d / "fleet-inputs" / "netlist.cir").read_bytes(), uploaded.read_bytes())
                self.assertEqual(e["netlist_sha256"], e["fleet_inputs"]["netlist_sha256"])  # the ledger entry names that same deck
                self.assertEqual(e["netlist_sha256"], hashlib.sha256(uploaded.read_bytes()).hexdigest())  # ... and that deck is the uploaded one, not merely self-consistent
                self.assertEqual(json.loads((d / "request.json").read_text())["options"]["waveform_max_bytes"], MAN["tightened_rerun"]["waveform_cap"]["bytes"])
                self.assertTrue((d / "fleet-inputs" / "request.json").is_file())
                self.assertEqual(e["waveform_max_bytes"], MAN["tightened_rerun"]["waveform_cap"]["bytes"])
            else:
                self.assertFalse(d.exists())
                self.assertIn("never launched", e["reason"])
        meta = json.loads((self.td / "r9" / "run.json").read_text())
        self.assertEqual((meta["submit_mode"], meta["source"]["sha_full"], len(meta["submitted_jobs"]), meta["solver_variant"]), ("submit-only", sha, 3, "reltol2e-4-klu"))
        jobs = rb.ledger_jobs("r9")
        sf = "cube_v2_h1em05_f2000_r10000/cube_v2_h1em05_f2000_r10000__sf_-40c-125c"
        self.assertEqual(sorted(k for k, s in jobs.items() if s["pending"]), sorted(k for k in jobs if k != sf))
        self.assertEqual((jobs[sf]["fleet_job_id"], list(jobs[sf]["abandoned"])), (None, [abandon]))
        builds, hashes, counting = self._counting_adopt_patches()
        rc, out = self._main(argv, tb=HEAD, builds=counting[0], hashes=counting[1])  # adopting the same fleet jobs again changes nothing; the ledger never holds two launches of one job
        self.assertEqual(rc, 0)
        self.assertEqual(builds.call_count, tags)
        self.assertEqual(hashes(), tags)
        self.assertIn("adopted 0 fleet job(s), 0 abandoned, 4 left as they are", out)
        self.assertEqual(len(rb.ledger_read("r9")), 4)
        with self._patches(tb=HEAD)[0], self.assertRaises(SystemExit) as cm:  # an unknown commit refuses
            rb.main([*argv, "--source-sha", "0" * 40])
        self.assertIn("is not a commit of this repository", str(cm.exception))
        bad = json.loads((inputs / abandon / "request.json").read_text())
        bad["corners"]["process"] = ["xx"]
        (inputs / abandon / "request.json").write_text(json.dumps(bad))
        with self._patches(tb=HEAD)[0], self.assertRaises(SystemExit) as cm:  # so does a fleet job whose corner matrix is no declared job's
            rb.main(argv)
        self.assertIn("match 0 declared job(s)", str(cm.exception))
        with self._patches(tb=HEAD)[0], self.assertRaises(SystemExit) as cm:  # and --abandon naming a fleet job that is not there
            rb.main([*argv, "--abandon", "klt-sim-none"])
        self.assertIn("absent from --job-inputs", str(cm.exception))
        drifted, _ = self._fleet_inputs(self.td / "d", units[:1])  # an uploaded deck no declared deck hashes to: refused before anything is written
        deck = drifted / fids[units[0][1]["job"]] / "netlist.cir"
        deck.write_text(deck.read_text() + "* a line no declared deck carries\n")
        with self._patches(tb=HEAD)[0], self.assertRaises(SystemExit) as cm:
            rb.main(["adopt", "--run-id", "r10", "--variant", "reltol2e-4-klu", "--job-inputs", str(drifted), "--source-sha", sha])
        self.assertIn(f"{deck.parent.name}: its uploaded deck and corner matrix match 0 declared job(s)", str(cm.exception))
        self.assertFalse((self.td / "r10").exists())
        self.assertFalse(rb.ledger_path("r10").exists())

    EMPTY_RECEIPT = {"schema_version": 1, "status": "error", "error": {"code": "batch_no_capacity", "message": "fleet full"}}

    def _pilot(self):
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        return r, next(j for j in rb.plan_jobs(MAN, r) if j["pilot"])

    def test_restore_replaces_a_stale_empty_receipt_with_the_ledgers_fleet_job(self):
        # host A kept the receipt of its capacity refusal; host B then launched the job and A's ledger carries the new id
        r, pilot = self._pilot()
        d = rb.job_dir(self.td / "r1", r, pilot)
        d.mkdir(parents=True)
        (d / "job.json").write_text(json.dumps(self.EMPTY_RECEIPT))
        (d / "klt.stderr").write_text("fleet full")
        base = {"tag": r["tag"], "job": pilot["job"], "submit_mode": "submit-only", "solver_variant": "reltol2e-4-klu"}
        rb.ledger_append("r1", {**base, "event": "refused", "fleet_job_id": None, "receipt": self.EMPTY_RECEIPT, "refusal": {"code": "batch_no_capacity", "definitive": True}})
        rb.ledger_append("r1", {**base, "event": "launched", "fleet_job_id": "klt-sim-b", "receipt": {"schema_version": 1, "status": "submitted", "job_id": "klt-sim-b"}})
        key = rb.ledger_key(r["tag"], pilot["job"])
        self.assertEqual([k for k, *_ in rb.restore_needed("r1", self.td / "r1", MAN, "reltol2e-4-klu")], [key])  # the receipt here is not the current launch's
        rc, out = self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"], tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD))
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], "klt-sim-b")  # collect attaches to the verified fleet job
        self.assertEqual(json.loads((d / "attempt1" / "job.json").read_text()), self.EMPTY_RECEIPT)  # the earlier attempt is kept, not overwritten
        self.assertEqual(rb.restore_needed("r1", self.td / "r1", MAN, "reltol2e-4-klu"), [])  # and a second restore leaves it alone
        self.assertEqual([str(p.parent.relative_to(self.td / "r1")) for p in rb.launched_receipts(self.td / "r1")], [key])

    def test_adopt_replaces_an_empty_receipt_left_by_a_lost_launch_response(self):
        r, pilot = self._pilot()
        inputs, _ = self._fleet_inputs(self.td, [(r, pilot)])
        fid = next(p.name for p in inputs.iterdir() if p.is_dir())
        d = rb.job_dir(self.td / "r8", r, pilot)
        d.mkdir(parents=True)
        (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted"}))  # no job id: nobody could say whether the fleet took the job
        rb.ledger_append("r8", {"event": "refused", "tag": r["tag"], "job": pilot["job"], "fleet_job_id": None, "submit_mode": "submit-only", "solver_variant": "reltol2e-4-klu",
                                "receipt": {"schema_version": 1, "status": "submitted"}, "attempt_started_utc": "2026-12-07T17:00:00Z",
                                "refusal": {"code": "batch_submit_failed", "message": "x", "definitive": False}})
        key = rb.ledger_key(r["tag"], pilot["job"])
        self.assertEqual(rb.pending_launches("r8", self.td / "r8"), [key])  # uncertain
        sha = subprocess.run(["git", "-C", str(rb.REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        rc, out = self._main(["adopt", "--run-id", "r8", "--variant", "reltol2e-4-klu", "--job-inputs", str(inputs), "--source-sha", sha, "--lost-attempt", "1", "--attempt-evidence", "client log names the job"],
                             tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD))
        self.assertEqual(rc, 0)
        self.assertIn("adopted 1 fleet job(s), 0 abandoned, 0 left as they are", out)
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], fid)
        self.assertEqual(json.loads((d / "attempt1" / "job.json").read_text()), {"schema_version": 1, "status": "submitted"})
        self.assertEqual((rb.ledger_jobs("r8")[key]["uncertain"], rb.pending_launches("r8", self.td / "r8")), (False, [key]))  # now a known fleet job, collectable

    def test_adopt_registers_a_lost_retry_beside_its_collected_interrupted_original(self):
        r, pilot = self._pilot()
        inputs, _ = self._fleet_inputs(self.td, [(r, pilot)])
        fid = next(p.name for p in inputs.iterdir() if p.is_dir())
        run_dir = self.td / "r8"
        d = rb.job_dir(run_dir, r, pilot)
        d.mkdir(parents=True)
        (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": "klt-sim-orig"}))
        (d / "report.json").write_text(json.dumps({"status": "error", "corners": [], "environment": {"remote": {"job_id": "klt-sim-orig", "state": "interrupted"}}}))
        base = {"tag": r["tag"], "job": pilot["job"], "submit_mode": "submit-only", "solver_variant": "reltol2e-4-klu"}
        rb.ledger_append("r8", {**base, "event": "launched", "fleet_job_id": "klt-sim-orig", "launched_at": "2026-12-07T16:00:00Z"})
        rb.ledger_append("r8", {**base, "event": "collected", "fleet_job_id": "klt-sim-orig", "state": "interrupted", "basis": rb.REPORT_BASIS})
        rb.ledger_append("r8", {**base, "event": "refused", "fleet_job_id": None, "receipt": None, "attempt_started_utc": "2026-12-07T17:00:00Z",
                                "refusal": {"code": "batch_submit_failed", "message": "x", "definitive": False}})
        key = rb.ledger_key(r["tag"], pilot["job"])
        self.assertEqual(rb.pending_launches("r8", run_dir), [key])
        sha = subprocess.run(["git", "-C", str(rb.REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        rc, out = self._main(["adopt", "--run-id", "r8", "--variant", "reltol2e-4-klu", "--job-inputs", str(inputs), "--source-sha", sha, "--lost-attempt", "3", "--attempt-evidence", "client log names the job"],
                             tb=mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD))
        self.assertEqual(rc, 0)
        self.assertIn("adopted 1 fleet job(s)", out)
        s = rb.ledger_jobs("r8")[key]
        self.assertEqual((s["fleet_job_id"], s["uncertain"], s["pending"]), (fid, False, True))
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], fid)
        self.assertEqual(json.loads((d / "attempt1" / "report.json").read_text())["environment"]["remote"]["job_id"], "klt-sim-orig")  # history kept

    def test_adopt_takes_the_waveform_cap_from_the_jobs_own_request_and_refuses_any_other_difference(self):
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        pilot = next(j for j in rb.plan_jobs(MAN, r) if j["pilot"])
        inputs, _ = self._fleet_inputs(self.td, [(r, pilot)], cap=False)  # launched before the cap was declared
        sha = subprocess.run(["git", "-C", str(rb.REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        HEAD = mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD)
        rc, _ = self._main(["adopt", "--run-id", "r8", "--variant", "reltol2e-4-klu", "--job-inputs", str(inputs), "--source-sha", sha], tb=HEAD)
        self.assertEqual(rc, 0)
        e = rb.ledger_read("r8")[0]
        self.assertIsNone(e["waveform_max_bytes"])
        self.assertNotIn("waveform_max_bytes", json.loads((rb.job_dir(self.td / "r8", r, pilot) / "request.json").read_text())["options"])
        other, _ = self._fleet_inputs(self.td / "b", [(r, pilot)], timeout_s=99)
        with self._patches(tb=HEAD)[0], self.assertRaises(SystemExit) as cm:
            rb.main(["adopt", "--run-id", "r7", "--variant", "reltol2e-4-klu", "--job-inputs", str(other), "--source-sha", sha])
        self.assertIn("differs from the regenerated one in ['options']", str(cm.exception))
        self.assertFalse((self.td / "r7").exists())

    @unittest.skipUnless(TightenedRerunDeclared.SRC.is_file(), "source record not on disk")
    def test_record_cites_the_ledger_and_each_job_launch(self):
        build, here = self.td / "build", self.td / "here"
        (build / "run1").mkdir(parents=True)
        here.mkdir()
        split = rb.job_split_of(MAN)
        (build / "run1" / "run.json").write_text(json.dumps(
            {"klt_client": "test", "solver_variant": "reltol2e-4-klu", "submit_mode": "submit-only", "source": {"dirty": False, "sha_full": "c" * 40},
             "job_split": {"groups_per_job": 3, "pilot_groups": split["pilot_groups"]}, "restored_from_ledger": {"host": "h", "at_utc": "t", "events": 3, "sha256": "x"}}))
        req = rb.plan_requests(MAN)[0]
        jobs = rb.plan_jobs(MAN, req)
        src = {"sha": "c913bb7", "sha_full": "c" * 40}
        for ev in ({"event": "launched", "tag": req["tag"], "job": jobs[0]["job"], "fleet_job_id": "klt-sim-1", "launched_at": "2026-12-07T17:23:14Z", "source": src, "host": "h1"},
                   {"event": "refused", "tag": req["tag"], "job": jobs[1]["job"], "fleet_job_id": None, "refusal": {"code": "batch_no_capacity", "message": "fleet full"}, "source": src},
                   {"event": "adopted", "tag": req["tag"], "job": jobs[2]["job"], "fleet_job_id": "klt-sim-9", "launched_at": "2026-12-07T17:23:38Z", "source": src, "host": "h2"},
                   {"event": "abandoned", "tag": req["tag"], "job": jobs[3]["job"], "fleet_job_id": "klt-sim-8", "reason": "never launched"},
                   {"event": "collected", "tag": req["tag"], "job": jobs[0]["job"], "fleet_job_id": "klt-sim-1", "state": "done", "elapsed_seconds": 393.0}):
            rb.ledger_append("run1", ev)
        ns = mock.Mock(run_id="run1", variant="reltol2e-4-klu", compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
        with mock.patch.object(rb, "BUILD", build), mock.patch.object(rb, "source_state", return_value=self.GI), \
                mock.patch.object(rb, "deck_drift", return_value=[]), _fake_store(), \
                mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD):  # record rebuilds the two launched jobs from the ledger first
            self.assertEqual(rb.cmd_record(ns), 0)
        rec = json.loads(next((here / "records").glob("*.json")).read_text())
        ll = rec["launch_ledger"]
        self.assertEqual((ll["path"], ll["events"]), (str(here / "launch-ledger" / "run1.jsonl"), 5))  # outside the repo here: absolute
        self.assertEqual(ll["event_counts"], {"abandoned": 1, "adopted": 1, "collected": 1, "launched": 1, "refused": 1})
        self.assertEqual(ll["pending"], [f"{req['tag']}/{jobs[2]['job']}"])
        self.assertEqual(len(ll["sha256"]), 64)
        self.assertEqual(rec["run_meta"]["restored_from_ledger"]["host"], "h")
        self.assertEqual(sorted(p.parent.name for p in (build / "run1").glob(f"{req['tag']}/*/job.json")), sorted(jobs[i]["job"] for i in (0, 2)))  # the launched and the adopted job, no other
        rows = {j["job"]: j for j in rec["requests"][0]["jobs"]}
        self.assertEqual((rows[jobs[0]["job"]]["launch"]["fleet_job_id"], rows[jobs[0]["job"]]["launch"]["collected_state"], rows[jobs[0]["job"]]["launch"]["pending"]),
                         ("klt-sim-1", "done", False))
        self.assertEqual((rows[jobs[1]["job"]]["launch"]["n_refused"], rows[jobs[1]["job"]]["launch"]["fleet_job_id"]), (1, None))
        self.assertEqual((rows[jobs[3]["job"]]["launch"]["fleet_job_id"], rows[jobs[3]["job"]]["launch"]["abandoned"]), (None, ["klt-sim-8"]))
        self.assertNotIn("launch", rows[jobs[4]["job"]])
        md = next((here / "records").glob("*.md")).read_text()
        self.assertIn("## Launch ledger", md)
        self.assertIn("Run directory rebuilt from the launch ledger", md)
        self.assertIn("| launch (ledger) |", md)
        self.assertIn("| launched 2026-12-07T17:23:14Z from c913bb7, collected done |", md)
        self.assertIn("- refused", md)
        self.assertIn("abandoned `cube_v2_h1em05_f2000_r10000/", md)
        self.assertEqual(rb._launch_text(None), "-")
        self.assertEqual(rb._launch_text({"launch_event": None, "n_refused": 2}), "not launched, 2 refusal(s)")


class _GradedRun(unittest.TestCase):
    """Fixture: one declared pilot job of a submit-only run, attached by a fake ``klt sim --attach`` that installs its artifacts."""

    GI = JobSplit.GI
    TAG = "cube_v1.2_h0.0001_f50000_r10000"
    CORNER = "tt_27c_3.30v"

    def setUp(self):
        import gzip
        self.td = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.td, ignore_errors=True)
        patcher = mock.patch.object(rb, "HERE", self.td / "here")  # the ledger lives under HERE
        patcher.start()
        self.addCleanup(patcher.stop)
        with gzip.open(HERE / "recovery_ok.wave.json.gz", "rt") as fh:
            fx = json.load(fh)  # the fixture's own dip: its waveform grades PASS
        real = rb.plan_requests
        patcher = mock.patch.object(rb, "plan_requests", side_effect=lambda man: [{**x, **fx["stimulus"]} if x["tag"] == self.TAG else x for x in real(man)])
        patcher.start()
        self.addCleanup(patcher.stop)
        run_dir = self.td / "r1"
        self.req = next(x for x in rb.plan_requests(MAN) if x["tag"] == self.TAG)
        self.job = next(j for j in rb.plan_jobs(MAN, self.req) if j["pilot"])  # the declared job that owns this point
        self.label = rb.job_label(self.job)
        self.d = rb.job_dir(run_dir, self.req, self.job)
        self.d.mkdir(parents=True)
        self.HEAD = "* head\n.options method=gear trtol=50\n"
        self.netlist = rb.build_netlist(self.HEAD, self.req, MAN, "reltol2e-4-klu")
        (self.d / "netlist.spice").write_text(self.netlist)
        (self.d / "request.json").write_text(json.dumps(rb.build_job_request(self.job, self.req, MAN, "batch", 600, 2 ** 30), indent=2) + "\n")
        (self.d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": "klt-sim-1"}))
        (run_dir / "run.json").write_text(json.dumps(
            {"run_id": "r1", "submit_mode": "submit-only", "solver_variant": "reltol2e-4-klu", "klt_client": "test", "source": {"dirty": False, "sha_full": "c" * 40},
             "job_split": {"groups_per_job": 1, "pilot_groups": rb.job_split_of(MAN)["pilot_groups"]}}))
        # every receipt in a run directory has its launch event: what a host that never saw the directory rebuilds from
        rb.ledger_append("r1", {"event": "launched", "tag": self.TAG, "job": self.job["job"], "fleet_job_id": "klt-sim-1", "solver_variant": "reltol2e-4-klu",
                                "submit_mode": "submit-only", "capacity_wait_s": 600, "source": self.GI, "netlist_sha256": hashlib.sha256(self.netlist.encode()).hexdigest(),
                                "request_sha256": rb.sim_common.file_sha256(self.d / "request.json"), "waveform_max_bytes": 2 ** 30, "launched_at": "2026-12-07T11:19:00Z",
                                "receipt": json.loads((self.d / "job.json").read_text()), "refusal": None})
        self.art = self.d / "out" / "artifacts" / "tt_2p300V_27C"
        self.attached = []  # the fleet job id of every ``klt sim --attach`` a ``_collect`` made

    class MemStore:
        """In-memory stand-in for the fleet artifact store: entry names as klt declares them, the bytes as staged, a real manifest file
        (under a private root: the repository's manifests/artifacts/ is committed evidence)."""

        def __init__(self, root):
            self.root, self.objects, self.fetches, self.stores = root, {}, [], []
            self.manifest = self.summary = None
            self.fail_next_put = False

        def store(self, bench, store_id, stage_dir):
            if self.fail_next_put:  # the broker is down for this one put: nothing is stored and no manifest is written
                self.fail_next_put = False
                raise SystemExit("evidence not stored, nothing committed: broker down")
            self.stores.append((bench, store_id, stage_dir))
            entries = [{"name": f"stage/{store_id}/{p.relative_to(stage_dir)}", "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                       for p in sorted(stage_dir.rglob("*")) if p.is_file()]
            self.manifest = self.root / "manifests" / "artifacts" / f"{bench}-{store_id}.manifest.json"
            self.summary = self.manifest.with_name(f"{bench}-{store_id}.summary.md")
            self.manifest.parent.mkdir(parents=True, exist_ok=True)
            self.manifest.write_text(json.dumps({"schema_version": 1, "entries": entries}))
            self.summary.write_text("summary\n")
            self.objects[self.manifest.name] = {e["name"]: (stage_dir / e["name"].split(f"stage/{store_id}/")[1]).read_bytes() for e in entries}
            return self.manifest, self.summary

        def fetch(self, manifest, dest, prefix=None):
            self.fetches.append((manifest.name, prefix))
            n = 0
            for name, data in self.objects[manifest.name].items():
                if prefix and not name.startswith(prefix):
                    continue
                (dest / name).parent.mkdir(parents=True, exist_ok=True)
                (dest / name).write_bytes(data)
                n += 1
            return n

    def _store(self):
        """The artifact store replaced by one ``MemStore`` per test (no broker, no klt), the stage under the test's own directory."""
        if getattr(self, "ms", None) is None:
            self.ms = self.MemStore(self.td)
        return self.ms, [mock.patch.object(rb.evidence_store, "store_or_exit", side_effect=self.ms.store),
                         mock.patch.object(rb.evidence_store, "fetch_run", side_effect=self.ms.fetch),
                         mock.patch.object(rb.evidence_store, "MANIFEST_DIR", self.td / "manifests" / "artifacts"),  # where ``MemStore`` writes its manifests
                         mock.patch.object(rb.evidence_store, "stage_dir_for", side_effect=lambda bench, run_id: self.td / "stage" / run_id)]

    def _fake_attach(self, cmd, capture_output, text, timeout):
        """``klt sim --attach``: the job's report with its artifacts installed under the job directory, as klt leaves them."""
        self.art.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(HERE / "recovery_ok.wave.json.gz", self.art / "waveform.raw.json.gz")
        (self.art / "waveform.raw").write_text("binary rawfile\n")
        deck, log = self.art / "corner.cir", self.art / "ngspice.log"
        deck.write_text(".temp 27\n.include netlist.spice\n")
        log.write_text("Using KLU as Direct Linear Solver\nngspice-46 done\n")
        report = {"status": "pass", "environment": {"netlist_sha256": hashlib.sha256(self.netlist.encode()).hexdigest(),
                                                    "remote": {"job_id": "klt-sim-1", "state": "done", "elapsed_seconds": 139.0}},
                  "corners": [{"process": "tt", "supply_v": {"vset": 3.3}, "temperature_c": 27, "status": "pass", "runtime_s": 92.0,
                               "artifacts": {"waveform": str(self.art / "waveform.raw.json.gz"), "raw": str(self.art / "waveform.raw"), "log": str(log), "deck": str(deck)},
                               "diagnostics": [], "measurements": [{"name": "vdd_min", "value": 1.2}]}]}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(report), "")

    def _collect(self, *flags):
        out = io.StringIO()
        _, store_patches = self._store()
        fake = self._fake_attach

        def klt(cmd, capture_output, text, timeout):
            if "--attach" in cmd:
                self.attached.append(cmd[cmd.index("--attach") + 1])
            return fake(cmd, capture_output, text, timeout)
        with contextlib.ExitStack() as stack:
            for p in [mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb.cr, "resolve_pdk"), mock.patch.object(rb.cr, "load_pin"),
                      mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"), mock.patch.object(rb.sim_common.subprocess, "run", side_effect=klt),
                      *store_patches, contextlib.redirect_stdout(out)]:
                stack.enter_context(p)
            rc = rb.main(["collect", "--run-id", "r1", *flags])
        return rc, out.getvalue()

    def _failing_append(self, kind):
        """A full disk at one ledger append: the first ``kind`` event written inside the block raises ENOSPC; every other append is written."""
        real, state = rb.ledger_append, {"armed": True}

        def append(run_id, event):
            if state["armed"] and event.get("event") == kind:
                state["armed"] = False
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(run_id, event)
        return mock.patch.object(rb, "ledger_append", side_effect=append)


class GradeAsCollected(_GradedRun):
    """``collect --grade``: a job is graded as its attach returns and its waveforms dropped; ``record`` reads the grade cache.

    A 9-point tightened job brings home 6-14 GiB of waveform and the whole run is about 1 TiB, more than a
    worker holds at once.  The record needs each waveform once, so the walk the record would run happens
    at collect time and keeps what the record keeps of it (per-point ``.log`` and trace, the job's rows).
    """

    def test_collect_grade_grades_each_attached_job_then_drops_its_waveforms(self):
        cache = self.td / "r1" / "graded" / self.label
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertIn(f"[graded] {self.TAG}/{self.label}: PASS 1, NOT_COVERED 2; 2 waveform file(s)", out)
        g = json.loads((cache / "graded.json").read_text())
        self.assertEqual(g["report_sha256"], rb.sim_common.file_sha256(self.d / "report.json"))
        p = next(x for x in g["points"] if x["id"] == self.CORNER)
        self.assertEqual((p["outcome"], p["job"], p["netlist_klu_announced"]), ("PASS", self.job["job"], True))
        self.assertTrue(p["stored_trace"]["agrees_with_full_resolution"])
        self.assertNotIn("job_id", p)  # the walk's own rows: analyze_request stamps the fleet id, from a cache or a waveform alike
        self.assertEqual((g["info"]["job_id"], g["info"]["state"], g["info"]["waveform_max_bytes"]), ("klt-sim-1", "done", 2 ** 30))
        self.assertEqual(sorted(x.name for x in cache.iterdir()), ["graded.json", f"{self.CORNER}.log", f"{self.CORNER}.trace.csv.gz"])
        self.assertEqual(sorted(x.name for x in self.art.iterdir()), ["corner.cir", "ngspice.log"])  # the waveforms are gone; the deck and log stay
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], ["launched", "collected", "graded", "grade_stored"])
        self.assertEqual((events[2]["tag"], events[2]["job"], events[2]["fleet_job_id"], events[2]["report_sha256"]),
                         (self.TAG, self.job["job"], "klt-sim-1", g["report_sha256"]))
        self.assertEqual(events[2]["outcomes"], {"NOT_COVERED": 2, "PASS": 1})
        self.assertEqual((events[2]["waveform_files_pruned"], events[2]["waveform_bytes_pruned"]), (2, (HERE / "recovery_ok.wave.json.gz").stat().st_size + len("binary rawfile\n")))
        # the record reads the cache and stages the evidence it kept: the same point a fresh grade gives
        corners = self.td / "stage"
        res = rb.analyze_request(self.req, self.td / "r1", MAN, corners, write=True)
        q = next(x for x in res["points"] if x["id"] == self.CORNER)
        self.assertEqual(q, {**p, "job_id": "klt-sim-1"})
        row = next(j for j in res["info"]["jobs"] if j["job"] == self.job["job"])
        self.assertEqual((row["job_id"], row["elapsed_seconds"], row["netlist_matches_report"]), ("klt-sim-1", 139.0, True))
        staged = corners / self.label
        self.assertEqual(sorted(x.name for x in staged.iterdir()), [f"{self.CORNER}.log", f"{self.CORNER}.trace.csv.gz"])
        self.assertEqual((staged / f"{self.CORNER}.log").read_text(), (cache / f"{self.CORNER}.log").read_text())
        # collecting again neither attaches, grades nor stores anything twice
        rc, out = self._collect("--grade")
        self.assertIn("nothing to collect", out)
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["launched", "collected", "graded", "grade_stored"])

    NOTICE = "notice: attached\n"

    def _attach_with_notice(self, during=None):
        """Make the fixture's fake klt print ``NOTICE`` ahead of the same report (``during`` runs while klt "waits", before it answers)."""
        plain = self._fake_attach

        def noticed(cmd, capture_output, text, timeout):
            p = plain(cmd, capture_output, text, timeout)
            if during is not None and "--attach" in cmd:
                during()
            return subprocess.CompletedProcess(cmd, p.returncode, self.NOTICE + p.stdout, p.stderr)
        self._fake_attach = noticed

    def test_a_client_notice_ahead_of_the_attached_report_is_graded_and_stored_like_the_report_alone(self):
        """klt prints a notice ahead of the report: the ledger, the grader and the store read one published report, the notice kept beside it."""
        self._attach_with_notice()
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], ["launched", "collected", "graded", "grade_stored"])
        report = (self.d / "report.json").read_text()
        self.assertEqual(json.loads(report)["environment"]["remote"], {"job_id": "klt-sim-1", "state": "done", "elapsed_seconds": 139.0})  # the document alone
        self.assertEqual((self.d / rb.sim_common.STDOUT_NOTICE_NAME).read_text(), self.NOTICE)  # the notice is kept, beside the report
        self.assertIn("notice: attached", out)
        sha = hashlib.sha256(report.encode()).hexdigest()
        self.assertEqual((events[1]["state"], events[1]["report_status"], events[1]["netlist_matches_report"]), ("done", "pass", True))
        self.assertEqual((events[2]["report_sha256"], events[2]["outcomes"], events[3]["report_sha256"]), (sha, {"NOT_COVERED": 2, "PASS": 1}, sha))
        self.assertEqual(events[3]["store"]["entries"]["report.json"], sha)  # what the store holds is the report the grade is bound to
        self.assertEqual(json.loads((self.td / "r1" / "graded" / self.label / "graded.json").read_text())["report_sha256"], sha)
        self.assertEqual(json.loads((self.td / "r1" / "run.json").read_text())["collects"][0]["results"][0]["status"], "pass")
        rc, out = self._collect("--grade")  # collected: neither attached, graded nor stored again
        self.assertIn("nothing to collect", out)
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["launched", "collected", "graded", "grade_stored"])

    def test_a_report_an_earlier_collect_wrote_with_the_notice_inside_it_is_attached_again_and_graded(self):
        """A job recorded ``collected`` whose report still holds the notice was never graded: the next ``collect --grade`` recovers it."""
        self._collect()
        report = (self.d / "report.json").read_text()
        (self.d / "report.json").write_text(self.NOTICE + report)  # as the attach used to publish it: klt's whole stdout
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["launched", "collected"])
        self._attach_with_notice()
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], ["launched", "collected", "collected", "graded", "grade_stored"])
        self.assertEqual({e["fleet_job_id"] for e in events}, {"klt-sim-1"})  # the same fleet job throughout: attached, never launched again
        self.assertEqual(((self.d / "report.json").read_text(), (self.d / "attempt1" / "report.json").read_text()), (report, self.NOTICE + report))
        self.assertEqual(events[3]["outcomes"], {"NOT_COVERED": 2, "PASS": 1})

    def test_a_noticed_report_that_arrives_after_a_later_submit_is_archived_as_the_report_alone(self):
        """The archived attach path publishes the same form: the document in ``attemptN/`` beside its job's receipt, the notice beside it."""
        def later_submit():  # what a retry's submit does to the directory while this attach waits
            rb.sim_common._archive_attempt(self.d)
            (self.d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": "klt-sim-2"}))
        self._attach_with_notice(during=later_submit)
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        ad = self.d / "attempt1"
        self.assertEqual(json.loads((ad / "report.json").read_text())["environment"]["remote"]["job_id"], "klt-sim-1")  # strict JSON: the document alone
        self.assertEqual(((ad / rb.sim_common.STDOUT_NOTICE_NAME).read_text(), json.loads((ad / "job.json").read_text())["job_id"]), (self.NOTICE, "klt-sim-1"))
        self.assertEqual(((self.d / "report.json").exists(), (self.d / rb.sim_common.STDOUT_NOTICE_NAME).exists()), (False, False))
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], ["launched", "collected"])  # recorded as what that job answered; never graded as the directory's report
        self.assertEqual((events[1]["fleet_job_id"], events[1]["state"], events[1]["report_status"]), ("klt-sim-1", "done", "pass"))

    def _failing_write(self, name):
        """A full disk when ``name`` is written: ``sim_common._write_atomic`` raises ENOSPC for that file and writes every other one."""
        real = rb.sim_common._write_atomic

        def write(path, text):
            if path.name == name:
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(path, text)
        return mock.patch.object(rb.sim_common, "_write_atomic", side_effect=write)

    def test_a_notice_that_could_not_be_written_fails_the_collect_and_the_next_collect_finishes_it_once(self):
        """Review 7957013203 (2): the notice write raises (ENOSPC).  No report is published, the collect says it is incomplete, and the same
        command, once the disk has room, attaches to the same fleet job and records, grades and stores it exactly once, the notice kept."""
        self._attach_with_notice()
        with self._failing_write(rb.sim_common.STDOUT_NOTICE_NAME):
            rc, out = self._collect("--grade")
        self.assertEqual(rc, 1)  # the requested work is incomplete, and the exit status says so
        self.assertIn(f"1 of 1 job(s) were not collected (the attach raised; see above): {self.TAG}/{self.label}", out)
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["launched"])
        self.assertEqual(sorted(p.name for p in self.d.iterdir() if p.name in ("report.json", "klt.stderr", rb.sim_common.STDOUT_NOTICE_NAME)), [])  # the report lands last: nothing reads as collected
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertNotIn("already collected", out)
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], ["launched", "collected", "graded", "grade_stored"])
        self.assertEqual({e["fleet_job_id"] for e in events}, {"klt-sim-1"})  # attached, never launched again
        self.assertEqual((self.d / rb.sim_common.STDOUT_NOTICE_NAME).read_text(), self.NOTICE)
        self.assertEqual(events[3]["store"]["entries"]["report.json"], rb.sim_common.file_sha256(self.d / "report.json"))
        rc, out = self._collect("--grade")
        self.assertIn("nothing to collect", out)
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["launched", "collected", "graded", "grade_stored"])

    def test_a_report_published_before_its_collect_was_recorded_is_recorded_from_disk_and_finished_once(self):
        """Review 7957013203 (2), the directory as the attach used to leave it: the report in place, the notice write failed after it, ``launched``
        alone in the ledger.  The report parses, but the job was never recorded, graded or stored: the next collect does not skip it.  Since
        review 7965367257 it records the report that is here and attaches nothing, so the report is never set aside for an answer that may
        not come (the notice that write lost is not asked for again; an attach now writes the notice before the report)."""
        stranded = self._fake_attach(["klt", "sim", "--attach"], True, True, 0).stdout
        (self.d / "report.json").write_text(stranded)
        self.assertTrue(rb.report_of_job(self.d / "report.json", "klt-sim-1"))
        self._attach_with_notice()
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertNotIn("already collected", out)
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], ["launched", "collected", "graded", "grade_stored"])
        self.assertEqual({e["fleet_job_id"] for e in events}, {"klt-sim-1"})
        self.assertEqual((self.attached, events[1]["recorded_from_disk"], events[1]["state"]), ([], True, "done"))  # recorded from the report here: no attach
        self.assertEqual(((self.d / "report.json").read_text(), (self.d / "attempt1").exists()), (stranded, False))  # the report stays the directory's own
        self.assertEqual(events[2]["outcomes"], {"NOT_COVERED": 2, "PASS": 1})
        rc, out = self._collect("--grade")
        self.assertIn("nothing to collect", out)
        self.assertEqual((len(rb.ledger_read("r1")), self.attached), (4, []))

    def test_a_late_reports_notice_that_could_not_be_written_publishes_no_report_beside_the_archived_receipt(self):
        """The archived attach path writes in the same order: a failed notice write leaves no report in ``attemptN/`` and fails the collect."""
        def later_submit():
            rb.sim_common._archive_attempt(self.d)
            (self.d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": "klt-sim-2"}))
        self._attach_with_notice(during=later_submit)
        with self._failing_write(rb.sim_common.STDOUT_NOTICE_NAME):
            rc, out = self._collect("--grade")
        self.assertEqual(rc, 1)
        ad = self.d / "attempt1"
        self.assertEqual([(ad / n).exists() for n in ("job.json", "report.json", "klt.stderr", "klt.attach.stderr", rb.sim_common.STDOUT_NOTICE_NAME)], [True, False, False, False, False])
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["launched"])

    def test_a_stale_or_absent_cache_over_pruned_waveforms_refuses_instead_of_grading_error(self):
        self._collect("--grade")
        rep = json.loads((self.d / "report.json").read_text())
        rep["environment"]["remote"]["elapsed_seconds"] = 140.0
        (self.d / "report.json").write_text(json.dumps(rep))  # a later --reattach replaced the report; the waveforms are already gone
        with self.assertRaises(SystemExit) as cm:
            rb.analyze_request(self.req, self.td / "r1", MAN, self.td / "stage", write=True)
        self.assertIn("--grade --reattach", str(cm.exception))
        shutil.rmtree(self.td / "r1" / "graded")
        with self.assertRaises(SystemExit) as cm:  # and with no cache at all: never a silent ERROR grade
            rb.analyze_request(self.req, self.td / "r1", MAN, self.td / "stage", write=True)
        self.assertIn("waveform file(s) that are not on disk", str(cm.exception))

    def test_collect_without_grade_keeps_the_waveforms_and_writes_no_cache(self):
        rc, out = self._collect()
        self.assertEqual((rc, rb.grade_cache_dir(self.td / "r1").exists()), (0, False))
        self.assertEqual(sorted(x.name for x in self.art.iterdir()), ["corner.cir", "ngspice.log", "waveform.raw", "waveform.raw.json.gz"])
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["launched", "collected"])

    def test_a_job_graded_twice_is_counted_once_in_the_tallies(self):
        self._collect("--grade")
        first = rb.grade_cache_summary("r1")
        again = next(e for e in rb.ledger_read("r1") if e["event"] == "graded")
        with mock.patch.object(rb, "ledger_read", return_value=rb.ledger_read("r1") + [again]):
            twice = rb.grade_cache_summary("r1")
        self.assertEqual((first["waveform_files_pruned"], first["outcomes"]), (2, {"NOT_COVERED": 2, "PASS": 1}))
        for k in ("jobs", "per_job", "outcomes", "waveform_files_pruned", "waveform_bytes_pruned"):
            self.assertEqual(twice[k], first[k], k)

    def test_record_cites_the_grade_cache(self):
        self._collect("--grade")
        ns = mock.Mock(run_id="r1", variant="reltol2e-4-klu", compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "source_state", return_value=self.GI), \
                mock.patch.object(rb, "deck_drift", return_value=[]), mock.patch.object(rb.evidence_store, "stage_dir_for", return_value=self.td / "record-stage"), \
                _fake_store(), contextlib.redirect_stdout(io.StringIO()):  # a private stage dir: another record test may share this second's record id
            self.assertEqual(rb.cmd_record(ns), 0)
        rec = json.loads(next((self.td / "here" / "records").glob("*.json")).read_text())
        gc = rec["run_meta"]["grade_cache"]
        self.assertEqual((gc["jobs"], gc["waveform_files_pruned"], gc["waveform_bytes_pruned"] > 0), ([f"{self.TAG}/{self.label}"], 2, True))
        self.assertEqual((gc["outcomes"], gc["per_job"][f"{self.TAG}/{self.label}"]["fleet_job_id"]), ({"NOT_COVERED": 2, "PASS": 1}, "klt-sim-1"))
        self.assertEqual(rec["launch_ledger"]["event_counts"]["graded"], 1)
        self.assertEqual(rec["points"][0]["outcome"], "NOT_COVERED")  # the walk itself is untouched: nothing else was collected
        md = next((self.td / "here" / "records").glob("*.md")).read_text()
        self.assertIn("graded as collected", md)
        self.assertIn(f"`{self.TAG}/{self.label}`", md.split("graded as collected")[1][:400])
        gp = rec["grading_provenance"]
        self.assertEqual((gp["jobs_from_cache"], gp["cached_checker_sha256"]), (1, {rb.checker_sha256(): 1}))
        self.assertIn("**Record-writing commit**", md)
        self.assertNotIn("Grading source commit", md)

    def test_a_cache_without_a_checker_digest_is_reported_as_unknown(self):
        g = {"sha_full": "abc", "dirty": False, "pushed_to_remote": True}
        gp = {"jobs_from_cache": 2, "cached_checker_sha256": {}, "cached_checker_unknown": 2, "jobs_graded_by_this_record": 0, "record_checker_sha256": "def"}
        md = "\n".join(rb.grading_md(g, gp))
        self.assertIn("2 job(s) by an **unknown** checker revision", md)
        self.assertNotIn("checker/record written from", md)


class GradeStore(_GradedRun):
    """The grade cache outlives its host (issue #153: a run directory was lost at a host boundary three times).

    ``collect --grade`` stores what it kept of each job -- rows, per-point ``.log`` and trace, the report -- in the
    fleet artifact store under one new manifest and cites it per job (``grade_stored``).  A run directory rebuilt
    from the ledger on another host fetches it back, so ``record`` grades from the cache there without attaching
    again and no waveform is downloaded twice.
    """

    def _restore(self):
        out = io.StringIO()
        ms, store_patches = self._store()
        with contextlib.ExitStack() as stack:
            for p in [mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb.cr, "resolve_pdk"), mock.patch.object(rb.cr, "load_pin"),
                      mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"), mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD),
                      *store_patches, contextlib.redirect_stdout(out)]:
                stack.enter_context(p)
            rc = rb.main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
        return rc, out.getvalue()

    def _files(self, d):
        return {str(p.relative_to(d)): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}

    def test_collect_grade_stores_each_graded_job_and_cites_it(self):
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertIn("1 graded job(s) in the fleet artifact store", out)
        ms, (bench, store_id, stage), label = self.ms, self.ms.stores[0], self.label
        self.assertEqual((bench, store_id.startswith("r1-graded-"), stage, self._files(stage)), (rb.HERE.name, True, self.td / "stage" / store_id, {}))  # the stage is scratch: gone once stored
        cache = self.td / "r1" / "graded" / label
        files = {p.name: rb.sim_common.file_sha256(p) for p in sorted(cache.iterdir())}
        files["report.json"] = rb.sim_common.file_sha256(self.d / "report.json")
        self.assertEqual(sorted(files), sorted([self.CORNER + ".log", self.CORNER + ".trace.csv.gz", "graded.json", "report.json"]))
        self.assertEqual(sorted(ms.objects[ms.manifest.name]), sorted(f"stage/{store_id}/{label}/{n}" for n in files))
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], ["launched", "collected", "graded", "grade_stored"])
        st = events[3]
        self.assertEqual((st["tag"], st["job"], st["fleet_job_id"], st["graded_seq"], st["report_sha256"]), (self.TAG, self.job["job"], "klt-sim-1", 3, events[2]["report_sha256"]))
        self.assertEqual((st["store"]["id"], st["store"]["manifest"], st["store"]["summary"]), (store_id, str(ms.manifest), str(ms.summary)))
        self.assertEqual(st["store"]["manifest_sha256"], rb.sim_common.file_sha256(ms.manifest))
        self.assertEqual(st["store"]["prefix"], f"stage/{store_id}/{label}/")
        self.assertEqual(st["store"]["entries"], files)  # what the manifest says klt stored: the ledger never invents a digest
        self.assertTrue(st["host"])
        summary = rb.grade_cache_summary("r1")["store"]
        self.assertEqual((summary["jobs"], summary["manifests"], summary["per_job"][f"{self.TAG}/{label}"]["prefix"]), ([f"{self.TAG}/{label}"], [str(ms.manifest)], st["store"]["prefix"]))
        self.assertEqual(rb._rel(rb.REPO_ROOT / "manifests" / "artifacts" / "x.manifest.json"), "manifests/artifacts/x.manifest.json")  # inside the repository the citation is repo-relative

    def test_a_fresh_host_restores_the_grade_cache_and_the_report_from_the_store(self):
        rc, _ = self._collect("--grade")
        self.assertEqual(rc, 0)
        ms, store_id = self.ms, self.ms.stores[0][1]
        cache = self._files(self.td / "r1" / "graded" / self.label)
        report = (self.d / "report.json").read_bytes()
        g = json.loads(cache["graded.json"])
        n_events = len(rb.ledger_read("r1"))
        shutil.rmtree(self.td / "r1")  # the collecting host's run directory is gone; the ledger and the store survive
        rc, out = self._restore()
        self.assertEqual(rc, 0)
        self.assertIn("fetched 1 stored grade cache(s)", out)
        self.assertIn(f"  fetched grade cache {self.TAG}/{self.label}", out)
        self.assertEqual((self.d / "report.json").read_bytes(), report)
        self.assertEqual((self.d / "netlist.spice").read_text(), self.netlist)
        self.assertEqual(self._files(self.td / "r1" / "graded" / self.label), cache)  # the cache holds what the record stages; the report went back to the job directory
        self.assertEqual(self._files(self.td / "r1" / "grade-fetch"), {})  # the fetch scratch is emptied
        self.assertEqual(ms.fetches, [(ms.manifest.name, f"stage/{store_id}/{self.label}/")])
        self.assertEqual(len(rb.ledger_read("r1")), n_events)  # a restore is not an event: nothing was launched, attached or graded
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [])  # its report is here: a retry would not launch it twice
        res = rb.analyze_request(self.req, self.td / "r1", MAN, self.td / "stage-rec", write=True)
        p = next(x for x in g["points"] if x["id"] == self.CORNER)
        q = next(x for x in res["points"] if x["id"] == self.CORNER)
        self.assertEqual(q, {**p, "job_id": "klt-sim-1"})  # the point the collecting host graded, value for value
        self.assertEqual(sorted(x.name for x in (self.td / "stage-rec" / self.label).iterdir()), [f"{self.CORNER}.log", f"{self.CORNER}.trace.csv.gz"])
        for n in (f"{self.CORNER}.log", f"{self.CORNER}.trace.csv.gz"):
            self.assertEqual((self.td / "stage-rec" / self.label / n).read_bytes(), cache[n])
        out = io.StringIO()  # and collect neither attaches nor grades nor stores anything a second time
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb.sim_common.subprocess, "run", side_effect=AssertionError("attached again")), \
                contextlib.redirect_stdout(out):
            self.assertEqual(rb.main(["collect", "--run-id", "r1", "--grade"]), 0)
        self.assertIn("nothing to collect", out.getvalue())
        self.assertEqual((len(ms.stores), len(ms.fetches), len(rb.ledger_read("r1"))), (1, 1, n_events))
        # a tampered stored grade refuses: the ledger's digests, not the store's good intentions, decide what is restored
        rows = [json.loads(ln) for ln in (self.td / "here" / "launch-ledger" / "r1.jsonl").read_text().splitlines()]
        rows[3]["store"]["entries"]["graded.json"] = "0" * 64
        (self.td / "here" / "launch-ledger" / "r1.jsonl").write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
        (self.d / "report.json").unlink()
        shutil.rmtree(self.td / "r1" / "graded")
        with self.assertRaises(SystemExit) as cm:
            self._restore()
        self.assertIn("did not restore to the digest the launch ledger recorded", str(cm.exception))
        self.assertEqual(((self.d / "report.json").exists(), rb.grade_cache_dir(self.td / "r1").exists()), (False, False))  # nothing half-restored

    def test_a_polling_timeout_diagnostic_does_not_stop_the_stored_terminal_grade_from_being_restored(self):
        """Review of d024d81a (1): the recording host kept a ``batch_poll_timeout`` report for the very job another host collected and stored a grade for.
        A client-only report is not a runner's answer: restore replaces it with the stored one (the same command as on a host with no report)."""
        rc, _ = self._collect("--grade")
        self.assertEqual(rc, 0)
        report = (self.d / "report.json").read_bytes()
        cache = self._files(self.td / "r1" / "graded" / self.label)
        timeout = {"status": "error", "environment": {"remote": {"job_id": "klt-sim-1", "state": "running"}},
                   "corners": [{"process": "tt", "supply_v": {"vset": v}, "temperature_c": 27, "status": "error",
                                "diagnostics": [{"severity": "error", "code": "batch_poll_timeout", "message": "poll budget exhausted"}]} for v in (2.97, 3.3, 3.63)]}
        shutil.rmtree(self.td / "r1" / "graded")
        (self.d / "report.json").write_text(json.dumps(timeout))
        rc, out = self._restore()
        self.assertEqual(rc, 0)
        self.assertIn(f"  fetched grade cache {self.TAG}/{self.label}", out)
        self.assertEqual((self.d / "report.json").read_bytes(), report)  # the terminal report took the diagnostic's place
        self.assertEqual(self._files(self.td / "r1" / "graded" / self.label), cache)
        # a runner's report already on disk is still never replaced
        (self.d / "report.json").write_bytes(report + b" ")
        shutil.rmtree(self.td / "r1" / "graded")
        rc, out = self._restore()
        self.assertIn("fetched 0 stored grade cache(s)", out)
        self.assertEqual((self.d / "report.json").read_bytes(), report + b" ")

    def test_a_failed_attachs_output_does_not_stop_the_stored_terminal_grade_from_being_restored(self):
        """Review of f3ee2b64: a failed ``klt sim --attach`` (exit 1) leaves its stdout in ``report.json``: empty, or an error envelope with no ``corners``.
        Neither is a runner's answer, so restore replaces it with the stored terminal report and keeps the diagnostic beside it."""
        rc, _ = self._collect("--grade")
        self.assertEqual(rc, 0)
        report = (self.d / "report.json").read_bytes()
        cache = self._files(self.td / "r1" / "graded" / self.label)
        for failed in ("", json.dumps({"status": "error", "error": {"code": "batch_unknown_job", "message": "no such job"}})):
            with self.subTest(failed_attach_stdout=failed[:20]):
                for old in self.d.glob("report.unanswered-*.json"):
                    old.unlink()
                shutil.rmtree(self.td / "r1" / "graded")
                (self.d / "report.json").write_text(failed)
                self.assertFalse(rb._terminal_report_on_disk(self.d))
                rc, out = self._restore()
                self.assertEqual(rc, 0)
                self.assertIn(f"  fetched grade cache {self.TAG}/{self.label}", out)
                self.assertEqual((self.d / "report.json").read_bytes(), report)  # the terminal report took its place
                self.assertEqual(self._files(self.td / "r1" / "graded" / self.label), cache)
                self.assertEqual((self.d / "report.unanswered-1.json").read_text(), failed)  # the failed attach's output is kept

    def _graded(self):
        """``collect --grade`` on this host: the cache and the report as stored."""
        rc, _ = self._collect("--grade")
        self.assertEqual(rc, 0)
        return self._files(self.td / "r1" / "graded" / self.label), (self.d / "report.json").read_bytes()

    def _half_restored(self):
        """The directory as a restore that stopped after the report was in place left it (review 7957013203 (1)): the stored report and
        ``graded.json`` are here, the point's ``.log`` and trace are not."""
        cache, report = self._graded()
        for n in (f"{self.CORNER}.log", f"{self.CORNER}.trace.csv.gz"):
            (self.td / "r1" / "graded" / self.label / n).unlink()
        self.assertTrue(rb._terminal_report_on_disk(self.d))
        return cache, report

    def test_a_restore_whose_move_failed_is_finished_by_the_next_restore(self):
        """Review 7957013203 (1): moving the point's ``.log`` into the cache raises (ENOSPC).  The report is put back last, so nothing reads as
        restored; the same command, once the disk has room, fetches the job again and leaves every cited entry in place."""
        cache, report = self._graded()
        shutil.rmtree(self.td / "r1")
        real = shutil.move

        def move(src, dst, *a, **k):
            if str(src).endswith(".log"):
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(src, dst, *a, **k)
        with mock.patch.object(rb.shutil, "move", side_effect=move), self.assertRaises(OSError):
            self._restore()
        self.assertFalse(rb._terminal_report_on_disk(self.d))  # no restored report beside a cache that lacks its log
        rc, out = self._restore()
        self.assertEqual(rc, 0)
        self.assertIn("fetched 1 stored grade cache(s)", out)
        self.assertEqual(((self.d / "report.json").read_bytes(), self._files(self.td / "r1" / "graded" / self.label)), (report, cache))
        rc, out = self._restore()  # every cited entry is present and verified: settled
        self.assertIn("fetched 0 stored grade cache(s)", out)

    def test_a_half_restored_job_is_fetched_again_until_every_cited_entry_is_present_and_verified(self):
        cache, report = self._half_restored()
        rc, out = self._restore()
        self.assertEqual(rc, 0)
        self.assertIn("fetched 1 stored grade cache(s)", out)
        self.assertEqual(((self.d / "report.json").read_bytes(), self._files(self.td / "r1" / "graded" / self.label)), (report, cache))
        (self.td / "r1" / "graded" / self.label / f"{self.CORNER}.log").write_text("truncated\n")  # present, but not what the ledger cites
        rc, out = self._restore()
        self.assertIn("fetched 1 stored grade cache(s)", out)
        self.assertEqual(((self.d / "report.json").read_bytes(), self._files(self.td / "r1" / "graded" / self.label)), (report, cache))
        self.assertEqual(sorted(p.name for p in self.d.glob("report*.json")), ["report.json"])  # the stored report is no diagnostic: never set aside
        rc, out = self._restore()
        self.assertIn("fetched 0 stored grade cache(s)", out)
        self.assertEqual(len(self.ms.fetches), 2)

    def test_record_finishes_a_half_restored_job_before_it_publishes_the_grade(self):
        """Review 7957013203 (1): ``record`` on the half-restored directory.  What it stores for the job holds the log and the trace the grade cites."""
        cache, _ = self._half_restored()
        staged = {}

        def store(bench, record_id, stage_dir):
            staged.update({str(p.relative_to(stage_dir)): p.read_bytes() for p in sorted(stage_dir.rglob("*")) if p.is_file()})
            return (rb.REPO_ROOT / "manifests" / "artifacts" / f"{bench}-{record_id}.manifest.json", rb.REPO_ROOT / "manifests" / "artifacts" / f"{bench}-{record_id}.summary.md")
        ns = mock.Mock(run_id="r1", variant="reltol2e-4-klu", compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "source_state", return_value=self.GI), mock.patch.object(rb, "deck_drift", return_value=[]), \
                mock.patch.object(rb.evidence_store, "stage_dir_for", return_value=self.td / "record-stage"), _fake_store(), \
                mock.patch.object(rb.evidence_store, "store_or_exit", side_effect=store), mock.patch.object(rb.evidence_store, "fetch_run", side_effect=self.ms.fetch), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(rb.cmd_record(ns), 0)
        self.assertEqual(self._files(self.td / "r1" / "graded" / self.label), cache)
        for n in (f"{self.CORNER}.log", f"{self.CORNER}.trace.csv.gz"):
            self.assertEqual([b for k, b in staged.items() if k.endswith(f"{self.label}/{n}")], [cache[n]], sorted(staged))
        rec = json.loads(next((self.td / "here" / "records").glob("*.json")).read_text())
        self.assertEqual(rec["grading_provenance"]["jobs_from_cache"], 1)

    def test_a_grade_that_was_never_stored_is_not_restored(self):
        ms = self.MemStore(self.td)
        out = io.StringIO()
        with mock.patch.object(rb.evidence_store, "store_or_exit", side_effect=SystemExit("evidence not stored, nothing committed: broker down")) as store, \
                mock.patch.object(rb.evidence_store, "fetch_run", side_effect=ms.fetch), \
                mock.patch.object(rb.evidence_store, "stage_dir_for", side_effect=lambda bench, run_id: self.td / "stage" / run_id), \
                mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb.cr, "resolve_pdk"), mock.patch.object(rb.cr, "load_pin"), \
                mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"), mock.patch.object(rb.sim_common.subprocess, "run", side_effect=self._fake_attach), \
                contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as cm:  # the put failed: said, and the ledger never cites a store that does not hold the job
                rb.main(["collect", "--run-id", "r1", "--grade"])
        self.assertIn("evidence not stored", str(cm.exception))
        self.assertEqual(store.call_count, 1)
        self.assertIn("[graded] cube_v1.2_h0.0001_f50000_r10000/", out.getvalue())  # the grade itself happened and is on record
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["launched", "collected", "graded"])
        shutil.rmtree(self.td / "r1")
        out = io.StringIO()
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb.cr, "resolve_pdk"), mock.patch.object(rb.cr, "load_pin"), \
                mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"), mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD), \
                mock.patch.object(rb.evidence_store, "fetch_run", side_effect=ms.fetch), contextlib.redirect_stdout(out):
            self.assertEqual(rb.main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"]), 0)
        self.assertIn("fetched 0 stored grade cache(s)", out.getvalue())
        self.assertEqual((ms.fetches, rb.grade_cache_dir(self.td / "r1").exists(), (self.d / "report.json").exists()), ([], False, False))
        res = rb.analyze_request(self.req, self.td / "r1", MAN, self.td / "stage-rec", write=False)
        self.assertEqual(next(x for x in res["points"] if x["id"] == self.CORNER)["outcome"], "NOT_COVERED")
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [f"{self.TAG}/{self.label}"])  # so `collect` attaches to it again

    KINDS = ["launched", "collected", "graded", "grade_stored"]

    def _kinds(self):
        return [e["event"] for e in rb.ledger_read("r1")]

    def _standing(self):
        return rb.ledger_jobs("r1")[f"{self.TAG}/{self.label}"]

    def _assert_settled_with_one_citation(self, kinds, attaches, puts=1):
        """Review 7964337207: the job as an unfinished ``collect --grade`` must leave it once the ordinary retry has run.  One ``graded`` event
        of the report on disk, one ``grade_stored`` event citing it and the store's own digests, the job no longer pending, ``attaches``
        attaches and ``puts`` uploads in all; a further retry attaches, grades and stores nothing; and a host with no run directory
        restores the grade from that citation."""
        events = rb.ledger_read("r1")
        self.assertEqual([e["event"] for e in events], kinds)
        self.assertEqual({e["fleet_job_id"] for e in events}, {"klt-sim-1"})  # the same fleet job throughout: never launched again
        (gev,), (st,) = [e for e in events if e["event"] == "graded"], [e for e in events if e["event"] == "grade_stored"]
        sha = rb.sim_common.file_sha256(self.d / "report.json")
        cache = self._files(self.td / "r1" / "graded" / self.label)
        self.assertEqual((gev["report_sha256"], gev["outcomes"], gev["waveform_files_pruned"], gev["state"], gev["report_status"]), (sha, {"NOT_COVERED": 2, "PASS": 1}, 2, "done", "pass"))
        self.assertEqual(gev["waveform_bytes_pruned"], (HERE / "recovery_ok.wave.json.gz").stat().st_size + len("binary rawfile\n"))
        self.assertEqual((st["graded_seq"], st["report_sha256"], st["fleet_job_id"]), (gev["seq"], sha, "klt-sim-1"))
        ms = self.ms
        self.assertEqual((len(ms.stores), self.attached), (puts, ["klt-sim-1"] * attaches))
        store_id = ms.stores[-1][1]
        self.assertEqual((st["store"]["id"], st["store"]["manifest"], st["store"]["summary"]), (store_id, str(ms.manifest), str(ms.summary)))
        self.assertEqual((st["store"]["manifest_sha256"], st["store"]["prefix"]), (rb.sim_common.file_sha256(ms.manifest), f"stage/{store_id}/{self.label}/"))
        self.assertEqual(st["store"]["entries"], {**{n: hashlib.sha256(b).hexdigest() for n, b in cache.items()}, "report.json": sha})
        s = self._standing()
        self.assertEqual((s["pending"], rb.grade_owed(s, self.td / "r1", self.req, self.job)), (False, None))
        rc, out = self._collect("--grade")  # settled: a further retry does nothing
        self.assertEqual(rc, 0)
        self.assertIn("nothing to collect", out)
        self.assertEqual((self._kinds(), len(ms.stores), self.attached), (kinds, puts, ["klt-sim-1"] * attaches))
        report = (self.d / "report.json").read_bytes()
        shutil.rmtree(self.td / "r1")  # another host: the ledger and the store are all it has
        rc, out = self._restore()
        self.assertEqual(rc, 0)
        self.assertIn("fetched 1 stored grade cache(s)", out)
        self.assertEqual(ms.fetches, [(ms.manifest.name, st["store"]["prefix"])])
        self.assertEqual(((self.d / "report.json").read_bytes(), self._files(self.td / "r1" / "graded" / self.label)), (report, cache))

    def _poll_timeout(self, cmd, capture_output, text, timeout):
        """``klt sim --attach`` that ran out of its poll budget: an entry per corner, each ``batch_poll_timeout``, the job still running."""
        if "--job-status" in cmd:
            return subprocess.CompletedProcess(cmd, 1, "", "")
        report = {"status": "error", "environment": {"remote": {"job_id": "klt-sim-1", "state": "running"}},
                  "corners": [{"process": "tt", "supply_v": {"vset": v}, "temperature_c": 27, "status": "error",
                               "diagnostics": [{"severity": "error", "code": "batch_poll_timeout", "message": "poll budget exhausted"}]} for v in (2.97, 3.3, 3.63)]}
        return subprocess.CompletedProcess(cmd, 4, json.dumps(report), "")

    def test_a_terminal_collection_whose_ledger_append_failed_is_not_hidden_by_an_earlier_poll_timeout(self):
        """Review 7964337207, row 1: the job's first attach timed out polling (recorded), the second brought the terminal report and its
        ``collected`` append raised (ENOSPC).  The timeout is no collection of that report: the ordinary retry records the report that is
        here (no third attach, review 7965367257), grades it and stores it once."""
        terminal, self._fake_attach = self._fake_attach, self._poll_timeout
        rc, out = self._collect("--grade")
        self.assertEqual((rc, self._kinds()), (0, ["launched", "collected"]))
        self._fake_attach = terminal
        with self._failing_append("collected"):
            rc, out = self._collect("--grade")
        self.assertEqual(rc, 1)
        self.assertIn(f"1 of 1 job(s) were not collected (the attach raised; see above): {self.TAG}/{self.label}", out)
        s = self._standing()
        self.assertEqual((self._kinds(), [bool(e.get("poll_timeout")) for e in s["collected"]["klt-sim-1"]], s["pending"]), (["launched", "collected"], [True], True))
        self.assertTrue(rb.report_of_job(self.d / "report.json", "klt-sim-1"))  # the terminal report is on disk; the ledger holds only the timeout
        self.assertEqual((len(self.ms.stores), rb.grade_cache_dir(self.td / "r1").exists()), (0, False))
        rc, out = self._collect("--grade")  # the ordinary retry, the disk no longer full
        self.assertEqual(rc, 0)
        self.assertNotIn("already collected", out)
        self.assertEqual([(bool(e.get("poll_timeout")), bool(e.get("recorded_from_disk")), e.get("state")) for e in self._standing()["collected"]["klt-sim-1"]],
                         [(True, False, None), (False, True, "done")])
        self._assert_settled_with_one_citation(["launched", "collected", "collected", "graded", "grade_stored"], attaches=2)

    def test_a_grade_whose_ledger_append_failed_is_recorded_from_its_cache_and_stored_by_the_next_collect(self):
        """Review 7964337207, row 2: the ``graded`` append raised after the cache was written and the waveforms dropped.  The ordinary retry
        records the grade the cache holds (nothing is attached or graded twice) and stores it."""
        with self._failing_append("graded"):
            rc, out = self._collect("--grade")
        self.assertEqual(rc, 1)
        self.assertIn(f"1 of 1 job(s) are collected but their grade step raised (see above): {self.TAG}/{self.label} -- run `collect --grade` again", out)
        self.assertNotIn("were not collected", out)
        cache = self._files(self.td / "r1" / "graded" / self.label)
        self.assertEqual((self._kinds(), sorted(cache), len(self.ms.stores)), (["launched", "collected"], sorted(["graded.json", f"{self.CORNER}.log", f"{self.CORNER}.trace.csv.gz"]), 0))
        self.assertEqual(sorted(x.name for x in self.art.iterdir()), ["corner.cir", "ngspice.log"])  # the waveforms are gone: only the cache can still say what they graded
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertNotIn("already collected", out)
        self.assertIn("recorded from the grade cache an earlier collect wrote for this report", out)
        self.assertEqual(self._files(self.td / "r1" / "graded" / self.label), cache)  # the cache is what was graded: not rewritten
        self._assert_settled_with_one_citation(self.KINDS, attaches=1)

    def test_a_stored_grade_whose_citation_append_failed_is_cited_by_the_next_collect_without_a_second_upload(self):
        """Review 7964337207, row 3: the upload succeeded and the ``grade_stored`` append raised.  The ledger ends at ``graded`` with no
        citation a restore could follow; the ordinary retry cites the manifest that put wrote, after re-hashing every entry against the
        files here, and uploads nothing twice."""
        with self._failing_append("grade_stored"), self.assertRaises(OSError):
            self._collect("--grade")
        self.assertEqual((self._kinds(), len(self.ms.stores)), (["launched", "collected", "graded"], 1))
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertNotIn("already collected", out)
        self.assertIn(f"{self.TAG}/{self.label}: its grade is already in the fleet artifact store under {self.ms.manifest}", out)
        self._assert_settled_with_one_citation(self.KINDS, attaches=1, puts=1)

    def test_an_earlier_put_is_cited_only_while_it_holds_the_files_that_are_here(self):
        """The citation of an earlier put rests on digests, not on the manifest's name: a cache that changed since, or a put that never
        finished (no summary), is uploaded under a new manifest instead."""
        with self._failing_append("grade_stored"), self.assertRaises(OSError):
            self._collect("--grade")
        first = self.ms.manifest
        digests = {n: rb.sim_common.file_sha256(f) for n, f in rb._grade_files(self.td / "r1", self.req, self.job).items()}
        with mock.patch.object(rb.evidence_store, "MANIFEST_DIR", first.parent):
            self.assertEqual(rb._stored_grade("r1", self.label, digests)[0], first)
            self.assertIsNone(rb._stored_grade("r1", self.label, {**digests, "graded.json": "0" * 64}))
            self.assertIsNone(rb._stored_grade("r1", self.label, {k: v for k, v in digests.items() if k != "report.json"}))
            self.assertIsNone(rb._stored_grade("r1", "another-job", digests))
            self.ms.summary.unlink()
            self.assertIsNone(rb._stored_grade("r1", self.label, digests))

    def test_a_grade_whose_put_failed_is_stored_by_the_next_collect(self):
        """The same unfinished step with the failure one call earlier: the put itself failed (the broker was down), so the ledger ends at
        ``graded``.  The ordinary retry stores the grade from its cache; nothing is attached or graded again."""
        self._store()[0].fail_next_put = True
        with self.assertRaises(SystemExit) as cm:
            self._collect("--grade")
        self.assertIn("evidence not stored", str(cm.exception))
        self.assertEqual((self._kinds(), len(self.ms.stores)), (["launched", "collected", "graded"], 0))
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertIn("already on record for this report", out)
        self.assertIn("1 graded job(s) in the fleet artifact store", out)
        self._assert_settled_with_one_citation(self.KINDS, attaches=1)

    def test_reattach_records_and_stores_a_grade_whose_ledger_append_failed(self):
        """Review 7964337207: ``--grade --reattach`` after row 2 said "already graded for this report" and stored nothing.  The grade step is
        the same after an attach: the report it brings back is the one the cache graded, so the cache's grade is recorded and stored."""
        with self._failing_append("graded"):
            self._collect("--grade")
        rc, out = self._collect("--grade", "--reattach")
        self.assertEqual(rc, 0)
        self.assertNotIn("already graded for this report", out)
        self.assertIn("2 waveform file(s) of the graded report were still on disk and are removed now (an attach brought them back after the grade", out)
        self.assertEqual(sorted(x.name for x in self.art.iterdir()), ["corner.cir", "ngspice.log"])  # the waveforms the attach brought back are gone before the grade is on record
        self._assert_settled_with_one_citation(["launched", "collected", "collected", "graded", "grade_stored"], attaches=2)  # and counted once: 2 files, not 4

    def test_reattach_cites_a_stored_grade_whose_citation_append_failed(self):
        """Review 7964337207: the same command after row 3.  The grade is on record and in the store; the citation is written, once."""
        with self._failing_append("grade_stored"), self.assertRaises(OSError):
            self._collect("--grade")
        rc, out = self._collect("--grade", "--reattach")
        self.assertEqual(rc, 0)
        self.assertNotIn("already graded for this report", out)
        self._assert_settled_with_one_citation(["launched", "collected", "graded", "collected", "grade_stored"], attaches=2)

    def test_a_job_collected_without_grade_is_graded_in_place_by_collect_grade(self):
        """A job collected without ``--grade`` holds its waveforms and no grade: ``collect --grade`` grades and stores it from them,
        without attaching again."""
        rc, _ = self._collect()
        self.assertEqual((rc, self._kinds(), rb.grade_owed(self._standing(), self.td / "r1", self.req, self.job)), (0, ["launched", "collected"], rb.GRADE_RESUME))
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertIn("2 waveform file(s)", out)
        self._assert_settled_with_one_citation(self.KINDS, attaches=1)

    def test_a_collected_job_with_no_grade_and_no_waveforms_is_attached_again(self):
        """Nothing on disk can grade it (no cache, the waveforms gone): ``collect --grade`` attaches to the same fleet job again rather
        than grade a report whose waveforms nobody holds, and the report it replaces is archived."""
        self._collect()
        old = (self.d / "report.json").read_bytes()
        for f in ("waveform.raw.json.gz", "waveform.raw"):
            (self.art / f).unlink()
        self.assertEqual(rb.grade_owed(self._standing(), self.td / "r1", self.req, self.job), rb.GRADE_ATTACH)
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertEqual((self.d / "attempt1" / "report.json").read_bytes(), old)
        self._assert_settled_with_one_citation(["launched", "collected", "collected", "graded", "grade_stored"], attaches=2)

    # -- review 7965367257 (1): a terminal report the ledger never recorded is recorded from disk, the fleet not asked --

    def _collected_append_failed(self, *flags):
        """The first ``collect`` as review 7965367257 (1) left it: the attach published the terminal report and its waveforms, and the
        ``collected`` append raised ENOSPC.  Returns the report's bytes."""
        with self._failing_append("collected"):
            rc, out = self._collect(*flags)
        self.assertEqual(rc, 1)
        self.assertIn(f"1 of 1 job(s) were not collected (the attach raised; see above): {self.TAG}/{self.label}", out)
        self.assertEqual((self._kinds(), self._standing()["pending"], self.attached), (["launched"], True, ["klt-sim-1"]))
        self.assertTrue(rb.report_of_job(self.d / "report.json", "klt-sim-1") and rb._terminal_report_on_disk(self.d))
        self.assertEqual(sorted(x.name for x in self.art.iterdir()), ["corner.cir", "ngspice.log", "waveform.raw", "waveform.raw.json.gz"])
        return (self.d / "report.json").read_bytes()

    def _fleet_answers(self, answer):
        """From here on every klt call (attach or job status) is logged in ``self.fleet_calls`` and answered by ``answer``."""
        self.fleet_calls = []

        def klt(cmd, capture_output, text, timeout):
            self.fleet_calls.append(cmd)
            return answer(cmd, capture_output, text, timeout)
        self._fake_attach = klt

    @staticmethod
    def _client_fails(cmd, capture_output, text, timeout):
        """klt exits 1 with nothing on stdout: the broker, or the fleet behind it, is unreachable."""
        return subprocess.CompletedProcess(cmd, 1, "", "error: fleet unreachable\n")

    def _point(self):
        """The record's own read of the fixture's graded point (``analyze_request``, nothing written)."""
        res = rb.analyze_request(self.req, self.td / "r1", MAN, self.td / "stage-read", write=False)
        return next(x for x in res["points"] if x["id"] == self.CORNER)["outcome"]

    def _recorded_from_disk_with_the_fleet_answering(self, answer):
        report = self._collected_append_failed("--grade")
        self.assertEqual(self._point(), "PASS")  # the evidence is all here before the retry
        self._fleet_answers(answer)
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertEqual(self.fleet_calls, [])  # nothing was asked of the fleet: no attach, no job status
        self.assertIn(f"[recorded] {self.TAG}/{self.label}: fleet job klt-sim-1 collected from the terminal report already here (state done, report status pass)", out)
        self.assertEqual(((self.d / "report.json").read_bytes(), sorted(p.name for p in self.d.glob("attempt*"))), (report, []))  # never set aside
        (ev,) = self._standing()["collected"]["klt-sim-1"]
        self.assertEqual({k: ev.get(k) for k in ("recorded_from_disk", "klt_exit", "status", "state", "report_status", "netlist_matches_report", "basis", "poll_timeout")},
                         {"recorded_from_disk": True, "klt_exit": None, "status": "pass", "state": "done", "report_status": "pass", "netlist_matches_report": True,
                          "basis": rb.REPORT_BASIS, "poll_timeout": None})
        self.assertEqual(self._point(), "PASS")
        self._assert_settled_with_one_citation(self.KINDS, attaches=1)  # one stored PASS from the evidence that was here; the job no longer pending
        self.assertEqual(self.fleet_calls, [])  # nor by the further retry

    def test_a_terminal_report_the_ledger_never_recorded_is_recorded_from_disk_when_the_client_fails(self):
        """Review 7965367257 (1), second row: the retry used to archive the report and attach; a client that exits 1 with an empty answer
        then left the point NOT_COVERED with no stored grade, and the collect exited 0."""
        self._recorded_from_disk_with_the_fleet_answering(self._client_fails)

    def test_a_terminal_report_the_ledger_never_recorded_is_recorded_from_disk_when_the_attach_would_time_out(self):
        """Review 7965367257 (1), third row: the same with an attach that would run out of its poll budget."""
        self._recorded_from_disk_with_the_fleet_answering(self._poll_timeout)

    def test_a_record_written_after_the_recovery_holds_the_pass_and_no_pending_job(self):
        """The record command itself, after the recovery with the fleet unreachable: exit 0, the point PASS, the job collected and not pending."""
        self._collected_append_failed("--grade")
        self._fleet_answers(self._client_fails)
        self.assertEqual(self._collect("--grade")[0], 0)
        ns = mock.Mock(run_id="r1", variant="reltol2e-4-klu", compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "source_state", return_value=self.GI), \
                mock.patch.object(rb, "deck_drift", return_value=[]), mock.patch.object(rb.evidence_store, "stage_dir_for", return_value=self.td / "record-stage"), \
                _fake_store(), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(rb.cmd_record(ns), 0)
        rec = json.loads(next((self.td / "here" / "records").glob("*.json")).read_text())
        point = next(x for x in rec["points"] if x["id"] == self.CORNER and x.get("job") == self.job["job"])
        standing = rec["launch_ledger"]["jobs"][f"{self.TAG}/{self.label}"]
        self.assertEqual((point["outcome"], point["job_id"], standing["pending"], standing["collected_state"], rec["launch_ledger"]["pending"]), ("PASS", "klt-sim-1", False, "done", []))
        self.assertEqual((rec["launch_ledger"]["event_counts"], self.fleet_calls), ({"collected": 1, "grade_stored": 1, "graded": 1, "launched": 1}, []))

    def test_a_recovery_whose_ledger_append_fails_again_says_so_and_keeps_the_report_for_the_retry(self):
        """The explicit failure: the disk is still full at the retry.  The collect exits 1 and names the job, nothing is attached, archived
        or removed, and the same command finishes the job once the append goes through."""
        report = self._collected_append_failed("--grade")
        self._fleet_answers(self._client_fails)
        with self._failing_append("collected"):
            rc, out = self._collect("--grade")
        self.assertEqual(rc, 1)
        self.assertIn(f"1 of 1 job(s) hold a terminal report the launch ledger could not record (see above): {self.TAG}/{self.label} -- "
                      "the report and its waveforms are kept as they are; run `collect` again", out)
        self.assertNotIn("the attach raised", out)
        self.assertEqual((self._kinds(), self.fleet_calls, (self.d / "report.json").read_bytes(), (self.d / "attempt1").exists()), (["launched"], [], report, False))
        self.assertEqual(sorted(x.name for x in self.art.iterdir()), ["corner.cir", "ngspice.log", "waveform.raw", "waveform.raw.json.gz"])
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self._assert_settled_with_one_citation(self.KINDS, attaches=1)
        self.assertEqual(self.fleet_calls, [])

    def test_a_collect_without_grade_records_the_report_from_disk_and_keeps_its_waveforms(self):
        """The same recovery without ``--grade``: the entry is written, nothing is graded, dropped or attached, and the job is collected."""
        report = self._collected_append_failed()
        self._fleet_answers(self._client_fails)
        rc, out = self._collect()
        self.assertEqual((rc, self._kinds(), self.fleet_calls, self._standing()["pending"]), (0, ["launched", "collected"], [], False))
        self.assertEqual(((self.d / "report.json").read_bytes(), rb.grade_cache_dir(self.td / "r1").exists()), (report, False))
        self.assertEqual(sorted(x.name for x in self.art.iterdir()), ["corner.cir", "ngspice.log", "waveform.raw", "waveform.raw.json.gz"])
        rc, out = self._collect()
        self.assertIn("nothing to collect", out)
        self.assertEqual((self._kinds(), self.fleet_calls), (["launched", "collected"], []))

    def test_an_unrecorded_report_whose_waveforms_are_gone_is_recorded_and_then_attached_for_its_outputs(self):
        """Nothing here can grade the report (no cache, a waveform it names gone): its collection is still recorded from disk, and only
        then is the same fleet job attached for its outputs, as for any collected job in that state."""
        report = self._collected_append_failed("--grade")
        (self.art / "waveform.raw.json.gz").unlink()
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertIn("attaching to the same fleet job for its outputs", out)
        self.assertEqual([bool(e.get("recorded_from_disk")) for e in self._standing()["collected"]["klt-sim-1"]], [True, False])
        self.assertEqual((self.d / "attempt1" / "report.json").read_bytes(), report)
        self._assert_settled_with_one_citation(["launched", "collected", "collected", "graded", "grade_stored"], attaches=2)

    def test_reattach_still_attaches_to_a_job_whose_report_the_ledger_never_recorded(self):
        """``--reattach`` attaches regardless, as asked: the report on disk is archived and the fleet job's answer recorded, graded and stored."""
        report = self._collected_append_failed("--grade")
        rc, out = self._collect("--grade", "--reattach")
        self.assertEqual(rc, 0)
        self.assertNotIn("[recorded]", out)
        self.assertEqual(((self.d / "attempt1" / "report.json").read_bytes(), [bool(e.get("recorded_from_disk")) for e in self._standing()["collected"]["klt-sim-1"]]), (report, [False]))
        self._assert_settled_with_one_citation(self.KINDS, attaches=2)

    def test_klts_own_interruption_entries_are_no_answer_to_record_from_disk(self):
        """A report the ledger never recorded is recorded from disk only when a runner answered.  klt's entries for a reclaimed job measured
        nothing, so that job is attached again (the same fleet job; the fleet may have restarted it) and what it answers is recorded."""
        def interrupted(cmd, capture_output, text, timeout):
            report = {"status": "error", "environment": {"remote": {"job_id": "klt-sim-1", "state": "interrupted"}},
                      "corners": [{"process": "tt", "supply_v": {"vset": v}, "temperature_c": 27, "status": "error",
                                   "diagnostics": [{"severity": "error", "code": "batch_job_interrupted", "message": "reclaimed"}]} for v in (2.97, 3.3, 3.63)]}
            return subprocess.CompletedProcess(cmd, 4, json.dumps(report), "")
        terminal, self._fake_attach = self._fake_attach, interrupted
        with self._failing_append("collected"):
            self.assertEqual(self._collect("--grade")[0], 1)
        self.assertTrue(rb.report_of_job(self.d / "report.json", "klt-sim-1") and not rb._terminal_report_on_disk(self.d))
        self._fake_attach = terminal
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertNotIn("[recorded]", out)
        self.assertEqual([bool(e.get("recorded_from_disk")) for e in self._standing()["collected"]["klt-sim-1"]], [False])
        self._assert_settled_with_one_citation(self.KINDS, attaches=2)

    # -- review 7965367257 (2): a waveform prune that stopped part-way is finished before the grade is on record --

    WAVEFORMS = ("waveform.raw.json.gz", "waveform.raw")  # the order the prune takes them in (``_waveform_paths``)

    def _failing_unlink(self, at):
        """An I/O error at one waveform removal: the ``at``-th (1-based) ``unlink`` of a waveform file inside the block raises EIO, once."""
        real, state = Path.unlink, {"n": 0}

        def unlink(path, missing_ok=False):
            if path.name in self.WAVEFORMS:
                state["n"] += 1
                if state["n"] == at:
                    raise OSError(errno.EIO, "Input/output error")
            return real(path, missing_ok=missing_ok)
        return mock.patch.object(Path, "unlink", unlink)

    def _cache_doc(self):
        return json.loads((self.td / "r1" / "graded" / self.label / "graded.json").read_text())

    def _sizes(self):
        return {"waveform.raw.json.gz": (HERE / "recovery_ok.wave.json.gz").stat().st_size, "waveform.raw": len("binary rawfile\n")}

    def _plan(self, *names):
        return [{"file": str((self.art / n).relative_to(self.d)), "bytes": self._sizes()[n]} for n in names]

    def _waveforms_left(self):
        return sorted(x.name for x in self.art.iterdir() if x.name in self.WAVEFORMS)

    def _prune_stopped_at_the_second_file(self):
        with self._failing_unlink(2):
            rc, out = self._collect("--grade")
        self.assertEqual(rc, 1)
        self.assertIn(f"1 of 1 job(s) are collected but their grade step raised (see above): {self.TAG}/{self.label} -- run `collect --grade` again", out)
        doc = self._cache_doc()
        self.assertEqual((self._waveforms_left(), doc["waveforms_pruned"], doc[rb.PRUNE_PLAN]), (["waveform.raw"], [], self._plan(*self.WAVEFORMS)))  # the plan names both, sized before the first went
        self.assertEqual((self._kinds(), len(self.ms.stores)), (["launched", "collected"], 0))  # no grade on record while a waveform of its report is on disk

    def test_a_prune_that_stopped_part_way_is_finished_by_the_next_collect_with_every_file_counted(self):
        """Review 7965367257 (2): the first waveform is removed and the second removal raises once.  The next ``collect --grade`` used to
        record the grade with zero files and zero bytes pruned, store it and leave ``waveform.raw`` on disk for good.  It now removes
        what is left and records both files with the sizes they had, before the ``graded`` event is written."""
        self._prune_stopped_at_the_second_file()
        rc, out = self._collect("--grade")  # the fault is gone
        self.assertEqual(rc, 0)
        self.assertIn(f"[pruned] {self.TAG}/{self.label}: 1 waveform file(s) of the graded report were still on disk and are removed now "
                      f"(the earlier grade stopped before its prune finished); 2 file(s), {sum(self._sizes().values())} bytes dropped in all", out)
        doc = self._cache_doc()
        self.assertEqual((self._waveforms_left(), doc["waveforms_pruned"], rb.PRUNE_PLAN in doc), ([], self._plan(*self.WAVEFORMS), False))
        self.assertEqual(sorted(x.name for x in self.art.iterdir()), ["corner.cir", "ngspice.log"])  # the deck and the log stay
        self._assert_settled_with_one_citation(self.KINDS, attaches=1)  # the ledger: one `graded` event with 2 files and their bytes, stored once; a further retry does nothing

    def test_a_prune_that_fails_again_stays_resumable_and_loses_no_count(self):
        """The removal fails on the retry too: still exit 1, still nothing on record, the plan unchanged; the third command finishes it."""
        self._prune_stopped_at_the_second_file()
        with self._failing_unlink(1):
            rc, out = self._collect("--grade")
        self.assertEqual((rc, self._waveforms_left(), self._cache_doc()[rb.PRUNE_PLAN], self._kinds()), (1, ["waveform.raw"], self._plan(*self.WAVEFORMS), ["launched", "collected"]))
        self.assertIn("are collected but their grade step raised", out)
        self.assertEqual(self._collect("--grade")[0], 0)
        self.assertEqual((self._waveforms_left(), self._cache_doc()["waveforms_pruned"]), ([], self._plan(*self.WAVEFORMS)))
        self._assert_settled_with_one_citation(self.KINDS, attaches=1)

    def test_a_prune_whose_final_cache_write_failed_keeps_its_plan_and_its_counts(self):
        """Every waveform is gone and the write that records the prune raises (ENOSPC).  The cache still holds the plan (the write is
        atomic), so the retry has nothing left to remove and records both files with the sizes they had."""
        real, state = rb.sim_common._write_atomic, {"n": 0}

        def write(path, text):
            if path.name == rb.GRADE_CACHE_NAME:
                state["n"] += 1
                if state["n"] == 2:
                    raise OSError(errno.ENOSPC, "No space left on device")
            return real(path, text)
        with mock.patch.object(rb.sim_common, "_write_atomic", side_effect=write):
            rc, out = self._collect("--grade")
        doc = self._cache_doc()
        self.assertEqual((rc, self._waveforms_left(), doc["waveforms_pruned"], doc[rb.PRUNE_PLAN], self._kinds()), (1, [], [], self._plan(*self.WAVEFORMS), ["launched", "collected"]))
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertIn("0 waveform file(s) of the graded report were still on disk and are removed now (the earlier grade stopped before its prune finished); 2 file(s)", out)
        doc = self._cache_doc()
        self.assertEqual((doc["waveforms_pruned"], rb.PRUNE_PLAN in doc), (self._plan(*self.WAVEFORMS), False))
        self._assert_settled_with_one_citation(self.KINDS, attaches=1)

    def test_reattach_after_a_prune_that_stopped_leaves_no_waveform_and_counts_each_file_once(self):
        """``--grade --reattach`` after the interrupted prune: the attach brings both waveforms back for the same report.  The grade step
        finishes the prune before the grade is on record: nothing is left on disk and each file is counted once."""
        self._prune_stopped_at_the_second_file()
        rc, out = self._collect("--grade", "--reattach")
        self.assertEqual(rc, 0)
        self.assertEqual((self._waveforms_left(), self._cache_doc()["waveforms_pruned"]), ([], self._plan(*self.WAVEFORMS)))
        self._assert_settled_with_one_citation(["launched", "collected", "collected", "graded", "grade_stored"], attaches=2)

    def test_a_cache_written_without_a_plan_gets_the_waveforms_still_on_disk_removed_and_counted(self):
        """The directory as the previous driver left an interrupted prune: no plan in the cache, ``waveforms_pruned`` empty, the first
        waveform gone and the second on disk.  The size of the first was never written down, so it cannot be counted; the file that
        is still here is removed and counted with its size, and no waveform outlives the grade."""
        with self._failing_append("graded"):
            self.assertEqual(self._collect("--grade")[0], 1)
        cache = self.td / "r1" / "graded" / self.label / "graded.json"
        cache.write_text(json.dumps({**json.loads(cache.read_text()), "waveforms_pruned": []}))
        (self.art / "waveform.raw").write_text("binary rawfile\n")
        rc, out = self._collect("--grade")
        self.assertEqual(rc, 0)
        self.assertEqual((self._waveforms_left(), self._cache_doc()["waveforms_pruned"], rb.PRUNE_PLAN in self._cache_doc()), ([], self._plan("waveform.raw"), False))
        gev = next(e for e in rb.ledger_read("r1") if e["event"] == "graded")
        self.assertEqual((gev["waveform_files_pruned"], gev["waveform_bytes_pruned"], self._kinds()), (1, len("binary rawfile\n"), self.KINDS))
        rc, out = self._collect("--grade")
        self.assertIn("nothing to collect", out)

    def test_record_on_a_fresh_host_reads_the_stored_grade(self):
        rc, _ = self._collect("--grade")
        self.assertEqual(rc, 0)
        ms = self.ms
        g = json.loads((self.td / "r1" / "graded" / self.label / "graded.json").read_text())
        shutil.rmtree(self.td / "r1")
        ns = mock.Mock(run_id="r1", variant="reltol2e-4-klu", compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
        _, store_patches = self._store()
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            for p in [mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "source_state", return_value=self.GI),
                      mock.patch.object(rb, "deck_drift", return_value=[]), mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD),
                      mock.patch.object(rb.evidence_store, "preflight_or_exit", return_value=None),  # the fail-closed preflight has its own test; no broker on CI
                      mock.patch.object(rb.cr, "resolve_pdk"), mock.patch.object(rb.cr, "load_pin"),  # $PDK_ROOT/sky130A is absent on CI
                      mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"),  # restore_run -> _run_json_from_ledger shells out to `klt --version`; no klt on the self-checks runner
                      *store_patches, contextlib.redirect_stdout(out)]:
                stack.enter_context(p)
            self.assertEqual(rb.cmd_record(ns), 0)
        self.assertIn("restored 1 job director(y/ies) and fetched 1 stored grade cache(s)", out.getvalue())
        rec = json.loads(next((self.td / "here" / "records").glob("*.json")).read_text())
        self.assertEqual(rec["run_meta"]["restored_from_ledger"]["events"], 4)
        p = next(x for x in g["points"] if x["id"] == self.CORNER)
        rp = next(x for x in rec["points"] if x["id"] == self.CORNER and x.get("job") == self.job["job"])
        self.assertEqual(rp, {k: v for k, v in {**p, "job_id": "klt-sim-1"}.items() if k in rp})  # the record's compact row: every field it keeps is the collecting host's, value for value
        self.assertEqual((rp["outcome"], rp["job_id"]), (p["outcome"], "klt-sim-1"))
        row = next(j for q in rec["requests"] for j in (q.get("jobs") or []) if j.get("job") == self.job["job"])
        self.assertEqual((row["job_id"], row["elapsed_seconds"], row["netlist_matches_report"]), ("klt-sim-1", 139.0, True))
        store = rec["run_meta"]["grade_cache"]["store"]
        self.assertEqual((store["jobs"], store["manifests"]), ([f"{self.TAG}/{self.label}"], [str(ms.manifest.with_name(ms.fetches[0][0]))]))  # the collect's manifest, not the record's own
        md = next((self.td / "here" / "records").glob("*.md")).read_text()
        self.assertIn("Grades kept in the fleet artifact store", md)
        self.assertIn(ms.fetches[0][0], md)


class FrozenDecks(unittest.TestCase):
    """A re-qualification re-submits a predecessor record's committed decks byte-for-byte (issue #680).

    The live design has moved on since the predecessor ran (the #455 bias_core fix), so netlisting this
    tree would change the circuit under the comparison.  ``--decks-from <record>`` submits that record's
    committed snapshot instead, verified against the digests its fleet jobs reported: the PDK is the only variable.
    """

    GI = JobSplit.GI
    PRED = "20261010-222529-41bde9f"
    USABLE = {"status": "pass", "environment": {"netlist_sha256": None, "remote": {"job_id": "klt-sim-p", "state": "done", "elapsed_seconds": 900}}, "corners": []}

    def setUp(self):
        self.td = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.td, ignore_errors=True)
        self.here = self.td / "here"
        self.req = next(r for r in rb.plan_requests(MAN) if r["tag"] == "control")
        self.set_deck("* brownout-top: generated -- do not edit\n* request control (control): as the predecessor ran it\n" + rb.param_line(self.req)
                      + "\n.control\nset ng_nomodcheck\n.endc\n.save v(vdd)\n" + rb.DEFAULT_OPTIONS_LINE
                      + "\nXDUT VDD 0 PTAT CTAT RESETn temp_por_top_before_455\n")
        patcher = mock.patch.object(rb, "HERE", self.here)
        patcher.start()
        self.addCleanup(patcher.stop)

    def set_deck(self, text, submitted=None, reported=None):
        """Write the predecessor's committed deck and its record row: ``submitted`` / ``reported`` default to the deck's own digest."""
        self.deck = text
        self.sha = hashlib.sha256(text.encode()).hexdigest()
        snap = self.here / "netlist-snapshots" / self.PRED
        snap.mkdir(parents=True, exist_ok=True)
        (snap / "control.netlist.spice").write_text(text)
        (snap / "control.request.json").write_text(json.dumps(rb.build_request(self.req, MAN, "batch")))
        self.pred = {"record_id": self.PRED, "run_source": {"sha_full": "b" * 40}, "git": {"sha_full": "c" * 40},
                     "requests": [{"tag": "control", "netlist_sha256_submitted": submitted or self.sha, "netlist_sha256_reported": reported or self.sha,
                                   "job_id": "klt-sim-old"}],
                     "points": [{"tag": "control", "id": "tt_-40c_2.97v", "outcome": "PASS", "runtime_s": 95.4, "check": {"resetn": {"n_assert": 0}}}],
                     "summary": {"total": {"PASS": 45}}, "pdk": {"pinned_commit": "d" * 40}, "links": {}}
        (self.here / "records").mkdir(exist_ok=True)
        (self.here / "records" / f"{self.PRED}.json").write_text(json.dumps(self.pred))
        return self.sha

    def frozen(self):
        return {"kind": "frozen", "record": self.PRED}

    def _stage(self):
        """The evidence stage under this test's temp dir, not the repo's ``sim/.work`` (a record id has one-second resolution)."""
        return mock.patch.object(rb.evidence_store, "STAGE_ROOT", self.td / "stage")

    def _new_record(self):
        """The record ``cmd_record`` wrote: the one under ``records/`` that is not the planted predecessor."""
        return next(p for p in (self.here / "records").iterdir() if p.suffix == ".json" and p.stem != self.PRED)

    def _run(self, argv, reports=None, netlisted=None):
        """``cmd_run`` with the fleet replaced by a recorder; ``netlisted`` is what a (wrongly netlisted) live head would return."""
        calls = []

        def fake_submit(d, netlist, request, msg, done, files=None, submit_only=False, before_launch=None, on_not_started=None, keep_answer_on_write_error=False):
            jid = "klt-sim-" + hashlib.sha1(done.encode()).hexdigest()[:12]
            calls.append({"label": done, "netlist": netlist, "request": request, "dir": d, "submit_only": submit_only})
            d.mkdir(parents=True, exist_ok=True)
            (d / "netlist.spice").write_text(netlist)
            (d / "request.json").write_text(json.dumps(request, indent=2) + "\n")
            if before_launch:
                before_launch()  # as submit_prepared does once the inputs are on disk
            if submit_only:
                (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": jid, "unit_count": 3}))
                return {"exit": 0, "status": "submitted", "job_id": jid}
            if reports and done in reports:
                (d / "report.json").write_text(json.dumps(reports[done]))
            return {"exit": 0, "status": "pass"}
        head = mock.Mock(return_value=netlisted or "* live head\n.options method=gear trtol=50\n")
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "source_state", return_value=self.GI), \
                mock.patch.object(rb.evidence_store, "preflight_or_exit", return_value=None), mock.patch.object(rb.cr, "resolve_pdk"), \
                mock.patch.object(rb.cr, "load_pin"), mock.patch.object(rb, "tb_netlist_head", head), mock.patch.object(rb, "deck_drift", return_value=[]), \
                mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"), \
                mock.patch.object(rb.sim_common, "submit_prepared", side_effect=fake_submit):
            rb.main(argv)
        return SimpleNamespace(jobs=calls, head=head)

    def test_deck_source_flag_is_the_predecessor_record(self):
        self.assertIsNone(rb.deck_source_from_args(SimpleNamespace()))
        self.assertIsNone(rb.deck_source_from_args(SimpleNamespace(decks_from=None)))
        self.assertEqual(rb.deck_source_from_args(SimpleNamespace(decks_from=" rec-1 ")), {"kind": "frozen", "record": "rec-1"})
        self.assertTrue(rb.is_frozen({"kind": "frozen", "record": "rec-1"}))
        self.assertFalse(rb.is_frozen(None))

    def test_the_deck_is_the_committed_snapshot_verbatim(self):
        self.set_deck(self.deck)
        self.assertEqual(rb.frozen_deck(self.PRED, self.req), self.deck)
        self.assertEqual(rb.deck_of(self.frozen(), None, self.req, MAN, None), self.deck)
        self.assertEqual(rb.deck_of(None, "* live head\n", self.req, MAN, None), rb.build_netlist("* live head\n", self.req))  # no source: this tree, as before

    def test_a_snapshot_that_is_not_the_deck_the_predecessor_ran_refuses(self):
        self.set_deck(self.deck)
        snap = self.here / "netlist-snapshots" / self.PRED / "control.netlist.spice"
        snap.write_text(self.deck.replace("temp_por_top_before_455", "temp_por_top_edited"))
        with self.assertRaises(SystemExit) as cm:
            rb.frozen_deck(self.PRED, self.req)
        self.assertIn("sha256", str(cm.exception))
        self.set_deck(self.deck, reported="0" * 64)  # the record says its fleet job ran another deck
        with self.assertRaises(SystemExit) as cm:
            rb.frozen_deck(self.PRED, self.req)
        self.assertIn("reported", str(cm.exception))

    def test_a_snapshot_of_another_stimulus_or_a_variant_deck_refuses(self):
        r = {**self.req, "th": 1e-3}
        self.set_deck(self.deck)
        with self.assertRaises(SystemExit) as cm:
            rb.frozen_deck(self.PRED, r)  # the manifest declares another hold than the deck drives
        self.assertIn(".param", str(cm.exception))
        self.set_deck(self.deck.replace(rb.DEFAULT_OPTIONS_LINE, rb.DEFAULT_OPTIONS_LINE + " reltol=2e-4 klu"))
        with self.assertRaises(SystemExit) as cm:
            rb.frozen_deck(self.PRED, self.req)  # a solver-variant deck is not the default deck
        self.assertIn(".options", str(cm.exception))
        self.set_deck(self.deck.replace(rb.DEFAULT_OPTIONS_LINE, rb.DEFAULT_OPTIONS_LINE + "\n" + rb.DEFAULT_OPTIONS_LINE))
        with self.assertRaises(SystemExit):
            rb.frozen_deck(self.PRED, self.req)

    def test_a_missing_twin_or_snapshot_refuses(self):
        self.set_deck(self.deck)
        with self.assertRaises(SystemExit) as cm:
            rb.frozen_deck("20261010-130609-db29746-fleet-timeout", self.req)  # a hand-written record: no .json twin to verify against
        self.assertIn(".json twin", str(cm.exception))
        other = next(x for x in rb.plan_requests(MAN) if x["tag"] == "cube_v2_h1em05_f2000_r10000")
        self.pred["requests"].append({"tag": other["tag"], "netlist_sha256_submitted": "e" * 64, "netlist_sha256_reported": "e" * 64})
        (self.here / "records" / f"{self.PRED}.json").write_text(json.dumps(self.pred))
        with self.assertRaises(SystemExit) as cm:
            rb.frozen_deck(self.PRED, other)  # the record lists the request, but no committed deck exists for it
        self.assertIn("snapshot", str(cm.exception))
        with self.assertRaises(SystemExit) as cm:
            rb.frozen_deck(self.PRED, {**self.req, "tag": "no-such-request"})
        self.assertIn("lists no request", str(cm.exception))

    def test_run_submits_the_frozen_decks_and_never_netlists(self):
        self.set_deck(self.deck)
        run = self._run(["run", "--decks-from", self.PRED, "--run-id", "r1", "--pilot", "--only", "control", "--submit-only", "--wait-for-capacity", "600"])
        self.assertEqual([c["label"] for c in run.jobs], ["control__tt_-40c"])
        self.assertEqual(run.jobs[0]["netlist"], self.deck)
        self.assertEqual(hashlib.sha256((run.jobs[0]["dir"] / "netlist.spice").read_bytes()).hexdigest(), self.sha)
        self.assertEqual(run.head.call_count, 0)  # nothing was netlisted from this tree
        self.assertNotIn("waveform_max_bytes", run.jobs[0]["request"]["options"])  # the default deck's request, cap and all, as the predecessor's
        meta = json.loads((self.td / "r1" / "run.json").read_text())
        self.assertEqual((meta["deck_source"], meta["solver_variant"]), (self.frozen(), "default"))
        ev = rb.ledger_read("r1")[0]
        self.assertEqual((ev["event"], ev["deck_source"], ev["netlist_sha256"]), ("launched", self.frozen(), self.sha))

    def test_a_frozen_run_refuses_a_solver_variant_and_never_mixes_deck_sources(self):
        self.set_deck(self.deck)
        with self.assertRaises(SystemExit) as cm:
            self._run(["run", "--decks-from", self.PRED, "--run-id", "r0", "--variant", "reltol2e-4-klu", "--pilot", "--only", "control"])
        self.assertIn("solver variant", str(cm.exception))
        self.assertFalse((self.td / "r0").exists())
        self._run(["run", "--decks-from", self.PRED, "--run-id", "r1", "--pilot", "--only", "control", "--submit-only", "--wait-for-capacity", "600"])
        rest = ["--retry-failed", "--only", "control", "--allow-unprojected", "--only-job", "control__tt_27c-125c"]
        with self.assertRaises(SystemExit) as cm:  # a retry without --decks-from would netlist this tree beside the frozen pilot
            self._run(["run", "--run-id", "r1", *rest])
        self.assertIn("deck source", str(cm.exception))
        with self.assertRaises(SystemExit) as cm:  # another predecessor in the same run: refused the same way
            self._run(["run", "--decks-from", "rec-other", "--run-id", "r1", *rest])
        self.assertIn("deck source", str(cm.exception))
        self.assertFalse((self.td / "r1" / "control" / "control__tt_27c-125c").exists())

    def test_restore_rebuilds_a_frozen_deck_from_the_snapshot(self):
        self.set_deck(self.deck)
        self._run(["run", "--decks-from", self.PRED, "--run-id", "r1", "--pilot", "--only", "control", "--submit-only", "--wait-for-capacity", "600"])
        d = self.td / "r1" / "control" / "control__tt_-40c"
        sha, rq = (d / "netlist.spice").read_text(), (d / "request.json").read_text()
        shutil.rmtree(d)  # the launching host's run directory is gone; the ledger keeps the receipt
        head = mock.Mock(side_effect=AssertionError("netlisted"))
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"), \
                mock.patch.object(rb, "tb_netlist_head", head), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(rb.main(["restore", "--run-id", "r1"]), 0)
        self.assertEqual(head.call_count, 0)
        self.assertEqual(((d / "netlist.spice").read_text(), (d / "request.json").read_text(), (d / "job.json").is_file()), (sha, rq, True))
        (self.td / "r1" / "run.json").unlink()
        shutil.rmtree(d)
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"), \
                mock.patch.object(rb, "tb_netlist_head", head), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(rb.main(["restore", "--run-id", "r1", "--variant", "default"]), 0)
        meta = json.loads((self.td / "r1" / "run.json").read_text())  # a run.json rebuilt from the ledger names the deck source too
        self.assertEqual((meta["deck_source"], meta["restored_from_ledger"]["events"]), (self.frozen(), 1))
        self.assertEqual(head.call_count, 0)

    def test_restore_refuses_a_snapshot_the_ledger_did_not_launch(self):
        self.set_deck(self.deck)
        self._run(["run", "--decks-from", self.PRED, "--run-id", "r1", "--pilot", "--only", "control", "--submit-only", "--wait-for-capacity", "600"])
        shutil.rmtree(self.td / "r1" / "control" / "control__tt_-40c")
        edited = self.deck + "* edited after launch\n"
        self.set_deck(edited)  # a consistently re-committed predecessor: its record agrees with the new bytes, the ledger does not
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"), \
                mock.patch.object(rb, "tb_netlist_head"), contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as cm:
            rb.main(["restore", "--run-id", "r1"])
        self.assertIn("ledger recorded", str(cm.exception))

    def test_record_states_the_frozen_deck_source_and_the_live_tree_differences(self):
        self.set_deck(self.deck)
        rep = json.loads(json.dumps(self.USABLE))
        rep["environment"]["netlist_sha256"] = self.sha
        self._run(["run", "--decks-from", self.PRED, "--run-id", "r1", "--pilot", "--only", "control"], reports={"control__tt_-40c": rep})
        gi = {**self.GI, "sha": "f80a001"}  # its own record id: another test writes a record in the same second
        ns = mock.Mock(run_id="r1", variant=None, compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
        diffs = ["design/netlist/temp_por_top.spice", "sim/pdk.json"]

        def drift(run_sha, grade_sha):  # this run's own submit -> grading commits are identical; the live tree is not the predecessor's
            return [] if run_sha == gi["sha_full"] else diffs
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "source_state", return_value=gi), self._stage(), \
                mock.patch.object(rb, "deck_drift", side_effect=drift), _fake_store():
            self.assertEqual(rb.cmd_record(ns), 0)
        new = self._new_record()
        rec = json.loads(new.with_suffix(".json").read_text())
        ds = rec["deck_source"]
        self.assertEqual((ds["kind"], ds["record"], ds["all_match"]), ("frozen", self.PRED, False))  # one job ran; the rest never left
        row = ds["requests"]["control"]
        self.assertEqual((row["predecessor_sha256"], row["jobs"]["control__tt_-40c"], row["matches"]),
                         (self.sha, {"submitted_sha256": self.sha, "netlist_matches_report": True, "matches_predecessor": True}, False))  # 1 of control's 6 declared jobs ran
        self.assertEqual((ds["n_jobs"], ds["n_jobs_matched"], ds["n_requests_matched"]), (108, 1, 0))  # the other 107 jobs never left
        self.assertEqual(ds["predecessor_simulation_commit"], "b" * 40)
        self.assertEqual(ds["live_tree_differences"], ["design/netlist/temp_por_top.spice", "sim/pdk.json"])
        self.assertEqual(rec["tools"]["xschem_note"], rb.FROZEN_XSCHEM_NOTE)
        md = new.with_suffix(".md").read_text()
        # a pilot-only run verified 1 of 108 jobs: the record says so and does not claim the PDK was the only variable
        self.assertIn("**Decks (frozen)**: the jobs were submitted from the committed snapshots of predecessor record", md)
        self.assertIn("only 1 of 108 job(s)", md)
        self.assertIn("is NOT established by this record", md)
        self.assertIn("`design/netlist/temp_por_top.spice`, `sim/pdk.json`", md)
        self.assertEqual(json.loads(json.dumps(rec)), rec)
        rb.render_md(rec)  # re-renderable from the .json twin alone

    def test_amend_ledger_rereads_a_written_records_citation_after_a_withdrawn_link(self):
        """Judge finding on #772: a record written while a lost submit read as settled is amended once the link is withdrawn -- it then names
        the submission as unresolved, keeps what it said before, and nothing it graded moves."""
        self.set_deck(self.deck)
        rep = json.loads(json.dumps(self.USABLE))
        rep["environment"]["netlist_sha256"] = self.sha
        tag, job = "control", "control__tt_-40c"
        key = f"{tag}/{job}"
        self._run(["run", "--decks-from", self.PRED, "--run-id", "r1", "--pilot", "--only", "control"], reports={job: rep})
        # the history under test, written as the ledger would hold it: a lost submit, a staged job abandoned and linked to it by inference,
        # then the launch that answered
        ledger = self.here / rb.LEDGER_NAME / "r1.jsonl"
        (launch,) = [json.loads(ln) for ln in ledger.read_text().splitlines()]
        prov = {k: launch[k] for k in ("host", "run_id", "tag", "job", "solver_variant", "submit_mode", "capacity_wait_s", "source", "klt_client", "netlist_sha256",
                                       "request_sha256", "deck_source") if k in launch}
        lost = {**prov, "seq": 1, "at_utc": "2000-01-01T00:10:00Z", "event": "refused", "fleet_job_id": None, "attempt_started_utc": "2000-01-01T00:00:00Z",
                "refusal": {"code": None, "message": "no answer was recorded for this submit attempt", "definitive": False}}
        staged = {"seq": 2, "at_utc": "2000-01-01T00:20:00Z", "host": launch["host"], "run_id": "r1", "event": "abandoned", "tag": tag, "job": job,
                  "fleet_job_id": "klt-sim-staged", "reason": "staged but never launched", "launched_at": "2000-01-01T00:00:06Z", "attempt_seq": 1,
                  "attempt_evidence": "inferred from the upload time"}
        ledger.write_text("".join(json.dumps(e, sort_keys=True) + "\n" for e in (lost, staged, {**launch, "seq": 3})))
        gi = {**self.GI, "sha": "f80a772"}  # its own record id: another test writes a record in the same second
        ns = mock.Mock(run_id="r1", variant=None, compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "source_state", return_value=gi), self._stage(), \
                mock.patch.object(rb, "deck_drift", return_value=[]), _fake_store(), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(rb.cmd_record(ns), 0)
        jp = self._new_record()
        mp = jp.with_suffix(".md")
        rec, md = json.loads(jp.read_text()), mp.read_text()
        self.assertEqual((rec["launch_ledger"]["jobs"][key]["uncertain"], rec["launch_ledger"]["unresolved_attempts"], rec["launch_ledger"]["events"]), (False, [], 3))
        self.assertNotIn("unresolved lost submit", md)

        def amend(state=None, reason="the link rested on inference"):
            out = io.StringIO()
            with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "source_state", return_value=state or {**gi, "sha": "abc0772"}), \
                    contextlib.redirect_stdout(out):
                rb.main(["amend-ledger", "--record-id", jp.stem, "--reason", reason, "--author", "t"])
            return out.getvalue()
        self.assertIn("nothing amended", amend())  # nothing appended since the record was written
        self.assertEqual((jp.read_text(), mp.read_text()), (json.dumps(rec, indent=1, sort_keys=True, default=float) + "\n", md))
        with mock.patch.object(rb, "BUILD", self.td), contextlib.redirect_stdout(io.StringIO()):
            rb.main(["unbind", "--run-id", "r1", "--lost-attempt", "1", "--fleet-job", "klt-sim-staged", "--reason", "an upload time names no submission",
                     "--observed", "pending"])
        with self.assertRaises(SystemExit) as cm:
            amend({**gi, "dirty": True})
        self.assertIn("dirty tree", str(cm.exception))
        self.assertEqual(json.loads(jp.read_text()), rec)
        self.assertIn("standing changed for 1 job(s); 1 unresolved lost submit(s)", amend())
        got, md2 = json.loads(jp.read_text()), mp.read_text()
        ll = got["launch_ledger"]
        self.assertEqual((ll["jobs"][key]["uncertain"], ll["events"], ll["sha256"]), (True, 4, rb.sim_common.file_sha256(ledger)))
        (u,) = ll["unresolved_attempts"]
        self.assertEqual((u["attempt_seq"], [w["fleet_job_id"] for w in u["withdrawn_links"]], [l["seq"] for l in u["later_launches"]]), (1, ["klt-sim-staged"], [3]))
        (a,) = got["amendments"]
        self.assertEqual((a["launch_ledger_before"]["sha256"], a["launch_ledger_before"]["events"], a["launch_ledger_after"]["events"], a["appended_seqs"],
                          a["appended_event_counts"], a["git"]["sha"], a["reason"]),
                         (rec["launch_ledger"]["sha256"], 3, 4, [4], {rb.UNBOUND_EVENT: 1}, "abc0772", "the link rested on inference"))
        self.assertEqual((list(a["jobs_changed"]), a["jobs_changed"][key]["before"], a["jobs_changed"][key]["after"]),
                         ([key], rec["launch_ledger"]["jobs"][key], ll["jobs"][key]))
        row = next(j for q in got["requests"] if q["tag"] == tag for j in q["jobs"] if j["job"] == job)
        self.assertEqual(row["launch"], ll["jobs"][key])
        for k in set(rec) - {"launch_ledger", "requests"}:  # nothing the record graded moved
            self.assertEqual(got[k], rec[k], k)
        was = next(j for q in rec["requests"] if q["tag"] == tag for j in q["jobs"] if j["job"] == job)
        self.assertEqual({k: v for k, v in row.items() if k != "launch"}, {k: v for k, v in was.items() if k != "launch"})
        self.assertIn(f"- **unresolved lost submit** `{key}` (ledger seq 1, recorded 2000-01-01T00:10:00Z)", md2)
        self.assertIn("The link to fleet job klt-sim-staged was withdrawn at seq 4", md2)
        self.assertIn("an earlier lost submit is unresolved", md2)
        self.assertIn("(`amend-ledger`, at `abc0772`, by t)", md2)
        self.assertIn("an upload time names no submission. Observed then: pending. Launched after it:", md2)  # free text is closed as a sentence
        self.assertIn("4 event(s) when this record was last amended", md2)
        self.assertEqual("**Amended since these notes were written**" in md2, bool(rec.get("follow_on")))  # only beside notes
        gone = [ln for ln in md.splitlines() if ln not in set(md2.splitlines())]
        self.assertTrue(gone and all(job in ln or "event(s) when this record was written" in ln for ln in gone), gone)  # every other line keeps its bytes
        self.assertEqual(rb.render_md(got).splitlines().__len__(), len(md2.splitlines()))
        self.assertIn("nothing amended", amend())  # the citation is current again
        self.assertEqual(json.loads(jp.read_text()), got)
        # an event that changes what was launched cannot be amended in: only a new record can state it
        with mock.patch.object(rb, "BUILD", self.td):
            rb.ledger_append("r1", {"event": "launched", "tag": tag, "job": job, "fleet_job_id": "klt-sim-later", "submit_mode": "submit-only"})
        with self.assertRaises(SystemExit) as cm:
            amend()
        self.assertIn("only a new record can state", str(cm.exception))
        # and a ledger whose cited events were edited is not the ledger this record cites
        lines = ledger.read_text().splitlines()
        ledger.write_text("\n".join([lines[0].replace("no answer was recorded", "edited"), *lines[1:4]]) + "\n")
        with self.assertRaises(SystemExit) as cm:
            amend()
        self.assertIn("not a prefix", str(cm.exception))
        self.assertEqual((json.loads(jp.read_text()), mp.read_text()), (got, md2))

    def test_record_matches_every_job_against_its_predecessor_deck(self):
        reqs = rb.plan_requests(MAN)
        snap = self.here / "netlist-snapshots" / self.PRED
        snap.mkdir(parents=True, exist_ok=True)
        rows, reports, shas = [], {}, {}
        for r in reqs:
            deck = f"* request {r['tag']}\n" + rb.param_line(r) + "\n.save v(vdd)\n" + rb.DEFAULT_OPTIONS_LINE + "\n"
            shas[r["tag"]] = hashlib.sha256(deck.encode()).hexdigest()
            (snap / f"{r['tag']}.netlist.spice").write_text(deck)
            rows.append({"tag": r["tag"], "netlist_sha256_submitted": shas[r["tag"]], "netlist_sha256_reported": shas[r["tag"]]})
            for j in rb.plan_jobs(MAN, r):
                rep = json.loads(json.dumps(self.USABLE))
                rep["environment"]["netlist_sha256"] = shas[r["tag"]]  # the runner reports the deck it was given
                reports[j["job"]] = rep
        (self.here / "records").mkdir(exist_ok=True)
        (self.here / "records" / f"{self.PRED}.json").write_text(json.dumps({"record_id": self.PRED, "run_source": {"sha_full": "b" * 40}, "requests": rows}))
        run = self._run(["run", "--decks-from", self.PRED, "--run-id", "r1", "--allow-unprojected"], reports=reports)
        self.assertEqual(len(run.jobs), sum(len(rb.plan_jobs(MAN, r)) for r in reqs))
        for c in run.jobs:
            tag = c["dir"].relative_to(self.td / "r1").parts[0]
            self.assertEqual(c["netlist"], (snap / f"{tag}.netlist.spice").read_text())
        gi = {**self.GI, "sha": "f80a002"}  # its own record id: another test writes a record in the same second
        ns = mock.Mock(run_id="r1", variant=None, compare_source=None, notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False)
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "source_state", return_value=gi), self._stage(), \
                mock.patch.object(rb, "deck_drift", side_effect=lambda run_sha, grade_sha: [] if run_sha == gi["sha_full"] else None), _fake_store():
            self.assertEqual(rb.cmd_record(ns), 0)
        new = self._new_record()
        rec = json.loads(new.with_suffix(".json").read_text())
        ds = rec["deck_source"]
        self.assertTrue(ds["all_match"])
        self.assertEqual((ds["n_requests"], ds["n_requests_matched"], ds["n_jobs"], ds["n_jobs_matched"]), (21, 21, 108, 108))
        self.assertTrue(all(row["predecessor_sha256"] == shas[tag] for tag, row in ds["requests"].items()))
        md = new.with_suffix(".md").read_text()
        self.assertIn("byte-for-byte: 108 of 108 job(s) over 21 of 21 request(s)", md)
        self.assertIn("not determinable", md)  # deck_drift could not compare the commits: said so, not hidden

    def test_a_run_netlisted_from_this_tree_records_no_deck_source(self):
        run = self._run(["run", "--run-id", "r1", "--pilot", "--only", "control", "--submit-only"])
        self.assertEqual(run.head.call_count, 1)
        meta = json.loads((self.td / "r1" / "run.json").read_text())
        self.assertNotIn("deck_source", meta)  # a run netlisted from this tree keeps the run.json every earlier run carries
        self.assertNotIn("deck_source", rb.ledger_read("r1")[0])


class RefusedLaunchRetry(unittest.TestCase):
    """A ``--submit-only`` launch the fleet refused is submitted again by ``--retry-failed``.

    Under a saturated fleet klt 0.10 refuses for capacity with its error envelope on stderr and an EMPTY
    receipt.  The retry guard used to count every receipt without a report as a launch in flight, so the
    documented remedy for ``batch_no_capacity`` could never run.  A receipt that names no job id and
    carries no refusal envelope is of unknown standing and still holds the retry.
    """

    GI = JobSplit.GI
    HEAD = "* head\n.options method=gear trtol=50\n"
    ENVELOPE = json.dumps({"schema_version": 1, "error": {"command": "sim", "code": "batch_no_capacity", "message": "fleet full"}})

    def setUp(self):
        self.td = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.td, ignore_errors=True)
        patcher = mock.patch.object(rb, "HERE", self.td / "here")  # the ledger lives under HERE
        patcher.start()
        self.addCleanup(patcher.stop)
        self.refuse = True
        self.calls = []

    def _submit(self, d, netlist, request, msg, done, files=None, submit_only=False, before_launch=None, on_not_started=None, keep_answer_on_write_error=False):
        self.calls.append(done)
        d.mkdir(parents=True, exist_ok=True)
        rb.sim_common._archive_attempt(d)  # as submit_prepared does: an earlier attempt is archived, never overwritten
        (d / "netlist.spice").write_text(netlist)
        (d / "request.json").write_text(json.dumps(request, indent=2) + "\n")
        if before_launch:
            before_launch()  # as submit_prepared does once the inputs are on disk
        jid = "klt-sim-" + hashlib.sha1(done.encode()).hexdigest()[:12]
        if self.refuse:  # klt 0.10 after --wait-for-capacity runs out: nothing on stdout, the envelope on stderr
            (d / "klt.stderr").write_text(f"klt: batch job {jid} submitting to s3://bucket/jobs/{jid}\n" + self.ENVELOPE)
            (d / "job.json").write_text("")
            return {"exit": 1, "status": "NO-JSON", "job_id": None}
        (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": jid}))
        return {"exit": 0, "status": "submitted", "job_id": jid}

    def _main(self, argv):
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            for p in [mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "HERE", self.td / "here"),
                      mock.patch.object(rb, "source_state", return_value=self.GI), mock.patch.object(rb, "deck_drift", return_value=[]),
                      mock.patch.object(rb.evidence_store, "preflight_or_exit", return_value=None), mock.patch.object(rb.cr, "resolve_pdk"),
                      mock.patch.object(rb.cr, "load_pin"), mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD),
                      mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"),
                      mock.patch.object(rb.sim_common, "submit_prepared", side_effect=self._submit), contextlib.redirect_stdout(out)]:
                stack.enter_context(p)
            rb.main(argv)
        return out.getvalue()

    def test_a_refused_launch_is_not_in_flight_and_the_retry_submits_it_again(self):
        pilots = sorted(j["job"] for r in rb.plan_requests(MAN) for j in rb.plan_jobs(MAN, r) if j["pilot"])
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        self.assertEqual(sorted(self.calls), pilots)  # every launch waited out the fleet and was refused
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["refused"] * 3)
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [])  # nothing runs on the fleet for a refused launch
        self.assertIn("nothing to collect", self._main(["collect", "--run-id", "r1"]))
        self.refuse = False
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        self.assertEqual(sorted(self.calls[3:]), pilots)
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")], ["refused"] * 3 + ["launched"] * 3)
        for j in pilots:
            att = self.td / "r1" / j.split("__")[0] / j / "attempt1"
            self.assertEqual((att / "klt.stderr").read_text(), self.refusal_text(j))  # the refusal is kept as the earlier attempt
            self.assertEqual((att / "job.json").read_text(), "")
        self.assertEqual(sorted(rb.pending_launches("r1", self.td / "r1")), [f"{j.split('__')[0]}/{j}" for j in pilots])  # now they are in flight

    def refusal_text(self, job):
        jid = "klt-sim-" + hashlib.sha1(job.encode()).hexdigest()[:12]
        return f"klt: batch job {jid} submitting to s3://bucket/jobs/{jid}\n" + self.ENVELOPE

    def test_an_older_klt_refusal_on_stdout_is_refused_too(self):
        d = self.td / "control" / "control__tt_-40c"
        d.mkdir(parents=True)
        (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "error", "error": {"code": "batch_no_capacity", "message": "fleet full"}}))
        self.assertTrue(rb.refused_launch(d))
        (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": "klt-sim-1"}))
        self.assertFalse(rb.refused_launch(d))  # a launch in flight

    def test_a_receipt_of_unknown_standing_holds_the_retry(self):
        d = self.td / "control" / "control__tt_-40c"
        d.mkdir(parents=True)
        (d / "job.json").write_text("")  # klt died without a word: nobody can say whether the fleet took the job
        (d / "klt.stderr").write_text("")
        self.assertFalse(rb.refused_launch(d))
        (self.td / "r1").mkdir()
        (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted"}))  # no job id, no error
        self.assertFalse(rb.refused_launch(d))


def _lost_at(run_id: str, key: str) -> str:
    """The upload time of a job the lost submit staged: the moment the refusal that recorded the lost response was written (inside the attempt).

    That is the job's latest refusal that is NOT definitive -- the same attempt ``_bind`` names.  A later attempt's definitive refusal has its own
    time: taken instead, it is inside the lost attempt only while both were written within one second, and a test using it failed whenever the
    clock ticked between them."""
    refused = [e for e in rb.ledger_read(run_id) if e["event"] == "refused" and rb.ledger_key(e["tag"], e.get("job")) == key]
    lost = [e for e in refused if not rb.refusal_definitive(e.get("refusal") or {})]
    return (lost or refused)[-1]["at_utc"]


def _bind(run_id: str, key: str) -> dict:
    """What an operator's disposition carries to settle a lost submit: the ledger seq of that attempt and the record tying the fleet job to it."""
    seq = next(e["seq"] for e in reversed(rb.ledger_read(run_id)) if e["event"] == "refused" and rb.ledger_key(e["tag"], e.get("job")) == key
               and not rb.refusal_definitive(e.get("refusal") or {}))  # the lost attempt, not a later definitive refusal
    return {"attempt_seq": seq, "attempt_evidence": "the submitting client's log names this job id"}


class RetryAfterInterruption(unittest.TestCase):
    """Judge findings on #691 (third review): the retry of a Spot-interrupted job, driven through the CLI with a counting mock fleet."""

    GI, HEAD, ENVELOPE = RefusedLaunchRetry.GI, RefusedLaunchRetry.HEAD, RefusedLaunchRetry.ENVELOPE
    KEY = "control/control__tt_-40c"
    LOST = json.dumps({"schema_version": 1, "error": {"command": "sim", "code": "batch_submit_failed", "message": "lost the launch response"}})
    setUp = RefusedLaunchRetry.setUp
    _main = RefusedLaunchRetry._main

    def _submit(self, d, netlist, request, msg, done, files=None, submit_only=False, before_launch=None, on_not_started=None, keep_answer_on_write_error=False):
        """``self.mode``: ``ok`` launches (``klt-sim-retry-N``), ``cap`` is a definitive capacity refusal, ``lost`` a lost launch response."""
        d.mkdir(parents=True, exist_ok=True)
        rb.sim_common._archive_attempt(d)
        (d / "netlist.spice").write_text(netlist)
        (d / "request.json").write_text(json.dumps(request, indent=2) + "\n")
        if before_launch:
            before_launch()  # as submit_prepared does once the inputs are on disk
        self.calls.append(done)  # the fleet is reached only now: a failed marker write above stops the submit
        if self.mode == "ok":
            jid = f"klt-sim-retry-{len(self.calls)}" if self.calls_before_run else "klt-sim-" + hashlib.sha1(done.encode()).hexdigest()[:12]
            (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": jid}))
            return {"exit": 0, "status": "submitted", "job_id": jid}
        (d / "job.json").write_text("")
        (d / "klt.stderr").write_text(self.ENVELOPE if self.mode == "cap" else self.LOST)
        return {"exit": 1, "status": "NO-JSON", "job_id": None}

    calls_before_run = False

    def _main(self, argv):  # noqa: F811 -- the submit mock is this class's own
        out = io.StringIO()
        with contextlib.ExitStack() as stack:
            for p in [mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "HERE", self.td / "here"),
                      mock.patch.object(rb, "source_state", return_value=self.GI), mock.patch.object(rb, "deck_drift", return_value=[]),
                      mock.patch.object(rb.evidence_store, "preflight_or_exit", return_value=None), mock.patch.object(rb.cr, "resolve_pdk"),
                      mock.patch.object(rb.cr, "load_pin"), mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD),
                      mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"),
                      mock.patch.object(rb.sim_common, "submit_prepared", side_effect=self._submit), contextlib.redirect_stdout(out)]:
                stack.enter_context(p)
            self.last_rc = rb.main(argv)
        return out.getvalue()

    def _interrupted_pilot(self):
        """Launch the three pilots, collect two and Spot-interrupt the third (``KEY``); returns the interrupted fleet job id."""
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        self.calls_before_run = True  # every later launch is a retry
        run_dir = self.td / "r1"
        for e in rb.ledger_read("r1"):
            d = run_dir / e["tag"] / e["job"]
            lost = f"{e['tag']}/{e['job']}" == self.KEY
            rep = {"status": "error" if lost else "pass", "corners": [],
                   "environment": {"remote": {"job_id": e["fleet_job_id"], "state": "interrupted" if lost else "done"}}}
            (d / "report.json").write_text(json.dumps(rep))
            rb.ledger_append("r1", {"event": "collected", "tag": e["tag"], "job": e["job"], "fleet_job_id": e["fleet_job_id"],
                                    "state": rep["environment"]["remote"]["state"], "basis": rb.REPORT_BASIS})
        self.calls.clear()
        return next(e["fleet_job_id"] for e in rb.ledger_read("r1") if f"{e['tag']}/{e['job']}" == self.KEY and e["event"] == "launched")

    def _retry(self):
        return self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", "--pilot", "--submit-only", "--wait-for-capacity", "600"])

    def test_abandoning_the_original_job_leaves_a_lost_retry_pending(self):
        original = self._interrupted_pilot()
        self.mode = "lost"
        self._retry()
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": original, "reason": "interrupted original"})
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])  # the original's disposition says nothing about the lost retry
        shutil.rmtree(self.td / "r1")  # a fresh host: restore rebuilds from the ledger, then the documented retry
        self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
        self.mode = "ok"
        with self.assertRaises(SystemExit) as cm:
            self._retry()
        self.assertIn("not collected yet", str(cm.exception))
        self.assertEqual(len(self.calls), 1)  # no second submit
        # an abandonment of the lost retry's own fleet job (unknown to the ledger before) settles it
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-lost", "reason": "never launched", "launched_at": _lost_at("r1", "control/control__tt_-40c"), **_bind("r1", "control/control__tt_-40c")})
        self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["uncertain"])

    def test_an_interruption_the_corners_report_is_kept_in_the_ledger(self):
        """A report with every corner ``batch_job_interrupted`` and no top-level state: the ledger records the interruption itself, so a retry
        the fleet refuses (which archives that report) leaves the next retry free to submit the replacement."""
        self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        d.joinpath("report.json").write_text(json.dumps({"status": "error", "environment": {"remote": {"job_id": fid}},
                                                         "corners": [{"diagnostics": [{"code": "batch_job_interrupted"}]}]}))
        rb.ledger_collected("r1", {"tag": "control"}, {"job": "control__tt_-40c", "corners": []}, d, {"job_id": fid, "exit": 1, "status": "error"})
        s = rb.ledger_jobs("r1")[self.KEY]
        self.assertTrue(s["interrupted"])
        self.assertFalse(s["pending"])
        shutil.rmtree(self.td / "r1")  # a fresh host's restore rebuilds the receipt; the ledger still says it ended by reclamation
        self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
        self.assertNotIn(self.KEY, rb.pending_launches("r1", self.td / "r1"))

    def test_an_abandoned_job_with_a_receipt_is_history_everywhere(self):
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": fid, "reason": "never wanted"})
        run_dir = self.td / "r1"
        p = run_dir / "control" / "control__tt_-40c" / "job.json"
        self.assertTrue(rb.receipt_abandoned(p, rb.ledger_jobs("r1")[self.KEY]))
        self.assertNotIn(self.KEY, rb.pending_launches("r1", run_dir))
        self.assertIsNone(rb.ledger_jobs("r1")[self.KEY]["receipt_event"])
        shutil.rmtree(run_dir)  # a fresh host's restore does not recreate the abandoned receipt
        self.assertNotIn(self.KEY, [k for k, *_ in rb.restore_needed("r1", run_dir, MAN, "reltol2e-4-klu")])

    def test_a_definitive_refusal_after_an_interrupted_job_is_not_undone_by_restore(self):
        self._interrupted_pilot()
        self.mode = "cap"
        self._retry()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(rb.ledger_read("r1")[-1]["event"], "refused")
        for _ in range(2):  # restore leaves the later attempt's receipt in place, so the retry submits the pilot again, once
            plan = rb.restore_needed("r1", self.td / "r1", MAN, "reltol2e-4-klu")
            self.assertEqual([k for k, *_ in plan], [])
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [])
        self.mode = "ok"
        self._retry()
        self.assertEqual(len(self.calls), 2)  # one more submit, for the pilot
        self.assertEqual(rb.ledger_read("r1")[-1]["fleet_job_id"], "klt-sim-retry-2")

    def test_a_grade_of_the_interrupted_attempt_is_not_restored_over_its_replacement(self):
        original = self._interrupted_pilot()
        tag, job = "control", "control__tt_-40c"
        rb.ledger_append("r1", {"event": "graded", "tag": tag, "job": job, "fleet_job_id": original, "report_sha256": "x"})
        rb.ledger_append("r1", {"event": rb.STORE_EVENT, "tag": tag, "job": job, "fleet_job_id": original, "graded_seq": rb.ledger_read("r1")[-1]["seq"],
                                "store": {"id": "s", "manifest": "m", "manifest_sha256": "0", "prefix": "p/", "entries": {}}})
        rb.ledger_append("r1", {"event": "launched", "tag": tag, "job": job, "fleet_job_id": "klt-sim-retry", "submit_mode": "submit-only", "launched_at": "2999-01-01T00:00:00Z"})
        shutil.rmtree(self.td / "r1" / tag / job)  # the retry archived the report; nothing of the interrupted attempt is here
        with mock.patch.object(rb.evidence_store, "fetch_run", side_effect=AssertionError("must not fetch the earlier attempt's grade")):
            self.assertEqual(rb.restore_grades("r1", self.td / "r1", MAN, "reltol2e-4-klu"), [])

    def test_collect_attaches_when_the_report_is_an_earlier_attempts(self):
        original = self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": "klt-sim-retry"}))
        rb.ledger_append("r1", {"event": "launched", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-retry", "submit_mode": "submit-only",
                                "launched_at": "2999-01-01T00:00:00Z", "receipt": json.loads((d / "job.json").read_text())})
        attached = []

        def attach(dd, job_id, **kw):
            attached.append(job_id)
            (dd / "report.json").write_text(json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": job_id, "state": "done"}}}))
            return {"job_id": job_id, "exit": 0, "status": "pass"}
        with mock.patch.object(rb.sim_common, "attach_submitted", side_effect=attach), mock.patch.object(rb.sim_common, "job_status", return_value=None):
            self._main(["collect", "--run-id", "r1"])
        self.assertEqual(attached, ["klt-sim-retry"])  # the interrupted attempt's report did not stand in for the replacement
        self.assertNotEqual(original, "klt-sim-retry")

    def test_a_stale_host_does_not_resubmit_a_replacement_another_host_collected(self):
        original = self._interrupted_pilot()  # this host holds the interrupted attempt's receipt and report
        tag, job = "control", "control__tt_-40c"
        d = self.td / "r1" / tag / job
        # another host retried it and collected the replacement; only the shared ledger shows that here
        rb.ledger_append("r1", {"event": "launched", "tag": tag, "job": job, "fleet_job_id": "klt-sim-retry-1", "submit_mode": "submit-only",
                                "launched_at": "2999-01-01T00:00:00Z", "receipt": {"schema_version": 1, "status": "submitted", "job_id": "klt-sim-retry-1"}})
        rb.ledger_append("r1", {"event": "collected", "tag": tag, "job": job, "fleet_job_id": "klt-sim-retry-1", "state": "done", "basis": rb.REPORT_BASIS})
        self.mode = "ok"
        with self.assertRaises(SystemExit) as cm:
            self._retry()
        self.assertIn("not collected yet", str(cm.exception))  # reconciled to the replacement: collect it, never launch it again
        self.assertEqual(self.calls, [])  # zero new submissions
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], "klt-sim-retry-1")
        self.assertFalse((d / "report.json").exists())  # the interrupted attempt's report is archived, not read as the current launch's
        self.assertNotEqual(original, "klt-sim-retry-1")
        attached = []

        def attach(dd, job_id, **kw):
            attached.append(job_id)
            (dd / "report.json").write_text(json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": job_id, "state": "done"}}}))
            return {"job_id": job_id, "exit": 0, "status": "pass"}
        with mock.patch.object(rb.sim_common, "attach_submitted", side_effect=attach), mock.patch.object(rb.sim_common, "job_status", return_value=None):
            self._main(["collect", "--run-id", "r1"])
        self.assertEqual(attached, ["klt-sim-retry-1"])
        self.assertEqual(self.calls, [])

    def test_abandoning_an_older_matching_upload_does_not_settle_a_lost_retry(self):
        self._interrupted_pilot()
        self.mode = "lost"
        self._retry()
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        # an unrecorded fleet job of the same deck and corners, uploaded long before this attempt began: it cannot be the lost submit
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-older", "reason": "never launched",
                                "launched_at": "2000-01-01T00:00:00Z", **_bind("r1", "control/control__tt_-40c")})
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-undated", "reason": "never launched"})
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        shutil.rmtree(self.td / "r1")
        self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
        self.mode = "ok"
        with self.assertRaises(SystemExit) as cm:
            self._retry()
        self.assertIn("not collected yet", str(cm.exception))
        self.assertEqual(len(self.calls), 1)  # the submit count is unchanged
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-lost", "reason": "never launched",
                                "launched_at": _lost_at("r1", "control/control__tt_-40c"), **_bind("r1", "control/control__tt_-40c")})  # uploaded by this attempt: that settles it
        self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["uncertain"])

    def _settled_then_replaced(self):
        """A lost retry of ``KEY`` linked to a staged job that was abandoned (``klt-sim-lost``), then the replacement the settled ledger let
        through, collected.  Returns the lost attempt's ledger seq and the replacement's fleet job id."""
        self._interrupted_pilot()
        self.mode = "lost"
        self._retry()
        seq = _bind("r1", self.KEY)["attempt_seq"]
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-lost", "reason": "never launched",
                                "launched_at": _lost_at("r1", self.KEY), **_bind("r1", self.KEY)})
        self.mode = "ok"
        self._retry()
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        self.assertNotIn(fid, (None, "klt-sim-lost"))
        (self.td / "r1" / "control" / "control__tt_-40c" / "report.json").write_text(
            json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": fid, "state": "done"}}}))
        rb.ledger_append("r1", {"event": "collected", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": fid, "state": "done", "basis": rb.REPORT_BASIS})
        return seq, fid

    UNBIND = ["--fleet-job", "klt-sim-lost", "--reason", "the upload time and the inputs do not name the submission", "--observed", "pending, no instance"]

    def test_a_withdrawn_link_leaves_the_lost_submit_unresolved(self):
        """Judge finding on #772: a link recorded on inference (matching inputs, an upload inside the attempt's window) is withdrawn; the lost
        submit is unresolved again, the replacement launched meanwhile stays the job's launch, and nothing is launched a third time."""
        seq, fid = self._settled_then_replaced()
        self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        abandoned_seq = rb.ledger_jobs("r1")[self.KEY]["abandoned"]["klt-sim-lost"]["seq"]
        n = len(self.calls)
        out = self._main(["unbind", "--run-id", "r1", "--lost-attempt", str(seq), *self.UNBIND])
        self.assertIn("the attempt is unresolved", out)
        last = rb.ledger_read("r1")[-1]
        self.assertEqual((last["event"], last["attempt_seq"], last["fleet_job_id"], last["withdraws_seq"]), (rb.UNBOUND_EVENT, seq, "klt-sim-lost", [abandoned_seq]))
        s = rb.ledger_jobs("r1")[self.KEY]
        self.assertTrue(s["uncertain"])
        self.assertEqual([e["seq"] for e in s["unresolved_attempts"]], [seq])
        self.assertFalse(s["uncertain_since_launch"])  # the replacement was launched after the lost attempt: the directory and the grade are its own
        self.assertEqual((s["fleet_job_id"], s["pending"], sorted(s["abandoned"])), (fid, False, ["klt-sim-lost"]))  # no disposition was edited
        summary = rb.ledger_summary("r1")
        self.assertTrue(summary["jobs"][self.KEY]["uncertain"])
        (u,) = summary["unresolved_attempts"]
        self.assertEqual((u["attempt_seq"], [(w["fleet_job_id"], w["seq"], w["observed"]) for w in u["withdrawn_links"]], [l["fleet_job_id"] for l in u["later_launches"]]),
                         (seq, [("klt-sim-lost", last["seq"], "pending, no instance")], [fid]))
        with self.assertRaises(SystemExit) as cm:  # an unresolved lost submit holds the job: no third launch
            self._retry()
        self.assertIn("not collected yet", str(cm.exception))
        self.assertEqual(len(self.calls), n)
        events = len(rb.ledger_read("r1"))
        self.assertIn("already withdrawn", self._main(["unbind", "--run-id", "r1", "--lost-attempt", str(seq), *self.UNBIND]))
        self.assertEqual(len(rb.ledger_read("r1")), events)  # repeating a withdrawal appends nothing
        # a link given afterwards, with the record that ties the job to the attempt, is a new one and settles it
        rb.ledger_append("r1", {"event": "attempt_bound", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-lost",
                                "launched_at": _lost_at("r1", self.KEY), "attempt_seq": seq, "attempt_evidence": "the fleet's audit record names the submitting attempt"})
        self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        self.assertEqual(rb.ledger_summary("r1")["unresolved_attempts"], [])

    def test_unbind_refuses_what_the_ledger_does_not_link(self):
        seq, _fid = self._settled_then_replaced()
        events = len(rb.ledger_read("r1"))
        for argv, msg in ((["--lost-attempt", str(seq), "--fleet-job", "klt-sim-other", "--reason", "r"], "nothing to withdraw"),
                          (["--lost-attempt", "1", "--fleet-job", "klt-sim-lost", "--reason", "r"], "not a lost submit"),  # seq 1 is a launch
                          (["--lost-attempt", str(seq), "--fleet-job", "klt-sim-lost", "--reason", " "], "--reason is required")):
            with self.assertRaises(SystemExit) as cm:
                self._main(["unbind", "--run-id", "r1", *argv])
            self.assertIn(msg, str(cm.exception))
        self.assertEqual(len(rb.ledger_read("r1")), events)
        self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["uncertain"])

    def test_a_replacements_stored_grade_is_restored_beside_an_unresolved_earlier_submit(self):
        """The grade of the launch made AFTER an unresolved lost submit is that launch's own (its report names its fleet job), so a fresh host
        still gets it back; a lost submit recorded after the launch may own the directory and holds the restore, as before."""
        seq, fid = self._settled_then_replaced()
        tag, job = "control", "control__tt_-40c"
        manifest = self.td / "m.json"
        manifest.write_text("{}")
        rb.ledger_append("r1", {"event": "graded", "tag": tag, "job": job, "fleet_job_id": fid, "report_sha256": "x"})
        rb.ledger_append("r1", {"event": rb.STORE_EVENT, "tag": tag, "job": job, "fleet_job_id": fid, "graded_seq": rb.ledger_read("r1")[-1]["seq"],
                                "store": {"id": "s", "manifest": "m.json", "manifest_sha256": rb.sim_common.file_sha256(manifest), "prefix": "p/", "entries": {}}})
        self._main(["unbind", "--run-id", "r1", "--lost-attempt", str(seq), *self.UNBIND])
        shutil.rmtree(self.td / "r1" / tag / job)  # a host that never held the replacement's report

        class Fetched(Exception):
            pass
        with mock.patch.object(rb, "REPO_ROOT", self.td), mock.patch.object(rb.evidence_store, "fetch_run", side_effect=Fetched):
            with self.assertRaises(Fetched):  # reached the store: the unresolved earlier submit does not hold the replacement's grade back
                rb.restore_grades("r1", self.td / "r1", MAN, "reltol2e-4-klu")
        rb.ledger_append("r1", {"event": "refused", "tag": tag, "job": job, "fleet_job_id": None, "refusal": {"code": None, "message": "lost the launch response", "definitive": False}})
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain_since_launch"])
        with mock.patch.object(rb, "REPO_ROOT", self.td), mock.patch.object(rb.evidence_store, "fetch_run", side_effect=AssertionError("a later lost submit owns the directory")):
            self.assertEqual(rb.restore_grades("r1", self.td / "r1", MAN, "reltol2e-4-klu"), [])

    def _lost_retry(self):
        self._interrupted_pilot()
        self.mode = "lost"
        self._retry()
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        shutil.rmtree(self.td / "r1" / "control" / "no-such", ignore_errors=True)

    def _still_pending_then_no_resubmit(self):
        shutil.rmtree(self.td / "r1")  # a fresh host restores from the ledger; the lost attempt must still hold the retry
        self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
        self.assertIn(self.KEY, rb.pending_launches("r1", self.td / "r1"))
        self.mode = "ok"
        with self.assertRaises(SystemExit):
            self._retry()
        self.assertEqual(len(self.calls), 1)  # the submit count is unchanged

    def test_adopting_an_unrelated_upload_does_not_settle_a_lost_retry(self):
        self._lost_retry()
        r, pilot = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control"), None
        pilot = next(j for j in rb.plan_jobs(MAN, r) if j["job"] == "control__tt_-40c")
        ev = {"tag": "control", "job": "control__tt_-40c", "solver_variant": "reltol2e-4-klu"}
        # an adoption of a matching job uploaded on Dec 7, long before this attempt began
        rb.ledger_append("r1", {**ev, "event": "adopted", "fleet_job_id": "klt-sim-other", "launched_at": "2026-12-07T17:23:14Z", **_bind("r1", self.KEY), "receipt": {"job_id": "klt-sim-other"}})
        s = rb.ledger_jobs("r1")[self.KEY]
        self.assertTrue(s["uncertain"])  # the lost attempt is still pending beside the adopted job
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [self.KEY])
        # nor does one with no upload time, nor one uploaded after the lost submit returned
        rb.ledger_append("r1", {**ev, "event": "adopted", "fleet_job_id": "klt-sim-undated", "receipt": {"job_id": "klt-sim-undated"}})
        rb.ledger_append("r1", {**ev, "event": "adopted", "fleet_job_id": "klt-sim-after", "launched_at": "2999-01-01T00:00:00Z", **_bind("r1", self.KEY), "receipt": {"job_id": "klt-sim-after"}})
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        rb.ledger_append("r1", {**ev, "event": "adopted", "fleet_job_id": "klt-sim-lost", "launched_at": _lost_at("r1", self.KEY), **_bind("r1", self.KEY), "receipt": {"job_id": "klt-sim-lost"}})
        self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["uncertain"])  # the job this attempt staged settles it

    def test_abandoning_an_upload_staged_after_the_lost_submit_does_not_settle_it(self):
        self._lost_retry()
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-later", "reason": "never launched",
                                "launched_at": "2999-01-01T00:00:00Z", **_bind("r1", "control/control__tt_-40c")})
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        self._still_pending_then_no_resubmit()

    def test_the_submitting_host_resubmits_once_after_abandoning_the_staged_job(self):
        self._lost_retry()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        self.assertTrue((d / "job.json").is_file())  # the local empty receipt of the lost submit stays in place
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [self.KEY])
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-lost", "reason": "never launched",
                                "launched_at": _lost_at("r1", self.KEY), **_bind("r1", self.KEY)})
        self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [])  # reconciled: the receipt no longer holds the retry
        self.mode = "ok"
        self._retry()
        self.assertEqual(len(self.calls), 2)  # exactly one replacement submission
        self.assertEqual(rb.ledger_read("r1")[-1]["event"], "launched")


class RetryReservationAndRecovery(unittest.TestCase):
    """Judge findings on #691 (latest review): overlapping retries submit once, an abandonment-only ledger restores a frozen-deck run, and a
    capacity-refused retry keeps the interruption of a job recorded by an older ledger shape.  Uses ``RetryAfterInterruption``'s counting fleet."""

    GI, HEAD, ENVELOPE, LOST, KEY = (RetryAfterInterruption.GI, RetryAfterInterruption.HEAD, RetryAfterInterruption.ENVELOPE,
                                     RetryAfterInterruption.LOST, RetryAfterInterruption.KEY)
    calls_before_run = False
    setUp = RefusedLaunchRetry.setUp
    _submit = RetryAfterInterruption._submit
    _main = RetryAfterInterruption._main
    _retry = RetryAfterInterruption._retry
    _fleet_inputs = LaunchLedger._fleet_inputs
    VARIANT = "reltol2e-4-klu"

    def _launch_pilots(self):
        self.mode = "ok"
        self._main(["run", "--variant", self.VARIANT, "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        self.calls_before_run = True
        self.calls.clear()

    def _collect_others(self, interrupted_report=None):
        """Every pilot but ``KEY`` is collected with a usable report; ``KEY``'s report is ``interrupted_report`` (written as given) when not None."""
        for e in rb.ledger_read("r1"):
            if e["event"] != "launched":
                continue
            d = self.td / "r1" / e["tag"] / e["job"]
            if f"{e['tag']}/{e['job']}" == self.KEY:
                if interrupted_report is not None:
                    (d / "report.json").write_text(json.dumps(interrupted_report(e["fleet_job_id"])))
                continue
            (d / "report.json").write_text(json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": e["fleet_job_id"], "state": "done"}}}))
            rb.ledger_append("r1", {"event": "collected", "tag": e["tag"], "job": e["job"], "fleet_job_id": e["fleet_job_id"], "state": "done", "basis": rb.REPORT_BASIS})

    # -- 1. overlapping retries -------------------------------------------------------------------------------------------------------------

    def test_two_overlapping_retries_submit_the_job_once(self):
        self._launch_pilots()
        self._collect_others(lambda fid: {"status": "error", "corners": [], "environment": {"remote": {"job_id": fid, "state": "interrupted"}}})
        d = self.td / "r1" / "control" / "control__tt_-40c"
        self.mode = "cap"
        self._retry()  # the fleet turns the replacement away: nothing launched, the job awaits another retry
        self.assertEqual(len(self.calls), 1)
        self.mode = "ok"
        self.calls.clear()
        selected = threading.Barrier(2, timeout=30)
        seen = threading.local()
        processes = []
        real = rb.retry_decision

        def decision(*a, **kw):
            out = real(*a, **kw)
            me = threading.current_thread()
            if me in processes and not getattr(seen, "waited", False):  # each process has selected the job before either one launches
                seen.waited = True
                selected.wait()
            return out
        argv = ["run", "--variant", self.VARIANT, "--run-id", "r1", "--retry-failed", "--pilot", "--submit-only", "--wait-for-capacity", "600"]
        errors = []

        def process():
            try:
                rb.main(argv)
            except BaseException as err:  # noqa: BLE001 -- reported below
                errors.append(repr(err))
        with contextlib.ExitStack() as stack:
            for q in [mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "source_state", return_value=self.GI), mock.patch.object(rb, "deck_drift", return_value=[]),
                      mock.patch.object(rb.evidence_store, "preflight_or_exit", return_value=None), mock.patch.object(rb.cr, "resolve_pdk"), mock.patch.object(rb.cr, "load_pin"),
                      mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD), mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"),
                      mock.patch.object(rb.sim_common, "submit_prepared", side_effect=self._submit), mock.patch.object(rb, "retry_decision", side_effect=decision),
                      ]:
                stack.enter_context(q)
            threads = [threading.Thread(target=process) for _ in range(2)]
            processes.extend(threads)
            for t in threads:
                t.start()
            for t in threads:
                t.join(60)
        self.assertEqual(errors, [])
        self.assertEqual(len(self.calls), 1)  # one acceptance
        self.assertEqual(sum(1 for e in rb.ledger_read("r1") if e["event"] == "launched" and ledger_key_of(e) == self.KEY), 2)  # the original and ONE replacement
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], "klt-sim-retry-1")  # its receipt survives the second process
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [self.KEY])

    # -- review of #691: one finish per attempt, a marker-first eligibility read, a locked run.json ---------------------------------------

    def _marked(self, attempt):
        d = self.td / "r1" / "control" / "control__tt_-40c"
        rb.unrecorded_mark(d, "r1", {"tag": "control"}, {"job": "control__tt_-40c"}, "reltol2e-4-klu", 600,
                           {"job_id": "klt-sim-x", "exit": 0, "status": "ok"}, self.GI, True, None, rb._utc(), attempt)
        return d

    def test_an_attempt_is_finished_exactly_once_by_submitter_and_recovery(self):
        d = self._marked("att1")
        calls = []
        rec = lambda m: (calls.append(m["attempt_id"]), rb.ledger_append("r1", {"event": "launched", "tag": "control", "job": "control__tt_-40c",
                                                                               "fleet_job_id": "klt-sim-x", "attempt_id": m["attempt_id"]}))
        self.assertTrue(rb.finish_attempt("r1", self.td / "r1", d, self.KEY, rec))  # recovery got there first
        self.assertFalse(rb.finish_attempt("r1", self.td / "r1", d, self.KEY, rec))  # the resuming submitter finds the marker gone: no error, no event
        self.assertEqual(calls, ["att1"])
        self.assertEqual(sum(1 for e in rb.ledger_read("r1") if e.get("attempt_id") == "att1"), 1)

    def test_finish_skips_an_attempt_already_in_the_ledger(self):
        d = self._marked("att2")
        rb.ledger_append("r1", {"event": "launched", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-x", "attempt_id": "att2"})
        self.assertFalse(rb.finish_attempt("r1", self.td / "r1", d, self.KEY, lambda m: self.fail("recorded twice")))
        self.assertFalse((d / rb.UNRECORDED_NAME).exists())

    def test_a_short_ledger_append_is_completed_on_reopen_and_recorded_once(self):
        """A real partial append (the write stops after 73 bytes, storage then recovers): the committed lines stay byte-for-byte, the cut-off
        fragment is never an event, and the marker's attempt is recorded exactly once."""
        ev = {"event": "launched", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-x", "attempt_id": "attS"}
        rb.ledger_append("r1", {**ev, "fleet_job_id": "klt-sim-first", "attempt_id": "attPrev"})
        before = rb.ledger_path("r1").read_bytes()
        real_open = Path.open
        class Short:
            def __init__(self, fh): self.fh = fh
            def __enter__(self): return self
            def __exit__(self, *a): self.fh.close()
            def write(self, text):
                self.fh.write(text[:73]); self.fh.flush()
                raise OSError(errno.EFBIG, "File too large")
        def short_open(self, mode="r", *a, **k):
            fh = real_open(self, mode, *a, **k)
            return Short(fh) if mode == "a" else fh
        with mock.patch.object(Path, "open", short_open), self.assertRaises(OSError):
            rb.ledger_append("r1", ev)
        torn = rb.ledger_path("r1").read_bytes()
        self.assertEqual(len(torn), len(before) + 73)
        self.assertEqual([e["attempt_id"] for e in rb.ledger_read("r1")], ["attPrev"])  # reading survives the fragment
        d = self._marked("attS")
        self.assertTrue(rb.finish_attempt("r1", self.td / "r1", d, self.KEY, lambda m: rb.ledger_append("r1", ev)))
        self.assertTrue(rb.ledger_path("r1").read_bytes().startswith(before))  # committed events untouched
        self.assertEqual([e["attempt_id"] for e in rb.ledger_read("r1")], ["attPrev", "attS"])
        self.assertEqual([e["seq"] for e in rb.ledger_read("r1")], [1, 2])
        self.assertFalse((d / rb.UNRECORDED_NAME).exists())

    def test_a_delayed_submitter_leaves_the_next_attempts_marker_and_is_recorded_once(self):
        d = self._marked("attB")  # retry B's in-flight marker, written after A's refusal was recovered
        appended = []
        def rec(m):
            appended.append(1)
            rb.ledger_append("r1", {"event": "launched", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-x", "attempt_id": "attA"})
        self.assertTrue(rb.finish_attempt("r1", self.td / "r1", d, self.KEY, rec, attempt_id="attA"))
        self.assertFalse(rb.finish_attempt("r1", self.td / "r1", d, self.KEY, rec, attempt_id="attA"))  # a replay appends nothing
        self.assertEqual(len(appended), 1)
        self.assertEqual(json.loads((d / rb.UNRECORDED_NAME).read_text())["attempt_id"], "attB")  # B's marker is intact

    def test_a_delayed_recovery_never_records_a_later_attempts_marker_as_refused(self):
        run_dir = self.td / "r1"
        d = run_dir / "control" / "control__tt_-40c"
        rb.unrecorded_mark(d, "r1", {"tag": "control"}, {"job": "control__tt_-40c"}, "reltol2e-4-klu", 600, None, self.GI, True, None, rb._utc(), "attA")
        def b_starts(*_a):  # recovery judged A dead; before it takes the finish lock, A is finished and B starts the same pilot
            rb.unrecorded_mark(d, "r1", {"tag": "control"}, {"job": "control__tt_-40c"}, "reltol2e-4-klu", 600, None, self.GI, True, None, rb._utc(), "attB")
            return False
        with mock.patch.object(rb, "_mark_live", side_effect=b_starts):
            rb.reconcile_unrecorded("r1", run_dir)
        self.assertEqual(json.loads((d / rb.UNRECORDED_NAME).read_text())["attempt_id"], "attB")  # B's marker is intact
        self.assertFalse([e for e in rb.ledger_read("r1") if e.get("attempt_id") == "attB"])  # nothing was recorded for B

    def test_an_explicit_restore_recovers_a_first_launch_whose_ledger_write_failed(self):
        run_dir = self.td / "r1"
        self.assertFalse(rb.ledger_read("r1"))
        d = run_dir / "control" / "control__tt_-40c"
        rb.unrecorded_mark(d, "r1", {"tag": "control"}, {"job": "control__tt_-40c"}, "reltol2e-4-klu", 600,
                           {"job_id": "klt-sim-x", "exit": 0, "status": "ok"}, self.GI, True, None, rb._utc(), "attA")
        args = argparse.Namespace(run_id="r1", variant="reltol2e-4-klu")
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "restore_run", side_effect=lambda *a, **k: (rb.reconcile_unrecorded("r1", run_dir), {"events": 1, "created": [], "grades": [], "projections": []})[1]), \
                mock.patch.object(rb.sim_common, "klt_version", return_value="klt test"):  # reconcile_unrecorded builds the ledger row with `klt --version`; no klt on the self-checks runner (OSError is swallowed -> empty ledger)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rb.cmd_restore(args), 0)
        self.assertEqual([e["attempt_id"] for e in rb.ledger_read("r1")], ["attA"])
        self.assertFalse((d / rb.UNRECORDED_NAME).exists())

    def test_the_answer_rewrite_never_overwrites_or_recreates_another_attempts_marker(self):
        d = self._marked("attB")
        before = (d / rb.UNRECORDED_NAME).read_text()
        rb.answer_mark(self.td / "r1", d, self.KEY, "attA", lambda: self.fail("overwrote B's marker"))
        self.assertEqual((d / rb.UNRECORDED_NAME).read_text(), before)
        (d / rb.UNRECORDED_NAME).unlink()
        rb.answer_mark(self.td / "r1", d, self.KEY, "attA", lambda: self.fail("recreated a finished marker"))
        self.assertFalse((d / rb.UNRECORDED_NAME).exists())
        d = self._marked("attA")
        hit = []
        rb.answer_mark(self.td / "r1", d, self.KEY, "attA", lambda: hit.append(1))
        self.assertEqual(hit, [1])

    def test_concurrent_run_json_updates_keep_every_entry(self):
        import threading
        run_dir = self.td / "r1"
        (run_dir).mkdir(parents=True, exist_ok=True)
        rb.write_run_json(run_dir, {"run_id": "r1"})
        ts = [threading.Thread(target=rb.update_run_json, args=(run_dir, lambda m, i=i: m.setdefault("retries", []).append({"n": i}))) for i in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sorted(r["n"] for r in json.loads((run_dir / "run.json").read_text())["retries"]), list(range(8)))

    # -- 2. abandonment-only ledger of a frozen-deck run ----------------------------------------------------------------------------------

    def test_an_abandonment_only_ledger_restores_a_frozen_deck_run(self):
        pred = "20261010-222529-41bde9f"
        frozen = {"kind": "frozen", "record": pred}
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        j = next(x for x in rb.plan_jobs(MAN, r) if x["job"] == "control__tt_-40c")
        inputs = self.td / "inputs"
        fid = "klt-sim-staged"
        (inputs / fid).mkdir(parents=True)
        (inputs / fid / "netlist.cir").write_text(rb.build_netlist(self.HEAD, r, MAN, "default"))
        rq = rb.build_job_request(j, r, MAN, "batch", 0, rb.waveform_cap_of(MAN, "default"))
        rq.pop("batch")
        rq.update(netlist="netlist.cir", backend="local-parallel")
        (inputs / fid / "request.json").write_text(json.dumps(rq))
        sha = subprocess.run(["git", "-C", str(rb.REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        live = mock.patch.object(rb, "deck_of", side_effect=lambda source, head, req, man, vk: rb.build_netlist(self.HEAD, req, man, vk))
        self.mode = "ok"
        with live:
            self._main(["adopt", "--run-id", "r1", "--variant", "default", "--decks-from", pred, "--job-inputs", str(inputs), "--source-sha", sha, "--abandon", fid])
            [ev] = rb.ledger_read("r1")
            self.assertEqual((ev["event"], ev["deck_source"]), ("abandoned", frozen))
            self.assertEqual(json.loads((self.td / "r1" / "run.json").read_text())["deck_source"], frozen)  # adoption rebuilds run.json from it
            shutil.rmtree(self.td / "r1")  # a host with no local run directory
            self._main(["restore", "--run-id", "r1", "--variant", "default"])
            meta = json.loads((self.td / "r1" / "run.json").read_text())
            self.assertEqual((meta["solver_variant"], meta["deck_source"]), ("default", frozen))
            with self.assertRaises(SystemExit) as cm:  # and so does its variant
                rb.refuse_ledger_variant_mismatch("r1", self.VARIANT, "restore it")
            self.assertIn("default", str(cm.exception))
            self._main(["run", "--variant", "default", "--decks-from", pred, "--run-id", "r1", "--retry-failed", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        self.assertEqual(self.calls.count("control__tt_-40c"), 1)  # one replacement, under the original run id
        self.assertEqual([e["run_id"] for e in rb.ledger_read("r1")], ["r1"] * len(rb.ledger_read("r1")))

    # -- 3. an interruption an older ledger shape did not keep ----------------------------------------------------------------------------

    def _older_shape(self, shape):
        self._launch_pilots()
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        d = self.td / "r1" / "control" / "control__tt_-40c"
        corners = [{"diagnostics": [{"code": "batch_job_interrupted"}]}]  # every corner says so; no top-level state
        if shape == "collected-without-state":
            self._collect_others(lambda f: {"status": "error", "corners": corners, "environment": {"remote": {"job_id": f}}})
            rb.ledger_append("r1", {"event": "collected", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": fid, "state": None, "basis": rb.REPORT_BASIS})
        else:  # a blocking launch event written before its collect state read the corners
            self._collect_others()
            (d / "job.json").unlink()
            fid = "klt-sim-blocking"
            rb.ledger_append("r1", {"event": "launched", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": fid, "submit_mode": "blocking",
                                    "launched_at": "2999-01-01T00:00:00Z", "receipt": None, "solver_variant": self.VARIANT,
                                    "collect": {"state": None, "report_status": "error"}})
            (d / "report.json").write_text(json.dumps({"status": "error", "corners": corners, "environment": {"remote": {"job_id": fid}}}))
        self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["interrupted"])
        return fid

    def test_a_capacity_refusal_keeps_the_interruption_of_an_older_event_shape(self):
        for shape in ("collected-without-state", "blocking-launch"):
            for submit_only in (True, False):
                with self.subTest(shape=shape, submit_only=submit_only):
                    shutil.rmtree(self.td / "r1", ignore_errors=True)
                    shutil.rmtree(self.td / "here", ignore_errors=True)
                    self.calls.clear()
                    self.calls_before_run = False
                    fid = self._older_shape(shape)
                    tail = ["--submit-only"] if submit_only else []
                    argv = ["run", "--variant", self.VARIANT, "--run-id", "r1", "--retry-failed", "--pilot", *tail, "--wait-for-capacity", "600"]
                    self.mode = "cap"
                    self._main(argv)  # the retry archives the report, the fleet refuses the replacement
                    self.assertEqual(len(self.calls), 1)
                    s = rb.ledger_jobs("r1")[self.KEY]
                    self.assertEqual((s["interrupted"] or {}).get("fleet_job_id"), fid)  # recorded before the report was archived
                    self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [])
                    self.mode = "ok"
                    self._main(argv)
                    self.assertEqual(len(self.calls), 2)  # exactly one replacement
                    self.assertEqual(rb.ledger_read("r1")[-1]["event"], "launched")


def ledger_key_of(e):
    return rb.ledger_key(e["tag"], e.get("job"))


class LostAttemptDisposition(RetryAfterInterruption):
    """Judge findings on #691 (fourth review): a lost submit is settled only by evidence tied to that attempt, and a submit whose ledger write
    failed keeps holding its job.  Inherits the counting mock fleet; the inherited tests run again beside these."""

    _fleet_inputs = LaunchLedger._fleet_inputs

    def setUp(self):
        super().setUp()
        # recovery records a submit outside ``_main`` (``ledger_launch`` reads the client version); a runner without klt on PATH would
        # raise FileNotFoundError there, which reconcile treats as a failed ledger write and leaves the attempt unrecorded
        patcher = mock.patch.object(rb.sim_common, "klt_version", return_value="klt test")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _staged(self, **kw):
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        j = next(x for x in rb.plan_jobs(MAN, r) if x["job"] == "control__tt_-40c")
        inputs, index = self._fleet_inputs(self.td / "staged", [(r, j)], **kw)
        old = next(iter(index))  # the helper names it after the job, which is the id the mock fleet gave the ORIGINAL launch: stage it under its own
        fid = "klt-sim-staged"
        (inputs / old).rename(inputs / fid)
        index = {fid: {**index[old], "uploaded_at": _lost_at("r1", self.KEY)}}  # inside the lost attempt's window
        (inputs / "index.json").write_text(json.dumps(index))
        return inputs, fid

    def _adopt(self, inputs, *extra):
        sha = subprocess.run(["git", "-C", str(rb.REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        return RetryAfterInterruption._main(self, ["adopt", "--run-id", "r1", "--variant", "reltol2e-4-klu", "--job-inputs", str(inputs), "--source-sha", sha, *extra])

    def test_an_in_window_upload_without_the_attempts_own_evidence_does_not_settle_it(self):
        self._lost_retry()
        inputs, fid = self._staged()
        self._adopt(inputs, "--abandon", fid)  # right deck, right request, uploaded inside the window -- but nothing ties it to this attempt
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [self.KEY])

    def test_a_disposition_bound_to_the_attempt_settles_it_and_needs_its_evidence(self):
        self._lost_retry()
        inputs, fid = self._staged()
        seq = next(e["seq"] for e in rb.ledger_read("r1") if e["event"] == "refused" and e["tag"] == "control")
        with self.assertRaises(SystemExit) as cm:
            self._adopt(inputs, "--abandon", fid, "--lost-attempt", str(seq))
        self.assertIn("--attempt-evidence", str(cm.exception))
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        with self.assertRaises(SystemExit) as cm:
            self._adopt(inputs, "--abandon", fid, "--lost-attempt", "1", "--attempt-evidence", "log")
        self.assertIn("is not an unresolved lost submit", str(cm.exception))
        self._adopt(inputs, "--abandon", fid, "--lost-attempt", str(seq), "--attempt-evidence", "client log names it")
        self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["uncertain"])

    def test_another_runs_fleet_job_is_neither_adopted_nor_abandoned(self):
        self._lost_retry()
        inputs, fid = self._staged()
        rb.ledger_append("r2", {"event": "launched", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": fid, "submit_mode": "submit-only"})
        seq = next(e["seq"] for e in rb.ledger_read("r1") if e["event"] == "refused" and e["tag"] == "control")
        for extra in (["--abandon", fid, "--lost-attempt", str(seq), "--attempt-evidence", "x"], ["--lost-attempt", str(seq), "--attempt-evidence", "x"]):
            with self.subTest(extra=extra), self.assertRaises(SystemExit) as cm:
                self._adopt(inputs, *extra)
            self.assertIn("run r2's launch ledger", str(cm.exception))
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [self.KEY])  # the next retry still cannot submit it again

    def test_an_abandonment_validates_the_uploaded_request_first(self):
        self._lost_retry()
        inputs, fid = self._staged(timeout_s=7201)  # one second off the request this run would have sent
        seq = next(e["seq"] for e in rb.ledger_read("r1") if e["event"] == "refused" and e["tag"] == "control")
        with self.assertRaises(SystemExit) as cm:
            self._adopt(inputs, "--abandon", fid, "--lost-attempt", str(seq), "--attempt-evidence", "x")
        self.assertIn("differs from the regenerated one", str(cm.exception))
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        self.assertEqual([e["event"] for e in rb.ledger_read("r1")].count("abandoned"), 0)

    def _failing_ledger(self):
        """Every ledger write fails once the submit has answered (a full disk after klt wrote its receipt)."""
        real = rb.ledger_append
        self.write_ok = False

        def append(run_id, event):
            if not self.write_ok and event.get("event") in ("launched", "refused"):
                raise OSError(28, "No space left on device")
            return real(run_id, event)
        return mock.patch.object(rb, "ledger_append", side_effect=append)

    def test_a_lost_response_whose_ledger_write_failed_still_holds_the_retry(self):
        self._interrupted_pilot()
        self.mode = "cap"
        self._retry()  # a definitive refusal, recorded
        self.mode = "lost"
        with self._failing_ledger():
            self._retry()
        self.assertEqual(len(self.calls), 2)
        run_dir = self.td / "r1"
        self.assertEqual(rb.ledger_read("r1")[-1]["event"], "refused")  # the ledger still ends at the definitive refusal
        with self._failing_ledger():  # the ledger is still unwritable on the next attempt
            self.assertEqual(rb.pending_launches("r1", run_dir), [self.KEY])
            self.mode = "ok"
            with self.assertRaises(SystemExit) as cm:
                self._retry()
            self.assertIn("not collected yet", str(cm.exception))
        self.assertEqual(len(self.calls), 2)  # no third submit
        self.write_ok = True  # the ledger recovers: the lost attempt is recorded as the uncertain refusal it was
        self.assertEqual(rb.pending_launches("r1", run_dir), [self.KEY])
        tail = [{k: e.get(k) for k in ("seq", "event", "submit_mode", "refusal")} for e in rb.ledger_read("r1")[-3:]]
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"], f"ledger tail after recovery: {tail}")
        self.assertFalse((run_dir / "control" / "control__tt_-40c" / rb.UNRECORDED_NAME).exists())

    def test_a_failed_write_of_the_pending_attempt_stops_the_submit(self):
        self._interrupted_pilot()
        self.mode = "lost"
        with mock.patch.object(rb, "unrecorded_mark", side_effect=OSError(28, "No space left on device")):
            self._retry()
        self.assertEqual(len(self.calls), 0)  # nothing reached the fleet: the attempt could not be recorded first
        self.mode = "ok"
        self._retry()
        self.assertEqual(len(self.calls), 1)

    # -- the real ``submit_prepared`` with only the ``klt`` subprocess faked: what a lost response and a full disk look like to the driver --
    def _real_submit(self, klt):
        """Route the driver's submits through the real ``submit_prepared``; ``klt(cmd)`` answers each ``klt sim`` call (and counts the fleet's).

        ``into_receipt`` writes each answer's stderr into the receipt the submit opens for klt, so an envelope these stand-ins put on
        stderr (a capacity refusal) is read where the driver looks for it."""
        real = rb.sim_common.submit_prepared
        self._submit = lambda *a, **k: real(*a, **k)
        return mock.patch.object(rb.sim_common.subprocess, "run", side_effect=into_receipt(lambda cmd, **kw: klt(cmd)))

    def _blocking_run(self, extra=()):
        return self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--wait-for-capacity", "600", *extra])

    def _lost_blocking_response(self, answer):
        """A blocking pilot run whose every submit is accepted by the fleet and answered by ``answer`` (an exception to raise, or stdout, stderr)."""
        accepted = []

        def klt(cmd):
            accepted.append(cmd)  # the fleet took the job whatever klt then says
            if isinstance(answer, BaseException):
                raise answer
            return subprocess.CompletedProcess(cmd, 1, answer[0], answer[1])
        with self._real_submit(klt):
            self._blocking_run()
            self.assertEqual(len(accepted), 3)
            jobs = rb.ledger_jobs("r1")
            self.assertEqual(sorted(k for k, j in jobs.items() if j["uncertain"]), sorted(jobs), "every accepted-then-lost blocking attempt stays uncertain")
            with self.assertRaises(SystemExit):
                self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", "--pilot", "--wait-for-capacity", "600"])
            self.assertEqual(len(accepted), 3, "the retry submitted a job the fleet already holds")

    def test_a_blocking_submit_that_timed_out_after_acceptance_is_not_submitted_again(self):
        self._lost_blocking_response(subprocess.TimeoutExpired(["klt"], 4 * 3600))

    def test_a_blocking_submit_answered_by_a_generic_failure_after_acceptance_is_not_submitted_again(self):
        self._lost_blocking_response(("", self.LOST))

    def test_a_blocking_capacity_refusal_is_definitive_and_the_retry_submits_again(self):
        calls = []

        def klt(cmd):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 1, "", self.ENVELOPE)
        with self._real_submit(klt):
            self._blocking_run()
            self.assertEqual(len(calls), 3)
            self.assertFalse(any(j["uncertain"] for j in rb.ledger_jobs("r1").values()))
            self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", "--pilot", "--wait-for-capacity", "600"])
            self.assertEqual(len(calls), 6)

    def test_a_local_preparation_failure_leaves_no_attempt_and_the_original_run_submits_once(self):
        fleet, full = [], [True]

        def klt(cmd):
            fleet.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"schema_version": 1, "status": "submitted", "job_id": f"klt-sim-real-{len(fleet)}"}), "")
        write_text = Path.write_text

        def flaky(self_, text, *a, **k):
            if full[0] and self_.name in ("request.json", "request.json.tmp"):  # the request is written atomically, via its .tmp
                raise OSError(28, "No space left on device")
            return write_text(self_, text, *a, **k)
        argv = ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"]
        with self._real_submit(klt), mock.patch.object(Path, "write_text", flaky):
            self._main(argv)
            self.assertEqual(fleet, [], "nothing may reach the fleet while the request cannot be written")
            self.assertEqual(rb.ledger_read("r1"), [], "a proven pre-submit failure records no attempt")
            self.assertEqual(list((self.td / "r1").glob(f"*/*/{rb.UNRECORDED_NAME}")), [])
            full[0] = False  # storage recovers
            self._main(argv[:5] + ["--retry-failed"] + argv[5:])
        self.assertEqual(len(fleet), 3)
        self.assertEqual(sorted(e["event"] for e in rb.ledger_read("r1")), ["launched"] * 3)
        self.assertEqual(sorted(len(j["launches"]) for j in rb.ledger_jobs("r1").values()), [1, 1, 1])

    # -- Judge findings on #691 (sixth review): a lost BLOCKING response is recovered through adoption, collection and retry on its own host --
    def _recover_a_lost_blocking_response(self, answer):
        """Three blocking pilots against a fleet that accepts every one; ``control__tt_-40c`` loses its response to ``answer`` (an exception to
        raise, or ``(stdout, stderr)``) and the other two are answered with their reports.  Returns ``(accepted, attached, fid, inputs, d)``
        with the run still lost: nothing adopted yet."""
        real_run, accepted, attached = subprocess.run, [], []

        def klt(cmd, **kw):
            if cmd[0] != "klt":
                return real_run(cmd, **kw)
            if "--job-status" in cmd:
                return subprocess.CompletedProcess(cmd, 1, "", "")
            if "--attach" in cmd:
                jid = cmd[cmd.index("--attach") + 1]
                attached.append(jid)
                return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": jid, "state": "done"}}}), "")
            accepted.append(cmd)  # the fleet took the job whatever klt then says
            if "control__tt_-40c" in cmd[2]:
                if isinstance(answer, BaseException):
                    raise answer
                return subprocess.CompletedProcess(cmd, 1, answer[0], answer[1])
            jid = f"klt-sim-blocking-{len(accepted)}"
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": jid, "state": "done"}}}), "")
        self._klt = klt
        with self._real_submit(klt):
            self._blocking_run()
        self.assertEqual(len(accepted), 3)
        rb.reconcile_unrecorded("r1", self.td / "r1")  # a response that never came leaves its marker; the ledger learns of it here
        self.assertEqual([k for k, j in rb.ledger_jobs("r1").items() if j["uncertain"]], [self.KEY])
        inputs, fid = self._staged()
        return accepted, attached, fid, inputs, self.td / "r1" / "control" / "control__tt_-40c"

    def _adopted_then_collected_then_retried(self, answer):
        accepted, attached, fid, inputs, d = self._recover_a_lost_blocking_response(answer)
        self.assertEqual(sorted(p.name for p in d.glob("attempt*")), [])
        self._adopt(inputs, "--lost-attempt", str(_bind("r1", self.KEY)["attempt_seq"]), "--attempt-evidence", "the submitting client's log names this job id")
        job = rb.ledger_jobs("r1")[self.KEY]
        self.assertEqual((job["uncertain"], job["pending"], job["fleet_job_id"]), (False, True, fid))
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], fid, "the adopted job's receipt is installed")
        self.assertFalse((d / "report.json").exists(), "the failed answer no longer stands in for the adopted job's report")
        if isinstance(answer, tuple):  # the failed blocking answer is kept as the attempt it was
            kept = [p for p in d.glob("attempt*/report.json")]
            self.assertEqual(len(kept), 1)
            self.assertEqual(kept[0].read_text(), answer[0])
            self.assertEqual(list(d.glob("attempt*/klt.stderr"))[0].read_text(), answer[1])
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [self.KEY])
        with self._real_submit(self._klt):
            self._main(["collect", "--run-id", "r1"])  # the run was launched blocking: eligibility is the receipt, not the run's mode
            self.assertEqual(attached, [fid])
            self.assertTrue(rb.report_of_job(d / "report.json", fid))
            self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [])
            self.assertEqual(sum(1 for e in rb.ledger_read("r1") if e["event"] == "collected" and e["fleet_job_id"] == fid), 1)
            self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", "--pilot", "--wait-for-capacity", "600"])
        self.assertEqual(len(accepted), 3, "recovery and the retry submitted nothing: one fleet submission per pilot")

    def test_a_lost_blocking_response_answered_by_a_failure_is_adopted_collected_and_not_retried(self):
        self._adopted_then_collected_then_retried(("", self.LOST))

    def test_a_lost_blocking_response_that_timed_out_is_adopted_collected_and_not_retried(self):
        self._adopted_then_collected_then_retried(subprocess.TimeoutExpired(["klt"], 4 * 3600))

    def test_a_restore_on_the_original_host_replaces_the_failed_blocking_report_with_the_adopted_receipt(self):
        accepted, attached, fid, inputs, d = self._recover_a_lost_blocking_response(("", self.LOST))
        failed = (d / "report.json").read_text()
        self.assertTrue((d / "report.json").is_file())
        # another host adopted the job and the ledger came back here: this directory still holds the lost attempt's own answer
        rb.ledger_append("r1", {"event": "adopted", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": fid, "solver_variant": "reltol2e-4-klu",
                                "source": self.GI, "launched_at": _lost_at("r1", self.KEY), "capacity_wait_s": 600,
                                "receipt": {"schema_version": 1, "status": "submitted", "job_id": fid}, **_bind("r1", self.KEY)})
        self.assertEqual([k for k, *_ in rb.restore_needed("r1", self.td / "r1", MAN, "reltol2e-4-klu")], [self.KEY])
        self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], fid)
        self.assertFalse((d / "report.json").exists())
        self.assertEqual([p.read_text() for p in d.glob("attempt*/report.json")], [failed])
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [self.KEY])
        self.assertEqual([k for k, *_ in rb.restore_needed("r1", self.td / "r1", MAN, "reltol2e-4-klu")], [], "restoring twice changes nothing")

    # -- review of add3640a, item 2: local evidence that already is the adopted job is reconciled with the ledger, once --
    def test_an_adoption_finishes_when_the_matching_report_already_exists_and_is_idempotent(self):
        accepted, attached, fid, inputs, d = self._recover_a_lost_blocking_response(("", self.LOST))
        (d / "report.json").write_text(json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": fid, "state": "done"}}}))
        args = ("--lost-attempt", str(_bind("r1", self.KEY)["attempt_seq"]), "--attempt-evidence", "log")
        self._adopt(inputs, *args)
        job = rb.ledger_jobs("r1")[self.KEY]
        self.assertEqual((job["fleet_job_id"], job["uncertain"]), (fid, False), "the report's job is now the ledger's current launch")
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], fid, "an attachable receipt exists")
        self._adopt(inputs, *args)
        self.assertEqual(sum(1 for e in rb.ledger_read("r1") if e["event"] == "adopted"), 1, "a repeated adoption records nothing twice")

    def test_an_adoption_whose_ledger_append_failed_finishes_on_the_identical_rerun(self):
        accepted, attached, fid, inputs, d = self._recover_a_lost_blocking_response(("", self.LOST))
        args = ("--lost-attempt", str(_bind("r1", self.KEY)["attempt_seq"]), "--attempt-evidence", "log")
        with mock.patch.object(rb, "ledger_append", side_effect=OSError(28, "No space left on device")), self.assertRaises(OSError):
            self._adopt(inputs, *args)
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], fid, "the receipt was written before the ledger failed")
        self.assertIsNone(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"])
        self._adopt(inputs, *args)
        job = rb.ledger_jobs("r1")[self.KEY]
        self.assertEqual((job["fleet_job_id"], job["uncertain"], job["pending"]), (fid, False, True))
        self._adopt(inputs, *args)
        self.assertEqual(sum(1 for e in rb.ledger_read("r1") if e["event"] == "adopted"), 1)

    def test_a_blocking_answer_that_named_the_job_but_had_no_corners_is_restored_with_a_receipt(self):
        accepted, attached, fid, inputs, d = self._recover_a_lost_blocking_response(("", self.LOST))
        (d / "job.json").unlink(missing_ok=True)
        self._adopt(inputs, "--lost-attempt", str(_bind("r1", self.KEY)["attempt_seq"]), "--attempt-evidence", "log")
        (d / "job.json").unlink()
        (d / "report.json").write_text(json.dumps({"status": "submitted", "environment": {"remote": {"job_id": fid}}}))
        plan = rb.restore_needed("r1", self.td / "r1", MAN, "reltol2e-4-klu")
        self.assertEqual([k for k, *_ in plan], [self.KEY], "a pending job with no receipt and no usable report is restored (restore_apply archives the answer and writes the ledger's receipt)")

    # -- review of add3640a, item 3: an interrupted blocking launch is collected on its own word --
    def test_a_blocking_launch_that_reports_interrupted_is_not_pending_and_the_replacement_is_adopted(self):
        n = []

        def klt(cmd):
            if "--job-status" in cmd:
                return subprocess.CompletedProcess(cmd, 1, "", "")
            n.append(cmd)
            jid = f"klt-sim-orig-{len(n)}"
            state = "interrupted" if "control__tt_-40c" in cmd[2] else "done"
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": jid, "state": state}}}), "")
        with self._real_submit(klt):
            self._blocking_run()
        job = rb.ledger_jobs("r1")[self.KEY]
        self.assertEqual((job["pending"], (job["interrupted"] or {}).get("basis")), (False, rb.REPORT_BASIS))
        with self._real_submit(lambda cmd: subprocess.CompletedProcess(cmd, 1, "", json.dumps(
                {"schema_version": 1, "error": {"command": "sim", "code": "batch_submit_failed", "message": "lost the launch response"}}))):
            self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", "--pilot", "--wait-for-capacity", "600"])
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"], "the retry's own lost response is the attempt to settle")
        rb.reconcile_unrecorded("r1", self.td / "r1")
        inputs, fid = self._staged()
        self._adopt(inputs, "--lost-attempt", str(_bind("r1", self.KEY)["attempt_seq"]), "--attempt-evidence", "log")
        self.assertEqual(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"], fid, "the replacement was not refused beside the interrupted original")

    def test_a_blocking_original_stays_collected_once_a_later_replacement_is_current(self):
        """Review of 468cc704 (2): the disposition is derived per fleet ID, so the original blocking launch answered ``interrupted`` is not
        outstanding again once the first replacement is current; a third job is adopted beside both."""
        n = []

        def klt(cmd):
            if "--job-status" in cmd:
                return subprocess.CompletedProcess(cmd, 1, "", "")
            n.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": "pass", "corners": [], "environment": {"remote": {
                "job_id": f"klt-sim-orig-{len(n)}", "state": "interrupted" if "control__tt_-40c" in cmd[2] else "done"}}}), "")
        with self._real_submit(klt):
            self._blocking_run()
        with self._real_submit(klt):
            self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", "--pilot", "--wait-for-capacity", "600"])
        job = rb.ledger_jobs("r1")[self.KEY]
        self.assertEqual(len(job["launches"]), 2)
        self.assertEqual(set(job["collected"]), {l["fleet_job_id"] for l in job["launches"]}, "every blocking interrupted launch is collected, not only the current")

    def test_a_report_of_the_adopted_job_itself_is_never_archived(self):
        accepted, attached, fid, inputs, d = self._recover_a_lost_blocking_response(("", self.LOST))
        (d / "report.json").write_text(json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": fid, "state": "done"}}}))
        self._adopt(inputs, "--lost-attempt", str(_bind("r1", self.KEY)["attempt_seq"]), "--attempt-evidence", "log")
        self.assertTrue(rb.report_of_job(d / "report.json", fid))
        self.assertEqual(list(d.glob("attempt*")), [])

    # -- a client the operating system could not start proves nothing reached the fleet, in either submit mode --
    def test_a_client_that_could_not_be_started_leaves_no_attempt_and_the_retry_submits_once(self):
        for submit_only in (False, True):
            run_id = "r-sub" if submit_only else "r-blk"
            with self.subTest(submit_only=submit_only):
                fleet = []

                def klt(cmd, **kw):
                    fleet.append(cmd)
                    jid = f"klt-sim-{run_id}-{len(fleet)}"
                    return subprocess.CompletedProcess(cmd, 0, json.dumps({"schema_version": 1, "status": "submitted", "job_id": jid, "corners": [],
                                                                           "environment": {"remote": {"job_id": jid}}}), "")
                argv = ["run", "--variant", "reltol2e-4-klu", "--run-id", run_id, "--pilot", *(["--submit-only"] if submit_only else []), "--wait-for-capacity", "600"]
                real = rb.sim_common.submit_prepared
                self._submit = lambda *a, **k: real(*a, **k)
                with mock.patch.object(subprocess, "Popen", side_effect=BlockingIOError(11, "Resource temporarily unavailable")):
                    self._main(argv)  # klt could not even be started
                self.assertEqual(rb.ledger_read(run_id), [], "a client that never started records no attempt")
                self.assertEqual(list((self.td / run_id).glob(f"*/*/{rb.UNRECORDED_NAME}")), [])
                with self._real_submit(klt):
                    self._main(argv[:5] + ["--retry-failed"] + argv[5:])
                self.assertEqual(len(fleet), 3, "each pilot is submitted exactly once")
                self.assertFalse(any(j["uncertain"] for j in rb.ledger_jobs(run_id).values()))
                self.assertEqual(sorted(e["event"] for e in rb.ledger_read(run_id)), ["launched"] * 3)

    def test_an_output_read_failure_after_a_real_child_started_keeps_the_attempt_pending(self):
        for submit_only in (False, True):
            run_id = "r-sub" if submit_only else "r-blk"
            with self.subTest(submit_only=submit_only):
                accepted = tempfile.NamedTemporaryFile("w+", dir=self.td, delete=False)
                accepted.close()
                script = Path(self.td) / f"klt-{run_id}"
                script.write_text(f'#!/bin/sh\necho accepted >> "{accepted.name}"\necho \'{{"status": "submitted", "job_id": "klt-sim-x"}}\'\n')
                script.chmod(0o755)
                real_popen = subprocess.Popen

                class EioPopen(real_popen):
                    def __init__(self_, cmd, *a, **k):
                        super().__init__([str(script), *cmd[1:]], *a, **k)

                    def _communicate(self_, *a, **k):  # the read inside the real Popen.communicate
                        self_.wait()  # the child has run to completion and been accepted
                        raise OSError(5, "Input/output error")

                def popen(cmd, *a, **k):
                    return real_popen([str(script), *cmd[1:]], *a, **k)
                real = rb.sim_common.submit_prepared
                self._submit = lambda *a, **k: real(*a, **k)
                argv = ["run", "--variant", "reltol2e-4-klu", "--run-id", run_id, "--pilot", *(["--submit-only"] if submit_only else []), "--wait-for-capacity", "600"]
                with mock.patch.object(subprocess, "Popen", EioPopen):
                    self._main(argv)
                self.assertEqual(len(Path(accepted.name).read_text().split()), 3)
                self.assertGreaterEqual(len(list((self.td / run_id).glob(f"*/*/{rb.UNRECORDED_NAME}"))), 1,
                                        "a started child's attempt stays pending")
                with mock.patch.object(subprocess, "Popen", side_effect=popen):
                    with self.assertRaises(SystemExit):
                        self._main(argv[:5] + ["--retry-failed"] + argv[5:])
                self.assertEqual(len(Path(accepted.name).read_text().split()), 3, "the retry resubmitted a job the fleet already holds")

    def test_a_post_exec_pipe_error_in_the_parent_keeps_the_attempt_pending(self):
        """The parent's read of the exec-status pipe failing (EIO) says nothing about whether the child executed: only an exec failure or a
        failure to spawn proves nothing reached the fleet."""
        import errno as _errno
        for exc, never_started in ((OSError(_errno.EIO, "Input/output error"), False),
                                   (OSError(_errno.ENOENT, "No such file or directory", "klt"), True),
                                   (PermissionError(_errno.EACCES, "Permission denied", "klt"), True),
                                   (BlockingIOError(_errno.EAGAIN, "Resource temporarily unavailable"), True),
                                   (OSError(_errno.ENOSPC, "No space left on device"), False)):
            with self.subTest(errno=exc.errno):
                self.assertEqual(rb.sim_common._client_never_started(exc, "klt"), never_started)
        for submit_only in (False, True):
            run_id = "r-sub" if submit_only else "r-blk"
            with self.subTest(submit_only=submit_only):
                real = rb.sim_common.submit_prepared
                self._submit = lambda *a, **k: real(*a, **k)
                argv = ["run", "--variant", "reltol2e-4-klu", "--run-id", run_id, "--pilot", *(["--submit-only"] if submit_only else []), "--wait-for-capacity", "600"]
                with mock.patch.object(subprocess, "Popen", side_effect=OSError(5, "Input/output error")):
                    self._main(argv)
                self.assertGreaterEqual(len(list((self.td / run_id).glob(f"*/*/{rb.UNRECORDED_NAME}"))), 1, "the attempt stays pending")

    def test_a_client_that_started_and_then_died_still_holds_its_job(self):
        accepted = []

        def klt(cmd, **kw):
            accepted.append(cmd)
            raise subprocess.TimeoutExpired(cmd, 1)
        with self._real_submit(klt):
            self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        self.assertEqual(len(accepted), 3)
        rb.reconcile_unrecorded("r1", self.td / "r1")
        self.assertEqual(sorted(j["uncertain"] for j in rb.ledger_jobs("r1").values()), [True] * 3)

    def test_a_lost_response_whose_answer_mark_and_ledger_both_failed_still_holds_the_retry(self):
        self._interrupted_pilot()
        self.mode = "lost"
        real = rb.unrecorded_mark

        def mark(d, run_id, req, job, vk, cw, res, *a):  # the pending attempt is written before the call; the write after the answer fails
            if res is not None:
                raise OSError(28, "No space left on device")
            return real(d, run_id, req, job, vk, cw, res, *a)
        with mock.patch.object(rb, "unrecorded_mark", side_effect=mark), self._failing_ledger():
            self._retry()
            self.mode = "ok"
            with self.assertRaises(SystemExit):
                self._retry()
        self.assertEqual(len(self.calls), 1)
        self.write_ok = True
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [self.KEY])
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])

    def test_an_attempt_that_never_got_its_answer_is_recorded_as_a_lost_one(self):
        self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        for n in ("job.json", "report.json", "klt.stderr"):
            (d / n).unlink(missing_ok=True)  # the process died before klt wrote anything
        run = next(e for e in rb.ledger_read("r1"))
        rb.unrecorded_mark(d, "r1", {"tag": "control"}, {"job": "control__tt_-40c"}, "reltol2e-4-klu", 600, None, self.GI, True, None, rb._utc())
        m = json.loads((d / rb.UNRECORDED_NAME).read_text())
        m["pid"] = 2 ** 22 + 12345  # not a live process
        (d / rb.UNRECORDED_NAME).write_text(json.dumps(m))
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [self.KEY])
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        self.assertFalse((d / rb.UNRECORDED_NAME).exists())
        self.assertIsNotNone(run)

    # ---- Judge findings on #691 (fifth review): recovery of a run under its original id ----

    def _lost_mark(self, d, **kw):
        """An in-flight marker of a dead process, as a killed submit leaves it (no receipt beside it)."""
        for n in ("job.json", "report.json", "klt.stderr"):
            (d / n).unlink(missing_ok=True)
        args = {"deck_source": None, "attempt_id": "attempt-1", **kw}
        rb.unrecorded_mark(d, "r1", {"tag": "control"}, {"job": "control__tt_-40c"}, "reltol2e-4-klu", 600, None, self.GI, True,
                           args["deck_source"], "2026-12-20T01:00:00Z", args["attempt_id"])
        m = json.loads((d / rb.UNRECORDED_NAME).read_text())
        m["pid"] = 2 ** 22 + 12345  # not a live process
        (d / rb.UNRECORDED_NAME).write_text(json.dumps(m))

    def test_adopting_an_older_upload_beside_a_lost_submit_leaves_that_submit_pending(self):
        """Review of 1a6ac5fe: an adoption run BEFORE any restore must not write an older job's receipt beside a dead submitter's marker."""
        self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        self._lost_mark(d)
        self.assertEqual(rb.ledger_read("r1"), [e for e in rb.ledger_read("r1") if e.get("attempt_id") != "attempt-1"])
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        j = next(x for x in rb.plan_jobs(MAN, r) if x["job"] == "control__tt_-40c")
        inputs, index = self._fleet_inputs(self.td / "staged", [(r, j)])
        fid = "klt-sim-staged"
        (inputs / next(iter(index))).rename(inputs / fid)
        (inputs / "index.json").write_text(json.dumps({fid: {"uploaded_at": "2026-12-07T17:23:14Z", "state": "done"}}))  # the December 7 upload, long before the attempt
        self._adopt(inputs)  # no --lost-attempt: nothing ties the older upload to the lost attempt
        self.assertFalse((d / rb.UNRECORDED_NAME).exists(), "the marker was reconciled from its own files")
        lost = [e for e in rb.ledger_read("r1") if e.get("attempt_id") == "attempt-1"]
        self.assertEqual([e["event"] for e in lost], ["refused"], "the lost attempt is recorded as itself, not as a launch of the adopted job")
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": fid, "solver_variant": "reltol2e-4-klu",
                                "reason": "older upload disposed of"})
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"], "disposing of the older upload leaves the accepted-but-unidentified submit pending")

    def test_an_adoption_waits_for_the_submit_reservation_and_then_sees_that_submits_marker(self):
        """Review of a76afe03: a submit that accepted the job but lost its answer marks the attempt AFTER an adoption first looked.

        The adoption must take the job's reservation before it checks the marker, so it blocks while the submitter holds it, then finds the
        marker and writes no receipt beside it.  Abandoning the older upload then leaves the lost attempt pending.
        """
        self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        for n in ("job.json", "report.json", "klt.stderr"):
            (d / n).unlink(missing_ok=True)
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        j = next(x for x in rb.plan_jobs(MAN, r) if x["job"] == "control__tt_-40c")
        inputs, index = self._fleet_inputs(self.td / "staged", [(r, j)])
        fid = "klt-sim-staged"
        (inputs / next(iter(index))).rename(inputs / fid)
        (inputs / "index.json").write_text(json.dumps({fid: {"uploaded_at": "2026-12-07T17:23:14Z"}}))
        done = threading.Event()
        errors = []

        def adopt():
            try:
                self._adopt(inputs)
            except BaseException as e:  # noqa: BLE001 - surfaced below
                errors.append(e)
            finally:
                done.set()

        with rb._file_lock(rb.reservation_lock_path(self.td / "r1", self.KEY)):  # the submitter: reserved, not yet marked
            t = threading.Thread(target=adopt)
            t.start()
            self.assertFalse(done.wait(1.0), "the adoption must wait for the submitter's reservation")
            self._lost_mark(d)  # the submit is accepted, its answer lost: the marker is written under the reservation
            (d / rb.UNRECORDED_NAME).write_text((d / rb.UNRECORDED_NAME).read_text())
            m = json.loads((d / rb.UNRECORDED_NAME).read_text())
            m["pid"] = os.getpid()  # a live submitter: its reservation is not ours to write beside
            (d / rb.UNRECORDED_NAME).write_text(json.dumps(m))
        t.join(30)
        self.assertTrue(done.is_set())
        self.assertEqual(errors, [])
        self.assertFalse((d / "job.json").exists(), "no older receipt was written beside the live submitter's marker")
        self.assertTrue((d / rb.UNRECORDED_NAME).exists())
        self.assertFalse([e for e in rb.ledger_read("r1") if e["event"] == "adopted"])
        self.assertEqual(len([c for c in self.calls]), len(set(self.calls)))

    # ---- Judge findings on #691 (sixth review): a report belongs to the attempt that produced it ----

    NEW = "klt-sim-new-blocking"

    def _takeover(self, d, attempt="replacement-A", live=False):
        """A blocking replacement of the interrupted job, as the real submit starts it: it archives the earlier attempt's receipt and report,
        marks itself in flight, and the fleet accepts it (``self.calls``) -- whether its answer ever reaches the client is the test's business."""
        rb.sim_common._archive_attempt(d)
        rb.unrecorded_mark(d, "r1", {"tag": "control"}, {"job": "control__tt_-40c"}, "reltol2e-4-klu", 600, None, self.GI, False, None, rb._utc(), attempt)
        m = json.loads((d / rb.UNRECORDED_NAME).read_text())
        m["pid"] = os.getpid() if live else 2 ** 22 + 12345
        (d / rb.UNRECORDED_NAME).write_text(json.dumps(m))
        if live:
            rb._inflight.add(d)
            self.addCleanup(rb._inflight.discard, d)
        self.calls.append(attempt)

    def _no_second_paid_submission(self):
        """After recovery, the unanswered replacement still holds its job: a retry submits nothing and the fleet has accepted exactly one."""
        self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
        s = rb.ledger_jobs("r1")[self.KEY]
        self.assertTrue(s["uncertain"], "an unanswered submission whose only report names its predecessor stays pending")
        self.assertIn(self.KEY, rb.pending_launches("r1", self.td / "r1"))
        self.mode = "ok"
        with self.assertRaises(SystemExit) as cm:
            self._retry()
        self.assertIn("not collected yet", str(cm.exception))
        self.assertEqual(self.calls, ["replacement-A"])

    def test_a_late_attach_never_publishes_its_report_into_a_replacements_directory(self):
        """Review of aee15609 (1): ``collect --reattach`` waits on the original job; the replacement is accepted and its client times out
        before saving a job id; the old attachment then finishes.  Its report goes beside its own receipt, and recovery cannot record the
        original job id against the replacement's attempt."""
        original = self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        report = json.dumps({"status": "error", "corners": [], "environment": {"remote": {"job_id": original, "state": "interrupted"}}})

        def klt(cmd, capture_output, text, timeout):  # the attach is still waiting when the replacement takes the directory
            self._takeover(d)
            return subprocess.CompletedProcess(cmd, 1, report, "")
        with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=klt):
            self._main(["collect", "--run-id", "r1", "--reattach", "--only-job", "control__tt_-40c"])
        self.assertFalse((d / "report.json").exists(), "the replacement's directory holds no report of its predecessor")
        self.assertFalse((d / "klt.stderr").exists())
        late = [p for p in d.glob("attempt*/report.json") if json.loads(p.read_text())["environment"]["remote"]["job_id"] == original and (p.parent / "job.json").is_file()]
        self.assertEqual(len(late), 1, "the late report sits beside the receipt of the job it answers")
        self.assertTrue((d / rb.UNRECORDED_NAME).is_file())
        self._no_second_paid_submission()
        self.assertFalse([e for e in rb.ledger_read("r1") if e.get("attempt_id") == "replacement-A" and e.get("fleet_job_id")])

    def test_a_marker_whose_only_report_names_its_predecessor_is_a_lost_attempt(self):
        """Recovery alone (a report put beside the marker by any other path): the ledger already holds that job id for an earlier launch."""
        original = self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        self._takeover(d)
        (d / "report.json").write_text(json.dumps({"status": "error", "corners": [], "environment": {"remote": {"job_id": original, "state": "interrupted"}}}))
        self._no_second_paid_submission()

    def _staged_now(self):
        """The staged upload of the pilot, stamped after the interrupted launch so it is the job's newest upload."""
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        j = next(x for x in rb.plan_jobs(MAN, r) if x["job"] == "control__tt_-40c")
        inputs, index = self._fleet_inputs(self.td / "staged", [(r, j)])
        old = next(iter(index))
        fid = "klt-sim-staged"
        (inputs / old).rename(inputs / fid)
        (inputs / "index.json").write_text(json.dumps({fid: {**index[old], "uploaded_at": "2999-01-01T00:00:00Z", "state": "running"}}))
        return inputs, fid

    def test_an_adoption_beside_an_outstanding_submit_marker_is_incomplete_until_the_job_is_accounted_for(self):
        """Review of 3dcfeb95 (1): the supplied job is not in the ledger while a retry's marker holds the directory, so ``adopt`` exits 1 (an
        automated caller stops before a retry that, once the fleet refuses it for capacity, would submit the same pilot beside the running upload).
        Once the marker is gone the adoption records the job and the next retry submits nothing."""
        self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        inputs, fid = self._staged_now()
        self._takeover(d, live=True)  # the retry waiting for capacity: its submitter is alive and its marker present
        out = self._adopt(inputs)
        self.assertEqual(self.last_rc, 1, out)
        self.assertFalse(any(e.get("fleet_job_id") == fid for e in rb.ledger_read("r1")), "nothing was recorded for the running upload")
        (d / rb.UNRECORDED_NAME).unlink()  # the retry was refused for capacity: its marker is removed
        rb._inflight.discard(d)
        self._adopt(inputs)
        self.assertEqual(self.last_rc, 0)
        self.assertEqual(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"], fid)
        before = len(self.calls)
        self.mode = "ok"
        with self.assertRaises(SystemExit):
            self._retry()
        self.assertEqual(len(self.calls), before, "the next retry submitted the pilot beside the adopted running upload")

    def test_an_adoption_beside_a_different_local_receipt_is_incomplete(self):
        """Review of 3dcfeb95 (1), the other unresolved path: a different local receipt survives, so the supplied job is not accounted for."""
        self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        inputs, fid = self._staged_now()
        (d / "job.json").write_text(json.dumps({"schema_version": 1, "status": "submitted", "job_id": "klt-sim-someone-else"}))
        self._adopt(inputs)
        self.assertEqual(self.last_rc, 1)
        self.assertFalse(any(e.get("fleet_job_id") == fid for e in rb.ledger_read("r1")))

    def test_a_failed_reattach_keeps_the_interruption_in_the_retry_decision(self):
        """Review of 3dcfeb95 (2): ``collect --reattach`` answered by exit 1 and empty stdout records ``state=None``; the last supported
        disposition (``interrupted``) still decides the retry, and the failed attach stays in the attempt history."""
        original = self._interrupted_pilot()
        self.assertEqual(rb.ledger_jobs("r1")[self.KEY]["interrupted"]["fleet_job_id"], original)

        def klt(cmd, capture_output, text, timeout):
            return subprocess.CompletedProcess(cmd, 1, "", "")
        with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=klt):
            self._main(["collect", "--run-id", "r1", "--reattach", "--only-job", "control__tt_-40c"])
        s = rb.ledger_jobs("r1")[self.KEY]
        self.assertGreaterEqual(len(s["collected"][original]), 2, "the failed attach is kept in the history")
        self.assertIsNone(s["collected"][original][-1].get("state"))
        self.assertEqual((s["interrupted"] or {}).get("fleet_job_id"), original)
        self.mode = "ok"
        self.calls.clear()
        self._retry()
        self.assertEqual(len(self.calls), 1, "retry submits exactly one replacement")

    def test_a_failed_first_collection_keeps_the_job_outstanding_through_adoption_and_retry(self):
        """Review of 2416ce62: a first ``collect --reattach`` that yields no state and no report (exit 1, empty answer) is history, not an
        accounting of the job: it stays pending, an adoption of a newer job is still refused beside it, and a retry submits nothing."""
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        self.calls_before_run = True
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["pending"])
        self.calls.clear()

        def klt(cmd, capture_output, text, timeout):
            return subprocess.CompletedProcess(cmd, 1, "", "")
        with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=klt):
            self._main(["collect", "--run-id", "r1", "--reattach", "--only-job", "control__tt_-40c"])
        s = rb.ledger_jobs("r1")[self.KEY]
        self.assertTrue(s["collected"].get(fid), "the failed attach stays in the history")
        self.assertTrue(s["pending"], "a failed attach does not account for the job")
        inputs, newer = self._staged_now()
        with self.assertRaises(SystemExit):
            self._adopt(inputs)
        self.assertEqual(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"], fid, "the original job's receipt was not displaced")
        with self.assertRaises(SystemExit):
            self._retry()
        self.assertEqual(len(self.calls), 0, "no further job was submitted beside the outstanding one")

    def _poll_timeout_attach(self, state):
        """A ``klt sim --attach`` that ran out of its poll budget: a report with an entry per corner, each ``batch_poll_timeout``, and the
        job's last observed fleet state; ``--job-status`` is unanswered, so ``collect`` falls back to the attach."""
        def klt(cmd, capture_output, text, timeout):
            if "--job-status" in cmd:
                return subprocess.CompletedProcess(cmd, 1, "", "")
            report = {"status": "error", "environment": {"remote": {"job_id": cmd[cmd.index("--attach") + 1], "state": state}},
                      "corners": [{"process": "tt", "supply_v": {"vset": v}, "temperature_c": -40, "status": "error",
                                   "diagnostics": [{"severity": "error", "code": "batch_poll_timeout", "message": "poll budget exhausted"}]} for v in (2.97, 3.3, 3.63)]}
            return subprocess.CompletedProcess(cmd, 4, json.dumps(report), "")
        return klt

    def _poll_timed_out_pilot(self, state):
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        self.calls_before_run = True
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=self._poll_timeout_attach(state)):
            self._main(["collect", "--run-id", "r1", "--only-job", "control__tt_-40c"])
        self.calls.clear()
        return fid

    def _assert_poll_timeout_keeps_the_job_outstanding(self, state):
        fid = self._poll_timed_out_pilot(state)
        s = rb.ledger_jobs("r1")[self.KEY]
        self.assertTrue(s["collected"][fid][-1]["poll_timeout"], "the timeout stays in the job's history")
        self.assertEqual(s["collected"][fid][-1]["observed_state"], state)
        self.assertTrue(s["pending"], "a poll timeout does not account for the fleet job")
        self.assertIsNone(s["interrupted"], "a poll timeout is not klt's word that the interruption grace elapsed")
        # ordinary collect reattaches to the same id instead of reporting it already collected
        attached = []

        def klt(cmd, capture_output, text, timeout):
            if "--attach" in cmd:
                attached.append(cmd[cmd.index("--attach") + 1])
            return self._poll_timeout_attach(state)(cmd, capture_output, text, timeout)
        with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=klt):
            out = self._main(["collect", "--run-id", "r1", "--only-job", "control__tt_-40c"])
        self.assertEqual(attached, [fid])
        self.assertNotIn("already collected", out[1] if isinstance(out, tuple) else out)
        # adoption of a newer matching upload is refused beside it, and a retry submits nothing
        inputs, newer = self._staged_now()
        with self.assertRaises(SystemExit):
            self._adopt(inputs)
        self.assertEqual(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"], fid)
        self.calls.clear()
        with self.assertRaises(SystemExit):
            self._retry()
        self.assertEqual(len(self.calls), 0, "a retry submitted the pilot beside the outstanding fleet job")
        self.assertEqual(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"], fid)
        # an explicit abandonment ends the wait
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": fid, "reason": "operator"})
        self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["pending"])

    def test_a_poll_timeout_on_a_running_job_keeps_it_outstanding_through_collect_adoption_and_retry(self):
        """Review of 3ed8b400 (running): the attach's poll budget ran out with the job ``running``; the report carries corner entries, so it is not
        an empty attach, yet the fleet job is neither collected, adoptable-beside nor retryable."""
        self._assert_poll_timeout_keeps_the_job_outstanding("running")

    def _record_superseding(self, pred_id):
        """``record --supersedes`` over this run (the fleet, store and drift checks stubbed); returns the written record's JSON."""
        here = self.td / "here"
        (here / "records").mkdir(parents=True, exist_ok=True)
        pts = [Requalification._pt(r["tag"], rb.corner_id(*c), "PASS", None, None, 0, True, 95.0) for r in rb.plan_requests(MAN) for c in rb.corners_of(MAN)]
        pred = {"record_id": pred_id, "pdk": {"pinned_commit": "d" * 40, "installed_commit": "d" * 40}, "git": {"sha_full": "c" * 40},
                "run_source": {"sha_full": "b" * 40}, "run_meta": {"run_id": "fleet2"}, "links": {"corners_dir": str(self.td / "nope")},
                "summary": {"total": {"PASS": len(pts)}}, "requests": [], "points": pts}
        (here / "records" / f"{pred_id}.json").write_text(json.dumps(pred))
        before = set((here / "records").iterdir())
        ns = mock.Mock(run_id="r1", variant="reltol2e-4-klu", compare_source=None, notes_file=None, author="t", supersedes=pred_id, allow_dirty=False, allow_deck_drift=False)
        gi = {**self.GI, "sha": "f80b00" + str(len(before))}  # a record id of its own per call
        with mock.patch.object(rb, "BUILD", self.td), mock.patch.object(rb, "HERE", here), mock.patch.object(rb, "source_state", return_value=gi), \
                mock.patch.object(rb, "deck_drift", return_value=[]), mock.patch.object(rb, "_git", return_value=None), _fake_store(), \
                mock.patch.object(rb.evidence_store, "STAGE_ROOT", self.td / "stage"), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(rb.cmd_record(ns), 0)
        new = next(p for p in (here / "records").glob("*.json") if p not in before)
        return json.loads(new.read_text())

    def _abandon_through_adopt(self, fid):
        """``adopt --abandon`` of the pilot's uploaded job through the real command (its uploaded inputs staged under the fleet job's own id)."""
        inputs, staged = self._staged_now()
        (inputs / staged).rename(inputs / fid)
        idx = json.loads((inputs / "index.json").read_text())
        (inputs / "index.json").write_text(json.dumps({fid: {**idx[staged], "uploaded_at": "2020-01-01T00:00:00Z"}}))
        self._adopt(inputs, "--abandon", fid)
        self.assertEqual(self.last_rc, 0)
        s = rb.ledger_jobs("r1")[self.KEY]
        self.assertIn(fid, s["abandoned"])
        self.assertIsNone(s["fleet_job_id"])

    def _assert_abandoned_poll_timed_out_job_is_history(self, state):
        """Review of 166d6887: the polling diagnostic's id must not outrank the ledger's abandonment in the row, points and mapping."""
        fid = self._poll_timed_out_pilot(state)
        self._abandon_through_adopt(fid)
        pilot = {f"tt_-40c_{v:.2f}v" for v in (2.97, 3.30, 3.63)}
        rec = self._record_superseding("20261010-222529-41bde9f")
        mine = [p for p in rec["points"] if p["tag"] == "control" and p["id"] in pilot]
        self.assertEqual({p["outcome"] for p in mine}, {"NOT_COVERED"})
        self.assertEqual([p["job_id"] for p in mine], [None] * 3, "an abandoned job is not the point's job")
        for p in mine:
            self.assertNotIn("still outstanding", p["reason"])
            self.assertIn("abandoned", p["reason"])
            self.assertIn("batch_poll_timeout", p["reason"], "the timeout stays in the reason")
            self.assertIn(fid, p["reason"], "the old id stays in the reason")
        mapped = [r for r in rec["requalification"]["rows"] if r["tag"] == "control" and r["id"] in pilot]
        self.assertEqual([r["successor_job_id"] for r in mapped], [None] * 3)
        row = next(j for q in rec["requests"] if q["tag"] == "control" for j in (q.get("jobs") or []) if j.get("job") == "control__tt_-40c")
        self.assertIsNone(row.get("job_id"))
        self.assertFalse(row.get("launch_pending"))
        self.assertNotIn("still outstanding", str(row.get("outcome")))
        self.assertTrue(any(fid in m and "batch_poll_timeout" in m for m in row.get("failed_earlier_attempts") or []), "the timeout and old id are in the attempt history")
        self.assertIn(fid, json.dumps(rec["launch_ledger"]))

    def test_a_pending_or_poll_timed_out_job_is_no_digest_mismatch_and_no_pdk_response_in_a_partial_record(self):
        """Review of 4c299cd5: before any runner digest exists the record says pending (None), never a mismatch (False), and counts no runner response."""
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]

        def check(rec, label):
            ctl = next(q for q in rec["requests"] if q["tag"] == "control")
            rows = ctl.get("jobs") or [ctl]
            row = next(j for j in rows if j.get("job") in (None, "control__tt_-40c"))
            self.assertEqual(row.get("job_id"), fid, f"{label}: the accepted fleet id is kept")
            self.assertIsNone(row.get("netlist_matches_report"), f"{label}: no runner digest is neither a match nor a mismatch")
            self.assertIsNot(ctl.get("netlist_matches_report"), False, label)
            self.assertEqual(rec["pdk"]["fleet_pdk_jobs"], 0, f"{label}: no runner responded")
            self.assertEqual(rec["pdk"]["fleet_pdk_reporting"], 0, label)
            # review of cbe471e5: an accepted job is submitted, not a usable report
            self.assertGreaterEqual(rec["matrix"]["n_requests_submitted"], 1, label)
            self.assertEqual(rec["matrix"]["n_requests_with_report"], 0, f"{label}: no runner returned a report")
            md = next((rec_dir / f"{rec['record_id']}.md" for rec_dir in [self.td / "here" / "records"] if (rec_dir / f"{rec['record_id']}.md").is_file()), None)
            if md is not None:
                self.assertNotIn("MISMATCH", md.read_text(), label)
                self.assertIn("0 with a usable report", md.read_text(), label)

        check(self._record_superseding("20261010-222529-41bde9f"), "accepted, before first attach")
        with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=self._poll_timeout_attach("running")):
            self._main(["collect", "--run-id", "r1", "--only-job", "control__tt_-40c"])
        # review of cbe471e5: the polling diagnostics are no comparison -- the ledger records unknown, not a mismatch
        polled = [e for e in rb.ledger_read("r1") if e.get("event") == "collected" and e.get("poll_timeout")]
        self.assertTrue(polled, "the poll timeout is in the ledger")
        for e in polled:
            self.assertIsNone(e["netlist_matches_report"])
            self.assertIsNone(e["corners_match"])
        check(self._record_superseding("20261010-222529-41bde9f"), "after the poll timeout")

    def test_an_abandoned_poll_timed_out_running_job_is_history_in_a_partial_record(self):
        self._assert_abandoned_poll_timed_out_job_is_history("running")

    def test_an_abandoned_poll_timed_out_interrupted_job_is_history_in_a_partial_record(self):
        self._assert_abandoned_poll_timed_out_job_is_history("interrupted")

    SOLO = ["--only", "control", "--only-job", "control__tt_-40c"]

    def _solo_poll_timed_out_pilot(self, state):
        """Only the one pilot job launched (nothing else outstanding), then its attach times out polling."""
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", *self.SOLO, "--submit-only", "--wait-for-capacity", "600"])
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=self._poll_timeout_attach(state)):
            self._main(["collect", "--run-id", "r1", "--only-job", "control__tt_-40c"])
        self.calls.clear()
        return fid

    def _solo_retry(self):
        return self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", *self.SOLO, "--submit-only", "--wait-for-capacity", "600"])

    def _assert_abandoned_poll_timeout_is_not_a_result(self, state):
        """Review of 520a1f3a: after ``adopt --abandon`` the polling timeout left on disk is no usable report; the retry submits the pilot once
        in the original run directory (as a fresh directory restored from the ledger does), and the guard held before the abandonment."""
        fid = self._solo_poll_timed_out_pilot(state)
        with self.assertRaises(SystemExit):
            self._solo_retry()
        self.assertEqual(len(self.calls), 0, "the guard still prevents a duplicate before the abandonment")
        self._abandon_through_adopt(fid)
        self.calls.clear()
        self._solo_retry()
        self.assertEqual(len(self.calls), 1, "the abandoned job's polling timeout was accepted as the pilot's report")
        self.assertNotEqual(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"], fid)

    def test_an_abandoned_poll_timed_out_running_pilot_is_retried_in_the_original_directory(self):
        self._assert_abandoned_poll_timeout_is_not_a_result("running")

    def test_an_abandoned_poll_timed_out_interrupted_pilot_is_retried_in_the_original_directory(self):
        self._assert_abandoned_poll_timeout_is_not_a_result("interrupted")

    def test_a_poll_timeout_is_no_pilot_measurement_and_cost_then_run_cannot_launch_unprojected(self):
        """Review of 520a1f3a: ``cost`` over only an abandoned pilot's timeout measures nothing, and a non-pilot launch needs an estimate."""
        fid = self._solo_poll_timed_out_pilot("running")
        self._abandon_through_adopt(fid)
        self.assertEqual(rb.read_pilot_jobs(MAN, self.td / "r1"), {})
        with self.assertRaises(SystemExit):
            self._main(["cost", "--run-id", "r1"])
        self.assertEqual(list((self.td / "r1").glob("cost-projection-*.json")), [])
        # a projection with no estimate (null ratio) for the selected job does not stand in for one
        (self.td / "r1" / "cost-projection-0.json").write_text(json.dumps({"projection": [{"job": "control__tt_27c-125c", "over_limit": None}]}))
        self.calls.clear()
        with self.assertRaises(SystemExit) as cm:
            self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", "--only", "control", "--only-job", "control__tt_27c-125c",
                        "--submit-only", "--wait-for-capacity", "600"])
        self.assertIn("no runtime estimate", str(cm.exception))
        self.assertEqual(len(self.calls), 0)

    def test_a_submit_only_job_before_its_first_attach_is_launched_not_collected_on_row_and_points(self):
        """Review of 166d6887: with an id and ``launch_pending``, the reason is the launch disposition, not ``NOT SUBMITTED / no report``."""
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        rec = self._record_superseding("20261010-222529-41bde9f")
        pilot = {f"tt_-40c_{v:.2f}v" for v in (2.97, 3.30, 3.63)}
        for p in (p for p in rec["points"] if p["tag"] == "control" and p["id"] in pilot):
            self.assertIn("LAUNCHED, NOT COLLECTED", p["reason"])
            self.assertIn(fid, p["reason"])
        row = next(j for q in rec["requests"] if q["tag"] == "control" for j in (q.get("jobs") or []) if j.get("job") == "control__tt_-40c")
        self.assertIn("LAUNCHED, NOT COLLECTED", row["outcome"])

    def test_a_record_superseding_a_predecessor_keeps_a_poll_timed_out_job_not_covered(self):
        """Review of 5a016168: a partial record written while the fleet job is still ``running`` graded its three corners ``ERROR``
        (``batch_poll_timeout``) and counted them graded; they stay ``NOT_COVERED`` with the polling reason and the job id until a terminal report."""
        fid = self._poll_timed_out_pilot("running")
        pilot = {f"tt_-40c_{v:.2f}v" for v in (2.97, 3.30, 3.63)}
        rec = self._record_superseding("20261010-222529-41bde9f")
        mine = [p for p in rec["points"] if p["tag"] == "control" and p["id"] in pilot]
        self.assertEqual(len(mine), 3)
        self.assertEqual({p["outcome"] for p in mine}, {"NOT_COVERED"})
        for p in mine:
            self.assertIn("batch_poll_timeout", p["reason"])
            self.assertIn(fid, p["reason"])
            self.assertEqual(p["job_id"], fid, "the accepted job stays identifiable on the point")
        mapped = [r for r in rec["requalification"]["rows"] if r["tag"] == "control" and r["id"] in pilot]
        self.assertEqual([r["successor_job_id"] for r in mapped], [fid] * 3, "the accepted job id survives through the mapping")
        self.assertEqual([f for f in rec.get("submit_failures") or [] if f["job"] == "control__tt_-40c"], [], "an accepted, still-outstanding job is not a submit failure")
        self.assertEqual(rec["summary"]["n_points_graded"] if "n_points_graded" in rec["summary"] else sum(1 for p in rec["points"] if p["outcome"] != "NOT_COVERED"), 0)
        self.assertEqual(rec["requalification"]["n_graded_both"], 0)
        self.assertEqual(rec["requalification"]["transition_matrix"], {"PASS": {"NOT_COVERED": len(rec["points"])}})
        self.assertEqual(rec["grading_provenance"]["jobs_graded_by_this_record"], 0)
        # a terminal report for the same job (the attach completed, here a runner-side failure) is graded, and the count follows it
        d = self.td / "r1" / "control" / "control__tt_-40c"
        rep = {"status": "error", "environment": {"remote": {"job_id": fid, "state": "done"}},
               "corners": [{"process": "tt", "supply_v": {"vset": v}, "temperature_c": -40, "status": "error",
                            "diagnostics": [{"severity": "error", "code": "ngspice_failed", "message": "no result"}]} for v in (2.97, 3.3, 3.63)]}
        (d / "report.json").write_text(json.dumps(rep))
        after = self._record_superseding("20261010-222529-41bde9e")
        graded = [p for p in after["points"] if p["tag"] == "control" and p["id"] in pilot and p["outcome"] != "NOT_COVERED"]
        self.assertEqual(len(graded), 3)
        self.assertEqual(after["grading_provenance"]["jobs_graded_by_this_record"], 1)

    def _reclaimed_attach(self):
        """The attach klt gives once its grace ran out: an unrun entry per corner, each ``batch_job_interrupted``; no measurements."""
        def klt(cmd, capture_output, text, timeout):
            if "--job-status" in cmd:
                return subprocess.CompletedProcess(cmd, 1, "", "")
            report = {"status": "error", "environment": {"remote": {"job_id": cmd[cmd.index("--attach") + 1], "state": "interrupted"}},
                      "corners": [{"process": "tt", "supply_v": {"vset": v}, "temperature_c": -40, "status": "error",
                                   "diagnostics": [{"severity": "error", "code": "batch_job_interrupted", "message": "reclaimed"}]} for v in (2.97, 3.3, 3.63)]}
            return subprocess.CompletedProcess(cmd, 4, json.dumps(report), "")
        return klt

    def test_a_record_keeps_a_reclaimed_job_out_of_coverage_counts_and_the_pdk_denominator(self):
        """Review of 8bfa9418: a reclaimed job's attach (a ``batch_job_interrupted`` entry per corner) was graded ERROR, counted as a usable
        report and as a runner-PDK job; like a poll timeout it stays NOT_COVERED, keeps its job id, and stays retry-eligible."""
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=self._reclaimed_attach()):
            self._main(["collect", "--run-id", "r1", "--only-job", "control__tt_-40c"])
        self.calls.clear()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        self.assertTrue(rb.report_interrupted(d / "report.json"), "the report still makes the job retry-eligible")
        pilot = {f"tt_-40c_{v:.2f}v" for v in (2.97, 3.30, 3.63)}
        rec = self._record_superseding("20261010-222529-41bde9f")
        mine = [p for p in rec["points"] if p["tag"] == "control" and p["id"] in pilot]
        self.assertEqual({p["outcome"] for p in mine}, {"NOT_COVERED"})
        row = next(j for q in rec["requests"] if q["tag"] == "control" for j in (q.get("jobs") or []) if j.get("job") == "control__tt_-40c")
        self.assertTrue(any(fid in m and "batch_job_interrupted" in m for m in row.get("failed_earlier_attempts") or []),
                        "the interruption and old id are in the attempt history")
        for p in mine:  # a collected reclaimed job is history, not pending: no live job id, the reason names the reclamation
            self.assertIn("batch_job_interrupted", p["reason"])
        self.assertEqual(sum(1 for p in rec["points"] if p["outcome"] != "NOT_COVERED"), 0)
        self.assertEqual(rec["requalification"]["n_graded_both"], 0)
        self.assertEqual(rec["matrix"]["n_requests_with_report"], 0)
        self.assertEqual(rec["pdk"]["fleet_pdk_jobs"], 0)
        self.assertEqual(rec["grading_provenance"]["jobs_graded_by_this_record"], 0)
        # the unsplit cost path measures nothing from a reclaimed pilot either
        (self.td / "r1" / "control" / "report.json").write_text(json.dumps({"environment": {"remote": {"job_id": fid, "state": "interrupted", "elapsed_seconds": 60}},
                                                                           "corners": [{"diagnostics": [{"code": "batch_job_interrupted"}]}]}))
        with mock.patch.object(rb, "job_split_of", return_value=None), self.assertRaises(SystemExit) as cm:
            self._main(["cost", "--run-id", "r1"])
        self.assertIn("no usable pilot report", str(cm.exception))

    def _collect_reclaimed_with_grade(self):
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=self._reclaimed_attach()):
            self._main(["collect", "--run-id", "r1", "--only-job", "control__tt_-40c", "--grade"])
        self.calls.clear()
        return fid, self.td / "r1" / "control" / "control__tt_-40c"

    def _assert_reclaimed_pilot_uncovered(self, fid):
        rec = self._record_superseding("20261010-222529-41bde9f")
        pilot = {f"tt_-40c_{v:.2f}v" for v in (2.97, 3.30, 3.63)}
        self.assertEqual({p["outcome"] for p in rec["points"] if p["tag"] == "control" and p["id"] in pilot}, {"NOT_COVERED"})
        self.assertEqual(rec["matrix"]["n_requests_with_report"], 0)
        self.assertEqual(rec["pdk"]["fleet_pdk_jobs"], 0)
        return rec

    def test_collect_grade_of_a_reclaimed_job_stops_before_comparison_and_grade_publication(self):
        """Review of 8fbcb1b4: the accepted launch counts as accepted, is no submit failure, and collection records no grade or store event."""
        fid, d = self._collect_reclaimed_with_grade()
        events = [e["event"] for e in rb.ledger_read("r1") if e.get("job") == "control__tt_-40c"]
        self.assertNotIn("graded", events)
        self.assertNotIn("grade_stored", events)
        col = [e for e in rb.ledger_read("r1") if e["event"] == "collected" and e.get("job") == "control__tt_-40c"][-1]
        self.assertIsNone(col["corners_match"])
        self.assertIsNone(col["netlist_matches_report"])
        self.assertFalse((self.td / "r1" / "graded" / "control__tt_-40c" / rb.GRADE_CACHE_NAME).exists())
        rec = self._assert_reclaimed_pilot_uncovered(fid)
        self.assertGreaterEqual(rec["matrix"]["n_requests_submitted"], 1)
        self.assertEqual([f for f in rec.get("submit_failures") or [] if f["job"] == "control__tt_-40c"], [])

    def test_a_legacy_grade_cached_for_a_reclaimed_report_is_not_read_back(self):
        """Review of 8fbcb1b4: a grade the earlier walker cached for the same report bytes (three ERROR rows) is ignored, in place and once restored."""
        fid, d = self._collect_reclaimed_with_grade()
        rp = d / "report.json"
        cache = self.td / "r1" / "graded" / "control__tt_-40c"
        cache.mkdir(parents=True, exist_ok=True)
        pts = [{"id": f"tt_-40c_{v:.2f}v", "tag": "control", "outcome": "ERROR", "reason": "no waveform artifact"} for v in (2.97, 3.30, 3.63)]
        (cache / rb.GRADE_CACHE_NAME).write_text(json.dumps({"report_sha256": rb.sim_common.file_sha256(rp), "info": {"job": "control__tt_-40c"}, "points": pts}))
        self.assertIsNone(rb._fresh_grade(self.td / "r1", "control__tt_-40c", d))
        self._assert_reclaimed_pilot_uncovered(fid)

    def test_the_pilot_reader_excludes_a_reclaimed_jobs_interruption_entries(self):
        self._collect_reclaimed_with_grade()
        self.assertEqual(rb.read_pilot_jobs(MAN, self.td / "r1"), {})

    def _assert_accepted_but_unreported_pilot_is_outstanding(self, fid):
        pilot = {f"tt_-40c_{v:.2f}v" for v in (2.97, 3.30, 3.63)}
        rec = self._record_superseding("20261010-222529-41bde9f")
        mine = [p for p in rec["points"] if p["tag"] == "control" and p["id"] in pilot]
        self.assertEqual({p["outcome"] for p in mine}, {"NOT_COVERED"}, "no grade without a report")
        self.assertEqual([p["job_id"] for p in mine], [fid] * 3, "the accepted job stays identifiable on the point")
        mapped = [r for r in rec["requalification"]["rows"] if r["tag"] == "control" and r["id"] in pilot]
        self.assertEqual([r["successor_job_id"] for r in mapped], [fid] * 3)
        self.assertEqual([f for f in rec.get("submit_failures") or [] if f["job"] == "control__tt_-40c"], [], "an accepted job is not a submit failure")

    def test_an_accepted_job_with_no_report_yet_keeps_its_id_and_is_not_a_submit_failure(self):
        """Review of f131b6a8: before the first attach, an accepted ``--submit-only`` job was recorded as ``NOT SUBMITTED`` with a null id."""
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        self.assertTrue(fid)
        self._assert_accepted_but_unreported_pilot_is_outstanding(fid)

    def test_an_accepted_job_whose_first_attach_left_no_report_keeps_its_id(self):
        """Review of f131b6a8: a first attach that exits 1 with empty stdout leaves no report; the accepted id still survives."""
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=lambda cmd, *a, **k: subprocess.CompletedProcess(cmd, 1, "", "")):
            try:
                self._main(["collect", "--run-id", "r1", "--only-job", "control__tt_-40c"])
            except SystemExit:
                pass
        self._assert_accepted_but_unreported_pilot_is_outstanding(fid)

    def _assert_no_pending_job_on_pilot_record(self, gone):
        """Review of acd3b2d4: a partial record names no pending job for a pilot whose current attempt has no outstanding fleet job."""
        pilot = {f"tt_-40c_{v:.2f}v" for v in (2.97, 3.30, 3.63)}
        rec = self._record_superseding("20261010-222529-41bde9f")
        mine = [p for p in rec["points"] if p["tag"] == "control" and p["id"] in pilot]
        self.assertEqual({p["outcome"] for p in mine}, {"NOT_COVERED"}, "no grade without a report")
        self.assertNotIn(gone, [p["job_id"] for p in mine], "a finished or abandoned attempt is not the pending job")
        self.assertEqual([p["job_id"] for p in mine], [None] * 3)
        mapped = [r for r in rec["requalification"]["rows"] if r["tag"] == "control" and r["id"] in pilot]
        self.assertEqual([r["successor_job_id"] for r in mapped], [None] * 3)
        row = next(j for q in rec["requests"] if q["tag"] == "control" for j in (q.get("jobs") or []) if j.get("job") == "control__tt_-40c")
        self.assertFalse(row.get("launch_pending"))
        self.assertIsNone(row.get("job_id"))
        return rec

    def test_an_abandoned_submit_only_job_is_not_the_pending_job_of_a_partial_record(self):
        """Review of acd3b2d4: ``adopt --abandon`` of the pilot's uploaded job cleared the ledger's id, but the record read it back from the receipt."""
        self.mode = "ok"
        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        rb.ledger_append("r1", {"event": "abandoned", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": fid, "reason": "never wanted"})
        self.assertIsNone(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"])
        rec = self._assert_no_pending_job_on_pilot_record(fid)
        self.assertIn(fid, json.dumps(rec["launch_ledger"]), "the abandoned id stays in the launch history")

    def test_a_refused_retry_after_an_interrupted_job_is_not_a_pending_job_in_a_partial_record(self):
        """Review of acd3b2d4: the Spot-interrupted attempt is collected; a capacity-refused retry must be reported and the old id not marked pending."""
        gone = self._interrupted_pilot()
        self.mode = "cap"
        self._retry()
        rec = self._assert_no_pending_job_on_pilot_record(gone)
        self.assertIn("control__tt_-40c", [f["job"] for f in rec.get("submit_failures") or []], "the refused retry is reported")
        self.assertIn(gone, json.dumps(rec["launch_ledger"]), "the interrupted id stays in the launch history")

    PILOT = "control__tt_-40c"

    def _pilot_launch(self, mode, retry):
        """One ``--submit-only`` launch of the pilots with the mock fleet in ``mode`` (``cap``: every submit is a definitive capacity refusal)."""
        self.mode = mode
        if retry:
            self.calls_before_run = True  # the mock fleet names each retry's job apart (``klt-sim-retry-N``), as a real second launch is
            self._retry()
        else:
            self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])

    def _reclaim_pilot(self):
        """``collect --grade`` of the pilot's outstanding job, answered as Spot-reclaimed; returns that fleet job id.  The other pilots'
        outstanding jobs are collected as ``done`` the way ``_interrupted_pilot`` does, so a later retry is about this pilot alone."""
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        self.assertTrue(fid)
        with mock.patch.object(rb.sim_common.subprocess, "run", side_effect=self._reclaimed_attach()):
            self._main(["collect", "--run-id", "r1", "--only-job", self.PILOT, "--grade"])
        for key, s in rb.ledger_jobs("r1").items():
            if key != self.KEY and s["pending"]:
                rep = {"status": "pass", "corners": [], "environment": {"remote": {"job_id": s["fleet_job_id"], "state": "done"}}}
                (self.td / "r1" / s["tag"] / s["job"] / "report.json").write_text(json.dumps(rep))
                rb.ledger_append("r1", {"event": "collected", "tag": s["tag"], "job": s["job"], "fleet_job_id": s["fleet_job_id"], "state": "done", "basis": rb.REPORT_BASIS})
        return fid

    def _record_with_the_pilot_uncovered(self):
        """``record --supersedes`` of the run; the reclaimed pilot's three corners stay NOT_COVERED with no pending fleet job."""
        rec = self._record_superseding("20261010-222529-41bde9f")
        mine = [p for p in rec["points"] if p["tag"] == "control" and p["id"] in {f"tt_-40c_{v:.2f}v" for v in (2.97, 3.30, 3.63)}]
        self.assertEqual(({p["outcome"] for p in mine}, [p["job_id"] for p in mine]), ({"NOT_COVERED"}, [None] * 3))
        return rec

    def _pilot_events(self):
        """The pilot's attempts in ledger order (a reclaimed attach reads ``collected(interrupted)``)."""
        return [e["event"] + (f"({e['state']})" if e["event"] == "collected" else "") for e in rb.ledger_read("r1") if e.get("job") == self.PILOT
                and e["event"] in ("launched", "refused", "collected")]

    def _pilot_submit_failures(self, rec):
        """The pilot's rows under ``submit_failures`` in the record's JSON and in its rendered Markdown section."""
        rows = [f for f in rec.get("submit_failures") or [] if f["job"] == self.PILOT]
        md = (self.td / "here" / "records" / f"{rec['record_id']}.md").read_text()
        section = md.split("## Fleet submit failures / refusals", 1)[1].split("\n## ", 1)[0] if "## Fleet submit failures / refusals" in md else ""
        return rows, [ln for ln in section.splitlines() if f"/{self.PILOT}`" in ln]

    def test_a_refusal_before_the_accepted_launch_does_not_make_its_reclamation_a_submit_failure(self):
        """Review of 3afc4825: ``refused -> launched -> collected(interrupted)``.  The refusal is an earlier attempt the retry got past; the
        accepted job's reclamation is no failed submission (the same record as without that refusal), and the refusal stays in the ledger."""
        self._pilot_launch("cap", retry=False)
        self._pilot_launch("ok", retry=True)
        fid = self._reclaim_pilot()
        self.assertEqual(self._pilot_events(), ["refused", "launched", "collected(interrupted)"])
        rec = self._record_with_the_pilot_uncovered()
        self.assertEqual(self._pilot_submit_failures(rec), ([], []), "an accepted launch that was reclaimed is not a fleet submit failure")
        standing = rec["launch_ledger"]["jobs"][self.KEY]
        self.assertEqual((standing["n_launches"], standing["n_refused"], standing["n_refused_since_launch"]), (1, 1, 0))
        self.assertEqual([r["job"] for r in rec["launch_ledger"]["refusals"]].count(self.PILOT), 1, "the earlier refusal is kept in the ledger")
        self.assertIn(fid, json.dumps(rec["launch_ledger"]), "the reclaimed id stays in the launch history")
        self.assertGreaterEqual(rec["matrix"]["n_requests_submitted"], 1)

    def test_a_refusal_after_the_reclaimed_launch_is_a_submit_failure(self):
        """Review of 3afc4825, the reverse order: ``launched -> collected(interrupted) -> refused``.  The retry the fleet turned away is the
        job's last attempt, so the record reports it as a submit failure."""
        self._pilot_launch("ok", retry=False)
        fid = self._reclaim_pilot()
        self._pilot_launch("cap", retry=True)
        self.assertEqual(self._pilot_events(), ["launched", "collected(interrupted)", "refused"])
        rec = self._record_with_the_pilot_uncovered()
        rows, lines = self._pilot_submit_failures(rec)
        self.assertEqual((len(rows), len(lines)), (1, 1), "the refused retry is reported, in the JSON and in the rendered section")
        self.assertIn(fid, json.dumps(rec["launch_ledger"]), "the reclaimed id stays in the launch history")
        standing = rec["launch_ledger"]["jobs"][self.KEY]
        self.assertEqual((standing["n_launches"], standing["n_refused"], standing["n_refused_since_launch"]), (1, 1, 1))

    def test_refusals_on_both_sides_of_a_reclaimed_launch_report_the_later_one_only_by_order(self):
        """Review of 3afc4825: the decision follows the order of the attempts, not how many refusals the job ever had.  A refusal on each
        side of the reclaimed launch is a submit failure; once a later launch is accepted (and reclaimed too) neither refusal is."""
        self._pilot_launch("cap", retry=False)
        self._pilot_launch("ok", retry=True)
        first = self._reclaim_pilot()
        self._pilot_launch("cap", retry=True)
        self.assertEqual(self._pilot_events(), ["refused", "launched", "collected(interrupted)", "refused"])
        rec = self._record_with_the_pilot_uncovered()
        self.assertEqual([len(x) for x in self._pilot_submit_failures(rec)], [1, 1])
        self.assertEqual((rec["launch_ledger"]["jobs"][self.KEY]["n_refused"], rec["launch_ledger"]["jobs"][self.KEY]["n_refused_since_launch"]), (2, 1))
        self._pilot_launch("ok", retry=True)
        second = self._reclaim_pilot()
        self.assertNotEqual(second, first)
        self.assertEqual(self._pilot_events(), ["refused", "launched", "collected(interrupted)", "refused", "launched", "collected(interrupted)"])
        rec = self._record_with_the_pilot_uncovered()
        self.assertEqual(self._pilot_submit_failures(rec), ([], []))
        self.assertEqual((rec["launch_ledger"]["jobs"][self.KEY]["n_refused"], rec["launch_ledger"]["jobs"][self.KEY]["n_refused_since_launch"]), (2, 0))

    def test_submit_failures_reads_a_standing_written_before_the_ordered_count_as_before(self):
        """A job row whose ledger standing predates ``n_refused_since_launch`` (a stored record's) keeps the lifetime count's answer."""
        row = {"job": "j", "job_id": None, "outcome": "NO PENDING FLEET JOB"}
        req = lambda launch: [{"tag": "control", "jobs": [dict(row, launch=launch)]}]  # noqa: E731
        self.assertEqual(rb.submit_failures(req({"n_launches": 1, "n_refused": 0})), [])
        self.assertEqual(len(rb.submit_failures(req({"n_launches": 1, "n_refused": 1}))), 1)
        self.assertEqual(rb.submit_failures(req({"n_launches": 1, "n_refused": 1, "n_refused_since_launch": 0})), [])
        self.assertEqual(len(rb.submit_failures(req({"n_launches": 1, "n_refused": 1, "n_refused_since_launch": 1}))), 1)
        self.assertEqual(len(rb.submit_failures(req({"n_launches": 0, "n_refused": 1, "n_refused_since_launch": 1}))), 1, "never accepted: a submit failure")

    def test_a_poll_timeout_on_an_interrupted_job_within_grace_does_not_authorise_a_retry(self):
        """Review of 3ed8b400 (interrupted within grace): no ``batch_job_interrupted`` and no fleet status past the grace, so no completed interruption."""
        self._assert_poll_timeout_keeps_the_job_outstanding("interrupted")

    def test_a_blocking_launch_that_timed_out_polling_keeps_its_job_outstanding_through_restore_and_retry(self):
        """Review of 46cc45ea: a BLOCKING run whose poll budget ran out (last observed state ``interrupted``) records no disposition, so the
        fleet job stays outstanding: a retry, also from a fresh run directory after ``restore``, submits nothing.  Only a confirmed terminal
        interruption (a collected ``interrupted`` state) makes the job retryable."""
        submits = []

        def klt(cmd):
            if "--job-status" in cmd:
                return subprocess.CompletedProcess(cmd, 1, "", "")
            if "--attach" not in cmd:
                submits.append(cmd)
            timed_out = "control__tt_-40c" in cmd[2] if "--attach" not in cmd else True
            rep = {"status": "error" if timed_out else "pass", "environment": {"remote": {"job_id": f"klt-sim-blk-{len(submits)}", "state": "interrupted" if timed_out else "done"}},
                   "corners": [{"process": "tt", "supply_v": {"vset": v}, "temperature_c": -40, "status": "error",
                                "diagnostics": [{"severity": "error", "code": "batch_poll_timeout", "message": "poll budget exhausted"}]} for v in (2.97, 3.3, 3.63)]
                   if timed_out else []}
            return subprocess.CompletedProcess(cmd, 4 if timed_out else 0, json.dumps(rep), "")
        retry = ["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--retry-failed", "--pilot", "--wait-for-capacity", "600"]
        with self._real_submit(klt):
            self._blocking_run()
            s = rb.ledger_jobs("r1")[self.KEY]
            fid = s["fleet_job_id"]
            launch = s["launched"][-1]
            self.assertIsNone(launch["collect"]["state"], "a poll timeout is not a disposition")
            self.assertEqual(launch["collect"]["observed_state"], "interrupted")
            self.assertTrue(s["pending"])
            self.assertIsNone(s["interrupted"])
            before = len(submits)
            with self.assertRaises(SystemExit):
                self._main(retry)
            self.assertEqual(len(submits), before, "a retry launched a second job beside the outstanding one")
            shutil.rmtree(self.td / "r1")  # a fresh host: only the ledger survives
            with mock.patch.object(rb, "tb_netlist_head", return_value=self.HEAD):
                self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
            with self.assertRaises(SystemExit):
                self._main(retry)
            self.assertEqual(len(submits), before, "a retry after restore launched a second job")
            self.assertEqual(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"], fid)
            # a confirmed terminal interruption (collected state, past klt's grace) makes the job retryable
            rb.ledger_append("r1", {"event": "collected", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": fid, "klt_exit": 1,
                                    "state": "interrupted", "basis": rb.REPORT_BASIS})
            self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["pending"])
            self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["interrupted"])

    def test_a_failed_reattach_keeps_a_blocking_launchs_interruption(self):
        """Review of 3dcfeb95 (2), the blocking launch: its ``collect.state`` is the supported disposition a later stateless collection leaves."""
        def klt(cmd):
            if "--job-status" in cmd:
                return subprocess.CompletedProcess(cmd, 1, "", "")
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": "pass", "corners": [], "environment": {"remote": {
                "job_id": "klt-sim-blk", "state": "interrupted" if "control__tt_-40c" in cmd[2] else "done"}}}), "")
        with self._real_submit(klt):
            self._blocking_run()
        fid = rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"]
        rb.ledger_append("r1", {"event": "collected", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": fid, "klt_exit": 1, "state": None,
                                "basis": rb.REPORT_BASIS})
        s = rb.ledger_jobs("r1")[self.KEY]
        self.assertEqual((s["interrupted"] or {}).get("fleet_job_id"), fid)
        self.assertEqual(rb.ledger_summary("r1")["jobs"][self.KEY]["collected_state"], "interrupted")

    def test_restoring_a_stored_grade_never_puts_the_old_report_beside_a_live_submit(self):
        """Review of aee15609 (1), the second ordering: the original grade is stored and the replacement is waiting for its answer."""
        original = self._interrupted_pilot()
        tag, job = "control", "control__tt_-40c"
        d = self.td / "r1" / tag / job
        rb.ledger_append("r1", {"event": "graded", "tag": tag, "job": job, "fleet_job_id": original, "report_sha256": "x"})
        rb.ledger_append("r1", {"event": rb.STORE_EVENT, "tag": tag, "job": job, "fleet_job_id": original, "graded_seq": rb.ledger_read("r1")[-1]["seq"],
                                "store": {"id": "s", "manifest": "m", "manifest_sha256": "0", "prefix": "p/", "entries": {}}})
        self._takeover(d, live=True)
        with mock.patch.object(rb.evidence_store, "fetch_run", side_effect=AssertionError("must not refill a directory a submit holds")):
            self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
        self.assertFalse((d / "report.json").exists())
        rb._inflight.discard(d)
        (d / rb.UNRECORDED_NAME).write_text(json.dumps({**json.loads((d / rb.UNRECORDED_NAME).read_text()), "pid": 2 ** 22 + 12345}))  # the client timed out and is gone
        self._no_second_paid_submission()

    def test_an_adoption_does_not_archive_the_report_of_a_submit_that_finished_after_its_ledger_read(self):
        """Review of aee15609 (2): the marker is checked BEFORE the ledger snapshot that authorises the adoption.  A blocking submit that
        publishes its passing report, appends its launch and removes its marker between the two is never missed by both."""
        self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        self._takeover(d, attempt="attempt-new", live=True)
        self.calls.clear()
        new_report = json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": self.NEW, "state": "done"}}})
        (d / "report.json").write_text(new_report)
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        j = next(x for x in rb.plan_jobs(MAN, r) if x["job"] == "control__tt_-40c")
        inputs, index = self._fleet_inputs(self.td / "staged", [(r, j)])
        old = "klt-sim-older-upload"
        (inputs / next(iter(index))).rename(inputs / old)
        (inputs / "index.json").write_text(json.dumps({old: {"uploaded_at": "2026-12-07T17:23:14Z", "state": "done"}}))
        real, lock = rb.ledger_jobs, rb.reservation_lock_path(self.td / "r1", self.KEY)

        def held() -> bool:
            fd = os.open(lock, os.O_RDWR | os.O_CREAT)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return False
            except BlockingIOError:
                return True
            finally:
                os.close(fd)

        def finish_after_snapshot(run_id):
            snap = real(run_id)
            if held() and (d / rb.UNRECORDED_NAME).exists():  # the adoption's own read under the reservation, then the submit completes
                rb.ledger_append("r1", {"event": "launched", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": self.NEW, "submit_mode": "blocking",
                                        "attempt_id": "attempt-new", "launched_at": "2026-12-20T07:00:00Z"})
                (d / rb.UNRECORDED_NAME).unlink()
                rb._inflight.discard(d)
            return snap
        with mock.patch.object(rb, "ledger_jobs", side_effect=finish_after_snapshot):
            try:
                self._adopt(inputs)
            except SystemExit:
                pass  # refusing to adopt beside the new launch is as good as leaving it alone
        self.assertEqual(json.loads((d / "report.json").read_text())["environment"]["remote"]["job_id"], self.NEW, "the new job's report stays where it is")
        self.assertFalse([e for e in rb.ledger_read("r1") if e["event"] == "adopted"], "the older upload is not adopted")
        self.assertFalse((d / "job.json").exists())

    def test_a_refused_retry_between_the_attach_and_its_record_keeps_the_interruption(self):
        """Review of 768bc9a9 (1): ``collect --reattach`` publishes the original job's interrupted report; a retry then archives it and is
        refused for capacity BEFORE the collection is recorded.  The collection is recorded from the report the attach received, so the next
        retry still sees the interruption and submits the pilot once."""
        original = self._interrupted_pilot()
        report = json.dumps({"status": "error", "corners": [], "environment": {"remote": {"job_id": original, "state": "interrupted"}}})
        real = rb.ledger_collected
        raced = []

        def collected_after_refused_retry(*a, **k):
            if not raced:
                raced.append(1)
                self.mode = "cap"
                self._retry()  # archives the published report, then the fleet turns the retry away
            return real(*a, **k)
        with mock.patch.object(rb.sim_common.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, report, "")), \
                mock.patch.object(rb, "ledger_collected", side_effect=collected_after_refused_retry):
            self._main(["collect", "--run-id", "r1", "--reattach", "--only-job", "control__tt_-40c"])
        self.assertEqual(raced, [1])
        latest = [e for e in rb.ledger_read("r1") if e["event"] == "collected" and ledger_key_of(e) == self.KEY][-1]
        self.assertEqual((latest["fleet_job_id"], latest["state"]), (original, "interrupted"))
        self.calls.clear()
        self.mode = "ok"
        self._retry()
        self.assertEqual(len(self.calls), 1, "capacity is back: the interrupted pilot is submitted exactly once")

    def test_a_report_replaced_between_two_reads_lends_no_interruption_to_the_collected_entry(self):
        """Issue #846: ``ledger_collected`` with only a path (the pre-retry recorder, ``persist_report_interruption``) read ``report.json``
        twice, once for the entry's fields and once for its interruption.  A retry replacing the report in between put the replacement's
        interruption on the earlier job's entry.  Here the first read is job A's completed report and the second job B's interruption: the
        entry used to say A was interrupted, and now says A completed after one read."""
        d = self.td / "r1" / "control" / "control__tt_-40c"
        d.mkdir(parents=True)
        rp = d / "report.json"
        completed = json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": "klt-sim-A", "state": "done"}}})
        replacement = json.dumps({"status": "error", "corners": [], "environment": {"remote": {"job_id": "klt-sim-B", "state": "interrupted"}}})
        rp.write_text(completed)
        reads = []

        def read_text(self, first=completed, then=replacement):
            reads.append(self)
            return first if len(reads) == 1 else then

        with mock.patch.object(Path, "read_text", read_text):
            ev = rb.ledger_collected("r1", {"tag": "control"}, {"job": "control__tt_-40c", "corners": []}, d, {"job_id": "klt-sim-A", "exit": None, "status": "pass"})
        self.assertEqual((ev["fleet_job_id"], ev["state"], ev["report_status"]), ("klt-sim-A", "done", "pass"))
        self.assertEqual(reads, [rp])  # one read: the replacement never took part

    def test_an_attach_that_carries_its_report_text_is_recorded_without_a_temporary_file(self):
        """Issue #846: the attach's text is the entry's evidence as it is, the empty string included.  The writer used to park it in a
        temporary directory and read it back; with temporary-directory creation disabled the entry is still the attach's text, and an attach
        that received nothing records no report rather than the directory's own."""
        d = self.td / "r1" / "control" / "control__tt_-40c"
        d.mkdir(parents=True)
        (d / "report.json").write_text(json.dumps({"status": "error", "corners": [], "environment": {"remote": {"job_id": "klt-sim-later", "state": "interrupted"}}}))
        attached = json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": "klt-sim-early", "state": "done"}}})
        req, job = {"tag": "control"}, {"job": "control__tt_-40c", "corners": []}
        with mock.patch.object(tempfile, "TemporaryDirectory", side_effect=AssertionError("a temporary directory")):
            ev = rb.ledger_collected("r1", req, job, d, {"job_id": "klt-sim-early", "exit": 0, "status": "pass", "report_text": attached})
            silent = rb.ledger_collected("r1", req, job, d, {"job_id": "klt-sim-early", "exit": 1, "status": "NO-JSON", "report_text": ""})
        self.assertEqual((ev["fleet_job_id"], ev["state"], ev["report_status"]), ("klt-sim-early", "done", "pass"))
        self.assertEqual((silent["state"], silent["report_status"]), (None, None))  # the directory's report is not what this attach received

    def test_adopting_an_older_upload_leaves_a_newer_collected_report_and_receipt_in_place(self):
        """Review of 768bc9a9 (2): the replacement is collected and passing; an adopted upload that is OLDER than it is history, so the
        replacement's report and receipt stay where ``collect`` reads them and the ledger still names the replacement as current."""
        self._interrupted_pilot()
        self.mode = "ok"
        self._retry()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        new = json.loads((d / "job.json").read_text())["job_id"]
        (d / "report.json").write_text(json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": new, "state": "done"}}}))
        rb.ledger_append("r1", {"event": "collected", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": new, "state": "done", "basis": rb.REPORT_BASIS})
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        j = next(x for x in rb.plan_jobs(MAN, r) if x["job"] == "control__tt_-40c")
        inputs, index = self._fleet_inputs(self.td / "staged", [(r, j)])
        old = "klt-sim-older-upload"
        (inputs / next(iter(index))).rename(inputs / old)
        (inputs / "index.json").write_text(json.dumps({old: {"uploaded_at": "2026-12-07T17:23:14Z", "state": "done"}}))
        archived = sorted(x.name for x in d.glob("attempt*"))  # the original's interrupted report, archived by the retry
        self._adopt(inputs)
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], new, "the active receipt still names the replacement")
        self.assertTrue(rb.report_of_job(d / "report.json", new), "the passing report was not moved aside")
        self.assertEqual(sorted(x.name for x in d.glob("attempt*")), archived, "nothing further was archived")
        self.assertEqual(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"], new)
        self.assertTrue([e for e in rb.ledger_read("r1") if e["event"] == "adopted" and e["fleet_job_id"] == old], "the older job is still accounted for")

    def _replacement_collected_at(self, at_utc):
        """The interrupted pilot retried, its replacement launched at ``at_utc`` and collected passing; returns (job dir, replacement id, inputs, older id)."""
        with mock.patch.object(rb, "_utc", return_value="2026-12-20T08:00:00Z"):  # the clock the ledger stamps launches with
            self._interrupted_pilot()
        self.mode = "ok"
        with mock.patch.object(rb, "_utc", return_value=at_utc):
            self._retry()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        new = json.loads((d / "job.json").read_text())["job_id"]
        (d / "report.json").write_text(json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": new, "state": "done"}}}))
        rb.ledger_append("r1", {"event": "collected", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": new, "state": "done", "basis": rb.REPORT_BASIS})
        r = next(x for x in rb.plan_requests(MAN) if x["tag"] == "control")
        j = next(x for x in rb.plan_jobs(MAN, r) if x["job"] == "control__tt_-40c")
        inputs, index = self._fleet_inputs(self.td / "staged", [(r, j)])
        old = "klt-sim-older-upload"
        (inputs / next(iter(index))).rename(inputs / old)
        return d, new, inputs, old

    def _restored_receipt_names(self, d, new):
        shutil.rmtree(d)
        self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])
        return json.loads((d / "job.json").read_text())["job_id"]

    def test_an_older_upload_that_may_still_be_running_is_not_adopted_as_history(self):
        """Review of fd2911f0 (1): an older upload the fleet reports ``running`` has no collection or retry guard once recorded as history,
        so the adoption is refused until the job is terminal (or abandoned) and nothing is recorded for it."""
        d, new, inputs, old = self._replacement_collected_at("2026-12-20T08:27:05Z")
        (inputs / "index.json").write_text(json.dumps({old: {"uploaded_at": "2026-12-20T08:27:00Z", "state": "running"}}))
        self._adopt(inputs)
        self.assertEqual(self.last_rc, 1, "an unresolved job fails the adoption so an automated caller stops before retry")
        self.assertFalse([e for e in rb.ledger_read("r1") if e["event"] == "adopted" and e["fleet_job_id"] == old], "a running job is not recorded as history")
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], new)
        (inputs / "index.json").write_text(json.dumps({old: {"uploaded_at": "2026-12-20T08:27:00Z"}}))  # no state at all: just as unknown
        self._adopt(inputs)
        self.assertEqual(self.last_rc, 1)
        self.assertFalse([e for e in rb.ledger_read("r1") if e["event"] == "adopted" and e["fleet_job_id"] == old])
        (inputs / "index.json").write_text(json.dumps({old: {"uploaded_at": "2026-12-20T08:27:00Z", "state": "done"}}))
        self._adopt(inputs)
        self.assertTrue([e for e in rb.ledger_read("r1") if e["event"] == "adopted" and e["fleet_job_id"] == old], "once it is done it is accounted for")

    def test_an_interrupted_upload_inside_its_grace_is_not_adopted_as_history(self):
        """Review of 9e035f87 (1): ``interrupted`` is final only past the request's interruption grace.  A fresh interruption may still be
        restarted by the fleet, so it is not recorded as history; one old enough to retry is."""
        d, new, inputs, old = self._replacement_collected_at("2026-12-20T08:27:05Z")
        fresh = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        (inputs / "index.json").write_text(json.dumps({old: {"uploaded_at": "2026-12-20T08:27:00Z", "state": "interrupted", "updated_at": fresh}}))
        self._adopt(inputs)
        self.assertEqual(self.last_rc, 1, "a fresh interruption fails the adoption")
        self.assertFalse([e for e in rb.ledger_read("r1") if e["event"] == "adopted" and e["fleet_job_id"] == old], "a fresh interruption is not history")
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], new)
        (inputs / "index.json").write_text(json.dumps({old: {"uploaded_at": "2026-12-20T08:27:00Z", "state": "interrupted", "updated_at": "2020-01-01T00:00:00Z"}}))
        self._adopt(inputs)
        self.assertTrue([e for e in rb.ledger_read("r1") if e["event"] == "adopted" and e["fleet_job_id"] == old], "past the grace it is accounted for")

    def test_a_finished_historical_adoption_does_not_block_adopting_a_later_replacement(self):
        """Review of 9e035f87 (2): an older upload recorded as history (``done``) already has its disposition, so a later adoption of the
        replacement for the same job is not refused as 'beside' it."""
        d, new, inputs, old = self._replacement_collected_at("2026-12-20T08:27:05Z")
        (inputs / "index.json").write_text(json.dumps({old: {"uploaded_at": "2026-12-20T08:27:00Z", "state": "done"}}))
        self._adopt(inputs)
        ev = [e for e in rb.ledger_read("r1") if e["event"] == "adopted" and e["fleet_job_id"] == old]
        self.assertTrue(ev and ev[0].get("history_only"))
        later = "klt-sim-later-upload"  # a third upload of the same job, newer than the collected replacement
        shutil.copytree(inputs / old, inputs / later)
        (inputs / "index.json").write_text(json.dumps({old: {"uploaded_at": "2026-12-20T08:27:00Z", "state": "done"},
                                                       later: {"uploaded_at": "2026-12-20T09:00:00Z", "state": "done"}}))
        self._adopt(inputs)
        self.assertTrue([e for e in rb.ledger_read("r1") if e["event"] == "adopted" and e["fleet_job_id"] == later],
                        "the finished historical adoption does not block adopting the later upload")

    def test_adoption_and_restore_order_an_offset_upload_time_chronologically(self):
        """Review of fd2911f0 (2): the replacement launched at 08:27:05Z; an upload stamped 10:27:00+02:00 (08:27:00Z) is five seconds older.
        Adoption keeps the passing receipt and so does the ledger, which a later ``restore`` rebuilds the directory from."""
        d, new, inputs, old = self._replacement_collected_at("2026-12-20T08:27:05Z")
        (inputs / "index.json").write_text(json.dumps({old: {"uploaded_at": "2026-12-20T10:27:00+02:00", "state": "done"}}))
        self._adopt(inputs)
        self.assertEqual(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"], new)
        self.assertTrue(rb.report_of_job(d / "report.json", new))
        self.assertEqual(self._restored_receipt_names(d, new), new, "restore rebuilds the replacement's receipt, not the older upload's")

    def test_an_upload_with_no_time_cannot_displace_the_current_evidence(self):
        """Review of fd2911f0 (2): with no upload time and no ``--launched-at`` the adopted job's order is unknown, so the passing report stays,
        the ledger keeps naming the replacement, and a ``restore`` after the adoption rebuilds the replacement's receipt."""
        d, new, inputs, old = self._replacement_collected_at("2026-12-20T08:27:05Z")
        (inputs / "index.json").write_text(json.dumps({old: {"state": "done"}}))
        archived = sorted(x.name for x in d.glob("attempt*"))
        self._adopt(inputs)
        self.assertTrue(rb.report_of_job(d / "report.json", new), "the passing report was not archived")
        self.assertEqual(sorted(x.name for x in d.glob("attempt*")), archived)
        self.assertEqual(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"], new)
        self.assertEqual(self._restored_receipt_names(d, new), new)

    def test_a_local_rejection_before_the_fleet_call_leaves_no_attempt_to_recover(self):
        real = rb.deck_of
        with mock.patch.object(rb, "deck_of", side_effect=SystemExit("predecessor digest mismatch")):
            self.mode = "ok"
            with self.assertRaises(SystemExit):
                self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r1", "--pilot", "--submit-only", "--wait-for-capacity", "600"])
        self.assertEqual(self.calls, [])
        self.assertEqual(rb.unrecorded_launches(self.td / "r1"), [])  # nothing was marked in flight: nothing reached the fleet
        self.assertEqual(rb.ledger_read("r1"), [])
        with mock.patch.object(rb, "deck_of", side_effect=real):  # the corrected deck: the retry reports nothing uncollected and submits once each
            self._retry()
        self.assertEqual(len(self.calls), len({c for c in self.calls}))
        self.assertEqual(len([e for e in rb.ledger_read("r1") if e["event"] == "launched"]), len(self.calls))
        self.assertFalse([e for e in rb.ledger_read("r1") if e["event"] == "refused"])

    def test_a_lost_receipt_keeps_the_markers_source_and_deck_source(self):
        self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        frozen = {"kind": "frozen", "record": "20261010-222529-41bde9f"}
        self._lost_mark(d, deck_source=frozen)
        rb.reconcile_unrecorded("r1", self.td / "r1")
        ev = rb.ledger_read("r1")[-1]
        self.assertEqual((ev["event"], ev["deck_source"], ev["source"]["sha_full"]), ("refused", frozen, self.GI["sha_full"]))
        self.assertEqual(ev["attempt_id"], "attempt-1")

    def test_an_interruption_between_the_refusal_and_the_markers_removal_records_it_once(self):
        self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        self._lost_mark(d)
        before = len(rb.ledger_read("r1"))
        with mock.patch.object(Path, "unlink", side_effect=RuntimeError("killed before cleanup")):
            with self.assertRaises(RuntimeError):
                rb.reconcile_unrecorded("r1", self.td / "r1")
        self.assertEqual(len(rb.ledger_read("r1")), before + 1)
        self.assertTrue((d / rb.UNRECORDED_NAME).exists())
        rb.reconcile_unrecorded("r1", self.td / "r1")  # the replay finds the attempt's event
        self.assertEqual(len(rb.ledger_read("r1")), before + 1)
        self.assertFalse((d / rb.UNRECORDED_NAME).exists())
        self.assertEqual(len([e for e in rb.ledger_read("r1") if e.get("attempt_id") == "attempt-1"]), 1)

    def test_a_short_write_of_the_marker_keeps_the_previous_complete_one(self):
        self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        self._lost_mark(d)
        prior = (d / rb.UNRECORDED_NAME).read_text()
        real = Path.write_text

        def short(self_, text, *a, **kw):
            real(self_, text[:12], *a, **kw)  # 12 bytes land, then the disk is full
            raise OSError(28, "No space left on device")
        with mock.patch.object(Path, "write_text", short):
            with self.assertRaises(OSError):
                rb.unrecorded_mark(d, "r1", {"tag": "control"}, {"job": "control__tt_-40c"}, "reltol2e-4-klu", 600,
                                   {"exit": 0, "status": "submitted", "job_id": "klt-sim-retry-1"}, self.GI, True, None, "2026-12-20T01:00:00Z", "attempt-1")
        self.assertEqual((d / rb.UNRECORDED_NAME).read_text(), prior)
        self.assertEqual(sorted(p.name for p in d.glob("*.tmp")), [])

    def test_evidence_supplied_later_settles_an_already_recorded_abandonment_once(self):
        self._lost_retry()
        inputs, fid = self._staged()
        seq = next(e["seq"] for e in rb.ledger_read("r1") if e["event"] == "refused" and e["tag"] == "control")
        self._adopt(inputs, "--abandon", fid)  # recorded without the attempt's evidence: held
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        n = len(rb.ledger_read("r1"))
        self._adopt(inputs, "--abandon", fid, "--lost-attempt", str(seq), "--attempt-evidence", "client log names it")
        self.assertEqual(len(rb.ledger_read("r1")), n + 1)
        self.assertFalse(rb.ledger_jobs("r1")[self.KEY]["uncertain"])
        self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [])
        self._adopt(inputs, "--abandon", fid, "--lost-attempt", str(seq), "--attempt-evidence", "client log names it")
        self.assertEqual(len(rb.ledger_read("r1")), n + 1)  # repeating the link writes nothing

    def test_a_link_cannot_settle_an_attempt_without_a_disposition_of_that_job(self):
        self._lost_retry()
        seq = next(e["seq"] for e in rb.ledger_read("r1") if e["event"] == "refused" and e["tag"] == "control")
        rb.ledger_append("r1", {"event": "attempt_bound", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-nowhere",
                                "launched_at": _lost_at("r1", self.KEY), "attempt_seq": seq, "attempt_evidence": "x"})
        self.assertTrue(rb.ledger_jobs("r1")[self.KEY]["uncertain"])

    def test_an_accepted_retry_whose_ledger_write_failed_is_not_replaced_by_the_interrupted_job(self):
        original = self._interrupted_pilot()
        self.mode = "ok"
        with self._failing_ledger():
            self._retry()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        replacement = json.loads((d / "job.json").read_text())["job_id"]
        self.assertEqual(replacement, "klt-sim-retry-1")
        with self._failing_ledger():
            self.assertEqual(rb.restore_needed("r1", self.td / "r1", MAN, "reltol2e-4-klu"), [])
            self.assertEqual(rb.pending_launches("r1", self.td / "r1"), [self.KEY])
        self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], replacement)  # the older ledger did not overwrite the receipt
        attached = []

        def attach(dd, job_id, **kw):
            attached.append(job_id)
            (dd / "report.json").write_text(json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": job_id, "state": "done"}}}))
            return {"job_id": job_id, "exit": 0, "status": "pass"}
        self.write_ok = True
        with mock.patch.object(rb.sim_common, "attach_submitted", side_effect=attach), mock.patch.object(rb.sim_common, "job_status", return_value=None):
            self._main(["restore", "--run-id", "r1", "--variant", "reltol2e-4-klu"])  # reconciles: the ledger now names the replacement
            self._main(["collect", "--run-id", "r1"])
        self.assertEqual(rb.ledger_jobs("r1")[self.KEY]["fleet_job_id"], replacement)
        self.assertEqual(attached, [replacement])  # collected by its actual id, never the interrupted job's
        self.assertNotEqual(original, replacement)

    # ---- Judge findings on #691 (sixth review) ----

    def test_a_confirmed_capacity_refusal_survives_a_receipt_write_that_fails(self):
        """klt answered ``batch_no_capacity`` (the fleet took nothing); the receipt file then could not be written (ENOSPC).  The attempt is
        recorded from klt's answer as a definitive refusal, so the next retry proceeds; an answer with no envelope stays unknown."""
        refusal = json.dumps({"error": {"code": "batch_no_capacity", "message": "no capacity"}})
        for submit_only, receipt in ((True, "job.json"), (False, "report.json")):
            for answer, uncertain in (((("", refusal)), False), ((("", "")), True)):
                with self.subTest(submit_only=submit_only, receipt=receipt, confirmed=not uncertain):
                    run_id = f"r-{receipt[:3]}-{int(not uncertain)}"
                    real_write = Path.write_text
                    fired = []

                    def write(p, text, *a, **k):
                        if p.name.removesuffix(".tmp") == receipt:  # `_write_atomic` writes `<name>.tmp`
                            fired.append(p.name)
                            raise OSError(28, "No space left on device")
                        return real_write(p, text, *a, **k)
                    with self._real_submit(lambda cmd: subprocess.CompletedProcess(cmd, 1, *answer)), mock.patch.object(Path, "write_text", write):
                        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", run_id, "--pilot", "--wait-for-capacity", "600",
                                    *(["--submit-only"] if submit_only else [])])
                    self.assertTrue(fired, "the receipt-write failure was never injected")
                    rb.reconcile_unrecorded(run_id, self.td / run_id)
                    jobs = rb.ledger_jobs(run_id)
                    self.assertTrue(jobs)
                    self.assertEqual({j["uncertain"] for j in jobs.values()}, {uncertain})

    # ---- Judge findings on #691 (seventh review) ----

    def test_a_partial_receipt_write_cannot_make_an_ambiguous_answer_definitive(self):
        """klt answered ``batch_submit_failed`` on stdout and ``batch_no_capacity`` on stderr; only stderr could be written (ENOSPC on the
        receipt).  The full answer is ambiguous, so the attempt stays uncertain and a retry makes no second fleet call, in both modes."""
        ambiguous = json.dumps({"error": {"code": "batch_submit_failed", "message": "x"}})
        capacity = json.dumps({"error": {"code": "batch_no_capacity", "message": "no capacity"}})
        for submit_only, receipt in ((True, "job.json"), (False, "report.json")):
            with self.subTest(submit_only=submit_only):
                run_id = f"r-part-{receipt[:3]}"
                calls = []
                real_write = Path.write_text
                fired = []

                def write(p, text, *a, **k):
                    if p.name.removesuffix(".tmp") == receipt:  # `_write_atomic` writes `<name>.tmp`
                        fired.append(p.name)
                        raise OSError(28, "No space left on device")
                    return real_write(p, text, *a, **k)

                def klt(cmd):
                    calls.append(cmd)
                    return subprocess.CompletedProcess(cmd, 1, ambiguous, capacity)
                flags = ["--pilot", "--wait-for-capacity", "600", *(["--submit-only"] if submit_only else [])]
                with self._real_submit(klt):
                    with mock.patch.object(Path, "write_text", write):
                        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", run_id, *flags])
                    self.assertTrue(fired, "the receipt-write failure was never injected")
                    rb.reconcile_unrecorded(run_id, self.td / run_id)
                    n = len(calls)
                    self.assertTrue(all(j["uncertain"] for j in rb.ledger_jobs(run_id).values()))
                    with self.assertRaises(SystemExit):
                        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", run_id, "--retry-failed", *flags])
                    self.assertEqual(len(calls), n, "the retry submitted a job the fleet may hold")

    # ---- Judge findings on #691 (eighth review) ----

    def test_a_receipt_truncated_by_a_full_disk_never_authorizes_a_second_submission(self):
        """klt answered ``batch_submit_failed`` on stdout and ``batch_no_capacity`` on stderr; the receipt was opened (left empty) and its
        write failed with ENOSPC, then the answer-marker rewrite and the ledger append failed too.  After storage recovers, reconciling the
        in-flight mark must not read the surviving envelope as the whole answer: the job stays pending and a retry makes no fleet call."""
        ambiguous = json.dumps({"error": {"code": "batch_submit_failed", "message": "x"}})
        capacity = json.dumps({"error": {"code": "batch_no_capacity", "message": "no capacity"}})
        for submit_only, receipt in ((True, "job.json"), (False, "report.json")):
            with self.subTest(submit_only=submit_only):
                run_id = f"r-trunc-{receipt[:3]}"
                calls = []
                real_write = Path.write_text
                full = {"on": True}
                fired = []

                def write(p, text, *a, **k):
                    if p.name.removesuffix(".tmp") == receipt:  # `_write_atomic` writes `<name>.tmp`
                        fired.append(p.name)
                        real_write(p, "")  # opened and truncated, then the disk filled
                        raise OSError(28, "No space left on device")
                    if p.name == rb.UNRECORDED_NAME + ".tmp" and '"in_flight": false' in text:
                        raise OSError(28, "No space left on device")  # the answer-marker rewrite
                    return real_write(p, text, *a, **k)

                def klt(cmd):
                    calls.append(cmd)
                    return subprocess.CompletedProcess(cmd, 1, ambiguous, capacity)
                flags = ["--pilot", "--wait-for-capacity", "600", *(["--submit-only"] if submit_only else [])]
                with self._real_submit(klt):
                    with self._failing_ledger(), mock.patch.object(Path, "write_text", write):
                        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", run_id, *flags])
                    self.assertTrue(fired, "the receipt-write failure was never injected")
                    self.write_ok = True  # storage recovered
                    rb.reconcile_unrecorded(run_id, self.td / run_id)
                    n = len(calls)
                    self.assertTrue(all(j["uncertain"] for j in rb.ledger_jobs(run_id).values()))
                    with self.assertRaises(SystemExit):
                        self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", run_id, "--retry-failed", *flags])
                    self.assertEqual(len(calls), n, "the retry submitted a job the fleet may hold")

    def test_a_blocking_job_id_survives_a_report_write_that_fails(self):
        """The fleet accepted a blocking submit (exit 0, report naming ``environment.remote.job_id``); ``report.json`` then could not be
        written.  The ledger keeps the fleet job id, so collect attaches to it and nothing is submitted twice."""
        report = json.dumps({"status": "pass", "corners": [], "environment": {"remote": {"job_id": "job-accepted", "state": "done"}}})
        calls = []
        real_write = Path.write_text

        def write(p, text, *a, **k):
            if p.name.removesuffix(".tmp") == "report.json":  # `_write_atomic` writes `<name>.tmp` then renames
                raise OSError(28, "No space left on device")
            return real_write(p, text, *a, **k)

        def klt(cmd):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, report, "")
        with self._real_submit(klt):
            with mock.patch.object(Path, "write_text", write):
                self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r-jid", "--pilot", "--wait-for-capacity", "600"])
            rb.reconcile_unrecorded("r-jid", self.td / "r-jid")
            ctl = [e for e in rb.ledger_read("r-jid") if e["tag"] == "control" and e["event"] in ("launched", "refused")]
            self.assertTrue(ctl)
            self.assertEqual({e["event"] for e in ctl}, {"launched"})
            self.assertEqual({e["fleet_job_id"] for e in ctl}, {"job-accepted"})
            n = len(calls)
            with self.assertRaises(SystemExit):
                self._main(["run", "--variant", "reltol2e-4-klu", "--run-id", "r-jid", "--retry-failed", "--pilot", "--wait-for-capacity", "600"])
            self.assertEqual(len(calls), n)

    def test_a_restore_planned_before_a_retry_never_replaces_the_retrys_receipt(self):
        """A restore drew its plan (an old refusal), then another process's retry was accepted and wrote its receipt.  Applying the old plan
        must leave the accepted receipt (and the marker) alone."""
        self._interrupted_pilot()
        d = self.td / "r1" / "control" / "control__tt_-40c"
        run_dir = self.td / "r1"
        key = self.KEY
        for fresh_mark in (True, False):
            with self.subTest(marker=fresh_mark):
                accepted = {"schema_version": 1, "status": "submitted", "job_id": "klt-sim-accepted"}
                (d / "job.json").write_text(json.dumps(accepted))
                if fresh_mark:
                    self._lost_mark(d)
                    (d / "job.json").write_text(json.dumps(accepted))
                plan_ev = {"seq": 10 ** 6}  # a plan entry that is no longer what the ledger says
                with mock.patch.object(rb, "deck_of", return_value=""), mock.patch.object(rb, "build_job_request", return_value={}), \
                        mock.patch.object(rb, "restore_needed", return_value=[]):
                    res = rb.restore_apply("r1", run_dir, {}, "reltol2e-4-klu", "", [(key, {"tag": "control"}, {"job": "control__tt_-40c"},
                                                                                       {**plan_ev, "event": "refused", "at_utc": "x", "receipt": None, "fleet_job_id": None})])
                self.assertEqual(res["created"], [], "the restore wrote over a job that moved on")
                self.assertEqual(json.loads((d / "job.json").read_text())["job_id"], "klt-sim-accepted")
                (d / rb.UNRECORDED_NAME).unlink(missing_ok=True)


class ReviewFixes(unittest.TestCase):
    """Judge findings on #691: ambiguous submit errors hold the retry, jobs count against the named predecessor, a true median."""

    def test_only_a_definitive_refusal_clears_the_retry_guard(self):
        td = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, td, ignore_errors=True)
        for code, refused in (("batch_no_capacity", True), ("batch_submit_failed", False)):
            for stream in ("job.json", "klt.stderr"):
                d = td / code / stream
                d.mkdir(parents=True)
                env = json.dumps({"schema_version": 1, "error": {"code": code, "message": "x"}})
                (d / "job.json").write_text(env if stream == "job.json" else "")
                (d / "klt.stderr").write_text(env if stream == "klt.stderr" else "")
                self.assertIs(rb.refused_launch(d), refused, (code, stream))

    def test_a_job_is_matched_against_the_predecessor_digest_not_only_its_own_report(self):
        pred, other = "a" * 64, "b" * 64
        with mock.patch.object(rb, "predecessor_record", return_value={"requests": [{"tag": "t", "netlist_sha256_reported": pred,
                                                                                     "netlist_sha256_submitted": pred}]}), \
                mock.patch.object(rb, "deck_drift", return_value=[]):
            ds = rb.deck_provenance({"kind": "frozen", "record": "r"},
                                    [{"tag": "t", "jobs": [{"job": "j", "netlist_sha256_submitted": other, "netlist_matches_report": True}]}], {"sha_full": "c"})
        self.assertEqual((ds["n_jobs"], ds["n_jobs_matched"], ds["all_match"]), (1, 0, False))

    def _ledger_here(self):
        td = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, td, ignore_errors=True)
        patcher = mock.patch.object(rb, "HERE", td / "here")
        patcher.start()
        self.addCleanup(patcher.stop)
        return td

    def test_an_uncertain_submit_stays_pending_on_a_host_with_no_run_directory(self):
        td = self._ledger_here()
        base = {"tag": "control", "fleet_job_id": None, "submit_mode": "submit-only", "receipt": None}
        rb.ledger_append("r1", {**base, "event": "refused", "job": "control__tt_-40c", "refusal": {"code": "batch_submit_failed", "message": "x", "definitive": False}})
        rb.ledger_append("r1", {**base, "event": "refused", "job": "control__tt_27c", "refusal": {"code": "batch_no_capacity", "message": "x", "definitive": True}})
        rb.ledger_append("r1", {**base, "event": "refused", "job": "control__ss_27c", "refusal": {"code": "batch_submit_failed", "message": "x", "definitive": False}})
        rb.ledger_append("r1", {**base, "event": "launched", "job": "control__ss_27c", "fleet_job_id": "klt-sim-1"})  # another attempt's launch: says nothing about the lost one
        self.assertEqual(rb.pending_launches("r1", td / "r1"), ["control/control__ss_27c", "control/control__tt_-40c"])  # a fresh host: no job.json anywhere
        self.assertEqual({k: s["uncertain"] for k, s in rb.ledger_jobs("r1").items()},
                         {"control/control__tt_-40c": True, "control/control__tt_27c": False, "control/control__ss_27c": True})
        rb.ledger_append("r1", {**base, "event": "abandoned", "job": "control__ss_27c", "fleet_job_id": "klt-sim-lost", "launched_at": _lost_at("r1", "control/control__ss_27c"), **_bind("r1", "control/control__ss_27c")})  # evidence about the fleet's own jobs settles it
        self.assertEqual({k: s["uncertain"] for k, s in rb.ledger_jobs("r1").items()}["control/control__ss_27c"], False)

    def test_an_earlier_report_does_not_resolve_an_uncertain_submit(self):
        # two hosts: host A's retry lost the launch response (definitive=False); host B still holds the earlier report.json
        td = self._ledger_here()
        base = {"tag": "control", "fleet_job_id": None, "submit_mode": "submit-only", "receipt": None}
        rb.ledger_append("r1", {**base, "event": "refused", "job": "control__tt_-40c", "refusal": {"code": "batch_submit_failed", "message": "x", "definitive": False}})
        rb.ledger_append("r1", {**base, "event": "launched", "job": "control__tt_27c", "fleet_job_id": "klt-sim-2"})
        for job, fid in (("control__tt_-40c", "klt-sim-old"), ("control__tt_27c", "klt-sim-2")):
            (td / "r1" / "control" / job).mkdir(parents=True)
            (td / "r1" / "control" / job / "report.json").write_text(json.dumps({"corners": [], "environment": {"remote": {"job_id": fid}}}))
        # the uncertain attempt stays pending beside the earlier report; a launched job whose own report has arrived here is collected
        self.assertEqual(rb.pending_launches("r1", td / "r1"), ["control/control__tt_-40c"])
        # another attempt's definitive refusal (null fleet id too) establishes nothing about the lost one
        rb.ledger_append("r1", {**base, "event": "refused", "job": "control__tt_-40c", "refusal": {"code": "batch_no_capacity", "message": "x", "definitive": True}})
        self.assertEqual(rb.pending_launches("r1", td / "r1"), ["control/control__tt_-40c"])
        rb.ledger_append("r1", {**base, "event": "abandoned", "job": "control__tt_-40c", "fleet_job_id": "klt-sim-lost", "launched_at": _lost_at("r1", "control/control__tt_-40c"), **_bind("r1", "control/control__tt_-40c")})  # the operator's evidence settles it
        self.assertEqual(rb.pending_launches("r1", td / "r1"), [])

    def test_a_report_of_an_earlier_fleet_job_does_not_collect_the_current_launch(self):
        # host B retried an interrupted job as klt-sim-retry-1 (pending in the ledger); host A still holds the first attempt's report
        td = self._ledger_here()
        base = {"tag": "control", "job": "control__tt_-40c", "submit_mode": "submit-only", "receipt": None}
        rb.ledger_append("r1", {**base, "event": "launched", "fleet_job_id": "klt-sim-b11319d6d5ee"})
        rb.ledger_append("r1", {**base, "event": "launched", "fleet_job_id": "klt-sim-retry-1"})
        d = td / "r1" / "control" / "control__tt_-40c"
        d.mkdir(parents=True)
        key = "control/control__tt_-40c"
        for body in ({}, {"corners": []}, {"corners": [], "environment": {"remote": {"job_id": "klt-sim-b11319d6d5ee"}}}):
            (d / "report.json").write_text(json.dumps(body))
            self.assertEqual(rb.pending_launches("r1", td / "r1"), [key], body)  # empty or earlier-attempt reports collect nothing
        (d / "report.json").write_text(json.dumps({"corners": [], "environment": {"remote": {"job_id": "klt-sim-retry-1"}}}))
        self.assertEqual(rb.pending_launches("r1", td / "r1"), [])

    def test_adoption_refuses_a_variant_the_ledger_does_not_record(self):
        td = self._ledger_here()
        rb.ledger_append("r1", {"event": "refused", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": None, "submit_mode": "submit-only",
                                "receipt": None, "solver_variant": "default", "refusal": {"code": "batch_no_capacity", "definitive": True}})
        (td / "jobs").mkdir()
        before = rb.ledger_path("r1").read_bytes()
        with mock.patch.object(rb, "BUILD", td), self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rb.main(["adopt", "--run-id", "r1", "--variant", "reltol2e-4-klu", "--job-inputs", str(td / "jobs"), "--source-sha", "abc1234"])
        self.assertIn("refusing to adopt jobs under another variant", str(cm.exception))
        self.assertEqual(rb.ledger_path("r1").read_bytes(), before)  # ledger intact
        self.assertFalse((td / "r1" / "run.json").exists())
        rb.refuse_ledger_variant_mismatch("r1", "default", "adopt jobs")  # the recorded variant is accepted

    def test_a_legacy_refusal_is_definitive_only_on_its_own_evidence(self):
        td = self._ledger_here()
        base = {"tag": "control", "fleet_job_id": None, "submit_mode": "submit-only", "receipt": None, "event": "refused"}
        rb.ledger_append("r1", {**base, "job": "control__tt_-40c", "refusal": {"code": None, "message": "{'code': 'batch_submit_failed'}"}})  # no flag, no pre-launch code
        # the tail of a truncated envelope, as the 24 committed refusals keep it: the code is the envelope's own field
        rb.ledger_append("r1", {**base, "job": "control__tt_27c", "refusal": {"code": None, "message": 'fleet full (wait budget exhausted)",\n    "code": "batch_no_capacity"\n  }\n}\n'}})
        rb.ledger_append("r1", {**base, "job": "control__ss_27c", "refusal": {"code": "batch_no_capacity", "message": "x"}})
        # a different code whose prose merely mentions an earlier capacity refusal: ambiguous, never definitive
        rb.ledger_append("r1", {**base, "job": "control__ff_27c", "refusal": {"code": None, "message": 'lost the response after an earlier batch_no_capacity",\n    "code": "batch_submit_failed"\n  }\n}\n'}})
        rb.ledger_append("r1", {**base, "job": "control__sf_27c", "refusal": {"code": None, "message": "error: batch_no_capacity (fleet full)"}})  # prose only, no code field
        self.assertEqual({k: s["uncertain"] for k, s in rb.ledger_jobs("r1").items()},
                         {"control/control__tt_-40c": True, "control/control__tt_27c": False, "control/control__ss_27c": False,
                          "control/control__ff_27c": True, "control/control__sf_27c": True})
        self.assertEqual(rb.pending_launches("r1", td / "r1"), ["control/control__ff_27c", "control/control__sf_27c", "control/control__tt_-40c"])

    def test_restore_of_a_refusal_only_ledger_keeps_the_launch_variant(self):
        td = self._ledger_here()
        rb.ledger_append("r1", {"event": "refused", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": None, "submit_mode": "submit-only", "receipt": None,
                                "solver_variant": "reltol2e-4-klu", "refusal": {"code": "batch_no_capacity", "definitive": True}})
        man = rb.sim_common.load_manifest(rb.MANIFEST)
        quiet = [mock.patch.object(rb, "restore_grades", return_value=[]), mock.patch.object(rb, "restore_cost_projections", return_value=[]),
                 mock.patch.object(rb.sim_common, "klt_version", return_value="klt test")]  # _run_json_from_ledger falls back to `klt --version`; no klt on the self-checks runner
        for q in quiet:
            q.start()
            self.addCleanup(q.stop)
        with self.assertRaises(SystemExit) as cm:  # another variant would send a different deck under the same run id
            rb.restore_run("r1", td / "other", man, "default")
        self.assertIn("reltol2e-4-klu", str(cm.exception))
        self.assertFalse((td / "other" / "run.json").exists())
        res = rb.restore_run("r1", td / "same", man, "reltol2e-4-klu")
        self.assertEqual((res["run_json"] or {}).get("solver_variant"), "reltol2e-4-klu")
        self.assertEqual(json.loads((td / "same" / "run.json").read_text())["solver_variant"], "reltol2e-4-klu")

    def test_matching_decks_do_not_claim_the_pdk_is_the_only_variable(self):
        ds = {"record": "r", "n_jobs_matched": 1, "n_jobs": 1, "n_requests_matched": 1, "n_requests": 1, "all_match": True, "predecessor_simulation_commit": "c",
              "live_tree_differences": [], "predecessor_toolchain": {"fleet_ngspice": "ngspice-46", "fleet_runner_klt": "0.5.0"}}
        text = " ".join(rb.frozen_deck_lines(ds))
        self.assertNotIn("is the only variable.", text)
        self.assertIn("not shown to be the only one", text)
        self.assertIn("ngspice-46", text)
        self.assertIn("0.5.0", text)

    def test_adoption_checks_refusals_when_it_picks_the_deck_source(self):
        td = self._ledger_here()
        rb.ledger_append("r1", {"event": "refused", "tag": "control", "job": "control__tt_-40c", "fleet_job_id": None, "submit_mode": "submit-only",
                                "receipt": None, "refusal": {"code": "batch_no_capacity", "definitive": True}})  # a live-deck refusal: no deck_source
        (td / "jobs").mkdir()
        with mock.patch.object(rb, "BUILD", td), self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rb.main(["adopt", "--run-id", "r1", "--variant", "default", "--decks-from", "20261010-222529-41bde9f", "--job-inputs", str(td / "jobs"), "--source-sha", "abc1234"])
        self.assertIn("one deck source per run", str(cm.exception))

    def test_a_failed_deck_check_is_not_reported_as_a_pdk_only_comparison(self):
        ds = {"record": "r", "n_jobs_matched": 0, "n_jobs": 1, "n_requests_matched": 0, "n_requests": 1, "all_match": False, "predecessor_simulation_commit": "c",
              "live_tree_differences": [], "requests": {"t": {"jobs": {"j": {"matches_predecessor": False}}}}}
        text = " ".join(rb.frozen_deck_lines(ds))
        self.assertIn("0 of 1 job(s)", text)
        self.assertIn("t/j", text)
        self.assertNotIn("byte-for-byte: 0", text)
        self.assertIn("NOT established", text)
        self.assertNotIn("is the only variable.", text.replace("is NOT established", ""))

    def test_a_self_test_supersedes_only_a_self_test_record(self):
        td = self._ledger_here()
        (td / "here" / "records").mkdir(parents=True)
        (td / "here" / "records" / "grid.json").write_text(json.dumps({"record_id": "grid", "requests": [], "summary": {}}))
        with mock.patch.object(rb, "source_state", return_value={**JobSplit.GI, "sha": "f80b0ff"}), self.assertRaises(SystemExit) as cm:
            rb.cmd_selftest(mock.Mock(author="t", supersedes="grid"))
        self.assertIn("not a checker self-test record", str(cm.exception))
        self.assertEqual(list((td / "here" / "records").glob("*selftest*")), [])

    def test_the_median_of_two_deltas_is_their_mean(self):
        self.assertEqual(rb.statistics.median(v for v in (0, 10)), 5)


class Requalification(unittest.TestCase):
    """``record --supersedes``: the predecessor mapped against this record point by point (issue #680).

    Old/new verdicts, old/new measured values and their deltas per (request, corner); a verdict counts as
    changed only when both sides were graded, a successor point that was not graded is ``lost`` (listed,
    never dropped), and a broken join refuses exactly as the companion comparison does.
    """

    PRED = "20261010-222529-41bde9f"

    @staticmethod
    def _pt(tag, cid, outcome, t_release=None, vdd_assert=None, n_assert=None, phys=None, runtime=10.0, job_id="klt-sim-old"):
        check = {"resetn": {"t_release_s": t_release, "vdd_at_assert_v": vdd_assert, "n_assert": n_assert}, "fail_codes": [],
                 "physical": {"ok": phys}} if outcome not in ("NOT_COVERED", "ERROR") else None
        return {"tag": tag, "id": cid, "outcome": outcome, "runtime_s": runtime, "check": check, "job_id": job_id}

    def test_join_deltas_and_summary(self):
        src = {"record_id": self.PRED, "requests": [{"tag": "control", "job_id": "klt-sim-old"}], "points": [
            self._pt("control", "tt_27c_3.30v", "PASS", None, None, 0, True, 95.0),
            self._pt("control", "ss_-40c_2.97v", "NONPHYSICAL", 0.012785, 2.272, 1, False, 101.0),
            self._pt("cube_v2_h1em05_f2000_r10000", "ff_125c_2.97v", "FAIL", 0.01269, 2.449, 1, True, 88.0)]}
        new = [{"tag": "control", "id": "tt_27c_3.30v", "outcome": "PASS", "runtime_s": 6.0, "check": {"resetn": {"t_release_s": None, "vdd_at_assert_v": None, "n_assert": 0}, "fail_codes": [], "physical": {"ok": True}}, "job": "control__tt_27c-125c", "job_id": "klt-sim-new"},
               self._pt("control", "ss_-40c_2.97v", "PASS", 0.0127905, 2.2705, 1, True, 6.5, "klt-sim-new"),
               self._pt("cube_v2_h1em05_f2000_r10000", "ff_125c_2.97v", "ERROR", runtime=None, job_id=None)]
        reqs = [{"tag": "control", "job_id": ["klt-sim-new"]}, {"tag": "cube_v2_h1em05_f2000_r10000", "job_id": None}]
        rq = rb.build_requalification(src, new, reqs)
        self.assertEqual((rq["predecessor_record"], rq["points_compared"]), (self.PRED, 3))
        self.assertEqual(rq["transition_matrix"], {"PASS": {"PASS": 1}, "NONPHYSICAL": {"PASS": 1}, "FAIL": {"ERROR": 1}})
        by = {(r["tag"], r["id"]): r for r in rq["rows"]}
        self.assertEqual((by[("control", "tt_27c_3.30v")]["verdict_changed"], by[("control", "tt_27c_3.30v")]["delta"]), (False, {"n_assert": 0}))
        ch = by[("control", "ss_-40c_2.97v")]
        self.assertTrue(ch["verdict_changed"])
        self.assertAlmostEqual(ch["delta"]["t_release_s"], 5.5e-6)
        self.assertAlmostEqual(ch["delta"]["vdd_at_assert_v"], -0.0015)
        self.assertEqual((ch["predecessor_job_id"], ch["successor_job_id"]), ("klt-sim-old", "klt-sim-new"))
        lost = by[("cube_v2_h1em05_f2000_r10000", "ff_125c_2.97v")]
        self.assertEqual((lost["verdict_changed"], lost["successor_lost"], lost["delta"]), (False, True, {}))
        self.assertEqual((rq["n_verdict_changed"], rq["verdict_changed"]), (1, ["control/ss_-40c_2.97v"]))
        self.assertEqual((rq["n_successor_lost"], rq["successor_lost"]), (1, ["cube_v2_h1em05_f2000_r10000/ff_125c_2.97v"]))
        self.assertEqual(rq["physicality_changed"], ["control/ss_-40c_2.97v"])
        d = rq["measured_deltas"]["t_release_s"]
        self.assertEqual((d["n"], d["max_abs_at"]), (1, "control/ss_-40c_2.97v"))
        self.assertAlmostEqual(d["max_abs_delta"], 5.5e-6)
        rq["successor"] = {**rq["predecessor"], "record_id": "new-record"}  # cmd_record adds this record's own side
        md = "\n".join(rb.render_requalification_md(rq))
        self.assertIn("## Predecessor-to-successor mapping", md)
        self.assertIn("| NONPHYSICAL | 1 | 0 | 0 | 0 | 0 | 0 |", md)  # columns follow OUTCOMES: the one NONPHYSICAL point became PASS
        self.assertIn("| FAIL | 0 | 0 | 1 | 0 | 0 | 0 |", md)
        self.assertIn("control/ss_-40c_2.97v", md)

    def test_a_split_request_keeps_each_points_own_predecessor_job(self):
        def pt(cid, job, jid):
            return {**self._pt("cube", cid, "PASS", job_id=jid), "job": job}
        src = {"record_id": "p", "requests": [{"tag": "cube", "job_id": ["j1", "j2"]}],
               "points": [pt("tt_27c_3.30v", "cube__tt", "j1"), pt("ss_27c_3.30v", "cube__ss", "j2"), pt("ff_27c_3.30v", "cube__ff", None)]}
        rq = rb.build_requalification(src, src["points"], [{"tag": "cube", "job_id": ["j1", "j2"]}])
        got = {r["id"]: (r["predecessor_job_id"], r["successor_job_id"]) for r in rq["rows"]}
        self.assertEqual(got, {"tt_27c_3.30v": ("j1", "j1"), "ss_27c_3.30v": ("j2", "j2"), "ff_27c_3.30v": (None, None)})

    def test_broken_joins_refuse(self):
        src = {"record_id": "p", "points": [self._pt("control", "tt_27c_3.30v", "PASS"), self._pt("control", "ss_27c_3.30v", "PASS")]}
        with self.assertRaises(SystemExit) as cm:  # a successor point the predecessor never measured
            rb.build_requalification(src, [self._pt("control", "tt_27c_3.30v", "PASS"), self._pt("control", "ff_27c_3.30v", "PASS")], [])
        self.assertIn("absent from the predecessor record", str(cm.exception))
        with self.assertRaises(SystemExit) as cm:  # a predecessor point with no successor row: the declared matrix changed
            rb.build_requalification(src, [self._pt("control", "tt_27c_3.30v", "PASS")], [])
        self.assertIn("no successor row", str(cm.exception))
        with self.assertRaises(SystemExit):
            rb.build_requalification({"record_id": "p", "points": [self._pt("control", "tt_27c_3.30v", "PASS")] * 2}, [], [])

    def _env(self, td):
        build, here = td / "build", td / "here"
        (build / "run1").mkdir(parents=True)
        here.mkdir()
        (build / "run1" / "run.json").write_text(json.dumps({"klt_client": "test", "source": {"dirty": False, "sha_full": "a" * 40}, "run_id": "run1"}))
        return build, here

    NS = dict(run_id="run1", variant=None, compare_source=None, notes_file=None, author="t", allow_dirty=False, allow_deck_drift=False)

    def test_record_superseding_a_predecessor_carries_the_mapping(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            build, here = self._env(td)
            pts = [self._pt(r["tag"], rb.corner_id(*c), "PASS", None, None, 0, True, 95.0) for r in rb.plan_requests(MAN) for c in rb.corners_of(MAN)]
            pts[0] = self._pt(pts[0]["tag"], pts[0]["id"], "NONPHYSICAL", 0.012785, 2.272, 1, False, 101.0)  # the whole declared grid, one NONPHYSICAL
            pred = {"record_id": self.PRED, "pdk": {"pinned_commit": "d" * 40, "installed_commit": "d" * 40}, "git": {"sha_full": "c" * 40},
                    "run_source": {"sha_full": "b" * 40}, "run_meta": {"run_id": "fleet2"}, "links": {"corners_dir": str(td / "nope")},
                    "summary": {"total": {"PASS": 944, "NONPHYSICAL": 1}}, "requests": [], "points": pts}
            (here / "records").mkdir()
            (here / "records" / f"{self.PRED}.json").write_text(json.dumps(pred))
            gi = {**JobSplit.GI, "sha": "f80b001"}
            ns = mock.Mock(**{**self.NS, "supersedes": self.PRED})
            with mock.patch.object(rb, "BUILD", build), mock.patch.object(rb, "HERE", here), mock.patch.object(rb, "source_state", return_value=gi), \
                    mock.patch.object(rb, "deck_drift", return_value=[]), mock.patch.object(rb, "_git", return_value=None), _fake_store(), \
                    mock.patch.object(rb.evidence_store, "STAGE_ROOT", td / "stage"):
                self.assertEqual(rb.cmd_record(ns), 0)
            new = next(p for p in (here / "records").iterdir() if p.stem != self.PRED)
            rec = json.loads(new.with_suffix(".json").read_text())
            rq = rec["requalification"]
            self.assertEqual((rec["supersedes"], rq["predecessor_record"], rq["points_compared"]), (self.PRED, self.PRED, 945))
            self.assertEqual((rq["n_verdict_changed"], rq["n_successor_lost"]), (0, 945))  # nothing reached the fleet here: every point is lost, not changed
            self.assertEqual(rq["transition_matrix"], {"PASS": {"NOT_COVERED": 944}, "NONPHYSICAL": {"NOT_COVERED": 1}})
            self.assertEqual(rq["predecessor"]["pinned_commit"], "d" * 40)
            self.assertEqual(rq["predecessor"]["runner_pdk"]["fleet_matches_pin"], "not-reported")  # klt 0.5.0 runners carried no stamp; no committed report here
            self.assertEqual(rq["successor"]["record_id"], rec["record_id"])
            self.assertEqual(rq["exceeded_original_tolerance"], [])
            self.assertIn("no numeric tolerance", rq["tolerance_statement"])
            self.assertIsNone(rec["deck_source"])  # netlisted from this tree: said so in the mapping
            md = new.with_suffix(".md").read_text()
            self.assertIn("## Predecessor-to-successor mapping (supersedes predecessor record", md)
            self.assertIn(f"`{self.PRED}`", md)
            self.assertIn("**Lost**: 945 predecessor-graded point(s) the successor did not grade", md)
            self.assertIn("decks netlisted from this tree, not frozen from the predecessor", md)
            self.assertIn("**Exceeded original tolerance**: none.", md)
            rb.render_md(rec)
            # a predecessor without a .json twin cannot be mapped: refused, nothing written
            (here / "records" / "20261010-130609-db29746-fleet-timeout.json").unlink(missing_ok=True)
            ns = mock.Mock(**{**self.NS, "supersedes": "20261010-130609-db29746-fleet-timeout"})
            gi = {**gi, "sha": "f80b003"}  # its own record id: the first record of this test is already on disk
            with mock.patch.object(rb, "BUILD", build), mock.patch.object(rb, "HERE", here), mock.patch.object(rb, "source_state", return_value=gi), \
                    mock.patch.object(rb, "deck_drift", return_value=[]), _fake_store(), mock.patch.object(rb.evidence_store, "STAGE_ROOT", td / "stage"), \
                    self.assertRaises(SystemExit) as cm:
                rb.cmd_record(ns)
            self.assertIn(".json twin", str(cm.exception))

    def test_selftest_superseding_its_predecessor_maps_each_case(self):
        with tempfile.TemporaryDirectory() as td:
            here = Path(td) / "here"
            here.mkdir()
            old_cases = [{"case": r["case"], "expected_verdict": r["expected_verdict"], "verdict": r["verdict"] if r["case"] != "recovery_ok" else "FAIL", "fail_codes": ["no_recovery"], "ok": r["case"] != "recovery_ok"}
                         for r in bc.run_selftest()]
            old = {"record_id": "20261010-222928-0265c45-checker-selftest", "timestamp": "2026-10-10T22:29:28Z", "author": "ci@loom.test",
                   "git": {"sha": "0265c45"}, "cases": old_cases, "overall_pass": False,
                   "kind": "brown-out checker self-test (synthetic behavioural stand-ins, no simulation)"}
            (here / "records").mkdir()
            (here / "records" / f"{old['record_id']}.json").write_text(json.dumps(old))
            gi = {**JobSplit.GI, "sha": "f80b002"}
            ns = mock.Mock(author="t", supersedes=old["record_id"])
            with mock.patch.object(rb, "HERE", here), mock.patch.object(rb, "source_state", return_value=gi):
                self.assertEqual(rb.cmd_selftest(ns), 0)
            written = next((here / "records").glob(f"*-{gi['sha']}-checker-selftest.json"))
            doc = json.loads(written.read_text())
            self.assertEqual((doc["supersedes"], doc["predecessor"]["record_id"], doc["predecessor"]["overall_pass"]), (old["record_id"], old["record_id"], False))
            row = next(c for c in doc["cases"] if c["case"] == "recovery_ok")
            self.assertEqual((row["predecessor_verdict"], row["same_verdict"]), ("FAIL", False))
            self.assertTrue(all(c["same_verdict"] for c in doc["cases"] if c["case"] != "recovery_ok"))
            md = written.with_suffix(".md").read_text()
            self.assertIn("| case | predecessor | expected | got |", md)
            self.assertIn("| recovery_ok | FAIL | PASS | PASS |", md)
            self.assertIn(f"- **Supersedes**: {old['record_id']}", md)


if __name__ == "__main__":
    unittest.main(verbosity=1)
