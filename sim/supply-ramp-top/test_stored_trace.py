#!/usr/bin/env python3
"""The stored-trace agreement block as both supply-ramp recorders emit it (issue #707). Stdlib only, no SPICE.

``run_ramp_campaign.analyze_variant()`` and ``run_reassert_diagnosis.load_case()`` each
re-derive four RESETn transition fields from the standard compressed trace and compare them
with the full-resolution result.  Every test drives both recorders on the same synthetic
waveform in a temporary directory, at the supply and rate of the diagnosis matrix's first
case (a campaign point too), and checks the block against the inline formula the two
recorders carried before they shared ``ramp_checker.stored_trace_summary()``.

Run: python3 -I sim/supply-ramp-top/test_stored_trace.py
"""
from __future__ import annotations

import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ramp_checker as rc  # noqa: E402
import run_ramp_campaign as camp  # noqa: E402
import run_reassert_diagnosis as rd  # noqa: E402

VARIANT = "as-drawn"
KEYS = ("rows", "full_samples", "n_release", "n_reassert", "n_runt", "premature", "agrees_with_full_resolution")

MAN = rd.sim_common.load_manifest(rd.MANIFEST)
CASE = rd.build_matrix(MAN)[0]
POINT = MAN["reassert_diagnosis"]["points"][CASE["point"]]
VF, RATE = POINT["supply_v"], CASE["rate"]


def single_release():
    return rc.selftest_cases(VF, RATE)["single_release"][0]


def near_threshold_runt():
    """The single release plus one RESETn excursion peaking 0.5 mV above V_RUNT from a plateau
    1 mV below it: a runt at full resolution, but no step of it reaches the trace's KEEP_DV,
    so the stored trace never rises above the plateau and shows none."""
    w = single_release()
    v_runt = rc.FRAC_RUNT * VF
    tramp = VF / RATE
    window = [i for i, x in enumerate(w["time"]) if tramp + 200e-6 <= x <= tramp + 250e-6]
    for i in window:
        w["v(resetn)"][i] = v_runt - 1e-3
    w["v(resetn)"][window[len(window) // 2]] = v_runt + 0.5e-3
    return w


def two_samples():
    """Too few samples to grade: ``analyze()`` returns no ``resetn`` block."""
    return {k: v[:2] for k, v in single_release().items()}


def put_wave(root: Path, name: str, wave: dict) -> Path:
    names = list(wave)
    path = root / "waves" / f"{name}.wave.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    rc.write_wave_fixture(path, {
        "plotname": "Synthetic (controlled) -- sim/supply-ramp-top/test_stored_trace.py",
        "variables": [{"index": i, "name": c} for i, c in enumerate(names)],
        "points": [[wave[c][k] for c in names] for k in range(len(wave["time"]))],
    })
    return path


def campaign_point(root: Path, wave: dict):
    """The campaign recorder (``analyze_variant()``) on one request at ``RATE`` carrying ``wave``."""
    run_dir, corners = root / "campaign" / "run", root / "campaign" / "corners"
    d = run_dir / VARIANT / camp.rate_tag(RATE)
    d.mkdir(parents=True)
    corner = {"process": POINT["process"], "temperature_c": POINT["temperature_c"], "supply_v": {"vset": VF},
              "artifacts": {"waveform": str(put_wave(root, "campaign", wave))}}
    (d / "report.json").write_text(json.dumps({"corners": [corner]}))
    res = camp.analyze_variant(VARIANT, run_dir, MAN, corners, write=True)
    [pt] = [p for p in res["points"] if p["rate_v_per_s"] == RATE]
    return pt, corners / camp.rate_tag(RATE) / f"{pt['id']}.trace.csv.gz"


def diagnosis_case(root: Path, wave: dict):
    """The diagnosis recorder (``load_case()``) on the matrix's first case carrying ``wave``."""
    run_dir, corners = root / "diagnosis" / "run", root / "diagnosis" / "corners"
    d = run_dir / CASE["id"]
    d.mkdir(parents=True)
    (d / "report.json").write_text(json.dumps({"status": "ok", "corners": [{"artifacts": {"waveform": str(put_wave(root, "diagnosis", wave))}}]}))
    rec = rd.load_case(CASE, run_dir, MAN, corners, True)
    return rec, corners / f"{CASE['id']}.trace.csv.gz"


def inline_block(wave: dict, full: dict) -> dict:
    """The ``stored_trace`` block as both recorders built it inline before the shared helper."""
    rows = rc.compress(wave)
    st = rc.transitions_from_stored(rows, VF)
    return {
        "rows": len(rows),
        "full_samples": len(wave["time"]),
        "n_release": st["n_release"],
        "n_reassert": st["n_reassert"],
        "n_runt": st["n_runt"],
        "premature": st["premature"],
        "agrees_with_full_resolution": (
            st["n_release"] == full["resetn"]["n_release"]
            and st["n_reassert"] == full["resetn"]["n_reassert"]
            and st["n_runt"] == full["resetn"]["n_runt"]
            and st["premature"] == full["resetn"]["premature"]
        ),
    }


def csv_lines(path: Path) -> list[str]:
    with gzip.open(path, "rt") as fh:
        return fh.read().splitlines()


def csv_row(row) -> str:
    return ",".join(f"{x:.6g}" for x in row)


class StoredTraceTest(unittest.TestCase):
    def both(self, wave: dict):
        with tempfile.TemporaryDirectory() as tmp:
            return campaign_point(Path(tmp), wave), diagnosis_case(Path(tmp), wave)

    def test_single_release_agrees_in_both_recorders(self):
        wave = single_release()
        (pt, _), (rec, _) = self.both(wave)
        want = inline_block(wave, rc.analyze(wave, VF, RATE))
        for block in (pt["check"]["stored_trace"], rec["check"]["stored_trace"]):
            self.assertEqual(tuple(block), KEYS)
            self.assertEqual(block, want)
            self.assertIs(block["agrees_with_full_resolution"], True)
            self.assertEqual((block["n_release"], block["n_reassert"], block["n_runt"], block["premature"]), (1, 0, 0, False))

    def test_an_excursion_below_keep_dv_disagrees_in_both_recorders(self):
        wave = near_threshold_runt()
        full = rc.analyze(wave, VF, RATE)
        self.assertEqual(full["resetn"]["n_runt"], 1)
        (pt, _), (rec, _) = self.both(wave)
        want = inline_block(wave, full)
        for block in (pt["check"]["stored_trace"], rec["check"]["stored_trace"]):
            self.assertEqual(block, want)
            self.assertIs(block["agrees_with_full_resolution"], False)
            self.assertEqual(block["n_runt"], 0)

    def test_a_result_without_resetn_metrics_gets_no_stored_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wave = two_samples()
            (pt, _), (rec, _) = campaign_point(root, wave), diagnosis_case(root, wave)
            ungraded = {"verdict": "ERROR", "fail_codes": [], "detail": "too few or non-finite samples"}
            self.assertEqual(pt["check"], ungraded)
            self.assertEqual(rec["check"], ungraded)
            self.assertEqual((pt["outcome"], rec["outcome"]), ("ERROR", "ERROR"))
            self.assertEqual(list(root.rglob("*.trace.csv.gz")), [])

    def test_each_recorder_writes_its_own_trace_rows(self):
        wave = single_release()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (pt, campaign_csv), (rec, diagnosis_csv) = campaign_point(root, wave), diagnosis_case(root, wave)
            std_rows, (names, ext_rows) = rc.compress(wave), rd.compress_ext(wave, VF)
            lines = csv_lines(campaign_csv)
            self.assertTrue(lines[0].startswith("# t_s,vdd_v,resetn_v,por_raw_v,ibias_v"))
            self.assertEqual(lines[1:], [csv_row(r) for r in std_rows])
            lines = csv_lines(diagnosis_csv)
            self.assertTrue(lines[0].startswith("# " + ",".join(names)))
            self.assertEqual(lines[1:], [csv_row(r) for r in ext_rows])
            self.assertEqual((rec["trace_file"], rec["trace_rows"]), (f"{CASE['id']}.trace.csv.gz", len(ext_rows)))
            self.assertEqual((pt["check"]["stored_trace"]["rows"], rec["check"]["stored_trace"]["rows"]), (len(std_rows), len(std_rows)))
            self.assertNotEqual(rec["check"]["stored_trace"]["rows"], rec["trace_rows"])

    def test_both_recorders_take_the_block_from_the_shared_helper(self):
        sentinel = {"from the shared helper": True}
        with patch.object(rc, "stored_trace_summary", return_value=sentinel) as helper:
            (pt, _), (rec, _) = self.both(single_release())
        self.assertEqual(pt["check"]["stored_trace"], sentinel)
        self.assertEqual(rec["check"]["stored_trace"], sentinel)
        self.assertEqual(helper.call_count, 2)


if __name__ == "__main__":
    unittest.main()
