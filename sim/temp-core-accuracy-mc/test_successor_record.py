#!/usr/bin/env python3
"""The successor record: whose decks it ran, what it is to the record it replaces, and the PDK its runners stamped.

A record minted with `--supersedes` used to say three things that were not so, or said nothing (issue #682):

  * `record` rendered ONE literal for every superseding record -- "a re-grade of the same fleet outputs; no
    new simulation was run" -- so a record that had just re-run the grid on the fleet under a new PDK said
    of itself that nothing had been simulated.  The paragraph is now derived from both records' own
    `.json` twins: the same `run_id` is a re-grade, anything else is a new run whose inputs are set
    beside the predecessor's, equal or DIFFERS, never assumed kept.
  * the variant-compare record stated the client's pin as the PDK both decks ran "under" and disclosed
    only a client-scope library hash.  It now records each fleet runner's own PDK stamp, its coverage and
    its verdict against the pin, in the Markdown PDK line and in a machine-readable `pdk` block -- which
    `record`'s twin gains too, since its Markdown sentence already pointed at `pdk.fleet_matches_pin`.
  * a re-run could only build its decks from the live `design/netlist/` sources, so re-running a record
    whose circuit had since changed silently mixed the circuit revision into the comparison.
    `run --netlist-snapshot <record-id>` ships that record's own committed decks instead, byte for byte,
    and `record` / `compare` verify the run directory against the commit before attributing the decks.

Stdlib only: no SPICE, no PDK, no fleet, nothing written into the repo.  The committed-deck reads go
through real `git cat-file` against a throwaway repository under a temp dir, so `committed_text()` is
exercised against the commit, not a stub.

Run: python3 -I sim/temp-core-accuracy-mc/test_successor_record.py
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_accuracy_mc as ram  # noqa: E402
from test_none_control import curve, graded, read_committed_term  # noqa: E402
from test_record_provenance import PIN, _FixedDatetime, _StubStore  # noqa: E402

OLD = "20261011-165907-abcdef12"
GRAND = "20261011-165400-abcdef12"
OTHER = "20261107-235128-abcdef12"
SHA = "ab" * 20
NOW = "20261116-120000"
RID = f"{NOW}-{SHA}"
ON_PIN = "open_pdks " + PIN["open_pdks_commit"]
OFF_PIN = "open_pdks " + "c" * 40
PROC = ["tt", "ss", "ff", "sf", "fs"]
LIB = "libs.tech/combined/sky130.lib.spice"


class _Store(_StubStore):
    """The provenance tests' no-op store, plus `store_or_exit`: a record that staged sample CSVs commits a manifest."""

    def store_or_exit(self, bench, run_id, stage_dir):
        manifest = self.manifest_path(bench, run_id)
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text("{}\n")
        summary = manifest.with_name(f"{bench}-{run_id}.summary.md")
        summary.write_text("# summary\n")
        return manifest, summary


class _Pdk:
    """What `cr.resolve_pdk()` returns: the host install, with the pin it is compared against."""

    variant = "sky130A"
    installed_commit = PIN["open_pdks_commit"]
    matches_pin = True
    pin = PIN
    root = Path("/tmp/pdk-root")


def git(bench: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(bench), *args], check=True, capture_output=True)


def repo(bench: Path) -> Path:
    """A real, empty git repository at `bench` -- the experiment's `sim/<slug>/` tree lives under it."""
    (bench / "sim" / ram.SLUG).mkdir(parents=True)
    git(bench, "init")
    git(bench, "config", "user.email", "test@example.invalid")
    git(bench, "config", "user.name", "test")
    return bench / "sim" / ram.SLUG


def commit(bench: Path) -> None:
    git(bench, "add", "-A")
    git(bench, "commit", "-m", "evidence", "--allow-empty")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def deck(term: str, proc: str | None, marker: str = OLD) -> str:
    """A stand-in deck: its bytes say which record's snapshot it came from."""
    return f"* deck {ram.snapshot_tag(term, proc)} of {marker}\nXBIAS VDD 0 IBIAS VREF BIAS_OK bias_core\n.end\n"


def snapshot(bench: Path, record_id: str, terms, marker: str | None = None, variant: str = "baseline", nested: bool = False) -> None:
    """Committed decks of one record for every unit of `terms`: a `record` snapshot is flat
    (`netlist-snapshots/<record-id>/<tag>.spice`); `nested=True` is the `compare` layout, each deck under
    its own name (`<record-id>/<variant>/<tag>.spice`, `baseline` included)."""
    root = bench / "sim" / ram.SLUG / "netlist-snapshots" / record_id
    if nested or variant != "baseline":
        root = root / variant
    for term, proc in ram.run_units(terms):
        write(root / f"{ram.snapshot_tag(term, proc)}.spice", deck(term, proc, marker or record_id))


def twin(bench: Path, record_id: str, **fields) -> None:
    """A committed `.json` twin carrying just the fields the successor paragraph reads."""
    rec = {"record_id": record_id, "run_id": f"run-of-{record_id}", "n_per_corner": 30, "seed": 20261010,
           "git": {"sha": "0" * 7, "branch": "main", "dirty": False}, "supersedes": None,
           "guards": {k: list(v) for k, v in ram.GUARDS.items() if k != ram.BRANCH_GUARD},
           "groups": ram.GROUPS, "per_corner": {}, "fleet": {}, **fields}
    write(bench / "sim" / ram.SLUG / "records" / f"{record_id}.json", json.dumps(rec) + "\n")


def prod_request(term, proc, n=3, seed=20261010):
    """The request `run` writes for a unit: base seed plus the process section's index in PROCS (`monte_carlo` absent for nominal)."""
    return json.dumps(ram.build_request(term, "batch", n, seed + (ram.PROCS.index(proc) if proc else 0),
                                        ([proc], ram.SUPPLIES) if proc else None)) + "\n"


def fleet_jobs(prefix: str, n: int = 2) -> dict:
    """A twin's `fleet` block holding `n` jobs under the `nominal` unit, ids `<prefix>-<i>`."""
    return {"nominal": {"engine_version": "46", "jobs": {f"u{i}": {"job_id": f"{prefix}-{i}"} for i in range(n)}}}


def off_branch():
    """A guard-failing sample: PTAT does not increase from -40 to 27 C, so the operating-point guards reject it."""
    v = curve()
    v["ptat_p27"] = v["ptat_m40"] - 0.05
    return v


def report(proc: str, supply: float, samples, stamp: str = ON_PIN, job: str = "klt-sim-1", engine: str = "47",
           offsets: dict | None = None, invalid=()) -> dict:
    """One fleet job's `report.json`: every sample a guard-passing curve (offset from it by `offsets[sample]` volts),
    the samples in `invalid` draws the guards reject, the runner's own PDK stamp under `remote`."""
    corners = []
    for smp in samples:
        cid = f"{proc}_mm/{supply}V/x/mc{smp}" if smp is not None else f"{proc}/{supply}V/x"
        vals = off_branch() if smp in invalid else curve((offsets or {}).get(smp, 0.0))
        corners.append({"corner_id": cid, "status": "ok",
                        "measurements": [{"name": k, "value": v} for k, v in vals.items()]})
    return {"status": "ok", "corners": corners,
            "environment": {"engine": "ngspice", "engine_version": engine,
                            "models_lib_sha256": "ab" * 32, "models_lib_sha256_scope": "client",
                            "remote": {"job_id": job, "instance_type": "m6i.4xlarge", "lifecycle": "spot",
                                       "runner_klt_version": "0.10.0", "elapsed_seconds": 1, "state": "done",
                                       "models_lib_comparison": {"status": "match"} if stamp == ON_PIN else {"status": "mismatch"},
                                       "runner_models_lib_sha256": "ab" * 32 if stamp == ON_PIN else "cd" * 32,
                                       "worker_environment": {"pdk": {"variant": "sky130A", "stamp_text": stamp,
                                                                      "stamp_scope": "executed"}}}}}


def nominal_report(stamp: str = ON_PIN, job: str = "klt-sim-a") -> dict:
    """The one nominal request: every process section's corner in one report, no Monte Carlo sample."""
    corners = [{"corner_id": f"{p}/3.30V/x", "status": "ok",
                "measurements": [{"name": k, "value": v} for k, v in curve().items()]} for p in PROC]
    rep = report("tt", 3.3, [None], stamp=stamp, job=job)
    rep["corners"] = corners
    return rep


def run_json(archived: dict | None) -> dict:
    return {"run_id": "run1", "variant": "baseline", "klt_client": "klt test", "klt_sim_backend_env": "batch",
            "n": 3, "seed": 20261010, "git": {"sha": SHA, "branch": "main", "dirty": False},
            "archived_netlist": archived}


class _Bench(unittest.TestCase):
    """A temp git repo standing in for the repo, with every module global the record writers read repointed at it."""

    def _patch(self, target, name, obj):
        self.addCleanup(setattr, target, name, getattr(target, name))
        setattr(target, name, obj)

    def bench(self, live_root: bool = False) -> Path:
        b = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, b, ignore_errors=True)
        rec_dir = repo(b)
        (rec_dir / "records").mkdir()
        self._patch(ram, "SIM_DIR", b / "sim")
        self._patch(ram, "BUILD", b / "build")
        self._patch(ram, "evidence_store", _Store(b / "store"))
        self._patch(ram, "datetime", _FixedDatetime)
        self._patch(ram.cr, "git_state", lambda: {"sha": SHA, "branch": "main", "dirty": False})
        self._patch(ram.cr, "load_pin", lambda: PIN)
        self._patch(ram.cr, "resolve_pdk", lambda _pin: _Pdk())
        self._patch(ram.sim_common, "klt_version", lambda: "klt test")
        if not live_root:
            self._patch(ram, "REPO_ROOT", b)
            self._patch(ram.cr, "REPO_ROOT", b)
        return b

    def record(self, **kw):
        ns = argparse.Namespace(**{"run_id": "run1", "allow_dirty": False, "supersedes": None, **kw})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = ram.cmd_record(ns)
        return rc, buf.getvalue()

    def compare(self, **kw):
        ns = argparse.Namespace(**{"run_id": "run1", "variant": "mirror-degen", "allow_dirty": True, "supersedes": None, **kw})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = ram.cmd_compare(ns)
        return rc, buf.getvalue()

    def compare_run(self, reports=None):
        """The stub fleet output of one baseline + `mirror-degen` run pair under `build/run1`: each deck's `run.json`
        and, for every unit, deck, request and `report.json` (two flat guard-passing draws per Monte Carlo unit).
        `reports` replaces individual units' reports: `{(deck, term, proc): report}`."""
        run = self.b / "build" / "run1"
        for name, d in (("baseline", run), ("mirror-degen", run / "mirror-degen")):
            write(d / "run.json", json.dumps({**run_json({"snapshot_record": OLD}), "variant": name}) + "\n")
            for term, proc in ram.run_units(ram.CMP_TERMS):
                u = ram.unit_dir(d, term, proc)
                write(u / "netlist.spice", deck(term, proc))
                write(u / "request.json", prod_request(term, proc))
                rep = (reports or {}).get((name, term, proc)) or (nominal_report(job=f"klt-sim-{name}-{term}") if proc is None
                                                                 else report(proc, 3.3, [0, 1], job=f"klt-sim-{name}-{term}-{proc}"))
                write(u / "report.json", json.dumps(rep) + "\n")
        return run

    def compare_bench(self, reports=None):
        """Everything `compare --supersedes OLD` reads: both superseded records' twins, `OLD`'s committed decks in both
        variants, and one run pair's stub fleet output (`compare_run`, which takes the `reports` overrides)."""
        self.b = self.bench()
        twin(self.b, GRAND)
        twin(self.b, OLD, variant="mirror-degen", dimensions={"degen_W": 2, "degen_L": 660, "mirror_W_new": 32},
             guard_counts={n: {"none": {}, "mirror": {}} for n in ("baseline", "mirror-degen")},
             per_corner={f"{p}_3.30V": {"untrimmed": {"baseline": 1.0}} for p in PROC})
        snapshot(self.b, OLD, ram.CMP_TERMS, variant="baseline", nested=True)
        snapshot(self.b, OLD, ram.CMP_TERMS, variant="mirror-degen", nested=True)
        commit(self.b)
        self.compare_run(reports)

    def twins(self):
        return (self.b / "sim" / ram.SLUG / "records" / f"{RID}.json", self.b / "sim" / ram.SLUG / "records" / f"{RID}.md")


def refuse(fn, *needles: str) -> str:
    """Run `fn`, assert it refused with a SystemExit naming every `needles`, and return the message."""
    try:
        fn()
    except SystemExit as exc:
        msg = str(exc)
        for n in needles:
            assert n in msg, f"{n!r} not in refusal {msg!r}"
        return msg
    raise AssertionError("did not refuse")


def strict(txt: str):
    """Parse `txt` as JSON, refusing the bare `NaN` / `Infinity` tokens Python's `json` accepts by default."""
    def bad(c):
        raise ValueError(c)
    return json.loads(txt, parse_constant=bad)


class ArchivedDeckTest(_Bench):
    """`archived_deck()` reads a prior record's deck from the commit, and only from the commit."""

    def test_each_unit_gets_its_own_committed_deck(self):
        b = self.bench()
        twin(b, OLD)
        snapshot(b, OLD, ["nominal", "none"])
        commit(b)
        self.assertEqual(ram.archived_deck(OLD, "nominal", None), deck("nominal", None))
        self.assertEqual(ram.archived_deck(OLD, "none", "fs"), deck("none", "fs"))

    def test_a_variant_deck_comes_from_the_variant_subdirectory(self):
        b = self.bench()
        twin(b, OLD)
        snapshot(b, OLD, ["mirror"], variant="mirror-degen", nested=True)
        snapshot(b, OLD, ["mirror"], variant="baseline", nested=True)
        commit(b)
        self.assertEqual(ram.archived_deck(OLD, "mirror", "tt", "mirror-degen"), deck("mirror", "tt"))
        self.assertEqual(ram.archived_deck(OLD, "mirror", "tt"), deck("mirror", "tt"))

    def test_a_compare_snapshot_keeps_its_baseline_deck_under_baseline(self):
        b = self.bench()
        twin(b, OLD)
        snapshot(b, OLD, ["none"], variant="baseline", nested=True)
        commit(b)
        self.assertEqual(ram.archived_deck(OLD, "none", "ss"), deck("none", "ss"))

    def test_a_deck_committed_in_both_layouts_is_refused_rather_than_chosen(self):
        b = self.bench()
        twin(b, OLD)
        snapshot(b, OLD, ["none"])
        snapshot(b, OLD, ["none"], variant="baseline", nested=True)
        commit(b)
        refuse(lambda: ram.archived_deck(OLD, "none", "ss"), "committed twice", "refusing to choose")

    def test_a_record_the_tree_does_not_hold_owns_no_decks(self):
        b = self.bench()
        snapshot(b, OLD, ["nominal"])
        write(b / "sim" / ram.SLUG / "records" / f"{OLD}.json", "{}")
        commit(b)
        refuse(lambda: ram.archived_deck(OTHER, "nominal", None), "no committed record", f"records/{OTHER}.json")

    def test_a_deck_only_in_the_working_copy_is_not_evidence(self):
        b = self.bench()
        twin(b, OLD)
        snapshot(b, OLD, ["nominal"])
        commit(b)
        write(b / "sim" / ram.SLUG / "netlist-snapshots" / OLD / "none.tt.spice", deck("none", "tt"))
        refuse(lambda: ram.archived_deck(OLD, "none", "tt"), "no committed deck for none.tt", "none.tt.spice")

    def test_a_working_copy_that_drifted_from_the_commit_is_refused(self):
        b = self.bench()
        twin(b, OLD)
        snapshot(b, OLD, ["nominal"])
        commit(b)
        p = b / "sim" / ram.SLUG / "netlist-snapshots" / OLD / "nominal.spice"
        p.write_text(p.read_text() + "* edited after the fact\n")
        refuse(lambda: ram.archived_deck(OLD, "nominal", None), "differs from its committed copy at HEAD")


class RunDeckSourceTest(_Bench):
    """`run --netlist-snapshot`: every submitted deck is the snapshot's bytes, settled before anything is submitted."""

    TERMS = ["nominal", "none"]

    def setUp(self):
        self.submitted = []

        def fake_submit(d, netlist, request, msg, label, **kw):
            self.submitted.append((d.relative_to(self.b).as_posix(), netlist))
            d.mkdir(parents=True, exist_ok=True)
            (d / "netlist.spice").write_text(netlist)
            return {"exit": 0, "status": "pass"}

        self._patch(ram.sim_common, "submit_prepared", fake_submit)
        self._patch(ram.sim_common, "refuse_unsubmittable", lambda gi, allow_dirty, **kw: None)
        self._patch(ram.evidence_store, "preflight_or_exit", lambda: None)

    def archived(self, live_root: bool = False) -> Path:
        """A repo holding one committed snapshot record with every deck of `TERMS`."""
        b = self.bench(live_root=live_root)
        twin(b, OLD)
        snapshot(b, OLD, self.TERMS)
        commit(b)
        self.b = b
        return b

    def run_cmd(self, **kw):
        ns = argparse.Namespace(**{"run_id": "run1", "resume": False, "term": None, "n": 3, "seed": 20261010, "jobs": 2,
                                    "allow_dirty": False, "variant": "baseline", "wait_for_capacity": 600.0,
                                    "netlist_snapshot": None, "phase": None, **kw})
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = ram.cmd_run(ns)
        return rc, buf.getvalue()

    def test_every_submitted_deck_is_the_committed_snapshot_byte_for_byte(self):
        b = self.archived()
        self.run_cmd(term=self.TERMS, netlist_snapshot=OLD)
        units = ram.run_units(self.TERMS)
        self.assertEqual(sorted(p for p, _ in self.submitted),
                         sorted(ram.unit_dir(Path("build/run1"), t, p).as_posix() for t, p in units))
        self.assertEqual({text for _, text in self.submitted}, {deck(t, p) for t, p in units})
        meta = json.loads((b / "build" / "run1" / "run.json").read_text())
        self.assertEqual(meta["archived_netlist"], {"snapshot_record": OLD})

    def test_a_missing_deck_refuses_before_any_submit_and_before_the_run_directory_exists(self):
        b = self.archived()
        refuse(lambda: self.run_cmd(term=["nominal", "none", "all"], netlist_snapshot=OLD), "no committed deck for all.tt", "all.tt.spice")
        self.assertEqual(self.submitted, [])
        self.assertFalse((b / "build" / "run1").exists())

    def test_without_the_flag_the_decks_are_built_from_the_live_sources(self):
        b = self.archived(live_root=True)
        self.run_cmd(term=["nominal"])
        self.assertEqual(len(self.submitted), 1)
        self.assertEqual(self.submitted[0][1], ram.build_netlist("nominal"))
        meta = json.loads((b / "build" / "run1" / "run.json").read_text())
        self.assertIsNone(meta["archived_netlist"])

    def test_a_resume_may_not_change_the_deck_source_of_the_run(self):
        b = self.archived(live_root=True)
        write(b / "build" / "run1" / "run.json", json.dumps(run_json({"snapshot_record": OLD})) + "\n")
        refuse(lambda: self.run_cmd(term=self.TERMS, resume=True), "would mix two deck sources in one run", OLD)
        self.assertEqual(self.submitted, [])

    def test_a_resume_with_the_same_snapshot_proceeds(self):
        b = self.archived()
        write(b / "build" / "run1" / "run.json", json.dumps(run_json({"snapshot_record": OLD})) + "\n")
        self.run_cmd(term=self.TERMS, resume=True, netlist_snapshot=OLD)
        meta = json.loads((b / "build" / "run1" / "run.json").read_text())
        self.assertEqual(len(meta["resumes"]), 1)
        self.assertEqual(meta["resumes"][0]["archived_netlist"], {"snapshot_record": OLD})

    def test_a_resume_with_other_settings_is_refused_before_anything_is_written(self):
        b = self.archived()
        path = b / "build" / "run1" / "run.json"
        write(path, json.dumps(run_json({"snapshot_record": OLD})) + "\n")
        before = path.read_text()
        refuse(lambda: self.run_cmd(term=self.TERMS, resume=True, netlist_snapshot=OLD, n=30),
               "would mix Monte Carlo settings in one run", "N=3")
        self.assertEqual(self.submitted, [])
        self.assertEqual(path.read_text(), before)

    def test_a_resume_with_the_original_settings_stays_gradable(self):
        b = self.archived()
        path = b / "build" / "run1" / "run.json"
        write(path, json.dumps(run_json({"snapshot_record": OLD})) + "\n")
        self.run_cmd(term=self.TERMS, resume=True, netlist_snapshot=OLD)
        meta = json.loads(path.read_text())
        self.assertEqual(ram.submitted_mc_settings(meta), {(3, 20261010)})


class RecordDeckSourceTest(_Bench):
    """`record`: the twin and the Markdown say whose decks ran, and only when the run directory proves it."""

    TERMS = ["nominal", "none"]

    def setUp(self):
        self.b = self.bench()
        twin(self.b, OLD, supersedes=GRAND)
        twin(self.b, GRAND)
        snapshot(self.b, OLD, self.TERMS)
        commit(self.b)
        self.run = self.b / "build" / "run1"
        write(self.run / "run.json", json.dumps(run_json({"snapshot_record": OLD})) + "\n")
        for term, proc in ram.run_units(self.TERMS):
            write(ram.unit_dir(self.run, term, proc) / "netlist.spice", deck(term, proc))
            write(ram.unit_dir(self.run, term, proc) / "request.json", prod_request(term, proc))

    def records(self):
        return self.b / "sim" / ram.SLUG / "records" / f"{RID}.json", self.b / "sim" / ram.SLUG / "records" / f"{RID}.md"

    def test_the_record_names_the_snapshot_it_ran_and_links_it(self):
        rc, out = self.record(supersedes=OLD)
        self.assertEqual((rc, out.strip()), (0, RID))
        js, md = self.records()
        rec = json.loads(js.read_text())
        self.assertEqual(rec["archived_netlist"], {
            "snapshot": f"sim/{ram.SLUG}/netlist-snapshots/{OLD}/", "snapshot_record": OLD, "decks_verified": 6,
            "live_source_not_used": ram.LIVE_DECK_SOURCE})
        self.assertEqual(rec["links"]["archived_netlist"], rec["archived_netlist"]["snapshot"])
        self.assertEqual(rec["supersedes"], OLD)
        text = md.read_text()
        line = next(ln for ln in text.splitlines() if ln.startswith("- **Netlist source**:"))
        self.assertIn(f"archived netlist snapshot `sim/{ram.SLUG}/netlist-snapshots/{OLD}/` (record `{OLD}`)", line)
        self.assertIn("6 decks", line)
        self.assertIn(f"were not read for this record", line)
        self.assertIn(f"- archived netlist snapshot run (the superseded record's own decks): `sim/{ram.SLUG}/netlist-snapshots/{OLD}/`", text)
        for term, proc in ram.run_units(self.TERMS):
            self.assertEqual((self.b / "sim" / ram.SLUG / "netlist-snapshots" / RID / f"{ram.snapshot_tag(term, proc)}.spice").read_text(),
                             deck(term, proc))

    def test_a_run_deck_that_is_not_the_snapshot_refuses_before_any_record_is_written(self):
        (self.run / "none" / "tt" / "netlist.spice").write_text(deck("none", "tt", OTHER))
        refuse(lambda: self.record(supersedes=OLD), "run deck", "none/tt/netlist.spice", OLD)
        js, md = self.records()
        self.assertFalse(js.exists() or md.exists())

    def test_the_record_succeeds_the_record_whose_decks_ran_and_no_other(self):
        refuse(lambda: self.record(supersedes=GRAND), "--supersedes must name that record", repr(GRAND), OLD)
        js, _ = self.records()
        self.assertFalse(js.exists())

    def test_a_supersedes_naming_no_committed_record_refuses(self):
        refuse(lambda: self.record(supersedes=OTHER), "no committed record", f"records/{OTHER}.json")
        js, _ = self.records()
        self.assertFalse(js.exists())


class SuccessorParagraphTest(_Bench):
    """The `Supersedes` paragraph is read off the two records' twins, never stated by a literal."""

    def record(self, old: dict | None, fleet: dict | None = None, **over):
        rec = {"record_id": RID, "run_id": "run1", "supersedes": OLD if old is not None else None,
               "superseded": ram.successor_summary(Path("."), old, "run1", fleet or fleet_jobs("new")) if old is not None else None,
               "n_per_corner": 30, "seed": 20261010, "guards": {k: list(v) for k, v in ram.GUARDS.items()},
               "groups": ram.GROUPS, "graded_at_git": {"sha": SHA}, "pdk": {"fleet_engine": "ngspice-47"},
               "per_corner": {t: {f"{p}_3.30V": {"n_valid": 1} for p in PROC} for t in ["none", *ram.TERMS, "all"]}, **over}
        return ram.render_successor_paragraph(rec, ram.record_inputs(rec), 36)

    def old(self, run_id="old-run", jobs="old", **fields):
        base = {"record_id": OLD, "run_id": run_id, "n_per_corner": 30, "seed": 20261010, "supersedes": None,
                "guards": {k: list(v) for k, v in ram.GUARDS.items() if k != ram.BRANCH_GUARD}, "groups": ram.GROUPS,
                "per_corner": {t: {f"{p}_3.30V": {} for p in PROC} for t in ["none", *ram.TERMS, "all"]},
                "fleet": fleet_jobs(jobs)}
        return {**base, **fields}

    def test_no_predecessor_renders_no_paragraph(self):
        self.assertEqual(self.record(None), "")

    def test_the_same_run_id_is_a_regrade_and_says_nothing_was_simulated(self):
        text = self.record(self.old("run1", jobs="new"))
        self.assertIn("**Supersedes `" + OLD + "`** (that record is left untouched; records are append-only). This is a **re-grade of the same fleet outputs**", text)
        self.assertIn("**no new simulation was run**", text)
        self.assertNotIn("new fleet run", text)

    def test_a_regrade_of_a_record_that_already_had_the_branch_guard_blames_the_analysis_code(self):
        text = self.record(self.old("run1", jobs="new", guards={k: list(v) for k, v in ram.GUARDS.items()}))
        self.assertIn("re-grade of the same fleet outputs", text)
        self.assertNotIn("branch-consistency guard above was added", text)
        self.assertIn("The only change is the analysis code", text)

    def test_a_different_run_id_is_a_new_run_and_never_says_nothing_was_simulated(self):
        text = self.record(self.old("old-run"))
        self.assertIn("**new fleet run**, not a re-grade: run id `run1` against the superseded record's `old-run`, 36 fleet job ids", text)
        self.assertNotIn("no new simulation was run", text)
        self.assertNotIn("re-grade of the same fleet outputs", text)

    def test_a_resume_that_added_a_job_under_the_same_run_id_is_not_a_regrade(self):
        # same run id, one more fleet job in the successor: the id alone said "the same 22 fleet job ids, no new simulation"
        o = self.old("run1", jobs="old")
        text = self.record(o, fleet=fleet_jobs("old", 3))
        self.assertNotIn("no new simulation was run", text)
        self.assertNotIn("re-grade of the same fleet outputs", text)
        self.assertIn("not established to be a re-grade", text)
        self.assertIn("2 of them also the superseded record's and 1 not", text)

    def test_a_predecessor_twin_without_job_ids_reports_incomplete_identity_evidence(self):
        o = self.old("run1")
        o["fleet"] = {"nominal": {"engine_version": "46"}}
        text = self.record(o)
        self.assertNotIn("no new simulation was run", text)
        self.assertIn("job-id evidence is incomplete", text)

    def test_the_same_job_id_under_another_unit_is_a_different_job(self):
        a = {"nominal": {"jobs": {"all": {"job_id": "j1"}}}}
        b = {"none": {"jobs": {"all": {"job_id": "j1"}}}}
        self.assertEqual(ram.job_relation(a, b)["relation"], "disjoint")
        self.assertEqual(ram.job_relation(a, a)["relation"], "same")

    def test_the_guard_history_wording_is_the_two_calculations_not_a_predecessor_claim(self):
        src = Path(ram.__file__).read_text()
        self.assertNotIn("superseded guard set", src)
        self.assertNotIn("passed every guard of the superseded record", src)
        self.assertIn("branch-consistency guard disabled", src)
        self.assertIn("branch-consistency guard enabled", src)

    def test_every_input_is_compared_with_the_predecessor_s_own(self):
        text = self.record(self.old())
        for kept in ("N = 30 samples per corner (superseded record: 30, equal)", "seed 20261010 (superseded record: 20261010, equal)",
                     "the term list and corner grid (7 terms x 5 corners) (superseded record: 7 terms x 5 corners, equal)",
                     "the operating-point guards (ptat_V,ctat_V,isup_A,na_nb_abs_diff_V,na_nb_T_spread_V) (superseded record: ptat_V,ctat_V,isup_A,na_nb_abs_diff_V, DIFFERS)",
                     "the term device groups (superseded record: pnp,amp,res,mirror, equal)",
                     "fleet engine, a difference and not an input: superseded record ngspice-46, this run ngspice-47",
                     "It was minted so that the superseded measurement stands on the `sim/pdk.json` pin in force at run time"):
            self.assertIn(kept, text)
        self.assertIn("on the `sim/pdk.json` pin in force at run time", text)

    def test_a_changed_input_is_named_as_changed_with_both_values(self):
        text = self.record(self.old(n_per_corner=100, seed=7, guards={**{k: list(v) for k, v in ram.GUARDS.items() if k != ram.BRANCH_GUARD}, "isup_A": [1e-8, 4e-5]}))
        self.assertIn("N = 30 samples per corner (superseded record: 100, DIFFERS)", text)
        self.assertIn("seed 20261010 (superseded record: 7, DIFFERS)", text)
        self.assertIn("the operating-point guards (ptat_V,ctat_V,isup_A,na_nb_abs_diff_V,na_nb_T_spread_V) (superseded record: ptat_V,ctat_V,isup_A,na_nb_abs_diff_V, DIFFERS)", text)

    def test_a_regrade_chain_is_mapped_through_both_earlier_records(self):
        b = self.bench()
        twin(b, GRAND, run_id="old-run", fleet=fleet_jobs("old"))
        twin(b, OLD, run_id="old-run", supersedes=GRAND, fleet=fleet_jobs("old"))
        commit(b)
        old = ram.read_record_twin(b / "sim" / ram.SLUG, OLD)
        self.assertEqual(ram.successor_summary(b / "sim" / ram.SLUG, old, "run1", fleet_jobs("new"))["chain"],
                         {"record_id": GRAND, "run_id": "old-run", "same_fleet_outputs": True,
                          "job_relation": {"relation": "same", "shared": 2, "new_only": 0, "old_only": 0}})
        rec = {"record_id": RID, "run_id": "run1", "supersedes": OLD, "superseded": ram.successor_summary(b / "sim" / ram.SLUG, old, "run1", fleet_jobs("new"))}
        text = ram.render_successor_paragraph(rec, [], 36)
        self.assertIn(f"the superseded record is itself a re-grade of `{GRAND}` (both run id `old-run`), so this run is the successor of both", text)
        self.assertIn(f"`{GRAND}` -> `{OLD}` -> `{RID}`", text)

    def test_a_predecessor_from_another_run_is_not_claimed_as_covered(self):
        b = self.bench()
        twin(b, GRAND, run_id="run-of-grand")
        twin(b, OLD, supersedes=GRAND)
        commit(b)
        old = ram.read_record_twin(b / "sim" / ram.SLUG, OLD)
        rec = {"record_id": RID, "run_id": "run1", "supersedes": OLD, "superseded": ram.successor_summary(b / "sim" / ram.SLUG, old, "run1", fleet_jobs("new"))}
        text = ram.render_successor_paragraph(rec, [], 36)
        self.assertIn(f"The superseded record supersedes `{GRAND}` in turn (run id `run-of-grand`), a different run; this record stands behind `{OLD}` only.", text)
        self.assertNotIn("successor of both", text)

    def test_an_unestablished_chain_link_is_not_called_a_different_run(self):
        b = self.bench()
        twin(b, GRAND, run_id="same-run")  # no recorded job ids
        twin(b, OLD, run_id="same-run", supersedes=GRAND)
        commit(b)
        old = ram.read_record_twin(b / "sim" / ram.SLUG, OLD)
        summ = ram.successor_summary(b / "sim" / ram.SLUG, old, "run1", fleet_jobs("new"))
        self.assertEqual(summ["chain"]["job_relation"]["relation"], "unknown")
        text = ram.render_successor_paragraph({"record_id": RID, "run_id": "run1", "supersedes": OLD, "superseded": summ}, [], 36)
        self.assertIn("job-id evidence for that link is incomplete", text)
        self.assertNotIn(", a different run", text)
        self.assertNotIn("successor of both", text)

    def test_a_legacy_none_predecessor_encoding_reads_as_no_predecessor(self):
        b = self.bench()
        twin(b, OLD, supersedes="(none)")
        commit(b)
        old = ram.read_record_twin(b / "sim" / ram.SLUG, OLD)
        summ = ram.successor_summary(b / "sim" / ram.SLUG, old, "run1", fleet_jobs("new"))
        self.assertIsNone(summ["supersedes"])
        self.assertIsNone(summ["chain"])


class RecordPdkBlockTest(_Bench):
    """The `.json` twin carries what the PDK and Tools lines state: the host's install and each runner's stamp."""

    def setUp(self):
        self._patch(ram, "transient_crosscheck", lambda ent: None)

    def test_the_twin_carries_host_and_fleet_halves_with_the_verdict(self):
        b = self.bench()
        run = b / "build" / "run1"
        write(run / "run.json", json.dumps(run_json(None)) + "\n")
        write(run / "nominal" / "report.json", json.dumps(nominal_report()) + "\n")
        for p in PROC:
            write(run / "none" / p / "report.json", json.dumps(report(p, 3.3, [0], job=f"klt-sim-{p}")) + "\n")
        rc, out = self.record()
        self.assertEqual((rc, out.strip()), (0, RID))
        pdk = json.loads((b / "sim" / ram.SLUG / "records" / f"{RID}.json").read_text())["pdk"]
        self.assertEqual(pdk, {"variant": "sky130A", "installed_commit": PIN["open_pdks_commit"], "matches_pin": True,
                               "pinned_commit": PIN["open_pdks_commit"], "root": "/tmp/pdk-root", "ngspice_lib": LIB,
                               "fleet_pdk": ON_PIN, "fleet_pdk_jobs": 6, "fleet_pdk_reporting": 6, "fleet_matches_pin": "match",
                               "fleet_engine": "ngspice-47", "fleet_engine_jobs": 6, "fleet_engine_reporting": 6,
                               "fleet_models_lib_comparison": "match", "fleet_models_lib_jobs": 6,
                               "fleet_models_lib_reporting": 6, "fleet_runner_models_lib_sha256": "ab" * 32,
                               "fleet_runner_models_lib_hash_reporting": 6})
        md = (b / "sim" / ram.SLUG / "records" / f"{RID}.md").read_text()
        pdk_line = next(ln for ln in md.splitlines() if ln.startswith("- **PDK**:"))
        self.assertIn("6 of 6 fleet jobs reported the runner's own hash of the model library it loaded; klt's runner-vs-client library comparison was reported on 6 of 6 fleet jobs: `match`", pdk_line)
        self.assertNotIn("the only model-library hash a klt report carries", pdk_line)
        self.assertNotIn("no evidence on the runner's model library", pdk_line)

    def test_each_fleet_job_keeps_its_own_runner_stamp_in_the_twin(self):
        b = self.bench()
        run = b / "build" / "run1"
        write(run / "run.json", json.dumps(run_json(None)) + "\n")
        write(run / "nominal" / "report.json", json.dumps(nominal_report(job="klt-sim-a")) + "\n")
        self.record()
        rec = json.loads((b / "sim" / ram.SLUG / "records" / f"{RID}.json").read_text())
        job = rec["fleet"]["nominal"]["jobs"]["all"]
        self.assertEqual({k: job[k] for k in ("job_id", "region", "runner_klt_version", "state")},
                         {"job_id": "klt-sim-a", "region": None, "runner_klt_version": "0.10.0", "state": "done"})
        self.assertEqual(job["runner_pdk"], {"variant": "sky130A", "stamp_text": ON_PIN, "stamp_scope": "executed"})
        self.assertEqual((job["models_lib_comparison"], job["runner_models_lib_sha256"]), ({"status": "match"}, "ab" * 32))
        staged = b / "store" / "stage" / ram.SLUG / RID / "fleet-reports"
        self.assertEqual([p.name for p in sorted(staged.iterdir())], ["nominal.report.json"])
        self.assertEqual((staged / "nominal.report.json").read_bytes(), (run / "nominal" / "report.json").read_bytes())

    def test_a_refused_submit_s_empty_report_stages_nothing(self):
        b = self.bench()
        run = b / "build" / "run1"
        write(run / "run.json", json.dumps(run_json(None)) + "\n")
        write(run / "none" / "tt" / "report.json", "")
        write(run / "none" / "ss" / "report.json", json.dumps(report("ss", 3.3, [0])) + "\n")
        self.record()
        staged = b / "store" / "stage" / ram.SLUG / RID / "fleet-reports"
        self.assertEqual([p.name for p in sorted(staged.iterdir())], ["none.ss.report.json"])

    def test_without_a_runner_side_comparison_the_line_says_it_has_none(self):
        b = self.bench()
        run = b / "build" / "run1"
        write(run / "run.json", json.dumps(run_json(None)) + "\n")
        rep = nominal_report()
        del rep["environment"]["remote"]["models_lib_comparison"]
        del rep["environment"]["remote"]["runner_models_lib_sha256"]
        write(run / "nominal" / "report.json", json.dumps(rep) + "\n")
        self.record()
        rec = json.loads((b / "sim" / ram.SLUG / "records" / f"{RID}.json").read_text())
        self.assertEqual((rec["pdk"]["fleet_models_lib_comparison"], rec["pdk"]["fleet_models_lib_reporting"]), ("unknown", 0))
        pdk_line = next(ln for ln in (b / "sim" / ram.SLUG / "records" / f"{RID}.md").read_text().splitlines() if ln.startswith("- **PDK**:"))
        self.assertIn("this record has no evidence on the runner's model library itself", pdk_line)

    def test_a_runner_off_the_pin_is_a_mismatch_in_the_twin_and_on_the_line(self):
        b = self.bench()
        run = b / "build" / "run1"
        write(run / "run.json", json.dumps(run_json(None)) + "\n")
        write(run / "nominal" / "report.json", json.dumps(nominal_report()) + "\n")
        write(run / "none" / "tt" / "report.json", json.dumps(report("tt", 3.3, [0], stamp=OFF_PIN)) + "\n")
        self.record()
        js, md = b / "sim" / ram.SLUG / "records" / f"{RID}.json", b / "sim" / ram.SLUG / "records" / f"{RID}.md"
        pdk = json.loads(js.read_text())["pdk"]
        self.assertEqual((pdk["fleet_matches_pin"], pdk["fleet_pdk_jobs"], pdk["fleet_pdk_reporting"]), ("mismatch", 2, 2))
        both = ", ".join(sorted((ON_PIN, OFF_PIN)))
        self.assertEqual(pdk["fleet_pdk"], both)
        line = next(ln for ln in md.read_text().splitlines() if ln.startswith("- **PDK**:"))
        self.assertIn(f"reported PDK `{both}`", line)


class CompareSuccessorTest(_Bench):
    """`compare` end to end on stub fleet reports: runner stamps in both twins, and the successor mapping."""

    def setUp(self):
        self.compare_bench()

    def test_both_twins_carry_the_runner_stamps_the_verdict_and_the_successor_mapping(self):
        rc, out = self.compare(supersedes=OLD)
        self.assertEqual((rc, out.strip()), (0, RID))
        js, md = self.twins()
        rec = json.loads(js.read_text())
        self.assertEqual(rec["supersedes"], OLD)
        self.assertEqual(rec["archived_netlist"]["decks_verified"], {"baseline": 11, "mirror-degen": 11})
        self.assertEqual(rec["archived_netlist"]["snapshot_record"], OLD)
        self.assertEqual(rec["links"]["archived_netlist"], f"sim/{ram.SLUG}/netlist-snapshots/{OLD}/")
        self.assertFalse(rec["superseded"]["same_fleet_outputs"])
        self.assertEqual(rec["superseded"]["run_id"], f"run-of-{OLD}")
        self.assertEqual({k: rec["pdk"][k] for k in ram.FLEET_PDK_KEYS + ("fleet_engine", "fleet_models_lib_comparison", "fleet_models_lib_reporting")},
                         {"fleet_pdk": ON_PIN, "fleet_pdk_jobs": 22, "fleet_pdk_reporting": 22, "fleet_matches_pin": "match",
                          "fleet_engine": "ngspice-47", "fleet_models_lib_comparison": "match", "fleet_models_lib_reporting": 22})
        self.assertTrue(all(j["runner_pdk"]["stamp_text"] == ON_PIN for ft in rec["fleet"].values() for f in ft.values() for j in f["jobs"].values()))
        text = md.read_text()
        pdk_line = next(ln for ln in text.splitlines() if ln.startswith("- **PDK**:"))
        self.assertIn("on the host that wrote this record; baseline and variant ran in ONE run (`run1`); the fleet runners that executed the grid reported PDK `" + ON_PIN + "`", pdk_line)
        self.assertIn("is NOT the baseline here", pdk_line)
        self.assertNotIn("under this pin", pdk_line)
        self.assertIn("That hash on its own is not evidence about the runner's library", text)
        self.assertIn("22 of 22 fleet jobs reported the runner's own hash of the model library it loaded; klt's runner-vs-client library comparison was reported on 22 of 22 fleet jobs: `match`", pdk_line)
        self.assertNotIn("resolves to the pinned open_pdks version", text)
        self.assertIn("fleet engine ngspice-47", next(ln for ln in text.splitlines() if ln.startswith("- **Tools**:")))
        self.assertEqual(len(list((self.b / "store" / "stage" / ram.SLUG / RID / "baseline" / "fleet-reports").iterdir())), 11)
        self.assertEqual(len(list((self.b / "store" / "stage" / ram.SLUG / RID / "mirror-degen" / "fleet-reports").iterdir())), 11)
        self.assertIn("each fleet job's own klt report", text)
        self.assertIn("**new fleet run**, not a re-grade: run id `run1` against the superseded record's `run-of-" + OLD + "`", text)
        self.assertIn("variant `mirror-degen` dimensions (superseded record: {'degen_W': 2, 'degen_L': 660, 'mirror_W_new': 32}, equal)", text)
        self.assertIn("the per-corner grid (5 corners) (superseded record: 5 corners, equal)", text)
        self.assertIn("N = 3 per corner (superseded record: 30, DIFFERS)", text)
        self.assertNotIn("no new simulation was run", text)

    def test_a_runner_off_the_pin_on_either_deck_is_a_mismatch(self):
        p = self.b / "build" / "run1" / "mirror-degen" / "mirror" / "ss" / "report.json"
        rep = json.loads(p.read_text())
        rep["environment"]["remote"]["worker_environment"]["pdk"]["stamp_text"] = OFF_PIN
        p.write_text(json.dumps(rep) + "\n")
        self.compare(supersedes=OLD)
        js, md = self.twins()
        rec = json.loads(js.read_text())
        self.assertEqual((rec["pdk"]["fleet_matches_pin"], rec["pdk"]["fleet_pdk_reporting"]), ("mismatch", 22))
        self.assertIn("MISMATCH", next(ln for ln in md.read_text().splitlines() if ln.startswith("- **PDK**:")))

    def test_the_compare_succeeds_the_record_whose_decks_ran(self):
        refuse(lambda: self.compare(supersedes=GRAND), "--supersedes must name that record", OLD)
        js, _ = self.twins()
        self.assertFalse(js.exists())

    def test_an_edited_variant_deck_refuses_before_any_record_is_written(self):
        (self.b / "build" / "run1" / "mirror-degen" / "mirror" / "ff" / "netlist.spice").write_text(deck("mirror", "ff", OTHER))
        refuse(lambda: self.compare(supersedes=OLD), "run deck", "mirror-degen/mirror/ff/netlist.spice")
        js, md = self.twins()
        self.assertFalse(js.exists() or md.exists())

    def test_a_graded_unit_whose_deck_was_moved_aside_refuses(self):
        (self.b / "build" / "run1" / "mirror-degen" / "mirror" / "ff" / "netlist.spice").unlink()
        refuse(lambda: self.compare(supersedes=OLD), "has a report but no netlist.spice", "mirror.ff")
        js, md = self.twins()
        self.assertFalse(js.exists() or md.exists())

    def test_a_unit_never_run_has_no_report_and_no_deck_and_is_not_refused(self):
        import shutil as _sh
        _sh.rmtree(self.b / "build" / "run1" / "mirror-degen" / "mirror" / "ff")
        self.assertEqual(self.compare(supersedes=OLD)[0], 0)
        self.assertEqual(json.loads(self.twins()[0].read_text())["archived_netlist"]["decks_verified"], {"baseline": 11, "mirror-degen": 10})

    def test_a_variant_run_with_another_seed_refuses_instead_of_reporting_the_baseline_seed(self):
        v = self.b / "build" / "run1" / "mirror-degen"
        meta = json.loads((v / "run.json").read_text())
        meta["seed"] = 20262000
        (v / "run.json").write_text(json.dumps(meta) + "\n")
        refuse(lambda: self.compare(supersedes=OLD), "different Monte Carlo settings", "seed=20262000", "seed=20261010")
        self.assertFalse(self.twins()[0].exists())

    def test_production_requests_with_per_process_offsets_are_accepted_by_record_and_compare(self):
        seeds = {json.loads((self.b / "build" / "run1" / "mirror" / pr / "request.json").read_text())["monte_carlo"]["seed"] for pr in ram.PROCS}
        self.assertEqual(seeds, {20261010 + i for i in range(5)})
        self.assertEqual(self.compare(supersedes=OLD)[0], 0)

    def test_a_wrong_per_process_offset_refuses(self):
        u = self.b / "build" / "run1" / "mirror" / "ss" / "request.json"
        u.write_text(prod_request("mirror", "tt"))  # every process section at the base seed
        refuse(lambda: self.compare(supersedes=OLD), "different Monte Carlo settings", "seed=20261010 in baseline/mirror.ss", "expected N=3 seed=20261011")

    def _legacy_resume(self, results):
        """Append the entry an older `cmd_run` persisted for a resume at its default N=30 (the campaign ran at N=3)."""
        path = self.b / "build" / "run1" / "run.json"
        meta = json.loads(path.read_text())
        meta.setdefault("resumes", []).append({"variant": "baseline", "started_utc": "2026-12-01T00:00:00Z", "git": meta["git"],
                                               "terms": ["nominal"], "n": 30, "seed": meta["seed"], "archived_netlist": meta.get("archived_netlist"),
                                               **({} if results is None else {"submit_results": results})})
        path.write_text(json.dumps(meta) + "\n")
        return meta

    def test_a_legacy_resume_that_skipped_every_unit_stays_gradable(self):
        meta = self._legacy_resume([{"term": "nominal", "proc": None, "skipped": "usable report exists"}] * 6)
        self.assertEqual(ram.submitted_mc_settings(meta), {(3, 20261010)})
        self.assertEqual(self.compare(supersedes=OLD)[0], 0)

    def test_a_resume_that_skipped_every_unit_does_not_block_a_later_resume_at_the_original_settings(self):
        self._legacy_resume([{"term": "nominal", "proc": None, "skipped": "usable report exists"}])
        meta = json.loads((self.b / "build" / "run1" / "run.json").read_text())
        self.assertEqual(ram.submitted_mc_settings(meta), {(3, 20261010)})

    def test_a_legacy_resume_that_submitted_a_unit_at_another_n_is_still_mixed(self):
        self._legacy_resume([{"term": "nominal", "proc": None, "skipped": "usable report exists"}, {"term": "none", "proc": "tt", "exit": 0}])
        refuse(lambda: self.compare(supersedes=OLD), "different Monte Carlo settings", "N=30")

    def test_a_legacy_resume_with_no_results_is_ambiguous_and_still_refused(self):
        self._legacy_resume(None)
        refuse(lambda: self.compare(supersedes=OLD), "different Monte Carlo settings", "N=30")

    def test_a_nominal_only_retry_at_the_default_n_is_not_a_mixed_submission(self):
        meta = self._legacy_resume([{"term": "nominal", "proc": None, "exit": 0}, {"term": "none", "proc": "tt", "skipped": "usable report exists"}])
        self.assertEqual(ram.submitted_mc_settings(meta), {(3, 20261010)})
        self.assertEqual(self.compare(supersedes=OLD)[0], 0)

    def test_a_mismatch_submission_beside_the_nominal_retry_is_still_mixed(self):
        self._legacy_resume([{"term": "nominal", "proc": None, "exit": 0}, {"term": "none", "proc": "tt", "exit": 0}])
        refuse(lambda: self.compare(supersedes=OLD), "different Monte Carlo settings", "N=30")

    def _nominal_only_first_then_mc_resume(self, resume_n=3):
        """History of `run --term nominal` (default N=30, no Monte Carlo block) then `run --resume --term ... --n 3`."""
        path = self.b / "build" / "run1" / "run.json"
        meta = json.loads(path.read_text())
        seed = meta["seed"]
        meta.update(n=30, terms=["nominal"], submit_results=[{"term": "nominal", "proc": None, "exit": 0}])
        meta["resumes"] = [{"variant": "baseline", "started_utc": "2026-12-01T00:00:00Z", "git": meta["git"], "terms": ["none", "mirror"],
                            "n": resume_n, "seed": seed, "archived_netlist": meta.get("archived_netlist"),
                            "submit_results": [{"term": "none", "proc": "tt", "exit": 0}]}]
        path.write_text(json.dumps(meta) + "\n")
        return meta, seed

    def test_a_nominal_only_first_submission_is_not_a_monte_carlo_submission(self):
        meta, seed = self._nominal_only_first_then_mc_resume()
        self.assertEqual(ram.submitted_mc_settings(meta), {(3, seed)})
        self.assertEqual(ram.record_mc_settings(meta), (3, seed))
        self.assertEqual([lbl for lbl, _ in ram.submissions(meta)], ["resume 1"])

    def test_the_first_mc_resume_after_a_nominal_only_run_is_accepted_and_graded_at_its_settings(self):
        _, seed = self._nominal_only_first_then_mc_resume()
        self.assertEqual(self.compare(supersedes=OLD)[0], 0)
        rec = json.loads(self.twins()[0].read_text())
        self.assertEqual((rec["n_per_corner"], rec["seed"]), (3, seed))

    def test_a_conflicting_mc_resume_after_a_nominal_only_first_is_still_mixed(self):
        path = self.b / "build" / "run1" / "run.json"
        meta, seed = self._nominal_only_first_then_mc_resume()
        meta["resumes"].append(dict(meta["resumes"][0], n=7))
        path.write_text(json.dumps(meta) + "\n")
        refuse(lambda: self.compare(supersedes=OLD), "different Monte Carlo settings", "N=7")

    def _successor_twin(self, record_id, fleet):
        twin(self.b, record_id, run_id="run1", fleet=fleet, archived_netlist={"snapshot_record": OLD})
        commit(self.b)

    def test_a_correction_may_supersede_the_regrade_of_the_same_run_it_corrects(self):
        self.assertEqual(self.compare(supersedes=OLD)[0], 0)
        js, md = self.twins()
        fleet = json.loads(js.read_text())["fleet"]
        js.unlink(); md.unlink()
        shutil.rmtree(js.parent.parent / "netlist-snapshots" / RID)
        shutil.rmtree(ram.evidence_store.stage_dir_for(ram.SLUG, RID))
        Path(ram.evidence_store.manifest_path(ram.SLUG, RID)).unlink(missing_ok=True)
        self._successor_twin(OTHER, fleet)
        self.assertEqual(self.compare(supersedes=OTHER)[0], 0)
        self.assertEqual(json.loads(js.read_text())["supersedes"], OTHER)

    def test_a_correction_of_another_run_or_other_jobs_is_refused(self):
        self.assertEqual(self.compare(supersedes=OLD)[0], 0)
        js, md = self.twins()
        fleet = json.loads(js.read_text())["fleet"]
        js.unlink(); md.unlink()
        shutil.rmtree(js.parent.parent / "netlist-snapshots" / RID)
        shutil.rmtree(ram.evidence_store.stage_dir_for(ram.SLUG, RID))
        Path(ram.evidence_store.manifest_path(ram.SLUG, RID)).unlink(missing_ok=True)
        twin(self.b, OTHER, run_id="other-run", fleet=fleet, archived_netlist={"snapshot_record": OLD})
        commit(self.b)
        refuse(lambda: self.compare(supersedes=OTHER), "--supersedes must name that record")
        twin(self.b, OTHER, run_id="run1", fleet={}, archived_netlist={"snapshot_record": OLD})
        commit(self.b)
        refuse(lambda: self.compare(supersedes=OTHER), "fleet job ids are not this run's")
        self.assertFalse(js.exists())

    def test_a_unit_request_with_another_n_refuses(self):
        u = self.b / "build" / "run1" / "mirror" / "tt" / "request.json"
        u.write_text(json.dumps({"monte_carlo": {"n": 99, "seed": 20261010}}) + "\n")
        refuse(lambda: self.compare(supersedes=OLD), "different Monte Carlo settings", "N=99")

    def test_each_report_is_staged_under_its_own_unit_tag_when_a_sibling_deck_is_absent(self):
        # an unrun baseline `none/ss` deck absent while its report is kept must not stage under the previous unit's tag
        # (or raise UnboundLocalError when the very first unit has no deck)
        base = self.b / "build" / "run1"
        (base / "nominal" / "netlist.spice").unlink()
        (base / "nominal" / "report.json").unlink()
        self.assertEqual(self.compare(supersedes=OLD)[0], 0)
        staged = sorted(f.name for f in (self.b / "store" / "stage" / ram.SLUG / RID / "baseline" / "fleet-reports").iterdir())
        self.assertEqual(len(staged), len(set(staged)))
        self.assertFalse(any(n.startswith("nominal") for n in staged))

    def test_a_crlf_deck_is_committed_as_the_verified_bytes(self):
        crlf = deck("mirror", "ff").replace("\n", "\r\n")
        got = ram.scrubbed_bytes(self._write_crlf(crlf), self.b / "build")
        self.assertEqual(got, crlf.encode())

    def _write_crlf(self, text):
        p = self.b / "crlf.spice"
        p.write_bytes(text.encode())
        return p

    def test_a_line_ending_change_is_not_byte_identical(self):
        p = self.b / "build" / "run1" / "mirror-degen" / "mirror" / "ff" / "netlist.spice"
        p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))
        refuse(lambda: self.compare(supersedes=OLD), "byte for byte")

    def test_a_regrade_of_a_twin_without_guards_makes_no_branch_guard_claim(self):
        text = SuccessorParagraphTest.record(self, self.old_no_guards(), run_id="run1")
        self.assertNotIn("branch-consistency guard above was added", text)
        self.assertNotIn("with and without the branch-consistency guard", text)
        self.assertIn("carries no guard set", text)

    def old_no_guards(self):
        o = SuccessorParagraphTest.old(self, "run1", jobs="new")
        o.pop("guards")
        return o

    def test_the_comparison_twin_is_strict_json_with_unavailable_values_null(self):
        def strict(txt):
            def bad(c):
                raise ValueError(c)
            return json.loads(txt, parse_constant=bad)
        out = ram.dump_twin({"a": float("nan"), "b": [float("inf"), 1.5], "c": {"d": (float("-inf"),)}})
        self.assertEqual(strict(out), {"a": None, "b": [None, 1.5], "c": {"d": [None]}})
        self.assertNotIn("NaN", out)
        self.compare(supersedes=OLD)
        strict(self.twins()[0].read_text())

    def test_the_pdk_evidence_is_rendered_only_from_the_observed_fields(self):
        prov = {"fleet_models_lib_jobs": 22, "fleet_models_lib_reporting": 0, "fleet_models_lib_comparison": "unknown",
                "fleet_runner_models_lib_hash_reporting": 0}
        self.assertIn("no evidence on the runner's model library", ram.models_lib_evidence(prov))
        prov.update(fleet_models_lib_reporting=22, fleet_models_lib_comparison="not_comparable")
        txt = ram.models_lib_evidence(prov)
        self.assertIn("no fleet job reported a runner-side hash of the model library (0 of 22)", txt)
        self.assertIn("`not_comparable`", txt)
        self.assertNotIn("also hashed", txt)

    def test_the_headline_names_the_corners_that_contributed(self):
        an = {(p, v): {"n_valid": 0 if (p, v) == ("tt", 3.63) else 5, "n_total": 5, "stats": {}} for p, v in ram.GRID}
        for k, cs in an.items():
            cs["stats"] = {("ptat", m, t): {"k3sd": 1.0, "sd": 1.0} for m, ts in (("untrimmed", ram.TEMPS), ("trim1", [ram.T_LO, ram.T_HI])) for t in ts}
        out = ram.term_summary(an)["untrimmed"]
        self.assertEqual((out["n_corners_contributing"], out["n_corners"]), (14, 15))

    def test_two_decks_from_two_sources_cannot_be_one_record(self):
        p = self.b / "build" / "run1" / "mirror-degen" / "run.json"
        p.write_text(json.dumps({**run_json(None), "variant": "mirror-degen"}) + "\n")
        refuse(lambda: self.compare(supersedes=OLD), "different deck sources", "live sources", OLD)
        js, _ = self.twins()
        self.assertFalse(js.exists())


class CompareFewValidDrawsTest(_Bench):
    """`compare` on a corner with fewer than two valid draws (issue #700): no standard deviation, so no worst case.

    One valid draw leaves `stat()` a sample of one: `sd` and `k3sd` are nan at every temperature.  `worst_over_T()`
    took `max()` over those nan tuples, and `max()` returns the FIRST entry when nothing compares greater, so the
    compare twin recorded the corner as `[null, -40]` -- an undefined 3 sigma attributed to -40 C.  The corner now
    records sigma and temperature both null, the Markdown renders it `n/a`, and a corner with two valid draws keeps
    its figure.
    """

    def setUp(self):
        def unit(deck, proc, samples, **kw):
            return report(proc, 3.3, samples, job=f"klt-sim-{deck}-mirror-{proc}", **kw)
        self.compare_bench({
            # ss: one draw on the baseline deck; ff: one of the variant's two draws fails a guard;
            # sf: one valid draw on each deck; fs: no valid draw on either deck; tt: two valid draws on each deck
            ("baseline", "mirror", "ss"): unit("baseline", "ss", [0]),
            ("mirror-degen", "mirror", "ss"): unit("mirror-degen", "ss", [0, 1], offsets={1: 0.5e-3}),
            ("baseline", "mirror", "ff"): unit("baseline", "ff", [0, 1], offsets={1: 1e-3}),
            ("mirror-degen", "mirror", "ff"): unit("mirror-degen", "ff", [0, 1], invalid=(1,)),
            ("baseline", "mirror", "sf"): unit("baseline", "sf", [0]),
            ("mirror-degen", "mirror", "sf"): unit("mirror-degen", "sf", [0, 1], invalid=(1,)),
            ("baseline", "mirror", "fs"): unit("baseline", "fs", [0, 1], invalid=(0, 1)),
            ("mirror-degen", "mirror", "fs"): unit("mirror-degen", "fs", [0, 1], invalid=(0, 1)),
            ("baseline", "mirror", "tt"): unit("baseline", "tt", [0, 1], offsets={1: 2e-3}),
            ("mirror-degen", "mirror", "tt"): unit("mirror-degen", "tt", [0, 1], offsets={1: 1e-3}),
        })

    def graded_compare(self):
        rc, out = self.compare(supersedes=OLD)
        self.assertEqual((rc, out.strip()), (0, RID))
        js, md = self.twins()
        return json.loads(js.read_text()), md.read_text()

    def test_the_fixture_draws_are_what_they_claim(self):
        self.assertEqual(ram.guard_check(off_branch()), ["PTAT not monotonic in T over -40/27/125"])
        self.assertEqual(ram.guard_check(curve(2e-3)), [])

    def test_worst_over_t_of_a_one_draw_corner_is_undefined_and_carries_no_temperature(self):
        an = graded({("tt", 3.3): {0: curve(1e-3), 1: off_branch()}})
        cs = an[("tt", 3.3)]
        self.assertEqual((cs["n_valid"], cs["n_total"]), (1, 2))
        for mode in ("untrimmed", "trim1"):
            with self.subTest(mode=mode):
                self.assertEqual(cs["stats"][("ptat", mode, ram.T_LO)]["n"], 1)
                k, t = ram.worst_over_T(cs, "ptat", mode)
                self.assertTrue(math.isnan(k))
                self.assertIsNone(t)
                self.assertEqual(strict(ram.dump_twin((k, t))), [None, None])

    def test_a_worst_case_is_undefined_when_any_temperature_is(self):
        stats = {("ptat", "untrimmed", -40): {"k3sd": 1.0}, ("ptat", "untrimmed", 27): {"k3sd": float("nan")}}
        k, t = ram.worst_over_T({"stats": stats}, "ptat", "untrimmed")
        self.assertTrue(math.isnan(k))
        self.assertIsNone(t)

    def test_a_corner_with_fewer_than_two_valid_draws_is_recorded_as_two_nulls(self):
        rec, _ = self.graded_compare()
        pc = rec["per_corner"]
        for mode in ("untrimmed", "trim1"):
            with self.subTest(mode=mode):
                self.assertEqual(pc["ss_3.30V"][mode]["baseline"], [None, None])
                self.assertEqual(pc["ff_3.30V"][mode]["mirror-degen"], [None, None])
                self.assertEqual(pc["sf_3.30V"][mode], {"baseline": [None, None], "mirror-degen": [None, None], "ratio": None})
                self.assertEqual(pc["fs_3.30V"][mode], {"baseline": [None, None], "mirror-degen": [None, None], "ratio": None})
                self.assertIsNone(pc["ss_3.30V"][mode]["ratio"])
                self.assertIsNone(pc["ff_3.30V"][mode]["ratio"])

    def test_a_corner_with_two_valid_draws_keeps_its_figure(self):
        rec, _ = self.graded_compare()
        pc = rec["per_corner"]["tt_3.30V"]
        s_nom = (curve()["ptat_p125"] - curve()["ptat_m40"]) / (ram.T_HI - ram.T_LO)
        self.assertAlmostEqual(pc["untrimmed"]["baseline"][0], 3 * (2e-3 / s_nom) / math.sqrt(2))
        self.assertAlmostEqual(pc["untrimmed"]["mirror-degen"][0], 3 * (1e-3 / s_nom) / math.sqrt(2))
        self.assertAlmostEqual(pc["untrimmed"]["ratio"], 0.5)
        for mode, ts in (("untrimmed", ram.TEMPS), ("trim1", [ram.T_LO, ram.T_HI])):
            with self.subTest(mode=mode):
                for side in ("baseline", "mirror-degen"):
                    self.assertTrue(math.isfinite(pc[mode][side][0]) and pc[mode][side][0] > 0, side)
                    self.assertIn(pc[mode][side][1], ts)
                self.assertTrue(math.isfinite(pc[mode]["ratio"]) and pc[mode]["ratio"] > 0)
                self.assertIn(rec["per_corner"]["ss_3.30V"][mode]["mirror-degen"][1], ts)
                self.assertIn(rec["per_corner"]["ff_3.30V"][mode]["baseline"][1], ts)

    def test_the_grading_population_is_untouched(self):
        rec, _ = self.graded_compare()
        counts = lambda deck: {k: (c["n_valid"], c["n_invalid"], c["n_total"]) for k, c in rec["guard_counts"][deck]["mirror"].items()}
        self.assertEqual(counts("baseline"), {"ff_3.30V": (2, 0, 2), "fs_3.30V": (0, 2, 2), "sf_3.30V": (1, 0, 1),
                                              "ss_3.30V": (1, 0, 1), "tt_3.30V": (2, 0, 2)})
        self.assertEqual(counts("mirror-degen"), {"ff_3.30V": (1, 1, 2), "fs_3.30V": (0, 2, 2), "sf_3.30V": (1, 1, 2),
                                                  "ss_3.30V": (2, 0, 2), "tt_3.30V": (2, 0, 2)})

    def test_the_markdown_renders_the_statistic_as_unavailable(self):
        rec, md = self.graded_compare()
        table = md.split("### Per corner")[1].split("\n## ")[0]
        rows = {c[0]: c[1:] for c in ([x.strip() for x in ln.split("|")[1:-1]] for ln in table.splitlines()
                                      if ln.startswith("| ") and not ln.startswith("| corner"))}
        pc = rec["per_corner"]
        v = f"{pc['ss_3.30V']['untrimmed']['mirror-degen'][0]:.2f}"
        self.assertEqual(rows["ss_3.30V"][:3], ["n/a", v, "n/a"])
        self.assertEqual(rows["ff_3.30V"][:3], [f"{pc['ff_3.30V']['untrimmed']['baseline'][0]:.2f}", "n/a", "n/a"])
        self.assertEqual(rows["sf_3.30V"][:3], ["n/a", "n/a", "n/a"])
        self.assertEqual(rows["fs_3.30V"], ["n/a"] * 6)
        self.assertEqual(rows["tt_3.30V"][2], f"{pc['tt_3.30V']['untrimmed']['ratio']:.3f}")
        self.assertNotIn("None C", md)
        self.assertNotIn("nan", md)

    def test_the_headline_comes_from_the_corners_that_have_a_standard_deviation(self):
        rec, md = self.graded_compare()
        for mode, ts in (("untrimmed", ram.TEMPS), ("trim1", [ram.T_LO, ram.T_HI])):
            with self.subTest(mode=mode):
                h = rec["headline"][mode]
                for deck in ("baseline", "mirror-degen"):
                    k, t = rec["per_corner"]["tt_3.30V"][mode][deck]
                    self.assertEqual(h["worst_corner"][deck], {"corner": "tt_3.30V", "k3sd": k, "at_T": t})
                    self.assertEqual(h["tt_3p30"][deck], {"k3sd": k, "at_T": t})
                    self.assertIn(t, ts)
                self.assertAlmostEqual(h["worst_corner"]["ratio"], h["tt_3p30"]["ratio"])
        self.assertIn(f"(`tt_3.30V`, {rec['headline']['untrimmed']['worst_corner']['baseline']['at_T']} C)", md)

    def test_the_twin_is_strict_json(self):
        self.compare(supersedes=OLD)
        rec = strict(self.twins()[0].read_text())
        self.assertEqual(rec["per_corner"]["ss_3.30V"]["untrimmed"]["baseline"], [None, None])


class CommittedCompareRegradeTest(unittest.TestCase):
    """Re-grading the committed compare record's own corner evidence reproduces its twin, figure for figure.

    The fix is prospective: no committed compare record holds a corner with exactly one valid draw (the case the old
    `worst_over_T()` mis-recorded), and the append-only evidence under `corners/` is read here, never written.  The
    CSV's 7-significant-digit values reproduce the record's figures exactly, so the re-grade is an equality, not an
    approximation.
    """

    RID = "20261107-235128-679442ca"

    def test_regrading_the_mirror_term_reproduces_the_committed_per_corner_pairs(self):
        rec = json.loads((HERE / "records" / f"{self.RID}.json").read_text())
        for deck, subdir in (("baseline", "baseline"), ("mirror-degen", "mirror-degen")):
            with self.subTest(deck=deck):
                an, csv_valid = read_committed_term(self.RID, subdir, "mirror")
                self.assertEqual({k: cs["n_valid"] for k, cs in an.items()}, csv_valid)
                self.assertEqual({f"{p}_{v:.2f}V": cs["n_valid"] for (p, v), cs in an.items()},
                                 {k: c["n_valid"] for k, c in rec["guard_counts"][deck]["mirror"].items()})
                for (p, v), cs in an.items():
                    for mode in ("untrimmed", "trim1"):
                        self.assertEqual(list(ram.worst_over_T(cs, "ptat", mode)), rec["per_corner"][f"{p}_{v:.2f}V"][mode][deck])
                summ = ram.term_summary(an, "ptat")
                for mode in ("untrimmed", "trim1"):
                    self.assertEqual(summ[mode]["worst_corner"], rec["headline"][mode]["worst_corner"][deck])
                    self.assertEqual(summ[mode]["tt_3p30"], rec["headline"][mode]["tt_3p30"][deck])


class MarkdownCarriesTheParagraphTest(_Bench):
    """`render_md` / the record path: the paragraph and the deck-source line reach the committed Markdown."""

    def test_a_new_run_record_renders_the_new_run_paragraph_once(self):
        b = self.bench()
        run = b / "build" / "run1"
        write(run / "run.json", json.dumps(run_json({"snapshot_record": OLD})) + "\n")
        twin(b, OLD)
        snapshot(b, OLD, ["nominal"])
        commit(b)
        for term, proc in ram.run_units(["nominal"]):
            write(ram.unit_dir(run, term, proc) / "netlist.spice", deck(term, proc))
            write(ram.unit_dir(run, term, proc) / "request.json", "{}\n")
        self.record(supersedes=OLD)
        md = (b / "sim" / ram.SLUG / "records" / f"{RID}.md").read_text()
        self.assertEqual(md.count("**Supersedes `"), 1)
        self.assertEqual(md.count("- **Netlist source**:"), 1)
        self.assertIn(f"- **Supersedes**: {OLD}", md.split("## Links")[1])
        self.assertLess(md.index("- **Netlist provenance**:"), md.index("- **Netlist source**:"))
        self.assertLess(md.index("- **Netlist source**:"), md.index("- **PDK**:"))

    def test_a_record_on_live_decks_has_no_deck_source_line(self):
        b = self.bench()
        write(b / "build" / "run1" / "run.json", json.dumps(run_json(None)) + "\n")
        self.record()
        js, md = b / "sim" / ram.SLUG / "records" / f"{RID}.json", b / "sim" / ram.SLUG / "records" / f"{RID}.md"
        rec = json.loads(js.read_text())
        self.assertIsNone(rec["archived_netlist"])
        self.assertIsNone(rec["superseded"])
        self.assertNotIn("archived_netlist", rec["links"])
        self.assertNotIn("Netlist source", md.read_text())
        self.assertNotIn("**Supersedes `", md.read_text())


if __name__ == "__main__":
    unittest.main()
