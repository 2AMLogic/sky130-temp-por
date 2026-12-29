"""Tests for the endpoint retry and discharged-start runs (issue #810).  Pure standard library; no simulation."""

import copy
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "bin"))

import run_ramp_campaign as camp  # noqa: E402
import ramp_checker as rc  # noqa: E402

MAN = camp.sim_common.load_manifest(camp.MANIFEST)
SPEC = MAN["endpoint_retry"]
CASES = {c["id"]: c for c in camp.retry_cases(MAN, 600)}
DECK = (camp.REPO_ROOT / SPEC["deck"]).read_text()
DISCHARGED = [c for c in CASES.values() if c["variant"] == "discharged-start"]


def _record(rid):
    return json.loads((HERE / "records" / f"{rid}.json").read_text())


class MatrixTest(unittest.TestCase):
    def test_retried_cells_are_exactly_the_refused_cells_of_the_four_unresolved_endpoints(self):
        solver = _record(SPEC["solver_record"])
        unresolved = {p for p, v in solver["verdicts"].items() if v["verdict"] == "unresolved"}
        refused = {c["id"] for c in solver["cases"] if c["point"] in unresolved and c.get("check") is None}
        self.assertEqual({c["id"] for c in CASES.values() if c["variant"] != "discharged-start"}, refused)
        self.assertEqual({c["point"] for c in DISCHARGED}, unresolved | set(SPEC["reference_endpoints"]))

    def test_the_reference_endpoints_already_pass(self):
        base = {p["id"]: p for p in _record(SPEC["endpoint_record"])["points"]}
        for p in SPEC["reference_endpoints"]:
            self.assertEqual((base[p]["outcome"], base[p]["check"]["physical"]["ok"]), ("PASS", True), p)

    def test_the_discharged_variant_is_not_part_of_the_reassert_diagnosis(self):
        self.assertNotIn("discharged-start", MAN["reassert_diagnosis"]["variants"])


class DischargedStartTest(unittest.TestCase):
    def test_the_request_starts_the_transient_discharged_and_keeps_the_committed_circuit(self):
        self.assertEqual(len(DISCHARGED), 6)
        for c in DISCHARGED:
            self.assertEqual(c["request"]["analysis"], {"kind": "tran", "args": f"1u {camp.endpoint_tstop():.9g} 0 5e-06 uic"}, c["id"])
            self.assertEqual(c["deck"], DECK, c["id"])  # byte-for-byte the committed deck
            self.assertNotRegex(c["deck"], r"(?mi)^\s*\.ic\b")  # no node is preset away from 0 V
            self.assertIn("min(v(VSETN), {rate}*time)", c["deck"])  # the supply is 0 V at t = 0

    def test_no_other_variant_adds_uic(self):
        for c in CASES.values():
            if c["variant"] != "discharged-start":
                self.assertNotIn("uic", c["request"]["analysis"]["args"], c["id"])

    def test_a_deck_that_does_not_hash_as_declared_is_refused(self):
        man = copy.deepcopy(MAN)
        man["endpoint_retry"]["deck_sha256"] = "0" * 64
        with self.assertRaises(SystemExit):
            camp.retry_cases(man)
    def test_an_undeclared_endpoint_in_cells_is_named(self):
        man = copy.deepcopy(MAN)
        man["endpoint_retry"]["cells"]["tt_-40c_2.79v"] = ["trtol7"]
        with self.assertRaisesRegex(SystemExit, r"tt_-40c_2\.79v"):
            camp.retry_cases(man)


def _wave_run(ptat_bad_after_t0: bool) -> dict:
    """The committed single-release fixture dressed as a discharged-start run, with PTAT added."""
    wave = rc.load_wave(HERE / "selftest" / "single_release.wave.json")
    vf = 3.3
    n = len(wave["time"])
    wave["v(ptat)"] = [0.5] * n
    if ptat_bad_after_t0:
        wave["v(ptat)"][n // 2] = vf + 1.5
    check = rc.analyze(wave, vf, 1e4)
    return {"id": "p__discharged-start", "role": "solver", "check": check, "outcome": check["verdict"]}


class NegativeControlTest(unittest.TestCase):
    def test_ptat_outside_the_window_after_t0_is_still_nonphysical(self):
        good, bad = _wave_run(False), _wave_run(True)
        self.assertTrue(camp.run_flags(good)["physical"])
        f = camp.run_flags(bad)
        self.assertFalse(f["physical"])
        self.assertIn("v(ptat)", f["violations"])
        base = {**good, "id": "p__base", "role": "base"}
        self.assertEqual(camp.endpoint_verdict([base, bad])[0], "unresolved")


class MergeTest(unittest.TestCase):
    def test_a_new_run_replaces_a_refused_cell_but_never_a_graded_one(self):
        refused = {"id": "p__trap", "role": "solver", "check": None}
        new = {**_wave_run(False), "id": "p__trap"}
        runs = {r["id"]: r for r in camp.merge_runs("p", {"check": new["check"], "outcome": "PASS"}, [refused], [new])}
        self.assertEqual((runs["p__trap"]["source"], runs["p__base"]["role"]), ("new", "base"))
        with self.assertRaises(SystemExit):
            camp.merge_runs("p", {}, [new], [new])

    def test_release_comparison_uses_the_five_percent_band(self):
        run = _wave_run(False)
        t = run["check"]["resetn"]["t_release_s"]
        ref = lambda x: {"check": {"resetn": {"t_release_s": x}}}
        self.assertTrue(camp.release_comparison(ref(t * 1.01), run)["agrees"])
        self.assertFalse(camp.release_comparison(ref(t * 1.2), run)["agrees"])
        self.assertIsNone(camp.release_comparison(ref(t), {"id": "x", "check": None})["agrees"])
    def test_a_second_discharged_run_for_an_endpoint_is_refused_not_overwritten(self):
        run = {**_wave_run(False), "point": "p", "variant": "discharged-start"}
        base = [{"id": "p", "check": run["check"]}]
        self.assertEqual(list(camp.discharged_comparisons(base, [run])), ["p"])
        with self.assertRaises(SystemExit):
            camp.discharged_comparisons(base, [run, run])


if __name__ == "__main__":
    unittest.main()
