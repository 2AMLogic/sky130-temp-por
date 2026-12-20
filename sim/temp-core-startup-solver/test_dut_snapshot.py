#!/usr/bin/env python3
"""The solver sweep's historical-DUT path, pinned on committed evidence (issue #675).

`run --dut-snapshot RECORD-ID` exists so an evidence re-qualification changes the PDK pin
and nothing else.  What keeps that claim honest:

  * `embedded_subckt()` recovers exactly what `subckt_text()` embeds (comment header
    through `.ends`);
  * a record's frozen snapshot yields one text per DUT, the same in every one of its decks;
  * the deck it builds differs from the predecessor's committed deck in one comment line
    only, and the default path still builds the predecessor's own header;
  * the record's Netlist provenance line and `dut` block are derived from the run.

The two cited records and their snapshots are append-only evidence, so they are a stable
oracle.  Stdlib only: no SPICE, no PDK, no fleet, no record written.

Run: python3 -I sim/temp-core-startup-solver/test_dut_snapshot.py
"""
from __future__ import annotations

import difflib
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_solver_sweep as rss  # noqa: E402

LATER, EARLIER = "20261010-200708-47b96e5", "20261010-100955-292949a"
HISTORICAL = {"bias_core": "49daee3a53d0ed9c68352afe646dbf0dfd06d2477fe216d85ef0e1481839e55d",
              "temp_core": "d8ae348bdd572fa3be2b25f9dfbe359da34a03173e368e8a6c525f765121c0c0"}


def snapshot(record_id, combo):
    return (rss.SIM_DIR / rss.SLUG / "netlist-snapshots" / record_id / f"{combo}.spice").read_text()


def changed(a, b):
    return [ln for ln in difflib.unified_diff(a.splitlines(), b.splitlines(), lineterm="", n=0)
            if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]


class EmbeddedSubcktTest(unittest.TestCase):
    def test_round_trips_what_subckt_text_embeds(self):
        for name in rss.DUTS:
            self.assertEqual(rss.embedded_subckt(rss.subckt_text(name), name), rss.subckt_text(name))

    def test_is_none_without_a_complete_block(self):
        self.assertIsNone(rss.embedded_subckt("* x\n.subckt other a b\n.ends\n", "bias_core"))
        self.assertIsNone(rss.embedded_subckt(".subckt bias_core a b\nX1 a b\n", "bias_core"))


class SnapshotTest(unittest.TestCase):
    def test_one_text_per_dut_shared_by_every_deck_of_both_predecessors(self):
        texts, info = rss.dut_from_snapshot(LATER)
        self.assertEqual((info["snapshot"], info["files"]), (LATER, 7))
        self.assertEqual(info["sha256"], HISTORICAL)
        self.assertEqual(rss.dut_from_snapshot(EARLIER)[1]["sha256"], HISTORICAL)
        self.assertTrue(all(rss.embedded_subckt(texts[n], n) == texts[n] for n in rss.DUTS))

    def test_refuses_a_snapshot_that_is_not_there(self):
        with self.assertRaises(SystemExit):
            rss.dut_from_snapshot("19990101-000000-nosuchrec")

    def test_decks_differ_from_the_predecessor_by_one_comment_line_only(self):
        dut = rss.dut_from_snapshot(LATER)
        for scen in rss.SCENARIOS:
            for var in rss.VARIANTS:
                combo = f"{scen}__{var}"
                d = changed(snapshot(EARLIER, combo), rss.build_netlist(scen, var, dut))
                self.assertEqual(len(d), 2, combo)
                self.assertTrue(all(ln[1:].startswith("*") for ln in d), combo)
                self.assertIn("netlist-snapshots/" + LATER, d[1])

    def test_the_default_path_still_builds_the_predecessor_s_header(self):
        def head(text):
            return text[:text.index("\n* bias_core")]

        self.assertEqual(head(snapshot(LATER, "en-delayed__base")), head(rss.build_netlist("en-delayed", "base")))


class RecordLinesTest(unittest.TestCase):
    def test_the_dut_block_compares_the_snapshot_with_the_committed_export(self):
        texts, info = rss.dut_from_snapshot(LATER)
        block = rss.dut_block(info)
        self.assertEqual(block["sha256"], HISTORICAL)
        for name in rss.DUTS:
            same = texts[name] == rss.embedded_subckt(rss.subckt_text(name), name)
            self.assertEqual(block["vs_current_committed"][name]["identical"], same)
            self.assertEqual(bool(block["vs_current_committed"][name]["changed_lines"]), not same)
        self.assertIsNone(rss.dut_block(None)["snapshot"])

    def test_provenance_and_supersedes_lines_come_from_the_block(self):
        _, info = rss.dut_from_snapshot(LATER)
        line = rss.netlist_provenance_line("RID", rss.dut_block(info))
        self.assertIn(f"`netlist-snapshots/{LATER}/`", line)
        self.assertIn("see `netlist-snapshots/RID/`", line)
        for name, vs in rss.dut_block(info)["vs_current_committed"].items():
            self.assertIn(f"`{name}` " + ("is byte-identical to the current committed netlist" if vs["identical"]
                                          else "differs from the current committed"), line)
        self.assertIn(LATER, rss.supersedes_dut_note(rss.dut_block(info)))
        plain = rss.dut_block(None)
        self.assertIn("schematic-derived committed `design/netlist/{bias_core,temp_core}.spice`", rss.netlist_provenance_line("RID", plain))
        self.assertEqual(rss.supersedes_dut_note(plain), "")


class RunIdentityTest(unittest.TestCase):
    """Review of #687: a saved run's DUT comes from what it submitted, not from the checkout that probes or records it."""

    def test_probe_and_record_use_the_run_s_snapshot_not_the_checkout(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            _, info = rss.dut_from_snapshot(LATER)
            (run / "run.json").write_text(json.dumps({"dut": info}))
            texts, again = rss.run_dut(run)
            self.assertEqual(again["sha256"], HISTORICAL)
            self.assertIn(HISTORICAL["bias_core"], {rss.sha256(texts["bias_core"])})
            self.assertEqual(rss.dut_block(info)["sha256"], HISTORICAL)

    def test_a_run_with_no_snapshot_is_identified_from_its_submitted_decks(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "en-high__base").mkdir()
            deck = rss.build_netlist("en-high", "base", ({n: snapshot(LATER, "en-high__base") and rss.embedded_subckt(snapshot(LATER, "en-high__base"), n) for n in rss.DUTS}, None))
            (run / "en-high__base" / "netlist.spice").write_text(deck)
            block = rss.dut_block(None, run)
            self.assertEqual(block["sha256"], HISTORICAL)
            self.assertFalse(block["vs_current_committed"]["bias_core"]["identical"])

    def _legacy_run(self, tmp):
        run = Path(tmp)
        (run / "run.json").write_text('{"dut": null}')
        (run / "en-high__base").mkdir()
        texts = {n: rss.embedded_subckt(snapshot(LATER, "en-high__base"), n) for n in rss.DUTS}
        (run / "en-high__base" / "netlist.spice").write_text(rss.build_netlist("en-high", "base", (texts, None)))
        return run

    def test_probe_of_a_no_snapshot_run_decks_the_submitted_dut(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "r").mkdir()
            run = self._legacy_run(Path(tmp) / "r")
            old, rss.BUILD = rss.BUILD, Path(tmp)
            self.addCleanup(setattr, rss, "BUILD", old)
            args = mock.Mock(run_id="r", point=["en-high:base:tt_27c_3.30v"], waveform_vectors=None)
            with mock.patch.object(rss.sim_common, "run_local_probe", return_value=mock.Mock(returncode=0)):
                rss.cmd_probe(args)
            deck = (run / "probe" / "en-high__base__tt_27c_3.30v" / "netlist.spice").read_text()
            submitted = {n: rss.embedded_subckt(deck, n) for n in rss.DUTS}
            self.assertEqual({n: rss.sha256(t) for n, t in submitted.items()}, HISTORICAL)

    def test_resume_without_run_id_does_not_probe_a_none_directory(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            old, rss.BUILD = rss.BUILD, Path(tmp)
            self.addCleanup(setattr, rss, "BUILD", old)
            args = mock.Mock(resume=True, run_id=None, dut_snapshot=None, allow_dirty=False, scenario=None, variant=None,
                             jobs=1, wait_for_capacity=0, waveform_vectors=None, corner=None)
            git = {"sha": "abc1234", "branch": "b", "dirty": False}
            with mock.patch.object(rss.evidence_store, "preflight_or_exit"), mock.patch.object(rss.cr, "git_state", return_value=git), \
                    mock.patch.object(rss.sim_common, "refuse_unsubmittable"), mock.patch.object(rss.sim_common, "submit_prepared", return_value={}), \
                    mock.patch.object(rss.sim_common, "klt_version", return_value="x"):
                self.assertEqual(rss.cmd_run(args), 0)  # was a TypeError on `BUILD / None`


if __name__ == "__main__":
    unittest.main()
