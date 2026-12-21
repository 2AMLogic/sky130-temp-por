#!/usr/bin/env python3
"""Tests for the operator-ruling disposition record of the solver sweep (issue #688).

Ruling `d21-f20` accepts 449 of the 450 corner grades of the PR #716 solver records and
records `en-delayed__trtol7 / ff_-40c_2.97v` as ungraded (unknown), never as a pass.
`record_ruling_disposition.py` appends that disposition to an evidence chain as a successor
Markdown/JSON pair built from committed evidence only: nothing is simulated, re-graded or
re-staged.  Pinned here on a temp-dir twin shaped like the PR #716 records:

  * a source that is not the record the ruling describes is refused by name, and nothing is written;
  * the 450 grades, their `reused_from` provenance and the six issue-point verdicts are carried
    unchanged -- the only additions are the `reused_from` marks on the one corner the source
    itself collected, which now names the source as its collector, as every later reuse does;
  * the ungraded corner stays ungraded: no count, verdict or `acceptance` is upgraded, and the
    record states the engine diagnostic, the retry job and the committed evidence;
  * the decks are copied byte-for-byte, so `compare_records.py` states the pair like-for-like
    with no grade change;
  * a dirty tree or an existing record id refuses, leaving the tree untouched;
  * both chains are written by one invocation (`--source` twice, as the ruling instructs), every
    source validated before either is written, each record minted in its own second;
  * the committed corpus: each PR #716 record has exactly one committed disposition record, and
    each re-derives from its source (grades, provenance, verdicts, decks) to the same evidence.

Stdlib only: no SPICE, no PDK, no fleet, no committed record written.

Run: python3 -I sim/temp-core-startup-solver/test_record_ruling_disposition.py
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import shutil
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compare_records as cr  # noqa: E402
import record_ruling_disposition as rd  # noqa: E402

REAL_NOW = rd.NOW  # the Fixture replaces rd.NOW with a fake clock

rss = rd.rss
REPO = rd.EXP  # the committed tree: the corpus tests read it, the fixture tests point the module at a temp dir
SOURCE = "20261220-105549-45a02052"
PRED = "20261220-061605-7aca1f60"       # the record whose 44 trtol7 grades the source reused, and whose job first returned the corner ungraded
FIRST = "20261219-205806-3d78c75b"      # the record that collected the other eight combos
COMBO, CORNER = rd.GAP["combo"], rd.GAP["corner"]
REASON = ("ended at 0.005595s < tstop; engine diagnostic: timestep_too_small at 0.0055946 s, "
          "timestep 1.25e-17 s, node ben#branch; measurement; analysis_aborted")
END = {"t_end": 0.005594602075512804, "n_rows": 435686, "min_dt": 9.974659986866641e-17, "min_dt_at": 0.005594602075512804,
       "last": {"ptat": 0.07960820557894656, "ctat": 32674.84259401962, "na": -2485.311526098314, "nb": 4.565874782263704,
                "isup": 0.002120273287557052, "bias_ok": 2.969998262267262}}
ORIGINAL_JOB = "klt-sim-99cad360a7b0"
PIN = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
LOG_NAME = f"sim/.work/.stage/{rss.SLUG}/{SOURCE}/{COMBO}/{CORNER}.log"
LOG_SHA = "5a759217de153683953116b41c48b9187a53aceab45356f904190a5d8091f293"
GRADED = "ptat={}; ctat=0.78247; isup=5.719e-06; na=0.7825; nb=0.7825; bias_ok=3.3; ptat_settled=1e-10; ctat_settled=1e-10"
NOW = datetime(2026, 12, 21, 6, 0, 0, tzinfo=timezone.utc)
RID = f"{NOW:%Y%m%d-%H%M%S}-abcdef12-ruling-disposition"
SOURCE2 = "20261220-105553-45a02052"     # the other chain's PR #716 record: the same sweep, its own predecessor line
NOW2 = NOW + timedelta(seconds=2)
RID2 = f"{NOW2:%Y%m%d-%H%M%S}-abcdef12-ruling-disposition"
GIT = {"sha": "abcdef12", "branch": "feature/issue-688", "dirty": False}


def deck(combo):
    var = combo.split("__")[1]
    return (f"* deck {combo}\n.option {rss.VARIANTS[var][0]}\nV1 vdd 0 3.3\n"
            "* bias_core\n.subckt bias_core na nb pg\nm1 na na 0 0 n\n.ends\n"
            "* temp_core\n.subckt temp_core na nb\nr1 na nb 1k\n.ends\n.tran 10u 10m\n.end\n")


def source_doc():
    """A `.json` twin shaped like the PR #716 records: 10 ran combos, 450 points, 449 graded, the ruling's corner ungraded."""
    summary = {}
    for scen in rss.SCENARIOS:
        for var in rss.VARIANTS:
            combo = f"{scen}__{var}"
            pts = {}
            for i, (p, t, v) in enumerate(rss.grid()):
                cid = rss.corner_id(p, t, v)
                if (combo, cid) == (COMBO, CORNER):
                    pts[cid] = {"status": "nonconverged", "reason": REASON}
                else:
                    passed = (i == 1) if combo == COMBO else bool(i % 2)  # the ruling combo, as recorded: 1 PASS / 43 FAIL / 1 ungraded
                    # as the source states: PRED collected the two EN-delayed tightened-tolerance combos, FIRST the other eight
                    pts[cid] = {"status": "pass" if passed else "fail", "graded": GRADED.format(1.1 if passed else -2.0),
                                "reused_from": PRED if combo in (COMBO, "en-delayed__reltol2e-4") else FIRST}
            s = {"status": "ran", "n_points": 45, "n_pass": sum(g["status"] == "pass" for g in pts.values()),
                 "failing": {c: {"status": "fail", "nonphysical": True, "fails": ["ptat"], "ptat": -2.0, "ctat": 0.5,
                                 "na": 0.5, "nb": 0.5, "isup": 1e-06} for c, g in pts.items() if g["status"] == "fail"},
                 "ungraded": {c: {"status": "nonconverged", "reason": g["reason"], "waveform_end": dict(END)}
                              for c, g in pts.items() if g["status"] == "nonconverged"},
                 "points": pts,
                 "fleet": {"job_id": rd.GAP["fleet_retry_job"] if combo == COMBO else f"klt-sim-{scen[3]}{var[:2]}x",
                           "instance_type": "c7i.4xlarge", "lifecycle": "spot", "runner_klt_version": "0.10.0",
                           "client_klt_version": "0.10.8.dev279+gfb14bda6818d", "elapsed_seconds": 322},
                 "ngspice_engine_version": "47"}
            if combo == "en-delayed__reltol2e-4":
                s["reused_from"] = PRED
            elif combo == COMBO:
                s["targeted"] = {"requested": [CORNER], "of": 45}
                s["reused_points"] = {"reused_from": PRED, "n": 44, "corners": sorted(set(pts) - {CORNER}),
                                      "collected": [CORNER], "requested": [CORNER]}
            else:
                s["reused_from"] = FIRST
            summary[combo] = s
    six = {f"{scen}:{cid}": {"verdict": "NOT-REPRODUCED" if scen == "en-high" else "SOLVER-ARTIFACT",
                             "variants": {v: {"status": "pass", "m": {"ptat": 1.0, "ctat": 0.5, "isup": 4e-06}} for v in rss.VARIANTS},
                             "why": "stub", "n_variants_run": 5, "n_pass": 5,
                             "ptat_spread_across_passing_V": 1e-10, "original": {"record": "stub.json", "values": {"ptat": -2.0}}}
           for scen, cids in rss.SIX.items() for cid in cids}
    six["en-delayed:tt_125c_3.63v"]["verdict"] = "MIXED"
    sim = f"sim/{rss.SLUG}"
    return {
        "record_id": SOURCE, "experiment": rss.SLUG, "issue": 86, "timestamp": "2026-12-20T10:55:49Z",
        "git": {"sha": "45a02052", "branch": "feature/issue-688", "dirty": False}, "klt": "klt 0.10.8.dev279+gfb14bda6818d",
        "backend": "batch", "run_id": "20261220-102510-45a02052-trtol7-corner",
        "windows": {k: list(v) for k, v in rss.WINDOWS.items()},
        "variants": {k: {"options": v[0], "tramp_s": v[1]} for k, v in rss.VARIANTS.items()},
        "summary": summary,
        "stability": {"en-high": {"max_ptat_spread_between_passing_variants_V": 9.95e-10, "at": "sf_-40c_3.30v", "n_points_compared": 45}},
        "six_points": six,
        "all_failures": [{"combo": "en-high__base", "corner": "ff_125c_2.97v", "status": "fail", "nonphysical": True,
                          "passes_in": ["ramp2m"], "reused_from": FIRST}],
        "ungraded_corners": [{"combo": COMBO, "corner": CORNER, "status": "nonconverged", "reason": REASON, "waveform_end": dict(END)}],
        "all_failures_nonphysical_signature": True, "n_graded_failures": 1, "n_ungraded_corners": 1,
        "matrix_context": {"en-high": {"variants_run": list(rss.VARIANTS)}}, "repeats_across_combos": {"ff_125c_2.97v": ["en-high__base"]},
        "repeats_cross_scenario": {}, "not_run_combos": [], "acceptance": "partial",
        "caveats": ["stub caveat"], "resumes": [], "supersedes": PRED,
        "reuse": {"record": PRED, "combos": [], "n_points": 44, "points": {}, "source": f"{sim}/records/{PRED}.json", "fleet": {}, "by_origin": {}},
        "bounded_waveforms": {"combos": {}, "requested": {}, "full_despite_request": {}, "missing_waveforms": {}, "no_waveform_returned": {},
                              "waveform_outcomes": {}, "trace_columns": {}, "targeted": {COMBO: [CORNER]}, "reused_points": {},
                              "early_end": {COMBO: {CORNER: dict(END)}}, "sampling": {}},
        "author": "bot@example", "dut": {"snapshot": "20261010-200708-47b96e5", "source": f"{sim}/netlist-snapshots/20261010-200708-47b96e5",
                                         "files": {}, "sha256": {}, "vs_current_committed": {}},
        "links": {"record": f"{sim}/records/{SOURCE}.md", "json": f"{sim}/records/{SOURCE}.json", "driver": f"{sim}/run_solver_sweep.py",
                  "netlist_snapshots": f"{sim}/netlist-snapshots/{SOURCE}/",
                  "artifact_manifest": f"manifests/artifacts/{rss.SLUG}-{SOURCE}.manifest.json",
                  "artifact_summary": f"manifests/artifacts/{rss.SLUG}-{SOURCE}.summary.md",
                  "reused_record": f"{sim}/records/{PRED}.md", "reused_netlist_snapshots": [], "reused_artifact_manifests": []},
        "pdk": {"installed_commit": PIN, "matches_pin": True,
                "pin": {"family": "sky130", "variant": "sky130A", "open_pdks_commit": PIN},
                "fleet_pdk": f"open_pdks {PIN}", "fleet_pdk_jobs": 2, "fleet_pdk_reporting": 2, "fleet_matches_pin": "match",
                "fleet_ngspice": "47", "fleet_runner_klt": "0.10.0", "fleet_instance_type": "c7i.4xlarge, m6i.4xlarge"},
    }


class Fixture(unittest.TestCase):
    """A temp-dir experiment laid out like the committed one, with the module paths pointed at it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.exp = self.root / "sim" / rss.SLUG
        (self.exp / "records").mkdir(parents=True)
        (self.exp / "netlist-snapshots" / SOURCE).mkdir(parents=True)
        (self.root / "manifests" / "artifacts").mkdir(parents=True)
        self.doc = source_doc()
        self.write_json(self.exp / "records" / f"{SOURCE}.json", self.doc)
        (self.exp / "records" / f"{SOURCE}.md").write_text(
            f"# Record {SOURCE}\n\n- **PDK**: sky130A @ open_pdks `{PIN}` (matches sim/pdk.json pin) on the host that wrote this record\n")
        self.decks = {}
        for combo in self.doc["summary"]:
            text = deck(combo)
            (self.exp / "netlist-snapshots" / SOURCE / f"{combo}.spice").write_text(text)
            self.decks[f"{combo}.spice"] = hashlib.sha256(text.encode()).hexdigest()
        pred = {"record_id": PRED, "summary": {c: {"status": "ran", "fleet": {"job_id": ORIGINAL_JOB if c == COMBO else "klt-sim-old"}} 
                                                 for c in self.doc["summary"]}}
        self.write_json(self.exp / "records" / f"{PRED}.json", pred)
        self.manifest = self.root / self.doc["links"]["artifact_manifest"]
        self.summary = self.root / self.doc["links"]["artifact_summary"]
        self.write_json(self.manifest, {"schema_version": 1, "entries": [
            {"sha256": LOG_SHA, "size": 1299, "kind": "evidence", "name": LOG_NAME, "uri": "artifact:stub/log",
             "producer": {"tool": "klt", "version": "0.10.8", "loom.repo": "stub", "commit": "0" * 40}}]})
        self.summary.write_text("# Stored evidence: stub\n")
        self.patch(rd, EXP=self.exp, REPO_ROOT=self.root)
        self.patch(cr, EXP=self.exp)
        self.clock = iter([NOW, NOW2] + [NOW2 + timedelta(seconds=i) for i in range(1, 20)])
        self.patch(rd, NOW=lambda: next(self.clock))
        self.patch(rd.cr, "git_state", lambda: dict(GIT))
        self.patch(rd.cr, "default_author", lambda: "author@example")

    def tearDown(self):
        self.tmp.cleanup()

    def patch(self, mod, name=None, value=None, **attrs):
        """Override module attributes (`patch(m, "x", v)` or `patch(m, x=v)`) for one test; restored on tear-down."""
        for attr, val in {**({name: value} if name is not None else {}), **attrs}.items():
            self.addCleanup(setattr, mod, attr, getattr(mod, attr))
            setattr(mod, attr, val)

    @staticmethod
    def write_json(path, doc):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc, indent=2) + "\n")

    def run_cmd(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = rd.main(["--source", SOURCE, *argv])
        return rc, out.getvalue()

    def written(self):
        return self.exp / "records" / f"{RID}.json", self.exp / "records" / f"{RID}.md", self.exp / "netlist-snapshots" / RID

    def tree(self):
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file())


    def write_chain2(self):
        """The other chain's PR #716 record in the temp tree: the same grades behind one earlier collector line of its own."""
        doc = source_doc()
        doc["record_id"] = SOURCE2
        for key in ("record", "json", "netlist_snapshots", "artifact_manifest", "artifact_summary"):
            doc["links"][key] = doc["links"][key].replace(SOURCE, SOURCE2)
        doc["links"]["reused_record"] = f"sim/{rss.SLUG}/records/{FIRST}.md"
        for combo, s in doc["summary"].items():
            for g in s["points"].values():
                g["reused_from"] = FIRST
            if combo == COMBO:
                s["reused_points"]["reused_from"] = FIRST
        self.write_json(self.exp / "records" / f"{SOURCE2}.json", doc)
        self.write_json(self.exp / "records" / f"{FIRST}.json",
                        {"record_id": FIRST, "summary": {COMBO: {"status": "ran", "fleet": {"job_id": "klt-sim-old"}}}})
        (self.exp / "records" / f"{SOURCE2}.md").write_text(f"# Record {SOURCE2}\n\n- **PDK**: sky130A @ open_pdks `{PIN}`\n")
        (self.exp / "netlist-snapshots" / SOURCE2).mkdir()
        for combo in doc["summary"]:
            (self.exp / "netlist-snapshots" / SOURCE2 / f"{combo}.spice").write_text(deck(combo))
        self.write_json(self.root / doc["links"]["artifact_manifest"], {"schema_version": 1, "entries": [
            {"sha256": LOG_SHA, "size": 1299, "kind": "evidence", "uri": "artifact:stub/log2",
             "name": LOG_NAME.replace(SOURCE, SOURCE2), "producer": {"tool": "klt", "version": "0", "loom.repo": "s", "commit": "0" * 40}}]})
        (self.root / doc["links"]["artifact_summary"]).write_text("# Stored evidence: stub 2\n")
        return doc


class RulingConstantsTest(unittest.TestCase):
    def test_the_ruling_is_the_operator_s_words_naming_the_gap(self):
        r = rd.RULING
        self.assertEqual((r["id"], r["by"], r["decided_on"], r["round"]), ("d21-f20", "rjwalters", "2026-12-21", "decide-20261221T022858Z"))
        self.assertIn("accept 449 of 450 corner grades", r["text"])
        self.assertIn("recorded as ungraded (unknown), never as a pass", r["text"])
        self.assertIn("Record the disposition in both record chains", r["text"])
        self.assertIn("'Timestep too small' at 5.5946 ms", r["text"])
        self.assertTrue(r["url"].startswith("https://github.com/2AMLogic/sky130-temp-por/issues/688#issuecomment-"), r["url"])
        self.assertEqual((rd.GAP["combo"], rd.GAP["corner"], rd.GAP["status"]), ("en-delayed__trtol7", "ff_-40c_2.97v", "nonconverged"))
        self.assertEqual(rd.GAP["fleet_retry_job"], "klt-sim-ff1a3a02f8e4")
        self.assertEqual(rd.ACCOUNTING, {"combos": 10, "corners": 450, "graded": 449, "ungraded": 1})


class CheckSourceTest(Fixture):
    def counts(self, doc):
        pts = [g for s in doc["summary"].values() if s["status"] == "ran" for g in s["points"].values()]
        return {"pass": sum(g["status"] == "pass" for g in pts), "fail": sum(g["status"] == "fail" for g in pts)}

    def test_the_pr716_shape_is_accepted_with_its_accounting(self):
        c = self.counts(self.doc)
        self.assertEqual(rd.check_source(SOURCE, self.doc), {"combos": 10, "corners": 450, "graded": 449, "ungraded": 1, **c})
        self.assertEqual((c["pass"], c["fail"]), (199, 250))  # 9 combos x 22 PASS + the ruling combo's 1; 9 x 23 + its 43

    def refuse(self, mutate, *words):
        doc = source_doc()
        mutate(doc)
        with self.assertRaises(SystemExit) as cm:
            rd.check_source(SOURCE, doc)
        msg = str(cm.exception)
        for w in (SOURCE, *words):
            self.assertIn(w, msg)

    def test_a_second_ungraded_corner_is_refused(self):
        self.refuse(lambda d: d["summary"]["en-high__base"]["points"].__setitem__("tt_27c_3.30v", {"status": "nonconverged", "reason": "x"}),
                    "2 ungraded", "449 graded")

    def test_a_graded_ruling_corner_is_refused(self):
        self.refuse(lambda d: d["summary"][COMBO]["points"].__setitem__(CORNER, {"status": "pass", "graded": GRADED.format(1.0)}),
                    "0 ungraded", "450 graded")

    def test_an_ungraded_corner_elsewhere_is_refused(self):
        self.refuse(lambda d: d["summary"][COMBO]["points"].__setitem__(CORNER, {"status": "pass", "graded": GRADED.format(1.0)}) or
                    d["summary"]["en-high__base"]["points"].__setitem__("tt_27c_3.30v", {"status": "nonconverged", "reason": REASON}),
                    "en-high__base / tt_27c_3.30v")

    def test_a_different_ungraded_status_is_refused(self):
        self.refuse(lambda d: d["summary"][COMBO]["points"][CORNER].update(status="missing", reason="corner requested but absent"),
                    "missing", "nonconverged")

    def test_a_missing_engine_diagnostic_is_refused(self):
        self.refuse(lambda d: d["summary"][COMBO]["points"][CORNER].update(reason="ended at 0.005595s < tstop"),
                    rd.GAP["diagnostic"])

    def test_another_retry_job_is_refused(self):
        self.refuse(lambda d: d["summary"][COMBO]["fleet"].update(job_id="klt-sim-99cad360a7b0"), rd.GAP["fleet_retry_job"])

    def test_a_combo_that_did_not_run_is_refused(self):
        self.refuse(lambda d: d["summary"].__setitem__("en-high__base", {"status": "NOT-RUN", "refusal": {"code": "batch_no_capacity"}}),
                    "en-high__base", "9 ran")

    def test_a_missing_issue_point_verdict_is_refused(self):
        self.refuse(lambda d: d["six_points"]["en-delayed:tt_27c_3.63v"].pop("verdict"), "en-delayed:tt_27c_3.63v")

    def test_a_refusal_writes_nothing(self):
        self.doc["summary"][COMBO]["points"][CORNER]["status"] = "pass"
        self.write_json(self.exp / "records" / f"{SOURCE}.json", self.doc)
        before = self.tree()
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE])
        self.assertEqual(self.tree(), before)


class BuildRecordTest(Fixture):
    def setUp(self):
        super().setUp()
        self.acc = rd.check_source(SOURCE, self.doc)
        self.stored = rd.committed_evidence(SOURCE, self.doc)
        self.rec = rd.build_record(SOURCE, self.doc, RID, dict(GIT), "author@example", NOW, self.acc, self.stored)

    def stripped(self, summary):
        """The disposition's summary with exactly the marks the record says it added taken back out."""
        s = copy.deepcopy(summary[COMBO])
        self.assertIn(f"/summary/{COMBO}/reused_from", self.rec["disposition"]["added_marks"])
        s.pop("reused_from")
        s["points"][CORNER].pop("reused_from")
        s["ungraded"][CORNER].pop("reused_from")
        return {**summary, COMBO: s}

    def test_every_grade_and_its_provenance_is_carried_unchanged(self):
        self.assertEqual(self.stripped(self.rec["summary"]), self.doc["summary"])
        pts = [g for s in self.rec["summary"].values() for g in s["points"].values()]
        self.assertEqual(len(pts), 450)
        self.assertEqual(sum(g["status"] == "nonconverged" for g in pts), 1)
        # the 449 reused grades still name the record that collected them; a second carry never re-attributes them
        self.assertEqual({g.get("reused_from") for g in pts if g["status"] in ("pass", "fail")}, {FIRST, PRED})

    def test_the_only_additions_are_the_marks_on_the_corner_the_source_collected(self):
        d = self.rec["disposition"]
        self.assertEqual(d["added_marks"], [f"/summary/{COMBO}/reused_from", f"/summary/{COMBO}/points/{CORNER}/reused_from",
                                           f"/summary/{COMBO}/ungraded/{CORNER}/reused_from", "/ungraded_corners/0/reused_from"])
        s = self.rec["summary"][COMBO]
        self.assertEqual((s["reused_from"], s["points"][CORNER]["reused_from"], s["ungraded"][CORNER]["reused_from"],
                          self.rec["ungraded_corners"][0]["reused_from"]), (SOURCE,) * 4)
        # a reused_entry() read of the new twin credits each grade to its collector and the combo to the source
        ent = rss.reused_entry(self.rec, RID, "en-delayed", "trtol7")
        self.assertEqual(ent["reused_from"], SOURCE)
        self.assertEqual({g["reused_from"] for g in ent["points"].values()}, {PRED, SOURCE})
        self.assertEqual(ent["points"][CORNER]["reused_from"], SOURCE)
        self.assertEqual({c for c, g in ent["points"].items() if g["reused_from"] == PRED}, set(s["reused_points"]["corners"]))

    def test_every_other_block_is_the_source_s_verbatim(self):
        for key in ("windows", "variants", "six_points", "all_failures", "stability", "matrix_context", "repeats_across_combos",
                    "repeats_cross_scenario", "not_run_combos", "caveats", "reuse", "bounded_waveforms", "dut", "pdk", "experiment", "issue",
                    "all_failures_nonphysical_signature", "n_graded_failures", "n_ungraded_corners", "acceptance"):
            self.assertEqual(self.rec[key], self.doc[key], key)
        self.assertEqual(self.rec["acceptance"], "partial")
        self.assertEqual({k: v["verdict"] for k, v in self.rec["six_points"].items()},
                         {"en-high:tt_-40c_3.30v": "NOT-REPRODUCED", "en-high:tt_125c_3.30v": "NOT-REPRODUCED",
                          "en-high:ff_-40c_3.30v": "NOT-REPRODUCED", "en-delayed:tt_27c_3.63v": "SOLVER-ARTIFACT",
                          "en-delayed:tt_125c_3.63v": "MIXED", "en-delayed:sf_-40c_2.97v": "SOLVER-ARTIFACT"})

    def test_the_record_s_own_fields_say_nothing_ran(self):
        self.assertEqual((self.rec["record_id"], self.rec["supersedes"], self.rec["author"]), (RID, SOURCE, "author@example"))
        self.assertEqual(self.rec["timestamp"], "2026-12-21T06:00:00Z")
        self.assertEqual((self.rec["git"], self.rec["klt"], self.rec["backend"], self.rec["run_id"], self.rec["resumes"]),
                         (GIT, None, None, None, []))
        self.assertIsNone(self.rec["links"]["artifact_manifest"])
        self.assertIsNone(self.rec["links"]["artifact_summary"])
        self.assertEqual(self.rec["links"]["source_record"], self.doc["links"]["record"])
        self.assertEqual(self.rec["links"]["source_artifact_manifest"], self.doc["links"]["artifact_manifest"])
        self.assertEqual(self.rec["links"]["ruling"], rd.RULING["url"])
        self.assertIn(f"--predecessor {SOURCE} --successor {RID}", self.rec["links"]["comparison"])

    def test_the_ungraded_corner_stays_ungraded_with_its_evidence(self):
        d, gap, s = self.rec["disposition"], self.rec["disposition"]["accepted_gap"], self.rec["summary"][COMBO]
        self.assertEqual((d["kind"], d["of_record"], d["nothing_ran"], d["grades_carried_from"]),
                         ("operator-ruling", SOURCE, True, SOURCE))
        self.assertEqual(d["ruling"], rd.RULING)
        self.assertEqual(d["accounting"], self.acc)
        self.assertEqual((s["n_pass"], len(s["failing"]), len(s["ungraded"]), s["n_points"]), (1, 43, 1, 45))
        self.assertNotIn(CORNER, s["failing"])
        self.assertEqual((gap["combo"], gap["corner"], gap["status"], gap["reason"]), (COMBO, CORNER, "nonconverged", REASON))
        self.assertEqual(gap["recorded_as"], "ungraded (unknown), never as a pass")
        self.assertEqual(gap["engine_diagnostic"], "timestep_too_small at 0.0055946 s, timestep 1.25e-17 s, node ben#branch; measurement; analysis_aborted")
        self.assertEqual(gap["waveform_end"], END)
        self.assertEqual((gap["fleet_retry_job"], gap["original_job"]), (rd.GAP["fleet_retry_job"], ORIGINAL_JOB))
        self.assertEqual(gap["evidence"]["stored_log"], {"name": LOG_NAME, "sha256": LOG_SHA, "size": 1299})
        self.assertEqual(gap["evidence"]["record"], self.doc["links"]["record"])
        self.assertEqual(gap["evidence"]["artifact_manifest"], self.doc["links"]["artifact_manifest"])
        self.assertEqual(d["source_run"], {"record": SOURCE, "timestamp": self.doc["timestamp"], "git": self.doc["git"],
                                           "klt_client": self.doc["klt"], "backend": self.doc["backend"], "run_id": self.doc["run_id"]})

    def test_the_original_job_is_read_from_the_record_that_reused_grade_came_from(self):
        self.assertEqual(self.rec["disposition"]["accepted_gap"]["original_job"], ORIGINAL_JOB)
        (self.exp / "records" / f"{PRED}.json").unlink()
        rec = rd.build_record(SOURCE, self.doc, RID, dict(GIT), "author@example", NOW, self.acc, self.stored)
        self.assertIsNone(rec["disposition"]["accepted_gap"]["original_job"])


class CommittedEvidenceTest(Fixture):
    def test_the_retry_s_stored_log_is_named_by_sha256_from_the_source_manifest(self):
        ev = rd.committed_evidence(SOURCE, self.doc)
        self.assertEqual(ev["stored_log"], {"name": LOG_NAME, "sha256": LOG_SHA, "size": 1299})
        self.assertEqual((ev["record"], ev["json"], ev["artifact_manifest"], ev["artifact_summary"]),
                         (self.doc["links"]["record"], self.doc["links"]["json"], self.doc["links"]["artifact_manifest"],
                          self.doc["links"]["artifact_summary"]))

    def test_a_missing_manifest_or_summary_refuses(self):
        self.summary.unlink()
        with self.assertRaises(SystemExit) as cm:
            rd.committed_evidence(SOURCE, self.doc)
        self.assertIn("artifact_summary", str(cm.exception))

    def test_a_manifest_without_the_corner_s_log_refuses(self):
        doc = source_doc()
        self.write_json(self.manifest, {"schema_version": 1, "entries": [
            {"sha256": "0" * 64, "size": 1, "kind": "evidence", "name": f"sim/.work/.stage/{rss.SLUG}/{SOURCE}/other.log", "uri": "artifact:x",
             "producer": {"tool": "klt", "version": "0", "loom.repo": "s", "commit": "0" * 40}}]})
        with self.assertRaises(SystemExit) as cm:
            rd.committed_evidence(SOURCE, doc)
        self.assertIn(f"{COMBO}/{CORNER}.log", str(cm.exception))


class RenderMarkdownTest(BuildRecordTest):
    def text(self):
        return rd.render_markdown(self.rec)

    def test_header_names_the_kind_the_ruling_and_the_source(self):
        t = self.text()
        self.assertTrue(t.startswith(f"# Record {RID}\n\n- **Record ID**: {RID}\n"))
        self.assertIn(f"- **Kind**: operator-ruling disposition of record `{SOURCE}`", t)
        self.assertIn(f"- **Ruling**: `{rd.RULING['id']}`", t)
        self.assertIn(rd.RULING["url"], t)
        self.assertIn("> " + rd.RULING["text"], t)  # quoted verbatim
        self.assertIn(f"- **Supersedes**: {SOURCE}", t)
        self.assertIn("- **Timestamp**: 2026-12-21T06:00:00Z", t)
        self.assertIn("- **Author**: author@example", t)
        self.assertTrue(t.endswith("\n"))

    def test_the_pdk_line_carries_the_runner_stamp_for_compare_records(self):
        self.write_json(self.exp / "records" / f"{RID}.json", self.rec)
        (self.exp / "records" / f"{RID}.md").write_text(self.text())
        self.assertEqual(cr.load(RID)["pins"], [PIN])  # compare_records reads the twin and this line
        line = next(ln for ln in self.text().splitlines() if ln.startswith("- **PDK**:"))
        self.assertIn(f"open_pdks `{PIN}`", line)
        self.assertIn(SOURCE, line)
        self.assertIn("nothing ran", line.lower())

    def test_the_gap_is_never_rendered_as_a_pass(self):
        t = self.text()
        self.assertIn(f"## The accepted gap: `{COMBO}` / `{CORNER}`", t)
        self.assertIn(f"recorded as: **{rd.RECORDED_AS}**", t)
        self.assertIn(f"`{REASON}`", t)
        self.assertIn(f"`{rd.GAP['fleet_retry_job']}`", t)
        self.assertIn(f"`{ORIGINAL_JOB}`", t)
        self.assertIn(LOG_SHA, t)
        self.assertIn("0.0055946 s of the 10 ms transient", t)
        row = next(ln for ln in t.splitlines() if ln.startswith(f"| {COMBO} |"))
        self.assertEqual(row.split("|")[2:6], [" 45 ", " 1 ", " 43 ", " 1 "])

    def test_the_accounting_table_covers_every_combo_and_sums_to_the_ruling(self):
        t = self.text()
        self.assertIn("## Accounting of all 450 corners", t)
        rows = [ln for ln in t.splitlines() if ln.startswith("| en-")]
        self.assertEqual([r.split("|")[1].strip() for r in rows], list(self.doc["summary"]))
        total = next(ln for ln in t.splitlines() if ln.startswith("| **total**"))
        self.assertEqual(total.split("|")[2:6], [" **450** ", " **199** ", " **250** ", " **1** "])
        self.assertIn(f"`{FIRST}` (360), `{PRED}` (89), `{SOURCE}` (1)", total)
        self.assertIn("PARTIAL", t)
        self.assertIn("accepts the evidence as it stands", t)

    def test_the_tools_line_states_the_source_s_run_not_this_record_s(self):
        t = self.text()
        line = next(ln for ln in t.splitlines() if ln.startswith("- **Tools**:"))
        self.assertIn("none ran for this record", line)
        self.assertIn(f"the source's own run was client `{self.doc['klt']}`, backend `batch`, run `{self.doc['run_id']}`", line)
        self.assertNotIn("not restated", t)
        pdk = next(ln for ln in t.splitlines() if ln.startswith("- **PDK**:"))
        self.assertIn("verdict match over its own 2 job(s), 2 reporting; its reused grades': not stated by the source record", pdk)

    def test_the_ruling_combo_s_job_cell_names_the_retry_and_the_first_job_by_the_count_the_source_states(self):
        row = next(ln for ln in self.text().splitlines() if ln.startswith(f"| {COMBO} |"))
        self.assertIn(f"`{rd.GAP['fleet_retry_job']}` -- the retry; the combo's other 44 grades are `{PRED}`'s, from job `{ORIGINAL_JOB}`", row)
        self.doc["summary"][COMBO]["reused_points"]["corners"] = self.doc["summary"][COMBO]["reused_points"]["corners"][:3]
        self.rec = rd.build_record(SOURCE, self.doc, RID, dict(GIT), "author@example", NOW, self.acc, self.stored)
        row = next(ln for ln in self.text().splitlines() if ln.startswith(f"| {COMBO} |"))
        self.assertIn("other 3 grades are", row)

    def test_the_six_verdicts_and_the_variants_are_listed_unchanged(self):
        t = self.text()
        for key, v in self.rec["six_points"].items():
            self.assertIn(f"| `{key}` | {v['verdict']} | {v['verdict']} |", t)
        self.assertIn(f"| `trtol7` | `{rss.VARIANTS['trtol7'][0]}` | 100 us |", t)


class WriteTest(Fixture):
    def test_the_record_is_written_with_byte_identical_decks_and_its_id_printed(self):
        before = self.tree()
        rc, out = self.run_cmd()
        js, md, snap = self.written()
        self.assertEqual((rc, out.strip()), (0, RID))
        rec = json.loads(js.read_text())
        self.assertEqual(rec, rd.build_record(SOURCE, self.doc, RID, dict(GIT), "author@example", NOW, rd.check_source(SOURCE, self.doc),
                                              rd.committed_evidence(SOURCE, self.doc)))
        self.assertEqual(md.read_text(), rd.render_markdown(rec))
        self.assertEqual(sorted(p.name for p in snap.iterdir()), sorted(self.decks))
        for name, sha in self.decks.items():
            self.assertEqual(hashlib.sha256((snap / name).read_bytes()).hexdigest(), sha)
            self.assertEqual((snap / name).read_bytes(), (self.exp / "netlist-snapshots" / SOURCE / name).read_bytes())
            self.assertEqual(rec["disposition"]["decks"][name[:-len(".spice")]], sha)
        digest = hashlib.sha256("".join(f"{sha}  {name}\n" for name, sha in sorted(self.decks.items())).encode()).hexdigest()
        self.assertEqual(rec["disposition"]["source_snapshot_sha256"], digest)
        self.assertEqual(rec["links"]["netlist_snapshots"], f"sim/{rss.SLUG}/netlist-snapshots/{RID}/")
        self.assertEqual(set(self.tree()) - set(before), {p.relative_to(self.root).as_posix() for p in (js, md, *snap.iterdir())})

    def test_compare_records_states_the_pair_like_for_like_with_no_grade_change(self):
        self.run_cmd()
        c = cr.compare(cr.load(SOURCE), cr.load(RID), lambda combo, corner: None,
                       self.exp / "netlist-snapshots" / SOURCE, self.exp / "netlist-snapshots" / RID)
        self.assertTrue(c["inputs_equivalent"] and c["stimulus_same"] and c["dut_identical"], c)
        self.assertEqual((c["changes"], c["six_changed"], c["missing_decks"]), ([], [], []))
        self.assertEqual({(k, v["old"], v["new"]) for k, v in c["six"].items()},
                         {("en-delayed:tt_125c_3.63v", "MIXED", "MIXED"), ("en-high:tt_-40c_3.30v", "NOT-REPRODUCED", "NOT-REPRODUCED"),
                          ("en-high:tt_125c_3.30v", "NOT-REPRODUCED", "NOT-REPRODUCED"), ("en-high:ff_-40c_3.30v", "NOT-REPRODUCED", "NOT-REPRODUCED"),
                          ("en-delayed:tt_27c_3.63v", "SOLVER-ARTIFACT", "SOLVER-ARTIFACT"), ("en-delayed:sf_-40c_2.97v", "SOLVER-ARTIFACT", "SOLVER-ARTIFACT")})
        for combo, row in c["rows"].items():
            self.assertEqual((row["old"], row["new"], row["changes"], row["missing"]), ("ran", "ran", [], {"old": [], "new": []}), combo)
            self.assertEqual(row["n_points_new"], 45)

    def test_a_dirty_tree_refuses_unless_allowed_and_states_it(self):
        self.patch(rd.cr, "git_state", lambda: {**GIT, "dirty": True})
        before = self.tree()
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE])
        self.assertEqual(self.tree(), before)
        self.run_cmd("--allow-dirty")
        self.assertTrue(json.loads(self.written()[0].read_text())["git"]["dirty"])

    def test_an_existing_record_id_refuses_and_leaves_the_first_bytes(self):
        self.run_cmd()
        js, md, snap = self.written()
        before = {p: p.read_bytes() for p in (js, md, *sorted(snap.iterdir()))}
        self.patch(rd, NOW=lambda: NOW)  # the same second again: the same id
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE])
        self.assertIn("already has a disposition", str(cm.exception))  # caught before the id collision (`refuse_existing` is the backstop)
        self.assertEqual({p: p.read_bytes() for p in before}, before)

    def test_a_source_without_a_deck_for_a_ran_combo_refuses_before_writing(self):
        (self.exp / "netlist-snapshots" / SOURCE / "en-high__base.spice").unlink()
        before = self.tree()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE])
        self.assertIn("en-high__base.spice", str(cm.exception))
        self.assertEqual(self.tree(), before)

    def test_a_deck_that_fails_to_copy_leaves_no_record_behind(self):
        real = rd.write_bytes

        def corrupt(path, data):
            return real(path, data if not path.name.startswith("en-high__base") else data + b"* torn\n")

        self.patch(rd, "write_bytes", corrupt)
        before = self.tree()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE])
        self.assertIn("en-high__base.spice", str(cm.exception))
        self.assertEqual(self.tree(), before)

    def test_a_repeat_for_a_disposed_source_refuses_and_writes_nothing(self):
        self.run_cmd()
        before = self.tree()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE])
        self.assertIn(RID, str(cm.exception))
        self.assertEqual(self.tree(), before)

    def test_a_copy_failure_on_the_second_chain_publishes_neither(self):
        self.write_chain2()
        real = rd.write_bytes

        def corrupt(path, data):
            return real(path, data + b"* torn\n" if path.name == "en-high__base.spice" and RID2 in path.parts[-2] else data)

        self.patch(rd, "write_bytes", corrupt)
        before = self.tree()
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE, "--source", SOURCE2])
        self.assertEqual(self.tree(), before)
        self.assertEqual(sorted(p.name for p in self.exp.iterdir()), ["netlist-snapshots", "records"])

    def test_a_publication_failure_removes_what_the_invocation_created(self):
        self.write_chain2()
        real, calls = rd.os.rename, []

        def flaky(src, dst):
            calls.append(dst)
            if len(calls) == 5:
                raise OSError("disk")
            return real(src, dst)

        self.patch(rd.os, "rename", flaky)
        before = self.tree()
        with self.assertRaises(OSError), contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE, "--source", SOURCE2])
        self.assertEqual(self.tree(), before)

    def test_the_record_time_is_utc_whatever_the_local_zone(self):
        import os, time
        old = os.environ.get("TZ")
        self.addCleanup(lambda: (os.environ.__setitem__("TZ", old) if old else os.environ.pop("TZ", None), time.tzset()))
        os.environ["TZ"] = "America/Los_Angeles"
        time.tzset()
        t = REAL_NOW()
        self.assertEqual(t.utcoffset(), timedelta(0))
        self.assertLess(abs((t - datetime.now(timezone.utc)).total_seconds()), 5)

    def test_an_unknown_source_refuses(self):
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", "20261010-200708-47b96e5"])
        self.assertIn("20261010-200708-47b96e5", str(cm.exception))

    def test_both_chains_are_written_by_one_invocation_each_in_its_own_second(self):
        self.write_chain2()
        before = self.tree()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = rd.main(["--source", SOURCE, "--source", SOURCE2])
        self.assertEqual((rc, out.getvalue().split()), (0, [RID, RID2]))
        js, md, snap = self.written()
        js2, md2, snap2 = (self.exp / "records" / f"{RID2}.json", self.exp / "records" / f"{RID2}.md", self.exp / "netlist-snapshots" / RID2)
        rec, rec2 = json.loads(js.read_text()), json.loads(js2.read_text())
        self.assertEqual((rec["supersedes"], rec["disposition"]["of_record"], rec["record_id"]), (SOURCE, SOURCE, RID))
        self.assertEqual((rec2["supersedes"], rec2["disposition"]["of_record"], rec2["record_id"]), (SOURCE2, SOURCE2, RID2))
        self.assertNotEqual(rec["timestamp"], rec2["timestamp"])
        self.assertEqual(rec2["summary"][COMBO]["points"][CORNER]["reused_from"], SOURCE2)
        self.assertEqual({g["reused_from"] for c, s in rec2["summary"].items() for g in s["points"].values()} - {SOURCE2}, {FIRST})
        self.assertEqual(md2.read_text(), rd.render_markdown(rec2))
        self.assertEqual(rec2["disposition"]["accepted_gap"]["original_job"], "klt-sim-old")  # read from chain 2's own predecessor line
        for name in (p.name for p in snap2.iterdir()):
            self.assertEqual((snap2 / name).read_bytes(), (self.exp / "netlist-snapshots" / SOURCE2 / name).read_bytes())
        self.assertEqual(set(self.tree()) - set(before),
                         {p.relative_to(self.root).as_posix() for p in (js, md, js2, md2, *snap.iterdir(), *snap2.iterdir())})

    def test_a_refusal_on_the_second_source_writes_neither(self):
        doc2 = self.write_chain2()
        (self.root / doc2["links"]["artifact_summary"]).unlink()
        before = self.tree()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE, "--source", SOURCE2])
        self.assertIn(SOURCE2, str(cm.exception))
        self.assertIn("artifact_summary", str(cm.exception))
        self.assertEqual(self.tree(), before)

    def test_a_source_named_twice_is_refused(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE, "--source", SOURCE])
        self.assertFalse(self.written()[0].exists())

    def test_an_aliased_spelling_of_a_disposed_source_refuses_and_writes_nothing(self):
        self.run_cmd()
        before = self.tree()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", f"./{SOURCE}"])
        self.assertIn(RID, str(cm.exception))
        self.assertEqual(self.tree(), before)
        self.assertEqual(rd.existing_dispositions(SOURCE), [RID])

    def test_an_aliased_source_is_recorded_under_its_canonical_id(self):
        rc, out = self.run_cmd()
        self.assertEqual(rc, 0)
        self.written()[0].unlink()
        self.written()[1].unlink()
        shutil.rmtree(self.written()[2])
        self.clock = iter([NOW] * 3)
        with contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", f"./{SOURCE}"])
        rec = json.loads(self.written()[0].read_text())
        self.assertEqual((rec["supersedes"], rec["disposition"]["of_record"]), (SOURCE, SOURCE))

    def test_two_spellings_of_one_source_in_one_invocation_are_refused(self):
        before = self.tree()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE, "--source", f"./{SOURCE}"])
        self.assertIn(SOURCE, str(cm.exception))
        self.assertEqual(self.tree(), before)

    def test_an_alias_beside_another_chain_is_refused_when_that_chain_is_disposed(self):
        self.write_chain2()
        self.run_cmd()
        before = self.tree()
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE2, "--source", f"./{SOURCE}"])
        self.assertEqual(self.tree(), before)

    def test_a_record_whose_id_is_not_its_file_name_refuses(self):
        self.doc["record_id"] = "somebody-else"
        self.write_json(self.exp / "records" / f"{SOURCE}.json", self.doc)
        before = self.tree()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE])
        self.assertIn("somebody-else", str(cm.exception))
        self.assertEqual(self.tree(), before)

    def test_overlapping_writers_leave_exactly_one_disposition(self):
        barrier = threading.Barrier(2)

        def author():
            # Both writers meet here when nothing serialises them (immediately after the duplicate check); a lock makes the
            # second one wait outside, so the first gives up the rendezvous after a second and carries on.
            try:
                barrier.wait(timeout=1)
            except threading.BrokenBarrierError:
                pass
            return "author@example"

        self.patch(rd.cr, "default_author", author)
        results = []

        def run():
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    results.append(("ok", rd.main(["--source", SOURCE])))
            except SystemExit as e:
                results.append(("refused", str(e)))

        threads = [threading.Thread(target=run) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(sorted(k for k, _ in results), ["ok", "refused"])
        self.assertEqual(len(rd.existing_dispositions(SOURCE)), 1)
        self.assertEqual(len(list((self.exp / "records").glob("*ruling-disposition.json"))), 1)
        self.assertEqual(len(list((self.exp / "records").glob("*ruling-disposition.md"))), 1)
        self.assertFalse(any(self.exp.glob(".stage-*")))

    def test_two_records_in_one_second_wait_for_the_clock_then_refuse_if_it_never_moves(self):
        self.write_chain2()
        self.patch(rd, NOW=lambda: NOW)
        self.patch(rd.time, "sleep", lambda s: None)
        self.patch(rd, "COLLISION_WAIT_S", 1.0)
        before = self.tree()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stdout(io.StringIO()):
            rd.main(["--source", SOURCE, "--source", SOURCE2])
        self.assertIn("same second", str(cm.exception))
        self.assertEqual(self.tree(), before)
        ticks = iter([NOW, NOW, NOW, NOW2])
        self.patch(rd, NOW=lambda: next(ticks))
        self.assertEqual(rd.tick(NOW).strftime("%Y%m%d-%H%M%S"), NOW2.strftime("%Y%m%d-%H%M%S"))  # one real tick past the bound's first try

    def test_dry_run_of_both_chains_prints_both_and_writes_nothing(self):
        self.write_chain2()
        before = self.tree()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = rd.main(["--source", SOURCE, "--source", SOURCE2, "--dry-run"])
        self.assertEqual(rc, 0)
        self.assertEqual(out.getvalue().count("# Record "), 2)
        self.assertIn(f"# Record {RID}\n", out.getvalue())
        self.assertIn(f"# Record {RID2}\n", out.getvalue())
        self.assertEqual(self.tree(), before)

    def test_dry_run_prints_the_record_and_writes_nothing(self):
        before = self.tree()
        rc, out = self.run_cmd("--dry-run")
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith(f"# Record {RID}\n"))
        self.assertEqual(self.tree(), before)


class CommittedCorpusTest(unittest.TestCase):
    """The two disposition records on disk, against the PR #716 records they dispose (the committed tree, nothing written)."""

    PR716 = ("20261220-105549-45a02052", "20261220-105553-45a02052")

    @classmethod
    def dispositions(cls):
        out = {}
        for js in sorted((REPO / "records").glob("*.json")):
            doc = json.loads(js.read_text())
            of = (doc.get("disposition") or {}).get("of_record")
            if of:
                out.setdefault(of, []).append(doc)
        return out

    def test_each_pr716_record_has_exactly_one_committed_disposition(self):
        found = self.dispositions()
        self.assertEqual(sorted(found), list(self.PR716))
        for of, docs in found.items():
            self.assertEqual(len(docs), 1, of)
            rec = docs[0]
            self.assertEqual((rec["supersedes"], rec["record_id"]), (of, Path(rec["links"]["json"]).stem))
            self.assertEqual(Path(rec["links"]["json"]).name, f"{rec['record_id']}.json")
            self.assertTrue((REPO / "records" / f"{rec['record_id']}.md").is_file())
            self.assertFalse(rec["git"]["dirty"], rec["git"])
            self.assertEqual(rec["acceptance"], "partial")
            self.assertIsNone(rec["klt"])

    def test_each_committed_disposition_is_its_source_carried_unchanged_and_compares_clean(self):
        for of, (rec,) in self.dispositions().items():
            with self.subTest(of):
                src = json.loads((REPO / "records" / f"{of}.json").read_text())
                self.assertEqual(rd.check_source(of, src), {"combos": 10, "corners": 450, "graded": 449, "ungraded": 1, "pass": 357, "fail": 92})
                self.assertEqual(rec["disposition"]["accounting"], rd.check_source(of, src))
                for key in ("windows", "variants", "six_points", "all_failures", "stability", "pdk", "dut", "reuse", "bounded_waveforms",
                            "matrix_context", "repeats_across_combos", "repeats_cross_scenario", "caveats", "n_graded_failures", "n_ungraded_corners"):
                    self.assertEqual(rec[key], src[key], key)
                combo, corner = rd.GAP["combo"], rd.GAP["corner"]
                # the source's summary with exactly the listed marks taken back out is the disposition's summary
                marks = rec["disposition"]["added_marks"]
                self.assertEqual(marks, [f"/summary/{combo}/reused_from", f"/summary/{combo}/points/{corner}/reused_from",
                                         f"/summary/{combo}/ungraded/{corner}/reused_from", "/ungraded_corners/0/reused_from"])
                stripped = json.loads(json.dumps(rec["summary"]))
                stripped[combo].pop("reused_from")
                stripped[combo]["points"][corner].pop("reused_from")
                stripped[combo]["ungraded"][corner].pop("reused_from")
                self.assertEqual(stripped, src["summary"])
                self.assertEqual(rec["summary"][combo]["points"][corner]["reused_from"], of)
                self.assertEqual(rec["ungraded_corners"][0]["reused_from"], of)
                gap = rec["disposition"]["accepted_gap"]
                self.assertEqual((gap["status"], gap["fleet_retry_job"], gap["recorded_as"]), ("nonconverged", rd.GAP["fleet_retry_job"], rd.RECORDED_AS))
                self.assertIn(rd.GAP["diagnostic"], gap["engine_diagnostic"])
                self.assertEqual(gap["corner"], corner)
                self.assertEqual((gap["waveform_end"]["n_rows"], round(gap["waveform_end"]["t_end"], 6)), (435686, 0.005595))
                c = cr.compare(cr.load(of), cr.load(rec["record_id"]), lambda a, b: None,
                               REPO / "netlist-snapshots" / of, REPO / "netlist-snapshots" / rec["record_id"])
                self.assertTrue(c["inputs_equivalent"] and c["dut_identical"], of)
                self.assertEqual((c["changes"], c["six_changed"], c["missing_decks"]), ([], [], []))
                self.assertTrue(all(r["missing"] == {"old": [], "new": []} for r in c["rows"].values()))
                md = (REPO / "records" / f"{rec['record_id']}.md").read_text()
                self.assertEqual(md, rd.render_markdown(rec))  # the .md twin is what its .json renders

    def test_each_committed_disposition_s_decks_are_its_source_s_decks(self):
        for of, (rec,) in self.dispositions().items():
            with self.subTest(of):
                snap = REPO / "netlist-snapshots" / rec["record_id"]
                src = REPO / "netlist-snapshots" / of
                self.assertEqual(sorted(p.name for p in snap.iterdir()), sorted(p.name for p in src.iterdir()))
                for deck in src.iterdir():
                    self.assertEqual((snap / deck.name).read_bytes(), deck.read_bytes(), deck.name)
                    self.assertEqual(hashlib.sha256(deck.read_bytes()).hexdigest(), rec["disposition"]["decks"][deck.name[:-6]])


if __name__ == "__main__":
    unittest.main()
