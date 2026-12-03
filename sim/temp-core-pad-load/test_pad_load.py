#!/usr/bin/env python3
"""Unit tests for sim/temp-core-pad-load/run_pad_load.py (issue #598).

Stdlib only: no SPICE, no PDK, no fleet, no records written.  The request shape (every
PTAT/CTAT pad voltage tagged `sensor-output` and unlimited, every guard limited and
untagged), the corner-to-case mapping, the signed-change arithmetic against the reference,
the source-resistance derivation, the capacitive-lag summary and the fleet-PDK provenance
are each driven on synthetic klt corners.

Run: python3 -I sim/temp-core-pad-load/test_pad_load.py
"""
from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO_ROOT / "sim" / "bin"))
import run_pad_load as rpl  # noqa: E402
import sim_common  # noqa: E402

MAN = rpl.load_manifest()
TAGS = [rpl.time_tag(t) for t in MAN["sample_times_s"]]
ST = TAGS[-1]
PIN = {"open_pdks_commit": "c" * 40}
RUNNER_STAMP = "open_pdks " + "c" * 40
CLIENT_STAMP = "open_pdks " + "9" * 40


def corner(case_id: str, ptat: float | None = 1.4, ctat: float | None = 0.65, **over) -> dict:
    """A klt corner echoing one case's parameter row, with every measurement extracted.

    `ptat` / `ctat` are the flat pad voltages at every sample time.  A keyword named after a
    measurement overrides it: a bare value (including None for "not extracted"), or a
    `(value, status)` pair; `status=` overrides the corner's own status."""
    case = next(c for c in MAN["cases"] if c["id"] == case_id)
    vals = {f"ptat_{tag}": ptat for tag in TAGS} | {f"ctat_{tag}": ctat for tag in TAGS} | {name: 1.0 for name in rpl.GUARD_NAMES}
    ms = []
    for name, v in vals.items():
        m = {"name": name, "value": v, "status": "pass"}
        if name in over:
            o = over[name]
            if isinstance(o, tuple):
                m["value"], m["status"] = o
            else:
                m["value"] = o
        if name.startswith(("ptat_", "ctat_")):
            m.update(unit="V", spec_row=rpl.SPEC_ROW)
        ms.append(m)
    return {"corner_id": f"tt/novdd/27C/params:{case_id}", "status": over.get("status", "pass"), "runtime_s": 1.0,
            "diagnostics": [], "params": over.get("params", rpl.case_params(case)), "measurements": ms}


def result(case_id: str, ptat: float, ctat: float, **kw) -> dict:
    case = next(c for c in MAN["cases"] if c["id"] == case_id)
    c = corner(case_id, ptat, ctat, **kw)
    return rpl.parse_corner(c, case, MAN)


def report(remote: dict | None, corners: list[dict], client: dict | None = {"version": CLIENT_STAMP}) -> dict:
    rep = {"status": "ok", "corner_count": len(corners), "corners": corners,
           "environment": {"engine": "ngspice", "engine_version": "47", "remote": remote or {}}}
    if client is not None:
        rep["provenance"] = {"pdk": client}
    return rep


def remote_with(stamp: str | None) -> dict:
    r = {"job_id": "klt-sim-x", "instance_type": "c7a.2xlarge", "lifecycle": "spot", "state": "SUCCEEDED",
         "runner_klt_version": "0.10.1", "client_klt_version": "0.10.1", "elapsed_seconds": 1}
    if stamp is not None:
        r["worker_environment"] = {"pdk": {"variant": "sky130A", "stamp_text": stamp}}
    return r


class RequestShapeTest(unittest.TestCase):
    """The envelope tags what #599 will cite and grades nothing against the row."""

    def test_every_pad_voltage_is_tagged_unlimited_and_in_volts(self):
        req = rpl.build_request(MAN, "batch", MAN["cases"], 600, 1800)
        tagged = [m for m in req["measurements"] if m.get("spec_row") == "sensor-output"]
        self.assertEqual(len(tagged), 2 * len(MAN["sample_times_s"]))
        self.assertEqual({m["name"].split("_")[0] for m in tagged}, set(rpl.PADS))
        for m in tagged:
            self.assertEqual(m["unit"], "V")
            self.assertNotIn("limits", m)
            self.assertIn(f"FIND v({m['name'].split('_')[0]}) AT=", m["spice"])
            self.assertTrue(m["spice"].startswith(".meas tran "))

    def test_every_guard_is_limited_and_untagged(self):
        req = rpl.build_request(MAN, "batch", MAN["cases"], 600, 1800)
        guards = [m for m in req["measurements"] if m["name"] in rpl.GUARD_NAMES]
        self.assertEqual(len(guards), len(rpl.GUARD_NAMES))
        win = MAN["operating_point_guards"]
        for name, _expr, _unit, key in rpl.GUARDS:
            g = next(m for m in guards if m["name"] == name)
            self.assertNotIn("spec_row", g)
            self.assertEqual((g["limits"]["min"], g["limits"]["max"]), tuple(win[key]))

    def test_no_measurement_is_both_tagged_and_limited(self):
        req = rpl.build_request(MAN, "batch", MAN["cases"], 600, 1800)
        self.assertEqual([m["name"] for m in req["measurements"] if "spec_row" in m and "limits" in m], [])

    def test_one_parameter_row_per_case_in_case_order(self):
        req = rpl.build_request(MAN, "batch", MAN["cases"], 600, 1800)
        want = [rpl.case_params(c) for c in MAN["cases"]]
        for p in rpl.PARAMS:
            self.assertEqual(req["corners"]["params"][p], [w[p] for w in want])
        self.assertEqual(len({json.dumps(w, sort_keys=True) for w in want}), len(want), "duplicate parameter rows are refused by klt")
        self.assertEqual(req["corners"]["process"], ["tt"])
        self.assertEqual(req["corners"]["temperature_c"], [27])
        self.assertEqual(req["analysis"], {"kind": "tran", "args": "10u 10m uic"})

    def test_the_capacity_wait_is_the_one_the_flag_carries(self):
        self.assertEqual(rpl.build_request(MAN, "batch", MAN["cases"], 600, 1800)["batch"]["capacity_wait_s"], 600)
        self.assertNotIn("capacity_wait_s", rpl.build_request(MAN, "batch", MAN["cases"], 0, 1800)["batch"])
        self.assertNotIn("batch", rpl.build_request(MAN, "local", MAN["cases"][:1], 0, 1800))

    def test_the_waveform_save_set_covers_every_signal_a_measurement_reads(self):
        req = rpl.build_request(MAN, "batch", MAN["cases"], 600, 1800)
        self.assertTrue(req["options"]["waveforms"])
        for _name, expr, *_ in rpl.GUARDS:
            for sig in ("v(ptat)", "v(ctat)", "v(xdut.na)", "v(xdut.nb)", "i(v1)", "v(bias_ok)"):
                if sig in expr:
                    self.assertIn(sig, req["options"]["save_vectors"], f"{expr} reads {sig}")


class DeckTest(unittest.TestCase):
    def test_the_bench_carries_the_startup_stimulus_both_cells_and_the_four_loads(self):
        deck = rpl.build_deck(MAN)
        lines = deck.splitlines()
        self.assertTrue(lines[0].startswith("*"), "a netlist body must not start with a title line")
        self.assertIn("V1 VDD 0 PWL(0 0 'tramp' 'vsup' 'tstop' 'vsup')", lines)
        self.assertIn("XBIAS VDD 0 IBIAS VREF BIAS_OK bias_core", lines)
        self.assertIn("XDUT VDD 0 IBIAS VDD PTAT CTAT temp_core", lines)
        for pad, r, c in (("PTAT", "RPTAT", "CPTAT"), ("CTAT", "RCTAT", "CCTAT")):
            self.assertIn(f"{r} {pad} 0 {{r{pad.lower()}}}", lines)
            self.assertIn(f"{c} {pad} 0 {{c{pad.lower()}}}", lines)
        self.assertEqual(lines.count(".end"), 1)
        self.assertTrue(lines[-1] == ".end", "the deck closes with exactly one .end")

    def test_every_swept_parameter_is_declared_at_the_top_level(self):
        deck = rpl.build_deck(MAN)
        declared = [tok.split("=")[0] for ln in deck.splitlines() if ln.startswith(".param ") for tok in ln.split()[1:]]
        for p in rpl.PARAMS:
            self.assertIn(p, declared, f"corners.params needs a top-level .param {p}")

    def test_the_committed_cells_are_spliced_unchanged(self):
        deck = rpl.build_deck(MAN)
        for n in ("bias_core", "temp_core"):
            body = sim_common.drop_end((REPO_ROOT / "design" / "netlist" / f"{n}.spice").read_text())
            self.assertIn(body, deck)

    def test_the_precision_settings_ride_in_the_netlist(self):
        deck = rpl.build_deck(MAN)
        self.assertIn("set measureprec=7", deck)
        self.assertIn("set numdgt=7", deck)
        self.assertIn("set ng_nomodcheck", deck)


class CornerToCaseTest(unittest.TestCase):
    def test_a_corner_is_mapped_by_its_echoed_parameter_row(self):
        for case in MAN["cases"]:
            self.assertIs(rpl.case_for_corner(corner(case["id"]), MAN["cases"]), case)

    def test_a_corner_echoing_no_known_row_is_not_attributed(self):
        stranger = corner("ref", params={"rptat": 1e7, "cptat": 0, "rctat": 1e12, "cctat": 0})
        self.assertIsNone(rpl.case_for_corner(stranger, MAN["cases"]))
        self.assertIsNone(rpl.case_for_corner(corner("ref", params={}), MAN["cases"]))


class UsableOperatingPointTest(unittest.TestCase):
    """An unusable operating point is kept and named, never read as a value."""

    def test_a_clean_corner_is_usable(self):
        r = result("ref", 1.4140905, 0.65826128)
        self.assertTrue(r["op_usable"])
        self.assertEqual(r["unusable_reasons"], [])
        self.assertEqual(r["v"]["ptat"][ST], 1.4140905)
        self.assertEqual(r["v"]["ctat"]["100u"], 0.65826128)

    def test_an_errored_corner_is_unusable_with_klt_status_named(self):
        r = result("ptat_1g", None, None, status="error")
        self.assertFalse(r["op_usable"])
        self.assertIn("klt corner status error", r["unusable_reasons"])
        self.assertIn("ptat_10m not extracted", r["unusable_reasons"])
        self.assertIsNone(r["v"]["ptat"][ST])

    def test_one_unextracted_sample_makes_the_case_unusable(self):
        r = result("ptat_1g", 1.4095962, 0.65826128, **{"ptat_150u": None})
        self.assertFalse(r["op_usable"])
        self.assertEqual(r["unusable_reasons"], ["ptat_150u not extracted"])

    def test_a_failing_guard_makes_the_case_unusable_and_names_the_window(self):
        r = result("ptat_1g", 1.4095962, 0.65826128, guard_isup=(-1e-5, "fail"))
        self.assertFalse(r["op_usable"])
        self.assertTrue(any("guard_isup guard fail" in why for why in r["unusable_reasons"]))
        self.assertEqual(r["guards"]["guard_isup"], {"value": -1e-5, "status": "fail"})

    def test_a_missing_case_has_no_numbers_and_says_so(self):
        r = rpl.missing_case(MAN["cases"][3], MAN)
        self.assertEqual(r["klt_status"], "missing")
        self.assertFalse(r["op_usable"])
        self.assertIsNone(r["v"]["ptat"][ST])
        self.assertEqual(r["unusable_reasons"], ["no corner in the report for this case"])


class CompareTest(unittest.TestCase):
    """Signed change against the reference at the same operating point."""

    def setUp(self):
        self.ref = result("ref", 1.4140905, 0.65826128)
        self.one_g = result("ptat_1g", 1.4095962, 0.65826128)
        self.hundred_m = result("ptat_100m", 1.3703587, 0.65826128)
        self.ctat_m = result("ctat_100m", 1.4140905, 0.6575171)
        self.both = result("both_100m", 1.3703587, 0.6575171)
        self.cap = result("cap_10p", 1.4140905, 0.65826128, **{"ptat_100u": 0.78846854, "ptat_120u": 1.0669987, "ptat_150u": 1.2749375,
                                                                 "ptat_200u": 1.3843602, "ptat_300u": 1.4127382, "ptat_500u": 1.4140877})
        self.results = [self.ref, self.one_g, self.hundred_m, self.ctat_m, self.both, self.cap]

    def test_the_fractional_change_is_signed_and_relative_to_the_reference(self):
        cmp = rpl.compare(self.results, MAN)
        e = cmp["per_case"]["ptat_1g"]
        self.assertTrue(e["compared"])
        self.assertAlmostEqual(e["ptat"][ST]["dv"], 1.4095962 - 1.4140905, places=12)
        self.assertAlmostEqual(e["ptat"][ST]["frac"], (1.4095962 - 1.4140905) / 1.4140905, places=12)
        self.assertLess(e["ptat"][ST]["frac"], 0, "a load pulls the pad down: the sign is negative")
        self.assertEqual(e["ctat"][ST]["dv"], 0.0, "PTAT loading leaves CTAT untouched in this fixture")
        self.assertEqual(e["ptat"][ST]["v_ref"], 1.4140905)
        self.assertEqual(e["ptat"][ST]["v"], 1.4095962)

    def test_the_reference_entry_carries_no_numbers(self):
        cmp = rpl.compare(self.results, MAN)
        self.assertEqual(cmp["per_case"]["ref"], {"op_usable": True, "unusable_reasons": []})
        self.assertEqual(cmp["reference"], "ref")
        self.assertEqual(cmp["settled_tag"], ST)

    def test_source_resistance_is_derived_from_the_case_that_loads_one_pad_alone(self):
        cmp = rpl.compare(self.results, MAN)
        rs1 = cmp["per_case"]["ptat_1g"]["rs_ptat_ohm"]
        rs2 = cmp["per_case"]["ptat_100m"]["rs_ptat_ohm"]
        self.assertAlmostEqual(rs1, 1e9 * (1.4140905 / 1.4095962 - 1), places=3)
        self.assertAlmostEqual(rs2, 1e8 * (1.4140905 / 1.3703587 - 1), places=3)
        self.assertLess(abs(rs1 - rs2) / rs2, 0.02, "two loads on the same pad give the same source resistance")
        self.assertAlmostEqual(rpl.source_resistance(cmp, "ptat"), rs2)
        self.assertAlmostEqual(cmp["per_case"]["ctat_100m"]["riso_ctat_ohm"], 1e8 * (0.65826128 / 0.6575171 - 1), places=6)

    def test_a_case_that_loads_both_pads_yields_no_source_resistance(self):
        cmp = rpl.compare(self.results, MAN)
        e = cmp["per_case"]["both_100m"]
        self.assertTrue(e["compared"])
        self.assertNotIn("rs_ptat_ohm", e)
        self.assertNotIn("riso_ctat_ohm", e)
        self.assertAlmostEqual(e["ptat"][ST]["frac"], (1.3703587 - 1.4140905) / 1.4140905, places=12)

    def test_a_capacitive_case_gets_a_lag_summary_whatever_the_other_pad_carries(self):
        cmp = rpl.compare(self.results, MAN)
        e = cmp["per_case"]["cap_10p"]
        for pad in rpl.PADS:
            self.assertIn(f"cap_{pad}", e, "both pads carry the capacitor in this case")
            self.assertEqual(e[f"cap_{pad}"]["c_f"], 1e-11)
        c = e["cap_ptat"]
        self.assertAlmostEqual(c["max_abs_dv_v"], 1.4140905 - 0.78846854, places=12)
        self.assertAlmostEqual(e["ptat"]["100u"]["dv"], 0.78846854 - 1.4140905, places=12)
        # outside the 1 mV band at 300 us (dV = -1.35 mV), inside from 500 us on
        self.assertEqual(c["first_settled_sample_s"], 0.0005)
        self.assertNotIn("rs_ptat_ohm", e, "the resistance equals the reference's, so no source resistance")

    def test_first_settled_sample_is_the_sample_after_the_last_one_outside_the_band(self):
        times = MAN["sample_times_s"]
        self.assertEqual(rpl.first_settled_sample([-9e-3, -2e-3, -0.2e-3, -1e-6, 0.0], times), times[2])
        self.assertEqual(rpl.first_settled_sample([-0.1e-3, -1e-6, 0.0], times), times[0])
        self.assertIsNone(rpl.first_settled_sample([-9e-3, -2e-3, -5e-3], times), "never inside the band")
        self.assertEqual(rpl.first_settled_sample([None, -2e-3, -1e-6], times), times[2], "a None is outside the band")

    def test_a_case_with_an_unusable_operating_point_is_compared_with_nothing(self):
        bad = result("ptat_1g", 1.4095962, 0.65826128, guard_na_nb_diff=(0.5, "fail"))
        cmp = rpl.compare([self.ref, bad], MAN)
        e = cmp["per_case"]["ptat_1g"]
        self.assertFalse(e["compared"])
        self.assertTrue(e["why"].startswith("this case's operating point unusable: "), e["why"])
        self.assertNotIn("ptat", e)

    def test_nothing_is_compared_when_the_reference_itself_is_unusable(self):
        bad_ref = result("ref", 1e8, 1e8, status="error")
        cmp = rpl.compare([bad_ref, self.one_g], MAN)
        self.assertFalse(cmp["per_case"]["ptat_1g"]["compared"])
        self.assertEqual(cmp["per_case"]["ptat_1g"]["why"], "reference operating point unusable")

    def test_nothing_is_compared_when_the_reference_is_absent(self):
        cmp = rpl.compare([self.one_g, self.hundred_m], MAN)
        self.assertEqual(cmp["per_case"]["ptat_1g"]["why"], "reference case missing from the report")


class VerdictTest(unittest.TestCase):
    def test_the_verdict_says_informational_and_names_unusable_cases(self):
        good = result("ref", 1.4140905, 0.65826128)
        bad = result("ptat_1g", None, None, status="error")
        v = rpl.verdict([good, bad], rpl.compare([good, bad], MAN), MAN)
        self.assertIn("INFORMATIONAL", v)
        self.assertIn("No limit is graded", v)
        self.assertIn("usable in 1 of 2 cases", v)
        self.assertIn("unusable: ptat_1g", v)
        self.assertIn("`ptat_1g`: not compared", v)

    def test_a_compared_case_quotes_its_signed_changes(self):
        good = result("ref", 1.4140905, 0.65826128)
        one = result("ptat_1g", 1.4095962, 0.65826128)
        v = rpl.verdict([good, one], rpl.compare([good, one], MAN), MAN)
        self.assertIn("usable in 2 of 2 cases", v)
        self.assertIn("-3.178e-03", v)
        self.assertIn("-4.494 mV", v)

    def test_an_unusable_reference_is_said_outright(self):
        bad_ref = result("ref", 1e8, 1e8, status="error")
        v = rpl.verdict([bad_ref], rpl.compare([bad_ref], MAN), MAN)
        self.assertIn("no loading change is reported", v)


class FleetProvenanceTest(unittest.TestCase):
    """The fleet PDK is the runner's stamp, in three states against the pin."""

    FLEET_KEYS = ("fleet_pdk", "fleet_pdk_jobs", "fleet_pdk_reporting", "fleet_matches_pin")

    def fields(self, rep: dict) -> dict:
        return {k: v for k, v in rpl.observed_provenance(rep, PIN).items()}

    def test_the_runner_stamp_is_what_is_recorded_never_the_clients(self):
        f = self.fields(report(remote_with(RUNNER_STAMP), [corner("ref")]))
        self.assertEqual(f["fleet_pdk"], RUNNER_STAMP)
        self.assertEqual((f["fleet_pdk_jobs"], f["fleet_pdk_reporting"]), (1, 1))
        self.assertEqual(f["fleet_matches_pin"], "match")
        self.assertNotIn(CLIENT_STAMP, str(f))

    def test_no_stamp_is_unknown_and_not_reported_not_a_mismatch(self):
        f = self.fields(report(remote_with(None), [corner("ref")]))
        self.assertEqual(f["fleet_pdk"], "unknown")
        self.assertEqual((f["fleet_pdk_jobs"], f["fleet_pdk_reporting"]), (1, 0))
        self.assertEqual(f["fleet_matches_pin"], "not-reported")

    def test_a_different_build_is_a_mismatch(self):
        f = self.fields(report(remote_with("open_pdks " + "d" * 40), [corner("ref")]))
        self.assertEqual(f["fleet_matches_pin"], "mismatch")

    def test_no_report_is_no_job(self):
        f = self.fields(report({}, []))
        self.assertEqual((f["fleet_pdk_jobs"], f["fleet_pdk_reporting"]), (0, 0))
        self.assertEqual(f["fleet_matches_pin"], "not-reported")


class RecordRenderTest(unittest.TestCase):
    """The record closes through the shared trailer helper and renders no None into a number cell."""

    def rec(self) -> dict:
        results = [result("ref", 1.4140905, 0.65826128), result("ptat_1g", 1.4095962, 0.65826128),
                   result("ptat_100m", 1.3703587, 0.65826128),
                   result("cap_10p", 1.4140905, 0.65826128, **{"ptat_100u": 0.78846854, "ptat_300u": 1.4127382, "ptat_500u": 1.4140877}),
                   rpl.missing_case(MAN["cases"][3], MAN)]
        cmp = rpl.compare(results, MAN)
        return {"record_id": "20261203-000000-abcdef1", "experiment": {"title": "t", "claim": "c", "provenance": "schematic", "provenance_source": "x",
                "statistical_convention": "N/A"}, "experiment_manifest": MAN,
                "pdk": {"variant": "sky130A", "installed_commit": "c" * 40, "matches_pin": True, "lib_file": "l"},
                "tools": {"ngspice": "ngspice-42", "xschem": "xschem 3.4.7", "platform": "Linux", "klt_client": "klt 0.10.1",
                          "fleet_runner_klt": "0.10.1", "fleet_ngspice": "ngspice-47"},
                "fleet": rpl.observed_provenance(report(remote_with(RUNNER_STAMP), []), PIN),
                "backend": "batch", "git": {"sha": "abc", "branch": "feature/issue-598", "dirty": False},
                "batch": {"job_id": "klt-sim-x", "lifecycle": "spot", "instance_type": "c7a.2xlarge", "state": "SUCCEEDED",
                          "outcome": "ok", "corner_count": 9, "capacity_wait_s": 600.0, "failed_earlier_attempts": []},
                "cases": results, "comparison": cmp, "verdict": rpl.verdict(results, cmp, MAN),
                "links": {"json": "sim/temp-core-pad-load/records/r.json", "record": "sim/temp-core-pad-load/records/r.md",
                          "artifact_manifest": "manifests/artifacts/m.json", "artifact_summary": "manifests/artifacts/m.md"},
                "timestamp": "2026-12-03T00:00:00Z", "author": "ci@loom.test", "supersedes": None}

    def test_the_record_closes_with_the_canonical_trailer(self):
        text = rpl.render_md(self.rec())
        self.assertTrue(text.endswith(f"{sim_common.RECORD_APPEND_ONLY}\n"))
        self.assertEqual(text.count(sim_common.RECORD_APPEND_ONLY), 1)
        self.assertIn("Written by `sim/temp-core-pad-load/run_pad_load.py`. ", text)
        self.assertIn("- **Supersedes**: (none)", text)
        self.assertIn("`pdk.fleet_matches_pin`", text, "the fleet sentence is the shared renderer's")

    def test_sorted_json_round_trip_preserves_guard_columns(self):
        rec = self.rec()
        rec["cases"].append(result("both_100m", 4.974, 0.6569, status="fail",
                                   guard_ptat=(4.974, "fail"), guard_isup=(-0.00622, "fail")))
        rec["comparison"] = rpl.compare(rec["cases"], MAN)
        twin = json.loads(json.dumps(rec, sort_keys=True))
        lines = rpl.render_md(twin).splitlines()
        header = next(line for line in lines if line.startswith("| case | klt status |"))
        row = next(line for line in lines if line.startswith("| `both_100m` | fail |"))
        cells = zip(header.strip("| ").split(" | "), row.strip("| ").split(" | "))
        failed = {name: value for name, value in cells if value.endswith(" fail")}
        self.assertEqual(failed, {"guard_ptat": "4.974 fail", "guard_isup": "-0.00622 fail"})

    def test_every_case_and_the_missing_one_appear(self):
        text = rpl.render_md(self.rec())
        for r in self.rec()["cases"]:
            self.assertIn(f"| `{r['id']}`", text)
        self.assertIn("no corner in the report for this case", text)
        self.assertIn("cap_10p", text)
        self.assertIn("Rsource", text)
        self.assertNotIn("None", text)
        self.assertIsNone(re.search(r"\bnan\b", text), "no NaN leaked into a cell")


if __name__ == "__main__":
    unittest.main()
