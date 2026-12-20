#!/usr/bin/env python3
"""Matrix + verdict-rule tests for run_reassert_diagnosis.py (issue #142). Stdlib only, no SPICE.

Run: python3 -I sim/supply-ramp-top/test_reassert_diagnosis.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_reassert_diagnosis as rd  # noqa: E402


def run(i, role, physical=True, resolved=True, n_rel=1, n_re=0, t_rel=3.0e-3, usable=True):
    chk = None
    if usable:
        chk = {"physical": {"ok": physical}, "resolution_ok": resolved, "ramp_ok": True,
               "resetn": {"n_reassert": n_re, "n_release": n_rel, "n_runt": 0, "t_release_s": t_rel}}
    return {"id": i, "role": role, "check": chk}


class MatrixTest(unittest.TestCase):
    def test_exact_points_and_controls_present_once(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        cases = rd.build_matrix(man)
        ids = [c["id"] for c in cases]
        self.assertEqual(len(ids), len(set(ids)))
        for pname, pt in man["reassert_diagnosis"]["points"].items():
            rate = pt["rate_v_per_s"]
            base = [c for c in cases if c["point"] == pname and c["variant"] == "base" and c["rate"] == rate]
            self.assertEqual(len(base), 1)
            self.assertGreaterEqual(len([c for c in cases if c["point"] == pname and c["role"] == "solver"]), 1)
            self.assertGreaterEqual(len({c["rate"] for c in cases if c["point"] == pname and c["role"] == "adjacent-rate"}), 1)

    def test_netlist_keeps_dut_and_adds_only_saves_and_options(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        case = next(c for c in rd.build_matrix(man) if c["variant"] == "trap")
        text = rd.netlist_for("XDUT VDD 0 PTAT CTAT RESETn temp_por_top\n", man, case)
        self.assertIn(".options method=trap trtol=7", text)
        self.assertIn("v(xdut.xpor.trip)", text)
        self.assertIn(rd.camp.DUT_NETLIST.read_text().split("\n", 1)[1].split(".end")[0][:200], text)


class SelectionTest(unittest.TestCase):
    """Review findings on PR #705: declared ids, prepared-request corner, empty selection."""

    def test_declared_ids_is_union_of_initial_and_retry_cases(self):
        saved = {"cases": ["a", "b"], "retries": [{"cases": ["b", "c"]}, {"cases": ["d"]}]}
        self.assertEqual(rd.declared_ids(saved), ["a", "b", "c", "d"])

    def test_declared_ids_empty_list_is_not_legacy(self):
        self.assertEqual(rd.declared_ids({"cases": []}), [])
        self.assertIsNone(rd.declared_ids({}))

    def test_retry_accepts_an_extension_case_in_only(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        ids = [c["id"] for c in rd.build_matrix(man)]
        saved = {"cases": ids[:1], "retries": [{"cases": ids[1:2]}], "source_record": "src"}
        snap, got = rd.retry_selection(saved, None, [ids[1]], "src")
        self.assertEqual(got, ids[:2])

    def test_prepared_request_with_other_supply_is_refused(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        case = rd.build_matrix(man)[0]
        req = rd.request_for(man, case)
        req.get("batch", {}).pop("capacity_wait_s", None)
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            other = json.loads(json.dumps(req))
            other["corners"]["supply_v"]["vset"] = [req["corners"]["supply_v"]["vset"][0] + 0.66]
            (d / "request.json").write_text(json.dumps(other))
            self.assertIsNotNone(rd.prepared_mismatch(d, None, req))
            (d / "request.json").write_text(json.dumps(req))
            self.assertIsNone(rd.prepared_mismatch(d, None, req))


HISTORICAL_RECORD = "20261010-115058-392ad30-reassert-diagnosis"  # live-build: no archived_netlist
FROZEN_RECORD = "20261220-041658-80b9dc0d-reassert-diagnosis"  # frozen decks: cites its source campaign's snapshot


class ProvenanceHeaderTest(unittest.TestCase):
    """The netlist-provenance header names the record's own snapshot directory (#718).

    The live-build fallback was a plain string, so a historical record rendered the
    literal `{rec['record_id']}` where its id belongs.
    """

    def _render(self, record_id):
        rec = json.loads((rd.HERE / "records" / f"{record_id}.json").read_text())
        header = next(l for l in rd.render_md(rec).splitlines() if l.startswith("- **Netlist provenance**"))
        return rec, header

    def test_historical_live_build_header_names_its_own_snapshot_dir(self):
        rec, header = self._render(HISTORICAL_RECORD)
        self.assertNotIn("archived_netlist", rec)
        self.assertIn(f"`netlist-snapshots/{rec['record_id']}/`", header)
        self.assertNotIn("{rec", header)
        self.assertEqual(rec["links"]["netlist_snapshots"], f"sim/supply-ramp-top/netlist-snapshots/{rec['record_id']}/")
        self.assertTrue((rd.HERE / "netlist-snapshots" / rec["record_id"]).is_dir())

    def test_frozen_deck_header_names_source_and_own_snapshot_dirs(self):
        rec, header = self._render(FROZEN_RECORD)
        ar = rec["archived_netlist"]
        self.assertIn(f"`{ar['snapshot']}`", header)
        self.assertIn(f"`netlist-snapshots/{rec['record_id']}/`", header)
        self.assertNotIn("{rec", header)
        for d in (ar["snapshot"], rec["links"]["netlist_snapshots"]):
            self.assertTrue((rd.HERE.parent.parent / d).is_dir(), d)


class DeckSolverOptionsTest(unittest.TestCase):
    """A live-build record must not relabel the solver of a deck that was already submitted."""

    BASE = "* tb\n.options method=gear trtol=50\n\n* temp_por_top -- generated by design/netlist.py\n.end\n"

    def test_declared_options_match_and_changed_options_are_refused(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        variants = man["reassert_diagnosis"]["variants"]
        with_opts = [v for v, s in variants.items() if s.get("options")]
        self.assertTrue(with_opts)
        for case in rd.build_matrix(man):
            deck = rd.netlist_for(None, man, case, self.BASE)
            self.assertIsNone(rd.deck_options_mismatch(deck, man, case), case["id"])
            if case["variant"] in with_opts:
                swapped = deck.replace(f".options {variants[case['variant']]['options']}", ".options method=trap trtol=7 reltol=3e-3")
                self.assertIsNotNone(rd.deck_options_mismatch(swapped, man, case), case["id"])
            else:
                extra = deck.replace("\n* temp_por_top", "\n.options method=trap\n* temp_por_top")
                self.assertIsNotNone(rd.deck_options_mismatch(extra, man, case), case["id"])

    def test_variant_relabelled_in_manifest_after_submission_is_refused(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        case = next(c for c in rd.build_matrix(man) if c["variant"] == "trtol7")
        deck = rd.netlist_for(None, man, case, self.BASE)  # submitted as gear
        man["reassert_diagnosis"]["variants"]["trtol7"]["options"] = "method=trap trtol=7"
        self.assertIn("differ", rd.deck_options_mismatch(deck, man, case))

    def test_deck_without_additions_block_is_refused(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        case = rd.build_matrix(man)[0]
        self.assertIsNotNone(rd.deck_options_mismatch(self.BASE, man, case))


class SubmissionFreezeTest(unittest.TestCase):
    """Roles and prepared bytes are the submission-time ones, or record refuses."""

    def _frozen(self, man, matrix, dirs):
        saved = {"case_inputs": {}, "case_roles": {c["id"]: c["role"] for c in matrix}}
        for c in matrix:
            deck, req = rd.case_inputs(man, c, None, TestDeck.BASE)
            d = dirs / c["id"]
            d.mkdir()
            (d / "netlist.spice").write_text(deck)
            (d / "request.json").write_text(json.dumps(req))
            saved["case_inputs"][c["id"]] = {"deck_sha256": rd.hashlib.sha256(deck.encode()).hexdigest(),
                                             "request_sha256": rd.hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()}
        return saved

    def test_role_swap_changes_the_verdict_and_is_refused(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        matrix = rd.build_matrix(man)
        saved = {"case_roles": {c["id"]: c["role"] for c in matrix}}
        self.assertEqual(rd.roles_mismatch(saved, matrix), {})
        runs = [run("n", "exact", physical=False, n_re=1), run("c1", "adjacent-rate"), run("c2", "adjacent-rate")]
        self.assertEqual(rd.verdict_for_point(runs)[0], "unresolved")
        swapped = [dict(r, role="exact") if r["id"] != "n" else r for r in runs]
        self.assertEqual(rd.verdict_for_point(swapped)[0], "solver/nonphysical artifact")
        flipped = json.loads(json.dumps(matrix))
        flipped[-1]["role"] = "exact"
        self.assertIn(flipped[-1]["id"], rd.roles_mismatch(saved, flipped))
        # legacy run with nothing recoverable: refused, not waved through
        self.assertEqual(set(rd.roles_mismatch({}, flipped)), {c["id"] for c in flipped})

    def test_legacy_roles_are_recovered_from_the_recorded_revision(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        matrix = rd.build_matrix(man)
        blob = json.dumps(man).encode()
        legacy = {"git": {"sha": "abc"}, "cases": [c["id"] for c in matrix]}
        real = rd.cr.committed_blob
        rd.cr.committed_blob = lambda rel, rev="HEAD": blob if rev == "abc" else None
        try:
            self.assertEqual(rd.roles_mismatch(legacy, matrix), {})
            flipped = json.loads(json.dumps(matrix))
            flipped[-1]["role"] = "exact"
            self.assertEqual(set(rd.roles_mismatch(legacy, flipped)), {flipped[-1]["id"]})
            # a case first added by a retry takes its role from that retry's revision
            retried = {"git": {"sha": "abc"}, "cases": [matrix[0]["id"]],
                       "retries": [{"git": {"sha": "zzz"}, "cases": [matrix[1]["id"]]}]}
            self.assertIn(matrix[1]["id"], rd.roles_mismatch(retried, matrix[:2]))
        finally:
            rd.cr.committed_blob = real

    def test_legacy_deck_must_be_its_own_case(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        a, b = [c for c in rd.build_matrix(man) if c["variant"] == "trtol7"][:2]
        mk = lambda c: rd.netlist_for(None, man, c, f"* tb\n.param rate={c['rate']:g}\n\n* temp_por_top -- generated by design/netlist.py\n.end\n")
        da, db = mk(a), mk(b)
        self.assertNotEqual(a["rate"], b["rate"])
        self.assertIsNone(rd.deck_identity_mismatch(da, a))
        self.assertIsNotNone(rd.deck_identity_mismatch(db, a))  # swapped decks
        self.assertIsNotNone(rd.deck_identity_mismatch(da.replace(a["id"], b["id"]), a))
        base = TestDeck.BASE
        self.assertIsNotNone(rd.deck_identity_mismatch(base, a))  # ambiguous: no case id

    def test_swapped_prepared_decks_are_refused(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        matrix = rd.build_matrix(man)[:2]
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            saved = self._frozen(man, matrix, root)
            for c in matrix:
                self.assertIsNone(rd.disk_digest_mismatch(saved, c["id"], root / c["id"]))
            a, b = (root / c["id"] / "netlist.spice" for c in matrix)
            ta, tb = a.read_text(), b.read_text()
            a.write_text(tb + "* x\n")
            self.assertIn("deck", rd.disk_digest_mismatch(saved, matrix[0]["id"], a.parent))
            a.write_text(ta)
            (a.parent / "request.json").write_text(json.dumps({"x": 1}))
            self.assertIn("request", rd.disk_digest_mismatch(saved, matrix[0]["id"], a.parent))
            self.assertIsNone(rd.disk_digest_mismatch({}, matrix[0]["id"], a.parent))  # legacy run


class TestDeck:
    BASE = DeckSolverOptionsTest.BASE


class VerdictTest(unittest.TestCase):
    def test_artifact(self):
        runs = [run("b", "exact", physical=False, n_re=1), run("t7", "solver", t_rel=3.0e-3), run("rt", "solver", t_rel=3.05e-3),
                run("adj", "adjacent-rate")]
        self.assertEqual(rd.verdict_for_point(runs)[0], "solver/nonphysical artifact")

    def test_design_level(self):
        runs = [run("b", "exact", physical=False, n_re=1), run("t7", "solver", n_re=1)]
        self.assertEqual(rd.verdict_for_point(runs)[0], "physical design-level re-assertion")

    def test_adjacent_rate_reassert_on_physical_is_design(self):
        runs = [run("b", "exact", physical=False, n_re=1), run("t7", "solver"), run("rt", "solver"), run("adj", "adjacent-rate", n_re=1)]
        self.assertEqual(rd.verdict_for_point(runs)[0], "physical design-level re-assertion")

    def test_unresolved_when_not_reproduced(self):
        runs = [run("b", "exact"), run("t7", "solver")]
        self.assertEqual(rd.verdict_for_point(runs)[0], "unresolved")

    def test_unresolved_when_physical_unstable_or_scarce(self):
        self.assertEqual(rd.verdict_for_point([run("b", "exact", physical=False, n_re=1), run("t7", "solver")])[0], "unresolved")
        runs = [run("b", "exact", physical=False, n_re=1), run("t7", "solver", t_rel=3e-3), run("rt", "solver", t_rel=4e-3)]
        self.assertEqual(rd.verdict_for_point(runs)[0], "unresolved")

    def test_unresolved_with_missing_runs(self):
        runs = [run("b", "exact", usable=False), run("t7", "solver", usable=False)]
        self.assertEqual(rd.verdict_for_point(runs)[0], "unresolved")

    def test_unresolved_grid_never_counts_as_physical(self):
        runs = [run("b", "exact", physical=False, n_re=1), run("t7", "solver", resolved=False), run("rt", "solver", resolved=False)]
        self.assertEqual(rd.verdict_for_point(runs)[0], "unresolved")


class FleetNgspiceTest(unittest.TestCase):
    """`load_case()` must read the fleet's ngspice version out of the case's own klt log.

    Until issue #297 this driver was the one fleet runner that did not, and its record
    stated a constant (`ngspice-46 (per fleet log)`) that had gone stale by two releases.
    """

    def _case(self, tmp, log_body):
        """A klt report for one case whose corner carries `log_body` as its log and no
        waveform (so `load_case` returns right after reading the provenance)."""
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        case = rd.build_matrix(man)[0]
        d = Path(tmp) / case["id"]
        d.mkdir(parents=True)
        log = d / "corner.log"
        if log_body is not None:
            log.write_text(log_body)
        (d / "report.json").write_text(json.dumps({
            "status": "ok", "environment": {"remote": {"job_id": "j1", "runner_klt_version": "0.9.0"}},
            "corners": [{"artifacts": {"log": str(log)} if log_body is not None else {}}],
        }))
        return rd.load_case(case, Path(tmp), man, Path(tmp) / "corners", False)

    def test_version_comes_from_the_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = self._case(tmp, "Note: Compatibility modes selected\nngspice-47 done\n")
        self.assertEqual(rec["ngspice"], "ngspice-47")
        self.assertEqual(rec["runner_klt_version"], "0.9.0")

    def test_log_without_a_banner_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = self._case(tmp, "no version banner here\n")
        self.assertIsNone(rec["ngspice"])

    def test_missing_log_is_none_not_a_literal(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = self._case(tmp, None)
        self.assertIsNone(rec["ngspice"])

    def test_record_block_reports_unknown_when_nothing_was_observed(self):
        """A case set with no ngspice banner anywhere must say so, not name a version."""
        _, tools = rd.sim_common.record_pdk_tools(
            _Pdk(), {"open_pdks_commit": "a" * 40}, {"klt_client": "klt 0.9.0"},
            [{"ngspice": None}], [{"runner_klt_version": None}],
            lib_file=None, root=None, host_tools=False, fleet_note=None, xschem_note=None,
        )
        self.assertEqual(tools["fleet_ngspice"], "unknown")
        self.assertEqual(tools["fleet_runner_klt"], "unknown")


class _Pdk:
    variant = "sky130A"
    installed_commit = "a" * 40
    matches_pin = True


if __name__ == "__main__":
    unittest.main()
