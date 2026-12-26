#!/usr/bin/env python3
"""The committed disposition records of the solver sweep (issue #688, ruling `d21-f20`).

Ruling `d21-f20` accepts 449 of the 450 corner grades of the PR #716 solver records and records
`en-delayed__trtol7 / ff_-40c_2.97v` as ungraded (unknown), never as a pass.  Each PR #716 record
has exactly one committed disposition record, which carries its source's grades, provenance,
verdicts and decks unchanged.  The one-time writer of those two records was removed (issue #770);
it is in git history at commit `0e9f2ebe`, the source revision in both record ids.

Stdlib only: no SPICE, no PDK, no fleet, nothing written.

Run: python3 -I sim/temp-core-startup-solver/test_record_ruling_disposition.py
"""
from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare_records as cr  # noqa: E402

# What the ruling names: the one corner left ungraded, how the source records it, and the accounting of the sweep.
GAP = {"combo": "en-delayed__trtol7", "corner": "ff_-40c_2.97v", "status": "nonconverged",
       "diagnostic": "timestep_too_small at 0.0055946 s", "fleet_retry_job": "klt-sim-ff1a3a02f8e4"}
ACCOUNTING = {"combos": 10, "corners": 450, "graded": 449, "ungraded": 1, "pass": 357, "fail": 92}
RECORDED_AS = "ungraded (unknown), never as a pass"  # the ruling's own phrase


class CommittedCorpusTest(unittest.TestCase):
    """The two disposition records on disk, against the PR #716 records they dispose (the committed tree, nothing written)."""

    PR716 = ("20261220-105549-45a02052", "20261220-105553-45a02052")

    @classmethod
    def dispositions(cls):
        out = {}
        for js in sorted((HERE / "records").glob("*.json")):
            doc = json.loads(js.read_text())
            of = (doc.get("disposition") or {}).get("of_record")
            if of:
                out.setdefault(of, []).append(doc)
        return out

    def test_each_pr716_record_has_exactly_one_committed_disposition(self):
        found = self.dispositions()
        self.assertEqual(sorted(found), list(self.PR716))
        for of, docs in found.items():
            self.assertEqual(len(docs), 1, of)
            rec = docs[0]
            self.assertEqual((rec["supersedes"], rec["record_id"]), (of, Path(rec["links"]["json"]).stem))
            self.assertEqual(Path(rec["links"]["json"]).name, f"{rec['record_id']}.json")
            self.assertTrue((HERE / "records" / f"{rec['record_id']}.md").is_file())
            self.assertFalse(rec["git"]["dirty"], rec["git"])
            self.assertEqual(rec["acceptance"], "partial")
            self.assertIsNone(rec["klt"])

    def test_each_committed_disposition_is_its_source_carried_unchanged_and_compares_clean(self):
        for of, (rec,) in self.dispositions().items():
            with self.subTest(of):
                src = json.loads((HERE / "records" / f"{of}.json").read_text())
                self.assertEqual(rec["disposition"]["accounting"], ACCOUNTING)
                # the carried summary grades what the accounting says; the ungraded corner stays ungraded
                points = [p["status"] for c in rec["summary"].values() for p in c["points"].values()]
                self.assertEqual((len(rec["summary"]), len(points), points.count("pass"), points.count("fail")),
                                 tuple(ACCOUNTING[k] for k in ("combos", "corners", "pass", "fail")))
                self.assertEqual(rec["summary"][GAP["combo"]]["points"][GAP["corner"]]["status"], GAP["status"])
                for key in ("windows", "variants", "six_points", "all_failures", "stability", "pdk", "dut", "reuse", "bounded_waveforms",
                            "matrix_context", "repeats_across_combos", "repeats_cross_scenario", "caveats", "n_graded_failures", "n_ungraded_corners"):
                    self.assertEqual(rec[key], src[key], key)
                combo, corner = GAP["combo"], GAP["corner"]
                # the source's summary with exactly the listed marks taken back out is the disposition's summary
                marks = rec["disposition"]["added_marks"]
                self.assertEqual(marks, [f"/summary/{combo}/reused_from", f"/summary/{combo}/points/{corner}/reused_from",
                                         f"/summary/{combo}/ungraded/{corner}/reused_from", "/ungraded_corners/0/reused_from"])
                stripped = json.loads(json.dumps(rec["summary"]))
                stripped[combo].pop("reused_from")
                stripped[combo]["points"][corner].pop("reused_from")
                stripped[combo]["ungraded"][corner].pop("reused_from")
                self.assertEqual(stripped, src["summary"])
                self.assertEqual(rec["summary"][combo]["points"][corner]["reused_from"], of)
                self.assertEqual(rec["ungraded_corners"][0]["reused_from"], of)
                gap = rec["disposition"]["accepted_gap"]
                self.assertEqual((gap["status"], gap["fleet_retry_job"], gap["recorded_as"]), ("nonconverged", GAP["fleet_retry_job"], RECORDED_AS))
                self.assertIn(GAP["diagnostic"], gap["engine_diagnostic"])
                self.assertEqual(gap["corner"], corner)
                self.assertEqual((gap["waveform_end"]["n_rows"], round(gap["waveform_end"]["t_end"], 6)), (435686, 0.005595))
                c = cr.compare(cr.load(of), cr.load(rec["record_id"]), lambda a, b: None,
                               HERE / "netlist-snapshots" / of, HERE / "netlist-snapshots" / rec["record_id"])
                self.assertTrue(c["inputs_equivalent"] and c["dut_identical"], of)
                self.assertEqual((c["changes"], c["six_changed"], c["missing_decks"]), ([], [], []))
                self.assertTrue(all(r["missing"] == {"old": [], "new": []} for r in c["rows"].values()))

    def test_each_committed_disposition_s_decks_are_its_source_s_decks(self):
        for of, (rec,) in self.dispositions().items():
            with self.subTest(of):
                snap = HERE / "netlist-snapshots" / rec["record_id"]
                src = HERE / "netlist-snapshots" / of
                self.assertEqual(sorted(p.name for p in snap.iterdir()), sorted(p.name for p in src.iterdir()))
                for deck in src.iterdir():
                    self.assertEqual((snap / deck.name).read_bytes(), deck.read_bytes(), deck.name)
                    self.assertEqual(hashlib.sha256(deck.read_bytes()).hexdigest(), rec["disposition"]["decks"][deck.name[:-6]])


if __name__ == "__main__":
    unittest.main()
