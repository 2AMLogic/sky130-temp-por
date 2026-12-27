#!/usr/bin/env python3
"""Tests of the live reltol=1e-4 submit-window harness (issue #845). Stdlib only, no SPICE, no klt, no fleet.

The harness under ``layout/temp_por_top/pex/reltol/`` is the one copy both
``compare_reltol.py`` and ``compare_partial.py`` live in; before #845 every
submit window committed its own copy under its record and CI ran none of them.
These tests hold it to the committed evidence:

* both ``--selftest`` functions pass;
* both ``--exercise-on-control`` paths run end to end on the seventh submit
  window's inputs (the newest record), nothing written;
* pointed at the sixth submit window (``20261226-195408-8c162f5e``, the
  newest record with reports and derived files) the live harness re-derives
  ``partial-comparison.tsv`` and ``summary.json`` byte for byte, and
  ``release-stability.tsv`` as the same rows. That table's committed row
  order is the sixth window's own harness copy's planning order, which the
  record's ``summary.json`` ``classifier_command`` (name order) does not
  reproduce -- the old copy was not self-consistent. The live harness lists
  the one-corner reports in name order, so its table is the one the record's
  own documented classifier command prints, and its ``--check`` names the
  committed table's drift as row order alone.

Run: python3 -I layout/temp_por_top/pex/reltol/test_reltol_harness.py
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
SIXTH = "20261226-195408-8c162f5e"
SIXTH_ORIGIN = "20261226-172738-cd024157"
SEVENTH = "20261226-225259-231d6e00"
SEVENTH_ORIGIN = "20261226-195408-8c162f5e"


def load(name: str, path: Path):
    """Import a module by path (the repo's house pattern, cf. sim/bin/test_pdk_pin.py)."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cp = load("compare_partial", HERE / "compare_partial.py")
cr = cp.cr  # the one compare_reltol instance; compare_partial reads its globals through it


def quiet(fn, *args):
    """Call a harness function with its stdout captured; returns (return code, output)."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = fn(*args)
    return code, out.getvalue()


class HarnessSelftests(unittest.TestCase):
    def test_compare_reltol_selftest(self):
        code, out = quiet(cr.selftest)
        self.assertEqual((code, out), (0, "selftest: ok\n"))

    def test_compare_partial_selftest(self):
        code, out = quiet(cp.selftest)
        self.assertEqual((code, out), (0, "selftest: ok\n"))


class RecordConfiguration(unittest.TestCase):
    def test_record_is_required_and_checked(self):
        for bad in (Path(HERE), Path(REPO / "layout" / "temp_por_top" / "pex" / "README.md")):
            with self.subTest(record=bad), self.assertRaises(cr.CheckError):
                cr.configure(bad)
        for bad in ("nope", "20261226-195408-8c162f5", "../" + SIXTH):
            with self.subTest(record=bad), self.assertRaises(cr.CheckError):
                cr.configure(bad)

    def test_supplementary_is_read_off_the_record_in_name_order(self):
        cr.configure(Path(REPO / "layout" / "temp_por_top" / "pex" / "records" / SEVENTH))
        self.assertEqual(len(cr.SUPPLEMENTARY), 41)
        self.assertEqual(list(cr.SUPPLEMENTARY), sorted(cr.SUPPLEMENTARY))
        self.assertEqual(cr.SUPPLEMENTARY["ramp-2p970-ffn40c"], "ff/2.970V/-40C")
        self.assertEqual(cr.SUPPLEMENTARY["ramp-2p970-ttn40c"], "tt/2.970V/-40C")
        self.assertEqual(cr.SUPPLEMENTARY["ramp-3p300-ssn40c"], "ss/3.300V/-40C")
        for corner in cr.ALWAYS_FAILING:  # ran in the third and fourth windows; no one-corner request of their own
            self.assertNotIn(corner, cr.SUPPLEMENTARY.values())
        self.assertIs(cp.SUPPLEMENTARY, cr.SUPPLEMENTARY)
        record, control, origin = cp.configure(SIXTH, SIXTH_ORIGIN)
        self.assertEqual((cp.RECORD, cr.RECORD, record), (record, record, record))
        self.assertEqual((cp.CONTROL_RECORD, cr.CONTROL_RECORD, control), (cr.DEFAULT_CONTROL_RECORD,) * 3)
        self.assertEqual((cr.INPUT_ORIGIN_RECORD, origin), (SIXTH_ORIGIN, SIXTH_ORIGIN))
        self.assertEqual(len(cr.SUPPLEMENTARY), 13)


class ExerciseOnControl(unittest.TestCase):
    """The derive path end to end on the newest record's inputs, the control's reports standing in; nothing written."""

    def setUp(self):
        self.record = REPO / "layout" / "temp_por_top" / "pex" / "records" / SEVENTH
        self.before = {p: p.stat().st_mtime_ns for p in self.record.rglob("*") if p.is_file()}

    def test_compare_reltol(self):
        cr.configure(self.record, SEVENTH_ORIGIN)
        code, out = quiet(cr.exercise_on_control)
        self.assertEqual(code, 0, out)
        self.assertIn("90 legs", out)

    def test_compare_partial(self):
        cp.configure(self.record, SEVENTH_ORIGIN)
        code, out = quiet(cp.exercise_on_control)
        self.assertEqual(code, 0, out)
        self.assertIn("90 legs, 2 with a stand-in value", out)

    def tearDown(self):
        after = {p: p.stat().st_mtime_ns for p in self.record.rglob("*") if p.is_file()}
        self.assertEqual(after, self.before)


class SixthWindowPort(unittest.TestCase):
    """The live harness against the newest record with reports and derived files."""

    @classmethod
    def setUpClass(cls):
        cls.record, _, _ = cp.configure(SIXTH, SIXTH_ORIGIN)
        cls.committed = cls.record / "comparison"
        paths = cp.default_paths()
        cls.outputs = cp.build(paths, *cp.load_docs(paths))

    def test_partial_comparison_and_summary_are_byte_for_byte(self):
        for name in ("partial-comparison.tsv", "summary.json"):
            with self.subTest(file=name):
                self.assertEqual((self.committed / name).read_text(), self.outputs[name])
        summary = json.loads(self.outputs["summary.json"])
        self.assertEqual(summary["record"], SIXTH)
        self.assertEqual(summary["legs_run"], 18)

    def test_release_stability_is_the_same_rows_in_name_order(self):
        committed = (self.committed / "release-stability.tsv").read_text()
        self.assertEqual(sorted(committed.splitlines()), sorted(self.outputs["release-stability.tsv"].splitlines()))
        self.assertNotEqual(committed, self.outputs["release-stability.tsv"])

    def test_release_stability_is_what_the_records_own_classifier_command_prints(self):
        """The three files agree with one another under the live harness; the committed table did not."""
        command = shlex.split(json.loads((self.committed / "summary.json").read_text())["sources"]["classifier_command"])
        self.assertEqual(command[:2], ["python3", "-I"])
        proc = subprocess.run([sys.executable, "-I", *command[2:]], cwd=self.record, capture_output=True, text=True, check=True)  # the command is written for the record directory
        self.assertEqual(proc.stdout, self.outputs["release-stability.tsv"])

    def test_check_names_the_committed_tables_drift_as_row_order_alone(self):
        proc = subprocess.run([sys.executable, "-I", str(HERE / "compare_partial.py"), "--record", SIXTH, "--input-origin", SIXTH_ORIGIN, "--check"], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertEqual(proc.stderr, "")
        lines = proc.stdout.splitlines()
        self.assertEqual(lines[-1], "check: FAIL")
        drift = [line for line in lines if line.startswith("DRIFT ")]
        self.assertEqual(len(drift), 1, lines)
        self.assertTrue(drift[0].startswith("DRIFT release-stability.tsv (same rows in another order"), drift[0])


if __name__ == "__main__":
    unittest.main()
