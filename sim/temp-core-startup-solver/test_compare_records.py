#!/usr/bin/env python3
"""Stubbed-input tests for the solver sweep's predecessor-to-successor comparison (issue #675).

`compare_records.py` is what an evidence re-qualification quotes, so the three things it
asserts are pinned here on stubs: a point verdict change is found in both directions with
the values behind it, the deltas over points passing in both come from the predecessor's
recorded value at whatever resolution it recorded one (and never from nowhere), and a pair
whose inputs or DUT differ is reported as not like-for-like instead of compared.

Stdlib only: no SPICE, no PDK, no fleet, no record written.

Run: python3 -I sim/temp-core-startup-solver/test_compare_records.py
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare_records as cr  # noqa: E402

rss = cr.rss
COMBO = "en-high__base"
G = "ptat={}; ctat=0.5; isup=4e-06; na=0.5; nb=0.5; bias_ok=3.3; ptat_settled=1e-10; ctat_settled=1e-10"
LOG = "corner c2  combo en-high__base  verdict-input status=pass\ngraded: ptat=1.25; ctat=0.5; isup=4e-06  fails=[]\n"


def record(status, n_pass=0, failing=None, points=None, six_verdict="NOT-REPRODUCED", windows=None):
    summary = {f"{s}__{v}": {"status": "NOT-RUN", "refusal": {"code": "batch_no_capacity"}} for s in rss.SCENARIOS for v in rss.VARIANTS}
    if status == "ran":
        summary[COMBO] = {"status": "ran", "n_pass": n_pass, "failing": failing or {},
                         **({"points": points} if points is not None else {})}  # no `points` key = October-shape record
    six = {f"{s}:{c}": {"verdict": six_verdict} for s, cids in rss.SIX.items() for c in cids}
    six["en-high:c1"] = {"verdict": six_verdict, "variants": {"base": {"status": "pass", "m": {"ptat": 1.0, "ctat": 0.5, "isup": 4e-06}}}}
    return {"id": "r", "pins": ["c" * 40], "supersedes": None,
            "json": {"summary": summary, "six_points": six, "windows": windows or rss.WINDOWS, "variants": {k: list(v) for k, v in rss.VARIANTS.items()}}}


def ptat(v):
    return G.format(v)


OLD = record("ran", n_pass=2, failing={"c3": {"status": "fail", "ptat": -2.0, "ctat": 0.7, "isup": 1e-06}})
NEW = record("ran", n_pass=3, points={"c1": {"status": "pass", "graded": ptat(1.5)}, "c2": {"status": "pass", "graded": ptat(1.25)},
                                      "c3": {"status": "pass", "graded": ptat(1.4)}})
PASS_TO_FAIL = record("ran", n_pass=2, failing={"c1": {"status": "fail", "ptat": 9.0, "ctat": 0.7, "isup": -1e-03}},
                      points={"c1": {"status": "fail", "graded": ptat(9.0)}, "c2": {"status": "pass", "graded": ptat(1.25)},
                              "c3": {"status": "pass", "graded": ptat(1.4)}})
NEW["json"]["six_points"]["en-delayed:sf_-40c_2.97v"]["verdict"] = "REAL-FAILURE"
NEW["json"]["six_points"]["en-high:c1"]["variants"]["base"]["m"]["ptat"] = 1.5  # the successor's own value, read from its own twin


def logs(combo, corner):
    return LOG if corner == "c2" else None


class GradedLineTest(unittest.TestCase):
    def test_pairs_including_exponents_and_signs(self):
        self.assertEqual(cr.graded("graded: ptat=1.5; isup=-4e-06; ctat=2E-3  fails=[]"), {"ptat": 1.5, "isup": -4e-06, "ctat": 2e-3})
        self.assertEqual(cr.graded("graded: waveform short"), {})

    def test_predecessor_value_comes_from_the_fullest_source_it_recorded(self):
        old = OLD["json"]
        self.assertEqual(cr.predecessor_value(old, COMBO, "c1", None), ({"ptat": 1.0, "ctat": 0.5, "isup": 4e-06}, cr.JSON_SIX))
        self.assertEqual(cr.predecessor_value(old, COMBO, "c3", None), ({"ptat": -2.0, "ctat": 0.7, "isup": 1e-06}, cr.JSON_FAILING))
        self.assertEqual(cr.predecessor_value(old, COMBO, "c2", LOG)[1], cr.LOG)
        self.assertEqual(cr.predecessor_value(old, COMBO, "c2", None), (None, cr.NONE))


class ComboRowTest(unittest.TestCase):
    def test_fail_to_pass_is_a_verdict_change_with_both_values(self):
        row = cr.combo_row(OLD["json"], NEW["json"], COMBO, logs)
        self.assertEqual([(c["corner"], c["from"], c["to"]) for c in row["changes"]], [("c3", "fail", "pass")])
        self.assertEqual(row["changes"][0]["old"]["ptat"], -2.0)
        self.assertEqual(row["changes"][0]["new"]["ptat"], 1.4)

    def test_pass_to_fail_is_found_too(self):
        row = cr.combo_row(OLD["json"], PASS_TO_FAIL["json"], COMBO, logs)
        self.assertEqual([(c["corner"], c["from"], c["to"]) for c in row["changes"]], [("c1", "pass", "fail"), ("c3", "fail", "pass")])

    def test_deltas_cover_only_points_passing_in_both_at_the_predecessor_s_resolution(self):
        row = cr.combo_row(OLD["json"], NEW["json"], COMBO, logs)
        self.assertEqual(row["delta"]["ptat"], {"abs": 0.5, "at": "c1", "source": cr.JSON_SIX})
        self.assertEqual(row["delta"]["ctat"], {"abs": 0.0, "at": "c1", "source": cr.JSON_SIX})
        self.assertEqual(row["value_sources"], {cr.JSON_SIX: 1, cr.JSON_FAILING: 0, cr.JSON_POINTS: 0, cr.LOG: 1, cr.NONE: 0})
        row = cr.combo_row(OLD["json"], NEW["json"], COMBO, lambda c, k: None)
        self.assertEqual(row["delta"]["ptat"]["at"], "c1")  # c2 has no predecessor value: skipped, not read as 0
        self.assertEqual(row["value_sources"][cr.NONE], 1)

    def test_a_combo_the_predecessor_never_ran_is_not_compared(self):
        row = cr.combo_row(OLD["json"], NEW["json"], "en-delayed__trtol7", logs)
        self.assertEqual((row["old"], row["new"], row["changes"], row["delta"]), ("NOT-RUN", "NOT-RUN", [], {}))
        first = record("ran", n_pass=2, failing={"c3": {"status": "fail", "ptat": -2.0}}, points=NEW["json"]["summary"][COMBO]["points"])
        first["json"]["summary"]["en-delayed__trtol7"] = first["json"]["summary"].pop(COMBO)
        row = cr.combo_row(OLD["json"], first["json"], "en-delayed__trtol7", logs)
        self.assertEqual((row["old"], cr.outcome(row, "new"), row["changes"], row["delta"]), ("NOT-RUN", "2/3 PASS", [], {}))


class GradeChangeKindsTest(unittest.TestCase):
    """Review of #687: regressions, recoveries and ungraded transitions are counted apart; partial records do not crash."""

    def test_kinds_are_separate(self):
        row = cr.combo_row(OLD["json"], PASS_TO_FAIL["json"], COMBO, logs)
        self.assertEqual([(c["corner"], c["kind"]) for c in row["changes"]], [("c1", "regression"), ("c3", "recovery")])
        ung = record("ran", n_pass=2, failing={"c1": {"status": "nonconverged", "reason": "no waveform"}},
                     points={"c1": {"status": "nonconverged", "reason": "no waveform"}, "c2": {"status": "pass", "graded": ptat(1.25)},
                             "c3": {"status": "pass", "graded": ptat(1.4)}})
        row = cr.combo_row(OLD["json"], ung["json"], COMBO, logs)
        self.assertIn(("c1", "ungraded"), [(c["corner"], c["kind"]) for c in row["changes"]])

    def test_predecessor_per_point_list_is_read_at_full_precision(self):
        old = record("ran", n_pass=3, points=NEW["json"]["summary"][COMBO]["points"])["json"]
        self.assertEqual(cr.predecessor_value(old, COMBO, "c2", None), (cr.graded(ptat(1.25)), cr.JSON_POINTS))

    def test_a_previously_run_combo_not_run_on_the_successor_renders(self):
        gone = record("none")["json"]
        row = cr.combo_row(NEW["json"], gone, COMBO, logs)
        self.assertEqual(cr.outcome(row, "old"), "3/3 PASS")
        self.assertEqual(cr.outcome(row, "new"), "NOT-RUN")

    def test_an_explicitly_empty_point_map_is_missing_coverage_not_passes(self):
        # October-shape predecessor: every grid corner not in `failing` passed; successor returned nothing at all
        old = record("ran", n_pass=44, failing={"tt_27c_3.30v": {"status": "fail", "ptat": 9.0, "ctat": 0.7, "isup": -1e-03}})
        empty = record("ran", n_pass=0, failing={}, points={})
        row = cr.combo_row(old["json"], empty["json"], COMBO, lambda c, k: None)
        self.assertEqual([c for c in row["changes"] if c["kind"] == "recovery"], [])
        self.assertEqual(len(row["missing"]["new"]), len(rss.grid()))
        self.assertEqual(row["missing"]["old"], [])
        self.assertEqual(row["n_points_new"], 0)

    def test_a_single_omitted_corner_is_named_not_dropped(self):
        ids = [rss.corner_id(p, t, v) for p, t, v in rss.grid()]
        pts = {c: {"status": "pass", "graded": ptat(1.25)} for c in ids[1:]}  # first corner omitted
        old = record("ran", n_pass=44, failing={ids[0]: {"status": "fail", "ptat": 9.0, "ctat": 0.7, "isup": -1e-03}})
        new = record("ran", n_pass=len(pts), points=pts)
        row = cr.combo_row(old["json"], new["json"], COMBO, lambda c, k: None)
        self.assertEqual(row["missing"]["new"], [ids[0]])
        self.assertEqual(row["changes"], [])

    def test_a_corner_the_writer_marked_missing_is_no_grade_in_either_direction(self):
        # the writer's own shape (run_solver_sweep: `status: missing`), not an absent key
        ids = [rss.corner_id(p, t, v) for p, t, v in rss.grid()]
        full = {c: {"status": "pass", "graded": ptat(1.25)} for c in ids}
        short = {c: dict(full[c]) for c in ids[1:]}
        short[ids[0]] = {"status": "missing", "reason": "corner requested but absent from the returned report",
                         "klt_status": None, "log": None, "deck": None}
        a = record("ran", n_pass=len(ids), points=full)
        b = record("ran", n_pass=len(ids) - 1, points=short)
        for old, new, side in ((a, b, "new"), (b, a, "old")):
            row = cr.combo_row(old["json"], new["json"], COMBO, lambda c, k: None)
            self.assertEqual(row["changes"], [])
            self.assertEqual(row["missing"][side], [ids[0]])
        # a measured failure on the other side is still not a recovery/regression against an omitted corner
        failed = {c: dict(v) for c, v in full.items()}
        failed[ids[0]] = {"status": "fail", "graded": ptat(9.0)}
        f = record("ran", n_pass=len(ids) - 1, failing={ids[0]: {"status": "fail", "ptat": 9.0, "ctat": 0.7, "isup": -1e-03}}, points=failed)
        for old, new in ((f, b), (b, f)):
            self.assertEqual(cr.combo_row(old["json"], new["json"], COMBO, lambda c, k: None)["changes"], [])
        self.assertIsNone(cr.transition("fail", cr.point_status(b["json"]["summary"][COMBO], ids[0])))

    def test_a_record_with_no_per_point_list_is_compared_by_its_own_schema(self):
        row = cr.combo_row(OLD["json"], OLD["json"], COMBO, logs)  # neither side lists points
        self.assertEqual(row["changes"], [])
        self.assertEqual(cr.outcome(row, "old"), cr.outcome(row, "new"))


class OctoberPairTest(unittest.TestCase):
    """Review of #687: a pair of records with no per-point list still compares what each side holds, from its own twin or logs."""

    def test_both_sides_without_a_point_list_enumerate_the_grid_and_read_their_own_logs(self):
        old, new = record("ran", n_pass=45)["json"], record("ran", n_pass=45)["json"]
        corner = rss.corner_id("tt", 125, 3.30)
        new_logs = lambda combo, c: "graded: ptat=1.75; ctat=0.5; isup=4e-06  fails=[]\n" if c == corner else None  # noqa: E731
        old_logs = lambda combo, c: "graded: ptat=1.25; ctat=0.5; isup=4e-06  fails=[]\n" if c == corner else None  # noqa: E731
        row = cr.combo_row(old, new, COMBO, old_logs, new_logs)
        self.assertEqual(len(cr.corners_of(new["summary"][COMBO])), 45)
        self.assertEqual(row["delta"]["ptat"], {"abs": 0.5, "at": corner, "source": cr.LOG})

    def test_real_october_pair_compares_points(self):
        old, new = cr.load("20261010-100955-292949a"), cr.load("20261010-200708-47b96e5")
        row = cr.combo_row(old["json"], new["json"], "en-high__trtol7",
                           lambda combo, c: (cr.EXP / "corners" / old["id"] / combo / f"{c}.log").read_text()
                           if (cr.EXP / "corners" / old["id"] / combo / f"{c}.log").is_file() else None,
                           lambda combo, c: (cr.EXP / "corners" / new["id"] / combo / f"{c}.log").read_text()
                           if (cr.EXP / "corners" / new["id"] / combo / f"{c}.log").is_file() else None)
        self.assertEqual(row["old_pass"], row["new_pass"])
        self.assertIsNotNone(row["delta"]["ptat"]["at"])  # was "none compared"


class CompareTest(unittest.TestCase):
    def pair(self, old, new, old_deck, new_deck):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.mkdir()
            b.mkdir()
            (a / f"{COMBO}.spice").write_text(old_deck)
            (b / f"{COMBO}.spice").write_text(new_deck)
            return cr.compare(old, new, logs, a, b)

    def test_like_for_like_pair_names_pins_and_every_change(self):
        deck = rss.build_netlist("en-high", "base")
        c = self.pair(OLD, NEW, deck, deck)
        self.assertTrue(c["inputs_equivalent"] and c["dut_identical"])
        self.assertEqual(c["old"]["pins"], ["c" * 40])
        self.assertEqual([(ch["combo"], ch["corner"]) for ch in c["changes"]], [(COMBO, "c3")])
        self.assertEqual(c["six_changed"], ["en-delayed:sf_-40c_2.97v"])
        text = "\n".join(cr.render(c))
        self.assertIn("| en-delayed__trtol7 | NOT-RUN | NOT-RUN | - | - | - |", text)
        self.assertIn("Issue-point verdict changes: 1 (en-delayed:sf_-40c_2.97v)", text)
        self.assertIn("old ptat=-2, ctat=0.7, isup=1e-06 (json twin (failing points)); new ptat=1.4, ctat=0.5, isup=4e-06", text)
        self.assertIn("ptat 0.5 at `c1` (json twin (six issue points))", text)
        self.assertIn("1 corner logs at 6 significant digits; 0 points have no predecessor value", text)

    def test_a_changed_dut_or_windows_is_not_a_like_for_like_pair(self):
        deck = rss.build_netlist("en-high", "base")
        line = "XR2TRIM PTAT_TRIM VSS VSS sky130_fd_pr__res_xhigh_po W=2 L=450.88 mult=1 m=1"
        self.assertIn(line, deck)
        c = self.pair(OLD, NEW, deck, deck.replace(line, line.replace("L=450.88", "L=450.89")))
        self.assertFalse(c["dut_identical"])
        self.assertEqual(c["decks"][f"{COMBO}.spice"]["noncomment_diff_lines"], ["+" + line.replace("L=450.88", "L=450.89"), "-" + line])
        c = self.pair(OLD, NEW, deck, deck.replace("DUT = committed", "DUT = frozen (committed"))
        self.assertTrue(c["dut_identical"])  # a comment line is not a circuit difference
        self.assertEqual(c["decks"][f"{COMBO}.spice"]["noncomment_diff_lines"], [])
        old = record("ran", windows={**rss.WINDOWS, "ptat": [0.3, 2.7]})
        self.assertFalse(self.pair(old, NEW, deck, deck)["inputs_equivalent"])

    def test_a_combo_that_ran_on_both_sides_needs_its_own_deck(self):
        """Review of #687: another combo's deck cannot stand in for a combo with none."""
        deck = rss.build_netlist("en-high", "base")
        both = record("ran", n_pass=3, points=NEW["json"]["summary"][COMBO]["points"])
        other = "en-delayed__trtol7"  # NOT-RUN on both sides: its deck alone must not establish equivalence
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.mkdir()
            b.mkdir()
            (a / f"{other}.spice").write_text(deck)
            (b / f"{other}.spice").write_text(deck)
            c = cr.compare(both, both, logs, a, b)
        self.assertEqual(c["missing_decks"], [f"{COMBO}.spice"])
        self.assertFalse(c["inputs_equivalent"] or c["dut_identical"])
        self.assertIn(f"missing deck evidence** for combos that ran on both sides (no snapshot deck in one or both records): {COMBO}.spice",
                      "\n".join(cr.render(c)))

    def test_one_sided_coverage_needs_no_deck(self):
        deck = rss.build_netlist("en-high", "base")
        one_sided = record("ran", n_pass=3, points=NEW["json"]["summary"][COMBO]["points"])
        absent = record("none")
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            a.mkdir()
            b.mkdir()
            (a / "en-delayed__base.spice").write_text(deck)
            (b / "en-delayed__base.spice").write_text(deck)
            c = cr.compare(absent, one_sided, logs, a, b)
        self.assertEqual(c["missing_decks"], [])
        self.assertTrue(c["inputs_equivalent"])


if __name__ == "__main__":
    unittest.main()
