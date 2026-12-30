#!/usr/bin/env python3
"""Every fleet runner records the PDK its RUNNERS reported, never the client's (issue #328).

A klt batch `report.json` carries two PDK values and they genuinely differ:

  * `environment.remote.worker_environment.pdk` -- the install the fleet machine that
    executed the corners actually ran under, and
  * `provenance.pdk` -- the PDK the submitting *client* resolved for itself.

`sim/bin/corner-run.py` settled that the first is the one a record may call the fleet's;
#306 and #312 then fixed two more runners, each with a private copy of the same walk.
Three campaign runners stored the client's value under the key `fleet_pdk_report` anyway:
`sim/glitch-top/records/20261113-082829-da28d31-vdd_level-rerun181.json` records
`pdk.fleet_pdk_report.source = "search root: ~/.ciel"` -- a search root on the
*submitting* host, with the client's commit, under a label that says fleet.

This file is the cross-runner contract: ONE table of runners, each fed a stub report
whose two PDK values disagree, so a seventh runner cannot quietly reintroduce the
mislabel and so the fix cannot regress in one runner while the other six stay right.
Source-level guards back it up -- the record-side wiring must go through
`sim_common.fleet_pdk_fields()`, no runner may state the fleet's PDK as unreported,
(issue #333) no runner may state that the stamp is recorded but not compared with the
`sim/pdk.json` pin, and (issue #368) no runner may hand-assemble the sentence between
`fleet_pdk_clause()` and `PIN_COMMIT_LIMIT` -- that bridge is
`sim_common.fleet_pdk_sentence()`'s, so all records carry one wording of one claim.

Issue #333 extended the contract from "what did the runner report?" to "how does it
compare with the pin?".  Each runner is driven through all THREE states of
`pdk.fleet_matches_pin` -- `match`, `mismatch`, `not-reported` -- because the defect that
made this three-state rather than a bool was a real one: `corner-run.py` compared
`fleet_pdk_commit()`'s `"unknown"` against the pin, found it unequal, and recorded an
*unstamped* fleet run as a MISMATCH.  The negative controls below (a stamp with no 40-hex
commit must be `not-reported`; a mixed set must be `mismatch`) are what separate a real
three-state verdict from a renamed bool.

Stdlib only: no SPICE, no PDK, no fleet, no records written.

Run: python3 -I sim/bin/test_runner_fleet_pdk.py
"""

from __future__ import annotations

import copy
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
for _d in ("sim/brownout-top", "sim/glitch-top", "sim/supply-ramp-top", "sim/iq-top",
           "sim/temp-core-startup-solver", "sim/temp-core-accuracy-mc", "sim/temp-core-pad-load",
           "sim/por-comparator-thresholds", "sim/temp-core-chop-offset", "sim/bin"):
    sys.path.insert(0, str(REPO_ROOT / _d))

import sim_common  # noqa: E402
import run_accuracy_mc as ram  # noqa: E402
import run_brownout_campaign as rb  # noqa: E402
import run_chop_offset as rco  # noqa: E402
import run_glitch_campaign as rg  # noqa: E402
import run_glitch_solver as rgs  # noqa: E402
import run_glitch_unresolved as rgu  # noqa: E402
import run_iq_campaign as riq  # noqa: E402
import run_iq_sensitivity as ris  # noqa: E402
import run_pad_load as rpl  # noqa: E402
import run_reassert_diagnosis as rd  # noqa: E402
import run_release_delay_diagnosis as rrd  # noqa: E402
import run_ramp_campaign as rr  # noqa: E402
import run_solver_sweep as rss  # noqa: E402
import run_thresholds_campaign as rtc  # noqa: E402

RUNNER_STAMP = "open_pdks " + "c" * 40          # what the fleet machine ran under
CLIENT_STAMP = "open_pdks " + "9" * 40          # what the CLIENT resolved -- never the fleet's
OFF_PIN_STAMP = "open_pdks " + "d" * 40         # a runner on a DIFFERENT open_pdks build
NO_COMMIT_STAMP = "open_pdks sky130A (no commit in this stamp)"
RUNNER_PDK = {"variant": "sky130A", "stamp_text": RUNNER_STAMP}
CLIENT_PDK = {"name": "sky130A", "version": CLIENT_STAMP, "source": "search root: ~/.ciel",
              "ambiguous_sources": ["search root: ~/.volare"]}

# The pin every driver compares against: the stub RUNNER's own commit, so the default
# report is a `match` and each non-match state is produced by changing the REPORT (what a
# real run varies), never by moving the pin.
PIN = {"open_pdks_commit": "c" * 40}


def stamped(text: str) -> dict:
    """A `worker_environment.pdk` whose stamp is `text`."""
    return {"variant": "sky130A", "stamp_text": text}

PROC, TEMP, SUPPLY = "tt", 27.0, 3.3


def stub_report(corners: list[dict], *, runner=RUNNER_PDK, client=CLIENT_PDK) -> dict:
    """A gradeable klt batch report carrying both PDK values (the client's by default)."""
    remote = {"job_id": "klt-sim-dead", "instance_type": "c7a.2xlarge", "lifecycle": "spot",
              "runner_klt_version": "0.9.1", "client_klt_version": "0.9.1",
              "elapsed_seconds": 1, "state": "SUCCEEDED"}
    if runner is not None:
        remote["worker_environment"] = {"pdk": dict(runner)}
    rep = {"status": "ok", "corner_count": len(corners), "corners": corners,
           "environment": {"engine": "ngspice", "engine_version": "47", "remote": remote}}
    if client is not None:
        rep["provenance"] = {"klt_version": "0.9.1", "pdk": dict(client)}
    return rep


def one_corner() -> dict:
    """One corner with no artifacts: every grader records it as unusable, which is all
    these tests need -- the PDK fields are provenance, not grading."""
    return {"process": PROC, "temperature_c": TEMP, "supply_v": {"vset": SUPPLY},
            "status": "error", "runtime_s": 1.0, "artifacts": {}, "diagnostics": [], "measurements": []}


def write_report(d: Path, **kw) -> None:
    d.mkdir(parents=True, exist_ok=True)
    (d / "report.json").write_text(json.dumps(stub_report([one_corner()], **kw)))


def one_point_manifest(mod, **kw):
    """That module's manifest trimmed to a single corner (fewer stub reports to write)."""
    man = copy.deepcopy(sim_common.load_manifest(mod.MANIFEST))
    man["corners"] = {**man["corners"], "process": [PROC], "temperature_c": [TEMP],
                      "supply_v": [SUPPLY] if isinstance(man["corners"].get("supply_v"), list)
                      else man["corners"].get("supply_v")}
    man["corners"].update(kw)
    return man


# --------------------------------------------------------------------------
# One driver per runner: fn(run_dir, pin, **report kwargs) -> the fleet `pdk` fields
# --------------------------------------------------------------------------


def _brownout(run_dir: Path, pin: dict, **kw) -> dict:
    man = one_point_manifest(rb, supply_v=[SUPPLY])
    man["tightened_rerun"]["job_split"] = {"groups_per_job": 1, "pilot_groups": []}
    r = rb.plan_requests(man)[0]
    job, = rb.plan_jobs(man, r)
    write_report(rb.job_dir(run_dir, r, job), **kw)
    res = rb.analyze_request(r, run_dir, man, run_dir / "corners", write=False)
    return sim_common.fleet_pdk_fields((j.get("runner_pdk") for j in res["info"]["jobs"]), pin)


def _glitch(run_dir: Path, pin: dict, **kw) -> dict:
    man = one_point_manifest(rg, supply_v=[SUPPLY])
    r = rg.plan_requests(man, rg.CLASSES[0])[0]
    write_report(run_dir / r["tag"], **kw)
    res = rg.analyze_request(r, run_dir, man, run_dir / "corners", write=False)
    return sim_common.fleet_pdk_fields([res["info"].get("runner_pdk")], pin)


def _glitch_solver(run_dir: Path, pin: dict, **kw) -> dict:
    """The sweep's one unit = one campaign request under one numerical setting, walked like a request."""
    man = one_point_manifest(rg, supply_v=[SUPPLY])
    r = rg.plan_requests(man, rg.CLASSES[0])[0]
    u = {"name": f"{r['tag']}__default", "dir": f"{r['tag']}/default", "tag": r["tag"], "variant": "default", "class": rg.CLASSES[0]}
    archived = {"record": "r", "netlists": {r["tag"]: rg.build_netlist("* head\n", r)}, "sha256": {r["tag"]: "0" * 64},
                "requests": {r["tag"]: rg.build_request(r, man, "batch")}}
    d = run_dir / u["dir"]
    d.mkdir(parents=True)
    (d / "netlist.spice").write_text(archived["netlists"][r["tag"]])
    (d / "request.json").write_text(json.dumps(rgs.variant_request(archived["requests"][r["tag"]], 0, None)))
    write_report(d, **kw)
    res = rgs.analyze_unit(u, r, man, run_dir, run_dir / "corners", archived, write=False)
    return sim_common.fleet_pdk_fields([res["info"].get("runner_pdk")], pin)


def _glitch_unresolved(run_dir: Path, pin: dict, **kw) -> dict:
    """One point = one campaign request narrowed to one corner, under the re-run's one setting."""
    man = one_point_manifest(rg, supply_v=[SUPPLY])
    r = rg.plan_requests(man, rg.CLASSES[0])[0]
    corner, = rg.corners_of(man)
    u = rgu.unit_of({"class": rg.CLASSES[0], "tag": r["tag"], "id": rg.corner_id(*corner)})
    archived = {"record": "r", "netlists": {r["tag"]: rg.build_netlist(f"* head\n{rgs.ARCHIVED_OPTIONS}\n", r)}, "sha256": {r["tag"]: "0" * 64},
                "requests": {r["tag"]: rg.build_request(r, man, "batch")}}
    d = run_dir / u["dir"]
    d.mkdir(parents=True)
    (d / "netlist.spice").write_text(archived["netlists"][r["tag"]])
    (d / "request.json").write_text(json.dumps(rgs.variant_request(rgu.narrowed(archived["requests"][r["tag"]], corner), 0, None)))
    write_report(d, **kw)
    res = rgu.grade(u, man, run_dir, run_dir / "corners", archived, False)
    return sim_common.fleet_pdk_fields([res["info"].get("runner_pdk")], pin)


def _ramp(run_dir: Path, pin: dict, **kw) -> dict:
    man = one_point_manifest(rr, supply_v=[SUPPLY])
    variant = next(iter(man["variants"]))
    rate = rr.all_rates(man)[0][0]
    write_report(run_dir / variant / rr.rate_tag(rate), **kw)
    res = rr.analyze_variant(variant, run_dir, man, run_dir / "corners", write=False)
    return sim_common.fleet_pdk_fields((q.get("runner_pdk") for q in res["requests"]), pin)


def _iq_campaign(run_dir: Path, pin: dict, **kw) -> dict:
    man = one_point_manifest(riq, supply_v=[SUPPLY])
    state = riq.STATES[0]
    write_report(run_dir / state / sim_common.rate_tag(man["measurement"]["rate_v_per_s"]), **kw)
    res = riq.analyze_state(state, run_dir, man, {})
    return sim_common.fleet_pdk_fields([res["requests"].get("runner_pdk")], pin)


def _iq_sensitivity(run_dir: Path, pin: dict, **kw) -> dict:
    man = one_point_manifest(riq, supply_v=[SUPPLY])
    name = next(iter(ris.sens(man)["variants"]))
    write_report(run_dir / name / ris.STATE / sim_common.rate_tag(man["measurement"]["rate_v_per_s"]), **kw)
    res = ris.analyze_variant(name, run_dir, man, {})
    return sim_common.fleet_pdk_fields([res["requests"].get("runner_pdk")], pin)


def _solver(run_dir: Path, pin: dict, **kw) -> dict:
    """Driven at its own seam: `observed_provenance()` over one combo's loaded report."""
    combo = f"{rss.SCENARIOS[0]}__{next(iter(rss.VARIANTS))}"
    summary = {combo: {"status": "ran", "fleet": {"runner_klt_version": "0.9.1", "client_klt_version": "0.9.1"},
                       "ngspice_engine_version": "47"}}
    res = {combo: {"report": stub_report([], **kw), "points": {}}}
    prov = rss.observed_provenance(summary, res, pin)
    return {k: prov[k] for k in FLEET_KEYS}


def _accuracy_mc(run_dir: Path, pin: dict, **kw) -> dict:
    rep = stub_report([], **kw)
    ents = {"nominal": {"report": rep, "jobs": {"all": rep["environment"]["remote"]},
                        "engines": {"all": "47"}, "missing_procs": []}}
    prov = ram.observed_provenance(ents, pin)
    return {k: prov[k] for k in FLEET_KEYS}


def _chop_offset(run_dir: Path, pin: dict, **kw) -> dict:
    """Driven at its own seam: the runner's `observed_provenance()` call, which it makes
    through `rco.m` (run_accuracy_mc) over its flat `{phase/term: ent}` map -- it has no
    fleet-PDK walk of its own, so the delegation itself is what is pinned here."""
    rep = stub_report([], **kw)
    ents = {f"{ph}/{t}": {"report": rep, "jobs": {"all": rep["environment"]["remote"]},
                          "engines": {"all": "47"}, "missing_procs": []}
            for ph in rco.PHASES[:1] for t in rco.TERMS[:1]}
    prov = rco.m.observed_provenance(ents, pin)
    return {k: prov[k] for k in FLEET_KEYS}


def _pad_load(run_dir: Path, pin: dict, **kw) -> dict:
    """Driven at its own seam: `observed_provenance()` over the run's one klt report."""
    prov = rpl.observed_provenance(stub_report([], **kw), pin)
    return {k: prov[k] for k in FLEET_KEYS}


def _thresholds_mc(run_dir: Path, pin: dict, **kw) -> dict:
    """Driven at the mismatch-MC record's seam: the per-request `runner_pdk()` list
    (issue #348's `run --axis mc` record path) -> `fleet_pdk_fields`."""
    rep = stub_report([one_corner()], **kw)
    return sim_common.fleet_pdk_fields(rtc.mc_runner_pdks([rep]), pin)


def _reassert_diagnosis(run_dir: Path, pin: dict, **kw) -> dict:
    """Driven at the recorder's seam: `load_case()` stamps each case's `runner_pdk`, and
    `cmd_record` feeds those into `fleet_pdk_fields` (a case with no report is no job)."""
    man = sim_common.load_manifest(rd.MANIFEST)
    case = rd.build_matrix(man)[0]
    write_report(run_dir / case["id"], **kw)
    rec = rd.load_case(case, run_dir, man, run_dir / "corners", False)
    return sim_common.fleet_pdk_fields([rec.get("runner_pdk")], pin)


def _release_delay_diagnosis(run_dir: Path, pin: dict, **kw) -> dict:
    """Driven at the recorder's seam: `load_case()` stamps a fleet case's `runner_pdk` (None for a
    local case, which is no fleet job), and `cmd_record` feeds those into `fleet_pdk_fields`."""
    man = sim_common.load_manifest(rrd.MANIFEST)
    case = next(c for c in rrd.build_matrix(man) if rrd.case_backend(man, c) == "batch")
    d = run_dir / case["id"]
    rep = stub_report([one_corner()], **kw)
    rep["environment"]["backend"] = {"resolved": "batch"}
    d.mkdir(parents=True)
    (d / "report.json").write_text(json.dumps(rep))
    rec = rrd.load_case(case, run_dir, man, run_dir / "corners", False)
    return sim_common.fleet_pdk_fields([rec.get("runner_pdk")], pin)


FLEET_KEYS = ("fleet_pdk", "fleet_pdk_jobs", "fleet_pdk_reporting", "fleet_matches_pin")

RUNNERS = {
    "brownout-top/run_brownout_campaign.py": _brownout,
    "glitch-top/run_glitch_campaign.py": _glitch,
    "glitch-top/run_glitch_solver.py": _glitch_solver,
    "glitch-top/run_glitch_unresolved.py": _glitch_unresolved,
    "supply-ramp-top/run_ramp_campaign.py": _ramp,
    "supply-ramp-top/run_reassert_diagnosis.py": _reassert_diagnosis,
    "supply-ramp-top/run_release_delay_diagnosis.py": _release_delay_diagnosis,
    "iq-top/run_iq_campaign.py": _iq_campaign,
    "iq-top/run_iq_sensitivity.py": _iq_sensitivity,
    "temp-core-startup-solver/run_solver_sweep.py": _solver,
    "temp-core-accuracy-mc/run_accuracy_mc.py": _accuracy_mc,
    "temp-core-pad-load/run_pad_load.py": _pad_load,
    "temp-core-chop-offset/run_chop_offset.py": _chop_offset,
    "por-comparator-thresholds/run_thresholds_campaign.py": _thresholds_mc,
}


class FleetPdkIsTheRunnersTest(unittest.TestCase):
    """The contract, run against every runner that records a fleet PDK."""

    def fields(self, driver, pin: dict = PIN, **kw) -> dict:
        with tempfile.TemporaryDirectory() as td:
            return driver(Path(td), pin, **kw)

    def verdicts(self, **kw) -> dict:
        """`{runner: fleet_matches_pin}` across the whole table, for one report shape."""
        return {name: self.fields(driver, **kw)["fleet_matches_pin"]
                for name, driver in RUNNERS.items()}

    def test_the_runner_stamp_is_what_each_runner_records(self):
        for name, driver in RUNNERS.items():
            with self.subTest(name):
                got = self.fields(driver)
                self.assertEqual(got["fleet_pdk"], RUNNER_STAMP)
                self.assertEqual((got["fleet_pdk_jobs"], got["fleet_pdk_reporting"]), (1, 1))

    def test_no_runner_records_the_client_resolved_pdk_as_the_fleet_s(self):
        """The defect: `provenance.pdk` under a `fleet_*` key.  The stub's two values
        disagree, so a runner that reads the client's half fails here."""
        for name, driver in RUNNERS.items():
            with self.subTest(name):
                self.assertNotIn(CLIENT_STAMP, str(self.fields(driver)))

    def test_a_runner_that_reported_no_stamp_is_unknown_not_the_client_s(self):
        """`unknown` beats borrowing the client's value: an unverified fleet must not
        read as pinned."""
        for name, driver in RUNNERS.items():
            with self.subTest(name):
                got = self.fields(driver, runner=None)
                self.assertEqual(got["fleet_pdk"], "unknown")
                self.assertNotIn(CLIENT_STAMP, str(got))
                self.assertEqual((got["fleet_pdk_jobs"], got["fleet_pdk_reporting"]), (1, 0))

    def test_a_report_with_no_client_provenance_at_all_still_reports_the_runner(self):
        for name, driver in RUNNERS.items():
            with self.subTest(name):
                self.assertEqual(self.fields(driver, client=None)["fleet_pdk"], RUNNER_STAMP)


class FleetMatchesPinIsThreeStateTest(unittest.TestCase):
    """Every runner records the pin COMPARISON, in three states (issue #333).

    Same table, same stub reports: what changes is that each record now carries a verdict
    rather than a stamp a reader must compare by hand.  Driven through the report, not the
    pin, so each case is one a real fleet run could produce.
    """

    fields = FleetPdkIsTheRunnersTest.fields
    verdicts = FleetPdkIsTheRunnersTest.verdicts

    def test_every_runner_records_the_field_at_all(self):
        for name, driver in RUNNERS.items():
            with self.subTest(name):
                self.assertIn("fleet_matches_pin", self.fields(driver))

    def test_a_runner_on_the_pin_is_a_match(self):
        self.assertEqual(self.verdicts(), {name: "match" for name in RUNNERS})

    def test_a_runner_on_a_different_open_pdks_is_a_mismatch(self):
        self.assertEqual(self.verdicts(runner=stamped(OFF_PIN_STAMP)),
                         {name: "mismatch" for name in RUNNERS})

    def test_a_runner_that_reported_no_stamp_is_not_reported_not_a_mismatch(self):
        """The live defect issue #333 fixes, asserted for all seven runners at once:
        `corner-run.py` turned this state into `**MISMATCH vs sim/pdk.json pin**` and
        exit 3, because it compared the string `"unknown"` against the pin."""
        self.assertEqual(self.verdicts(runner=None),
                         {name: "not-reported" for name in RUNNERS})

    def test_negative_control_a_stamp_with_no_commit_is_not_reported(self):
        """The check that separates a real three-state verdict from a renamed bool: the
        runner DID report a PDK, it just named no 40-hex commit.  Nothing to compare is
        not the same finding as compared-and-wrong."""
        got = self.verdicts(runner=stamped(NO_COMMIT_STAMP))
        self.assertEqual(got, {name: "not-reported" for name in RUNNERS})
        for name in RUNNERS:
            self.assertNotEqual(got[name], "mismatch", name)

    def test_negative_control_a_mixed_set_is_a_mismatch_not_a_match(self):
        """Driven at the shared producer, because only some runners join >1 job: a grid is
        not on the pin because part of it was."""
        mixed = sim_common.fleet_pdk_fields(
            [stamped(RUNNER_STAMP), stamped(OFF_PIN_STAMP)], PIN)
        self.assertEqual(mixed["fleet_matches_pin"], "mismatch")
        self.assertEqual((mixed["fleet_pdk_jobs"], mixed["fleet_pdk_reporting"]), (2, 2))

    def test_the_verdict_is_always_one_of_the_three_strings_never_a_bool(self):
        for kw in ({}, {"runner": None}, {"runner": stamped(OFF_PIN_STAMP)},
                   {"runner": stamped(NO_COMMIT_STAMP)}):
            for name, got in self.verdicts(**kw).items():
                with self.subTest(f"{name} {kw}"):
                    self.assertIsInstance(got, str)
                    self.assertNotIsInstance(got, bool)
                    self.assertIn(got, ("match", "mismatch", "not-reported"))

    def test_the_client_resolved_pdk_never_decides_the_verdict(self):
        """The client is on the pin and the runner is not: the verdict must follow the
        RUNNER, or a record would call an unverified fleet pinned."""
        got = self.verdicts(runner=stamped(OFF_PIN_STAMP),
                            client={"name": "sky130A", "version": "open_pdks " + "c" * 40})
        self.assertEqual(got, {name: "mismatch" for name in RUNNERS})

    def test_coverage_is_recorded_beside_the_verdict_not_folded_into_it(self):
        """Partial coverage is not a fourth state -- `fleet_pdk_jobs` /
        `fleet_pdk_reporting` carry it, so a verdict over the jobs that ANSWERED can be
        rendered as exactly that."""
        partial = sim_common.fleet_pdk_fields([stamped(RUNNER_STAMP), {}, {}], PIN)
        self.assertEqual(partial["fleet_matches_pin"], "match")
        self.assertEqual((partial["fleet_pdk_jobs"], partial["fleet_pdk_reporting"]), (3, 1))

    def test_a_local_run_with_no_fleet_jobs_at_all_is_not_reported(self):
        """A non-batch run has no fleet job to compare, and must not read as either a
        match or a mismatch."""
        local = sim_common.fleet_pdk_fields([], PIN)
        self.assertEqual(local["fleet_matches_pin"], "not-reported")
        self.assertEqual(local["fleet_pdk"], "unknown")


class RenderedVerdictTest(unittest.TestCase):
    """The rendered text must carry the same verdict, derived -- and no state may render
    as another (issue #333)."""

    def clause(self, fields):
        return sim_common.fleet_pdk_clause(fields["fleet_pdk"], fields["fleet_matches_pin"])

    def fields(self, driver, pin: dict = PIN, **kw) -> dict:
        with tempfile.TemporaryDirectory() as td:
            return driver(Path(td), pin, **kw)

    def test_each_state_renders_distinctly_for_every_runner(self):
        shapes = {"match": {}, "mismatch": {"runner": stamped(OFF_PIN_STAMP)},
                  "not-reported": {"runner": None},
                  "not-reported-no-commit": {"runner": stamped(NO_COMMIT_STAMP)}}
        for name, driver in RUNNERS.items():
            with self.subTest(name):
                rendered = {k: self.clause(self.fields(driver, **kw)) for k, kw in shapes.items()}
                self.assertIn(sim_common.pin_state(True), rendered["match"])
                self.assertIn("MISMATCH", rendered["mismatch"])
                for k in ("match", "not-reported", "not-reported-no-commit"):
                    self.assertNotIn("MISMATCH", rendered[k], k)
                for k in ("mismatch", "not-reported", "not-reported-no-commit"):
                    self.assertNotIn(sim_common.pin_state(True), rendered[k], k)
                # the two ways into `not-reported` differ in the stamp they name, but
                # neither claims a comparison it did not make
                for k in ("not-reported", "not-reported-no-commit"):
                    self.assertIn(sim_common.fleet_pin_state("not-reported"), rendered[k])

    def test_no_rendered_clause_contains_a_hand_written_verdict_literal(self):
        """Derived, never a literal: the verdict wording comes from `fleet_pin_state()`,
        so it cannot drift from the `fleet_matches_pin` field beside it."""
        for name, driver in RUNNERS.items():
            with self.subTest(name):
                f = self.fields(driver)
                self.assertIn(sim_common.fleet_pin_state(f["fleet_matches_pin"]),
                              self.clause(f))


class RenderedSentenceTest(unittest.TestCase):
    """Issue #368: the bridge between `fleet_pdk_clause()` and `PIN_COMMIT_LIMIT` is one
    shared renderer (`sim_common.fleet_pdk_sentence()`), not six hand-assembled wordings.

    Two layers, like the clause tests above.  Every runner's own `fleet_pdk_fields()`
    result must render a sentence that names the machine-readable field and runs from
    the clause through the commit limitation before it may close (driven here through
    the same runner table), and the renderer's own shape is pinned directly -- the
    coverage rule absorbed from `run_accuracy_mc.py`'s `coverage_note()`, the
    sentence-initial vs mid-sentence capitalisation, and the required residual-evidence
    tail.  `SourceGuardTest` keeps every RENDERED sentence on the shared renderer, so a
    seventh hand-assembly cannot be added silently.
    """

    def sentence(self, driver, tail="tail", **kw) -> str:
        with tempfile.TemporaryDirectory() as td:
            fields = driver(Path(td), PIN, **kw)
        return sim_common.fleet_pdk_sentence(fields, tail)

    @staticmethod
    def fleet(**kw) -> dict:
        base = {"fleet_pdk": RUNNER_STAMP, "fleet_pdk_jobs": 3, "fleet_pdk_reporting": 3,
                "fleet_matches_pin": "match"}
        return {**base, **kw}

    def test_every_runners_rendered_sentence_names_the_field_and_runs_to_the_limit(self):
        for name, driver in RUNNERS.items():
            with self.subTest(name):
                s = self.sentence(driver)
                self.assertIn("`pdk.fleet_matches_pin`", s)
                # The sentence cannot stop short of the limitation: it runs from the
                # clause through "so" into PIN_COMMIT_LIMIT, then closes on the tail.
                self.assertTrue(s.endswith(f"so {sim_common.PIN_COMMIT_LIMIT}; tail."), s)

    def test_every_verdict_state_renders_the_pointer_and_the_limit(self):
        for verdict in ("match", "mismatch", "not-reported"):
            s = sim_common.fleet_pdk_sentence(self.fleet(fleet_matches_pin=verdict), "t")
            self.assertIn("`pdk.fleet_matches_pin`", s)
            self.assertIn(sim_common.fleet_pin_state(verdict), s)
            self.assertTrue(s.endswith(f"so {sim_common.PIN_COMMIT_LIMIT}; t."), s)

    def test_partial_coverage_is_stated_and_unambiguous_coverage_is_not(self):
        """The absorbed `coverage_note()` rule: the count is rendered only when it says
        something -- `0 < reporting < jobs`.  Every job reporting (the value speaks for
        itself), none reporting (the clause already reads "reported no PDK stamp"), and
        no job at all are the unambiguous cases."""
        partial = sim_common.fleet_pdk_sentence(self.fleet(fleet_pdk_reporting=1), "tail")
        self.assertIn(" -- 1 of 3 fleet jobs reported a stamp", partial)
        for f in (self.fleet(),                                                 # all reported
                  self.fleet(fleet_pdk_reporting=0),                            # none did
                  self.fleet(fleet_pdk_jobs=0, fleet_pdk_reporting=0)):         # no job ran
            s = sim_common.fleet_pdk_sentence(f, "tail")
            self.assertNotIn("fleet jobs reported a stamp", s)

    def test_mid_sentence_lowercases_only_the_leading_the(self):
        f = self.fleet()
        self.assertTrue(sim_common.fleet_pdk_sentence(f, "t").startswith("The fleet runners"))
        mid = sim_common.fleet_pdk_sentence(f, "t", mid_sentence=True)
        self.assertTrue(mid.startswith("the fleet runners"))
        self.assertIn("the fleet runners that executed the grid reported PDK", mid)

    def test_the_evidence_tail_is_required_not_optional(self):
        """Required for the same reason `verdict` is in `fleet_pdk_clause()`: a caller
        that omits it is a record that stops short of saying what evidence it does
        have on the library itself."""
        with self.assertRaises(TypeError):
            sim_common.fleet_pdk_sentence(self.fleet())

    IQ_RECORD = "sim/iq-top/records/20261009-191705-df85523.json"
    ABSENT_HEAD = "## Absent coverage (stated, not hidden)"

    def test_the_iq_campaign_markdown_emits_the_absent_coverage_the_record_stores(self):
        """Issue #587: `cmd_record()` stores `absent(pdk_d)` -- the fleet-PDK sentence
        included -- under `absent_coverage`, but `render_md()` read a separate
        five-entry `ABSENT` constant, so every Markdown record dropped the one bullet
        its own `.json` twin carried.  The rendered section must BE the stored list.

        Driven on the committed campaign record's `.json` twin (the real shape
        `render_md()` reads), with `absent_coverage` set from `riq.absent()` over a
        MISMATCH verdict, so the rendered sentence can only have come from `rec`.
        """
        fields = self.fleet(fleet_matches_pin="mismatch")
        rec = json.loads((REPO_ROOT / self.IQ_RECORD).read_text())
        rec["absent_coverage"] = riq.absent(fields)
        section = riq.render_md(rec).split(self.ABSENT_HEAD)[1].split("\n## ")[0]
        self.assertEqual([line[2:] for line in section.splitlines() if line.startswith("- ")],
                         rec["absent_coverage"])
        self.assertIn("MISMATCH", section)


class SourceGuardTest(unittest.TestCase):
    """Mechanism, not documentation: the two greps that keep the shape from returning."""

    STALE_CLAIM = re.compile(r"(?i)not reported by the runner"
                             r"|runner does not report|does not report (its |the )?pdk")

    # Issue #333's sibling of the above.  After #328 the four record texts said, still
    # weakly, that the runner's stamp is RECORDED and not COMPARED with the pin.  The
    # comparison exists now, so that sentence is the next literal to go stale into
    # append-only records -- and a record that declines to compare while the field beside
    # it carries a verdict is worse than one that never had the field.  Derive it
    # (`fleet_pdk_clause()` + `fleet_pin_state()`).
    # The lookahead keeps it to a PDK claim: `run_accuracy_mc.py`'s none-control grading
    # legitimately says "a corner that was not compared", which is about a measurement,
    # not about the pin.  Matched over a TWO-LINE window -- see the test below.
    STALE_UNCOMPARED = re.compile(r"(?i)(?=.*\b(pin|pdk|stamp)\b)"
                                 r".*?(not compare[sd]?\b"
                                 r"|never compared"
                                 r"|assumed, not verified, to match the (sim/pdk\.json )?pin)")

    def runners(self) -> dict[str, str]:
        found = {p.relative_to(REPO_ROOT / "sim").as_posix(): p.read_text()
                 for p in sorted((REPO_ROOT / "sim").glob("*/run_*.py"))}
        self.assertTrue(found, "no runner sources found")
        return found

    def test_every_runner_that_records_a_fleet_pdk_is_in_this_file_s_table(self):
        """A new runner recording a fleet PDK joins the table above or fails here --
        otherwise the contract silently stops covering the repo."""
        recording = {rel for rel, src in self.runners().items() if "fleet_pdk" in src}
        self.assertEqual(recording - set(RUNNERS), set(),
                         "a runner records a fleet PDK but is not covered by RUNNERS")
        self.assertEqual(set(RUNNERS) - recording, set(),
                         "RUNNERS names a runner that no longer records a fleet PDK")

    # Runners that record no fleet PDK walk of their own: they call another runner's
    # `observed_provenance()`, which owns the `fleet_pdk_fields` call.
    DELEGATES = {"temp-core-chop-offset/run_chop_offset.py":
                 ("m.observed_provenance(", "temp-core-accuracy-mc/run_accuracy_mc.py")}

    def test_the_record_side_goes_through_the_shared_fields_helper(self):
        runners = self.runners()
        for rel, src in runners.items():
            if rel not in RUNNERS:
                continue
            with self.subTest(rel):
                if rel in self.DELEGATES:
                    call, owner = self.DELEGATES[rel]
                    self.assertIn(call, src)
                    self.assertIn("import run_accuracy_mc as m", src)
                    self.assertIn("sim_common.fleet_pdk_fields(", runners[owner])
                else:
                    self.assertIn("sim_common.fleet_pdk_fields(", src)

    # Issue #368's sibling of the two guards above.  The sentence between
    # `fleet_pdk_clause()` and `PIN_COMMIT_LIMIT` -- coverage count, the pointer to
    # `pdk.fleet_matches_pin`, the commits-only hand-off -- used to be re-written at six
    # sites in five runners and had already drifted four ways: two coverage nouns, two
    # comparison scopes, two records with no field pointer, and one copy asserting a
    # host-path literal about a machine the recording host never inspected.  All of
    # that lands in append-only records, so the bridge is code now
    # (`sim_common.fleet_pdk_sentence()`), and a runner that names the limitation
    # constant, the coverage count or the field pointer directly is a seventh
    # hand-assembly.
    BRIDGE = re.compile(r"PIN_COMMIT_LIMIT"
                        r"|fleet jobs reported"
                        r"|recorded as `pdk\.fleet_matches_pin`")

    RENDERERS = ("supply-ramp-top/run_ramp_campaign.py", "iq-top/run_iq_campaign.py",
                 "iq-top/run_iq_sensitivity.py",
                 "temp-core-startup-solver/run_solver_sweep.py",
                 "temp-core-accuracy-mc/run_accuracy_mc.py")

    def test_no_runner_hand_assembles_the_fleet_pdk_bridge(self):
        offenders = [f"{rel}:{n}: {line.strip()}"
                     for rel, src in self.runners().items()
                     for n, line in enumerate(src.splitlines(), start=1)
                     if self.BRIDGE.search(line)]
        self.assertEqual(offenders, [], "a runner hand-assembles the fleet-PDK bridge:\n  "
                         + "\n  ".join(offenders))

    def test_every_runner_that_renders_the_sentence_uses_the_shared_renderer(self):
        for rel, src in self.runners().items():
            if rel in self.RENDERERS:
                with self.subTest(rel):
                    self.assertIn("sim_common.fleet_pdk_sentence(", src)

    def test_no_runner_states_the_fleet_pdk_as_unreported(self):
        """Four records carried "the fleet PDK commit is not reported by the runner" as a
        literal; the runners do report it, and records are append-only, so the stale claim
        can never be corrected where it landed.  Derive it (`fleet_pdk_clause()`)."""
        offenders = [f"{rel}:{n}: {line.strip()}"
                     for rel, src in self.runners().items()
                     for n, line in enumerate(src.splitlines(), start=1)
                     if self.STALE_CLAIM.search(line)]
        self.assertEqual(offenders, [], "a runner states the fleet PDK as unreported:\n  "
                         + "\n  ".join(offenders))

    def test_no_runner_states_that_the_stamp_is_not_compared_with_the_pin(self):
        """Four records carried "recorded ... not compared with the sim/pdk.json pin" as a
        literal.  Every runner compares it now (issue #333), so the claim is false and
        records are append-only.  Derive the verdict instead of stating its absence.

        Scanned over a sliding TWO-LINE window, not line by line: all four of the original
        literals were wrapped in source, and one of them (`run_iq_campaign.py`'s "this
        record does" / " not compare that stamp with the sim/pdk.json pin") split the verb
        from its object, so a line-at-a-time grep -- the shape
        `test_no_runner_states_the_fleet_pdk_as_unreported` uses -- missed it outright.
        """
        offenders = []
        for rel, src in self.runners().items():
            lines = src.splitlines()
            flagged: list[int] = []
            for n in range(len(lines)):
                if flagged and flagged[-1] == n - 1:
                    continue  # already reported as the previous window's first line
                if self.STALE_UNCOMPARED.search(" ".join(lines[n:n + 2])):
                    flagged.append(n)
            offenders += [f"{rel}:{n + 1}: {lines[n].strip()}" for n in flagged]
        self.assertEqual(offenders, [],
                         "a runner states the fleet PDK stamp as uncompared with the pin:\n  "
                         + "\n  ".join(offenders))

    def test_every_covered_runner_records_the_three_state_verdict_field(self):
        """The field cannot be added to the shared helper and then dropped by a runner
        that rebuilds its `pdk` block by hand: it must reach the record."""
        for rel, src in self.runners().items():
            if rel not in RUNNERS:
                continue
            with self.subTest(rel):
                self.assertIsNone(self.VERDICT_ASSIGNMENT.search(src),
                                  "the verdict must come from the shared producer, not be assigned")

    # A write to the verdict field: `x["fleet_matches_pin"] = ...` (also augmented forms),
    # but NOT a read such as `x["fleet_matches_pin"] == "match"` or `!=`.
    VERDICT_ASSIGNMENT = re.compile(r"""fleet_matches_pin["']\]\s*(?:[-+*/|&^%]|//|<<|>>)?=(?!=)""")

    def test_verdict_assignment_guard_separates_writes_from_comparisons(self):
        writes = ['o["fleet_matches_pin"] = "match"', 'o["fleet_matches_pin"]="x"',
                  "o['fleet_matches_pin'] = v", 'o["fleet_matches_pin"] |= v']
        reads = ['all(o["fleet_matches_pin"] == "match" for o in xs)',
                 'if o["fleet_matches_pin"] != "match":', 'o["fleet_matches_pin"]==1']
        for w in writes:
            self.assertIsNotNone(self.VERDICT_ASSIGNMENT.search(w), w)
        for r in reads:
            self.assertIsNone(self.VERDICT_ASSIGNMENT.search(r), r)


class AnsweredRunnerPdk(unittest.TestCase):
    """Review of cbe471e5: a polled-out or pending job is no runner response; a job that ran and omitted its stamp is."""

    PIN = {"open_pdks_commit": "abc"}

    def test_a_pending_job_is_outside_the_denominator_and_an_unstamped_answer_is_inside(self):
        pending = {"job_id": "j1", "runner_pdk": {}, "client_pdk_report": {}}  # the shared walk's poll-timeout row: no netlist_matches_report
        unstamped = {"job_id": "j2", "runner_pdk": {}, "netlist_matches_report": True}
        self.assertIsNone(sim_common.answered_runner_pdk(pending))
        self.assertEqual(sim_common.answered_runner_pdk(unstamped), {})
        f = sim_common.fleet_pdk_fields([sim_common.answered_runner_pdk(r) for r in (pending,)], self.PIN)
        self.assertEqual((f["fleet_pdk_jobs"], f["fleet_pdk_reporting"]), (0, 0))
        f = sim_common.fleet_pdk_fields([sim_common.answered_runner_pdk(r) for r in (pending, unstamped)], self.PIN)
        self.assertEqual((f["fleet_pdk_jobs"], f["fleet_pdk_reporting"]), (1, 0))


if __name__ == "__main__":
    unittest.main()
