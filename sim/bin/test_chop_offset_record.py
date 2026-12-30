#!/usr/bin/env python3
"""Contract tests for the chopped-offset runner's grading, resume and provenance paths (issue #461).

Synthetic data only -- no SPICE, no PDK, no fleet.  Each class pins one of the defects review found in
`sim/temp-core-chop-offset/run_chop_offset.py`:

  * resumes must not mix mismatch draws (seed / n / revision change, retained request vs requested one)
    and A/B request pairs must be draw-identical before anything is graded;
  * partial campaigns must grade and render (no KeyError, no NaN picked as the worst case);
  * the clocked workers' job ids, engines and PDK stamps feed the record's fleet provenance;
  * the cancellation ratio uses the same valid ids and temperature and BOTH phase variances, and the
    chi-square interval for sigma is computed, not hard-coded.

Run: python3 -I sim/bin/test_chop_offset_record.py
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for _d in ("sim/temp-core-accuracy-mc", "sim/temp-core-chop-offset", "sim/bin"):
    sys.path.insert(0, str(REPO_ROOT / _d))

import run_chop_offset as rco  # noqa: E402

m = rco.m
G = rco.DR007_SENSITIVITY
PIN = {"open_pdks_commit": "c" * 40}


# ---------------------------------------------------------------- synthetic readings
def reading(ptat_mv_in, nom=0.8):
    """A per-sample value dict whose input-referred residual vs `nom` is `ptat_mv_in` mV at every temperature."""
    v = {}
    for t in m.TEMPS:
        g = m.tagT(t)
        v[f"ptat_{g}"] = nom + 1e-3 * t + ptat_mv_in * G / 1e3  # guard-clean, PTAT monotonic in T
        v[f"ctat_{g}"] = 0.7
        v[f"isup_{g}"] = -1e-6
        v[f"na_{g}"] = 0.6
        v[f"nb_{g}"] = 0.6
    return v


def nominal_val(nom=0.8):
    return reading(0.0, nom)


def ents_for(corner, ra, rb, *, nominal=True):
    """({phase: amp ent}, {phase: nominal ent}) with samples 1..n at one corner; ra/rb are residuals in mV."""
    amp = {ph: {"corners": {corner: {i + 1: reading(r) for i, r in enumerate(rs)}}} for ph, rs in (("a", ra), ("b", rb))}
    nom = {ph: {"corners": {corner: {None: nominal_val()}} if nominal else {}} for ph in ("a", "b")}
    return amp, nom


def merge(*pairs):
    amp = {ph: {"corners": {}} for ph in ("a", "b")}
    nom = {ph: {"corners": {}} for ph in ("a", "b")}
    for a, n in pairs:
        for ph in ("a", "b"):
            amp[ph]["corners"].update(a[ph]["corners"])
            nom[ph]["corners"].update(n[ph]["corners"])
    return amp, nom


class Statistics(unittest.TestCase):
    def test_sigma_interval_n100(self):
        lo, hi = rco.sigma_interval(100)
        self.assertAlmostEqual(lo, 0.878, places=2)
        self.assertAlmostEqual(hi, 1.162, places=2)
        # the old hard-coded factors are not the interval at n = 100
        self.assertGreater(abs(lo - 0.76), 0.1)
        self.assertGreater(abs(hi - 1.43), 0.2)

    def test_sigma_interval_degenerate(self):
        self.assertTrue(all(math.isnan(x) for x in rco.sigma_interval(1)))

    def test_uncorrelated_unequal_phases_are_not_cancellation(self):
        # the four equally weighted combinations of A = +-2, B = +-1: zero correlation.  The retired test (paired sd
        # over phase-A sd) read 0.559 < 0.707 here; the same-ids, both-variances ratio is exactly 1.
        ra = [2, 2, -2, -2]
        rb = [1, -1, 1, -1]
        amp, nom = ents_for(("tt", 3.3), ra, rb)
        cs = rco.pair_phases(amp, nom)[("tt", 3.3)]
        c = rco.pair_cancellation(cs)
        for t in m.TEMPS:
            self.assertAlmostEqual(c[t]["ratio"], 1.0, places=9)
            self.assertAlmostEqual(c[t]["sd_pair"] / c[t]["sd_a"], 0.559, places=3)  # what the old test would have said
        self.assertGreaterEqual(rco.grade_static(amp, nom)["cancellation"]["worst_ratio"], rco.PAIRING_FACTOR_LIMIT)

    def test_same_draw_cancels(self):
        ra = [2, -1, 3, -2, 1]
        amp, nom = ents_for(("tt", 3.3), ra, [-x for x in ra])
        g = rco.grade_static(amp, nom)
        self.assertLess(g["cancellation"]["worst_ratio"], 1e-9)
        self.assertLess(g["cancellation"]["worst_ratio"], rco.PAIRING_FACTOR_LIMIT)

    def test_cancellation_uses_the_same_valid_ids(self):
        # sample 5 is invalid in phase B: it must drop out of BOTH phases' variances
        ra, rb = [2, -1, 3, -2, 100], [-2, 1, -3, 2, 0]
        amp, nom = ents_for(("tt", 3.3), ra, rb)
        amp["b"]["corners"][("tt", 3.3)][5]["_error"] = "x"
        cs = rco.pair_phases(amp, nom)[("tt", 3.3)]
        self.assertEqual(sorted(cs["pairs"]), [1, 2, 3, 4])
        c = rco.pair_cancellation(cs)[27]
        self.assertEqual(c["n"], 4)
        self.assertLess(c["ratio"], 1e-9)  # the outlier 100 is not in the sample


class PartialCampaigns(unittest.TestCase):
    def test_no_tt_corner(self):
        amp, nom = ents_for(("fs", 2.97), [1, -1, 2, -2], [-1, 1, -2, 2])
        g = rco.grade_static(amp, nom)  # was KeyError: ('tt', 3.3) in cmd_record
        h = g["headline"]
        self.assertIsNotNone(h)
        self.assertIsNone(h["tt_sd"])
        self.assertIsNone(h["tt_k3sd"])
        self.assertIn("tt_3.30V", g["corners_without_pairs"])
        self.assertNotIn("fs_2.97V", g["corners_without_pairs"])

    def test_nan_sd_is_never_the_worst(self):
        # ff has ONE valid pair (sd undefined), tt has three: the headline must come from tt and be finite
        a1, n1 = ents_for(("ff", 3.3), [0.5], [-0.5])
        a2, n2 = ents_for(("tt", 3.3), [1, -1, 2], [-1, 1, -2])
        g = rco.grade_static(*merge((a1, n1), (a2, n2)))
        h = g["headline"]
        self.assertEqual(h["worst_sd"]["corner"], "tt_3.30V")
        self.assertTrue(math.isfinite(h["worst_sd"]["value"]))
        self.assertIsNone(g["per_corner"][("ff", 3.3)]["worst_sd"])
        self.assertIsNotNone(g["per_corner"][("ff", 3.3)]["worst_mean"])

    def test_nothing_gradeable(self):
        amp, nom = ents_for(("tt", 3.3), [1], [-1])  # one pair: no sd anywhere
        g = rco.grade_static(amp, nom)
        self.assertIsNone(g["headline"])
        self.assertEqual(g["cancellation"]["rows"], [])

    def test_missing_nominal(self):
        amp, nom = ents_for(("tt", 3.3), [1, 2, 3], [-1, -2, -3], nominal=False)
        g = rco.grade_static(amp, nom)
        self.assertIsNone(g["headline"])

    def _rec(self, **over):
        amp, nom = ents_for(("fs", 2.97), [1, -1, 2, -2], [-1, 1, -2, 2])
        g = rco.grade_static(amp, nom)
        ctrl = None
        rec = {"record_id": "20260101-000000-abcd1234", "n_per_corner": 4, "seed": 1, "n_tran": 2,
               "headline_static": g["headline"], "cancellation": g["cancellation"],
               "per_corner": {f"{k[0]}_{k[1]:.2f}V": v for k, v in g["per_corner"].items()},
               "nominal_bad_corners": [], "corners_without_pairs": g["corners_without_pairs"],
               "none_control": {"a": ctrl, "b": ctrl}, "transient": {},
               "comparison": {"worst_static_sd_mV": g["headline"]["worst_sd"]["value"], "worst_transient_sd_mV": None,
                              "static_worst_point": "fs / 2.97 V / -40 C", "transient_covers_static_worst": False},
               "not_run_units": [], "git": {"sha": "abcd1234", "dirty": False}, "graded_at_git": {"sha": "abcd1234", "dirty": False},
               "run_id": "r", "klt": "klt 0", "backend": "batch", "fleet_jobs": {},
               "provenance": {"fleet_engine": "ngspice-47", "fleet_pdk": "unknown", "fleet_pdk_jobs": 0, "fleet_pdk_reporting": 0,
                              "fleet_matches_pin": "not-reported"},
               "pdk": {"variant": "sky130A", "installed_commit": "c" * 40, "matches_pin": True, "pin": PIN},
               "links": {"artifact_manifest": "", "artifact_summary": ""}, "author": "x", "timestamp": "2026-01-01T00:00:00Z"}
        rec.update(over)
        return rec

    def render(self, rec):
        try:
            return rco.render_md(rec)
        except KeyError as err:  # the shape the review hit: 'not_run'
            self.fail(f"render_md raised KeyError {err}")

    def test_render_with_not_run_units(self):
        md = self.render(self._rec(not_run_units=["b/amp/tt", "tran/fs_2.97v_-40c/amp"]))
        self.assertIn("b/amp/tt", md)
        self.assertIn("tran/fs_2.97v_-40c/amp", md)
        self.assertIn("tt_3.30V", md)  # the corners with no valid pair are enumerated

    def test_render_flags_uncovered_static_worst_point(self):
        stats = {"n": 2, "mean": 0.0, "sd": 0.01, "k3sd": 0.03, "max_abs": 0.02}
        tr = {"tt_3.30V_27C": {"resid_stats": stats, "ptat_pp_stats": stats, "ctat_pp_stats": stats,
                               "nom_ptat_pp_mV": 1.0, "nom_ctat_pp_mV": 1.0}}
        md = self.render(self._rec(transient=tr)).replace("**", "")
        self.assertIn("does NOT cover", md)
        cmp_ = {**self._rec()["comparison"], "transient_covers_static_worst": True, "worst_transient_sd_mV": 0.01}
        md = self.render(self._rec(transient=tr, comparison=cmp_)).replace("**", "")
        self.assertIn("covers it", md)

    def test_legacy_twin_still_renders(self):
        legacy = {"rows": [{"corner": "tt_3.30V", "single_sd": 1.0, "paired_sd": 0.5, "ratio": 0.5}], "worst_ratio": 0.5}
        md = self.render(self._rec(cancellation=legacy))
        self.assertIn("LEGACY", md)
        # the legacy statistic passes no judgement on pairing, and claims nothing its CSV does not hold
        for claim in ("so the phases carry", "independent-draw value", "empirical cross-check.", "both phases' raw readings"):
            self.assertNotIn(claim, md)
        self.assertIn("No pass or fail", md)

    def test_render_without_headline(self):
        md = self.render(self._rec(headline_static=None, cancellation={"rows": [], "worst_ratio": None}))
        self.assertIn("NOT AVAILABLE", md)

    def test_render_interval_is_computed(self):
        md = self.render(self._rec())
        lo, hi = rco.sigma_interval(4)
        self.assertIn(f"{lo:.3f} to {hi:.3f} times", md)
        self.assertNotIn("-24%", md)
        self.assertNotIn("+43%", md)

    def test_missing_units_enumerates_process_sections(self):
        ents = {ph: {t: {"report": {"x": 1}, "missing_procs": []} for t in rco.TERMS} for ph in rco.PHASES}
        ents["b"]["amp"]["missing_procs"] = ["tt", "ff"]
        ents["a"]["nominal"]["report"] = None
        tran = {("fs", 2.97, -40.0): {"nominal": {"report": {"remote": {}, "engine": "47"}}, "amp": {"report": None}}}
        got = rco.missing_units(ents, tran)
        self.assertEqual(sorted(got), sorted(["a/nominal", "b/amp/tt", "b/amp/ff", "tran/fs_2.97v_-40c/amp"]))


class ResumeAndPairIdentity(unittest.TestCase):
    def _unit(self, d, seed=11, n=100, deck=None, ids=None, ck=("2.5", "0", "0", "2.5"), phase="a"):
        d.mkdir(parents=True, exist_ok=True)
        req = {"corners": {"process": ["tt_mm"]}, "analysis": {"kind": "dc"}, "measurements": [],
               "monte_carlo": {"n": n, "seed": seed, "vary": "mismatch"}, "models": {"pdk": "sky130A"}}
        (d / "request.json").write_text(json.dumps(req))
        text = deck or (f"* generated (phase={phase})\nXDUT a b\nVCKA CHA 0 {ck[0]}\nVCKAB CHAB 0 {ck[1]}\n"
                        f"VCKB CHB 0 {ck[2]}\nVCKBB CHBB 0 {ck[3]}\n.end\n")
        (d / "netlist.spice").write_text(text)
        ids = ids or [f"tt_mm/3.30V/27C/mc{i}" for i in range(1, n + 1)]
        (d / "report.json").write_text(json.dumps({"corners": [{"corner_id": c, "status": "ok", "measurements": []} for c in ids]}))
        return req

    def _pair(self, root, **b):
        self._unit(rco.dc_dir(root, "a", "amp", "tt"), n=3, phase="a")
        kw = {"n": 3, "ck": ("0", "2.5", "2.5", "0"), "phase": "b"}
        kw.update(b)
        self._unit(rco.dc_dir(root, "b", "amp", "tt"), **kw)

    def test_matching_pair_is_clean(self):
        with tempfile.TemporaryDirectory() as td:
            self._pair(Path(td))
            self.assertEqual(rco.pair_identity_problems(Path(td), procs=["tt"]), [])

    def test_seed_change_between_phases(self):
        with tempfile.TemporaryDirectory() as td:
            self._pair(Path(td), seed=12)  # phase B resumed at another seed
            probs = rco.pair_identity_problems(Path(td), procs=["tt"])
            self.assertTrue(any("requests differ" in p for p in probs), probs)

    def test_sample_count_change(self):
        with tempfile.TemporaryDirectory() as td:
            self._pair(Path(td), n=4)
            self.assertTrue(rco.pair_identity_problems(Path(td), procs=["tt"]))

    def test_corner_order_change(self):
        with tempfile.TemporaryDirectory() as td:
            self._pair(Path(td), ids=["tt_mm/3.30V/27C/mc2", "tt_mm/3.30V/27C/mc1", "tt_mm/3.30V/27C/mc3"])
            probs = rco.pair_identity_problems(Path(td), procs=["tt"])
            self.assertTrue(any("corner ids" in p for p in probs), probs)

    def test_device_identity_change(self):
        with tempfile.TemporaryDirectory() as td:
            self._pair(Path(td), deck="* generated (phase=b)\nXDUT a b c\nVCKA CHA 0 0\nVCKAB CHAB 0 2.5\nVCKB CHB 0 2.5\nVCKBB CHBB 0 0\n.end\n")
            probs = rco.pair_identity_problems(Path(td), procs=["tt"])
            self.assertTrue(any("device identity" in p for p in probs), probs)

    def test_stale_reason_detects_changed_seed_and_deck(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            req = self._unit(d, seed=11, n=3)
            deck = (d / "netlist.spice").read_text()
            self.assertIsNone(rco.stale_reason(d, req, deck))
            newer = {**req, "monte_carlo": {**req["monte_carlo"], "seed": 12}}
            why = rco.stale_reason(d, newer, deck)
            self.assertIn("monte_carlo", why)
            self.assertIn("seed", why)
            self.assertIn("deck", rco.stale_reason(d, req, deck + "* changed\n"))
            (d / "request.json").unlink()
            self.assertIn("no readable request.json", rco.stale_reason(d, req, deck))

    def test_resume_conflicts(self):
        base = {"variant": "chop-degen", "n": 100, "seed": 11, "n_tran": 8, "git": {"sha": "aaa"}}
        self.assertEqual(rco.resume_conflicts(base, dict(base)), [])
        bad = rco.resume_conflicts(base, {**base, "seed": 12})
        self.assertTrue(any(b.startswith("seed") for b in bad))
        self.assertTrue(rco.resume_conflicts(base, {**base, "n": 50}))
        self.assertTrue(any("git sha" in b for b in rco.resume_conflicts(base, {**base, "git": {"sha": "bbb"}})))


def tran_raw_pt(nom_ok, samples):
    """One load_tran()-shaped point: `samples` = list of ptat_avg offsets (None = unextractable)."""
    nom = {"ptat_avg": 0.8, "ctat_avg": 0.7, "ptat_pp": 1e-3, "ctat_pp": 1e-3} if nom_ok else None
    amp = {}
    for i, x in enumerate(samples, 1):
        amp[i] = {"_error": "unextractable"} if x is None else {"ptat_avg": 0.8 + x, "ctat_avg": 0.7, "ptat_pp": 2e-3, "ctat_pp": 2e-3}
    return {"nominal": {"vals": nom, "error": None, "report": {}}, "amp": {"samples": amp, "error": None, "report": {}}}


class ClockedCoverage(unittest.TestCase):
    """Review item 2: coverage and the larger-of winner come from a finite graded clocked sd, never from a report existing."""

    def _head(self):
        return self._grade()["headline"]

    def _grade(self, corners=None):
        """fs / 2.97 V is the worst corner; the others default to the rest of the 15-corner grid."""
        corners = corners if corners is not None else [(p, v) for p in m.PROCS for v in m.SUPPLIES]
        return rco.grade_static(*merge(*(
            ents_for(c, *(([1, -1, 2, -2], [1, -1, 2, -2]) if c == ("fs", 2.97) else ([0.1, -0.1], [-0.1, 0.1])))
            for c in corners)))

    def _cmp(self, fs_samples, tt_samples=(1e-3, -1e-3, 2e-3)):
        raw = {("tt", 3.3, 27.0): tran_raw_pt(True, list(tt_samples)), ("fs", 2.97, -40.0): tran_raw_pt(True, fs_samples)}
        return rco.compare_static_transient(self._head(), rco.tran_residual_mV(raw), [])

    def test_one_valid_sample_at_worst_point_is_not_coverage(self):
        c = self._cmp([1e-3, None, None])
        self.assertFalse(c["transient_covers_static_worst"])
        self.assertFalse(c["comparison_complete"])

    def test_two_valid_samples_cover(self):
        c = self._cmp([1e-3, -1e-3, None])
        self.assertTrue(c["transient_covers_static_worst"])
        self.assertTrue(c["comparison_complete"])
        self.assertTrue(math.isfinite(c["static_worst_point_transient_sd_mV"]))

    def test_missing_tt_point_keeps_comparison_incomplete(self):
        raw = {("fs", 2.97, -40.0): tran_raw_pt(True, [1e-3, -1e-3, 2e-3])}
        c = rco.compare_static_transient(self._head(), rco.tran_residual_mV(raw), [])
        self.assertTrue(c["transient_covers_static_worst"])
        self.assertFalse(c["comparison_complete"])

    def test_partial_static_grid_keeps_comparison_open(self):
        g = self._grade([("fs", 2.97)])
        self.assertEqual(len(g["corners_without_sd"]), 14)
        raw = {("tt", 3.3, 27.0): tran_raw_pt(True, [1e-3, -1e-3]), ("fs", 2.97, -40.0): tran_raw_pt(True, [1e-3, -1e-3])}
        tran = rco.tran_residual_mV(raw)
        c = rco.compare_static_transient(g["headline"], tran, g["corners_without_sd"])
        self.assertFalse(c["comparison_complete"])
        rec = PartialCampaigns._rec(self, headline_static=g["headline"], per_corner={"fs_2.97V": PartialCampaigns._rec(self)["per_corner"]["fs_2.97V"]},
                                    comparison=c, transient={f"{k[0]}_{k[1]:.2f}V_{k[2]:g}C": v for k, v in tran.items()})
        md = rco.render_md(rec).replace("**", "")
        self.assertIn("grid-wide worst point is open", md)
        self.assertIn("covers 1 of the 15 grid corners", md)
        self.assertNotIn("the reported residual is the larger", md)

    def test_no_nominal_reference_is_not_coverage(self):
        raw = {("fs", 2.97, -40.0): tran_raw_pt(False, [1e-3, -1e-3, 2e-3])}
        self.assertFalse(rco.compare_static_transient(self._head(), rco.tran_residual_mV(raw), [])["transient_covers_static_worst"])

    def test_incomplete_comparison_renders_no_winner(self):
        c = self._cmp([1e-3, None, None])
        raw = {("fs", 2.97, -40.0): tran_raw_pt(True, [1e-3, None, None])}
        tran = rco.tran_residual_mV(raw)
        rec = PartialCampaigns._rec(self, comparison=c, transient={f"{k[0]}_{k[1]:.2f}V_{k[2]:g}C": v for k, v in tran.items()})
        md = rco.render_md(rec).replace("**", "")
        self.assertIn("INCOMPLETE", md)
        self.assertNotIn("the reported residual is the larger", md)


class SmallSampleAndIncompleteIdentity(unittest.TestCase):
    def test_sigma_interval_two_pairs(self):
        lo, hi = rco.sigma_interval(2)
        self.assertTrue(0 < lo < 1 < hi and math.isfinite(hi))

    def test_two_pair_corner_records(self):
        amp, nom = ents_for(("tt", 3.3), [1, -1], [-1, 1])
        g = rco.grade_static(amp, nom)
        md = rco.render_md(PartialCampaigns._rec(self, headline_static=g["headline"], n_per_corner=2))
        self.assertIn("95 % chi-square interval", md)

    def _unit(self, root, ph, ids, ck, probs_n=3):
        ResumeAndPairIdentity._unit(self, rco.dc_dir(root, ph, "amp", "tt"), n=probs_n, ids=ids, ck=ck, phase=ph)

    A = ("2.5", "0", "0", "2.5")
    B = ("0", "2.5", "2.5", "0")

    def test_missing_partner_is_not_an_identity_problem(self):
        ids = [f"tt_mm/3.30V/27C/mc{i}" for i in (1, 2, 3)]
        with tempfile.TemporaryDirectory() as td:
            self._unit(Path(td), "a", ids, self.A)
            self._unit(Path(td), "b", [ids[0], ids[2]], self.B)
            self.assertEqual(rco.pair_identity_problems(Path(td), procs=["tt"]), [])

    def test_identical_phase_a_decks_are_refused(self):
        ids = [f"tt_mm/3.30V/27C/mc{i}" for i in (1, 2, 3)]
        with tempfile.TemporaryDirectory() as td:
            self._unit(Path(td), "a", ids, self.A)
            self._unit(Path(td), "b", ids, self.A)
            probs = rco.pair_identity_problems(Path(td), procs=["tt"])
            self.assertTrue(any("phase B deck does not carry" in p for p in probs), probs)

    def test_report_without_readable_request_is_refused(self):
        ids = [f"tt_mm/3.30V/27C/mc{i}" for i in (1, 2, 3)]
        with tempfile.TemporaryDirectory() as td:
            self._unit(Path(td), "a", ids, self.A)
            self._unit(Path(td), "b", ids, self.B)
            (rco.dc_dir(Path(td), "b", "amp", "tt") / "request.json").unlink()
            probs = rco.pair_identity_problems(Path(td), procs=["tt"])
            self.assertTrue(any("no readable request.json" in p for p in probs), probs)


class ClockedProvenance(unittest.TestCase):
    ON_PIN = "open_pdks " + "c" * 40
    OFF_PIN = "open_pdks " + "d" * 40

    @staticmethod
    def remote(job, stamp):
        return {"job_id": job, "worker_environment": {"pdk": {"variant": "sky130A", "stamp_text": stamp}}}

    def dc_ents(self):
        rep = {"x": 1}
        return {f"{ph}/{t}": {"report": rep, "jobs": {"all": self.remote(f"dc-{ph}-{t}", self.ON_PIN)}, "engines": {"all": "47"},
                              "missing_procs": []} for ph in rco.PHASES for t in rco.TERMS}

    def tran_raw(self, stamp):
        rp = {"remote": self.remote("tran-1", stamp), "engine": "47"}
        rp2 = {"remote": self.remote("tran-2", stamp), "engine": "46"}
        return {("fs", 2.97, -40.0): {"nominal": {"report": rp}, "amp": {"report": rp2}}}

    def test_off_pin_clocked_worker_breaks_the_match(self):
        dc = self.dc_ents()
        only_dc = m.observed_provenance(dc, PIN)
        self.assertEqual(only_dc["fleet_matches_pin"], "match")  # what the old record path graded
        flat = {**dc, **rco.tran_provenance_ents(self.tran_raw(self.OFF_PIN))}
        prov = m.observed_provenance(flat, PIN)
        self.assertEqual(prov["fleet_matches_pin"], "mismatch")
        self.assertEqual(prov["fleet_pdk_jobs"], only_dc["fleet_pdk_jobs"] + 2)
        self.assertIn("ngspice-46", prov["fleet_engine"])  # the clocked worker's engine is in the set

    def test_on_pin_clocked_workers_count_as_jobs(self):
        flat = {**self.dc_ents(), **rco.tran_provenance_ents(self.tran_raw(self.ON_PIN))}
        prov = m.observed_provenance(flat, PIN)
        self.assertEqual(prov["fleet_matches_pin"], "match")
        self.assertEqual(prov["fleet_pdk_jobs"], len(self.dc_ents()) + 2)

    def test_load_tran_captures_worker_stamps(self):
        with tempfile.TemporaryDirectory() as td:
            run = Path(td)
            base = run / "tran" / "fs_2.97v_-40c"
            for term in ("nominal", "amp"):
                (base / term).mkdir(parents=True)
            env = {"engine_version": "47", "remote": self.remote("tj", self.OFF_PIN)}
            meas = [{"name": k, "value": 0.1} for k in ("ptat_avg", "ctat_avg", "ptat_pp", "ctat_pp")]
            (base / "nominal" / "report.json").write_text(json.dumps(
                {"environment": env, "corners": [{"corner_id": "fs/2.97V/-40C", "status": "ok", "measurements": meas}]}))
            (base / "amp" / "report.json").write_text(json.dumps(
                {"environment": env, "corners": [{"corner_id": "fs_mm/2.97V/-40C/mc1", "status": "ok", "measurements": meas}]}))
            ents = rco.tran_provenance_ents(rco.load_tran(run))
            self.assertEqual(sorted(ents), ["tran/fs_2.97v_-40c/amp", "tran/fs_2.97v_-40c/nominal"])
            self.assertEqual(ents["tran/fs_2.97v_-40c/amp"]["jobs"]["all"]["job_id"], "tj")


class StrictJsonTwin(unittest.TestCase):
    """Review item 2: a partial campaign's JSON twin must parse under a strict reader (Node's JSON.parse rejects `NaN`)."""

    @staticmethod
    def _strict(text):
        def refuse(tok):
            raise ValueError(f"non-standard JSON constant {tok}")
        return json.loads(text, parse_constant=refuse)

    def _partial_rec(self):
        # three valid static pairs at one corner, two valid clocked samples at tt, one at the worst point
        raw = {("tt", 3.3, 27.0): tran_raw_pt(True, [1e-3, -1e-3, None]), ("fs", 2.97, -40.0): tran_raw_pt(True, [1e-3, None, None])}
        tran = rco.tran_residual_mV(raw)
        amp, nom = ents_for(("fs", 2.97), [1, -1, 2], [-1, 1, -2])
        head = rco.grade_static(amp, nom)["headline"]
        cmp_ = rco.compare_static_transient(head, tran, [])
        rec = PartialCampaigns._rec(self, comparison=cmp_,
                                    transient={f"{k[0]}_{k[1]:.2f}V_{k[2]:g}C": v for k, v in tran.items()})
        return rec, tran

    def test_partial_campaign_twin_is_strict_json(self):
        rec, tran = self._partial_rec()
        # the case that broke: the one-sample point has an undefined sd, i.e. a NaN somewhere in the record
        self.assertIn("NaN", json.dumps(rec, default=str), "fixture no longer exercises a non-finite statistic")
        out = self._strict(m.dump_twin(rec))
        self.assertEqual(out["record_id"], rec["record_id"])

    def test_record_writer_uses_the_strict_serialiser(self):
        src = (REPO_ROOT / "sim/temp-core-chop-offset/run_chop_offset.py").read_text()
        self.assertNotIn("json.dumps(rec", src)
        self.assertIn("m.dump_twin(rec)", src)


class ResumeOutstandingJobs(unittest.TestCase):
    """A retained poll-timeout report names a job that may still run: resume attaches or waits, never resubmits."""

    def _resume(self, state):
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(rco, "BUILD", Path(td)), \
             mock.patch.object(rco.evidence_store, "preflight_or_exit"), \
             mock.patch.object(rco.cr, "git_state", return_value={"sha": "abc", "dirty": False}), \
             mock.patch.object(rco.sim_common, "klt_version", return_value="klt test"), \
             mock.patch.object(rco.sim_common, "reattach_polled", return_value=state) as attach, \
             mock.patch.object(rco.sim_common, "submit_prepared", return_value={"exit": 0, "status": "ok"}) as submit:
            run = Path(td) / "r1"
            for ph in rco.PHASES:
                rco.dc_dir(run, ph, "nominal").mkdir(parents=True)
            rco.tran_dir(run, "tt", 3.3, 27.0, "nominal").mkdir(parents=True)
            args = argparse.Namespace(allow_dirty=False, run_id="r1", resume=True, stage="both", term=["nominal"], n=4,
                                      seed=1, n_tran=2, wait_for_capacity=600, jobs=1, tran_pt=["tt,3.30,27"])
            rco.cmd_run(args)
            results = json.loads((run / "run.json").read_text())["submit_results"]
        return attach, submit, results

    def test_outstanding_job_is_not_resubmitted(self):
        for state in ("outstanding", "no-job-id"):
            attach, submit, results = self._resume(state)
            self.assertEqual(attach.call_count, 3)  # both DC phases and the clocked unit
            # only the clocked `amp` unit, which has no retained directory, is submitted
            self.assertEqual(submit.call_count, 1)
            self.assertEqual([r.get("outstanding") for r in results], [state, state, state, None])

    def test_no_poll_timeout_submits(self):
        _, submit, _ = self._resume(None)
        self.assertEqual(submit.call_count, 4)


class Defaults(unittest.TestCase):
    def test_default_clocked_points_include_observed_worst_static_point(self):
        self.assertIn(("fs", 2.97, -40), rco.TRAN_PTS_DEFAULT)
        self.assertIn(("tt", 3.30, 27), rco.TRAN_PTS_DEFAULT)
        self.assertIn(("sf", 3.30, -40), rco.TRAN_PTS_DEFAULT)

    def test_committed_record_worst_point_is_the_default(self):
        rec = max((REPO_ROOT / "sim/temp-core-chop-offset/records").glob("*.json"))  # newest: ids are timestamps
        w = json.loads(rec.read_text())["headline_static"]["worst_sd"]
        proc, supply = w["corner"].rstrip("V").split("_")
        self.assertIn((proc, float(supply), w["T"]), rco.TRAN_PTS_DEFAULT)


class DrawIdentity(unittest.TestCase):
    """Issue #865: same-draw identity is a measured verdict (sentinel readings), not a seed or label match."""

    BASE = 100

    def draws(self, tran_sent=None, b_sent=None):
        key = lambda i: ("fs", 2.97, i)  # noqa: E731
        seed = lambda i: self.BASE + i  # noqa: E731
        sent = lambda i: (0.80 + 0.005 * i, 0.82 - 0.004 * i)  # noqa: E731
        dc = {ph: {key(i): {"rndseed": seed(i), "sent": {t: sent(i) for t in m.TEMPS}} for i in range(3)} for ph in rco.PHASES}
        if b_sent:
            dc["b"][key(1)]["sent"] = {t: b_sent for t in m.TEMPS}
        tran = {("fs", 2.97, -40.0): {i: {"rndseed": seed(i), "sent": (tran_sent or {}).get(i, sent(i))} for i in range(3)}}
        return dc, tran

    def point(self, *a, **k):
        r = rco.draw_identity(*self.draws(*a, **k), self.BASE)
        return r, r["points"][("fs", 2.97, -40.0)]

    def test_matching_sentinels_establish_identity(self):
        r, p = self.point()
        self.assertTrue(r["dc_phases"]["established"])
        self.assertTrue(p["established"])

    def test_same_seed_and_label_but_different_draw_is_refused(self):
        _r, p = self.point(tran_sent={2: (0.9, 0.9)})
        self.assertFalse(p["established"])
        self.assertEqual([x["match"] for x in p["rows"]], [True, True, False])

    def test_phase_mismatch_blocks_every_point(self):
        r, p = self.point(b_sent=(0.7, 0.7))
        self.assertFalse(r["dc_phases"]["established"])
        self.assertFalse(p["established"])

    def test_sentinels_that_cannot_tell_draws_apart_prove_nothing(self):
        dc, tran = self.draws()
        for d in (*dc.values(),):
            for v in d.values():
                v["sent"] = {t: (0.8, 0.8) for t in m.TEMPS}
        for v in tran[("fs", 2.97, -40.0)].values():
            v["sent"] = (0.8, 0.8)
        self.assertFalse(rco.draw_identity(dc, tran, self.BASE)["points"][("fs", 2.97, -40.0)]["established"])

    def graded(self, dc, tran, headline):
        ident = rco.draw_identity(dc, tran, self.BASE)
        resid = {("fs", 2.97): {t: {0: 1.0, 1: 2.0, 2: 4.0} for t in m.TEMPS}}
        rows = {"rows": [{"sample": i, "valid": True, "resid_in_mV": v} for i, v in enumerate((1.0, 2.0, 3.0))]}
        return rco.matched_comparison(ident, {("fs", 2.97): {"stats": {}}}, resid,
                                      {("fs", 2.97, -40.0): rows}, headline, [], 3, 3)

    def test_unverified_static_value_never_governs_and_flags_follow_the_matched_grade(self):
        head = {"worst_sd": {"corner": "fs_2.97V", "value": 99.0, "T": -40}, "n_at_worst": 3}
        legacy = {"static_worst_point": "fs / 2.97 V / -40 C", "comparison_complete": True,
                  "transient_covers_static_worst": True, "transient_covers_tt_nominal": True}
        c = self.graded({"a": {}, "b": {}}, {}, head)  # no sentinel evidence at all
        self.assertEqual(c["static_full_grid_status"], "unverified")
        self.assertIsNone(c["governing_sd_mV"])
        flags = rco.apply_matched_verdict(legacy, c)
        self.assertFalse(flags["comparison_complete"])
        self.assertFalse(flags["transient_covers_static_worst"])
        self.assertFalse(flags["transient_covers_tt_nominal"])
        c = self.graded(*self.draws(), head)
        self.assertEqual(c["governing_sd_mV"], 99.0)
        self.assertTrue(rco.apply_matched_verdict(legacy, c)["transient_covers_static_worst"])

    def test_a_static_pair_without_sentinels_leaves_dc_pairing_unestablished(self):
        dc, tran = self.draws()
        r = rco.draw_identity(dc, tran, self.BASE, [("fs", 2.97, 0), ("fs", 2.97, 7)])
        self.assertEqual(r["dc_phases"]["n_static_pairs_unchecked"], 1)
        self.assertFalse(r["dc_phases"]["established"])

    def test_matched_comparison_uses_matched_samples_only(self):
        ident = rco.draw_identity(*self.draws(tran_sent={2: (0.9, 0.9)}), self.BASE)
        resid = {("fs", 2.97): {t: {0: 1.0, 1: 2.0, 2: 50.0} for t in m.TEMPS}}
        tran = {("fs", 2.97, -40.0): {"rows": [{"sample": i, "valid": True, "resid_in_mV": v} for i, v in enumerate((1.5, 2.5, 60.0))]}}
        c = rco.matched_comparison(ident, {("fs", 2.97): {"stats": {}}}, resid, tran, None, [], 100, 3)
        p = c["points"]["fs_2.97V_-40C"]
        self.assertEqual(p["matched_samples"], [0, 1])
        self.assertAlmostEqual(p["static"]["mean"], 1.5)
        self.assertAlmostEqual(p["clocked"]["mean"], 2.0)
        self.assertFalse(c["complete"])  # tt / 3.30 V / 27 C was never clocked


class SentinelDecks(unittest.TestCase):
    def test_every_chop_deck_and_request_carries_the_fingerprint(self):
        for deck in (rco.chop_netlist("amp", phase="a"), rco.chop_netlist("amp", tran=m.CHOP_TRAN_DEFAULT)):
            self.assertIn("XSENT0 SENT0", deck)
            self.assertIn("XSENT1 SENT1", deck)
            self.assertTrue(deck.endswith(".end\n"))
        dc = rco.build_dc_request("amp", "batch", 4, 7, (["fs"], [2.97]))
        tr = rco.build_tran_request("amp", "fs", 2.97, -40, 4, 7, 600)
        for req in (dc, tr):
            self.assertEqual(req["monte_carlo"]["seed_mode"], "sequential")
        self.assertIn("sent0", [x["name"] for x in tr["measurements"]])
        self.assertIn("sent1_m40", [x["name"] for x in dc["measurements"]])


if __name__ == "__main__":
    unittest.main()
