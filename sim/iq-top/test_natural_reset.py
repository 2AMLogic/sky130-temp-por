#!/usr/bin/env python3
"""Natural-reset por-iq (issue #618): checker, grid, campaign isolation and record.

Stdlib only, no SPICE, no PDK, no fleet, no records written. Four layers:

  checker    a naturally low trace WITHOUT the force-current vector grades `ok`; one that
             releases inside the measurement window is `unsettled` by the RESETn check alone
             (its current is constant); the historical forced-reset fixtures grade as before
             and the forced bench still refuses a trace lacking i(vrst).
  grid       the natural-reset state runs on experiment.json `natural_reset.supply_v` over the
             shared process/temperature axes; the historical 45-point grid is unchanged, and a
             run mixing the two shapes is refused a record.
  campaign   analyze_state grades a synthetic natural-reset report point by point (one bad
             waveform does not lose the matrix) and emits no force-current trace.
  record     `run --state por-iq-natural` + `record` round-trip through stand-ins for xschem,
             the fleet and the artifact store: the record is its own kind, renders through
             render_md, states the VDD choice and proposes nothing, and reads the released
             temp_core figures from the committed iq-total records.

Run: python3 -I sim/iq-top/test_natural_reset.py
"""

from __future__ import annotations

import copy
import gzip
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import iq_checker as qc  # noqa: E402
import run_iq_campaign as rc  # noqa: E402
from test_campaign_isolation import NZ, assert_cited_trace, cited_times, citing_wave  # noqa: E402

MAN = rc.sim_common.load_manifest(rc.MANIFEST)
NAT, TOP = rc.NATURAL, MAN["natural_reset"]["supply_v"][-1]
RECORDS, SELFTEST = rc.HERE / "records", rc.HERE / "selftest"  # resolved at import: NaturalRecord repoints rc.HERE


def wave_doc(wave: dict) -> dict:
    names = list(wave)
    return {"variables": [{"name": n} for n in names], "points": [[wave[n][i] for n in names] for i in range(len(wave["time"]))]}


class CheckerNaturalReset(unittest.TestCase):
    def test_naturally_low_trace_without_force_vector_is_ok(self):
        w = qc.synth(NAT, TOP)
        self.assertNotIn(qc.FORCE_VEC, w)
        g = qc.grade(w, NAT, TOP, MAN)
        self.assertEqual(g["status"], "ok")
        self.assertNotIn("contention_a", g)
        self.assertAlmostEqual(g["i_total_a"], 20e-6, delta=1e-15)
        self.assertEqual(g["subcell_a"]["temp_core"], 0.0)  # the sensor is off in reset
        self.assertEqual(g["resetn_trail_max_v"], 0.0)

    def test_release_inside_the_window_is_unsettled_by_the_resetn_check_alone(self):
        for release_at in (0.87, 0.99):  # 26.1 ms and 29.7 ms of a 30 ms run: inside 25-30 ms
            g = qc.grade(qc.synth(NAT, TOP, release_at=release_at), NAT, TOP, MAN)
            self.assertEqual(g["status"], "unsettled", release_at)
            self.assertEqual(g["unsettled_reasons"], [g["unsettled_reasons"][0]])
            self.assertIn("not asserted in natural reset", g["unsettled_reasons"][0])
            self.assertLessEqual(g["drift_rel"], 1e-12)  # the current alone would have passed
            self.assertLessEqual(g["pk_pk_rel"], 1e-12)
        self.assertEqual(qc.grade(qc.synth(NAT, TOP), NAT, TOP, MAN)["status"], "ok")

    def test_a_release_before_the_window_is_not_accepted_either(self):
        g = qc.grade(qc.synth(NAT, TOP, release_at=0.5), NAT, TOP, MAN)
        self.assertEqual(g["status"], "unsettled")
        self.assertIn("not asserted in natural reset", g["unsettled_reasons"][0])

    def test_settling_and_physicality_checks_are_retained(self):
        self.assertEqual(qc.grade(qc.synth(NAT, TOP, drift=0.5), NAT, TOP, MAN)["status"], "unsettled")
        self.assertEqual(qc.grade(qc.synth(NAT, TOP, ripple=0.05), NAT, TOP, MAN)["status"], "unsettled")
        self.assertEqual(qc.grade(qc.synth(NAT, TOP, neg=True), NAT, TOP, MAN)["status"], "non-physical-branch")
        self.assertEqual(qc.grade(qc.synth(NAT, TOP, ptat=5.0), NAT, TOP, MAN)["status"], "non-physical-branch")
        short = {k: v[:1500] for k, v in qc.synth(NAT, TOP).items()}
        self.assertEqual(qc.grade(short, NAT, TOP, MAN)["status"], "nonconverged")

    def test_historical_forced_reset_fixtures_grade_as_before(self):
        self.assertEqual(qc.grade(qc.synth(qc.FORCED), qc.FORCED, 3.3, MAN)["status"], "ok")
        self.assertEqual(qc.grade(qc.synth(qc.FORCED, drift=0.5), qc.FORCED, 3.3, MAN)["status"], "unsettled")
        self.assertEqual(qc.grade(qc.synth(qc.RELEASED), qc.RELEASED, 3.3, MAN)["status"], "ok")
        self.assertEqual(qc.grade(qc.synth(qc.RELEASED, released=False), qc.RELEASED, 3.3, MAN)["status"], "unsettled")
        # the committed fixtures, re-read from disk
        for name, state, vf, want in (("settled_constant_total", qc.RELEASED, 3.3, "ok"), ("drifting_total", qc.RELEASED, 3.3, "unsettled")):
            self.assertEqual(qc.grade(qc.load_wave(SELFTEST / f"{name}.wave.json"), state, vf, MAN)["status"], want, name)

    def test_the_force_vector_requirement_is_specific_to_the_forced_bench(self):
        noforce = {k: v for k, v in qc.synth(qc.FORCED).items() if k != qc.FORCE_VEC}
        g = qc.grade(noforce, qc.FORCED, 3.3, MAN)
        self.assertEqual(g["status"], "nonconverged")
        self.assertIn(qc.FORCE_VEC, g["reason"])
        # a natural trace that still carries the vector is graded on its RESETn, not refused
        self.assertEqual(qc.grade({**qc.synth(NAT, TOP), qc.FORCE_VEC: [0.0] * 3001}, NAT, TOP, MAN)["status"], "ok")

    def test_the_committed_natural_fixture_regrades_ok_from_disk(self):
        p = SELFTEST / "settled_constant_por_natural.wave.json"
        w = qc.load_wave(p)
        self.assertNotIn(qc.FORCE_VEC, w)
        self.assertEqual(qc.grade(w, NAT, TOP, MAN)["status"], "ok")


class NaturalGrid(unittest.TestCase):
    def test_the_natural_state_runs_on_the_in_reset_supply_axis(self):
        c = MAN["corners"]
        g = rc.grid(MAN, NAT)
        self.assertEqual(len(g), len(c["process"]) * len(c["temperature_c"]) * len(MAN["natural_reset"]["supply_v"]))
        self.assertEqual(sorted({v for _, _, v in g}), MAN["natural_reset"]["supply_v"])
        self.assertEqual(rc.grid(MAN, NAT)[0], (c["process"][0], c["temperature_c"][0], MAN["natural_reset"]["supply_v"][0]))
        # every swept point is below DR-004's provisional VPOR-up minimum
        self.assertLess(max(MAN["natural_reset"]["supply_v"]), 2.6908)

    def test_the_historical_grid_is_unchanged(self):
        self.assertEqual(rc.STATES, ["por-iq", "iq-total"])
        c = MAN["corners"]
        self.assertEqual(len(rc.grid(MAN)), 45)
        self.assertEqual(rc.grid(MAN, "por-iq"), rc.grid(MAN, "iq-total"))
        self.assertEqual(sorted({v for _, _, v in rc.grid(MAN)}), c["supply_v"])

    def test_the_request_follows_the_state(self):
        nat = rc.build_request("netlist.spice", MAN, "batch", 600, NAT)
        self.assertEqual(nat["corners"]["supply_v"]["vset"], MAN["natural_reset"]["supply_v"])
        self.assertEqual(nat["corners"]["process"], MAN["corners"]["process"])
        self.assertEqual(nat["batch"]["capacity_wait_s"], 600)
        hist = rc.build_request("netlist.spice", MAN, "batch")
        self.assertEqual(hist["corners"]["supply_v"]["vset"], MAN["corners"]["supply_v"])
        self.assertNotIn("capacity_wait_s", hist["batch"])  # the historical default: no capacity wait unless asked
        a, b = copy.deepcopy(nat), copy.deepcopy(hist)
        a["corners"].pop("supply_v"), b["corners"].pop("supply_v"), a["batch"].pop("capacity_wait_s")
        self.assertEqual(a, b)
        self.assertEqual(rc.probe_supply(MAN, NAT), TOP)
        self.assertEqual(rc.probe_supply(MAN, "iq-total"), 3.3)

    def test_a_mixed_run_is_refused_a_record(self):
        self.assertEqual(rc.run_states({"states": ["por-iq", "iq-total"]}), ["por-iq", "iq-total"])
        self.assertEqual(rc.run_states({"states": [NAT]}), [NAT])
        self.assertEqual(rc.run_states({}), ["por-iq", "iq-total"])
        for bad in ([NAT, "por-iq"], [NAT, "iq-total"], ["por-iq"]):
            with self.assertRaises(SystemExit, msg=bad):
                rc.run_states({"run_id": "x", "states": bad})

    def test_the_natural_deck_has_no_reset_clamp(self):
        self.assertNotIn("VRST", rc.build_netlist("** head\n", NAT, MAN))
        self.assertNotIn("vrst", rc.build_netlist("** head\n", NAT, MAN).lower())
        self.assertIn("xbias VDDBIAS", rc.build_netlist("** head\n", NAT, MAN))  # ammeters still inserted


class NaturalCampaignIsolation(unittest.TestCase):
    def setUp(self):
        self.man = copy.deepcopy(MAN)
        self.man["natural_reset"]["supply_v"] = [TOP]
        self.td = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.td.name)
        d = self.run_dir / NAT / rc.sim_common.rate_tag(self.man["measurement"]["rate_v_per_s"])
        d.mkdir(parents=True)
        settled, released = qc.synth(NAT, TOP, n=301), qc.synth(NAT, TOP, n=301, release_at=0.9)
        railed = qc.synth(NAT, TOP, n=301, ptat=5.0)
        ragged = wave_doc(settled)
        ragged["points"][100] = ragged["points"][100][:-1]
        corners = []
        for proc, doc in zip(("tt", "ss", "ff", "sf"), (wave_doc(settled), wave_doc(released), wave_doc(railed), ragged)):
            wp = d / f"wave_{proc}.json"
            wp.write_text(json.dumps(doc))
            corners.append({"process": proc, "temperature_c": 27, "supply_v": {"vset": TOP}, "status": "ok",
                            "measurements": [], "diagnostics": [], "artifacts": {"waveform": str(wp)}})
        (d / "report.json").write_text(json.dumps({"status": "ok", "corner_count": len(corners), "corners": corners}))

    def tearDown(self):
        self.td.cleanup()

    def test_every_point_is_graded_on_its_own_and_only_good_points_trace(self):
        traces: dict = {}
        res = rc.analyze_state(NAT, self.run_dir, self.man, traces)
        pts = res["points"]
        self.assertEqual(len(pts), len(self.man["corners"]["process"]) * 3)  # 5 processes x 3 temperatures x 1 supply
        cid = lambda p: rc.corner_id(p, 27, TOP)  # noqa: E731
        self.assertEqual(pts[cid("tt")]["status"], "ok")
        self.assertNotIn("contention_a", pts[cid("tt")])
        rel = pts[cid("ss")]
        self.assertEqual(rel["status"], "unsettled")
        self.assertTrue(any("not asserted in natural reset" in r for r in rel["unsettled_reasons"]))
        self.assertEqual(pts[cid("ff")]["status"], "non-physical-branch")
        self.assertEqual(pts[cid("sf")]["status"], "nonconverged")
        self.assertTrue(pts[cid("sf")].get("invalid_input"))
        # fs never submitted: the pre-seeded unknown, not a silent pass
        self.assertIn("NOT SUBMITTED", pts[cid("fs")]["reason"])
        self.assertEqual(set(traces[NAT]), {cid("tt"), cid("ss"), cid("ff")})
        for tr in traces[NAT].values():
            self.assertNotIn(qc.FORCE_VEC, tr)
        s = rc.summarize_natural(pts)
        self.assertEqual(s["counts"], {"ok": 1, "unsettled": 1, "non-physical-branch": 1, "nonconverged": 12})  # 11 never submitted
        self.assertEqual(s["per_supply"][f"{TOP:g}"]["counts"]["ok"], 1)
        self.assertEqual(s["resetn_trail_max_v"], 0.0)
        self.assertEqual(s["worst_corner_max"]["id"], cid("tt"))


class NaturalRecord(unittest.TestCase):
    """`run --state por-iq-natural` then `record`, through stand-ins for xschem, the fleet and the store."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.rd = self.root / "nat"
        self.meta_path = self.rd / "run.json"
        self.tag = rc.sim_common.rate_tag(MAN["measurement"]["rate_v_per_s"])
        self.enterContext(patch.object(rc, "BUILD", self.root))
        self.enterContext(patch.object(rc, "HERE", self.root))  # records/ and netlist-snapshots/ land in the temp root
        self.enterContext(patch.object(rc.evidence_store, "preflight_or_exit"))
        self.enterContext(patch.object(rc.evidence_store, "STAGE_ROOT", self.root / "stage"))
        self.enterContext(patch.object(rc.evidence_store, "store_or_exit", return_value=(None, None)))
        self.enterContext(patch.object(rc.cr, "resolve_pdk", return_value=SimpleNamespace(variant="sky130A", installed_commit="test", matches_pin=True)))
        self.enterContext(patch.object(rc.cr, "load_pin", return_value={"open_pdks_commit": "test"}))
        self.enterContext(patch.object(rc.cr, "default_author", return_value="test"))
        self.enterContext(patch.object(rc.sim_common, "klt_version", return_value="test"))
        self.enterContext(patch.object(rc.sim_common, "host_tool_versions", return_value=dict.fromkeys(["platform", "python", "ngspice", "xschem"], "test")))
        for v in MAN["natural_reset"]["supply_v"]:
            self.write_wave(self.root / f"wave-{v}.json", v)
        self.submit = self.enterContext(patch.object(rc.sim_common, "submit_request", side_effect=self.fake_submit))
        self.head = self.enterContext(patch.object(rc, "tb_netlist_head", return_value="** netlist head\n"))

    def write_wave(self, path, v, **params):
        wave = qc.synth(NAT, v, n=61, **params)
        path.write_text(json.dumps({"variables": [{"name": k} for k in wave], "points": list(zip(*wave.values()))}))

    def fake_submit(self, name, rate, run_dir, deck, req, label, points):
        d = run_dir / name / self.tag
        d.mkdir(parents=True, exist_ok=True)
        (d / "netlist.spice").write_text(deck)
        (d / "request.json").write_text(json.dumps(req))
        corners = [{"process": p, "temperature_c": t, "supply_v": {"vset": v}, "status": "ok", "runtime_s": 1.0,
                    "artifacts": {"waveform": str(self.root / f"wave-{v}.json")}, "measurements": [], "diagnostics": []}
                   for p in req["corners"]["process"] for t in req["corners"]["temperature_c"] for v in req["corners"]["supply_v"]["vset"]]
        remote = {"job_id": "klt-sim-test", "runner_klt_version": "0", "state": "done"}
        (d / "report.json").write_text(json.dumps({"status": "pass", "corner_count": len(corners), "corners": corners,
                                                   "environment": {"remote": remote, "engine": "ngspice", "engine_version": "47"}}))
        return {"status": "pass"}

    def record(self, *flags):
        self.assertEqual(rc.main(["record", "--run-id", "nat", "--author", "test", *flags]), 0)
        js = list((self.root / "records").glob("*.json"))
        self.assertEqual(len(js), 1)
        return json.loads(js[0].read_text())

    def test_run_submits_one_request_on_the_in_reset_axis_and_records_its_own_kind(self):
        self.assertEqual(rc.main(["run", "--run-id", "nat", "--state", NAT, "--allow-dirty", "--jobs", "1", "--wait-for-capacity", "600"]), 0)
        self.submit.assert_called_once()
        name, _, _, deck, req, _, points = self.submit.call_args.args
        self.assertEqual((name, points), (NAT, 75))
        self.assertEqual(req["corners"]["supply_v"]["vset"], MAN["natural_reset"]["supply_v"])
        self.assertEqual(req["batch"]["capacity_wait_s"], 600)
        self.assertNotIn("VRST", deck)
        meta = json.loads(self.meta_path.read_text())
        self.assertEqual(meta["states"], [NAT])
        self.submit.reset_mock()
        rec = self.record()
        self.submit.assert_not_called()
        self.assertEqual(rec["kind"], rc.NATURAL_KIND)
        self.assertEqual(set(rec["points"]), {NAT})
        self.assertEqual(rec["matrix"]["n_points"], 75)
        self.assertEqual(rec["matrix"]["n_ok"], 75)
        self.assertEqual(rec["condition"]["supply_v"], MAN["natural_reset"]["supply_v"])
        self.assertIsNone(rec["supersedes"])
        md = rc.render_md(rec)  # the footer contract's entry point routes on `kind`
        self.assertIn("## Ruled condition (issue #618)", md)
        self.assertIn(rec["condition"]["vdd_choice"], md)
        self.assertIn("no ceiling is proposed", md.lower())
        self.assertIn("| 2.68 V | 15 / 15 |", md)
        self.assertIn("| all | 75 / 75 |", md)
        self.assertIn("Written by `sim/iq-top/run_iq_campaign.py`.", md)
        self.assertIn("RESETn max (mV)", md)  # the per-point table carries the state evidence, not the forced bench's contention column
        self.assertNotIn("contention (uA)", md)
        self.assertNotIn("temp-iq (incremental", md)
        # the committed historical record does not take the natural path
        e10 = json.loads((RECORDS / "20261009-191705-df85523.json").read_text())
        self.assertNotIn("## Ruled condition", rc.render_md(e10))

    def test_released_temp_core_figures_come_from_the_committed_records(self):
        r = rc.released_temp_core(MAN)
        self.assertEqual(set(r), {"current_dut", "pre_455_dut"})
        self.assertEqual(r["current_dut"]["n_ok"], 24)
        self.assertEqual(r["pre_455_dut"]["n_ok"], 28)
        for e in r.values():
            self.assertNotIn("error", e)
            self.assertGreater(e["ok_only"]["min"], 2e-6)
            self.assertLess(e["ok_only"]["max"], 5e-6)
            self.assertEqual(e["worst_corner_max"][1], "ff_125c_3.63v")
        bad = copy.deepcopy(MAN)
        bad["natural_reset"]["released_sources"]["current_dut"] = "sim/iq-top/records/does-not-exist.json"
        self.assertIn("error", rc.released_temp_core(bad)["current_dut"])

    def probe(self, probe_sha, wave_scale=1.0):
        """A local probe sidecar for the top in-reset supply: its DUT hash and a waveform from the fleet's own stand-in."""
        top = MAN["natural_reset"]["supply_v"][-1]
        d = self.rd / "crosscheck" / rc.STATE_TAG[NAT]
        d.mkdir(parents=True)
        (d / "dut_source.json").write_text(json.dumps({"sha256": probe_sha}))
        corner = {"status": "ok", "artifacts": {"waveform": str(self.root / f"wave-{top}.json")}}
        (d / "report.json").write_text(json.dumps({"corners": [corner]}))

    def test_a_rejected_probe_is_not_cited_as_evidence_on_the_library(self):
        self.assertEqual(rc.main(["run", "--run-id", "nat", "--state", NAT, "--allow-dirty", "--jobs", "1"]), 0)
        run_sha = (json.loads(self.meta_path.read_text()).get("dut_source") or {}).get("sha256")
        self.probe("0" * 64 if run_sha != "0" * 64 else "1" * 64)  # a probe of a different DUT
        rec = self.record()
        self.assertIn("local probe NOT used", rec["crosscheck"]["text"])
        text = " ".join(rec["absent_coverage"])
        self.assertNotIn("agreement with the local cross-check", text)
        self.assertIn("No local cross-check agreed with a fleet value", text)

    def test_a_fleet_refusal_is_recorded_not_hidden(self):
        self.assertEqual(rc.main(["run", "--run-id", "nat", "--state", NAT, "--allow-dirty", "--jobs", "1"]), 0)
        (self.rd / NAT / self.tag / "report.json").write_text(json.dumps({"schema_version": 1, "error": {"code": "batch_no_capacity", "message": "no capacity"}}))
        rec = self.record()
        self.assertEqual(rec["matrix"]["n_ok"], 0)
        self.assertEqual(rec["requests"][NAT]["outcome"], "klt error (no corners reported): no capacity")
        self.assertTrue(all(p["status"] == "nonconverged" and "fleet refused/failed" in p["reason"] for p in rec["points"][NAT].values()))
        md = rc.render_md(rec)
        self.assertIn("No point produced a value", md)
        self.assertNotIn("| all | 75 / 75 |", md)

    def test_the_record_stages_the_scrubbed_report_and_refusal_under_the_state_tag(self):
        """Issue #733: which of klt's two outputs reach the evidence store, under which name and with which bytes."""
        self.assertEqual(rc.main(["run", "--run-id", "nat", "--state", NAT, "--allow-dirty", "--jobs", "1"]), 0)
        d = self.rd / NAT / self.tag
        good = json.dumps({**json.loads((d / "report.json").read_text()), "log": f"{self.rd}/klt.log"})
        refusal = json.dumps({"error": {"code": "batch_no_capacity", "message": f"full: {self.rd}/job, /home/worker/spool"}}) + "\n"
        report_out = {f"{NAT}.klt-report.json": rc.scrub(good, self.rd).encode()}
        stderr_out = {f"{NAT}.klt.stderr": refusal.replace(str(self.rd), "<build>").replace("/home/worker", "<home>").encode()}
        self.assertIn(b'"<build>/klt.log"', report_out[f"{NAT}.klt-report.json"])
        for case, report, stderr, expected in (
                ("report, blank stderr", good, " \n", report_out),
                ("report, no stderr", good, None, report_out),
                ("report and stderr", good, refusal, report_out | stderr_out),
                ("zero-byte report, refusal", "", refusal, stderr_out),
                ("no report, refusal", None, refusal, stderr_out),
                ("zero-byte report, blank stderr", "", "\n", {}),
                ("neither", None, None, {})):
            with self.subTest(case):
                for name, text in (("report.json", report), ("klt.stderr", stderr)):
                    (d / name).unlink(missing_ok=True)
                    if text is not None:
                        (d / name).write_text(text)
                for out in ("records", "stage", "netlist-snapshots"):  # each case records afresh
                    shutil.rmtree(self.root / out, ignore_errors=True)
                self.record()
                staged, = (self.root / "stage" / rc.SLUG).iterdir()
                self.assertEqual({p.name: p.read_bytes() for p in staged.iterdir() if not p.name.endswith(".traces.json.gz")}, expected)

    def test_the_stored_trace_keeps_the_nodes_and_samples_the_record_cites(self):
        """Issue #821: the trace `record` stages holds every node and the exact exit sample each of its points cites, from a waveform JSON and from a rawfile klt left unconverted."""
        self.assertEqual(rc.main(["run", "--run-id", "nat", "--state", NAT, "--allow-dirty", "--jobs", "1"]), 0)
        d = self.rd / NAT / self.tag
        rep = json.loads((d / "report.json").read_text())
        json_cid, raw_cid = rc.corner_id("tt", 27, TOP), rc.corner_id("ss", -40, TOP)
        wave = citing_wave(NAT, TOP)
        wp, rawp = self.root / "cited.json", self.root / "cited.raw"
        wp.write_text(json.dumps(wave_doc(wave)))
        rc.sim_common.write_raw_fixture(rawp, wave)
        for c in rep["corners"]:
            cid = rc.corner_id(c["process"], c["temperature_c"], c["supply_v"]["vset"])
            if cid in (json_cid, raw_cid):
                c["artifacts"] = {"waveform": str(wp)} if cid == json_cid else {"raw": str(rawp)}
        (d / "report.json").write_text(json.dumps(rep))
        rec = self.record()
        staged, = (self.root / "stage" / rc.SLUG).iterdir()
        traces = json.loads(gzip.decompress((staged / f"{NAT}.traces.json.gz").read_bytes()))
        for cid in (json_cid, raw_cid):
            with self.subTest(cid):
                assert_cited_trace(self, traces[cid], rec["points"][NAT][cid])
                self.assertEqual(traces[cid]["time_s"][-1], wave["time"][-1])
        self.assertEqual([rec["points"][NAT][c].get("graded_from") for c in (json_cid, raw_cid)], [None, "rawfile-stream"])
        self.assertEqual([cited_times(rec["points"][NAT][c]) for c in (json_cid, raw_cid)], [[(NZ, wave["time"][300], 5.0)]] * 2)


if __name__ == "__main__":
    unittest.main()
