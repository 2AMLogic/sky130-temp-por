#!/usr/bin/env python3
"""Tests for the bespoke deck-list drivers' shared `main()` scaffold (issue #654).

`sim/pnp-mismatch/run_pnp_mismatch.py`, `sim/bias-core-op-branch/run_op_branch.py`
and `sim/por-bias-ok-early-assert/run_early_assert.py` each opened their `main()`
with the same skeleton -- evidence-store preflight, the PDK-pin gate, a record id and
five evidence paths, submit then report check, snapshot then store, the record's
provenance blocks and its head -- and six commits in thirteen days each hoisted one
leaf of it into `sim_common` and then rewrote the same lines of `main()` in every
driver that had them.  `sim/temp-core-pad-load/run_pad_load.py` carried the gate.
The scaffold is eight helpers in `sim_common` now, and each `main()` reads gate,
build, dry-run, submit, grade, store, record with its own campaign between the calls.

What is pinned here, because the output is append-only committed evidence:

  * each helper against the former per-driver copy, written out as the oracle --
    the preflight's skip rule, the one pin refusal text, the record id, the five
    paths and the order `refuse_existing()` names them in, the submit/report pair,
    snapshot-then-store, the provenance blocks with their archived attempts, and
    the record head;
  * the record head against every committed `.json` record of the three runners,
    which the hand-written literals minted -- a real oracle, not the helper
    checking itself;
  * the three runners and `run_pad_load.py` driven in-process through `main()`:
    the preflight gates a recording run and not a dry run or a probe, the pin gate
    still refuses first, `refuse_existing()` still runs before the plan on two
    drivers and after it on the third, and a run taken past the store (which
    `test_sim_common_deck_report.py`'s harness never is) stores the snapshot before
    any record byte is written and records what the helpers build;
  * source guards: every runner that calls a scaffold helper is in the table, and
    none hand-rolls a block it was sharing.

Stdlib only: no SPICE, no PDK, no fleet, no klt.  Nothing is written outside
git-ignored `sim/build/` scratch, which each test removes.

Run: python3 -I sim/bin/test_sim_common_deck_scaffold.py
"""
from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

BIN = Path(__file__).resolve().parent
REPO_ROOT = BIN.parent.parent
sys.path.insert(0, str(BIN))

import evidence_store  # noqa: E402
import sim_common as sc  # noqa: E402

cr = sc.load_corner_run()

# klt's own words for a submit that died before it had a report (issue #528's reproduction).
EXIT = 2
STDERR = 'Traceback (most recent call last):\n  File "klt", line 1\nklt: fleet refused the job\n'
GIT = {"sha": "0123abcd", "branch": "builder-test", "dirty": False}
TOOLS = {"ngspice": "****** ngspice-47 ******", "xschem": "XSCHEM V3.4.7",
         "platform": "Linux 6.8.0 x86_64", "python": "3.12.3"}
RECORD_ID = "20261207-030405-0123abcd"


def load(path: Path, name: str):
    """Import a `run_*.py` whose filename is not an identifier-friendly module name."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


OP = load(REPO_ROOT / "sim" / "bias-core-op-branch" / "run_op_branch.py", "scaffold_run_op_branch_mod")
PNP = load(REPO_ROOT / "sim" / "pnp-mismatch" / "run_pnp_mismatch.py", "scaffold_run_pnp_mismatch_mod")
EA = load(REPO_ROOT / "sim" / "por-bias-ok-early-assert" / "run_early_assert.py", "scaffold_run_early_assert_mod")
PL = load(REPO_ROOT / "sim" / "temp-core-pad-load" / "run_pad_load.py", "scaffold_run_pad_load_mod")

#: slug -> the module, the argv a driven test submits with, and the argv it dry-runs with
DECK_RUNNERS = {
    "pnp-mismatch": argparse.Namespace(mod=PNP, submit=["--samples", "5"], dry=["--samples", "5", "--dry-run"]),
    "bias-core-op-branch": argparse.Namespace(mod=OP, submit=["--quick"], dry=["--quick", "--dry-run"]),
    "por-bias-ok-early-assert": argparse.Namespace(mod=EA, submit=["--grid", "pilot"], dry=["--grid", "pilot", "--dry-run"]),
}

#: the drivers that open with the evidence-store preflight and the PDK-pin gate
GATED_RUNNERS = {**{slug: r.mod for slug, r in DECK_RUNNERS.items()}, "temp-core-pad-load": PL}


class FixedDatetime(datetime):
    """One `now` for a driven run, so a record id and its timestamp can be asserted."""

    @classmethod
    def now(cls, tz=None):
        fixed = datetime(2026, 12, 7, 3, 4, 5, tzinfo=timezone.utc)
        return fixed if tz is not None else fixed.replace(tzinfo=None)


NOW = FixedDatetime.now(timezone.utc)


def ns(**kw) -> argparse.Namespace:
    """The `args` a scaffold helper reads, with the flags the drivers' parsers default."""
    base = dict(dry_run=False, probe=None, allow_pdk_mismatch=False, author=None, supersedes=None,
                timeout=600, max_workers=8, wait_for_capacity=600.0)
    return argparse.Namespace(**{**base, **kw})


def make_pdk(commit: str | None = None) -> "cr.Pdk":
    """A PDK at a root nothing will read, matching the pin unless `commit` says otherwise."""
    pin = cr.load_pin()
    root = Path("/nonexistent/pdk-root")
    return cr.Pdk(pin=pin, root=root, variant="sky130A", dir=root / "sky130A",
                  installed_commit=pin["open_pdks_commit"] if commit is None else commit,
                  lib_file=root / "sky130A" / pin["ngspice_lib"])


def fake_netlist(schematic: Path, out_dir: Path, pdk) -> Path:
    """Stand in for `klt netlist`: the file `netlist_with_klt()` would have produced."""
    out_dir.mkdir(parents=True, exist_ok=True)
    produced = out_dir / (schematic.stem + ".spice")
    produced.write_text("* testbench netlist, as `klt netlist` would have written it\nV1 VDD 0 3.3\nR1 VDD 0 1k\n.end\n")
    return produced


def unit(uid: str) -> dict:
    return {"id": uid, "status": "pass", "exit_code": 0, "timed_out": False,
            "stdout": f"{uid}/stdout.bin", "stderr": f"{uid}/stderr.bin"}


def deck_report(*units: dict) -> str:
    """klt's `--format json` stdout for a `decks[]` job that ran `units`."""
    return json.dumps({"schema_version": 3, "mode": "decks", "status": "pass", "outdir": "/nonexistent/out",
                       "unit_count": len(units), "passed": len(units), "errored": 0, "timed_out": 0,
                       "units": list(units)})


def klt_sim(stdout: str, stderr: str = STDERR, returncode: int = EXIT) -> subprocess.CompletedProcess:
    """What `subprocess.run()` hands back for the ONE `klt sim` of a driven run."""
    return subprocess.CompletedProcess(["klt", "sim"], returncode, stdout, stderr)


# --------------------------------------------------------------------------
# the gate: evidence-store preflight, then the PDK pin
# --------------------------------------------------------------------------


class PreflightEvidenceStoreTest(unittest.TestCase):
    def test_a_recording_run_preflights_the_store_once(self):
        with mock.patch.object(evidence_store, "preflight_or_exit") as pre:
            sc.preflight_evidence_store(ns())
        pre.assert_called_once_with()

    def test_a_dry_run_or_a_probe_records_nothing_and_skips_the_preflight(self):
        """The rule each driver's `main()` wrote out by hand: fail closed only when the
        invocation will mint evidence."""
        for args in (ns(dry_run=True), ns(probe="p0"), ns(dry_run=True, probe="p0")):
            with self.subTest(args=args), mock.patch.object(evidence_store, "preflight_or_exit") as pre:
                sc.preflight_evidence_store(args)
                pre.assert_not_called()

    def test_the_store_s_own_refusal_passes_through_unchanged(self):
        """Not caught, not reshaped: `preflight_or_exit()` already says why and exits."""
        with mock.patch.object(evidence_store, "preflight_or_exit",
                               side_effect=SystemExit("evidence store unavailable, refusing to run")) as pre:
            with self.assertRaises(SystemExit) as caught:
                sc.preflight_evidence_store(ns())
        self.assertEqual(str(caught.exception), "evidence store unavailable, refusing to run")
        pre.assert_called_once_with()


class ResolvePinnedPdkTest(unittest.TestCase):
    def test_returns_the_resolved_pdk_of_the_loaded_pin(self):
        pdk = make_pdk()
        with mock.patch.object(cr, "load_pin", return_value=pdk.pin) as load, \
                mock.patch.object(cr, "resolve_pdk", return_value=pdk) as resolve:
            self.assertIs(sc.resolve_pinned_pdk(ns()), pdk)
        load.assert_called_once_with()
        resolve.assert_called_once_with(pdk.pin)

    def test_a_mismatch_without_the_override_is_the_one_pin_refusal(self):
        """The text `corner-run.py` raises for the same override, so there is one wording
        of `--allow-pdk-mismatch` and not one per driver (`test_pdk_pin.py` guards the
        routing; this pins the sentence)."""
        pdk = make_pdk(commit="0" * 40)
        with mock.patch.object(cr, "load_pin", return_value=pdk.pin), \
                mock.patch.object(cr, "resolve_pdk", return_value=pdk):
            with self.assertRaises(cr.HarnessError) as caught:
                sc.resolve_pinned_pdk(ns())
        self.assertIs(type(caught.exception), cr.HarnessError)
        self.assertEqual(
            str(caught.exception),
            cr.pdk_mismatch_message(pdk, pdk.pin)
            + "\n  or re-run with --allow-pdk-mismatch (the record will say so)",
        )
        self.assertIn("0" * 40, str(caught.exception))
        self.assertIn(pdk.pin["open_pdks_commit"], str(caught.exception))

    def test_the_override_admits_a_mismatch(self):
        pdk = make_pdk(commit="0" * 40)
        with mock.patch.object(cr, "load_pin", return_value=pdk.pin), \
                mock.patch.object(cr, "resolve_pdk", return_value=pdk):
            self.assertIs(sc.resolve_pinned_pdk(ns(allow_pdk_mismatch=True)), pdk)

    def test_a_missing_pdk_is_corner_run_s_own_refusal(self):
        with mock.patch.object(cr, "load_pin", return_value={}), \
                mock.patch.object(cr, "resolve_pdk", side_effect=cr.HarnessError("no PDK at /x")):
            with self.assertRaises(cr.HarnessError) as caught:
                sc.resolve_pinned_pdk(ns())
        self.assertEqual(str(caught.exception), "no PDK at /x")


# --------------------------------------------------------------------------
# the record id and the five evidence paths
# --------------------------------------------------------------------------


class DeckRecordIdTest(unittest.TestCase):
    def test_is_the_timestamp_and_sha_open_run_mints(self):
        with mock.patch.object(cr, "git_state", return_value=dict(GIT)), \
                mock.patch.object(sc, "datetime", FixedDatetime):
            record_id, git_info, now = sc.deck_record_id()
        self.assertEqual(record_id, RECORD_ID)
        self.assertEqual(git_info, GIT)
        self.assertEqual(now, NOW)
        self.assertEqual(now.strftime("%Y-%m-%dT%H:%M:%SZ"), "2026-12-07T03:04:05Z")

    def test_the_suffix_is_appended_and_optional(self):
        """early-assert's `-{args.grid}`: the record id names the grid that minted it."""
        with mock.patch.object(cr, "git_state", return_value=dict(GIT)), \
                mock.patch.object(sc, "datetime", FixedDatetime):
            self.assertEqual(sc.deck_record_id("-pilot")[0], RECORD_ID + "-pilot")
            self.assertEqual(sc.deck_record_id("")[0], RECORD_ID)


class DeckEvidencePathsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="deck-paths-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.here = self.tmp / "sim" / "pnp-mismatch"
        for name, value in (("STAGE_ROOT", self.tmp / "stage"), ("MANIFEST_DIR", self.tmp / "manifests")):
            p = mock.patch.object(evidence_store, name, value)
            p.start()
            self.addCleanup(p.stop)

    def paths(self, record_id: str = RECORD_ID):
        return sc.deck_evidence_paths(self.here, "pnp-mismatch", record_id)

    def test_the_five_paths_are_the_former_expressions(self):
        """Exactly what each `main()` derived by hand: two under `records/`, the snapshot,
        the store's stage dir and its manifest -- plus the identity they belong to."""
        paths = self.paths()
        self.assertEqual(paths.slug, "pnp-mismatch")
        self.assertEqual(paths.record_id, RECORD_ID)
        self.assertEqual(paths.record_md, self.here / "records" / f"{RECORD_ID}.md")
        self.assertEqual(paths.record_json, self.here / "records" / f"{RECORD_ID}.json")
        self.assertEqual(paths.snapshot, self.here / "netlist-snapshots" / f"{RECORD_ID}.spice")
        self.assertEqual(paths.stage_dir, evidence_store.stage_dir_for("pnp-mismatch", RECORD_ID))
        self.assertEqual(paths.art_manifest_path, evidence_store.manifest_path("pnp-mismatch", RECORD_ID))
        self.assertTrue(paths.stage_dir.is_relative_to(self.tmp), "the real stage root was named")

    def test_nothing_is_created(self):
        self.paths()
        self.assertFalse(self.here.exists(), "the helper created the experiment directory")
        self.assertFalse((self.tmp / "stage").exists())
        self.assertFalse((self.tmp / "manifests").exists())

    def test_an_existing_path_aborts_with_the_append_only_refusal(self):
        (self.here / "records").mkdir(parents=True)
        (self.here / "records" / f"{RECORD_ID}.json").write_text("{}")
        with self.assertRaises(SystemExit) as caught:
            self.paths()
        self.assertEqual(str(caught.exception),
                         f"{self.here / 'records' / (RECORD_ID + '.json')} exists -- sim/ is append-only")

    def test_the_first_existing_path_in_the_former_order_is_the_one_named(self):
        """The order the drivers listed the tuple in is the order checked, so a run that
        collides on several paths is told about the same one it always was."""
        (self.here / "netlist-snapshots").mkdir(parents=True)
        (self.here / "netlist-snapshots" / f"{RECORD_ID}.spice").write_text(".end\n")
        evidence_store.stage_dir_for("pnp-mismatch", RECORD_ID).mkdir(parents=True)
        with self.assertRaises(SystemExit) as caught:
            self.paths()
        self.assertEqual(str(caught.exception),
                         f"{self.here / 'netlist-snapshots' / (RECORD_ID + '.spice')} exists -- sim/ is append-only")

    def test_a_fresh_record_id_passes_beside_an_older_record(self):
        (self.here / "records").mkdir(parents=True)
        (self.here / "records" / "20260101-000000-00000000.md").write_text("older record")
        self.assertEqual(self.paths().record_id, RECORD_ID)


# --------------------------------------------------------------------------
# submit + report check, snapshot + store, the record's provenance blocks and head
# --------------------------------------------------------------------------


class SubmitDeckListTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="deck-submit-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.d = self.tmp / "run" / "batch"
        self.request = {"decks": [{"id": "u1", "deck": "u1/deck.spice",
                                   "inputs": [{"path": "u1/spiceinit", "name": ".spiceinit"}]}]}
        self.files = {"u1/deck.spice": "* deck", "u1/spiceinit": "option klu"}

    def patched(self, proc: subprocess.CompletedProcess):
        """`(run mock, stdout buffer)` for one driven submit, read after the `with`."""
        printed = io.StringIO()
        with contextlib.ExitStack() as stack:
            run = stack.enter_context(mock.patch.object(sc.subprocess, "run", return_value=proc))
            stack.enter_context(contextlib.redirect_stdout(printed))
            try:
                got = sc.submit_deck_list(self.d, self.request, self.files, "msg", "label")
            except cr.HarnessError as err:
                got = err
        return got, run, printed.getvalue()

    def submit(self, proc: subprocess.CompletedProcess):
        got, run, printed = self.patched(proc)
        self.assertNotIsInstance(got, cr.HarnessError, f"refused: {got}")
        return got, run, printed

    def test_submits_once_and_returns_the_report_and_its_units(self):
        (report, units), run, _ = self.submit(klt_sim(deck_report(unit("u1"), unit("u2")), stderr="", returncode=0))
        self.assertEqual(report, json.loads(deck_report(unit("u1"), unit("u2"))))
        self.assertEqual(list(units), ["u1", "u2"])
        self.assertEqual(run.call_count, 1)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd[:2], ["klt", "sim"])
        self.assertEqual(Path(cmd[2]), self.d / "request.json")
        self.assertIn("batch", cmd)
        self.assertEqual((self.d / "request.json").read_text(), json.dumps(self.request, indent=2) + "\n")
        self.assertEqual((self.d / "u1/deck.spice").read_text(), "* deck")
        self.assertEqual((self.d / "u1/spiceinit").read_text(), "option klu")
        self.assertFalse((self.d / "netlist.spice").exists(), "a deck request carries no netlist")

    def test_an_unusable_report_is_the_shared_refusal_after_the_one_submit(self):
        """`submit_prepared()` + `require_deck_report()` back to back: the run still ends
        after ONE submission with what the fleet said in hand (issue #528)."""
        got, run, printed = self.patched(klt_sim("runner unavailable"))
        self.assertIsInstance(got, cr.HarnessError, f"the unusable report was returned: {got!r}")
        self.assertEqual(run.call_count, 1, "exactly one klt invocation")
        self.assertIn(f"klt exit {EXIT}, report status NO-JSON", str(got))
        self.assertIn("NOT falling back to a local grid", str(got))
        self.assertIn(f"klt stderr: {STDERR.strip()}", str(got))
        self.assertIn(f"[done]   label: exit {EXIT}, report status NO-JSON", printed)

    def test_the_submit_and_done_lines_are_logged(self):
        _, _, printed = self.submit(klt_sim(deck_report(unit("u1")), stderr="", returncode=0))
        self.assertIn("[submit] msg", printed)
        self.assertIn("[done]   label: exit 0, report status pass", printed)


class StoreDeckEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="deck-store-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.run_dir = self.tmp / "run"
        self.submit_dir = self.run_dir / "batch"
        self.submit_dir.mkdir(parents=True)
        for name in ("request.json", "report.json", "klt.stderr"):
            (self.submit_dir / name).write_text(f"{name} under {self.run_dir}\n")
        for name, value in (("STAGE_ROOT", self.tmp / "stage"), ("MANIFEST_DIR", self.tmp / "manifests")):
            p = mock.patch.object(evidence_store, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.paths = sc.deck_evidence_paths(self.tmp / "here", "pnp-mismatch", RECORD_ID)
        self.addCleanup(shutil.rmtree, self.tmp / "stage", True)

    def test_snapshots_the_submit_into_the_stage_dir_then_stores_once(self):
        with mock.patch.object(evidence_store, "store_or_exit",
                               return_value=(self.tmp / "m.json", self.tmp / "s.md")) as store:
            got = sc.store_deck_evidence(self.submit_dir, self.run_dir, self.tmp, self.paths)
        self.assertEqual(got, (self.tmp / "m.json", self.tmp / "s.md"))
        store.assert_called_once_with("pnp-mismatch", RECORD_ID, self.paths.stage_dir)
        for name in ("request.json", "report.json", "klt.stderr"):
            self.assertEqual((self.paths.stage_dir / "batch" / name).read_text(), f"{name} under <build>\n")

    def test_the_snapshot_is_in_place_when_the_store_runs(self):
        """The order is the point: the request as submitted rides in the staged bytes,
        so it must be there before `store_or_exit()` puts them away."""
        seen = {}

        def store(slug, record_id, stage_dir):
            seen["files"] = sorted(str(p.relative_to(stage_dir)) for p in stage_dir.rglob("*") if p.is_file())
            return self.tmp / "m.json", self.tmp / "s.md"

        with mock.patch.object(evidence_store, "store_or_exit", side_effect=store):
            sc.store_deck_evidence(self.submit_dir, self.run_dir, self.tmp, self.paths)
        self.assertEqual(seen["files"], ["batch/klt.stderr", "batch/report.json", "batch/request.json"])

    def test_a_missing_submit_file_is_not_invented(self):
        (self.submit_dir / "klt.stderr").unlink()
        with mock.patch.object(evidence_store, "store_or_exit",
                               return_value=(self.tmp / "m.json", self.tmp / "s.md")):
            sc.store_deck_evidence(self.submit_dir, self.run_dir, self.tmp, self.paths)
        self.assertTrue((self.paths.stage_dir / "batch" / "request.json").is_file())
        self.assertFalse((self.paths.stage_dir / "batch" / "klt.stderr").exists())

    def test_the_store_s_own_refusal_passes_through_unchanged(self):
        with mock.patch.object(evidence_store, "store_or_exit",
                               side_effect=SystemExit("evidence not stored, nothing committed")) as store:
            with self.assertRaises(SystemExit) as caught:
                sc.store_deck_evidence(self.submit_dir, self.run_dir, self.tmp, self.paths)
        self.assertEqual(str(caught.exception), "evidence not stored, nothing committed")
        store.assert_called_once_with("pnp-mismatch", RECORD_ID, self.paths.stage_dir)


class DeckRecordBlocksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="deck-blocks-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.report = json.loads(deck_report(unit("u1")))
        self.pdk = make_pdk()
        p = mock.patch.object(sc, "klt_version", return_value="klt 9.9.9-stub")
        p.start()
        self.addCleanup(p.stop)

    def test_is_the_shared_builder_fed_the_archived_attempts(self):
        points = [{"ngspice": "ngspice-47", "solver": "KLU"}]
        d = self.tmp / "batch"
        got = sc.deck_record_blocks(d, self.tmp / "run", self.tmp, self.pdk, self.report,
                                    points=points, capacity_wait_s=600.0)
        want = sc.deck_list_record_blocks(
            self.pdk, self.pdk.pin, self.report, points=points, capacity_wait_s=600.0,
            attempts=sc.attempt_messages(d, self.tmp / "run", self.tmp))
        self.assertEqual(got, want)
        self.assertEqual(got[2]["failed_earlier_attempts"], [])
        self.assertEqual(got[1]["fleet_ngspice"], "ngspice-47")
        self.assertEqual(got[0]["matches_pin"], True)
        self.assertEqual(got[2]["capacity_wait_s"], 600.0)

    def test_an_earlier_refused_attempt_reaches_the_batch_block(self):
        """The plumbing the wrapper owns: a re-submit's `attemptN/` is read off the same
        submit directory, so the record reports the refusal."""
        d = self.tmp / "batch"
        (d / "attempt1").mkdir(parents=True)
        (d / "attempt1" / "report.json").write_text(
            json.dumps({"error": {"code": "batch_no_capacity", "message": "fleet refused"}}))
        _, _, batch = sc.deck_record_blocks(d, self.tmp / "run", self.tmp, self.pdk, self.report,
                                            points=[], capacity_wait_s=600.0)
        self.assertEqual(len(batch["failed_earlier_attempts"]), 1)
        self.assertIn("fleet refused", batch["failed_earlier_attempts"][0])
        self.assertEqual(batch["failed_earlier_attempts"],
                         sc.attempt_messages(d, self.tmp / "run", self.tmp))

    def test_the_pin_is_the_one_the_pdk_was_resolved_from_and_points_stay_a_keyword(self):
        """`deck_list_record_blocks()` keeps `points` a keyword on purpose: a reader of
        the call site must see WHICH of the runner's result lists is read.  The wrapper
        keeps it one."""
        with mock.patch.object(sc, "deck_list_record_blocks", return_value=({}, {}, {})) as blocks:
            sc.deck_record_blocks(self.tmp, self.tmp, self.tmp, self.pdk, self.report,
                                  points=[], capacity_wait_s=0)
        self.assertIs(blocks.call_args.args[0], self.pdk)
        self.assertIs(blocks.call_args.args[1], self.pdk.pin)
        self.assertIs(blocks.call_args.args[2], self.report)
        self.assertEqual(blocks.call_args.kwargs["points"], [])
        self.assertEqual(blocks.call_args.kwargs["capacity_wait_s"], 0)
        self.assertEqual(blocks.call_args.kwargs["attempts"], [])


class DeckRecordHeadTest(unittest.TestCase):
    KW = dict(slug="pnp-mismatch", title="T", claim="C",
              provenance_source=Path("sim/pnp-mismatch/testbench/tb_pnp_mismatch.spice"),
              statistical_convention="N = 300 samples")

    def test_is_the_former_literal(self):
        head = sc.deck_record_head(RECORD_ID, NOW, ns(author="a@x", supersedes="20260101-000000-00000000"), **self.KW)
        self.assertEqual(head, {
            "record_id": RECORD_ID,
            "timestamp": "2026-12-07T03:04:05Z",
            "author": "a@x",
            "supersedes": "20260101-000000-00000000",
            "experiment": {
                "slug": "pnp-mismatch",
                "title": "T",
                "claim": "C",
                "provenance": "schematic",
                "provenance_source": "sim/pnp-mismatch/testbench/tb_pnp_mismatch.spice",
                "statistical_convention": "N = 300 samples",
            },
        })

    def test_no_author_flag_falls_back_to_the_default_and_a_falsy_supersedes_stays_falsy(self):
        """Issue #353: no predecessor is stored as the falsy flag value, never a sentinel."""
        with mock.patch.object(cr, "default_author", return_value="git@config") as default:
            head = sc.deck_record_head(RECORD_ID, NOW, ns(), **self.KW)
        default.assert_called_once_with()
        self.assertEqual(head["author"], "git@config")
        self.assertIsNone(head["supersedes"])
        self.assertEqual(sc.deck_record_head(RECORD_ID, NOW, ns(author="a@x"), **self.KW)["author"], "a@x")

    @staticmethod
    def committed() -> list[tuple[str, dict]]:
        out = []
        for slug in DECK_RUNNERS:
            for jf in sorted((REPO_ROOT / "sim" / slug / "records").glob("*.json")):
                out.append((f"{slug}/records/{jf.name}", json.loads(jf.read_text())))
        return out

    @staticmethod
    def rebuild(doc: dict) -> dict:
        now = datetime.strptime(doc["timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        exp = doc["experiment"]
        return sc.deck_record_head(doc["record_id"], now, ns(author=doc["author"], supersedes=doc["supersedes"]),
                                   slug=exp["slug"], title=exp["title"], claim=exp["claim"],
                                   provenance_source=exp["provenance_source"],
                                   statistical_convention=exp["statistical_convention"])

    def test_reproduces_the_head_of_every_committed_deck_list_record(self):
        """The committed `.json` twins were minted by the hand-written literals: rebuild
        each head from the record's own values and it must be the same keys and values,
        `experiment` block included.  A committed record the helper cannot reproduce is
        a renderer change that reached append-only evidence."""
        records = self.committed()
        self.assertGreaterEqual(len(records), 10, "the corpus shrank; the oracle is the committed records")
        for rel, doc in records:
            with self.subTest(record=rel):
                head = self.rebuild(doc)
                self.assertEqual(sorted(head), ["author", "experiment", "record_id", "supersedes", "timestamp"])
                for key in ("record_id", "timestamp", "author", "supersedes"):
                    self.assertEqual(head[key], doc[key], key)
                self.assertEqual(head["experiment"], doc["experiment"])

    def test_the_head_serialises_to_the_committed_bytes(self):
        """`sort_keys=True` is why a splat of the helper is the bytes the literal minted:
        insertion order is not part of the record."""
        for rel, doc in self.committed():
            with self.subTest(record=rel):
                head = self.rebuild(doc)
                literal = {"record_id": doc["record_id"], "timestamp": doc["timestamp"], "author": doc["author"],
                           "supersedes": doc["supersedes"], "experiment": dict(doc["experiment"])}
                self.assertEqual(json.dumps(head, indent=2, sort_keys=True, default=str),
                                 json.dumps(literal, indent=2, sort_keys=True, default=str))


# --------------------------------------------------------------------------
# the runners, each driven through main()
# --------------------------------------------------------------------------


class ReachedStore(Exception):
    """The artifact-store tripwire: the runner got past the report check and tried to record."""


OP_STREAM = "Using KLU as Direct Linear Solver\nvref = 1.25\n-i(v1) = 1e-06\nngspice-47 done\n"
EA_STREAM = "Using SPARSE 1.3 as Direct Linear Solver\nngspice-47 done\n"


def pnp_stream(i: int, uid: str) -> str:
    """Five parseable Monte Carlo samples for every vector `parse_samples()` wants."""
    lines = []
    for k in range(5):
        f = 1.0 + 0.01 * k + 0.001 * i
        for name, base in (("da1", 1e-6), ("da10", 1e-5), ("dr1", 2e-6), ("dr10", 2e-5),
                           ("vr1a", 0.7), ("vr1b", 0.7), ("vr10a", 0.7), ("vr10b", 0.7)):
            lines.append(f"{name} = {base * f:.12g}")
    lines.append("ngspice-47 done")
    return "\n".join(lines) + "\n"


def ea_wave(uid: str) -> str:
    """A ramp at the point's own rate: enough for `grade()` to extract from, not a claim."""
    rate = float(next(t[1:] for t in uid.split("_") if t.startswith("r") and t[1:].replace(".", "").isdigit()))
    tstop = 2 * 3.63 / rate
    rows = []
    for i in range(0, 401):
        t = tstop * i / 400
        vdd = rate * t
        por = 1.2 if vdd > 1.0 else 0.0
        rows.append(f"{t:.9e} {vdd:.6f} {por:.6f} {(2.0 if vdd > 1.9 else 0.0):.6f} {(vdd if por else 0.0):.6f} 0.6")
    return "\n".join(rows) + "\n"


def klt_factory(out: Path, streams, wave=None, unusable: str | None = None):
    """A `subprocess.run` stand-in answering the ONE `klt sim` of a driven run: a valid
    `decks[]` report over the request's own decks, their streams under `out`, or klt's
    dying words when `unusable` is set.  A `corners` request (`run_pad_load.py`'s probe)
    gets an empty corner list."""

    def run(cmd, **kw):
        assert cmd[:2] == ["klt", "sim"], cmd
        if unusable is not None:
            return subprocess.CompletedProcess(cmd, EXIT, unusable, STDERR)
        req = json.loads(Path(cmd[2]).read_text())
        outdir = Path(cmd[cmd.index("-o") + 1])
        if "decks" not in req:
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"status": "pass", "corners": []}), "")
        units = []
        for i, u in enumerate(req["decks"]):
            d = outdir / u["id"]
            d.mkdir(parents=True, exist_ok=True)
            (d / "stdout.bin").write_text(streams(i, u["id"]))
            (d / "stderr.bin").write_text("")
            if wave:
                (d / "wave.dat").write_text(wave(u["id"]))
            units.append(unit(u["id"]))
        report = {"schema_version": 3, "mode": "decks", "status": "pass", "outdir": str(outdir),
                  "unit_count": len(units), "passed": len(units), "errored": 0, "timed_out": 0, "units": units}
        return subprocess.CompletedProcess(cmd, 0, json.dumps(report), "")

    return run


def files_under(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()) if root.is_dir() else []


class Scratch:
    """Per-test directories for a driven run: git-ignored `sim/build/` scratch, so a path
    a runner makes `REPO_ROOT`-relative resolves exactly as it would in a real run."""

    def __init__(self, slug: str):
        base = REPO_ROOT / "sim" / "build" / ".test-deck-scaffold"
        base.mkdir(parents=True, exist_ok=True)
        self.root = Path(tempfile.mkdtemp(prefix=f"{slug}-", dir=base))
        self.here = self.root / "here" / slug
        self.stage = self.root / "stage"
        self.manifests = self.root / "manifests"
        self.build = self.root / "build"
        self.out = self.root / "out"

    def dispose(self):
        shutil.rmtree(self.root, ignore_errors=True)
        with contextlib.suppress(OSError):
            self.root.parent.rmdir()  # the shared base, once the last scratch is gone


def drive(mod, argv: list[str], scratch: Scratch, *, streams=lambda i, uid: OP_STREAM, wave=None,
          unusable: str | None = None, pdk=None, trip_at_store: bool = False, preflight_refusal=None):
    """Run `mod.main(argv)` in-process; report how far it got and what was written when.

    Returns `(raised, rc, run, pre, store, printed, at_store)`: the exception `main()`
    stopped with (None when it returned), its return value, the `subprocess.run` and
    `preflight_or_exit` mocks (`call_count` is how many times each was reached), the
    `store_or_exit` mock, the run's stdout, and the files under `scratch.root` when the
    store was first reached (None when it never was).

    Everything a real run would need from this host is stubbed: the artifact store
    (`trip_at_store` raises `ReachedStore` instead of recording, `preflight_refusal` is
    what the preflight raises; otherwise a fake store writes a manifest and a summary
    under `scratch.manifests`), PDK resolution, git state, netlisting, time, the
    author, the klt and host tool versions.  The runner's `HERE` and build directory
    point into the scratch, so the record it writes lands there -- never under
    `sim/<experiment>/`.
    """
    build_attr = "BUILD_DIR" if hasattr(mod, "BUILD_DIR") else "BUILD"
    seen = []

    def store(slug, record_id, stage_dir):
        seen.append(files_under(scratch.root))
        if trip_at_store:
            raise ReachedStore(slug)
        m = scratch.manifests / f"{slug}-{record_id}.manifest.json"
        s = scratch.manifests / f"{slug}-{record_id}.summary.md"
        m.parent.mkdir(parents=True, exist_ok=True)
        m.write_text("{}\n")
        s.write_text("summary\n")
        return m, s

    printed = io.StringIO()
    raised, rc = None, None
    with contextlib.ExitStack() as stack:
        run = stack.enter_context(mock.patch.object(sc.subprocess, "run", side_effect=klt_factory(
            scratch.out, streams, wave, unusable)))
        pre = stack.enter_context(mock.patch.object(evidence_store, "preflight_or_exit",
                                                      side_effect=preflight_refusal))
        sto = stack.enter_context(mock.patch.object(evidence_store, "store_or_exit", side_effect=store))
        for target, name, value in ((sc, "klt_version", "klt 9.9.9-stub"), (sc, "host_tool_versions", dict(TOOLS)),
                                    (cr, "git_state", dict(GIT)), (cr, "default_author", "builder@test")):
            stack.enter_context(mock.patch.object(target, name, return_value=value))
        for target, name, value in ((sc, "datetime", FixedDatetime), (evidence_store, "STAGE_ROOT", scratch.stage),
                                    (evidence_store, "MANIFEST_DIR", scratch.manifests), (mod, "HERE", scratch.here),
                                    (mod, build_attr, scratch.build)):
            stack.enter_context(mock.patch.object(target, name, value))
        stack.enter_context(mock.patch.object(cr, "resolve_pdk", return_value=pdk or make_pdk()))
        stack.enter_context(mock.patch.object(cr, "netlist_with_klt", side_effect=fake_netlist))
        if hasattr(mod, "datetime"):
            stack.enter_context(mock.patch.object(mod, "datetime", FixedDatetime))
        stack.enter_context(contextlib.redirect_stdout(printed))
        try:
            rc = mod.main(list(argv))
        except (cr.HarnessError, SystemExit, ReachedStore) as err:
            raised = err
    return raised, rc, run, pre, sto, printed.getvalue(), (seen[0] if seen else None)


class DrivenCase(unittest.TestCase):
    """One scratch directory per runner per test, removed afterwards."""

    def setUp(self):
        self.scratches: dict[str, Scratch] = {}
        self.addCleanup(self.dispose)

    def scratch_for(self, slug: str) -> Scratch:
        if slug not in self.scratches:
            self.scratches[slug] = Scratch(slug)
        return self.scratches[slug]

    def dispose(self):
        for s in self.scratches.values():
            s.dispose()

    @staticmethod
    def streams_for(mod):
        return lambda i, uid: pnp_stream(i, uid) if mod is PNP else EA_STREAM if mod is EA else OP_STREAM

    @staticmethod
    def wave_for(mod):
        return ea_wave if mod is EA else None


class GateTests(DrivenCase):
    def test_a_recording_run_preflights_the_store_and_a_dry_run_or_probe_does_not(self):
        for slug, mod in GATED_RUNNERS.items():
            dry = DECK_RUNNERS[slug].dry if slug in DECK_RUNNERS else ["--dry-run"]
            submit = DECK_RUNNERS[slug].submit if slug in DECK_RUNNERS else []
            for label, argv in (("dry run", dry), ("probe", ["--probe", "no-such-point", *dry[:-1]])):
                with self.subTest(runner=slug, invocation=label):
                    raised, rc, run, pre, store, printed, _ = drive(
                        mod, argv, self.scratch_for(slug), streams=self.streams_for(mod), wave=self.wave_for(mod))
                    self.assertEqual(pre.call_count, 0, f"the preflight gated a {label}: {raised!r}")
                    self.assertEqual(run.call_count, 0, f"a {label} submitted")
                    store.assert_not_called()
            with self.subTest(runner=slug, invocation="recording run"):
                raised, rc, run, pre, store, printed, _ = drive(
                    mod, submit, self.scratch_for(slug), streams=self.streams_for(mod), wave=self.wave_for(mod),
                    trip_at_store=True)
                self.assertEqual(pre.call_count, 1, f"the preflight did not gate the run: {raised!r}")

    def test_the_store_s_refusal_stops_the_run_before_any_submit(self):
        """Not caught, not reshaped: the store's own exit is the run's, and it comes
        before anything is built, staged or submitted."""
        for slug, mod in GATED_RUNNERS.items():
            with self.subTest(runner=slug):
                argv = DECK_RUNNERS[slug].submit if slug in DECK_RUNNERS else []
                s = self.scratch_for(slug)
                raised, rc, run, pre, store, printed, at_store = drive(
                    mod, argv, s, streams=self.streams_for(mod), wave=self.wave_for(mod),
                    preflight_refusal=SystemExit("evidence store unavailable, refusing to run"))
                self.assertIsInstance(raised, SystemExit, f"stopped with {raised!r}")
                self.assertEqual(str(raised), "evidence store unavailable, refusing to run")
                self.assertEqual(pre.call_count, 1)
                self.assertEqual(run.call_count, 0)
                store.assert_not_called()
                self.assertEqual(files_under(s.root), [], "the run went on past the refusal")

    def test_a_pin_mismatch_is_refused_before_the_plan_or_the_submit(self):
        bad = make_pdk(commit="0" * 40)
        for slug, mod in GATED_RUNNERS.items():
            with self.subTest(runner=slug):
                dry = DECK_RUNNERS[slug].dry if slug in DECK_RUNNERS else ["--dry-run"]
                raised, rc, run, pre, store, printed, _ = drive(
                    mod, dry, self.scratch_for(slug), pdk=bad, streams=self.streams_for(mod), wave=self.wave_for(mod))
                self.assertIsInstance(raised, cr.HarnessError, f"stopped with {raised!r}")
                self.assertIn("--allow-pdk-mismatch", str(raised))
                self.assertEqual(run.call_count, 0)
                self.assertNotIn("dry run", printed, "the plan was printed before the refusal")
                store.assert_not_called()

    def test_the_override_admits_a_mismatch_and_the_dry_run_still_prints_its_plan(self):
        bad = make_pdk(commit="0" * 40)
        for slug, mod in GATED_RUNNERS.items():
            with self.subTest(runner=slug):
                dry = DECK_RUNNERS[slug].dry if slug in DECK_RUNNERS else ["--dry-run"]
                s = self.scratch_for(slug)
                raised, rc, run, pre, store, printed, _ = drive(
                    mod, dry + ["--allow-pdk-mismatch"], s, pdk=bad, streams=self.streams_for(mod), wave=self.wave_for(mod))
                self.assertIsNone(raised, f"stopped with {raised!r}")
                self.assertEqual(rc, 0)
                self.assertEqual(run.call_count, 0, "a dry run submits nothing")
                self.assertIn("dry run", printed)
                self.assertEqual(files_under(s.here), [], "a dry run writes no record")


class EvidenceOrderTests(DrivenCase):
    def test_refuse_existing_runs_before_the_plan_on_two_runners_and_after_it_on_early_assert(self):
        """The one ordering the drivers deliberately differ in (issue #654, "Ordering"):
        the helper is called where each `main()` had the block, so neither moved."""
        for slug, r in DECK_RUNNERS.items():
            with self.subTest(runner=slug):
                s = self.scratch_for(slug)
                rid = RECORD_ID + ("-pilot" if r.mod is EA else "")
                (s.here / "records").mkdir(parents=True)
                (s.here / "records" / f"{rid}.md").write_text("earlier record")
                raised, rc, run, pre, store, printed, _ = drive(
                    r.mod, r.dry, s, streams=self.streams_for(r.mod), wave=self.wave_for(r.mod))
                self.assertEqual(run.call_count, 0, "nothing is submitted on a collision")
                store.assert_not_called()
                if r.mod is EA:
                    self.assertIsNone(raised, f"the dry run comes first: {raised!r}")
                    self.assertEqual(rc, 0)
                    self.assertIn("dry run", printed)
                else:
                    self.assertIsInstance(raised, SystemExit, f"stopped with {raised!r}")
                    self.assertEqual(str(raised), f"{s.here / 'records' / (rid + '.md')} exists -- sim/ is append-only")
                    self.assertNotIn("dry run", printed, "the plan was printed before the refusal")

    def test_a_recording_run_refuses_the_collision_before_it_submits(self):
        for slug, r in DECK_RUNNERS.items():
            with self.subTest(runner=slug):
                s = self.scratch_for(slug)
                rid = RECORD_ID + ("-pilot" if r.mod is EA else "")
                (s.here / "records").mkdir(parents=True)
                (s.here / "records" / f"{rid}.json").write_text("{}")
                raised, rc, run, pre, store, printed, _ = drive(
                    r.mod, r.submit, s, streams=self.streams_for(r.mod), wave=self.wave_for(r.mod))
                self.assertIsInstance(raised, SystemExit, f"stopped with {raised!r}")
                self.assertEqual(str(raised), f"{s.here / 'records' / (rid + '.json')} exists -- sim/ is append-only")
                self.assertEqual(run.call_count, 0)
                store.assert_not_called()


class FullRunTests(DrivenCase):
    """Past the store, which `test_sim_common_deck_report.py`'s harness never is."""

    def run_all(self, slug: str, **kw):
        r = DECK_RUNNERS[slug]
        return drive(r.mod, r.submit, self.scratch_for(slug), streams=self.streams_for(r.mod),
                     wave=self.wave_for(r.mod), **kw)

    def test_the_store_sees_the_snapshot_staged_and_no_record_byte_yet(self):
        """Store the staged bytes FIRST (each driver's own comment): the request as
        submitted is in the stage dir when the store runs, and nothing is under
        `records/` or `netlist-snapshots/` until the store has answered."""
        for slug in DECK_RUNNERS:
            with self.subTest(runner=slug):
                s = self.scratch_for(slug)
                raised, rc, run, pre, store, printed, at_store = self.run_all(slug)
                self.assertIsNone(raised, f"stopped with {raised!r}")
                self.assertIsNotNone(rc)
                self.assertEqual(run.call_count, 1, "exactly one klt invocation")
                self.assertEqual(store.call_count, 1)
                self.assertEqual(store.call_args.args[0], DECK_RUNNERS[slug].mod.SLUG)
                rid = RECORD_ID + ("-pilot" if DECK_RUNNERS[slug].mod is EA else "")
                staged = [f[len(f"stage/{DECK_RUNNERS[slug].mod.SLUG}/{rid}/"):] for f in at_store
                          if f.startswith(f"stage/{DECK_RUNNERS[slug].mod.SLUG}/{rid}/")]
                for name in ("request.json", "report.json", "klt.stderr"):
                    self.assertIn(f"batch/{name}", staged)
                self.assertGreater(len(staged), 3, "the per-point evidence is staged with the snapshot")
                self.assertEqual([f for f in at_store if f.startswith(("here/", "manifests/"))], [],
                                 "a record byte or a manifest existed before the store ran")
                written = files_under(s.here)
                self.assertIn(f"records/{rid}.json", written)
                self.assertIn(f"records/{rid}.md", written)
                self.assertIn(f"netlist-snapshots/{rid}.spice", written)
                self.assertTrue((s.manifests / f"{DECK_RUNNERS[slug].mod.SLUG}-{RECORD_ID}"
                                 f"{'-pilot' if DECK_RUNNERS[slug].mod is EA else ''}.manifest.json").is_file())

    def test_the_record_is_what_the_helpers_build(self):
        for slug in DECK_RUNNERS:
            with self.subTest(runner=slug):
                r = DECK_RUNNERS[slug]
                mod = r.mod
                s = self.scratch_for(slug)
                raised, rc, run, pre, store, printed, _ = self.run_all(slug)
                self.assertIsNone(raised, f"stopped with {raised!r}")
                rid = RECORD_ID + ("-pilot" if mod is EA else "")
                (jf,) = (s.here / "records").glob("*.json")
                (mf,) = (s.here / "records").glob("*.md")
                self.assertEqual(jf.name, f"{rid}.json")
                doc = json.loads(jf.read_text())
                # the head: the helper, fed the run's own frozen inputs
                source, man = {"por-bias-ok-early-assert": (EA.TESTBENCH, json.loads(EA.MANIFEST.read_text())),
                               "bias-core-op-branch": (OP.TESTBENCH, None), "pnp-mismatch": (PNP.DECK, None)}[slug]
                head = sc.deck_record_head(rid, NOW, ns(author="builder@test", supersedes=None), slug=mod.SLUG,
                                           title=doc["experiment"]["title"], claim=doc["experiment"]["claim"],
                                           provenance_source=source.relative_to(REPO_ROOT),
                                           statistical_convention=doc["experiment"]["statistical_convention"])
                self.assertEqual({k: doc[k] for k in head}, head)
                self.assertEqual(doc["author"], "builder@test")
                self.assertEqual(doc["timestamp"], "2026-12-07T03:04:05Z")
                self.assertFalse(doc["supersedes"])
                self.assertEqual(doc["experiment"]["provenance_source"], str(source.relative_to(REPO_ROOT)))
                if man is not None:
                    self.assertEqual((doc["experiment"]["title"], doc["experiment"]["claim"],
                                      doc["experiment"]["statistical_convention"]),
                                     (man["title"], man["claim"], man["statistical_convention"]))
                # the provenance group, as the shared builders render it
                self.assertEqual(doc["backend"], "batch")
                self.assertEqual(doc["git"], GIT)
                self.assertEqual(doc["pdk"]["matches_pin"], True)
                self.assertEqual(doc["batch"]["capacity_wait_s"], 600.0)
                self.assertEqual(doc["batch"]["klt_client"], "klt 9.9.9-stub")
                self.assertEqual(doc["batch"]["failed_earlier_attempts"], [])
                self.assertEqual("sampling_method" in doc["batch"], mod is PNP)
                # the committed JSON bytes: sorted keys, and `default=str` where the driver writes it
                self.assertEqual(jf.read_text(), json.dumps(doc, indent=2, sort_keys=True, default=str) + "\n")
                # the links: every path a reader can follow exists and names the files written
                links = doc["links"]
                for key, path in links.items():
                    if not (mod is PNP and key == "run_script"):
                        # pnp-mismatch spells this one off HERE, not __file__: under a real
                        # HERE the two are the same directory, under the harness they are not
                        self.assertTrue((REPO_ROOT / path).exists(), f"{key}: {path}")
                self.assertEqual(links["run_script" if mod is PNP else "runner"],
                                 str(((s.here if mod is PNP else Path(mod.__file__).parent)
                                      / Path(mod.__file__).name).relative_to(REPO_ROOT)))
                self.assertEqual((REPO_ROOT / links["record"]).resolve(), mf.resolve())
                self.assertEqual((REPO_ROOT / links["json_record" if mod is PNP else "json"]).resolve(), jf.resolve())
                # the md is the json, rendered.  pnp-mismatch and early-assert hand
                # `rec["links"]` to the trailer in dict order, so from the sort_keys twin
                # the Links bullets come out in a different order than the writer's --
                # the same lines, and everything around them identical.  (op-branch
                # passes its own `links=` list and re-renders byte for byte.)
                rendered = (EA.render_md if mod is EA else mod.render_record)(doc).splitlines()
                written = mf.read_text().splitlines()
                bullets = lambda lines: sorted(l for l in lines if l.lstrip().startswith("- ") and ": `" in l)  # noqa: E731
                plain = lambda lines: [l for l in lines if not (l.lstrip().startswith("- ") and ": `" in l)]  # noqa: E731
                self.assertEqual(plain(rendered), plain(written))
                self.assertEqual(bullets(rendered), bullets(written))
                if mod is OP:
                    self.assertEqual(rendered, written)

    def test_an_unusable_report_refuses_after_one_submit_with_nothing_staged_or_stored(self):
        for slug in DECK_RUNNERS:
            with self.subTest(runner=slug):
                s = self.scratch_for(slug)
                raised, rc, run, pre, store, printed, at_store = self.run_all(slug, unusable="runner unavailable")
                self.assertIsInstance(raised, cr.HarnessError, f"stopped with {raised!r}")
                self.assertIn(f"klt exit {EXIT}, report status NO-JSON", str(raised))
                self.assertIn("NOT falling back to a local grid", str(raised))
                self.assertEqual(run.call_count, 1)
                store.assert_not_called()
                self.assertIsNone(at_store)
                self.assertEqual(files_under(s.here), [])
                self.assertEqual(files_under(s.manifests), [])


# --------------------------------------------------------------------------
# Source-level guards: the scaffold is declared once, and every driver is in the table
# --------------------------------------------------------------------------

#: what a scaffold runner must not write by hand any more -> the text of the former copy
GATE_BLOCKS = {
    "the evidence-store preflight": "preflight_or_exit(",
    "the PDK pin load": "load_pin()",
    "the PDK resolution": "resolve_pdk(",
    "the pin gate": "pdk.matches_pin",
}
DECK_BLOCKS = {
    **GATE_BLOCKS,
    "the append-only refusal": "refuse_existing(",
    "the stage directory": "stage_dir_for(",
    "the manifest path": "manifest_path(",
    "the submit": "submit_prepared(",
    "the report check": "require_deck_report(",
    "the snapshot": "snapshot_deck_request(",
    "the store": "store_or_exit(",
    "the archived attempts": "attempt_messages(",
    "the git state": "git_state(",
    "the provenance blocks": "deck_list_record_blocks(",
}


def runner_sources() -> dict[str, str]:
    """`{path relative to sim/: source}` for every `sim/*/run_*.py`."""
    found = {p.relative_to(REPO_ROOT / "sim").as_posix(): p.read_text()
             for p in sorted((REPO_ROOT / "sim").glob("*/run_*.py"))}
    assert found, "no runner sources found"
    return found


def main_body(src: str) -> str:
    return src.split("\ndef main(", 1)[1]


def script_name(mod) -> str:
    return f"{Path(mod.__file__).parent.name}/{Path(mod.__file__).name}"


class ScaffoldIsDeclaredOnce(unittest.TestCase):
    def test_every_runner_using_the_scaffold_is_in_the_tables(self):
        """Derived from the call sites, like `RUNNERS` in the deck-batch and deck-report
        suites: a fourth runner that calls a scaffold helper joins a table or fails here."""
        srcs = runner_sources()
        gated = {rel for rel, src in srcs.items() if "preflight_evidence_store(" in src}
        self.assertEqual(gated, {script_name(m) for m in GATED_RUNNERS.values()},
                         "a runner calls preflight_evidence_store() but is not in GATED_RUNNERS "
                         "(or GATED_RUNNERS names one that no longer does)")
        deck = {rel for rel, src in srcs.items() if "submit_deck_list(" in src}
        self.assertEqual(deck, {script_name(r.mod) for r in DECK_RUNNERS.values()},
                         "a runner calls submit_deck_list() but is not in DECK_RUNNERS "
                         "(or DECK_RUNNERS names one that no longer does)")

    def test_no_gated_runner_hand_rolls_the_gate(self):
        for slug, mod in GATED_RUNNERS.items():
            src = Path(mod.__file__).read_text()
            for block, needle in GATE_BLOCKS.items():
                with self.subTest(runner=slug, block=block):
                    self.assertNotIn(needle, src, f"{slug} hand-rolls {block}")
            self.assertEqual(src.count("preflight_evidence_store("), 1, slug)
            self.assertEqual(src.count("resolve_pinned_pdk("), 1, slug)

    def test_no_deck_list_runner_hand_rolls_a_scaffold_block(self):
        for slug, r in DECK_RUNNERS.items():
            src = Path(r.mod.__file__).read_text()
            for block, needle in DECK_BLOCKS.items():
                with self.subTest(runner=slug, block=block):
                    self.assertNotIn(needle, src, f"{slug} hand-rolls {block}")

    def test_each_deck_list_main_reads_the_scaffold_once(self):
        """gate, build, dry-run, submit, grade, store, record: each shared call appears
        exactly once in `main()`, so a second inline copy cannot grow beside it."""
        for slug, r in DECK_RUNNERS.items():
            body = main_body(Path(r.mod.__file__).read_text())
            for helper in ("preflight_evidence_store(", "resolve_pinned_pdk(", "deck_record_id(",
                           "deck_evidence_paths(", "submit_deck_list(", "store_deck_evidence(",
                           "deck_record_blocks(", "deck_record_head("):
                with self.subTest(runner=slug, helper=helper):
                    self.assertEqual(body.count(helper), 1, f"{helper} appears {body.count(helper)} times")

    def test_record_bytes_stay_per_driver(self):
        """What the issue says must not move: the `links` key names, the `default=str` on
        the JSON write (present on two drivers, absent on the third), and the
        early-assert record-id suffix, each still written in the driver that owns it."""
        op = Path(OP.__file__).read_text()
        pnp = Path(PNP.__file__).read_text()
        ea = Path(EA.__file__).read_text()
        for key in ('"runner": str(', '"json": str('):
            self.assertIn(key, op)
            self.assertIn(key, ea)
        self.assertIn('"run_script": str(', pnp)
        self.assertIn('"json_record": str(', pnp)
        self.assertIn("json.dumps(record, indent=2, sort_keys=True, default=str)", op)
        self.assertIn("json.dumps(rec, indent=2, sort_keys=True, default=str)", ea)
        self.assertIn("json.dumps(record, indent=2, sort_keys=True) +", pnp)
        self.assertNotIn("default=str", pnp)
        self.assertIn('deck_record_id(f"-{args.grid}")', ea)
        self.assertIn('batch_block["sampling_method"]', pnp)


if __name__ == "__main__":
    unittest.main(verbosity=2)
