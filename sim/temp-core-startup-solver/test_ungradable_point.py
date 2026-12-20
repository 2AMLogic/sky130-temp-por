#!/usr/bin/env python3
"""A corner that ran but produced no usable waveform is graded, not crashed on (issue #675).

Under the re-qualified pin the fleet returned `reltol 2e-4` corners whose raw waveform is
gigabytes and whose JSON waveform is absent.  `load_results()` used to hand `None` to
`load_wave()` -- a `TypeError` outside its except -- so one such corner aborted the whole
record.  It is now a `nonconverged` point that names what klt reported, and the per-point
verdict says "produced no usable waveform" instead of calling it a failure without the
non-physical signature.

Stdlib only: no SPICE, no PDK, no fleet, no record written.

Run: python3 -I sim/temp-core-startup-solver/test_ungradable_point.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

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
        self.assertIn("no waveform artifact (klt status pass, raw 3175479697 bytes)", pts[POINT]["reason"])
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


if __name__ == "__main__":
    unittest.main()
