#!/usr/bin/env python3
"""Targeted tests for sim/glitch-top (issue #117).  No simulation, standard library only.

    python3 -I sim/glitch-top/selftest/test_glitch.py
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import gzip
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import glitch_checker as gc  # noqa: E402
import run_glitch_campaign as rg  # noqa: E402

MAN = json.loads((HERE.parent / "experiment.json").read_text())
A, B = gc.CLASS_A, gc.CLASS_B

# cmd_record resolves the host PDK only to stamp provenance; CI runners have no PDK, so the record
# tests substitute a fixed stand-in (a plain object: the record JSON serialises these fields).
FAKE_PDK = SimpleNamespace(variant="sky130A", installed_commit="0" * 40, matches_pin=True)


def _no_host_pdk():
    return mock.patch.object(rg.cr, "resolve_pdk", return_value=FAKE_PDK)


def _fake_store():
    """Hermetic stand-in for the artifact store: no broker, no klt. The fail-closed behavior itself
    is tested separately (test_record_fails_closed_without_broker) against the real preflight."""
    def store(bench, record_id, stage_dir):
        return (rg.REPO_ROOT / "manifests" / "artifacts" / f"{bench}-{record_id}.manifest.json",
                rg.REPO_ROOT / "manifests" / "artifacts" / f"{bench}-{record_id}.summary.md")
    stack = contextlib.ExitStack()
    stack.enter_context(mock.patch.object(rg.evidence_store, "preflight_or_exit", return_value=None))
    stack.enter_context(mock.patch.object(rg.evidence_store, "store_or_exit", side_effect=store))
    return stack


def _replaced(path: Path, *bodies):
    """A patch under which reading `path` hands out `bodies` one read at a time (the last one on every later read): a report that a
    collect replaces between two reads.  A body that is an exception is raised instead (the report archived for a new attach).  Every
    other file reads as it is.  ``patch, reads = _replaced(p, a, b)``; under ``patch``, ``reads`` lists each read of `path` in order."""
    read, reads = Path.read_text, []

    def read_text(self, *a, **kw):
        if self != path:
            return read(self, *a, **kw)
        reads.append(self)
        body = bodies[min(len(reads), len(bodies)) - 1]
        if isinstance(body, BaseException):
            raise body
        return body

    return mock.patch.object(Path, "read_text", read_text), reads


def _attributable_request(run_dir: Path, r: dict, wave: Path, *, netlist_on_disk=True, corner_temp=27.0) -> None:
    """One class-A request whose report carries a single tt/3.3 V corner with `wave` on disk, beside the submitted
    netlist and the corner deck that make it attributable -- or not, per the flags."""
    d = run_dir / r["tag"]
    d.mkdir()
    netlist = rg.build_netlist("* head\n", r)
    if netlist_on_disk:
        (d / "netlist.spice").write_text(netlist)
    (d / "ng.log").write_text("ngspice-46 done\n")
    (d / "corner.spice").write_text(f".lib /opt/pdk/sky130A/libs.tech/combined/sky130.lib.spice tt\n.temp {corner_temp:g}\n.include netlist.spice\n")
    (d / "report.json").write_text(json.dumps({
        "status": "ok", "environment": {"netlist_sha256": hashlib.sha256(netlist.encode()).hexdigest(), "request_id": "req-1"},
        "corners": [{"process": "tt", "supply_v": {"vset": 3.3}, "temperature_c": 27.0, "status": "ok", "runtime_s": 1.0,
                     "artifacts": {"waveform": str(wave), "log": str(d / "ng.log"), "deck": str(d / "corner.spice")}, "diagnostics": [], "measurements": []}]}))


class CheckerCases(unittest.TestCase):
    def test_every_synthetic_case(self):
        for r in gc.run_selftest():
            with self.subTest(r["case"]):
                self.assertTrue(r["ok"], r)

    def test_case_coverage_matches_issue_test_plan(self):
        names = {r["case"] for r in gc.run_selftest()}
        for need in ("A_rejected_pulse", "A_required_assertion_recovers", "A_missed_assertion", "A_unwanted_assertion", "A_premature_release",
                     "A_multiple_releases_chatter", "A_sparse_samples", "A_unsettled_baseline", "A_nonphysical_node", "A_missing_current_channel",
                     "A_control_ok", "B_required_assertion_recovers", "B_missed_assertion", "B_premature_release", "B_multiple_releases_chatter",
                     "B_sparse_samples", "B_unsettled_baseline", "B_rail_collapse_nonphysical", "B_missing_waveform_channel", "B_control_ok"):
            self.assertIn(need, names)

    def test_committed_fixtures_regrade_from_disk(self):
        for name, cls, want in (("A_required_assertion_recovers", A, "PASS"), ("A_missed_assertion", A, "FAIL"), ("B_required_assertion_recovers", B, "PASS")):
            with gzip.open(HERE / f"{name}.wave.json.gz", "rt") as fh:
                doc = json.load(fh)
            cols = {v["name"]: [row[i] for row in doc["points"]] for i, v in enumerate(doc["variables"])}
            for n in gc.PHYS_NODES:
                cols.setdefault(n, [0.5] * len(cols["time"]))
            for s in gc.I_SINKS:
                cols.setdefault(s, [1e-6] * len(cols["time"]))
            self.assertEqual(gc.analyze(cls, cols, 3.3, doc["stimulus"], gc.T_OBS_REF)["verdict"], want, name)

    def test_no_waveform_is_error_and_nonphysical_cannot_pass(self):
        self.assertEqual(gc.analyze(A, None, 3.3, gc.REF_A, gc.T_OBS_REF)["verdict"], "ERROR")
        self.assertEqual(gc.analyze(B, None, 3.3, gc.REF_B, gc.T_OBS_REF)["verdict"], "ERROR")
        w, st = gc.synth_a(bad_node=("v(xdut.xtemp.nb)", -50.0))
        self.assertEqual(gc.analyze(A, w, 3.3, st, gc.T_OBS_REF)["verdict"], "NONPHYSICAL")

    def test_wrong_bias_sign_is_nonphysical_in_both_classes(self):
        w, st = gc.synth_a()
        w[gc.I_DELIVERED] = [-x for x in w[gc.I_DELIVERED]]
        self.assertEqual(gc.analyze(A, w, 3.3, st, gc.T_OBS_REF)["verdict"], "NONPHYSICAL")
        w, st = gc.synth_b()
        w[gc.I_DELIVERED] = [-x for x in w[gc.I_DELIVERED]]
        self.assertEqual(gc.analyze(B, w, 3.3, st, gc.T_OBS_REF)["verdict"], "NONPHYSICAL")

    def test_rejected_vs_required_expectations_are_distinct(self):
        self.assertEqual(gc.expectation_a(10e-6, False), "rejection")
        self.assertEqual(gc.expectation_a(300e-6, False), "assertion_optional")
        self.assertEqual(gc.expectation_a(2e-3, False), "assertion_required")
        self.assertEqual(gc.expectation_a(0.0, True), "no_glitch")

    def test_class_a_pass_requires_bias_current_and_injection_channels(self):
        w, st = gc.synth_a(st=dict(gc.REF_A, tw=2e-3))
        res = gc.analyze(A, w, 3.3, st, gc.T_OBS_REF)
        self.assertEqual(res["verdict"], "PASS")
        self.assertGreater(res["delivered_bias"]["baseline_a"], 0)
        self.assertGreater(res["injection"]["peak_injected_current_a"], 0)
        self.assertTrue(res["injection"]["exercised"])

    def test_stimulus_drive_mismatch_is_unresolved(self):
        w, st = gc.synth_a(st=dict(gc.REF_A, tw=2e-3))
        w[gc.V_GINJ] = [0.0] * len(w["time"])  # the sampled drive does not match the declared trapezoid
        self.assertEqual(gc.analyze(A, w, 3.3, st, gc.T_OBS_REF)["verdict"], "UNRESOLVED")


def _ref_compress(w, with_inj):
    """Frozen selection semantics of glitch_checker.compress() before its six shared columns moved to bc.trace_setup
    (pre-#826): time, VDD, RESETn, POR_RAW, the IBIAS node and the delivered bias, then -- with_inj -- the injection
    drive and current.  A row is kept when a voltage moved >= 2 mV, a current >= 2 % of its peak absolute value (1e-12 A
    when it carries none), the drive >= 0.01, or 1 ms elapsed."""
    cols = [w["time"], w["v(vdd)"], w["v(resetn)"], w["v(xdut.por_raw)"], w["v(xdut.ibias)"], list(w[gc.I_DELIVERED])]
    if with_inj:
        cols += [list(w[gc.V_GINJ]), list(w[gc.I_INJ])]
    th = [None, 2e-3, 2e-3, 2e-3, 2e-3, 0.02 * max(abs(x) for x in cols[5]) or 1e-12]
    if with_inj:
        th += [0.01, 0.02 * max(abs(x) for x in cols[7]) or 1e-12]
    return rg.sim_common.decimate(cols, 1e-3, th)


def _flat(n=4000):
    """A wave whose six shared columns sit still on a 10 us grid: nothing but the ends and the 1 ms anchors is kept."""
    return {"time": [i * 10e-6 for i in range(n)], "v(vdd)": [3.3] * n, "v(resetn)": [3.3] * n, "v(xdut.por_raw)": [3.3] * n,
            "v(xdut.ibias)": [0.85] * n, gc.I_DELIVERED: [5e-6] * n, gc.V_GINJ: [0.0] * n, gc.I_INJ: [0.0] * n}


class StoredTrace(unittest.TestCase):
    """What gets committed (issue #826): the six columns and triggers both trace kinds share are built once, in
    bc.trace_setup; this checker's entry appends its injection columns behind them, so an injection-only move keeps its row."""

    def _waves(self):
        """Every synthetic case of both checkers except the four with a missing channel, constructed zero / signed currents, and the committed fixtures."""
        for name, (build, _, _) in gc.bc.selftest_cases().items():
            if name != "missing_current_channel":
                yield f"brownout:{name}", build()[0]
        for name, (_, build, _, _) in gc.selftest_cases().items():
            if "missing" not in name:
                yield f"glitch:{name}", build()[0]
        w, _ = gc.synth_a(st=dict(gc.REF_A, tw=2e-3))
        k = len(w["time"])
        yield "glitch:zero_currents", {**w, gc.I_DELIVERED: [0.0] * k, gc.I_INJ: [0.0] * k}
        yield "glitch:signed_currents", {**w, gc.I_DELIVERED: [-x for x in w[gc.I_DELIVERED]], gc.I_INJ: [-x for x in w[gc.I_INJ]]}
        # slow moves on a 10 us grid, so each trigger decides on its own: VDD 1.4 mV per sample (every second sample);
        # then VDD still while the delivered bias loses 1.2 % of its peak, the drive climbs 0.003 and a signed injection
        # current grows 1e-6 per sample
        ramp = _flat(100)
        ramp["v(vdd)"] = [3.3 - 1.4e-3 * i for i in range(100)]
        yield "glitch:slow_vdd_ramp", ramp
        ramp = _flat(100)
        ramp[gc.I_DELIVERED], ramp[gc.V_GINJ], ramp[gc.I_INJ] = [5e-6 * (1 - 0.012 * i) for i in range(100)], [0.003 * i for i in range(100)], [-1e-6 * i for i in range(100)]
        yield "glitch:slow_current_ramps", ramp
        for p in sorted(HERE.glob("*.wave.json.gz")):
            with gzip.open(p, "rt") as fh:
                doc = json.load(fh)
            cols = {v["name"]: [row[i] for row in doc["points"]] for i, v in enumerate(doc["variables"])}
            for n in gc.PHYS_NODES:
                cols.setdefault(n, [0.5] * len(cols["time"]))
            for s in gc.I_SINKS:
                cols.setdefault(s, [1e-6] * len(cols["time"]))
            yield f"fixture:{p.name}", cols

    def test_selection_is_the_frozen_six_columns_plus_injection(self):
        for label, w in self._waves():
            for with_inj in ((False, True) if gc.I_INJ in w else (False,)):  # the injection columns exist on class-A waves only
                with self.subTest(label, with_inj=with_inj):
                    self.assertEqual(gc.compress(w, with_inj), _ref_compress(w, with_inj))

    def test_without_injection_the_glitch_trace_is_the_brown_out_trace(self):
        for label, w in self._waves():
            with self.subTest(label):
                self.assertEqual(gc.compress(w, False), gc.bc.compress(w))

    def test_an_injection_only_move_keeps_its_full_row(self):
        w = _flat()
        k = 2007  # not a multiple of 100: no 1 ms anchor falls on it
        anchors = [r[0] for r in gc.compress(w, True)]
        self.assertEqual((len(anchors), anchors[0], anchors[-1]), (41, 0.0, w["time"][-1]))
        for col, move in ((gc.V_GINJ, 0.01), (gc.I_INJ, 2e-5)):  # the drive exactly at its trigger; a lone current step is its own peak
            with self.subTest(col=col, move=move):
                w[col][k] = move
                rows = gc.compress(w, True)
                moved = [r for r in rows if r[6] or r[7]]
                self.assertEqual([r[0] for r in moved], [w["time"][k]])
                self.assertEqual(moved[0][6:], [w[gc.V_GINJ][k], w[gc.I_INJ][k]])  # the row carries both injection columns
                self.assertEqual([r[0] for r in rows if r[0] not in anchors][:2], [w["time"][k], w["time"][k + 1]])  # and the step back to 0 after it
                w[col][k] = 0.0
        w[gc.I_INJ][10] = 1e-3  # a peak elsewhere lifts the current trigger to 2e-5: both moves below their triggers keep nothing
        w[gc.V_GINJ][k], w[gc.I_INJ][k] = 0.0099, 1e-5
        kept = [r[0] for r in gc.compress(w, True)]
        self.assertEqual([t for t in kept if t not in anchors][:2], [w["time"][10], w["time"][11]])  # the peak's rise and fall only
        self.assertNotIn(w["time"][k], kept)

    def test_a_zero_current_column_keeps_no_row(self):
        w = _flat()
        w[gc.I_DELIVERED] = [0.0] * len(w["time"])
        for with_inj in (False, True):
            rows = gc.compress(w, with_inj)
            self.assertEqual((len(rows), rows[0][0], rows[-1][0]), (41, 0.0, w["time"][-1]))  # a 0 A trigger would keep all 4000

    def test_a_missing_stored_channel_is_refused_by_both_entries(self):
        for name, with_inj in (("A_missing_current_channel", True), ("A_missing_injection_channel", True), ("B_missing_waveform_channel", False)):
            w, _ = gc.selftest_cases()[name][1]()
            with self.subTest(name), self.assertRaises(KeyError):
                gc.compress(w, with_inj)
        w, _ = gc.bc.selftest_cases()["missing_current_channel"][0]()
        with self.assertRaises(KeyError):
            gc.bc.compress(w)


class StimulusConstruction(unittest.TestCase):
    st = dict(rup=1e5, t0=8e-3, te=20e-6, tw=200e-6, rinj=1e3, gen=1)

    def test_trapezoid_flat_width_and_edges(self):
        s, t0, te, tw = self.st, self.st["t0"], self.st["te"], self.st["tw"]
        self.assertEqual(gc.g_expected(t0 - 1e-6, s), 0.0)
        self.assertAlmostEqual(gc.g_expected(t0 + te / 2, s), 0.5)
        self.assertAlmostEqual(gc.g_expected(t0 + te + tw / 2, s), 1.0)
        self.assertAlmostEqual(gc.g_expected(t0 + te + tw + te / 2, s), 0.5)
        self.assertEqual(gc.g_expected(t0 + 2 * te + tw + 1e-6, s), 0.0)
        tl = gc.timeline_a(s)
        self.assertAlmostEqual(tl["t_end"] - t0, tw + 2 * te)
        self.assertAlmostEqual(tl["fwhm"], tw + te)

    def test_width_and_edge_are_independent_axes(self):
        a = gc.timeline_a(self.st)
        b = gc.timeline_a(dict(self.st, tw=2e-3))
        c = gc.timeline_a(dict(self.st, te=200e-6))
        self.assertEqual(a["t_rise_end"], b["t_rise_end"])
        self.assertNotEqual(a["t_fall_start"], b["t_fall_start"])
        self.assertAlmostEqual(a["t_fall_start"] - a["t_rise_end"], self.st["tw"], places=12)
        self.assertAlmostEqual(c["t_fall_start"] - c["t_rise_end"], self.st["tw"], places=12)
        self.assertNotEqual(a["t_rise_end"], c["t_rise_end"])

    def test_control_has_zero_drive(self):
        s = dict(self.st, gen=0)
        self.assertTrue(gc.timeline_a(s)["control"])
        self.assertTrue(all(gc.g_expected(x * 1e-4, s) == 0.0 for x in range(0, 200)))

    def test_vdd_glitch_edges_are_symmetric_and_derived(self):
        st = dict(gc.REF_B)
        for vf in (2.97, 3.3, 3.63):
            s = gc.b_stim(st)
            tl = gc.bc.timeline(vf, s)
            self.assertAlmostEqual(tl["t_fall"], tl["t_rec"])
            self.assertAlmostEqual(tl["t_fall"] * st["sf"], vf - st["vlow"])


class Matrix(unittest.TestCase):
    def test_declared_counts_per_class(self):
        self.assertEqual(rg.declared_counts(MAN, A), {"requests": 9, "points_per_request": 45, "points": 405})
        self.assertEqual(rg.declared_counts(MAN, B), {"requests": 9, "points_per_request": 45, "points": 405})
        self.assertEqual(rg.declared_counts(MAN)["points"], 810)
        reqs = rg.plan_requests(MAN)
        self.assertEqual(len({r["tag"] for r in reqs}), len(reqs))
        for cls in (A, B):
            rs = [r for r in reqs if r["cls"] == cls]
            self.assertEqual(sum(1 for r in rs if r["kind"] == "control"), 1)

    def test_class_a_grid_axes(self):
        cube = [r for r in rg.plan_requests(MAN, A) if r["kind"] == "cube"]
        g = MAN["grid"]["por_raw_inject"]
        self.assertEqual({r["rinj"] for r in cube}, set(g["rinj_ohm"]))
        self.assertEqual({r["tw"] for r in cube}, set(g["flat_widths_s"]))
        self.assertEqual(len({(r["rinj"], r["tw"]) for r in cube}), len(cube))
        ctl = next(r for r in rg.plan_requests(MAN, A) if r["kind"] == "control")
        self.assertEqual(ctl["gen"], 0)

    def test_class_b_grid_axes(self):
        cube = [r for r in rg.plan_requests(MAN, B) if r["kind"] == "cube"]
        g = MAN["grid"]["vdd_level"]
        self.assertEqual({r["vlow"] for r in cube}, set(g["floors_v"]))
        self.assertEqual({r["th"] for r in cube}, set(g["holds_s"]))
        ctl = next(r for r in rg.plan_requests(MAN, B) if r["kind"] == "control")
        self.assertGreater(ctl["vlow"], 10)

    def test_request_axes_and_step_bound_resolves_requested_width(self):
        for r in rg.plan_requests(MAN):
            req = rg.build_request(r, MAN, "batch")
            self.assertEqual(req["backend"], "batch")
            self.assertEqual(len(req["corners"]["process"]) * len(req["corners"]["supply_v"]["vset"]) * len(req["corners"]["temperature_c"]), 45)
            self.assertLessEqual(rg.tmax_of(r, MAN), 10e-6)
            if r["kind"] == "control":
                continue
            if r["cls"] == A:
                self.assertLessEqual(rg.tmax_of(r, MAN), r["tw"] / 8 + 1e-15)
                self.assertLessEqual(rg.tmax_of(r, MAN), r["te"] / 8 + 1e-15)
                self.assertLess(rg.tmax_of(r, MAN), gc.required_max_dt_a(rg.stim_of(r)) + 1e-15)
            else:
                for vf in MAN["corners"]["supply_v"]:
                    self.assertLess(rg.tmax_of(r, MAN), gc.required_max_dt_b(vf, rg.stim_of(r)) + 1e-15)

    def test_observation_window_covers_recovery(self):
        for r in rg.plan_requests(MAN):
            if r["cls"] == A:
                self.assertAlmostEqual(rg.tstop_of(r, MAN) - gc.timeline_a(rg.stim_of(r))["t_end"], MAN["stimulus"]["observation_after_recovery_s"])


class Netlists(unittest.TestCase):
    def deck(self, req):
        return rg.build_netlist("* head\n", req)

    def test_class_b_dut_is_byte_identical(self):
        r = next(r for r in rg.plan_requests(MAN, B) if r["kind"] == "cube")
        text = self.deck(r)
        dut = "\n".join(ln for ln in rg.DUT_NETLIST.read_text().splitlines() if ln.strip().lower() != ".end") + "\n"
        self.assertIn(dut, text)
        self.assertNotIn("RINJ", text)
        self.assertNotIn("BINJ", text)
        self.assertNotIn(".global", text)

    def test_class_a_differs_from_committed_dut_by_exactly_the_instrument_lines(self):
        r = next(r for r in rg.plan_requests(MAN, A) if r["kind"] == "cube")
        committed = rg.DUT_NETLIST.read_text().splitlines()
        committed = [ln for ln in committed if ln.strip().lower() != ".end"]
        spliced = rg.splice_injection("\n".join(committed) + "\n", r["rinj"]).splitlines()
        added = [ln for ln in spliced if ln not in committed]
        self.assertEqual(added, [rg.INJ_MARK, rg.INJ_B, rg.INJ_R.format(rinj=r["rinj"])])
        self.assertEqual([ln for ln in spliced if ln in committed], committed)
        # the comparator and the output chain are still connected: nothing was removed
        self.assertTrue(any(ln.startswith("xcmp ") for ln in spliced) and any(ln.startswith("xpor ") for ln in spliced))
        self.assertIn("XMN1 PDN IBIAS VSS VSS sky130_fd_pr__nfet_g5v0d10v5 L=20 W=0.42", "\n".join(spliced))
        text = self.deck(r)
        self.assertIn(".global GINJ", text)
        self.assertIn(rg.INJ_SAVE, text)

    def test_control_keeps_instrument_topology_with_zero_drive(self):
        ctl = next(r for r in rg.plan_requests(MAN, A) if r["kind"] == "control")
        text = self.deck(ctl)
        self.assertIn(rg.INJ_B, text)
        self.assertIn("gen=0", text)

    def test_param_line_carries_every_axis(self):
        r = next(r for r in rg.plan_requests(MAN, A) if r["kind"] == "edge")
        text = self.deck(r)
        for k in ("rinj", "tw", "te", "t0", "rup", "gen"):
            self.assertIn(f"{k}={r[k]:g}", text)


class DeckAttribution(unittest.TestCase):
    def test_correct_decks_are_attributable(self):
        for r in rg.plan_requests(MAN):
            self.assertEqual(rg.deck_attribution(rg.build_netlist("* head\n", r), r), [], r["tag"])

    def test_wrong_class_deck_is_rejected(self):
        a = next(r for r in rg.plan_requests(MAN, A) if r["kind"] == "cube")
        b = next(r for r in rg.plan_requests(MAN, B) if r["kind"] == "cube")
        self.assertTrue(rg.deck_attribution(rg.build_netlist("* head\n", b), a))  # class B deck credited to a class A point
        self.assertTrue(rg.deck_attribution(rg.build_netlist("* head\n", a), b))  # injected deck credited to the unmodified class

    def test_diagnostic_or_wrong_xmn1_deck_is_rejected(self):
        r = rg.plan_requests(MAN, B)[0]
        deck = rg.build_netlist("* head\n", r)
        self.assertTrue(rg.deck_attribution(deck + "\n* diag-mn1-l20\n", r))
        self.assertTrue(rg.deck_attribution(deck.replace("L=20 W=0.42", "L=2 W=0.42"), r))
        self.assertTrue(rg.deck_attribution(deck.replace(r["tag"], "other_request"), r))


class Accounting(unittest.TestCase):
    def test_unsubmitted_points_are_not_covered_never_pass(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            for r in (rg.plan_requests(MAN, A)[0], rg.plan_requests(MAN, B)[0]):
                res = rg.analyze_request(r, run_dir, MAN, run_dir / "corners", write=False)
                self.assertEqual(len(res["points"]), 45)
                self.assertTrue(all(p["outcome"] == "NOT_COVERED" for p in res["points"]))
                summ = rg.summarize(res["points"])
                self.assertEqual(summ["total"]["NOT_COVERED"], 45)
                self.assertEqual(summ["total"]["PASS"], 0)
                self.assertEqual(len(summ["by_corner"]), 45)

    def test_nonphysical_breakdown_counts_each_reason_once(self):
        def pt(pid, outcome, phase, rev_end=False, rev_base=False):
            return {"id": pid, "tag": "t", "outcome": outcome, "check": {"physical": {"node_violation_phase": phase, "supply_current_reversed_at_end": rev_end, "supply_current_reversed_at_baseline": rev_base}}}
        pts = [pt("pre-a", "NONPHYSICAL", "pre-glitch"), pt("pre-b", "NONPHYSICAL", "pre-dip"),
               pt("post-a", "NONPHYSICAL", "post-glitch"), pt("post-b", "NONPHYSICAL", "post-dip"),
               pt("reversal-only", "NONPHYSICAL", None, rev_end=True),
               pt("node-and-reversal", "NONPHYSICAL", "pre-dip", rev_end=True, rev_base=True),
               pt("pass", "PASS", "pre-glitch", rev_end=True, rev_base=True),
               pt("fail", "FAIL", "post-dip", rev_end=True)]
        self.assertEqual(rg.summarize(pts)["nonphysical_breakdown"],
                         {"pre-glitch node violation": 3, "post-glitch node violation": 2, "supply current reversed at end": 2, "supply current reversed at baseline": 1, "NONPHYSICAL total": 6})

    def test_nonphysical_breakdown_counts_checker_phases_in_both_classes(self):
        node = "v(xdut.xtemp.nb)"

        def graded(name, bad_after_t0):
            cls, build, _, _ = gc.selftest_cases()[name]
            wave, st = build()
            if bad_after_t0:
                wave[node] = [(-50.0 if x >= st["t0"] else v) for x, v in zip(wave["time"], wave[node])]
            res = gc.analyze(cls, wave, 3.3, st, gc.T_OBS_REF)
            return {"id": name, "tag": name, "class": cls, "outcome": res["verdict"], "check": res}

        pts = [graded("A_nonphysical_node", False), graded("B_rail_collapse_nonphysical", False), graded("A_required_assertion_recovers", True), graded("B_required_assertion_recovers", True)]
        self.assertEqual([(p["class"], p["outcome"], p["check"]["physical"]["node_violation_phase"]) for p in pts],
                         [(A, "NONPHYSICAL", "pre-glitch"), (B, "NONPHYSICAL", "pre-dip"), (A, "NONPHYSICAL", "post-glitch"), (B, "NONPHYSICAL", "post-dip")])
        self.assertEqual(rg.summarize(pts)["nonphysical_breakdown"],
                         {"pre-glitch node violation": 2, "post-glitch node violation": 2, "supply current reversed at end": 0, "supply current reversed at baseline": 0, "NONPHYSICAL total": 4})

    def test_nonphysical_breakdown_replays_committed_records(self):
        table = {"20261012-113515-25e2978-vdd_level": {"pre-glitch node violation": 137, "post-glitch node violation": 144, "supply current reversed at end": 140, "supply current reversed at baseline": 95, "NONPHYSICAL total": 288},
                 "20261113-082829-da28d31-vdd_level-rerun181": {"pre-glitch node violation": 13, "post-glitch node violation": 32, "supply current reversed at end": 9, "supply current reversed at baseline": 5, "NONPHYSICAL total": 45}}
        classes = set()
        for path in sorted((HERE.parent / "records").glob("*.json")):
            rec = json.loads(path.read_text())
            if "points" not in rec or "summary" not in rec:
                continue
            classes.add(rec["class"])
            with self.subTest(record=rec["record_id"]):
                got = rg.summarize(rec["points"])["nonphysical_breakdown"]
                self.assertEqual(got, table.get(path.stem, rec["summary"]["nonphysical_breakdown"]))
                self.assertEqual(got["NONPHYSICAL total"], sum(p["outcome"] == "NONPHYSICAL" for p in rec["points"]))
        self.assertEqual(classes, {A, B})

    def test_refused_report_without_corners_is_not_covered(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            r = rg.plan_requests(MAN, A)[0]
            (run_dir / r["tag"]).mkdir()
            (run_dir / r["tag"] / "report.json").write_text(json.dumps({"status": "error", "error": {"message": "fleet capacity refused"}}))
            res = rg.analyze_request(r, run_dir, MAN, run_dir / "corners", write=False)
            self.assertEqual({p["outcome"] for p in res["points"]}, {"NOT_COVERED"})
            self.assertIn("capacity", res["info"]["outcome"])

    def test_attributable_corner_is_graded_and_written_with_its_class_on_every_row(self):
        wave = HERE / "A_required_assertion_recovers.wave.json.gz"
        with gzip.open(wave, "rt") as fh:
            r = {**rg.plan_requests(MAN, A)[0], **json.load(fh)["stimulus"]}  # the fixture's own pulse: its waveform grades PASS
        with tempfile.TemporaryDirectory() as td:
            run_dir, corners_dir = Path(td), Path(td) / "corners"
            _attributable_request(run_dir, r, wave)
            res = rg.analyze_request(r, run_dir, MAN, corners_dir, write=True)
            self.assertEqual((res["info"]["request_id"], res["info"]["netlist_matches_report"], res["info"]["class"]), ("req-1", True, A))
            self.assertTrue(all(q["class"] == A for q in res["points"]))  # the reported corner AND the 44 absent ones
            self.assertEqual(sum(q["outcome"] == "NOT_COVERED" for q in res["points"]), 44)
            graded = [q for q in res["points"] if q["id"] == "tt_27c_3.30v"]
            self.assertEqual(len(graded), 1)
            self.assertEqual(graded[0]["outcome"], "PASS")
            self.assertNotIn("netlist_klu_announced", graded[0])  # that key is the brown-out record's
            self.assertTrue(graded[0]["stored_trace"]["agrees_with_full_resolution"])
            written = corners_dir / r["tag"]
            self.assertEqual(sorted(x.name for x in written.iterdir()), ["tt_27c_3.30v.log", "tt_27c_3.30v.trace.csv.gz"])
            self.assertTrue((written / "tt_27c_3.30v.log").read_text().startswith(f"# point: glitch-top {A} {r['tag']} tt_27c_3.30v\n"))
            with gzip.open(written / "tt_27c_3.30v.trace.csv.gz", "rt") as fh:
                lines = fh.read().splitlines()
            self.assertTrue(lines[0].startswith("# t_s,vdd_v,resetn_v,por_raw_v,ibias_node_v,ibias_delivered_a,ginj_drive,i_inj_a"))  # the injected class keeps its injection columns
            self.assertEqual(len(lines), graded[0]["stored_trace"]["rows"] + 1)

    def test_unattributable_corner_is_an_error_even_with_a_waveform(self):
        wave = HERE / "A_required_assertion_recovers.wave.json.gz"
        with gzip.open(wave, "rt") as fh:
            r = {**rg.plan_requests(MAN, A)[0], **json.load(fh)["stimulus"]}
        for broken, kw in (("submitted netlist not on disk", {"netlist_on_disk": False}), ("corner deck temperature differs from 27", {"corner_temp": 125.0})):
            with self.subTest(broken), tempfile.TemporaryDirectory() as td:
                run_dir, corners_dir = Path(td), Path(td) / "corners"
                _attributable_request(run_dir, r, wave, **kw)
                res = rg.analyze_request(r, run_dir, MAN, corners_dir, write=True)
                graded = [q for q in res["points"] if q["id"] == "tt_27c_3.30v"]
                self.assertEqual(len(graded), 1)
                self.assertEqual((graded[0]["outcome"], graded[0]["check"]["error_class"]), ("ERROR", "deck_attribution"))
                self.assertIn(broken, graded[0]["check"]["detail"])
                self.assertNotIn("stored_trace", graded[0])  # a refused point stores no trace, but its log is still evidence
                self.assertEqual([x.name for x in (corners_dir / r["tag"]).iterdir()], ["tt_27c_3.30v.log"])
                self.assertIn("outcome: ERROR", (corners_dir / r["tag"] / "tt_27c_3.30v.log").read_text())

    def test_record_writes_one_record_per_class_and_refuses_overwrite(self):
        fixed = _dt.datetime(2030, 1, 2, 3, 4, 5, tzinfo=_dt.timezone.utc)

        class FixedDT(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            build, here = td / "build", td / "here"
            (build / "run1").mkdir(parents=True)
            here.mkdir()
            (build / "run1" / "run.json").write_text(json.dumps({"klt_client": "test", "source": {"dirty": False}}))
            gi = {"sha": "abc1234", "sha_full": "abc1234" + "0" * 33, "branch": "t", "dirty": False, "pushed_to_remote": True, "remote_branches": []}
            ns = mock.Mock(run_id="run1", notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False, only_class=None)
            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "HERE", here), mock.patch.object(rg, "datetime", FixedDT), mock.patch.object(rg, "source_state", return_value=gi), \
                    _no_host_pdk(), _fake_store():
                self.assertEqual(rg.cmd_record(ns), 0)
                recs = sorted((here / "records").glob("*.json"))
                self.assertEqual([json.loads(p.read_text())["class"] for p in recs], [A, B])
                for p in recs:
                    rec = json.loads(p.read_text())
                    self.assertEqual(rec["matrix"]["n_points_graded"], 0)
                    self.assertEqual(rec["matrix"]["n_points_not_covered"], 405)
                    self.assertEqual(rec["summary"]["total"]["PASS"], 0)
                    self.assertTrue(all(q["class"] == rec["class"] for q in rec["points"]))
                    self.assertEqual(rec["injection"] is not None, rec["class"] == A)
                    md = p.with_suffix(".md").read_text()
                    self.assertIn("NOT_COVERED", md)
                    self.assertIn("covers ONLY this class", md)
                before = {p: p.read_text() for p in (here / "records").glob("*")}
                with self.assertRaises(SystemExit):
                    rg.cmd_record(ns)
                self.assertEqual(before, {p: p.read_text() for p in (here / "records").glob("*")})

    def test_record_subset_run_skips_store_for_empty_class(self):
        fixed = _dt.datetime(2030, 1, 2, 3, 4, 5, tzinfo=_dt.timezone.utc)

        class FixedDT(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed

        real = rg.analyze_request

        for covered in (A, B):
            with tempfile.TemporaryDirectory() as td:
                td = Path(td)
                build, here = td / "build", td / "here"
                (build / "run1").mkdir(parents=True)
                here.mkdir()
                (build / "run1" / "run.json").write_text(json.dumps({"klt_client": "test", "source": {"dirty": False}}))
                gi = {"sha": "abc1234", "sha_full": "abc1234" + "0" * 33, "branch": "t", "dirty": False, "pushed_to_remote": True, "remote_branches": []}
                ns = mock.Mock(run_id="run1", notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False, only_class=None)

                def an(r, run_dir, man, corners_dir, write=True):
                    res = real(r, run_dir, man, corners_dir, write=write)
                    if res["points"][0]["class"] == covered:
                        corners_dir.mkdir(parents=True, exist_ok=True)
                        (corners_dir / "x.txt").write_text("x")
                    return res

                with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "HERE", here), mock.patch.object(rg, "datetime", FixedDT), \
                        mock.patch.object(rg, "source_state", return_value=gi), mock.patch.object(rg, "analyze_request", side_effect=an), \
                        mock.patch.object(rg.evidence_store, "stage_dir_for", side_effect=lambda bench, rid: td / "stage" / rid), _no_host_pdk(), _fake_store():
                    self.assertEqual(rg.cmd_record(ns), 0)
                    self.assertEqual(rg.evidence_store.store_or_exit.call_count, 1)
                    recs = {json.loads(p.read_text())["class"]: (p, json.loads(p.read_text())) for p in (here / "records").glob("*.json")}
                    self.assertEqual(set(recs), {A, B})
                    for cls, (p, rec) in recs.items():
                        if cls == covered:
                            self.assertTrue(rec["links"]["artifact_manifest"])
                            self.assertTrue(rec["links"]["netlist_snapshots"])
                        else:
                            self.assertIsNone(rec["links"]["artifact_manifest"])
                            self.assertIsNone(rec["links"]["artifact_summary"])
                            self.assertIsNone(rec["links"]["netlist_snapshots"])
                            self.assertIn("none stored", p.with_suffix(".md").read_text())
                            self.assertFalse((here / "netlist-snapshots" / rec["record_id"]).exists())

    def test_record_refuses_dirty_tree_and_deck_drift(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            build, here = td / "build", td / "here"
            (build / "run1").mkdir(parents=True)
            here.mkdir()
            (build / "run1" / "run.json").write_text(json.dumps({"klt_client": "t", "source": {"dirty": False, "sha_full": "a" * 40}}))
            ns = mock.Mock(run_id="run1", notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False, only_class=None)
            gi = {"sha": "abc1234", "sha_full": "b" * 40, "branch": "t", "dirty": True, "pushed_to_remote": True, "remote_branches": []}
            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "HERE", here), mock.patch.object(rg, "source_state", return_value=gi), _no_host_pdk(), _fake_store():
                with self.assertRaises(SystemExit):
                    rg.cmd_record(ns)
            gi["dirty"] = False
            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "HERE", here), mock.patch.object(rg, "source_state", return_value=gi), \
                    mock.patch.object(rg, "deck_drift", return_value=["design/netlist/temp_por_top.spice"]), _no_host_pdk(), _fake_store():
                with self.assertRaises(SystemExit):
                    rg.cmd_record(ns)
            self.assertFalse((here / "records").exists())

    def test_record_fails_closed_without_broker(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            build, here = td / "build", td / "here"
            (build / "run1").mkdir(parents=True)
            here.mkdir()
            ns = mock.Mock(run_id="run1", notes_file=None, author="t", supersedes=None, allow_dirty=False, allow_deck_drift=False, only_class=None)
            env = {k: v for k, v in os.environ.items() if k != rg.evidence_store.BROKER_ENV}
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "HERE", here):
                with self.assertRaises(SystemExit) as cm:
                    rg.cmd_record(ns)
            self.assertIn(rg.evidence_store.BROKER_ENV, str(cm.exception))
            self.assertFalse((here / "records").exists())

    def test_record_only_class_writes_that_class_alone_with_its_own_supersedes(self):
        fixed = _dt.datetime(2030, 1, 2, 3, 4, 5, tzinfo=_dt.timezone.utc)

        class FixedDT(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            build, here = td / "build", td / "here"
            (build / "run1").mkdir(parents=True)
            here.mkdir()
            (build / "run1" / "run.json").write_text(json.dumps({"klt_client": "test", "source": {"dirty": False}, "submit_mode": "submit-only"}))
            gi = {"sha": "abc1234", "sha_full": "abc1234" + "0" * 33, "branch": "t", "dirty": False, "pushed_to_remote": True, "remote_branches": []}
            written = []
            for cls, old in ((A, "20261012-113515-25e2978-por_raw_inject"), (B, "20261012-113515-25e2978-vdd_level")):
                ns = mock.Mock(run_id="run1", notes_file=None, author="t", supersedes=old, allow_dirty=False, allow_deck_drift=False, only_class=cls)
                with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "HERE", here), mock.patch.object(rg, "datetime", FixedDT), \
                        mock.patch.object(rg, "source_state", return_value=gi), _no_host_pdk(), _fake_store():
                    self.assertEqual(rg.cmd_record(ns), 0)
                    recs = {json.loads(p.read_text())["class"]: json.loads(p.read_text()) for p in (here / "records").glob("*.json")}
                    written.append(cls)
                    self.assertEqual(set(recs), set(written))
                    self.assertEqual(recs[cls]["supersedes"], old)
                    self.assertEqual(recs[cls]["run_meta"]["submit_mode"], "submit-only")
                    md = (here / "records" / f"{recs[cls]['record_id']}.md").read_text()
                    self.assertIn(f"**Supersedes**: {old}", md)

    def test_pending_launches_names_launched_and_uncollected_requests(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            for name, files in (("launched", {"job.json": json.dumps({"job_id": "klt-sim-1", "status": "launched"})}),
                                ("collected", {"job.json": json.dumps({"job_id": "klt-sim-2"}), "report.json": json.dumps({"corners": []})}),
                                ("refused", {"job.json": json.dumps({"status": "error"}), "klt.stderr": "batch_no_capacity"}),
                                ("never-submitted", {}),
                                ("unreadable", {"job.json": "not json"})):
                (run_dir / name).mkdir()
                for fn, body in files.items():
                    (run_dir / name / fn).write_text(body)
            reqs = [{"tag": "launched"}, {"tag": "collected"}, {"tag": "refused"}, {"tag": "never-submitted"}, {"tag": "unreadable"}, {"tag": "not-on-disk"}]
            self.assertEqual(rg.pending_launches(run_dir, reqs), ["launched"])

    def test_pending_launches_keeps_a_job_whose_report_is_empty_or_unusable(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            for name, report in (("empty", ""), ("no-corners", "{}"), ("good", json.dumps({"corners": []}))):
                (run_dir / name).mkdir()
                (run_dir / name / "job.json").write_text(json.dumps({"job_id": "klt-sim-1"}))
                (run_dir / name / "report.json").write_text(report)
            self.assertEqual(rg.pending_launches(run_dir, [{"tag": "empty"}, {"tag": "no-corners"}, {"tag": "good"}]), ["empty", "no-corners"])

    def test_pending_launch_is_one_rule_over_every_report_and_receipt_state(self):
        """The shared predicate (issue #871): a receipt naming a job id keeps the job outstanding until a usable report that is not a
        poll timeout is beside it.  A reclaim is a usable report -- it releases the job here and `--retry-failed` judges it separately."""
        timeout = [{"diagnostics": [{"code": "batch_poll_timeout"}]}]
        reports = {
            "missing": None,
            "malformed": "not json",
            "empty": "",
            "no-corners": "{}",
            "non-object": "[]",
            "timeout-running": json.dumps({"corners": timeout, "environment": {"remote": {"job_id": "j", "state": "running"}}}),
            "timeout-interrupted": json.dumps({"corners": timeout, "environment": {"remote": {"job_id": "j", "state": "interrupted"}}}),
            "usable-empty": json.dumps({"corners": []}),
            "completed": json.dumps({"corners": [{"status": "pass"}], "status": "pass"}),
            "timeout-on-one-corner": json.dumps({"corners": timeout + [{"status": "pass", "diagnostics": []}]}),
            "reclaim-diagnostic": json.dumps({"corners": [{"diagnostics": [{"code": "batch_job_interrupted"}]}]}),
            "reclaim-state": json.dumps({"corners": [], "environment": {"remote": {"state": "interrupted"}}}),
        }
        receipts = {
            "absent": None,
            "refused": json.dumps({"status": "error"}),
            "unreadable": "not json",
            "null": "null",
            "job": json.dumps({"job_id": "klt-sim-1", "status": "launched"}),
            "noisy-job": 'launching...\n{"job_id": "klt-sim-1"}',
        }
        holds = {"missing", "malformed", "empty", "no-corners", "non-object", "timeout-running", "timeout-interrupted"}
        names_a_job = {"job", "noisy-job"}
        with tempfile.TemporaryDirectory() as td:
            run_dir, reqs, want = Path(td), [], []
            for rep_name, report in reports.items():
                for rc_name, receipt in receipts.items():
                    tag = f"{rep_name}.{rc_name}"
                    d = run_dir / tag
                    d.mkdir()
                    if report is not None:
                        (d / "report.json").write_text(report)
                    if receipt is not None:
                        (d / "job.json").write_text(receipt)
                    pending = rep_name in holds and rc_name in names_a_job
                    with self.subTest(report=rep_name, receipt=rc_name):
                        self.assertIs(rg.pending_launch(d), pending)
                    reqs.append({"tag": tag})
                    want += [tag] if pending else []
            self.assertEqual(len(want), len(holds) * len(names_a_job))
            self.assertEqual(rg.pending_launches(run_dir, reqs + [{"tag": "not-on-disk"}]), want)  # the bulk selection: the same rule, in request order

    def test_pending_launch_judges_the_one_report_document_it_read(self):
        """Issue #871: the campaign and the solver each tested one read of the report for usability and read it again for the poll
        timeout, so a report replaced between the reads lent one document's usability to another's timeout.  A collect that attaches
        again archives the poll-timed-out report and later publishes the job's answer: a second read that found the report gone,
        unusable or completed read as "usable and not a poll timeout", which released a job that was outstanding on the first read.
        The rule now reads the report once and decides on that document, whichever way it is replaced."""
        timeout = json.dumps({"corners": [{"diagnostics": [{"code": "batch_poll_timeout"}]}], "environment": {"remote": {"job_id": "klt-sim-1", "state": "running"}}})
        done = json.dumps({"corners": [{"status": "pass"}], "environment": {"remote": {"job_id": "klt-sim-1", "state": "done"}}, "status": "pass"})
        for name, bodies, pending in (("timeout, then completed", (timeout, done), True),
                                      ("timeout, then archived for a new attach", (timeout, FileNotFoundError("report.json")), True),
                                      ("timeout, then unusable", (timeout, ""), True),
                                      ("completed, then timeout", (done, timeout), False),
                                      ("unusable, then completed", ("", done), True)):
            with self.subTest(name), tempfile.TemporaryDirectory() as td:
                run_dir = Path(td)
                d = run_dir / "t"
                d.mkdir()
                (d / "job.json").write_text(json.dumps({"job_id": "klt-sim-1"}))
                rp = d / "report.json"
                rp.write_text(bodies[0])
                patch, reads = _replaced(rp, *bodies)
                with patch:
                    self.assertEqual(rg.pending_launches(run_dir, [{"tag": "t"}]), ["t"] if pending else [])
                self.assertEqual(reads, [rp])
                patch, reads = _replaced(rp, *bodies)
                with patch:
                    self.assertIs(rg.pending_launch(d), pending)
                self.assertEqual(reads, [rp])

    def test_run_submit_mode_infers_a_run_that_predates_the_field_from_its_receipts(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            self.assertEqual(rg.run_submit_mode(run_dir, {}), "blocking")
            self.assertEqual(rg.run_submit_mode(run_dir, {"submit_mode": "submit-only"}), "submit-only")
            (run_dir / "t").mkdir()
            (run_dir / "t" / "job.json").write_text("{}")
            self.assertEqual(rg.run_submit_mode(run_dir, {}), "submit-only")
            self.assertEqual(rg.run_submit_mode(run_dir, {"submit_mode": "blocking"}), "blocking")

    def test_collect_attaches_each_launched_request_once_and_records_it(self):
        launched, collected, refused = [r["tag"] for r in rg.plan_requests(MAN, A)[:3]]
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            run_dir = build / "run1"
            (run_dir / launched).mkdir(parents=True)
            (run_dir / launched / "job.json").write_text(json.dumps({"job_id": "klt-sim-1", "status": "launched"}))
            (run_dir / collected).mkdir()
            (run_dir / collected / "job.json").write_text(json.dumps({"job_id": "klt-sim-2", "status": "launched"}))
            (run_dir / collected / "report.json").write_text(json.dumps({"corners": [{"status": "pass"}]}))
            (run_dir / refused).mkdir()
            (run_dir / refused / "job.json").write_text(json.dumps({"status": "error", "error": {"code": "batch_no_capacity"}}))
            (run_dir / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))
            ns = mock.Mock(run_id="run1", jobs=2, reattach=False)
            def attach(d, job_id):
                (d / "report.json").write_text(json.dumps({"corners": [{"status": "pass"}]}))
                return {"job_id": job_id, "exit": 0, "status": "pass"}

            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg.sim_common, "attach_submitted", side_effect=attach) as attach_mock:
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(rg.cmd_collect(ns), 0)
                self.assertEqual([(c.args[0].name, c.args[1]) for c in attach_mock.call_args_list], [(launched, "klt-sim-1")])
                text = out.getvalue()
                self.assertIn(f"[skip]   {collected}: already collected", text)
                self.assertIn(f"[skip]   {refused}: its launch receipt names no job id", text)
            got = json.loads((run_dir / "run.json").read_text())
            self.assertEqual(got["collects"][0]["results"], [{"tag": launched, "job_id": "klt-sim-1", "exit": 0, "status": "pass"}])
            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg.sim_common, "attach_submitted") as attach:
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(rg.cmd_collect(ns), 0)
                self.assertIn("nothing to collect", out.getvalue())
                attach.assert_not_called()
                self.assertEqual(len(json.loads((run_dir / "run.json").read_text())["collects"]), 1)

    def test_collect_holding_a_request_keeps_a_competing_collect_from_erasing_its_report(self):
        tag = rg.plan_requests(MAN, A)[0]["tag"]
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            run_dir = build / "run1"
            (run_dir / tag).mkdir(parents=True)
            (run_dir / tag / "job.json").write_text(json.dumps({"job_id": "klt-sim-1"}))
            (run_dir / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))
            ns = mock.Mock(run_id="run1", jobs=2, reattach=False)
            good = json.dumps({"corners": [{"status": "pass"}]})
            inner = []

            def attach(d, job_id):
                # a second ordinary collect starts while the first one is attached: it must stand down, not attach
                with mock.patch.object(rg.sim_common, "attach_submitted", side_effect=AssertionError("second attach")):
                    inner.append(rg.cmd_collect(ns))
                (d / "report.json").write_text(good)
                return {"job_id": job_id, "exit": 0, "status": "pass"}

            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg.sim_common, "attach_submitted", side_effect=attach), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rg.cmd_collect(ns), 0)
            self.assertEqual(inner, [0])
            self.assertEqual((run_dir / tag / "report.json").read_text(), good)
            self.assertEqual(len(json.loads((run_dir / "run.json").read_text())["collects"]), 1)

    def test_retry_during_a_collect_leaves_the_replacement_job_collectible(self):
        tag = rg.plan_requests(MAN, B)[0]["tag"]
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            (run_dir / tag).mkdir()
            with rg.request_lock(run_dir, tag) as held:
                self.assertTrue(held)
                with rg.request_lock(run_dir, tag) as again:  # a retry of the request being collected stands down
                    self.assertFalse(again)
                with rg.request_lock(run_dir, rg.plan_requests(MAN, B)[1]["tag"]) as other:  # other requests are independent
                    self.assertTrue(other)
            with rg.request_lock(run_dir, tag) as freed:
                self.assertTrue(freed)

    def test_collect_reads_the_receipt_after_taking_the_lock(self):
        tag = rg.plan_requests(MAN, B)[0]["tag"]
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            run_dir = build / "run1"
            (run_dir / tag).mkdir(parents=True)
            receipt = run_dir / tag / "job.json"
            receipt.write_text(json.dumps({"job_id": "job-old"}))
            (run_dir / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))
            real = rg.request_lock

            @contextlib.contextmanager
            def lock_after_retry(rd, t):  # a retry publishes its receipt between the collector's scan and its lock
                receipt.write_text(json.dumps({"job_id": "job-new"}))
                with real(rd, t) as held:
                    yield held

            attached = []
            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "request_lock", lock_after_retry), \
                    mock.patch.object(rg.sim_common, "attach_submitted", side_effect=lambda d, j: attached.append(j) or {"job_id": j, "exit": 0, "status": "pass"}), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rg.cmd_collect(mock.Mock(run_id="run1", jobs=1, reattach=False)), 0)
            self.assertEqual(attached, ["job-new"])

    def test_collect_keeps_the_campaign_wording_when_the_receipt_vanishes_before_the_lock(self):
        tag = rg.plan_requests(MAN, B)[0]["tag"]
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            run_dir = build / "run1"
            (run_dir / tag).mkdir(parents=True)
            receipt = run_dir / tag / "job.json"
            receipt.write_text(json.dumps({"job_id": "job-old"}))
            (run_dir / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))
            real = rg.request_lock

            @contextlib.contextmanager
            def lock_after_archive(rd, t):  # a retry archives the receipt between the collector's scan and its lock
                receipt.unlink()
                with real(rd, t) as held:
                    yield held

            out = io.StringIO()
            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "request_lock", lock_after_archive), \
                    mock.patch.object(rg.sim_common, "attach_submitted", side_effect=AssertionError("attach")), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                self.assertEqual(rg.cmd_collect(mock.Mock(run_id="run1", jobs=1, reattach=False)), 0)
            self.assertIn(f"[skip]   {tag}: its launch receipt names no job id (the launch was refused)", out.getvalue())
            self.assertNotIn("not launched", out.getvalue())

    def test_collect_refuses_a_blocking_run_an_undeclared_receipt_and_a_missing_run(self):
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            run_dir = build / "run1"
            (run_dir / "vdd_control").mkdir(parents=True)
            (run_dir / "vdd_control" / "job.json").write_text(json.dumps({"job_id": "klt-sim-1"}))
            ns = mock.Mock(run_id="run1", jobs=2, reattach=False)
            (run_dir / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "blocking"}))
            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg.sim_common, "attach_submitted") as attach:
                with self.assertRaises(SystemExit) as cm:
                    rg.cmd_collect(ns)
                self.assertIn("not launched with --submit-only", str(cm.exception))
                attach.assert_not_called()
                (run_dir / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))
                (run_dir / "not-a-request").mkdir()
                (run_dir / "not-a-request" / "job.json").write_text(json.dumps({"job_id": "klt-sim-9"}))
                with self.assertRaises(SystemExit) as cm:
                    rg.cmd_collect(ns)
                self.assertIn("no declared request", str(cm.exception))
                attach.assert_not_called()
                with self.assertRaises(SystemExit) as cm:
                    rg.cmd_collect(mock.Mock(run_id="missing", jobs=2, reattach=False))
                self.assertIn("does not exist", str(cm.exception))

    def test_collect_collects_through_the_shared_sequence_and_records_its_tag_key(self):
        tag = rg.plan_requests(MAN, A)[0]["tag"]
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            run_dir = build / "run1"
            (run_dir / tag).mkdir(parents=True)
            (run_dir / tag / "job.json").write_text(json.dumps({"job_id": "klt-sim-1"}))
            (run_dir / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))
            seen = []

            def shared(rd, d, name, reattach, **wording):  # the one locked sequence both glitch runners collect through
                seen.append((rd, d, name, reattach, wording))
                return {"job_id": "klt-sim-1", "exit": 0, "status": "pass"}

            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "collect_locked", side_effect=shared), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rg.cmd_collect(mock.Mock(run_id="run1", jobs=1, reattach=True)), 0)
            self.assertEqual(seen, [(run_dir, run_dir / tag, tag, True, {})])
            self.assertEqual(json.loads((run_dir / "run.json").read_text())["collects"][0]["results"], [{"tag": tag, "job_id": "klt-sim-1", "exit": 0, "status": "pass"}])


def _git(root: Path, *args: str) -> str:
    p = subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", *args], capture_output=True, text=True, check=True)
    return p.stdout.strip()


class LaunchReceipts(unittest.TestCase):
    """An uncollected or refused --submit-only launch keeps its receipt's facts in the record; a confirmed Spot interruption is retried."""

    def _walk(self, files):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            r = rg.plan_requests(MAN, A)[0]
            d = run_dir / r["tag"]
            d.mkdir()
            for fn, body in files.items():
                (d / fn).write_text(body)
            res = rg.analyze_request(r, run_dir, MAN, run_dir / "corners", write=False)
            return rg.apply_launch_receipt(res, d), r

    def test_uncollected_launch_keeps_its_job_id_and_pending_status(self):
        res, _ = self._walk({"job.json": json.dumps({"job_id": "klt-sim-9", "status": "launched"})})
        info = res["info"]
        self.assertEqual((info["job_id"], info["launch_pending"]), ("klt-sim-9", True))
        self.assertIn("klt-sim-9", info["outcome"])
        self.assertEqual(rg.sim_common.submit_failures([{"tag": "t", **info}]), [])
        self.assertTrue(all(p["outcome"] == "NOT_COVERED" and "klt-sim-9" in p["reason"] for p in res["points"]))

    def test_a_reclaimed_launch_keeps_its_interruption_and_job_id_but_is_not_marked_for_collection(self):
        corners = {"corners": [{"diagnostics": [{"code": "batch_job_interrupted"}]}], "environment": {"remote": {"job_id": "klt-sim-4", "state": "interrupted"}}}
        res, _ = self._walk({"job.json": json.dumps({"job_id": "klt-sim-4"}), "report.json": json.dumps(corners)})
        info = res["info"]
        self.assertEqual((info["job_id"], info.get("state")), ("klt-sim-4", "interrupted"))
        self.assertNotIn("launch_pending", info)  # nothing is outstanding: an attach would only re-read the interruption
        self.assertIn("batch_job_interrupted", info["outcome"])
        self.assertTrue(all(p["outcome"] == "NOT_COVERED" and "batch_job_interrupted" in p["reason"] for p in res["points"]))
        # a poll timeout on the same job is still outstanding, so it is still marked for collection
        timed = {"corners": [{"diagnostics": [{"code": "batch_poll_timeout"}]}], "environment": {"remote": {"job_id": "klt-sim-4", "state": "running"}}}
        res, _ = self._walk({"job.json": json.dumps({"job_id": "klt-sim-4"}), "report.json": json.dumps(timed)})
        self.assertTrue(res["info"]["launch_pending"])

    def test_refused_launch_keeps_the_capacity_diagnostic(self):
        res, r = self._walk({"job.json": json.dumps({"status": "error", "error": {"code": "batch_no_capacity", "message": "fleet is full"}})})
        info = res["info"]
        self.assertIsNone(info.get("job_id"))
        self.assertEqual(info["launch_refusal"], {"code": "batch_no_capacity", "message": "fleet is full"})
        self.assertIn("batch_no_capacity", info["outcome"])
        fails = rg.sim_common.submit_failures([{"tag": r["tag"], **info}])
        self.assertEqual(len(fails), 1)
        self.assertIn("fleet is full", fails[0]["reason"])

    def test_refusal_is_read_from_klt_stderr_when_the_receipt_has_no_error(self):
        res, _ = self._walk({"job.json": "", "klt.stderr": json.dumps({"error": {"code": "batch_no_capacity", "message": "no vCPU"}})})
        self.assertEqual(res["info"]["launch_refusal"]["code"], "batch_no_capacity")

    def test_failed_attach_keeps_the_job_id_and_the_attach_diagnostic(self):
        for report in ("", json.dumps({"error": {"code": "attach_failed", "message": "transient"}})):
            res, _ = self._walk({"job.json": json.dumps({"job_id": "klt-sim-7"}), "report.json": report})
            info = res["info"]
            self.assertEqual((info["job_id"], info["launch_pending"]), ("klt-sim-7", True))
            self.assertIn("klt-sim-7", info["outcome"])
            self.assertIn("NO JSON" if not report else "transient", info["outcome"])
            self.assertTrue(all(p["outcome"] == "NOT_COVERED" for p in res["points"]))

    def test_markdown_hash_summary_counts_pairs_and_reserves_mismatch_for_unequal_digests(self):
        def q(tag, sub, rep, job="j"):
            return {"tag": tag, "job_id": job, "netlist_sha256_submitted": sub, "netlist_sha256_reported": rep,
                    "netlist_matches_report": sub is not None and sub == rep}
        pending = {"tag": "a", "job_id": "j", "launch_pending": True}
        ok, bad = q("c", "x", "x"), q("b", "x", "y")
        self.assertEqual(rg.netlist_hash_summary([pending]), "0 of 0 compared pair(s) match; not compared (no usable report) for ['a']")
        self.assertNotIn("MISMATCH", rg.netlist_hash_summary([pending, ok]))
        self.assertIn("MISMATCH for ['b']", rg.netlist_hash_summary([ok, bad]))
        self.assertTrue(rg.netlist_hash_summary([ok, bad]).startswith("1 of 2"))
        for miss, side in ((q("m", None, "x"), "submitted deck"), (q("m", "x", None), "fleet-reported")):
            out = rg.netlist_hash_summary([miss])
            self.assertTrue(out.startswith("0 of 0 compared pair(s) match"), out)
            self.assertNotIn("MISMATCH", out)
            self.assertIn(side, out)

    def test_report_without_remote_job_id_keeps_the_receipts_job_id(self):
        r = rg.plan_requests(MAN, A)[0]
        res = {"info": {"tag": r["tag"], "netlist_matches_report": True, "job_id": None}, "points": []}
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "job.json").write_text(json.dumps({"job_id": "klt-sim-5"}))
            info = rg.apply_launch_receipt(res, d)["info"]
        self.assertEqual(info["job_id"], "klt-sim-5")
        self.assertNotIn("launch_pending", info)

    def test_every_receipt_reader_agrees_on_noisy_and_non_object_receipts(self):
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            for name, body in (("noisy", 'launching...\n{"job_id": "job-1"}'), ("null", "null"), ("list", "[]")):
                (run_dir / name).mkdir()
                (run_dir / name / "job.json").write_text(body)
            reqs = [{"tag": t} for t in ("noisy", "null", "list")]
            self.assertEqual(rg.pending_launches(run_dir, reqs), ["noisy"])

    def test_run_json_updates_keep_entries_written_by_other_commands(self):
        with tempfile.TemporaryDirectory() as td:
            rp = Path(td) / "run.json"
            rp.write_text(json.dumps({"run_id": "r"}))
            stale = json.loads(rp.read_text())  # what an initial launch holds in memory
            rg.update_run_json(rp, lambda d: d.setdefault("collects", []).append({"n": 1}))
            rg.update_run_json(rp, lambda d: d.update(submit_results=[stale["run_id"]]))
            got = json.loads(rp.read_text())
            self.assertEqual((got["collects"], got["submit_results"]), ([{"n": 1}], ["r"]))
            self.assertEqual([p.name for p in Path(td).iterdir() if p.suffix == ".tmp"], [])

    def test_no_receipt_and_a_report_are_left_alone(self):
        res, _ = self._walk({})
        self.assertEqual(res["info"]["outcome"], rg.sim_common.NOT_SUBMITTED)
        res, _ = self._walk({"job.json": json.dumps({"job_id": "j"}), "report.json": json.dumps({"corners": [], "status": "ok"})})
        self.assertNotIn("launch_pending", res["info"])

    def test_interrupted_report_is_recognised_and_other_reports_are_not(self):
        with tempfile.TemporaryDirectory() as td:
            rp = Path(td) / "report.json"
            for body, want in (({"corners": [{"diagnostics": [{"code": "batch_job_interrupted"}]}]}, True),
                               ({"corners": [], "environment": {"remote": {"state": "interrupted"}}}, True),
                               ({"corners": [{"diagnostics": [{"code": "batch_job_interrupted"}]}, {"diagnostics": []}]}, False),
                               ({"corners": [], "environment": {"remote": {"state": "running"}}}, False)):
                rp.write_text(json.dumps(body))
                self.assertEqual(rg.sim_common.report_interrupted(rp), want)

    def test_collect_points_a_reclaimed_job_at_retry_and_does_not_call_it_collected(self):
        tag = rg.plan_requests(MAN, A)[0]["tag"]
        with tempfile.TemporaryDirectory() as td:
            build = Path(td)
            d = build / "run1" / tag
            d.mkdir(parents=True)
            (d / "job.json").write_text(json.dumps({"job_id": "klt-sim-1"}))
            (d / "report.json").write_text(json.dumps({"corners": [], "environment": {"remote": {"state": "interrupted"}}}))
            (build / "run1" / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))
            out = io.StringIO()
            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg.sim_common, "attach_submitted") as att, contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                rg.cmd_collect(mock.Mock(run_id="run1", jobs=1, reattach=False))
            att.assert_not_called()
            self.assertIn("--retry-failed", out.getvalue())
            self.assertNotIn("already collected", out.getvalue())

    def test_collect_attaches_again_to_a_job_whose_attach_timed_out_polling_and_a_retry_launches_nothing(self):
        """A report whose every corner carries ``batch_poll_timeout`` (state ``running`` or ``interrupted``) holds no result: ordinary
        collect attaches to the same job id, it is not "already collected", and it stays pending so a retry never launches a replacement."""
        tag = rg.plan_requests(MAN, A)[0]["tag"]
        for state in ("running", "interrupted"):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as td:
                build = Path(td)
                d = build / "run1" / tag
                d.mkdir(parents=True)
                (d / "job.json").write_text(json.dumps({"job_id": "klt-sim-1"}))
                (d / "report.json").write_text(json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": state}}, "corners": [
                    {"diagnostics": [{"code": "batch_poll_timeout"}]}]}))
                (build / "run1" / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))
                self.assertEqual(rg.pending_launches(build / "run1", [{"tag": tag}]), [tag])
                out = io.StringIO()
                with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg.sim_common, "attach_submitted", return_value={"job_id": "klt-sim-1", "exit": 0}) as att, \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    rg.cmd_collect(mock.Mock(run_id="run1", jobs=1, reattach=False))
                att.assert_called_once_with(d, "klt-sim-1")
                self.assertNotIn("already collected", out.getvalue())

    def test_collect_publishes_the_report_alone_when_klt_prints_a_notice_ahead_of_it(self):
        """A client notice ahead of the attach reply stays out of ``report.json``: the request is collected once, and a report an earlier
        collect wrote with the notice inside it is attached to again and republished instead of staying "not collected" for good."""
        tag = rg.plan_requests(MAN, A)[0]["tag"]
        answer = json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": "done"}}, "corners": [{"status": "pass"}], "status": "pass"})
        for name, on_disk in (("first collect", None), ("written with the notice", "notice: attached\n" + answer)):
            with self.subTest(name), tempfile.TemporaryDirectory() as td:
                build = Path(td)
                d = build / "run1" / tag
                d.mkdir(parents=True)
                (d / "request.json").write_text("{}")
                (d / "job.json").write_text(json.dumps({"job_id": "klt-sim-1"}))
                if on_disk is not None:
                    (d / "report.json").write_text(on_disk)
                (build / "run1" / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))
                self.assertEqual(rg.pending_launches(build / "run1", [{"tag": tag}]), [tag])
                out = io.StringIO()
                with mock.patch.object(rg, "BUILD", build), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                        mock.patch.object(rg.sim_common.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="notice: attached\n" + answer, stderr="")) as klt:
                    rg.cmd_collect(mock.Mock(run_id="run1", jobs=1, reattach=False))
                    self.assertEqual(klt.call_count, 1)
                    self.assertEqual(((d / "report.json").read_text(), (d / rg.sim_common.STDOUT_NOTICE_NAME).read_text()), (answer, "notice: attached\n"))
                    self.assertEqual(rg.pending_launches(build / "run1", [{"tag": tag}]), [])  # collected: nothing left for collect or a retry
                    rg.cmd_collect(mock.Mock(run_id="run1", jobs=1, reattach=False))
                    self.assertEqual(klt.call_count, 1)
                self.assertIn("already collected", out.getvalue())


class LikeForLike(unittest.TestCase):
    """``--netlist-snapshot``: a superseded record's own committed decks are what a like-for-like run submits, and nothing else is."""

    PRED = "20261012-113515-25e2978-vdd_level"
    OTHER = "20261023-190441-c57f9c41-por_raw_inject"
    GI = {"sha": "abc1234", "sha_full": "abc1234" + "0" * 33, "branch": "t", "dirty": False, "pushed_to_remote": True, "remote_branches": []}

    def _repo(self, td: Path, reported_of=None) -> Path:
        """A git repository holding one class-B predecessor: its record and, per request, the netlist it ran and that request."""
        root = td / "repo"
        exp = root / "sim" / "glitch-top"
        snap = exp / "netlist-snapshots" / self.PRED
        snap.mkdir(parents=True)
        record = {"record_id": self.PRED, "class": B, "links": {"netlist_snapshots": f"sim/glitch-top/netlist-snapshots/{self.PRED}/"}, "requests": []}
        for r in rg.plan_requests(MAN, B):
            n, q = snap / f"{r['tag']}.netlist.spice", snap / f"{r['tag']}.request.json"
            n.write_text(rg.build_netlist("* archived head\n", r))
            q.write_text(json.dumps(rg.build_request(r, MAN, "batch", 600, 7200), indent=2) + "\n")
            sha = hashlib.sha256(n.read_bytes()).hexdigest()
            record["requests"].append({"tag": r["tag"], "netlist_sha256_submitted": sha, "netlist_sha256_reported": reported_of(sha) if reported_of else sha})
        (exp / "records").mkdir()
        (exp / "records" / f"{self.PRED}.json").write_text(json.dumps(record))
        _git(root, "init", "-q")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", "predecessor")
        return root

    def _as_repo(self, root: Path) -> list:
        return [mock.patch.object(rg, "REPO_ROOT", root), mock.patch.object(rg, "HERE", root / "sim" / "glitch-top"), mock.patch.object(rg.cr, "REPO_ROOT", root)]

    def _run_args(self, **kw) -> mock.Mock:
        base = dict(run_id=None, only_class=B, only=None, retry_failed=False, netlist_snapshot=self.PRED, jobs=2, wait_for_capacity=600.0,
                    timeout_s=7200, submit_only=True, allow_dirty=False)
        return mock.Mock(**{**base, **kw})

    def _no_live_netlist(self) -> mock.Mock:
        return mock.patch.object(rg, "tb_netlist_head", side_effect=AssertionError("the live testbench was netlisted for a like-for-like run"))

    def test_archived_netlists_are_read_from_the_commit_the_predecessor_ran(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            root = self._repo(Path(td))
            for p in self._as_repo(root):
                stack.enter_context(p)
            got = rg.archived_netlists(self.PRED, B)
            self.assertEqual((got["class"], got["record"], len(got["netlists"]), len(got["requests"])), (B, self.PRED, 9, 9))
            self.assertEqual(got["commit"], rg.cr.git("rev-parse", "--verify", "HEAD^{commit}"))
            for r in rg.plan_requests(MAN, B):
                tag = r["tag"]
                self.assertIn("* archived head", got["netlists"][tag])
                self.assertEqual(hashlib.sha256(got["netlists"][tag].encode()).hexdigest(), got["sha256"][tag])
                self.assertEqual(got["paths"][tag], f"sim/glitch-top/netlist-snapshots/{self.PRED}/{tag}.netlist.spice")
                self.assertEqual(rg.request_differences(rg.build_request(r, MAN, "batch", 600, 7200), got["requests"][tag]), [])
            with self.assertRaises(SystemExit) as cm:
                rg.archived_netlists(self.PRED, A)
            self.assertIn(f"record {self.PRED} is the {B} record", str(cm.exception))
            with self.assertRaises(SystemExit) as cm:
                rg.archived_netlists(self.OTHER)
            self.assertIn("is not committed at HEAD", str(cm.exception))
            edited = root / got["paths"][sorted(got["paths"])[0]]
            edited.write_text(edited.read_text() + "* edited\n")
            with self.assertRaises(SystemExit) as cm:
                rg.archived_netlists(self.PRED)
            self.assertIn("differs from its committed copy at HEAD", str(cm.exception))

    def test_netlists_the_predecessor_did_not_run_are_refused(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            root = self._repo(Path(td), reported_of=lambda sha: "0" * 64)
            for p in self._as_repo(root):
                stack.enter_context(p)
            with self.assertRaises(SystemExit) as cm:
                rg.archived_netlists(self.PRED)
            self.assertIn(f"is not what record {self.PRED} ran for", str(cm.exception))
            self.assertIn("the fleet reported " + "0" * 64, str(cm.exception))

    def test_request_differences_names_every_simulation_key_and_only_reports_the_transport_guards(self):
        r = rg.plan_requests(MAN, B)[0]
        ran = rg.build_request(r, MAN, "batch", 600, 7200)
        guards = rg.build_request(r, MAN, "batch", 1800, 3480)
        self.assertEqual(rg.changed_keys(guards, ran), {"batch.capacity_wait_s": [600.0, 1800.0], "options.timeout_s": [7200, 3480]})
        self.assertEqual(rg.request_differences(guards, ran), [])
        self.assertEqual(rg.transport_differences(guards, ran), {"batch.capacity_wait_s": [600.0, 1800.0], "options.timeout_s": [7200, 3480]})
        moved = json.loads(json.dumps(ran))
        moved["analysis"]["args"] = "1e-06 0.02 0 1e-05"
        moved["corners"]["temperature_c"].remove(125)
        moved["measurements"][0]["spice"] += " x"
        self.assertEqual(rg.changed_keys(moved, ran), {"analysis.args": [ran["analysis"]["args"], "1e-06 0.02 0 1e-05"], "corners.temperature_c.2": [125, None],
                                                       "measurements.0.spice": [ran["measurements"][0]["spice"], ran["measurements"][0]["spice"] + " x"]})
        self.assertEqual(rg.request_differences(moved, ran), ["analysis.args", "corners.temperature_c.2", "measurements.0.spice"])
        self.assertEqual(rg.transport_differences(moved, ran), {})

    def test_a_changed_export_setting_is_a_simulation_difference_the_replay_refuses(self):
        """``options.save_mode`` is no transport guard here: the solver sweep declares it, a like-for-like replay refuses it."""
        r = rg.plan_requests(MAN, B)[0]
        ran = rg.build_request(r, MAN, "batch", 600, 7200)
        exported = rg.build_request(r, MAN, "batch", 1800, 3480)
        exported["options"]["save_mode"] = "netlist"
        self.assertEqual(rg.changed_keys(exported, ran), {"batch.capacity_wait_s": [600.0, 1800.0], "options.save_mode": [None, "netlist"], "options.timeout_s": [7200, 3480]})
        self.assertEqual(rg.request_differences(exported, ran), ["options.save_mode"])
        self.assertEqual(rg.transport_differences(exported, ran), {"batch.capacity_wait_s": [600.0, 1800.0], "options.timeout_s": [7200, 3480]})

    def test_netlist_source_counts_the_identity_of_what_was_submitted(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            root = self._repo(Path(td))
            for p in self._as_repo(root):
                stack.enter_context(p)
            archived = rg.archived_netlists(self.PRED)
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            reqs = rg.plan_requests(MAN, B)
            run_dir = Path(td) / "run"
            for r in reqs:
                d = run_dir / r["tag"]
                d.mkdir(parents=True)
                body = rg.build_request(r, MAN, "batch", 600, 7200)
                if r is reqs[0]:
                    body = rg.build_request(r, MAN, "batch", 1800, 3480)
                if r is reqs[1]:
                    body["analysis"]["args"] = "1e-06 0.02 0 1e-05"
                (d / "request.json").write_text(json.dumps(body))
            (run_dir / reqs[2]["tag"] / "request.json").unlink()
            (run_dir / reqs[3]["tag"] / "request.json").write_text("not json")
            requests = [{"tag": r["tag"], "netlist_sha256_submitted": archived["sha256"][r["tag"]]} for r in reqs[:5]] + [{"tag": r["tag"]} for r in reqs[5:]]
            src = rg.netlist_source(archived, run_dir, requests)
            self.assertEqual((src["kind"], src["record"], src["n_requests"], src["n_netlist_identical"], src["n_request_identical"]),
                             ("predecessor_snapshot", self.PRED, 9, 5, 6))
            self.assertEqual(src["transport_differences"], {reqs[0]["tag"]: {"batch.capacity_wait_s": [600.0, 1800.0], "options.timeout_s": [7200, 3480]}})
            self.assertEqual(src["request_differences"], {reqs[1]["tag"]: ["analysis.args"]})

    def test_netlist_source_flattens_each_recorded_request_pair_once(self):
        """One archived-request comparison per recorded request: the simulation keys and the transport values are both read off it."""
        archived = {"record": "pred", "class": B, "commit": "c" * 40, "sha256": {}, "requests": {"t0": {"options": {"timeout_s": 7200, "save_mode": None}}}}
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            (run_dir / "t0").mkdir()
            (run_dir / "t0" / "request.json").write_text(json.dumps({"options": {"timeout_s": 3480, "save_mode": "netlist"}}))
            with mock.patch.object(rg, "changed_keys", wraps=rg.changed_keys) as spy:
                src = rg.netlist_source(archived, run_dir, [{"tag": "t0"}])
            self.assertEqual(spy.call_count, 1)
            self.assertEqual(src["request_differences"], {"t0": ["options.save_mode"]})
            self.assertEqual(src["transport_differences"], {"t0": {"options.timeout_s": [7200, 3480]}})

    def test_netlist_source_carries_the_launch_commit_and_names_the_verification_commit_apart(self):
        archived = {"record": "pred", "class": B, "commit": "verify" + "0" * 34, "sha256": {}, "requests": {}}
        with tempfile.TemporaryDirectory() as td:
            src = rg.netlist_source(archived, Path(td), [], "launch" + "0" * 34)
            self.assertEqual((src["commit"], src["verified_at_commit"]), ("launch" + "0" * 34, "verify" + "0" * 34))
            self.assertEqual(rg.netlist_source(archived, Path(td), [])["commit"], archived["commit"])

    def test_run_like_for_like_submits_the_archived_deck_and_never_netlists_the_live_tree(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            td = Path(td)
            root = self._repo(td)
            build = td / "build"
            seen = []

            def submit(d, netlist, request, submit_msg, done_label, files=None, submit_only=False):
                seen.append((d.name, netlist, request, submit_only))
                d.mkdir(parents=True)
                (d / "netlist.spice").write_text(netlist)
                (d / "request.json").write_text(json.dumps(request))
                return {"exit": 0, "status": "submitted", "job_id": "klt-sim-1"}

            for p in [*self._as_repo(root), mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "source_state", return_value=self.GI), _no_host_pdk(),
                      mock.patch.object(rg.evidence_store, "preflight_or_exit"), mock.patch.object(rg.sim_common, "klt_version", return_value="test"),
                      mock.patch.object(rg.sim_common, "submit_prepared", side_effect=submit),
                      self._no_live_netlist()]:
                stack.enter_context(p)
            archived = rg.archived_netlists(self.PRED)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(rg.cmd_run(self._run_args(wait_for_capacity=1800.0)), 0)
            self.assertIn(f"like-for-like: every request runs the committed netlist of record {self.PRED}", out.getvalue())
            self.assertCountEqual([s[0] for s in seen], [r["tag"] for r in rg.plan_requests(MAN, B)])
            for tag, netlist, request, submit_only in seen:
                self.assertEqual(netlist, archived["netlists"][tag])
                self.assertEqual((request["options"]["timeout_s"], request["batch"]["capacity_wait_s"], submit_only), (7200, 1800.0, True))
            run_dir = next(p for p in build.iterdir() if p.is_dir())
            meta = json.loads((run_dir / "run.json").read_text())
            self.assertEqual(meta["netlist_source"], {"kind": "predecessor_snapshot", "record": self.PRED, "class": B, "commit": archived["commit"],
                                                      "netlist_sha256": archived["sha256"], "paths": archived["paths"]})
            self.assertEqual((meta["declared"]["requests"], meta["declared"]["points"], meta["run_id"]), (9, 405, run_dir.name))
            seen.clear()
            built = rg.build_request
            stack.enter_context(mock.patch.object(rg, "build_request", side_effect=lambda *a, **k: {**built(*a, **k), "analysis": {"kind": "tran", "args": "1e-06 0.02 0 1e-05"}}))
            with self.assertRaises(SystemExit) as cm:
                rg.cmd_run(self._run_args(run_id="run2"))
            self.assertIn(f"differs from the one record {self.PRED} ran", str(cm.exception))
            self.assertIn("analysis.args", str(cm.exception))
            self.assertEqual(seen, [])
            stack.enter_context(mock.patch.object(rg, "build_request", side_effect=lambda *a, **k: {**built(*a, **k), "options": {**built(*a, **k)["options"], "save_mode": "netlist"}}))
            with self.assertRaises(SystemExit) as cm:
                rg.cmd_run(self._run_args(run_id="run3"))
            self.assertIn(f"differs from the one record {self.PRED} ran", str(cm.exception))
            self.assertIn("options.save_mode", str(cm.exception))
            self.assertEqual(seen, [])

    def test_run_refuses_while_another_submitter_holds_the_run(self):
        import fcntl
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            build = Path(td) / "build"
            (build / "run1").mkdir(parents=True)
            (build / "run1" / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))
            for p in [mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "source_state", return_value=self.GI), _no_host_pdk(),
                      mock.patch.object(rg.evidence_store, "preflight_or_exit"), mock.patch.object(rg.sim_common, "submit_prepared")]:
                stack.enter_context(p)
            with open(build / "run1" / ".submit.lock", "w") as held:
                fcntl.flock(held, fcntl.LOCK_EX)
                with self.assertRaises(SystemExit) as cm:
                    rg.cmd_run(self._run_args(run_id="run1", only_class=None, retry_failed=True, netlist_snapshot=None, submit_only=True))
                self.assertIn("another submit or retry of this run is in progress", str(cm.exception))
            rg.sim_common.submit_prepared.assert_not_called()

    def test_snapshot_refuses_a_manifest_that_dropped_a_request_the_predecessor_ran(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            root = self._repo(Path(td))
            for p in self._as_repo(root):
                stack.enter_context(p)
            planned = rg.plan_requests(MAN, B)
            gone = planned[0]["tag"]
            stack.enter_context(mock.patch.object(rg, "plan_requests", return_value=planned[1:]))
            with self.assertRaises(SystemExit) as cm:
                rg.archived_netlists(self.PRED)
            self.assertIn("no longer declares 1 request(s)", str(cm.exception))
            self.assertIn(gone, str(cm.exception))

    def test_retry_cannot_change_the_netlist_source_of_a_run(self):
        for launched, again in ((self.PRED, self.OTHER), (None, self.PRED)):
            with self.subTest(launched=launched, again=again), tempfile.TemporaryDirectory() as td:
                build = Path(td)
                (build / "run1").mkdir()
                (build / "run1" / "run.json").write_text(json.dumps({"netlist_source": None if not launched else {"record": launched}}))
                with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "source_state", return_value=self.GI), _no_host_pdk(), \
                        mock.patch.object(rg.evidence_store, "preflight_or_exit"), mock.patch.object(rg, "archived_netlists") as resolve:
                    with self.assertRaises(SystemExit) as cm:
                        rg.cmd_run(self._run_args(run_id="run1", only_class=None, retry_failed=True, netlist_snapshot=again))
                    self.assertIn("a retry cannot change the netlist source of a run", str(cm.exception))
                    resolve.assert_not_called()

    def test_retry_of_a_like_for_like_run_resolves_the_launched_record_again(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            td = Path(td)
            root = self._repo(td)
            build = td / "build"
            (build / "run1").mkdir(parents=True)
            for p in self._as_repo(root):
                stack.enter_context(p)
            archived = rg.archived_netlists(self.PRED)
            (build / "run1" / "run.json").write_text(json.dumps({"submit_mode": "submit-only", "netlist_source": {"kind": "predecessor_snapshot", "record": self.PRED, "class": B, "commit": archived["commit"],
                                                                                     "netlist_sha256": archived["sha256"], "paths": archived["paths"]}}))
            first = rg.plan_requests(MAN, B)[0]["tag"]
            for p in [mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "source_state", return_value=self.GI), _no_host_pdk(),
                      mock.patch.object(rg.evidence_store, "preflight_or_exit"), self._no_live_netlist(), mock.patch.object(rg.sim_common, "klt_version", return_value="test"),
                      mock.patch.object(rg.sim_common, "submit_prepared", return_value={"exit": 0, "status": "submitted", "job_id": "klt-sim-2"}),
                      contextlib.redirect_stdout(io.StringIO())]:
                stack.enter_context(p)
            resolve = stack.enter_context(mock.patch.object(rg, "archived_netlists", return_value=archived))
            self.assertEqual(rg.cmd_run(self._run_args(run_id="run1", only_class=None, retry_failed=True, netlist_snapshot=None, only=[first])), 0)
            resolve.assert_called_once_with(self.PRED, None)
            self.assertEqual(rg.sim_common.submit_prepared.call_args.args[1], archived["netlists"][first])
            meta = json.loads((build / "run1" / "run.json").read_text())
            self.assertEqual(meta["retries"][0]["results"], [{"tag": first, "exit": 0, "status": "submitted", "job_id": "klt-sim-2"}])
            self.assertEqual(meta["netlist_source"]["record"], self.PRED)

    def test_retry_resubmits_a_confirmed_interruption_and_keeps_a_live_or_unattached_job(self):
        reqs = rg.plan_requests(MAN, B)
        reclaimed, live, done = (r["tag"] for r in reqs[:3])
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            td = Path(td)
            build = td / "build"
            run = build / "run1"
            for tag in (reclaimed, live, done):
                (run / tag).mkdir(parents=True)
                (run / tag / "job.json").write_text(json.dumps({"job_id": f"klt-sim-{tag}"}))
            (run / reclaimed / "report.json").write_text(json.dumps({"corners": [{"diagnostics": [{"code": "batch_job_interrupted"}]}]}))
            (run / done / "report.json").write_text(json.dumps({"corners": [{"status": "pass"}]}))
            (run / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))
            for p in [mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "source_state", return_value=self.GI), _no_host_pdk(),
                      mock.patch.object(rg.evidence_store, "preflight_or_exit"), mock.patch.object(rg, "tb_netlist_head", return_value="* head\n"), mock.patch.object(rg, "build_netlist", return_value="* deck\n"), mock.patch.object(rg.sim_common, "klt_version", return_value="test"),
                      mock.patch.object(rg.sim_common, "submit_prepared", return_value={"exit": 0, "status": "submitted", "job_id": "klt-sim-new"}),
                      contextlib.redirect_stdout(io.StringIO())]:
                stack.enter_context(p)
            args = self._run_args(run_id="run1", only_class=None, retry_failed=True, netlist_snapshot=None, only=[reclaimed, live, done], submit_only=True)
            self.assertEqual(rg.cmd_run(args), 0)
            self.assertEqual([c.args[0].name for c in rg.sim_common.submit_prepared.call_args_list], [reclaimed])

    def test_retry_keeps_a_pending_launch_at_the_selection_and_again_under_the_request_lock(self):
        """Both places `run --retry-failed` applies `pending_launch`, each on a request the other cannot hold: the selection keeps a
        launched, uncollected request and says so; a request that gains a receipt naming a job after the selection (no report yet, so
        nothing but the pending rule keeps it) is decided again under its lock; a refused launch is submitted."""
        live, raced, refused = (r["tag"] for r in rg.plan_requests(MAN, B)[:3])
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            build = Path(td) / "build"
            run = build / "run1"
            for tag in (live, raced, refused):
                (run / tag).mkdir(parents=True)
            (run / live / "job.json").write_text(json.dumps({"job_id": "klt-sim-live"}))
            (run / refused / "job.json").write_text(json.dumps({"status": "error"}))
            (run / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only"}))

            def netlisted_after_another_launch(*a):  # the retry netlists between its selection and the request locks
                (run / raced / "job.json").write_text(json.dumps({"job_id": "klt-sim-raced"}))
                return "* head\n"

            out = io.StringIO()
            for p in [mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "source_state", return_value=self.GI), _no_host_pdk(),
                      mock.patch.object(rg.evidence_store, "preflight_or_exit"), mock.patch.object(rg, "tb_netlist_head", side_effect=netlisted_after_another_launch),
                      mock.patch.object(rg, "build_netlist", return_value="* deck\n"), mock.patch.object(rg.sim_common, "klt_version", return_value="test"),
                      mock.patch.object(rg.sim_common, "submit_prepared", return_value={"exit": 0, "status": "submitted", "job_id": "klt-sim-new"}),
                      contextlib.redirect_stdout(out)]:
                stack.enter_context(p)
            args = self._run_args(run_id="run1", only_class=None, retry_failed=True, netlist_snapshot=None, only=[live, raced, refused], submit_only=True)
            self.assertEqual(rg.cmd_run(args), 0)
            self.assertEqual([c.args[0].name for c in rg.sim_common.submit_prepared.call_args_list], [refused])
            log = out.getvalue()
            self.assertIn(f"[kept]   {live}: launched with --submit-only and not collected yet; `collect --run-id run1` attaches to it, a retry would launch it twice", log)
            self.assertIn("retrying 2 request(s) without a usable report", log)
            self.assertIn(f"[kept]   {raced}: collected or launched since the retry was selected; not launched again", log)
            self.assertEqual(json.loads((run / "run.json").read_text())["retries"][0]["results"], [
                {"tag": raced, "skipped": "collected or launched by another command since the retry was selected"},
                {"tag": refused, "exit": 0, "status": "submitted", "job_id": "klt-sim-new"}])

    def test_retry_of_a_blocking_run_attaches_to_a_polled_out_job_and_submits_nothing(self):
        tag = rg.plan_requests(MAN, B)[0]["tag"]
        polled = json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": "interrupted"}},
                             "corners": [{"diagnostics": [{"code": "batch_poll_timeout"}]}]})
        answer = json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": "done"}}, "corners": [{"status": "pass"}], "status": "pass"})
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            build = Path(td) / "build"
            d = build / "run1" / tag
            d.mkdir(parents=True)
            (d / "report.json").write_text(polled)
            (build / "run1" / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "blocking"}))
            for p in [mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "source_state", return_value=self.GI), _no_host_pdk(),
                      mock.patch.object(rg.evidence_store, "preflight_or_exit"), mock.patch.object(rg, "tb_netlist_head", return_value="* head\n"),
                      mock.patch.object(rg.sim_common, "klt_version", return_value="test"), mock.patch.object(rg.sim_common, "submit_prepared"),
                      contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())]:
                stack.enter_context(p)
            args = self._run_args(run_id="run1", only_class=None, retry_failed=True, netlist_snapshot=None, only=[tag], submit_only=False)
            # an attach that fails (klt's error envelope) or polls out again keeps the report that names the job
            for unanswered in ('{"error": {"code": "x"}}', polled):
                with mock.patch.object(rg.sim_common.subprocess, "run", return_value=mock.Mock(returncode=1, stdout=unanswered, stderr="")):
                    self.assertEqual(rg.cmd_run(args), 0)
                self.assertEqual((d / "report.json").read_text(), polled)
            with mock.patch.object(rg.sim_common.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=answer, stderr="")) as klt:
                self.assertEqual(rg.cmd_run(args), 0)
            cmd = klt.call_args.args[0]
            self.assertEqual(cmd[cmd.index("--attach") + 1], "klt-sim-1")
            self.assertEqual((d / "report.json").read_text(), answer)
            self.assertEqual((d / "attempt1" / "report.json").read_text(), polled)
            rg.sim_common.submit_prepared.assert_not_called()

    POLLED = json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": "running"}}, "corners": [{"diagnostics": [{"code": "batch_poll_timeout"}]}]})
    ANSWER = json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": "done"}}, "corners": [{"status": "pass"}], "status": "pass"})

    def _polled_out_blocking_run(self, td: Path, stack: contextlib.ExitStack):
        """A blocking run whose one request holds only its poll-timeout report: (request dir, ``run --retry-failed`` args, the captured log)."""
        tag = rg.plan_requests(MAN, B)[0]["tag"]
        d = td / "build" / "run1" / tag
        d.mkdir(parents=True)
        (d / "report.json").write_text(self.POLLED)
        (d / "klt.stderr").write_text("polling\n")
        (td / "build" / "run1" / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "blocking"}))
        log = io.StringIO()
        for p in [mock.patch.object(rg, "BUILD", td / "build"), mock.patch.object(rg, "source_state", return_value=self.GI), _no_host_pdk(),
                  mock.patch.object(rg.evidence_store, "preflight_or_exit"), mock.patch.object(rg, "tb_netlist_head", return_value="* head\n"),
                  mock.patch.object(rg.sim_common, "klt_version", return_value="test"), mock.patch.object(rg.sim_common, "submit_prepared"),
                  contextlib.redirect_stdout(log), contextlib.redirect_stderr(io.StringIO())]:
            stack.enter_context(p)
        return d, self._run_args(run_id="run1", only_class=None, retry_failed=True, netlist_snapshot=None, only=[tag], submit_only=False), log

    def test_an_answer_that_could_not_be_published_leaves_the_polled_report_for_the_next_retry_to_attach_to(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            d, args, _ = self._polled_out_blocking_run(Path(td), stack)
            klt = stack.enter_context(mock.patch.object(rg.sim_common.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=self.ANSWER, stderr="")))
            replace = os.replace

            def full_disk(src, dst):  # only the swap of the active report fails
                if Path(dst) == d / "report.json":
                    raise OSError(28, "No space left on device")
                return replace(src, dst)

            with mock.patch.object(rg.sim_common.os, "replace", side_effect=full_disk), self.assertRaises(OSError):
                rg.cmd_run(args)
            # the job id is still where a retry looks for it, and nothing is left half-archived or staged
            self.assertEqual((d / "report.json").read_text(), self.POLLED)
            self.assertEqual(sorted(p.name for p in d.iterdir() if not p.name.startswith(".")), ["klt.stderr", "report.json"])
            self.assertEqual(rg.cmd_run(args), 0)  # the fault has cleared
            self.assertEqual([c.args[0][c.args[0].index("--attach") + 1] for c in klt.call_args_list], ["klt-sim-1", "klt-sim-1"])
            self.assertEqual((d / "report.json").read_text(), self.ANSWER)
            self.assertEqual((d / "attempt1" / "report.json").read_text(), self.POLLED)
            self.assertEqual((d / "attempt1" / "klt.stderr").read_text(), "polling\n")
            self.assertFalse((d / "attempt2").exists())
            rg.sim_common.submit_prepared.assert_not_called()

    def test_a_client_notice_ahead_of_the_answer_is_not_published_and_the_job_is_not_submitted_again(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            d, args, log = self._polled_out_blocking_run(Path(td), stack)
            with mock.patch.object(rg.sim_common.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="notice: attached\n" + self.ANSWER, stderr="")) as klt:
                self.assertEqual(rg.cmd_run(args), 0)
            self.assertEqual(klt.call_count, 1)
            self.assertEqual((d / "report.json").read_text(), self.ANSWER)  # the document alone: the retry reader parses strictly
            self.assertTrue(rg.sim_common.report_usable(d / "report.json"))
            self.assertIn("notice: attached", log.getvalue())
            self.assertIn("report status pass", log.getvalue())
            rg.sim_common.submit_prepared.assert_not_called()

    def _mock_fleet(self, td: Path, stack: contextlib.ExitStack, submit_reply: str):
        """The real submit and retry paths on a mock fleet (only klt itself is faked): a submit answers ``submit_reply``, an attach ``ANSWER``.
        Returns (the request's tag, the klt commands as they are made, the captured log)."""
        tag = rg.plan_requests(MAN, B)[0]["tag"]
        cmds, log = [], io.StringIO()

        def klt(cmd, **kw):
            cmds.append(cmd)
            return mock.Mock(returncode=0, stdout=self.ANSWER if "--attach" in cmd else submit_reply, stderr="")

        for p in [mock.patch.object(rg, "BUILD", td / "build"), mock.patch.object(rg, "source_state", return_value=self.GI), _no_host_pdk(),
                  mock.patch.object(rg.evidence_store, "preflight_or_exit"), mock.patch.object(rg, "tb_netlist_head", return_value="* head\n"),
                  mock.patch.object(rg, "build_netlist", return_value="* deck\n"), mock.patch.object(rg.sim_common, "klt_version", return_value="test"),
                  mock.patch.object(rg.sim_common.subprocess, "run", side_effect=klt), contextlib.redirect_stdout(log), contextlib.redirect_stderr(io.StringIO())]:
            stack.enter_context(p)
        return tag, cmds, log

    def _blocking_args(self, tag: str, **kw) -> mock.Mock:
        return self._run_args(run_id="run1", only_class=None, netlist_snapshot=None, only=[tag], submit_only=False, **kw)

    def test_a_blocking_submit_that_polls_out_is_attached_to_by_the_retry_with_or_without_a_client_notice(self):
        """The first submit through ``run --retry-failed``: one submission and one attach, whatever klt printed ahead of the poll-timeout report."""
        for notice in ("", "notice: submitted\n"):
            with self.subTest(notice=notice), tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
                tag, cmds, log = self._mock_fleet(Path(td), stack, notice + self.POLLED)
                d = Path(td) / "build" / "run1" / tag
                self.assertEqual(rg.cmd_run(self._blocking_args(tag)), 0)
                self.assertEqual((d / "report.json").read_text(), self.POLLED)  # the document alone: the retry reads it strictly
                meta = json.loads((d.parent / "run.json").read_text())
                self.assertEqual([(r["tag"], r["job_id"]) for r in meta["submit_results"]], [(tag, "klt-sim-1")])
                self.assertEqual(rg.cmd_run(self._blocking_args(tag, retry_failed=True)), 0)
                submits, attaches = [c for c in cmds if "--attach" not in c], [c[c.index("--attach") + 1] for c in cmds if "--attach" in c]
                self.assertEqual((len(submits), attaches), (1, ["klt-sim-1"]))
                self.assertIn("retrying 0 request(s)", log.getvalue())
                self.assertEqual(((d / "report.json").read_text(), (d / "attempt1" / "report.json").read_text()), (self.ANSWER, self.POLLED))
                kept = d / "attempt1" / rg.sim_common.STDOUT_NOTICE_NAME  # the notice stays a diagnostic of the report it preceded
                self.assertEqual(kept.read_text() if kept.exists() else "", notice)
                self.assertIn(notice.strip(), log.getvalue())
                self.assertEqual(rg.cmd_run(self._blocking_args(tag, retry_failed=True)), 0)  # answered: a further retry does nothing
                self.assertEqual(len(cmds), 2)

    def test_a_blocking_report_already_written_with_a_client_notice_is_recovered_by_the_retry(self):
        """``report.json`` as the submit used to write it (klt's whole stdout): the retry recovers the job it names, zero new submissions."""
        for name, report, attaches in (("polled out", self.POLLED, ["klt-sim-1"]), ("answered", self.ANSWER, [])):
            with self.subTest(name), tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
                tag, cmds, log = self._mock_fleet(Path(td), stack, self.POLLED)
                d = Path(td) / "build" / "run1" / tag
                d.mkdir(parents=True)
                (d / "report.json").write_text("notice: submitted\n" + report)
                (d.parent / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "blocking"}))
                self.assertEqual(rg.cmd_run(self._blocking_args(tag, retry_failed=True)), 0)
                self.assertEqual([c[c.index("--attach") + 1] for c in cmds if "--attach" in c], attaches)
                self.assertEqual([c for c in cmds if "--attach" not in c], [])
                self.assertIn("retrying 0 request(s)", log.getvalue())
                self.assertEqual((d / "report.json").read_text(), self.ANSWER)
                self.assertTrue(rg.sim_common.report_usable(d / "report.json", require_corner_result=True))
                where = d / "attempt1" if attaches else d
                self.assertEqual((where / rg.sim_common.STDOUT_NOTICE_NAME).read_text(), "notice: submitted\n")

    def test_retry_cannot_switch_submit_mode_before_anything_is_submitted(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            td = Path(td)
            build = td / "build"
            (build / "run1").mkdir(parents=True)
            (build / "run1" / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "blocking"}))
            for p in [mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "source_state", return_value=self.GI), _no_host_pdk(),
                      mock.patch.object(rg.evidence_store, "preflight_or_exit"), mock.patch.object(rg.sim_common, "klt_version", return_value="test"),
                      mock.patch.object(rg.sim_common, "submit_prepared")]:
                stack.enter_context(p)
            with self.assertRaises(SystemExit) as cm:
                rg.cmd_run(self._run_args(run_id="run1", only_class=None, retry_failed=True, netlist_snapshot=None, submit_only=True))
            self.assertIn("cannot switch", str(cm.exception))
            rg.sim_common.submit_prepared.assert_not_called()

    def test_record_of_a_like_for_like_run_names_its_predecessor_and_what_ran(self):
        fixed = _dt.datetime(2030, 1, 2, 3, 4, 5, tzinfo=_dt.timezone.utc)

        class FixedDT(_dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return fixed

        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack:
            td = Path(td)
            root = self._repo(td)
            build, here = td / "build", td / "here"
            (build / "run1").mkdir(parents=True)
            here.mkdir()
            for p in self._as_repo(root):
                stack.enter_context(p)
            archived = rg.archived_netlists(self.PRED)
            reqs = rg.plan_requests(MAN, B)
            for r in reqs:
                d = build / "run1" / r["tag"]
                d.mkdir()
                (d / "request.json").write_text(json.dumps(rg.build_request(r, MAN, "batch", 1800 if r is reqs[0] else 600, 3480 if r is reqs[0] else 7200)))
            (build / "run1" / "run.json").write_text(json.dumps({"klt_client": "test", "source": {"dirty": False}, "netlist_source": {
                "kind": "predecessor_snapshot", "record": self.PRED, "class": B, "commit": archived["commit"], "netlist_sha256": archived["sha256"], "paths": archived["paths"]}}))
            real = rg.analyze_request

            def an(r, run_dir, man, corners_dir, write=True):
                res = real(r, run_dir, man, corners_dir, write=write)
                res["info"]["netlist_sha256_submitted"] = archived["sha256"][r["tag"]]
                return res

            def record(supersedes, only_class):
                ns = mock.Mock(run_id="run1", notes_file=None, author="t", supersedes=supersedes, allow_dirty=False, allow_deck_drift=False, only_class=only_class)
                for p in [mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "HERE", here), mock.patch.object(rg, "datetime", FixedDT),
                          mock.patch.object(rg, "source_state", return_value=self.GI), mock.patch.object(rg, "analyze_request", side_effect=an),
                          mock.patch.object(rg, "archived_netlists", return_value=archived),
                          mock.patch.object(rg.evidence_store, "stage_dir_for", side_effect=lambda bench, rid: td / "stage" / rid),
                          mock.patch.object(rg.evidence_store, "preflight_or_exit"), _no_host_pdk(),
                          contextlib.redirect_stdout(io.StringIO())]:
                    stack.enter_context(p)
                return rg.cmd_record(ns)

            with self.assertRaises(SystemExit) as cm:
                record(self.OTHER, None)
            self.assertIn(f"--supersedes {self.PRED}", str(cm.exception))
            self.assertFalse((here / "records").exists())
            with self.assertRaises(SystemExit) as cm:
                record(self.PRED, A)
            self.assertIn(f"--only-class {A} was not run", str(cm.exception))
            self.assertFalse((here / "records").exists())
            self.assertEqual(record(self.PRED, None), 0)
            recs = list((here / "records").glob("*.json"))
            self.assertEqual(len(recs), 1)
            rec = json.loads(recs[0].read_text())
            self.assertEqual((rec["class"], rec["supersedes"], rec["record_id"].endswith(f"-{B}")), (B, self.PRED, True))
            src = rec["netlist_source"]
            self.assertEqual((src["kind"], src["record"], src["commit"], src["n_requests"], src["n_netlist_identical"], src["n_request_identical"]),
                             ("predecessor_snapshot", self.PRED, archived["commit"], 9, 9, 9))
            self.assertEqual(src["request_differences"], {})
            self.assertEqual(src["transport_differences"], {reqs[0]["tag"]: {"batch.capacity_wait_s": [600.0, 1800], "options.timeout_s": [7200, 3480]}})
            md = recs[0].with_suffix(".md").read_text()
            self.assertIn(f"- **Netlist source**: archived netlist snapshots of superseded record `{self.PRED}`", md)
            self.assertIn("9 of 9 submitted netlists are byte-identical", md)
            self.assertIn(f"transport guards that differ [ran, submitted] {src['transport_differences']}", md)
            self.assertIn(f"**Supersedes**: {self.PRED}", md)

    def test_record_refuses_a_run_whose_committed_netlists_no_longer_match(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            build, here = td / "build", td / "here"
            (build / "run1").mkdir(parents=True)
            here.mkdir()
            (build / "run1" / "run.json").write_text(json.dumps({"klt_client": "test", "source": {"dirty": False}, "netlist_source": {
                "kind": "predecessor_snapshot", "record": self.PRED, "class": B, "commit": "f" * 40, "netlist_sha256": {"vdd_control": "0" * 64}, "paths": {}}}))
            archived = {"record": self.PRED, "class": B, "commit": "f" * 40, "sha256": {"vdd_control": "1" * 64}}
            ns = mock.Mock(run_id="run1", notes_file=None, author="t", supersedes=self.PRED, allow_dirty=False, allow_deck_drift=False, only_class=None)
            with mock.patch.object(rg, "BUILD", build), mock.patch.object(rg, "HERE", here), mock.patch.object(rg, "source_state", return_value=self.GI), \
                    mock.patch.object(rg, "archived_netlists", return_value=archived), _no_host_pdk(), _fake_store():
                with self.assertRaises(SystemExit) as cm:
                    rg.cmd_record(ns)
            self.assertIn("differ from the ones run run1 submitted", str(cm.exception))
            self.assertFalse((here / "records").exists())


class CompareRecords(unittest.TestCase):
    """compare_records: physical deltas only on resolved points, three revisions kept apart, a matrix that sums."""

    @staticmethod
    def _rec(rid, outcomes, bias, netlist_source=None, sha="a" * 40):
        pts = [{"tag": "r", "id": f"p{i}", "outcome": o, "check": {"baseline": {"delivered_bias_a": b}}} for i, (o, b) in enumerate(zip(outcomes, bias))]
        return {"record_id": rid, "class": "B", "run_source": {"sha_full": sha}, "git": {"sha_full": "g" * 40}, "points": pts, "summary": {"total": {}}, "netlist_source": netlist_source}

    def test_circuit_revision_only_where_the_predecessor_ran_the_live_testbench(self):
        import compare_records as cmp
        live = self._rec("old", ["PASS"], [1.0], sha="c" * 40)
        ns = {"kind": "predecessor_snapshot", "record": "old", "commit": "s" * 40}
        new = self._rec("new", ["PASS"], [1.0], netlist_source=ns)
        self.assertEqual(cmp.provenance(new, live)["deck_source"]["record_circuit_revision"], "c" * 40)
        # a predecessor that itself re-ran archived decks says nothing about the circuit: no revision is invented
        replay = self._rec("old", ["PASS"], [1.0], netlist_source={"kind": "predecessor_snapshot", "record": "older", "commit": "x" * 40}, sha="d" * 40)
        self.assertNotIn("record_circuit_revision", cmp.provenance(new, replay)["deck_source"])

    def test_snapshot_commit_is_the_launch_commit_from_the_archived_run_json(self):
        import compare_records as cmp
        with tempfile.TemporaryDirectory() as td, mock.patch.object(cmp, "SNAPSHOTS", Path(td)):
            (Path(td) / "new").mkdir()
            (Path(td) / "new" / "run.json").write_text(json.dumps({"netlist_source": {"commit": "launch"}}))
            rec = self._rec("new", ["PASS"], [1.0], netlist_source={"kind": "predecessor_snapshot", "record": "old", "commit": "grading"})
            self.assertEqual(cmp.launch_snapshot_commit(rec), ("launch", "grading"))
            ds = cmp.provenance(rec)["deck_source"]
            self.assertEqual((ds["snapshot_commit"], ds["verified_at_commit"]), ("launch", "grading"))
            rec2 = self._rec("other", ["PASS"], [1.0], netlist_source={"kind": "predecessor_snapshot", "record": "old", "commit": "only"})
            # no archived run.json and the older format: ``commit`` is the GRADING commit, the launch commit is unknown
            self.assertEqual(cmp.launch_snapshot_commit(rec2), (None, "only"))
            self.assertIn("unknown", cmp.provenance(rec2)["deck_source"]["snapshot_commit_note"])
            rec3 = self._rec("cur", ["PASS"], [1.0], netlist_source={"kind": "predecessor_snapshot", "record": "old", "commit": "L", "verified_at_commit": "G"})
            self.assertEqual(cmp.launch_snapshot_commit(rec3), ("L", "G"))

    def test_dirty_predecessor_qualifies_the_circuit_revision(self):
        import compare_records as cmp
        live = self._rec("old", ["PASS"], [1.0], sha="c" * 40)
        live["run_source"]["dirty"] = True
        new = self._rec("new", ["PASS"], [1.0], netlist_source={"kind": "predecessor_snapshot", "record": "old", "commit": "s" * 40})
        self.assertIn("dirty", cmp.provenance(new, live)["deck_source"]["record_circuit_revision_note"])

    def test_relative_deltas_only_for_points_resolved_on_both_sides(self):
        import compare_records as cmp
        old = self._rec("old", ["PASS", "NONPHYSICAL", "FAIL", "UNRESOLVED"], [1.0, 1.0, 1.0, 1.0], sha="o" * 40)
        new = self._rec("new", ["PASS", "NONPHYSICAL", "FAIL", "UNRESOLVED"], [1.1, 2.0, 1.2, 3.0], {"kind": "predecessor_snapshot", "record": "old", "commit": "c" * 40}, "n" * 40)
        c = cmp.compare(old, new)
        self.assertEqual(c["unchanged_verdict_deltas"]["baseline delivered bias"]["points"], 2)
        self.assertEqual([p["resolved_both"] for p in c["points"]], [True, False, True, False])
        self.assertEqual(c["points"][1]["values"]["baseline delivered bias"]["new"], 2.0e6)  # raw value kept
        self.assertEqual(c["successor"]["submission_revision"], "n" * 40)
        self.assertEqual(c["successor"]["deck_source"]["record_circuit_revision"], "o" * 40)
        self.assertNotIn("circuit_revision", c["successor"])

    def test_markdown_matrix_includes_successor_only_columns_and_sums_to_every_point(self):
        import compare_records as cmp
        old = self._rec("old", ["PASS", "PASS", "NOT_COVERED"], [1.0] * 3)
        new = self._rec("new", ["PASS", "NONPHYSICAL", "UNRESOLVED"], [1.0] * 3)
        text = cmp.render(cmp.compare(old, new))
        self.assertIn("3 of 3 points", text)
        self.assertIn("NONPHYSICAL", text.split("Verdict transitions")[1].split("\n")[1])
        self.assertIn("UNRESOLVED", text.split("Verdict transitions")[1].split("\n")[1])

    def test_points_only_one_side_carries_are_lost_or_gained_coverage_in_both_directions(self):
        import compare_records as cmp
        full = self._rec("full", ["PASS", "FAIL", "PASS"], [1.0] * 3)
        part = self._rec("part", ["PASS"], [1.0])
        lost = cmp.compare(full, part)
        self.assertEqual((len(lost["points"]), lost["verdict_matrix"]["PASS"]["ABSENT"], lost["verdict_matrix"]["FAIL"]["ABSENT"]), (3, 1, 1))
        text = cmp.render(lost)
        self.assertIn("3 of 3 points", text)
        self.assertIn("3 of 3 points", text.split("Verdict transitions")[1])
        self.assertIn("2 lost coverage, 0 gained coverage", text)
        self.assertEqual(lost["requests_absent_from_successor"], [])
        gained = cmp.compare(part, full)
        self.assertEqual(gained["verdict_matrix"]["ABSENT"]["PASS"] + gained["verdict_matrix"]["ABSENT"]["FAIL"], 2)
        self.assertIn("0 lost coverage, 2 gained coverage", cmp.render(gained))
        dropped = self._rec("d", [], [])
        self.assertEqual(cmp.compare(full, dropped)["requests_absent_from_successor"], ["r"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
