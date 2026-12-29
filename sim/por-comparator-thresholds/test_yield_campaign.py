#!/usr/bin/env python3
"""Tests for the issue #749 yield-campaign additions to the mc axis (stdlib only, no fleet).

Three groups:

  * the pre-registered plan against the driver: the plan's seeds, N and control are what
    `run --axis mc` submits for the recorded flags, the control request differs from the
    nominal one in `monte_carlo` alone, and an overlapping control seed is refused;
  * the record side: draw accounting over synthetic corners, the control read through the
    same corner path, the compact per-sample storage (a valid draw keeps its numbers, an
    excluded draw keeps its diagnostics), and the Markdown that renders both;
  * the manifest defaults stay byte-identical with no override (the N = 20 records re-render).

Run: python3 -I sim/por-comparator-thresholds/test_yield_campaign.py
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import tempfile
import unittest
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_thresholds_campaign as m  # noqa: E402

PLAN = HERE / "plans" / "20261221-issue-749-yield-campaign.md"
PROCS = ["tt", "ss", "ff", "sf", "fs"]
TEMPS = [-40, 27, 125]


class Plan:
    """The campaign the committed plan pre-registers."""

    SEED = 20270101
    N = 1000
    CONTROL_SCALE = 2.5
    CONTROL_SEED = 20271101
    CONTROL_N = 200


def effective(plan=Plan):
    man = json.loads(json.dumps(m.sim_common.load_manifest(m.MANIFEST)))
    mc = m.mc_effective(man, {"process_override": list(PROCS), "seed_override": plan.SEED, "n_override": plan.N})
    return man, mc, m.mc_control_effective(mc, {"mismatch_scale": plan.CONTROL_SCALE, "seed": plan.CONTROL_SEED,
                                                "n": plan.CONTROL_N})


def control_block_run_json_shape(plan=Plan):
    """The `monte_carlo.control` block run.json records (`n_per_corner`), which `record` reads back."""
    return {"mismatch_scale": plan.CONTROL_SCALE, "seed": plan.CONTROL_SEED, "n_per_corner": plan.CONTROL_N}


class PlanSubmittedAsWritten(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.man, cls.mc, cls.mc_c = effective()

    def test_the_plan_states_the_seeds_n_and_control_the_driver_submits(self):
        text = PLAN.read_text()
        seeds = [m.mc_request_seed(self.mc, o) for _, _, o in m.mc_units(self.man, self.mc)]
        cseeds = [m.mc_request_seed(self.mc_c, o) for _, _, o in m.mc_units(self.man, self.mc_c)]
        self.assertEqual((seeds[0], seeds[-1], len(seeds)), (20270102, 20270116, 15))
        self.assertEqual((cseeds[0], cseeds[-1], len(cseeds)), (20271102, 20271116, 15))
        self.assertEqual(self.mc["n_per_corner"], 1000)
        self.assertEqual(self.mc_c["n_per_corner"], 200)
        self.assertEqual(self.mc_c["mismatch_scale"], 2.5)
        for tok in seeds + [cseeds[0], cseeds[-1]]:
            self.assertIn(str(tok), text)
        self.assertIn("**N = 1,000 per corner**", text)
        self.assertIn("`20271101 + k`", text)
        self.assertIn("`monte_carlo.mismatch_scale = 2.5`", text)
        self.assertIn("expected direction", text.lower())

    def test_no_request_seed_collides_with_the_predecessor_or_the_other_population(self):
        nominal = {m.mc_request_seed(self.mc, o) for _, _, o in m.mc_units(self.man, self.mc)}
        control = {m.mc_request_seed(self.mc_c, o) for _, _, o in m.mc_units(self.man, self.mc_c)}
        self.assertFalse(nominal & control)
        predecessor = set(range(20261202, 20261217))
        self.assertFalse((nominal | control) & predecessor)

    def test_the_control_request_is_the_nominal_request_plus_monte_carlo_only(self):
        unit = m.mc_units(self.man, self.mc)[0]
        args = (unit[0], unit[1], unit[2])
        nominal = m.build_mc_request(*args, self.mc, self.man, "batch", 1500, save_vectors=list(m.MC_SAVE_VECTORS))
        control = m.build_mc_request(*args, self.mc_c, self.man, "batch", 1500, mismatch_scale=2.5,
                                     save_vectors=list(m.MC_SAVE_VECTORS))
        self.assertEqual([k for k in nominal if nominal[k] != control[k]], ["monte_carlo"])
        self.assertEqual(control["monte_carlo"], {"n": 200, "seed": 20271102, "vary": "mismatch", "mismatch_scale": 2.5})
        self.assertEqual(nominal["monte_carlo"], {"n": 1000, "seed": 20270102, "vary": "mismatch"})
        self.assertNotIn("mismatch_scale", nominal["monte_carlo"])

    def test_a_default_request_carries_no_save_vectors_and_is_unchanged(self):
        man = json.loads(json.dumps(m.sim_common.load_manifest(m.MANIFEST)))
        req = m.build_mc_request("tt", -40.0, 1, man["monte_carlo"], man, "batch", 600)
        self.assertNotIn("save_vectors", req["options"])
        self.assertEqual(req["options"], {"timeout_s": 1500, "keep_artifacts": True, "waveforms": True})
        self.assertEqual(req["monte_carlo"], {"n": 20, "seed": 20261115, "vary": "mismatch"})

    def test_the_saved_set_is_what_the_record_reads(self):
        self.assertEqual(set(m.MC_SAVE_VECTORS), set(m.MC_DIAG_NODES) | {
            "v(vdd)", "v(por_raw)", "v(vref)", "v(ibias)", "v(bias_ok)", "i(bvdd)", "v(xdut.snsb)"})
        self.assertEqual(len(m.MC_SAVE_VECTORS), len(set(m.MC_SAVE_VECTORS)))

    def test_an_overlapping_control_seed_is_refused_before_anything_is_submitted(self):
        with self.assertRaises(SystemExit) as cm:
            m.mc_control_effective(self.mc, {"mismatch_scale": 2.5, "seed": self.mc["seed"], "n": 200})
        self.assertIn("overlap", str(cm.exception))

    def test_the_block_run_json_records_reads_back_the_same(self):
        self.assertEqual(m.mc_control_effective(self.mc, control_block_run_json_shape()), self.mc_c)

    def test_no_control_declared_is_none(self):
        self.assertIsNone(m.mc_control_effective(self.mc, None))


class EffectiveBlock(unittest.TestCase):
    def test_n_override_reaches_the_effective_block_and_leaves_the_manifest_alone(self):
        man = json.loads(json.dumps(m.sim_common.load_manifest(m.MANIFEST)))
        before = json.dumps(man, sort_keys=True)
        mc = m.mc_effective(man, {"n_override": 1000})
        self.assertEqual(mc["n_per_corner"], 1000)
        self.assertEqual(json.dumps(man, sort_keys=True), before)
        self.assertEqual(m.mc_effective(man)["n_per_corner"], man["monte_carlo"]["n_per_corner"])

    def test_the_default_grid_prose_is_verbatim(self):
        man = m.sim_common.load_manifest(m.MANIFEST)
        prose = m.mc_effective_prose(man, man["monte_carlo"])
        self.assertEqual(prose["request_sizing"], man["monte_carlo"]["request_sizing"])

    def test_an_n_override_is_stated_in_the_prose(self):
        man = m.sim_common.load_manifest(m.MANIFEST)
        mc = m.mc_effective(man, {"n_override": 1000})
        prose = m.mc_effective_prose(man, mc)
        for key in ("statistical_convention", "request_sizing", "seed_offsets", "claim"):
            self.assertIn("N = 1000 mismatch samples per request", prose[key])
        self.assertIn("N = 20", prose["request_sizing"])


class Accounting(unittest.TestCase):
    def test_every_planned_draw_lands_in_exactly_one_bucket(self):
        corner = {"samples": [{"valid": True, "reason": None},
                              {"valid": False, "reason": "no_transition (up: POR_RAW stayed low)",
                               "extract": {"up": {"result": "no_transition", "state_throughout": "low"}}},
                              {"valid": False, "reason": "multiple_transitions"},
                              {"valid": True, "reason": None}]}
        self.assertEqual(m.draw_accounting(corner, 6),
                         {"requested": 6, "returned": 4, "measured": 2, "failed_release": 1,
                          "excluded_other": 1, "missing": 2})

    def test_a_request_that_never_ran_is_all_missing(self):
        a = m.draw_accounting({"samples": []}, 1000)
        self.assertEqual((a["returned"], a["measured"], a["missing"]), (0, 0, 1000))


def wave(valid=True):
    """A sweep waveform: POR_RAW rising at VDD = 2.70 V, or held low."""
    n = 4000
    t = [i * 1.8e-5 for i in range(n)]
    vdd = [min(3.63, 100.0 * x, max(0.0, 2 * 3.63 - 100.0 * x)) for x in t]
    por = [(2.0 if (valid and v >= 2.70) else 0.0) for v in vdd]
    return {"time": t, "v(vdd)": vdd, "v(por_raw)": por, "v(vref)": [1.25] * n, "v(ibias)": [1e-6] * n,
            "v(bias_ok)": vdd, "v(xdut.cmpo)": por, "v(xdut.n1)": por, "v(xdut.sns)": por, "v(xbias.nkg)": [0.0] * n}


def klt_report(n_valid=3, n_failed=1, scale=None):
    corners = []
    for i in range(n_valid + n_failed):
        c = {"corner_id": f"tt_mm/3.630V/27C/mc{i}", "process": "tt_mm", "supply_v": {"vset": 3.63}, "temperature_c": 27,
             "status": "pass", "runtime_s": 4.5, "diagnostics": [], "artifacts": {},
             "monte_carlo": {"sample_index": i, "seed": 100 + i, "process_seed": 7, "mismatch_seed": 200 + i}}
        if scale is not None:
            c["monte_carlo"]["mismatch_scale"] = scale
        corners.append(c)
    return {"corners": corners}


class CompactSamples(unittest.TestCase):
    def samples(self, compact, n_valid=3, n_failed=1, scale=None):
        with tempfile.TemporaryDirectory() as td, mock.patch.object(m, "MC_TRACE_VALID_CAP", 1):
            rep = klt_report(n_valid, n_failed, scale)
            for i, c in enumerate(rep["corners"]):
                p = Path(td) / f"w{i}.json"
                p.write_text(json.dumps({"variables": [{"name": k} for k in wave(i < n_valid)],
                                         "points": [list(r) for r in zip(*wave(i < n_valid).values())]}))
                c["artifacts"]["waveform"] = str(p)
                c["artifacts"]["log"] = str(Path(td) / f"l{i}.log")
                Path(c["artifacts"]["log"]).write_text("** ngspice-47\n")
            d = Path(td) / "corner"
            out = m.mc_samples(rep, m.sim_common.load_manifest(m.MANIFEST), d, Path(td), compact=compact)
            return out, sorted(p.name for p in d.iterdir())

    def test_a_valid_draw_keeps_its_numbers_and_seeds_and_drops_the_diagnostics(self):
        out, _ = self.samples(True)
        v = out[0]
        self.assertTrue(v["valid"])
        self.assertEqual(sorted(v), sorted(m.MC_COMPACT_VALID_FIELDS))
        self.assertAlmostEqual(v["vup"], 2.70, places=2)
        self.assertEqual((v["seed"], v["process_seed"], v["mismatch_seed"]), (100, 7, 200))

    def test_an_excluded_draw_keeps_its_diagnostics(self):
        out, files = self.samples(True)
        x = out[-1]
        self.assertFalse(x["valid"])
        self.assertIn("no_transition", x["reason"])
        for key in ("extract", "stuck_class", "bias_ok_max_v", "xdut_cmpo_max_v", "diagnostics", "trace_rows"):
            self.assertIn(key, x)
        # the excluded draw (mc3) and the one valid draw under the cap (mc0) are traced; mc1, mc2 are not
        self.assertEqual(sorted(f for f in files if f.endswith(".trace.csv.gz")), ["mc0.trace.csv.gz", "mc3.trace.csv.gz"])
        self.assertEqual(sorted(f for f in files if f.endswith(".log")), ["mc0.log", "mc3.log"])
        self.assertEqual(len([s for s in out if s["valid"]]), 3)

    def test_the_control_scale_is_kept_on_every_draw(self):
        out, _ = self.samples(True, scale=2.5)
        self.assertEqual({s.get("mismatch_scale") for s in out}, {2.5})

    def test_the_default_storage_is_unchanged(self):
        out, files = self.samples(False)
        self.assertIn("extract", out[0])
        self.assertIn("xbias_nkg_at_peak_v", out[0])
        self.assertEqual(len([f for f in files if f.endswith(".trace.csv.gz")]), len(out))


class RecordOfBothPopulations(unittest.TestCase):
    def test_the_control_is_read_through_the_same_corner_path_and_kept_separate(self):
        rep = klt_report(3, 1)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            man = m.sim_common.load_manifest(m.MANIFEST)
            mc = m.mc_effective(man, {"process_override": ["tt"], "seed_override": Plan.SEED, "n_override": 4})
            mc_c = m.mc_control_effective(mc, {"mismatch_scale": 2.5, "seed": Plan.CONTROL_SEED, "n": 4})
            for pop, block in (("nominal", mc), ("control", mc_c)):
                d = m.mc_dir(root / "run", "real-bias-core", "tt", 27, pop)
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps(rep))
            self.assertNotEqual(m.mc_dir(root / "run", "real-bias-core", "tt", 27), m.mc_dir(root / "run", "real-bias-core", "tt", 27, "control"))
            self.assertTrue(m.mc_dir(root / "run", "real-bias-core", "tt", 27).name.endswith("mc_tt_27c"))
            self.assertTrue(m.mc_dir(root / "run", "real-bias-core", "tt", 27, "control").name.endswith("mc-control_tt_27c"))
            with mock.patch.object(m.sim_common, "load_request_report", side_effect=[(rep, None), (rep, None)]), \
                 mock.patch.object(m.sim_common, "fleet_job_fields", return_value={"job_id": "j"}):
                rq_n, c_n, rep_n = m.mc_corner_request("tt", 27, 1, mc, "real-bias-core", root / "run", man, root / "corners", compact=True)
                rq_c, c_c, rep_c = m.mc_corner_request("tt", 27, 1, mc_c, "real-bias-core", root / "run", man, root / "corners",
                                                       population="control", compact=True)
            self.assertIs(rep_n, rep_c)
            self.assertEqual(c_n["stats"]["n_valid"], c_c["stats"]["n_valid"])
            self.assertEqual((rq_n["seed"], rq_n["n"], rq_n.get("mismatch_scale")), (20270102, 4, None))
            self.assertEqual((rq_c["seed"], rq_c["n"], rq_c["mismatch_scale"], rq_c["population"]), (20271102, 4, 2.5, "control"))
            self.assertTrue(rq_c["tag"].startswith("mc-control_") and rq_n["tag"].startswith("mc_"))

    def test_a_pooled_population_equals_the_sequential_one(self):
        rep = klt_report(2, 1)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            man = m.sim_common.load_manifest(m.MANIFEST)
            mc = m.mc_effective(man, {"process_override": ["tt", "ss"], "n_override": 3})
            for proc in ("tt", "ss"):
                d = m.mc_dir(root / "run", "real-bias-core", proc, 27)
                d.mkdir(parents=True)
                (d / "report.json").write_text(json.dumps(rep))
            units = [(p, 27, i + 1) for i, p in enumerate(("tt", "ss"))]
            kw = dict(compact=True, submit_git={})
            seq = m.mc_population_requests(units, mc, "real-bias-core", root / "run", man, root / "corners_seq", **kw)
            pool = m.mc_population_requests(units, mc, "real-bias-core", root / "run", man, root / "corners_par",
                                            workers=2, **kw)
            self.assertEqual(len(pool), 2)
            for (a, b, _), (c, d, _) in zip(seq, pool):
                self.assertEqual((a["seed"], b["process"], b["stats"]["n_valid"]), (c["seed"], d["process"], d["stats"]["n_valid"]))
                self.assertEqual([s.get("vup") for s in b["samples"]], [s.get("vup") for s in d["samples"]])
            self.assertEqual(m.MC_RECORD_WORKERS, 2)

    def test_a_request_without_a_report_is_not_run_and_all_missing(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            man = m.sim_common.load_manifest(m.MANIFEST)
            mc = m.mc_effective(man, {"process_override": ["tt"], "n_override": 1000})
            d = m.mc_dir(root / "run", "real-bias-core", "tt", 27)
            d.mkdir(parents=True)
            (d / "report.json").write_text("")
            rq, corner, rep = m.mc_corner_request("tt", 27, 1, mc, "real-bias-core", root / "run", man, root / "corners", compact=True)
            self.assertIsNone(rep)
            self.assertEqual(corner["samples"], [])
            self.assertTrue(corner["stats"]["result"].startswith("NOT-RUN"))
            self.assertEqual(m.draw_accounting(corner, 1000)["missing"], 1000)

    def test_the_whole_record_renders_with_the_new_blocks_added_to_a_committed_one(self):
        rec = json.loads((HERE / "records" / "20261123-210355-a21a8ca0-real-bias-core-mismatch-mc.json").read_text())
        rec["definitions"]["draw accounting"] = "requested = planned N"
        rec["draw_accounting"] = {"nominal": [{"process": c["process"], "temperature_c": c["temperature_c"], "requested": 20,
                                                "returned": 20, "measured": 20, "failed_release": 0, "excluded_other": 0, "missing": 0}
                                               for c in rec["corners"]]}
        rec["draw_accounting"]["control"] = [dict(a, requested=4, returned=4, missing=16) for a in rec["draw_accounting"]["nominal"]]
        rec["control"] = {"role": "negative control", "mismatch_scale": 2.5, "mismatch_param": "mc_mm_switch",
                          "expected_direction": "lower yield", "seed": Plan.CONTROL_SEED, "n_per_corner": 4, "vary": "mismatch",
                          "independent_seed": True,
                          "requests": [dict(r, population="control", mismatch_scale=2.5) for r in rec["requests"]],
                          "runner_pdks": [], "corners": [dict(c) for c in rec["corners"]]}
        rec["sample_storage"] = "compact"
        md = m.render_mc_md(rec)
        self.assertIn("## Draw accounting (planned against returned, per corner)", md)
        self.assertIn("## Negative control: the known-bad comparator (issue #749)", md)
        self.assertIn("| **240** |", md)
        self.assertIn("Per-sample storage", md)

    def test_the_markdown_renders_both_populations_and_the_accounting(self):
        rec = {
            "definitions": {"draw accounting": "requested = planned N"},
            "monte_carlo": {"seed": Plan.SEED},
            "draw_accounting": {"nominal": [{"process": "tt", "temperature_c": 27, "requested": 1000, "returned": 1000,
                                              "measured": 990, "failed_release": 9, "excluded_other": 1, "missing": 0}],
                               "control": [{"process": "tt", "temperature_c": 27, "requested": 200, "returned": 180,
                                            "measured": 150, "failed_release": 30, "excluded_other": 0, "missing": 20}]},
            "control": {"role": "negative control", "mismatch_scale": 2.5, "mismatch_param": "mc_mm_switch",
                        "expected_direction": "lower yield", "seed": Plan.CONTROL_SEED, "n_per_corner": 200, "vary": "mismatch",
                        "independent_seed": True,
                        "requests": [{"process": "tt", "temperature_c": 27, "job_id": "klt-sim-x", "runner_klt_version": "0.10.0", "outcome": "pass"}],
                        "corners": [{"process": "tt", "temperature_c": 27,
                                     "stats": {"n_valid": 150, "n_samples": 180,
                                               "stats": {"vpor_up_v": {"mean_v": 2.72, "sigma_v": 0.25}}},
                                     "samples": [{"valid": True, "vup": 3.1}, {"valid": True, "vup": 2.7}]}]},
            "sample_storage": "compact",
        }
        md = "\n".join(m.render_control_accounting(rec))
        for tok in ("## Draw accounting", "**1000**", "**990**", "**20**", "## Negative control",
                    "mismatch_scale = 2.5", "lower yield", "| tt/27C | 150/180 | 2.7200 ± 0.2500 | 1 | klt-sim-x |", "Per-sample storage"):
            self.assertIn(tok, md)
        self.assertEqual(m.render_control_accounting({"corners": []}), [])


class WidePool(unittest.TestCase):
    def test_two_or_fewer_jobs_is_the_shared_fan_out(self):
        with mock.patch.object(m.sim_common, "fan_out", return_value=[{"unit": 1}]) as fo:
            self.assertEqual(m._fan_out_mc(lambda u: {"unit": u}, [1], 2), [{"unit": 1}])
            fo.assert_called_once()

    def test_a_wide_pool_keeps_order_and_records_an_exception(self):
        def fn(u):
            if u == 2:
                raise RuntimeError("boom")
            return {"unit": u}
        with mock.patch.object(m.sim_common, "fan_out") as fo:
            got = m._fan_out_mc(fn, [1, 2, 3], 8)
        self.assertFalse(fo.called)
        self.assertEqual([g.get("unit") for g in got], [1, None, 3])
        self.assertIn("boom", got[1]["error"])

    def test_the_cap_is_eight(self):
        with mock.patch.object(m.concurrent.futures.ThreadPoolExecutor, "__init__", return_value=None) as init:
            try:
                with m.concurrent.futures.ThreadPoolExecutor(max_workers=0):
                    pass
            except Exception:  # noqa: BLE001 -- the pool is not exercised, only its requested width
                pass
        src = m.__dict__["_fan_out_mc"].__code__.co_names
        self.assertIn("MC_SUBMIT_JOBS_CAP", src)


class RetryKeepsTheBoundCampaign(unittest.TestCase):
    """`--retry-failed` resubmits what run.json bound, not what the retry's command line says."""

    def args(self, **kw):
        base = dict(retry_failed=True, axis="main", variant=None, jobs=2, wait_for_capacity=0, mc_process=None,
                    mc_seed=None, mc_n=None, mc_control_scale=None, mc_control_seed=None, mc_control_n=None)
        return argparse.Namespace(**{**base, **kw})

    def bound(self):
        man, mc, mc_c = effective()

        def requests(block):
            return [{"process": p, "temperature_c": t, "seed_offset": o, "seed": m.mc_request_seed(block, o),
                     "n": block["n_per_corner"]} for p, t, o in m.mc_units(man, block)]

        return man, {"axis": "mc", "monte_carlo": {
            "process_override": list(PROCS), "seed_override": Plan.SEED, "n_override": Plan.N,
            "save_vectors": list(m.MC_SAVE_VECTORS), "vary": mc["vary"], "requests": requests(mc),
            "control": {**control_block_run_json_shape(), "requests": requests(mc_c)}}}

    def retry(self, args):
        man, bound = self.bound()
        sent = []

        def submit(unit, variant, head, mc, man_, run_dir, wait, population="nominal", save_vectors=None):
            sent.append((population, unit[0], unit[1], m.mc_request_seed(mc, unit[2]), mc["n_per_corner"],
                         mc.get("mismatch_scale") if population == "control" else None, save_vectors))
            return {"process": unit[0], "temperature_c": unit[1], "population": population, "status": "pass"}

        failed = ("mc_tt_-40c", "mc-control_ff_27c")
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(m, "submit_mc", side_effect=submit), \
             mock.patch.object(m, "tb_netlist_head", return_value="*"), \
             mock.patch.object(m, "needs_retry", side_effect=lambda rep: rep.parent.name in failed), \
             mock.patch.object(m.sim_common, "klt_version", return_value="klt test"):
            run_dir = Path(td)
            (run_dir / "run.json").write_text(json.dumps(bound))
            m._run_locked(args, man, None, {"sha": "abc", "dirty": False}, None, None, "demo", run_dir, datetime(2026, 1, 1))
        return sent

    def test_a_retry_without_the_original_flags_submits_the_bound_requests(self):
        vectors = list(m.MC_SAVE_VECTORS)
        self.assertEqual(self.retry(self.args()), [
            ("nominal", "tt", -40, 20270102, 1000, None, vectors),
            ("control", "ff", 27, 20271109, 200, 2.5, vectors)])

    def test_repeating_the_original_flags_is_accepted(self):
        args = self.args(mc_process=list(PROCS), mc_seed=Plan.SEED, mc_n=Plan.N, mc_control_scale=2.5,
                         mc_control_seed=Plan.CONTROL_SEED, mc_control_n=Plan.CONTROL_N)
        self.assertEqual(len(self.retry(args)), 2)

    def test_a_conflicting_flag_is_refused_before_anything_is_submitted(self):
        for kw in ({"mc_n": 20}, {"mc_seed": 20261115}, {"mc_process": ["tt"]}, {"mc_control_scale": 3.0},
                   {"mc_control_seed": 1}, {"mc_control_n": 20}):
            with self.subTest(**kw), mock.patch.object(m, "submit_mc") as sub:
                with self.assertRaises(SystemExit):
                    self.retry(self.args(**kw))
                sub.assert_not_called()


class InterruptedControlLessRun(unittest.TestCase):
    """A `--retry-failed` of a control-less mc run whose fan-out was interrupted (issue #756).

    Its plan (sections, per-corner seeds, N, saved vectors) is bound in run.json BEFORE the run's first request is
    submitted, so the retry resubmits from the bound plan and never from the manifest defaults; a run that holds
    submitted work but no run.json has no plan to retry and is refused before anything is submitted.  Everything
    goes through the public entry point (`cmd_run`) with the fleet boundary (`submit_prepared`) mocked."""

    SEED, N = 20270101, 1000
    WIDE = dict(mc_process=["tt"], mc_seed=SEED, mc_n=N)

    def args(self, run_id, **kw):
        base = dict(run_id=run_id, retry_failed=False, replay_record=None, axis="main", variant=None, jobs=1,
                    wait_for_capacity=0, allow_dirty=True, mc_process=None, mc_seed=None, mc_n=None,
                    mc_control_scale=None, mc_control_seed=None, mc_control_n=None)
        return argparse.Namespace(**{**base, **kw})

    def env(self, td):
        st = ExitStack()
        for ctx in (mock.patch.object(m, "BUILD", Path(td)), mock.patch.object(m.evidence_store, "preflight_or_exit"),
                    mock.patch.object(m.cr, "load_pin", return_value={}), mock.patch.object(m.cr, "resolve_pdk", return_value={}),
                    mock.patch.object(m.cr, "git_state", return_value={"sha": "abc", "dirty": False}),
                    mock.patch.object(m.sim_common, "klt_version", return_value="0.0.0-test"),
                    mock.patch.object(m, "tb_netlist_head", return_value="*")):
            st.enter_context(ctx)
        return st

    def fleet(self, sent, die_inside=None):
        """A `submit_prepared` stand-in: records what each request would have carried.  For the `die_inside`-th submit
        it leaves what a client killed inside the klt call leaves -- the request in place under a `submitting`
        receipt, no report -- and raises as that client does; a later request is never reached."""
        def submit_prepared(d, netlist, request, submit_msg, done_label, *a, **kw):
            if die_inside is not None and len(sent) + 1 > die_inside:
                raise KeyboardInterrupt
            sent.append({"dir": f"{d.parent.name}/{d.name}", "monte_carlo": dict(request.get("monte_carlo") or {}),
                         "save_vectors": request["options"].get("save_vectors"), "bound": (d.parent.parent / "run.json").is_file()})
            d.mkdir(parents=True, exist_ok=True)
            (d / "netlist.spice").write_text(netlist)
            (d / "request.json").write_text(json.dumps(request))
            if die_inside == len(sent):
                (d / "submission.json").write_text(json.dumps({"outcome": "submitting"}))
                raise KeyboardInterrupt
            (d / "submission.json").write_text(json.dumps({"outcome": "returned", "exit": 0}))
            (d / "report.json").write_text(json.dumps({"corners": [{"status": "pass"}]}))
            return {"exit": 0, "status": "pass"}
        return submit_prepared

    def interrupted(self, td, **flags):
        """A control-less `run --axis mc` with `flags` whose client dies inside its second submit: what it sent."""
        sent = []
        with self.env(td), mock.patch.object(m.sim_common, "submit_prepared", side_effect=self.fleet(sent, 2)), \
                self.assertRaises(KeyboardInterrupt):
            m.cmd_run(self.args("demo", axis="mc", **flags))
        return sent

    def retry(self, td, **flags):
        """`run --retry-failed --run-id demo` with `flags`: what it sent."""
        sent = []
        with self.env(td), mock.patch.object(m.sim_common, "submit_prepared", side_effect=self.fleet(sent)):
            m.cmd_run(self.args("demo", retry_failed=True, **flags))
        return sent

    def plan(self, sent):
        return [(s["dir"], s["monte_carlo"]["n"], s["monte_carlo"]["seed"], s["save_vectors"]) for s in sent]

    def refused(self, td, run_id="demo", man=None, **flags):
        """`cmd_run` refuses the retry: its message, with nothing submitted (`man` stands in for a drifted manifest)."""
        with self.env(td) as st, mock.patch.object(m.sim_common, "submit_prepared", side_effect=self.fleet([])) as sub:
            if man is not None:
                st.enter_context(mock.patch.object(m.sim_common, "load_manifest", return_value=man))
            with self.assertRaises(SystemExit) as cm:
                m.cmd_run(self.args(run_id, retry_failed=True, **flags))
        sub.assert_not_called()
        return str(cm.exception)

    def test_the_plan_is_bound_before_the_first_submit(self):
        vectors = list(m.MC_SAVE_VECTORS)
        with tempfile.TemporaryDirectory() as td:
            first = self.interrupted(td, **self.WIDE)
            run_dir = Path(td) / "demo"
            self.assertEqual([s["bound"] for s in first], [True, True])  # one returned, one in flight when the client died
            self.assertEqual(self.plan(first), [("real-bias-core/mc_tt_-40c", 1000, 20270102, vectors),
                                                ("real-bias-core/mc_tt_27c", 1000, 20270103, vectors)])
            self.assertEqual(sorted(p.name for p in (run_dir / "real-bias-core").iterdir()), ["mc_tt_-40c", "mc_tt_27c"])
            self.assertFalse(m.mc_dir(run_dir, "real-bias-core", "tt", 125).exists())  # the third request was never reached
            bound = json.loads((run_dir / "run.json").read_text())
            self.assertEqual((bound["axis"], bound["monte_carlo"]["n_per_corner"], bound["monte_carlo"]["seed"],
                              bound["monte_carlo"]["process_override"], bound["monte_carlo"]["save_vectors"]),
                             ("mc", 1000, self.SEED, ["tt"], vectors))
            self.assertEqual([r["seed"] for r in bound["monte_carlo"]["requests"]], [20270102, 20270103, 20270104])
            self.assertNotIn("control", bound["monte_carlo"])
            self.assertNotIn("submit_results", bound)  # the fan-out never finished

    def test_the_retry_resubmits_the_bound_plan_with_every_override_omitted(self):
        vectors = list(m.MC_SAVE_VECTORS)
        for ax in (None, "mc"):  # the retry names the axis, or leaves it to the run's own
            with self.subTest(axis=ax), tempfile.TemporaryDirectory() as td:
                self.interrupted(td, **self.WIDE)
                second = self.retry(td, **({"axis": ax} if ax else {}))
                # the returned request is left alone; the in-flight and the unreached ones go again as first planned
                self.assertEqual(self.plan(second), [("real-bias-core/mc_tt_27c", 1000, 20270103, vectors),
                                                     ("real-bias-core/mc_tt_125c", 1000, 20270104, vectors)])
                self.assertEqual([s["bound"] for s in second], [True, True])

    def test_a_default_control_less_run_is_bound_too_and_its_retry_saves_no_vectors(self):
        with tempfile.TemporaryDirectory() as td:
            first = self.interrupted(td)
            self.assertEqual([s["bound"] for s in first], [True, True])
            self.assertEqual(self.plan(first), [("real-bias-core/mc_tt_-40c", 20, 20261115, None),
                                                ("real-bias-core/mc_tt_27c", 20, 20261116, None)])
            self.assertNotIn("save_vectors", json.loads((Path(td) / "demo" / "run.json").read_text())["monte_carlo"])
            self.assertEqual(self.plan(self.retry(td)), [
                ("real-bias-core/mc_tt_27c", 20, 20261116, None), ("real-bias-core/mc_tt_125c", 20, 20261117, None),
                ("real-bias-core/mc_ss_-40c", 20, 20261118, None), ("real-bias-core/mc_ss_27c", 20, 20261119, None),
                ("real-bias-core/mc_ss_125c", 20, 20261120, None)])

    def test_a_conflicting_override_on_the_retry_is_refused_before_anything_is_submitted(self):
        for flag in ({"mc_n": 20}, {"mc_seed": 20261114}, {"mc_process": ["tt", "ss"]}):
            with self.subTest(**flag), tempfile.TemporaryDirectory() as td:
                self.interrupted(td, **self.WIDE)
                self.assertIn("conflicts with the bound run", self.refused(td, axis="mc", **flag))

    def test_a_plan_the_manifest_no_longer_derives_is_refused_before_anything_is_submitted(self):
        with tempfile.TemporaryDirectory() as td:
            self.interrupted(td, **self.WIDE)
            man = json.loads(json.dumps(m.sim_common.load_manifest(m.MANIFEST)))
            man["monte_carlo"]["temperature_c"].append(85)
            self.assertIn("no longer derives", self.refused(td, axis="mc", man=man))

    def test_a_run_with_submitted_work_and_no_run_json_is_refused(self):
        """A run from before the plan was bound: its retry cannot know what it planned, so it submits nothing."""
        for ax in (None, "mc"):  # the CLI default would submit the main axis under this run id; --axis mc the defaults
            with self.subTest(axis=ax), tempfile.TemporaryDirectory() as td:
                run_dir = Path(td) / "legacy"
                d = m.mc_dir(run_dir, "real-bias-core", "tt", -40)
                d.mkdir(parents=True)
                (d / "request.json").write_text(json.dumps({"corners": {"process": ["tt_mm"], "temperature_c": [-40]},
                                                            "monte_carlo": {"n": 1000, "seed": 20270102, "vary": "mismatch"}}))
                (d / "submission.json").write_text(json.dumps({"outcome": "submitting"}))

                def on_disk():
                    return sorted(str(p.relative_to(run_dir)) for p in run_dir.rglob("*") if p.name != m.sim_common.RUN_LOCK_NAME)
                before = on_disk()
                self.assertIn("no run.json", self.refused(td, "legacy", **({"axis": ax} if ax else {})))
                self.assertEqual(on_disk(), before)

    def test_a_run_holding_only_netlisting_scratch_is_refused(self):
        """Netlisted (or interrupted inside `klt netlist`) before the plan was bound: no request directory says which
        axis it was, so the CLI's default axis must not stand in for it."""
        for ax in (None, "mc"):
            for scratch in ("tb", "retry/tb"):
                with self.subTest(axis=ax, scratch=scratch), tempfile.TemporaryDirectory() as td:
                    (Path(td) / "legacy" / scratch / "tb_por_comparator_thresholds_realbias").mkdir(parents=True)
                    self.assertIn("no run.json", self.refused(td, "legacy", **({"axis": ax} if ax else {})))


class FailedRelease(unittest.TestCase):
    def draw(self, up, state):
        return {"valid": False, "reason": "NO_RESULT (no_transition)",
                "extract": {"up": {"result": up, "state_throughout": state}}}

    def test_only_a_rising_sweep_that_stayed_low_counts(self):
        samples = [self.draw("no_transition", "low"), self.draw("edge", None), self.draw("no_transition", "high"),
                   self.draw("multiple_transitions", None)]
        acc = m.draw_accounting({"samples": samples}, 4)
        self.assertEqual((acc["failed_release"], acc["excluded_other"]), (1, 3))

    def test_a_release_with_no_falling_edge_is_not_a_failed_release(self):
        w = m.tx.synth(2.60, 0.5)  # released on the way up, still high on the way down
        ex = m.tx.analyze(w)
        self.assertEqual((ex["up"]["result"], ex["down"]["result"]), ("edge", "no_transition"))
        self.assertFalse(m.is_failed_release({"extract": ex}))
        self.assertTrue(m.is_failed_release({"extract": m.tx.analyze(m.tx.synth(2.6, 2.45, flat=True))}))


class PerDrawCsv(unittest.TestCase):
    def test_a_compact_valid_draw_keeps_its_measurements_in_the_csv(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "samples.csv"
            m.mc_per_sample_csv(p, [{"sample": 0, "valid": True, "vup": 2.7, "vdn": 2.55, "hys": 0.15}], "tt", 27)
            row = next(csv.DictReader(p.open()))
        self.assertEqual((row["vpor_up_v"], row["vpor_down_v"], row["hysteresis_v"]), ("2.7", "2.55", "0.15"))


class LegacySubmitProvenance(unittest.TestCase):
    def test_a_run_level_stamp_is_found_for_both_populations(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            man = m.sim_common.load_manifest(m.MANIFEST)
            (root / "run.json").write_text(json.dumps({"git": {"sha": "abc123", "dirty": False}, "submit_results": [
                {"process": "tt", "temperature_c": -40, "status": "pass"},
                {"process": "tt", "temperature_c": -40, "population": "control", "status": "pass"}]}))
            stamps = m.submit_git_by_key(root, m._mc_submit_git_key)
            mc = m.mc_effective(man, {"process_override": ["tt"]})
            mc_c = m.mc_control_effective(mc, {"mismatch_scale": 2.5, "seed": Plan.CONTROL_SEED, "n": 4})
            for pop, block in (("nominal", mc), ("control", mc_c)):
                rq, _, _ = m.mc_corner_request("tt", -40, 1, block, "real-bias-core", root, man, root / "corners",
                                               population=pop, submit_git=stamps)
                self.assertEqual(rq["submit_git"], "abc123 (clean)", pop)


class SubmitKey(unittest.TestCase):
    def test_the_population_separates_a_control_result_from_its_nominal_twin(self):
        n = m.submit_result_key({"variant": "v", "process": "tt", "temperature_c": 27})
        c = m.submit_result_key({"variant": "v", "process": "tt", "temperature_c": 27, "population": "control"})
        self.assertNotEqual(n, c)
        self.assertEqual(m._mc_submit_git_key({"process": "tt", "temperature_c": 27}), "mc_tt_27c")
        self.assertEqual(m._mc_submit_git_key({"process": "tt", "temperature_c": 27, "population": "control"}), "mc-control_tt_27c")
        self.assertIsNone(m._mc_submit_git_key({"variant": "real-bias-core", "tag": "r100"}))


if __name__ == "__main__":
    unittest.main(verbosity=1)
