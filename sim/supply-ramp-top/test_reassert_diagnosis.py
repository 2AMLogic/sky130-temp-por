#!/usr/bin/env python3
"""Matrix + verdict-rule tests for run_reassert_diagnosis.py (issue #142). Stdlib only, no SPICE.

Run: python3 -I sim/supply-ramp-top/test_reassert_diagnosis.py
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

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
UNGRADED_RECORD = "20261220-133952-d81c4953-reassert-diagnosis"  # 13 cases, 2 never graded (waveform over waveform_max_bytes)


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


def snapshot_deck(rate: float) -> str:
    """A committed snapshot deck in the shape ``frozen_base`` rewrites the rate of."""
    return ("* supply-ramp-top: generated -- do not edit\n"
            f"* ramp rate (V/s): {rate:g}   variant edit: none\n.param rate={rate:g}\n"
            ".control\nset ng_nomodcheck\n.endc\n** sch_path: tb\nBVDD VDD 0 V = min(v(VSETN), {rate:g}*time)\n"
            "* temp_por_top -- generated by design/netlist.py\n"
            "XMN1 PDN IBIAS VSS VSS sky130_fd_pr__nfet_g5v0d10v5 L=25 W=0.5 nf=1\n")


def klt_report(waveform=None, diagnostics=(), echoed=None):
    """A passing klt report for one case: its corner's diagnostics, ``waveform`` when one was retrieved, and
    the worker's echo of the ``options.waveform_vectors`` it applied (``echoed``)."""
    corner = {"diagnostics": list(diagnostics), "artifacts": {"waveform": str(waveform)} if waveform else {}}
    if echoed is not None:
        corner["waveform_vectors"] = list(echoed)
    return {"status": "pass", "environment": {"remote": {"job_id": "klt-sim-000000000000"}}, "corners": [corner]}


def absent_bullets(md):
    """The bullet lines of a rendered record's "Absent coverage" section."""
    body = md.split("## Absent coverage (stated, not hidden)\n", 1)[1].split("\n## ", 1)[0]
    return [line for line in body.splitlines() if line.startswith("- ")]


def pub_ungraded():
    """The cases PR #723's record could not grade (the waveform was over ``waveform_max_bytes``)."""
    pub = json.loads((rd.HERE / "records" / f"{UNGRADED_RECORD}.json").read_text())
    return [c for c in pub["cases"] if not rd.classify(c.get("check")).get("usable")]


def full_waveform(dest: Path) -> Path:
    """The self-test's single-release waveform widened to every grading vector, the added columns copying
    ``v(xdut.ibias)``: what a worker that honoured ``options.waveform_vectors`` returns for a diagnosis deck."""
    doc = json.loads((rd.HERE / "selftest" / "single_release.wave.json").read_text())
    names = [v["name"] for v in doc["variables"]]
    k = names.index("v(xdut.ibias)")
    for name in rd.GRADING_VECTORS:
        if name not in names:
            doc["variables"].append({"name": name})
            for row in doc["points"]:
                row.append(row[k])
    rd.sim_common.write_wave_fixture(dest, doc)
    return dest


TOO_LARGE = {"severity": "warning", "code": "waveform_too_large",
             "message": "waveform.raw is 3542204633 bytes, over options.waveform_max_bytes (1073741824); skipped the waveform.raw.json conversion"}
GRADED = {"verdict": "UNRESOLVED", "physical": {"ok": True}, "resolution_ok": True, "ramp_ok": True,
          "resetn": {"n_reassert": 0, "n_release": 1, "n_runt": 0, "t_release_s": 3.0e-3}}


def loaded(cid, role, point, *, check=GRADED, outcome="UNRESOLVED", diagnostics=None):
    """A case in the shape ``load_case`` returns (``diagnostics`` only when a report came back)."""
    c = {"id": cid, "role": role, "point": point, "rate": 5e3, "variant": "base", "check": check, "outcome": outcome}
    if diagnostics is not None:
        c["diagnostics"] = diagnostics
    return c


class RecordFrozenDeckTest(unittest.TestCase):
    """``record`` assembles each prepared case's frozen deck once (#727).

    The assembly's text is what the prepared deck must equal or record refuses, and the
    same assembly's bytes are what ``spliced_decks_match_frozen_base`` hashes; the two stay
    distinct, so a legacy CRLF deck is neither refused nor reported as a byte match.  The
    prepared request is compared with the manifest's once, before any deck is rebuilt.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.man = rd.sim_common.load_manifest(rd.MANIFEST)
        self.src = rd.source_record(self.man)
        self.exact = next(c for c in rd.build_matrix(self.man) if c["variant"] == "base" and c["role"] == "exact")
        self.adjacent = next(c for c in rd.build_matrix(self.man) if c["variant"] == "base" and c["role"] == "adjacent-rate")
        snap = f"sim/supply-ramp-top/netlist-snapshots/{self.src}/as-drawn_{rd.sim_common.rate_tag(self.exact['rate'])}.spice"
        self.files = {f"sim/supply-ramp-top/records/{self.src}.json": json.dumps({"variant": {"name": "as-drawn"}}).encode(),
                      snap: snapshot_deck(self.exact["rate"]).encode()}
        (self.root / "sim" / "supply-ramp-top" / "records").mkdir(parents=True)
        self.reads = []

    def tearDown(self):
        self.tmp.cleanup()

    def _blob(self, rel, rev="HEAD"):
        self.reads.append(rel)
        return self.files.get(rel)

    def _frozen_base(self, c):
        return rd.frozen_base(self.src, c["rate"], self.man["reassert_diagnosis"]["points"][c["point"]]["rate_v_per_s"])

    def _run(self, base_of, *, run_id="run1", legacy=False, crlf=(), request_of=None, report_of=None):
        """A saved frozen-snapshot run with both cases prepared on disk from ``base_of(case)``;
        ``legacy`` is a run saved before input digests, ``crlf`` the cases written with CRLF
        line endings, ``request_of`` a replacement for a case's prepared request and ``report_of``
        the klt report filed for a case (``None``: the fleet never reported)."""
        run_dir = self.root / "build" / run_id
        cases = [self.exact, self.adjacent]
        saved = {"run_id": run_id, "git": {"sha": "abc1234"}, "klt_client": "klt 0.9.2", "source_record": self.src,
                 "cases": [c["id"] for c in cases], "case_roles": {c["id"]: c["role"] for c in cases},
                 "netlist_snapshot": {"snapshot_record": self.src,
                                      "snapshot_dir": f"sim/supply-ramp-top/netlist-snapshots/{self.src}/"}}
        if not legacy:
            saved["case_inputs"] = {}
        with patch.object(rd.cr, "committed_blob", side_effect=self._blob):
            for c in cases:
                deck = rd.netlist_for(None, self.man, c, base_of(c))
                req = rd.request_for(self.man, c, vectors=rd.export_vectors(deck))  # as case_inputs builds it
                req.get("batch", {}).pop("capacity_wait_s", None)
                if request_of:
                    req = request_of(req)
                if c["id"] in crlf:
                    deck = deck.replace("\n", "\r\n")
                d = run_dir / c["id"]
                d.mkdir(parents=True)
                (d / "netlist.spice").write_bytes(deck.encode())
                (d / "request.json").write_text(json.dumps(req))
                report = report_of(c) if report_of else None
                if report is not None:
                    (d / "report.json").write_text(json.dumps(report))
                if not legacy:
                    saved["case_inputs"][c["id"]] = {
                        "deck_sha256": rd.hashlib.sha256(deck.encode()).hexdigest(),
                        "request_sha256": rd.hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()}
        (run_dir / "run.json").write_text(json.dumps(saved))
        return run_dir

    def _record(self, run_dir, reuse=None):
        """``record`` over ``run_dir`` with every host side effect under the temporary root;
        returns the one record it wrote.  ``self.reads`` holds the committed blobs it read."""
        self.reads = []
        stage = self.root / "stage"
        args = types.SimpleNamespace(run_id=run_dir.name, author="tester", supersedes=reuse, reuse=reuse)
        with patch.multiple(rd, HERE=self.root / "sim" / "supply-ramp-top", BUILD=run_dir.parent), \
             patch.object(rd.cr, "committed_blob", side_effect=self._blob), \
             patch.object(rd.cr, "load_pin", return_value={"open_pdks_commit": "a" * 40}), \
             patch.object(rd.cr, "resolve_pdk", return_value=_Pdk()), \
             patch.object(rd.cr, "git_state", return_value={"sha": "abc1234", "branch": "main", "dirty": False}), \
             patch.object(rd.cr, "default_author", return_value="tester"), \
             patch.object(rd.evidence_store, "preflight_or_exit"), \
             patch.object(rd.evidence_store, "stage_dir_for", side_effect=lambda slug, rid: stage / rid), \
             patch.object(rd.evidence_store, "manifest_path", side_effect=lambda slug, rid: stage / f"{rid}.manifest.json"), \
             patch.object(rd.evidence_store, "store_or_exit", return_value=(None, None)), \
             contextlib.redirect_stdout(io.StringIO()):
            rd.cmd_record(args)
        written = self._records()
        self.assertEqual([p.suffix for p in written], [".json", ".md"])
        return json.loads(written[0].read_text())

    def _records(self):
        return sorted((self.root / "sim" / "supply-ramp-top" / "records").glob("*"))

    def test_each_prepared_case_assembles_its_frozen_deck_once(self):
        run_dir = self._run(self._frozen_base)
        with patch.object(rd, "frozen_base", wraps=rd.frozen_base) as spy:
            rec = self._record(run_dir)
        self.assertEqual(spy.call_count, 2)  # one per prepared case, not one per comparison
        src = f"sim/supply-ramp-top/netlist-snapshots/{self.src}/as-drawn_"
        tag = lambda c: src + rd.sim_common.rate_tag(c["rate"]) + ".spice"
        # exact rate: the record and its deck; adjacent rate: the record, the miss, the exact-rate fallback
        self.assertEqual(self.reads, [f"sim/supply-ramp-top/records/{self.src}.json", tag(self.exact),
                                      f"sim/supply-ramp-top/records/{self.src}.json", tag(self.adjacent), tag(self.exact)])
        ar = rec["archived_netlist"]
        self.assertEqual((ar["decks_prepared"], ar["planned_cases"]), (2, len(rd.build_matrix(self.man))))
        self.assertIs(ar["spliced_decks_match_frozen_base"], True)

    def test_a_prepared_request_that_is_not_the_manifests_refuses_before_any_deck_is_rebuilt(self):
        def other_supply(req):
            req["corners"]["supply_v"]["vset"] = [req["corners"]["supply_v"]["vset"][0] + 0.66]
            return req
        run_dir = self._run(self._frozen_base, request_of=other_supply)
        with patch.object(rd, "frozen_base", wraps=rd.frozen_base) as spy, self.assertRaises(SystemExit) as cm:
            self._record(run_dir)
        self.assertIn("prepared requests disagree with the manifest's corner and settings", str(cm.exception))
        for c in (self.exact, self.adjacent):
            self.assertIn(c["id"], str(cm.exception))
        self.assertEqual((spy.call_count, self.reads, self._records()), (0, [], []))

    def test_a_prepared_deck_that_is_not_the_frozen_snapshot_refuses_recording(self):
        other_dut = lambda c: self._frozen_base(c).replace("L=25 W=0.5", "L=20 W=0.5")
        run_dir = self._run(other_dut)
        with patch.object(rd, "frozen_base", wraps=rd.frozen_base) as spy, self.assertRaises(SystemExit) as cm:
            self._record(run_dir)
        self.assertIn("prepared inputs disagree with the frozen snapshot plus the declared additions", str(cm.exception))
        self.assertIn("the prepared deck differs from the deck assembled now", str(cm.exception))
        for c in (self.exact, self.adjacent):
            self.assertIn(c["id"], str(cm.exception))
        self.assertEqual(spy.call_count, 2)  # every prepared case is checked, none twice
        self.assertEqual(self._records(), [])

    def test_a_legacy_crlf_deck_is_recorded_with_a_false_provenance_flag(self):
        run_dir = self._run(self._frozen_base, legacy=True, crlf=(self.exact["id"],))
        self.assertIn(b"\r\n", (run_dir / self.exact["id"] / "netlist.spice").read_bytes())
        with patch.object(rd, "frozen_base", wraps=rd.frozen_base) as spy:
            rec = self._record(run_dir)
        self.assertEqual(spy.call_count, 2)
        ar = rec["archived_netlist"]
        self.assertEqual(ar["decks_prepared"], 2)
        self.assertIs(ar["spliced_decks_match_frozen_base"], False)  # same text, other bytes
        md = self._records()[1].read_text()
        self.assertIn("- **Spliced decks match the snapshot base**: False (of 2 cases this run declared", md)
        self.assertIn(": 2 deck(s) prepared on disk", md)

    def test_a_live_build_run_rebuilds_nothing_from_the_committed_snapshot(self):
        run_dir = self._run(lambda c: snapshot_deck(c["rate"]))
        saved = json.loads((run_dir / "run.json").read_text())
        del saved["netlist_snapshot"]
        (run_dir / "run.json").write_text(json.dumps(saved))
        with patch.object(rd, "frozen_base", wraps=rd.frozen_base) as spy:
            rec = self._record(run_dir)
        self.assertEqual((spy.call_count, self.reads), (0, []))
        self.assertIsNone(rec["archived_netlist"])
        self.assertTrue(rec["claim"].startswith("LIVE-BUILD EXPERIMENT"))

    def test_prepared_deck_mismatch_compares_text_not_bytes(self):
        deck = rd.netlist_for(None, self.man, self.exact, self._frozen_base(self.exact))
        req = rd.request_for(self.man, self.exact)
        req.get("batch", {}).pop("capacity_wait_s", None)
        why = "the prepared deck differs from the deck assembled now"
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            self.assertIsNone(rd.prepared_deck_mismatch(d, deck))  # nothing prepared
            self.assertIsNone(rd.prepared_deck_mismatch(d, None))  # no deck to compare
            (d / "netlist.spice").write_bytes(deck.replace("\n", "\r\n").encode())
            self.assertIsNone(rd.prepared_deck_mismatch(d, deck))
            (d / "netlist.spice").write_text(deck + "* x\n")
            self.assertEqual(rd.prepared_deck_mismatch(d, deck), why)
            self.assertIsNone(rd.prepared_mismatch(d, None, req))  # the request-only check
            (d / "request.json").write_text(json.dumps(req))
            self.assertEqual(rd.prepared_mismatch(d, deck, req), why)  # the retry path's pair check

    def test_ungraded_cases_are_disclosed_in_the_records_own_absent_coverage(self):
        """The shape of #723: the fleet passed, but the waveform was too large to retrieve, so the case has no grade."""
        run_dir = self._run(self._frozen_base, report_of=lambda c: klt_report(diagnostics=[TOO_LARGE]))
        rec = self._record(run_dir)
        static = self.man["reassert_diagnosis"]["absent_coverage"]
        self.assertEqual([c["check"] for c in rec["cases"]], [None, None])
        self.assertEqual([c["klt_status"] for c in rec["cases"]], ["pass", "pass"])
        self.assertEqual(rec["absent_coverage"][:-1], static)
        entry, = rec["absent_coverage"][len(static):]
        self.assertIn("2 of the 2 case(s) this run declared for it could not be graded", entry)
        for c in (self.exact, self.adjacent):
            self.assertIn(f"`{c['id']}` ({c['role']}) -- ERROR (no waveform retrieved); `waveform_too_large`", entry)
        md = self._records()[1].read_text()
        self.assertEqual(absent_bullets(md), [f"- {a}" for a in rec["absent_coverage"]])

    def test_a_fully_graded_matrix_keeps_the_manifests_absent_coverage(self):
        wave = rd.HERE / "selftest" / "single_release.wave.json"
        run_dir = self._run(self._frozen_base, report_of=lambda c: klt_report(wave))
        rec = self._record(run_dir)
        self.assertTrue(all(c["check"] and "resetn" in c["check"] for c in rec["cases"]))
        self.assertEqual(rec["absent_coverage"], self.man["reassert_diagnosis"]["absent_coverage"])
        self.assertNotIn("could not be graded", self._records()[1].read_text())

    def _predecessor(self, run_dir, pid="pred-record"):
        """A committed predecessor covering the whole planned matrix, served through ``self.files``:
        the cases this run re-graded as it froze them (ungraded, on this run's decks, with its archived
        requests), every other case exactly as PR #723 published it."""
        pub = json.loads((rd.HERE / "records" / f"{UNGRADED_RECORD}.json").read_text())
        meta = json.loads((run_dir / "run.json").read_text())
        cases, inputs = [], {}
        for k, c in enumerate(rd.build_matrix(self.man)):
            if c["id"] in meta["cases"]:
                cases.append({"id": c["id"], "role": c["role"], "point": c["point"], "rate": c["rate"], "variant": c["variant"],
                              "check": None, "outcome": "ERROR (no waveform retrieved)", "job_id": f"klt-sim-old{k}", "state": "done"})
                inputs[c["id"]] = meta["case_inputs"][c["id"]]
                req = json.loads((run_dir / c["id"] / "request.json").read_text())
                req.get("batch", {}).pop("capacity_wait_s", None)
                req["options"].pop("waveform_vectors", None)
                self.files[f"sim/supply-ramp-top/netlist-snapshots/{pid}/{c['id']}.request.json"] = json.dumps(req).encode()
            else:
                cases.append(next(x for x in pub["cases"] if x["id"] == c["id"]))
                inputs[c["id"]] = pub["run_meta"]["case_inputs"][c["id"]]
                req = rd.request_for(self.man, c)  # what #723 archived beside the grade it published
                req["batch"].pop("capacity_wait_s", None)
                rel = f"sim/supply-ramp-top/netlist-snapshots/{pid}/{c['id']}"
                self.files[rel + ".request.json"] = json.dumps(req).encode()
                self.files[rel + ".spice"] = rd.netlist_for(None, self.man, c, self._saved_snapshot(c)).encode()
        pred = {"record_id": pid, "run_id": "pred-run", "git": {"sha": "feedb99", "branch": "feature/x", "dirty": False}, "cites": self.src,
                "archived_netlist": {"snapshot_record": self.src}, "cases": cases,
                "run_meta": {"case_roles": {c["id"]: c["role"] for c in rd.build_matrix(self.man)}, "case_inputs": inputs},
                "links": {"artifact_manifest": "manifests/artifacts/supply-ramp-top-pred.manifest.json"}}
        self.files[f"sim/supply-ramp-top/records/{pid}.json"] = json.dumps(pred).encode()
        return pred

    def _saved_snapshot(self, c):
        """The snapshot deck with the testbench's own .save cards; the committed snapshot serves the same text,
        so ``record`` rebuilds from it what ``_run`` prepared."""
        snap = f"sim/supply-ramp-top/netlist-snapshots/{self.src}/as-drawn_{rd.sim_common.rate_tag(self.exact['rate'])}.spice"
        with_saves = lambda rate: snapshot_deck(rate).replace("** sch_path: tb\n", "** sch_path: tb\n" + BASE_SAVES)
        self.files[snap] = with_saves(self.exact["rate"]).encode()
        return with_saves(c["rate"])

    def test_a_reuse_record_covers_the_planned_matrix_with_the_predecessors_other_cases(self):
        wave = full_waveform(self.root / "full.wave.json")
        run_dir = self._run(self._saved_snapshot, report_of=lambda c: klt_report(wave, echoed=list(rd.GRADING_VECTORS)))
        pred = self._predecessor(run_dir)
        rec = self._record(run_dir, reuse=pred["record_id"])
        planned = [c["id"] for c in rd.build_matrix(self.man)]
        self.assertEqual([c["id"] for c in rec["cases"]], planned)  # 13 unique ids, in matrix order
        self.assertEqual(len(set(planned)), 13)
        by_id = {c["id"]: c for c in rec["cases"]}
        rerun = json.loads((run_dir / "run.json").read_text())["cases"]
        for c in pred["cases"]:
            if c["id"] not in rerun:
                self.assertEqual(by_id[c["id"]], c)  # reused verbatim, job id, worker PDK stamp and trace included
                self.assertNotIn("waveform_vectors", by_id[c["id"]])
            else:
                self.assertIn("resetn", by_id[c["id"]]["check"])  # this run's own grade replaced the ungraded one
                self.assertEqual(by_id[c["id"]]["waveform_vectors"], list(rd.GRADING_VECTORS))
        cf = rec["reuse"]
        self.assertEqual((cf["record"], cf["run_id"], len(cf["cases"]), [r["id"] for r in cf["regraded"]]),
                         ("pred-record", "pred-run", 11, rerun))
        self.assertTrue(all(r["deck_identical_to_predecessor"] for r in cf["regraded"]))
        self.assertEqual([r["original_job_id"] for r in cf["regraded"]], [f"klt-sim-old{planned.index(i)}" for i in rerun])
        for r in cf["regraded"]:
            self.assertEqual(list(r["request_delta"]), [rd.EXPORT_KEY])  # the export subset is the only request difference
            self.assertEqual(len(r["request_delta"][rd.EXPORT_KEY][1]), len(rd.GRADING_VECTORS))
        self.assertEqual((cf["artifact_manifest"], cf["json"], cf["record_md"]),
                         ("manifests/artifacts/supply-ramp-top-pred.manifest.json", "sim/supply-ramp-top/records/pred-record.json",
                          "sim/supply-ramp-top/records/pred-record.md"))
        self.assertEqual(rec["supersedes"], "pred-record")
        self.assertEqual({k: v for k, v in rec["links"].items() if k.startswith("reused_")},
                         {"reused_record": cf["record_md"], "reused_json": cf["json"],
                          "reused_artifact_manifest": cf["artifact_manifest"],
                          "reused_netlist_snapshots": cf["netlist_snapshots"]})
        # the verdict is recomputed over all 13; the PDK block counts every job of both records
        flags = rec["verdicts"][self.exact["point"]]["per_case_flags"]
        self.assertEqual(sorted(flags), sorted(planned))
        self.assertEqual((rec["pdk"]["fleet_pdk_jobs"], rec["pdk"]["fleet_pdk_reporting"]), (13, 11))
        ar = rec["archived_netlist"]
        self.assertEqual((ar["decks_prepared"], ar["planned_cases"], ar["attempts_evidenced"], ar["cases_measured"]), (2, 13, 2, 2))
        # only this run's own bytes are archived and staged under the new record
        self.assertEqual(sorted(p.name for p in (self.root / "sim" / "supply-ramp-top" / "netlist-snapshots").rglob("*") if p.is_file()),
                         sorted(f"{i}{s}" for i in rerun for s in (".spice", ".request.json")))
        md = self._records()[1].read_text()
        self.assertIn("| case | role | point | rate (V/s) | variant | outcome | job id | state | graded by |", md)
        self.assertEqual(md.count("reused from `pred-record` |"), 11)
        self.assertEqual(md.count("| this run |"), 2)
        self.assertIn("- **Grades reused**: 11 of the 13 case(s) are carried from record `pred-record` (9 with a published grade, 2 without a completed checker result;", md)
        self.assertIn("of the 2 case(s) this run re-graded -- the other 11 of the 13 case(s) this record covers are reused from `pred-record`", md)
        self.assertIn("## Grade provenance (this run's re-grades beside the record it reuses)", md)
        self.assertIn("- **Waveform export**: `options.waveform_vectors` limited the waveform of 2 of the 13 case(s)", md)
        self.assertIn("The other 9 case(s)' waveforms carried every vector of the plot.", md)
        self.assertIn("original job `klt-sim-old0` (ERROR (no waveform retrieved))", md)
        self.assertIn("request vs that record's archived one: `options.waveform_vectors`: absent -> 30 vectors", md)
        self.assertIn("- **Reused verbatim** from `pred-record`", md)
        self.assertIn("Of these, 9 carry a completed grade", md)
        self.assertIn("the other 2 have no checker result and carry only the evidence that manifest holds for them", md)
        self.assertIn("reused_artifact_manifest: `manifests/artifacts/supply-ramp-top-pred.manifest.json`", md)
        # the two cases PR #723 could not grade are reused as ungraded and stay disclosed
        lost = [c["id"] for c in rec["cases"] if not rd.classify(c.get("check")).get("usable")]
        self.assertEqual(sorted(lost), sorted(c["id"] for c in pub_ungraded()))
        self.assertIn("2 of the 13 case(s) this run declared for it could not be graded", md)

    def test_a_reuse_record_refuses_a_regraded_deck_that_is_not_the_predecessors(self):
        run_dir = self._run(self._saved_snapshot)
        pred = self._predecessor(run_dir)
        pred["run_meta"]["case_inputs"][self.exact["id"]]["deck_sha256"] = "0" * 64
        self.files[f"sim/supply-ramp-top/records/{pred['record_id']}.json"] = json.dumps(pred).encode()
        with self.assertRaises(SystemExit) as cm:
            self._record(run_dir, reuse=pred["record_id"])
        self.assertIn(f"--reuse: the deck submitted for `{self.exact['id']}` does not hash as the one record pred-record froze", str(cm.exception))
        self.assertEqual(self._records(), [])

    def test_a_reuse_record_refuses_a_reused_case_whose_settings_changed_since_it_was_graded(self):
        """Review of #743: a reused grade must stand for the configuration that earned it."""
        run_dir = self._run(self._saved_snapshot, report_of=lambda c: klt_report(full_waveform(self.root / "full.wave.json"), echoed=list(rd.GRADING_VECTORS)))
        pred = self._predecessor(run_dir)
        reused = next(c for c in rd.build_matrix(self.man) if c["variant"] == "tmax1u")
        self.assertNotIn(reused["id"], json.loads((run_dir / "run.json").read_text())["cases"])
        man = json.loads(json.dumps(self.man))
        man["reassert_diagnosis"]["variants"]["tmax1u"]["tmax_s"] = 2e-6  # the archived run used 1 us
        with patch.object(rd.sim_common, "load_manifest", return_value=man), self.assertRaises(SystemExit) as cm:
            self._record(run_dir, reuse=pred["record_id"])
        msg = str(cm.exception)
        self.assertIn("reused cases' settings differ from the evidence record pred-record archived", msg)
        self.assertIn(reused["id"], msg)
        self.assertIn("analysis.args", msg)
        self.assertEqual(self._records(), [])

    def test_a_reuse_record_refuses_a_reused_case_whose_solver_options_changed(self):
        run_dir = self._run(self._saved_snapshot, report_of=lambda c: klt_report(full_waveform(self.root / "full.wave.json"), echoed=list(rd.GRADING_VECTORS)))
        pred = self._predecessor(run_dir)
        man = json.loads(json.dumps(self.man))
        man["reassert_diagnosis"]["variants"]["trtol7"]["options"] = "method=gear trtol=8"
        with patch.object(rd.sim_common, "load_manifest", return_value=man), self.assertRaises(SystemExit) as cm:
            self._record(run_dir, reuse=pred["record_id"])
        self.assertIn("solver options", str(cm.exception))
        self.assertEqual(self._records(), [])

    def test_a_legacy_unfiltered_run_records_and_resumes_in_its_own_export_mode(self):
        """Review of #743: a run submitted before the subset existed carries no ``waveform_vectors``."""
        case = self.exact
        deck = rd.netlist_for(None, self.man, case, self._saved_snapshot(case))
        self.assertTrue(rd.export_vectors(deck))  # today's build would ask for the subset
        legacy = rd.request_for(self.man, case)
        legacy["batch"].pop("capacity_wait_s", None)
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "netlist.spice").write_text(deck)
            (d / "request.json").write_text(json.dumps(legacy))
            req = rd.prepared_request_for(self.man, case, d)
            self.assertEqual(req, legacy)
            self.assertIsNone(rd.prepared_mismatch(d, None, req))
            # another frozen setting still counts
            drifted = json.loads(json.dumps(legacy))
            drifted["analysis"]["args"] += " 1"
            (d / "request.json").write_text(json.dumps(drifted))
            self.assertIn("differs", rd.prepared_mismatch(d, None, rd.prepared_request_for(self.man, case, d)))
            # retry: the frozen digest names the unfiltered request
            digest = hashlib.sha256(json.dumps(legacy, sort_keys=True).encode()).hexdigest()
            saved = {"case_inputs": {case["id"]: {"deck_sha256": hashlib.sha256(deck.encode()).hexdigest(), "request_sha256": digest}}}
            d2, req2 = rd.case_inputs(self.man, case, None, self._saved_snapshot(case), saved, d)
            self.assertEqual(req2, legacy)
            self.assertIsNone(rd.saved_inputs_mismatch(saved, case["id"], d2, req2))
            # a run that froze the subset keeps it
            _, now = rd.case_inputs(self.man, case, None, self._saved_snapshot(case))
            saved["case_inputs"][case["id"]]["request_sha256"] = hashlib.sha256(json.dumps(now, sort_keys=True).encode()).hexdigest()
            self.assertEqual(rd.case_inputs(self.man, case, None, self._saved_snapshot(case), saved, d)[1], now)
            # a changed setting is not excused by the fallback
            saved["case_inputs"][case["id"]]["request_sha256"] = "0" * 64
            _, bad = rd.case_inputs(self.man, case, None, self._saved_snapshot(case), saved, d)
            self.assertIsNotNone(rd.saved_inputs_mismatch(saved, case["id"], deck, bad))

    def test_a_plain_record_keeps_its_table_and_has_no_reuse_block(self):
        run_dir = self._run(self._saved_snapshot, report_of=lambda c: klt_report(full_waveform(self.root / "full.wave.json"), echoed=list(rd.GRADING_VECTORS)))
        rec = self._record(run_dir)
        self.assertNotIn("reuse", rec)
        self.assertFalse([k for k in rec["links"] if k.startswith("reused_")])
        self.assertTrue(all("resetn" in c["check"] for c in rec["cases"]))
        md = self._records()[1].read_text()
        self.assertIn("| case | role | point | rate (V/s) | variant | outcome | job id | state |", md)
        self.assertNotIn("graded by", md)
        self.assertNotIn("Grades reused", md)
        self.assertNotIn("Grade provenance", md)
        self.assertIn("of 2 cases this run declared -- the manifest plans 13", md)
        self.assertIn("- **Waveform export**: `options.waveform_vectors` limited the waveform of 2 of the 2 case(s) "
                      "(`B_fs_27c_2p97v_5kVs__base__r5000`, `B_fs_27c_2p97v_5kVs__base__r2500`) to its deck's own `.save` set "
                      "(30 vectors, echoed by the worker), which is every vector the grading reads (30:", md)
        self.assertNotIn("carried every vector of the plot", md)  # every case of this record was exported as a subset


TB_HEAD = "* tb\n** sch_path: tb\nBVDD VDD 0 V = min(v(VSETN), rate*time)\n"


def without_wait(req: dict) -> dict:
    """The request a digest is frozen over: ``batch.capacity_wait_s`` is the client's stand-off, not an input."""
    return {**req, "batch": {k: v for k, v in req["batch"].items() if k != "capacity_wait_s"}}


class RunSubmitsCheckedInputsTest(unittest.TestCase):
    """``run`` assembles each selected case's deck and request once (#736).

    The inputs the digests are frozen from, or verified against on a retry, are the ones the
    submit workers hand to klt.  A live build rereads the DUT export on every assembly, so a
    second one inside a worker could send a deck nobody had checked.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.man = rd.sim_common.load_manifest(rd.MANIFEST)
        self.src = rd.source_record(self.man)
        self.cases = rd.build_matrix(self.man)
        snap = f"sim/supply-ramp-top/netlist-snapshots/{self.src}/"
        self.files = {f"sim/supply-ramp-top/records/{self.src}.json": json.dumps({"variant": {"name": "as-drawn"}}).encode(),
                      **{f"{snap}as-drawn_{rd.sim_common.rate_tag(r)}.spice": snapshot_deck(r).encode() for r in {c["rate"] for c in self.cases}}}
        self.staged = {}

    def _blob(self, rel, rev="HEAD"):
        return self.files.get(rel)

    def _fake_submit(self, d, netlist, req, msg, name, *a, **k):
        """What submit_prepared writes ahead of the klt run; klt itself is never invoked."""
        d.mkdir(parents=True, exist_ok=True)
        (d / "netlist.spice").write_text(netlist)
        (d / "request.json").write_text(json.dumps(req, indent=2) + "\n")
        self.staged[name] = (netlist, req)
        return {"exit": 0, "status": "pass"}

    def _run(self, *, run_id="run1", live=False, retry=False, wait=600.0, only=None):
        """One ``run`` with the fleet replaced by a recorder and every side effect under the temporary root;
        the assembly spies and the run directory are left on ``self`` whether or not ``cmd_run`` returns."""
        args = types.SimpleNamespace(run_id=run_id, jobs=2, allow_dirty=False, wait_for_capacity=wait, only=only,
                                     netlist_snapshot=None, live_build=live, retry_failed=retry)
        self.staged = {}
        self.run_dir = self.root / "build" / run_id
        with patch.multiple(rd, BUILD=self.run_dir.parent), \
             patch.object(rd.cr, "committed_blob", side_effect=self._blob), \
             patch.object(rd.cr, "load_pin", return_value={"open_pdks_commit": "a" * 40}), \
             patch.object(rd.cr, "resolve_pdk", return_value=_Pdk()), \
             patch.object(rd.cr, "git_state", return_value={"sha": "abc1234", "branch": "main", "dirty": False}), \
             patch.object(rd.camp, "tb_netlist_head", return_value=TB_HEAD), \
             patch.object(rd.evidence_store, "preflight_or_exit"), \
             patch.object(rd.sim_common, "refuse_unsubmittable"), \
             patch.object(rd.sim_common, "klt_version", return_value="klt 0.9.2"), \
             patch.object(rd.sim_common, "submit_prepared", side_effect=self._fake_submit), \
             patch.object(rd, "netlist_for", wraps=rd.netlist_for) as decks, \
             patch.object(rd, "request_for", wraps=rd.request_for) as reqs, \
             contextlib.redirect_stdout(io.StringIO()):
            self.decks, self.reqs = decks, reqs
            self.rc = rd.cmd_run(args)
        return self.rc

    def _assert_submitted_the_checked_inputs(self, wait):
        """Every declared case reached the transport with exactly the deck and request its digest was frozen over,
        the request the runner has always sent plus the deck's own waveform export subset (the wait included, key
        order too), and the recorded digest of the deck as written."""
        meta = json.loads((self.run_dir / "run.json").read_text())
        by_id = {c["id"]: c for c in self.cases}
        self.assertEqual(sorted(self.staged), sorted(meta["cases"]))
        for key in ("submit_results", "retry_results"):
            for res in meta.get(key) or []:
                self.assertEqual(res["deck_sha256"], meta["case_inputs"][res["case"]]["deck_sha256"])
        for cid, (deck, req) in self.staged.items():
            frozen = meta["case_inputs"][cid]
            self.assertEqual(rd.hashlib.sha256(deck.encode()).hexdigest(), frozen["deck_sha256"], cid)
            self.assertEqual(rd.hashlib.sha256(json.dumps(without_wait(req), sort_keys=True).encode()).hexdigest(), frozen["request_sha256"], cid)
            sent = rd.request_for(self.man, by_id[cid], capacity_wait_s=wait, vectors=rd.export_vectors(deck))
            self.assertEqual(req, sent, cid)
            self.assertEqual((self.run_dir / cid / "request.json").read_text(), json.dumps(sent, indent=2) + "\n", cid)

    def test_a_new_run_assembles_each_selected_case_once_in_both_source_modes(self):
        for live in (False, True):
            with self.subTest(mode="live-build" if live else "frozen-snapshot"):
                self.assertEqual(self._run(run_id=f"new{int(live)}", live=live), 0)
                self.assertEqual((self.decks.call_count, self.reqs.call_count), (len(self.cases), len(self.cases)))
                self._assert_submitted_the_checked_inputs(600.0)
                self.assertEqual(len(json.loads((self.run_dir / "run.json").read_text())["submit_results"]), len(self.cases))

    def test_a_live_build_submits_the_checked_decks_even_if_the_export_changes_before_the_workers(self):
        """The gap #736 closes: an export that changed between the checks and the workers sent a deck nobody had verified."""
        real_fan_out, real_load = rd.sim_common.fan_out, rd.sim_common.load_dut_netlist
        export = [real_load(rd.camp.DUT_NETLIST)]

        def fan_out(fn, units, jobs, **kw):  # the export changes once the checks are over and the workers start
            export[0] += "* the export changed after the checks\n"
            return real_fan_out(fn, units, jobs, **kw)

        with patch.object(rd.sim_common, "load_dut_netlist", side_effect=lambda path: export[0]), \
             patch.object(rd.sim_common, "fan_out", side_effect=fan_out):
            self.assertEqual(self._run(run_id="live", live=True), 0)
        self.assertEqual((self.decks.call_count, self.reqs.call_count), (len(self.cases), len(self.cases)))
        self._assert_submitted_the_checked_inputs(600.0)

    def test_a_retry_assembles_each_case_once_and_resubmits_the_verified_inputs(self):
        for live in (False, True):
            with self.subTest(mode="live-build" if live else "frozen-snapshot"):
                self._run(run_id=f"first{int(live)}", live=live)
                self.assertEqual(self._run(run_id=f"first{int(live)}", live=live, retry=True), 0)  # no report came back: every case is retried
                self.assertEqual((self.decks.call_count, self.reqs.call_count), (len(self.cases), len(self.cases)))
                self._assert_submitted_the_checked_inputs(600.0)
                meta = json.loads((self.run_dir / "run.json").read_text())
                self.assertEqual([r["cases"] for r in meta["retries"]], [meta["cases"]])

    def test_the_capacity_wait_rides_on_the_outgoing_request_and_never_into_a_digest(self):
        two = [c["id"] for c in self.cases[:2]]
        for wait in (1800.0, 0):
            with self.subTest(wait=wait):
                self.assertEqual(self._run(run_id=f"wait{wait:g}", only=two, wait=wait), 0)
                self.assertEqual((self.decks.call_count, self.reqs.call_count), (2, 2))
                self._assert_submitted_the_checked_inputs(wait)
                self.assertEqual([req["batch"].get("capacity_wait_s") for _, req in self.staged.values()], [wait or None] * 2)

    def test_the_waveform_subset_rides_the_outgoing_request_and_its_digest(self):
        """A snapshot deck with the testbench's own .save cards sends its saved set as `options.waveform_vectors`."""
        rate = self.cases[0]["rate"]
        key = f"sim/supply-ramp-top/netlist-snapshots/{self.src}/as-drawn_{rd.sim_common.rate_tag(rate)}.spice"
        self.files[key] = snapshot_deck(rate).replace("** sch_path: tb\n", "** sch_path: tb\n" + BASE_SAVES).encode()
        self.assertEqual(self._run(run_id="subset", only=[c["id"] for c in self.cases if c["rate"] == rate]), 0)
        self._assert_submitted_the_checked_inputs(600.0)
        meta = json.loads((self.run_dir / "run.json").read_text())
        for cid, (deck, req) in self.staged.items():
            self.assertEqual(req["options"]["waveform_vectors"], rd.saved_vectors(deck), cid)
            self.assertEqual(rd.uncovered_vectors(req["options"]["waveform_vectors"]), [], cid)
            self.assertEqual(list(req["options"])[-1], "waveform_vectors", cid)
            frozen = meta["case_inputs"][cid]
            self.assertEqual(rd.hashlib.sha256(json.dumps(without_wait(req), sort_keys=True).encode()).hexdigest(), frozen["request_sha256"], cid)
        # a retry rebuilds the same request off the same deck, so the frozen digest still matches
        self.assertEqual(self._run(run_id="subset", only=[c["id"] for c in self.cases if c["rate"] == rate], retry=True), 0)
        self._assert_submitted_the_checked_inputs(600.0)

    def test_a_failed_retry_verification_refuses_before_any_case_is_submitted(self):
        self._run()
        saved = json.loads((self.run_dir / "run.json").read_text())
        saved["case_inputs"][self.cases[1]["id"]]["deck_sha256"] = "0" * 64  # the frozen digest no longer describes the deck
        (self.run_dir / "run.json").write_text(json.dumps(saved))
        with self.assertRaises(SystemExit) as cm:
            self._run(retry=True)
        self.assertIn("refusing to resubmit on inputs that differ from the first attempt's", str(cm.exception))
        self.assertIn("differs from the deck frozen at submission", str(cm.exception))
        self.assertEqual((self.decks.call_count, self.staged), (len(self.cases), {}))  # verified, then refused: not even the case that verified was sent

    def test_a_legacy_run_retries_on_a_matching_prepared_pair_and_still_refuses_a_changed_one(self):
        self._run()
        saved = json.loads((self.run_dir / "run.json").read_text())
        del saved["case_inputs"]  # saved before input freezing: nothing to hash against
        (self.run_dir / "run.json").write_text(json.dumps(saved))
        self.assertEqual(self._run(retry=True), 0)
        self.assertEqual((self.decks.call_count, len(self.staged)), (len(self.cases), len(self.cases)))
        d = self.run_dir / self.cases[0]["id"]
        req = json.loads((d / "request.json").read_text())
        req["corners"]["supply_v"]["vset"] = [req["corners"]["supply_v"]["vset"][0] + 0.66]
        (d / "request.json").write_text(json.dumps(req))  # the prepared pair is still held to today's assembly
        with self.assertRaises(SystemExit) as cm:
            self._run(retry=True)
        self.assertIn("the prepared request differs from the request built now", str(cm.exception))
        self.assertEqual(self.staged, {})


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


class UngradedCoverageTest(unittest.TestCase):
    """A record names, in its own "Absent coverage", the cases its verdicts could not see (#739).

    ``verdict_for_point`` grades a point over its usable runs only, so a case whose waveform was
    never graded drops out of "no physical+resolved run in the matrix re-asserts" without a trace
    in the verdict text.
    """

    def test_a_point_with_ungraded_cases_gets_one_entry_naming_ids_roles_and_diagnostic(self):
        cases = [loaded("A__base__r5000", "exact", "A"),
                 loaded("A__rt__r5000", "solver", "A", check=None, outcome="ERROR (no waveform retrieved)", diagnostics=[TOO_LARGE]),
                 loaded("A__t7__r10000", "adjacent-rate", "A", check=None, outcome="ERROR (no waveform retrieved)", diagnostics=[TOO_LARGE]),
                 loaded("B__base__r5000", "exact", "B")]
        entry, = rd.ungraded_coverage(cases)
        self.assertIn("Point `A`", entry)
        self.assertIn("2 of the 3 case(s)", entry)
        self.assertIn("does not rest on them", entry)
        self.assertIn("`A__rt__r5000` (solver) -- ERROR (no waveform retrieved); `waveform_too_large`: waveform.raw is 3542204633 bytes", entry)
        self.assertIn("`A__t7__r10000` (adjacent-rate) -- ERROR (no waveform retrieved); `waveform_too_large`", entry)
        self.assertNotIn("A__base__r5000", entry)  # a graded case is not named as missing
        self.assertNotIn("B__", entry)             # nor a point whose every case was graded

    def test_each_point_gets_its_own_entry_in_matrix_order(self):
        cases = [loaded("B__x", "solver", "B", check=None, outcome="NOT SUBMITTED / no report"),
                 loaded("A__y", "exact", "A"),
                 loaded("A__z", "solver", "A", check=None, outcome="NOT SUBMITTED / no report"),
                 loaded("C__w", "exact", "C")]
        first, second = rd.ungraded_coverage(cases)
        self.assertEqual([e.partition(":")[0] for e in (first, second)], ["Point `B`", "Point `A`"])
        self.assertIn("1 of the 1 case(s)", first)
        self.assertIn("1 of the 2 case(s)", second)
        self.assertIn("`B__x` (solver) -- NOT SUBMITTED / no report", first)
        self.assertIn("`A__z` (solver) -- NOT SUBMITTED / no report", second)
        self.assertNotIn("A__y", second)
        self.assertNotIn("C__", first + second)

    def test_the_reason_is_the_graders_then_the_fleets_then_the_recorded_outcome(self):
        rejected = {"verdict": "ERROR", "fail_codes": [], "detail": "time axis not strictly increasing"}
        cases = [loaded("g", "solver", "A", check=rejected, outcome="ERROR", diagnostics=[TOO_LARGE]),
                 loaded("k", "exact", "A", check=None, outcome="ERROR (no waveform retrieved)", diagnostics=[TOO_LARGE]),
                 loaded("n", "adjacent-rate", "A", check=None, outcome=None, diagnostics=[]),
                 loaded("m", "exact", "A", check=None, outcome='NO JSON (klt failed before a report existed):\n{\n  "error": "x"\n}\n')]
        entry, = rd.ungraded_coverage(cases)
        self.assertIn("`g` (solver) -- ungradable waveform: time axis not strictly increasing; `waveform_too_large`: waveform.raw is", entry)
        self.assertIn("`k` (exact) -- ERROR (no waveform retrieved); `waveform_too_large`: waveform.raw is 3542204633 bytes", entry)
        self.assertIn("`n` (adjacent-rate) -- no grade and no diagnostic recorded", entry)
        self.assertNotIn("\n", entry)  # one Markdown bullet, whatever klt's stderr held
        self.assertIn('`m` (exact) -- NO JSON (klt failed before a report existed): { "error": "x" }', entry)

    def test_an_informational_diagnostic_does_not_replace_the_outcome(self):
        info = {"severity": "info", "code": "dc_homotopy_recovery", "message": "DC operating point recovered via dynamic gmin stepping"}
        case = loaded("k", "exact", "A", check=None, outcome="ERROR (no waveform retrieved)", diagnostics=[info])
        entry, = rd.ungraded_coverage([case])
        self.assertIn("`k` (exact) -- ERROR (no waveform retrieved); `dc_homotopy_recovery`: DC operating point recovered", entry)

    def test_a_graded_failure_is_not_absent_coverage_and_an_all_graded_matrix_adds_no_entry(self):
        fails = {**GRADED, "verdict": "FAIL", "resetn": {**GRADED["resetn"], "n_reassert": 1}}
        cases = [loaded("A__base__r5000", "exact", "A", check=fails, outcome="FAIL"),
                 loaded("A__t7__r5000", "solver", "A"),
                 loaded("B__base__r5000", "exact", "B")]
        self.assertEqual(rd.ungraded_coverage(cases), [])


class AbsentCoverageRenderTest(unittest.TestCase):
    """The Markdown lists the ``absent_coverage`` a record stored and synthesises nothing.

    Records are append-only, so the disclosure starts with the next record: a committed record
    whose matrix holds ungraded cases renders the four manifest entries it stored, as committed.
    """

    def test_a_committed_record_with_ungraded_cases_renders_what_it_stored(self):
        rec = json.loads((rd.HERE / "records" / f"{UNGRADED_RECORD}.json").read_text())
        lost = [c["id"] for c in rec["cases"] if not rd.classify(c.get("check")).get("usable")]
        self.assertEqual(len(lost), 2)
        committed = (rd.HERE / "records" / f"{UNGRADED_RECORD}.md").read_text()
        md = rd.render_md(rec)
        self.assertEqual(absent_bullets(md), [f"- {a}" for a in rec["absent_coverage"]])
        self.assertEqual(absent_bullets(md), absent_bullets(committed))
        self.assertNotIn(lost[0], md.split("## Absent coverage (stated, not hidden)")[1])


GRADED_RECORD = "20261221-040809-d760cce7-reassert-diagnosis"  # supersedes UNGRADED_RECORD: 2 cases re-graded, 11 reused
ARCHIVED_REQUESTS = ((UNGRADED_RECORD, 0), (GRADED_RECORD, len(rd.GRADING_VECTORS)))  # record -> vectors its archived requests name


class PublishedRecordTest(unittest.TestCase):
    """The record that closes #724's gap, as committed: 13 unique ids, 13 grades, the 11 published ones reused verbatim.

    Pins the facts the issue asks a reader to check, so a later edit of the committed record
    or a renderer change that drops the provenance fails here rather than going unnoticed.
    """

    def test_thirteen_unique_ids_thirteen_grades_and_the_two_regrades(self):
        rec = json.loads((rd.HERE / "records" / f"{GRADED_RECORD}.json").read_text())
        pred = json.loads((rd.HERE / "records" / f"{UNGRADED_RECORD}.json").read_text())
        ids = [c["id"] for c in rec["cases"]]
        self.assertEqual((len(ids), len(set(ids))), (13, 13))
        self.assertEqual(ids, [c["id"] for c in rd.build_matrix(rd.sim_common.load_manifest(rd.MANIFEST))])
        self.assertTrue(all(c.get("check") and "resetn" in c["check"] for c in rec["cases"]))  # a non-null checker result each
        self.assertTrue(all(rd.classify(c["check"])["usable"] for c in rec["cases"]))
        self.assertEqual((rec["supersedes"], rec["cites"], pred["cites"]), (UNGRADED_RECORD, pred["cites"], rec["cites"]))
        reuse = rec["reuse"]
        self.assertEqual(reuse["record"], UNGRADED_RECORD)
        by_id = {c["id"]: c for c in rec["cases"]}
        for i in reuse["cases"]:  # the 11 existing grades, exactly as published, with their provenance
            self.assertEqual(by_id[i], next(c for c in pred["cases"] if c["id"] == i))
        new = [r["id"] for r in reuse["regraded"]]
        self.assertEqual(sorted(new), sorted(c["id"] for c in pred["cases"] if c["check"] is None))  # exactly the gap
        for i in new:
            c, was = by_id[i], next(x for x in pred["cases"] if x["id"] == i)
            self.assertEqual((was["check"], was["klt_status"]), (None, "pass"))  # a worker `pass` alone left it open
            self.assertIn("resetn", c["check"])
            self.assertEqual((c["role"], c["rate"], c["variant"]), (was["role"], was["rate"], was["variant"]))
            self.assertNotEqual(c["job_id"], was["job_id"])  # a replacement job, linked to the original in `reuse`
            self.assertEqual(next(r for r in reuse["regraded"] if r["id"] == i)["original_job_id"], was["job_id"])
            self.assertEqual(c["runner_pdk"]["stamp_text"], "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7")
            self.assertEqual(len(c["waveform_vectors"]), len(rd.GRADING_VECTORS))
        self.assertEqual((rec["pdk"]["fleet_pdk_jobs"], rec["pdk"]["fleet_pdk_reporting"], rec["pdk"]["fleet_matches_pin"]), (13, 13, "match"))
        self.assertEqual(rec["absent_coverage"], rd.sim_common.load_manifest(rd.MANIFEST)["reassert_diagnosis"]["absent_coverage"])
        v = rec["verdicts"]["B_fs_27c_2p97v_5kVs"]
        self.assertEqual(v["verdict"], "solver/nonphysical artifact")
        self.assertEqual(len(v["per_case_flags"]), 13)
        for i in new:  # neither re-graded case re-asserts: the verdict rests on them
            f = v["per_case_flags"][i]
            self.assertEqual((f["n_release"], f["n_reassert"]), (1, 0))
        for k in ("reused_record", "reused_json", "reused_artifact_manifest", "reused_netlist_snapshots", "artifact_manifest", "record", "json"):
            self.assertTrue((rd.HERE.parent.parent / rec["links"][k]).exists() or rec["links"][k].endswith("/"), k)
        md = (rd.HERE / "records" / f"{GRADED_RECORD}.md").read_text()
        for text in ("| graded by |", "- **Grades reused**: 11 of the 13 case(s)", "## Grade provenance", "- **Waveform export**"):
            self.assertIn(text, md)
        self.assertNotIn("could not be graded", md)


class RequestDigestTest(unittest.TestCase):
    """One encoding for every frozen ``request_sha256`` (#747).

    Submission, retry, record and legacy export selection all hash a request through
    ``request_digest``, so the requests the committed runs archived must hash, through it, to the
    digests those runs froze -- in both export modes, and only once the capacity wait is left out.
    """

    def test_archived_requests_hash_to_their_frozen_digests_once_the_wait_is_left_out(self):
        for record_id, n_vecs in ARCHIVED_REQUESTS:
            frozen = json.loads((rd.HERE / "records" / f"{record_id}.json").read_text())["run_meta"]["case_inputs"]
            archived = sorted((rd.HERE / "netlist-snapshots" / record_id).glob("*.request.json"))
            self.assertEqual([p.name[:-len(".request.json")] for p in archived], sorted(frozen))
            for p in archived:
                case_id = p.name[:-len(".request.json")]
                with self.subTest(record=record_id, case=case_id):
                    req = json.loads(p.read_text())
                    self.assertEqual(len(req["options"].get("waveform_vectors") or []), n_vecs)
                    self.assertIn("capacity_wait_s", req["batch"])  # archived as sent, wait included
                    self.assertNotEqual(rd.request_digest(req), frozen[case_id]["request_sha256"])
                    req["batch"].pop("capacity_wait_s")
                    self.assertEqual(rd.request_digest(req), frozen[case_id]["request_sha256"])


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


class WaveformExportTest(unittest.TestCase):
    """The request asks the worker for exactly the deck's own saved set (#724).

    klt's default `save all` superseded the deck's `.save` cards, so PR #723's two chattering
    cases exported every node of the flattened design and blew past `options.waveform_max_bytes`
    with no grade.  `options.waveform_vectors` shrinks the artifact without touching the run,
    but only a subset carrying every vector the grading reads may replace the full one:
    `ramp_checker.analyze` skips a PHYS_NODE the waveform lacks instead of failing.
    """

    def test_every_frozen_deck_exports_every_vector_the_grading_reads(self):
        """The AC's coverage check, over the committed decks the rerun actually submits."""
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        src = rd.source_record(man)
        for case in rd.build_matrix(man):
            base = rd.frozen_base(src, case["rate"], man["reassert_diagnosis"]["points"][case["point"]]["rate_v_per_s"])
            exported = rd.export_vectors(rd.netlist_for(None, man, case, base))
            self.assertIsInstance(exported, list, case["id"])
            self.assertEqual(rd.uncovered_vectors(exported), [], case["id"])
            self.assertEqual(set(exported), set(rd.GRADING_VECTORS), case["id"])  # and nothing the grading does not read

    def test_the_grading_vectors_are_what_the_checker_and_the_event_ordering_read(self):
        self.assertTrue({n for n in rd.rc.CORE if n != "time"} <= set(rd.GRADING_VECTORS))
        self.assertTrue(set(rd.rc.PHYS_NODES) <= set(rd.GRADING_VECTORS))
        self.assertTrue(set(rd.TIMELINE_NODES) <= set(rd.GRADING_VECTORS))
        self.assertTrue(set(rd.EXTRA_SAVES) <= set(rd.GRADING_VECTORS))
        self.assertTrue({n for n in rd.TRACE_COLS if n != "time"} <= set(rd.GRADING_VECTORS))
        self.assertIn("v(xdut.ibias)", rd.GRADING_VECTORS)  # timeline's IBIAS samples
        self.assertEqual(len(rd.GRADING_VECTORS), len(set(rd.GRADING_VECTORS)))
        self.assertEqual(rd.uncovered_vectors(["v(vdd)"]), [n for n in rd.GRADING_VECTORS if n != "v(vdd)"])

    def test_saved_vectors_reads_the_decks_own_cards(self):
        deck = ("* tb\n" + BASE_SAVES + ".save all\n.SAVE V(XDUT.POR_RAW)\n.save v(a)\n+ v(b) v(a)\n"
                ".subckt x\n.save v(inside)\n.ends\n.control\nsave v(not_a_card)\n.endc\n* .save v(commented)\n")
        self.assertEqual(rd.saved_vectors(deck),
                         ["v(vdd)", "v(resetn)", "i(bvdd)", "v(ptat)", "v(ctat)", "v(xdut.ibias)", "v(xdut.vref)", "v(xdut.bias_ok)",
                          "v(xdut.por_raw)", "v(xdut.xbias.na)", "v(xdut.xbias.nb)", "v(xdut.xbias.pg)", "v(xdut.xbias.pb)",
                          "v(xdut.xbias.nbg)", "v(xdut.xtemp.na)", "v(xdut.xtemp.nb)", "v(a)", "v(b)"])
        self.assertEqual(rd.saved_vectors("* tb\n.save all\n.end\n"), [])
        self.assertEqual(rd.saved_vectors(TestDeck.BASE), [])

    def test_a_deck_saving_less_than_the_grading_reads_exports_every_vector(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        case = next(c for c in rd.build_matrix(man) if c["variant"] == "trtol7")
        full = lambda saves: rd.netlist_for(None, man, case, base_deck(saves))
        self.assertEqual(set(rd.export_vectors(full(BASE_SAVES))), set(rd.GRADING_VECTORS))
        self.assertIsNone(rd.export_vectors(full(BASE_SAVES.replace(" v(xdut.xbias.nbg)", ""))))  # one PHYS_NODE short
        self.assertIsNone(rd.export_vectors(full("")))  # only the diagnostic saves
        self.assertIsNone(rd.export_vectors(full(".save all\n")))

    def test_the_subset_is_the_last_options_key_and_changes_nothing_else(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        case = rd.build_matrix(man)[0]
        plain = rd.request_for(man, case)
        self.assertNotIn("waveform_vectors", plain["options"])
        self.assertEqual(list(plain["options"]), ["timeout_s", "keep_artifacts", "waveforms"])  # the request every earlier run sent
        sub = rd.request_for(man, case, vectors=["v(vdd)", "i(bvdd)"])
        self.assertEqual(list(sub["options"]), ["timeout_s", "keep_artifacts", "waveforms", "waveform_vectors"])
        self.assertEqual({k: v for k, v in sub.items() if k != "options"}, {k: v for k, v in plain.items() if k != "options"})

    def test_case_inputs_reads_the_subset_off_the_assembled_deck(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        case = next(c for c in rd.build_matrix(man) if c["variant"] == "trtol7")
        deck, req = rd.case_inputs(man, case, None, base_deck(BASE_SAVES))
        self.assertEqual(req["options"]["waveform_vectors"], rd.saved_vectors(deck))
        self.assertIn(".options method=gear trtol=7", deck)
        self.assertNotIn("capacity_wait_s", req["batch"])
        self.assertNotIn("waveform_vectors", rd.case_inputs(man, case, None, TestDeck.BASE)[1]["options"])

    def test_prepared_request_for_rebuilds_the_request_over_the_prepared_deck(self):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        case = rd.build_matrix(man)[0]
        deck, req = rd.case_inputs(man, case, None, base_deck(BASE_SAVES))
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "netlist.spice").write_text(deck)
            self.assertEqual(rd.prepared_request_for(man, case, d), req)
            (d / "request.json").write_text(json.dumps(req))
            self.assertIsNone(rd.prepared_mismatch(d, deck, rd.prepared_request_for(man, case, d)))
            self.assertEqual(rd.prepared_mismatch(d, deck, rd.request_for(man, case)), "the prepared request differs from the request built now")


def base_deck(base_saves: str) -> str:
    """A frozen-base deck in the shape ``frozen_base`` returns: the testbench's own cards, then the DUT splice marker."""
    return "* tb\n.options method=gear trtol=50\n" + base_saves + "\n* temp_por_top -- generated by design/netlist.py\n.end\n"


BASE_SAVES = (
    ".save v(vdd) v(resetn) i(bvdd) v(ptat) v(ctat)\n"
    ".save v(xdut.ibias) v(xdut.vref) v(xdut.bias_ok) v(xdut.por_raw)\n"
    ".save v(xdut.xbias.na) v(xdut.xbias.nb) v(xdut.xbias.pg) v(xdut.xbias.pb) v(xdut.xbias.nbg)\n"
    ".save v(xdut.xtemp.na) v(xdut.xtemp.nb)\n"
)  # the testbench's own .save cards, as the committed snapshot decks carry them


class LoadCaseWaveformExportTest(unittest.TestCase):
    """``load_case`` records the worker's export echo and grades only a waveform that carries what was asked."""

    def _case(self, tmp, asked, echo):
        man = rd.sim_common.load_manifest(rd.MANIFEST)
        case = rd.build_matrix(man)[0]
        d = Path(tmp) / case["id"]
        d.mkdir(parents=True)
        (d / "request.json").write_text(json.dumps({"options": {"waveform_vectors": asked}}))
        wave = rd.HERE / "selftest" / "single_release.wave.json"
        (d / "report.json").write_text(json.dumps({
            "status": "pass", "environment": {"remote": {"job_id": "j1", "runner_klt_version": "0.10.0"}},
            "corners": [{"waveform_vectors": echo, "artifacts": {"waveform": str(wave)}}]}))
        return rd.load_case(case, Path(tmp), man, Path(tmp) / "corners", False)

    def test_a_waveform_lacking_a_requested_vector_is_not_graded(self):
        have = [n for n in rd.sim_common.load_wave(rd.HERE / "selftest" / "single_release.wave.json") if n != "time"]
        asked = have + ["v(xdut.vref)"]  # a PHYS_NODE `analyze` would otherwise skip silently
        with tempfile.TemporaryDirectory() as tmp:
            rec = self._case(tmp, asked, asked)
        self.assertEqual(rec["check"], {"verdict": "ERROR", "fail_codes": [], "detail": "waveform lacks ['v(xdut.vref)']"})
        self.assertEqual(rec["outcome"], "ERROR (waveform lacks requested vectors)")
        self.assertEqual(rec["waveform_vectors"], asked)
        self.assertFalse(rd.classify(rec["check"])["usable"])

    def test_a_complete_waveform_is_graded_with_its_echo_and_an_unfiltered_one_as_before(self):
        wave = rd.HERE / "selftest" / "single_release.wave.json"
        have = [n for n in rd.sim_common.load_wave(wave) if n != "time"]
        with tempfile.TemporaryDirectory() as tmp:
            rec = self._case(tmp, have, have)
            self.assertIn("resetn", rec["check"])
            self.assertEqual(rec["waveform_vectors"], have)
            plain = self._case(Path(tmp) / "plain", [], None)
        self.assertIn("resetn", plain["check"])
        self.assertIsNone(plain["waveform_vectors"])


class ReusePlanTest(unittest.TestCase):
    """``reuse_plan``: a rerun of some cases beside a committed record's other ones (#724).

    The plan is allowed only when both runs are the same experiment on the same frozen
    inputs: the re-graded decks must hash as the predecessor's, and their requests may
    differ from its archived ones in the waveform export alone.
    """

    def setUp(self):
        self.man = rd.sim_common.load_manifest(rd.MANIFEST)
        self.planned = rd.build_matrix(self.man)
        self.ids = [c["id"] for c in self.planned]
        self.src = rd.source_record(self.man)
        self.snap = {"snapshot_record": self.src, "snapshot_dir": f"sim/supply-ramp-top/netlist-snapshots/{self.src}/"}
        self.run_ids = self.ids[:2]
        self.requests = {i: {"options": {"waveform_vectors": ["v(a)"]}, "batch": {}} for i in self.run_ids}
        self.files = {}
        for k, i in enumerate(self.ids):
            self.files[f"sim/supply-ramp-top/netlist-snapshots/pred/{i}.request.json"] = json.dumps(
                {"options": {}, "batch": {"capacity_wait_s": 1800}}).encode()
        self.pred = {
            "record_id": "pred", "run_id": "pred-run", "git": {"sha": "abc"}, "cites": self.src,
            "archived_netlist": {"snapshot_record": self.src},
            "cases": [{"id": i, "role": c["role"], "point": c["point"], "rate": c["rate"], "variant": c["variant"],
                       "check": None, "outcome": "ERROR (no waveform retrieved)", "job_id": f"job-{k}"}
                      for k, (i, c) in enumerate(zip(self.ids, self.planned))],
            "run_meta": {"case_roles": {c["id"]: c["role"] for c in self.planned},
                         "case_inputs": {i: {"deck_sha256": f"deck-{i}", "request_sha256": "r"} for i in self.ids}},
            "links": {"artifact_manifest": "manifests/artifacts/pred.manifest.json"},
        }
        self.meta = {"cases": self.run_ids, "case_inputs": {i: {"deck_sha256": f"deck-{i}"} for i in self.run_ids},
                     "netlist_snapshot": self.snap}

    def _plan(self, pred=None, meta=None, requests=None, planned=None, snap="given"):
        with patch.object(rd.cr, "committed_blob", side_effect=lambda rel, rev="HEAD": self.files.get(rel)):
            return rd.reuse_plan(self.pred if pred is None else pred, self.meta if meta is None else meta,
                                         self.planned if planned is None else planned,
                                         self.requests if requests is None else requests, self.src,
                                         self.snap if snap == "given" else snap)

    def _refused(self, text, **kw):
        with self.assertRaises(SystemExit) as cm:
            self._plan(**kw)
        self.assertIn(text, str(cm.exception))
        return str(cm.exception)

    def test_the_rerun_cases_are_regraded_and_every_other_case_reused_verbatim(self):
        plan, reused = self._plan()
        self.assertEqual(sorted(reused), sorted(self.ids[2:]))
        self.assertEqual([plan["cases"], [r["id"] for r in plan["regraded"]]], [self.ids[2:], self.run_ids])
        for i in self.ids[2:]:
            self.assertEqual(reused[i], next(c for c in self.pred["cases"] if c["id"] == i))
        for k, r in enumerate(plan["regraded"]):
            self.assertEqual((r["original_job_id"], r["original_outcome"], r["deck_identical_to_predecessor"]), (f"job-{k}", "ERROR (no waveform retrieved)", True))
            self.assertEqual(r["deck_sha256"], f"deck-{self.run_ids[k]}")
            self.assertEqual(r["request_delta"], {rd.EXPORT_KEY: [None, ["v(a)"]]})  # the wait the predecessor sent is not an input
        self.assertEqual((plan["record"], plan["run_id"], plan["git"], plan["artifact_manifest"]), ("pred", "pred-run", {"sha": "abc"}, "manifests/artifacts/pred.manifest.json"))
        self.assertEqual(plan["json"], "sim/supply-ramp-top/records/pred.json")
        self.assertEqual(plan["netlist_snapshots"], "sim/supply-ramp-top/netlist-snapshots/pred/")

    def test_a_case_a_retry_added_is_regraded_not_credited_to_the_predecessor(self):
        """Review of #743: loading and provenance must use the same declared ids (initial plus retry)."""
        retry_id = self.ids[2]
        meta = dict(self.meta, retries=[{"cases": [retry_id]}],
                    case_inputs={i: {"deck_sha256": f"deck-{i}"} for i in self.run_ids + [retry_id]})
        requests = {i: {"options": {"waveform_vectors": ["v(a)"]}, "batch": {}} for i in self.run_ids + [retry_id]}
        run_cases = [{"id": i, "check": {"resetn": 1}, "outcome": "PASS"} for i in self.run_ids + [retry_id]]
        with patch.object(rd.cr, "committed_blob", side_effect=lambda rel, rev="HEAD": self.files.get(rel)):
            plan, reused = rd.reuse_plan(self.pred, meta, self.planned, requests, self.src, self.snap, None, run_cases)
        self.assertNotIn(retry_id, reused)
        self.assertNotIn(retry_id, plan["cases"])
        self.assertEqual([r["id"] for r in plan["regraded"]], self.run_ids + [retry_id])
        self.assertEqual(next(r for r in plan["regraded"] if r["id"] == retry_id)["original_job_id"], "job-2")
        self.assertIn("request_delta", plan["regraded"][-1])  # compared with the predecessor's request

    def test_a_regraded_case_without_a_completed_grade_is_not_counted_as_graded(self):
        """Review of #743: a failed or unsubmitted re-submission is not a re-grade."""
        run_cases = [{"id": self.run_ids[0], "check": {"resetn": 1}, "outcome": "PASS"},
                     {"id": self.run_ids[1], "check": None, "outcome": rd.sim_common.NOT_SUBMITTED}]
        with patch.object(rd.cr, "committed_blob", side_effect=lambda rel, rev="HEAD": self.files.get(rel)):
            plan, _ = rd.reuse_plan(self.pred, self.meta, self.planned, self.requests, self.src, self.snap, None, run_cases)
        self.assertEqual([r["graded"] for r in plan["regraded"]], [True, False])
        self.assertEqual(plan["regraded"][1]["outcome"], rd.sim_common.NOT_SUBMITTED)
        # no request was sent for the unsubmitted case, so none is compared and it is not a submission
        self.assertEqual([r["submitted"] for r in plan["regraded"]], [True, False])
        self.assertIsNone(plan["regraded"][1]["request_delta"])
        self.assertEqual((rd.n_submitted(plan), rd.n_graded(plan)), (1, 1))

    def test_an_unsubmitted_case_renders_no_request_comparison_and_is_not_counted_submitted(self):
        """Review of #743: the sent-request comparison is unavailable for a case that never sent one."""
        cf = {"record": "pred", "run_id": "r", "git": {"sha": "abc"}, "artifact_manifest": "m.json", "cases": ["c"],
              "regraded": [{"id": "a", "graded": True, "submitted": True, "request_delta": {}, "deck_sha256": "d" * 64,
                            "original_job_id": "j0", "original_outcome": "x", "outcome": "PASS"},
                           {"id": "b", "graded": False, "submitted": False, "request_delta": None, "deck_sha256": "e" * 64,
                            "original_job_id": "j1", "original_outcome": "x", "outcome": rd.sim_common.NOT_SUBMITTED}]}
        rec = {"reuse": cf, "run_id": "r2", "git": {"sha": "def"},
               "cases": [{"id": "a", "job_id": "n0", "state": "done"}, {"id": "b", "job_id": None, "state": None},
                         {"id": "c", "check": None}]}
        md = "\n".join(rd.grade_provenance_lines(rec))
        self.assertIn("re-graded 1 of the 2 case(s) it targeted (1 submitted)", md)
        self.assertIn("request vs that record's archived one: unavailable (no request was sent)", md)
        self.assertIn("Of these, 0 carry a completed grade", md)
        self.assertIn("(1 submitted, 1 completed a grade)", "\n".join(rd.reused_grades_lines(rec)))

    def test_an_identical_request_is_reused_too(self):
        self.requests = {i: {"options": {}, "batch": {}} for i in self.run_ids}
        plan, _ = self._plan()
        self.assertEqual([r["request_delta"] for r in plan["regraded"]], [{}, {}])

    def test_a_live_build_run_carries_nothing(self):
        self._refused("--reuse: a live-build run shares no frozen decks", snap=None)

    def test_a_predecessor_of_another_circuit_carries_nothing(self):
        other = json.loads(json.dumps(self.pred))
        other["archived_netlist"]["snapshot_record"] = "someone-else"
        self._refused("diagnosed source", pred=other)
        other = json.loads(json.dumps(self.pred))
        other["cites"] = "other-source"
        self._refused("diagnosed source", pred=other)

    def test_a_case_the_predecessor_never_declared_cannot_be_regraded_beside_it(self):
        self._refused("never declared: ['zzz']", requests={**self.requests, "zzz": {}},
                      meta={**self.meta, "cases": self.run_ids + ["zzz"], "case_inputs": {**self.meta["case_inputs"], "zzz": {"deck_sha256": "d"}}})

    def test_the_combined_evidence_must_cover_the_planned_matrix_exactly(self):
        gap = self.planned + [{"id": "never-run", "role": "exact"}]
        self._refused("uncovered ['never-run'], outside it []", planned=gap)
        swapped = self.planned[:-1] + [{"id": "extra", "role": "exact"}]  # the last real case is planned nowhere, "extra" everywhere
        self._refused(f"uncovered ['extra'], outside it ['{self.ids[-1]}']", planned=swapped)
        self._refused("duplicate case ids", planned=self.planned + [self.planned[0]])

    def test_a_reused_role_that_is_not_todays_matrix_role_refuses(self):
        pred = json.loads(json.dumps(self.pred))
        pred["run_meta"]["case_roles"][self.ids[2]] = "exact" if self.planned[2]["role"] != "exact" else "solver"
        self._refused("reused case roles differ", pred=pred)

    def test_a_regraded_deck_that_is_not_the_predecessors_refuses(self):
        meta = json.loads(json.dumps(self.meta))
        meta["case_inputs"][self.run_ids[1]]["deck_sha256"] = "0" * 64
        self._refused(f"the deck submitted for `{self.run_ids[1]}` does not hash as the one record pred froze", meta=meta)

    def test_missing_input_digests_on_either_side_refuse(self):
        pred = json.loads(json.dumps(self.pred))
        del pred["run_meta"]["case_inputs"][self.run_ids[0]]
        self._refused("no frozen input digest", pred=pred)
        meta = json.loads(json.dumps(self.meta))
        del meta["case_inputs"][self.run_ids[0]]
        self._refused("no frozen input digest", meta=meta)

    def test_a_request_that_differs_by_more_than_the_export_refuses(self):
        self.requests[self.run_ids[0]]["options"]["timeout_s"] = 9999
        self._refused("by more than the waveform export: ['options.timeout_s', 'options.waveform_vectors']", requests=self.requests)

    def test_an_unarchived_predecessor_request_refuses(self):
        del self.files[f"sim/supply-ramp-top/netlist-snapshots/pred/{self.run_ids[0]}.request.json"]
        self._refused("is not committed at HEAD")

    def test_combine_cases_keeps_the_matrix_order_and_identity(self):
        _, reused = self._plan()
        own = [{"id": i, "check": {"mine": True}} for i in self.run_ids]
        combined = rd.combine_cases(self.planned, reused, own)
        self.assertEqual([c["id"] for c in combined], self.ids)
        self.assertEqual([c for c in combined if c["id"] in self.run_ids], own)
        self.assertIs(next(c for c in combined if c["id"] == self.ids[-1]), reused[self.ids[-1]])

    def test_committed_record_reads_head_only(self):
        with patch.object(rd.cr, "committed_blob", return_value=None), self.assertRaises(SystemExit) as cm:
            rd.committed_record("none")
        self.assertIn("--reuse: sim/supply-ramp-top/records/none.json is not committed at HEAD", str(cm.exception))
        for blob in (b"[]", b'{"record_id": "x"}'):
            with patch.object(rd.cr, "committed_blob", return_value=blob), self.assertRaises(SystemExit) as cm:
                rd.committed_record("x")
            self.assertIn("--reuse: sim/supply-ramp-top/records/x.json carries no record id or no case list", str(cm.exception))
        with patch.object(rd.cr, "committed_blob", return_value=b"nope"), self.assertRaises(SystemExit) as cm:
            rd.committed_record("x")
        self.assertIn("--reuse: sim/supply-ramp-top/records/x.json is not a JSON record", str(cm.exception))
        good = json.dumps({"record_id": "x", "cases": []}).encode()
        with patch.object(rd.cr, "committed_blob", return_value=good) as blob:
            self.assertEqual(rd.committed_record("x"), {"record_id": "x", "cases": []})
        blob.assert_called_once_with("sim/supply-ramp-top/records/x.json")

    def test_request_delta_names_the_leaves_that_differ(self):
        was = {"options": {"timeout_s": 2400, "waveforms": True}, "batch": {"runner_version_check": "warn"}, "netlist": "netlist.spice"}
        now = json.loads(json.dumps(was))
        self.assertEqual(rd.request_delta(now, was), {})
        now["options"]["waveform_vectors"] = ["v(a)"]
        now["netlist"] = "other.spice"
        self.assertEqual(rd.request_delta(now, was), {"netlist": ["netlist.spice", "other.spice"], "options.waveform_vectors": [None, ["v(a)"]]})


class _Pdk:
    variant = "sky130A"
    installed_commit = "a" * 40
    matches_pin = True


if __name__ == "__main__":
    unittest.main()
