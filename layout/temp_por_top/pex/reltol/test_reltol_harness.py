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
  newest record with reports and derived files) the live harness's ``--check``
  passes: all three committed files re-derive byte for byte, the one-corner
  reports listed in the order the record's ``fleet/submits.tsv`` first
  attempts them;
* each committed request file is read once, and every leg check takes the very
  parsed request the control check validated (issue #851);
* a missing ``--record`` path writes nothing, a line-ending change is drift,
  and a dropped request the ledger attempted is refused.

Run: python3 -I layout/temp_por_top/pex/reltol/test_reltol_harness.py
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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

    def test_supplementary_is_read_off_the_record_in_ledger_order(self):
        cr.configure(Path(REPO / "layout" / "temp_por_top" / "pex" / "records" / SEVENTH))
        self.assertEqual(len(cr.SUPPLEMENTARY), 41)
        self.assertEqual(list(cr.SUPPLEMENTARY)[:2], ["ramp-2p970-ff27c", "ramp-2p970-tt125c"])  # the ledger's first two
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

    def test_the_three_files_are_byte_for_byte(self):
        for name in cp.OUTPUTS:
            with self.subTest(file=name):
                self.assertEqual((self.committed / name).read_bytes(), self.outputs[name].encode())
        summary = json.loads(self.outputs["summary.json"])
        self.assertEqual(summary["record"], SIXTH)
        self.assertEqual(summary["legs_run"], 18)

    def test_check_passes_from_the_command_line(self):
        proc = subprocess.run([sys.executable, "-I", str(HERE / "compare_partial.py"), "--record", SIXTH, "--input-origin", SIXTH_ORIGIN, "--check"], capture_output=True, text=True)
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "check: ok\n", ""))

    def test_each_committed_request_is_read_once(self):
        """``load_docs`` parses every request file once (#851): two parsed copies of one request could differ if the
        file changed between the readings."""
        reads: list[Path] = []
        read_text = Path.read_text

        def counting(path, *args, **kwargs):
            reads.append(path)
            return read_text(path, *args, **kwargs)

        with mock.patch.object(Path, "read_text", counting):
            paths = cp.default_paths()
            cp.load_docs(paths)
        declared = sorted([*paths["requests"].values(), *paths["supp_requests_all"].values()])
        self.assertEqual(len(declared), len(cr.RAILS) + len(cr.SUPPLEMENTARY))
        self.assertEqual(sorted(path for path in reads if path in declared), declared)

    def test_every_leg_check_takes_the_request_the_control_check_validated(self):
        """The ``klt pex`` legs, the rail ``klt sim`` leg and a one-corner ``klt sim`` leg that has no report are
        each held to the very object ``check_run_inputs`` validated against the control (#851)."""
        paths = cp.default_paths()
        docs, expect = cp.load_docs(paths)
        one_corner, side = "ramp-2p970-ff27c", "schematic"
        self.assertNotIn(one_corner, docs["supp"])
        key = (cp.grid_name(one_corner), side)
        docs["sim"][key] = {}
        for part, name in (("sim", cp.sim_report_name(*key)), ("sim_requests", f"grid-{key[0]}/{side}-request.json"), ("sim_testbenches", f"grid-{key[0]}/{side}-dut-testbench.spice"), ("sim_launch", f"grid-{key[0]}/{side}.batch-receipt.json")):
            paths[part][key] = self.record / name
        seen = {}
        real = cp.check_sim_report

        def dispatched(doc, grid, side, tb_lines, testbench, request, base, launch):
            seen[(grid, side)] = base
            if (grid, side) == key:
                raise cr.CheckError("synthetic dispatch")
            return real(doc, grid, side, tb_lines, testbench, request, base, launch)

        def committed(grid):
            return docs["requests"][grid] if grid in cr.RAILS else docs["supp_requests_all"][f"ramp-{grid}"]

        with mock.patch.object(cp, "check_leg_inputs", wraps=cp.check_leg_inputs) as leg_checks, mock.patch.object(cp, "check_sim_report", dispatched), self.assertRaisesRegex(cr.CheckError, "synthetic dispatch"):
            cp.build(paths, docs, expect)
        self.assertEqual(len(leg_checks.call_args_list), 2 * len(docs["supp"]) + len(docs["sim"]) - 1)
        for call in leg_checks.call_args_list:
            self.assertIs(call.args[5], committed(call.args[4].parent.name.removeprefix("grid-")))
        self.assertEqual(sorted(seen), sorted(docs["sim"]))
        for (grid, _), base in seen.items():
            self.assertIs(base, committed(grid))


class DisposableRecords(unittest.TestCase):
    """Failure paths on throwaway files; nothing under the repository's records/ is written."""

    def test_missing_explicit_path_is_not_looked_up_by_name(self):
        for module in (cp, cr):
            with self.subTest(module=module.__name__), self.assertRaises(cr.CheckError):
                module.configure(Path("missing-parent") / SIXTH)

    def test_check_compares_bytes(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cr, "output_dir", lambda: Path(tmp)):
            (Path(tmp) / "summary.json").write_bytes(b"{}\r\n")
            code, out = quiet(cr.check_outputs, {"summary.json": "{}\n"})
            self.assertEqual((code, out), (1, "DRIFT summary.json\ncheck: FAIL\n"))

    def test_an_attempted_request_must_keep_its_file(self):
        source = REPO / "layout" / "temp_por_top" / "pex" / "records" / SIXTH
        with tempfile.TemporaryDirectory() as tmp:
            for part in ("pextb-grid", "fleet"):
                shutil.copytree(source / part, Path(tmp) / part)
            (Path(tmp) / "pextb-grid" / "request-ramp-3p630-ssn40c.json").unlink()  # attempted, launched nothing
            with self.assertRaisesRegex(cr.CheckError, "ramp-3p630-ssn40c"):
                cr.derive_supplementary(Path(tmp))

    def test_dot_slash_path_is_not_looked_up_by_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run([sys.executable, "-I", str(HERE / "compare_partial.py"), "--record", f"./{SIXTH}", "--check"], capture_output=True, text=True, cwd=tmp)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("is not a record directory", proc.stderr)

    def test_whole_grid_check_does_not_assume_a_release(self):
        """``--check`` judges the record's own outcomes; the known-release fixture is ``--exercise-on-control``'s."""
        with mock.patch.object(sys, "argv", ["x", "--record", SIXTH, "--check"]), mock.patch.object(cr, "default_paths", lambda: {"run": {}, "supp": {}}), mock.patch.object(cr, "load_docs", lambda paths: ({"run": {}, "supp": {}}, {})), mock.patch.object(cr, "build", lambda *a: {}), mock.patch.object(cr, "exercise_incomplete", side_effect=AssertionError), mock.patch.object(cr, "check_outputs", lambda outputs: 0):
            self.assertEqual(cr.main(), 0)


class SixthWindowAltered(unittest.TestCase):
    """The sixth window's inputs and reports, altered in memory or in a throwaway directory."""

    def setUp(self):
        self.record, _, _ = cp.configure(SIXTH, SIXTH_ORIGIN)

    def derive(self):
        paths = cp.default_paths()
        return cp.build(paths, *cp.load_docs(paths))

    def test_a_pin_or_layout_upgrade_does_not_drift_the_replay(self):
        with mock.patch.object(cr, "current_binding", lambda: {"collector_pin": "c572046be644", "layout_sha256": "0" * 64}):
            self.assertEqual(self.derive()["summary.json"].encode(), (self.record / "comparison" / "summary.json").read_bytes())

    def test_a_new_record_commits_its_binding_and_a_replay_command_in_table_order(self):
        with mock.patch.object(cp, "NAME_ORDERED_COMMAND", frozenset()), mock.patch.object(cr, "HISTORICAL_BINDINGS", {}):
            outputs = self.derive()
        self.assertEqual(json.loads(outputs[cr.BINDING])["collector_pin"], cr.current_binding()["collector_pin"])
        command = json.loads(outputs["summary.json"])["sources"]["classifier_command"].split()
        proc = subprocess.run([sys.executable, "-I", *command[2:]], cwd=self.record, capture_output=True, text=True)
        self.assertEqual(proc.stdout, outputs["release-stability.tsv"], proc.stderr)

    def test_a_report_of_another_corner_is_refused(self):
        paths = cp.default_paths()
        docs, expect = cp.load_docs(paths)
        docs["sim"][("2p970", "schematic")]["corners"][0]["corner_id"] = "xx/2.970V/-40C"
        with self.assertRaisesRegex(cr.CheckError, "the committed request names"):
            cp.build(paths, docs, expect)

    def test_a_collected_job_without_its_request_is_refused(self):
        del cr.SUPPLEMENTARY["ramp-3p630-tt125c"]
        with self.assertRaisesRegex(cr.CheckError, "grid-3p630-tt125c"):
            cp.default_paths()


if __name__ == "__main__":
    unittest.main()
