#!/usr/bin/env python3
"""Campaign-level tests for run_iq_campaign.analyze_state.

Isolation (issue #133) -- stdlib only, no SPICE, no records written: a
synthetic klt report in a temp directory carries three corners -- one good
waveform, one structurally malformed waveform (ragged row -> load_wave
ValueError) and one numerically invalid waveform (NaN current -> grade
invalid_input).  The bad points must be recorded as nonconverged/invalid_input,
the good point must still be graded, and only the good point may produce a
trace.

Trace citations (issue #821): a corner's trace keeps every node its record
names and the exact sample of each exit it dates, from a klt waveform JSON and
from a rawfile klt left unconverted.  ``citing_wave``, ``named_nodes``,
``cited_times`` and ``assert_cited_trace`` are shared with the two recorder
round-trips (test_natural_reset.py, test_solver_sensitivity.py).

Run: python3 -I sim/iq-top/test_campaign_isolation.py
"""

from __future__ import annotations

import copy
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import iq_checker as qc  # noqa: E402
import run_iq_campaign as rc  # noqa: E402

STATE = "iq-total"
VF = 3.3
TEMPS = [-40.0, 27.0, 125.0]  # good, ragged, nan
NZ, ND, M2D = "v(xdut.xtemp.nz)", "v(xdut.xtemp.nd)", "v(xdut.xtemp.m2d)"  # none is a fixed trace column
ICZ = "v(xdut.xtemp.icz)"


def wave_doc(wave: dict) -> dict:
    names = list(wave)
    return {"variables": [{"name": n} for n in names], "points": [[wave[n][i] for n in names] for i in range(len(wave["time"]))]}


def citing_wave(state: str = STATE, vf: float = VF) -> dict:
    """A wave whose record names three nodes outside ``run_iq_campaign.TRACE_KEEP``.

    ``v(xdut.xtemp.nd)`` is out of bounds at the first sample alone, ``v(xdut.xtemp.m2d)`` leaves
    the bounds for one sample at 1.5 ms and returns, and ``v(xdut.xtemp.nz)`` leaves them at 3.0 ms
    and stays out (non-physical-branch).  ``onset`` names nd and nz, ``initial_sample`` names nd
    and m2d.  On 3001 samples the 400-sample uniform stride keeps every 7th, so samples 150 and 300
    are both dropped.
    """
    w = qc.synth(state, vf, n=3001)
    n = len(w["time"])
    w[ND] = [-7119.7] + [0.5] * (n - 1)
    w[M2D] = [5.0 if k == 150 else 0.5 for k in range(n)]
    w[NZ] = [0.5 if k < 300 else 5.0 for k in range(n)]
    w[ICZ] = [0.5] * n
    return w


def named_nodes(point: dict) -> set[str]:
    """Every node a point's record names, read from the record text: the ``nonphysical_reasons`` entries that report a node, and the ``onset`` / ``initial_sample`` node fields."""
    nodes = {r.split(" in [", 1)[0] for r in point.get("nonphysical_reasons", []) if " in [" in r}
    onset, start = point.get("onset") or {}, point.get("initial_sample") or {}
    for key in ("first_sample_out_of_bounds", "trailing_out_of_bounds", "never_inside_bounds"):
        nodes.update(onset.get(key) or ())
    nodes.update(onset[key]["node"] for key in ("first_sample_worst", "first_exit") if onset.get(key))
    nodes.update((start.get("outside_start_rails_v") or {}).keys())
    if start.get("first_later_excursion"):
        nodes.add(start["first_later_excursion"]["node"])
    return nodes


def cited_times(point: dict) -> list[tuple[str, float, float]]:
    """(node, time, voltage) of each exit a point's record dates: ``onset.first_exit``, then ``initial_sample.first_later_excursion``."""
    onset, start = point.get("onset") or {}, point.get("initial_sample") or {}
    out = []
    if onset.get("first_exit"):
        out.append((onset["first_exit"]["node"], onset["first_exit"]["t_s"], onset["first_exit"]["v"]))
    if start.get("first_later_excursion"):
        out.append((start["first_later_excursion"]["node"], start["first_later_excursion"]["time_s"], start["first_later_excursion"]["v"]))
    return out


def assert_cited_trace(case: unittest.TestCase, trace: dict, point: dict) -> None:
    """The acceptance criteria of issue #821 on one corner's trace, read against the record point alone: every node the point names is a column; ``time_s`` starts at the cited first sample, is strictly increasing and is every column's length; and each voltage the point cites, at the first sample or at a dated exit, is the trace's value at that exact sample."""
    t = trace["time_s"]
    onset, start = point.get("onset") or {}, point.get("initial_sample") or {}
    case.assertTrue(all(b > a for a, b in zip(t, t[1:])))
    case.assertEqual({k: len(v) for k, v in trace.items() if len(v) != len(t)}, {})
    for node in named_nodes(point):
        case.assertIn(node, trace, node)
    first: dict[str, float] = {}
    if onset:
        case.assertEqual((onset["first_sample_s"], -onset["first_sample_supply_current_a"]), (t[0], trace["i(bvdd)"][0]))
        if onset.get("first_sample_worst"):
            first[onset["first_sample_worst"]["node"]] = onset["first_sample_worst"]["v"]
    if start:
        case.assertEqual(start["time_s"], t[0])
        first.update(start.get("initialized_nodes_v") or {})
        first.update(start.get("outside_start_rails_v") or {})
        for key, column in (("vdd_v", "v(vdd)"), ("ramp_setpoint_v", "v(vsetn)")):
            if start.get(key) is not None:
                first[column] = start[key]
    for node, v in first.items():
        case.assertEqual(trace[node][0], v, node)
    for node, when, v in cited_times(point):
        case.assertIn(when, t, (node, when))
        case.assertEqual(trace[node][t.index(when)], v, (node, when))


class CampaignIsolation(unittest.TestCase):
    def setUp(self):
        self.man = copy.deepcopy(rc.sim_common.load_manifest(rc.MANIFEST))
        self.man["corners"] = {"process": ["tt"], "temperature_c": TEMPS, "supply_v": [VF]}
        self.td = tempfile.TemporaryDirectory()
        self.run_dir = Path(self.td.name)
        d = self.run_dir / STATE / rc.sim_common.rate_tag(self.man["measurement"]["rate_v_per_s"])
        d.mkdir(parents=True)
        good = qc.synth(STATE, VF)
        ragged = wave_doc(good)
        ragged["points"][100] = ragged["points"][100][:-1]
        nan = {k: list(v) for k, v in good.items()}
        nan["i(bvdd)"][-5] = float("nan")
        docs = [wave_doc(good), ragged, wave_doc(nan)]
        corners = []
        for temp, doc in zip(TEMPS, docs):
            wp = d / f"wave_{temp:g}.json"
            wp.write_text(json.dumps(doc))  # json writes NaN as a bare token; json.load reads it back
            corners.append({"process": "tt", "temperature_c": temp, "supply_v": {"vset": VF}, "status": "ok",
                            "measurements": [], "diagnostics": [], "artifacts": {"waveform": str(wp)}})
        (d / "report.json").write_text(json.dumps({"status": "ok", "corner_count": len(corners), "corners": corners}))

    def tearDown(self):
        self.td.cleanup()

    def test_bad_waveforms_do_not_lose_the_good_point(self):
        traces: dict = {}
        res = rc.analyze_state(STATE, self.run_dir, self.man, traces)
        pts = res["points"]
        good, ragged, nan = (pts[rc.corner_id("tt", t, VF)] for t in TEMPS)
        self.assertEqual(len(pts), 3)
        self.assertEqual(good["status"], "ok")
        self.assertFalse(good.get("invalid_input"))
        self.assertAlmostEqual(good["i_total_a"], 20e-6, delta=1e-15)
        for bad in (ragged, nan):
            self.assertEqual(bad["status"], "nonconverged")
            self.assertTrue(bad.get("invalid_input"))
            self.assertIn("invalid input", bad["reason"])
        self.assertIn("waveform unreadable", ragged["reason"])
        self.assertIn("non-finite", nan["reason"])
        # only the good point has a trace, and the trace serialises as strict JSON
        self.assertEqual(set(traces.get(STATE, {})), {rc.corner_id("tt", TEMPS[0], VF)})
        text = json.dumps(traces[STATE], allow_nan=False)
        self.assertTrue(all(math.isfinite(x) for x in json.loads(text)[rc.corner_id("tt", TEMPS[0], VF)]["i(bvdd)"]))


class TraceCitations(unittest.TestCase):
    """Issue #821: a corner's trace keeps every node its record names and the exact sample of each exit it dates."""

    CID = rc.corner_id("tt", 27, VF)

    def setUp(self):
        self.man = copy.deepcopy(rc.sim_common.load_manifest(rc.MANIFEST))
        self.man["corners"] = {"process": ["tt"], "temperature_c": [27], "supply_v": [VF]}
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.run_dir = Path(self.td.name)
        d = self.run_dir / STATE / rc.sim_common.rate_tag(self.man["measurement"]["rate_v_per_s"])
        d.mkdir(parents=True)
        (d / "netlist.spice").write_text(".save v(vdd)\n.save v(xdut.xtemp.icz)\n")
        self.d = d
        self.wave = citing_wave()

    def corner(self, artifacts: dict) -> None:
        (self.d / "report.json").write_text(json.dumps({"status": "ok", "corner_count": 1, "corners": [
            {"process": "tt", "temperature_c": 27, "supply_v": {"vset": VF}, "status": "ok", "measurements": [], "diagnostics": [],
             "artifacts": artifacts}]}))

    def analyze(self, **kw) -> tuple[dict, dict]:
        traces: dict = {}
        pt = rc.analyze_state(STATE, self.run_dir, self.man, traces, **kw)["points"][self.CID]
        return pt, traces[STATE][self.CID]

    def test_the_fixture_cites_nodes_and_samples_the_uniform_stride_drops(self):
        self.assertEqual(named_nodes(qc.grade(self.wave, STATE, VF, self.man)), {NZ, ND})
        for node in (NZ, ND, M2D):
            self.assertNotIn(node, rc.TRACE_KEEP)
        stride = max(1, len(self.wave["time"]) // 400)
        self.assertGreater(stride, 1)
        self.assertTrue(all(k % stride for k in (150, 300)))
        thin = rc.thin_uniform(self.wave, [*rc.TRACE_KEEP, ICZ])  # the stride alone: what the recorder used to store
        self.assertEqual({NZ, ND} - thin.keys(), {NZ, ND})
        self.assertNotIn(self.wave["time"][300], thin["time_s"])

    def test_waveform_trace_keeps_the_cited_nodes_and_exit_sample(self):
        wp = self.d / "wave.json"
        wp.write_text(json.dumps(wave_doc(self.wave)))
        self.corner({"waveform": str(wp)})
        pt, tr = self.analyze()
        self.assertEqual(pt["status"], "non-physical-branch")
        self.assertEqual(cited_times(pt), [(NZ, self.wave["time"][300], 5.0)])
        self.assertEqual(named_nodes(pt), {NZ, ND})
        assert_cited_trace(self, tr, pt)
        self.assertEqual((tr["time_s"][0], tr["time_s"][-1]), (0.0, self.wave["time"][-1]))
        self.assertEqual(set(tr), {"time_s"} | ((set(rc.TRACE_KEEP) | {NZ, ND}) & self.wave.keys()))

    def test_waveform_trace_keeps_the_initial_sample_citations_too(self):
        self.wave["v(vsetn)"] = [VF] * len(self.wave["time"])
        wp = self.d / "wave.json"
        wp.write_text(json.dumps(wave_doc(self.wave)))
        self.corner({"waveform": str(wp)})
        pt, tr = self.analyze(initial_nodes=[ICZ])
        self.assertEqual(pt["initial_sample"]["first_later_excursion"], {"node": M2D, "time_s": self.wave["time"][150], "v": 5.0})
        self.assertEqual(pt["initial_sample"]["outside_start_rails_v"], {ND: -7119.7})
        self.assertEqual(pt["initial_sample"]["ramp_setpoint_v"], VF)
        self.assertEqual(cited_times(pt), [(NZ, self.wave["time"][300], 5.0), (M2D, self.wave["time"][150], 5.0)])
        self.assertEqual(named_nodes(pt), {NZ, ND, M2D})
        assert_cited_trace(self, tr, pt)
        self.assertEqual(set(tr), {"time_s"} | ((set(rc.TRACE_KEEP) | {ICZ, NZ, ND, M2D, "v(vsetn)"}) & self.wave.keys()))

    def test_a_point_that_names_no_node_keeps_the_fixed_columns_on_the_stride(self):
        self.wave = qc.synth(STATE, VF, n=3001)
        wp = self.d / "wave.json"
        wp.write_text(json.dumps(wave_doc(self.wave)))
        self.corner({"waveform": str(wp)})
        pt, tr = self.analyze()
        self.assertEqual((pt["status"], named_nodes(pt), cited_times(pt)), ("ok", set(), []))
        assert_cited_trace(self, tr, pt)
        self.assertEqual(set(tr), {"time_s"} | (set(rc.TRACE_KEEP) & self.wave.keys()))
        self.assertEqual(tr["time_s"], self.wave["time"][::7] + [self.wave["time"][-1]])

    def raw_corner(self) -> Path:
        raw = self.d / "wave.raw"
        rc.sim_common.write_raw_fixture(raw, self.wave)
        self.corner({"raw": str(raw)})
        return raw

    def test_rawfile_stream_trace_keeps_the_cited_nodes_and_exit_sample(self):
        self.raw_corner()
        pt, tr = self.analyze()
        self.assertEqual((pt["status"], pt["graded_from"]), ("non-physical-branch", "rawfile-stream"))
        self.assertNotIn("initial_sample", pt)  # the whole-timeline start observation is still not claimed from a stream
        self.assertEqual(cited_times(pt), [(NZ, self.wave["time"][300], 5.0)])
        self.assertEqual(named_nodes(pt), {NZ, ND})
        assert_cited_trace(self, tr, pt)
        self.assertEqual(set(tr), {"time_s"} | ((set(rc.TRACE_KEEP) | {NZ, ND}) & self.wave.keys()))

    def test_a_cached_streamed_grade_keeps_the_exit_row(self):
        self.raw_corner()
        first, tr = self.analyze()
        with patch.object(qc, "grade_raw", side_effect=AssertionError("streamed again")):
            again, tr2 = self.analyze()
        self.assertEqual(again, first)
        self.assertEqual(tr2, tr)

    def test_reduced_rawfile_waveform_holds_the_whole_row_at_each_cited_exit(self):
        raw = self.raw_corner()
        reduced = {}
        g = qc.grade_raw(raw, STATE, VF, self.man, reduced=reduced)
        t = reduced["time"]
        self.assertIn(self.wave["time"][300], t)
        k = t.index(self.wave["time"][300])
        self.assertEqual({name: col[k] for name, col in reduced.items()}, {name: col[300] for name, col in self.wave.items()})
        self.assertNotIn(self.wave["time"][150], t)  # a sample no citation dates is still thinned away
        self.assertEqual((t[0], t[-1]), (0.0, self.wave["time"][-1]))
        self.assertTrue(all(b > a for a, b in zip(t, t[1:])))
        self.assertEqual({name: len(col) for name, col in reduced.items() if len(col) != len(t)}, {})
        self.assertEqual(g["onset"], qc.grade(self.wave, STATE, VF, self.man)["onset"])


if __name__ == "__main__":
    unittest.main()
