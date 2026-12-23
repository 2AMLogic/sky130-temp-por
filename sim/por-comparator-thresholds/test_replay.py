#!/usr/bin/env python3
"""Tests for the replay of a superseded record's own archived decks (issue #678).

A re-qualification under a new PDK pin is like-for-like only if ONE thing changes.
The replay path of `run_thresholds_campaign.py` (`run --replay-record <id>` then
`record --supersedes <id>`) re-submits the predecessor's committed deck and request
instead of netlisting the live tree, and the successor record carries a
`predecessor` block that states what changed and what held.  The defect classes
pinned here, each with a test:

  * a "replay" that quietly re-netlists the live circuit -- `replay_units()` reads
    the decks from the commit at HEAD, refuses an uncommitted record or snapshot, and
    refuses the mismatch-MC axis (which has its own replay path);
  * a replay request that is not the predecessor's simulation -- only
    `batch.capacity_wait_s` may differ, and `request_equivalence()` must name any
    other difference instead of calling the request equivalent;
  * a comparison that asserts instead of computing -- every delta, status change,
    binding move and margin sign in `predecessor_comparison()` is derived from the
    two records, a corner beyond the campaign's stated tolerance is listed rather
    than folded into an average, and a corner the successor lacks is named;
  * a successor record whose Markdown cannot be re-rendered from its `.json` twin
    (`render_md()` reads the `predecessor` block through `.get()` and renders nothing
    for a record that has none, so every committed record still re-renders);
  * a deterministic record without the fleet half of its `pdk` block -- the
    deterministic path now reduces the per-job runner stamps through the shared
    `fleet_pdk_fields()` like the MC path, in all three states.

Stdlib only: no SPICE, no PDK, no fleet, no records written.  The committed-corpus
tests read the October 2026 records from the commit at HEAD.

Run: python3 -I sim/por-comparator-thresholds/test_replay.py
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
import shutil
import tempfile
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_thresholds_campaign as m  # noqa: E402
from klt_fixture import into_receipt  # noqa: E402  -- sim/bin, which the runner just put on sys.path

sim_common = m.sim_common
PIN = json.loads((m.SIM_DIR / "pdk.json").read_text())
COMMIT = PIN["open_pdks_commit"]
# The six October 2026 records issue #678 re-qualifies, all on the earlier pin.
OCTOBER = [
    "20261009-054322-10d3e9f-ideal-bias",
    "20261009-054331-79eebd4-real-bias-core",
    "20261009-062844-09eb234-ideal-bias-passive-skew",
    "20261009-062845-bf30f6c-real-bias-core-passive-skew",
    "20261010-011227-e2e3fff-ideal-bias-postlayout",
    "20261010-011229-e2e3fff-real-bias-core-postlayout",
]
OLD_PIN = "c6d73a35f524070e85faff4a6a9eef49553ebc2b"
TOL = 0.01
# The sky130.lib.spice sha256 every klt report in this campaign carries, October and December alike.
LIB = "48de7c677e2c6e7d09b2559279de9f818be71010a4aa933d728eb4db3b133c84"


def old_report(lib=LIB, runner_stamp=None):
    """A klt report shaped like the October ones: a client library hash, and whatever runner stamp is given."""
    remote = {"job_id": "klt-sim-old", "runner_klt_version": "0.5.0"}
    if runner_stamp is not None:
        remote["worker_environment"] = {"pdk": {"variant": "sky130A", "stamp_text": runner_stamp}}
    return {"status": "pass", "environment": {"remote": remote, "models_lib_sha256": lib},
            "provenance": {"deck": {"name": "sky130.lib.spice", "content_hash": "sha256:" + lib}}}


def committed(record_id: str) -> dict:
    return json.loads((HERE / "records" / f"{record_id}.json").read_text())


# --------------------------------------------------------------------------
# synthetic predecessor / successor records for the pure comparison
# --------------------------------------------------------------------------


def table_row(cid, vup, vdn, status="OK", grade="consistent", guard_tol=TOL):
    return {"id": cid, "vup": vup, "vdn": vdn, "hys": None if vup is None or vdn is None else vup - vdn, "status": status,
            "up_res": "edge", "down_res": "edge", "guard": {"grade": grade, "tolerance_v": guard_tol}}


def binding(rows):
    ok = [r for r in rows if r["status"] == "OK"]
    return {"n_ok": len(ok), "n_total": len(rows), **{
        k: {"min_v": min(r[f] for r in ok), "min_corner": min(ok, key=lambda r: r[f])["id"],
            "max_v": max(r[f] for r in ok), "max_corner": max(ok, key=lambda r: r[f])["id"]}
        for k, f in m.METRICS}}


def record(record_id, rows, *, vup_max_corner, installed_commit, tools, fleet=None, definitions=None):
    b = binding(rows)
    mx = max(r["vup"] for r in rows if r["status"] == "OK")
    return {
        "record_id": record_id,
        "variant": {"name": "ideal-bias", "schematic": "sim/x/testbench/tb.sch", "description": "d", "bias_treatment": "b",
                    "dut_netlists": ["por_comparator.spice"], "provenance": None},
        "pdk": {"installed_commit": installed_commit, **(fleet or {})},
        "tools": tools,
        "matrix": {"axis": "main", "process": ["tt", "ss"], "temperature_c": [-40, 27], "peak_v": 3.63,
                   "rates_v_per_s": [100.0, 50.0], "n_corners": 4},
        "definitions": definitions if definitions is not None else {"quasi-static guard": "within 10 mV"},
        "table": rows,
        "binding": b,
        "margin": {"rail_v": 2.97, "rail_hi_v": 3.63, "margin_mv": (2.97 - mx) * 1e3, "vpor_up_max_v": mx,
                   "vpor_up_max_corner": vup_max_corner, "vpor_up_min_v": min(r["vup"] for r in rows if r["status"] == "OK"),
                   "vpor_up_min_corner": "tt_-40c", "vpor_up_min_below_rail_mv": (2.97 - min(r["vup"] for r in rows if r["status"] == "OK")) * 1e3,
                   "vpor_up_max_below_hi_mv": (3.63 - mx) * 1e3},
        "requests": [], "points": [],
    }


OLD_TOOLS = {"fleet_ngspice": "ngspice-46", "fleet_runner_klt": "0.5.0", "klt_client": "klt 0.7.0"}
NEW_TOOLS = {"fleet_ngspice": "ngspice-47", "fleet_runner_klt": "0.9.0", "klt_client": "klt 0.9.3"}


def old_record():
    rows = [table_row("tt_-40c", 2.6900, 2.5400), table_row("tt_27c", 2.7000, 2.5500),
            table_row("ss_-40c", 2.7100, 2.5600), table_row("ss_27c", 2.7050, 2.5550)]
    return record("20261009-054322-10d3e9f-ideal-bias", rows, vup_max_corner="ss_-40c",
                  installed_commit=OLD_PIN, tools=OLD_TOOLS)


def unit(tag, deck, request):
    return {"rate_v_per_s": 100.0 if tag == "r100" else 50.0, "tag": tag, "deck": f"sim/x/netlist-snapshots/old/{deck}",
            "deck_text": "x", "deck_sha256": hashlib.sha256(deck.encode()).hexdigest(),
            "request": f"sim/x/netlist-snapshots/old/{deck}.request.json", "request_dict": request}


def new_request(tag, sha, **remote):
    return {"rate_v_per_s": 100.0 if tag == "r100" else 50.0, "tag": tag, "job_id": f"klt-sim-{tag}", "outcome": "pass",
            "netlist_sha256_submitted": sha, "netlist_sha256_client_reported": sha, "runner_pdk": {},
            "netlist_closure_verified_by": "worker", "runner_netlist_closure_sha256": [sha],
            "models_lib_comparison": {"status": "match"}, "models_lib_sha256_client": LIB, "models_lib_sha256_runner": LIB, **remote}


OLD_REQ = {"netlist": "netlist.spice", "backend": "batch", "models": {"pdk": "sky130A"}, "corners": {"process": ["tt"]},
           "analysis": {"kind": "tran", "args": "1u 0.0726 0 2e-05"}, "measurements": [], "options": {"timeout_s": 1500},
           "batch": {"runner_version_check": "warn"}}


# Four corners whose successor differs from the predecessor by at most 1.2 mV: the faithful-replay fixture.
FAITHFUL = [table_row("tt_-40c", 2.6910, 2.5395), table_row("tt_27c", 2.7005, 2.5500),
            table_row("ss_-40c", 2.7112, 2.5605), table_row("ss_27c", 2.7050, 2.5550)]

DEFAULT_REPORTS = object()


def run_comparison(new_rows, *, old=None, old_reports=DEFAULT_REPORTS, reported_sha=None, tol=TOL, submitted=None,
                   vup_max_corner="ss_-40c", **request_extra):
    old_reports = [old_report()] * 2 if old_reports is DEFAULT_REPORTS else old_reports
    old = old or old_record()
    new = record("20261220-000000-abcdef12-ideal-bias", new_rows, vup_max_corner=vup_max_corner,
                 installed_commit=COMMIT, tools=NEW_TOOLS,
                 fleet={"fleet_pdk": f"open_pdks {COMMIT}", "fleet_pdk_jobs": 2, "fleet_pdk_reporting": 2, "fleet_matches_pin": "match"})
    units = [unit("r100", "ideal-bias_r100.spice", OLD_REQ), unit("r50", "ideal-bias_r50.spice", OLD_REQ)]
    new["requests"] = [new_request(u["tag"], reported_sha or u["deck_sha256"], **request_extra) for u in units]
    submitted = submitted if submitted is not None else {u["tag"]: m.replay_request(u["request_dict"], 600.0) for u in units}
    return m.predecessor_comparison(old, new, units, submitted, old_reports, PIN, tol), new


# --------------------------------------------------------------------------
# the replay reads archived, committed bytes
# --------------------------------------------------------------------------


class ArchivedDeckTest(unittest.TestCase):
    def test_each_october_record_yields_one_unit_per_rate_from_the_commit(self):
        for rid in OCTOBER:
            with self.subTest(rid):
                old = m.load_predecessor(rid)
                self.assertEqual(old["pdk"]["installed_commit"], OLD_PIN)
                units = m.replay_units(old)
                self.assertEqual([u["tag"] for u in units], ["r100", "r50"])
                variant = old["variant"]["name"]
                for u in units:
                    self.assertEqual(u["deck"], f"sim/por-comparator-thresholds/netlist-snapshots/{rid}/{variant}_{u['tag']}.spice")
                    self.assertEqual(u["deck_sha256"], hashlib.sha256((m.HERE / "netlist-snapshots" / rid / f"{variant}_{u['tag']}.spice").read_bytes()).hexdigest())
                    self.assertEqual(u["request_dict"]["backend"], "batch")
                    self.assertEqual(u["request_dict"]["corners"]["process"], old["matrix"]["process"])

    def test_an_unknown_or_mismatch_mc_record_is_refused(self):
        with self.assertRaises(SystemExit):
            m.load_predecessor("20990101-000000-0000000-ideal-bias")
        with self.assertRaises(SystemExit):
            m.load_predecessor("20261123-210152-13bbc7b2-real-bias-core-mismatch-mc")

    def test_a_record_whose_links_name_no_snapshot_folder_is_refused(self):
        old = m.load_predecessor(OCTOBER[0])
        old["links"]["netlist_snapshots"] = "sim/elsewhere/"
        with self.assertRaises(SystemExit):
            m.replay_units(old)

    def test_the_live_manifest_still_carries_each_october_grid(self):
        man = sim_common.load_manifest(m.MANIFEST)
        for rid in OCTOBER:
            m.replay_agrees_with_manifest(m.load_predecessor(rid), man)  # refuses (SystemExit) on any difference

    def test_a_manifest_that_moved_on_is_refused_by_name(self):
        man = sim_common.load_manifest(m.MANIFEST)
        old = m.load_predecessor(OCTOBER[0])
        moved = copy.deepcopy(man)
        moved["corners"]["temperature_c"] = [-40, 27]
        with self.assertRaises(SystemExit) as ctx:
            m.replay_agrees_with_manifest(old, moved)
        self.assertIn("temperature_c", str(ctx.exception))

    def test_the_predecessors_fleet_verdict_is_derived_from_its_committed_reports(self):
        for rid in OCTOBER:
            with self.subTest(rid):
                reports = m.predecessor_reports(m.load_predecessor(rid))
                self.assertEqual(len(reports), 2)
                fleet = sim_common.fleet_pdk_fields([sim_common.runner_pdk(rep) for rep in reports], PIN)
                self.assertEqual(fleet["fleet_pdk"], "unknown")
                self.assertEqual((fleet["fleet_pdk_jobs"], fleet["fleet_pdk_reporting"]), (2, 0))
                self.assertEqual(fleet["fleet_matches_pin"], "not-reported")
                self.assertEqual({(rep["environment"] or {}).get("models_lib_sha256") for rep in reports}, {LIB})

    def test_no_committed_report_means_no_derived_fleet_block(self):
        self.assertIsNone(m.predecessor_reports(m.load_predecessor("20261124-032201-1de4b460-real-bias-core")))
        p, _ = run_comparison(FAITHFUL, old_reports=None)
        self.assertIsNone(p["predecessor_fleet"])
        self.assertEqual(p["provenance"]["models_lib"]["predecessor_client_sha256"], [])
        self.assertFalse(p["provenance"]["models_lib"]["client_libraries_identical"])

    def test_a_runner_stamp_in_the_predecessors_reports_decides_its_verdict(self):
        p, _ = run_comparison(FAITHFUL, old_reports=[old_report(runner_stamp="open_pdks " + "d" * 40)] * 2)
        self.assertEqual(p["predecessor_fleet"]["fleet_matches_pin"], "mismatch")
        self.assertEqual(p["predecessor_fleet"]["fleet_pdk"], "open_pdks " + "d" * 40)

    def test_the_model_library_comparison_is_read_from_both_sides_hashes(self):
        ml = run_comparison(FAITHFUL)[0]["provenance"]["models_lib"]
        self.assertEqual((ml["predecessor_client_sha256"], ml["successor_client_sha256"], ml["successor_runner_sha256"]), ([LIB], [LIB], [LIB]))
        self.assertTrue(ml["client_libraries_identical"] and ml["successor_runner_equals_client"])
        ml = run_comparison(FAITHFUL, old_reports=[old_report(lib="a" * 64)] * 2)[0]["provenance"]["models_lib"]
        self.assertFalse(ml["client_libraries_identical"])
        ml = run_comparison(FAITHFUL, models_lib_sha256_runner="b" * 64)[0]["provenance"]["models_lib"]
        self.assertTrue(ml["client_libraries_identical"])
        self.assertFalse(ml["successor_runner_equals_client"])


# --------------------------------------------------------------------------
# the request the replay submits
# --------------------------------------------------------------------------


class ReplayRequestTest(unittest.TestCase):
    def test_only_the_capacity_wait_changes_and_the_predecessor_is_not_mutated(self):
        before = copy.deepcopy(OLD_REQ)
        req = m.replay_request(OLD_REQ, 600.0)
        self.assertEqual(req["batch"], {"runner_version_check": "warn", "capacity_wait_s": 600.0})
        self.assertEqual({k: v for k, v in req.items() if k != "batch"}, {k: v for k, v in OLD_REQ.items() if k != "batch"})
        self.assertEqual(OLD_REQ, before)
        self.assertIsNot(req["corners"], OLD_REQ["corners"])

    def test_a_zero_wait_omits_the_field(self):
        self.assertNotIn("capacity_wait_s", m.replay_request(OLD_REQ, 0)["batch"])
        self.assertNotIn("capacity_wait_s", m.replay_request({**OLD_REQ, "batch": {"runner_version_check": "warn", "capacity_wait_s": 300.0}}, 0)["batch"])

    def test_equivalence_holds_for_the_wait_alone_and_names_anything_else(self):
        self.assertTrue(m.request_equivalence(OLD_REQ, m.replay_request(OLD_REQ, 600.0))["simulation_inputs_identical"])
        self.assertTrue(m.request_equivalence(OLD_REQ, copy.deepcopy(OLD_REQ))["simulation_inputs_identical"])
        self.assertEqual(m.request_equivalence(OLD_REQ, m.replay_request(OLD_REQ, 600.0))["capacity_wait_s"], [None, 600.0])
        other = m.replay_request(OLD_REQ, 600.0)
        other["analysis"]["args"] = "1u 0.1452 0 2e-05"
        eq = m.request_equivalence(OLD_REQ, other)
        self.assertFalse(eq["simulation_inputs_identical"])
        self.assertEqual(eq["changed_keys"], ["analysis", "batch"])
        self.assertEqual(m.request_equivalence(OLD_REQ, {})["changed_keys"], sorted(OLD_REQ))

    def test_equivalence_compares_batch_fields_by_membership_not_list_order(self):
        # sorted(["bucket", "runner_version_check"]) <= ["capacity_wait_s"] is True lexicographically, which is not membership
        for fields in (["bucket"], ["runner_version_check"], ["bucket", "runner_version_check"], ["bucket", "capacity_wait_s"]):
            with self.subTest(fields):
                other = m.replay_request(OLD_REQ, 600.0)
                for f in fields:
                    if f != "capacity_wait_s":
                        other["batch"][f] = "changed"
                eq = m.request_equivalence(OLD_REQ, other)
                self.assertEqual(eq["batch_fields_changed"], sorted(set(fields) | {"capacity_wait_s"}))
                self.assertFalse(eq["simulation_inputs_identical"])


# --------------------------------------------------------------------------
# the comparison is computed, never asserted
# --------------------------------------------------------------------------


class PredecessorComparisonTest(unittest.TestCase):
    def test_a_faithful_replay_reports_what_held_and_whats_the_delta(self):
        new_rows = [table_row("tt_-40c", 2.6910, 2.5395), table_row("tt_27c", 2.7005, 2.5500),
                    table_row("ss_-40c", 2.7112, 2.5605), table_row("ss_27c", 2.7050, 2.5550)]
        p, _ = run_comparison(new_rows)
        self.assertTrue(p["decks_all_ran_as_archived"])
        self.assertTrue(p["requests_all_equivalent"])
        self.assertTrue(p["matrix"]["identical"])
        self.assertTrue(p["definitions"]["identical"])
        self.assertEqual(p["status_changes"], [])
        self.assertEqual(p["guard_grade_changes"], [])
        self.assertEqual(p["corners_beyond_rate_guard_tolerance"], [])
        by = {r["id"]: r for r in p["corners"]}
        self.assertAlmostEqual(by["tt_-40c"]["vpor_up_delta_v"], 1.0e-3)
        self.assertAlmostEqual(by["tt_-40c"]["vpor_down_delta_v"], -0.5e-3)
        self.assertAlmostEqual(by["tt_-40c"]["hysteresis_delta_v"], 1.5e-3)
        self.assertEqual(by["tt_27c"]["vpor_down_delta_v"], 0.0)
        self.assertEqual(p["max_abs_delta"]["vpor_up"]["corner"], "ss_-40c")
        self.assertAlmostEqual(p["max_abs_delta"]["vpor_up"]["max_abs_delta_v"], 1.2e-3)
        self.assertAlmostEqual(p["max_abs_delta"]["vpor_down"]["max_abs_delta_v"], 0.5e-3)
        bd = p["binding"]["delta"]
        self.assertAlmostEqual(bd["vpor_up"]["max_delta_v"], 1.2e-3)
        self.assertFalse(bd["vpor_up"]["max_corner_changed"])
        self.assertAlmostEqual(p["margin"]["margin_delta_mv"], -1.2)
        self.assertIs(p["margin"]["sign_changed"], False)
        pv = p["provenance"]
        self.assertEqual((pv["open_pdks"]["predecessor_client"], pv["open_pdks"]["successor_client"]), (OLD_PIN, COMMIT))
        self.assertEqual(pv["open_pdks"]["successor_fleet_verdict"], "match")
        self.assertEqual(pv["tools"]["fleet_ngspice"], {"old": "ngspice-46", "new": "ngspice-47"})
        self.assertEqual(p["rate_guard_tolerance_v"], TOL)

    def test_a_job_that_ran_other_bytes_or_another_request_is_not_called_like_for_like(self):
        new_rows = [table_row("tt_-40c", 2.6900, 2.5400), table_row("tt_27c", 2.7000, 2.5500),
                    table_row("ss_-40c", 2.7100, 2.5600), table_row("ss_27c", 2.7050, 2.5550)]
        p, _ = run_comparison(new_rows, reported_sha="0" * 64)
        self.assertFalse(p["decks_all_ran_as_archived"])
        self.assertFalse(p["decks"][0]["runner_ran_archived_deck"])
        self.assertEqual(p["decks"][0]["runner_netlist_closure_sha256"], ["0" * 64])
        changed = {u["tag"]: {**m.replay_request(u["request_dict"], 600.0)} for u in [unit("r100", "a", OLD_REQ), unit("r50", "b", OLD_REQ)]}
        changed["r50"]["options"]["timeout_s"] = 99
        p, _ = run_comparison(new_rows, submitted=changed)
        self.assertFalse(p["requests_all_equivalent"])
        self.assertEqual(p["decks"][1]["request"]["changed_keys"], ["batch", "options"])

    def test_client_digest_alone_never_certifies_the_executed_deck(self):
        rows = [table_row("tt_-40c", 2.6900, 2.5400), table_row("tt_27c", 2.7000, 2.5500),
                table_row("ss_-40c", 2.7100, 2.5600), table_row("ss_27c", 2.7050, 2.5550)]
        # the worker returned no closure: only the client's staged digest (equal to the archived deck) is present
        p, new = run_comparison(rows, netlist_closure_verified_by=None, runner_netlist_closure_sha256=[])
        self.assertEqual([d["runner_ran_archived_deck"] for d in p["decks"]], [None, None])
        self.assertFalse(p["decks_all_ran_as_archived"])
        self.assertFalse(p["decks_execution_verified"])
        self.assertEqual(p["decks_execution_unverified"], 2)
        # a closure the worker did not verify is not worker evidence either
        p, _ = run_comparison(rows, netlist_closure_verified_by="client")
        self.assertEqual([d["runner_ran_archived_deck"] for d in p["decks"]], [None, None])
        new["predecessor"] = p
        self.assertNotIn("every job's worker-verified", "\n".join(m.render_predecessor(new)))
        self.assertIn("EXECUTION IDENTITY UNVERIFIED", "\n".join(m.render_predecessor(new)))

    def test_library_hash_counts_cover_executed_jobs_and_comparable_pairs_only(self):
        rows = [table_row("tt_-40c", 2.6900, 2.5400), table_row("tt_27c", 2.7000, 2.5500),
                table_row("ss_-40c", 2.7100, 2.5600), table_row("ss_27c", 2.7050, 2.5550)]
        p, new = run_comparison(rows)
        # r50 was refused for capacity: it is not a job, and has no hashes to compare
        refused = {"rate_v_per_s": 50.0, "tag": "r50", "outcome": "batch_no_capacity"}
        new["requests"][1] = refused
        cov = m.predecessor_comparison(old_record(), new, [unit("r100", "ideal-bias_r100.spice", OLD_REQ), unit("r50", "ideal-bias_r50.spice", OLD_REQ)],
                                       {}, [old_report()] * 2, PIN, TOL)["provenance"]["models_lib"]["successor_runner_coverage"]
        self.assertEqual(cov, {"jobs": 1, "matched": 1, "differed": 0, "missing": 0})
        self.assertEqual(m.fleet_models_lib_fields(new)["fleet_models_lib_jobs"], 1)
        # a missing CLIENT hash makes the pair unavailable, not a mismatch
        new["requests"][1] = new_request("r50", "a" * 64)
        new["requests"][0]["models_lib_sha256_client"] = None
        cov = m.predecessor_comparison(old_record(), new, [unit("r100", "ideal-bias_r100.spice", OLD_REQ), unit("r50", "ideal-bias_r50.spice", OLD_REQ)],
                                       {}, [old_report()] * 2, PIN, TOL)["provenance"]["models_lib"]["successor_runner_coverage"]
        self.assertEqual(cov, {"jobs": 2, "matched": 1, "differed": 0, "missing": 1})

    def test_status_changes_missing_corners_and_beyond_tolerance_are_listed(self):
        new_rows = [table_row("tt_-40c", 2.7350, 2.5400), table_row("tt_27c", None, None, status="NO_RESULT (primary-rate segment: not run / no report)"),
                    table_row("ss_-40c", 2.7100, 2.5600, grade="rate-dependent", status="RATE-DEPENDENT (not graded as a quasi-static result)")]
        p, _ = run_comparison(new_rows, reported_sha=None)
        ids = [c["id"] for c in p["status_changes"]]
        self.assertEqual(ids, ["tt_27c", "ss_-40c"])
        self.assertEqual(p["guard_grade_changes"], [{"id": "ss_-40c", "old": "consistent", "new": "rate-dependent"}])
        self.assertEqual(p["corners_missing_from_successor"], ["ss_27c"])
        self.assertEqual([b["id"] for b in p["corners_beyond_rate_guard_tolerance"]], ["tt_-40c"])
        self.assertIn("vpor_up", p["corners_beyond_rate_guard_tolerance"][0])
        self.assertNotIn("vpor_down", p["corners_beyond_rate_guard_tolerance"][0])
        by = {r["id"]: r for r in p["corners"]}
        self.assertIsNone(by["tt_27c"]["vpor_up_delta_v"])  # a missing new value is n/a, never 0
        self.assertEqual(by["tt_27c"]["status_new"], "NO_RESULT (primary-rate segment: not run / no report)")
        self.assertEqual(p["max_abs_delta"]["vpor_down"]["corner"], "tt_-40c")  # a tie is not a guess: first corner in table order
        self.assertEqual(p["max_abs_delta"]["vpor_down"]["max_abs_delta_v"], 0.0)  # tt_27c (no new value) is left out, not counted as 0
        self.assertIsNone(by["tt_27c"]["hysteresis_delta_v"])

    def test_a_sign_flip_of_the_margin_and_a_moved_binding_corner_are_stated(self):
        old_rows = [table_row("tt_-40c", 2.6900, 2.5400), table_row("ss_-40c", 2.7100, 2.5600)]
        old = record("old", old_rows, vup_max_corner="ss_-40c", installed_commit=OLD_PIN, tools=OLD_TOOLS)
        new_rows = [table_row("tt_-40c", 2.9800, 2.5400), table_row("ss_-40c", 2.7100, 2.5600)]
        p, _ = run_comparison(new_rows, old=old, vup_max_corner="tt_-40c")
        self.assertIs(p["margin"]["sign_changed"], True)
        self.assertEqual(p["margin"]["new"]["vpor_up_max_corner"], "tt_-40c")
        self.assertTrue(p["binding"]["delta"]["vpor_up"]["max_corner_changed"])
        self.assertEqual(p["corners_beyond_rate_guard_tolerance"][0]["id"], "tt_-40c")

    def test_changed_definitions_are_shown_not_glossed(self):
        new_rows = [table_row("tt_-40c", 2.6900, 2.5400), table_row("tt_27c", 2.7000, 2.5500),
                    table_row("ss_-40c", 2.7100, 2.5600), table_row("ss_27c", 2.7050, 2.5550)]
        new = record("new", new_rows, vup_max_corner="ss_-40c", installed_commit=COMMIT, tools=NEW_TOOLS,
                     definitions={"quasi-static guard": "within 20 mV"})
        units = [unit("r100", "a", OLD_REQ)]
        new["requests"] = [new_request("r100", units[0]["deck_sha256"])]
        p = m.predecessor_comparison(old_record(), new, units, {}, [old_report()], PIN, TOL)
        self.assertFalse(p["definitions"]["identical"])
        self.assertEqual(p["definitions"]["differing_keys"], ["quasi-static guard"])
        self.assertEqual(p["definitions"]["old"]["quasi-static guard"], "within 10 mV")
        self.assertEqual(p["definitions"]["new"]["quasi-static guard"], "within 20 mV")


# --------------------------------------------------------------------------
# the successor's Markdown renders from its twin alone
# --------------------------------------------------------------------------


class RenderTest(unittest.TestCase):
    def doc(self, **kw):
        new_rows = [table_row("tt_-40c", 2.6910, 2.5395), table_row("tt_27c", 2.7005, 2.5500),
                    table_row("ss_-40c", 2.7110, 2.5605), table_row("ss_27c", 2.7050, 2.5550)]
        p, new = run_comparison(new_rows, **kw)
        new["predecessor"] = p
        new.update(record_id="20261220-000000-abcdef12-ideal-bias", supersedes=p["record_id"], timestamp="2026-12-20T00:00:00Z",
                   author="ci@loom.test", probe="", absent_coverage=[],
                   manifest_excerpt={"title": "t", "claim": "c", "primary_rate": 100.0},
                   links={"json": "sim/x/records/r.json"})
        new["tools"].update(ngspice="ngspice-47 : x", xschem="XSCHEM V3.4.7", platform="Linux", fleet_note="note", klt_client="klt 0.9.3")
        new["pdk"].update(variant="sky130A", matches_pin=True, lib_file="lib")
        new["git"] = {"sha": "abcdef12", "branch": "b", "dirty": False}
        new["requests"][0].update(rate_v_per_s=100.0, tag="r100", primary_rate=None, tstop_s=0.0726, submit_git="x")
        new["requests"][1].update(rate_v_per_s=50.0, tag="r50", primary_rate=100.0, tstop_s=0.1452, submit_git="x")
        return new

    def test_a_replay_record_renders_its_comparison_from_the_twin(self):
        text = m.render_md(self.doc())
        self.assertIn("## Predecessor comparison (replay of `20261009-054322-10d3e9f-ideal-bias`)", text)
        self.assertIn("- **Netlist source**: REPLAY of `sim/por-comparator-thresholds/netlist-snapshots/20261009-054322-10d3e9f-ideal-bias/`", text)
        self.assertIn("every job's worker-verified netlist closure", text)
        self.assertIn("only `batch.capacity_wait_s` absent -> 600 s", text)
        self.assertIn("| tt_-40c | 2.6900 | 2.6910 | +1.00 | 2.5400 | 2.5395 | -0.50 | 150.0 | 151.5 | +1.50 | consistent | consistent | OK | OK |", text)
        self.assertIn("**none** -- no (corner, rate) point's old-to-new delta", text)
        self.assertIn("**Status changes**: none", text)
        self.assertIn("fleet_ngspice `ngspice-46` -> `ngspice-47`; fleet_runner_klt `0.5.0` -> `0.9.0`; klt_client `klt 0.7.0` -> `klt 0.9.3`", text)
        self.assertIn("reported no PDK stamp (verdict: " + sim_common.fleet_pin_state("not-reported") + ")", text)
        self.assertIn("reported PDK `open_pdks " + COMMIT + "` (verdict: " + sim_common.fleet_pin_state("match") + ")", text)
        self.assertIn("delta -1 mV; the sign is unchanged.", text)
        self.assertIn(sim_common.PIN_COMMIT_LIMIT_RUNNER_HASH, text)  # the fixture's runners report their own library hash
        self.assertIn("2 of 2 fleet jobs reported the runner's own hash of the model library it loaded", text)
        self.assertIn("klt's runner-vs-client library comparison was reported on 2 of 2 fleet jobs: `match`", text)
        self.assertIn("- **Provenance, model library**: the model library file (`sky130.lib.spice`) the two submitting clients resolved is "
                      f"byte-identical (sha256 `{LIB}` in both records' klt reports); every job's runner library sha256 equals its client's", text)
        self.assertIn("- **Supersedes**: 20261009-054322-10d3e9f-ideal-bias", text)
        # the section sits before the Absent coverage / Links trailer
        self.assertLess(text.index("## Predecessor comparison"), text.index("## Absent coverage"))

    # -- review of 15a4a295: claims about execution and tolerances follow the evidence ---------------------------
    def test_execution_claims_in_the_full_record_follow_the_worker_evidence(self):
        verified = m.render_md(self.doc())
        self.assertIn("the archived decks of `20261009-054322-10d3e9f-ideal-bias` ran unchanged", verified)
        self.assertIn("archived snapshot replayed byte-for-byte", verified)
        self.assertIn("and the comparison below is like-for-like", verified)
        # a missing worker closure (client digest kept) and a verified mismatch: neither may read as "ran unchanged"
        for kw, expect in (({"netlist_closure_verified_by": None, "runner_netlist_closure_sha256": []}, "execution identity is unverified for 2 of 2 job(s)"),
                           ({"reported_sha": "0" * 64}, "NOT every job ran the archived bytes")):
            with self.subTest(kw=kw):
                text = m.render_md(self.doc(**kw))
                self.assertNotIn("ran unchanged", text)
                self.assertNotIn("byte-for-byte", text)
                self.assertNotIn("the comparison below is like-for-like", text)
                self.assertIn("Like-for-like is NOT established", text)
                self.assertIn(expect, text)
        # one rate verified, the other mismatching: the mismatch is named, never masked as "unverified"
        doc = self.doc()
        doc["predecessor"]["decks"][0]["runner_ran_archived_deck"] = None
        doc["predecessor"].update(decks_all_ran_as_archived=False, decks_execution_verified=False, decks_execution_unverified=1, decks_ran_other_bytes=False)
        doc["predecessor"]["decks"][1]["runner_ran_archived_deck"] = False
        doc["predecessor"]["decks_ran_other_bytes"] = True
        self.assertIn("NOT every job ran the archived bytes", "\n".join(m.render_predecessor(doc)))

    def test_the_numeric_half_rate_guard_is_compared_with_the_predecessors(self):
        rows = [table_row("tt_-40c", 2.6900, 2.5400), table_row("tt_27c", 2.7000, 2.5500),
                table_row("ss_-40c", 2.7100, 2.5600), table_row("ss_27c", 2.7050, 2.5550)]
        # predecessor graded with 10 mV, this record with 1 mV: reported as a difference, never "held"
        p, new = run_comparison(rows, tol=0.001)
        self.assertIs(p["guard_tolerance"]["held"], False)
        self.assertEqual(p["rate_guard_tolerance_v"], TOL)  # the exceedance reference is the predecessor's own guard
        new["predecessor"] = p
        text = "\n".join(m.render_predecessor(new))
        self.assertIn("the half-rate guard tolerance DIFFERS", text)
        self.assertIn("10 mV", text)
        self.assertNotIn("**Definitions and tolerances**: held", text)
        self.assertIn("Edge-resolution limit", text)  # reported separately from the guard
        # same number: held; predecessor stored none: not claimed as verified
        p, _ = run_comparison(rows)
        self.assertIs(p["guard_tolerance"]["held"], True)
        old = old_record()
        for r in old["table"]:
            r["guard"].pop("tolerance_v")
        p, new = run_comparison(rows, old=old)
        self.assertIsNone(p["guard_tolerance"]["held"])
        new["predecessor"] = p
        self.assertIn("NOT verified", "\n".join(m.render_predecessor(new)))

    def test_a_manifest_with_another_guard_tolerance_is_refused_before_replay(self):
        man = sim_common.load_manifest(m.MANIFEST)
        old = m.load_predecessor(OCTOBER[0])
        self.assertEqual(m.predecessor_guard_tolerances(old), [0.01])
        changed = copy.deepcopy(man)
        changed["grading"]["rate_guard_tolerance_v"] = 0.001
        with self.assertRaises(SystemExit) as ctx:
            m.replay_agrees_with_manifest(old, changed)
        self.assertIn("rate_guard_tolerance_v", str(ctx.exception))

    def test_a_record_without_a_predecessor_renders_without_the_section_or_the_fleet_block(self):
        doc = self.doc()
        doc.pop("predecessor")
        for k in ("fleet_pdk", "fleet_pdk_jobs", "fleet_pdk_reporting", "fleet_matches_pin"):
            doc["pdk"].pop(k)
        text = m.render_md(doc)
        self.assertNotIn("Predecessor comparison", text)
        self.assertNotIn("Netlist source", text)
        self.assertNotIn("Fleet PDK provenance", text)

    def test_beyond_tolerance_and_status_changes_render_verbatim(self):
        new_rows = [table_row("tt_-40c", 2.7350, 2.5400), table_row("tt_27c", 2.7000, 2.5500),
                    table_row("ss_-40c", 2.7100, 2.5600, status="RATE-DEPENDENT (not graded as a quasi-static result)"),
                    table_row("ss_27c", 2.7050, 2.5550)]
        doc = self.doc()
        p, _ = run_comparison(new_rows)
        doc["predecessor"] = p
        doc["table"] = new_rows
        text = m.render_md(doc)
        self.assertIn("`tt_-40c` @ 100 V/s VPOR-up +45.00 mV, hysteresis +45.00 mV -- outside the stated tolerance; a follow-up is required", text)
        self.assertIn("`ss_-40c` OK -> RATE-DEPENDENT (not graded as a quasi-static result)", text)

    # -- review of feb877fb: a delta at the half rate is a delta -----------------------------------------
    @staticmethod
    def with_points(rec, edges):
        """Attach per-(corner, rate) extracts: edges = {(corner, rate): (vpor_up_v, vpor_down_v)}."""
        rec["points"] = [{"id": cid, "rate_v_per_s": rate,
                          "extract": {"up": {"vdd_v": up}, "down": {"vdd_v": dn}, "hysteresis_v": up - dn}}
                         for (cid, rate), (up, dn) in edges.items()]
        return rec

    def test_a_half_rate_delta_beyond_tolerance_is_reported_though_the_primary_rate_table_agrees(self):
        old, new_rows = old_record(), [dict(r) for r in FAITHFUL]
        edges = {(r["id"], 100.0): (r["vup"], r["vdn"]) for r in old["table"]}
        # tt_27c: the predecessor's 50 V/s VPOR-up sat 9 mV below its primary edge, the successor's 9 mV above it
        self.with_points(old, {**edges, ("tt_27c", 50.0): (2.7000 - 0.009, 2.5500)})
        p, new = run_comparison(new_rows, old=old, submitted=None)
        new_edges = {(r["id"], 100.0): (r["vup"], r["vdn"]) for r in new_rows}
        self.with_points(new, {**new_edges, ("tt_27c", 50.0): (2.7005 + 0.009, 2.5500)})
        units = [unit("r100", "ideal-bias_r100.spice", OLD_REQ), unit("r50", "ideal-bias_r50.spice", OLD_REQ)]
        submitted = {u["tag"]: m.replay_request(u["request_dict"], 600.0) for u in units}
        p = m.predecessor_comparison(old, new, units, submitted, [old_report()] * 2, PIN, TOL)
        self.assertEqual([(b["id"], b["rate_v_per_s"]) for b in p["corners_beyond_rate_guard_tolerance"]], [("tt_27c", 50.0)])
        self.assertAlmostEqual(p["corners_beyond_rate_guard_tolerance"][0]["vpor_up"], 0.0185, places=6)
        self.assertEqual(p["max_abs_delta"]["vpor_up"]["rate_v_per_s"], 50.0)

    # -- review of feb877fb: no evidence is not a mismatch --------------------------------------------------
    def test_runner_library_hashes_are_compared_per_job_and_a_missing_one_is_not_an_assertion_of_equality(self):
        for runner, expect in (((LIB, None), "1 of 2 jobs' runner library sha256 equal their client's, 1 lacked a comparable runner/client hash pair"),
                               ((None, None), "0 of 2 jobs' runner library sha256 equal their client's, 2 lacked a comparable runner/client hash pair"),
                               ((LIB, "f" * 64), "1 of 2 jobs' runner library sha256 equal their client's, 1 DIFFER from their client's")):
            with self.subTest(runner=runner):
                doc = RenderTest.doc(RenderTest())
                for q, h in zip(doc["requests"], runner):
                    q["models_lib_sha256_runner"] = h
                doc["predecessor"]["provenance"]["models_lib"] = m.predecessor_comparison(
                    old_record(), doc, [unit("r100", "a", OLD_REQ), unit("r50", "b", OLD_REQ)], {}, [old_report()] * 2, PIN, TOL
                )["provenance"]["models_lib"]
                text = m.render_md(doc)
                self.assertIn(expect, text)
                self.assertNotIn("every job's runner library sha256 equals its client's", text)

    def test_the_fleet_evidence_tail_is_the_honest_negative_without_runner_library_evidence(self):
        doc = self.doc()
        for q in doc["requests"]:
            q["models_lib_sha256_runner"] = None
        doc["requests"][1]["models_lib_comparison"] = {"status": "not_comparable", "reason": "runner_hash_unavailable"}
        doc["requests"][0]["models_lib_comparison"] = {}
        text = m.render_md(doc)
        self.assertIn(sim_common.PIN_COMMIT_LIMIT, text)
        self.assertNotIn(sim_common.PIN_COMMIT_LIMIT_RUNNER_HASH, text)
        self.assertIn("no fleet job reported a runner-side hash of the model library (0 of 2)", text)
        self.assertIn("`not_comparable`", text)

    def test_runner_side_library_evidence_is_rendered_from_the_requests_that_carry_it(self):
        doc = self.doc()
        self.assertTrue(all(q["models_lib_sha256_runner"] for q in doc["requests"]))
        text = m.render_md(doc)
        self.assertIn("2 of 2 fleet jobs reported the runner's own hash of the model library it loaded", text)
        self.assertNotIn("the only model-library hash a klt report carries", text)
        doc["requests"][1]["models_lib_sha256_runner"] = None
        self.assertIn("1 of 2 fleet jobs reported the runner's own hash", m.render_md(doc))

    def test_a_predecessor_without_reports_keeps_its_own_runner_stamps_from_its_requests(self):
        # a record minted since #678 keeps its raw reports in the artifact store (no committed report) but its
        # requests state each executed runner stamp and client library hash: a replay of it must not lose them
        old = old_record()
        old["requests"] = [{"tag": t, "runner_pdk": {"stamp_text": f"open_pdks {COMMIT}"}, "models_lib_sha256_client": LIB}
                           for t in ("r100", "r50")]
        p, _ = run_comparison(FAITHFUL, old=old, old_reports=None)
        self.assertEqual(p["predecessor_fleet"]["fleet_matches_pin"], "match")
        self.assertEqual(p["predecessor_fleet"]["fleet_pdk_reporting"], 2)
        self.assertEqual(p["provenance"]["models_lib"]["predecessor_client_sha256"], [LIB])
        doc = self.doc(old=old, old_reports=None)
        text = m.render_md(doc)
        self.assertIn("derived from the executed runner stamps in `", text)
        self.assertNotIn("committed no per-job klt report", text)
        self.assertNotIn("derived from the per-job reports committed under", text)

    def test_a_differing_or_missing_library_hash_is_stated_not_glossed(self):
        text = m.render_md(self.doc(old_reports=[old_report(lib="a" * 64)] * 2))
        self.assertIn("- **Provenance, model library**: the model library file DIFFERS between the two records' klt reports "
                      f"(predecessor client `{'a' * 64}`; this record's client `{LIB}`).", text)
        text = m.render_md(self.doc(old_reports=None))
        self.assertIn("- **Provenance, model library**: a model-library hash is missing from one side's klt reports "
                      f"(predecessor client none; this record's client `{LIB}`).", text)
        self.assertIn("- **Predecessor's own fleet PDK**: `20261009-054322-10d3e9f-ideal-bias` committed no per-job klt report", text)

    def test_every_committed_october_record_still_renders(self):
        for rid in OCTOBER:
            with self.subTest(rid):
                text = m.render_md(committed(rid))
                self.assertNotIn("Predecessor comparison", text)
                self.assertNotIn("Fleet PDK provenance", text)


# --------------------------------------------------------------------------
# the deterministic record carries the fleet half of its pdk block
# --------------------------------------------------------------------------


def stub_report(sha, runner_stamp, closure=None):
    remote = {"job_id": "klt-sim-dead", "instance_type": "c7i.4xlarge", "lifecycle": "spot", "runner_klt_version": "0.9.0",
              "client_klt_version": "0.9.3", "elapsed_seconds": 1, "state": "done",
              "models_lib_comparison": {"status": "match"}}
    if closure:
        remote |= {"netlist_closure_verified_by": "worker", "runner_netlist_closure": [{"sha256": closure}]}
    if runner_stamp is not None:
        remote["worker_environment"] = {"pdk": {"variant": "sky130A", "stamp_text": runner_stamp}}
    return {"status": "ok", "corner_count": 1, "environment": {"netlist_sha256": sha, "remote": remote},
            "corners": [{"process": "tt", "temperature_c": 27, "supply_v": {"vset": 3.63}, "status": "error",
                         "runtime_s": 1.0, "artifacts": {}, "diagnostics": [], "measurements": []}]}


class DeterministicFleetPdkTest(unittest.TestCase):
    def analyze(self, runner_stamp, reported_sha="a" * 64):
        man = copy.deepcopy(sim_common.load_manifest(m.MANIFEST))
        man["corners"] = {**man["corners"], "process": ["tt"], "temperature_c": [27]}
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            for rate, _ in m.all_rates(man):
                d = run_dir / "ideal-bias" / sim_common.rate_tag(rate)
                d.mkdir(parents=True)
                (d / "netlist.spice").write_text("deck")
                (d / "report.json").write_text(json.dumps(stub_report(reported_sha, runner_stamp)))
            res = m.analyze_variant("ideal-bias", run_dir, man, run_dir / "stage")
        return res

    def test_each_request_carries_its_runners_stamp_the_deck_hash_and_the_library_check(self):
        res = self.analyze(f"open_pdks {COMMIT}", hashlib.sha256(b"deck").hexdigest())
        for q in res["requests"]:
            self.assertEqual(q["runner_pdk"]["stamp_text"], f"open_pdks {COMMIT}")
            self.assertEqual(q["netlist_sha256_submitted"], hashlib.sha256(b"deck").hexdigest())
            self.assertTrue(q["netlist_matches_report"])
            self.assertIsNone(q["netlist_closure_verified_by"])  # the stub returned no worker closure: the client digest is kept apart
            self.assertEqual(q["runner_netlist_closure_sha256"], [])
            self.assertEqual(q["models_lib_comparison"], {"status": "match"})
        fleet = sim_common.fleet_pdk_fields([q.get("runner_pdk") for q in res["requests"]], PIN)
        self.assertEqual((fleet["fleet_matches_pin"], fleet["fleet_pdk_jobs"], fleet["fleet_pdk_reporting"]), ("match", 2, 2))

    def test_the_three_states_come_out_of_the_shared_producer(self):
        off = self.analyze("open_pdks " + "d" * 40)
        self.assertEqual(sim_common.fleet_pdk_fields([q["runner_pdk"] for q in off["requests"]], PIN)["fleet_matches_pin"], "mismatch")
        self.assertTrue(all(not q["netlist_matches_report"] for q in off["requests"]))  # the stub deck hash differs from the report's
        none = self.analyze(None)
        fleet = sim_common.fleet_pdk_fields([q["runner_pdk"] for q in none["requests"]], PIN)
        self.assertEqual((fleet["fleet_matches_pin"], fleet["fleet_pdk"], fleet["fleet_pdk_reporting"]), ("not-reported", "unknown", 0))


# --------------------------------------------------------------------------
# a capacity refusal is a comparison that could not be made, never a held tolerance
# --------------------------------------------------------------------------


class RefusedRateTest(unittest.TestCase):
    """Review of 5dcf9992: with a rate refused the record must not read as fully measured."""

    def build(self, refused_tags):
        """The faithful fixture with per-point extracts at both rates, the given rates left without a report."""
        old, new_rows = old_record(), [dict(r) for r in FAITHFUL]
        rates = (100.0, 50.0)
        RenderTest.with_points(old, {(r["id"], rt): (r["vup"], r["vdn"]) for r in old["table"] for rt in rates})
        new = record("20261220-000000-abcdef12-ideal-bias", new_rows, vup_max_corner="ss_-40c", installed_commit=COMMIT,
                     tools=NEW_TOOLS, fleet={"fleet_pdk": f"open_pdks {COMMIT}", "fleet_pdk_jobs": 2, "fleet_pdk_reporting": 2,
                                             "fleet_matches_pin": "match"})
        tags = {100.0: "r100", 50.0: "r50"}
        RenderTest.with_points(new, {(r["id"], rt): (r["vup"], r["vdn"]) for r in new_rows for rt in rates if tags[rt] not in refused_tags})
        units = [unit("r100", "ideal-bias_r100.spice", OLD_REQ), unit("r50", "ideal-bias_r50.spice", OLD_REQ)]
        new["requests"] = []
        for u in units:
            if u["tag"] in refused_tags:  # what analyze_variant keeps of a refusal: the staged deck's local digest and the reason
                new["requests"].append({"rate_v_per_s": u["rate_v_per_s"], "tag": u["tag"], "outcome": "NOT SUBMITTED / no report",
                                        "netlist_sha256_submitted": u["deck_sha256"]})
            else:
                new["requests"].append(new_request(u["tag"], u["deck_sha256"]))
        submitted = {u["tag"]: m.replay_request(u["request_dict"], 600.0) for u in units}
        return m.predecessor_comparison(old, new, units, submitted, [old_report()] * 2, PIN, TOL), new

    def text(self, refused):
        p, new = self.build(refused)
        doc = RenderTest().doc()
        doc["predecessor"] = p
        for q in doc["requests"]:
            if q["tag"] in refused:
                for k in ("runner_pdk", "job_id"):
                    q.pop(k, None)
        return p, m.render_md(doc)

    def test_a_fully_measured_replay_counts_every_point_and_keeps_the_plain_conclusion(self):
        p, text = self.text(set())
        self.assertEqual((p["comparison_coverage"]["compared"], p["comparison_coverage"]["expected"]), (8, 8))
        self.assertIn("**none** -- no (corner, rate) point's old-to-new delta", text)
        self.assertIn("- **Comparison coverage**: 8 of 8 (corner, rate) points", text)

    def test_one_refused_rate_scopes_the_tolerance_conclusion_to_the_points_measured(self):
        p, text = self.text({"r50"})
        self.assertEqual((p["comparison_coverage"]["compared"], p["comparison_coverage"]["expected"]), (4, 8))
        self.assertEqual({(x["id"], x["rate_v_per_s"]) for x in p["comparison_coverage"]["not_compared"]},
                         {(r["id"], 50.0) for r in old_record()["table"]})
        self.assertIn("**none among the points compared** (4 of 8)", text)
        self.assertIn("the tolerance is NOT assessed for the rest", text)
        self.assertNotIn("**none** -- no (corner, rate) point's old-to-new delta", text)
        # the refused job's staged deck is local evidence: equal bytes read "yes", the job itself reads "not executed"
        row = next(l for l in text.splitlines() if l.startswith("| 50 |") and "ideal-bias_r50.spice" in l)
        self.assertIn("| yes | not executed (no report) |", row)
        self.assertIn("1 of 2 job(s) did NOT EXECUTE", text)
        self.assertNotIn("unverified (no worker closure)", text)

    def test_both_rates_refused_is_not_assessed_not_a_held_tolerance(self):
        p, text = self.text({"r100", "r50"})
        self.assertEqual((p["comparison_coverage"]["compared"], p["comparison_coverage"]["expected"]), (0, 8))
        self.assertIn("**NOT ASSESSED**", text)
        self.assertIn("(0 of 8 compared)", text)
        self.assertNotIn("**none**", text)
        self.assertIn("2 of 2 job(s) did NOT EXECUTE", text)
        self.assertNotIn("EXECUTION IDENTITY UNVERIFIED", text)
        self.assertEqual(p["decks_not_executed"], 2)
        self.assertEqual(p["decks_execution_unverified"], 0)

    def test_a_deck_with_no_staged_file_is_unknown_not_a_mismatch(self):
        p, new = self.build({"r50"})
        new["requests"][1].pop("netlist_sha256_submitted")
        units = [unit("r100", "ideal-bias_r100.spice", OLD_REQ), unit("r50", "ideal-bias_r50.spice", OLD_REQ)]
        p = m.predecessor_comparison(old_record(), new, units, {u["tag"]: m.replay_request(u["request_dict"], 600.0) for u in units},
                                     [old_report()] * 2, PIN, TOL)
        doc = RenderTest().doc()
        doc["predecessor"] = p
        row = next(l for l in m.render_md(doc).splitlines() if l.startswith("| 50 |") and "ideal-bias_r50.spice" in l)
        self.assertIn("| unknown (no staged deck) | not executed (no report) |", row)

    def test_analyze_variant_keeps_the_staged_deck_digest_of_a_refused_job(self):
        man = copy.deepcopy(sim_common.load_manifest(m.MANIFEST))
        man["corners"] = {**man["corners"], "process": ["tt"], "temperature_c": [27]}
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            for rate, _ in m.all_rates(man):
                d = run_dir / "ideal-bias" / sim_common.rate_tag(rate)
                d.mkdir(parents=True)
                (d / "netlist.spice").write_text("deck")  # staged, never reported
            res = m.analyze_variant("ideal-bias", run_dir, man, run_dir / "stage")
        for q in res["requests"]:
            self.assertEqual(q["netlist_sha256_submitted"], hashlib.sha256(b"deck").hexdigest())
            self.assertNotIn("runner_pdk", q)  # not executed: it is not a job the fleet-PDK counts include


class JudgeReview703Test(unittest.TestCase):
    """Review of bfa76a44: per-metric coverage, unreadable != not executed, staged-digest statement."""

    RATES = (100.0, 50.0)

    @staticmethod
    def seg(vdd, result="edge"):
        return {"result": result, "vdd_v": vdd}

    def build(self, new_extract, *, requests=None):
        """Predecessor: valid edges everywhere.  Successor: `new_extract(cid, rate, r)` gives each point's extract."""
        old, new_rows = old_record(), [dict(r) for r in FAITHFUL]
        RenderTest.with_points(old, {(r["id"], rt): (r["vup"], r["vdn"]) for r in old["table"] for rt in self.RATES})
        for pt in old["points"]:
            pt["extract"]["up"]["result"] = pt["extract"]["down"]["result"] = "edge"
        new = record("20261220-000000-abcdef12-ideal-bias", new_rows, vup_max_corner="ss_-40c", installed_commit=COMMIT,
                     tools=NEW_TOOLS, fleet={"fleet_pdk": f"open_pdks {COMMIT}", "fleet_pdk_jobs": 2, "fleet_pdk_reporting": 2,
                                             "fleet_matches_pin": "match"})
        new["points"] = [{"id": r["id"], "rate_v_per_s": rt, "extract": new_extract(r["id"], rt, r)} for r in new_rows for rt in self.RATES]
        units = [unit("r100", "ideal-bias_r100.spice", OLD_REQ), unit("r50", "ideal-bias_r50.spice", OLD_REQ)]
        new["requests"] = requests(units) if requests else [new_request(u["tag"], u["deck_sha256"]) for u in units]
        submitted = {u["tag"]: m.replay_request(u["request_dict"], 600.0) for u in units}
        p = m.predecessor_comparison(old, new, units, submitted, [old_report()] * 2, PIN, TOL)
        doc = RenderTest().doc()
        doc["predecessor"] = p
        return p, m.render_md(doc)

    def test_a_valid_vpor_up_exceedance_is_reported_when_vpor_down_is_missing_everywhere(self):
        def ex(cid, rt, r):  # +60 mV on VPOR-up, no falling transition at all
            return {"up": self.seg(r["vup"] + 0.060), "down": {"result": "no_transition", "vdd_v": None}, "hysteresis_v": None}
        p, text = self.build(ex)
        self.assertEqual(p["comparison_coverage"]["compared"], 0)
        self.assertEqual(p["comparison_coverage"]["per_metric_compared"], {"vpor_up": 8, "vpor_down": 0, "hysteresis": 0})
        self.assertEqual(len(p["corners_beyond_rate_guard_tolerance"]), 8)
        self.assertNotIn("no delta exists", text)
        self.assertNotIn("NOT ASSESSED", text)
        self.assertIn("a follow-up is required", text)
        self.assertIn("VPOR-up 8 of 8", text)

    def test_unresolved_edges_do_not_reach_the_maxima_or_the_follow_up_list(self):
        def ex(cid, rt, r):
            if (cid, rt) == ("tt_27c", 50.0):  # provisional, bracket too wide: not a measurement
                return {"up": self.seg(r["vup"] + 0.033, "unresolved"), "down": self.seg(r["vdn"] - 0.096, "unresolved"), "hysteresis_v": 0.2}
            return {"up": self.seg(r["vup"]), "down": self.seg(r["vdn"]), "hysteresis_v": r["vup"] - r["vdn"]}
        p, text = self.build(ex)
        self.assertEqual(p["corners_beyond_rate_guard_tolerance"], [])
        self.assertEqual(p["comparison_coverage"]["compared"], 7)
        self.assertIsNone(next(x for x in p["rate_points"] if (x["id"], x["rate_v_per_s"]) == ("tt_27c", 50.0))["vpor_up_delta_v"])
        self.assertLess(p["max_abs_delta"]["vpor_up"]["max_abs_delta_v"], 0.010)
        self.assertNotIn("a follow-up is required", text)

    def reqs(self, outcome):
        return lambda units: [{"rate_v_per_s": u["rate_v_per_s"], "tag": u["tag"], "outcome": outcome,
                               "netlist_sha256_submitted": u["deck_sha256"]} for u in units]

    @staticmethod
    def clean(cid, rt, r):
        return {"up": {"result": "edge", "vdd_v": r["vup"]}, "down": {"result": "edge", "vdd_v": r["vdn"]}, "hysteresis_v": r["vup"] - r["vdn"]}

    def test_an_unreadable_report_is_unavailable_not_did_not_execute(self):
        p, text = self.build(self.clean, requests=self.reqs("NO JSON (klt failed before a report existed): "))
        self.assertEqual((p["decks_not_executed"], p["decks_result_unavailable"]), (0, 2))
        self.assertNotIn("did NOT EXECUTE", text)
        self.assertNotIn("not executed (no report)", text)
        self.assertIn("not established", text)

    def test_a_confirmed_capacity_refusal_still_reads_did_not_execute(self):
        for outcome in ("NOT SUBMITTED / no report", "batch_no_capacity"):
            p, text = self.build(self.clean, requests=self.reqs(outcome))
            self.assertEqual((p["decks_not_executed"], p["decks_result_unavailable"]), (2, 0))
            self.assertIn("2 of 2 job(s) did NOT EXECUTE", text)

    def test_the_client_side_statement_follows_the_staged_digest(self):
        def reqs(units):
            out = [new_request(u["tag"], u["deck_sha256"], netlist_closure_verified_by="client") for u in units]
            out[0]["netlist_sha256_submitted"] = "f" * 64  # r100 staged different bytes
            return out
        p, text = self.build(self.clean, requests=reqs)
        self.assertIn("DIFFER from the archived deck for 1 (100 V/s)", text)
        self.assertIn("equal the archived deck (client-side) for 1", text)
        row = next(l for l in text.splitlines() if l.startswith("| 100 |") and "ideal-bias_r100.spice" in l)
        self.assertIn("| NO |", row)


class JudgeReview703Round2Test(JudgeReview703Test):
    """Review of 746493c5: a failed submission keeps its cause; partial coverage is reported per metric."""

    test_a_valid_vpor_up_exceedance_is_reported_when_vpor_down_is_missing_everywhere = None
    test_unresolved_edges_do_not_reach_the_maxima_or_the_follow_up_list = None
    test_an_unreadable_report_is_unavailable_not_did_not_execute = None
    test_a_confirmed_capacity_refusal_still_reads_did_not_execute = None
    test_the_client_side_statement_follows_the_staged_digest = None

    def submit_and_read(self, tmp: Path, tag: str, *, stdout=None, timeout=False):
        """One request through `submit_prepared` (klt mocked), `load_request_report` and `request_failure`, as analyze does."""
        import subprocess
        from unittest import mock
        d = tmp / "variant" / tag
        effect = (subprocess.TimeoutExpired("klt", 1, stderr=b"submitted, waiting") if timeout
                  else subprocess.CompletedProcess([], 1, stdout=stdout, stderr=""))
        run = mock.Mock(side_effect=into_receipt(effect))
        with mock.patch.object(m.sim_common.subprocess, "run", run), mock.patch.object(m.sim_common, "say"):
            m.sim_common.submit_prepared(d, "* deck\n", {"netlist": "netlist.spice"}, tag, tag, return_client_timeout=True)
        rep, why = m.sim_common.load_request_report(d, tmp, tmp)
        self.assertIsNone(rep)
        return {"tag": tag, **m.sim_common.request_failure(d, why)}

    def test_a_structured_capacity_refusal_survives_the_message_and_reads_did_not_execute(self):
        with tempfile.TemporaryDirectory() as t:
            q = self.submit_and_read(Path(t), "r100", stdout=json.dumps({"error": {"code": "batch_no_capacity", "message": "fleet is full"}}))
            self.assertEqual(q["error_code"], "batch_no_capacity")
            self.assertNotIn("batch_no_capacity", q["outcome"])  # the message alone does not carry it
            self.assertTrue(m.confirmed_not_executed(q))
            self.assertEqual(q["submission"], {"outcome": "returned", "exit": 1})
            p, text = self.build(self.clean, requests=lambda units: [
                {**q, "rate_v_per_s": u["rate_v_per_s"], "tag": u["tag"], "netlist_sha256_submitted": u["deck_sha256"]} for u in units])
        self.assertEqual((p["decks_not_executed"], p["decks_result_unavailable"]), (2, 0))
        self.assertEqual({d["error_code"] for d in p["decks"]}, {"batch_no_capacity"})
        self.assertIn("2 of 2 job(s) did NOT EXECUTE", text)

    def test_other_klt_errors_stay_unestablished(self):
        with tempfile.TemporaryDirectory() as t:
            q = self.submit_and_read(Path(t), "r100", stdout=json.dumps({"error": {"code": "batch_submit_failed", "message": "boom"}}))
        self.assertEqual(q["error_code"], "batch_submit_failed")
        self.assertFalse(m.confirmed_not_executed(q))

    def test_a_client_timeout_is_unknown_not_not_executed(self):
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            q = self.submit_and_read(tmp, "r50", timeout=True)
            self.assertEqual(q["submission"]["outcome"], "client_timeout")
            self.assertEqual((tmp / "variant" / "r50" / "klt.stderr").read_text(), "submitted, waiting")
        self.assertTrue(q["outcome"].startswith("CLIENT TIMEOUT"))
        self.assertFalse(m.confirmed_not_executed(q))
        p, text = self.build(self.clean, requests=lambda units: [
            {**q, "rate_v_per_s": u["rate_v_per_s"], "tag": u["tag"], "netlist_sha256_submitted": u["deck_sha256"]} for u in units])
        self.assertEqual((p["decks_not_executed"], p["decks_result_unavailable"]), (0, 2))
        self.assertEqual(p["decks"][0]["submission"]["outcome"], "client_timeout")
        self.assertNotIn("did NOT EXECUTE", text)
        self.assertNotIn("not executed (no report)", text)
        self.assertIn("CLIENT TIMEOUT", text)
        self.assertIn("not established", text)

    def test_a_retry_archives_the_earlier_submission_record(self):
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            self.submit_and_read(tmp, "r50", timeout=True)
            q = self.submit_and_read(tmp, "r50", stdout=json.dumps({"error": {"code": "batch_no_capacity", "message": "x"}}))
            self.assertTrue((tmp / "variant" / "r50" / "attempt1" / "submission.json").is_file())
        self.assertEqual(q["submission"]["outcome"], "returned")

    def test_partial_coverage_with_every_delta_in_tolerance_is_reported_per_metric(self):
        def ex(cid, rt, r):  # VPOR-up identical to the predecessor, no falling transition at all
            return {"up": self.seg(r["vup"]), "down": {"result": "no_transition", "vdd_v": None}, "hysteresis_v": None}
        p, text = self.build(ex)
        self.assertEqual(p["comparison_coverage"]["compared"], 0)
        self.assertEqual(p["corners_beyond_rate_guard_tolerance"], [])
        cov_line = next(l for l in text.splitlines() if l.startswith("- **Comparison coverage**"))
        tol_line = next(l for l in text.splitlines() if l.startswith("- **Against the campaign's stated tolerance**"))
        self.assertIn("VPOR-up 8 of 8, VPOR-down 0 of 8, hysteresis 0 of 8", cov_line)
        self.assertIn("VPOR-up at 8 of 8", tol_line)
        self.assertIn("VPOR-down, hysteresis were unavailable at every point", tol_line)
        self.assertNotIn("Only 0 of", text)
        self.assertNotIn("could not be compared.\n", tol_line)


class JudgeReview703Round3Test(unittest.TestCase):
    """Review of 3cd8f30b: an unresolved submit is unknown, a timeout survives a retry, the shared helper keeps its contract."""

    CAPACITY = json.dumps({"error": {"code": "batch_no_capacity", "message": "fleet is full"}})

    def submit(self, d, *, effect=None, stdout=None, **kw):
        import subprocess
        from unittest import mock
        answer = effect if effect is not None else subprocess.CompletedProcess([], 0 if stdout is None else 1, stdout=stdout or "", stderr="")
        run = mock.Mock(side_effect=into_receipt(answer))
        with mock.patch.object(m.sim_common.subprocess, "run", run), mock.patch.object(m.sim_common, "say"):
            return m.sim_common.submit_prepared(d, "* deck\n", {"netlist": "netlist.spice"}, "t", "t", **kw)

    def read(self, d, tmp):
        rep, why = m.sim_common.load_request_report(d, tmp, tmp)
        self.assertIsNone(rep)
        return {"tag": d.name, **m.sim_common.request_failure(d, why)}

    def test_a_submit_in_flight_reads_unknown_not_not_submitted(self):
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            d = tmp / "v" / "r100"
            seen = {}

            def during(*a, **k):  # the call is held open: analysis runs now
                seen["q"] = self.read(d, tmp)
                import subprocess
                return subprocess.CompletedProcess([], 0, stdout=json.dumps({"corners": []}), stderr="")

            self.submit(d, effect=during)
        q = seen["q"]
        self.assertEqual(q["submission"], {"outcome": "submitting"})
        self.assertTrue(q["outcome"].startswith(m.sim_common.SUBMIT_UNRESOLVED))
        self.assertFalse(q["outcome"].startswith(m.sim_common.NOT_SUBMITTED))
        self.assertFalse(m.confirmed_not_executed(q))

    def test_an_interrupted_submit_reads_unknown(self):
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            d = tmp / "v" / "r100"
            with self.assertRaises(KeyboardInterrupt):
                self.submit(d, effect=KeyboardInterrupt())
            q = self.read(d, tmp)
        self.assertTrue(q["outcome"].startswith(m.sim_common.SUBMIT_UNRESOLVED))
        self.assertFalse(m.confirmed_not_executed(q))

    def test_a_request_never_attempted_is_still_not_submitted(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "v" / "r100"
            d.mkdir(parents=True)
            q = self.read(d, Path(t))
        self.assertTrue(m.confirmed_not_executed(q))

    def test_a_timeout_survives_a_successful_retry_in_the_history(self):
        import subprocess
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            d = tmp / "v" / "r100"
            self.submit(d, effect=subprocess.TimeoutExpired("klt", 1, stderr=b"submitted, waiting"), return_client_timeout=True)
            self.submit(d, stdout=None)
            attempts = m.sim_common.attempt_messages(d, tmp, tmp)
            refused = m.sim_common.refused_attempt_count(d)
        self.assertEqual(len(attempts), 1)
        self.assertTrue(attempts[0].startswith(m.sim_common.CLIENT_TIMEOUT), attempts)
        self.assertEqual(refused, 0)
        self.assertEqual(m.earlier_attempts_cell({"failed_earlier_attempts": attempts, "refused_earlier_attempts": refused}), "0 / 1")

    def test_only_a_structured_capacity_refusal_counts_as_refused(self):
        import subprocess
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            d = tmp / "v" / "r100"
            self.submit(d, effect=subprocess.TimeoutExpired("klt", 1), return_client_timeout=True)
            self.submit(d, stdout=self.CAPACITY)
            self.submit(d, stdout=json.dumps({"error": {"code": "batch_submit_failed", "message": "boom"}}))
            self.submit(d, stdout=None)
            attempts = m.sim_common.attempt_messages(d, tmp, tmp)
            refused = m.sim_common.refused_attempt_count(d)
        self.assertEqual((len(attempts), refused), (3, 1))
        self.assertEqual(m.earlier_attempts_cell({"failed_earlier_attempts": attempts, "refused_earlier_attempts": refused}), "1 / 2")

    def test_the_shared_helper_reraises_a_timeout_after_persisting_the_receipt(self):
        import subprocess
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "batch"
            with self.assertRaises(subprocess.TimeoutExpired):
                self.submit(d, effect=subprocess.TimeoutExpired("klt", 1, stderr=b"submitted, waiting"))
            sub = json.loads((d / "submission.json").read_text())
            self.assertEqual(sub["outcome"], "client_timeout")
            self.assertEqual((d / "klt.stderr").read_text(), "submitted, waiting")
            self.assertFalse((d / "report.json").exists())

    def test_an_overlapping_submit_of_the_same_request_is_refused_and_loses_nothing(self):
        import subprocess
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            d = tmp / "v" / "r100"
            seen = {}

            def during(*a, **k):  # the first call is held open: a retry of the same run ID arrives now
                with self.assertRaises(m.sim_common.SubmitInFlight):
                    self.submit(d)
                seen["receipt"] = json.loads((d / "submission.json").read_text())
                return subprocess.CompletedProcess([], 0, stdout=json.dumps({"corners": [{}]}), stderr="")

            self.submit(d, effect=during)
            self.assertEqual(seen["receipt"], {"outcome": "submitting"})  # the intruder archived nothing
            self.assertFalse(list(d.glob("attempt*")))
            self.assertEqual(json.loads((d / "report.json").read_text()), {"corners": [{}]})
            self.submit(d, stdout=self.CAPACITY)  # the lock died with its holder: a later retry is the normal path
            self.assertEqual(len(list(d.glob("attempt*"))), 1)

    def test_an_interrupted_result_publication_reads_unknown_not_not_submitted(self):
        import subprocess
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            d = tmp / "v" / "r100"
            real = m.sim_common._write_atomic

            def die_on_report(path, text):
                if path.name == "report.json":
                    raise KeyboardInterrupt
                real(path, text)

            ok = subprocess.CompletedProcess([], 0, stdout=json.dumps({"corners": [{}]}), stderr="")
            with mock.patch.object(m.sim_common, "_write_atomic", die_on_report), self.assertRaises(KeyboardInterrupt):
                self.submit(d, effect=lambda *a, **k: ok)
            q = self.read(d, tmp)
            self.assertEqual(q["submission"]["outcome"], "submitting")  # never `returned` ahead of its result
            self.assertFalse(m.confirmed_not_executed(q))
            self.assertTrue(q["outcome"].startswith(m.sim_common.SUBMIT_UNRESOLVED))
            # a `returned` receipt whose result is missing (older writer) is unknown too, unless klt printed the refusal
            (d / "submission.json").write_text(json.dumps({"outcome": "returned", "exit": 0}))
            q = self.read(d, tmp)
            self.assertFalse(m.confirmed_not_executed(q))
            self.assertTrue(q["outcome"].startswith(m.sim_common.SUBMIT_UNRESOLVED))
            (d / "klt.stderr").write_text(self.CAPACITY)
            self.assertTrue(m.confirmed_not_executed(self.read(d, tmp)))

    def test_a_submit_only_receipt_is_saved_before_the_launch_is_marked_returned(self):
        import subprocess
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "batch"
            seen = {}
            real = m.sim_common._write_atomic

            def spy(path, text):
                seen.setdefault("order", []).append(path.name)
                real(path, text)

            from unittest import mock
            ok = subprocess.CompletedProcess([], 0, stdout=json.dumps({"job_id": "klt-sim-1"}), stderr="")
            with mock.patch.object(m.sim_common, "_write_atomic", spy):
                res = self.submit(d, effect=lambda *a, **k: ok, submit_only=True)
            self.assertEqual(res["job_id"], "klt-sim-1")
            self.assertLess(seen["order"].index("job.json"), seen["order"].index("submission.json"))

    def test_a_failed_timeout_receipt_write_leaves_the_submission_unknown(self):
        import subprocess
        from unittest import mock
        with tempfile.TemporaryDirectory() as t:
            tmp = Path(t)
            d = tmp / "v" / "r100"
            real = m.sim_common._write_atomic

            def fail_on_receipt(path, text):
                if path.name == "submission.json":
                    raise OSError("disk full")
                real(path, text)

            with mock.patch.object(m.sim_common, "_write_atomic", fail_on_receipt), self.assertRaises(OSError):
                self.submit(d, effect=subprocess.TimeoutExpired("klt", 1, stderr=b"waiting"))
            self.assertEqual(json.loads((d / "submission.json").read_text()), {"outcome": "submitting"})
            q = self.read(d, tmp)
            self.assertFalse(m.confirmed_not_executed(q))

    def test_two_commands_on_one_run_id_never_submit_a_queued_rate_twice(self):
        man = sim_common.load_manifest(m.MANIFEST)
        args = argparse.Namespace(replay_record=OCTOBER[0], retry_failed=False, run_id="r", axis="main", variant=None,
                                  mc_process=None, mc_seed=None, allow_dirty=True, wait_for_capacity=600, jobs=1)
        calls = []
        with tempfile.TemporaryDirectory() as td, mock.patch.object(m, "BUILD", Path(td)):
            def first_in_flight(fn, work, jobs):
                calls.append(list(work))
                retry = argparse.Namespace(**{**vars(args), "retry_failed": True, "replay_record": None})
                with self.assertRaises(SystemExit) as ctx:  # the overlapping retry is refused before it selects any work
                    m.cmd_run(retry)
                self.assertIn("already being submitted", str(ctx.exception))
                return []
            with mock.patch.object(m.evidence_store, "preflight_or_exit"), mock.patch.object(m.sim_common, "load_manifest", return_value=man), \
                    mock.patch.object(m.cr, "resolve_pdk", return_value={}), mock.patch.object(m.cr, "load_pin", return_value={}), \
                    mock.patch.object(m.cr, "git_state", return_value={"sha": "abc", "dirty": False}), \
                    mock.patch.object(m.sim_common, "refuse_unsubmittable"), mock.patch.object(m.sim_common, "fan_out", side_effect=first_in_flight), \
                    mock.patch.object(m.sim_common, "klt_version", return_value="0.0.0-test"):
                m.cmd_run(args)
                self.assertEqual(len(calls), 1)  # one fan-out, so each rate is submitted once
                calls_before = len(calls)
                with mock.patch.object(m.sim_common, "fan_out", side_effect=lambda fn, work, jobs: calls.append(list(work)) or []):
                    m.cmd_run(argparse.Namespace(**{**vars(args), "retry_failed": True, "replay_record": None}))  # the lock died with its holder
                self.assertEqual(len(calls), calls_before + 1)

    def _run_env(self, td, man, fan_out):
        from contextlib import ExitStack
        st = ExitStack()
        for ctx in (mock.patch.object(m, "BUILD", Path(td)), mock.patch.object(m.evidence_store, "preflight_or_exit"),
                    mock.patch.object(m.sim_common, "load_manifest", return_value=man), mock.patch.object(m.cr, "resolve_pdk", return_value={}),
                    mock.patch.object(m.cr, "load_pin", return_value={}),
                    mock.patch.object(m.cr, "git_state", return_value={"sha": "abc", "dirty": False}),
                    mock.patch.object(m.sim_common, "refuse_unsubmittable"), mock.patch.object(m.sim_common, "fan_out", side_effect=fan_out),
                    mock.patch.object(m.sim_common, "klt_version", return_value="0.0.0-test")):
            st.enter_context(ctx)
        return st

    def test_the_predecessor_is_resolved_under_the_run_lock(self):
        man = sim_common.load_manifest(m.MANIFEST)
        args = argparse.Namespace(replay_record=OCTOBER[0], retry_failed=True, run_id="r", axis="main", variant=None,
                                  mc_process=None, mc_seed=None, allow_dirty=True, wait_for_capacity=600, jobs=1)
        real = m.replay_of_run
        held = []

        def spy(a, mn):
            with self.assertRaises(m.sim_common.SubmitInFlight):  # the run is already locked by this very command
                with m.sim_common.run_lock(Path(td) / "r"):
                    pass
            held.append(True)
            return real(a, mn)
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "r" / "ideal-bias" / "r100").mkdir(parents=True)  # submitted work, no run.json: reaches predecessor resolution
            with self._run_env(td, man, lambda fn, work, jobs: []), mock.patch.object(m, "replay_of_run", side_effect=spy), \
                    self.assertRaises(SystemExit):  # no run.json: a retry has no original run
                m.cmd_run(args)
        self.assertEqual(held, [True])

    def test_an_interrupted_final_metadata_write_keeps_the_predecessor_binding(self):
        man = sim_common.load_manifest(m.MANIFEST)
        args = argparse.Namespace(replay_record=OCTOBER[0], retry_failed=False, run_id="r", axis="main", variant=None,
                                  mc_process=None, mc_seed=None, allow_dirty=True, wait_for_capacity=600, jobs=1)
        real = m.sim_common._write_atomic
        writes = []

        def die_on_final(path, text):
            writes.append(path.name)
            if len(writes) == 2:  # the binding was write 1; this is the final run.json update
                raise OSError("disk full")
            real(path, text)
        with tempfile.TemporaryDirectory() as td:
            with self._run_env(td, man, lambda fn, work, jobs: []), mock.patch.object(m.sim_common, "_write_atomic", die_on_final), \
                    self.assertRaises(OSError):
                m.cmd_run(args)
            self.assertEqual(json.loads((Path(td) / "r" / "run.json").read_text())["replay_of"], OCTOBER[0])
            retry = argparse.Namespace(**{**vars(args), "retry_failed": True, "replay_record": None})
            with mock.patch.object(m, "BUILD", Path(td)):
                old, _units = m.replay_of_run(retry, man)
            self.assertEqual(old["record_id"], OCTOBER[0])

    def test_a_stderr_only_refusal_stages_its_stderr_and_receipt_not_an_empty_report(self):
        with tempfile.TemporaryDirectory() as t:
            run_dir = Path(t) / "run"
            d = run_dir / "v" / "r100"
            d.mkdir(parents=True)
            (d / "report.json").write_text("")  # what the submitter writes for klt's empty stdout
            err = json.dumps({"error": {"code": "batch_no_capacity"}})
            (d / "klt.stderr").write_text(err)
            (d / "submission.json").write_text(json.dumps({"outcome": "returned", "exit": 1}))
            dest = Path(t) / "stage" / "r100"
            m.stage_rate_evidence(d, dest, run_dir)
            self.assertEqual(sorted(p.name for p in dest.iterdir()), ["klt.stderr", "submission.json"])
            self.assertIn("batch_no_capacity", (dest / "klt.stderr").read_text())
            self.assertEqual(json.loads((dest / "submission.json").read_text())["exit"], 1)

    def test_a_retry_with_no_original_run_is_refused_before_any_submit_and_leaves_no_directory(self):
        man = sim_common.load_manifest(m.MANIFEST)
        args = argparse.Namespace(replay_record=OCTOBER[0], retry_failed=True, run_id="fresh", axis="main", variant=None,
                                  mc_process=None, mc_seed=None, allow_dirty=True, wait_for_capacity=600, jobs=1)
        with tempfile.TemporaryDirectory() as td:
            submitted = []
            with self._run_env(td, man, lambda fn, work, jobs: submitted.append(work) or []):
                for rr in (OCTOBER[0], None):  # an explicit replay retry, and an unbound one that would run live decks
                    with self.subTest(replay_record=rr), self.assertRaises(SystemExit):
                        m.cmd_run(argparse.Namespace(**{**vars(args), "replay_record": rr}))
                    self.assertEqual(submitted, [])
                    self.assertFalse((Path(td) / "fresh").exists())
                m.cmd_run(argparse.Namespace(**{**vars(args), "retry_failed": False}))  # the corrected command now works
                self.assertEqual(len(submitted), 1)

    def test_a_refusal_then_success_stages_the_earlier_attempts_beside_the_final_report(self):
        with tempfile.TemporaryDirectory() as t:
            run_dir = Path(t) / "run"
            d = run_dir / "v" / "r100"
            ad = d / "attempt1"
            ad.mkdir(parents=True)
            (ad / "klt.stderr").write_text(json.dumps({"error": {"code": "batch_no_capacity"}}))
            (ad / "submission.json").write_text(json.dumps({"outcome": "returned", "exit": 1}))
            (ad / "report.json").write_text("")  # klt's empty stdout: nothing worth staging
            (d / "report.json").write_text("{}")
            self.assertEqual(m.sim_common.refused_attempt_count(d), 1)
            dest = Path(t) / "stage" / "r100"
            m.stage_rate_evidence(d, dest, run_dir)
            self.assertEqual(sorted(p.name for p in dest.iterdir()), ["attempt1", "klt-report.json"])
            self.assertEqual(sorted(p.name for p in (dest / "attempt1").iterdir()), ["klt.stderr", "submission.json"])
            self.assertIn("batch_no_capacity", (dest / "attempt1" / "klt.stderr").read_text())

    def test_a_refused_retry_never_removes_the_run_directory_an_original_command_is_creating(self):
        man = sim_common.load_manifest(m.MANIFEST)
        args = argparse.Namespace(replay_record=OCTOBER[0], retry_failed=False, run_id="r", axis="main", variant=None,
                                  mc_process=None, mc_seed=None, allow_dirty=True, wait_for_capacity=600, jobs=1)
        retry = argparse.Namespace(**{**vars(args), "retry_failed": True, "replay_record": None})
        with tempfile.TemporaryDirectory() as td:
            calls = []
            with self._run_env(td, man, lambda fn, work, jobs: calls.append(list(work)) or []):
                run_dir = Path(td) / "r"
                run_dir.mkdir()  # the original has created the directory but not yet bound run.json
                with m.sim_common.run_lock(run_dir):  # ... and holds the lock
                    with self.assertRaises(SystemExit):
                        m.cmd_run(retry)
                    self.assertTrue(run_dir.is_dir())  # the refused retry cleaned nothing up
                    self.assertTrue((run_dir / m.sim_common.RUN_LOCK_NAME).exists())
                self.assertEqual(calls, [])
            # the original then proceeds against its still-present directory
            with self._run_env(td, man, lambda fn, work, jobs: calls.append(list(work)) or []):
                shutil.rmtree(run_dir)
                m.cmd_run(args)
                self.assertEqual(len(calls), 1)

    def test_a_request_with_no_report_stages_its_receipt_and_stderr(self):
        with tempfile.TemporaryDirectory() as t:
            run_dir = Path(t) / "run"
            d = run_dir / "v" / "r100"
            d.mkdir(parents=True)
            (d / "submission.json").write_text(json.dumps({"outcome": "client_timeout"}))
            (d / "klt.stderr").write_text("waiting")
            dest = Path(t) / "stage" / "r100"
            m.stage_rate_evidence(d, dest, run_dir)
            self.assertEqual(sorted(p.name for p in dest.iterdir()), ["klt.stderr", "submission.json"])
            (d / "report.json").write_text(json.dumps({"corners": [{"status": "ok"}]}))
            dest2 = Path(t) / "stage" / "r200"
            m.stage_rate_evidence(d, dest2, run_dir)
            self.assertEqual([p.name for p in dest2.iterdir()], ["klt-report.json"])
            m.stage_rate_evidence(run_dir / "none", Path(t) / "stage" / "r300", run_dir)  # nothing to stage: no directory
            self.assertFalse((Path(t) / "stage" / "r300").exists())

    def test_every_committed_replay_twin_rerenders_its_markdown_and_keeps_its_refusals(self):
        recs = sorted((Path(m.__file__).parent / "records").glob("*.json"))
        replays = [(f, json.loads(f.read_text())) for f in recs]
        replays = [(f, r) for f, r in replays if r.get("predecessor")]
        # the six successors #678 requires must be present; a later campaign may append more, and each is checked too
        required = {("ideal-bias", "main"), ("ideal-bias", "passive-skew"), ("ideal-bias-postlayout", "main"),
                    ("real-bias-core", "main"), ("real-bias-core", "passive-skew"), ("real-bias-core-postlayout", "main")}
        self.assertGreaterEqual(len(replays), 6)
        self.assertEqual(required - {(r["variant"]["name"], r["matrix"].get("axis")) for _, r in replays}, set())
        for f, r in replays:
            with self.subTest(record=f.name):
                for q in r["requests"]:
                    if q.get("failed_earlier_attempts"):
                        self.assertIn("refused_earlier_attempts", q)
                        self.assertLessEqual(q["refused_earlier_attempts"], len(q["failed_earlier_attempts"]))
                self.assertEqual(m.render_md(r), f.with_suffix(".md").read_text())


class JudgeReview703Round4Test(unittest.TestCase):
    """Review of 9df99d20: the writer's own output re-renders, a retry keeps the earlier submit commits, an all-failed MC run stages evidence."""

    def test_the_markdown_is_rendered_from_the_serialized_record(self):
        doc = RenderTest().doc()
        doc["definitions"] = {"hysteresis": "h", "binding corner": "b", "edge": "e"}  # not in sorted order, as the writer builds it
        in_memory = m.render_md(doc)
        record_json, markdown = m.serialize_record(doc)
        self.assertNotEqual(in_memory, markdown)  # the defect: sort_keys reorders `definitions`, so the in-memory render differs
        self.assertEqual(markdown, m.render_md(json.loads(record_json)))  # what a reader of the .json twin re-renders

    def _run_file(self, run_dir, name, sha, results, mtime):
        f = run_dir / name
        f.write_text(json.dumps({"git": {"sha": sha, "dirty": False}, "submit_results": results}))
        import os
        os.utime(f, (mtime, mtime))

    def test_a_later_retry_that_submits_nothing_keeps_the_earlier_retrys_submit_commit(self):
        ok = lambda tag, **k: {"variant": "ideal-bias", "tag": tag, "status": "ok", **k}  # noqa: E731
        with tempfile.TemporaryDirectory() as t:
            rd = Path(t)
            self._run_file(rd, "run.json", "11111111", [ok("r100"), {"variant": "ideal-bias", "tag": "r50", "status": "NO-JSON"}], 1000)
            retry = rd / "run.retry.json"
            self._run_file(rd, "run.retry.json", "22222222", m.carry_prior_retry_results(retry, [ok("r50")]), 2000)
            self._run_file(rd, "run.retry.json", "33333333", m.carry_prior_retry_results(retry, []), 3000)  # second retry: zero jobs
            got = m.submit_git_by_key(rd, lambda s: s["tag"] if s.get("variant") == "ideal-bias" else None)
        self.assertEqual(got, {"r100": "11111111 (clean)", "r50": "22222222 (clean)"})

    def test_a_stderr_only_refusal_retry_is_attributed_to_its_own_commit(self):
        nj = {"variant": "ideal-bias", "tag": "r50", "status": "NO-JSON"}
        with tempfile.TemporaryDirectory() as t:
            rd = Path(t)
            self._run_file(rd, "run.json", "11111111", [{**nj, "status": "ok"}], 1000)
            self._run_file(rd, "run.retry.json", "22222222", [nj], 2000)
            got = m.submit_git_by_key(rd, lambda s: s["tag"] if s.get("variant") == "ideal-bias" else None)
        self.assertEqual(got, {"r50": "22222222 (clean)"})

    def test_record_refuses_a_run_another_command_holds(self):
        import argparse
        with tempfile.TemporaryDirectory() as t:
            rd = Path(t) / "run1"
            rd.mkdir()
            (rd / "run.json").write_text("{}")
            with mock.patch.object(m, "BUILD", Path(t)), mock.patch.object(m.evidence_store, "preflight_or_exit"), \
                    m.sim_common.run_lock(rd):
                with self.assertRaises(SystemExit) as cm:
                    m.cmd_record(argparse.Namespace(run_id="run1"))
        self.assertIn("another command", str(cm.exception))

    def test_a_resubmitted_request_supersedes_its_earlier_retry_result(self):
        r = lambda sha: {"variant": "v", "tag": "r50", "status": "ok"}  # noqa: E731
        with tempfile.TemporaryDirectory() as t:
            rd = Path(t)
            self._run_file(rd, "run.retry.json", "22222222", [r("a")], 1000)
            carried = m.carry_prior_retry_results(rd / "run.retry.json", [r("b")])
        self.assertEqual(len(carried), 1)
        self.assertNotIn("git", carried[0])  # the new result runs at the new file's git, not the carried one

    def test_an_all_timeout_mc_run_stages_its_receipts_and_stderr(self):
        units = [("tt", -40.0, 0), ("tt", 27.0, 1), ("tt", 125.0, 2)]
        with tempfile.TemporaryDirectory() as t:
            rd, snap, stage = Path(t) / "run", Path(t) / "snap", Path(t) / "stage"
            for proc, temp, _ in units:
                d = m.mc_dir(rd, "real-bias-core", proc, temp)
                d.mkdir(parents=True)
                (d / "submission.json").write_text(json.dumps({"outcome": "CLIENT-TIMEOUT"}))
                (d / "klt.stderr").write_text("waiting")
                (d / "request.json").write_text("{}")  # no report.json: klt never returned one
            snap.mkdir()
            m.stage_mc_requests(units, "real-bias-core", rd, snap, stage)
            staged = sorted(str(f.relative_to(stage)) for f in stage.rglob("*") if f.is_file())
            self.assertEqual(len(staged), 6)  # a receipt and stderr per request: the store has something to publish
            self.assertTrue(all(x.endswith(("submission.json", "klt.stderr")) for x in staged))
            self.assertTrue((snap / "mc_tt_27c.request.json").is_file())


class JudgeReview703Round5Test(unittest.TestCase):
    """Review of edab450f: the submit commit is stamped per attempt, an interrupted rate is retried, a non-report stdout keeps the envelope."""

    def test_the_submit_commit_is_stamped_with_each_attempt_and_the_newest_wins(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "r50"
            self.assertIsNone(m.submit_git_of_dir(d))
            m.stamp_submit_git(d, {"sha": "11111111", "dirty": False})
            self.assertEqual(m.submit_git_of_dir(d), "11111111 (clean)")
            m.stamp_submit_git(d, {"sha": "22222222", "dirty": True})  # the retry, even if run.retry.json is never written
            self.assertEqual(m.submit_git_of_dir(d), "22222222 (DIRTY)")

    def test_an_interrupted_report_is_retried_and_a_good_one_is_not(self):
        with tempfile.TemporaryDirectory() as t:
            rd = Path(t)
            self.assertTrue(m.needs_retry(rd / "absent.json"))
            bad, good = rd / "bad.json", rd / "good.json"
            bad.write_text(json.dumps({"environment": {"remote": {"state": "interrupted"}},
                                       "corners": [{"status": "error", "diagnostics": [{"code": "batch_job_interrupted"}]}]}))
            good.write_text(json.dumps({"corners": [{"status": "ok"}]}))
            self.assertTrue(m.needs_retry(bad))
            self.assertFalse(m.needs_retry(good))

    def test_diagnostic_stdout_does_not_hide_the_stderr_envelope(self):
        with tempfile.TemporaryDirectory() as t:
            run_dir = Path(t) / "run"
            d = run_dir / "v" / "r50"
            d.mkdir(parents=True)
            (d / "report.json").write_text("request rejected")
            (d / "klt.stderr").write_text(json.dumps({"error": {"code": "batch_no_capacity"}}))
            (d / "submission.json").write_text(json.dumps({"outcome": "returned", "exit": 1}))
            dest = Path(t) / "stage" / "r50"
            m.stage_rate_evidence(d, dest, run_dir)
            self.assertEqual(sorted(p.name for p in dest.iterdir()), ["klt-report.json", "klt.stderr", "submission.json"])
            self.assertIn("batch_no_capacity", (dest / "klt.stderr").read_text())


# --------------------------------------------------------------------------
# the CLI surface
# --------------------------------------------------------------------------


class PolledOutRetryTest(unittest.TestCase):
    """A blocking submit that ran out of poll budget is recovered by attaching to its job, not by submitting again."""

    def test_retry_attaches_first_and_submits_only_what_the_fleet_reclaimed(self):
        polled = json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": "running"}},
                             "corners": [{"diagnostics": [{"code": "batch_poll_timeout"}]}]})
        answers = {"done": {"corners": [{"status": "pass"}]}, "reclaimed": {"corners": [{"diagnostics": [{"code": "batch_job_interrupted"}]}]}}
        for name, resubmitted in (("done", []), ("reclaimed", ["u"])):
            with self.subTest(name), tempfile.TemporaryDirectory() as td:
                d = Path(td)
                (d / "report.json").write_text(polled)
                with mock.patch.object(m.sim_common.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=json.dumps(answers[name]), stderr="")) as klt:
                    self.assertEqual(m.retry_work(["u"], lambda _: d), resubmitted)
                self.assertEqual(klt.call_count, 1)
                self.assertIn("--attach", klt.call_args.args[0])
                self.assertEqual(json.loads((d / "report.json").read_text()), answers[name])

    POLLED = json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": "running"}}, "corners": [{"diagnostics": [{"code": "batch_poll_timeout"}]}]})
    ANSWER = json.dumps({"environment": {"remote": {"job_id": "klt-sim-1", "state": "done"}}, "corners": [{"status": "pass"}]})

    def test_an_answer_that_could_not_be_published_is_attached_to_again_and_never_selected_for_submission(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "report.json").write_text(self.POLLED)
            replace = m.sim_common.os.replace

            def full_disk(src, dst):  # only the swap of the active report fails
                if Path(dst) == d / "report.json":
                    raise OSError(28, "No space left on device")
                return replace(src, dst)

            with mock.patch.object(m.sim_common.subprocess, "run", return_value=mock.Mock(returncode=0, stdout=self.ANSWER, stderr="")) as klt:
                with mock.patch.object(m.sim_common.os, "replace", side_effect=full_disk), self.assertRaises(OSError):
                    m.retry_work(["u"], lambda _: d)
                self.assertEqual((d / "report.json").read_text(), self.POLLED)  # the job id is still where a retry looks for it
                self.assertFalse(m.needs_retry(d / "report.json"))
                self.assertEqual(m.retry_work(["u"], lambda _: d), [])  # the fault has cleared
            self.assertEqual(klt.call_count, 2)
            self.assertEqual((d / "report.json").read_text(), self.ANSWER)
            self.assertEqual((d / "attempt1" / "report.json").read_text(), self.POLLED)

    def test_a_client_notice_ahead_of_the_answer_does_not_select_the_answered_unit_for_submission(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "report.json").write_text(self.POLLED)
            with mock.patch.object(m.sim_common.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="notice: attached\n" + self.ANSWER, stderr="")) as klt:
                self.assertEqual(m.retry_work(["u"], lambda _: d), [])
            self.assertEqual(klt.call_count, 1)
            self.assertEqual((d / "report.json").read_text(), self.ANSWER)  # the document alone: needs_retry parses strictly

    def _mock_fleet(self, submit_reply: str):
        """klt itself faked, everything else real: a submit answers ``submit_reply``, an attach ``ANSWER``.  Returns (the patch, the klt commands)."""
        cmds = []

        def klt(cmd, **kw):
            cmds.append(cmd)
            return mock.Mock(returncode=0, stdout=self.ANSWER if "--attach" in cmd else submit_reply, stderr="")
        return mock.patch.object(m.sim_common.subprocess, "run", side_effect=klt), cmds

    def test_a_polled_out_first_submit_is_attached_to_and_never_selected_with_or_without_a_client_notice(self):
        """The first submit through ``retry_work``: one submission and one attach, whatever klt printed ahead of the poll-timeout report."""
        rate = 50.0
        unit = {"tag": m.rate_tag(rate), "deck_text": "* deck\n", "deck_sha256": "0" * 64, "request_dict": {"netlist": "netlist.spice", "batch": {}}}
        for notice in ("", "notice: submitted\n"):
            with self.subTest(notice=notice), tempfile.TemporaryDirectory() as td:
                run_dir = Path(td)
                d = run_dir / "v" / m.rate_tag(rate)
                fleet, cmds = self._mock_fleet(notice + self.POLLED)
                with fleet, mock.patch.object(m.sim_common, "say"):
                    res = m.submit_replay("v", rate, unit, "pred", run_dir, 600)
                    self.assertEqual(res["job_id"], "klt-sim-1")
                    self.assertEqual((d / "report.json").read_text(), self.POLLED)  # the document alone
                    self.assertEqual(m.retry_work([("v", rate)], lambda vr: run_dir / vr[0] / m.rate_tag(vr[1])), [])
                    self.assertEqual(m.retry_work([("v", rate)], lambda vr: run_dir / vr[0] / m.rate_tag(vr[1])), [])  # answered: nothing more to do
                submits, attaches = [c for c in cmds if "--attach" not in c], [c[c.index("--attach") + 1] for c in cmds if "--attach" in c]
                self.assertEqual((len(submits), attaches), (1, ["klt-sim-1"]))
                self.assertEqual(((d / "report.json").read_text(), (d / "attempt1" / "report.json").read_text()), (self.ANSWER, self.POLLED))
                kept = d / "attempt1" / m.sim_common.STDOUT_NOTICE_NAME  # the notice stays a diagnostic of the report it preceded
                self.assertEqual(kept.read_text() if kept.exists() else "", notice)

    def test_a_report_already_written_with_a_client_notice_is_recovered_and_not_selected_for_submission(self):
        """``report.json`` as the submit used to write it (klt's whole stdout): ``retry_work`` recovers the job it names."""
        for name, report, attaches in (("polled out", self.POLLED, ["klt-sim-1"]), ("answered", self.ANSWER, [])):
            with self.subTest(name), tempfile.TemporaryDirectory() as td:
                d = Path(td)
                (d / "report.json").write_text("notice: submitted\n" + report)
                self.assertTrue(m.needs_retry(d / "report.json"))  # what the strict reader alone decides: submit it again
                fleet, cmds = self._mock_fleet(self.POLLED)
                with fleet, mock.patch.object(m.sim_common, "say"):
                    self.assertEqual(m.retry_work(["u"], lambda _: d), [])
                self.assertEqual([c[c.index("--attach") + 1] for c in cmds if "--attach" in c], attaches)
                self.assertEqual([c for c in cmds if "--attach" not in c], [])
                self.assertEqual((d / "report.json").read_text(), self.ANSWER)
                where = d / "attempt1" if attaches else d
                self.assertEqual((where / m.sim_common.STDOUT_NOTICE_NAME).read_text(), "notice: submitted\n")


class CliTest(unittest.TestCase):
    def parse(self, argv):
        captured = {}
        orig = argparse.ArgumentParser.parse_args

        def spy(self, *a, **k):
            captured["ns"] = orig(self, *a, **k)
            raise SystemExit(0)

        argparse.ArgumentParser.parse_args = spy
        try:
            m.main(list(argv))
        except SystemExit:  # the spy's own exit, once the namespace is captured
            pass
        finally:
            argparse.ArgumentParser.parse_args = orig
        return captured["ns"]

    def test_the_flag_is_declared_on_run_only_and_defaults_to_none(self):
        self.assertIsNone(self.parse(["run"]).replay_record)
        self.assertEqual(self.parse(["run", "--replay-record", "x"]).replay_record, "x")
        self.assertFalse(hasattr(self.parse(["record", "--run-id", "x"]), "replay_record"))

    def test_replay_takes_no_axis_variant_or_mc_override(self):
        man = sim_common.load_manifest(m.MANIFEST)
        base = dict(replay_record=OCTOBER[0], retry_failed=False, run_id=None, axis="main", variant=None, mc_process=None, mc_seed=None)
        old, units = m.replay_of_run(argparse.Namespace(**base), man)
        self.assertEqual(old["record_id"], OCTOBER[0])
        self.assertEqual(len(units), 2)
        for extra in ({"axis": "passive-skew"}, {"variant": ["ideal-bias"]}, {"mc_seed": 1}):
            with self.subTest(extra), self.assertRaises(SystemExit):
                m.replay_of_run(argparse.Namespace(**{**base, **extra}), man)

    def test_a_retry_is_bound_to_the_run_it_retries(self):
        man = sim_common.load_manifest(m.MANIFEST)
        base = dict(retry_failed=True, run_id="r", axis="main", variant=None, mc_process=None, mc_seed=None)
        with tempfile.TemporaryDirectory() as td, mock.patch.object(m, "BUILD", Path(td)):
            (Path(td) / "r").mkdir()
            (Path(td) / "r" / "run.json").write_text(json.dumps({"replay_of": OCTOBER[0]}))
            with self.assertRaises(SystemExit) as ctx:
                m.replay_of_run(argparse.Namespace(**base, replay_record=OCTOBER[1]), man)
            self.assertIn(OCTOBER[0], str(ctx.exception))
            for rr in (None, OCTOBER[0]):
                old, units = m.replay_of_run(argparse.Namespace(**base, replay_record=rr), man)
                self.assertEqual(old["record_id"], OCTOBER[0])
            (Path(td) / "r" / "run.json").write_text(json.dumps({}))
            with self.assertRaises(SystemExit):
                m.replay_of_run(argparse.Namespace(**base, replay_record=OCTOBER[0]), man)

    def test_a_retry_of_a_replay_run_with_no_run_json_is_refused(self):
        man = sim_common.load_manifest(m.MANIFEST)
        base = dict(retry_failed=True, run_id="r", axis="main", variant=None, mc_process=None, mc_seed=None, replay_record=OCTOBER[0])
        with tempfile.TemporaryDirectory() as td, mock.patch.object(m, "BUILD", Path(td)):
            (Path(td) / "r" / "ideal-bias" / "r100").mkdir(parents=True)  # one rate submitted, the run interrupted
            with self.assertRaises(SystemExit) as ctx:
                m.replay_of_run(argparse.Namespace(**base), man)
            self.assertIn("predecessor cannot be established", str(ctx.exception))

    def test_a_replay_retry_with_a_fresh_run_id_is_refused_before_any_fan_out(self):
        man = sim_common.load_manifest(m.MANIFEST)
        base = dict(retry_failed=True, axis="main", variant=None, mc_process=None, mc_seed=None, replay_record=OCTOBER[0])
        with tempfile.TemporaryDirectory() as td, mock.patch.object(m, "BUILD", Path(td)):
            for run_id in ("unstarted", None):
                with self.subTest(run_id=run_id), self.assertRaises(SystemExit) as ctx:
                    m.replay_of_run(argparse.Namespace(**base, run_id=run_id), man)
                self.assertIn("needs the original replay run", str(ctx.exception))

    def test_a_replay_run_is_bound_to_its_predecessor_before_any_rate_is_submitted(self):
        man = sim_common.load_manifest(m.MANIFEST)
        args = argparse.Namespace(replay_record=OCTOBER[0], retry_failed=False, run_id="r", axis="main", variant=None,
                                  mc_process=None, mc_seed=None, allow_dirty=True, wait_for_capacity=600, jobs=1)
        with tempfile.TemporaryDirectory() as td, mock.patch.object(m, "BUILD", Path(td)):
            def interrupted(fn, work, jobs):
                self.assertEqual(json.loads((Path(td) / "r" / "run.json").read_text())["replay_of"], OCTOBER[0])
                raise KeyboardInterrupt
            with mock.patch.object(m.evidence_store, "preflight_or_exit"), mock.patch.object(m.sim_common, "load_manifest", return_value=man), \
                    mock.patch.object(m.cr, "resolve_pdk", return_value={}), mock.patch.object(m.cr, "load_pin", return_value={}), \
                    mock.patch.object(m.cr, "git_state", return_value={"sha": "abc", "dirty": False}), \
                    mock.patch.object(m.sim_common, "refuse_unsubmittable"), mock.patch.object(m.sim_common, "fan_out", side_effect=interrupted), \
                    mock.patch.object(m.sim_common, "klt_version", return_value="0.0.0-test"), \
                    self.assertRaises(KeyboardInterrupt):
                m.cmd_run(args)
            # the retry now finds the run's own predecessor, even though no rate completed
            retry = argparse.Namespace(**{**vars(args), "retry_failed": True, "replay_record": None})
            old, units = m.replay_of_run(retry, man)
            self.assertEqual(old["record_id"], OCTOBER[0])

    def test_an_ordinary_run_has_no_predecessor(self):
        man = sim_common.load_manifest(m.MANIFEST)
        self.assertEqual(m.replay_of_run(argparse.Namespace(replay_record=None, retry_failed=True, run_id="no-such-run", axis="main",
                                                             variant=None, mc_process=None, mc_seed=None), man), (None, None))


if __name__ == "__main__":
    unittest.main()
