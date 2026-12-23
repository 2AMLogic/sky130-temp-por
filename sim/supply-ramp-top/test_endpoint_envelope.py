"""Unit tests for the DR-003 endpoint envelope on the assembled bench (issue #616, DR-012).

Pure standard library; no simulation.  Pins the request the `endpoints` subcommand submits
(20 tuples at the campaign's 100 kV/s primary rate, both exact row ids, every bound and its
origin), that the rate campaign's own request builder is untouched by it, the transition
counting on the committed single- and double-release fixtures, the suspect selection and the
endpoint verdict rules.
"""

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
ROWS = ("operating-temperature", "supply")


class EndpointRequestTest(unittest.TestCase):
    def setUp(self):
        self.req = camp.build_endpoint_request(MAN, "batch", 600)
        self.meas = self.req["measurements"]

    def test_declares_exactly_the_twenty_endpoint_tuples_at_the_primary_rate(self):
        c = self.req["corners"]
        self.assertEqual(c["supply_v"], {"vset": [2.97, 3.63]})
        self.assertEqual(c["temperature_c"], [-40.0, 125.0])
        self.assertEqual(c["process"], MAN["corners"]["process"])
        tuples = camp.endpoint_tuples(MAN)
        self.assertEqual(len(tuples), 20)
        self.assertEqual(len(set(tuples)), 20)
        self.assertIn(1e5, MAN["rates"]["primary_v_per_s"])
        self.assertEqual(camp.ENDPOINT_RATE, 1e5)

    def test_the_window_is_the_campaign_observation_window_at_that_rate(self):
        tstop = 3.63 / 1e5 + 15e-3
        self.assertEqual(camp.endpoint_tstop(), tstop)
        self.assertEqual(self.req["analysis"], {"kind": "tran", "args": f"1u {tstop:.9g} 0 5e-06"})
        self.assertEqual(self.req["options"]["timeout_s"], 1500)
        self.assertTrue(self.req["options"]["waveforms"])  # the checker grades the full-resolution trace
        self.assertEqual(self.req["batch"], {"runner_version_check": "warn", "capacity_wait_s": 600})

    def test_every_measurement_is_bounded_and_tagged_for_one_of_the_two_exact_row_ids(self):
        names = [m["name"] for m in self.meas]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual({m["spec_row"] for m in self.meas}, set(ROWS))
        for m in self.meas:
            self.assertIn("limits", m, m["name"])
            self.assertIn("_row_" + camp.ENDPOINT_ROW_TAG[m["spec_row"]], m["name"])
            self.assertEqual(m["spice"].split()[2], m["name"])  # the .meas card is harvested under the klt name
            self.assertIn(m["unit"], ("V", "A"))
        per_row = {r: sorted(m["name"] for m in self.meas if m["spec_row"] == r) for r in ROWS}
        self.assertEqual(len(per_row[ROWS[0]]), len(per_row[ROWS[1]]))
        self.assertEqual({n.replace("_row_operating_temperature", "") for n in per_row[ROWS[0]]}, {n.replace("_row_supply", "") for n in per_row[ROWS[1]]})

    def test_the_release_levels_follow_the_final_supply_and_the_current_bounds_are_numeric(self):
        by = {m["name"]: m for m in self.meas}
        for row, tag in camp.ENDPOINT_ROW_TAG.items():
            self.assertEqual(by[f"resetn_end_row_{tag}"]["limits"], {"min": {"frac_of": "vset", "fraction": 0.8}})
            self.assertEqual(by[f"por_raw_max_row_{tag}"]["limits"], {"min": {"frac_of": "vset", "fraction": 0.5}})
            self.assertEqual(by[f"isup_end_row_{tag}"]["limits"], {"min": 0.0, "exclusive_min": True})
            self.assertEqual(by[f"ibias_end_row_{tag}"]["limits"], {"min": -0.3, "max": 4.13})
            self.assertEqual(by[f"vref_end_row_{tag}"]["limits"], {"min": 1.0, "max": 1.4})
            self.assertEqual(by[f"bias_ok_end_row_{tag}"]["limits"], {"min": 2.0, "max": 3.7})
        self.assertEqual(camp.rc.FRAC_IH, 0.8)
        self.assertEqual(camp.rc.FRAC_MID, 0.5)

    def test_the_shared_core_windows_are_read_from_the_dr009_manifest_not_copied(self):
        dr009 = {m["name"]: m for m in json.loads(camp.DR003_MANIFEST.read_text())["measurements"]}
        checks = {c["key"]: c for c in camp.row_checks(MAN)}
        self.assertEqual(checks["vref_end"]["limits"], {"min": dr009["vref_row_supply"]["min"], "max": dr009["vref_row_supply"]["max"]})
        self.assertEqual(checks["bias_ok_end"]["limits"], {"min": dr009["bias_ok_row_supply"]["min"], "max": dr009["bias_ok_row_supply"]["max"]})
        for c in checks.values():
            self.assertTrue(c["origin"].startswith(("sim/dr003-rows-startup-check/experiment.json", "ramp_checker")), c["key"])

    def test_the_settled_current_is_averaged_over_the_trailing_window_like_the_checker(self):
        m = next(m for m in self.meas if m["name"] == "isup_end_row_supply")
        t_at = camp.endpoint_tstop() - camp.ENDPOINT_END_MARGIN_S
        self.assertEqual(m["spice"], f".meas tran isup_end_row_supply AVG par('-i(bvdd)') FROM={t_at - rc.SETTLE_WINDOW:.9g} TO={t_at:.9g}")

    def test_the_rate_campaign_request_builder_still_emits_untagged_scalars(self):
        req = camp.build_request("netlist.spice", 1e5, MAN, "batch", 0)
        self.assertEqual([m["name"] for m in req["measurements"]], ["vdd_end", "resetn_end", "resetn_max", "por_raw_max", "ibias_end"])
        self.assertTrue(all("spec_row" not in m and "limits" not in m for m in req["measurements"]))
        self.assertEqual(len(req["corners"]["supply_v"]["vset"]), 3)
        self.assertEqual(len(req["corners"]["temperature_c"]), 3)


class TransitionCountingTest(unittest.TestCase):
    """The committed single- and double-release fixtures, graded by the checker the envelope record uses."""

    def _grade(self, name):
        return rc.analyze(rc.load_wave(HERE / "selftest" / name), 3.3, 1e4)

    def test_single_release_counts_one_release_and_no_reassert(self):
        c = self._grade("single_release.wave.json")
        self.assertEqual((c["resetn"]["n_release"], c["resetn"]["n_reassert"], c["resetn"]["n_runt"]), (1, 0, 0))
        self.assertEqual(c["transition_verdict"], "PASS")
        self.assertFalse(c["resetn"]["premature"])

    def test_double_release_is_counted_and_fails_the_transition_check(self):
        c = self._grade("double_release.wave.json")
        self.assertEqual(c["resetn"]["n_release"], 2)
        self.assertIn("repeated_release", c["transition_fail_codes"])
        self.assertEqual(c["transition_verdict"], "FAIL")
        self.assertIn("repeated_release", camp.run_flags({"check": c})["transition_fail_codes"])


class SuspectAndVerdictTest(unittest.TestCase):
    def _pt(self, verdict="PASS", physical=True, codes=(), t_rel=2e-3, klt_failed=()):
        c = {"verdict": verdict, "transition_verdict": "PASS" if not codes else "FAIL", "fail_codes": list(codes) + ([] if physical else ["nonphysical"]),
             "transition_fail_codes": list(codes), "unresolved_reasons": [], "ramp_error_v": 1e-15, "resolution_ok": True, "ramp_ok": True, "max_dt_s": 5e-6, "n_samples": 3000,
             "resetn": {"n_release": 1, "n_reassert": 0, "n_runt": 0, "premature": False, "t_release_s": t_rel},
             "por_raw": {"vdd_at_rise_v": 2.9},
             "physical": {"ok": physical, "isup_end_a": 2e-5, "violations_after_t0": {} if physical else {"v(xdut.xtemp.nb)": {}}, "violations_at_t0": {}}}
        return {"check": c, "outcome": verdict, "klt_status": "pass" if not klt_failed else "fail", "klt_failed": list(klt_failed),
                "measurements": {k: {"value": 1.0} for k in ("resetn_end_row_supply", "por_raw_max_row_supply", "ibias_end_row_supply", "isup_end_row_supply")}}

    def test_suspects_are_every_endpoint_not_clean_on_both_graders(self):
        pts = [{"id": "clean", **self._pt()}, {"id": "nonphys", **self._pt("FAIL", physical=False)},
               {"id": "kltfail", **self._pt(klt_failed=("isup_end_row_supply",))}, {"id": "unres", **self._pt("UNRESOLVED")},
               {"id": "err", "check": None, "outcome": "ERROR", "klt_failed": [], "klt_status": "error", "measurements": {}}]
        self.assertEqual(camp.suspects_of(pts), ["nonphys", "kltfail", "unres", "err"])

    def test_a_nonphysical_base_with_two_agreeing_physical_runs_is_an_artifact(self):
        runs = [{"id": "p__base", "role": "base", **self._pt("FAIL", physical=False)},
                {"id": "p__trtol7", "role": "solver", **self._pt(t_rel=2.00e-3)},
                {"id": "p__tmax1u", "role": "solver", **self._pt(t_rel=2.04e-3)}]
        v, basis, flags = camp.endpoint_verdict(runs)
        self.assertEqual(v, "solver/nonphysical artifact")
        self.assertIn("p__base", basis)
        self.assertFalse(flags["p__base"]["physical"])

    def test_a_transition_failure_on_a_physical_resolved_run_is_a_design_level_failure(self):
        runs = [{"id": "p__base", "role": "base", **self._pt("FAIL", physical=False)},
                {"id": "p__trap", "role": "solver", **self._pt("FAIL", codes=("reassert_after_release",))},
                {"id": "p__tmax1u", "role": "solver", **self._pt()}]
        v, basis, _ = camp.endpoint_verdict(runs)
        self.assertEqual(v, "physical design-level failure")
        self.assertIn("p__trap", basis)

    def test_fewer_than_two_physical_runs_or_a_spread_over_tolerance_is_unresolved(self):
        base = {"id": "p__base", "role": "base", **self._pt("FAIL", physical=False)}
        self.assertEqual(camp.endpoint_verdict([base, {"id": "p__trap", "role": "solver", **self._pt()}])[0], "unresolved")
        wide = [base, {"id": "a", "role": "solver", **self._pt(t_rel=2.0e-3)}, {"id": "b", "role": "solver", **self._pt(t_rel=2.2e-3)}]
        v, basis, _ = camp.endpoint_verdict(wide)
        self.assertEqual(v, "unresolved")
        self.assertIn("disagree", basis)

    def test_a_clean_base_and_one_agreeing_solver_run_is_a_physical_single_release(self):
        runs = [{"id": "p__base", "role": "base", **self._pt()}, {"id": "p__trap", "role": "solver", **self._pt()}]
        self.assertEqual(camp.endpoint_verdict(runs)[0], "physical, single clean release")

    def test_a_run_without_a_gradeable_waveform_never_counts_as_physical(self):
        runs = [{"id": "p__base", "role": "base", **self._pt("FAIL", physical=False)},
                {"id": "p__x", "role": "solver", "check": None, "outcome": "ERROR", "error_class": "timeout"}]
        self.assertEqual(camp.endpoint_verdict(runs)[0], "unresolved")


class SolverRequestTest(unittest.TestCase):
    def test_every_declared_solver_variant_but_base_is_offered_and_only_adds_an_options_card(self):
        v = camp.solver_variants(MAN)
        self.assertNotIn("base", v)
        self.assertEqual(set(v), set(MAN["reassert_diagnosis"]["variants"]) - {"base"})
        base = "A\n.control\n.endc\n" + camp.DUT_SPLICE_MARKER + "\nX1 a b c\n.ends\n"
        for name, var in v.items():
            deck = camp.solver_deck(base, var)
            self.assertEqual(deck.split(camp.DUT_SPLICE_MARKER)[1], base.split(camp.DUT_SPLICE_MARKER)[1], name)
            self.assertEqual(deck.count(".options " + var["options"]) if var.get("options") else deck.count(".options "), 1 if var.get("options") else 0, name)
            if var.get("tmax_s") and not var.get("options"):
                self.assertEqual(deck, base)  # a time-step-only variant changes the request, never the deck

    def test_the_solver_request_is_the_endpoint_request_narrowed_to_one_point(self):
        point = {"process": "fs", "temperature_c": 125.0, "supply_v": 3.63}
        whole = camp.build_endpoint_request(MAN, "batch", 0)
        for name, var in camp.solver_variants(MAN).items():
            req = camp.solver_request(MAN, point, var)
            self.assertEqual(req["corners"], {"process": ["fs"], "supply_v": {"vset": [3.63]}, "temperature_c": [125.0]})
            self.assertEqual(req["measurements"], whole["measurements"], name)
            self.assertEqual(req["analysis"]["args"].split()[-1], f"{var.get('tmax_s', camp.TMAX_S):.3g}", name)


class RecordShapeTest(unittest.TestCase):
    def test_summary_counts_and_the_record_render(self):
        mk = SuspectAndVerdictTest()._pt
        pts = [{"id": "a", **mk()}, {"id": "b", **mk("FAIL", physical=False)}]
        s = camp.summarize_points(pts)
        self.assertEqual((s["n"], s["outcome"], s["nonphysical"]), (2, {"PASS": 1, "FAIL": 1}, 1))
        rec = {"record_id": "r", "reading": {"decision_record": "d", "claim": "c"}, "experiment": {"slug": "s", "title": "t", "provenance": "schematic", "provenance_source": "p"},
               "pdk": {"variant": "v", "installed_commit": "i", "matches_pin": True, "lib_file": "l"}, "tools": {"ngspice": "n", "xschem": "x", "platform": "p", "fleet_runner_klt": "0.10.0", "fleet_ngspice": "ngspice-47", "klt_client": "k"},
               "git": {"sha": "s", "branch": "b", "dirty": False}, "stimulus": camp.endpoint_stimulus(MAN), "reconciliation": {"returned": 2, "missing": [], "unexpected": [], "request_outcome": "ok", "klt_graded_the_bounds": True},
               "envelope": {"status": "fail", "measurements_with_limits": 12, "measurements_declared": 12, "checked_bounds": 18, "unrecognized_limit_keys": [], "corner_count": 2, "passed": 1, "failed": 1, "errored": 0, "inconclusive": 0, "diagnostic_counts": {}, "measurements": []},
               "corner_axes": camp.endpoint_corner_axes(MAN), "n_tuples": 20, "expected_sequence": camp.endpoint_expected_sequence(), "checks": [{k: v for k, v in c.items() if k != "spice"} for c in camp.row_checks(MAN)],
               "points": pts, "summary": s, "physical_coverage": {"endpoints": 20, "clean_pass_both_graders": 1, "outside_physical_coverage": ["b"]}, "absent_coverage": camp.ENDPOINT_ABSENT,
               "links": {"request": "q"}, "timestamp": "t", "author": "a", "supersedes": None}
        md = camp.render_endpoint_md(rec)
        self.assertIn("klt graded the declared bounds**: yes", md)
        self.assertIn("| a | pass | PASS | PASS |", md)
        self.assertIn("| b | pass | FAIL | PASS |", md)
        self.assertIn("NONPHYSICAL", md)
        self.assertIn("DR-012", md)


if __name__ == "__main__":
    unittest.main()
