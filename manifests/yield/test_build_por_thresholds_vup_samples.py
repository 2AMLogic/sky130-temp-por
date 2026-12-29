#!/usr/bin/env python3
"""Tests for the `por-thresholds` `klt yield` sample-set builder (issue #458).

T1 item 6 cites one `klt yield` report per statistical spec row.  The report
for the `por-thresholds` row is not a new simulation: it is derived from the
committed real-bias-core mismatch-Monte-Carlo record, one measurement per
(process, temperature) corner whose samples are that corner's valid `vup`
draws.  `build_por_thresholds_vup_samples.py` does that derivation, and these
tests pin the properties that keep the derived document honest:

  * only valid draws become samples, in record order, with the value in volts
    exactly as the record carries it -- never rounded, never re-derived;
  * an excluded draw is counted as a failure (`failed_unmeasurable`), never
    dropped and never parked in `errored`, which `klt yield` would remove from
    the yield denominator and so overstate the yield;
  * `source_corners` names the origins of the valid draws alone, first seen
    first: an excluded draw is a failure, never a population;
  * the limit is the one-sided 2.97 V reference DR-004 section 2b names, and
    no `target_yield` is ever invented for an unratified row;
  * the run-level `provenance` carries the campaign's own seed, the per-request
    seeds (the record's base seed is never any request's actual seed), the
    corner matrix and the provisional decision record the limit came from;
  * a corner with no valid draw, or a valid draw carrying no number, is refused
    rather than rendered as an empty or `null` sample set.

A second class pins the three committed artifacts to each other: the committed
`samples.json` must rebuild byte-for-byte from the committed record, and the
committed `report.json` (written by the pinned `klt yield`, which these tests
do not run) must agree with the record on every count and with the builder on
the limit.  It also runs the builder's documented `python3 -I ... --check`
command, which imports the shared draw traversal without the script directory
on `sys.path`.  Stdlib only: no SPICE, no PDK, no fleet, no klt, nothing
written.

Run: python3 -I manifests/yield/test_build_por_thresholds_vup_samples.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_por_thresholds_vup_samples as b  # noqa: E402

REPORT = b.OUT_DIR / "report.json"
CHECK_COMMAND = [sys.executable, "-I",
                 "manifests/yield/build_por_thresholds_vup_samples.py", "--check"]


def sample(i, vup, valid=True, reason=None, process="tt", temp=-40):
    corner = f"{process}_mm/3.630V/{temp}C/mc{i}"
    return {"sample": i, "corner_id": corner, "valid": valid, "reason": reason,
            "vup": vup, "klt_status": "pass" if valid else "error"}


def corner(process, temp, samples):
    valid = sum(1 for s in samples if s["valid"])
    return {"process": process, "temperature_c": temp, "seed_offset": 1,
            "samples": samples, "stats": {"n_samples": len(samples), "n_valid": valid}}


def requests_for(corners, base=20261202):
    return [{"process": c["process"], "temperature_c": c["temperature_c"],
             "seed": base + i} for i, c in enumerate(corners)]


def record(corners, requests=None, seed=20261201, n=20):
    if requests is None:
        requests = requests_for(corners)
    return {
        "record_id": "synthetic-mismatch-mc",
        "variant": {"name": "real-bias-core"},
        "tools": {"fleet_ngspice": "ngspice-47"},
        "monte_carlo": {"seed": seed, "n_per_corner": n, "vary": "mismatch"},
        "matrix": {"rates_v_per_s": [100.0]},
        "requests": list(requests),
        "corners": corners,
    }


class SampleSet(unittest.TestCase):
    def test_valid_draws_become_samples_in_record_order(self):
        rec = record([corner("tt", -40, [sample(0, 2.618301045063486),
                                         sample(1, 2.7723689999033145)])])
        doc = b.build(rec)
        self.assertEqual(len(doc["measurements"]), 1)
        m = doc["measurements"][0]
        self.assertEqual(m["samples"], [2.618301045063486, 2.7723689999033145])
        self.assertEqual(m["unit"], "V")

    def test_excluded_draws_count_as_failures_and_are_never_dropped(self):
        rec = record([corner("tt", -40, [sample(0, 2.6), sample(1, 2.7),
                                         sample(2, None, valid=False,
                                                reason="no_transition")])])
        m = b.build(rec)["measurements"][0]
        self.assertEqual(m["samples"], [2.6, 2.7])
        self.assertEqual(m["failed_unmeasurable"], 1)
        self.assertEqual(m["errored"], 0)
        self.assertEqual(m["source_corners"], ["tt_mm/3.630V/-40C"])

    def test_a_valid_draw_without_a_number_is_refused(self):
        rec = record([corner("tt", -40, [sample(0, 2.6), sample(1, None)])])
        with self.assertRaises(ValueError):
            b.build(rec)

    def test_an_excluded_draw_names_no_source_corner_and_valid_ones_keep_first_seen_order(self):
        stray = {**sample(1, None, valid=False, reason="no_transition"),
                 "corner_id": "ss_mm/3.630V/-40C/mc0"}
        other = {**sample(2, 2.7), "corner_id": "ff_mm/3.630V/-40C/mc0"}
        rec = record([corner("tt", -40, [sample(0, 2.6), stray, other, sample(3, 2.8)])])
        m = b.build(rec)["measurements"][0]
        self.assertEqual(m["samples"], [2.6, 2.7, 2.8])
        self.assertEqual(m["failed_unmeasurable"], 1)
        self.assertEqual(m["source_corners"], ["tt_mm/3.630V/-40C", "ff_mm/3.630V/-40C"])

    def test_only_the_records_exact_valid_flag_makes_a_sample(self):
        flagged = {**sample(2, 2.8, process="ss"), "valid": 1}
        rec = record([corner("tt", -40, [sample(0, 2.6), sample(1, 2.7), flagged])])
        m = b.build(rec)["measurements"][0]
        self.assertEqual(m["samples"], [2.6, 2.7])
        self.assertEqual(m["failed_unmeasurable"], 1)
        self.assertEqual(m["source_corners"], ["tt_mm/3.630V/-40C"])

    def test_a_valid_draw_whose_vup_is_a_boolean_or_a_string_is_refused(self):
        for vup in (True, False, "2.7"):
            with self.subTest(vup=vup), self.assertRaises(ValueError):
                b.build(record([corner("tt", -40, [sample(0, 2.6), sample(1, vup)])]))

    def test_a_corner_with_no_valid_draw_is_refused(self):
        rec = record([corner("tt", -40, [sample(0, None, valid=False,
                                                reason="unresolved")])])
        with self.assertRaises(ValueError):
            b.build(rec)

    def test_a_corner_with_no_recorded_request_is_refused(self):
        rec = record([corner("tt", -40, [sample(0, 2.6), sample(1, 2.7)])],
                     requests=[])
        with self.assertRaises(KeyError):
            b.build(rec)

    def test_the_limit_is_the_one_sided_dr004_reference_and_nothing_more(self):
        rec = record([corner("tt", -40, [sample(0, 2.6), sample(1, 2.7)])])
        m = b.build(rec)["measurements"][0]
        self.assertEqual(b.LIMIT_V, 2.97)
        self.assertEqual(m["limits"], {"max": 2.97})
        self.assertNotIn("target_yield", m["limits"])
        self.assertEqual(m["spec_row"], "por-thresholds")

    def test_measurements_are_named_by_quantity_process_and_temperature(self):
        rec = record([corner("tt", -40, [sample(0, 2.6), sample(1, 2.7)]),
                      corner("fs", 125, [sample(0, 2.6, process="fs", temp=125),
                                         sample(1, 2.7, process="fs", temp=125)])])
        names = [m["name"] for m in b.build(rec)["measurements"]]
        self.assertEqual(names, ["vup_tt_n40C", "vup_fs_125C"])


class Provenance(unittest.TestCase):
    def requests(self):
        return [{"process": "tt", "temperature_c": -40, "seed": 20261202},
                {"process": "fs", "temperature_c": 125, "seed": 20261216}]

    def corners(self):
        return [corner("tt", -40, [sample(0, 2.6), sample(1, 2.7)]),
                corner("fs", 125, [sample(0, 2.6, process="fs", temp=125),
                                   sample(1, 2.7, process="fs", temp=125)])]

    def test_seed_population_and_corner_matrix_come_from_the_record(self):
        p = b.build(record(self.corners(), self.requests(), seed=20261201,
                           n=20))["provenance"]
        self.assertEqual(p["seed"], 20261201)
        self.assertEqual(p["draws_per_population"], 20)
        self.assertEqual(p["corner_matrix"], ["tt/-40C", "fs/125C"])
        self.assertIs(p["common_random_numbers"], False)
        self.assertEqual(p["rng"], "ngspice-47")

    def test_each_request_seed_is_the_recorded_one_not_the_base(self):
        p = b.build(record(self.corners(), self.requests()))["provenance"]
        self.assertEqual(p["request_seeds"], {"tt/-40C": 20261202,
                                              "fs/125C": 20261216})
        self.assertNotIn(20261201, p["request_seeds"].values())

    def test_the_limit_names_its_provisional_decision_record(self):
        p = b.build(record(self.corners(), self.requests()))["provenance"]
        self.assertIn("DR-004", p["limit_source"])
        self.assertIn("not ratified", p["limit_source"])
        self.assertEqual(p["record"], b.RECORD)
        self.assertEqual(p["variant"], "real-bias-core")


class CommittedEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rec = json.loads((b.REPO / b.RECORD).read_text())
        cls.doc = b.build(cls.rec)
        cls.report = json.loads(REPORT.read_text())

    def test_the_committed_sample_set_rebuilds_byte_for_byte(self):
        self.assertEqual((b.OUT).read_text(), b.render(self.doc))

    def test_the_documented_isolated_check_command_passes(self):
        run = subprocess.run(CHECK_COMMAND, cwd=b.REPO, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_one_measurement_per_corner_with_every_valid_draw(self):
        ms = self.report["measurements"]
        self.assertEqual([m["name"] for m in ms],
                         [b.measurement_name(c["process"], c["temperature_c"])
                          for c in self.rec["corners"]])
        self.assertEqual(len(ms), 15)
        for m, c in zip(ms, self.rec["corners"]):
            self.assertEqual(m["n"], c["stats"]["n_valid"])
            self.assertEqual(m["n"], 20)
            self.assertEqual(m["errored"], 0)
            self.assertEqual(m["failed_unmeasurable"], 0)
            self.assertEqual(m["unit"], "V")

    def test_the_report_grades_the_provisional_limit_and_no_target(self):
        for m in self.report["measurements"]:
            self.assertEqual(m["limits"], {"max": b.LIMIT_V})
            self.assertNotIn("target_yield", m["limits"])
            self.assertEqual(m["spec_row"], "por-thresholds")
            self.assertEqual(m["status"], "reported")
            self.assertEqual(m["sample_size"]["verdict"], "insufficient")
        self.assertEqual(self.report["status"], "reported")
        self.assertIsNone(self.report["limits"])
        self.assertEqual(self.report["source"]["provenance"]["record"], b.RECORD)

    def test_the_over_limit_corners_are_the_records_own_five_draws(self):
        low = {}
        for m, c in zip(self.report["measurements"], self.rec["corners"]):
            over = sum(1 for s in c["samples"] if s["valid"] and s["vup"] > b.LIMIT_V)
            if over:
                low[m["name"]] = over
            self.assertEqual(m["distribution"]["max"], max(s["vup"] for s in c["samples"]))
        self.assertEqual(low, {"vup_ss_125C": 2, "vup_ff_n40C": 1,
                               "vup_sf_27C": 1, "vup_fs_125C": 1})
        self.assertEqual(sum(low.values()), 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
