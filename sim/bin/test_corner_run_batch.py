#!/usr/bin/env python3
"""Batch-backend tests for corner-run.py (issue #219). Stdlib only, no SPICE, no PDK.

`klt` is a stub executable on PATH (the tracked fixture
`sim/bin/fixtures/corner-batch/klt`): it answers `--version` and `sim` the way the
real verb's outputs are shaped, so request construction, report-to-result
mapping, record rendering and the no-local-fallback failure path are all
exercised without a fleet.

Run: python3 -I sim/bin/test_corner_run_batch.py
 or: python3 -m pytest sim/bin/
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

BIN = Path(__file__).resolve().parent
REPO = BIN.parent.parent
sys.path.insert(0, str(BIN))

import sim_common  # noqa: E402
import evidence_store  # noqa: E402
from klt_fixture import FixtureSelectionTests, SharedHelperDefinitionsTests, klt_first, make_pdk  # noqa: E402

cr = sim_common.load_corner_run()

PIN = cr.load_pin()
PINNED = PIN["open_pdks_commit"]
LOCAL_COMMIT = "e" * 40          # this host's own install, parked on a batch record
EXPERIMENT = REPO / "sim" / "bias-core-smoke"

STUB_KLT = BIN / "fixtures" / "corner-batch" / "klt"


class FixedDatetime(datetime):
    """`datetime` whose `now()` is frozen, so `main()`'s record id is deterministic."""

    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


# Child interpreter for the end-to-end collision check: fakes the PDK away,
# freezes the clock and the git state, then lets `main()` hit the guard with
# SystemExit uncaught so the process exit status is the real one.
COLLISION_CHILD = """\
import sys
from datetime import datetime, timezone
from pathlib import Path

BIN = Path(sys.argv[1])
sys.path.insert(0, str(BIN))
import sim_common

cr = sim_common.load_corner_run()
pin = cr.load_pin()
fake_root = Path("/nonexistent/pdk-root")
cr.resolve_pdk = lambda p: cr.Pdk(
    pin=p, root=fake_root, variant=pin["variant"], dir=fake_root / pin["variant"],
    installed_commit=pin["open_pdks_commit"],
    lib_file=fake_root / pin["variant"] / pin["ngspice_lib"],
)

class FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

cr.datetime = FixedDatetime
cr.git_state = lambda: {"sha": "deadbee", "branch": "test", "dirty": False}
cr.main([sys.argv[2]])
"""


def full_matrix(exp):
    args = argparse.Namespace(quick=False, process=None, temp=None, supply=None)
    matrix, is_subset = cr.build_matrix(exp, args, PIN)
    assert not is_subset
    return matrix


def fake_report(matrix, vref=1.25, fleet_commit=PINNED, drop=None):
    corners = []
    for c in matrix:
        if c.id == drop:
            continue
        corners.append(
            {
                "corner_id": f"{c.process}/{c.supply_v:.3f}V/{c.temp_c:g}C",
                "process": c.process,
                "supply_v": {"v1": c.supply_v},
                "temperature_c": c.temp_c,
                "status": "pass",
                "runtime_s": 1.5,
                "measurements": [
                    {"name": "vref", "value": vref + 0.001 * c.temp_c / 100, "unit": "V"},
                    {"name": "ibias", "value": c.supply_v, "unit": "V"},
                    {"name": "bias_ok", "value": c.supply_v, "unit": "V"},
                    {"name": "isup", "value": 1e-6, "unit": "A"},
                ],
                "diagnostics": [],
            }
        )
    return {
        "status": "pass",
        "corners": corners,
        "environment": {
            "engine": "ngspice",
            "engine_version": "42",
            "models_lib_sha256": "ab" * 32,
            "remote": {
                "job_id": "job-123",
                "runner_klt_version": "0.7.1-runner",
                "worker_environment": {
                    "pdk": {"variant": "sky130A", "stamp_text": f"open_pdks {fleet_commit}"}
                },
            },
        },
        "provenance": {
            "klt_version": "0.7.1-runner",
            "pdk": {"name": "sky130A", "version": f"open_pdks {PINNED}"},  # client side
        },
    }


def replaced_report(report_path: Path, first: str, then: str):
    """`Path.read_text` handing out `first` once for `report_path` and `then` afterwards -- a report replaced between two
    reads -- while every other file reads as it is (issue #833's fixture, scoped to the one path).  Returns `(patch, reads)`:
    enter the patch; `reads` then lists each read of `report_path`."""
    reads = []
    read_text = Path.read_text

    def patched(self, *args, **kwargs):
        if self != report_path:
            return read_text(self, *args, **kwargs)
        reads.append(self)
        return first if len(reads) == 1 else then

    return mock.patch.object(Path, "read_text", patched), reads


# What each backend accepts as klt's report.json and what it refuses, in the words of
# `sim_common.usable_report` (issue #850): a JSON object carrying `corners`, an empty or error-only list
# included, is the report the caller gets; anything else is the refusal quoting klt verbatim.
ERROR_ONLY = {"corners": [{"status": "error", "diagnostics": [{"code": "batch_job_timeout"}]}]}
REPORT_BODIES = (
    # (case, klt's stdout -- what report.json holds, the report returned: None when refused)
    ("empty corners", json.dumps({"corners": []}), {"corners": []}),
    ("error-only corners", json.dumps(ERROR_ONLY), ERROR_ONLY),
    ("a document without corners", json.dumps({"status": "pass"}), None),
    ("non-object JSON", "[]", None),
    ("malformed JSON", "{", None),
    ("empty output", "", None),
)

# What a second read of a replaced report.json could hand back (issue #833's fixture): no corners, so
# nothing validated it, and another fleet's job id.
REPLACED_WITH = {"error": {"code": "batch_no_capacity", "message": "fleet is full"},
                 "environment": {"remote": {"job_id": "klt-sim-other"}}}


class RequestConstruction(unittest.TestCase):
    def setUp(self):
        self.exp = cr.load_experiment(EXPERIMENT)
        self.matrix = full_matrix(self.exp)

    def test_request_spans_all_45_corners_as_one_grid(self):
        req = cr.build_batch_request(self.exp, make_pdk(), self.matrix, 300)
        c = req["corners"]
        self.assertEqual(len(self.matrix), 45)
        self.assertEqual(
            len(c["process"]) * len(c["temperature_c"]) * len(c["supply_v"]["v1"]), 45
        )
        self.assertEqual(c["process"], ["tt", "ss", "ff", "sf", "fs"])
        self.assertEqual(req["backend"], "batch")
        self.assertEqual(req["analysis"], {"kind": "op", "args": ""})
        self.assertEqual(req["options"]["timeout_s"], 300)
        self.assertEqual(
            [m["name"] for m in req["measurements"]],
            [cr.MEAS_PREFIX + m.name for m in self.exp.measurements],
        )
        self.assertNotIn("spice", req["measurements"][0])  # `expr` form: .meas cannot do op

    def test_explicit_point_list_is_not_a_grid(self):
        subset = [cr.Corner("tt", 27.0, 3.3), cr.Corner("ss", -40.0, 2.97), cr.Corner("ff", 125.0, 3.63)]
        with self.assertRaises(cr.HarnessError) as raised:
            cr.batch_axes(subset)
        msg = str(raised.exception)
        # the diagnostic names the required cross product (3 x 3 x 3 = 27)...
        self.assertIn("3 process", msg)
        self.assertIn("3 temperature", msg)
        self.assertIn("3 supply", msg)
        self.assertIn("27 corners", msg)
        # ...and no longer advises `--backend local`, which a grid refuses
        self.assertNotIn("--backend local", msg)

    def test_batch_netlist_leaves_lib_temp_and_supply_to_klt(self):
        text = cr.build_batch_netlist(self.exp, ["V1 VDD 0 'vsup'", "R1 VDD 0 1k"], self.matrix)
        self.assertIn(".param vsup=3.3", text)
        self.assertIn(".option wnflag=1", text)
        cards = [ln.split()[0].lower() for ln in text.splitlines() if ln and not ln.startswith("*")]
        self.assertNotIn(".lib", cards)
        self.assertNotIn(".temp", cards)
        self.assertTrue(text.rstrip().endswith(".end"))
        # the fleet runner ignores options.ngspice_init (sim_common.FLEET_NOTE) and
        # neither backend stages sim/spiceinit, so the netlist itself carries a
        # `set ng_nomodcheck` control block or native-device decks abort on the
        # BSIM parameter check
        self.assertIn("set ng_nomodcheck", text)


class ReportMapping(unittest.TestCase):
    def setUp(self):
        self.exp = cr.load_experiment(EXPERIMENT)
        self.matrix = full_matrix(self.exp)
        self.units = cr.sweep_units(self.exp)
        self.corners_dir = REPO / "sim" / "bias-core-smoke" / "corners" / "TEST"

    def test_results_have_the_local_schema_and_apply_manifest_limits(self):
        report = fake_report(self.matrix)
        results = cr.results_from_reports(
            self.exp, self.matrix, [(u, report) for u in self.units], self.corners_dir, 300
        )
        self.assertEqual(len(results), 45)
        self.assertTrue(all(r["pass"] for r in results))
        local_keys = {
            "corner_id", "process", "temperature_c", "supply_v", "ngspice_exit", "timed_out",
            "killed_by_signal", "killed_by_signal_name", "elapsed_s", "timeout_s",
            "measurements", "pass", "log",
        }
        self.assertTrue(local_keys <= set(results[0]))
        out_of_window = fake_report(self.matrix, vref=2.0)
        bad = cr.results_from_reports(
            self.exp, self.matrix, [(u, out_of_window) for u in self.units], self.corners_dir, 300
        )
        self.assertFalse(any(r["pass"] for r in bad))
        self.assertIn("above max", bad[0]["measurements"][0]["reason"])

    def test_corner_missing_from_report_fails_not_passes(self):
        missing = self.matrix[7].id
        report = fake_report(self.matrix, drop=missing)
        results = cr.results_from_reports(
            self.exp, self.matrix, [(u, report) for u in self.units], self.corners_dir, 300
        )
        failed = [r["corner_id"] for r in results if not r["pass"]]
        self.assertEqual(failed, [missing])

    def test_fleet_pdk_commit_parsing(self):
        self.assertEqual(cr.fleet_pdk_commit(f"open_pdks {PINNED}"), PINNED)
        self.assertEqual(cr.fleet_pdk_commit("something else"), "unknown")


class SubmitWithStubbedKlt(unittest.TestCase):
    def setUp(self):
        path = klt_first(STUB_KLT, os.environ["PATH"])
        self.tmp = Path(tempfile.mkdtemp(prefix="corner-run-batch-"))
        self.log = self.tmp / "klt.log"
        self.exp = cr.load_experiment(EXPERIMENT)
        self.matrix = full_matrix(self.exp)
        self.saved_env = dict(os.environ)
        os.environ["PATH"] = path
        os.environ["STUB_KLT_LOG"] = str(self.log)
        report = self.tmp / "report.json"
        report.write_text(json.dumps(fake_report(self.matrix)))
        os.environ["STUB_KLT_REPORT"] = str(report)
        os.environ.pop("STUB_KLT_FAIL", None)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved_env)

    def request(self):
        return cr.build_batch_request(self.exp, make_pdk(), self.matrix, 300)

    def test_submit_records_fleet_provenance(self):
        report, fleet = cr.submit_batch(
            self.exp, self.matrix, "* netlist\n.end\n", self.request(), self.tmp / "run"
        )
        self.assertEqual(len(report["corners"]), 45)
        self.assertEqual(fleet["pdk"]["installed_commit"], PINNED)
        self.assertEqual(fleet["batch"]["job_id"], "job-123")
        self.assertEqual(fleet["batch"]["klt_client"], "klt 9.9.9-stub")
        self.assertEqual(len(self.log.read_text().splitlines()), 1)  # one grid request, not 45
        self.assertTrue((self.tmp / "run" / "batch" / "request.json").is_file())

    def test_submit_failure_is_reported_verbatim_without_local_fallback(self):
        os.environ["STUB_KLT_FAIL"] = "1"
        with self.assertRaises(cr.HarnessError) as ctx:
            cr.submit_batch(
                self.exp, self.matrix, "* netlist\n.end\n", self.request(), self.tmp / "run"
            )
        self.assertIn("batch_no_capacity: fleet refused the job", str(ctx.exception))
        self.assertIn("not falling back to a local grid", str(ctx.exception))
        self.assertEqual(len(self.log.read_text().splitlines()), 1)  # no retry via another path

    def test_stdout_that_is_json_but_not_an_object_surfaces_the_fleet_diagnostic(self):
        """A refused submit whose stdout is `[]` reaches this check instead of raising
        from the submit helper (issue #530): the diagnostic is quoted, not lost."""
        os.environ["STUB_KLT_FAIL"] = "1"
        os.environ["STUB_KLT_FAIL_STDOUT"] = "[]"
        with self.assertRaises(cr.HarnessError) as ctx:
            cr.submit_batch(
                self.exp, self.matrix, "* netlist\n.end\n", self.request(), self.tmp / "run"
            )
        self.assertIn("status NO-JSON", str(ctx.exception))
        self.assertIn("klt stdout (verbatim): []", str(ctx.exception))
        self.assertIn("batch_no_capacity: fleet refused the job", str(ctx.exception))
        self.assertEqual(len(self.log.read_text().splitlines()), 1)  # no retry via another path

    # ------------------------------------------------------------------
    # issue #850: the report the caller grades is the one document that passed
    # validation, read once -- never a second read of the file
    # ------------------------------------------------------------------

    def test_the_report_returned_is_the_document_that_passed_validation_read_once(self):
        """Issue #833's replacement fixture at the batch driver: a usable report on the first read, a document without
        corners on the second.  The old path validated the first read and graded the second, so the measurements and the
        fleet job id came from a document nothing had checked."""
        first = fake_report(self.matrix)
        rp = self.tmp / "run" / "batch" / "report.json"
        patch, reads = replaced_report(rp, json.dumps(first), json.dumps(REPLACED_WITH))
        with patch:
            report, fleet = cr.submit_batch(
                self.exp, self.matrix, "* netlist\n.end\n", self.request(), self.tmp / "run"
            )
        self.assertEqual(report, first)
        self.assertEqual(len(report["corners"]), 45)
        self.assertEqual(fleet["batch"]["job_id"], "job-123")
        self.assertEqual(reads, [rp])  # one read: the second document never took part
        self.assertEqual(json.loads(rp.read_text()), first)  # what klt wrote is still what is on disk

    def test_what_the_batch_driver_accepts_is_what_usable_report_accepts(self):
        """The acceptance criterion is unchanged: a JSON object carrying `corners` (an empty or error-only list
        included) is returned as klt wrote it; anything else is the refusal, quoting klt's stdout verbatim."""
        for i, (case, body, rep) in enumerate(REPORT_BODIES):
            with self.subTest(case=case):
                Path(os.environ["STUB_KLT_REPORT"]).write_text(body)
                run_dir, subdir = self.tmp / f"run-{i}", "batch"
                if rep is not None:
                    report, _ = cr.submit_batch(
                        self.exp, self.matrix, "* netlist\n.end\n", self.request(), run_dir, subdir
                    )
                    self.assertEqual(report, rep)
                    continue
                with self.assertRaises(cr.HarnessError) as ctx:
                    cr.submit_batch(self.exp, self.matrix, "* netlist\n.end\n", self.request(), run_dir, subdir)
                msg = str(ctx.exception)
                self.assertIn("batch submit produced no usable report", msg)
                self.assertIn("not falling back to a local grid", msg)
                self.assertIn(f"klt stdout (verbatim): {body.strip()}", msg)
                self.assertIn("klt stderr (verbatim): ", msg)
                self.assertEqual((run_dir / subdir / "report.json").read_text(), body)  # refused as written, not rewritten
        self.assertEqual(len(self.log.read_text().splitlines()), len(REPORT_BODIES))  # one klt run per case, no retry

    def test_request_carries_capacity_wait_and_zero_disables_it(self):
        req = cr.build_batch_request(self.exp, make_pdk(), self.matrix, 300, capacity_wait_s=600)
        self.assertEqual(req["batch"]["capacity_wait_s"], 600)
        req0 = cr.build_batch_request(self.exp, make_pdk(), self.matrix, 300)
        self.assertNotIn("capacity_wait_s", req0["batch"])

    def test_default_wait_for_capacity_is_600(self):
        self.assertEqual(cr.parse_args([]).wait_for_capacity, 600.0)

    def test_concurrency_cap_refusal_is_a_single_klt_run(self):
        counter = self.tmp / "capfail-noretry.count"
        counter.write_text("0")
        os.environ["STUB_KLT_CAPFAIL"] = str(counter)
        with self.assertRaises(cr.HarnessError):
            cr.submit_batch(
                self.exp, self.matrix, "* netlist\n.end\n",
                self.request(), self.tmp / "run-noretry",
            )
        self.assertEqual(len(self.log.read_text().splitlines()), 1)  # one refusal, no retry

    def test_runner_pdk_stamp_wins_over_client_side_provenance(self):
        report = fake_report(self.matrix, fleet_commit="c" * 40)
        Path(os.environ["STUB_KLT_REPORT"]).write_text(json.dumps(report))
        _, fleet = cr.submit_batch(
            self.exp, self.matrix, "* netlist\n.end\n", self.request(), self.tmp / "run"
        )
        self.assertEqual(fleet["pdk"]["installed_commit"], "c" * 40)
        self.assertIn("c" * 40, fleet["batch"]["fleet_pdk_version"])

    def test_runner_without_pdk_stamp_is_unknown_not_pinned(self):
        report = fake_report(self.matrix)
        del report["environment"]["remote"]["worker_environment"]
        Path(os.environ["STUB_KLT_REPORT"]).write_text(json.dumps(report))
        _, fleet = cr.submit_batch(
            self.exp, self.matrix, "* netlist\n.end\n", self.request(), self.tmp / "run"
        )
        self.assertEqual(fleet["pdk"]["installed_commit"], "unknown")

    def test_render_record_cites_fleet_backend_and_flags_pdk_mismatch(self):
        _, fleet = cr.submit_batch(
            self.exp, self.matrix, "* netlist\n.end\n", self.request(), self.tmp / "run"
        )
        record = self.minimal_record(fleet, fleet_commit="0" * 40)
        text = cr.render_record(record)
        self.assertIn("klt sim --backend batch", text)
        self.assertIn("job-123", text)
        self.assertIn("MISMATCH", text)
        record_ok = self.minimal_record(fleet, fleet_commit=PINNED)
        self.assertIn("matches sim/pdk.json pin", cr.render_record(record_ok))

    # ------------------------------------------------------------------
    # issue #333: an UNSTAMPED fleet run is not a mismatch
    # ------------------------------------------------------------------
    #
    # `fleet_pdk_commit()` returns the string `"unknown"` when the runner's stamp carries
    # no 40-hex commit, and this path used to compare that against the pin with `!=`.  So
    # a fleet run that simply never said what it ran was recorded as
    # `**MISMATCH vs sim/pdk.json pin**` and reported as one on stderr.  These assert the
    # three states are distinguishable in BOTH the JSON field and the rendered text.

    def test_an_unreported_runner_commit_is_not_reported_not_a_mismatch(self):
        _, fleet = cr.submit_batch(
            self.exp, self.matrix, "* netlist\n.end\n", self.request(), self.tmp / "run"
        )
        record = self.minimal_record(fleet, fleet_commit="unknown")
        self.assertEqual(record["pdk"]["fleet_matches_pin"], "not-reported")
        self.assertIs(record["pdk"]["matches_pin"], False)  # still not a pass
        text = cr.render_record(record)
        self.assertNotIn("MISMATCH", text)
        self.assertNotIn("matches sim/pdk.json pin", text)
        self.assertIn(sim_common.fleet_pin_state("not-reported"), text)

    def test_the_three_batch_pin_states_are_distinct_in_field_and_text(self):
        _, fleet = cr.submit_batch(
            self.exp, self.matrix, "* netlist\n.end\n", self.request(), self.tmp / "run"
        )
        want = {PINNED: "match", "0" * 40: "mismatch", "unknown": "not-reported"}
        rendered = {}
        for commit, verdict in want.items():
            rec = self.minimal_record(fleet, fleet_commit=commit)
            self.assertEqual(rec["pdk"]["fleet_matches_pin"], verdict, commit)
            # the host's own install is kept, never overwritten by the fleet's
            self.assertEqual(rec["pdk"]["local_installed_commit"], LOCAL_COMMIT)
            rendered[verdict] = cr.render_record(rec).splitlines()
        pdk_lines = {v: next(l for l in ls if l.startswith("- **PDK**")) for v, ls in rendered.items()}
        self.assertEqual(len(set(pdk_lines.values())), 3, pdk_lines)
        self.assertIn("MISMATCH", pdk_lines["mismatch"])
        for v in ("match", "not-reported"):
            self.assertNotIn("MISMATCH", pdk_lines[v], v)

    def test_a_batch_record_states_what_an_equal_commit_does_not_establish(self):
        _, fleet = cr.submit_batch(
            self.exp, self.matrix, "* netlist\n.end\n", self.request(), self.tmp / "run"
        )
        limit = self.minimal_record(fleet, fleet_commit=PINNED)["pdk"]["fleet_pin_limit"]
        self.assertEqual(limit, sim_common.PIN_COMMIT_LIMIT)
        self.assertIn("not proof", limit)

    def test_an_unstamped_report_flows_into_the_not_reported_verdict(self):
        """Not a hand-set `"unknown"`: the whole path from a report with no
        `worker_environment` through to the verdict."""
        report = fake_report(self.matrix)
        del report["environment"]["remote"]["worker_environment"]
        Path(os.environ["STUB_KLT_REPORT"]).write_text(json.dumps(report))
        _, fleet = cr.submit_batch(
            self.exp, self.matrix, "* netlist\n.end\n", self.request(), self.tmp / "run"
        )
        self.assertEqual(fleet["pdk"]["installed_commit"], "unknown")
        block = cr.fleet_pdk_block(fleet["pdk"]["installed_commit"], LOCAL_COMMIT, PIN)
        self.assertEqual(block["fleet_matches_pin"], "not-reported")

    # ------------------------------------------------------------------
    # a multi-sweep experiment submits one fleet job per sweep (issue #327)
    # ------------------------------------------------------------------

    def two_sweep_fleet(self, commit1, commit2):
        """Submit twice through the real `submit_batch`, each report stamped by its own
        runner, and fold them the way `main()` does."""
        subs = []
        for i, commit in enumerate((commit1, commit2), start=1):
            rep = fake_report(self.matrix, fleet_commit=commit)
            rep["environment"]["remote"]["job_id"] = f"job-{i}"
            rep["environment"]["engine_version"] = f"4{i}"
            Path(os.environ["STUB_KLT_REPORT"]).write_text(json.dumps(rep))
            _, info = cr.submit_batch(
                self.exp, self.matrix, "* netlist\n.end\n", self.request(),
                self.tmp / "run", subdir=f"batch-sweep{i}",
            )
            subs.append((f"batch-sweep{i}", info))
        return cr.merge_fleet(subs)

    def multi_record(self, fleet):
        rec = self.minimal_record(fleet, fleet_commit=PINNED)
        pdk = {"variant": "sky130A", **fleet["pdk"]}
        pdk.update(cr.fleet_pdk_block(fleet["pdk_commits"], LOCAL_COMMIT, PIN))
        rec["pdk"] = pdk
        rec["tools"]["ngspice"] = fleet["ngspice"]
        return rec

    def test_an_off_pin_second_sweep_makes_the_record_a_mismatch(self):
        fleet = self.two_sweep_fleet(PINNED, "0" * 40)
        rec = self.multi_record(fleet)
        self.assertEqual(rec["pdk"]["fleet_matches_pin"], "mismatch")
        self.assertIs(rec["pdk"]["matches_pin"], False)
        self.assertIn("0" * 40, rec["pdk"]["installed_commit"])
        self.assertIn(PINNED, rec["pdk"]["installed_commit"])
        self.assertIn("MISMATCH", cr.render_record(rec))

    def test_an_unstamped_first_sweep_does_not_hide_an_off_pin_second(self):
        fleet = self.two_sweep_fleet("unknown", "0" * 40)
        self.assertEqual(
            cr.fleet_pdk_block(fleet["pdk_commits"], LOCAL_COMMIT, PIN)["fleet_matches_pin"],
            "mismatch",
        )

    def test_both_sweeps_on_pin_keep_every_submissions_provenance(self):
        fleet = self.two_sweep_fleet(PINNED, PINNED)
        rec = self.multi_record(fleet)
        self.assertEqual(rec["pdk"]["fleet_matches_pin"], "match")
        self.assertEqual(rec["pdk"]["installed_commit"], PINNED)
        subs = rec["batch"]["submissions"]
        self.assertEqual([x["job_id"] for x in subs], ["job-1", "job-2"])
        for x in subs:
            self.assertEqual(x["installed_commit"], PINNED)
            self.assertEqual(x["models_lib_sha256"], "ab" * 32)
            self.assertEqual(x["remote"]["runner_klt_version"], "0.7.1-runner")
        self.assertEqual(rec["tools"]["ngspice"], "ngspice 41 (fleet) / ngspice 42 (fleet)")
        text = cr.render_record(rec)
        self.assertIn("Fleet submissions (one per sweep)", text)
        self.assertIn("job-1", text)
        self.assertIn("job-2", text)
        self.assertIn(f"open_pdks {PINNED}", text.split("Fleet submissions")[1])

    def test_fleet_pdk_block_takes_one_commit_or_many(self):
        self.assertEqual(cr.fleet_pdk_block(PINNED, LOCAL_COMMIT, PIN)["fleet_matches_pin"], "match")
        self.assertEqual(
            cr.fleet_pdk_block([PINNED, "0" * 40], LOCAL_COMMIT, PIN)["fleet_matches_pin"], "mismatch"
        )

    def minimal_record(self, fleet, fleet_commit):
        units = cr.sweep_units(self.exp)
        results = cr.results_from_reports(
            self.exp, self.matrix, [(u, fake_report(self.matrix)) for u in units], EXPERIMENT / "corners" / "TEST", 300
        )
        pdk = {"variant": "sky130A", **fleet["pdk"], "installed_commit": fleet_commit}
        pdk.update(cr.fleet_pdk_block(fleet_commit, LOCAL_COMMIT, PIN))
        return {
            "record_id": "TEST",
            "timestamp": "2026-10-23T00:00:00Z",
            "author": "test",
            "supersedes": "",
            "experiment": {
                "slug": "bias-core-smoke", "title": "t", "claim": "c",
                "provenance": "schematic", "provenance_source": "x",
                "statistical_convention": "N/A",
            },
            "pdk": pdk,
            "tools": {"ngspice": fleet["ngspice"], "xschem": "x", "platform": "p", "python": "3"},
            "git": {"sha": "abc", "branch": "b", "dirty": False},
            "matrix": {
                "process": ["tt"], "temperature_c": [27.0], "supply_v": [3.3], "n_points": 1,
                "is_subset": False, "subset_reason": "", "point_ids": ["tt_27c_3.30v"],
            },
            "corners": results[:1],
            "spread_checks": [],
            "overall_pass": True,
            "links": {k: "x" for k in ("testbench", "netlist_snapshot", "corners_dir", "json", "manifest", "artifact_manifest", "artifact_summary")},
            "backend": "batch",
            "batch": fleet["batch"],
        }


class LocalRunWithStubbedProbe(unittest.TestCase):
    """`run_local` -- ONE point as one `klt sim --backend local` request -- with the klt call stubbed at
    `sim_common.run_local_probe` (issue #850): the stub writes klt's stdout and stderr where klt would and returns
    klt's exit status, so what runs is what the runner does with the report it was left.  No klt is needed on PATH."""

    SUBDIR = "local-tt_27c_3.30v"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="corner-run-local-")
        self.addCleanup(self.tmp.cleanup)
        self.run_dir = Path(self.tmp.name) / "run"
        self.exp = cr.load_experiment(EXPERIMENT)
        self.corner = cr.Corner("tt", 27.0, 3.3)
        self.pdk = make_pdk()
        self.probe_dirs = []

    def run_local(self, stdout, stderr="", returncode=0):
        """`cr.run_local` on the one point, klt answering `stdout`/`stderr` and exiting with `returncode`."""
        def probe(d):
            self.probe_dirs.append(d)
            (d / "report.json").write_text(stdout)
            (d / "klt.stderr").write_text(stderr)
            return subprocess.CompletedProcess(["klt", "sim"], returncode, stdout, stderr)

        request = cr.build_batch_request(self.exp, self.pdk, [self.corner], 300, backend="local")
        with mock.patch.object(sim_common, "run_local_probe", probe):
            return cr.run_local(
                self.exp, self.pdk, self.corner, "* netlist\n.end\n", request, self.run_dir, self.SUBDIR
            )

    def test_the_report_returned_is_the_document_that_passed_validation_read_once(self):
        """Issue #833's replacement fixture at the local driver: a usable report on the first read, a document without
        corners on the second.  The old path validated the first read and returned the second."""
        first = fake_report([self.corner])
        rp = self.run_dir / self.SUBDIR / "report.json"
        patch, reads = replaced_report(rp, json.dumps(first), json.dumps(REPLACED_WITH))
        with patch:
            report = self.run_local(json.dumps(first))
        self.assertEqual(report, first)
        self.assertEqual(len(report["corners"]), 1)
        self.assertEqual(reads, [rp])  # one read: the second document never took part
        self.assertEqual(json.loads(rp.read_text()), first)  # what klt wrote is still what is on disk
        self.assertEqual(self.probe_dirs, [self.run_dir / self.SUBDIR])  # one klt run, in the request's own directory
        d = self.run_dir / self.SUBDIR
        self.assertEqual(json.loads((d / "request.json").read_text())["backend"], "local")
        self.assertEqual((d / "netlist.spice").read_text(), "* netlist\n.end\n")

    def test_what_the_local_driver_accepts_is_what_usable_report_accepts(self):
        """The acceptance criterion is unchanged: a JSON object carrying `corners` (an empty or error-only list
        included) is returned as klt wrote it; anything else is the refusal, quoting klt's stdout and stderr verbatim."""
        for i, (case, body, rep) in enumerate(REPORT_BODIES):
            with self.subTest(case=case):
                self.run_dir = Path(self.tmp.name) / f"run-{i}"
                if rep is not None:
                    self.assertEqual(self.run_local(body, stderr="klt: a notice\n"), rep)
                    continue
                with self.assertRaises(cr.HarnessError) as ctx:
                    self.run_local(body, stderr="klt: a notice\n", returncode=2)
                msg = str(ctx.exception)
                self.assertIn(f"local klt sim produced no usable report for {self.corner.id} (klt exit 2)", msg)
                self.assertIn(f"klt stdout (verbatim): {body.strip()}", msg)
                self.assertIn("klt stderr (verbatim): klt: a notice", msg)
                self.assertEqual((self.run_dir / self.SUBDIR / "report.json").read_text(), body)


class StubSelection(FixtureSelectionTests, unittest.TestCase):
    """Issue #539: the submit tests run the tracked stub or do not run at all.

    A stub that is merely first on PATH is not enough.  Where it cannot be executed,
    PATH lookup goes on to the next entry and whatever `klt` is there answers -- on a
    dispatch worker, the installed client.  So `setUp` checks what `klt` resolves to,
    on the PATH the submit itself will use, and that the stub executes, before the
    first call; when either fails it stops, naming the expected and the resolved path.

    The tests are the shared ones (klt_fixture.py); this class names the submit
    `setUp` they exercise, so running this file alone still covers it."""

    SUBMIT = (SubmitWithStubbedKlt, "test_submit_records_fleet_provenance")
    TARGETS = ((SUBMIT, STUB_KLT),)


class RefuseExistingHelper(unittest.TestCase):
    """Net-new coverage for `sim_common.refuse_existing` (issue #369): the helper
    is the append-only refusal for sim/ evidence at 13 call sites and had none."""

    def test_a_collision_aborts_naming_that_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "rec.md"
            existing.write_text("prior evidence\n")
            with self.assertRaises(SystemExit) as ctx:
                sim_common.refuse_existing((existing, Path(tmp) / "rec.json"))
            self.assertEqual(str(ctx.exception), f"{existing} exists -- sim/ is append-only")

    def test_no_collision_returns_silently(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = (Path(tmp) / "rec.md", Path(tmp) / "rec.json")
            self.assertIsNone(sim_common.refuse_existing(paths))


class WriteSelftestRecordCollision(unittest.TestCase):
    """`write_selftest_record` used to raise a pathless `record exists --
    append-only`, so an operator could not tell whether the `.md` or the `.json`
    was in the way (issue #369). The refusal must name the colliding path and
    write nothing."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="selftest-record-")
        self.addCleanup(self.tmp.cleanup)
        self.rec_dir = Path(self.tmp.name) / "records"
        self.rec_dir.mkdir()

    def test_existing_md_names_the_md_and_writes_nothing(self):
        existing = self.rec_dir / "REC.md"
        existing.write_text("prior record\n")
        with self.assertRaises(SystemExit) as ctx:
            sim_common.write_selftest_record(self.rec_dir, "REC", {"record_id": "REC"}, ["- line"])
        self.assertEqual(str(ctx.exception), f"{existing} exists -- sim/ is append-only")
        self.assertFalse((self.rec_dir / "REC.json").exists())

    def test_json_only_collision_names_the_json_the_old_message_could_not(self):
        existing = self.rec_dir / "REC.json"
        existing.write_text("{}\n")
        with self.assertRaises(SystemExit) as ctx:
            sim_common.write_selftest_record(self.rec_dir, "REC", {"record_id": "REC"}, ["- line"])
        self.assertEqual(str(ctx.exception), f"{existing} exists -- sim/ is append-only")
        self.assertFalse((self.rec_dir / "REC.md").exists())

    def test_a_clean_record_still_writes_both_files(self):
        sim_common.write_selftest_record(
            self.rec_dir, "REC", {"record_id": "REC"}, ["# REC", "- line"]
        )
        self.assertEqual(json.loads((self.rec_dir / "REC.json").read_text()), {"record_id": "REC"})
        self.assertEqual((self.rec_dir / "REC.md").read_text(), "# REC\n- line")


class MainRecordCollision(unittest.TestCase):
    """`main()`'s five-path append-only guard now routes through
    `sim_common.refuse_existing` (issue #369): a collision aborts with
    SystemExit naming the path -- not a HarnessError with the old wording --
    before anything is written under sim/.

    The experiment lives in a tmp dir (a copy of bias-core-smoke's manifest with
    an absolute schematic path), and the evidence-store roots are repointed
    there too, so no repo path is ever created.
    """

    REC_ID = "20260101-120000-deadbee"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="corner-run-collision-")
        self.addCleanup(self.tmp.cleanup)
        self.exp_dir = Path(self.tmp.name) / "experiment"
        self.exp_dir.mkdir()
        manifest = json.loads((EXPERIMENT / "experiment.json").read_text())
        manifest["schematic"] = str(EXPERIMENT / manifest["schematic"])
        (self.exp_dir / "experiment.json").write_text(json.dumps(manifest))
        # Deterministic record id: frozen clock, frozen git sha, fake PDK pinned
        # to the pin (matches_pin -> True, no --allow-pdk-mismatch needed).
        for patch in (
            mock.patch.object(cr, "datetime", FixedDatetime),
            mock.patch.object(cr, "git_state",
                              lambda: {"sha": "deadbee", "branch": "test", "dirty": False}),
            mock.patch.object(cr, "resolve_pdk", lambda pin: make_pdk()),
            mock.patch.object(evidence_store, "STAGE_ROOT", self.exp_dir / ".stage"),
            mock.patch.object(evidence_store, "MANIFEST_DIR", self.exp_dir / ".manifests"),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def guarded_paths(self):
        exp = cr.load_experiment(self.exp_dir)
        return {
            "record_md": exp.dir / "records" / f"{self.REC_ID}.md",
            "record_json": exp.dir / "records" / f"{self.REC_ID}.json",
            "snapshot": exp.dir / "netlist-snapshots" / f"{self.REC_ID}.spice",
            "stage_dir": evidence_store.stage_dir_for(exp.slug, self.REC_ID),
            "artifact_manifest": evidence_store.manifest_path(exp.slug, self.REC_ID),
        }

    def place(self, colliding, as_dir=False):
        colliding.parent.mkdir(parents=True, exist_ok=True)
        if as_dir:
            colliding.mkdir()
            (colliding / "staged-bytes").write_text("raw log\n")
        else:
            colliding.write_text("prior evidence\n")

    def assert_refusal(self, colliding):
        self.place(colliding)
        with self.assertRaises(SystemExit) as ctx:
            cr.main([str(self.exp_dir)])
        self.assertEqual(str(ctx.exception), f"{colliding} exists -- sim/ is append-only")

    def test_existing_record_md_refuses_and_names_the_md(self):
        self.assert_refusal(self.guarded_paths()["record_md"])

    def test_existing_record_json_without_md_refuses_and_names_the_json(self):
        self.assert_refusal(self.guarded_paths()["record_json"])

    def test_existing_netlist_snapshot_refuses_and_names_the_snapshot(self):
        self.assert_refusal(self.guarded_paths()["snapshot"])

    def test_existing_stage_dir_refuses_and_names_the_dir(self):
        self.assert_refusal(self.guarded_paths()["stage_dir"])

    def test_existing_artifact_manifest_refuses_and_names_the_manifest(self):
        self.assert_refusal(self.guarded_paths()["artifact_manifest"])

    def test_collision_exits_status_1_from_a_real_process(self):
        # End-to-end: the guard's SystemExit carries a string code, which the
        # interpreter turns into exit status 1 with the message on stderr.
        # Assert that real exit status from a child interpreter rather than
        # assuming it from the exception type.
        existing = self.guarded_paths()["record_md"]
        self.place(existing)
        proc = subprocess.run(
            [sys.executable, "-I", "-c", COLLISION_CHILD, str(BIN), str(self.exp_dir)],
            capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn(f"{existing} exists -- sim/ is append-only", proc.stderr)


ALL_EXPERIMENTS = [
    "bias-core-smoke", "bias-core-startup", "temp-core-startup",
    "temp-core-startup-en-delayed", "native-device-characterization",
    "por-output-chain-deglitch", "dr003-rows-startup-check",
    "dr003-rows-temp-core-startup-check", "dr003-rows-temp-core-startup-en-delayed-check",
    "dr003-rows-temp-core-startup-control", "dr003-rows-temp-core-startup-en-delayed-control",
    "dr003-rows-por-chain-check",
]


def unit_report(exp, unit, matrix, supply_key="va", param=None, drop=None, decoys=()):
    """A klt report for one sweep unit: every owned measurement mid-window, so a
    value that lands in the wrong place or goes missing changes the grade."""
    corners = []
    for c in matrix:
        if c.id == drop:
            continue
        ms = []
        for m in unit.measurements:
            lo = m.min if m.min is not None else 0.0
            hi = m.max if m.max is not None else lo + 1.0
            ms.append({"name": cr.MEAS_PREFIX + m.name, "value": (lo + hi) / 2, "unit": m.unit})
        ms += [{"name": cr.MEAS_PREFIX + n, "value": v, "unit": ""} for n, v in decoys]
        row = {
            "process": c.process, "temperature_c": c.temp_c, "status": "pass",
            "runtime_s": 1.0, "measurements": ms, "diagnostics": [],
        }
        if param:
            row["params"] = {param: c.supply_v}
        else:
            row["supply_v"] = {supply_key: c.supply_v}
        corners.append(row)
    return {"status": "pass", "corners": corners}


class AllManifestsBuildRequests(unittest.TestCase):
    """Issue #327: every corner-runner manifest becomes a runnable klt request."""

    def test_every_manifest_builds_a_request_for_its_full_matrix(self):
        for slug in ALL_EXPERIMENTS:
            exp = cr.load_experiment(REPO / "sim" / slug)
            matrix = full_matrix(exp)
            units = cr.sweep_units(exp)
            self.assertTrue(units, slug)
            for unit in units:
                req = cr.build_batch_request(exp, make_pdk(), matrix, 300, unit=unit)
                self.assertEqual(req["backend"], "batch", slug)
                self.assertEqual(req["analysis"]["kind"], unit.analysis.split()[0], slug)
                for m in req["measurements"]:
                    self.assertTrue(m["name"].startswith(cr.MEAS_PREFIX), (slug, m["name"]))
                    self.assertNotRegex(m["expr"], r"\bnlast\b|\bdc\d+\.", (slug, m["expr"]))

    def test_local_request_is_the_same_request_without_the_batch_block(self):
        exp = cr.load_experiment(REPO / "sim" / "temp-core-startup")
        point = [cr.Corner("tt", 27.0, 3.3)]
        fleet = cr.build_batch_request(exp, make_pdk(), point, 300, 600)
        local = cr.build_batch_request(exp, make_pdk(), point, 300, 600, backend="local")
        self.assertEqual(local["backend"], "local")
        self.assertNotIn("batch", local)
        fleet.pop("batch"), fleet.pop("backend"), local.pop("backend")
        self.assertEqual(fleet, local)

    def test_measurement_names_cannot_shadow_circuit_nodes(self):
        # klt runs `let <name> = <expr>` in the node-vector plot; an unprefixed
        # `ptat` would replace v(ptat) with a scalar and zero every later guard.
        exp = cr.load_experiment(REPO / "sim" / "temp-core-startup")
        req = cr.build_batch_request(exp, make_pdk(), full_matrix(exp), 300)
        names = {m["name"] for m in req["measurements"]}
        self.assertIn("meas_ptat", names)
        self.assertNotIn("ptat", names)

    def test_startup_helper_is_inlined_at_every_use(self):
        exp = cr.load_experiment(REPO / "sim" / "temp-core-startup")
        req = cr.build_batch_request(exp, make_pdk(), full_matrix(exp), 300)
        by = {m["name"]: m["expr"] for m in req["measurements"]}
        self.assertEqual(by["meas_ptat"], "v(ptat)[(length(v(ptat))-1)]")
        self.assertEqual(
            by["meas_ptat_settled"],
            "abs(v(ptat)[(length(v(ptat))-1)] - v(ptat)[(length(v(ptat))-1)-100])",
        )

    def test_helper_substitution_keeps_multiplication_grouping(self):
        # a helper used multiplicatively must stay grouped when inlined:
        # `nlast*2` is `(length(v(x))-1)*2`, not `length(v(x))-1*2` (= length-2)
        self.assertEqual(
            cr.request_expr("nlast*2", {"nlast": "length(v(x))-1"}),
            "(length(v(x))-1)*2",
        )
        # an index helper in brackets keeps working with the grouping too
        self.assertEqual(
            cr.request_expr("v(x)[nlast-100]", {"nlast": "length(v(x))-1"}),
            "v(x)[(length(v(x))-1)-100]",
        )

    def test_startup_supply_is_a_parameter_axis_at_both_ends_of_the_range(self):
        for slug in ("bias-core-startup", "temp-core-startup", "temp-core-startup-en-delayed",
                     "dr003-rows-startup-check", "dr003-rows-temp-core-startup-check",
                     "dr003-rows-temp-core-startup-en-delayed-check",
                     "dr003-rows-temp-core-startup-control",
                     "dr003-rows-temp-core-startup-en-delayed-control"):
            exp = cr.load_experiment(REPO / "sim" / slug)
            req = cr.build_batch_request(exp, make_pdk(), full_matrix(exp), 300)
            self.assertEqual(req["corners"]["params"], {"vsup": exp.raw["corners"]["supply_v"]}, slug)
            self.assertNotIn("supply_v", req["corners"], slug)  # an alter cannot move a PWL source
            for end in (2.97, 3.63):
                one = cr.build_batch_request(exp, make_pdk(), [cr.Corner("tt", 27.0, end)], 300)
                self.assertEqual(one["corners"]["params"], {"vsup": [end]}, slug)
            text = cr.build_batch_netlist(
                exp, ["V1 VDD 0 PWL(0 0 'tramp' 'vsup' 'tstop' 'vsup')"], full_matrix(exp)
            )
            supplies = exp.raw["corners"]["supply_v"]
            self.assertIn(f".param vsup={supplies[len(supplies) // 2]:g}", text)  # the param the axis re-points


class NativeTwoSweeps(unittest.TestCase):
    def setUp(self):
        self.exp = cr.load_experiment(REPO / "sim" / "native-device-characterization")
        self.matrix = full_matrix(self.exp)
        self.units = cr.sweep_units(self.exp)
        self.out = REPO / "sim" / "native-device-characterization" / "corners" / "TEST"

    def test_each_sweep_is_its_own_request_with_its_own_measurements(self):
        self.assertEqual([u.analysis for u in self.units], ["dc vg -1.0 2.0 0.001", "dc vsw 0 3.63 0.001"])
        reqs = [cr.build_batch_request(self.exp, make_pdk(), self.matrix, 300, unit=u) for u in self.units]
        vg, vsw = ({m["name"] for m in r["measurements"]} for r in reqs)
        self.assertEqual(vg, {"meas_vth_n05l25", "meas_vth_n05l8", "meas_vth_n03l08"})
        self.assertFalse(vg & vsw)
        self.assertEqual(len(vg) + len(vsw), len(self.exp.measurements))
        for r in reqs:
            self.assertEqual(r["corners"]["supply_v"], {"va": [2.97, 3.3, 3.63]})

    def reports(self, **kw):
        return [(u, unit_report(self.exp, u, self.matrix, **kw)) for u in self.units]

    def test_join_is_by_corner_not_by_report_order(self):
        reports = self.reports()
        for _, rep in reports:
            rep["corners"].reverse()
        reports[1][1]["corners"].sort(key=lambda c: (c["temperature_c"], c["process"]))
        results = cr.results_from_reports(self.exp, self.matrix, reports, self.out, 300)
        self.assertEqual(len(results), 45)
        self.assertTrue(all(r["pass"] for r in results), [r["corner_id"] for r in results if not r["pass"]])

    def test_measurement_ownership_is_enforced_on_the_report(self):
        # a sweep-2 report that also carries a wild vth value must not be graded
        reports = [(u, unit_report(self.exp, u, self.matrix, decoys=[("vth_n05l25", 99.0)] if i else ()))
                   for i, u in enumerate(self.units)]
        results = cr.results_from_reports(self.exp, self.matrix, reports, self.out, 300)
        self.assertTrue(all(r["pass"] for r in results))

    def test_a_dropped_sweep_result_fails_that_corner_only(self):
        victim = self.matrix[11].id
        reports = [self.reports()[0], (self.units[1], unit_report(self.exp, self.units[1], self.matrix, drop=victim))]
        results = cr.results_from_reports(self.exp, self.matrix, reports, self.out, 300)
        self.assertEqual([r["corner_id"] for r in results if not r["pass"]], [victim])
        bad = next(r for r in results if r["corner_id"] == victim)
        self.assertIn("sweep2=missing", bad["batch_status"])
        self.assertTrue(any("not reported" in c["reason"] for c in bad["measurements"]))

    def test_a_missing_required_measurement_cannot_pass(self):
        reports = self.reports()
        for c in reports[0][1]["corners"]:
            c["measurements"] = c["measurements"][1:]  # drop vth_n05l25 everywhere
        results = cr.results_from_reports(self.exp, self.matrix, reports, self.out, 300)
        self.assertFalse(any(r["pass"] for r in results))


class BackendSelection(unittest.TestCase):
    def ns(self, **kw):
        base = dict(quick=False, backend="auto")
        base.update(kw)
        return argparse.Namespace(**base)

    def test_auto_sends_a_grid_to_the_fleet_and_one_point_to_local(self):
        grid = [cr.Corner("tt", 27.0, 3.3), cr.Corner("ss", 27.0, 3.3)]
        self.assertEqual(cr.resolve_backend(self.ns(), grid), "batch")
        self.assertEqual(cr.resolve_backend(self.ns(), grid[:1]), "local")
        self.assertEqual(cr.resolve_backend(self.ns(backend="batch"), grid), "batch")

    def test_quick_is_always_local(self):
        pts = [cr.Corner("tt", 27.0, 3.3), cr.Corner("ff", 125.0, 3.63)]
        self.assertEqual(cr.resolve_backend(self.ns(quick=True), pts), "local")
        self.assertEqual(cr.resolve_backend(self.ns(quick=True, backend="local"), pts), "local")

    def test_explicit_local_grid_is_refused_with_a_pointer_to_the_fleet(self):
        grid = [cr.Corner("tt", 27.0, 3.3), cr.Corner("ss", 27.0, 3.3)]
        with self.assertRaises(cr.HarnessError) as ctx:
            cr.resolve_backend(self.ns(backend="local"), grid)
        self.assertIn("--backend batch", str(ctx.exception))
        self.assertEqual(cr.resolve_backend(self.ns(backend="local"), grid[:1]), "local")

    def test_default_backend_is_auto_not_local(self):
        self.assertEqual(cr.parse_args([]).backend, "auto")


class StopAfterSimulation(Exception):
    pass


class CliDispatch(unittest.TestCase):
    """`main()` routes the selection to the right backend, once per request, and a
    refused local grid launches nothing. The simulators are fakes that count calls;
    evidence storage aborts the run before anything is written."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="corner-run-dispatch-")
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.exp_dir = root / "experiment"
        self.exp_dir.mkdir()
        manifest = json.loads((EXPERIMENT / "experiment.json").read_text())
        manifest["schematic"] = "tb.sch"
        (self.exp_dir / "experiment.json").write_text(json.dumps(manifest))
        (self.exp_dir / "tb.sch").write_text("v {xschem}\n")
        self.batch_calls, self.local_calls, self.netlists = [], [], []

        def fake_netlist(schematic, out_dir, pdk):
            self.netlists.append(schematic)
            out_dir.mkdir(parents=True, exist_ok=True)
            f = out_dir / "tb.spice"
            f.write_text("V1 VDD 0 'vsup'\nR1 VDD 0 1k\n.end\n")
            return f

        def fake_batch(exp, matrix, netlist, request, run_dir, subdir="batch"):
            self.batch_calls.append((list(matrix), request))
            return fake_report(matrix), {
                "pdk": {"installed_commit": PINNED, "lib_file": "x"}, "ngspice": "ngspice (fleet)",
                "batch": {"job_id": "j", "status": "pass", "runner_klt": "r", "fleet_pdk_version": "v"},
            }

        def fake_local(exp, pdk, corner, netlist, request, run_dir, subdir):
            self.local_calls.append((corner, request))
            return fake_report([corner])

        def stop(*a, **k):
            raise StopAfterSimulation()

        for patch in (
            mock.patch.object(cr, "datetime", FixedDatetime),
            mock.patch.object(cr, "git_state", lambda: {"sha": "deadbee", "branch": "t", "dirty": False}),
            mock.patch.object(cr, "resolve_pdk", lambda pin: make_pdk()),
            mock.patch.object(cr, "REPO_ROOT", root),
            mock.patch.object(cr, "BUILD_DIR", root / "build"),
            mock.patch.object(cr, "netlist_with_klt", fake_netlist),
            mock.patch.object(cr, "submit_batch", fake_batch),
            mock.patch.object(cr, "run_local", fake_local),
            mock.patch.object(evidence_store, "STAGE_ROOT", root / ".stage"),
            mock.patch.object(evidence_store, "MANIFEST_DIR", root / ".manifests"),
            mock.patch.object(evidence_store, "preflight", lambda: None),
            mock.patch.object(evidence_store, "store_run", stop),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def run_main(self, *argv):
        with self.assertRaises(StopAfterSimulation):
            cr.main([str(self.exp_dir), *argv])

    def test_bare_invocation_is_one_fleet_submission_and_no_local_run(self):
        self.run_main()
        self.assertEqual(len(self.batch_calls), 1)
        self.assertEqual(len(self.batch_calls[0][0]), 45)
        self.assertEqual(self.local_calls, [])

    def test_a_single_selected_point_is_one_local_run(self):
        self.run_main("--process", "tt", "--temp", "27", "--supply", "3.3", "--subset-reason", "probe")
        self.assertEqual(self.batch_calls, [])
        self.assertEqual([c.id for c, _ in self.local_calls], ["tt_27c_3.30v"])
        self.assertEqual(self.local_calls[0][1]["backend"], "local")

    def test_quick_visits_exactly_the_listed_points_in_order(self):
        exp = json.loads((self.exp_dir / "experiment.json").read_text())
        want = [cr.Corner(p, float(t), float(v)).id for p, t, v in exp["quick_subset"]]
        self.run_main("--quick", "--subset-reason", "liveness")
        self.assertEqual([c.id for c, _ in self.local_calls], want)
        self.assertEqual(self.batch_calls, [])

    def test_a_multi_point_selection_without_backend_goes_to_the_fleet(self):
        self.run_main("--process", "tt,ss", "--subset-reason", "two processes")
        self.assertEqual(len(self.batch_calls), 1)
        self.assertEqual(self.local_calls, [])

    def test_explicit_local_grid_is_refused_before_anything_launches(self):
        with self.assertRaises(cr.HarnessError) as ctx:
            cr.main([str(self.exp_dir), "--backend", "local"])
        self.assertIn("--backend batch", str(ctx.exception))
        self.assertEqual((self.batch_calls, self.local_calls, self.netlists), ([], [], []))

    def test_subset_reason_is_still_required(self):
        with self.assertRaises(cr.HarnessError):
            cr.main([str(self.exp_dir), "--process", "tt"])
        self.assertEqual((self.batch_calls, self.local_calls), ([], []))

    def test_dry_run_prints_requests_and_submits_nothing(self):
        with mock.patch("builtins.print") as out:
            self.assertEqual(cr.main([str(self.exp_dir), "--dry-run"]), 0)
        text = "\n".join(str(c.args[0]) for c in out.call_args_list if c.args)
        self.assertIn("klt sim request", text)
        self.assertEqual((self.batch_calls, self.local_calls), ([], []))
        self.assertFalse((self.exp_dir / "records").exists())

    def test_fleet_submit_errors_surface_verbatim(self):
        def boom(*a, **k):
            raise cr.HarnessError("batch submit produced no usable report: batch_no_capacity")
        with mock.patch.object(cr, "submit_batch", boom):
            with self.assertRaises(cr.HarnessError) as ctx:
                cr.main([str(self.exp_dir)])
        self.assertIn("batch_no_capacity", str(ctx.exception))
        self.assertEqual(self.local_calls, [])


# ----------------------------------------------------------------------
# archived netlist snapshots (issue #673): a like-for-like re-run of a
# superseded record whose circuit has since changed runs that record's own
# committed netlist instead of netlisting the live testbench
# ----------------------------------------------------------------------

ARCHIVED_SNAPSHOT = "sim/old-experiment/netlist-snapshots/20260101-000000-oldbeef.spice"
OLD_ID = "20260101-000000-oldbeef"
ARCHIVED_BODY = "** sch_path: sim/experiment/tb.sch\nV1 VDD 0 'vsup'\nR_OLD VDD 0 7k\n"


class ArchivedNetlistSnapshot(unittest.TestCase):
    """`--netlist-snapshot` ships the committed snapshot's own bytes and the record
    names it. The simulator is a fake that captures the netlist; the evidence store
    writes its two committed files into the tmp repo, so `main()` runs to the end."""

    REC_ID = "20260101-120000-deadbee"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="corner-run-snapshot-")
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.root = root
        self.exp_dir = root / "sim" / "experiment"
        self.exp_dir.mkdir(parents=True)
        manifest = json.loads((EXPERIMENT / "experiment.json").read_text())
        manifest["schematic"] = "tb.sch"
        (self.exp_dir / "experiment.json").write_text(json.dumps(manifest))
        (self.exp_dir / "tb.sch").write_text("v {xschem}\n")
        self.archived = root / ARCHIVED_SNAPSHOT
        self.archived.parent.mkdir(parents=True)
        self.archived.write_text(ARCHIVED_BODY + ".end\n")
        # the predecessor's record, naming the snapshot it ran
        pred = self.exp_dir / "records" / f"{OLD_ID}.json"
        pred.parent.mkdir()
        pred.write_text(json.dumps({"links": {"netlist_snapshot": ARCHIVED_SNAPSHOT}}))
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "seed")
        self.netlists, self.shipped = [], []

        def fake_netlist(schematic, out_dir, pdk):
            self.netlists.append(schematic)
            out_dir.mkdir(parents=True, exist_ok=True)
            f = out_dir / "tb.spice"
            f.write_text("V1 VDD 0 'vsup'\nR_LIVE VDD 0 1k\n.end\n")
            return f

        def fake_batch(exp, matrix, netlist, request, run_dir, subdir="batch"):
            self.shipped.append(netlist)
            return fake_report(matrix), {
                "pdk": {"installed_commit": PINNED, "lib_file": "x"}, "ngspice": "ngspice (fleet)",
                "batch": {"job_id": "j", "status": "pass", "runner_klt": "r", "klt_client": "klt stub",
                          "fleet_pdk_name": "sky130A", "fleet_pdk_version": "v",
                          "client_pdk_version": "c", "models_lib_sha256": "ab" * 32},
            }

        def fake_store(bench, run_id, stage_dir):
            manifest = evidence_store.manifest_path(bench, run_id)
            summary = evidence_store.summary_path(bench, run_id)
            manifest.parent.mkdir(parents=True, exist_ok=True)
            manifest.write_text("{}\n")
            summary.write_text("summary\n")
            return manifest, summary

        for patch in (
            mock.patch.object(cr, "datetime", FixedDatetime),
            mock.patch.object(cr, "git_state", lambda: {"sha": "deadbee", "branch": "t", "dirty": False}),
            mock.patch.object(cr, "resolve_pdk", lambda pin: make_pdk()),
            mock.patch.object(cr, "REPO_ROOT", root),
            mock.patch.object(cr, "BUILD_DIR", root / "build"),
            mock.patch.object(cr, "tool_versions",
                              lambda: {"ngspice": "n", "xschem": "x", "platform": "p", "python": "3"}),
            mock.patch.object(cr, "netlist_with_klt", fake_netlist),
            mock.patch.object(cr, "submit_batch", fake_batch),
            mock.patch.object(cr, "run_local", lambda *a: self.fail("a grid never runs locally")),
            mock.patch.object(evidence_store, "STAGE_ROOT", root / ".stage"),
            mock.patch.object(evidence_store, "MANIFEST_DIR", root / ".manifests"),
            mock.patch.object(evidence_store, "preflight", lambda: None),
            mock.patch.object(evidence_store, "store_run", fake_store),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def git(self, *args):
        # a real repository: the resolver's Git checks are not mocked
        subprocess.run(
            ["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@t", *args],
            check=True, capture_output=True,
        )

    def record_md(self):
        return (self.exp_dir / "records" / f"{self.REC_ID}.md").read_text()

    def assertNothingRan(self):
        self.assertEqual((self.netlists, self.shipped), ([], []))
        self.assertFalse((self.exp_dir / "records" / f"{self.REC_ID}.json").exists())

    def record_json(self):
        return json.loads((self.exp_dir / "records" / f"{self.REC_ID}.json").read_text())

    def test_the_committed_snapshot_is_shipped_and_the_live_testbench_is_not_netlisted(self):
        # `fake_report`'s near-constant vref trips the spread guard, so the record is
        # written with Overall FAIL (exit 2); what is under test here is its provenance.
        self.assertIn(
            cr.main([str(self.exp_dir), "--supersedes", OLD_ID,
                     "--netlist-snapshot", str(self.archived)]),
            (0, 2),
        )
        self.assertEqual(self.netlists, [])
        self.assertIn("R_OLD VDD 0 7k", self.shipped[0])
        self.assertNotIn("R_LIVE", self.shipped[0])
        rec = self.record_json()
        self.assertEqual(rec["supersedes"], "20260101-000000-oldbeef")
        self.assertEqual(rec["experiment"]["provenance"], "schematic")
        self.assertEqual(rec["experiment"]["provenance_source"], ARCHIVED_SNAPSHOT)
        self.assertEqual(
            rec["experiment"]["archived_netlist"],
            {"snapshot": ARCHIVED_SNAPSHOT, "live_testbench_not_netlisted": "sim/experiment/tb.sch"},
        )
        self.assertEqual(rec["links"]["archived_netlist"], ARCHIVED_SNAPSHOT)
        # the new record's own snapshot is the archived bytes, unmodified
        new_snapshot = self.exp_dir / "netlist-snapshots" / f"{self.REC_ID}.spice"
        self.assertEqual(new_snapshot.read_text(), self.archived.read_text())
        md = self.record_md()
        self.assertIn(
            f"- **Netlist provenance**: schematic (`{ARCHIVED_SNAPSHOT}`)", md
        )
        self.assertIn(
            f"- **Netlist source**: archived netlist snapshot `{ARCHIVED_SNAPSHOT}` -- the "
            "superseded record's own frozen netlist, run unchanged for a like-for-like "
            "comparison; the live testbench `sim/experiment/tb.sch` was not netlisted for "
            "this record",
            md,
        )
        self.assertIn(f"  - Archived netlist snapshot run: `{ARCHIVED_SNAPSHOT}`", md)

    def test_without_the_flag_the_live_testbench_is_netlisted_and_no_source_is_named(self):
        cr.main([str(self.exp_dir)])
        self.assertEqual(len(self.netlists), 1)
        rec = self.record_json()
        # the manifest's own declared source stands, as on every earlier record
        declared = json.loads((self.exp_dir / "experiment.json").read_text())["provenance_source"]
        self.assertEqual(rec["experiment"]["provenance_source"], declared)
        self.assertNotIn("archived_netlist", rec["experiment"])
        self.assertNotIn("archived_netlist", rec["links"])
        self.assertNotIn("Netlist source", self.record_md())

    def test_only_a_committed_netlist_snapshot_is_accepted(self):
        elsewhere = self.root / "sim" / "old-experiment" / "tb-copy.spice"
        elsewhere.write_text(self.archived.read_text())
        untracked = self.root / "sim" / "x" / "netlist-snapshots" / "20260101-000000-abc123.spice"
        untracked.parent.mkdir(parents=True)
        untracked.write_text(self.archived.read_text())
        staged = self.root / "sim" / "x" / "netlist-snapshots" / "20260101-000000-staged1.spice"
        staged.write_text(self.archived.read_text())
        self.git("add", str(staged))
        with tempfile.TemporaryDirectory() as other:
            outside = Path(other) / "netlist-snapshots" / "20260101-000000-outside.spice"
            outside.parent.mkdir(parents=True)
            outside.write_text(self.archived.read_text())
            cases = {
                "missing": self.root / "sim" / "old-experiment" / "netlist-snapshots" / "nope.spice",
                "outside netlist-snapshots/": elsewhere,
                "not committed": untracked,
                "staged but not in HEAD": staged,
                "outside the repository": outside,
            }
            for why, path in cases.items():
                with self.subTest(why=why):
                    with self.assertRaises(cr.HarnessError) as ctx:
                        cr.main([str(self.exp_dir), "--supersedes", OLD_ID,
                                 "--netlist-snapshot", str(path)])
                    self.assertIn("--netlist-snapshot", str(ctx.exception))
                    self.assertNothingRan()

    def test_an_uncommitted_edit_of_a_committed_snapshot_is_refused(self):
        # the index/working copy must not stand in for the committed bytes
        self.archived.write_text(ARCHIVED_BODY.replace("7k", "9k") + ".end\n")
        for staged in (False, True):
            with self.subTest(staged=staged):
                if staged:
                    self.git("add", str(self.archived))
                with self.assertRaises(cr.HarnessError) as ctx:
                    cr.main([str(self.exp_dir), "--supersedes", OLD_ID,
                             "--netlist-snapshot", str(self.archived)])
                self.assertIn("differs from its committed copy", str(ctx.exception))
                self.assertNothingRan()

    def test_the_snapshot_must_belong_to_the_named_predecessor(self):
        other = self.exp_dir / "records" / "20260202-000000-other00.json"
        other.write_text(json.dumps({"links": {"netlist_snapshot": "sim/experiment/netlist-snapshots/x.spice"}}))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "other")
        cases = {
            "omitted --supersedes": [],
            "unknown predecessor": ["--supersedes", "20260303-000000-nosuch0"],
            "predecessor ran another snapshot": ["--supersedes", "20260202-000000-other00"],
        }
        for why, extra in cases.items():
            with self.subTest(why=why):
                with self.assertRaises(cr.HarnessError) as ctx:
                    cr.main([str(self.exp_dir), *extra, "--netlist-snapshot", str(self.archived)])
                self.assertIn("--netlist-snapshot", str(ctx.exception))
                self.assertNothingRan()

    def test_the_predecessor_is_read_from_the_committed_tree_not_the_working_copy(self):
        pred = self.exp_dir / "records" / f"{OLD_ID}.json"
        other_snap = self.root / "sim" / "experiment" / "netlist-snapshots" / "20260404-000000-twelve0.spice"
        other_snap.parent.mkdir(parents=True, exist_ok=True)
        other_snap.write_text(ARCHIVED_BODY.replace("7k", "12k") + ".end\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "12k snapshot")
        other_rel = other_snap.relative_to(self.root).as_posix()
        # (a) working-copy edit of the predecessor's link to point at another committed deck
        pred.write_text(json.dumps({"links": {"netlist_snapshot": other_rel}}))
        with self.subTest(case="edited working-copy link"):
            with self.assertRaises(cr.HarnessError) as ctx:
                cr.main([str(self.exp_dir), "--supersedes", OLD_ID,
                         "--netlist-snapshot", str(other_snap)])
            self.assertIn("--netlist-snapshot", str(ctx.exception))
            self.assertNothingRan()
        # (b) predecessor JSON that exists only in the working copy (untracked / staged)
        ghost_id = "20260505-000000-ghost00"
        ghost = self.exp_dir / "records" / f"{ghost_id}.json"
        ghost.write_text(json.dumps({"links": {"netlist_snapshot": ARCHIVED_SNAPSHOT}}))
        for staged in (False, True):
            with self.subTest(case="uncommitted predecessor", staged=staged):
                if staged:
                    self.git("add", str(ghost))
                with self.assertRaises(cr.HarnessError) as ctx:
                    cr.main([str(self.exp_dir), "--supersedes", ghost_id,
                             "--netlist-snapshot", str(self.archived)])
                self.assertIn("not committed", str(ctx.exception))
                self.assertNothingRan()

    def test_dry_run_names_the_archived_source_and_writes_nothing(self):
        with mock.patch("builtins.print") as out:
            rc = cr.main([str(self.exp_dir), "--dry-run", "--supersedes", OLD_ID,
                         "--netlist-snapshot", str(self.archived)])
        self.assertEqual(rc, 0)
        text = "\n".join(str(c.args[0]) for c in out.call_args_list if c.args)
        self.assertIn(f"netlist source  : archived snapshot {ARCHIVED_SNAPSHOT}", text)
        self.assertNothingRan()


# ----------------------------------------------------------------------
# spec-row campaigns (issue #605, DR-009): limits + spec_row in the request,
# and the klt envelope preserved in the tree as citable evidence
# ----------------------------------------------------------------------

ROW_EXPERIMENT = REPO / "sim" / "dr003-rows-startup-check"
ROW_CAMPAIGN_REC_ID = "20260101-120000-deadbee"
ROW_CHECKS = ("vref", "vref_settled", "ibias", "bias_ok", "isup")
DR003_ROWS = ("operating-temperature", "supply")
ENDPOINT_IDS = {
    f"{p}_{t}c_{v:.2f}v" for p in ("tt", "ss", "ff", "sf", "fs")
    for t in (-40, 125) for v in (2.97, 3.63)
}

# the POR signal-path row check (issue #614, DR-012): the same 20 endpoint
# combinations through bias_core -> por_comparator -> por_output_chain
CHAIN_EXPERIMENT = REPO / "sim" / "dr003-rows-por-chain-check"
CHAIN_PROCESSES = ["tt", "ss", "ff", "sf", "fs"]
CHAIN_CHECKS = (
    "vref", "vref_settled", "bias_ok", "isup",
    "por_raw_below_rail", "por_raw_settled", "por_raw_held_after_reference", "por_raw_released_hold",
    "rstn_released", "rstn_settled", "rstn_asserted_through_ramp", "rstn_release_time",
    "rstn_released_hold",
    "maximum_tim", "minimum_tim", "maximum_ndg", "minimum_ndg",
    "maximum_trip", "minimum_trip", "maximum_rstb", "minimum_rstb",
)
CHAIN_OBSERVATIONS = (
    "por_raw_first_release_vdd", "vref_at_por_raw_first_release", "resetn_below_floor_peak",
)


def request_checks(request: dict) -> list[tuple]:
    """`[(expr, unit, min, max, spec_row)]` for a request's measurements, in request order;
    a bound or a row the request does not carry is None."""
    out = []
    for m in request["measurements"]:
        lim = m.get("limits") or {}
        out.append((m["expr"], m.get("unit", ""), lim.get("min"), lim.get("max"), m.get("spec_row")))
    return out


class SpecRowRequests(unittest.TestCase):
    """A measurement that declares a spec_row reaches klt with its bounds and its row;
    an untagged campaign's request is byte-for-byte what it was."""

    @classmethod
    def setUpClass(cls):
        cls.exp = cr.load_experiment(ROW_EXPERIMENT)
        cls.matrix = full_matrix(cls.exp)
        cls.req = cr.build_batch_request(cls.exp, make_pdk(), cls.matrix, 300)
        cls.untagged = cr.load_experiment(REPO / "sim" / "bias-core-startup")
        cls.untagged_req = cr.build_batch_request(cls.untagged, make_pdk(), cls.matrix, 300)

    def test_every_tagged_measurement_carries_its_bounds_and_its_row(self):
        ms = self.req["measurements"]
        self.assertEqual(len(ms), 2 * len(ROW_CHECKS))
        for m in ms:
            self.assertEqual(set(m), {"name", "expr", "unit", "limits", "spec_row"}, m)
            self.assertTrue(m["name"].startswith(cr.MEAS_PREFIX))
            self.assertIn(m["spec_row"], DR003_ROWS)
            self.assertEqual(set(m["limits"]), {"min", "max"})
        by_manifest = {m.name: m for m in self.exp.measurements}
        for m in ms:
            src = by_manifest[m["name"].removeprefix(cr.MEAS_PREFIX)]
            self.assertEqual(m["spec_row"], src.spec_row)
            self.assertEqual(m["limits"], {"min": src.min, "max": src.max})
            self.assertEqual(m["unit"], src.unit)

    def test_both_ratified_rows_are_declared_by_exact_id(self):
        rows = {m["spec_row"] for m in self.req["measurements"]}
        self.assertEqual(rows, set(DR003_ROWS))
        self.assertEqual(
            cr.spec_row_map(self.exp),
            {row: [f"{c}_row_{row.replace('-', '_')}" for c in ROW_CHECKS] for row in DR003_ROWS},
        )

    def test_each_row_rests_on_bias_core_startup_s_own_checks_unchanged(self):
        # the untagged request carries no limits, so the source windows come from
        # bias-core-startup's manifest, zipped with its request's inlined expressions
        source = [(m["expr"], m["unit"], src.min, src.max) for m, src in zip(
            self.untagged_req["measurements"], self.untagged.measurements)]
        self.assertEqual(len(source), len(ROW_CHECKS))
        for row in DR003_ROWS:
            declared = [c[:4] for c in request_checks(self.req) if c[4] == row]
            self.assertEqual(declared, source, row)

    def test_the_untagged_request_keeps_its_shape(self):
        for m in self.untagged_req["measurements"]:
            self.assertEqual(set(m), {"name", "expr", "unit"}, m)
        self.assertFalse(cr.declares_spec_rows(self.untagged))
        self.assertTrue(cr.declares_spec_rows(self.exp))

    def test_only_the_declared_bounds_become_limits(self):
        base = {"name": "x", "expr": "v(x)[0]", "spec_row": "r"}
        self.assertEqual(cr.request_measurement(cr.Measurement(**base, min=1.0), {})["limits"], {"min": 1.0})
        self.assertEqual(cr.request_measurement(cr.Measurement(**base, max=2.0), {})["limits"], {"max": 2.0})
        plain = cr.request_measurement(cr.Measurement(name="x", expr="v(x)[0]", min=1.0, unit="V"), {})
        self.assertEqual(plain, {"name": "meas_x", "expr": "v(x)[0]", "unit": "V"})

    def test_the_matrix_carries_the_four_endpoint_combinations_over_every_process(self):
        self.assertEqual({c.id for c in self.matrix} & ENDPOINT_IDS, ENDPOINT_IDS)
        c = self.req["corners"]
        self.assertEqual(c["temperature_c"], [-40.0, 27.0, 125.0])
        self.assertEqual(c["params"], {"vsup": [2.97, 3.3, 3.63]})
        self.assertEqual(c["process"], ["tt", "ss", "ff", "sf", "fs"])
        self.assertEqual(self.req["analysis"], {"kind": "tran", "args": "10u 10m uic"})
        self.assertEqual(cr.build_batch_request(self.exp, make_pdk(), self.matrix, 300, 600)["batch"],
                         {"runner_version_check": "warn", "capacity_wait_s": 600})

    def test_an_invalid_tag_or_a_tag_without_a_bound_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "tb.sch").write_text("x")
            cases = [{"spec_row": "r"}]
            cases.extend({"spec_row": value, "min": 1.0} for value in ("", "  ", None, False, 0, [], {}))
            for fields in cases:
                with self.subTest(fields=fields):
                    self.write_manifest(d, measurements=[{"name": "x", "expr": "v(x)[0]", **fields}])
                    with self.assertRaisesRegex(cr.HarnessError, "spec_row"):
                        cr.load_experiment(d)

    def write_manifest(self, d: Path, **overrides) -> Path:
        manifest = json.loads((ROW_EXPERIMENT / "experiment.json").read_text())
        manifest["schematic"] = "tb.sch"
        manifest.update(overrides)
        (d / "experiment.json").write_text(json.dumps(manifest))
        return d


# ----------------------------------------------------------------------
# the sensor's row campaigns (issue #615, DR-011): the two temp_core cold-start
# benches at the DR-003 endpoints, tagged per row, and their declared control
# ----------------------------------------------------------------------

SENSOR_CHECKS = ("ptat", "ptat_settled", "ctat", "ctat_settled", "na", "nb", "isup", "bias_ok")
SENSOR_BENCHES = {
    # campaign slug: (source experiment, control slug)
    "dr003-rows-temp-core-startup-check": ("temp-core-startup", "dr003-rows-temp-core-startup-control"),
    "dr003-rows-temp-core-startup-en-delayed-check": (
        "temp-core-startup-en-delayed", "dr003-rows-temp-core-startup-en-delayed-control"),
}
ENDPOINT_AXES = (["tt", "ss", "ff", "sf", "fs"], [-40.0, 125.0], [2.97, 3.63])


class SensorRowCampaigns(unittest.TestCase):
    """Each campaign is its source bench's deck and windows, at the 20 DR-003 endpoints only,
    with every check declared once per ratified row."""

    def campaign(self, slug):
        exp = cr.load_experiment(REPO / "sim" / slug)
        return exp, cr.build_batch_request(exp, make_pdk(), full_matrix(exp), 300)

    def test_the_matrix_is_the_twenty_endpoints_and_nothing_else(self):
        for slug in SENSOR_BENCHES:
            with self.subTest(slug=slug):
                exp, req = self.campaign(slug)
                matrix = full_matrix(exp)
                self.assertEqual(len(matrix), 20)
                self.assertEqual({c.id for c in matrix}, ENDPOINT_IDS)
                self.assertEqual(exp.raw["corners"], {
                    "process": ENDPOINT_AXES[0], "temperature_c": [-40, 125], "supply_v": [2.97, 3.63]})
                c = req["corners"]
                self.assertEqual(c["process"], ENDPOINT_AXES[0])
                self.assertEqual(c["temperature_c"], ENDPOINT_AXES[1])
                self.assertEqual(c["params"], {"vsup": ENDPOINT_AXES[2]})
                self.assertNotIn("quick_subset", exp.raw)

    def test_every_check_is_declared_once_per_row_with_the_source_window(self):
        for slug, (source, _) in SENSOR_BENCHES.items():
            with self.subTest(slug=slug):
                exp, req = self.campaign(slug)
                src = cr.load_experiment(REPO / "sim" / source)
                self.assertEqual([m.name for m in src.measurements], list(SENSOR_CHECKS))
                self.assertEqual(len(req["measurements"]), 2 * len(SENSOR_CHECKS))
                for m in req["measurements"]:
                    self.assertEqual(set(m), {"name", "expr", "unit", "limits", "spec_row"}, m)
                    self.assertIn(m["spec_row"], DR003_ROWS)
                by_manifest = {m.name: m for m in exp.measurements}
                for m in req["measurements"]:
                    s = by_manifest[m["name"].removeprefix(cr.MEAS_PREFIX)]
                    self.assertEqual(m["spec_row"], s.spec_row)
                    self.assertEqual(m["limits"], {"min": s.min, "max": s.max})
                    self.assertEqual(m["unit"], s.unit)
                self.assertEqual(cr.spec_row_map(exp), {
                    row: [f"{c}_row_{row.replace('-', '_')}" for c in SENSOR_CHECKS] for row in DR003_ROWS})
                # per row, the eight declared checks are the source manifest's, in its order:
                # the inlined `nlast` expression, the unit and the window, nothing moved
                source_checks = [
                    (cr.request_expr(s.expr, {"nlast": "length(v(ptat))-1"}), s.unit, s.min, s.max)
                    for s in src.measurements]
                for row in DR003_ROWS:
                    declared = [c[:4] for c in request_checks(req) if c[4] == row]
                    self.assertEqual(declared, source_checks, row)

    def test_the_deck_and_the_bench_are_the_source_experiment_s_own(self):
        for slug, (source, _) in SENSOR_BENCHES.items():
            with self.subTest(slug=slug):
                exp, req = self.campaign(slug)
                src = cr.load_experiment(REPO / "sim" / source)
                self.assertEqual(exp.raw["deck"], src.raw["deck"])
                self.assertEqual(exp.schematic, src.schematic)  # referenced, not copied
                self.assertEqual(exp.raw["provenance_source"], f"../{source}/{src.raw['schematic']}")
                self.assertEqual(req["analysis"], {"kind": "tran", "args": "10u 10m uic"})
                text = cr.build_batch_netlist(
                    exp, ["V1 VDD 0 PWL(0 0 'tramp' 'vsup' 'tstop' 'vsup')"], full_matrix(exp))
                self.assertIn(".param tramp=100u", text)
                self.assertIn(".param tstop=10m", text)
                self.assertEqual(".param ten_start=300u" in text, source == "temp-core-startup-en-delayed")
                self.assertEqual(
                    cr.build_batch_request(exp, make_pdk(), full_matrix(exp), 300, 600)["batch"],
                    {"runner_version_check": "warn", "capacity_wait_s": 600})

    def test_the_spread_guard_is_declared_on_a_tagged_measurement(self):
        for slug in SENSOR_BENCHES:
            exp, _ = self.campaign(slug)
            names = [m.name for m in exp.measurements]
            self.assertEqual([s["measurement"] for s in exp.raw["spread_checks"]],
                             ["ptat_row_operating_temperature"])
            self.assertIn("ptat_row_operating_temperature", names)


class SensorControls(unittest.TestCase):
    """The declared solver control: the campaign's own bench, DUT, EN ordering and endpoints,
    under the `ramp2m` stimulus, graded by the harness against the same windows."""

    def load(self, slug):
        exp = cr.load_experiment(REPO / "sim" / slug)
        return exp, cr.build_batch_request(exp, make_pdk(), full_matrix(exp), 300)

    def test_the_control_is_the_campaign_s_deck_with_only_the_ramp_moved(self):
        ramp2m = {"tramp": "2m", "tstop": "10m"}
        en_ramp2m = {"tramp": "2m", "ten_start": "2.2m", "ten_end": "2.25m", "tstop": "10m"}
        for slug, (source, control) in SENSOR_BENCHES.items():
            with self.subTest(slug=slug):
                camp, _ = self.load(slug)
                ctrl, _ = self.load(control)
                delayed = source == "temp-core-startup-en-delayed"
                self.assertEqual(ctrl.raw["corners"], camp.raw["corners"])
                self.assertEqual(ctrl.schematic, camp.schematic)
                self.assertEqual(ctrl.raw["deck"]["options"], camp.raw["deck"]["options"])
                self.assertEqual(ctrl.raw["deck"]["analyses"], camp.raw["deck"]["analyses"])
                self.assertEqual(ctrl.raw["deck"]["params"], en_ramp2m if delayed else ramp2m)
                self.assertEqual(len(full_matrix(ctrl)), 20)
                text = cr.build_batch_netlist(
                    ctrl, ["V1 VDD 0 PWL(0 0 'tramp' 'vsup' 'tstop' 'vsup')"], full_matrix(ctrl))
                self.assertIn(".param tramp=2m", text)
                self.assertIn(".param tstop=10m", text)
                self.assertEqual(".param ten_start=2.2m" in text, delayed)
                self.assertEqual(".param ten_end=2.25m" in text, delayed)

    def test_the_control_is_untagged_and_keeps_every_source_window(self):
        for slug, (source, control) in SENSOR_BENCHES.items():
            with self.subTest(slug=slug):
                ctrl, req = self.load(control)
                src = cr.load_experiment(REPO / "sim" / source)
                self.assertFalse(cr.declares_spec_rows(ctrl))
                self.assertEqual([m.name for m in ctrl.measurements], list(SENSOR_CHECKS))
                for m, s in zip(ctrl.measurements, src.measurements):
                    self.assertEqual(m.spec_row, "")
                    self.assertEqual((m.expr, m.unit, m.min, m.max), (s.expr, s.unit, s.min, s.max))
                for m in req["measurements"]:
                    self.assertEqual(set(m), {"name", "expr", "unit"}, m)
                self.assertEqual([s["measurement"] for s in ctrl.raw["spread_checks"]], ["ptat"])

    def test_a_record_names_the_axes_a_non_standard_matrix_ran(self):
        standard = {"temperature_c": [-40.0, 27.0, 125.0], "supply_v": [2.97, 3.3, 3.63]}
        self.assertEqual(cr.declared_matrix_axes(standard), "−40/27/125 °C × ±10 % supply × process corners")
        endpoints = {"temperature_c": [-40.0, 125.0], "supply_v": [2.97, 3.63]}
        self.assertEqual(cr.declared_matrix_axes(endpoints),
                         "-40/125 °C × 2.97/3.63 V supply × process corners")


class RowCampaignRun(unittest.TestCase):
    """`main()` end to end: a spec-row campaign's klt netlist, request and report are
    preserved under netlist-snapshots/ and only klt.stderr is staged for the store;
    a harness-graded campaign stages all four as before. The fleet is a fake that
    writes the files a real klt leaves behind; the store accepts anything."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="corner-run-rows-")
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.root = root
        self.exp_dir = root / "experiment"
        self.exp_dir.mkdir()
        (self.exp_dir / "tb.sch").write_text("v {xschem}\n")
        self.submitted = []

        def fake_netlist(schematic, out_dir, pdk):
            out_dir.mkdir(parents=True, exist_ok=True)
            f = out_dir / "tb.spice"
            f.write_text("V1 VDD 0 'vsup'\nR1 VDD 0 1k\n.end\n")
            return f

        def fake_batch(exp, matrix, netlist, request, run_dir, subdir="batch"):
            self.submitted.append(request)
            corners = []
            for c in matrix:
                ms = []
                manifest_ms = {cr.MEAS_PREFIX + src.name: src for src in exp.measurements}
                for m in request["measurements"]:
                    # a tagged request carries its bounds; an untagged one leaves them in the manifest
                    lim = m.get("limits") or {}
                    lo = lim.get("min") if lim else manifest_ms[m["name"]].min
                    hi = lim.get("max") if lim else manifest_ms[m["name"]].max
                    if lo is None and hi is None:
                        # an unlimited observation: klt reports a value and grades nothing
                        value = 0.0
                    else:
                        mid = (lo + hi) / 2
                        # mid-window, moving with the corner so the spread checks have a spread
                        value = mid * (1 + 0.01 * c.temp_c / 100 + 0.001 * c.supply_v)
                    ms.append({"name": m["name"], "value": value, "unit": m.get("unit", ""),
                               "status": "pass", "margin": None})
                row = {"corner_id": c.id, "process": c.process, "temperature_c": c.temp_c, "status": "pass",
                       "runtime_s": 1.0, "measurements": ms, "diagnostics": []}
                if "params" in request["corners"]:
                    row["params"] = {k: c.supply_v for k in request["corners"]["params"]}
                else:
                    row["supply_v"] = {k: c.supply_v for k in request["corners"]["supply_v"]}
                corners.append(row)
            report = {"status": "pass", "corners": corners}
            d = run_dir / subdir
            d.mkdir(parents=True, exist_ok=True)
            (d / "netlist.spice").write_text(netlist)
            (d / "request.json").write_text(json.dumps(request, indent=2) + "\n")
            (d / "report.json").write_text(json.dumps(report))
            (d / "klt.stderr").write_text(f"submitted from {run_dir} by /home/someone\n")
            return report, {
                "pdk": {"installed_commit": PINNED, "lib_file": "x"}, "ngspice": "ngspice (fleet)",
                "batch": {"job_id": "j", "status": "pass", "klt_client": "klt stub", "runner_klt": "r",
                          "fleet_pdk_name": "sky130A", "fleet_pdk_version": "v", "client_pdk_version": "open_pdks v",
                          "models_lib_sha256": "ab" * 32, "remote": {}},
            }

        def fake_store(slug, record_id, stage_dir):
            m = root / ".manifests" / f"{slug}-{record_id}.manifest.json"
            s = root / ".manifests" / f"{slug}-{record_id}.summary.md"
            m.parent.mkdir(parents=True, exist_ok=True)
            m.write_text("{}")
            s.write_text("# s")
            return m, s

        for patch in (
            mock.patch.object(cr, "datetime", FixedDatetime),
            mock.patch.object(cr, "git_state", lambda: {"sha": "deadbee", "branch": "t", "dirty": False}),
            mock.patch.object(cr, "resolve_pdk", lambda pin: make_pdk()),
            mock.patch.object(cr, "REPO_ROOT", root),
            mock.patch.object(cr, "BUILD_DIR", root / "build"),
            mock.patch.object(cr, "netlist_with_klt", fake_netlist),
            mock.patch.object(cr, "submit_batch", fake_batch),
            mock.patch.object(cr, "tool_versions", lambda: {"ngspice": "n", "xschem": "x", "platform": "p"}),
            mock.patch.object(evidence_store, "STAGE_ROOT", root / ".stage"),
            mock.patch.object(evidence_store, "MANIFEST_DIR", root / ".manifests"),
            mock.patch.object(evidence_store, "preflight", lambda: None),
            mock.patch.object(evidence_store, "store_run", fake_store),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def load_manifest(self, source: Path) -> str:
        """Copy `source`'s experiment.json here (its schematic pointed at the fake) and
        return the slug."""
        manifest = json.loads((source / "experiment.json").read_text())
        manifest["schematic"] = "tb.sch"
        (self.exp_dir / "experiment.json").write_text(json.dumps(manifest))
        return manifest["slug"]

    def run_main(self, *argv):
        with mock.patch("builtins.print"):
            return cr.main([str(self.exp_dir), *argv])

    def test_the_envelope_is_preserved_in_the_tree_and_not_staged_twice(self):
        slug = self.load_manifest(ROW_EXPERIMENT)
        self.assertEqual(self.run_main(), 0)
        rec = ROW_CAMPAIGN_REC_ID
        kept = self.exp_dir / "netlist-snapshots" / rec / "batch"
        self.assertEqual(sorted(p.name for p in kept.iterdir()),
                         ["klt-report.json", "netlist.spice", "request.json"])
        staged = evidence_store.stage_dir_for(slug, rec)
        self.assertEqual([p.name for p in (staged / "batch").iterdir()], ["klt.stderr"])
        self.assertIn("<build>", (staged / "batch" / "klt.stderr").read_text())
        self.assertIn("by <home>\n", (staged / "batch" / "klt.stderr").read_text())
        # the preserved netlist is byte-exact -- it is what klt hashed -- and the
        # preserved report and request are the submitted ones, scrubbed
        run = Path(self.root) / "build" / slug / rec / "batch"
        self.assertEqual((kept / "netlist.spice").read_bytes(), (run / "netlist.spice").read_bytes())
        report = json.loads((kept / "klt-report.json").read_text())
        self.assertEqual((report["status"], len(report["corners"])), ("pass", 45))
        self.assertEqual(json.loads((kept / "request.json").read_text()), self.submitted[0])

    def test_the_record_names_the_preserved_envelope_and_the_rows_it_declares(self):
        self.load_manifest(ROW_EXPERIMENT)
        self.assertEqual(self.run_main(), 0)
        rec = ROW_CAMPAIGN_REC_ID
        doc = json.loads((self.exp_dir / "records" / f"{rec}.json").read_text())
        prefix = f"experiment/netlist-snapshots/{rec}/batch/"
        self.assertEqual(doc["links"]["klt_envelope"], prefix + "klt-report.json")
        self.assertEqual(doc["links"]["klt_request"], prefix + "request.json")
        self.assertEqual(doc["links"]["klt_netlist"], prefix + "netlist.spice")
        self.assertEqual(set(doc["spec_rows"]), set(DR003_ROWS))
        self.assertEqual(len(doc["spec_rows"]["supply"]), len(ROW_CHECKS))
        md = (self.exp_dir / "records" / f"{rec}.md").read_text()
        self.assertIn(f"klt envelope (preserved in the tree): `{prefix}klt-report.json`", md)
        self.assertIn("**Spec rows declared**", md)
        self.assertIn("`operating-temperature` <- `vref_row_operating_temperature`", md)
        self.assertIn("**Overall: PASS**", md)
        # the conventional three-temperature x three-supply grid is still "the full PVT matrix"
        self.assertIn(
            "  - Full PVT matrix declared in `experiment.json` "
            "(−40/27/125 °C × ±10 % supply × process corners)",
            md,
        )
        # and it still re-renders from its own .json twin, as sim/bin/test_record_footer.py does
        self.assertEqual(cr.render_record(doc), md)

    def test_a_harness_graded_campaign_stages_all_four_files_and_keeps_no_envelope(self):
        slug = self.load_manifest(EXPERIMENT)
        self.assertEqual(self.run_main(), 0)
        staged = evidence_store.stage_dir_for(slug, ROW_CAMPAIGN_REC_ID) / "batch"
        self.assertEqual(sorted(p.name for p in staged.iterdir()),
                         ["klt.stderr", "netlist.spice", "report.json", "request.json"])
        self.assertFalse((self.exp_dir / "netlist-snapshots" / ROW_CAMPAIGN_REC_ID).exists())
        doc = json.loads((self.exp_dir / "records" / f"{ROW_CAMPAIGN_REC_ID}.json").read_text())
        self.assertNotIn("klt_envelope", doc["links"])
        self.assertNotIn("spec_rows", doc)

    def test_a_selection_that_needs_more_than_one_request_is_refused_before_any_submit(self):
        self.load_manifest(ROW_EXPERIMENT)
        manifest = json.loads((self.exp_dir / "experiment.json").read_text())
        manifest["quick_subset"] = [["tt", 27, 3.3], ["ss", -40, 2.97]]
        (self.exp_dir / "experiment.json").write_text(json.dumps(manifest))
        with self.assertRaises(cr.HarnessError) as ctx:
            self.run_main("--quick", "--subset-reason", "liveness")
        self.assertIn("preserves one klt envelope per record", str(ctx.exception))
        self.assertEqual(self.submitted, [])
        self.assertFalse((self.exp_dir / "records").exists())
        self.assertFalse((self.exp_dir / "netlist-snapshots").exists())

    def test_an_existing_envelope_dir_is_a_refused_collision(self):
        self.load_manifest(ROW_EXPERIMENT)
        existing = self.exp_dir / "netlist-snapshots" / ROW_CAMPAIGN_REC_ID
        existing.mkdir(parents=True)
        with self.assertRaises(SystemExit) as ctx:
            self.run_main()
        self.assertEqual(str(ctx.exception), f"{existing} exists -- sim/ is append-only")
        self.assertEqual(self.submitted, [])

    def test_dry_run_prints_the_one_request_and_writes_nothing(self):
        self.load_manifest(ROW_EXPERIMENT)
        with mock.patch("builtins.print") as out:
            self.assertEqual(cr.main([str(self.exp_dir), "--dry-run"]), 0)
        text = "\n".join(str(c.args[0]) for c in out.call_args_list if c.args)
        self.assertIn('"spec_row": "operating-temperature"', text)
        self.assertIn('"spec_row": "supply"', text)
        self.assertEqual(self.submitted, [])
        self.assertFalse((self.exp_dir / "netlist-snapshots").exists())

    def test_an_endpoint_only_full_matrix_is_rendered_as_what_it_is(self):
        """A manifest whose own full matrix is the 20 DR-003 endpoint combinations is not a
        subset: end to end, the record names the axes it ran and never the conventional
        three-temperature x three-supply ones it did not (`declared_matrix_axes`, which
        the sensor endpoint check added for the same defect)."""
        self.load_manifest(CHAIN_EXPERIMENT)
        self.assertEqual(self.run_main(), 0)
        rec = ROW_CAMPAIGN_REC_ID
        md = (self.exp_dir / "records" / f"{rec}.md").read_text()
        self.assertIn("  - Temperature: -40 °C, 125 °C", md)
        self.assertIn("  - Supply: 2.97 V, 3.63 V", md)
        self.assertIn("  - 20 corner point(s) executed", md)
        self.assertNotIn("Subset of the full PVT matrix", md)
        self.assertNotIn("−40/27/125 °C", md)
        self.assertIn(
            "  - Full PVT matrix declared in `experiment.json` "
            "(-40/125 °C × 2.97/3.63 V supply × process corners)",
            md,
        )
        doc = json.loads((self.exp_dir / "records" / f"{rec}.json").read_text())
        self.assertFalse(doc["matrix"]["is_subset"])
        self.assertEqual(doc["matrix"]["points"], [[p, t, v] for p in CHAIN_PROCESSES
                                                   for t in (-40.0, 125.0) for v in (2.97, 3.63)])
        self.assertEqual({r: len(n) for r, n in doc["spec_rows"].items()},
                         {row: len(CHAIN_CHECKS) for row in DR003_ROWS})
        report = json.loads((self.exp_dir / "netlist-snapshots" / rec / "batch" / "klt-report.json").read_text())
        self.assertEqual((report["status"], len(report["corners"])), ("pass", 20))
        # the three observations reach klt without a limit and come back in the record
        sent = {m["name"]: m for m in self.submitted[0]["measurements"]}
        for name in CHAIN_OBSERVATIONS:
            self.assertEqual(set(sent[cr.MEAS_PREFIX + name]), {"name", "expr", "unit"}, name)
            self.assertIn(f"{name}=0", md)
        self.assertEqual(cr.render_record(doc), md)


class PorChainRowRequests(unittest.TestCase):
    """The DR-012 row check (issue #614): the shared-IBIAS POR signal path on the DR-009
    cold-start ramp, at exactly the 20 endpoint combinations, every check tagged per row."""

    @classmethod
    def setUpClass(cls):
        cls.exp = cr.load_experiment(CHAIN_EXPERIMENT)
        cls.matrix = full_matrix(cls.exp)
        cls.req = cr.build_batch_request(cls.exp, make_pdk(), cls.matrix, 300)
        cls.by = {m["name"].removeprefix(cr.MEAS_PREFIX): m for m in cls.req["measurements"]}
        cls.helpers = dict(cr.split_analyses(cls.exp)[1])
        cls.startup = {m.name: m for m in cr.load_experiment(REPO / "sim" / "bias-core-startup").measurements}
        cls.deglitch = {m.name: m for m in cr.load_experiment(REPO / "sim" / "por-output-chain-deglitch").measurements}

    def bounds(self, name):
        return self.by[name]["limits"]["min"], self.by[name]["limits"]["max"]

    def test_the_matrix_is_exactly_the_twenty_endpoint_combinations(self):
        self.assertEqual(len(self.matrix), 20)
        self.assertEqual({c.id for c in self.matrix}, ENDPOINT_IDS)
        self.assertEqual(self.req["corners"], {
            "process": CHAIN_PROCESSES, "params": {"vsup": [2.97, 3.63]},
            "temperature_c": [-40.0, 125.0],
        })
        # `uic` is the cold start: no operating point is solved; the circuit integrates
        # forward from the all-zero state the PWL's first point imposes
        self.assertEqual(self.req["analysis"], {"kind": "tran", "args": "10u 10m uic"})
        self.assertEqual(self.req["backend"], "batch")

    def test_the_supply_is_the_dr009_cold_start_ramp_and_the_deck_is_dr009_s(self):
        text = self.exp.schematic.read_text()
        pwl = "name=V1 value=\"PWL(0 0 'tramp' 'vsup' 'tstop' 'vsup')\" savecurrent=true"
        self.assertIn(pwl, text)
        deck = cr.build_batch_netlist(self.exp, ["V1 VDD 0 PWL(0 0 'tramp' 'vsup' 'tstop' 'vsup')"], self.matrix)
        # the placeholder is the middle of the sorted rails, which for two rails is the upper one
        for line in (".param vsup=3.63", ".param tramp=100u", ".param tstop=10m",
                     ".option wnflag=1", ".option reltol=1e-4"):
            self.assertIn(line, deck)
        # the early-assert bench's behavioural sweep and solver options are not inherited
        for inherited in ("method=gear", "trtol", "VSETN", "{rate}", "reltol=1e-3"):
            self.assertNotIn(inherited, deck)

    def test_the_testbench_is_the_shared_ibias_wiring_with_the_unmodified_bias_core(self):
        text = self.exp.schematic.read_text()
        early = (REPO / "sim" / "por-bias-ok-early-assert" / "testbench"
                 / "tb_bias_ok_early_assert.sch").read_text()
        cells = {ln for ln in text.splitlines() if ln.startswith(("C {design/", "C {devices/lab_pin"))}
        # every cell instance and every cell pin line is byte-identical to the early-assert
        # bench's; the only wiring lines of its own are the PWL source's two pins
        self.assertEqual(cells - set(early.splitlines()), {
            "C {devices/lab_pin.sym} 200 -230 0 0 {name=v1p lab=VDD}",
            "C {devices/lab_pin.sym} 200 -170 0 0 {name=v1m lab=0}",
        })
        self.assertEqual(len(cells), 21)
        for sym in ("design/bias_core.sym", "design/por_comparator.sym", "design/por_output_chain.sym"):
            self.assertIn(sym, text)
        for inst in ("name=XBIAS", "name=XDUT", "name=XCHAIN"):
            self.assertIn(inst, text)
        # one IBIAS pin per cell: the bias node is shared by all three
        self.assertEqual(text.count("lab=IBIAS"), 3)
        for lab, n in (("VDD", 4), ("POR_RAW", 2), ("RESETn", 1), ("VREF", 2), ("BIAS_OK", 2)):
            self.assertEqual(text.count(f"lab={lab}"), n, lab)
        # no forced offset and no behavioural sweep, and no option or save block of
        # its own: the early-assert bench carries its solver options in a code_shown
        # block, this one takes them from the manifest's deck block
        inst = [ln for ln in text.splitlines() if ln.startswith("C {")]
        self.assertEqual(sum("code_shown.sym" in ln for ln in inst), 0)
        self.assertEqual(sum("vsource.sym" in ln for ln in inst), 1)
        for absent in ("VOFF", "bsource", "VSET", "lab=VSETN"):
            self.assertNotIn(absent, text)

    def test_each_row_rests_on_every_check_with_numeric_bounds_and_a_unit(self):
        tagged = [m for m in self.req["measurements"] if "spec_row" in m]
        manifest = {m.name: m for m in self.exp.measurements}
        for row in DR003_ROWS:
            under = row.replace("-", "_")
            mine = [m for m in tagged if m["spec_row"] == row]
            self.assertEqual([m["name"] for m in mine], [cr.MEAS_PREFIX + f"{c}_row_{under}" for c in CHAIN_CHECKS])
            for m in mine:
                self.assertEqual(set(m), {"name", "expr", "unit", "limits", "spec_row"}, m["name"])
                lo, hi = m["limits"]["min"], m["limits"]["max"]
                self.assertIsInstance(lo, float, m["name"])
                self.assertIsInstance(hi, float, m["name"])
                self.assertLess(lo, hi, m["name"])
                self.assertTrue(m["unit"], m["name"])
                src = manifest[m["name"].removeprefix(cr.MEAS_PREFIX)]
                self.assertEqual((m["expr"], m["unit"], lo, hi),
                                 (cr.request_expr(src.expr, self.helpers), src.unit, src.min, src.max))
            # the comparator and the output chain each carry their own checks under the row
            names = {m["name"].removeprefix(cr.MEAS_PREFIX).rsplit("_row_", 1)[0] for m in mine}
            self.assertTrue({"por_raw_below_rail", "por_raw_settled", "por_raw_held_after_reference",
                             "por_raw_released_hold"} <= names, row)
            self.assertTrue({"rstn_released", "rstn_settled", "rstn_asserted_through_ramp",
                             "rstn_release_time", "rstn_released_hold"} <= names, row)
        self.assertEqual(cr.spec_row_map(self.exp),
                         {row: [f"{c}_row_{row.replace('-', '_')}" for c in CHAIN_CHECKS] for row in DR003_ROWS})

    def test_the_observations_carry_no_row_and_no_bound(self):
        untagged = [m for m in self.req["measurements"] if "spec_row" not in m]
        self.assertEqual([m["name"] for m in untagged], [cr.MEAS_PREFIX + n for n in CHAIN_OBSERVATIONS])
        for m in untagged:
            self.assertEqual(set(m), {"name", "expr", "unit"}, m["name"])
        rows = cr.spec_row_map(self.exp)
        self.assertFalse({cr.MEAS_PREFIX + n for n in CHAIN_OBSERVATIONS} & {n for v in rows.values() for n in v})

    def test_carried_over_windows_are_unchanged(self):
        for row in DR003_ROWS:
            r = row.replace("-", "_")
            for check, window in (("vref", (1.0, 1.4)), ("vref_settled", (0.0, 1e-3)), ("bias_ok", (2.0, 3.7))):
                self.assertEqual(self.bounds(f"{check}_row_{r}"), window)
                self.assertEqual(window, (self.startup[check].min, self.startup[check].max))
            self.assertEqual(self.by[f"isup_row_{r}"]["limits"]["min"], self.startup["isup"].min)
            self.assertEqual(self.bounds(f"rstn_released_row_{r}"),
                             (self.deglitch["rstn_released"].min, self.deglitch["rstn_released"].max))
            self.assertEqual(self.by[f"rstn_release_time_row_{r}"]["limits"]["max"], self.deglitch["t_release"].max)
            for node in ("tim", "ndg", "trip", "rstb"):
                for fn, suffix in (("maximum", "max"), ("minimum", "min")):
                    src = self.deglitch[f"{node}_{suffix}"]
                    self.assertEqual(self.by[f"{fn}_{node}_row_{r}"]["expr"], src.expr.replace("xdut.", "xchain."))
                    self.assertEqual(self.bounds(f"{fn}_{node}_row_{r}"), (src.min, src.max))

    def test_re_derived_bounds_are_anchored_to_committed_evidence(self):
        # isup: bias_core's floor, and a ceiling above the largest released whole-block
        # current on record (36.504 uA, E10 iq-total), which already contains this assembly
        self.assertEqual(self.by["isup_row_supply"]["limits"], {"min": 1e-8, "max": 1e-4})
        self.assertGreater(1e-4, 36.504e-6)
        # RESETn asserted from the 1.0 V state-validity floor to 2.5 V, 0.18 V under the
        # lowest characterized static VPOR-up (2.6832 V)
        m = self.by["rstn_asserted_through_ramp_row_supply"]
        self.assertEqual(m["expr"], "maximum(v(resetn)*(v(vdd) gt 1.0)*(v(vdd) lt 2.5))")
        self.assertEqual(m["limits"], {"min": -0.05, "max": 0.05})
        self.assertLess(2.5, 2.6832)
        # the release instant: no earlier than twice the 100 us ramp, no later than
        # deglitch's own t_release ceiling
        m = self.by["rstn_release_time_row_supply"]
        self.assertEqual(m["expr"], "1e-2 - integ(v(resetn) gt 1.65)[(length(v(vref))-1)]")
        self.assertEqual(m["limits"], {"min": 2e-4, "max": 6e-3})
        # POR_RAW released sits on its own rail
        m = self.by["por_raw_below_rail_row_supply"]
        self.assertEqual(m["expr"], "v(vdd)[(length(v(vref))-1)] - v(por_raw)[(length(v(vref))-1)]")
        self.assertEqual(m["limits"], {"min": -0.1, "max": 0.1})

    def test_the_checks_are_transitions_and_end_states_not_end_states_alone(self):
        expr = {n[: -len("_row_supply")]: self.by[n]["expr"] for n in self.by if n.endswith("_row_supply")}
        # time domain: the release instant and the held-release windows are integrals
        # over the whole waveform, not samples of it
        self.assertIn("integ(v(resetn) gt 1.65)", expr["rstn_release_time"])
        for n in ("rstn_released_hold", "por_raw_released_hold"):
            self.assertTrue(expr[n].startswith("integ("), n)
            self.assertIn("(time gt 6e-3)", expr[n])
        # the comparator's release must be its own decision: POR_RAW is still asserted at
        # some sample after the reference entered its window
        self.assertEqual(expr["por_raw_held_after_reference"], "minimum(v(por_raw) + 10*(v(vref) lt 1.0))")
        # and RESETn is asserted throughout the powered, pre-release part of the ramp
        self.assertIn("(v(vdd) gt 1.0)*(v(vdd) lt 2.5)", expr["rstn_asserted_through_ramp"])
        # the absorbed pulse is recorded by expressions that no limit grades
        obs = {m["name"].removeprefix(cr.MEAS_PREFIX): m["expr"] for m in self.req["measurements"]
               if "spec_row" not in m}
        self.assertIn("(v(por_raw) lt 0.8*v(vdd))", obs["por_raw_first_release_vdd"])
        self.assertEqual(obs["resetn_below_floor_peak"], "maximum(v(resetn)*(v(vdd) lt 1.0))")


if __name__ == "__main__":
    unittest.main()
