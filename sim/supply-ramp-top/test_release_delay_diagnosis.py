#!/usr/bin/env python3
"""Matrix, input-shape, comparison and attribution-rule tests for run_release_delay_diagnosis.py
(issue #710). Stdlib only, no SPICE, no PDK, no fleet.

Run: python3 -I sim/supply-ramp-top/test_release_delay_diagnosis.py
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_release_delay_diagnosis as rd  # noqa: E402

PRED, SUCC = 0.003741605192464135, 0.004697676886760329


def check(delay, physical=False, resolved=True, n_release=1, n_reassert=0, transition_verdict=None):
    return {"release_delay_s": delay, "resolution_ok": resolved, "transition_verdict": transition_verdict or ("PASS" if resolved else "UNRESOLVED"), "ramp_ok": resolved, "n_samples": 3000,
            "resetn": {"t_release_s": delay + 34e-6, "n_release": n_release, "n_reassert": n_reassert},
            "por_raw": {"t_rise_mid_s": 40e-6, "n_rise": 2, "n_fall": 1},
            "physical": {"ok": physical, "violations_after_t0": {} if physical else {"v(ptat)": {}}, "isup_end_a": 1e-5}}


def good_corner(man):
    pt = rd.block(man)["point"]
    return {"n_corners": 1, "process": pt["process"], "temperature_c": pt["temperature_c"], "supply_v": pt["supply_v"]}


def cases_from(man, delays, physical=None):
    out = []
    for c in rd.build_matrix(man):
        d = delays.get(c["id"])
        rec = dict(c)
        rec["check"] = None if d is None else check(d, physical=(physical or {}).get(c["id"], False))
        rec["report_loaded"] = d is not None
        rec["engine_observed"] = {"version": c["engine"][2:], "binary_sha256": f"bin-{c['engine']}"}  # one executable per major, as on a single backend
        rec["outcome"] = "NO JSON" if d is None else ("PASS" if rec["check"]["physical"]["ok"] else "FAIL")
        out.append(rec)
    return out


class MatrixTest(unittest.TestCase):
    def setUp(self):
        self.man = rd.sim_common.load_manifest(rd.MANIFEST)
        self.d = rd.block(self.man)
        self.cases = rd.build_matrix(self.man)

    def test_reproduce_cells_cross_both_pins_with_both_engines(self):
        rep = [c for c in self.cases if c["role"] == "reproduce"]
        self.assertEqual(sorted((c["pdk"], c["engine"], c["variant"]) for c in rep),
                         sorted((*cell,) for cell in self.d["matrix"]["reproduce"]))
        self.assertEqual({c["variant"] for c in rep}, {"base"})
        self.assertEqual(len(rep), 4)
        self.assertEqual(len({c["id"] for c in self.cases}), len(self.cases))

    def test_solver_cells_cover_every_variant_on_every_declared_engine(self):
        sol = [c for c in self.cases if c["role"] == "solver"]
        engines = self.d["matrix"]["solver_engines"]
        self.assertEqual(sorted((c["engine"], c["variant"]) for c in sol),
                         sorted((e, v) for e in engines for v in self.d["solver_variants"] if v != "base"))
        self.assertTrue(all(c["pdk"] == self.d["matrix"]["solver_pdk"] for c in sol))

    def test_base_deck_is_the_frozen_deck_byte_for_byte(self):
        base = rd.frozen_deck(self.man)
        self.assertEqual(hashlib.sha1(b"blob %d\0" % len(base.encode()) + base.encode()).hexdigest(), self.d["frozen_deck_git_blob"])
        for c in self.cases:
            deck = rd.netlist_for(base, self.man, c)
            spec = self.d["solver_variants"][c["variant"]]
            if spec.get("options"):
                lines = deck.split("\n")
                self.assertEqual(lines[-1], "")
                self.assertEqual(lines[-2], f".options {spec['options']}")
                self.assertTrue(lines[-3].startswith(f"* ---- issue #710 diagnostic addition (case {c['id']})"))
                self.assertEqual("\n".join(lines[:-3]) + "\n", base)
                self.assertEqual(base.rstrip("\n") + "\n", base)
            else:
                self.assertEqual(deck, base)

    def test_request_preserves_the_archived_window_and_measurement_cards(self):
        archived = rd.frozen_request(self.man)
        pt = self.d["point"]
        for c in self.cases:
            req = rd.request_for(self.man, c, archived)
            self.assertEqual(req["corners"], {"process": [pt["process"]], "supply_v": {"vset": [pt["supply_v"]]}, "temperature_c": [pt["temperature_c"]]})
            self.assertEqual(req["measurements"], archived["measurements"])
            self.assertEqual(req["options"], archived["options"])
            if req["backend"] == "batch":
                self.assertNotIn("pdk_version", req["models"])  # klt refuses the field on batch; the worker stamp is graded instead
            else:
                self.assertEqual(req["models"]["pdk_version"], self.d["pdks"][c["pdk"]]["open_pdks_commit"])
            self.assertEqual(req["backend"], rd.case_backend(self.man, c))
            self.assertNotIn("batch", req)
            parts = req["analysis"]["args"].split()
            self.assertEqual(parts[:3], archived["analysis"]["args"].split()[:3])
            tmax = self.d["solver_variants"][c["variant"]].get("tmax_s")
            self.assertEqual(parts[3], f"{tmax:.3g}" if tmax else archived["analysis"]["args"].split()[3])
        self.assertEqual(archived["analysis"]["args"], "1u 0.01500726 0 5e-06")

    def test_undeclared_cell_is_refused(self):
        man = copy.deepcopy(self.man)
        man[rd.KEY]["matrix"]["reproduce"].append(["old", "ng99", "base"])
        with self.assertRaises(SystemExit):
            rd.build_matrix(man)


class RecordsTest(unittest.TestCase):
    def setUp(self):
        self.man = rd.sim_common.load_manifest(rd.MANIFEST)

    def test_cross_record_ratio_is_computed_at_full_precision_and_is_beyond_the_band(self):
        pred, succ = rd.record_point(self.man["release_delay_diagnosis"]["predecessor_record"], self.man), \
            rd.record_point(self.man["release_delay_diagnosis"]["successor_record"], self.man)
        self.assertEqual(pred["release_delay_s"], PRED)
        self.assertEqual(succ["release_delay_s"], SUCC)
        self.assertEqual(succ["release_delay_s"] / pred["release_delay_s"], 1.2555244728176536)
        self.assertFalse(self.man["release_delay_diagnosis"]["band"][0] <= SUCC / PRED <= self.man["release_delay_diagnosis"]["band"][1])
        self.assertEqual((pred["t_release_s"], succ["t_release_s"]), (0.003775985752356215, 0.004779394211654459))
        self.assertEqual((pred["ngspice"], succ["ngspice"]), ("ngspice-46", "ngspice-47"))
        self.assertFalse(pred["physical_ok"] or succ["physical_ok"])

    def test_context_reads_the_neighbouring_rates_off_both_records(self):
        ctx = rd.context_points(self.man)
        self.assertEqual(list(ctx), ["r1e06", "r500000", "r100000"])
        self.assertEqual(ctx["r500000"]["ratio_successor_over_predecessor"], 1.2555244728176536)
        self.assertAlmostEqual(ctx["r1e06"]["ratio_successor_over_predecessor"], 1.0000235, places=6)
        self.assertTrue(ctx["r100000"]["successor"]["physical_ok"])
        self.assertFalse(ctx["r100000"]["predecessor"]["physical_ok"])


class AttributionTest(unittest.TestCase):
    def setUp(self):
        self.man = rd.sim_common.load_manifest(rd.MANIFEST)
        self.pred = {"release_delay_s": PRED, "t_release_s": PRED + 34e-6}
        self.succ = {"release_delay_s": SUCC, "t_release_s": SUCC + 82e-6}

    def run_compare(self, delays, physical=None):
        cases = cases_from(self.man, delays, physical)
        return rd.compare(self.man, cases, self.pred, self.succ), cases

    def engine_following(self):
        return {c["id"]: (PRED if c["engine"] == "ng46" else SUCC) for c in rd.build_matrix(self.man)}

    def test_engine_following_cells_are_attributed_to_the_runner_toolchain(self):
        cmp, _ = self.run_compare(self.engine_following())
        verdict, basis = rd.attribute(self.man, cmp)
        self.assertEqual(verdict, "runner_toolchain")
        for v in cmp["pdk_effect"].values():
            self.assertEqual(v["rel_new_over_old"], 0.0)
            self.assertIsNone(v["waveform"])  # no waveform objects in a synthetic matrix
        self.assertAlmostEqual(cmp["engine_effect"]["old"]["ratio_ng47_over_ng46"], 1.2555244728176536)
        self.assertEqual(cmp["cross_record"]["ratio_successor_over_predecessor"], 1.2555244728176536)
        self.assertFalse(cmp["cross_record"]["in_band"])
        self.assertIn("ng47/ng46 1.255524473", basis)

    def test_coverage_problems_name_a_missing_saved_vector_and_a_short_window(self):
        full = {n: [0.0, 1.0, 2.0] for n in rd.rc.PHYS_NODES}
        full["time"] = [0.0, 1e-3, 15.00726e-3]
        self.assertEqual(rd.coverage_problems(full, 15.00726e-3), [])
        gone = {k: v for k, v in full.items() if k != "v(ptat)"}
        self.assertIn("v(ptat)", " ".join(rd.coverage_problems(gone, 15.00726e-3)))
        short = {**full, "time": [0.0, 1e-3, 3e-3]}
        self.assertIn("short of the requested", " ".join(rd.coverage_problems(short, 15.00726e-3)))
        self.assertIn("window unknown", " ".join(rd.coverage_problems(full, None)))

    def test_a_runt_pulse_keeps_its_raw_delay_but_does_not_bound_the_physical_branch(self):
        cases = cases_from(self.man, self.engine_following(), {c["id"]: True for c in rd.build_matrix(self.man)})
        before = rd.compare(self.man, cases, self.pred, self.succ)["physical_branch"]
        victim = next(g["case"] for g in before["runs"])
        c = next(c for c in cases if c["id"] == victim)
        c["check"]["transition_verdict"] = "FAIL"  # runt_glitch: one Schmitt release, zero reassertions, still not a clean transition
        c["check"]["transition_fail_codes"] = ["runt_glitch"]
        after = rd.compare(self.man, cases, self.pred, self.succ)["physical_branch"]
        self.assertNotIn(victim, [g["case"] for g in after["runs"]])
        self.assertEqual(after["n"], before["n"] - 1)

    def test_a_stop_endpoint_interpolated_across_a_coarse_interval_is_flagged(self):
        t = [0.0, 14.9e-3, 15.0e-3, 15.0e-3 + 102.26e-6]
        w = {"time": t, "v(resetn)": [0.0, 0.0, 2.635, 3.3]}
        cw, end, gap = rd.crop_to_window(w, 15.00726e-3)
        self.assertAlmostEqual(gap, 102.26e-6, places=9)  # the interval the crop interpolated across, from the same bracket lookup
        self.assertEqual(end, t[-1])  # the original end travels with the crop
        self.assertEqual(cw["time"], [0.0, 14.9e-3, 15.0e-3, 15.00726e-3])  # samples at t <= tstop, then the synthetic stop endpoint
        f = (15.00726e-3 - 15.0e-3) / 102.26e-6
        self.assertAlmostEqual(cw["v(resetn)"][-1], 2.635 * (1 - f) + 3.3 * f, places=12)
        self.assertEqual(cw["v(resetn)"][:3], [0.0, 0.0, 2.635])
        self.assertEqual(w["time"], t)  # the input trace is left intact
        self.assertEqual(rd.crop_to_window(w, None), (w, None, None))  # unknown stop: nothing cropped
        self.assertEqual(rd.crop_to_window(w, 16e-3), (w, None, None))  # trace ends inside the window: nothing interpolated
        fine = {"time": [0.0, 14.99e-3, 15.0e-3, 15.005e-3, 15.01e-3], "v(resetn)": [0.0] * 5}
        fcw, fend, fgap = rd.crop_to_window(fine, 15.00726e-3)  # interpolated, but across 5 us: inside the checker's limit
        self.assertIsNone(fgap)
        self.assertEqual(fend, 15.01e-3)
        self.assertEqual(fcw["time"], [0.0, 14.99e-3, 15.0e-3, 15.005e-3, 15.00726e-3])
        exact = {"time": [0.0, 15.0e-3, 15.00726e-3, 15.1e-3], "v(resetn)": [0.0, 0.0, 1.655, 3.3]}
        ecw, eend, egap = rd.crop_to_window(exact, 15.00726e-3)  # a real sample exactly at the stop: nothing interpolated
        self.assertIsNone(egap)
        self.assertEqual(eend, 15.1e-3)
        self.assertEqual(ecw, {"time": [0.0, 15.0e-3, 15.00726e-3], "v(resetn)": [0.0, 0.0, 1.655]})

    def test_partial_coverage_keeps_the_measurement_but_not_the_physical_branch_qualification(self):
        cases = cases_from(self.man, self.engine_following(), {c["id"]: True for c in rd.build_matrix(self.man)})
        first = cases[0]
        base_cmp = rd.compare(self.man, cases, self.pred, self.succ)
        n_before = base_cmp["physical_branch"]["n"]
        first["coverage_problems"] = ["saved vectors missing: v(ptat)"]
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        self.assertEqual(cmp["physical_branch"]["n"], n_before - (1 if any(g["case"] == first["id"] for g in base_cmp["physical_branch"]["runs"]) else 0))
        self.assertNotIn(first["id"], cmp["physicality"]["physical_qualified"])
        self.assertEqual(cmp["physicality"]["partial_coverage"], {first["id"]: first["coverage_problems"]})
        self.assertIn(first["id"], " ".join(rd.branch_statement(self.man, cmp)[1]))

    def test_coverage_problems_check_the_start_of_the_window_with_a_sampling_tolerance(self):
        full = {n: [0.0, 1.0, 2.0] for n in rd.rc.PHYS_NODES}
        full["time"] = [0.0, 1e-3, 15.00726e-3]
        late = {**full, "time": [1e-3, 8e-3, 15.00726e-3]}  # same stop time, first pulse hidden
        self.assertIn("starts at", " ".join(rd.coverage_problems(late, 15.00726e-3, 0.0, 1e-6)))
        self.assertEqual(rd.coverage_problems({**full, "time": [5e-7, 1e-3, 15.00726e-3]}, 15.00726e-3, 0.0, 1e-6), [])  # within one step
        self.assertIn("starts at", " ".join(rd.coverage_problems(late, 15.00726e-3)))  # default window starts at zero

    def test_spice_time_suffixes_are_parsed_and_the_archived_request_window_is_read(self):
        for tok, want in (("1u", 1e-6), ("5e-06", 5e-6), ("15m", 15e-3), ("0.01500726", 0.01500726), ("1meg", 1e6), ("2ns", 2e-9), ("0", 0.0)):
            self.assertAlmostEqual(rd.spice_time(tok), want, delta=abs(want) * 1e-12)
        with self.assertRaises(ValueError):
            rd.spice_time("abc")
        tstep, tstop, tstart = rd.requested_window(self.man)  # through the actual archived request ("1u 0.01500726 0 5e-06")
        self.assertEqual((tstep, tstop, tstart), (1e-6, 0.01500726, 0.0))

    def test_one_step_startup_tolerance_comes_from_the_archived_timestep(self):
        full = {n: [0.0, 1.0, 2.0] for n in rd.rc.PHYS_NODES}
        tstep, tstop, tstart = rd.requested_window(self.man)
        ok = {**full, "time": [0.5e-6, 1e-3, tstop]}  # first sample half a step late: within the 1 us timestep
        self.assertEqual(rd.coverage_problems(ok, tstop, tstart, tstep), [])
        self.assertFalse(rd.startup_missing(ok, tstop, tstart, tstep))
        late = {**full, "time": [1e-3, 8e-3, tstop]}
        self.assertTrue(rd.startup_missing(late, tstop, tstart, tstep))

    def test_an_unconfirmed_midpoint_is_not_credited_in_the_all_role_list_or_the_solver_range(self):
        delays = self.engine_following()
        ids = {c["id"]: True for c in rd.build_matrix(self.man)}
        cases = cases_from(self.man, delays, ids)
        target = next(c for c in cases if c["id"] == "reproduce__new__ng47__base")
        target["check"].setdefault("resetn", {})["mid_belongs_to_release"] = False
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        self.assertFalse(cmp["reproduce"]["new__ng47"]["matches_successor"])
        self.assertNotIn(target["id"], [e["case"] for e in cmp["who_reproduces"]["successor"]])
        row = cmp["solver"]["ng47"]["variants"]["base"]
        self.assertEqual(row["raw_release_delay_s"], SUCC)  # raw timing stays for audit
        self.assertIs(row["release_midpoint_confirmed"], False)
        sol = cmp["solver"]["ng47"]
        self.assertEqual(sol["n_with_delay"], sum(1 for r in sol["variants"].values() if r["release_midpoint_confirmed"] is not False and r["measured"] and r["released"] and r["release_delay_s"] is not None))
        self.assertNotIn(target["id"], [g["case"] for g in cmp["physical_branch"]["runs"]])

    def test_a_pulse_that_never_releases_is_not_compared_but_keeps_its_raw_midpoint(self):
        delays = self.engine_following()
        ids = {c["id"]: True for c in rd.build_matrix(self.man)}
        cases = cases_from(self.man, delays, ids)
        for cid in ("reproduce__new__ng47__base", "repeat__new__ng47__base", "solver__new__ng47__trap"):
            t = next((c for c in cases if c["id"] == cid), None)
            if t:
                t["check"].setdefault("resetn", {}).update(n_release=0, mid_belongs_to_release=None)  # crossed the midpoint, never the release threshold
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        r = cmp["reproduce"]["new__ng47"]
        self.assertIsNone(r["release_delay_s"])
        self.assertEqual(r["raw_release_delay_s"], SUCC)
        self.assertIsNone(r["ratio_over_successor"])
        self.assertFalse(r["matches_successor"])
        self.assertIsNone(cmp["pdk_effect"]["ng47"]["ratio_new_over_old"])
        self.assertIsNone(cmp["engine_effect"]["new"]["ratio_ng47_over_ng46"])
        if "new__ng47" in cmp["repeat"]:
            self.assertIsNone(cmp["repeat"]["new__ng47"]["ratio_vs_first_run"])
        if "solver__new__ng47__trap" in {c["id"] for c in cases}:
            row = cmp["solver"]["ng47"]["variants"]["trap"]
            self.assertIsNone(row["release_delay_s"])
            self.assertIsNone(cmp["solver_ratio_ng47_over_ng46"]["trap"])

    def test_a_missing_release_is_an_undefined_comparison_not_a_measured_disagreement(self):
        delays = self.engine_following()
        ids = {c["id"]: True for c in rd.build_matrix(self.man)}
        cases = cases_from(self.man, delays, ids)
        t = next(c for c in cases if c["id"] == "reproduce__new__ng47__base")
        t["check"].setdefault("resetn", {}).update(n_release=0, mid_belongs_to_release=None)
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        self.assertFalse(cmp["reproduce"]["new__ng47"]["delay_measured"])
        self.assertEqual(sum(1 for r in cmp["reproduce"].values() if r["delay_measured"]), len(cmp["reproduce"]) - 1)
        label, why = rd.attribute(self.man, cmp)
        self.assertEqual(label, "unresolved")
        self.assertIn("no confirmed RESETn release", why)
        self.assertNotIn("disagree beyond tolerance", why)

    def test_paired_comparisons_exclude_an_unconfirmed_midpoint_but_keep_it_raw(self):
        delays = self.engine_following()
        ids = {c["id"]: True for c in rd.build_matrix(self.man)}
        cases = cases_from(self.man, delays, ids)
        for cid in ("reproduce__new__ng47__base", "solver__new__ng47__trap"):
            t = next((c for c in cases if c["id"] == cid), None)
            if t:
                t["check"].setdefault("resetn", {})["mid_belongs_to_release"] = False
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        r = cmp["reproduce"]["new__ng47"]
        self.assertIsNone(r["release_delay_s"])
        self.assertEqual(r["raw_release_delay_s"], SUCC)
        self.assertIsNone(r["ratio_over_successor"])
        self.assertIsNone(cmp["pdk_effect"]["ng47"]["ratio_new_over_old"])
        self.assertIsNone(cmp["engine_effect"]["new"]["ratio_ng47_over_ng46"])
        if "solver__new__ng47__trap" in {c["id"] for c in cases}:
            row = cmp["solver"]["ng47"]["variants"]["trap"]
            self.assertIsNone(row["release_delay_s"])
            self.assertIsNone(cmp["solver_ratio_ng47_over_ng46"]["trap"])
            self.assertIsNotNone(row["raw_release_delay_s"])

    def test_a_trace_missing_the_first_release_keeps_its_delay_but_cannot_reproduce_a_record(self):
        delays = self.engine_following()
        ids = {c["id"]: True for c in rd.build_matrix(self.man)}
        base_cmp, _ = self.run_compare(delays, ids)
        self.assertEqual(rd.attribute(self.man, base_cmp)[0], "runner_toolchain")
        cases = cases_from(self.man, delays, ids)
        target = next(c for c in cases if c["id"] == "reproduce__new__ng47__base")
        target["startup_missing"] = True
        target["coverage_problems"] = ["trace starts at 1 ms, after the requested window start 0 ms (startup samples missing)"]
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        row = cmp["reproduce"]["new__ng47"]
        self.assertFalse(row["measured"])
        self.assertIsNone(row["release_delay_s"])
        self.assertEqual(row["raw_release_delay_s"], SUCC)  # the observed delay is preserved
        self.assertEqual(rd.attribute(self.man, cmp)[0], "unresolved")
        self.assertNotIn(target["id"], [e["case"] for e in cmp["who_reproduces"]["successor"]])
        solver = cmp["solver"]["ng47"]["variants"]["base"]
        self.assertFalse(solver["measured"])
        self.assertEqual(solver["raw_release_delay_s"], SUCC)
        rep = cmp["repeat"].get("new__ng47")
        if rep:  # the repeat's own trace is whole, but its first run is cropped: no agreement is claimed
            self.assertIsNone(rep["rel_vs_first_run"])
        self.assertEqual(cmp["pdk_effect"]["ng47"]["rel_new_over_old"], None)

    def test_an_interior_sampling_gap_before_the_first_crossing_blocks_reproduction(self):
        res = {"por_raw": {"t_rise_mid_s": 1.0e-3}, "resetn": {"t_release_mid_s": 1.1e-3}}
        dense = [i * 10e-6 for i in range(0, 130)]
        self.assertIsNone(rd.first_transition_gap({"time": dense}, res))
        gappy = [t for t in dense if not (0.2e-3 < t < 0.6e-3)]  # ~400 us hole before the first crossing
        self.assertGreater(rd.first_transition_gap({"time": gappy}, res), rd.rc.MAX_DT)
        late_hole = [t for t in dense if not (1.25e-3 < t < 1.28e-3)]  # after the measured transition: not this check's concern
        self.assertIsNone(rd.first_transition_gap({"time": late_hole}, {"por_raw": {"t_rise_mid_s": 0.5e-3}, "resetn": {"t_release_mid_s": 0.6e-3}}))
        delays = self.engine_following()
        ids = {c["id"]: True for c in rd.build_matrix(self.man)}
        cases = cases_from(self.man, delays, ids)
        target = next(c for c in cases if c["id"] == "reproduce__new__ng47__base")
        target["first_transition_gap_s"] = 385e-6
        target["coverage_problems"] = ["sample gap 385 us before the first RESETn crossing"]
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        row = cmp["reproduce"]["new__ng47"]
        self.assertIsNone(row["release_delay_s"])
        self.assertEqual(row["raw_release_delay_s"], SUCC)
        self.assertEqual(rd.attribute(self.man, cmp)[0], "unresolved")
        self.assertNotIn(target["id"], [e["case"] for e in cmp["who_reproduces"]["successor"]])

    def test_a_delay_without_a_schmitt_release_is_not_counted_as_released(self):
        delays = self.engine_following()
        ids = {c["id"]: True for c in rd.build_matrix(self.man)}
        cases = cases_from(self.man, delays, ids)
        target = next(c for c in cases if c["id"] == "reproduce__new__ng47__base")
        target["check"]["resetn"]["n_release"] = 0
        target["check"]["resetn"]["t_release_s"] = None
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        base = cmp["solver"]["ng47"]["variants"]["base"]
        self.assertFalse(base["released"])
        self.assertEqual(base["raw_release_delay_s"], SUCC)  # the midpoint delay stays recorded
        self.assertEqual(cmp["solver"]["ng47"]["n_no_release"], 1)
        self.assertNotIn(target["id"], [e["case"] for e in cmp["who_reproduces"]["successor"]])
        self.assertFalse(cmp["reproduce"]["new__ng47"]["matches_successor"])
        n_all = sum(1 for c in cases if (c.get("check") or {}).get("release_delay_s") is not None)
        self.assertLess(cmp["who_reproduces"]["n_released_runs"], n_all)

    def test_a_wrong_ramp_rate_keeps_its_raw_delay_but_cannot_compare_at_the_target_rate(self):
        delays = self.engine_following()
        ids = {c["id"]: True for c in rd.build_matrix(self.man)}
        control = rd.compare(self.man, cases_from(self.man, delays, ids), self.pred, self.succ)
        self.assertTrue(control["reproduce"]["new__ng47"]["matches_successor"])  # the target-rate control still reproduces
        cases = cases_from(self.man, delays, ids)
        for cid in ("reproduce__new__ng47__base", "repeat__new__ng47__base"):
            next(c for c in cases if c["id"] == cid)["check"]["ramp_ok"] = False  # half-rate VDD ramp
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        row = cmp["reproduce"]["new__ng47"]
        self.assertEqual(row["raw_release_delay_s"], SUCC)
        self.assertIsNone(row["release_delay_s"])
        self.assertFalse(row["measured"] or row["matches_successor"])
        self.assertIsNone(cmp["repeat"]["new__ng47"]["release_delay_s"])
        self.assertEqual(cmp["repeat"]["new__ng47"]["raw_release_delay_s"], SUCC)
        base = cmp["solver"]["ng47"]["variants"]["base"]
        self.assertFalse(base["measured"])
        self.assertEqual((base["raw_release_delay_s"], base["release_delay_s"]), (SUCC, None))
        self.assertIn("ramp", base["ungraded_reason"])
        self.assertIsNone(cmp["solver_ratio_ng47_over_ng46"]["base"])
        self.assertNotIn("reproduce__new__ng47__base", [e["case"] for e in cmp["who_reproduces"]["successor"]])
        self.assertEqual(cmp["who_reproduces"]["n_released_runs"], control["who_reproduces"]["n_released_runs"] - 2)
        self.assertEqual(rd.attribute(self.man, cmp)[0], "unresolved")

    def test_a_confirmed_release_is_counted_and_timed_without_a_por_raw_delay(self):
        cases = cases_from(self.man, self.engine_following(), {c["id"]: True for c in rd.build_matrix(self.man)})
        target = next(c for c in cases if c["id"] == "reproduce__new__ng47__base")
        target["check"]["release_delay_s"] = None  # POR_RAW never rose, RESETn still crossed
        target["check"]["resetn"].update(t_release_s=4.803677e-3, n_release=1)
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        base = cmp["solver"]["ng47"]["variants"]["base"]
        self.assertTrue(base["measured"] and base["released"])
        self.assertEqual(base["t_release_s"], 4.803677e-3)
        s = cmp["solver"]["ng47"]
        self.assertEqual((s["n_graded"], s["n_no_release"], s["n_released"], s["n_with_delay"]), (7, 0, 7, 6))
        self.assertEqual(cmp["reproduce"]["new__ng47"]["t_release_s"], 4.803677e-3)
        self.assertIsNone(cmp["reproduce"]["new__ng47"]["release_delay_s"])
        full = rd.compare(self.man, cases_from(self.man, self.engine_following(), {c["id"]: True for c in rd.build_matrix(self.man)}), self.pred, self.succ)
        self.assertEqual(cmp["who_reproduces"]["n_released_runs"], full["who_reproduces"]["n_released_runs"])
        self.assertNotIn(target["id"], [e["case"] for e in cmp["who_reproduces"]["successor"]])  # no numeric delay: cannot reproduce

    def test_a_ramp_needs_a_sample_on_the_rising_edge_to_establish_its_slope(self):
        vf, rate = 3.3, 500e3  # tramp = 6.6 us

        def wave(ts, r=rate):
            return {"time": ts, "v(vdd)": [min(vf, r * t) for t in ts]}
        grid = [i * 5e-6 for i in range(0, 3001)]
        self.assertTrue(rd.ramp_slope_evidenced(wave(grid), vf, rate))  # the 5 us sample sits on the ramp (2.5 V)
        no_edge = [t for t in grid if t not in (5e-6, 10e-6)]  # first interval 0-15 us spans the whole ramp
        self.assertFalse(rd.ramp_slope_evidenced(wave(no_edge), vf, rate))
        self.assertFalse(rd.ramp_slope_evidenced(wave([0.0, 0.2e-6] + no_edge[1:]), vf, rate))  # a sample barely off zero pins nothing
        self.assertFalse(rd.ramp_slope_evidenced({"time": [], "v(vdd)": []}, vf, rate))
        self.assertFalse(rd.ramp_slope_evidenced({"time": grid}, vf, rate))  # no measured VDD, no evidence

    def test_a_faster_ramp_sampled_near_the_plateau_does_not_establish_the_slope(self):
        vf, rate = 3.3, 500e3
        fast = 1000e3  # reaches 3.3 V at 3.3 us, already on the rail by the 6.59 us sample
        ts = [0.0, 6.59e-6] + [10e-6 * i for i in range(2, 1500)]
        w = {"time": ts, "v(vdd)": [min(vf, fast * t) for t in ts]}
        self.assertFalse(rd.ramp_slope_evidenced(w, vf, rate))  # 3.295 V expected, 3.30 V measured: both within RAMP_TOL of the rail
        ok = {"time": ts[:1] + [5e-6] + ts[1:], "v(vdd)": [0.0, 2.5] + [min(vf, rate * t) for t in ts[1:]]}
        self.assertTrue(rd.ramp_slope_evidenced(ok, vf, rate))  # the target-rate control with a mid-edge sample

    def test_an_unevidenced_ramp_keeps_its_raw_delay_but_cannot_compare(self):
        delays = self.engine_following()
        ids = {c["id"]: True for c in rd.build_matrix(self.man)}
        cases = cases_from(self.man, delays, ids)
        target = next(c for c in cases if c["id"] == "reproduce__new__ng47__base")
        target["check"].update(ramp_ok=False, ramp_ok_checker=True, ramp_slope_evidenced=False)  # what load_case records for the no-edge trace
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        row = cmp["reproduce"]["new__ng47"]
        self.assertEqual((row["raw_release_delay_s"], row["release_delay_s"]), (SUCC, None))
        self.assertFalse(row["matches_successor"])
        self.assertNotIn(target["id"], [e["case"] for e in cmp["who_reproduces"]["successor"]])
        self.assertEqual(rd.attribute(self.man, cmp)[0], "unresolved")

    def test_a_zero_release_count_needs_full_window_coverage_to_mean_no_release(self):
        res = {"resetn": {"n_release": 0}}
        dense = [i * 10e-6 for i in range(0, 1501)]  # 0..15 ms
        tstop = 15e-3
        self.assertIsNone(rd.release_window_unknown({"time": dense}, res, [], tstop))
        short = [t for t in dense if t <= 1e-3]
        why = rd.release_window_unknown({"time": short}, res, [f"trace ends at 1 ms, short of the requested {tstop * 1e3:.6g} ms"], tstop)
        self.assertIn("trace ends", why)
        holed = [t for t in dense if not (1e-3 < t < 7e-3)]  # both endpoints kept, 6 ms hole
        self.assertIn("sample gap", rd.release_window_unknown({"time": holed}, res, [], tstop))
        self.assertIsNone(rd.release_window_unknown({"time": holed}, {"resetn": {"n_release": 1}}, [], tstop))  # a confirmed release stands

    def test_an_unknown_release_window_is_not_counted_as_no_release(self):
        cases = cases_from(self.man, self.engine_following(), {c["id"]: True for c in rd.build_matrix(self.man)})
        for cid, why in (("reproduce__new__ng47__base", "sample gap 6000 us in the window exceeds 20 us (a release pulse could fall inside it)"),):
            t = next(c for c in cases if c["id"] == cid)
            t["check"]["resetn"].update(n_release=0, t_release_s=None)
            t["release_window_unknown"] = why
        full = next(c for c in cases if c["id"] == "repeat__new__ng47__base")
        full["check"]["resetn"].update(n_release=0, t_release_s=None)
        full["release_window_unknown"] = None
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        s = cmp["solver"]["ng47"]
        self.assertIsNone(s["variants"]["base"]["released"])
        self.assertEqual(s["n_release_unknown"], 1)
        self.assertEqual(s["n_no_release"], 0)
        _, lines = rd.branch_statement(self.man, cmp)
        txt = "\n".join(lines)
        self.assertIn("release status unknown", txt)
        self.assertIn("sample gap 6000 us", txt)

    def test_a_sampling_gap_is_named_in_the_solver_row_and_branch_summary(self):
        cases = cases_from(self.man, self.engine_following())
        target = next(c for c in cases if c["id"] == "reproduce__new__ng47__base")
        target["first_transition_gap_s"] = 400e-6
        target["coverage_problems"] = ["sample gap 400 us before the first RESETn crossing"]
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        self.assertIn("sampling gap 400 us", cmp["solver"]["ng47"]["variants"]["base"]["ungraded_reason"])
        _, lines = rd.branch_statement(self.man, cmp)
        txt = "\n".join(lines)
        self.assertIn("sampling gap 400 us", txt)
        self.assertNotIn("no waveform returned", txt.split("ngspice 47")[-1].split("\n")[0])

    def test_who_reproduces_carries_the_three_state_physicality(self):
        cases = cases_from(self.man, self.engine_following(), {c["id"]: True for c in rd.build_matrix(self.man)})
        for c in cases:
            c["coverage_problems"] = ["saved vectors missing: v(ptat)"]
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        rows = cmp["who_reproduces"]["successor"] + cmp["who_reproduces"]["predecessor"]
        self.assertTrue(rows)
        for e in rows:
            self.assertIsNone(e["physical"])

    def test_unknown_physicality_is_unknown_in_json_tables_and_counts_but_a_seen_violation_stays_one(self):
        self.assertIsNone(rd.physical_state(True, True))
        self.assertTrue(rd.physical_state(True, False))
        self.assertFalse(rd.physical_state(False, True))  # an observed violation survives a partial trace
        self.assertIn("unknown", rd.phys_label(True, ["trace ends at 8 ms"]))
        self.assertNotIn("NONPHYSICAL", rd.phys_label(True, ["trace ends at 8 ms"]))
        self.assertTrue(rd.phys_label(False, ["x"]).startswith("NONPHYSICAL"))
        cases = cases_from(self.man, self.engine_following(), {c["id"]: True for c in rd.build_matrix(self.man)})
        for c in cases:
            c["coverage_problems"] = ["saved vectors missing: v(ptat)"]
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        rows = [r for e in cmp["solver"].values() for r in e["variants"].values() if r["measured"]]
        self.assertTrue(rows)
        for r in rows:
            self.assertIsNone(r["physical"])
            self.assertIsNotNone(r["raw_release_delay_s"] if r["release_delay_s"] is None else r["release_delay_s"])
        ph = cmp["physicality"]
        self.assertTrue(ph["physical_unknown"])
        self.assertFalse(set(ph["physical_unknown"]) & set(ph["physical_unqualified"]))
        text = " ".join(rd.branch_statement(self.man, cmp)[1])
        self.assertIn("unknown physicality", text)

    def test_a_measured_zero_delay_is_kept_and_its_zero_denominator_ratios_are_undefined(self):
        delays = self.engine_following()
        delays["reproduce__new__ng47__base"] = 0.0
        cmp, _ = self.run_compare(delays, {c["id"]: True for c in rd.build_matrix(self.man)})
        r = cmp["reproduce"]["new__ng47"]
        self.assertTrue(r["measured"])
        self.assertEqual(r["release_delay_s"], 0.0)
        self.assertEqual(r["ratio_over_predecessor"], 0.0)
        self.assertEqual(cmp["engine_effect"]["new"]["ratio_ng47_over_ng46"], 0.0)  # nonzero denominator: the zero is preserved
        rd.attribute(self.man, cmp)
        rd.branch_statement(self.man, cmp)
        delays["reproduce__new__ng46__base"] = 0.0  # both zero: ratio undefined, not an error
        cmp, _ = self.run_compare(delays, {c["id"]: True for c in rd.build_matrix(self.man)})
        self.assertIsNone(cmp["engine_effect"]["new"]["ratio_ng47_over_ng46"])
        rd.attribute(self.man, cmp)
        rd.branch_statement(self.man, cmp)

    def test_zero_predecessor_delay_gives_an_undefined_cross_record_ratio_and_still_renders(self):
        rec = RenderTest("test_mixed_backends_render_from_the_recorded_cases_and_name_a_case_without_an_engine_hash").record()
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        for c in rec["cases"]:
            if c.get("check") and c["check"].get("release_delay_s") is not None:
                c["check"]["release_delay_s"] = 0.0
        pred = {**rec["records"]["predecessor"], "release_delay_s": 0.0}
        cmp = rd.compare(man, rec["cases"], pred, rec["records"]["successor"])
        self.assertIsNone(cmp["cross_record"]["ratio_successor_over_predecessor"])
        self.assertIsNone(cmp["cross_record"]["in_band"])
        rec["records"]["predecessor"], rec["comparison"] = pred, cmp
        rec["attribution"] = dict(zip(("verdict", "basis"), rd.attribute(man, cmp)))
        rec["branch"] = dict(zip(("verdict", "basis"), rd.branch_statement(man, cmp)))
        md = rd.render_md(rec)
        self.assertIn("undefined", md)

    def test_pin_following_cells_are_attributed_to_the_pdk_pin(self):
        delays = {c["id"]: (PRED if c["pdk"] == "old" else SUCC) for c in rd.build_matrix(self.man)}
        cmp, _ = self.run_compare(delays)
        self.assertEqual(rd.attribute(self.man, cmp)[0], "pdk_pin")

    def test_a_missing_reproduction_cell_leaves_the_excursion_unresolved_and_names_it(self):
        delays = self.engine_following()
        delays.pop("reproduce__new__ng47__base")
        cmp, _ = self.run_compare(delays)
        verdict, basis = rd.attribute(self.man, cmp)
        self.assertEqual((verdict, "reproduce__new__ng47__base" in basis), ("unresolved", True))

    def test_cells_following_neither_axis_are_unresolved(self):
        delays = self.engine_following()
        delays["reproduce__old__ng47__base"] = PRED * 1.1
        cmp, _ = self.run_compare(delays)
        verdict, basis = rd.attribute(self.man, cmp)
        self.assertEqual(verdict, "unresolved")
        self.assertIn("reproduce__old__ng47__base", basis)

    def test_reproduction_tolerance_is_the_declared_one(self):
        delays = self.engine_following()
        tol = self.man[rd.KEY]["reproduce_rel_tol"]
        delays["reproduce__new__ng46__base"] = PRED * (1 + tol / 2)
        cmp, _ = self.run_compare(delays)
        self.assertEqual(rd.attribute(self.man, cmp)[0], "runner_toolchain")
        delays["reproduce__new__ng46__base"] = PRED * (1 + tol * 2)
        cmp, _ = self.run_compare(delays)
        self.assertEqual(rd.attribute(self.man, cmp)[0], "unresolved")

    def test_branch_statement_without_a_physical_run(self):
        cmp, _ = self.run_compare(self.engine_following())
        verdict, lines = rd.branch_statement(self.man, cmp)
        self.assertEqual(verdict, "no physical-branch run")
        self.assertEqual(cmp["physical_branch"]["n"], 0)
        self.assertIsNone(cmp["physical_branch"]["predecessor_inside"])
        self.assertTrue(any("not established" in l for l in lines))

    def test_branch_statement_with_a_physical_run_locates_the_committed_values(self):
        delays = self.engine_following()
        cid = "solver__new__ng47__reltol2e-4"
        delays[cid] = 3.9e-3
        cmp, _ = self.run_compare(delays, {cid: True})
        wr = cmp["who_reproduces"]
        self.assertEqual(wr["n_released_runs"], 18)
        self.assertEqual(len(wr["successor"]), 8)  # every ng47 run but the 3.9 ms one
        self.assertEqual(len(wr["predecessor"]), 9)  # every ng46 run
        self.assertEqual({e["engine"] for e in wr["successor"]}, {"ng47"})
        verdict, lines = rd.branch_statement(self.man, cmp)
        self.assertEqual((verdict, cmp["physical_branch"]["n"]), ("1 physical-branch run(s)", 1))
        self.assertEqual(cmp["physical_branch"]["release_delay_s_range"], [3.9e-3, 3.9e-3])
        self.assertFalse(cmp["physical_branch"]["predecessor_inside"] or cmp["physical_branch"]["successor_inside"])
        self.assertIn("ngspice 47 reltol2e-4 3.9000 ms", lines[0])
        self.assertAlmostEqual(cmp["solver_ratio_ng47_over_ng46"]["reltol2e-4"], 3.9e-3 / PRED)
        self.assertEqual(cmp["solver"]["ng46"]["max_over_min"], 1.0)
        self.assertAlmostEqual(cmp["solver"]["ng47"]["max_over_min"], SUCC / 3.9e-3)

    def test_physical_but_unresolved_cell_is_not_called_nonphysical(self):
        cases = cases_from(self.man, self.engine_following())
        c = next(c for c in cases if c["id"] == "reproduce__new__ng47__base")
        c["check"]["physical"]["ok"] = True
        c["check"]["resolution_ok"] = False
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        self.assertEqual(cmp["physical_branch"]["n"], 0)
        self.assertIn("reproduce__new__ng47__base", cmp["physicality"]["physical_unqualified"])
        self.assertTrue(cmp["solver"]["ng47"]["variants"]["base"]["physical"])
        verdict, lines = rd.branch_statement(self.man, cmp)
        self.assertEqual(verdict, "no physical-branch run")
        self.assertIn("reproduce__new__ng47__base", lines[0])
        self.assertIn("limit of the evidence", lines[0])
        self.assertNotIn("all 18 measured", lines[0])

    def test_reproduce_and_repeat_cells_qualify_on_their_own_measurements(self):
        # Not only the solver-table subset: a physical, resolved, single-release cell of ANY role qualifies.
        ids = ["reproduce__old__ng46__base", "repeat__new__ng47__base"]
        cmp, _ = self.run_compare(self.engine_following(), {i: True for i in ids})
        pb = cmp["physical_branch"]
        self.assertEqual(sorted(g["case"] for g in pb["runs"]), sorted(ids))
        self.assertEqual({g["role"] for g in pb["runs"]}, {"reproduce", "repeat"})
        self.assertEqual(cmp["physicality"]["physical_unqualified"], [])
        verdict, lines = rd.branch_statement(self.man, cmp)
        self.assertEqual(verdict, "2 physical-branch run(s)")
        self.assertIn("(reproduce)", lines[0])
        self.assertIn("(repeat)", lines[0])

    def test_runner_toolchain_basis_limits_the_claim_to_the_base_reproduction_cells(self):
        cmp, _ = self.run_compare(self.engine_following())
        verdict, basis = rd.attribute(self.man, cmp)
        self.assertEqual(verdict, "runner_toolchain")
        self.assertNotIn("every ng46 cell", basis)
        self.assertNotIn("every ng47 cell", basis)
        self.assertIn("base-setting ng46 reproduction cells", basis)

    def test_repeat_cells_compare_against_the_first_run(self):
        cmp, _ = self.run_compare(self.engine_following())
        for v in cmp["repeat"].values():
            self.assertEqual(v["rel_vs_first_run"], 0.0)
            self.assertIsNotNone(v["first_run"])

    def test_a_graded_run_without_release_and_an_ungraded_run_are_counted_not_crashed(self):
        cases = cases_from(self.man, self.engine_following())
        nr = next(c for c in cases if c["id"] == "solver__new__ng46__reltol2e-4")
        nr["check"].update(release_delay_s=None)
        nr["check"]["resetn"].update(t_release_s=None, n_release=0)
        nr["outcome"] = "FAIL (no_release)"
        un = next(c for c in cases if c["id"] == "solver__new__ng46__reltol1e-4")
        un["check"], un["outcome"] = None, "ERROR (no gradeable waveform: waveform_too_large; .meas cards above are all it returned)"
        cmp = rd.compare(self.man, cases, self.pred, self.succ)
        s = cmp["solver"]["ng46"]
        self.assertEqual((s["n_graded"], s["n_no_release"], s["n_ungraded"], s["n_released"]), (6, 1, 1, 5))
        self.assertEqual(rd.attribute(self.man, cmp)[0], "runner_toolchain")
        verdict, lines = rd.branch_statement(self.man, cmp)
        self.assertEqual(verdict, "no physical-branch run")
        self.assertTrue(any("1 graded run(s) with no RESETn release" in l and "1 ungraded" in l for l in lines))

    def test_a_reproduction_cell_without_release_cannot_reproduce_either_record(self):
        delays = self.engine_following()
        delays["reproduce__old__ng47__base"] = None
        cmp, _ = self.run_compare(delays)
        r = cmp["reproduce"]["old__ng47"]
        self.assertFalse(r["measured"] or r["matches_predecessor"] or r["matches_successor"])
        verdict, basis = rd.attribute(self.man, cmp)
        self.assertEqual((verdict, "reproduce__old__ng47__base" in basis), ("unresolved", True))


class ObservedIdentityTest(unittest.TestCase):
    """Attribution counts a cell only if klt's OBSERVED identity matches what the cell was submitted with."""

    def setUp(self):
        self.man = copy.deepcopy(rd.sim_common.load_manifest(rd.MANIFEST))
        # the fleet routing is exercised on a manifest that enables it; the committed manifest decides whether a run uses it
        rd.block(self.man)["batch_cells"] = {"pdk": "new", "engine": "ng47", "wait_for_capacity_s": 600, "max_in_flight": 4}
        d = rd.block(self.man)
        self.pred = {"release_delay_s": PRED, "t_release_s": PRED + 34e-6}
        self.succ = {"release_delay_s": SUCC, "t_release_s": SUCC + 82e-6}
        self.meta = {"identities": {"pdks": {k: {"models_lib_sha256": f"lib-{k}"} for k in d["pdks"]},
                                    "engines": {k: {"binary_sha256": f"bin-{k}"} for k in d["engines"]}},
                     "case_inputs": {}}
        self.delays = {c["id"]: (PRED if c["engine"] == "ng46" else SUCC) for c in rd.build_matrix(self.man)}
        self.cases = cases_from(self.man, self.delays)
        for c in self.cases:
            self.meta["case_inputs"][c["id"]] = {"deck_sha256": f"deck-{c['id']}"}
            c["klt_status"] = "pass"
            c["corner_observed"] = good_corner(self.man)
            c["pdk_observed"] = {"version": f"open_pdks {rd.block(self.man)['pdks'][c['pdk']]['open_pdks_commit']}",
                                 "models_lib_sha256": f"lib-{c['pdk']}", "netlist_sha256": f"deck-{c['id']}"}
            c["engine_observed"] = {"version": c["engine"][2:], "binary_sha256": f"bin-{c['engine']}"}
            fleet = rd.case_backend(self.man, c) == "batch"
            self.meta.setdefault("case_backends", {})[c["id"]] = "batch" if fleet else "local"
            c["pdk_observed"]["backend"] = "batch" if fleet else "local"
            c["fleet"] = {"job_id": "job-" + c["id"]} if fleet else None
            if fleet:
                self.meta.setdefault("run_results", []).append({"id": c["id"], "batch_member": {"job_id": "job-" + c["id"]}})
            c["worker_observed"] = None
            if fleet:
                c["engine_observed"]["binary_sha256"] = "fleet-image-binary"  # the fleet's binary is not a host hash
                c["worker_observed"] = self.worker(c)

    def worker(self, c, **over):
        w = {"pdk_stamp_text": f"open_pdks {rd.block(self.man)['pdks'][c['pdk']]['open_pdks_commit']}", "pdk_stamp_scope": "executed",
             "pdk_commit": rd.block(self.man)["pdks"][c["pdk"]]["open_pdks_commit"], "engine_version": c["engine"][2:],
             "version_banner": f"** ngspice-{c['engine'][2:]} : Circuit level simulation program",
             "models_lib_sha256": "worker-lib", "models_lib_sha256_client": f"lib-{c['pdk']}", "models_lib_comparison": "match"}
        w.update(over)
        return w

    def grade(self):
        for c in self.cases:
            c["identity_problems"] = rd.identity_problems(c, self.man, self.meta)
        cmp = rd.compare(self.man, self.cases, self.pred, self.succ)
        return cmp, rd.attribute(self.man, cmp)

    def test_matching_identities_on_one_build_attribute_as_before(self):
        for c in self.cases:
            c["engine_observed"]["binary_sha256"] = f"bin-{c['engine']}"  # one executable per major, whichever backend ran it
        cmp, (verdict, _) = self.grade()
        self.assertTrue(all(r["same_build"] for r in cmp["pdk_effect"].values()))
        self.assertEqual(verdict, "runner_toolchain")

    def test_a_pin_pair_split_across_local_and_fleet_binaries_is_a_mixed_build_not_a_pin_statement(self):
        cmp, (verdict, why) = self.grade()  # default routing: the new-pin ng47 cell runs on the fleet binary, the old-pin one locally
        self.assertIs(cmp["pdk_effect"]["ng47"]["same_build"], False)
        self.assertEqual(verdict, "unresolved")
        self.assertIn("mixed-build", why)

    def test_old_pin_cells_that_observed_the_new_pin_leave_the_attribution_unresolved(self):
        # the duplicated-pin case: old-pin cells carry the new pin's measurements AND observed provenance
        for c in self.cases:
            if c["pdk"] == "old":
                c["pdk_observed"].update(version=f"open_pdks {rd.block(self.man)['pdks']['new']['open_pdks_commit']}", models_lib_sha256="lib-new")
        cmp, (verdict, basis) = self.grade()
        self.assertEqual(verdict, "unresolved")
        self.assertIn("reproduce__old__ng46__base", basis)
        self.assertIn("pdk version", basis)
        self.assertFalse(cmp["reproduce"]["old__ng46"]["measured"])

    def test_engine_hash_version_and_deck_mismatches_are_each_named(self):
        c = next(c for c in self.cases if c["id"] == "reproduce__old__ng47__base")
        c["engine_observed"].update(version="46", binary_sha256="other")
        c["pdk_observed"]["netlist_sha256"] = "other"
        got = rd.identity_problems(c, self.man, self.meta)
        self.assertEqual(len(got), 3)
        self.assertEqual(self.grade()[1][0], "unresolved")

    def test_a_missing_observation_is_a_mismatch_and_a_mismatched_solver_cell_is_not_physical_branch_evidence(self):
        c = next(c for c in self.cases if c["id"] == "solver__new__ng46__trtol7")
        c["check"] = check(3.9e-3, physical=True)
        self.assertEqual(self.grade()[0]["physical_branch"]["n"], 1)
        c["pdk_observed"].pop("models_lib_sha256")
        cmp, _ = self.grade()
        self.assertEqual(cmp["physical_branch"]["n"], 0)
        self.assertTrue(rd.identity_problems(c, self.man, self.meta))

    def test_exactly_the_new_pin_ng47_cells_go_to_the_fleet(self):
        fleet = sorted(c["id"] for c in self.cases if rd.case_backend(self.man, c) == "batch")
        self.assertEqual(len(fleet), 8)
        self.assertTrue(all("__new__ng47__" in i for i in fleet))
        self.assertTrue(all(rd.request_for(self.man, c, rd.frozen_request(self.man))["backend"] == "batch" for c in self.cases if c["id"] in fleet))

    def test_a_fleet_cell_without_a_job_id_or_that_ran_locally_is_a_mismatch(self):
        c = next(c for c in self.cases if c["id"] == "solver__new__ng47__trtol7")
        c["fleet"] = None
        self.assertIn("fleet job_id: not observed", rd.identity_problems(c, self.man, self.meta))
        c["fleet"], c["pdk_observed"]["backend"] = {"job_id": "j"}, "local"
        self.assertTrue(any(p.startswith("backend") for p in rd.identity_problems(c, self.man, self.meta)))

    def test_branch_statement_regenerates_from_the_stored_comparison(self):
        c = next(c for c in self.cases if c["id"] == "solver__new__ng47__trtol7")
        c["check"] = check(3.9e-3, physical=True)
        cmp, _ = self.grade()
        stored = json.loads(json.dumps(cmp, sort_keys=True))
        self.assertEqual(rd.branch_statement(self.man, stored), rd.branch_statement(self.man, cmp))
        self.assertTrue(all("role" in r for r in stored["physical_branch"]["runs"]))


    def test_a_fleet_cell_is_graded_on_the_workers_pdk_not_the_clients(self):
        c = next(c for c in self.cases if c["id"] == "reproduce__new__ng47__base")
        # client resolved the declared pin, the worker executed the OLD pin: the archived client/worker split
        c["worker_observed"] = self.worker(c, pdk_stamp_text="open_pdks " + rd.block(self.man)["pdks"]["old"]["open_pdks_commit"],
                                           pdk_commit=rd.block(self.man)["pdks"]["old"]["open_pdks_commit"])
        got = rd.identity_problems(c, self.man, self.meta)
        self.assertTrue(any(p.startswith("pdk version: observed") for p in got), got)
        self.assertEqual(self.grade()[1][0], "unresolved")

    def test_unreported_worker_fields_are_named_and_leave_the_comparison_unresolved(self):
        c = next(c for c in self.cases if c["id"] == "solver__new__ng47__trtol7")
        c["worker_observed"] = self.worker(c, pdk_stamp_text=None, pdk_commit=None, engine_version=None, version_banner=None)
        got = rd.identity_problems(c, self.man, self.meta)
        for what in ("pdk version", "worker pdk stamp", "engine version", "worker simulator banner"):
            self.assertIn(f"{what}: not observed", got)
        c["worker_observed"] = None
        self.assertTrue(rd.identity_problems(c, self.man, self.meta))

    def _batch_report(self, d, stamp, banner="** ngspice-47 : Circuit", runner_lib="worker-lib", comparison="match", status="pass"):
        d.mkdir(parents=True)
        rep = {
            "status": "pass", "corners": [{"status": "error", "diagnostics": [], "measurements": [], "artifacts": {}}],
            "provenance": {"pdk": {"version": "open_pdks " + rd.block(self.man)["pdks"]["new"]["open_pdks_commit"], "source": "client"}},
            "environment": {"backend": {"resolved": "batch"}, "engine_version": "ngspice-47", "models_lib_sha256": "client-hash",
                            "netlist_sha256": "deck-solver__new__ng47__trtol7",
                            "remote": {"job_id": "job-1", "runner_models_lib_sha256": runner_lib, "models_lib_comparison": {"status": comparison},
                                       "worker_environment": {"pdk": {"stamp_text": stamp, "stamp_scope": "executed"},
                                                              "simulator": {"version_banner": banner}}}}}
        if status is None:
            rep.pop("status")
        (d / "report.json").write_text(json.dumps(rep))

    def test_the_report_loader_catches_a_client_worker_pin_split(self):
        import tempfile
        old, new = (rd.block(self.man)["pdks"][k]["open_pdks_commit"] for k in ("old", "new"))
        case = next(dict(c) for c in self.cases if c["id"] == "solver__new__ng47__trtol7")
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            for name, stamp, ok in (("split", f"open_pdks {old}", False), ("clean", f"open_pdks {new}", True)):
                case["id"] = f"solver__new__ng47__trtol7-{name}"
                self._batch_report(run / case["id"], stamp)
                self.meta["case_inputs"][case["id"]] = {"deck_sha256": "deck-solver__new__ng47__trtol7"}
                self.meta["case_backends"][case["id"]] = "batch"
                rec = rd.load_case(case, run, self.man, run, False)
                self.assertEqual(rec["worker_observed"]["pdk_commit"], old if not ok else new)
                self.assertEqual(rec["pdk_observed"]["version"], f"open_pdks {new}")  # the client value stays the client's
                got = rd.identity_problems(rec, self.man, self.meta)
                self.assertEqual([p for p in got if p.startswith("pdk version")] == [], ok, got)

    def _load(self, name, **kw):
        import tempfile
        new = rd.block(self.man)["pdks"]["new"]["open_pdks_commit"]
        case = next(dict(c) for c in self.cases if c["id"] == "solver__new__ng47__trtol7")
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            case["id"] = f"solver__new__ng47__trtol7-{name}"
            self._batch_report(run / case["id"], kw.pop("stamp", f"open_pdks {new}"), **kw)
            self.meta["case_inputs"][case["id"]] = {"deck_sha256": "deck-solver__new__ng47__trtol7"}
            self.meta["case_backends"][case["id"]] = "batch"
            return rd.load_case(case, run, self.man, run, False)

    def test_a_job_id_belonging_to_another_batch_member_is_a_mismatch(self):
        fleet = [c for c in self.cases if c["fleet"]]
        a, b = fleet[0], fleet[1]
        self.assertEqual(rd.identity_problems(a, self.man, self.meta), [])
        a["fleet"] = {"job_id": b["fleet"]["job_id"]}  # same deck/PVT family, the other case's job
        self.assertTrue(any(p.startswith("fleet job_id: observed") for p in rd.identity_problems(a, self.man, self.meta)))
        self.meta["run_results"] = []  # no member to match: unverifiable, never a pass
        self.assertTrue(any(p.startswith("fleet job_id") for p in rd.identity_problems(b, self.man, self.meta)))

    def test_an_unverified_repeat_solver_or_waveform_pair_is_not_compared(self):
        wf = {"time": [0.0, 1.0], "n": [0.0, 1.0]}
        for c in self.cases:
            c["_wave"] = wf
        by = {c["id"]: c for c in self.cases}
        rep, first = by["repeat__new__ng47__base"], by["reproduce__new__ng47__base"]
        sol = by["solver__new__ng47__trtol7"]
        for c in (rep, sol, first):
            c["identity_problems"] = ["corner process: observed 'tt', requested 'fs'"]
        for c in self.cases:
            c.setdefault("identity_problems", [])
        cmp = rd.compare(self.man, self.cases, self.pred, self.succ)
        r = cmp["repeat"]["new__ng47"]
        self.assertFalse(r["measured"])
        self.assertIsNone(r["release_delay_s"])
        self.assertIsNone(r["waveform"])
        self.assertIsNotNone(r["raw_release_delay_s"])  # the raw observation is kept
        row = cmp["solver"]["ng47"]["variants"]["trtol7"]
        self.assertFalse(row["measured"])
        self.assertIsNone(row["release_delay_s"])
        self.assertIsNotNone(row["raw_release_delay_s"])
        self.assertTrue(cmp["pdk_effect"]["ng47"]["identity_problems"])
        self.assertIsNone(cmp["pdk_effect"]["ng47"]["waveform"])
        self.assertIsNone(cmp["engine_divergence"])

    def test_the_returned_corner_must_be_the_requested_point_and_alone(self):
        import tempfile
        pt = rd.block(self.man)["point"]
        base = {"process": pt["process"], "temperature_c": pt["temperature_c"], "supply_v": {"vset": pt["supply_v"]}}
        new = rd.block(self.man)["pdks"]["new"]["open_pdks_commit"]
        cases = {
            "ok": [dict(base)],
            "process": [{**base, "process": "tt"}],
            "temp": [{**base, "temperature_c": 27}],
            "supply": [{**base, "supply_v": {"vset": 3.63}}],
            "missing": [{"status": "error"}],
            "two": [dict(base), dict(base)],
        }
        want = {"ok": [], "process": ["corner process: observed 'tt', requested 'fs'"],
                "temp": ["corner temperature_c: observed 27, requested -40"], "supply": ["corner supply_v: observed 3.63, requested 3.3"],
                "missing": 3, "two": 1}
        for name, corners in cases.items():
            d = {"status": "error", "diagnostics": [], "measurements": [], "artifacts": {}}
            with tempfile.TemporaryDirectory() as tmp:
                run = Path(tmp)
                case = next(dict(c) for c in self.cases if c["id"] == "solver__new__ng47__trtol7")
                case["id"] += f"-{name}"
                self._batch_report(run / case["id"], f"open_pdks {new}")
                rep = json.loads((run / case["id"] / "report.json").read_text())
                rep["corners"] = [{**d, **c} for c in corners]
                (run / case["id"] / "report.json").write_text(json.dumps(rep))
                self.meta["case_inputs"][case["id"]] = {"deck_sha256": "deck-solver__new__ng47__trtol7"}
                self.meta["case_backends"][case["id"]] = "batch"
                rec = rd.load_case(case, run, self.man, run, False)
            got = [p for p in rd.identity_problems(rec, self.man, self.meta) if p.startswith("corner")]
            if isinstance(want[name], int):
                self.assertEqual(len(got), want[name], (name, got))
            else:
                self.assertEqual(got, want[name], name)
            self.assertEqual(rec["corner_observed"]["n_corners"], len(corners))
            if name == "supply":
                self.assertEqual(rec["corner_observed"]["supply_v"], 3.63)  # the observed coordinates are recorded

    def test_the_loader_keeps_the_workers_model_hash_apart_from_the_clients_and_a_mismatch_excludes_the_cell(self):
        ok = self._load("ok")
        self.assertEqual(ok["worker_observed"]["models_lib_sha256"], "worker-lib")
        self.assertEqual(ok["worker_observed"]["models_lib_sha256_client"], "client-hash")
        self.assertEqual(ok["pdk_observed"]["models_lib_sha256"], "client-hash")
        self.assertEqual([p for p in rd.identity_problems(ok, self.man, self.meta) if "models_lib" in p], [])
        bad = self._load("bad", comparison="mismatch")
        self.assertEqual(bad["worker_observed"]["models_lib_comparison"], "mismatch")
        self.assertIn("worker models_lib_comparison: observed 'mismatch', submitted 'match'", rd.identity_problems(bad, self.man, self.meta))
        gone = self._load("gone", runner_lib=None)
        self.assertIn("worker models_lib_sha256: not observed", rd.identity_problems(gone, self.man, self.meta))

    def test_a_report_without_a_top_level_status_is_still_graded_on_its_identity(self):
        old = rd.block(self.man)["pdks"]["old"]["open_pdks_commit"]
        for status in ("pass", None):
            rec = self._load(f"s-{status}", stamp=f"open_pdks {old}", status=status)
            got = rd.identity_problems(rec, self.man, self.meta)
            self.assertTrue(any(p.startswith("pdk version: observed") for p in got), (status, got))
            self.assertEqual("report status: not observed" in got, status is None)
        absent = {"id": "x", "pdk": "new", "engine": "ng47", "klt_status": None, "report_loaded": False}
        self.assertEqual(rd.identity_problems(absent, self.man, self.meta), [])

    def test_the_record_stage_summary_survives_a_missing_engine_hash(self):
        a = {"binary_sha256": None, "version_banner": "b"}
        b = {"binary_sha256": "abc", "version_banner": "b"}
        builds = sorted({(s.get("binary_sha256"), s.get("version_banner") or "") for s in (a, b)}, key=lambda x: (x[0] is not None, x[0] or "", x[1]))
        self.assertEqual(builds[0][0], None)
        self.assertEqual(rd.engine_summary(self.man, [dict(c, engine_observed=(a if c["id"] == "reproduce__new__ng47__base" else b) if c["engine"] == "ng47" else c["engine_observed"]) for c in self.cases], {})["ng47"]["cases_without_binary_sha256"],
                         ["reproduce__new__ng47__base"])


class SubmittedRequestFileTest(unittest.TestCase):
    def test_the_snapshot_and_validation_use_the_file_passed_to_klt(self):
        import tempfile
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        c = next(c for c in rd.build_matrix(man) if rd.case_backend(man, c) == "batch")
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            self.assertEqual(rd.submitted_request_file(man, c, d), d / f"{c['id']}.request.json")
        local = next((c for c in rd.build_matrix(man) if rd.case_backend(man, c) != "batch"), None)
        if local:
            self.assertEqual(rd.submitted_request_file(man, local, Path("/x")), Path("/x/request.json"))


class SubmitBatchTest(unittest.TestCase):
    def test_each_member_keeps_its_own_exit_code_and_the_aggregate_is_kept_separately(self):
        import subprocess, tempfile
        from unittest import mock
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        base, archived = rd.frozen_deck(man), rd.frozen_request(man)
        cases = [c for c in rd.build_matrix(man)][:2]
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            envelope = {"requests": [{"request": f"{c['id']}.request.json", "exit_code": code, "report": str(run / "batch-set" / c["id"] / "report.json")}
                                     for c, code in zip(cases, (0, 4))]}
            for c in cases:
                (run / "batch-set" / c["id"]).mkdir(parents=True)
                (run / "batch-set" / c["id"] / "report.json").write_text(json.dumps({"status": "pass"}))
            done = subprocess.CompletedProcess([], 4, json.dumps(envelope), "")
            with unittest.mock.patch.object(rd.subprocess, "run", return_value=done):
                inp = [(c, *rd.case_inputs(man, c, base, archived)) for c in cases]
                res = rd.submit_batch(rd.prepare_batch(inp, run), run, 600, 4, inp)
        self.assertEqual([r["exit"] for r in res], [0, 4])
        self.assertEqual([r["aggregate_exit"] for r in res], [4, 4])

    def _submit(self, order, drop=()):
        import subprocess, tempfile
        from unittest import mock
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        base, archived = rd.frozen_deck(man), rd.frozen_request(man)
        by_id = {c["id"]: c for c in rd.build_matrix(man)}
        short, long_ = by_id["solver__new__ng47__reltol2e-4"], by_id["solver__new__ng47__reltol2e-4-tmax1u"]
        code = {short["id"]: 4, long_["id"]: 0}
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            members = []
            for cid in order:
                if cid in drop:
                    continue
                (run / "batch-set" / cid).mkdir(parents=True)
                (run / "batch-set" / cid / "report.json").write_text(json.dumps({"status": "pass", "who": cid}))
                members.append({"request": str(run / cid / f"{cid}.request.json"), "exit_code": code[cid], "report": str(run / "batch-set" / cid / "report.json")})
            done = subprocess.CompletedProcess([], 4, json.dumps({"requests": members}), "")
            with unittest.mock.patch.object(rd.subprocess, "run", return_value=done):
                inp = [(c, *rd.case_inputs(man, c, base, archived)) for c in (short, long_)]
                res = rd.submit_batch(rd.prepare_batch(inp, run), run, 600, 4, inp)
            who = {c["id"]: (json.loads((run / c["id"] / "report.json").read_text()).get("who") if (run / c["id"] / "report.json").is_file() else None)
                   for c in (short, long_)}
        return {r["id"]: r for r in res}, who, short["id"], long_["id"]

    def test_overlapping_case_ids_match_exact_requests_in_any_order(self):
        for flip in (False, True):
            ids = ["solver__new__ng47__reltol2e-4", "solver__new__ng47__reltol2e-4-tmax1u"]
            res, who, s_id, l_id = self._submit(ids[::-1] if flip else ids)
            self.assertEqual((res[s_id]["exit"], res[l_id]["exit"]), (4, 0))
            self.assertEqual(who, {s_id: s_id, l_id: l_id})

    def test_a_missing_member_is_left_unassigned_not_given_a_neighbours_report(self):
        res, who, s_id, l_id = self._submit(["solver__new__ng47__reltol2e-4", "solver__new__ng47__reltol2e-4-tmax1u"], drop=("solver__new__ng47__reltol2e-4",))
        self.assertEqual((res[s_id]["status"], res[s_id]["exit"], who[s_id]), ("NO-REPORT", None, None))
        self.assertEqual((res[l_id]["exit"], who[l_id]), (0, l_id))


class SubmitBatchFailureTest(unittest.TestCase):
    """Fleet failure paths that must not turn into false submission evidence (klt preflight refusal, client timeout, odd reports)."""

    def setUp(self):
        import tempfile
        self.man = rd.sim_common.load_manifest(rd.MANIFEST)
        self.base, self.archived = rd.frozen_deck(self.man), rd.frozen_request(self.man)
        self.cases = rd.build_matrix(self.man)[:3]
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run = Path(self.tmp.name)

    def go(self, side_effect=None, completed=None):
        import subprocess
        from unittest import mock
        inputs = [(c, *rd.case_inputs(self.man, c, self.base, self.archived)) for c in self.cases]
        with unittest.mock.patch.object(rd.subprocess, "run", side_effect=side_effect, return_value=completed):
            return rd.submit_batch(rd.prepare_batch(inputs, self.run), self.run, 600, 4, inputs)

    def test_a_preflight_refusal_is_recorded_as_nothing_submitted(self):
        import subprocess
        c0 = self.cases[0]["id"]
        err = (f"error: --batch-set refused before submitting anything: 1 of 3 request(s) failed validation:\n"
               f"  {self.run}/{c0}/{c0}.request.json: batch_set_preflight_failed: netlist missing\n")
        res = self.go(completed=subprocess.CompletedProcess([], 1, "", err))
        self.assertTrue(all(r["status"] == "PREFLIGHT-REFUSED" and r["submitted"] is False for r in res))
        self.assertIn("netlist missing", res[0]["submission_note"])
        self.assertNotIn("netlist missing", res[1]["submission_note"])

    def test_a_failure_without_a_preflight_marker_stays_unknown(self):
        import subprocess
        res = self.go(completed=subprocess.CompletedProcess([], 1, "", "boom"))
        self.assertTrue(all(r["status"] == "NO-REPORT" and r["submission"] == "unknown" and "submitted" not in r for r in res))

    def test_a_timeout_recovers_finished_members_from_the_set_manifest_and_keeps_the_rest_unknown(self):
        import subprocess
        out = self.run / "batch-set"
        ents = []
        for i, c in enumerate(self.cases):
            d = out / c["id"]
            d.mkdir(parents=True)
            done = i == 0
            if done:
                (d / "report.json").write_text(json.dumps({"status": "pass"}))
            ents.append({"index": i, "request": str(self.run / c["id"] / f"{c['id']}.request.json"), "dir": str(d),
                         "status": "pass" if done else "pending", "job_id": "klt-sim-1" if done else None, "job_ids": [], "attempts": 1})
        (out / "set-manifest.json").write_text(json.dumps({"requests": ents}))
        res = self.go(side_effect=subprocess.TimeoutExpired("klt", 1))
        self.assertEqual((res[0]["status"], res[0]["batch_member"]["job_id"]), ("pass", "klt-sim-1"))
        self.assertTrue((self.run / self.cases[0]["id"] / "report.json").is_file())
        self.assertEqual([r["status"] for r in res[1:]], ["CLIENT-TIMEOUT"] * 2)
        self.assertFalse(any((self.run / c["id"] / "report.json").is_file() for c in self.cases[1:]))

    def test_per_member_refusals_are_recorded_as_refused_not_submitted(self):
        import subprocess
        members = [{"index": i, "request": str(self.run / c["id"] / f"{c['id']}.request.json"), "status": "error", "exit_code": 1,
                    "job_id": None, "job_ids": [], "report": None, "error": {"message": "no capacity", "code": "batch_no_capacity"}}
                   for i, c in enumerate(self.cases)]
        env = {"status": "error", "submitted": 0, "refused": len(members), "requests": members}
        res = self.go(completed=subprocess.CompletedProcess([], 1, json.dumps(env), ""))
        self.assertTrue(all(r["submission"] == "refused" and r["submitted"] is False for r in res))
        self.assertIn("batch_no_capacity", res[0]["submission_note"])

    def test_a_timeout_keeps_a_member_with_a_job_id_accepted_and_the_pending_ones_unknown(self):
        import subprocess
        out = self.run / "batch-set"
        ents = []
        for i, c in enumerate(self.cases):
            d = out / c["id"]
            d.mkdir(parents=True)
            done = i == 0
            if done:
                (d / "report.json").write_text(json.dumps({"status": "pass"}))
            running = i == 1
            ents.append({"index": i, "request": str(self.run / c["id"] / f"{c['id']}.request.json"), "dir": str(d),
                         "status": "pass" if done else "running" if running else "pending",
                         "job_id": "klt-sim-1" if done else "klt-sim-2" if running else None,
                         "job_ids": ["klt-sim-1"] if done else ["klt-sim-2"] if running else [], "attempts": 1 if (done or running) else 0})
        (out / "set-manifest.json").write_text(json.dumps({"requests": ents}))
        res = self.go(side_effect=subprocess.TimeoutExpired("klt", 1))
        self.assertEqual([r["submission"] for r in res], ["accepted", "accepted", "unknown"])
        self.assertIn("klt-sim-2", res[1]["submission_note"])
        self.assertNotIn("submitted", res[1])

    def test_a_withheld_not_launched_member_is_refused_through_timeout_recovery(self):
        import subprocess
        out = self.run / "batch-set"
        ents = []
        for i, c in enumerate(self.cases):
            d = out / c["id"]
            d.mkdir(parents=True)
            run = i == 0
            ents.append({"index": i, "request": str(self.run / c["id"] / f"{c['id']}.request.json"), "dir": str(d),
                         "status": "pending" if run else "error", "job_id": "klt-sim-1" if run else None,
                         "job_ids": ["klt-sim-1"] if run else [], "attempts": 1 if run else 0,
                         **({} if run else {"error_code": "not_launched"})})
        (out / "set-manifest.json").write_text(json.dumps({"requests": ents}))
        res = self.go(side_effect=subprocess.TimeoutExpired("klt", 1))
        self.assertEqual([r["submission"] for r in res], ["accepted", "refused", "refused"])
        cases, f = self._through_record(res)
        self.assertTrue(all(c["outcome"].startswith("NOT RUN") for c in cases[1:]))

    def test_not_launched_with_an_attempt_or_job_id_is_not_a_refusal(self):
        err = {"status": "error", "error": {"code": "not_launched", "message": "x"}}
        self.assertEqual(rd.member_submission({**err, "attempts": 1}, False)[0], "unknown")
        self.assertEqual(rd.member_submission({**err, "attempts": 0, "job_ids": ["j"]}, False)[0], "accepted")

    def test_nr_reason_names_a_local_refusal_not_the_fleet(self):
        cases = [{"id": "a", "outcome": "NOT RUN (the local klt client refused the request before any simulator ran: pdk_version_unmet)"},
                 {"id": "b", "outcome": "NOT RUN (fleet-only run: x)"}]
        reason = rd.nr_reason(cases, ["a", "b"])
        self.assertIn("local klt client refused each request before any simulator ran, e.g. pdk_version_unmet (1: a)", reason)
        self.assertIn("the fleet cannot supply their PDK pin and/or engine (1: b)", reason)

    def _through_record(self, res):
        cases = [{"id": r["id"], "outcome": "NOT SUBMITTED / no report", "report_loaded": False} for r in res]
        for c, r in zip(cases, res):
            rd.apply_submission(c, r)
        return cases, rd.run_facts(cases)

    def test_record_stage_all_members_refused_for_capacity_publishes_zero_submitted(self):
        import subprocess
        members = [{"request": str(self.run / c["id"] / f"{c['id']}.request.json"), "status": "error", "job_id": None, "job_ids": [],
                    "report": None, "error": {"code": "batch_no_capacity", "message": "x"}} for c in self.cases]
        res = self.go(completed=subprocess.CompletedProcess([], 1, json.dumps({"submitted": 0, "refused": 3, "requests": members}), ""))
        cases, f = self._through_record(res)
        self.assertTrue(all(c["outcome"].startswith("NOT RUN") and "batch_no_capacity" in c["outcome"] for c in cases))
        self.assertEqual((f["ran"], len(f["not_run"])), (0, 3))
        self.assertIn("0 of 3 declared case(s) were submitted", rd.backends_phrase(f))

    def test_record_stage_timeout_with_a_running_member_keeps_its_job_and_marks_pending_ones_unknown(self):
        import subprocess
        out = self.run / "batch-set"
        ents = []
        for i, c in enumerate(self.cases):
            d = out / c["id"]
            d.mkdir(parents=True)
            if i == 0:
                (d / "report.json").write_text(json.dumps({"status": "pass"}))
            ents.append({"request": str(self.run / c["id"] / f"{c['id']}.request.json"), "dir": str(d),
                         "status": ["pass", "running", "pending"][i], "job_ids": [f"klt-sim-{i}"] if i < 2 else []})
        (out / "set-manifest.json").write_text(json.dumps({"requests": ents}))
        res = self.go(side_effect=subprocess.TimeoutExpired("klt", 1))
        cases, f = self._through_record(res)
        cases[0]["report_loaded"] = True  # the recovered report is read by load_case
        self.assertTrue(cases[1]["outcome"].startswith("SUBMITTED, NO REPORT") and "klt-sim-1" in cases[1]["outcome"])
        self.assertTrue(cases[2]["outcome"].startswith("SUBMISSION UNKNOWN"))
        f = rd.run_facts(cases)
        self.assertEqual(f["submission_unknown"], [cases[2]["id"]])
        self.assertIn("2 of 3 declared case(s) were submitted", rd.backends_phrase(f))

    def _klt_layout_members(self):
        out = self.run / "batch-set"
        ents = []
        for i, c in enumerate(self.cases):
            d = out / f"{c['id']}.request"  # klt's real member directory: the request file's stem
            d.mkdir(parents=True)
            (d / "report.json").write_text(json.dumps({"status": "pass"}))
            ents.append({"request": str(self.run / c["id"] / f"{c['id']}.request.json"), "dir": str(d),
                         "status": "pass", "job_ids": [f"klt-sim-{i}"]})
        (out / "set-manifest.json").write_text(json.dumps({"requests": ents}))

    def test_timeout_recovers_finished_reports_from_klts_request_stem_directories(self):
        import subprocess
        self._klt_layout_members()
        res = self.go(side_effect=subprocess.TimeoutExpired("klt", 1))
        self.assertEqual([r["status"] for r in res], ["pass"] * len(self.cases))

    def test_empty_stdout_recovers_finished_reports_from_klts_request_stem_directories(self):
        import subprocess
        self._klt_layout_members()
        res = self.go(completed=subprocess.CompletedProcess([], 1, "", ""))
        self.assertEqual([r["status"] for r in res], ["pass"] * len(self.cases))

    def test_a_member_directory_outside_this_batch_is_not_trusted(self):
        import subprocess
        self._klt_layout_members()
        man = json.loads((self.run / "batch-set" / "set-manifest.json").read_text())
        other = self.run / "elsewhere" / "x"
        other.mkdir(parents=True)
        (other / "report.json").write_text(json.dumps({"status": "pass"}))
        man["requests"][0]["dir"] = str(other)
        (self.run / "batch-set" / "set-manifest.json").write_text(json.dumps(man))
        res = self.go(side_effect=subprocess.TimeoutExpired("klt", 1))
        self.assertNotEqual(res[0]["status"], "pass")

    def test_run_prepares_every_fleet_input_before_any_dispatch(self):
        inputs = [(c, *rd.case_inputs(self.man, c, self.base, self.archived)) for c in self.cases]
        reqs = rd.prepare_batch(inputs, self.run)
        for c, r in zip(self.cases, reqs):
            for n in ("netlist.spice", "request.json", f"{c['id']}.request.json"):
                self.assertTrue((self.run / c["id"] / n).is_file())

    def test_run_prepares_every_local_input_before_any_simulation_and_submit_case_tolerates_it(self):
        import subprocess
        inputs = [(c, *rd.case_inputs(self.man, c, self.base, self.archived)) for c in self.cases]
        rd.prepare_local(inputs, self.run)
        for c in self.cases:
            for n in ("netlist.spice", "request.json"):
                self.assertTrue((self.run / c["id"] / n).is_file())
        c, deck, req = inputs[0]
        ident = {"engines": {c["engine"]: {"binary": "x", "version": "v"}}, "pdks": {c["pdk"]: {"root": "/x", "version": "v"}}}
        ok = subprocess.CompletedProcess([], 0, json.dumps({"status": "ok", "corners": [{}]}), "")
        with unittest.mock.patch.object(rd.subprocess, "run", return_value=ok):
            r = rd.submit_case(c, self.run, ident, "local")  # retry over a prepared directory must not raise
        self.assertEqual(r["submission"], "accepted")
        # stopped after the first local result: the rest have inputs but no receipt, so they stay out of the submitted count
        with unittest.mock.patch.object(rd, "case_backend", return_value="local"):
            got = rd.recover_receipts({"v": 1}, self.cases, self.run, {})
        by = {x["id"]: x for x in got}
        self.assertEqual(by[c["id"]]["submission"], "accepted")
        self.assertNotIn(self.cases[1]["id"], by)

    def test_local_dispatch_leaves_the_prepared_inputs_untouched(self):
        import subprocess, stat
        inputs = [(c, *rd.case_inputs(self.man, c, self.base, self.archived)) for c in self.cases]
        rd.prepare_local(inputs, self.run)
        c, deck, req = inputs[0]
        files = [self.run / c["id"] / n for n in ("netlist.spice", "request.json")]
        before = [f.read_bytes() for f in files]
        for f in files:
            f.chmod(stat.S_IRUSR)  # a redundant reopen-for-write would now raise
        ident = {"engines": {c["engine"]: {"binary": "x", "version": "v"}}, "pdks": {c["pdk"]: {"root": "/x", "version": "v"}}}
        ok = subprocess.CompletedProcess([], 0, json.dumps({"status": "ok", "corners": [{}]}), "")
        try:
            with unittest.mock.patch.object(rd.subprocess, "run", return_value=ok):
                r = rd.submit_case(c, self.run, ident, "local")
            self.assertEqual(r["submission"], "accepted")
            self.assertEqual(before, [f.read_bytes() for f in files])
        finally:
            for f in files:
                f.chmod(stat.S_IRUSR | stat.S_IWUSR)

    def test_a_failed_run_summary_write_keeps_the_original_run_metadata(self):
        mp = self.run / "run.json"
        mp.parent.mkdir(parents=True, exist_ok=True)
        rd.write_json_atomic(mp, {"a": 1})
        with unittest.mock.patch.object(rd.os, "replace", side_effect=OSError(27, "File too large")):
            with self.assertRaises(OSError):
                rd.write_json_atomic(mp, {"a": 2})
        self.assertEqual(json.loads(mp.read_text()), {"a": 1})
        self.assertEqual([x.name for x in mp.parent.glob("run.json*")], ["run.json"])

    def test_the_facts_count_only_established_submissions_and_name_the_unknown_ones(self):
        cases = [{"id": "a", "outcome": "pass", "report_loaded": True, "submission": {"state": "accepted"}},
                 {"id": "b", "outcome": "SUBMITTED, NO REPORT", "report_loaded": False, "submission": {"state": "accepted"}},
                 {"id": "c", "outcome": "SUBMISSION UNKNOWN", "report_loaded": False, "submission": {"state": "unknown"}},
                 {"id": "d", "outcome": "NOT RUN (refused)", "report_loaded": False, "submission": {"state": "refused"}}]
        f = rd.run_facts(cases)
        self.assertEqual(f["submission_unknown"], ["c"])
        phrase = rd.backends_phrase(f)
        self.assertIn("2 of 4 declared case(s) were submitted", phrase)
        self.assertIn("1 more have an unestablished submission status (c)", phrase)
        self.assertIn("1 declared case(s) were NOT RUN", phrase)

    def _entries(self, out, over):
        ents = []
        for i, c in enumerate(self.cases):
            d = out / c["id"]
            d.mkdir(parents=True, exist_ok=True)
            ents.append({"index": i, "request": str(self.run / c["id"] / f"{c['id']}.request.json"), "dir": str(d),
                         "status": "pending", "job_ids": [], **over.get(i, {})})
        (out / "set-manifest.json").write_text(json.dumps({"requests": ents}))
        return ents

    def test_a_collection_error_keeps_the_job_id_from_the_shard_receipt_and_manifest(self):
        import subprocess
        out = self.run / "batch-set"
        self._entries(out, {1: {"status": "error", "job_ids": ["klt-sim-9"]}})
        members = [{"request": str(self.run / c["id"] / f"{c['id']}.request.json"), "status": "error", "job_id": None, "job_ids": [],
                    "report": None, "error": {"code": "collect_failed", "message": "x"},
                    "shards": [{"job_id": "klt-sim-9"}] if i == 1 else []} for i, c in enumerate(self.cases)]
        res = self.go(completed=subprocess.CompletedProcess([], 1, json.dumps({"requests": members}), ""))
        self.assertEqual(res[1]["submission"], "accepted")
        self.assertIn("klt-sim-9", res[1]["submission_note"])
        self.assertEqual(res[0]["submission"], "unknown")
        c = {"id": res[1]["id"], "outcome": "x", "report_loaded": False}
        rd.apply_submission(c, res[1])
        self.assertEqual(c["submission"]["job_ids"], ["klt-sim-9"])
        self.assertTrue(c["outcome"].startswith("SUBMITTED, NO REPORT"))

    def test_a_killed_client_with_empty_stdout_recovers_ids_and_report_from_the_manifest(self):
        import subprocess
        out = self.run / "batch-set"
        self._entries(out, {0: {"status": "pass", "job_ids": ["klt-sim-1"]}, 1: {"status": "running", "job_ids": ["klt-sim-2"]}})
        (out / self.cases[0]["id"] / "report.json").write_text(json.dumps({"status": "pass"}))
        res = self.go(completed=subprocess.CompletedProcess([], -15, "", ""))
        self.assertEqual([r["submission"] for r in res], ["accepted", "accepted", "unknown"])
        self.assertEqual(res[0]["status"], "pass")
        self.assertTrue((self.run / self.cases[0]["id"] / "report.json").is_file())

    def _running_member_with_report(self, report, job_ids=("klt-sim-1",)):
        import subprocess
        out = self.run / "batch-set"
        self._entries(out, {0: {"status": "running", "job_id": job_ids[0], "job_ids": list(job_ids)}})
        (out / self.cases[0]["id"] / "report.json").write_text(report if isinstance(report, str) else json.dumps(report))
        return self.go(completed=subprocess.CompletedProcess([], -15, "", ""))

    def test_a_complete_report_with_a_matching_job_is_recovered_while_the_manifest_still_says_running(self):
        res = self._running_member_with_report({"status": "pass", "environment": {"remote": {"job_id": "klt-sim-1"}}})
        self.assertEqual(res[0]["status"], "pass")
        self.assertEqual(res[0]["submission"], "accepted")
        self.assertTrue((self.run / self.cases[0]["id"] / "report.json").is_file())

    def test_a_partial_or_mismatched_report_of_a_running_member_stays_ungraded(self):
        for rep in ('{"status": "pa', {"status": "pass"},
                    {"status": "pass", "environment": {"remote": {"job_id": "klt-sim-OTHER"}}},
                    {"environment": {"remote": {"job_id": "klt-sim-1"}}}):
            with self.subTest(rep=rep):
                res = self._running_member_with_report(rep)
                self.assertEqual(res[0]["status"], "NO-REPORT")
                self.assertFalse((self.run / self.cases[0]["id"] / "report.json").exists())

    def test_a_fractional_capacity_wait_reaches_klt_unchanged(self):
        import subprocess
        inputs = [(c, *rd.case_inputs(self.man, c, self.base, self.archived)) for c in self.cases]
        with unittest.mock.patch.object(rd.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "")) as run:
            rd.submit_batch(rd.prepare_batch(inputs, self.run), self.run, 0.2, 4, inputs)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[cmd.index("--wait-for-capacity") + 1], "0.2")

    def test_counts_and_reasons_agree_across_claim_headers_and_absent_coverage(self):
        cases = [{"id": "a", "outcome": "pass", "report_loaded": True, "submission": {"state": "accepted"}, "pdk": "p", "engine": "e"},
                 {"id": "b", "outcome": "SUBMITTED, NO REPORT", "report_loaded": False, "submission": {"state": "accepted"}},
                 {"id": "c", "outcome": "SUBMISSION UNKNOWN", "report_loaded": False, "submission": {"state": "unknown"}},
                 {"id": "d", "outcome": "NOT RUN (klt ended this member as an error before assigning a job id (batch_no_capacity))",
                  "report_loaded": False, "submission": {"state": "refused"}},
                 {"id": "e", "outcome": "NOT RUN (no pin)", "report_loaded": False}]
        f = rd.run_facts(cases)
        self.assertEqual((f["submitted"], f["ran"], f["unconfirmed"], f["submission_unknown"]), (2, 3, ["b"], ["c"]))
        claim = rd.fill_claim("{executed_combos} | {rerun_scope}", cases)
        self.assertIn("1 submitted case(s) returned no report", claim)
        self.assertIn("1 case(s) with an unestablished submission", claim)
        reason = rd.nr_reason(cases, f["not_run"])
        self.assertIn("batch_no_capacity (1: d)", reason)
        self.assertIn("(1: e)", reason)

    def test_an_uncoded_member_error_is_unknown_not_refused_and_keeps_its_diagnostic(self):
        import subprocess
        mk = lambda c, err: {"request": str(self.run / c["id"] / f"{c['id']}.request.json"), "status": "error", "job_id": None,
                             "job_ids": [], "report": None, "error": err}
        members = [mk(self.cases[0], {"message": "client timed out waiting for the acknowledgement"})] + \
                  [mk(c, {"code": "batch_no_capacity", "message": "x"}) for c in self.cases[1:]]
        res = self.go(completed=subprocess.CompletedProcess([], 1, json.dumps({"requests": members}), ""))
        self.assertEqual([r["submission"] for r in res], ["unknown", "refused", "refused"])
        self.assertIn("no refusal code", res[0]["submission_note"])
        self.assertIn("timed out", res[0]["submission_note"])
        cases, f = self._through_record(res)
        self.assertTrue(cases[0]["outcome"].startswith("SUBMISSION UNKNOWN"))
        self.assertEqual((f["submitted"], f["submission_unknown"], len(f["not_run"])), (0, [cases[0]["id"]], 2))

    def test_no_receipt_is_an_unknown_submission_never_a_submitted_one(self):
        cases = [{"id": c["id"], "outcome": "NOT SUBMITTED / no report", "report_loaded": False} for c in self.cases]
        for c in cases:
            rd.apply_submission(c, {})
        f = rd.run_facts(cases)
        self.assertEqual((f["submitted"], len(f["submission_unknown"])), (0, len(cases)))
        self.assertTrue(all(c["outcome"].startswith("SUBMISSION UNKNOWN") for c in cases))

    def test_recover_receipts_reads_the_manifest_an_interrupted_driver_left(self):
        man = {"v": 1}
        out = self.run / "batch-set"
        self._entries(out, {0: {"status": "running", "job_ids": ["klt-sim-9"]}})
        with unittest.mock.patch.object(rd, "case_backend", return_value="batch"):
            got = rd.recover_receipts(man, self.cases, self.run, {})
        by = {r["id"]: r for r in got}
        self.assertEqual([by[c["id"]]["submission"] for c in self.cases], ["accepted", "unknown", "unknown"])
        self.assertIn("klt-sim-9", by[self.cases[0]["id"]]["submission_note"])
        with unittest.mock.patch.object(rd, "case_backend", return_value="batch"):
            kept = rd.recover_receipts(man, self.cases, self.run, {"run_results": [{"id": self.cases[0]["id"], "submission": "refused"}]})
        self.assertEqual(next(r for r in kept if r["id"] == self.cases[0]["id"])["submission"], "refused")

    def test_an_interrupted_mixed_run_keeps_its_finished_local_cells_submitted_and_the_fleet_cells_unknown(self):
        local = self.cases[0]["id"]
        (self.run / local).mkdir(parents=True)
        (self.run / local / "report.json").write_text(json.dumps({"status": "ok", "corners": [{}]}))
        backend = lambda man, c: "local" if c["id"] == local else "batch"
        with unittest.mock.patch.object(rd, "case_backend", side_effect=backend):
            got = rd.recover_receipts({"v": 1}, self.cases, self.run, {})
        by = {r["id"]: r for r in got}
        self.assertEqual([by[c["id"]]["submission"] for c in self.cases], ["accepted", "unknown", "unknown"])
        cases = [{"id": c["id"], "outcome": "NOT SUBMITTED / no report", "report_loaded": c["id"] == local} for c in self.cases]
        for c in cases:
            rd.apply_submission(c, by[c["id"]])
        f = rd.run_facts(cases)
        self.assertEqual((f["submitted"], len(f["submission_unknown"])), (1, 2))

    def test_an_interrupted_run_recovers_a_saved_whole_set_refusal_and_keeps_other_requests_unknown(self):
        c0 = self.cases[0]["id"]
        err = (f"error: --batch-set refused before submitting anything: 1 of 3 request(s) failed validation:\n"
               f"  {self.run}/{c0}/{c0}.request.json: batch_set_preflight_failed: netlist missing\n")
        (self.run / "batch-set.stderr").write_text(err)
        (self.run / "batch-set.envelope.json").write_text("")
        with unittest.mock.patch.object(rd, "case_backend", return_value="batch"):
            got = rd.recover_receipts({"v": 1}, self.cases, self.run, {})
        self.assertTrue(all(r["submission"] == "refused" for r in got))
        cases, f = self._through_record(got)
        self.assertEqual((f["ran"], len(f["not_run"])), (0, 3))
        # with no saved outcome at all, the same requests stay unknown
        (self.run / "batch-set.stderr").unlink()
        (self.run / "batch-set.envelope.json").unlink()
        with unittest.mock.patch.object(rd, "case_backend", return_value="batch"):
            got = rd.recover_receipts({"v": 1}, self.cases, self.run, {})
        self.assertTrue(all(r["submission"] == "unknown" for r in got))

    def test_a_local_client_timeout_is_an_unknown_submission_in_the_row_and_the_summary(self):
        import subprocess
        c = self.cases[0]
        ident = {"engines": {c["engine"]: {"binary": "x", "version": "v"}}, "pdks": {c["pdk"]: {"root": "/x", "version": "v"}}}
        with unittest.mock.patch.object(rd.subprocess, "run", side_effect=subprocess.TimeoutExpired("klt", 1)):
            r = rd.submit_case(c, self.run, ident, "local")
        self.assertEqual((r["status"], r["submission"]), ("CLIENT-TIMEOUT", "unknown"))
        cases, f = self._through_record([r])
        self.assertTrue(cases[0]["outcome"].startswith("SUBMISSION UNKNOWN"))
        self.assertEqual((f["submitted"], f["submission_unknown"]), (0, [c["id"]]))

    def test_a_local_preflight_refusal_is_not_a_submission_live_or_recovered(self):
        import subprocess
        c = self.cases[0]
        ident = {"engines": {c["engine"]: {"binary": "x", "version": "v"}}, "pdks": {c["pdk"]: {"root": "/x", "version": "v"}}}
        err = "error: pdk_version_unmet: PDK root is not the pinned revision\n"
        done = subprocess.CompletedProcess([], 1, "", err)
        with unittest.mock.patch.object(rd.subprocess, "run", return_value=done):
            r = rd.submit_case(c, self.run, ident, "local")
        self.assertEqual(r["submission"], "refused")
        cases, f = self._through_record([r])
        self.assertTrue(cases[0]["outcome"].startswith("NOT RUN"))
        self.assertIn("pdk_version_unmet", cases[0]["outcome"])
        self.assertEqual((f["ran"], f["submitted"]), (0, 0))
        # interrupted driver: the same saved stderr recovers the same refusal; a timeout (no saved stderr report) stays unknown
        with unittest.mock.patch.object(rd, "case_backend", return_value="local"):
            got = rd.recover_receipts({"v": 1}, [c], self.run, {})
        self.assertEqual(got[0]["submission"], "refused")
        self.assertIn("pdk_version_unmet", got[0]["submission_note"])
        # a non-zero exit with output on stdout, or an uncoded error, is not an explicit refusal
        self.assertIsNone(rd.local_refusal(err, "{}", 1))
        self.assertIsNone(rd.local_refusal("error: boom\n", "", 1))

    def test_a_local_launch_failure_is_never_counted_as_a_submission_live_or_recovered(self):
        import subprocess
        c = self.cases[0]
        ident = {"engines": {c["engine"]: {"binary": "x", "version": "v"}}, "pdks": {c["pdk"]: {"root": "/x", "version": "v"}}}
        for err, state in (("error: $KLT_NGSPICE_BINARY does not name a runnable ngspice binary\n", "refused"),
                           ("error: boom\n", "unknown")):
            with self.subTest(state=state):
                run = self.run / state
                run.mkdir()
                done = subprocess.CompletedProcess([], 2, "", err)
                with unittest.mock.patch.object(rd.subprocess, "run", return_value=done):
                    r = rd.submit_case(c, run, ident, "local")
                self.assertEqual(r["submission"], state)
                self.assertIn(err.strip().split(": ", 1)[1][:20], r["submission_note"])
                _, f = self._through_record([r])
                self.assertEqual(f["submitted"], 0)
                with unittest.mock.patch.object(rd, "case_backend", return_value="local"):
                    got = rd.recover_receipts({"v": 1}, [c], run, {})
                self.assertEqual(got[0]["submission"], state)  # the recovered receipt agrees with the live one
                self.assertIn(err.strip().split(": ", 1)[1][:20], got[0]["submission_note"])
        ok = subprocess.CompletedProcess([], 0, json.dumps({"status": "ok", "corners": [{}]}), "")
        with unittest.mock.patch.object(rd.subprocess, "run", return_value=ok):
            r = rd.submit_case(c, self.run / "ok", ident, "local") if (self.run / "ok").mkdir() is None else None
        self.assertEqual(r["submission"], "accepted")

    def test_live_and_recovered_local_receipts_agree_on_the_same_report_files(self):
        import subprocess
        c = self.cases[0]
        ident = {"engines": {c["engine"]: {"binary": "x", "version": "v"}}, "pdks": {c["pdk"]: {"root": "/x", "version": "v"}}}
        corner = {"engine_exit_code": 0, "runtime_s": 1.5}
        for name, stdout, state, status in (("truncated", '{"status":', "unknown", "NO-JSON"),
                                            ("no-status", json.dumps({"corners": [corner]}), "accepted", "?"),
                                            ("no-status-no-corner", json.dumps({"corners": []}), "unknown", "?")):
            with self.subTest(name):
                run = self.run / name
                run.mkdir()
                with unittest.mock.patch.object(rd.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, stdout, "")):
                    live = rd.submit_case(c, run, ident, "local")
                with unittest.mock.patch.object(rd, "case_backend", return_value="local"):
                    rec = rd.recover_receipts({"v": 1}, [c], run, {})[0]
                self.assertEqual((live["submission"], live["status"]), (state, status))
                self.assertEqual((rec["submission"], rec["status"]), (state, status))
                _, f = self._through_record([live])
                self.assertEqual(f["submitted"], 1 if state == "accepted" else 0)

    def test_a_fleet_report_alone_proves_submission_only_when_it_is_readable(self):
        import subprocess
        out = self.run / "batch-set"
        members = []
        for c in self.cases:
            d = out / c["id"]
            d.mkdir(parents=True)
            (d / "report.json").write_text('{"status":')
            members.append({"request": str(self.run / c["id"] / f"{c['id']}.request.json"), "report": str(d / "report.json"),
                            "status": "error", "error": {"message": "boom"}})
        res = self.go(completed=subprocess.CompletedProcess([], 1, json.dumps({"requests": members}), ""))
        self.assertEqual({r["submission"] for r in res}, {"unknown"})
        import shutil
        for c in self.cases:
            shutil.rmtree(self.run / c["id"])
        members[0]["job_id"] = "klt-sim-abc"  # an assigned job id stays independent evidence
        res = self.go(completed=subprocess.CompletedProcess([], 1, json.dumps({"requests": members}), ""))
        self.assertEqual(res[0]["submission"], "accepted")

    def test_the_latest_committed_record_renders_byte_for_byte_from_its_twin(self):
        twin = sorted((Path(rd.__file__).parent / "records").glob("*-release-delay-diagnosis.json"))[-1]
        self.assertEqual(rd.render_md(json.loads(twin.read_text())), twin.with_suffix(".md").read_text())

    def test_nr_reason_does_not_repeat_ids_when_one_reason_covers_all(self):
        cases = [{"id": "a", "outcome": "NOT RUN (x)"}, {"id": "b", "outcome": "NOT RUN (y)"}]
        self.assertEqual(rd.nr_reason(cases, ["a", "b"]), "the fleet cannot supply their PDK pin and/or engine")

    def test_a_timeout_with_no_manifest_is_all_unknown(self):
        import subprocess
        res = self.go(side_effect=subprocess.TimeoutExpired("klt", 1))
        self.assertEqual([r["status"] for r in res], ["CLIENT-TIMEOUT"] * 3)

    def test_a_null_member_report_and_a_non_object_aggregate_do_not_crash(self):
        import subprocess
        out = self.run / "batch-set"
        members = []
        for i, c in enumerate(self.cases):
            d = out / c["id"]
            d.mkdir(parents=True)
            (d / "report.json").write_text("null" if i == 0 else json.dumps({"status": "pass"}))
            members.append({"request": str(self.run / c["id"] / f"{c['id']}.request.json"), "exit_code": 0, "report": str(d / "report.json")})
        res = self.go(completed=subprocess.CompletedProcess([], 0, json.dumps({"requests": members}), ""))
        self.assertEqual([r["status"] for r in res], ["NO-JSON", "pass", "pass"])


class WaveformTest(unittest.TestCase):
    def wave(self, ts, f):
        return {"time": list(ts), "v(a)": [f(t) for t in ts], "v(b)": [0.0 for _ in ts]}

    def test_identity_needs_the_same_grid_the_same_nodes_and_the_same_values(self):
        a = self.wave([0.0, 1e-6, 2e-6], lambda t: t)
        self.assertTrue(rd.waveform_identity(a, self.wave([0.0, 1e-6, 2e-6], lambda t: t))["identical"])
        b = self.wave([0.0, 1e-6, 2e-6], lambda t: t + 1e-12)
        wi = rd.waveform_identity(a, b)
        self.assertFalse(wi["identical"])
        self.assertEqual((wi["differing_sample_values"], wi["n_nodes"]), (3, 2))
        g = rd.waveform_identity(a, self.wave([0.0, 1.5e-6, 3e-6], lambda t: t))
        self.assertFalse(g["time_grid_identical"])
        self.assertEqual((g["time_grid_first_differs_at_index"], g["time_grid_first_differs_at_s"]), (1, 1e-6))

    def test_first_divergence_interpolates_the_coarser_run(self):
        fine = self.wave([0.0, 1e-6, 2e-6, 3e-6, 4e-6], lambda t: 1.0 if t >= 2e-6 else 0.0)
        coarse = self.wave([0.0, 4e-6], lambda t: 0.0)
        fd = rd.first_divergence(fine, coarse, "ng46", "ng47", thr=0.5)
        self.assertEqual((fd["first"]["node"], fd["first"]["t_s"], fd["first"]["ng46"], fd["first"]["ng47"]), ("v(a)", 2e-6, 1.0, 0.0))
        self.assertIsNone(rd.first_divergence(coarse, coarse, "ng46", "ng47")["first"])


    def test_first_divergence_sees_an_excursion_sampled_only_by_the_other_trace(self):
        ts = [i * 1e-6 for i in range(21)]
        a = self.wave(ts, lambda t: 0.002 if abs(t - 10e-6) < 1e-9 else 0.0)
        tb = sorted(ts + [10.5e-6])
        b = self.wave(tb, lambda t: 0.0)
        for x, y in ((a, b), (b, a)):
            fd = rd.first_divergence(x, y, "ng46", "ng47")
            self.assertIsNotNone(fd["first"])
            self.assertAlmostEqual(fd["first"]["t_s"], 10e-6, places=12)

    def test_a_rejected_unit_does_not_enter_the_executed_pdk_aggregates(self):
        ok = {"id": "a", "report_loaded": True, "corner_read": True, "worker_observed": {"pdk_stamp_text": "open_pdks new", "pdk_stamp_scope": "executed"}, "diagnostics": []}
        rej = {"id": "b", "report_loaded": True, "corner_read": False, "worker_observed": {"pdk_stamp_text": "open_pdks old", "pdk_stamp_scope": "executed"},
               "diagnostics": [{"code": "pdk_stamp_mismatch"}]}
        f = rd.run_facts([ok, rej])
        self.assertEqual(f["worker_stamps"], ["open_pdks new"])
        self.assertEqual(f["refused_units"], [{"id": "b", "stamp": "open_pdks old", "codes": ["pdk_stamp_mismatch"]}])

    def test_a_fleet_case_never_takes_the_submitters_build_digest(self):
        src = Path(rd.__file__).read_text()
        self.assertIn('wsim.get("binary_sha256")', src)

    def test_a_truncated_waveform_is_never_identical_in_either_order(self):
        short = self.wave([0.0, 1e-6], lambda t: t)
        full = self.wave([0.0, 1e-6, 2e-6], lambda t: t)
        for a, b in ((short, full), (full, short)):
            wi = rd.waveform_identity(a, b)
            self.assertFalse(wi["identical"] or wi["time_grid_identical"])
            self.assertEqual((wi["time_grid_first_differs_at_index"], wi["time_grid_first_differs_at_s"]), (2, 2e-6))

    def test_current_channels_are_not_reported_as_voltage_divergence(self):
        a = self.wave([0.0, 1e-6, 2e-6], lambda t: t)
        b = self.wave([0.0, 1e-6, 2e-6], lambda t: t)
        a["i(bvdd)"], b["i(bvdd)"] = [0.0, 0.0, 0.0], [0.0, 0.002, 0.002]
        self.assertIsNone(rd.first_divergence(a, b, "ng46", "ng47")["first"])
        b["v(a)"] = [0.0, 1.0, 1.0]
        self.assertEqual(rd.first_divergence(a, b, "ng46", "ng47")["first"]["node"], "v(a)")


class RenderTest(unittest.TestCase):
    def record(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        d = rd.block(man)
        delays = {c["id"]: (PRED if c["engine"] == "ng46" else SUCC) for c in rd.build_matrix(man)}
        delays["solver__new__ng47__reltol2e-4"] = 3.9e-3
        cases = cases_from(man, delays, {"solver__new__ng47__reltol2e-4": True})
        nr = next(c for c in cases if c["id"] == "solver__new__ng46__reltol2e-4")
        nr["check"].update(release_delay_s=None)
        nr["check"]["resetn"].update(t_release_s=None, n_release=0)
        nr["outcome"] = "FAIL (no_release)"
        un = next(c for c in cases if c["id"] == "solver__new__ng46__reltol1e-4")
        un["check"], un["outcome"] = None, "ERROR (no gradeable waveform: waveform_too_large; .meas cards above are all it returned)"
        pred, succ = {"release_delay_s": PRED, "t_release_s": PRED + 34e-6, "physical_ok": False, "isup_end_a": 3.6e-3, "ngspice": "ngspice-46"}, \
            {"release_delay_s": SUCC, "t_release_s": SUCC + 82e-6, "physical_ok": False, "isup_end_a": 2.8e-5, "ngspice": "ngspice-47"}
        cmp = rd.compare(man, cases, pred, succ)
        verdict, basis = rd.attribute(man, cmp)
        bv, bl = rd.branch_statement(man, cmp)
        engines = {k: {"version": k[2:], "binary_sha256": "ab" * 32, "observed_in": [c["id"] for c in cases if c["engine"] == k]} for k in d["engines"]}
        for c in cases:
            c["engine_observed"], c["pdk_observed"] = {"version": c["engine"][2:], "binary_sha256": "ab" * 32}, {"version": "open_pdks " + d["pdks"][c["pdk"]]["open_pdks_commit"], "models_lib_sha256": "cd" * 32, "netlist_sha256": "ef" * 32}
        for v in engines.values():
            v["observed_in"] = [c["id"] for c in cases if c["engine"] == v["version"].replace("ngspice-", "")] or v["observed_in"]
        return {"record_id": "r", "cites": {"predecessor": "p", "successor": "s"}, "claim": d["claim"], "frozen": {"deck": d["frozen_deck"],
                "request": d["frozen_request"], "deck_git_blob": d["frozen_deck_git_blob"], "blob_verified": True, "deck_sha256": "00" * 32},
                "point": d["point"], "pdks_declared": d["pdks"], "pdk": {"installed_commit": "f6eeac7", "matches_pin": True},
                "tools": {"engines": engines, "klt_client": "klt x"}, "git": {"sha": "abc", "branch": "b", "dirty": False}, "run_id": "run",
                "run_meta": {"jobs": 1}, "records": {"predecessor": pred, "successor": succ}, "cases": cases, "variants": d["solver_variants"],
                "comparison": cmp, "attribution": {"verdict": verdict, "basis": basis}, "attribution_rules": d["attribution_rules"],
                "branch": {"verdict": bv, "basis": bl}, "record_context": rd.context_points(man), "absent_coverage": d["absent_coverage"],
                "disclosure": d["disclosure"], "links": {"json": "j", "record": "m"}, "timestamp": "t", "author": "a", "supersedes": None}

    def test_a_repeat_or_solver_pair_across_builds_is_disclosed_not_presented_as_controlled(self):
        rec = self.record()
        same = rd.render_md(rec)
        self.assertNotIn("CROSS-BUILD", same)  # one executable per engine: a controlled repeat and solver sweep
        for v in rec["comparison"]["repeat"].values():
            self.assertTrue(v["same_build"])
        by = {c["id"]: c for c in rec["cases"]}
        by["repeat__new__ng47__base"]["engine_observed"]["binary_sha256"] = "12" * 32
        by["solver__new__ng47__trtol7"]["engine_observed"]["binary_sha256"] = "34" * 32
        rec["comparison"] = rd.compare(rd.sim_common.load_manifest(rd.MANIFEST), rec["cases"], rec["records"]["predecessor"], rec["records"]["successor"])
        cmp = rec["comparison"]
        self.assertIs(cmp["repeat"]["new__ng47"]["same_build"], False)
        self.assertIs(cmp["solver"]["ng47"]["same_build"], False)
        self.assertTrue(cmp["solver"]["ng46"]["same_build"])
        self.assertIsNotNone(cmp["repeat"]["new__ng47"]["release_delay_s"])  # the raw measurement is kept
        md = rd.render_md(rec)
        self.assertIn("CROSS-BUILD", md)
        self.assertEqual(md.count("CROSS-BUILD: the two runs"), 1)
        self.assertIn("CROSS-BUILD solver comparison", md)

    def _recompute(self, rec):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        rec["comparison"] = rd.compare(man, rec["cases"], rec["records"]["predecessor"], rec["records"]["successor"])
        bv, bl = rd.branch_statement(man, rec["comparison"])
        rec["branch"] = {"verdict": bv, "basis": bl}
        return rd.render_md(rec)

    def test_a_missing_comparison_or_missing_hash_is_not_called_a_build_change(self):
        rec = self.record()
        # no ng46 executed at all: no hash recorded for any ng46 case
        for c in rec["cases"]:
            if c["engine"] == "ng46":
                c["engine_observed"] = {}
                c["outcome"] = "NOT RUN"
                c["check"] = None
        md = self._recompute(rec)
        self.assertIsNone(rec["comparison"]["solver"]["ng46"]["same_build"])
        self.assertNotIn("CROSS-BUILD", md)
        self.assertIn("comparison is unavailable", md)
        # one missing hash with no recorded change: unknown identity, still not CROSS-BUILD
        rec = self.record()
        by = {c["id"]: c for c in rec["cases"]}
        by["repeat__new__ng47__base"]["engine_observed"] = {}
        by["solver__new__ng47__trtol7"]["engine_observed"] = {}
        md = self._recompute(rec)
        self.assertNotIn("CROSS-BUILD", md)
        self.assertIn("identity unrecorded", md)

    def test_graded_runs_stay_visible_when_every_hash_is_missing(self):
        rec = self.record()
        for c in rec["cases"]:
            if c["engine"] == "ng47":
                c["engine_observed"] = {"version": "47"}  # banner only: no binary hash
            else:
                c["engine_observed"], c["outcome"], c["check"] = {}, "NOT RUN", None
        md = self._recompute(rec)
        s47 = rec["comparison"]["solver"]["ng47"]
        self.assertGreater(s47["n_graded"], 0)
        self.assertGreater(s47["delay_n"], 0)
        self.assertNotIn("ngspice 47: no graded run under this engine", md)
        self.assertIn("ngspice 47: solver comparison build identity unrecorded", md)
        self.assertIn("build identity unrecorded for at least one row that supplied these delays", md)
        self.assertIn("ngspice 46: no graded run under this engine", md)  # zero executions stay unavailable
        eng = rd.engine_summary(rd.sim_common.load_manifest(rd.MANIFEST), rec["cases"], {})
        self.assertEqual(eng["ng47"]["distinct_builds_observed"], 0)

    def test_a_queued_or_timed_out_placeholder_corner_is_not_an_executed_simulation(self):
        placeholder = {"status": "error", "runtime_s": 0, "diagnostics": [{"severity": "error", "code": "batch_poll_timeout", "message": "last state queued"}]}
        self.assertFalse(rd.corner_executed({"corners": [placeholder]}))
        self.assertFalse(rd.corner_executed({"corners": [{**placeholder, "diagnostics": [{"code": "batch_job_interrupted"}]}]}))
        self.assertFalse(rd.corner_executed({"corners": []}))
        self.assertFalse(rd.corner_executed({}))
        failed = {"status": "error", "diagnostics": [{"severity": "error", "code": "simulator_failed"}]}
        self.assertTrue(rd.corner_executed({"corners": [failed]}))  # an actual simulator failure still establishes execution
        self.assertTrue(rd.corner_executed({"corners": [{"status": "pass", "diagnostics": []}]}))
        rec = self.record()
        cases = [c for c in rec["cases"] if c["id"] == "reproduce__new__ng47__base"]
        for c in cases:
            c["report_loaded"], c["corner_read"], c["klt_status"] = True, rd.corner_executed({"corners": [placeholder]}), "ok"
            c["fleet"] = {"job_id": "job-queued"}
        f = rd.run_facts(cases)
        self.assertEqual(f["executed"], [])
        self.assertEqual(f["no_corner"], ["reproduce__new__ng47__base"])
        self.assertEqual(f["jobs"], ["job-queued"])  # the submission and job id are preserved

    def test_a_completed_repeat_with_zero_releases_is_not_reported_as_never_run(self):
        rec = self.record()
        by = {c["id"]: c for c in rec["cases"]}
        for cid in ("repeat__new__ng47__base", "reproduce__new__ng47__base"):
            c = by[cid]
            c["engine_observed"] = {"version": "47"}  # no binary hash
            c["_wave"] = {"time": [0.0, 1.0], "n": [0.0, 1.0]}
            c["check"] = {**c["check"], "release_delay_s": None, "resetn": {"t_release_s": None, "n_release": 0, "n_reassert": 0}}
        md = self._recompute(rec)
        v = rec["comparison"]["repeat"]["new__ng47"]
        self.assertIsNone(v["release_delay_s"])  # zero releases: no delay
        self.assertEqual(v["n_waveforms"], 2)  # both members still graded
        line = next(l for l in md.splitlines() if l.startswith("- new / ng47") and "second run" in l)
        self.assertNotIn("no graded pair ran", line)
        self.assertIn("build identity unrecorded", line)

    def test_a_pin_pair_with_one_missing_hash_reports_an_unknown_executable(self):
        rec = self.record()
        by = {c["id"]: c for c in rec["cases"]}
        by["reproduce__old__ng47__base"]["engine_observed"]["binary_sha256"] = "12" * 32
        by["reproduce__new__ng47__base"]["engine_observed"] = {}
        rec["comparison"] = rd.compare(rd.sim_common.load_manifest(rd.MANIFEST), rec["cases"], rec["records"]["predecessor"], rec["records"]["successor"])
        verdict, basis = rd.attribute(rd.sim_common.load_manifest(rd.MANIFEST), rec["comparison"])
        self.assertEqual(verdict, "unresolved")
        self.assertIn("identity is unrecorded", basis)
        self.assertNotIn("ran different ngspice executables", basis)
        by["reproduce__new__ng47__base"]["engine_observed"] = {"binary_sha256": "34" * 32}
        rec["comparison"] = rd.compare(rd.sim_common.load_manifest(rd.MANIFEST), rec["cases"], rec["records"]["predecessor"], rec["records"]["successor"])
        self.assertIn("ran different ngspice executables", rd.attribute(rd.sim_common.load_manifest(rd.MANIFEST), rec["comparison"])[1])

    def test_the_delay_range_is_qualified_by_the_rows_that_supplied_it(self):
        rec = self.record()
        by = {c["id"]: c for c in rec["cases"]}
        # one variant on another build that supplies no delay (no release): the other delays share one executable
        victim = by["solver__new__ng47__trtol7"]
        victim["engine_observed"]["binary_sha256"] = "34" * 32
        victim["check"].update(release_delay_s=None)
        victim["check"]["resetn"].update(t_release_s=None, n_release=0)
        victim["outcome"] = "FAIL (no_release)"
        md = self._recompute(rec)
        s = rec["comparison"]["solver"]["ng47"]
        self.assertIs(s["same_build"], False)  # the sweep still shows the build change
        self.assertIn("CROSS-BUILD solver comparison", md)
        self.assertEqual(len(s["delay_engine_build_sha256"]), 1)
        self.assertNotIn("the spread mixes the solver setting with the build", md)
        # a delay-supplying row on a second build does mix them
        by["solver__new__ng47__reltol1e-4"]["engine_observed"]["binary_sha256"] = "56" * 32
        md = self._recompute(rec)
        self.assertIn("the spread mixes the solver setting with the build", md)

    def test_an_unreadable_waveform_loses_only_its_own_case(self):
        import tempfile
        from unittest import mock
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            wf = tmp / "wave.csv"
            wf.write_text("garbage\n")
            report = {"status": "pass", "environment": {}, "corners": [{"status": "pass", "artifacts": {"waveform": str(wf)}, "measurements": []}]}
            case = {"id": "repeat__new__ng47__base"}
            with unittest.mock.patch.object(rd.sim_common, "load_request_report", return_value=(report, None)), \
                    mock.patch.object(rd.rc, "load_wave", side_effect=ValueError("malformed waveform row 3022: expected 17 values, got 16")):
                rec = rd.load_case(case, tmp, man, tmp, False)
        self.assertIsNone(rec["check"])
        self.assertIn("waveform unreadable", rec["outcome"])
        self.assertTrue(rec["report_loaded"])
        self.assertIn("waveform_unreadable", [g["code"] for g in rec["diagnostics"]])

    def test_mixed_backends_render_from_the_recorded_cases_and_name_a_case_without_an_engine_hash(self):
        rec = self.record()
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        for i, c in enumerate(rec["cases"]):
            fleet = "__new__ng47__" in c["id"]
            c["pdk_observed"]["backend"] = "batch" if fleet else "local"
            c["fleet"] = {"job_id": f"job-{i}"} if fleet else None
            c["worker_observed"] = {"pdk_stamp_text": "open_pdks w", "pdk_commit": rd.block(man)["pdks"]["new"]["open_pdks_commit"], "engine_version": "47"} if fleet else None
        gone = next(c for c in rec["cases"] if c["id"] == "reproduce__new__ng47__base")
        gone["engine_observed"]["binary_sha256"] = None
        rec["tools"]["engines"] = rd.engine_summary(man, rec["cases"], {})
        md = rd.render_md(rec)
        self.assertNotIn("no fleet worker ran any case", md)
        self.assertIn("8 fleet job id(s) recorded for the 8 fleet case(s)", md)
        self.assertIn("10 case(s) ran on backend `local`", md)
        self.assertIn("binary hash NOT observed in reproduce__new__ng47__base", md)
        self.assertEqual(rd.render_md(json.loads(json.dumps(rec, sort_keys=True, default=float))), md)

    def test_derived_provenance_counts_what_ran_and_scopes_the_model_hash(self):
        rec = self.record()
        rec["derived_provenance"] = True
        rec["links"]["netlist_snapshots"] = "sim/supply-ramp-top/netlist-snapshots/prior/"
        for i, c in enumerate(rec["cases"]):
            fleet = "__new__ng47__" in c["id"]
            c["pdk_observed"]["backend"] = "batch" if fleet else None
            c["fleet"] = {"job_id": f"job-{i}"} if fleet else None
            c["worker_observed"] = {"pdk_commit": rd.block(rd.sim_common.load_manifest(rd.MANIFEST))["pdks"]["new"]["open_pdks_commit"], "engine_version": "47", "pdk_stamp_text": "open_pdks w", "models_lib_sha256": "ab" * 32, "models_lib_comparison": "match"} if fleet else None
            c["submitted_models_pdk_version"] = None
            if not fleet:
                c["outcome"], c["check"], c["klt_status"] = "NOT RUN (fleet-only)", None, None
        rec["claim"] = rd.fill_claim("x ({run_backends}) y {rerun_scope}", rec["cases"])
        rec["cases"][0]["identity_problems"] = ["x"]
        md = rd.render_md(rec)
        self.assertIn("8 of 18 declared case(s) were submitted (8 on backend `batch`); 10 declared case(s) were NOT RUN", md)
        self.assertIn("Of the 8 submitted request(s), 0 pin `models.pdk_version` and 0 PDK root(s) were resolved at submit", md)
        self.assertNotIn("pinned in every request", md)
        self.assertNotIn("no fleet worker ran any case", md)
        self.assertIn("client ", md)
        self.assertIn("/ worker `", md)
        self.assertIn("were NOT RUN in this record", md)
        self.assertEqual(rd.render_md(json.loads(json.dumps(rec, sort_keys=True, default=float))), md)

    def test_renders_identically_from_its_sorted_json_twin(self):
        rec = self.record()
        twin = json.loads(json.dumps(rec, sort_keys=True, default=float))
        self.assertEqual(rd.render_md(twin), rd.render_md(rec))

    def test_the_solver_table_prints_an_unknown_release_as_unconfirmed_not_as_no_release(self):
        base_id = "reproduce__new__ng47__base"
        rec = self.record()
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        rows = {}
        for label, kind in (("truncated", "unknown"), ("covered", "none")):
            r = json.loads(json.dumps(rec, default=float))
            t = next(c for c in r["cases"] if c["id"] == base_id)
            t["check"]["release_delay_s"] = None
            t["check"]["resetn"].update(t_release_s=None, n_release=0)
            t["release_window_unknown"] = "trace ends at 1 ms, short of the requested 15 ms" if kind == "unknown" else None
            r["comparison"] = rd.compare(man, r["cases"], r["records"]["predecessor"], r["records"]["successor"])
            rows[label] = (r["comparison"]["solver"]["ng47"]["variants"]["base"], rd.render_md(r))
        self.assertIsNone(rows["truncated"][0]["released"])
        self.assertIs(rows["covered"][0]["released"], False)
        line = lambda md: next(l for l in md.splitlines() if l.startswith("| base |")).split("|")
        trunc, cov = line(rows["truncated"][1]), line(rows["covered"][1])
        self.assertNotIn("(no release)", trunc[4] + trunc[5])
        self.assertIn("(release unconfirmed)", trunc[5])
        self.assertIn("(no release)", cov[5])

    def test_equal_delays_render_as_a_unit_multiplier_and_a_zero_percent_difference(self):
        md = rd.render_md(self.record())
        self.assertIn("x1.000000000 on release_delay_s (0% relative difference)", md)
        self.assertNotIn(": x0 ", md)
        self.assertNotIn("contribute nothing", md)

    def test_a_truncated_waveform_pair_renders_through_the_divergence_section_in_both_orders(self):
        wa = {"time": [0.0, 1e-6], "v(a)": [0.0, 0.0]}
        wb = {"time": [0.0, 1e-6, 2e-6], "v(a)": [0.0, 0.0, 0.0]}
        for x, y in ((wa, wb), (wb, wa)):
            rec = self.record()
            rec["comparison"]["engine_divergence"] = {
                "cases": ["a", "b"], "labels": list(rd.DIVERGENCE_ENGINES), "pdk": "new", "time_grid": rd.waveform_identity(x, y),
                "first_node_divergence": rd.first_divergence(x, y, *rd.DIVERGENCE_ENGINES), "end_state": {}}
            self.assertIn("time grids first differ at sample index 2", rd.render_md(rec))

    def test_renders_the_matrix_the_verdict_and_the_canonical_trailer(self):
        md = rd.render_md(self.record())
        self.assertIn("### **runner_toolchain**", md)
        self.assertIn("1.2555244728176536", md)
        self.assertIn("**1 physical-branch run(s)**", md)
        self.assertIn("| reltol2e-4 | - (no release) | NONPHYSICAL (no release) | 3.90000 | ok | - |", md)
        self.assertIn("| reltol1e-4 | no waveform | - | 4.69768 | NONPHYSICAL | - |", md)
        self.assertIn("no graded waveform pair to compare", md)
        for cid in ("reproduce__old__ng46__base", "solver__new__ng47__reltol2e-4-tmax1u", "repeat__new__ng47__base"):
            self.assertIn(f"| {cid} |", md)
        self.assertIn("Written by `sim/supply-ramp-top/run_release_delay_diagnosis.py`. " + rd.sim_common.RECORD_APPEND_ONLY, md)
        self.assertEqual(md.count("Timestamp / author"), 1)


class CorrectBindingTest(unittest.TestCase):
    """`correct` accepts a restored report only as the artifact the source record archived for that case (issue #710 review)."""

    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.reports = {cid: json.dumps({"id": cid, "status": "pass"}).encode() for cid in ("case__a", "case__b")}
        self.arts = self.tmp / "arts"
        self.arts.mkdir()
        self.entries = {f"{k}.klt-report.json": {"name": f"stage/{k}.klt-report.json", "sha256": hashlib.sha256(v).hexdigest()}
                        for k, v in self.reports.items()}

    def put(self, cid, content):
        (self.arts / f"{cid}.klt-report.json").write_bytes(content)

    def test_the_report_matching_its_manifest_entry_is_accepted(self):
        self.put("case__a", self.reports["case__a"])
        self.assertEqual(rd.restored_report({"id": "case__a"}, self.arts, self.entries)["id"], "case__a")

    def test_a_swapped_report_is_refused(self):
        self.put("case__a", self.reports["case__b"])
        with self.assertRaises(SystemExit) as cm:
            rd.restored_report({"id": "case__a"}, self.arts, self.entries)
        self.assertIn("not the report the source record archived", str(cm.exception))

    def test_a_case_without_a_manifest_entry_is_refused(self):
        self.put("case__a", self.reports["case__a"])
        with self.assertRaises(SystemExit):
            rd.restored_report({"id": "case__a"}, self.arts, {})

    def test_a_job_id_that_differs_from_the_recorded_one_is_refused(self):
        self.put("case__a", self.reports["case__a"])
        real = rd.sim_common.fleet_job_fields
        rd.sim_common.fleet_job_fields = lambda rep: {"job_id": "klt-sim-other"}
        self.addCleanup(setattr, rd.sim_common, "fleet_job_fields", real)
        with self.assertRaises(SystemExit) as cm:
            rd.restored_report({"id": "case__a", "fleet": {"job_id": "klt-sim-recorded"}}, self.arts, self.entries)
        self.assertIn("different fleet job id", str(cm.exception))

    def test_swapped_reports_make_the_command_exit_before_writing_a_successor(self):
        src = json.loads((rd.HERE / "records" / "20261220-155641-7ae96ecc-release-delay-diagnosis.json").read_text())
        src["cases"] = [{"id": "case__a", "outcome": "pass"}, {"id": "case__b", "outcome": "pass"}]
        src["links"]["artifact_manifest"] = str(self.tmp / "m.json")
        (self.tmp / "records").mkdir()
        (self.tmp / "records" / f"{rd.CORRECTABLE_SOURCE}.json").write_text(json.dumps(src))
        (self.tmp / "m.json").write_text(json.dumps({"entries": list(self.entries.values())}))
        self.put("case__a", self.reports["case__b"])
        self.put("case__b", self.reports["case__a"])
        saved = (rd.HERE, rd.evidence_store.preflight_or_exit, rd.cr.git_state)
        rd.HERE, rd.evidence_store.preflight_or_exit = self.tmp, lambda: None
        rd.cr.git_state = lambda: {"dirty": False, "sha": "abc", "branch": "b"}
        self.addCleanup(lambda: (setattr(rd, "HERE", saved[0]), setattr(rd.evidence_store, "preflight_or_exit", saved[1]),
                                 setattr(rd.cr, "git_state", saved[2])))
        args = type("A", (), {"from_record": rd.CORRECTABLE_SOURCE, "artifacts": str(self.arts), "supersedes": None, "author": "t"})()
        with self.assertRaises(SystemExit):
            rd.cmd_correct(args)
        self.assertEqual(sorted(p.name for p in (self.tmp / "records").iterdir()), [f"{rd.CORRECTABLE_SOURCE}.json"])


    def test_a_local_or_other_source_record_is_refused_before_anything_is_written(self):
        (self.tmp / "records").mkdir()
        src = json.loads((rd.HERE / "records" / f"{rd.LOCAL_RECORD}.json").read_text())
        (self.tmp / "records" / f"{rd.LOCAL_RECORD}.json").write_text(json.dumps(src))
        saved = (rd.HERE, rd.evidence_store.preflight_or_exit)
        rd.HERE, rd.evidence_store.preflight_or_exit = self.tmp, lambda: None
        self.addCleanup(lambda: (setattr(rd, "HERE", saved[0]), setattr(rd.evidence_store, "preflight_or_exit", saved[1])))
        args = type("A", (), {"from_record": rd.LOCAL_RECORD, "artifacts": str(self.arts), "supersedes": None, "author": "t"})()
        with self.assertRaises(SystemExit) as cm:
            rd.cmd_correct(args)
        self.assertIn("written for that source only", str(cm.exception))
        self.assertEqual(sorted(p.name for p in (self.tmp / "records").iterdir()), [f"{rd.LOCAL_RECORD}.json"])


class PreLaunchRefusalAndGradingTest(RenderTest):
    PLACEHOLDER = {"status": "error", "runtime_s": 0.0, "engine_exit_code": None, "engine_killed_by_signal": None,
                   "diagnostics": [{"severity": "error", "code": "batch_launch_credentials", "message": "refused"}],
                   "artifacts": {"log": None, "raw": None, "waveform": None, "deck": None}}

    def test_klt_placeholder_corners_are_not_executions_whatever_their_code(self):
        self.assertFalse(rd.corner_executed({"corners": [self.PLACEHOLDER]}))  # launch refusal (_credential_corners)
        for code in ("batch_job_failed", "batch_job_timeout", "pdk_stamp_mismatch", "pdk_stamp_not_comparable", "some_future_code"):
            self.assertFalse(rd.corner_executed({"corners": [{**self.PLACEHOLDER, "diagnostics": [{"code": code}]}]}), code)
        real = {**self.PLACEHOLDER, "runtime_s": 12.5, "engine_exit_code": 1, "diagnostics": [{"code": "simulator_failed"}]}
        self.assertTrue(rd.corner_executed({"corners": [real]}))  # an actual simulator failure stays countable
        self.assertTrue(rd.corner_executed({"corners": [{**self.PLACEHOLDER, "engine_killed_by_signal": 9, "diagnostics": [{"code": "engine_killed"}]}]}))

    def test_an_executable_launch_failure_is_not_an_executed_simulation(self):
        # klt sim._run_corner on a missing executable: deck kept, elapsed stamped around the failed launch, no exit code, no signal
        launch = {"status": "error", "runtime_s": 0.001, "engine_exit_code": None, "engine_killed_by_signal": None,
                  "artifacts": {"deck": "/tmp/x/corner.cir"},
                  "diagnostics": [{"severity": "error", "code": "unknown", "message": "could not launch ngspice: [Errno 2] No such file or directory"}]}
        self.assertTrue(rd.launch_failed(launch))
        self.assertFalse(rd.corner_executed({"corners": [launch]}))
        started = {**launch, "engine_exit_code": 1, "diagnostics": [{"severity": "error", "code": "simulator_failed", "message": "ngspice exited 1"}]}
        self.assertFalse(rd.launch_failed(started))
        self.assertTrue(rd.corner_executed({"corners": [started]}))  # a simulator that starts and exits unsuccessfully stays countable

    def test_a_checker_error_response_is_executed_but_not_a_usable_grade(self):
        err = {"verdict": "ERROR", "fail_codes": [], "detail": "waveform lacks ['v(resetn)']"}
        self.assertFalse(rd.usable_grade({"check": err}))
        self.assertFalse(rd.usable_grade({"check": None}))
        self.assertTrue(rd.usable_grade({"check": {"verdict": "FAIL", "resetn": {}}}))  # a valid failing grade still counts
        rec = self.record()
        for c in rec["cases"]:
            if c.get("check") and c["id"].startswith(("reproduce__new__", "reproduce__old__")):
                c["report_loaded"], c["corner_read"], c["klt_status"] = True, True, "pass"
                c["fleet"] = {"job_id": "job-" + c["id"]}
        ex = [c for c in rec["cases"] if c["id"] in rd.run_facts(rec["cases"])["executed"]]
        victim = next(c for c in ex if c.get("check"))
        before = sum(1 for c in ex if rd.usable_grade(c))
        victim["check"] = err
        claim = rd.fill_claim(rd.block(rd.sim_common.load_manifest(rd.MANIFEST))["claim"], rec["cases"])
        self.assertIn(f"{before - 1} of the {len(ex)} executed cell(s) have a usable waveform grade", claim)
        self.assertIn(victim["id"], claim)

    def test_the_claim_counts_graded_cells_apart_from_executed_ones(self):
        rec = self.record()
        for c in rec["cases"]:
            if c.get("check") and c["id"].startswith(("reproduce__new__", "reproduce__old__")):
                c["report_loaded"], c["corner_read"], c["klt_status"] = True, True, "pass"
                c["fleet"] = {"job_id": "job-" + c["id"]}
        ex = [c for c in rec["cases"] if c["id"] in rd.run_facts(rec["cases"])["executed"]]
        self.assertTrue(ex)
        victim = next(c for c in ex if c.get("check"))
        before = sum(1 for c in ex if c.get("check"))
        victim["check"] = None  # executed, but no usable waveform grade
        claim = rd.fill_claim(rd.block(rd.sim_common.load_manifest(rd.MANIFEST))["claim"], rec["cases"])
        self.assertNotIn("{graded_scope}", claim)
        self.assertNotIn("Every executed cell is graded", claim)
        self.assertIn(f"{before - 1} of the {len(ex)} executed cell(s) have a usable waveform grade", claim)
        self.assertIn(victim["id"], claim)

    def test_a_carried_repeat_comparison_keeps_its_waveform_count(self):
        cmp = {"pdk_effect": {}, "repeat": {"new__ng47": {"identity_problems": []}, "old__ng47": {"identity_problems": ["x"]},
                                           "new__ng46": {"identity_problems": []}}}
        old = {"pdk_effect": {}, "repeat": {"new__ng47": {"waveform": {"identical": True, "n_samples": [3, 3]}, "n_waveforms": 2},
                                           "old__ng47": {"waveform": {"identical": True}, "n_waveforms": 2}}}
        rd.carry_waveform_comparisons(cmp, old)
        self.assertEqual(cmp["repeat"]["new__ng47"]["n_waveforms"], 2)
        self.assertEqual(cmp["repeat"]["old__ng47"]["n_waveforms"], 0)  # identity-unverified: no comparison carried, none claimed
        self.assertEqual(cmp["repeat"]["new__ng46"]["n_waveforms"], 0)  # nothing archived
        self.assertIsNone(cmp["repeat"]["new__ng46"]["waveform"])


class UnmeasuredCellWordingTest(RenderTest):
    def test_unrun_reproduction_cells_read_as_not_measured_and_the_claim_names_executed_combinations(self):
        rec = self.record()
        rec["derived_provenance"] = True
        rec["links"]["netlist_snapshots"] = "sim/supply-ramp-top/netlist-snapshots/prior/"
        for c in rec["cases"]:
            if c["id"] != "reproduce__new__ng47__base":
                c["outcome"], c["check"], c["klt_status"] = "NOT RUN (fleet-only)", None, None
        rec["comparison"] = rd.compare(rd.sim_common.load_manifest(rd.MANIFEST), rec["cases"], rec["records"]["predecessor"], rec["records"]["successor"])
        md = rd.render_md(rec)
        self.assertIn("| old | ng47 | - | - | - | not measured (NOT RUN) |", md)
        self.assertNotIn("| neither |", md)
        claim = rd.fill_claim(rd.block(rd.sim_common.load_manifest(rd.MANIFEST))["claim"], rec["cases"])
        self.assertIn("1 of the declared pin/engine combination(s) executed: new/ng47 (1 case(s))", claim)
        self.assertNotIn("{executed_combos}", claim)

    def test_a_submitted_case_with_no_report_is_attempted_not_executed_and_has_no_backend(self):
        # the eight fleet cells passed through the real loader with empty report directories (a batch timeout / missing member)
        import tempfile
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            cases = []
            for c in rd.build_matrix(man):
                if "__new__ng47__" in c["id"]:
                    (run_dir / c["id"]).mkdir()
                    cases.append(rd.load_case(c, run_dir, man, run_dir, False))
                else:
                    cases.append({**c, "outcome": "NOT RUN (fleet-only)", "check": None})
        self.assertTrue(all(c["outcome"].startswith("NOT SUBMITTED") for c in cases if "__new__ng47__" in c["id"]))
        f = rd.run_facts(cases)
        self.assertEqual((f["ran"], len(f["confirmed"]), len(f["unconfirmed"]), len(f["not_run"])), (8, 0, 8, 10))
        self.assertEqual(f["by_backend"], {})
        claim = rd.fill_claim(rd.block(man)["claim"], cases)
        self.assertIn("no pin/engine combination executed", claim)
        self.assertNotIn("new/ng47 (8 case(s))", claim)
        self.assertIn("8 with no report read", claim)
        rec = self.record()
        rec["derived_provenance"], rec["cases"] = True, cases
        self.assertIn("backend not established", rd.backend_summary(rec))
        self.assertNotIn("backend local", rd.backend_summary(rec))
        self.assertTrue(any("returned no report" in x for x in rd.absent_derived(rec)))

    def test_a_report_with_no_corner_is_returned_not_executed_not_measured(self):
        import tempfile
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            cases = []
            real = rd.sim_common.load_request_report
            rd.sim_common.load_request_report = lambda d, r, root: ({"status": "ok", "corners": []}, None)
            try:
                for c in rd.build_matrix(man):
                    if c["id"] == "reproduce__new__ng47__base":
                        cases.append(rd.load_case(c, run_dir, man, run_dir, False))
                    else:
                        cases.append({**c, "outcome": "NOT RUN (fleet-only)", "check": None, "report_loaded": False, "klt_status": None})
            finally:
                rd.sim_common.load_request_report = real
        f = rd.run_facts(cases)
        self.assertEqual((len(f["confirmed"]), len(f["executed"]), len(f["no_corner"])), (1, 0, 1))
        cmp = rd.compare(man, cases, self.record()["records"]["predecessor"], self.record()["records"]["successor"])
        self.assertFalse(cmp["reproduce"]["new__ng47"]["measured"])
        claim = rd.fill_claim(rd.block(man)["claim"], cases, cmp)
        disc = rd.fill_claim(rd.block(man)["disclosure"], cases, cmp)
        self.assertIn("no pin/engine combination executed", claim)
        self.assertIn("0 of 4 reproduction cell(s) gave a measured release delay", claim)
        self.assertIn("returned a report with no corner", claim)
        self.assertIn("0 of the 1 submitted case(s)", disc)
        rec = self.record()
        rec["derived_provenance"], rec["cases"], rec["comparison"] = True, cases, cmp
        txt = " ".join(rd.absent_derived(rec))
        self.assertIn("`reproduce__new__ng47__base` has no measured release delay", txt)
        self.assertNotIn("`reproduce__new__ng47__base` was measured", txt)

    def test_the_observed_backend_comes_from_cases_with_corner_evidence_in_json_and_markdown(self):
        rec = self.record()
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        cases = [c for c in rec["cases"] if c["id"] == "reproduce__new__ng47__base"]
        for c in cases:
            c["report_loaded"], c["corner_read"], c["klt_status"] = True, False, "ok"  # returned a report, no corner
            c["pdk_observed"] = {**c["pdk_observed"], "backend": "batch"}
            c["fleet"], c["worker_observed"] = {"job_id": "job-1"}, None
        self.assertEqual(rd.observed_backend(cases), "not established")
        rec["derived_provenance"], rec["cases"] = True, cases
        self.assertIn("backend not established", rd.backend_summary(rec))
        self.assertNotIn("1 case(s) ran on backend `batch`", rd.backend_summary(rec))
        self.assertNotIn("on backend `batch`", rd.backends_phrase(rd.run_facts(cases)))
        self.assertIn("returned a report with no corner", rd.backends_phrase(rd.run_facts(cases)))
        self.assertEqual(rd.run_facts(cases)["jobs"], ["job-1"])  # the job id stays as evidence that a report returned
        cases[0]["corner_read"] = True
        self.assertEqual(rd.observed_backend(cases), "batch")
        self.assertIn("1 case(s) ran on backend `batch`", rd.backend_summary(rec))

    def test_all_reports_absent_counts_zero_executions_in_the_claim_and_the_disclosure(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        cases = [{**c, "outcome": "NOT SUBMITTED", "check": None, "report_loaded": False, "klt_status": None} for c in rd.build_matrix(man) if "__new__ng47__" in c["id"]]
        disc = rd.fill_claim(rd.block(man)["disclosure"], cases)
        self.assertIn("0 of the 8 submitted case(s)", disc)
        self.assertIn("8 submitted without corner evidence", disc)

    def test_predecessor_and_successor_reproduction_are_stated_separately(self):
        rec = self.record()
        for c in rec["cases"]:
            if c["id"] != "reproduce__new__ng47__base":
                c["outcome"], c["check"], c["klt_status"], c["report_loaded"] = "NOT RUN (fleet-only)", None, None, False
        txt = " ".join(rd.absent_derived(rec))
        self.assertIn("`reproduce__old__ng46__base` has no measurement", txt)
        self.assertIn("`reproduce__new__ng47__base` was measured", txt)

    def test_a_worker_identity_mismatch_is_not_credited_to_the_requested_combination(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        rec = self.record()
        old_commit = rd.block(man)["pdks"]["old"]["open_pdks_commit"]
        for c in rec["cases"]:
            if c["pdk"] == "new" and c["engine"] == "ng47" and c.get("report_loaded"):
                c["worker_observed"] = {"pdk_commit": old_commit, "engine_version": "46", "version_banner": "ngspice-46 worker"}
                c["identity_problems"] = [f"pdk version: observed {old_commit!r}, submitted 'x'", "engine version: observed '46', submitted ngspice-47"]
        bad = [c["id"] for c in rec["cases"] if c.get("identity_problems") and c.get("report_loaded")]
        self.assertTrue(bad)
        claim = rd.fill_claim("{executed_combos}", rec["cases"])
        self.assertNotIn("new/ng47", claim)
        self.assertIn("(requested new)", claim)
        self.assertIn("ngspice-46 (requested ng47)", claim)
        eng = rd.engine_summary(man, rec["cases"], {})["ng47"]
        self.assertFalse(set(bad) & set(eng["observed_in"]))
        self.assertEqual(sorted(x["id"] for x in eng["observed_conflicts"]), sorted(bad))
        self.assertEqual({x["observed_engine_version"] for x in eng["observed_conflicts"]}, {"46"})
        f = rd.run_facts(rec["cases"])
        self.assertTrue(set(bad) <= set(f["executed"]) or not f["executed"])  # still counted in the batch total, never dropped

    def _restamp(self, rec, pdk, eng, only=lambda c: True):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        for c in rec["cases"]:
            if c.get("report_loaded") and only(c):
                c["pdk_observed"] = {**c["pdk_observed"], "version": f"open_pdks {rd.block(man)['pdks'][pdk]['open_pdks_commit']}"}
                c["engine_observed"] = {**c["engine_observed"], "version": eng}
                c["identity_problems"] = [f"pdk version: observed {pdk}, submitted {c['pdk']}"] if c["pdk"] != pdk else []
                if c["engine"][2:] != eng:
                    c["identity_problems"].append(f"engine version: observed {eng!r}, submitted {c['engine']}")
        return rec

    def test_coverage_counts_distinct_observed_pairs_not_requested_labels(self):
        rec = self._restamp(self.record(), "old", "47")  # every case observed on old/ng47, whatever it requested
        claim = rd.fill_claim("{executed_combos}", rec["cases"])
        self.assertIn("1 of the declared pin/engine combination(s) executed: old/ng47 (18 case(s))", claim)
        self.assertIn("did not run what they requested", claim)  # the request mismatch stays visible
        mixed = self._restamp(self.record(), "old", "46", only=lambda c: c["engine"] == "ng46")
        self.assertIn("3 of the declared pin/engine combination(s) executed: new/ng47 (", rd.fill_claim("{executed_combos}", mixed["cases"]))

    def test_a_case_with_no_observed_identity_credits_no_combination(self):
        rec = self.record()
        for c in rec["cases"]:
            c["pdk_observed"], c["identity_problems"] = {**c["pdk_observed"], "version": None}, ["pdk version: not observed"]
        claim = rd.fill_claim("{executed_combos}", rec["cases"])
        self.assertIn("no pin/engine combination executed", claim)
        self.assertIn("have no identifiable declared pin/engine pair", claim)

    def test_an_image_scope_worker_stamp_credits_no_pair_and_is_not_a_mismatch(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        rec = self.record()
        fleet = [c for c in rec["cases"] if c.get("report_loaded") and "__new__ng47__" in c["id"]]
        self.assertTrue(fleet)
        for c in fleet:
            c["worker_observed"] = {"pdk_commit": rd.block(man)["pdks"]["new"]["open_pdks_commit"], "engine_version": "47", "pdk_stamp_scope": "image"}
            c["identity_problems"] = ["worker pdk stamp scope: observed 'image', submitted 'executed'"]
        claim = rd.fill_claim("{executed_combos}", rec["cases"])
        self.assertNotIn("did not run what they requested", claim)
        self.assertIn(f"{len(fleet)} executed case(s) have no identifiable declared pin/engine pair", claim)
        self.assertNotIn(f"new/ng47 ({len(fleet)} case(s))", claim)

    def test_a_missing_pdk_observation_is_not_reported_as_a_mismatch(self):
        rec = self.record()
        for c in rec["cases"]:
            c["pdk_observed"], c["identity_problems"] = {**c["pdk_observed"], "version": None}, ["pdk version: not observed"]
        self.assertNotIn("did not run what they requested", rd.fill_claim("{executed_combos}", rec["cases"]))

    def test_the_ng46_build_claim_is_scoped_to_the_archived_record_unless_hash_and_reproduction_are_verified(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        cases = [c for c in self.record()["cases"] if c["engine"] == "ng46"]
        for c in cases:
            c["engine_observed"] = {**(c.get("engine_observed") or {}), "version": "46", "binary_sha256": "f" * 64}
        lim = rd.engine_summary(man, cases, {})["ng46"]["provenance_limit"]
        self.assertTrue(lim.startswith("ARCHIVED"))
        self.assertIn("NOT verified", lim)
        self.assertIn("is not shown to equal", lim)

    def test_the_engine_summary_records_cases_that_observed_an_engine_they_did_not_request(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        rec = self.record()
        fleet = [c for c in rec["cases"] if "__new__ng47__" in c["id"]]
        for c in fleet:
            c["worker_observed"] = {"pdk_commit": rd.block(man)["pdks"]["new"]["open_pdks_commit"], "engine_version": "46", "version_banner": "ngspice-46 worker"}
            c["engine_observed"] = {"version": "46", "binary_sha256": None}
            c["identity_problems"] = ["engine version: observed '46', submitted ngspice-47"]
        eng = rd.engine_summary(man, rec["cases"], {})
        self.assertEqual(sorted(eng["ng46"]["observed_in"]), sorted(c["id"] for c in rec["cases"] if c["id"] in {f["id"] for f in fleet} or (c["engine"] == "ng46")))
        self.assertTrue({c["id"] for c in fleet} <= set(eng["ng46"]["observed_in"]))
        self.assertEqual(sorted(x["id"] for x in eng["ng47"]["observed_conflicts"]), sorted(c["id"] for c in fleet))
        self.assertFalse({c["id"] for c in fleet} & set(eng["ng47"]["observed_in"]))
        self.assertNotIn("no case of this engine ran", eng["ng46"]["provenance_limit"] or "")
        self.assertTrue({c["id"] for c in fleet} <= set(eng["ng46"]["cases_without_binary_sha256"]))

    def test_an_unrequested_engine_that_ran_keeps_its_observed_build_under_the_major_that_ran(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        rec = self.record()
        fleet = [c for c in rec["cases"] if "__new__ng47__" in c["id"]]
        for c in fleet:
            c["worker_observed"] = {"pdk_commit": rd.block(man)["pdks"]["new"]["open_pdks_commit"], "engine_version": "46", "version_banner": "ngspice-46 worker"}
            c["engine_observed"] = {"version": "46", "binary_sha256": "a1" * 32, "version_banner": "ngspice-46 worker"}
            c["identity_problems"] = ["engine version: observed '46', submitted ngspice-47"]
        e = rd.engine_summary(man, rec["cases"], {})
        self.assertIn("a1" * 32, e["ng46"]["provenance_limit"] or "")
        self.assertEqual(e["ng46"]["distinct_builds_observed"] >= 1, True)
        self.assertGreaterEqual(e["ng46"]["distinct_builds_observed"], 1)
        self.assertEqual(sorted(x["id"] for x in e["ng47"]["observed_conflicts"]), sorted(c["id"] for c in fleet))
        self.assertFalse({c["id"] for c in fleet} & set(e["ng47"]["observed_in"]))

    def test_an_image_scoped_worker_stamp_is_provenance_not_the_executed_pdk(self):
        pin = {"open_pdks_commit": "a" * 40}
        rep = {"environment": {"remote": {"worker_environment": {"pdk": {"stamp_text": "open_pdks " + "b" * 40, "stamp_scope": "image"}}}}}
        wo = rd.worker_evidence(rep)
        self.assertIsNone(wo["pdk_commit"])
        self.assertEqual(wo["pdk_image_commit"], "b" * 40)
        self.assertEqual(wo["pdk_stamp_text"], "open_pdks " + "b" * 40)
        self.assertEqual(rd.sim_common.fleet_pdk_fields([rd.executed_runner_pdk(rd.sim_common.runner_pdk(rep))], pin)["fleet_matches_pin"], "not-reported")
        # the control: the same stamp with executed scope is graded against the pin
        rep["environment"]["remote"]["worker_environment"]["pdk"]["stamp_scope"] = "executed"
        self.assertEqual(rd.sim_common.fleet_pdk_fields([rd.executed_runner_pdk(rd.sim_common.runner_pdk(rep))], pin)["fleet_matches_pin"], "mismatch")

    def test_an_engine_with_no_executed_case_carries_no_build_provenance_limit(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        cases = [c for c in self.record()["cases"] if c["engine"] == "ng47"]
        e = rd.engine_summary(man, cases, {})["ng46"]
        self.assertNotIn("this cell runs a build", e["provenance_limit"] or "")
        self.assertIn(rd.LOCAL_RECORD, e["provenance_limit"])


class PublishedOutcomeTest(unittest.TestCase):
    """The matrix outcome follows the evidence the solver table uses, not the checker's earlier verdict."""
    def case_for(self, wave):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        pt = rd.block(man)["point"]
        report = {"status": "pass", "environment": {}, "corners": [{"status": "pass", "artifacts": {"waveform": "w.json"}}]}
        orig = (rd.sim_common.load_request_report, rd.rc.load_wave)
        rd.sim_common.load_request_report = lambda *a, **k: (report, None)
        rd.rc.load_wave = lambda *_: wave
        try:
            with unittest.mock.patch.object(Path, "is_file", return_value=True):
                c = rd.build_matrix(man)[0]
                return rd.load_case(c, Path("."), man, Path("."), False), pt
        finally:
            rd.sim_common.load_request_report, rd.rc.load_wave = orig

    def test_truncated_trace_is_unresolved_not_no_release(self):
        pt = rd.block(rd.sim_common.load_manifest(rd.MANIFEST))["point"]
        w = rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"], [], hold=1e-3)
        rec, _ = self.case_for(w)
        self.assertTrue(rec["outcome"].startswith("UNRESOLVED"), rec["outcome"])
        self.assertTrue(rec["checker_outcome"].startswith("FAIL"))

    def test_full_window_without_release_stays_a_no_release_fail(self):
        pt = rd.block(rd.sim_common.load_manifest(rd.MANIFEST))["point"]
        w = rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"], [], hold=15.1e-3)
        rec, _ = self.case_for(w)
        self.assertNotIn("UNRESOLVED", rec["outcome"].split("[")[0])

    def test_a_release_after_the_requested_stop_is_not_graded_as_a_release(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        pt = rd.block(man)["point"]
        tstop = rd.requested_window(man)[1]
        w = rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"], [(tstop + 3e-3, None)], hold=tstop + 8e-3)
        rec, _ = self.case_for(w)
        self.assertIsNotNone(rec["trace_end_before_crop_s"])
        self.assertFalse(rec["outcome"].startswith("PASS"), rec["outcome"])
        self.assertEqual(rec["check"]["resetn"]["n_release"], 0)
        self.assertLessEqual(rec["_wave"]["time"][-1], tstop)

    def test_a_midpoint_crossing_without_release_evidence_is_unresolved_on_a_short_trace(self):
        pt = rd.block(rd.sim_common.load_manifest(rd.MANIFEST))["point"]
        vf = pt["supply_v"]
        w = rd.rc._synth(vf, pt["rate_v_per_s"], [], hold=1e-3)
        t0 = w["time"][-1] * 0.5
        # RESETn crosses 50% of the rail, then holds at 60%: a midpoint delay exists, the 80% release threshold is never reached
        w["v(resetn)"] = [0.0 if t < t0 else 0.6 * vf for t in w["time"]]
        rec, _ = self.case_for(w)
        self.assertIsNotNone(rec["check"]["release_delay_s"])
        self.assertEqual(rec["check"]["resetn"]["n_release"], 0)
        self.assertTrue(rec["outcome"].startswith("UNRESOLVED"), rec["outcome"])
        self.assertTrue(rec["checker_outcome"].startswith("FAIL"))  # the raw checker verdict is preserved

    def test_a_release_a_few_ns_after_the_stop_is_not_graded_as_a_release(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        pt = rd.block(man)["point"]
        tstop = rd.requested_window(man)[1]
        w = rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"], [], hold=tstop - 1e-3)
        vf = pt["supply_v"]
        for dt, hi in ((0.0, 0.0), (5e-9, 0.0), (10e-9, vf)):  # samples at the stop, +5 ns (low) and +10 ns (high)
            w["time"].append(tstop + dt)
            for k in w:
                if k != "time":
                    w[k].append(w[k][-1])
            w["v(resetn)"][-1] = hi
        rec, _ = self.case_for(w)
        self.assertEqual(rec["check"]["resetn"]["n_release"], 0)
        self.assertFalse(rec["outcome"].startswith("PASS"), rec["outcome"])
        self.assertEqual(rec["_wave"]["time"][-1], tstop)

    @staticmethod
    def trim_before(w, t_cut):
        """Keep only the samples strictly before t_cut (the synthetic trace runs a few us past its hold time)."""
        n = sum(1 for x in w["time"] if x < t_cut)
        return {k: list(v[:n]) for k, v in w.items()}

    def stop_clipped_case(self, resetn_after_stop):
        """RESETn is 2.635 V (below the 2.640 V release threshold) at the last real sample before the stop; the next sample lies
        102.26 us later, past the stop, so the interpolated stop endpoint is the only place a release could appear."""
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        pt = rd.block(man)["point"]
        tstop = rd.requested_window(man)[1]
        w = rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"], [], hold=15.0e-3)
        w = self.trim_before(w, 15.0e-3)
        for dt, v in ((0.0, 2.635), (102.26e-6, resetn_after_stop)):
            if w["time"][-1] < 15.0e-3 + dt:
                w["time"].append(15.0e-3 + dt)
                for k in w:
                    if k != "time":
                        w[k].append(w[k][-1])
            w["v(resetn)"][-1] = v
        rec, _ = self.case_for(w)
        self.assertLess(w["time"][-2], tstop)
        return rec

    def test_a_release_resting_on_the_interpolated_stop_endpoint_is_unknown_not_confirmed(self):
        for after, n_rel in ((3.3, 1), (2.635, 0)):  # one release counted at the synthetic endpoint, one absence claimed there
            rec = self.stop_clipped_case(after)
            self.assertEqual(rec["check"]["resetn"]["n_release"], 0, after)  # counts come from the real samples only
            self.assertEqual(rec["check"]["stop_endpoint"]["synthetic_resetn"]["n_release"], n_rel, after)  # the endpoint-inclusive count is kept apart
            self.assertIsNotNone(rec["release_window_unknown"], after)
            self.assertIn("stop endpoint", rec["release_window_unknown"])
            self.assertFalse(rd.released(rec), after)
            self.assertFalse(rec["check"]["resolution_ok"])
            self.assertIsNotNone(rec["check"]["release_delay_s"])  # the raw midpoint delay is retained

    def test_post_stop_sample_does_not_change_ramp_or_transition_counts(self):
        a = self.clipped_after_release(3.3, 3.3)
        b = self.clipped_after_release(3.3, 0.0)
        for rec in (a, b):
            self.assertTrue(rec["check"]["ramp_ok"])
            self.assertEqual(rec["check"]["resetn"]["n_reassert"], 0)
        self.assertEqual(a["check"]["resetn"], b["check"]["resetn"])
        # a post-stop supply change moves only the interpolated endpoint, so the real-sample ramp decision is unchanged
        c = self.clipped_after_release(3.3, 3.3, vdd_after=3.0)
        self.assertTrue(c["check"]["ramp_ok"])
        self.assertEqual(a["check"]["resetn"], c["check"]["resetn"])

    def test_uncertain_physicality_is_not_published_as_physical(self):
        rec = self.clipped_after_release(3.3, 3.3, ctat_last=3.79, ctat_after=4.30)
        self.assertTrue(rec["check"]["stop_endpoint"]["uncertain_physicality"])
        self.assertTrue(rd.phys_partial(rec))
        self.assertIsNone(rd.solver_physical(rec["check"], rec))

    def sparse_stop_case(self, ctat_after, vdd_after=3.3, rst_real=0.0, ctat_real=0.0, por_raw_after=0.0):
        """Two real samples (0 and 3 us) then one sample 100 us past the stop: the interpolated endpoint is a third point."""
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        pt = rd.block(man)["point"]
        tstop = rd.requested_window(man)[1]
        w = rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"], [], hold=15.0e-3)
        w = {k: [v[0], v[1]] for k, v in w.items()}
        w["time"] = [0.0, 3e-6]
        for k in w:
            if k != "time":
                w[k][0] = w[k][1] = 0.0
        w["time"].append(tstop + 100e-6)
        for k in w:
            if k != "time":
                w[k].append(w[k][-1])
        w["v(ctat)"][-1] = ctat_after
        w["v(vdd)"][-1] = vdd_after
        w["v(xdut.por_raw)"][-1] = por_raw_after
        w["time"][1] = 6e-6
        w["v(resetn)"][1] = rst_real
        w["v(ctat)"][1] = ctat_real
        rec, _ = self.case_for(w)
        return rec

    def test_real_sample_observations_survive_the_sparse_stop_override(self):
        for ctat_real, ctat_after in ((4.3, 4.3), (0.0, 4.3)):
            rec = self.sparse_stop_case(ctat_after, rst_real=3.0, ctat_real=ctat_real)
            ck = rec["check"]
            self.assertEqual(ck["resetn"]["n_release"], 1)
            self.assertAlmostEqual(ck["resetn"]["t_release_s"], 6e-6 * 2.64 / 3.0, places=12)
            self.assertTrue(rd.released(rec))
            if ctat_real > 3.8:
                self.assertIn("v(ctat)", ck["physical"]["violations_after_t0"])
                self.assertFalse(ck["physical"]["ok"])
            else:
                self.assertEqual(ck["physical"]["violations_after_t0"], {})
                self.assertTrue(ck["stop_endpoint"]["uncertain_physicality"])

    def test_a_post_stop_por_raw_sample_does_not_create_a_delay_on_a_sparse_trace(self):
        recs = [self.sparse_stop_case(4.3, rst_real=3.0, por_raw_after=raw) for raw in (0.0, 3.3)]
        for rec in recs:
            ck = rec["check"]
            self.assertEqual(ck["resetn"]["n_release"], 1)
            self.assertAlmostEqual(ck["resetn"]["t_release_s"], 6e-6 * 2.64 / 3.0, places=12)  # the real-sample release is kept
            self.assertIsNone(ck["por_raw"]["t_rise_mid_s"])
            self.assertIsNone(ck["release_delay_s"])  # POR_RAW-to-RESETn delay is unavailable, not -7.55 ms
        self.assertEqual(recs[0]["check"]["release_delay_s"], recs[1]["check"]["release_delay_s"])
        self.assertEqual(recs[0]["outcome"], recs[1]["outcome"])

    def test_too_few_real_samples_leave_the_interpolated_endpoint_ungraded(self):
        a, b = self.sparse_stop_case(0.5), self.sparse_stop_case(4.3)
        for rec in (a, b):
            self.assertTrue(rec["check"]["stop_endpoint"].get("ungradeable"))
            self.assertEqual(rec["check"]["fail_codes"], [])
            self.assertEqual(rec["check"]["resetn"]["n_release"], 0)
            self.assertNotIn("nonphysical", rec["outcome"].lower())
            self.assertIsNone(rd.solver_physical(rec["check"], rec))
        self.assertEqual(a["outcome"], b["outcome"])  # a post-stop-only change cannot move the published outcome

    def test_a_difference_confined_to_the_interpolated_endpoint_is_not_a_waveform_difference(self):
        a, b = self.sparse_stop_case(0.5, vdd_after=3.3), self.sparse_stop_case(0.5, vdd_after=3.0)
        self.assertTrue(a["wave_compared_without_interpolated_endpoint"])
        self.assertTrue(rd.waveform_identity(a["_wave"], b["_wave"])["identical"])

    def test_a_midpoint_from_a_runt_pulse_does_not_belong_to_a_later_release(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        pt = rd.block(man)["point"]
        w = rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"], [(1e-3, None)], hold=15.0e-3)
        rec, _ = self.case_for(w)
        self.assertTrue(rec["check"]["resetn"]["mid_belongs_to_release"])
        t = w["time"]
        i = next(i for i, x in enumerate(t) if x > 0.5e-3)
        j = next(i2 for i2, x in enumerate(t) if x > 0.6e-3)
        w2 = {k: list(v) for k, v in w.items()}
        for k in range(i, j):  # an early pulse above the midpoint (1.65 V) that returns low, ahead of the real release
            w2["v(resetn)"][k] = 1.98
        rec2, _ = self.case_for(w2)
        self.assertEqual(rec2["check"]["resetn"]["n_release"], 1)
        self.assertFalse(rec2["check"]["resetn"]["mid_belongs_to_release"])

    def test_a_gap_between_the_midpoint_and_the_release_threshold_is_not_resolved(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        pt = rd.block(man)["point"]
        w = rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"], [(1e-3, None)], hold=15.0e-3)
        t = w["time"]
        i = next(i for i, x in enumerate(t) if x > 0.5e-3)
        j = next(i2 for i2, x in enumerate(t) if x > 0.6e-3)
        w2 = {k: list(v) for k, v in w.items()}
        for k in range(i, j):  # a runt pulse above the midpoint that returns low, ahead of the real release
            w2["v(resetn)"][k] = 1.98
        dense, _ = self.case_for(w2)
        self.assertIsNone(dense["first_transition_gap_s"])
        t_mid = dense["check"]["resetn"]["t_release_mid_s"]
        keep = [k for k, x in enumerate(w2["time"]) if not (t_mid + 1e-6 < x < t_mid + 101e-6)]
        w3 = {k: [v[n] for n in keep] for k, v in w2.items()}
        sparse, _ = self.case_for(w3)
        self.assertIsNotNone(sparse["first_transition_gap_s"])  # the interval is qualified through the Schmitt crossing, not just the midpoint

    def test_sparse_stop_case_ramp_and_crossings_come_from_real_samples(self):
        a = self.sparse_stop_case(4.3, vdd_after=3.3, rst_real=3.0, ctat_real=4.3)
        b = self.sparse_stop_case(4.3, vdd_after=3.0, rst_real=3.0, ctat_real=4.3)
        for key in ("ramp_ok", "ramp_error_v"):
            self.assertEqual(a["check"][key], b["check"][key], key)
        self.assertEqual(a["outcome"], b["outcome"])
        rs = a["check"]["resetn"]
        self.assertGreaterEqual(rs["n_mid_up"], 1 if rs["t_release_mid_s"] is not None else 0)

    def clipped_after_release(self, resetn_last, resetn_after, ctat_last=None, ctat_after=None, vdd_after=None):
        """RESETn released early (real samples); only the last real sample and the one after the stop differ between a pair."""
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        pt = rd.block(man)["point"]
        w = self.trim_before(rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"], [(1e-3, None)], hold=15.0e-3), 15.0e-3)
        for dt, v, c in ((0.0, resetn_last, ctat_last), (102.26e-6, resetn_after, ctat_after)):
            w["time"].append(15.0e-3 + dt)
            for k in w:
                if k != "time":
                    w[k].append(w[k][-1])
            w["v(resetn)"][-1] = v
            if c is not None:
                w["v(ctat)"][-1] = c
        if vdd_after is not None:
            w["v(vdd)"][-1] = vdd_after
        rec, _ = self.case_for(w)
        return rec

    def test_a_value_after_the_stop_cannot_change_a_definite_failure(self):
        a = self.clipped_after_release(1.655, 1.655)
        b = self.clipped_after_release(1.655, 0.0)
        for key in ("fail_codes", "transition_fail_codes"):
            self.assertEqual(a["check"][key], b["check"][key], key)
        self.assertEqual(a["outcome"].split(" [")[0], b["outcome"].split(" [")[0])
        c = self.clipped_after_release(0.665, 0.665)
        d = self.clipped_after_release(0.665, 0.0)
        self.assertEqual(c["check"]["transition_fail_codes"], d["check"]["transition_fail_codes"])

    def test_a_nonphysical_value_after_the_stop_is_uncertain_not_a_failure(self):
        a = self.clipped_after_release(3.3, 3.3, 3.79, 3.79)
        b = self.clipped_after_release(3.3, 3.3, 3.79, 4.30)
        self.assertEqual(a["check"]["physical"]["ok"], b["check"]["physical"]["ok"])
        self.assertEqual(a["outcome"].split(" [")[0], b["outcome"].split(" [")[0])

    def test_a_nonphysical_sample_inside_the_window_fails_despite_unconfirmed_release(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        pt = rd.block(man)["point"]
        w = self.trim_before(rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"], [], hold=15.0e-3), 15.0e-3)
        for dt in (0.0, 102.26e-6):
            w["time"].append(15.0e-3 + dt)
            for k in w:
                if k != "time":
                    w[k].append(w[k][-1])
        w["v(resetn)"][-2:] = [2.635, 3.3]  # release only at the interpolated endpoint
        w["v(ctat)"][len(w["time"]) // 2] = 4.30  # a real in-window violation
        rec, _ = self.case_for(w)
        self.assertFalse(rec["check"]["physical"]["ok"])
        self.assertIsNotNone(rec["release_window_unknown"])
        self.assertTrue(rec["outcome"].startswith("FAIL"), rec["outcome"])
        self.assertIn("nonphysical", rec["outcome"])

    def test_an_unknown_release_publishes_no_interpolated_release_time(self):
        rec = self.stop_clipped_case(3.3)
        self.assertFalse(rd.released(rec))
        self.assertIsNotNone(rec["check"]["resetn"]["t_release_mid_s"])  # raw midpoint kept for audit

    def test_a_release_established_by_earlier_real_samples_survives_a_clipped_stop(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        pt = rd.block(man)["point"]
        w = self.trim_before(rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"], [(1e-3, None)], hold=15.0e-3), 15.0e-3)
        for dt in (0.0, 102.26e-6):
            w["time"].append(15.0e-3 + dt)
            for k in w:
                if k != "time":
                    w[k].append(w[k][-1])
        rec, _ = self.case_for(w)
        self.assertEqual(rec["check"]["resetn"]["n_release"], 1)
        self.assertIsNone(rec["release_window_unknown"])
        self.assertTrue(rd.released(rec))

    def test_stop_clipped_release_status_is_unknown_in_every_published_table(self):
        for after in (3.3, 2.635):
            rec = self.stop_clipped_case(after)
            man = rd.sim_common.load_manifest(rd.MANIFEST)
            cases = cases_from(man, {c["id"]: (PRED if c["engine"] == "ng46" else SUCC) for c in rd.build_matrix(man)}, {c["id"]: True for c in rd.build_matrix(man)})
            target = next(c for c in cases if c["id"] == "reproduce__new__ng47__base")
            for k in ("check", "release_window_unknown", "coverage_problems", "outcome", "startup_missing", "first_transition_gap_s"):
                target[k] = rec.get(k)
            pred = {"release_delay_s": PRED, "t_release_s": PRED + 34e-6}
            succ = {"release_delay_s": SUCC, "t_release_s": SUCC + 82e-6}
            cmp = rd.compare(man, cases, pred, succ)
            row = cmp["reproduce"]["new__ng47"]
            self.assertFalse(row["released"], after)
            self.assertIsNotNone(row["release_unknown_reason"])
            self.assertFalse(row["matches_successor"])
            self.assertIsNone(cmp["solver"]["ng47"]["variants"]["base"]["released"])
            self.assertEqual(cmp["solver"]["ng47"]["n_no_release"], 0)
            self.assertEqual(cmp["solver"]["ng47"]["n_release_unknown"], 1)
            self.assertNotIn(target["id"], [e["case"] for e in cmp["who_reproduces"]["successor"]])
            verdict, basis = rd.attribute(man, cmp)
            self.assertEqual(verdict, "unresolved")
            self.assertIn("release status unknown", basis)

    def test_a_trace_wholly_outside_the_window_is_ungradeable_and_does_not_raise(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        tstop = rd.requested_window(man)[1]
        w = {k: [0.0, 0.0, 0.0] for k in rd.rc._synth(1.0, 1e3, []).keys()}
        w["time"] = [tstop + 1e-3, tstop + 2e-3, tstop + 3e-3]
        rec, _ = self.case_for(w)
        self.assertTrue(rec["outcome"].startswith("ERROR"), rec["outcome"])
        self.assertIsNone(rec["check"])

    def test_a_trace_without_timestamps_is_ungradeable_and_does_not_raise(self):
        names = list(rd.rc._synth(1.0, 1e3, []).keys())
        empty = {k: [] for k in names}  # every declared variable present, zero points
        timeless = {k: ([] if k == "time" else [0.0, 0.0, 0.0]) for k in names}  # numeric channels, no timestamps
        for w in (empty, timeless):
            rec, _ = self.case_for(w)
            self.assertTrue(rec["outcome"].startswith("ERROR"), rec["outcome"])
            self.assertIsNone(rec["check"])
            self.assertIsNone(rec["trace_end_before_crop_s"])
            self.assertIn("trace_no_samples", [g["code"] for g in rec["diagnostics"]])

    def test_a_completed_runt_pulse_stays_fail_on_an_incomplete_trace(self):
        pt = rd.block(rd.sim_common.load_manifest(rd.MANIFEST))["point"]
        vf = pt["supply_v"]
        w = rd.rc._synth(vf, pt["rate_v_per_s"], [], hold=1e-3)
        ta, tb = w["time"][-1] * 0.4, w["time"][-1] * 0.6
        w["v(resetn)"] = [0.6 * vf if ta <= t < tb else 0.0 for t in w["time"]]
        rec, _ = self.case_for(w)
        self.assertIn("runt_glitch", rec["check"]["transition_fail_codes"])
        self.assertTrue(rec["outcome"].startswith("FAIL"), rec["outcome"])
        self.assertIsNotNone(rec["release_window_unknown"])

    def test_unevidenced_ramp_is_excluded_not_pass(self):
        pt = rd.block(rd.sim_common.load_manifest(rd.MANIFEST))["point"]
        w = rd.rc._synth(pt["supply_v"], pt["rate_v_per_s"] * 2, [(1e-3, None)])
        rec, _ = self.case_for(w)
        self.assertTrue(rec["outcome"].startswith("EXCLUDED"), rec["outcome"])


if __name__ == "__main__":
    unittest.main()
