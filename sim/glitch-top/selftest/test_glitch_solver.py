#!/usr/bin/env python3
"""Targeted tests for sim/glitch-top/run_glitch_solver.py (issue #698).  No simulation, no fleet, standard library only.

    python3 -I sim/glitch-top/selftest/test_glitch_solver.py
"""

from __future__ import annotations

import contextlib
import copy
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

import run_glitch_campaign as rg  # noqa: E402
import run_glitch_solver as rs  # noqa: E402

MAN = json.loads((HERE.parent / "experiment.json").read_text())
A, B = rs.gc.CLASS_A, rs.gc.CLASS_B
TAG_A = rg.plan_requests(MAN, A)[0]["tag"]
TAG_B = rg.plan_requests(MAN, B)[0]["tag"]
#: The testbench head of a built deck, with the one options line every archived deck carries.
TB_HEAD = "* head\n" + rs.ARCHIVED_OPTIONS + "\n"

FAKE_PDK = SimpleNamespace(variant="sky130A", installed_commit="0" * 40, matches_pin=True)
GI = {"sha": "abc1234", "sha_full": "abc1234" + "0" * 33, "branch": "t", "dirty": False, "pushed_to_remote": True, "remote_branches": []}
HEAD = rg.cr.git("rev-parse", "--verify", "HEAD^{commit}")


def _no_host_pdk():
    return mock.patch.object(rs.cr, "resolve_pdk", return_value=FAKE_PDK)


def _fake_store():
    """Hermetic stand-in for the artifact store: no broker, no klt."""
    def store(bench, record_id, stage_dir):
        return (rs.REPO_ROOT / "manifests" / "artifacts" / f"{bench}-{record_id}.manifest.json",
                rs.REPO_ROOT / "manifests" / "artifacts" / f"{bench}-{record_id}.summary.md")
    stack = contextlib.ExitStack()
    stack.enter_context(mock.patch.object(rs.evidence_store, "preflight_or_exit", return_value=None))
    stack.enter_context(mock.patch.object(rs.evidence_store, "store_or_exit", side_effect=store))
    return stack


def _archived(r: dict):
    """One archived deck/request pair in the shape `run_glitch_campaign.archived_netlists()` returns, for a built request `r`."""
    tag, cls = r["tag"], r["cls"]
    deck = rg.build_netlist(TB_HEAD, r)
    return {"record": "succ", "class": cls, "commit": HEAD, "netlists": {tag: deck}, "requests": {tag: rg.build_request(r, MAN, "batch")},
            "sha256": {tag: hashlib.sha256(deck.encode()).hexdigest()}, "paths": {tag: f"sim/glitch-top/netlist-snapshots/succ/{tag}.netlist.spice"}}


def _unit(tag: str, variant: str, cls: str = A):
    return {"name": f"{tag}__{variant}", "dir": f"{tag}/{variant}", "tag": tag, "variant": variant, "class": cls}


def _write_unit(run_dir: Path, u: dict, deck: str, request: dict, wave: Path | None, *, reported_sha: str | None = None) -> None:
    """A unit directory as a collected fleet job leaves it: deck, request, corner deck, log and report with one tt/3.3 V corner."""
    d = run_dir / u["dir"]
    d.mkdir(parents=True)
    (d / "netlist.spice").write_text(deck)
    (d / "request.json").write_text(json.dumps(request))
    (d / "ng.log").write_text("ngspice-47 done\n")
    (d / "corner.spice").write_text(".lib /opt/pdk/sky130A/libs.tech/combined/sky130.lib.spice tt\n.temp 27\n.include netlist.spice\n")
    corner = {"process": "tt", "supply_v": {"vset": 3.3}, "temperature_c": 27.0, "status": "pass", "runtime_s": 1.0, "diagnostics": [], "measurements": []}
    if wave is not None:
        corner["artifacts"] = {"waveform": str(wave), "log": str(d / "ng.log"), "deck": str(d / "corner.spice"), "raw_bytes": 5000000}
    else:
        corner["artifacts"] = {"log": str(d / "ng.log"), "deck": str(d / "corner.spice")}
    remote = {"job_id": f"klt-sim-{u['name'][:4]}", "instance_type": "m6i.4xlarge", "lifecycle": "spot", "state": "done",
              "runner_klt_version": "0.10.0", "client_klt_version": "0.10.8", "elapsed_seconds": 200, "exit_code": "0",
              "worker_environment": {"pdk": {"stamp_text": "open_pdks " + rs.cr.load_pin()["open_pdks_commit"]}}}
    (d / "report.json").write_text(json.dumps({"status": "pass", "environment": {"netlist_sha256": reported_sha, "remote": remote,
                                                                              "request_id": "req-1"}, "corners": [corner]}))


def _fixture_stimulus(name: str) -> dict:
    with gzip.open(HERE / f"{name}.wave.json.gz", "rt") as fh:
        return json.load(fh)["stimulus"]


def _run_entry(verdict, **values):
    ph = {"ok": verdict in ("PASS", "FAIL")}
    if not ph["ok"]:
        ph.update({"node_violations": {"v(xdut.xtemp.na)": {"count": 3, "min": -2.0, "max": 9.0e5, "t_first_s": 0.013}},
                   "node_violation_phase": "post-glitch", "supply_current_reversed_at_end": False, "supply_current_reversed_at_baseline": False,
                   "isup_end_a": 2e-5, "isup_baseline_a": 2e-5})
    return {"verdict": verdict, "fail_codes": ["reassert_after_recovery"] if verdict == "FAIL" else [], "unresolved_reasons": [],
            "job_id": None, "physical": ph, "values": values}


BASE_VALUES = {"POR_RAW dwell < V_MID": 240.0, "POR_RAW min": 0.4, "peak injected current": 2.0, "baseline delivered bias": 0.78,
               "release before t0": 2.5, "release after t0": 9.1, "recovery delay": 0.7}
PRED_PASS = {"verdict": "PASS", "fail_codes": [], "values": dict(BASE_VALUES)}
SUCC_NONPHYS = {"verdict": "NONPHYSICAL", "fail_codes": [], "physical": {"ok": False}}


class VariantDeck(unittest.TestCase):
    def test_the_control_is_the_archived_deck_byte_for_byte(self):
        deck = "* a\n.options method=gear trtol=50\n* b\n"
        self.assertIs(rs.variant_deck(deck, "default"), deck)

    def test_a_variant_changes_exactly_the_one_options_line(self):
        deck = "* head\n.options method=gear trtol=50\nX 1 0\n"
        self.assertEqual(rs.variant_deck(deck, "klu"), "* head\n.options method=gear trtol=50 klu\nX 1 0\n")
        self.assertEqual(rs.variant_deck(deck, "trap"), "* head\n.options method=trap trtol=50\nX 1 0\n")
        changed = rs.variant_deck(deck, "reltol2e-4-klu").split("\n")
        self.assertEqual([a != b for a, b in zip(deck.split("\n"), changed)], [False, True, False, False])

    def test_a_deck_without_exactly_one_declared_options_line_is_refused(self):
        for deck in ("* head\n.options method=gear\n", ".options method=gear trtol=50\n.options method=gear trtol=50\n"):
            with self.subTest(deck=deck), self.assertRaises(SystemExit):
                rs.variant_deck(deck, "klu")

    def test_every_declared_variant_applies_to_every_committed_successor_deck(self):
        for cls, pair in rs.PAIRS.items():
            archived = rg.archived_netlists(pair["successor"], cls)
            for tag, deck in archived["netlists"].items():
                for v in rs.VARIANTS:
                    with self.subTest(cls=cls, tag=tag, v=v):
                        got = rs.variant_deck(deck, v)
                        self.assertEqual(got.count("\n.options "), 1)
                        self.assertIn("\n" + rs.VARIANTS[v][0] + "\n", got)
                        diff = [(a, b) for a, b in zip(deck.split("\n"), got.split("\n")) if a != b]
                        self.assertEqual(len(diff), 0 if v == "default" else 1)
                        self.assertEqual(len(got.split("\n")), len(deck.split("\n")))

    def test_each_variant_is_a_different_options_line_from_the_default(self):
        lines = [rs.VARIANTS[v][0] for v in rs.VARIANTS]
        self.assertEqual(len(set(lines)), len(lines))


class VariantRequest(unittest.TestCase):
    archived = {"netlist": "netlist.spice", "backend": "batch", "models": {"pdk": "sky130A"}, "corners": {"process": ["tt"]},
                "analysis": {"kind": "tran", "args": "1e-6 0.016 0 1e-6"}, "measurements": [],
                "options": {"timeout_s": 7200, "keep_artifacts": True, "waveforms": True}, "batch": {"runner_version_check": "warn"}}

    def test_only_the_declared_transport_and_export_keys_differ(self):
        got = rs.variant_request(self.archived, 600, None)
        self.assertEqual(rs.request_differences(got, self.archived), {"declared": {"batch.capacity_wait_s": [None, 600], "options.save_mode": [None, "netlist"]}, "undeclared": []})
        self.assertEqual(got["options"]["timeout_s"], 7200)
        self.assertNotIn("capacity_wait_s", rs.variant_request(self.archived, 0, None)["batch"])
        self.assertEqual(rs.variant_request(self.archived, 600, 3480)["options"]["timeout_s"], 3480)
        self.assertEqual(self.archived["batch"], {"runner_version_check": "warn"})  # the archived document itself is not mutated

    def test_an_undeclared_difference_is_named(self):
        got = {**rs.variant_request(self.archived, 600, None), "corners": {"process": ["ss"]}}
        self.assertEqual(rs.request_differences(got, self.archived)["undeclared"], ["corners.process.0"])
        self.assertEqual(rs.request_differences(None, self.archived),
                         {"declared": {"options.timeout_s": [7200, None]},
                          "undeclared": ["analysis.args", "analysis.kind", "backend", "batch.runner_version_check", "corners.process.0",
                                         "models.pdk", "netlist", "options.keep_artifacts", "options.waveforms"]})

    def test_save_mode_is_a_declared_export_change_here_and_a_refused_difference_for_the_campaign(self):
        """One comparison of the archived request, two allowlists: the export's ``options.save_mode`` is declared by the solver's
        disposition sweep, while the campaign's like-for-like replay names it a simulation difference."""
        got = {**rs.variant_request(self.archived, 600, 3480), "corners": {"process": ["ss"]}}
        changed = rg.changed_keys(got, self.archived)
        self.assertEqual(changed, {"batch.capacity_wait_s": [None, 600], "corners.process.0": ["tt", "ss"], "options.save_mode": [None, "netlist"],
                                   "options.timeout_s": [7200, 3480]})
        self.assertEqual(rs.request_differences(got, self.archived),
                         {"declared": {"batch.capacity_wait_s": [None, 600], "options.save_mode": [None, "netlist"], "options.timeout_s": [7200, 3480]},
                          "undeclared": ["corners.process.0"]})
        self.assertEqual(rg.request_differences(got, self.archived), ["corners.process.0", "options.save_mode"])
        self.assertEqual(rg.transport_differences(got, self.archived), {"batch.capacity_wait_s": [None, 600], "options.timeout_s": [7200, 3480]})


class InvestigationSet(unittest.TestCase):
    @staticmethod
    def _record(cls, outcomes, record_id="r"):
        return {"record_id": record_id, "class": cls, "timestamp": "t", "supersedes": None, "pdk": {}, "run_source": {}, "git": {}, "tools": {},
                "summary": {"total": {}}, "points": [{"tag": t, "id": i, "outcome": o, "check": {}} for (t, i), o in outcomes.items()]}

    def test_only_the_two_named_moves_are_selected(self):
        old = self._record(A, {("t1", "c2"): "PASS", ("t1", "c1"): "PASS", ("t0", "c0"): "PASS", ("t0", "c1"): "ERROR", ("t2", "c0"): "PASS"})
        new = self._record(A, {("t1", "c2"): "NONPHYSICAL", ("t1", "c1"): "NONPHYSICAL", ("t0", "c0"): "PASS", ("t0", "c1"): "NONPHYSICAL", ("t2", "c0"): "FAIL"})
        moved, matrix = rs.moved_points(old, new)
        self.assertEqual(moved, {"t0": {"ERROR->NONPHYSICAL": ["c1"]}, "t1": {"PASS->NONPHYSICAL": ["c1", "c2"]}})
        self.assertEqual((matrix["PASS"]["NONPHYSICAL"], matrix["PASS"]["FAIL"], matrix["ERROR"]["NONPHYSICAL"]), (2, 1, 1))
        self.assertEqual(rs.count_moved(moved), {"PASS->NONPHYSICAL": 2, "ERROR->NONPHYSICAL": 1})

    def test_the_committed_pairs_yield_the_issue_s_investigation_set(self):
        for cls, pair in rs.PAIRS.items():
            moved, _ = rs.moved_points(rs.committed_record(pair["predecessor"], HEAD), rs.committed_record(pair["successor"], HEAD))
            n = sum(len(ids) for m in moved.values() for ids in m.values())
            self.assertEqual(n, 22 if cls == A else 54, cls)
            self.assertEqual(sum(len(ids) for m in moved.values() for ids in m.values() if "PASS->NONPHYSICAL" in m), 22 if cls == A else 9)
        moved_b, _ = rs.moved_points(rs.committed_record(rs.PAIRS[B]["predecessor"], HEAD), rs.committed_record(rs.PAIRS[B]["successor"], HEAD))
        self.assertEqual(moved_b["vdd_slew_v1.2_h0.0002_s200000"], {"ERROR->NONPHYSICAL": sorted(
            f"{p}_{t}c_{v:.2f}v" for p in MAN["corners"]["process"] for t in MAN["corners"]["temperature_c"] for v in MAN["corners"]["supply_v"])})

    def test_plan_units_submits_every_moved_request_under_every_variant_and_honours_the_selection(self):
        ns = SimpleNamespace(variant=None, only=None, only_class=None)
        plan = rs.plan_units(ns, HEAD)
        self.assertEqual({c: len(p["units"]) for c, p in plan["classes"].items()}, {A: 6 * len(rs.VARIANTS), B: 5 * len(rs.VARIANTS)})
        self.assertEqual(plan["classes"][B]["units"][0]["variant"], "default")  # variant-major: the control goes first
        sel = rs.plan_units(SimpleNamespace(variant=["klu"], only=["vdd_control"], only_class=B), HEAD)
        self.assertEqual([u["name"] for u in sel["classes"][B]["units"]], ["vdd_control__klu"])
        with self.assertRaises(SystemExit):
            rs.plan_units(SimpleNamespace(variant=["nope"], only=None, only_class=None), HEAD)
        with self.assertRaises(SystemExit):
            rs.plan_units(SimpleNamespace(variant=None, only=["vdd_cube_v1.2_h2em05_s50000"], only_class=B), HEAD)  # holds no moved point
        with self.assertRaises(SystemExit):
            rs.committed_record("20260101-000000-0000000-nope", HEAD)


class Disposition(unittest.TestCase):
    def test_nonphysical_under_every_setting_leaves_the_point_unresolved(self):
        runs = {v: _run_entry("NONPHYSICAL") for v in ("default", "klu")}
        d, why = rs.disposition(PRED_PASS, SUCC_NONPHYS, runs)
        self.assertEqual(d, "NONPHYSICAL-IN-EVERY-RUN")
        self.assertIn("default, klu", why)
        self.assertIn("v(xdut.xtemp.na) [-2, 9e+05] V", why)
        self.assertIn("NOT established", why)

    def test_a_passing_landing_that_reads_like_the_predecessor_is_a_solver_artifact(self):
        runs = {"default": _run_entry("NONPHYSICAL"), "klu": _run_entry("PASS", **{k: v * 1.002 for k, v in BASE_VALUES.items()})}
        d, why = rs.disposition(PRED_PASS, SUCC_NONPHYS, runs)
        self.assertEqual(d, "SOLVER-ARTIFACT")
        self.assertIn("physical in klu", why)
        self.assertIn("non-physical in default", why)
        self.assertIn("agreement bands of the predecessor's PASS reading", why)

    def test_a_landing_that_reads_differently_is_not_resolved_as_an_artifact(self):
        runs = {"default": _run_entry("NONPHYSICAL"), "trap": _run_entry("PASS", **{**BASE_VALUES, "release after t0": 10.5})}
        d, why = rs.disposition(PRED_PASS, SUCC_NONPHYS, runs)
        self.assertEqual(d, "PHYSICAL-LANDING-DISAGREES")
        self.assertIn("trap reads differently", why)
        self.assertIn("release after t0 9.1 -> 10.5", why)

    def test_a_physical_failure_and_two_disagreeing_landings_are_both_named(self):
        runs = {"default": _run_entry("FAIL"), "klu": _run_entry("PASS", **BASE_VALUES), "trap": _run_entry("PASS", **{**BASE_VALUES, "POR_RAW min": 0.9})}
        d, why = rs.disposition(PRED_PASS, SUCC_NONPHYS, runs)
        self.assertEqual(d, "PHYSICAL-LANDING-DISAGREES")
        self.assertIn("default lands physical but FAILs (reassert_after_recovery)", why)
        self.assertIn("klu and trap read differently: POR_RAW min 0.4 -> 0.9", why)

    def test_no_gradeable_result_is_ungraded(self):
        runs = {"default": {"verdict": "ERROR", "fail_codes": [], "error_class": "ungradable waveform", "detail": "no waveform artifact"}, "klu": {"verdict": "NOT_RUN", "fail_codes": []}}
        d, why = rs.disposition(PRED_PASS, SUCC_NONPHYS, runs)
        self.assertEqual(d, "UNGRADED")
        self.assertEqual(why, "no numerical setting produced a gradeable result at this point today (default: ERROR (ungradable waveform): no waveform artifact, klu: NOT_RUN)")

    def test_a_formerly_error_point_has_no_predecessor_reading_to_agree_with(self):
        pred = {"verdict": "ERROR", "fail_codes": [], "values": {}}
        d, why = rs.disposition(pred, SUCC_NONPHYS, {"default": _run_entry("NONPHYSICAL"), "klu": _run_entry("PASS")})
        self.assertEqual(d, "SOLVER-ARTIFACT")
        self.assertIn("no predecessor reading to compare", why)

    def test_an_unresolved_landing_is_reported_beside_the_rest(self):
        unres = _run_entry("UNRESOLVED")
        unres["unresolved_reasons"] = ["max sample gap 3e-05 s in the glitch window > 1e-05 s"]
        d, why = rs.disposition(PRED_PASS, SUCC_NONPHYS, {"default": _run_entry("NONPHYSICAL"), "trap": unres})
        self.assertEqual(d, "NONPHYSICAL-IN-EVERY-RUN")
        self.assertIn("UNRESOLVED: trap (max sample gap 3e-05 s in the glitch window > 1e-05 s)", why)

    def test_disagreements_follow_the_declared_bands(self):
        ref = {"release after t0": 9.0, "POR_RAW min": 0.4, "VDD min after t0": 2.0}
        self.assertEqual(rs.disagreements(ref, {"release after t0": 9.05, "POR_RAW min": 0.4009, "VDD min after t0": 2.0009}), "")
        self.assertIn("release after t0 9 -> 9.2", rs.disagreements(ref, {"release after t0": 9.2}))
        self.assertIn("POR_RAW min 0.4 -> n/a", rs.disagreements(ref, {"POR_RAW min": None}))
        self.assertEqual(rs.disagreements(ref, {"VDD min after t0": 2.5, "other": 1.0}), "POR_RAW min 0.4 -> n/a; VDD min after t0 2 -> 2.5; release after t0 9 -> n/a")
        self.assertEqual(rs.disagreements(ref, {**ref, "VDD min after t0": 2.5, "other": 1.0}), "VDD min after t0 2 -> 2.5")
        self.assertEqual(rs.disagreements({}, {"VDD min after t0": 2.5}), "VDD min after t0 n/a -> 2.5")
        self.assertEqual(rs.disagreements({}, {}), "")

    def test_an_extra_release_is_a_disagreement_in_either_order(self):
        with_rel, without = {"release after t0": 8.537}, {}
        self.assertEqual(rs.disagreements(with_rel, without), "release after t0 8.537 -> n/a")
        self.assertEqual(rs.disagreements(without, with_rel), "release after t0 n/a -> 8.537")

    def test_a_physical_waveform_without_a_grade_keeps_its_unresolved_reason(self):
        unres = _run_entry("UNRESOLVED")
        unres["physical"] = {"ok": True, "isup_end_a": -4e-4}
        unres["unresolved_reasons"] = ["baseline: RESETn not settled high over the baseline window"]
        d, why = rs.disposition(PRED_PASS, SUCC_NONPHYS, {"trap": unres})
        self.assertEqual(d, "UNRESOLVED")
        self.assertIn("RESETn not settled high", why)
        self.assertNotIn("NONPHYSICAL-IN-EVERY-RUN", d)


class BuildComparison(unittest.TestCase):
    """`build_comparison` indexes each variant's points once per comparison instead of once per row (issue #836); the rows keep
    their variant and row order, their missing-point entries and the last-entry job attribution of a duplicate coordinate."""

    DISPOSITIONS = {A: "20261220-085751-8c67d6ec-por_raw_inject-solver-disposition",
                    B: "20261220-085751-8c67d6ec-vdd_level-solver-disposition"}

    @staticmethod
    def _replay(record_id: str) -> tuple[list, dict]:
        """`([moved, old, new, results], record)` of a committed disposition record, its points grouped back per variant."""
        rec = rs.committed_record(record_id, HEAD)
        results: dict = {}
        for p in rec["points"]:
            results.setdefault(p["variant"], []).append(p)
        return [rec["investigation"]["moved"], rs.committed_record(rec["pairs"]["predecessor"]["record_id"], HEAD),
                rs.committed_record(rec["pairs"]["successor"]["record_id"], HEAD), results], rec

    def test_both_committed_disposition_tables_replay_exactly_with_one_index_per_variant(self):
        for cls, record_id in self.DISPOSITIONS.items():
            with self.subTest(cls):
                args, rec = self._replay(record_id)
                with mock.patch.object(rs, "index_points", wraps=rs.index_points) as idx:
                    rows = rs.build_comparison(*args)
                self.assertEqual(len(idx.call_args_list), len(args[3]))
                self.assertEqual(rows, rec["comparison"])
                jobs = {(u["tag"], u["variant"]): u["job_id"] for u in rec["units"]}
                self.assertTrue(all(r["runs"][v]["job_id"] == jobs[(r["tag"], v)] for r in rows for v in r["runs"]))
                self.assertEqual([list(r["runs"]) for r in rows], [rec["variants_run"]] * len(rows))

    def test_rows_keep_their_order_missing_points_and_the_last_entry_of_a_duplicate_coordinate(self):
        tag, c1, c2, c3 = "vdd_control", "tt_27c_3.30v", "ss_m40c_3.00v", "ff_125c_3.60v"
        passing = {"fail_codes": [], "resetn": {"t_release_s": 9.1e-3}, "vdd": {"min_after_t0_v": 2.0}}
        old = {"record_id": "old", "points": [{"tag": tag, "id": c1, "outcome": "PASS", "check": passing},
                                              {"tag": tag, "id": c2, "outcome": "ERROR", "check": {"error_class": "ungradable waveform"}}]}
        new = {"record_id": "new", "points": [{"tag": tag, "id": c1, "outcome": "NONPHYSICAL", "check": {"physical": {"ok": False}}},
                                              {"tag": tag, "id": c2, "outcome": "NONPHYSICAL", "check": {}}]}
        moved = {tag: {"PASS->NONPHYSICAL": [c1], "ERROR->NONPHYSICAL": [c2, c3]}}

        def pt(cid, outcome, job, **check):
            return {"tag": tag, "id": cid, "outcome": outcome, "job_id": job, "check": check}
        results = {"default": [pt(c1, "NONPHYSICAL", "j-default"), pt(c2, "NONPHYSICAL", "j-default")], "klu": [], "trap": None,
                   "reltol": [pt(c1, "FAIL", "j-first", fail_codes=["reassert_after_recovery"]), pt(c1, "PASS", "j-last", **passing)]}
        with mock.patch.object(rs, "index_points", wraps=rs.index_points) as idx:
            rows = rs.build_comparison(moved, old, new, results)
        self.assertEqual(len(idx.call_args_list), len(results))
        self.assertEqual([(r["tag"], r["id"], r["move"]) for r in rows],
                         [(tag, c1, "PASS->NONPHYSICAL"), (tag, c2, "ERROR->NONPHYSICAL"), (tag, c3, "ERROR->NONPHYSICAL")])
        self.assertTrue(all(list(r["runs"]) == list(results) for r in rows))
        r1, r2, r3 = rows
        self.assertEqual((r1["predecessor"]["verdict"], r1["successor"]["verdict"]), ("PASS", "NONPHYSICAL"))
        self.assertEqual(r1["predecessor"]["values"], {"release after t0": 9.1e-3 * 1e3, "VDD min after t0": 2.0})
        self.assertEqual((r1["runs"]["default"]["job_id"], r1["runs"]["default"]["verdict"]), ("j-default", "NONPHYSICAL"))
        self.assertEqual((r1["runs"]["reltol"]["job_id"], r1["runs"]["reltol"]["verdict"]), ("j-last", "PASS"))
        self.assertEqual((r1["runs"]["klu"], r1["runs"]["trap"]), (rs.run_entry(None), rs.run_entry(None)))
        self.assertEqual(r1["disposition"], "SOLVER-ARTIFACT")
        self.assertEqual(r1["basis"].split(";")[0], "physical in reltol, PASSing and within the agreement bands of the predecessor's PASS reading")
        self.assertEqual((r2["predecessor"]["verdict"], r2["predecessor"]["fail_codes"]), ("ERROR", []))
        self.assertEqual([r2["runs"][v]["verdict"] for v in r2["runs"]], ["NONPHYSICAL", "NOT_RUN", "NOT_RUN", "NOT_RUN"])
        self.assertEqual(r2["disposition"], "NONPHYSICAL-IN-EVERY-RUN")
        self.assertEqual((r3["predecessor"]["verdict"], r3["successor"]["verdict"]), ("ABSENT", "ABSENT"))
        self.assertEqual({v: r3["runs"][v]["verdict"] for v in r3["runs"]}, {v: "NOT_RUN" for v in results})
        self.assertEqual(r3["disposition"], "UNGRADED")


class NamedPoints(unittest.TestCase):
    def test_release_call_names_which_saved_value_a_release_reproduces(self):
        row = {"release_after_t0_ms": 10.75, "release_reproduces": ["successor"]}
        self.assertEqual(rs.release_call(row), "the saved successor value")
        row = {"release_after_t0_ms": 10.0, "release_reproduces": []}
        self.assertEqual(rs.release_call(row), "neither saved value")
        row = {"release_after_t0_ms": None, "release_reproduces": []}
        self.assertEqual(rs.release_call(row), "no release recorded")

    def test_reproduction_uses_the_saved_values_and_the_declared_band(self):
        tag, cid, _ = rs.NAMED_POINTS[1]
        cube = rs.NAMED_POINTS[0][:2]
        check = {"resetn": {"t_release_s": 9.235208e-3, "n_assert": 1}, "vdd": {"t_recovered_s": 8.3e-3}}
        old = {"record_id": "old", "points": [{"tag": tag, "id": cid, "outcome": "PASS", "check": check},
                                              {"tag": cube[0], "id": cube[1], "outcome": "PASS", "check": {}}]}
        succ_check = copy.deepcopy(check)
        succ_check["resetn"]["t_release_s"] = 10.762027e-3
        new = {"record_id": "new", "points": [{"tag": tag, "id": cid, "outcome": "PASS", "check": succ_check},
                                              {"tag": cube[0], "id": cube[1], "outcome": "FAIL", "check": {"resetn": {"t_assert_s": 8.072e-3, "n_assert": 1, "fail_codes": ["reassert_after_recovery"]}, "vdd": {"t_recovered_s": 8.06e-3}}}]}
        new["points"][1]["check"]["fail_codes"] = ["reassert_after_recovery"]
        today = copy.deepcopy(succ_check)
        today["resetn"]["t_release_s"] = 10.75e-3
        results = {"default": [{"tag": tag, "id": cid, "outcome": "PASS", "check": today, "job_id": "j1"}],
                   "trap": [{"tag": tag, "id": cid, "outcome": "FAIL", "check": {"resetn": {"t_release_s": None}, "fail_codes": []}, "job_id": "j2"}]}
        extras = [{"label": "repeat", "record_id": "rep", "deck_condition": "archived decks",
                   "record": {"requests": [{"tag": tag, "netlist_sha256_submitted": "ab", "job_id": "jr"}], "points": [{"tag": tag, "id": cid, "outcome": "PASS", "check": check}]}}]
        out = rs.named_points(old, new, results, extras)
        self.assertEqual([(x["tag"], x["id"]) for x in out], [(cube[0], cube[1]), (tag, cid)])
        slew = out[1]
        self.assertEqual(slew["saved_release_after_t0_ms"], {"predecessor": 9.235208, "successor": 10.762027})
        rows = {r["source"]: r for r in slew["rows"]}
        self.assertEqual([r["source"] for r in slew["rows"]], ["saved predecessor", "saved successor", "repeat", "sweep: default", "sweep: trap"])
        self.assertEqual(rows["sweep: default"]["release_delta_from_saved_ms"], {"predecessor": 10.75 - 9.235208, "successor": 10.75 - 10.762027})
        self.assertEqual(rows["sweep: default"]["observation_reproduces"], "the saved successor value")
        self.assertEqual(rows["repeat"]["observation_reproduces"], "the saved predecessor value")
        self.assertEqual(rows["repeat"]["deck_sha256"], "ab")
        self.assertEqual(rows["sweep: default"]["job_id"], "j1")
        self.assertEqual(rows["sweep: trap"]["observation_reproduces"], "no release recorded")
        self.assertEqual(rows["repeat"]["job_id"], "jr")
        cube_rows = {r["source"]: r for r in out[0]["rows"]}
        self.assertEqual(cube_rows["saved successor"]["observation_reproduces"], "reassert_after_recovery")
        self.assertEqual(cube_rows["saved successor"]["assert_minus_recovery_us"], (8.072e-3 - 8.06e-3) * 1e6)
        self.assertEqual(cube_rows["saved predecessor"]["observation_reproduces"], "no reassert_after_recovery")
        self.assertEqual(rows["sweep: trap"]["observation_reproduces"], "no release recorded")

    def test_a_nonphysical_landing_is_inconclusive_and_sweep_rows_join_their_unit(self):
        tag, cid, _ = rs.NAMED_POINTS[1]
        chk = {"resetn": {"t_release_s": 8.361e-3, "n_assert": 2}, "vdd": {"t_recovered_s": 8.37e-3}}
        old = {"record_id": "old", "points": [{"tag": tag, "id": cid, "outcome": "PASS", "check": {"resetn": {"t_release_s": 9.235e-3}}}]}
        new = {"record_id": "new", "points": [{"tag": tag, "id": cid, "outcome": "PASS", "check": {"resetn": {"t_release_s": 10.762e-3}}}]}
        results = {"klu": [{"tag": tag, "id": cid, "outcome": "NONPHYSICAL", "check": chk, "job_id": "jk"}]}
        units = [{"tag": tag, "variant": "klu", "job_id": "jk", "netlist_sha256_submitted": "cd"}]
        row = next(r for r in rs.named_points(old, new, results, [], units)[1]["rows"] if r["source"] == "sweep: klu")
        self.assertTrue(row["observation_reproduces"].startswith("inconclusive (NONPHYSICAL"))
        self.assertAlmostEqual(row["release_after_t0_ms"], 8.361)
        self.assertEqual((row["job_id"], row["deck_sha256"]), ("jk", "cd"))

    def test_plan_only_is_validated_across_classes_and_counts_the_selection(self):
        sel = rs.plan_units(SimpleNamespace(variant=["klu"], only=["vdd_control"], only_class=None), HEAD)
        self.assertEqual(list(sel["classes"]), [B])
        self.assertEqual(sel["classes"][B]["moved_counts"], {"PASS->NONPHYSICAL": 2})

    def test_the_two_named_points_are_investigation_or_named_members_of_the_committed_successor(self):
        new = rs.committed_record(rs.PAIRS[B]["successor"], HEAD)
        idx = rs.cmp.index(new)
        self.assertEqual(idx[(rs.NAMED_POINTS[0][0], rs.NAMED_POINTS[0][1])]["outcome"], "FAIL")
        self.assertAlmostEqual(idx[(rs.NAMED_POINTS[1][0], rs.NAMED_POINTS[1][1])]["check"]["resetn"]["t_release_s"] * 1e3, 10.762027, places=5)
        old = rs.committed_record(rs.PAIRS[B]["predecessor"], HEAD)
        self.assertAlmostEqual(rs.cmp.index(old)[(rs.NAMED_POINTS[1][0], rs.NAMED_POINTS[1][1])]["check"]["resetn"]["t_release_s"] * 1e3, 9.235208, places=5)


class AnalyzeUnit(unittest.TestCase):
    def _world(self, td: Path, variant: str, *, deck_edit=None, request_edit=None, reported=None):
        st = _fixture_stimulus("A_required_assertion_recovers")
        r = {**rg.plan_requests(MAN, A)[0], **st}
        archived = _archived(r)
        u = _unit(r["tag"], variant)
        deck = rs.variant_deck(archived["netlists"][r["tag"]], variant)
        if deck_edit:
            deck = deck_edit(deck)
        request = rs.variant_request(archived["requests"][r["tag"]], 600, None)
        if request_edit:
            request = request_edit(request)
        sha = reported if reported is not None else hashlib.sha256(rs.variant_deck(archived["netlists"][r["tag"]], variant).encode()).hexdigest()
        _write_unit(td, u, deck, request, HERE / "A_required_assertion_recovers.wave.json.gz", reported_sha=sha)
        return r, archived, u

    def test_an_archived_deck_under_a_variant_is_graded_with_the_unchanged_checker(self):
        for variant in ("default", "klu"):
            with self.subTest(variant), tempfile.TemporaryDirectory() as td:
                r, archived, u = self._world(Path(td), variant)
                res = rs.analyze_unit(u, r, MAN, Path(td), Path(td) / "corners", archived, write=True)
                info = res["info"]
                self.assertTrue(info["deck_is_archived_with_this_options_line"])
                self.assertEqual(info["deck_byte_identical_to_archived"], variant == "default")
                self.assertEqual(info["netlist_matches_report"], True)
                self.assertEqual((info["variant"], info["name"], info["options_line"]), (variant, u["name"], rs.VARIANTS[variant][0]))
                self.assertEqual(info["request_differences"]["undeclared"], [])
                self.assertLessEqual(set(info["request_differences"]["declared"]), set(rs.TRANSPORT_KEYS))
                self.assertIn("options.save_mode", info["request_differences"]["declared"])
                self.assertTrue(info["job_id"] and info["runner_pdk"]["stamp_text"].endswith(rs.cr.load_pin()["open_pdks_commit"]))
                graded = [q for q in res["points"] if q["id"] == "tt_27c_3.30v"]
                self.assertEqual((graded[0]["outcome"], graded[0]["variant"], graded[0]["class"]), ("PASS", variant, A))
                self.assertEqual((graded[0]["raw_bytes"], graded[0]["klt_status"]), (5000000, "pass"))
                self.assertEqual(sum(q["outcome"] == "NOT_COVERED" for q in res["points"]), 44)
                self.assertEqual(sorted(x.name for x in (Path(td) / "corners" / u["name"]).iterdir()), ["tt_27c_3.30v.log", "tt_27c_3.30v.trace.csv.gz"])
                self.assertIn(f"variant {variant} tt_27c_3.30v", (Path(td) / "corners" / u["name"] / "tt_27c_3.30v.log").read_text().splitlines()[0])

    def test_a_deck_that_is_not_the_archived_one_with_the_variant_s_options_line_grades_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            r, archived, u = self._world(Path(td), "klu", deck_edit=lambda d: d.replace("L=20 W=0.42", "L=20 W=0.43"))
            res = rs.analyze_unit(u, r, MAN, Path(td), Path(td) / "corners", archived, write=False)
            self.assertFalse(res["info"]["deck_is_archived_with_this_options_line"])
            graded = [q for q in res["points"] if q["id"] == "tt_27c_3.30v"]
            self.assertEqual((graded[0]["outcome"], graded[0]["check"]["error_class"]), ("ERROR", "deck_attribution"))
            self.assertIn("options line", graded[0]["check"]["detail"])

    def test_an_undeclared_request_difference_or_an_unreported_deck_digest_is_an_error(self):
        with tempfile.TemporaryDirectory() as td:
            r, archived, u = self._world(Path(td), "default", request_edit=lambda q: {**q, "corners": {**q["corners"], "process": ["ss", "tt", "ff", "sf", "fs"]}})
            res = rs.analyze_unit(u, r, MAN, Path(td), Path(td) / "corners", archived, write=False)
            self.assertTrue(res["info"]["request_differences"]["undeclared"])
            self.assertEqual([q["outcome"] for q in res["points"] if q["id"] == "tt_27c_3.30v"], ["ERROR"])
        with tempfile.TemporaryDirectory() as td:
            r, archived, u = self._world(Path(td), "default", reported="0" * 64)
            res = rs.analyze_unit(u, r, MAN, Path(td), Path(td) / "corners", archived, write=False)
            self.assertEqual(res["info"]["netlist_matches_report"], False)
            self.assertEqual([q["outcome"] for q in res["points"] if q["id"] == "tt_27c_3.30v"], ["ERROR"])

    def test_a_unit_without_a_report_is_not_covered_and_keeps_its_launch_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            r, archived, u = self._world(Path(td), "klu")
            d = Path(td) / u["dir"]
            (d / "report.json").unlink()
            (d / "job.json").write_text(json.dumps({"job_id": "klt-sim-pending1"}))
            res = rs.analyze_unit(u, r, MAN, Path(td), Path(td) / "corners", archived, write=False)
            self.assertEqual({q["outcome"] for q in res["points"]}, {"NOT_COVERED"})
            self.assertEqual(res["info"]["job_id"], "klt-sim-pending1")
            self.assertTrue(res["info"]["launch_pending"])


GOOD = json.dumps({"corners": [{"status": "pass"}]})


class Collect(unittest.TestCase):
    """`collect` attaches to each launched unit of a `--submit-only` run under the per-request lock and nothing is launched;
    the skip, reattach and competing-collect rules are the campaign's, read through the solver's own entry point (issue #734)."""

    def _world(self, td: str, units: dict) -> tuple:
        """A run directory under a patched BUILD holding `units` as `{name: {file: body}}`; returns `(build, run_dir)`."""
        build = Path(td)
        run_dir = build / "run1"
        run_dir.mkdir()
        for name, files in units.items():
            d = run_dir / name / "v"
            d.mkdir(parents=True)
            for fn, body in files.items():
                (d / fn).write_text(body)
        (run_dir / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "submit-only",
                                                      "units": [{"name": n, "dir": f"{n}/v"} for n in units]}))
        return build, run_dir

    @staticmethod
    def _collect(build: Path, out: io.StringIO, reattach=False, jobs=2):
        with mock.patch.object(rs, "BUILD", build), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return rs.cmd_collect(SimpleNamespace(run_id="run1", jobs=jobs, reattach=reattach))

    @staticmethod
    def _attaching(attach: dict):
        """A stub for `attach_submitted` that publishes `attach[job_id]` as the report of whatever directory it is given."""
        def attach_submitted(d: Path, job_id: str) -> dict:
            (d / "report.json").write_text(attach[job_id])
            return {"job_id": job_id, "exit": 0, "status": "pass"}
        return mock.patch.object(rs.sim_common, "attach_submitted", side_effect=attach_submitted)

    def test_each_skip_reason_is_named_and_only_the_launched_job_is_attached_and_recorded_under_its_unit_key(self):
        launched, waiting, refused, reclaimed, collected, unlaunched = "launched", "waiting", "refused", "reclaimed", "collected", "unlaunched"
        with tempfile.TemporaryDirectory() as td:
            build, run_dir = self._world(td, {
                launched: {"job.json": json.dumps({"job_id": "klt-sim-1", "status": "launched"})},
                waiting: {"job.json": json.dumps({"job_id": "klt-sim-6"})},
                refused: {"job.json": json.dumps({"status": "error", "error": {"code": "batch_no_capacity"}})},
                reclaimed: {"job.json": json.dumps({"job_id": "klt-sim-3"}), "report.json": json.dumps({"corners": [], "environment": {"remote": {"state": "interrupted"}}})},
                collected: {"job.json": json.dumps({"job_id": "klt-sim-4"}), "report.json": GOOD},
                unlaunched: {}})
            out = io.StringIO()
            with self._attaching({"klt-sim-1": GOOD, "klt-sim-6": GOOD}) as attach:
                self.assertEqual(self._collect(build, out), 0)
            self.assertEqual(sorted((c.args[0].parent.name, c.args[1]) for c in attach.call_args_list), [("launched", "klt-sim-1"), ("waiting", "klt-sim-6")])
            text = out.getvalue()
            self.assertIn(f"[skip]   {unlaunched}: no launch receipt (not launched)", text)
            self.assertIn(f"[skip]   {refused}: its launch receipt names no job id (the launch was refused)", text)
            self.assertIn(f"[skip]   {reclaimed}: the fleet reclaimed this job; `run --retry-failed` submits it again", text)
            self.assertIn(f"[skip]   {collected}: already collected (--reattach attaches again)", text)
            self.assertNotIn(f"[skip]   {launched}", text)
            self.assertEqual(json.loads((run_dir / "run.json").read_text())["collects"], [{"at_utc": mock.ANY, "results": [
                {"unit": launched, "job_id": "klt-sim-1", "exit": 0, "status": "pass"},
                {"unit": waiting, "job_id": "klt-sim-6", "exit": 0, "status": "pass"}]}])

    def test_a_second_ordinary_collect_attaches_to_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            build, run_dir = self._world(td, {"u": {"job.json": json.dumps({"job_id": "klt-sim-1"})}})
            out = io.StringIO()
            with self._attaching({"klt-sim-1": GOOD}) as attach:
                self.assertEqual(self._collect(build, out), 0)
                self.assertEqual(attach.call_count, 1)
                self.assertEqual(self._collect(build, out), 0)
            self.assertEqual(attach.call_count, 1)
            self.assertIn("nothing to collect", out.getvalue())
            self.assertEqual(len(json.loads((run_dir / "run.json").read_text())["collects"]), 1)

    def test_reattach_attaches_again_over_a_usable_report_but_never_to_a_reclaimed_job(self):
        collected, reclaimed = "collected", "reclaimed"
        with tempfile.TemporaryDirectory() as td:
            build, run_dir = self._world(td, {collected: {"job.json": json.dumps({"job_id": "klt-sim-4"}), "report.json": GOOD},
                                              reclaimed: {"job.json": json.dumps({"job_id": "klt-sim-3"}),
                                                          "report.json": json.dumps({"corners": [], "environment": {"remote": {"state": "interrupted"}}})}})
            out = io.StringIO()
            with self._attaching({"klt-sim-4": GOOD}) as attach:
                self.assertEqual(self._collect(build, out, reattach=True), 0)
            self.assertEqual([(c.args[0].parent.name, c.args[1]) for c in attach.call_args_list], [(collected, "klt-sim-4")])
            self.assertIn(f"[skip]   {reclaimed}: the fleet reclaimed this job", out.getvalue())
            self.assertEqual([r["unit"] for r in json.loads((run_dir / "run.json").read_text())["collects"][0]["results"]], [collected])

    def test_a_collect_that_holds_the_unit_keeps_a_competing_collect_from_erasing_its_report(self):
        with tempfile.TemporaryDirectory() as td:
            build, run_dir = self._world(td, {"u": {"job.json": json.dumps({"job_id": "klt-sim-1"})}})
            inner, inner_out = [], io.StringIO()

            def attach(d: Path, job_id: str) -> dict:
                # a second collect starts while the first is attached: it stands down instead of attaching over the report
                with mock.patch.object(rs.sim_common, "attach_submitted", side_effect=AssertionError("second attach")):
                    inner.append(self._collect(build, inner_out))
                (d / "report.json").write_text(GOOD)
                return {"job_id": job_id, "exit": 0, "status": "pass"}

            out = io.StringIO()
            with mock.patch.object(rs.sim_common, "attach_submitted", side_effect=attach):
                self.assertEqual(self._collect(build, out), 0)
            self.assertEqual(inner, [0])
            self.assertIn("[skip]   u: another collect or a retry holds this unit", inner_out.getvalue())
            self.assertNotIn("[skip]", out.getvalue())
            self.assertEqual((run_dir / "u" / "v" / "report.json").read_text(), GOOD)
            self.assertEqual(len(json.loads((run_dir / "run.json").read_text())["collects"]), 1)

    def test_a_retry_that_publishes_a_new_receipt_before_the_collect_takes_the_lock_is_the_job_collected(self):
        with tempfile.TemporaryDirectory() as td:
            build, run_dir = self._world(td, {"u": {"job.json": json.dumps({"job_id": "job-old"})}})
            receipt = run_dir / "u" / "v" / "job.json"
            real = rs.rg.request_lock

            @contextlib.contextmanager
            def lock_after_retry(rd, t):  # a retry replaces the receipt between the collector's scan and its lock
                receipt.write_text(json.dumps({"job_id": "job-new"}))
                with real(rd, t) as held:
                    yield held

            with mock.patch.object(rs, "BUILD", build), mock.patch.object(rs.rg, "request_lock", lock_after_retry), \
                    mock.patch.object(rs.sim_common, "attach_submitted", side_effect=lambda d, j: {"job_id": j, "exit": 0, "status": "pass"}) as attach, \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rs.cmd_collect(SimpleNamespace(run_id="run1", jobs=1, reattach=False)), 0)
            self.assertEqual([c.args[1] for c in attach.call_args_list], ["job-new"])

    def test_a_retry_holding_the_unit_keeps_the_collect_from_its_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            build, run_dir = self._world(td, {"u": {"job.json": json.dumps({"job_id": "klt-sim-1"})}})
            out = io.StringIO()
            with rs.rg.request_lock(run_dir, "u") as held:  # a retry of this unit is publishing its new receipt
                self.assertTrue(held)
                with mock.patch.object(rs.sim_common, "attach_submitted") as attach:
                    self.assertEqual(self._collect(build, out), 0)
                attach.assert_not_called()
            self.assertIn("[skip]   u: another collect or a retry holds this unit", out.getvalue())
            self.assertIn("nothing to collect", out.getvalue())
            self.assertNotIn("collects", json.loads((run_dir / "run.json").read_text()))

    def test_a_blocking_run_and_a_missing_run_are_refused_before_any_attach(self):
        with tempfile.TemporaryDirectory() as td:
            build, run_dir = self._world(td, {"u": {"job.json": json.dumps({"job_id": "klt-sim-1"})}})
            with mock.patch.object(rs, "BUILD", build), mock.patch.object(rs.sim_common, "attach_submitted") as attach:
                (run_dir / "run.json").write_text(json.dumps({"run_id": "run1", "submit_mode": "blocking"}))
                with self.assertRaises(SystemExit) as cm:
                    rs.cmd_collect(SimpleNamespace(run_id="run1", jobs=2, reattach=False))
                self.assertIn("not launched with --submit-only", str(cm.exception))
                with self.assertRaises(SystemExit) as cm:
                    rs.cmd_collect(SimpleNamespace(run_id="missing", jobs=2, reattach=False))
                self.assertIn("does not exist", str(cm.exception))
            attach.assert_not_called()

    def test_collect_attaches_again_to_a_unit_whose_attach_timed_out_polling(self):
        """The solver collects through the shared sequence: a poll-timed-out report (``running`` or ``interrupted``) is attached to again, and the unit stays pending."""
        for state in ("running", "interrupted"):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as td:
                rep = {"environment": {"remote": {"job_id": "klt-sim-1", "state": state}}, "corners": [{"diagnostics": [{"code": "batch_poll_timeout"}]}]}
                build, run_dir = self._world(td, {"u": {"job.json": json.dumps({"job_id": "klt-sim-1"}), "report.json": json.dumps(rep)}})
                self.assertTrue(rg.pending_launch(run_dir / "u" / "v"))
                out = io.StringIO()
                with mock.patch.object(rs.sim_common, "attach_submitted", return_value={"job_id": "klt-sim-1", "exit": 0, "status": "pass"}) as att:
                    self.assertEqual(self._collect(build, out, reattach=False), 0)
                att.assert_called_once_with(run_dir / "u" / "v", "klt-sim-1")
                self.assertNotIn("already collected", out.getvalue())

    def test_the_shared_sequence_receives_the_unit_directory_its_lock_name_the_reattach_flag_and_the_solver_s_wording(self):
        with tempfile.TemporaryDirectory() as td:
            build, run_dir = self._world(td, {"u": {"job.json": json.dumps({"job_id": "klt-sim-1"})}})
            seen = []

            def shared(rd, d, name, reattach, **wording):  # the one locked sequence both glitch runners collect through
                seen.append((rd, d, name, reattach, wording))
                return {"job_id": "klt-sim-1", "exit": 0, "status": "pass"}

            with mock.patch.object(rs.rg, "collect_locked", side_effect=shared):
                self.assertEqual(self._collect(build, io.StringIO(), reattach=True), 0)
            self.assertEqual(seen, [(run_dir, run_dir / "u" / "v", "u", True, {"noun": "unit", "reclaimed_note": "", "no_receipt": "no launch receipt (not launched)"})])
            self.assertEqual(json.loads((run_dir / "run.json").read_text())["collects"][0]["results"], [{"unit": "u", "job_id": "klt-sim-1", "exit": 0, "status": "pass"}])


def _git(root: Path, *args: str) -> str:
    p = subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", *args], capture_output=True, text=True, check=True)
    return p.stdout.strip()


def _successor_repo(td: Path, classes=(A, B), reported_of=None) -> Path:
    """A git repository holding the successors as the archive loader reads them: each class's record and, per declared request,
    the deck it ran (the one declared `.options` line) and that request, committed under the successor's own record id."""
    root = td / "repo"
    exp = root / "sim" / "glitch-top"
    (exp / "records").mkdir(parents=True)
    for cls in classes:
        succ = rs.PAIRS[cls]["successor"]
        snap = exp / "netlist-snapshots" / succ
        snap.mkdir(parents=True)
        record = {"record_id": succ, "class": cls, "links": {"netlist_snapshots": f"sim/glitch-top/netlist-snapshots/{succ}/"}, "requests": []}
        for r in rg.plan_requests(MAN, cls):
            n, q = snap / f"{r['tag']}.netlist.spice", snap / f"{r['tag']}.request.json"
            n.write_text(rg.build_netlist(TB_HEAD, r))
            q.write_text(json.dumps(rg.build_request(r, MAN, "batch", 600, 7200), indent=2) + "\n")
            sha = hashlib.sha256(n.read_bytes()).hexdigest()
            record["requests"].append({"tag": r["tag"], "netlist_sha256_submitted": sha, "netlist_sha256_reported": reported_of(sha) if reported_of else sha})
        (exp / "records" / f"{succ}.json").write_text(json.dumps(record))
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "successors")
    return root


def _rearchive(root: Path, cls: str, tag: str) -> str:
    """Commit a consistent change to one archived deck of `cls`'s successor: the snapshot and the record's fleet hashes move
    together, so the loader accepts the new commit and hands back different bytes.  Returns the new HEAD."""
    exp = root / "sim" / "glitch-top"
    succ = rs.PAIRS[cls]["successor"]
    n = exp / "netlist-snapshots" / succ / f"{tag}.netlist.spice"
    n.write_text(n.read_text() + "* re-archived after planning\n")
    rp = exp / "records" / f"{succ}.json"
    record = json.loads(rp.read_text())
    sha = hashlib.sha256(n.read_bytes()).hexdigest()
    for q in record["requests"]:
        if q["tag"] == tag:
            q["netlist_sha256_submitted"] = q["netlist_sha256_reported"] = sha
    rp.write_text(json.dumps(record))
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "re-archived")
    return _git(root, "rev-parse", "HEAD")


def _moved_pair(cls: str, tag: str) -> dict:
    """The two saved records of one class as `plan_units` reads them: one point of `tag` moved PASS -> NONPHYSICAL."""
    def rec(record_id, outcome):
        return {"record_id": record_id, "class": cls, "timestamp": "t", "supersedes": None, "pdk": {}, "run_source": {}, "git": {}, "tools": {},
                "summary": {"total": {}}, "points": [{"tag": tag, "id": "tt_27c_3.30v", "outcome": outcome, "check": {}}]}
    return {rs.PAIRS[cls]["predecessor"]: rec(rs.PAIRS[cls]["predecessor"], "PASS"), rs.PAIRS[cls]["successor"]: rec(rs.PAIRS[cls]["successor"], "NONPHYSICAL")}


UNIT_KEYS = {"name", "dir", "tag", "variant", "class", "archived_record", "archived_commit", "archived_sha256", "deck_sha256", "options_line"}


class LaunchArchive(unittest.TestCase):
    """`run` and `run --retry-failed` resolve each selected class's archive once per invocation, and every worker submits the
    bytes of that one validated snapshot: the digest its record cites is the digest of what it submitted (issue #728)."""

    def _world(self, td: Path, classes=(A, B), reported_of=None) -> tuple:
        root = _successor_repo(td, classes, reported_of)
        recs = {}
        for cls in classes:
            recs.update(_moved_pair(cls, rg.plan_requests(MAN, cls)[0]["tag"]))
        return root, recs

    @staticmethod
    def _args(**kw) -> SimpleNamespace:
        base = dict(run_id="run1", only_class=None, only=None, variant=["default", "klu"], retry_failed=False, jobs=1, wait_for_capacity=600.0,
                    timeout_s=None, allow_dirty=False)
        return SimpleNamespace(**{**base, **kw})

    @contextlib.contextmanager
    def _harness(self, td: Path, root: Path, recs: dict, submit=None):
        """`cmd_run` with everything but the archive loader stubbed: the successor repository is the repo, the saved records are
        `recs`, the source is clean and pushed, no host PDK, no store, and `submit` stands in for the fleet submit.
        Yields `(a spy on rg.archived_netlists that still runs the real loader, the submit mock)`."""
        with contextlib.ExitStack() as stack:
            sub = stack.enter_context(mock.patch.object(rs.sim_common, "submit_prepared", side_effect=submit or (lambda *a, **k: {"exit": 0, "status": "submitted", "job_id": "klt-sim-1"})))
            for p in [mock.patch.object(rs.rg, "REPO_ROOT", root), mock.patch.object(rs.rg, "HERE", root / "sim" / "glitch-top"),
                      mock.patch.object(rs.cr, "REPO_ROOT", root), mock.patch.object(rs, "BUILD", td / "build"),
                      mock.patch.object(rs, "committed_record", side_effect=lambda rid, head: recs[rid]),
                      mock.patch.object(rs.rg, "source_state", return_value=GI), mock.patch.object(rs.evidence_store, "preflight_or_exit"),
                      _no_host_pdk(), mock.patch.object(rs.sim_common, "klt_version", return_value="test"), contextlib.redirect_stdout(io.StringIO())]:
                stack.enter_context(p)
            resolve = stack.enter_context(mock.patch.object(rs.rg, "archived_netlists", wraps=rs.rg.archived_netlists))
            yield resolve, sub

    @staticmethod
    def _meta(td: Path) -> dict:
        return json.loads((td / "build" / "run1" / "run.json").read_text())

    def test_run_loads_each_selected_class_archive_once_and_submits_the_bytes_its_records_hash(self):
        real = rs.rg.archived_netlists
        for only_class, n_classes in ((None, 2), (B, 1)):
            with self.subTest(only_class=only_class), tempfile.TemporaryDirectory() as td:
                td = Path(td)
                root, recs = self._world(td)
                with self._harness(td, root, recs) as (resolve, submit):
                    head = rs.cr.git("rev-parse", "--verify", "HEAD^{commit}")
                    self.assertEqual(rs.cmd_run(self._args(only_class=only_class)), 0)
                    selected = [c for c in (A, B) if c == only_class or only_class is None]
                    self.assertEqual(resolve.call_count, n_classes)  # one validated load per selected class, not one per unit
                    self.assertEqual({c.args for c in resolve.call_args_list}, {(rs.PAIRS[c]["successor"], c) for c in selected})
                    meta = self._meta(td)
                    self.assertEqual(len(meta["units"]), 2 * n_classes)
                    self.assertEqual(submit.call_count, 2 * n_classes)
                    decks = {c.args[4]: c for c in submit.call_args_list}
                    self.assertEqual({k for u in meta["units"] for k in u}, UNIT_KEYS)  # the payloads stay in memory
                    for u in meta["units"]:
                        archived = real(rs.PAIRS[u["class"]]["successor"], u["class"])
                        c = decks[u["name"]]
                        self.assertEqual(c.args[1], rs.variant_deck(archived["netlists"][u["tag"]], u["variant"]))
                        self.assertEqual(c.args[2], rs.variant_request(archived["requests"][u["tag"]], 600, None))
                        self.assertTrue(c.kwargs["submit_only"])
                        self.assertEqual((u["archived_commit"], u["archived_record"], u["archived_sha256"]), (head, archived["record"], archived["sha256"][u["tag"]]))
                        self.assertEqual(u["deck_sha256"], rs.sha256(c.args[1]))  # the cited digest is that of the very bytes submitted
                    self.assertEqual([(r["unit"], r["job_id"]) for r in meta["submit_results"]], [(u["name"], "klt-sim-1") for u in meta["units"]])

    def test_a_repository_change_after_planning_never_reaches_the_submitted_bytes(self):
        """The first unit's submit commits a consistent change to the class's archived deck: the unit planned before it still
        submits the deck its record hashed, from the commit its record cites."""
        real = rs.rg.archived_netlists
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            root, recs = self._world(td, classes=(A,))
            flipped = []

            def submit(d, deck, request, msg, label, **kw):
                if not flipped:
                    flipped.append(_rearchive(root, A, TAG_A))
                return {"exit": 0, "status": "submitted", "job_id": "klt-sim-1"}

            with self._harness(td, root, recs, submit=submit) as (resolve, sub):
                before = real(rs.PAIRS[A]["successor"], A)
                self.assertEqual(rs.cmd_run(self._args(only_class=A)), 0)
                after = real(rs.PAIRS[A]["successor"], A)
                self.assertEqual(flipped, [after["commit"]])  # the repository moved on after the plan was hashed
                self.assertNotEqual(after["netlists"][TAG_A], before["netlists"][TAG_A])
                decks = {c.args[4]: c.args[1] for c in sub.call_args_list}
                for u in self._meta(td)["units"]:
                    self.assertEqual(decks[u["name"]], rs.variant_deck(before["netlists"][TAG_A], u["variant"]))
                    self.assertEqual((u["deck_sha256"], u["archived_commit"]), (rs.sha256(decks[u["name"]]), before["commit"]))
                self.assertEqual(resolve.call_count, 1)

    def test_a_retry_loads_the_archive_once_more_skips_what_is_retained_and_submits_the_hashed_deck(self):
        real = rs.rg.archived_netlists
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            root, recs = self._world(td, classes=(A,))
            with self._harness(td, root, recs) as (resolve, submit):
                self.assertEqual(rs.cmd_run(self._args(only_class=A, variant=["default", "klu", "trap"])), 0)
                launched = self._meta(td)
                collected, kept, lost = launched["units"]
                run = td / "build" / "run1"
                for u in (collected, kept, lost):
                    (run / u["dir"]).mkdir(parents=True)
                (run / collected["dir"] / "report.json").write_text(json.dumps({"corners": [{"status": "pass"}]}))
                (run / kept["dir"] / "job.json").write_text(json.dumps({"job_id": "klt-sim-kept"}))
                (run / lost["dir"] / "job.json").write_text(json.dumps({"job_id": "klt-sim-lost"}))
                (run / lost["dir"] / "report.json").write_text(json.dumps({"corners": [], "environment": {"remote": {"state": "interrupted"}}}))
                resolve.reset_mock()
                submit.reset_mock()
                self.assertEqual(rs.cmd_run(self._args(only_class=A, retry_failed=True)), 0)
                archived = real(rs.PAIRS[A]["successor"], A)
                self.assertEqual((resolve.call_count, resolve.call_args.args), (1, (rs.PAIRS[A]["successor"], A)))  # a fresh validation, once
                submit.assert_called_once()
                c = submit.call_args
                self.assertEqual((c.args[4], c.args[1]), (lost["name"], rs.variant_deck(archived["netlists"][TAG_A], lost["variant"])))
                self.assertEqual((rs.sha256(c.args[1]), c.args[2]), (lost["deck_sha256"], rs.variant_request(archived["requests"][TAG_A], 600, launched["request_timeout_s"])))
                (retry,) = self._meta(td)["retries"]
                self.assertEqual([(r["unit"], r.get("skipped") or r["job_id"]) for r in retry["results"]],
                                 [(collected["name"], "collected or launched since the retry was selected"),
                                  (kept["name"], "collected or launched since the retry was selected"), (lost["name"], "klt-sim-1")])

    def test_a_retry_records_the_commit_of_the_request_it_submitted(self):
        """Only the archived request changes between the launch and the retry (the deck digests still match): the retry's entry
        names the commit it was resolved at, and the request read at that commit is the matrix the retry submitted."""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            root, recs = self._world(td, classes=(A,))
            rel = f"sim/glitch-top/netlist-snapshots/{rs.PAIRS[A]['successor']}/{TAG_A}.request.json"
            moved = []

            def submit(d, deck, request, msg, label, **kw):
                if not moved:
                    q = root / rel
                    doc = json.loads(q.read_text())
                    doc["corners"]["temperature_c"] = [27]
                    q.write_text(json.dumps(doc, indent=2) + "\n")
                    _git(root, "add", "-A")
                    _git(root, "commit", "-q", "-m", "request narrowed")
                    moved.append(_git(root, "rev-parse", "HEAD"))
                return {"exit": 1, "status": "failed"}

            with self._harness(td, root, recs, submit=submit) as (resolve, sub):
                self.assertEqual(rs.cmd_run(self._args(only_class=A)), 0)
                launched = self._meta(td)
                sub.reset_mock()
                self.assertEqual(rs.cmd_run(self._args(only_class=A, retry_failed=True)), 0)
                (retry,) = self._meta(td)["retries"]
                commit = retry["archived_commits"][A]
                self.assertEqual(commit, moved[0])
                self.assertNotEqual(commit, launched["units"][0]["archived_commit"])
                at = lambda c: json.loads(_git(root, "show", f"{c}:{rel}"))["corners"]["temperature_c"]
                self.assertEqual(at(launched["units"][0]["archived_commit"]), MAN["corners"]["temperature_c"])
                self.assertTrue(sub.call_args_list)
                tags = {c.args[4]: c.args[2] for c in sub.call_args_list}
                for u in launched["units"]:
                    if u["tag"] == TAG_A:
                        self.assertEqual(tags[u["name"]]["corners"]["temperature_c"], at(commit))
                        self.assertEqual(at(commit), [27])

    def test_an_interrupted_retry_has_already_saved_the_commit_its_first_submit_used(self):
        """Only the archived request changes; the retry's first submit succeeds and its second is interrupted: the retry's entry
        was written before fan-out, so the commit the first job's request came from is on record."""
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            root, recs = self._world(td, classes=(A,))
            rel = f"sim/glitch-top/netlist-snapshots/{rs.PAIRS[A]['successor']}/{TAG_A}.request.json"
            state = {"phase": "launch", "n": 0, "commit": None, "sent": {}}

            def submit(d, deck, request, msg, label, **kw):
                if state["phase"] == "launch":
                    return {"exit": 1, "status": "failed"}
                state["n"] += 1
                if state["n"] == 2:
                    raise KeyboardInterrupt
                state["sent"][label] = request
                return {"exit": 0, "status": "submitted", "job_id": "klt-sim-1"}

            with self._harness(td, root, recs, submit=submit) as (resolve, sub):
                self.assertEqual(rs.cmd_run(self._args(only_class=A)), 0)
                launched = self._meta(td)
                q = root / rel
                doc = json.loads(q.read_text())
                doc["corners"]["temperature_c"] = [27]
                q.write_text(json.dumps(doc, indent=2) + "\n")
                _git(root, "add", "-A")
                _git(root, "commit", "-q", "-m", "request narrowed")
                state["commit"] = _git(root, "rev-parse", "HEAD")
                state["phase"] = "retry"
                with self.assertRaises(KeyboardInterrupt):
                    rs.cmd_run(self._args(only_class=A, retry_failed=True))
                (retry,) = self._meta(td)["retries"]
                commit = retry["archived_commits"][A]
                self.assertEqual(commit, state["commit"])
                self.assertNotEqual(commit, launched["units"][0]["archived_commit"])
                at = lambda c: json.loads(_git(root, "show", f"{c}:{rel}"))["corners"]["temperature_c"]
                (sent,) = state["sent"].values()
                self.assertEqual(sent["corners"]["temperature_c"], at(commit))
                self.assertEqual(at(commit), [27])

    def test_a_retry_refuses_a_changed_deck_digest_or_a_dirty_working_copy_before_anything_is_submitted(self):
        for how in ("re-archived deck", "edited working copy"):
            with self.subTest(how), tempfile.TemporaryDirectory() as td:
                td = Path(td)
                root, recs = self._world(td, classes=(A,))
                with self._harness(td, root, recs) as (resolve, submit):
                    self.assertEqual(rs.cmd_run(self._args(only_class=A)), 0)
                    if how == "re-archived deck":
                        _rearchive(root, A, TAG_A)
                    else:
                        snap = root / "sim" / "glitch-top" / "netlist-snapshots" / rs.PAIRS[A]["successor"]
                        (snap / f"{TAG_A}.netlist.spice").write_text("* edited, not committed\n")
                    submit.reset_mock()
                    with self.assertRaises(SystemExit) as cm:
                        rs.cmd_run(self._args(only_class=A, retry_failed=True))
                    self.assertIn("no longer hashes to the deck it was launched with" if how == "re-archived deck" else "differs from its committed copy at HEAD", str(cm.exception))
                    submit.assert_not_called()
                    self.assertNotIn("retries", self._meta(td))

    def test_an_inconsistent_archive_is_refused_before_anything_is_submitted(self):
        for how in ("edited working copy", "fleet hash"):
            with self.subTest(how), tempfile.TemporaryDirectory() as td:
                td = Path(td)
                root, recs = self._world(td, reported_of=(lambda sha: "0" * 64) if how == "fleet hash" else None)
                if how == "edited working copy":
                    snap = root / "sim" / "glitch-top" / "netlist-snapshots" / rs.PAIRS[A]["successor"]
                    (snap / f"{TAG_A}.netlist.spice").write_text("* edited, not committed\n")
                with self._harness(td, root, recs) as (resolve, submit):
                    with self.assertRaises(SystemExit) as cm:
                        rs.cmd_run(self._args())
                    self.assertIn("differs from its committed copy at HEAD" if how == "edited working copy" else "is not what record", str(cm.exception))
                    submit.assert_not_called()
                    self.assertFalse((td / "build" / "run1" / "run.json").exists())


def _synthetic_world(td: Path, variant: str, wave: Path | None):
    """A one-class run: one moved point of class A, `variant` applied to its request, with the baseline records and archived decks mocked."""
    st = _fixture_stimulus("A_required_assertion_recovers")
    r = {**rg.plan_requests(MAN, A)[0], **st}
    tag = r["tag"]
    archived = _archived(r)
    moved_id = "tt_27c_3.30v"
    point = {"tag": tag, "id": moved_id, "outcome": "PASS", "check": {"fail_codes": [], "physical": {"ok": True, "isup_end_a": 2e-5}}}
    old = {"record_id": rs.PAIRS[A]["predecessor"], "class": A, "timestamp": "t0", "supersedes": None, "pdk": {}, "run_source": {"sha_full": "1" * 40},
           "git": {}, "tools": {}, "summary": {"total": {"PASS": 1}}, "points": [point]}
    new = {"record_id": rs.PAIRS[A]["successor"], "class": A, "timestamp": "t1", "supersedes": old["record_id"], "pdk": {}, "run_source": {"sha_full": "2" * 40},
           "git": {}, "tools": {}, "summary": {"total": {"NONPHYSICAL": 1}},
           "points": [{**point, "outcome": "NONPHYSICAL", "check": {"fail_codes": [], "physical": {"ok": False, "supply_current_reversed_at_end": True, "isup_end_a": -1e-5}}}]}
    u = {"name": f"{tag}__{variant}", "dir": f"{tag}/{variant}", "tag": tag, "variant": variant, "class": A, "archived_record": "succ",
         "archived_sha256": archived["sha256"][tag], "deck_sha256": rs.sha256(rs.variant_deck(archived["netlists"][tag], variant)), "options_line": rs.VARIANTS[variant][0]}
    deck = rs.variant_deck(archived["netlists"][tag], variant)
    _write_unit(td / "build" / "run1", u, deck, rs.variant_request(archived["requests"][tag], 600, None), wave, reported_sha=hashlib.sha256(deck.encode()).hexdigest())
    meta = {"run_id": "run1", "started_utc": "t", "source": GI, "klt_client": "klt 0.10.8", "submit_mode": "submit-only", "script": rs.SCRIPT, "issue": 698, "head": HEAD,
            "request_timeout_s": None, "capacity_wait_s": 600, "save_mode": rs.SAVE_MODE, "pairs": {A: dict(rs.PAIRS[A])},
            "plan": {"variants": [variant], "classes": {A: {"predecessor": rs.PAIRS[A]["predecessor"], "successor": rs.PAIRS[A]["successor"],
                                                             "moved": {tag: {"PASS->NONPHYSICAL": [moved_id]}}, "moved_counts": {"PASS->NONPHYSICAL": 1}}}},
            "variants_declared": {k: {"options_line": v[0], "changes": v[1]} for k, v in rs.VARIANTS.items()}, "variants_run": [variant], "units": [u]}
    (td / "build" / "run1" / "run.json").write_text(json.dumps(meta))
    return {"old": old, "new": new, "archived": archived}


class Record(unittest.TestCase):
    FIXED = _dt.datetime(2030, 1, 2, 3, 4, 5, tzinfo=_dt.timezone.utc)

    class FixedDT(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return Record.FIXED

    def _record(self, td: Path, world, ns):
        """`cmd_record` over the synthetic world; the manifest's request for the tag is the fixture's, as the archived deck was built from it."""
        recs = {rs.PAIRS[A]["predecessor"]: world["old"], rs.PAIRS[A]["successor"]: world["new"]}
        real = rs.rg.plan_requests
        planned = lambda man, cls=None: [{**r, **_fixture_stimulus("A_required_assertion_recovers")} if r["tag"] == TAG_A else r for r in real(man, cls)]
        with mock.patch.object(rs, "BUILD", td / "build"), mock.patch.object(rs, "HERE", td / "here"), mock.patch.object(rs, "datetime", self.FixedDT), \
                mock.patch.object(rs, "committed_record", side_effect=lambda rid, head: recs[rid]), \
                mock.patch.object(rs.rg, "plan_requests", side_effect=planned), \
                mock.patch.object(rs.rg, "archived_netlists", return_value=world["archived"]), mock.patch.object(rs.rg, "source_state", return_value=GI), \
                mock.patch.object(rs.rg, "deck_drift", return_value=[]), mock.patch.object(rs.cr, "git", return_value=HEAD), \
                mock.patch.object(rs.evidence_store, "stage_dir_for", side_effect=lambda bench, rid: td / "stage" / rid), _no_host_pdk(), _fake_store():
            self.assertEqual(rs.cmd_record(ns), 0)
        (td / "here").mkdir(exist_ok=True)
        return sorted((td / "here" / "records").glob("*.json"))

    def test_record_grades_compares_and_disposes_and_renders_from_its_json_twin(self):
        with tempfile.TemporaryDirectory() as td0:
            td = Path(td0)
            world = _synthetic_world(td, "klu", HERE / "A_required_assertion_recovers.wave.json.gz")
            ns = SimpleNamespace(run_id="run1", notes_file=None, author="t", supersedes=None, allow_dirty=False, only_class=None, suffix=None,
                                 allow_deck_drift=False, named_record=[])
            (json_path,) = self._record(td, world, ns)
            rec = json.loads(json_path.read_text())
            self.assertEqual(json_path.name, f"20300102-030405-abc1234-{A}-solver-disposition.json")
            self.assertEqual((rec["kind"], rec["class"], rec["issue"], rec["supersedes"]), ("solver-disposition", A, 698, None))
            (row,) = rec["comparison"]
            self.assertEqual((row["predecessor"]["verdict"], row["successor"]["verdict"], row["runs"]["klu"]["verdict"]), ("PASS", "NONPHYSICAL", "PASS"))
            self.assertEqual(row["disposition"], "SOLVER-ARTIFACT")
            self.assertIn("physical in klu, PASSing", row["basis"])
            self.assertTrue(row["runs"]["klu"]["physical"]["ok"])
            self.assertFalse(row["successor"]["physical"]["ok"])
            self.assertEqual(rec["disposition_totals"], {"SOLVER-ARTIFACT": {"PASS->NONPHYSICAL": 1}})
            self.assertEqual(rec["outcome_totals"], {"klu": {"PASS": 1, "FAIL": 0, "ERROR": 0, "NONPHYSICAL": 0, "UNRESOLVED": 0, "NOT_COVERED": 44}})
            self.assertEqual(rec["deck_source"]["n_units_expected"], 1)
            self.assertEqual(rec["deck_source"]["attribution_failures"], [])
            self.assertEqual(rec["named_points"], [])
            self.assertEqual(rec["pdk"]["fleet_matches_pin"], "match")
            self.assertEqual(rec["pdk"]["fleet_pdk_jobs"], 1)
            self.assertEqual((rec["tools"]["fleet_ngspice"], rec["tools"]["fleet_runner_klt"]), ("ngspice-47", "0.10.0"))  # read off the stub's own banners
            self.assertTrue(rec["links"]["artifact_manifest"] and rec["links"]["netlist_snapshots"])
            snap = td / "here" / "netlist-snapshots" / rec["record_id"]
            self.assertEqual(sorted(p.name for p in snap.iterdir()), [f"{row['tag']}__klu.netlist.spice", f"{row['tag']}__klu.request.json", "run.json"])
            md = json_path.with_suffix(".md").read_text()
            for need in ("## Investigation set", "**SOLVER-ARTIFACT**", "## Absent coverage", "- **Supersedes**: (none)",
                         "paired points: PASS to NONPHYSICAL: 1.",
                         f"Written by `{rs.SCRIPT}`.", "settled supply current 2.3e-05 A", "reversed at end (-1e-05 A)", "`klu`"):
                self.assertIn(need, md)
            self.assertEqual(rs.render_md(rec), md)  # the renderer is a pure function of the committed twin
            self.assertEqual(md.count(rs.sim_common.RECORD_APPEND_ONLY), 1)
            before = {p: p.read_text() for p in (td / "here").rglob("*") if p.is_file()}
            with self.assertRaises(SystemExit):
                self._record(td, world, ns)
            self.assertEqual(before, {p: p.read_text() for p in (td / "here").rglob("*") if p.is_file()})

    def test_a_nonphysical_landing_under_the_only_setting_stays_unresolved_and_an_empty_class_stores_nothing(self):
        with tempfile.TemporaryDirectory() as td0:
            td = Path(td0)
            world = _synthetic_world(td, "trap", None)  # no waveform: the corner is ERROR
            ns = SimpleNamespace(run_id="run1", notes_file=None, author="t", supersedes=None, allow_dirty=False, only_class=None, suffix=None,
                                 allow_deck_drift=False, named_record=[])
            (json_path,) = self._record(td, world, ns)
            rec = json.loads(json_path.read_text())
            self.assertEqual((rec["comparison"][0]["disposition"], rec["outcome_totals"]["trap"]["ERROR"]), ("UNGRADED", 1))
            self.assertTrue(rec["links"]["artifact_manifest"])  # the per-point log is stored evidence
            md = json_path.with_suffix(".md").read_text()
            self.assertIn("**UNGRADED**", md)
            self.assertIn("trap: ERROR", md)
            self.assertIn("no waveform artifact for this corner", md)

    def test_record_refuses_a_dirty_tree_and_fails_closed_without_the_broker(self):
        with tempfile.TemporaryDirectory() as td0:
            td = Path(td0)
            world = _synthetic_world(td, "klu", HERE / "A_required_assertion_recovers.wave.json.gz")
            ns = SimpleNamespace(run_id="run1", notes_file=None, author="t", supersedes=None, allow_dirty=False, only_class=None, suffix=None,
                                 allow_deck_drift=False, named_record=[])
            recs = {rs.PAIRS[A]["predecessor"]: world["old"], rs.PAIRS[A]["successor"]: world["new"]}
            with mock.patch.object(rs, "BUILD", td / "build"), mock.patch.object(rs, "HERE", td / "here"), \
                    mock.patch.object(rs, "committed_record", side_effect=lambda rid, head: recs[rid]), \
                    mock.patch.object(rs.rg, "archived_netlists", return_value=world["archived"]), mock.patch.object(rs.rg, "source_state", return_value={**GI, "dirty": True}), \
                    _no_host_pdk(), _fake_store():
                with self.assertRaises(SystemExit):
                    rs.cmd_record(ns)
            self.assertFalse((td / "here").exists())
            env = {k: v for k, v in os.environ.items() if k != rs.evidence_store.BROKER_ENV}
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(rs, "BUILD", td / "build"), mock.patch.object(rs, "HERE", td / "here"):
                with self.assertRaises(SystemExit) as cm:
                    rs.cmd_record(ns)
            self.assertIn(rs.evidence_store.BROKER_ENV, str(cm.exception))

    def test_run_and_record_fail_closed_before_anything_else(self):
        env = {k: v for k, v in os.environ.items() if k != rs.evidence_store.BROKER_ENV}
        for argv in (["run"], ["record", "--run-id", "selftest-none"], ["plan"]):
            with self.subTest(argv), tempfile.TemporaryDirectory() as td0:
                with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(rs, "BUILD", Path(td0)):
                    p = subprocess.run([sys.executable, "-I", str(HERE.parent / "run_glitch_solver.py"), *argv], capture_output=True, text=True, timeout=120)
                if argv == ["plan"]:
                    self.assertEqual(p.returncode, 0, p.stderr)  # plan submits and records nothing
                else:
                    self.assertNotEqual(p.returncode, 0)
                    self.assertIn(rs.evidence_store.BROKER_ENV, p.stderr + p.stdout)


class Trailer(unittest.TestCase):
    def test_the_footer_contract_names_the_new_renderer(self):
        sys.path.insert(0, str(HERE.parent.parent / "bin"))
        import test_record_footer as trf
        self.assertIs(trf.RENDERERS[rs.SCRIPT], rs.render_md)


if __name__ == "__main__":
    unittest.main()
