#!/usr/bin/env python3
"""Tests for the issue #749 `klt yield` sample-set builder.

`build_por_thresholds_vup_yield.py` derives the successor `por-thresholds` yield sample set
from the committed, append-only mismatch-MC record of the pre-registered campaign.  These
tests pin the properties that keep the derived document honest:

  * only valid draws become samples, in record order, carried exactly as the record stores
    them; an excluded draw is `failed_unmeasurable` (a failure in the denominator), never
    dropped and never parked in `errored`;
  * every returned draw names its `source_corners` origin, first seen first, an excluded one
    included;
  * the known-bad control is read from the record's own `control.corners`, as its own sample
    list and failure count, never pooled into the nominal samples; a corner whose control
    returned nothing declares no control and is named;
  * the builder refuses a record whose draw accounting disagrees with its samples, a valid
    draw with no number, or a corner with fewer than two valid draws;
  * the limit is the one-sided provisional 2.97 V reference and no `target_yield` is written;
  * provenance carries both populations' seeds, the draw accounting, the worker PDK stamps,
    the plan and the predecessor.

A second class pins the three committed artifacts to each other: the committed `samples.json`
rebuilds byte-for-byte from the committed record, and the committed `report.json` (written by
the pinned `klt yield`, which these tests do not run) agrees with the record on every count and
declares a control verdict for every measurement.  It also runs the builder's documented
`python3 -I ... --check` command, which imports the shared draw traversal without the script
directory on `sys.path`.  Stdlib only.

Run: python3 -I manifests/yield/test_build_por_thresholds_vup_yield.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_por_thresholds_vup_yield as b  # noqa: E402

REPORT = b.OUT_DIR / "report.json"
CHECK_COMMAND = [sys.executable, "-I",
                 "manifests/yield/build_por_thresholds_vup_yield.py", "--check"]


def sample(i, vup, valid=True, reason=None, proc="tt", temp=27):
    corner = f"{proc}_mm/3.630V/{temp}C/mc{i}"
    out = {"sample": i, "corner_id": corner, "valid": valid, "reason": reason, "vup": vup}
    if (reason or "").startswith("no_transition"):  # these fixtures' release failures: the rising sweep stayed low
        out["extract"] = {"up": {"result": "no_transition", "state_throughout": "low"}}
    return out


def corner(proc, temp, samples):
    valid = sum(1 for s in samples if s["valid"])
    return {"process": proc, "temperature_c": temp, "seed_offset": 1, "samples": samples,
            "stats": {"n_samples": len(samples), "n_valid": valid}}


def accounting(corners, requested, returned=None, **over):
    rows = []
    for c in corners:
        measured = sum(1 for s in c["samples"] if s["valid"])
        failed_release = sum(1 for s in c["samples"] if not s["valid"] and b.is_failed_release(s))
        other = len(c["samples"]) - measured - failed_release
        row = {"process": c["process"], "temperature_c": c["temperature_c"], "requested": requested,
               "returned": len(c["samples"]), "measured": measured, "failed_release": failed_release,
               "excluded_other": other, "missing": max(0, requested - len(c["samples"]))}
        row.update(over)
        rows.append(row)
    return rows


def record(corners, control_corners=None, requested=10, control_requested=4, pdk=None):
    rec = {
        "record_id": "synthetic-yield-campaign",
        "variant": {"name": "real-bias-core"},
        "tools": {"fleet_ngspice": "ngspice-47"},
        "git": {"sha": "bbbbbbb"},
        "run_git": {"sha": "ccccccc", "dirty": False},
        "pdk": pdk or {"pinned_commit": "f6ee", "fleet_pdk": "open_pdks f6ee", "fleet_pdk_jobs": 2,
                       "fleet_pdk_reporting": 2, "fleet_matches_pin": "match"},
        "monte_carlo": {"n_per_corner": requested, "seed": 20270101, "vary": "mismatch"},
        "matrix": {"rates_v_per_s": [100.0]},
        "requests": [{"process": c["process"], "temperature_c": c["temperature_c"], "seed": 20270102 + i}
                     for i, c in enumerate(corners)],
        "corners": corners,
        "draw_accounting": {"nominal": accounting(corners, requested)},
    }
    if control_corners is not None:
        rec["draw_accounting"]["control"] = accounting(control_corners, control_requested)
        rec["control"] = {"mismatch_scale": 2.5, "seed": 20271101, "n_per_corner": control_requested, "vary": "mismatch",
                          "independent_seed": True, "expected_direction": "lower yield",
                          "requests": [{"process": c["process"], "temperature_c": c["temperature_c"], "seed": 20271102 + i}
                                       for i, c in enumerate(control_corners)],
                          "runner_pdks": [{"stamp_text": "open_pdks f6ee"}, {}, None],
                          "corners": control_corners}
    return rec


class Nominal:
    def corners(self):
        return [corner("tt", 27, [sample(0, 2.6), sample(1, 2.7), sample(2, 3.1),
                                  sample(3, None, valid=False, reason="no_transition (up: POR_RAW stayed low)"),
                                  sample(4, None, valid=False, reason="multiple_transitions")])]


class SampleSet(unittest.TestCase):
    def test_valid_draws_become_samples_in_record_order_and_exclusions_are_failures(self):
        cs = Nominal().corners()
        m = b.build(record(cs))["measurements"][0]
        self.assertEqual(m["samples"], [2.6, 2.7, 3.1])
        self.assertEqual(m["failed_unmeasurable"], 2)
        self.assertEqual(m["errored"], 0)
        self.assertEqual(m["source_corners"], ["tt_mm/3.630V/27C"])
        self.assertEqual(m["name"], "vup_tt_27C")

    def test_an_excluded_draw_names_its_origin_and_is_counted_as_its_kind_of_failure(self):
        stray = {**sample(1, None, valid=False, reason="no_transition (up: POR_RAW stayed low)"),
                 "corner_id": "ss_mm/3.630V/27C/mc0"}
        other = {**sample(2, 2.8), "corner_id": "ff_mm/3.630V/27C/mc0"}
        doc = b.build(record([corner("tt", 27, [sample(0, 2.6), stray, other])]))
        m = doc["measurements"][0]
        self.assertEqual(m["samples"], [2.6, 2.8])
        self.assertEqual(m["failed_unmeasurable"], 1)
        self.assertEqual(m["source_corners"], ["tt_mm/3.630V/27C", "ss_mm/3.630V/27C",
                                               "ff_mm/3.630V/27C"])
        acc = doc["provenance"]["draw_accounting"]["nominal"]["tt/27C"]
        self.assertEqual((acc["measured"], acc["failed_release"], acc["excluded_other"]), (2, 1, 0))

    def test_only_the_records_exact_valid_flag_makes_a_sample(self):
        cs = [corner("tt", 27, [sample(0, 2.6), sample(1, 2.7), {**sample(2, 2.8), "valid": 1}])]
        rec = record(cs)
        rec["draw_accounting"]["nominal"][0].update(measured=2, excluded_other=1)
        m = b.build(rec)["measurements"][0]
        self.assertEqual(m["samples"], [2.6, 2.7])
        self.assertEqual(m["failed_unmeasurable"], 1)

    def test_a_valid_draw_whose_vup_is_a_boolean_or_a_string_is_refused(self):
        for vup in (True, False, "2.7"):
            with self.subTest(vup=vup), self.assertRaises(ValueError):
                b.build(record([corner("tt", 27, [sample(0, 2.6), sample(1, vup)])]))

    def test_no_control_in_the_record_means_no_control_in_the_document(self):
        m = b.build(record(Nominal().corners()))["measurements"][0]
        self.assertNotIn("negative_control", m)
        self.assertNotIn("control", b.build(record(Nominal().corners()))["provenance"])

    def test_the_limit_is_the_provisional_reference_and_no_target(self):
        m = b.build(record(Nominal().corners()))["measurements"][0]
        self.assertEqual(m["limits"], {"max": 2.97})
        self.assertNotIn("target_yield", m["limits"])
        self.assertEqual(m["spec_row"], "por-thresholds")
        self.assertIn("not ratified", b.LIMIT_SOURCE)

    def test_a_valid_draw_without_a_number_is_refused(self):
        cs = [corner("tt", 27, [sample(0, 2.6), sample(1, None)])]
        with self.assertRaises(ValueError):
            b.build(record(cs))

    def test_a_corner_that_returned_draws_but_fewer_than_two_valid_is_refused(self):
        cs = [corner("tt", 27, [sample(0, 2.6), sample(1, None, valid=False, reason="no_transition")])]
        with self.assertRaises(ValueError):
            b.build(record(cs))

    def test_a_corner_whose_request_returned_nothing_gets_no_measurement_and_is_named(self):
        cs = [corner("tt", 27, [sample(0, 2.6), sample(1, 2.7)]), corner("ss", 27, [])]
        doc = b.build(record(cs))
        self.assertEqual([m["name"] for m in doc["measurements"]], ["vup_tt_27C"])
        self.assertEqual(doc["provenance"]["corners_without_draws"], ["ss/27C"])
        self.assertEqual(doc["provenance"]["draw_accounting"]["nominal"]["ss/27C"]["missing"], 10)

    def test_a_record_whose_accounting_disagrees_with_its_samples_is_refused(self):
        rec = record(Nominal().corners())
        rec["draw_accounting"]["nominal"][0]["measured"] = 99
        with self.assertRaises(ValueError):
            b.build(rec)

    def test_a_missing_draw_enters_no_count(self):
        cs = Nominal().corners()
        rec = record(cs, requested=12)
        doc = b.build(rec)
        m = doc["measurements"][0]
        self.assertEqual((len(m["samples"]), m["failed_unmeasurable"]), (3, 2))
        acc = doc["provenance"]["draw_accounting"]["nominal"]["tt/27C"]
        self.assertEqual((acc["requested"], acc["returned"], acc["missing"]), (12, 5, 7))


class Control(unittest.TestCase):
    def doc(self, control_corners=None):
        cs = Nominal().corners()
        cc = control_corners if control_corners is not None else [
            corner("tt", 27, [sample(0, 3.2), sample(1, 3.3), sample(2, 2.8),
                              sample(3, None, valid=False, reason="no_transition")])]
        return b.build(record(cs, cc))

    def test_the_control_is_its_own_sample_list_and_never_pooled(self):
        m = self.doc()["measurements"][0]
        self.assertEqual(m["samples"], [2.6, 2.7, 3.1])
        self.assertEqual(m["negative_control"]["samples"], [3.2, 3.3, 2.8])
        self.assertEqual(m["negative_control"]["failed_unmeasurable"], 1)
        self.assertEqual(m["negative_control"]["errored"], 0)
        self.assertEqual(m["negative_control"]["censored"], 0)
        self.assertIn("2.5 x nominal", m["negative_control"]["description"])
        self.assertIn("20271101", m["negative_control"]["description"])

    def test_a_corner_whose_control_returned_nothing_declares_no_control_and_is_named(self):
        doc = self.doc([corner("tt", 27, [])])
        self.assertNotIn("negative_control", doc["measurements"][0])
        self.assertEqual(doc["provenance"]["control"]["corners_without_draws"], ["tt/27C"])

    def test_the_control_draws_are_graded_against_the_same_limit(self):
        doc = self.doc()
        self.assertNotIn("limits", doc["measurements"][0]["negative_control"])

    def test_provenance_carries_both_populations_seeds_the_accounting_and_the_stamps(self):
        p = self.doc()["provenance"]
        self.assertEqual(p["seed"], 20270101)
        self.assertEqual(p["request_seeds"], {"tt/27C": 20270102})
        self.assertEqual(p["control"]["request_seeds"], {"tt/27C": 20271102})
        self.assertEqual(p["control"]["mismatch_scale"], 2.5)
        self.assertEqual(p["control"]["n_per_population"], 4)
        self.assertIs(p["control"]["independent_seed"], True)
        self.assertEqual(p["control"]["runner_pdk"], ["open_pdks f6ee", "unknown"])
        self.assertEqual(p["control"]["corners_without_draws"], [])
        self.assertEqual(p["draw_accounting"]["nominal"]["tt/27C"]["failed_release"], 1)
        self.assertEqual(p["draw_accounting"]["control"]["tt/27C"]["requested"], 4)
        self.assertEqual(p["pdk"]["fleet_matches_pin"], "match")
        self.assertEqual(p["pdk"]["fleet_pdk_jobs"], 2)
        self.assertEqual((p["design"]["run_git"]["sha"], p["design"]["record_git"]["sha"]), ("ccccccc", "bbbbbbb"))
        self.assertEqual(p["plan"], b.PLAN)
        self.assertEqual(p["record"], b.RECORD)
        self.assertEqual(p["predecessor"]["report"], b.PREDECESSOR_REPORT)
        self.assertIs(p["common_random_numbers"], False)


class CommittedEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rec = json.loads((b.REPO / b.RECORD).read_text())
        cls.doc = b.build(cls.rec)
        cls.report = json.loads(REPORT.read_text())

    def test_the_committed_sample_set_rebuilds_byte_for_byte(self):
        self.assertEqual(b.OUT.read_text(), b.render(self.doc))

    def test_the_documented_isolated_check_command_passes(self):
        run = subprocess.run(CHECK_COMMAND, cwd=b.REPO, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_one_measurement_per_corner_in_record_order(self):
        ms = self.report["measurements"]
        self.assertEqual([m["name"] for m in ms],
                         [b.measurement_name(c["process"], c["temperature_c"]) for c in self.rec["corners"]])
        self.assertEqual(len(ms), 15 - len(self.doc["provenance"]["corners_without_draws"]))
        self.assertEqual(self.doc["provenance"]["corners_without_draws"], [])

    def test_the_report_counts_every_returned_draw_of_each_corner(self):
        acc = {(a["process"], a["temperature_c"]): a for a in self.rec["draw_accounting"]["nominal"]}
        for m, c in zip(self.report["measurements"], self.rec["corners"]):
            a = acc[(c["process"], c["temperature_c"])]
            self.assertEqual(m["n"], a["measured"] + a["failed_release"] + a["excluded_other"])
            self.assertEqual(m["n"], a["returned"])
            self.assertEqual(m["failed_unmeasurable"], a["failed_release"] + a["excluded_other"])
            self.assertEqual(m["errored"], 0)
            self.assertEqual(m["unit"], "V")

    def test_the_report_grades_the_provisional_limit_with_a_control_and_no_target(self):
        for m in self.report["measurements"]:
            self.assertEqual(m["limits"], {"max": b.LIMIT_V})
            self.assertNotIn("target_yield", m["limits"])
            self.assertEqual(m["spec_row"], "por-thresholds")
            self.assertEqual(m["status"], "reported")
            self.assertIn(m["sample_size"]["verdict"], ("sufficient", "insufficient"))
            nc = m["negative_control"]
            self.assertIsNotNone(nc, f"{m['name']}: no control verdict in the report")
            self.assertIn(nc["verdict"], ("detected", "not_detected"))
            self.assertLessEqual(nc["n"], self.doc["provenance"]["control"]["n_per_population"])
        self.assertEqual(self.report["status"], "reported")
        self.assertIsNone(self.report["limits"])
        self.assertEqual(self.report["source"]["provenance"]["record"], b.RECORD)

    def test_the_planned_draws_are_the_plan_and_the_predecessor_is_cited(self):
        p = self.report["source"]["provenance"]
        self.assertEqual(p["draws_per_population"], 1000)
        self.assertEqual(p["seed"], 20270101)
        self.assertEqual(p["control"]["seed"], 20271101)
        self.assertEqual(p["control"]["mismatch_scale"], 2.5)
        self.assertEqual(p["pdk"]["fleet_matches_pin"], "match")
        self.assertEqual(p["plan"], b.PLAN)


if __name__ == "__main__":
    unittest.main(verbosity=1)
