#!/usr/bin/env python3
"""Compare the ``reltol=1e-4`` units that ran on the fleet (issue #454) with their control rows.

The companion of ``compare_reltol.py`` for a grid the fleet did not admit whole.  That
harness needs all three per-rail reports; this one reads what exists under this record
and lists every other leg as not run, so a partial run can be recorded without
pretending to be the grid:

* ``grid-<name>/klt-pex.report.json`` with ``pextb-grid/request-<name>.json`` for a
  name in ``compare_reltol.SUPPLEMENTARY`` (the record's one-corner requests, read off
  its ``pextb-grid/``): a one-corner ``klt pex`` report, both legs of one planned corner.
* ``grid-<rail>-<side>.klt-sim.report.json`` with ``grid-<rail>/<side>-request.json``,
  ``grid-<rail>/<side>-dut-testbench.spice`` and ``grid-<rail>/<side>.batch-shards.json``:
  one leg of a rail, collected with ``klt sim --attach <shard map> --collect-partial``;
  its units that never ran read ``lost_shard`` and are not results.

Every leg with a value is classified with ``release_stability.py`` (unchanged) and set
beside the discharged-node control's class, release time, RESETn end value and PTAT and
CTAT at 30 ms (the control record, ``20261223-203840-fcec3c14`` by default, the ``uic``
start at the default ``reltol``).  Three files are written into the record's ``comparison/``:

* ``release-stability.tsv`` -- the classifier over every report read.
* ``partial-comparison.tsv`` -- one row per (corner, leg) of the control: the control
  class, the ``reltol=1e-4`` class or ``not_run``, the change, both release times,
  RESETn at 30 ms, PTAT and CTAT at 30 ms, the fleet job and its wall time, the first
  failing diagnostic and the source report.
* ``summary.json`` -- the counts the README quotes.

Fail closed, as ``compare_reltol.py`` does: the testbench must be the control's with
``reltol=1e-4`` on its ``.options`` line; the rail requests must be the control's; a
one-corner request must be its rail's narrowed to that corner; the control table must
reproduce; a report with a backend failure, a request or testbench hash that differs
from its committed file, a deck or DUT digest reported by the worker that differs from
the intended one, a collecting client that is not the pin, a leg that carries an operating-point diagnostic, an extraction
that is not the control's netlist or a layout hash that is not the committed stream is
refused.  A leg that ran and did not complete 30 ms is an outcome, classified
``incomplete`` and listed with its first diagnostic, as is a launched unit whose
collection failed or is indeterminate; only a unit that was never launched is ``not_run``.
A job that a submit manifest, shard map or launch receipt shows as launched and that no report
answers for is refused, naming it; so is a request with fewer reported jobs than
``fleet/submits.tsv`` records.

This is the live, CI-tested copy of the harness (issue #845), pointed at a
record with ``--record``; it loads ``compare_reltol.py`` beside it for the
shared checks, the control record (``--control``) and the one-corner requests,
which that harness reads off the record's ``pextb-grid/``.  A record's
testbench and rail requests are the control's, and each one-corner request is
its rail's narrowed; a report's ``request.path`` may name the record's own
``pextb-grid/`` or, when ``--input-origin`` names the record the inputs were
copied from and that record holds a byte-identical file, that record's
(``compare_reltol.check_report``, shared with the whole-grid harness).  The
request's content is still checked against the record's committed file by
sha256.  The derived files go into the record's ``comparison/``.

Usage:
  compare_partial.py --record DIR [--input-origin RECORD] [--control RECORD]
                                  derive the three files into DIR/comparison/
  compare_partial.py --record DIR [...] --check
                                  re-derive and byte-compare with the committed files
  compare_partial.py --selftest  synthetic inputs; only a temporary directory is written
  compare_partial.py --record DIR [...] --exercise-on-control
                                  run the derive path with the control's own one-corner
                                  report (``fs/3.630V/125C``) standing in for one of
                                  the record's; not evidence
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cr = _load("compare_reltol", HERE / "compare_reltol.py")
CheckError = cr.CheckError
check_collector_pin = cr.check_collector_pin
FAILURES = (CheckError, KeyError, IndexError, ValueError, TypeError, OSError, ZeroDivisionError, AttributeError)


def check(condition: object, message: str) -> None:
    cr.check(condition, message)

SIDES, RAILS, SUPPLEMENTARY, ALWAYS_FAILING = cr.SIDES, cr.RAILS, cr.SUPPLEMENTARY, cr.ALWAYS_FAILING
MEASUREMENTS, REQUIRED, WINDOW_END, RELEASE = cr.MEASUREMENTS, cr.REQUIRED, cr.WINDOW_END, cr.RELEASE
classifier = cr.load_classifier()
PEX, REPO, RECORDS = cr.PEX, cr.REPO, cr.RECORDS
#: The record under test and its control; rebound by ``configure`` to what ``compare_reltol.configure`` resolved.
RECORD: Path = cr.RECORD
CONTROL_RECORD: str = cr.CONTROL_RECORD


def configure(record, input_origin: str | None = None, control: str | None = None) -> tuple[Path, str, str | None]:
    """Point both harnesses at a record; ``SUPPLEMENTARY`` is ``compare_reltol``'s own dict, cleared and refilled in place."""
    global RECORD, CONTROL_RECORD
    RECORD, CONTROL_RECORD, origin = cr.configure(record, input_origin, control)
    return RECORD, CONTROL_RECORD, origin

#: The flattened schematic DUT every schematic leg must have run, as committed by an earlier record.
SCHEMATIC_DUT = RECORDS / "20261124-092216-9307a231" / "grid" / "artifacts" / "schematic-dut.flat.spice"
#: The name klt stages the schematic DUT under on a worker; the extracted one is ``<request>.pex.spice``.
SCHEMATIC_DUT_NAME = "schematic-dut.flat.spice"
#: Shard states of a unit that was never launched.
UNLAUNCHED_STATES = frozenset({"pending", "submitted"})
#: Records whose committed ``classifier_command`` was written in name order; their bytes are kept.
NAME_ORDERED_COMMAND = frozenset({"20261226-195408-8c162f5e"})
OUTPUTS = ("partial-comparison.tsv", "release-stability.tsv", "summary.json")
NOT_RUN = "not_run"
COLUMNS = (
    "rail",
    "corner",
    "leg",
    "uic_class",
    "reltol_class",
    "reltol_group",
    "change_vs_uic",
    "uic_t_release_s",
    "reltol_t_release_s",
    "uic_v_resetn_end_v",
    "reltol_v_resetn_end_v",
    "uic_v_ptat_at_30ms_v",
    "reltol_v_ptat_at_30ms_v",
    "uic_v_ctat_at_30ms_v",
    "reltol_v_ctat_at_30ms_v",
    "reltol_t_first_fall_s",
    "reltol_t_last_fall_s",
    "reltol_t_last_rise_s",
    "reltol_job_id",
    "reltol_job_state",
    "reltol_job_exit_code",
    "reltol_job_elapsed_s",
    "reltol_first_failing_diagnostic",
    "reltol_source",
    "uic_codes",
    "reltol_codes",
)
BRIEF = ("rail", "corner", "leg", "uic_class", "reltol_class", "reltol_group", "change_vs_uic", "reltol_t_release_s", "reltol_v_ptat_at_30ms_v", "reltol_v_ctat_at_30ms_v")


def staged_deck_sha256(testbench: bytes, dut_name: str) -> str:
    """The sha256 of the deck a worker runs: the committed testbench with its DUT include renamed to the
    staged DUT's file name."""
    lines = testbench.splitlines(keepends=True)
    hits = [i for i, line in enumerate(lines) if line.startswith(b".include ")]
    check(len(hits) == 1, f"the testbench has {len(hits)} .include lines, expected the one DUT include")
    lines[hits[0]] = f'.include "{dut_name}"\n'.encode()
    return cr.sha256_bytes(b"".join(lines))


def check_worker_inputs(remote: dict, testbench: bytes, side: str, request: str, expect: dict, label: str) -> None:
    """The deck and DUT the worker itself reports it staged must be the intended ones."""
    dut_name = SCHEMATIC_DUT_NAME if side == "schematic" else f"{request}.pex.spice"
    deck = (expect.get("stand_in_deck_sha256") or {}).get(side) or staged_deck_sha256(testbench, dut_name)
    want = [deck, expect["dut_sha256"][side]]
    got = [entry.get("sha256") for entry in remote.get("runner_netlist_closure") or []]
    check(got == want, f"{label}: the worker staged {got}, the intended deck and DUT are {want}")


def never_launched(shard: dict | None, job: dict | None) -> bool:
    """True only when the shard map shows the unit was never launched and the report holds no terminal job.
    Anything else without a result (a failed or indeterminate collection) is an outcome, not ``not_run``.
    An unsharded leg has no shard map (``shard`` is None): its launch receipt records a launch."""
    if shard is None or shard.get("state") not in UNLAUNCHED_STATES or shard.get("launched_at"):
        return False
    return job is None or (job.get("state") not in ("done", "failed") and job.get("exit_code") is None)


def check_op_point(diagnostics: list[dict], label: str) -> None:
    for d in diagnostics:
        check(d.get("code") not in cr.OP_POINT_CODES, f"{label}: carries the operating-point diagnostic {d.get('code')}: the operating point was not skipped")


def check_run_inputs(docs: dict) -> None:
    """Every committed request is checked against its control, whether or not its run produced a report: the
    one-corner requests that did not run are the ones a re-run submits."""
    cr.check_inputs(docs["tb"], docs["tb_control"], docs["requests"], docs["control_requests"], docs["supp_requests_all"])


def required_statuses(record: dict) -> list[str]:
    """The recorded status of each required measurement card of one corner on one leg."""
    cards = {m.get("name"): m.get("status") for m in record.get("measurements") or []}
    return [str(cards.get(name) or "missing") for name in REQUIRED]


def pex_statuses(delta: dict, corner: str, leg: str) -> list[str]:
    """The same for a ``klt pex`` report, which records each leg's card status on its delta row."""
    return [str(delta[(corner, name)].get(f"{leg}_status") or "missing") for name in REQUIRED]


def sim_report_name(name: str, side: str) -> str:
    return f"grid-{name}-{side}.klt-sim.report.json"


def grid_name(request: str) -> str:
    """A request's grid directory: ``ramp-3p630-sfn40c`` is kept as ``grid-3p630-sfn40c``."""
    return request.replace("ramp-", "")


def supp_report_name(name: str) -> str:
    return f"grid-{grid_name(name)}/klt-pex.report.json"


def sim_fleet(doc: dict) -> dict[int, dict]:
    """Fleet jobs of a ``klt sim`` report by slot: a sharded leg lists them in ``remote.fleet`` (a lost slot is
    None); an unsharded leg carries its one job in ``remote`` itself."""
    remote = (doc.get("environment") or {}).get("remote") or {}
    fleet = remote.get("fleet")
    fleet = [remote] if fleet is None else fleet
    return {i: job for i, job in enumerate(fleet) if job is not None and job.get("job_id")}


def slot_ids(doc: dict) -> dict[int, set[str]]:
    """Slot -> the job ids a sharded report itself names for it: the job it ran as and, for an unfinished slot, the
    ``environment.remote.unfinished_shards`` entry of that index. A shard map says nothing about what a report read."""
    ids = {i: {str(job["job_id"])} for i, job in sim_fleet(doc).items()}
    for entry in ((doc.get("environment") or {}).get("remote") or {}).get("unfinished_shards") or []:
        ids.setdefault(entry["index"], set()).add(str(entry.get("job_id")))
    return ids


def check_slots(doc: dict, shards: list[dict], label: str) -> None:
    """The report and the shard map speak of the same job in every slot, and the report is not older than a launch."""
    ids = slot_ids(doc)
    check(set(ids) <= set(range(len(shards))), f"{label}: the report names a slot the shard map does not have")
    for index, shard in enumerate(shards):
        got = sorted(ids.get(index, ()))
        check(got == [str(shard.get("job_id"))], f"{label}: shard {index} is {', '.join(got) or 'not named'} in the report, the shard map says {shard.get('job_id')}")
    for entry in ((doc.get("environment") or {}).get("remote") or {}).get("unfinished_shards") or []:
        check(entry.get("state") != "unlaunched" or never_launched(shards[entry["index"]], None), f"{label}: shard {entry['index']} ({entry.get('job_id')}) is unlaunched in the report and launched in the shard map: the report is older than the launch")


def sim_corner(doc: dict, corner: str) -> dict:
    """The ``klt sim`` report's own record of one corner: its cards and its raw diagnostics."""
    for record in doc.get("corners") or []:
        if record.get("corner_id") == corner:
            return record
    check(False, "the klt sim report has no record of " + corner)
    return {}


def collector_pin() -> str:
    return cr.replay_binding()["collector_pin"]


def base_request(docs: dict, grid: str) -> dict:
    """The committed request a grid directory's leg ran: a rail's own, or the one-corner request ``grid`` is named
    for. Either way it is the parsed object ``check_run_inputs`` held against the control, not a second reading."""
    return docs["requests"][grid] if grid in RAILS else docs["supp_requests_all"][f"ramp-{grid}"]


def check_leg_inputs(label: str, side: str, tb_lines: list[str], testbench: Path, request: Path, base: dict) -> None:
    """One leg's testbench and request are the committed ones but for the DUT path: the transient arguments, corners
    and measurements a unit ran are in its request."""
    lines = testbench.read_text().splitlines()
    check(len(lines) == len(tb_lines), f"{label}: testbench has {len(lines)} lines, the committed testbench {len(tb_lines)}")
    differing = [(a, b) for a, b in zip(tb_lines, lines, strict=False) if a != b]
    check([a for a, _ in differing] == [".include ../../../../../../design/netlist/temp_por_top.spice"], f"{label}: testbench differs from the committed testbench beyond the DUT include")
    check(all(b.startswith(".include \"") and b.endswith(".spice\"") for _, b in differing), f"{label}: the rewritten DUT include is {differing}")
    check(lines.count(cr.RUN_OPTIONS) == 1, f"{label}: testbench does not carry exactly one {cr.RUN_OPTIONS!r} line")
    leg_request = json.loads(request.read_text())
    drop = {"netlist", "netlist_source"}
    check({k: v for k, v in leg_request.items() if k not in drop} == {k: v for k, v in base.items() if k not in drop}, f"{label}: request differs from its committed request beyond the DUT netlist path")
    check(str(leg_request.get("netlist", "")).endswith(f"{side}-dut-testbench.spice"), f"{label}: request's netlist is {leg_request.get('netlist')!r}")
    if side == "extracted":
        check("netlist_source" in leg_request, f"{label}: extracted request names no netlist_source")
    else:
        check("netlist_source" not in leg_request, f"{label}: schematic request names a netlist_source")


def check_report_corners(doc: dict, name: str, base: dict, label: str) -> None:
    """A report's corners are exactly its committed request's: a measurement is never credited to a corner the
    request does not name, and a corner's own fields agree with its id."""
    volt = RAILS[name.split("-")[0]]
    want = sorted(f"{p}/{volt}/{t}C" for p in base["corners"]["process"] for t in base["corners"]["temperature_c"])
    records = doc.get("corners") or []
    got = sorted(str(r.get("corner_id")) for r in records)
    check(got == want, f"{label}: reports corners {got}, the committed request names {want}")
    for r in records:
        process, _, temp = cr.split_corner(r["corner_id"])
        check(r.get("process", process) == process and f"{r.get('temperature_c', temp[:-1])}C" == temp, f"{label}: {r['corner_id']} records process {r.get('process')} at {r.get('temperature_c')} C")


def check_sim_report(doc: dict, name: str, side: str, tb_lines: list[str], testbench: Path, request: Path, base: dict, launch: Path) -> dict[int, str]:
    """The fail-closed checks on one leg's ``klt sim`` report; returns shard index -> job id. ``launch`` is the
    leg's shard map (a sharded rail leg) or its launch receipt (an unsharded one-corner leg)."""
    label = sim_report_name(name, side)
    check_leg_inputs(label, side, tb_lines, testbench, request, base)
    check((doc.get("environment") or {}).get("netlist_sha256") == cr.sha256_file(testbench), f"{label}: the fleet's netlist_sha256 is not the committed testbench's")
    check(((doc.get("provenance") or {}).get("input") or {}).get("content_hash") == f"sha256:{cr.sha256_file(testbench)}", f"{label}: the worker's input content hash is not the committed testbench's")
    check_collector_pin(doc, collector_pin(), label)
    check_report_corners(doc, name, base, label)
    jobs = sim_fleet(doc)
    check(jobs, f"{label}: records no fleet job")
    launch_doc = json.loads(launch.read_text())
    if launch.name.endswith("batch-shards.json"):
        shards = launch_doc["shards"]
        check(len(shards) == launch_doc.get("hosts"), f"{label}: shard map does not hold one shard per host")
        check(len(shards) == len(((doc.get("environment") or {}).get("remote") or {}).get("fleet") or []), f"{label}: the report's fleet list and the shard map differ in length")
        check_slots(doc, shards, label)
        for index, shard in enumerate(shards):
            units = {c["corner_id"] for c in doc.get("corners") or []}
            check(set(shard["units"]) <= units, f"{label}: shard {index}'s units {shard['units']} are not corners of the report")
        return {i: sh["units"][0] for i, sh in enumerate(shards)}
    check(launch_doc.get("job_id") == jobs[0].get("job_id"), f"{label}: the receipt's job {launch_doc.get('job_id')} is not the report's {jobs[0].get('job_id')}")
    check(len(doc.get("corners") or []) == 1, f"{label}: an unsharded leg with {len(doc.get('corners') or [])} corners")
    return {0: doc["corners"][0]["corner_id"]}


def check_manifest_jobs(manifest: dict, tb: dict, label: str) -> None:
    """Each side of a one-corner report ran as the job its submit manifest names for that side."""
    attach = {leg.get("side"): leg.get("attach") for leg in manifest.get("legs", [])}
    for side in SIDES:
        ran = ((tb["sides"][side].get("environment") or {}).get("remote") or {}).get("job_id")
        check(ran and ran == attach.get(side), f"{label}: the {side} leg ran as {ran}, its submit manifest says {attach.get(side)}")


def collect(paths: dict, docs: dict, expect: dict) -> tuple[dict, list[dict]]:
    """Every (corner, leg) that has a reltol result: -> {class row, values, job, source, diagnostics}; and every
    classifier row of every report read, in the order the classifier's own command line lists them (the
    one-corner ``klt pex`` reports by name, then each rail leg's ``klt sim`` report, schematic first), so
    ``release-stability.tsv`` is the same bytes as that command's output."""
    found: dict[tuple[str, str], dict] = {}
    rows: list[dict] = []
    for name, doc in docs["supp"].items():
        corner = cr.SUPPLEMENTARY[name]
        tb = cr.only_testbench(doc, name)
        manifest = paths["supp"][name].with_name("pex-submit.json")
        if RECORDS / CONTROL_RECORD not in paths["supp"][name].parents:  # the control stand-in has neither
            check_manifest_jobs(json.loads(manifest.read_text()), tb, supp_report_name(name))
            for side in SIDES:
                stem = paths["supp"][name].parent / f"00-request-{name}.{side}"
                check_leg_inputs(f"{supp_report_name(name)}: {side}", side, docs["tb"].decode().splitlines(), Path(f"{stem}-dut-testbench.spice"), Path(f"{stem}-request.json"), base_request(docs, grid_name(name)))
        delta = cr.index_rows(doc["delta"], MEASUREMENTS)
        jobs = {side: cr.fleet_jobs(tb, side, name) for side in SIDES}
        legs = classifier.pex_legs(doc, supp_report_name(name))
        rows += legs
        for leg in legs:
            key = (leg["corner_id"], leg["leg"])
            check(key == (corner, leg["leg"]), f"{supp_report_name(name)}: classifies {key}")
            check(key not in found, f"{key}: a second one-corner report")
            diags = cr.corner_records(tb, leg["leg"])[corner].get("diagnostics") or []
            remote = (tb["sides"][leg["leg"]].get("environment") or {}).get("remote") or {}
            if any(delta[(corner, m)].get(f"{leg['leg']}_value") is not None for m in MEASUREMENTS):
                check_worker_inputs(remote, expect["deck_testbench"], leg["leg"], name, expect, f"{supp_report_name(name)}: {leg['leg']}")
            found[key] = {"class": leg, "cards": pex_statuses(delta, corner, leg["leg"]), "values": {m: delta[(corner, m)].get(f"{leg['leg']}_value") for m in MEASUREMENTS}, "jobs": jobs[leg["leg"]], "source": supp_report_name(name), "diagnostics": diags, "codes": "+".join(d.get("code", "") for d in diags)}
    for (name, side), doc in docs["sim"].items():
        label = sim_report_name(name, side)
        corner_of = check_sim_report(doc, name, side, docs["tb"].decode().splitlines(), paths["sim_testbenches"][(name, side)], paths["sim_requests"][(name, side)], base_request(docs, name), paths["sim_launch"][(name, side)])
        jobs = sim_fleet(doc)
        legs = classifier.sim_legs(doc, label, side)
        rows += legs
        by_corner = {leg["corner_id"]: leg for leg in legs}
        launch = json.loads(paths["sim_launch"][(name, side)].read_text())
        shards = launch.get("shards")
        for index, corner in sorted(corner_of.items()):
            shard = shards[index] if shards is not None else None
            job = jobs.get(index)
            leg = by_corner[corner]
            record = sim_corner(doc, corner)
            diags = record.get("diagnostics") or []
            values = {m["name"]: classifier._num(m.get("value")) for m in record.get("measurements") or []}
            measured = leg["v_resetn_end_v"] is not None or any(v is not None for v in values.values())
            if not measured and any(d.get("code") == cr.LOST_CODE for d in diags) and never_launched(shard, job):
                continue
            check_op_point(diags, f"{label}: {corner}")
            if measured:
                check(job, f"{label}: {corner} has values but no fleet job")
                check_worker_inputs(job, expect["deck_testbench"], side, f"ramp-{name}", expect, f"{label}: {corner}")
            key = (corner, side)
            check(key not in found, f"{key}: held by two reports")
            job = job or {"job_id": (shard or launch).get("job_id")}
            found[key] = {"class": leg, "cards": required_statuses(record), "values": values, "jobs": [job], "source": label, "diagnostics": diags, "codes": "+".join(d.get("code", "") for d in diags)}
    return found, rows


def build(paths: dict, docs: dict, expect: dict) -> dict[str, str]:
    corners = expect["corners"]
    check_run_inputs(docs)
    control_all = [r for rail in RAILS for r in classifier.pex_legs(docs["control"][rail], cr.report_name(rail))]
    control_all += classifier.pex_legs(docs["control_supp"], cr.CONTROL_SUPP_REPORT)
    check(classifier.render_tsv(control_all) == docs["control_table"], "control: the classifier table differs from the one committed in the control record")
    control_main = {(r["corner_id"], r["leg"]): r for r in control_all if r["report"] != cr.CONTROL_SUPP_REPORT}
    control_supp = {(r["corner_id"], r["leg"]): r for r in control_all if r["report"] == cr.CONTROL_SUPP_REPORT}
    control = {key: control_supp.get(key, control_main[key]) for key in control_main}
    check(len(control) == 2 * len(corners), "the control does not classify every (corner, leg)")
    control_delta = {rail: cr.index_rows(docs["control"][rail]["delta"], MEASUREMENTS) for rail in RAILS}
    control_supp_delta = cr.index_rows(docs["control_supp"]["delta"], MEASUREMENTS)
    control_codes = {cr.report_name(rail): cr.side_codes(cr.only_testbench(docs["control"][rail], "")) for rail in RAILS}
    control_codes[cr.CONTROL_SUPP_REPORT] = cr.side_codes(cr.only_testbench(docs["control_supp"], ""))

    jobs: dict[str, dict] = {}
    for name, doc in docs["supp"].items():
        report = supp_report_name(name)
        check_collector_pin(doc, collector_pin(), report)
        jobs[report] = cr.check_report(doc, report, expect["supp_request_paths"][name], expect["supp_request_rels"][name], expect["tb_sha256"], [cr.SUPPLEMENTARY[name]])
        check(doc["extraction"]["netlist_sha256"] == expect["extraction_sha256"], f"{report}: extraction is not the control's committed netlist")
        check(doc["provenance"]["input"]["content_hash"] == f"sha256:{expect['layout_sha256']}", f"{report}: layout hash differs from the committed stream")
    check(not docs["supp"] or all(c in corners for c in ALWAYS_FAILING), "the control corners do not include the issue's four always-failing corners")
    for c in ALWAYS_FAILING:
        check(control_main[(c, "extracted")]["class"] != "sustained_release", f"control: {c} releases and holds, so it is not one of the four always-failing corners")

    found, classified = collect(paths, docs, expect)
    table: list[dict] = []
    for corner in sorted(corners, key=lambda c: (cr.order_key(c), c)):
        rail = cr.rail_of(corner)
        for leg in SIDES:
            before = control[(corner, leg)]
            hit = found.get((corner, leg))
            after = hit["class"] if hit else None
            complete = bool(after and after["complete"])
            c_delta = control_supp_delta if corner == cr.CONTROL_SUPP_CORNER else control_delta[rail]
            r_values = hit["values"] if hit else {}
            job = (hit["jobs"][0] if hit and hit["jobs"] else None)
            row = {
                "rail": rail,
                "corner": corner,
                "leg": leg,
                "uic_class": before["class"],
                "reltol_class": after["class"] if after else NOT_RUN,
                "reltol_group": cr.group_of(after["class"], after["complete"]) if after else NOT_RUN,
                "change_vs_uic": cr.change_of(before["class"], after["class"], after["complete"]) if after else NOT_RUN,
                "uic_t_release_s": before["t_release_s"],
                "reltol_t_release_s": after["t_release_s"] if after else None,
                "uic_v_resetn_end_v": before["v_resetn_end_v"],
                "reltol_v_resetn_end_v": after["v_resetn_end_v"] if after else None,
                "uic_v_ptat_at_30ms_v": c_delta[(corner, "v_ptat_at_30ms")].get(f"{leg}_value"),
                "reltol_v_ptat_at_30ms_v": r_values.get("v_ptat_at_30ms"),
                "uic_v_ctat_at_30ms_v": c_delta[(corner, "v_ctat_at_30ms")].get(f"{leg}_value"),
                "reltol_v_ctat_at_30ms_v": r_values.get("v_ctat_at_30ms"),
                "reltol_t_first_fall_s": after["t_first_fall_s"] if after else None,
                "reltol_t_last_fall_s": after["t_last_fall_s"] if after else None,
                "reltol_t_last_rise_s": after["t_last_rise_s"] if after else None,
                "reltol_job_id": job["job_id"] if job else None,
                "reltol_job_state": job.get("state") if job else None,
                "reltol_job_exit_code": job.get("exit_code") if job else None,
                "reltol_job_elapsed_s": job.get("elapsed_seconds") if job else None,
                "reltol_first_failing_diagnostic": cr.first_failing(hit["diagnostics"], after) if after else "",
                "reltol_source": hit["source"] if hit else "",
                "uic_codes": control_codes[cr.CONTROL_SUPP_REPORT if corner == cr.CONTROL_SUPP_CORNER else cr.report_name(rail)].get((corner, leg), ""),
                "reltol_codes": hit["codes"] if hit else "",
            }
            table.append(row)

    def leg_row(corner: str, leg: str) -> dict:
        return next(r for r in table if r["corner"] == corner and r["leg"] == leg)

    def brief(r: dict) -> dict:
        return {k: r[k] for k in BRIEF}

    def ptat_state(r: dict, run_name: str) -> str:
        v = r[f"{run_name}_v_ptat_at_30ms_v"]
        if v is None:
            return "no_value"
        return "within_rails" if 0.0 <= v <= float(cr.split_corner(r["corner"])[1][:-1]) else ("below_ground" if v < 0 else "above_rail")

    ran = [r for r in table if r["reltol_class"] != NOT_RUN]
    ext = [leg_row(c, "extracted") for c in corners]
    sch = [leg_row(c, "schematic") for c in corners]
    vf = {c: float(cr.split_corner(c)[1][:-1]) for c in corners}
    elapsed = [(r["corner"], r["leg"], r["reltol_job_elapsed_s"]) for r in table if r["reltol_job_elapsed_s"] is not None]
    sch_drift = [(r["corner"], abs((r["reltol_t_release_s"] - r["uic_t_release_s"]) / r["uic_t_release_s"])) for r in sch if r["uic_t_release_s"] and r["reltol_t_release_s"]]
    ext_drift = [(r["corner"], abs((r["reltol_t_release_s"] - r["uic_t_release_s"]) / r["uic_t_release_s"])) for r in ext if r["uic_t_release_s"] and r["reltol_t_release_s"]]
    vs_sch = [(r["corner"], cr.relative(leg_row(r["corner"], "schematic")["reltol_t_release_s"], r["reltol_t_release_s"])) for r in ext if r["reltol_group"] == "sustained_release" and leg_row(r["corner"], "schematic")["reltol_t_release_s"]]
    run_legs = [r for r in table if r["reltol_class"] != NOT_RUN]
    run_classes = {(r["corner"], r["leg"]): {"class": r["reltol_class"], "complete": r["reltol_group"] != "aborted_or_incomplete"} for r in run_legs}
    by_class = {leg: cr.count(r["reltol_class"] for r in run_legs if r["leg"] == leg) for leg in SIDES}
    def control_cards(corner: str, leg: str) -> list[str]:
        delta = control_supp_delta if corner == cr.CONTROL_SUPP_CORNER else control_delta[cr.rail_of(corner)]
        return pex_statuses(delta, corner, leg)

    required_cards = {
        "unit": "one required measurement card (" + ", ".join(REQUIRED) + ") of one corner on one leg, by its recorded status",
        "uic_all_legs": cr.count(s for c in corners for leg in SIDES for s in control_cards(c, leg)),
        "uic_at_run_legs": cr.count(s for r in run_legs for s in control_cards(r["corner"], r["leg"])),
        "reltol_run_legs": cr.count(s for r in run_legs for s in found[(r["corner"], r["leg"])]["cards"]),
    }
    # The command lists the one-corner reports in the order ``release-stability.tsv`` holds them.
    command_order = sorted(docs["supp"]) if RECORD.name in NAME_ORDERED_COMMAND else list(docs["supp"])
    summary = {
        "record": RECORD.name,
        "control": CONTROL_RECORD,
        "change": {"control_options": cr.CONTROL_OPTIONS, "run_options": cr.RUN_OPTIONS, "analysis_args": cr.ANALYSIS_ARGS, "requests": "byte-identical to the control's; the one-corner requests are the rails' narrowed"},
        "corners": len(corners),
        "sources": {
            "one_corner_reports": sorted(docs["supp"]),
            "leg_reports": [sim_report_name(n, s) for n, s in docs["sim"]],
            "classifier_command": "python3 -I ../../release_stability.py "
            + " ".join([supp_report_name(n) for n in command_order] + [f"{leg}={sim_report_name(r, s)}" for r, s in docs["sim"] for leg in [s]]),
        },
        "legs_run": len(run_legs),
        "legs_not_run": 2 * len(corners) - len(run_legs),
        "not_run_by_leg": {leg: sorted(r["corner"] for r in table if r["leg"] == leg and r["reltol_class"] == NOT_RUN) for leg in SIDES},
        "reports": {supp_report_name(n): cr.report_counts(d) for n, d in docs["supp"].items()} | {sim_report_name(r, s): cr.report_counts(d) for (r, s), d in docs["sim"].items()},
        "fleet": jobs,
        "fleet_sim": {sim_report_name(r, s): {str(i): {k: j.get(k) for k in ("job_id", "state", "exit_code", "instance_type", "elapsed_seconds", "ami_id", "runner_klt_version", "runner_compatibility")} for i, j in sim_fleet(d).items()} for (r, s), d in docs["sim"].items()},
        "unfinished_sim": {sim_report_name(r, s): ((d.get("environment") or {}).get("remote") or {}).get("unfinished_shards") or [] for (r, s), d in docs["sim"].items()},
        "unfinished_pex": {supp_report_name(n): d.get("unfinished") or [] for n, d in docs["supp"].items()},
        "required_cards": required_cards,
        "class_counts_run": by_class,
        "class_counts_control_at_run_legs": {leg: cr.count(r["uic_class"] for r in run_legs if r["leg"] == leg) for leg in SIDES},
        "reltol_groups": {leg: cr.count(r["reltol_group"] for r in run_legs if r["leg"] == leg) for leg in SIDES},
        "change_counts": {leg: cr.count(r["change_vs_uic"].split(":")[0] for r in run_legs if r["leg"] == leg) for leg in SIDES},
        "class_changes": [brief(r) for r in run_legs if r["change_vs_uic"] != "unchanged"],
        "not_completed": [brief(r) | {"diagnostic": r["reltol_first_failing_diagnostic"], "job_elapsed_s": r["reltol_job_elapsed_s"]} for r in table if r["reltol_group"] == "aborted_or_incomplete"],
        "timed_out_legs": [brief(r) | {"job_elapsed_s": r["reltol_job_elapsed_s"]} for r in table if r["reltol_group"] == "aborted_or_incomplete" and (r["reltol_job_elapsed_s"] or 0) >= cr.UNIT_TIMEOUT_S],
        "completed_without_release": [brief(r) | {"diagnostic": r["reltol_first_failing_diagnostic"]} for r in ext if r["reltol_class"] in ("no_release", "released_unsettled", "inconsistent")],
        "always_failing_four": {c: {leg: {"uic": leg_row(c, leg)["uic_class"], "reltol": leg_row(c, leg)["reltol_class"], "reltol_t_release_s": leg_row(c, leg)["reltol_t_release_s"], "reltol_v_ptat_at_30ms_v": leg_row(c, leg)["reltol_v_ptat_at_30ms_v"], "reltol_job_elapsed_s": leg_row(c, leg)["reltol_job_elapsed_s"], "diagnostic": leg_row(c, leg)["reltol_first_failing_diagnostic"]} for leg in SIDES} for c in ALWAYS_FAILING},
        "ptat_at_30ms": {
            label: {
                "extracted_state": {state: sorted(r["corner"] for r in ext if ptat_state(r, label) == state and (label == "uic" or r["reltol_class"] != NOT_RUN)) for state in ("within_rails", "below_ground", "above_rail", "no_value")},
                "extracted_range": cr.value_range(r[f"{label}_v_ptat_at_30ms_v"] for r in ext if label == "uic" or r["reltol_class"] != NOT_RUN),
                "schematic_state": {state: sorted(r["corner"] for r in sch if ptat_state(r, label) == state and (label == "uic" or r["reltol_class"] != NOT_RUN)) for state in ("within_rails", "below_ground", "above_rail", "no_value")},
                "schematic_range": cr.value_range(r[f"{label}_v_ptat_at_30ms_v"] for r in sch if label == "uic" or r["reltol_class"] != NOT_RUN),
            }
            for label in ("uic", "reltol")
        },
        "t_release_drift_vs_uic": {"schematic": cr.worst(sch_drift), "extracted": cr.worst(ext_drift), "over_1pct": sorted(c for c, d in sch_drift + ext_drift if d > 0.01)},
        "extracted_release_vs_schematic_pct": {"corners": len(vs_sch), **({"min": cr.value_range(p for _, p in vs_sch)[0], "max": cr.value_range(p for _, p in vs_sch)[1]} if vs_sch else {})},
        "job_elapsed_seconds": {"legs_timed": len(elapsed), "slowest": dict(zip(("corner", "leg", "seconds"), max(elapsed, key=lambda x: x[2]), strict=True)) if elapsed else None, "unit_timeout_s": cr.UNIT_TIMEOUT_S, "over_600s": sorted([list(x) for x in elapsed if x[2] is not None and x[2] > 600], key=lambda x: -x[2]), "all": sorted([list(x) for x in elapsed], key=lambda x: -x[2])},
        "operating_point_diagnostics": {"uic_all_legs": cr.op_point_counts(control_codes, list(control_codes)), "reltol_run_legs": cr.count(code for r in run_legs for code in str(r["reltol_codes"]).split("+") if code in cr.OP_POINT_CODES)},
    }
    for c in ALWAYS_FAILING:
        summary["always_failing_four"][c]["extracted"]["ptat_state"] = ptat_state(leg_row(c, "extracted"), "reltol") if leg_row(c, "extracted")["reltol_class"] != NOT_RUN else "not_run"
    abort = [r for r in table if any(code in cr.ABORT_CODES for code in str(r["reltol_codes"]).split("+"))]
    summary["abort_diagnostic_legs"] = [brief(r) for r in abort]
    stability = classifier.render_tsv(classified)
    return {
        "partial-comparison.tsv": cr.render_tsv(COLUMNS, table),
        "release-stability.tsv": stability,
        "summary.json": json.dumps(summary, indent=2, sort_keys=True) + "\n",
    } | cr.binding_output()


def launched_legs(grid: Path) -> dict[str, list[str]]:
    """side -> the job ids this grid directory's submit manifest, shard map or launch receipt shows as launched."""
    launched: dict[str, set[str]] = {}
    manifest = grid / "pex-submit.json"
    if manifest.exists():
        for leg in json.loads(manifest.read_text())["legs"]:
            if not leg.get("attach"):
                continue
            if not leg.get("sharded"):
                launched.setdefault(leg["side"], set()).add(str(leg["attach"]))
            elif not (grid / f"{leg['side']}.batch-shards.json").exists():
                # a sharded leg's ``attach`` is the path of its shard map, not a job: without the map its jobs are unknown
                launched.setdefault(leg["side"], set()).add(f"of the uncollected shard map {leg['attach']}")
    for side in SIDES:
        shards = grid / f"{side}.batch-shards.json"
        if shards.exists():
            for shard in json.loads(shards.read_text())["shards"]:
                if not never_launched(shard, None):
                    launched.setdefault(side, set()).add(str(shard.get("job_id")))
        receipt = grid / f"{side}.batch-receipt.json"
        if receipt.exists():
            launched.setdefault(side, set()).add(str(json.loads(receipt.read_text()).get("job_id")))
    return {side: sorted(jobs) for side, jobs in launched.items()}


def report_keys(reports: Path) -> tuple[list[str], list[str], list[tuple[str, str]]]:
    """(grid names, one-corner requests with a ``klt pex`` report, rail or one-corner legs with a ``klt sim`` report)."""
    cr.check_declared_grids(reports)
    present = list(cr.SUPPLEMENTARY)
    names = [*RAILS, *(grid_name(n) for n in present)]
    supp = [n for n in present if (reports / supp_report_name(n)).exists()]
    sim = [(name, side) for name in names for side in SIDES if (reports / sim_report_name(name, side)).exists()]
    return names, supp, sim


def accounted_jobs(reports: Path) -> dict[tuple[str, str], set[str]]:
    """(grid name, side) -> the job ids that leg's report answers for: the jobs it ran as and, for a sharded leg,
    every launched shard of its map that the report names in the same slot (one whose collection failed has no fleet
    entry but is an unfinished shard of the report)."""
    _, supp, sim = report_keys(reports)
    out: dict[tuple[str, str], set[str]] = {}
    for n in supp:
        tb = cr.only_testbench(json.loads((reports / supp_report_name(n)).read_text()), n)
        for side in SIDES:
            out.setdefault((grid_name(n), side), set()).update(str(j["job_id"]) for j in sim_fleet(tb["sides"][side]).values())
    for name, side in sim:
        jobs = out.setdefault((name, side), set())
        doc = json.loads((reports / sim_report_name(name, side)).read_text())
        jobs.update(str(j["job_id"]) for j in sim_fleet(doc).values())
        ids = slot_ids(doc)
        shards = reports / f"grid-{name}" / f"{side}.batch-shards.json"
        if shards.exists():
            jobs.update(str(s.get("job_id")) for i, s in enumerate(json.loads(shards.read_text())["shards"]) if not never_launched(s, None) and str(s.get("job_id")) in ids.get(i, ()))
    return out


def unreported_launches(reports: Path) -> list[tuple[str, str, str]]:
    """(grid name, side, job id) of every job the launch evidence names that no report of that leg answers for."""
    accounted = accounted_jobs(reports)
    return [
        (name, side, job)
        for name in report_keys(reports)[0]
        for side, jobs in sorted(launched_legs(reports / f"grid-{name}").items())
        for job in jobs
        if job not in accounted.get((name, side), set())
    ]


def submit_totals(table: Path) -> dict[str, int]:
    """grid name -> the distinct jobs the submit table records as launched by that request (its cumulative count)."""
    lines = table.read_text().splitlines()
    header = lines[0].split("\t")
    totals: dict[str, int] = {}
    for line in lines[1:]:
        row = dict(zip(header, line.split("\t"), strict=False))
        name = grid_name(row["request"])
        totals[name] = max(totals.get(name, 0), int(row["shards_launched_by_request_after_attempt"]))
    return totals


def check_launches_reported(reports: Path) -> None:
    """A launched job that no report answers for is a collection error, never ``not_run``. Jobs are matched one by
    one, so a report of one job does not hide a second launch on the same leg. Where ``reports`` holds the submit
    table (``fleet/submits.tsv``), each request must also account for as many jobs as the table records, which
    catches a request whose launch files are gone altogether."""
    missing: dict[tuple[str, str], list[str]] = {}
    for name, side, job in unreported_launches(reports):
        missing.setdefault((name, side), []).append(job)
    problems = [f"grid-{name} {side} leg: job(s) {', '.join(jobs)}" for (name, side), jobs in missing.items()]
    table = reports / "fleet" / "submits.tsv"
    if not table.exists() and reports == RECORD:
        problems.append("fleet/submits.tsv is missing")
    if table.exists():
        accounted = accounted_jobs(reports)
        totals = submit_totals(table)
        for name in sorted(set(totals) | {name for (name, _), found in accounted.items() if found}):
            total = totals.get(name, 0)
            jobs = sorted(set().union(*(accounted.get((name, side), set()) for side in SIDES)))
            if len(jobs) > total:
                problems.append(f"request ramp-{name}: fleet/submits.tsv omits launches, it records {total} job(s) and the reports show {len(jobs)} ({', '.join(jobs)})")
            if len(jobs) < total:
                problems.append(f"request ramp-{name}: fleet/submits.tsv records {total} launched job(s), the reports answer for {len(jobs)} ({', '.join(jobs) or 'none'})")
    check(not problems, "launched but no report collected: " + "; ".join(problems))


def default_paths(reports: Path | None = None, require_complete: bool = True) -> dict:
    """``reports`` holds the collected files (``grid-*``), the record's by default; the committed inputs are always
    the record's. ``require_complete=False`` reads what is there without the launch accounting: the installer's view of
    the record before it places a retry."""
    reports = RECORD if reports is None else reports
    control = RECORDS / CONTROL_RECORD
    rel = RECORD.relative_to(REPO)
    present = list(cr.SUPPLEMENTARY)
    _, supp, sim = report_keys(reports)
    if require_complete:
        check_launches_reported(reports)
    return {
        "tb": RECORD / "pextb-grid" / "tb-ramp.spice",
        "tb_control": control / "pextb-grid" / "tb-ramp.spice",
        "requests": {rail: RECORD / "pextb-grid" / f"request-ramp-{rail}.json" for rail in RAILS},
        "control_requests": {rail: control / "pextb-grid" / f"request-ramp-{rail}.json" for rail in RAILS},
        "supp_requests": {n: RECORD / "pextb-grid" / f"request-{n}.json" for n in supp},
        "supp_requests_all": {n: RECORD / "pextb-grid" / f"request-{n}.json" for n in present},
        "control_table": control / "comparison" / "release-stability.tsv",
        "control": {rail: control / f"grid-{rail}" / "klt-pex.report.json" for rail in RAILS},
        "control_supp": control / cr.CONTROL_SUPP_REPORT,
        "supp": {n: reports / f"grid-{grid_name(n)}" / "klt-pex.report.json" for n in supp},
        "sim": {(name, side): reports / sim_report_name(name, side) for name, side in sim},
        "sim_requests": {(name, side): reports / f"grid-{name}" / f"{side}-request.json" for name, side in sim},
        "sim_testbenches": {(name, side): reports / f"grid-{name}" / f"{side}-dut-testbench.spice" for name, side in sim},
        "sim_launch": {(name, side): next(p for p in (reports / f"grid-{name}" / f"{side}.batch-shards.json", reports / f"grid-{name}" / f"{side}.batch-receipt.json") if p.exists()) for name, side in sim},
        "extraction": RECORDS / cr.EXTRACTION_RECORD / "grid" / "temp_por_top.pex.spice",
        "layout": REPO / "layout" / "temp_por_top" / "temp_por_top.gds",
        "schematic_dut": SCHEMATIC_DUT,
        "rel": rel,
    }


def load_docs(paths: dict) -> tuple[dict, dict]:
    """The committed requests are parsed once: the rail requests into ``requests`` and each declared one-corner
    request into ``supp_requests_all``, and every check that names a request takes it from there.
    ``paths["supp_requests"]``, the report-bearing subset, stays paths: only the hash and the request path a report
    names are checked against them."""
    docs = {
        "tb": paths["tb"].read_bytes(),
        "tb_control": paths["tb_control"].read_bytes(),
        "requests": {rail: json.loads(p.read_text()) for rail, p in paths["requests"].items()},
        "control_requests": {rail: json.loads(p.read_text()) for rail, p in paths["control_requests"].items()},
        "supp_requests_all": {n: json.loads(p.read_text()) for n, p in paths["supp_requests_all"].items()},
        "control_table": paths["control_table"].read_text(),
        "control": {rail: json.loads(p.read_text()) for rail, p in paths["control"].items()},
        "control_supp": json.loads(paths["control_supp"].read_text()),
        "supp": {n: json.loads(p.read_text()) for n, p in paths["supp"].items()},
        "sim": {k: json.loads(p.read_text()) for k, p in paths["sim"].items()},
    }
    seen = {c for rail in RAILS for c, _ in cr.index_rows(docs["control"][rail]["delta"], MEASUREMENTS)}
    rel = paths["rel"]
    expect = {
        "corners": sorted(seen, key=lambda c: (cr.order_key(c), c)),
        "supp_request_paths": paths["supp_requests"],
        "supp_request_rels": {n: (rel / "pextb-grid" / f"request-{n}.json").as_posix() for n in paths["supp_requests"]},
        "tb_sha256": cr.sha256_bytes(docs["tb"]),
        "extraction_sha256": cr.sha256_file(paths["extraction"]),
        "layout_sha256": cr.replay_binding()["layout_sha256"],
        "deck_testbench": docs["tb"],
        "dut_sha256": {"schematic": cr.sha256_file(paths["schematic_dut"]), "extracted": cr.sha256_file(paths["extraction"])},
    }
    return docs, expect


def exercise_on_control() -> int:
    """The derive path with the control's own one-corner report (``fs/3.630V/125C``) standing in for one of
    this record's. Not evidence; nothing is written. The checks that name the run's own identity (its
    testbench hash and request path) are answered for the stand-in; every other check runs as it will on
    the real report."""
    paths = default_paths()
    control = RECORDS / CONTROL_RECORD
    name = "ramp-3p630-fs125c"
    cr.SUPPLEMENTARY.clear()
    cr.SUPPLEMENTARY[name] = cr.CONTROL_SUPP_CORNER
    paths["supp_requests"] = {name: control / "pextb-grid" / f"request-{name}.json"}
    paths["supp_requests_all"] = dict(paths["supp_requests"])
    paths["supp"] = {name: control / cr.CONTROL_SUPP_REPORT}
    paths["sim"] = {}
    try:
        docs, expect = load_docs(paths)
        expect["tb_sha256"] = cr.sha256_bytes(docs["tb_control"])
        expect["deck_testbench"] = docs["tb_control"]
        expect["supp_request_rels"] = {name: (control.relative_to(REPO) / "pextb-grid" / f"request-{name}.json").as_posix()}
        legs = cr.only_testbench(docs["supp"][name], name)["sides"]
        expect["stand_in_deck_sha256"] = {side: legs[side]["environment"]["remote"]["runner_netlist_closure"][0]["sha256"] for side in SIDES}
        outputs = build(paths, docs, expect)
    except FAILURES as e:
        print(f"FAIL {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    legs = outputs["partial-comparison.tsv"].count("\n") - 1
    ran = sum(1 for line in outputs["partial-comparison.tsv"].splitlines()[1:] if line.split("\t")[4] != NOT_RUN)
    print(f"exercise on the control's one-corner report: ok ({legs} legs, {ran} with a stand-in value; not evidence, nothing written)")
    return 0


def selftest() -> int:
    failures = 0

    def expect_error(fn, want: str) -> int:
        try:
            fn()
        except FAILURES as e:
            return 0 if want in str(e) else 1
        return 1

    sim = {"environment": {"remote": {"fleet": [None, {"job_id": "klt-sim-000000000002"}, {"job_id": "klt-sim-000000000003"}]}}, "corners": []}
    jobs = sim_fleet(sim)
    if sorted(jobs) != [1, 2] or jobs[1]["job_id"] != "klt-sim-000000000002":
        failures += 1
    if failures == 0 and sim_fleet({"environment": {"remote": {"job_id": "klt-sim-000000000001"}}}) != {0: {"job_id": "klt-sim-000000000001"}}:
        failures += 1
    rows = [{"corner": "tt/2.970V/-40C", "leg": "schematic", "reltol_class": NOT_RUN, "reltol_group": NOT_RUN, "change_vs_uic": NOT_RUN, "reltol_t_release_s": None, "reltol_v_ptat_at_30ms_v": None, "reltol_v_ctat_at_30ms_v": None}]
    rendered = cr.render_tsv(COLUMNS, [{**{c: None for c in COLUMNS}, **rows[0], "rail": "2p970", "uic_class": "sustained_release"}])
    if rendered.count("\n") != 2 or rendered.splitlines()[1].split("\t")[4] != NOT_RUN:
        failures += 1
    if cr.change_of("sustained_release", "sustained_release", True) != "unchanged" or cr.change_of("no_release", "incomplete", False) != "incomplete":
        failures += 1
    # Negative cases: each check must refuse (or keep visible) the altered input.
    tb = b'* bench\n.include ../dut.spice\n.end\n'
    expect = {"dut_sha256": {"schematic": "d" * 64, "extracted": "e" * 64}}
    good = {"runner_netlist_closure": [{"sha256": staged_deck_sha256(tb, SCHEMATIC_DUT_NAME)}, {"sha256": "d" * 64}]}
    check_worker_inputs(good, tb, "schematic", "ramp-x", expect, "leg")
    for i in (0, 1):
        bad = {"runner_netlist_closure": [dict(e) for e in good["runner_netlist_closure"]]}
        bad["runner_netlist_closure"][i]["sha256"] = "0" * 64
        failures += expect_error(lambda bad=bad: check_worker_inputs(bad, tb, "schematic", "ramp-x", expect, "leg"), "the worker staged")
    failures += expect_error(lambda: check_collector_pin({"provenance": {"klt_git_commit": "0" * 40}}, "ae519b7923a1", "pex"), "collecting client")
    pending = {"state": "pending", "launched_at": None}
    failures += 0 if never_launched(pending, None) else 1
    failures += 1 if never_launched(pending, {"state": "failed", "exit_code": "1"}) else 0
    failures += 1 if never_launched({"state": "launched", "launched_at": "t"}, None) else 0
    failures += 1 if never_launched({"state": "launching", "launched_at": None}, None) else 0
    failures += 1 if never_launched(None, None) else 0
    failures += expect_error(lambda: check_op_point([{"code": "dc_homotopy_recovery"}], "leg"), "operating-point diagnostic")
    delta = {("c", REQUIRED[0]): {"schematic_status": "pass"}, ("c", REQUIRED[1]): {"schematic_status": "error"}}
    failures += 0 if pex_statuses(delta, "c", "schematic") == ["pass", "error"] else 1
    errored = {"measurements": [{"name": REQUIRED[0], "status": "pass"}, {"name": REQUIRED[1], "status": "error", "value": None}]}
    failures += 0 if required_statuses(errored)[:2] == ["pass", "error"] else 1
    # The one-corner requests are read off the record's pextb-grid/, every request that is not a rail's, in name order.
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "pextb-grid").mkdir()
        for n in ("ramp-2p970", "ramp-3p300", "ramp-3p630", "ramp-3p630-sf27c", "ramp-2p970-ssn40c"):
            (Path(tmp) / "pextb-grid" / f"request-{n}.json").write_text("{}")
        if list(cr.derive_supplementary(Path(tmp))) != ["ramp-2p970-ssn40c", "ramp-3p630-sf27c"]:
            failures += 1
        (Path(tmp) / "pextb-grid" / "request-ramp-x.json").write_text("{}")
        failures += expect_error(lambda: cr.derive_supplementary(Path(tmp)), "names neither a rail request nor a one-corner request")
    # A request with no report yet is still checked: a shortened transient on an outstanding corner is refused.
    # The record's one-corner requests stand in as a fixture, as ``compare_reltol.selftest`` sets them; a leg's
    # base request is the same parsed object, for a one-corner grid and for a rail alike.
    base = {"analysis": {"kind": "tran", "args": cr.ANALYSIS_ARGS}, "measurements": [{"name": m} for m in MEASUREMENTS], "corners": {"process": ["tt", "sf"], "temperature_c": [-40, 27]}}
    name = "ramp-3p630-sf27c"
    narrowed = {**base, "corners": {"process": ["sf"], "temperature_c": [27]}}
    saved = dict(cr.SUPPLEMENTARY)
    cr.SUPPLEMENTARY.clear()
    cr.SUPPLEMENTARY[name] = "sf/3.630V/27C"
    try:
        docs = {"tb": cr.RUN_OPTIONS.encode(), "tb_control": cr.CONTROL_OPTIONS.encode(), "requests": {r: base for r in RAILS}, "control_requests": {r: base for r in RAILS}, "supp_requests_all": {name: narrowed}}
        check_run_inputs(docs)
        if base_request(docs, grid_name(name)) is not narrowed or base_request(docs, "3p630") is not base:
            failures += 1
        docs["supp_requests_all"] = {name: {**narrowed, "analysis": {"kind": "tran", "args": "1u 1m"}}}
        failures += expect_error(lambda: check_run_inputs(docs), "narrowed to")
    finally:
        cr.SUPPLEMENTARY.clear()
        cr.SUPPLEMENTARY.update(saved)
    ran = {"sides": {s: {"environment": {"remote": {"job_id": f"job-{s}"}}} for s in SIDES}}
    check_manifest_jobs({"legs": [{"side": s, "attach": f"job-{s}"} for s in SIDES]}, ran, "pex")
    swapped = {"legs": [{"side": s, "attach": f"job-{o}"} for s, o in zip(SIDES, reversed(SIDES))]}
    failures += expect_error(lambda: check_manifest_jobs(swapped, ran, "pex"), "submit manifest")
    # A launched job no report answers for is refused and named, whichever file records the launch and even beside
    # a report of another job of the same leg; a leg that was never launched is not.
    with tempfile.TemporaryDirectory() as tmp:
        reports = Path(tmp)
        grid = reports / "grid-3p630"
        grid.mkdir()
        refused = lambda want: expect_error(lambda: check_launches_reported(reports), want)
        report = lambda side, job: (reports / sim_report_name("3p630", side)).write_text(json.dumps({"environment": {"remote": {"job_id": job}}}))
        (grid / "schematic.batch-shards.json").write_text(json.dumps({"shards": [pending]}))
        check_launches_reported(reports)
        (grid / "schematic.batch-shards.json").write_text(json.dumps({"shards": [{"state": "launched", "launched_at": "t", "job_id": "job-shard"}]}))
        failures += refused("job-shard")
        report("schematic", "job-shard")
        check_launches_reported(reports)
        (grid / "schematic.batch-receipt.json").write_text(json.dumps({"job_id": "job-second"}))
        failures += refused("job-second")
        (grid / "schematic.batch-receipt.json").unlink()
        (grid / "extracted.batch-receipt.json").write_text(json.dumps({"job_id": "job-receipt"}))
        failures += refused("job-receipt")
        report("extracted", "job-other")
        failures += refused("job-receipt")
        report("extracted", "job-receipt")
        check_launches_reported(reports)
        (grid / "pex-submit.json").write_text(json.dumps({"legs": [{"side": s, "attach": f"job-{s}"} for s in SIDES]}))
        failures += refused("job-schematic") + refused("job-extracted")
        (grid / "pex-submit.json").unlink()
        # The submit table: a request whose launch files and reports are all gone is still accounted for.
        (reports / "fleet").mkdir()
        table = reports / "fleet" / "submits.tsv"
        table.write_text("request\tshards_launched_by_request_after_attempt\nramp-3p630\t1\nramp-3p630\t2\n")
        check_launches_reported(reports)
        table.write_text("request\tshards_launched_by_request_after_attempt\nramp-3p630\t3\n")
        failures += refused("records 3 launched job(s)")
        table.write_text("request\tshards_launched_by_request_after_attempt\nramp-3p630-sf27c\t2\n")
        failures += refused("request ramp-3p630-sf27c")
        # A ledger that omits launches the reports show is refused, a header-only one included.
        table.write_text("request\tshards_launched_by_request_after_attempt\nramp-3p630\t1\n")
        failures += refused("omits launches, it records 1 job(s)")
        table.write_text("request\tshards_launched_by_request_after_attempt\n")
        failures += refused("omits launches, it records 0 job(s)")
    # Each slot of a sharded report is matched against the map, finished or not.
    launched = {"state": "launched", "launched_at": "t", "job_id": "job-b"}
    waiting = {"state": "submitted", "launched_at": None, "job_id": "job-b"}
    shards = [{"state": "launched", "launched_at": "t", "job_id": "job-a"}, waiting]
    partial = lambda job, state: {"environment": {"remote": {"fleet": [{"job_id": "job-a"}, None], "unfinished_shards": [{"index": 1, "job_id": job, "state": state}]}}}
    check_slots(partial("job-b", "unlaunched"), shards, "leg")
    check_slots(partial("job-b", "unknown"), [shards[0], launched], "leg")
    failures += expect_error(lambda: check_slots(partial("job-old", "unlaunched"), [shards[0], launched], "leg"), "the shard map says job-b")
    failures += expect_error(lambda: check_slots(partial("job-b", "unlaunched"), [shards[0], launched], "leg"), "older than the launch")
    # The validator both harnesses share accepts the input-origin record's path only for a byte-identical file there.
    with tempfile.TemporaryDirectory() as tmp:
        request = Path(tmp) / "here-record" / "pextb-grid" / "request-x.json"
        request.parent.mkdir(parents=True)
        request.write_text("{}")
        origin = Path(tmp) / "origin-record" / "pextb-grid"
        own = "records/here-record/pextb-grid/request-x.json"
        failures += 0 if cr.allowed_request_rels(request, own, "origin-record", Path(tmp)) == (own,) else 1
        origin.mkdir(parents=True)
        (origin / request.name).write_text("{}")
        failures += 0 if cr.allowed_request_rels(request, own, "origin-record", Path(tmp)) == (own, "records/origin-record/pextb-grid/request-x.json") else 1
        failures += 0 if cr.allowed_request_rels(request, own, None, Path(tmp)) == (own,) else 1
    print("selftest: ok" if not failures else f"selftest: {failures} failure(s)")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="re-derive and byte-compare with the committed files; exit 1 on drift")
    mode.add_argument("--selftest", action="store_true", help="synthetic inputs; only a temporary directory is written")
    mode.add_argument("--exercise-on-control", action="store_true", help="run the derive path on the control's one-corner report standing in; not evidence")
    cr.record_args(parser)
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    try:
        check(args.record is not None, "--record DIR is required: it names the record to read")
        configure(args.record, args.input_origin, args.control)
        if args.exercise_on_control:
            return exercise_on_control()
        paths = default_paths()
        if not paths["supp"] and not paths["sim"]:
            raise CheckError("no report to read: no one-corner klt-pex report and no rail leg klt-sim report is committed")
        docs, expect = load_docs(paths)
        outputs = build(paths, docs, expect)
    except FAILURES as e:
        print(f"FAIL {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if args.check:
        return cr.check_outputs(outputs)
    cr.output_dir().mkdir(exist_ok=True)
    for name, text in outputs.items():
        (cr.output_dir() / name).write_bytes(text.encode())
    print(f"wrote {', '.join(outputs)} into {cr.output_dir().relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
