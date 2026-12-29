#!/usr/bin/env python3
"""Compare the ``reltol=1e-4`` block PEX ramp grid (issue #454) with its control.

Pure standard library.  This is the live, CI-tested copy of the harness
(issue #845): every ``reltol=1e-4`` submit window used to carry its own copy
under its record's ``comparison/``, and a fix could only ever land in the
newest copy.  One copy now serves every record.  It is pointed at a record
with ``--record`` and reads that record's inputs and reports; a record commits
its inputs, reports, derived tables and README, and nothing of the harness.

Reads the ``klt pex`` ramp reports of the record -- the three per-rail
requests of the discharged-node run re-submitted to the batch fleet unchanged,
with ``reltol=1e-4`` added to the testbench's ``.options`` line and nothing
else -- beside that run's committed reports (the control record, default
``20261223-203840-fcec3c14``, the ``uic`` start at the default ``reltol``).
Every corner and leg of both runs is classified with ``release_stability.py``
(#748, unchanged), and three files are written into the record's
``comparison/``:

* ``release-stability.tsv`` -- the classifier over the ``reltol=1e-4``
  reports, one line per corner and leg; the same bytes as running the
  classifier from the record directory on the three reports.
* ``reltol-comparison.tsv`` -- the 90 legs (45 corners x 2 legs): the control
  class, the ``reltol=1e-4`` class, whether the leg completed the 30 ms
  window, the change, the two release times, RESETn at 30 ms, PTAT and CTAT
  at 30 ms on both runs, RESETn maximum, the fall and re-rise rows, the first
  failing diagnostic, the fleet job's wall time and the diagnostic codes.
* ``summary.json`` -- the counts the record's README quotes, every leg whose
  class differs from the control, the legs that did not complete, the four
  corners that fail under every start tried so far, PTAT at 30 ms against
  ground and the rail, the schematic leg against the control, every fleet
  job, and the pre-flight against its fleet row.

Fail closed: the checks run before anything is written.  A testbench that is
not the control's with only ``reltol=1e-4`` appended to its ``.options`` line,
a request that differs from the control's, a control table that is not the
one committed in its record, a report with a backend failure, a leg without a
fleet job id, a request or testbench hash that differs from its committed
file, a rail whose rows do not cover exactly the control's corners and its
cards, a leg that carries an operating-point diagnostic, extractions that are
not the control's committed netlist, an extracted MOS model set that differs
from the schematic's or carries an ``01v8`` model, a layout hash that differs
from the committed stream, or a pre-flight deck, log or options probe that
does not show the ``reltol`` exits 1 and writes nothing.  A leg that times
out, aborts or does not reach 30 ms is an outcome of this increment and is not
refused: it is classified ``incomplete`` and listed with its first diagnostic.

A one-corner report (``grid-<name>/klt-pex.report.json`` with
``pextb-grid/request-<name>.json``) is accepted for a corner in
``SUPPLEMENTARY`` when its request is that rail's request narrowed to the one
corner; its legs are then that corner's result and the rail report's legs there
are a fleet repeat, refused if two completed runs of one leg disagree beyond
``REPEAT_RTOL``.  ``SUPPLEMENTARY`` is not a table in this file: it is derived
from the record, every ``pextb-grid/request-ramp-<rail>-<corner>.json`` read
as that corner's one-corner request, so the set is the record's own
declaration.  ``release-stability.tsv`` lists the reports in the order
``fleet/submits.tsv`` first attempts them (name order without a ledger), and
every attempted request must have its file.  A file under ``pextb-grid/`` that
names neither a rail nor a one-corner corner is refused.
A
``grid-*/fleet-jobs.json`` beside a report, written from the
run's shard maps, names the job that ran each leg and is checked against the
report's own job records.

A report's ``request.path`` may name the record's own ``pextb-grid/`` or, when
``--input-origin`` names the record the inputs were copied from and that record
holds a byte-identical copy of the file, that record's.  The request's content
is always checked against the record's committed file by sha256.

Usage:
  compare_reltol.py --record DIR [--input-origin RECORD] [--control RECORD]
                               derive the three files into DIR/comparison/
  compare_reltol.py --record DIR [...] --check
                               re-derive and byte-compare with the committed
                               files, then run two incomplete-leg cases made
                               from in-memory copies of the reports; exit 1
                               on drift
  compare_reltol.py --selftest synthetic inputs; no report is read, nothing is
                               written
  compare_reltol.py --record DIR [...] --exercise-on-control
                               run the derive path end to end with the
                               control's own reports standing in for the
                               grid's: not evidence, it only shows the path
                               runs while no grid report exists
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PEX = HERE.parent
REPO = PEX.parents[2]
RECORDS = PEX / "records"

DEFAULT_CONTROL_RECORD = "20261223-203840-fcec3c14"
#: A later record's producing-revision binding, committed beside its derived tables.
BINDING = "replay-binding.json"
#: The producing-revision binding of the records committed before ``BINDING`` existed (sixth and seventh windows).
HISTORICAL_BINDINGS = {
    name: {"collector_pin": "ae519b7923a1", "layout_sha256": "ca234a2c717503aefa16267b71d90aac9f128884c3c1fc53885031a372e72813"}
    for name in ("20261226-195408-8c162f5e", "20261226-225259-231d6e00")
}
#: The record that holds the committed extraction every run of this series used.
EXTRACTION_RECORD = "20261223-132003-c70cdfd1"
RAILS = {"2p970": "2.970V", "3p300": "3.300V", "3p630": "3.630V"}
CONTROL_SUPP_REPORT = "grid-3p630-fs125c/klt-pex.report.json"
CONTROL_SUPP_CORNER = "fs/3.630V/125C"
RELEASE = "t_release_v_ih"
VDD_AT_RELEASE = "vdd_at_release"
FALLS = ("t_first_fall_v_il", "t_last_fall_v_il")
LAST_RISE = "t_last_rise_v_ih"
WINDOW_END = "v_resetn_at_30ms"
CONTROL_MEASUREMENTS = (RELEASE, VDD_AT_RELEASE, *FALLS, LAST_RISE, WINDOW_END)
EXTRA_ROWS = (
    ("v_resetn_max", ".meas tran v_resetn_max MAX v(resetn) FROM=0.001 TO=0.03"),
    ("v_ptat_at_30ms", ".meas tran v_ptat_at_30ms FIND v(ptat) AT=0.03"),
    ("v_ctat_at_30ms", ".meas tran v_ctat_at_30ms FIND v(ctat) AT=0.03"),
)
MEASUREMENTS = (*CONTROL_MEASUREMENTS, *(name for name, _ in EXTRA_ROWS))
REQUIRED = (RELEASE, VDD_AT_RELEASE)
CONTROL_OPTIONS = ".options method=gear trtol=50"
RUN_OPTIONS = ".options method=gear trtol=50 reltol=1e-4"
ANALYSIS_ARGS = "1u 0.03 0 1e-05 uic"
PREFLIGHT_CORNER = "tt/3.300V/27C"
PREFLIGHT_RAIL = "3p300"
ALWAYS_FAILING = ("sf/2.970V/-40C", "fs/3.300V/-40C", "sf/3.630V/-40C", "sf/3.630V/125C")
#: One-corner re-submissions, request name -> corner, filled by ``configure`` from the record's ``pextb-grid/`` in name
#: order. Each is its rail's request narrowed to that corner; its legs are that corner's result, and the rail
#: report's legs there are a fleet repeat.
SUPPLEMENTARY: dict[str, str] = {}
#: The record under test, the control record and the record the inputs were copied from; set by ``configure``.
RECORD: Path = RECORDS
CONTROL_RECORD = DEFAULT_CONTROL_RECORD
INPUT_ORIGIN_RECORD: str | None = None
ONE_CORNER_REQUEST = re.compile(r"^ramp-(?P<rail>\dp\d{3})-(?P<proc>[a-z]{2})(?P<cold>n?)(?P<temp>\d+)c$")
REPEAT_RTOL = 1e-6
SIDES = ("schematic", "extracted")
PROC_ORDER = {"tt": 0, "ss": 1, "ff": 2, "sf": 3, "fs": 4}
TEMP_ORDER = {"-40C": 0, "27C": 1, "125C": 2}
ABORT_CODES = frozenset({"singular_matrix", "timestep_too_small", "nonconvergence", "analysis_aborted"})
OP_POINT_CODES = frozenset({"dc_homotopy_recovery"})
LOST_CODE = "lost_shard"
SKIPPED_OP = "Operating point simulation skipped by 'uic'"
PROBE_CONTROL = ("tran 1u 1u 0 1e-05 uic", "options", "quit")
PROBE_PATTERNS = (
    r"Integration Method = GEAR$",
    r"reltol\s+\(current\) = 0\.0001$",
    r"trtol = 50\.000000$",
)
OUTPUTS = ("reltol-comparison.tsv", "release-stability.tsv", "summary.json")
PREFLIGHT_RTOL = 1e-6
UNIT_TIMEOUT_S = 3000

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
    "reltol_release_vs_schematic_pct",
    "uic_v_resetn_end_v",
    "reltol_v_resetn_end_v",
    "reltol_v_resetn_max_v",
    "uic_v_ptat_at_30ms_v",
    "reltol_v_ptat_at_30ms_v",
    "uic_v_ctat_at_30ms_v",
    "reltol_v_ctat_at_30ms_v",
    "reltol_t_first_fall_s",
    "reltol_t_last_fall_s",
    "reltol_t_last_rise_s",
    "reltol_job_id",
    "reltol_job_elapsed_s",
    "reltol_source",
    "reltol_repeat_max_relative",
    "reltol_first_failing_diagnostic",
    "uic_codes",
    "reltol_codes",
)
BRIEF = (
    "rail",
    "corner",
    "leg",
    "uic_class",
    "reltol_class",
    "reltol_group",
    "change_vs_uic",
    "reltol_t_release_s",
    "reltol_v_ptat_at_30ms_v",
    "reltol_v_ctat_at_30ms_v",
)


class CheckError(Exception):
    """A fail-closed check did not hold."""


def check(condition: object, message: str) -> None:
    if not condition:
        raise CheckError(message)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def split_corner(corner: str) -> tuple[str, str, str]:
    parts = corner.split("/")
    return (parts[0], parts[1], parts[2]) if len(parts) == 3 else ("", corner, "")


def rail_of(corner: str) -> str:
    volt = split_corner(corner)[1]
    return next((rail for rail, name in RAILS.items() if name == volt), "")


def order_key(corner: str) -> tuple[int, int, int]:
    proc, volt, temp = split_corner(corner)
    volts = list(RAILS.values())
    return (volts.index(volt) if volt in volts else len(volts), PROC_ORDER.get(proc, len(PROC_ORDER)), TEMP_ORDER.get(temp, len(TEMP_ORDER)))


def group_of(klass: str, complete: bool) -> str:
    return klass if complete else "aborted_or_incomplete"


def change_of(before: str, after: str, complete: bool) -> str:
    if complete and before == after:
        return "unchanged"
    if not complete:
        return "incomplete"
    if after == "sustained_release":
        return "recovered"
    if before == "sustained_release":
        return "regressed"
    return f"still_failing:{before}->{after}"


def index_rows(delta: list[dict], measurements: tuple[str, ...]) -> dict[tuple[str, str], dict]:
    """(corner, measurement) -> row for the named measurements; a duplicate key is refused."""
    out: dict[tuple[str, str], dict] = {}
    for row in delta:
        key = (row["corner_id"], row.get("measurement") or row["spec_row"].split(".", 1)[-1])
        if key[1] not in measurements:
            continue
        check(key not in out, f"duplicate (corner, measurement) row {key}")
        out[key] = row
    return out


def only_testbench(report: dict, name: str) -> dict:
    benches = report.get("testbenches") or []
    check(len(benches) == 1, f"{name}: expected one testbench, found {len(benches)}")
    return benches[0]


def corner_records(testbench: dict, side: str) -> dict[str, dict]:
    return {corner["corner_id"]: corner for corner in testbench.get("sides", {}).get(side, {}).get("corners", [])}


def side_codes(testbench: dict) -> dict[tuple[str, str], str]:
    """(corner, side) -> ``+``-joined diagnostic codes of that leg's corner."""
    return {
        (corner, side): "+".join(d.get("code", "") for d in record.get("diagnostics", []))
        for side in SIDES
        for corner, record in corner_records(testbench, side).items()
    }


def fleet_jobs(testbench: dict, side: str, name: str) -> list[dict]:
    """The fleet jobs of one leg as the summary records them.

    A sharded leg lists them in ``remote.fleet`` (a lost shard leaves an empty
    slot); an unsharded leg carries its one job in ``remote`` itself."""
    remote = (testbench.get("sides", {}).get(side, {}).get("environment") or {}).get("remote") or {}
    fleet = remote.get("fleet")
    if fleet is None:
        fleet = [remote]
    jobs = []
    for job in fleet:
        if job is None:
            continue
        check(job.get("job_id"), f"{name}: {side} leg has a fleet entry without a job id")
        environment = (job.get("worker_environment") or {}).get("simulator") or {}
        banner = environment.get("version_banner") or ""
        jobs.append(
            {
                "job_id": job["job_id"],
                "state": job.get("state"),
                "exit_code": job.get("exit_code"),
                "instance_type": job.get("instance_type"),
                "elapsed_seconds": job.get("elapsed_seconds"),
                "ami_id": job.get("ami_id"),
                "runner_klt_version": job.get("runner_klt_version"),
                "runner_compatibility": job.get("runner_compatibility"),
                "ngspice": banner.splitlines()[1].split(":")[0].strip("* ") if len(banner.splitlines()) > 1 else None,
                "pdk_stamp": ((job.get("worker_environment") or {}).get("pdk") or {}).get("stamp_text"),
            }
        )
    check(jobs, f"{name}: {side} leg records no fleet job")
    return jobs


def check_inputs(tb: bytes, tb_control: bytes, requests: dict, control_requests: dict, supp: dict) -> None:
    """The testbench is the control's with ``reltol=1e-4`` on its ``.options`` line; the requests are the control's, narrowed for the one-corner runs."""
    lines = tb.split(b"\n")
    check(lines.count(CONTROL_OPTIONS.encode()) == 0, "tb-ramp.spice still carries the control's .options line")
    check(lines.count(RUN_OPTIONS.encode()) == 1, "tb-ramp.spice does not carry exactly one updated .options line")
    check(b"\n".join(CONTROL_OPTIONS.encode() if line == RUN_OPTIONS.encode() else line for line in lines) == tb_control, "tb-ramp.spice differs from the control's beyond reltol=1e-4 on the .options line")
    for rail in RAILS:
        base = control_requests[rail]
        check(base["analysis"] == {"kind": "tran", "args": ANALYSIS_ARGS}, f"control request {rail}: analysis is {base['analysis']!r}")
        check([m["name"] for m in base["measurements"]] == list(MEASUREMENTS), f"control request {rail}: cards differ from {MEASUREMENTS}")
        check(requests[rail] == base, f"pextb-grid/request-ramp-{rail}.json differs from the control request")
    for name, request in supp.items():
        check(name in SUPPLEMENTARY, f"pextb-grid/request-{name}.json names no one-corner run of this record")
        corner = SUPPLEMENTARY[name]
        rail = rail_of(corner)
        proc, temp = split_corner(corner)[0], int(split_corner(corner)[2][:-1])
        want = copy.deepcopy(control_requests[rail])
        check(proc in want["corners"]["process"] and temp in want["corners"]["temperature_c"], f"pextb-grid/request-{name}.json: {corner} is not a corner of the control's {RAILS[rail]} grid")
        want["corners"]["process"] = [proc]
        want["corners"]["temperature_c"] = [temp]
        check(request == want, f"pextb-grid/request-{name}.json is not the {RAILS[rail]} request narrowed to {corner}")


def repeat_relative(reference: dict, repeat: dict, where: str) -> float | None:
    """Largest per-card relative difference between two fleet runs of one leg, card -> value.

    Each card is scaled by its own reference value, so times and voltages are never
    mixed.  A card missing from one run only is refused; a card missing from both
    is skipped; against a zero reference only an exact zero agrees.  None when no
    card has a value."""
    diffs = []
    for card, a in reference.items():
        b = repeat[card]
        check((a is None) == (b is None), f"{where}: {card} is present in one report only")
        if a is None:
            continue
        diffs.append(0.0 if a == b else (abs(b - a) / abs(a) if a else float("inf")))
    return max(diffs, default=None)


def allowed_request_rels(request: Path, request_rel: str, origin: str | None, records: Path = RECORDS) -> tuple[str, ...]:
    """The request paths a report may name: ``request_rel`` and, when ``origin`` names the record the inputs were
    copied from, that record's copy of the same file -- offered only when ``request_rel`` is the path of the
    record ``request`` lives in and the origin holds a byte-identical file."""
    if origin is None:
        return (request_rel,)
    record = request.parent.parent.name
    copy = records / origin / "pextb-grid" / request.name
    if f"/{record}/" in request_rel and copy.is_file() and copy.read_bytes() == request.read_bytes():
        return request_rel, request_rel.replace(f"/{record}/", f"/{origin}/", 1)
    return (request_rel,)


def check_report(
    report: dict,
    name: str,
    request: Path,
    request_rel: str,
    tb_sha256: str,
    corners: list[str],
) -> dict[str, list[dict]]:
    """The fail-closed checks on one ``reltol=1e-4`` report; returns its per-side fleet jobs."""
    check(report.get("backend_failure") is None, f"{name}: backend_failure is set")
    mismatch = report.get("model_mismatch") or {}
    reference = (mismatch.get("counts") or {}).get("reference") or {}
    extracted = (mismatch.get("counts") or {}).get("extracted") or {}
    mos = {m for m in set(reference) | set(extracted) if "fet" in m}
    for model in sorted(mos):
        check("01v8" not in model, f"{name}: extracted leg still carries {model}")
        check(reference.get(model, 0) > 0, f"{name}: {model} missing from the schematic leg")
        check(
            reference.get(model) == extracted.get(model),
            f"{name}: {model} count differs between legs ({reference.get(model)} vs {extracted.get(model)})",
        )
    testbench = only_testbench(report, name)
    check(
        testbench.get("request_sha256") == f"sha256:{sha256_file(request)}",
        f"{name}: request_sha256 differs from {request}",
    )
    check(testbench.get("netlist_sha256") == f"sha256:{tb_sha256}", f"{name}: netlist_sha256 is not the committed testbench's")
    path = (testbench.get("request") or {}).get("path")
    allowed = allowed_request_rels(request, request_rel, INPUT_ORIGIN_RECORD)
    check(path in allowed, f"{name}: request path {path!r} is not one of {allowed}")
    rows = index_rows(report.get("delta") or [], MEASUREMENTS)
    check(len(rows) == len(corners) * len(MEASUREMENTS), f"{name}: {len(rows)} rows, expected {len(corners)} x {len(MEASUREMENTS)}")
    check(set(rows) == {(corner, m) for corner in corners for m in MEASUREMENTS}, f"{name}: (corner, measurement) key set differs from corners x cards")
    check(
        sorted(testbench.get("measurement_names") or []) == sorted(MEASUREMENTS),
        f"{name}: measurement_names differ from the expected cards",
    )
    for side in SIDES:
        records = corner_records(testbench, side)
        check(sorted(records) == sorted(corners), f"{name}: {side} leg corners differ from the expected corners")
        for corner, record in records.items():
            for diagnostic in record.get("diagnostics") or []:
                code = diagnostic.get("code")
                check(code not in OP_POINT_CODES, f"{name}: {side} leg of {corner} carries the operating-point diagnostic {code}: the operating point was not skipped")
    return {side: fleet_jobs(testbench, side, name) for side in SIDES}


def load_classifier():
    spec = importlib.util.spec_from_file_location("release_stability", PEX / "release_stability.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def report_name(rail: str) -> str:
    return f"grid-{rail}/klt-pex.report.json"


def fmt(x) -> str:
    if x is None:
        return ""
    return str(x)


def render_tsv(columns: tuple[str, ...], rows: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter="\t", lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([fmt(row[c]) for c in columns])
    return buffer.getvalue()


def count(values) -> dict[str, int]:
    return dict(sorted(Counter(values).items()))


def op_point_counts(codes: dict[str, dict], names) -> dict[str, int]:
    """The operating-point diagnostics over every leg of the named reports, each counted once."""
    return count(code for name in names for joined in codes[name].values() for code in joined.split("+") if code in OP_POINT_CODES)


def report_counts(doc: dict) -> dict:
    return {"status": doc["status"], "passed": doc["passed"], "failed": doc["failed"], "errored": doc["errored"]}


def first_failing(diagnostics: list[dict], leg: dict) -> str:
    """The first diagnostic that stopped or lost a leg, else the missing release of a completed leg.

    ``leg`` is the classifier's row: only its ``complete`` status lets a missing
    release read as V_IH never crossed.  An incomplete leg names the failed card,
    or else the missing endpoint."""
    for diagnostic in diagnostics or ():
        code = diagnostic.get("code")
        if diagnostic.get("severity") == "error" and code != "measurement":
            return str(code)
    if not leg["complete"]:
        for diagnostic in diagnostics or ():
            message = " ".join(str(diagnostic.get("message") or "").split())
            if diagnostic.get("code") == "measurement" and ("out of interval" not in message or f"'{WINDOW_END}'" in message):
                return f"measurement: {message}"
        if leg["v_resetn_end_v"] is None:
            return f"incomplete: no {WINDOW_END} value (30 ms endpoint missing)"
        return "incomplete: the classifier did not accept the 30 ms window"
    if leg["t_release_s"] is None:
        return f"measurement: no {RELEASE} value on a completed 30 ms transient (V_IH never crossed)"
    return ""


def value_range(values) -> tuple[float | None, float | None]:
    """(min, max) over the values that exist; (None, None) when none does."""
    present = [v for v in values if v is not None]
    return (min(present), max(present)) if present else (None, None)


def worst(pairs: list[tuple[str, float | None]]) -> dict:
    """The largest value over (corner, value) pairs and its corner; nulls when none has a value."""
    keyed = [(c, v) for c, v in pairs if v is not None]
    at, value = max(keyed, key=lambda x: x[1]) if keyed else (None, None)
    return {"max": value, "at": at}


def relative(a, b) -> float | None:
    return None if not a or b is None else (b - a) / a * 100.0


MEAS_LINE = re.compile(r"^([a-z][a-z0-9_]+)\s*=\s*([-+]?[0-9.]+e[+-][0-9]+)", re.IGNORECASE | re.MULTILINE)


def log_values(text: str) -> dict[str, float]:
    return {m.group(1).lower(): float(m.group(2)) for m in MEAS_LINE.finditer(text)}


def deck_control_block(deck: list[str]) -> list[str]:
    """The lines between ``.control`` and ``.endc``; a deck without exactly one block is refused."""
    check(deck.count(".control") == 1 and deck.count(".endc") == 1, f"deck: expected one control block, found {deck.count('.control')} .control and {deck.count('.endc')} .endc")
    return deck[deck.index(".control") + 1 : deck.index(".endc")]


def check_preflight_decks(decks: dict[str, list[str]], testbenches: dict[str, list[str]], tb_lines: list[str], probes: dict[str, list[str]]) -> None:
    """Both generated decks carry ``uic`` and no start-state card; both generated testbenches are the committed one with only the DUT include rewritten."""
    for side in SIDES:
        deck = decks[side]
        check(deck_control_block(deck) == ["save all", "alter vset=3.3", f"tran {ANALYSIS_ARGS}", "quit"], f"preflight {side} deck: control block is {deck_control_block(deck)}")
        check(deck_control_block(probes[side]) == list(PROBE_CONTROL), f"preflight {side} options probe: control block is {deck_control_block(probes[side])}")
        check(probes[side][: probes[side].index(".control")] == deck[: deck.index(".control")], f"preflight {side} options probe: differs from the corner deck outside the control block")
        check(probes[side][-2:] == [".endc", ".end"], f"preflight {side} options probe: does not end with .endc and .end")
        check(not any(line.startswith(".ic ") or line.startswith(".nodeset ") or line.startswith(".option") for line in deck), f"preflight {side} deck: carries a start-state card or its own .options")
        includes = [line for line in deck if line.startswith(".include ")]
        check(len(includes) == 1 and includes[0].endswith(f".{side}-dut-testbench.spice"), f"preflight {side} deck: DUT include is {includes}")
        lines = testbenches[side]
        differing = [(a, b) for a, b in zip(tb_lines, lines, strict=False) if a != b]
        check(len(lines) == len(tb_lines) and [a for a, _ in differing] == [".include ../../../../../../design/netlist/temp_por_top.spice"], f"preflight {side} testbench: differs from the committed testbench beyond the DUT include")
        check(all(b.startswith(".include \"") and b.endswith(".spice\"") for _, b in differing), f"preflight {side} testbench: the rewritten DUT include is {differing}")
        check(lines.count(RUN_OPTIONS) == 1, f"preflight {side} testbench: does not carry exactly one {RUN_OPTIONS!r} line")


def check_preflight_logs(logs: dict[str, str], probes: dict[str, str]) -> dict[str, dict]:
    """Both logs show the operating point skipped and every card measured; both probes report the effective ``reltol``."""
    values = {}
    for side in SIDES:
        check(SKIPPED_OP in logs[side], f"preflight {side} log: does not state that the operating point was skipped")
        check("ngspice-47 done" in logs[side], f"preflight {side} log: ngspice did not finish")
        got = log_values(logs[side])
        check(set(got) <= set(MEASUREMENTS), f"preflight {side} log: unknown measurements {sorted(set(got) - set(MEASUREMENTS))}")
        check(set(REQUIRED) | {WINDOW_END, "v_resetn_max", "v_ptat_at_30ms", "v_ctat_at_30ms"} <= set(got), f"preflight {side} log: missing {sorted((set(REQUIRED) | {WINDOW_END, 'v_resetn_max', 'v_ptat_at_30ms', 'v_ctat_at_30ms'}) - set(got))}")
        for pattern in PROBE_PATTERNS:
            check(any(re.search(pattern, line) for line in probes[side].splitlines()), f"preflight {side} options probe: does not report /{pattern}/")
        check("ngspice-47 done" in probes[side], f"preflight {side} options probe: ngspice did not finish")
        values[side] = got
    return values


def check_preflight_fleet(local: dict, fleet: dict, side: str) -> float:
    """The local leg and its fleet row carry the same cards, to ``PREFLIGHT_RTOL``; returns the largest relative difference.

    A fleet leg that did not complete is skipped: it has no row to compare."""
    if fleet.get(WINDOW_END) is None:
        return float("nan")
    for measurement in MEASUREMENTS:
        check((measurement in local) == (fleet.get(measurement) is not None), f"preflight {side} leg: {measurement} is present on one side only")
    # a zero fleet card has no relative scale: only an exactly-zero local card agrees with it
    diffs = {m: abs(local[m] - fleet[m]) / abs(fleet[m]) if fleet[m] else (float("inf") if local[m] else 0.0) for m in local}
    worst_diff = max(diffs.values()) if diffs else 0.0
    check(worst_diff <= PREFLIGHT_RTOL, f"preflight {side} leg: disagrees with its fleet row by up to {worst_diff:.3g} relative")
    return worst_diff


def load_fleet_index(grid: str) -> list[dict]:
    """The committed shard index of one grid directory: every shard of both legs, from the run's shard maps."""
    path = RECORD / grid / "fleet-jobs.json"
    return json.loads(path.read_text()) if path.exists() else []


def grid_dir(request: str) -> str:
    """A one-corner request's grid directory, as fleet/install-collected.py places it: without ``ramp-``."""
    return "grid-" + request.removeprefix("ramp-")


def supp_report_name(name: str) -> str:
    return f"{grid_dir(name)}/klt-pex.report.json"


def build(docs: dict, expect: dict, classifier) -> dict[str, str]:
    """Run the fail-closed checks, then derive the three outputs as text."""
    corners: list[str] = expect["corners"]
    by_rail: dict[str, list[str]] = {rail: [c for c in corners if rail_of(c) == rail] for rail in RAILS}
    for rail, members in by_rail.items():
        check(members, f"no corner on the {RAILS[rail]} rail")
    supp = docs["supp_requests"]
    for name, corner in SUPPLEMENTARY.items():
        check(name not in docs["supp"] or name in supp, f"{grid_dir(name)}: a report without its committed request")
        check((name in supp) == (name in expect["supp_request_paths"]), f"{grid_dir(name)}: its request file and its request path disagree")
        check(corner in corners, f"{corner} is not a corner of the control")

    check_inputs(docs["tb"], docs["tb_control"], docs["requests"], docs["control_requests"], supp)

    control_all = [r for rail in RAILS for r in classifier.pex_legs(docs["control"][rail], report_name(rail))]
    control_all += classifier.pex_legs(docs["control_supp"], CONTROL_SUPP_REPORT)
    check(
        classifier.render_tsv(control_all) == docs["control_table"],
        "control: the classifier table differs from the one committed in the control record",
    )
    control_main = {(r["corner_id"], r["leg"]): r for r in control_all if r["report"] != CONTROL_SUPP_REPORT}
    control_supp = {(r["corner_id"], r["leg"]): r for r in control_all if r["report"] == CONTROL_SUPP_REPORT}
    check(len(control_main) == 2 * len(corners) and set(control_main) == {(c, leg) for c in corners for leg in SIDES}, "the control does not classify the same (corner, leg) set as its corners")
    check(set(control_supp) == {(CONTROL_SUPP_CORNER, leg) for leg in SIDES}, f"the control's one-corner report does not hold both legs of {CONTROL_SUPP_CORNER}")
    check(all(c in corners for c in ALWAYS_FAILING), "the control corners do not include the issue's four always-failing corners")
    for c in ALWAYS_FAILING:
        check(control_main[(c, "extracted")]["class"] != "sustained_release", f"control: {c} releases and holds, so it is not one of the four always-failing corners")
    control = {key: control_supp.get(key, control_main[key]) for key in control_main}
    control_delta = {rail: index_rows(docs["control"][rail]["delta"], MEASUREMENTS) for rail in RAILS}
    control_supp_delta = index_rows(docs["control_supp"]["delta"], MEASUREMENTS)

    # (report name, document, request file, repo-relative request path, the report's corners, its grid directory)
    reports = [(report_name(rail), docs["run"][rail], expect["request_paths"][rail], expect["request_rels"][rail], by_rail[rail], f"grid-{rail}") for rail in RAILS]
    reports += [
        (supp_report_name(name), docs["supp"][name], expect["supp_request_paths"][name], expect["supp_request_rels"][name], [SUPPLEMENTARY[name]], grid_dir(name))
        for name in SUPPLEMENTARY
        if name in docs["supp"]
    ]
    docs_by_name = {name: doc for name, doc, *_ in reports}
    jobs: dict[str, dict] = {}
    unfinished: dict[str, list] = {}
    extraction_hashes: set[str] = set()
    layout_hashes: set[str] = set()
    for name, doc, path, request_rel, corners_of_report, _grid in reports:
        jobs[name] = check_report(doc, name, path, request_rel, expect["tb_sha256"], corners_of_report)
        unfinished[name] = doc.get("unfinished") or []
        extraction_hashes.add(doc["extraction"]["netlist_sha256"])
        layout_hashes.add(doc["provenance"]["input"]["content_hash"])
    check(extraction_hashes == {expect["extraction_sha256"]}, f"extractions {sorted(extraction_hashes)} are not the control's committed netlist")
    check(layout_hashes == {f"sha256:{expect['layout_sha256']}"}, f"layout hashes {sorted(layout_hashes)} differ from the committed stream")

    control_codes = {report_name(rail): side_codes(only_testbench(docs["control"][rail], "")) for rail in RAILS}
    control_codes[CONTROL_SUPP_REPORT] = side_codes(only_testbench(docs["control_supp"], ""))
    run_codes = {name: side_codes(only_testbench(doc, "")) for name, doc, *_ in reports}
    op_point = {
        "uic": op_point_counts(control_codes, [report_name(rail) for rail in RAILS]),
        "reltol": op_point_counts(run_codes, run_codes),
    }

    run_all = [r for name, doc, *_ in reports for r in classifier.pex_legs(doc, name)]
    legs_by_report: dict[str, dict] = {}
    for r in run_all:
        legs_by_report.setdefault(r["report"], {})[(r["corner_id"], r["leg"])] = r
    rail_legs = {key: leg for rail in RAILS for key, leg in legs_by_report[report_name(rail)].items()}
    check(len(rail_legs) == 2 * len(corners) and set(rail_legs) == set(control), "the reltol run's rail reports do not classify the same (corner, leg) set as the control")
    delta_of = {name: index_rows(doc["delta"], MEASUREMENTS) for name, doc, *_ in reports}
    source = {key: report_name(rail_of(key[0])) for key in rail_legs}
    repeat: dict[tuple[str, str], float | None] = {}
    rail_leg_class: dict[tuple[str, str], str] = {}
    for name in SUPPLEMENTARY:
        if name not in docs["supp"]:
            continue
        corner = SUPPLEMENTARY[name]
        check(set(legs_by_report[supp_report_name(name)]) == {(corner, leg) for leg in SIDES}, f"{supp_report_name(name)} does not classify both legs of {corner}")
        for leg in SIDES:
            source[(corner, leg)] = supp_report_name(name)
            rail_leg = rail_legs[(corner, leg)]
            rail_leg_class[(corner, leg)] = rail_leg["class"] if rail_leg["complete"] else f"{rail_leg['class']} (rail job did not complete; no repeat)"
            if not rail_leg["complete"]:
                continue
            a = {m: delta_of[report_name(rail_of(corner))][(corner, m)].get(f"{leg}_value") for m in MEASUREMENTS}
            b = {m: delta_of[supp_report_name(name)][(corner, m)].get(f"{leg}_value") for m in MEASUREMENTS}
            diff = repeat_relative(a, b, f"{corner} {leg}")
            check(diff is None or diff <= REPEAT_RTOL, f"the rail report's {leg} leg of {corner} disagrees with the one-corner report's by up to {diff:.3g} relative")
            repeat[(corner, leg)] = diff
    run = {key: legs_by_report[source[key]][key] for key in rail_legs}
    row_source = {c: source[(c, "extracted")] for c in corners}

    fleet_index = {grid: load_fleet_index(grid) for *_rest, grid in reports}
    for _name, _doc, _path, _rel, _corners, grid in reports:
        entries = fleet_index[grid]
        ids = [entry["job_id"] for entry in entries]
        check(len(ids) == len(set(ids)), f"{grid}/fleet-jobs.json: a job id is listed twice")

    def leg_diagnostics(name: str, corner: str, leg: str) -> list[dict]:
        return corner_records(only_testbench(docs_by_name[name], ""), leg).get(corner, {}).get("diagnostics") or []

    def leg_fleet(name: str, corner: str, leg: str) -> dict | None:
        """The report's record of the fleet job that ran one leg, found through the committed shard index."""
        grid = name.split("/", 1)[0]
        hits = [entry for entry in fleet_index[grid] if entry["side"] == leg and entry["units"] == [corner]]
        check(len(hits) <= 1, f"{grid}/fleet-jobs.json: {leg} leg of {corner} is listed under {len(hits)} jobs")
        if not hits or hits[0].get("state") == "pending":
            return None
        recorded = [job for job in jobs[name][leg] if job["job_id"] == hits[0]["job_id"]]
        check(len(recorded) == 1, f"{grid}/fleet-jobs.json: job {hits[0]['job_id']} is not in the report's {leg} leg")
        return {**recorded[0], "state_in_map": hits[0].get("state"), "launched_at": hits[0].get("launched_at")}

    def check_index(name: str, grid: str) -> None:
        """The report's jobs and the committed shard index name the same jobs; no index commits nothing to check."""
        entries = fleet_index[grid]
        if not entries:
            return
        for side in SIDES:
            reported = {job["job_id"] for job in jobs[name][side]}
            listed = {entry["job_id"] for entry in entries if entry["side"] == side}
            check(reported <= listed, f"{grid}/fleet-jobs.json: the report's {side} leg has jobs {sorted(reported - listed)} that the index does not list")
            never_submitted = {entry["job_id"] for entry in entries if entry["side"] == side and entry.get("state") == "pending"}
            check(listed - never_submitted <= reported, f"{grid}/fleet-jobs.json: lists {side}-leg jobs {sorted(listed - never_submitted - reported)} that the report does not carry")

    for name, _doc, _path, _rel, _corners, grid in reports:
        check_index(name, grid)

    check_preflight_decks(docs["decks"], docs["testbenches"], docs["tb"].decode().splitlines(), docs["probes"])
    preflight = check_preflight_logs(docs["logs"], docs["probe_logs"])

    table: list[dict] = []
    for corner in sorted(corners, key=lambda c: (order_key(c), c)):
        rail = rail_of(corner)
        for leg in SIDES:
            before, after = control[(corner, leg)], run[(corner, leg)]
            name = source[(corner, leg)]
            diags = leg_diagnostics(name, corner, leg)
            job = leg_fleet(name, corner, leg)
            c_delta = control_supp_delta if corner == CONTROL_SUPP_CORNER else control_delta[rail]
            r_delta = delta_of[name]

            def value(delta: dict, measurement: str, corner: str = corner, leg: str = leg) -> float | None:
                return delta.get((corner, measurement), {}).get(f"{leg}_value")

            row = {
                "rail": rail,
                "corner": corner,
                "leg": leg,
                "uic_class": before["class"],
                "reltol_class": after["class"],
                "reltol_group": group_of(after["class"], after["complete"]),
                "change_vs_uic": change_of(before["class"], after["class"], after["complete"]),
                "uic_t_release_s": before["t_release_s"],
                "reltol_t_release_s": after["t_release_s"],
                "reltol_release_vs_schematic_pct": None,
                "uic_v_resetn_end_v": before["v_resetn_end_v"],
                "reltol_v_resetn_end_v": after["v_resetn_end_v"],
                "reltol_v_resetn_max_v": value(r_delta, "v_resetn_max"),
                "uic_v_ptat_at_30ms_v": value(c_delta, "v_ptat_at_30ms"),
                "reltol_v_ptat_at_30ms_v": value(r_delta, "v_ptat_at_30ms"),
                "uic_v_ctat_at_30ms_v": value(c_delta, "v_ctat_at_30ms"),
                "reltol_v_ctat_at_30ms_v": value(r_delta, "v_ctat_at_30ms"),
                "reltol_t_first_fall_s": after["t_first_fall_s"],
                "reltol_t_last_fall_s": after["t_last_fall_s"],
                "reltol_t_last_rise_s": after["t_last_rise_s"],
                "reltol_job_id": job["job_id"] if job else None,
                "reltol_job_elapsed_s": job["elapsed_seconds"] if job else None,
                "reltol_source": name,
                "reltol_repeat_max_relative": repeat.get((corner, leg)),
                "reltol_first_failing_diagnostic": first_failing(diags, after),
                "uic_codes": control_codes[CONTROL_SUPP_REPORT if corner == CONTROL_SUPP_CORNER else report_name(rail)].get((corner, leg), ""),
                "reltol_codes": run_codes[name].get((corner, leg), ""),
            }
            if leg == "extracted":
                row["reltol_release_vs_schematic_pct"] = relative(run[(corner, "schematic")]["t_release_s"], after["t_release_s"])
            table.append(row)

    def leg_row(corner: str, leg: str) -> dict:
        return next(r for r in table if r["corner"] == corner and r["leg"] == leg)

    def brief(r: dict) -> dict:
        return {k: r[k] for k in BRIEF}

    ext = [leg_row(c, "extracted") for c in corners]
    sch = [leg_row(c, "schematic") for c in corners]
    vf = {c: float(split_corner(c)[1][:-1]) for c in corners}

    def ptat_state(r: dict, run_name: str) -> str:
        v = r[f"{run_name}_v_ptat_at_30ms_v"]
        if v is None:
            return "no_value"
        return "within_rails" if 0.0 <= v <= vf[r["corner"]] else ("below_ground" if v < 0 else "above_rail")

    pct = {r["corner"]: r["reltol_release_vs_schematic_pct"] for r in ext if r["reltol_group"] == "sustained_release"}
    pct_min, pct_max = value_range(pct.values())
    elapsed = [(r["corner"], r["leg"], r["reltol_job_elapsed_s"]) for r in table if r["reltol_job_elapsed_s"] is not None]
    sch_drift = [(r["corner"], abs((r["reltol_t_release_s"] - r["uic_t_release_s"]) / r["uic_t_release_s"])) for r in sch if r["uic_t_release_s"] and r["reltol_t_release_s"]]
    sch_ptat = [(r["corner"], abs(r["reltol_v_ptat_at_30ms_v"] - r["uic_v_ptat_at_30ms_v"])) for r in sch if r["reltol_v_ptat_at_30ms_v"] is not None and r["uic_v_ptat_at_30ms_v"] is not None]
    sch_ctat = [(r["corner"], abs(r["reltol_v_ctat_at_30ms_v"] - r["uic_v_ctat_at_30ms_v"])) for r in sch if r["reltol_v_ctat_at_30ms_v"] is not None and r["uic_v_ctat_at_30ms_v"] is not None]
    last = docs["run"]["3p630"]
    summary = {
        "record": RECORD.name,
        "control": CONTROL_RECORD,
        "change": {
            "control_options": CONTROL_OPTIONS,
            "run_options": RUN_OPTIONS,
            "analysis_args": ANALYSIS_ARGS,
            "requests": "byte-identical to the control's",
        },
        "corners": len(corners),
        "reports": {name: report_counts(doc) for name, doc, *_ in reports},
        "control_reports": {f"uic/{report_name(rail)}": report_counts(docs["control"][rail]) for rail in RAILS} | {f"uic/{CONTROL_SUPP_REPORT}": report_counts(docs["control_supp"])},
        "fleet": jobs,
        "unfinished": unfinished,
        "extraction": {
            "netlist_sha256": expect["extraction_sha256"],
            "device_count": last["extraction"]["device_count"],
            "net_count": last["extraction"]["net_count"],
            "layout_content_hash": f"sha256:{expect['layout_sha256']}",
            "testbench_sha256": expect["tb_sha256"],
            "model_mismatch_kind": (last.get("model_mismatch") or {}).get("kind"),
            "mos_models": {m: n for m, n in sorted(((last.get("model_mismatch") or {}).get("counts") or {}).get("extracted", {}).items()) if "fet" in m},
            "body_bias_status": last["body_bias"]["status"],
        },
        "required_rows": {
            "uic": count((control_supp_delta if c == CONTROL_SUPP_CORNER else control_delta[rail_of(c)])[(c, m)]["status"] for c in corners for m in REQUIRED),
            "reltol": count(delta_of[row_source[c]][(c, m)]["status"] for c in corners for m in REQUIRED),
        },
        "class_counts": {label: {leg: count(rows[(c, leg)]["class"] for c in corners) for leg in SIDES} for label, rows in (("uic", control), ("reltol", run))},
        "reltol_groups": {leg: count(leg_row(c, leg)["reltol_group"] for c in corners) for leg in SIDES},
        "reltol_sources": count(r["reltol_source"] for r in table),
        "change_counts": {leg: count(leg_row(c, leg)["change_vs_uic"].split(":")[0] for c in corners) for leg in SIDES},
        "class_changes": [brief(r) for r in table if r["change_vs_uic"] != "unchanged"],
        "not_completed": [brief(r) | {"diagnostic": r["reltol_first_failing_diagnostic"], "job_elapsed_s": r["reltol_job_elapsed_s"]} for r in table if r["reltol_group"] == "aborted_or_incomplete"],
        "completed_without_release": [brief(r) | {"diagnostic": r["reltol_first_failing_diagnostic"]} for r in ext if r["reltol_class"] in ("no_release", "released_unsettled", "inconsistent")],
        "always_failing_four": {c: brief(leg_row(c, "extracted")) | {"schematic_class": leg_row(c, "schematic")["reltol_class"]} for c in ALWAYS_FAILING},
        "supplementary": {
            name: {
                "corner": SUPPLEMENTARY[name],
                "report": supp_report_name(name),
                "rail_leg": {leg: rail_leg_class.get((SUPPLEMENTARY[name], leg), "no rail leg") for leg in SIDES},
                "repeat_max_relative": {leg: repeat.get((SUPPLEMENTARY[name], leg)) for leg in SIDES},
            }
            for name in SUPPLEMENTARY
            if name in docs["supp"]
        },
        "release_vs_schematic_pct": {
            "reltol_sustained": {"corners": len(pct), "min": pct_min, "max": pct_max},
            "reltol_over_10pct": sorted(c for c, p in pct.items() if p is not None and p > 10.0),
        },
        "ptat_at_30ms": {
            label: {
                "extracted_by_class": {klass: count(ptat_state(leg_row(c, "extracted"), label) for c in corners if rows[(c, "extracted")]["class"] == klass) for klass in sorted({rows[(c, "extracted")]["class"] for c in corners})},
                "extracted_state": {state: sorted(c for c in corners if ptat_state(leg_row(c, "extracted"), label) == state) for state in ("within_rails", "below_ground", "above_rail", "no_value")},
                "extracted_range": value_range(leg_row(c, "extracted")[f"{label}_v_ptat_at_30ms_v"] for c in corners),
                "schematic_state": {state: sorted(c for c in corners if ptat_state(leg_row(c, "schematic"), label) == state) for state in ("within_rails", "below_ground", "above_rail", "no_value")},
                "schematic_range": value_range(leg_row(c, "schematic")[f"{label}_v_ptat_at_30ms_v"] for c in corners),
            }
            for label, rows in (("uic", control), ("reltol", run))
        },
        "schematic_leg": {
            "class_counts": {label: count(rows[(c, "schematic")]["class"] for c in corners) for label, rows in (("uic", control), ("reltol", run))},
            "t_release_drift_vs_uic": worst(sch_drift),
            "t_release_drift_over_1pct": sorted(c for c, d in sch_drift if d > 0.01),
            "ptat_at_30ms_abs_change": worst(sch_ptat),
            "ctat_at_30ms_abs_change": worst(sch_ctat),
            "ptat_state_changes": [
                {"corner": c, "uic": ptat_state(leg_row(c, "schematic"), "uic"), "reltol": ptat_state(leg_row(c, "schematic"), "reltol")}
                for c in corners
                if ptat_state(leg_row(c, "schematic"), "uic") != ptat_state(leg_row(c, "schematic"), "reltol")
            ],
        },
        "job_elapsed_seconds": {
            "legs_timed": len(elapsed),
            "slowest": {key: value for key, value in zip(("corner", "leg", "seconds"), max(elapsed, key=lambda x: x[2]), strict=True)} if elapsed else None,
            "unit_timeout_s": UNIT_TIMEOUT_S,
            "over_600s": sorted([list(x) for x in elapsed if x[2] is not None and x[2] > 600], key=lambda x: -x[2]),
        },
        "operating_point_diagnostics": op_point,
        "preflight": {"corner": PREFLIGHT_CORNER, "legs": {}},
    }
    for leg in SIDES:
        fleet = {m: delta_of[report_name(PREFLIGHT_RAIL)][(PREFLIGHT_CORNER, m)].get(f"{leg}_value") for m in MEASUREMENTS}
        worst_diff = check_preflight_fleet(preflight[leg], fleet, leg)
        summary["preflight"]["legs"][leg] = {
            "local": preflight[leg],
            "fleet": fleet,
            "max_relative": None if worst_diff != worst_diff else worst_diff,
            "within": bool(worst_diff == worst_diff and worst_diff <= PREFLIGHT_RTOL),
            "fleet_leg_complete": fleet.get(WINDOW_END) is not None,
        }

    abort = [r for r in table if any(code in ABORT_CODES for code in str(r["reltol_codes"]).split("+"))]
    summary["abort_diagnostic_legs"] = [brief(r) for r in abort]
    summary["timed_out_legs"] = [
        brief(r) | {"job_elapsed_s": r["reltol_job_elapsed_s"]} for r in table if r["reltol_group"] == "aborted_or_incomplete" and (r["reltol_job_elapsed_s"] or 0) >= UNIT_TIMEOUT_S
    ]
    stability = classifier.render_tsv(run_all)
    return {
        "reltol-comparison.tsv": render_tsv(COLUMNS, table),
        "release-stability.tsv": stability,
        "summary.json": json.dumps(summary, indent=2, sort_keys=True) + "\n",
    } | binding_output()


def collected_supp(record: Path, planned: list[str]) -> dict[str, Path]:
    """The one-corner reports that exist. A committed request is a planned run, not a collected result."""
    return {name: record / supp_report_name(name) for name in planned if (record / supp_report_name(name)).exists()}


def record_dir(name: str) -> Path:
    """A record's directory under ``records/``; a name that is not one is refused."""
    check(re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{8}", name) is not None, f"{name!r} is not a record name")
    path = RECORDS / name
    check(path.is_dir(), f"record {name} is not under {RECORDS.relative_to(REPO)}")
    return path


def ledger_requests(record: Path) -> list[str]:
    """The requests ``fleet/submits.tsv`` records an attempt for, launched or not, in first-attempt order.  Empty
    for a record with no submit ledger."""
    table = record / "fleet" / "submits.tsv"
    if not table.exists():
        return []
    header, *rows = [line.split("\t") for line in table.read_text().splitlines()]
    column = header.index("request")
    return list(dict.fromkeys(row[column] for row in rows))


def derive_supplementary(record: Path) -> dict[str, str]:
    """The record's one-corner requests, request name -> corner, in the order ``fleet/submits.tsv`` first attempts
    them (any never attempted follow, in name order): every ``pextb-grid/request-*.json``
    that is not a rail request, read as ``ramp-<rail>-<proc><temp>c``.  Each is a committed input, so the set is
    the record's own declaration; ``check_inputs`` then verifies every one against the corner its name says.
    Every request the ledger attempted, rail or one-corner, must have its file."""
    attempted = ledger_requests(record)
    absent = [name for name in attempted if not (record / "pextb-grid" / f"request-{name}.json").is_file()]
    check(not absent, f"fleet/submits.tsv records an attempt for a request with no file under pextb-grid/: {', '.join(absent)}")
    out: dict[str, str] = {}
    for path in sorted((record / "pextb-grid").glob("request-*.json")):
        name = path.stem.removeprefix("request-")
        if name in {f"ramp-{rail}" for rail in RAILS}:
            continue
        m = ONE_CORNER_REQUEST.fullmatch(name)
        check(m is not None, f"pextb-grid/{path.name} names neither a rail request nor a one-corner request {ONE_CORNER_REQUEST.pattern!r}")
        check(m["rail"] in RAILS, f"pextb-grid/{path.name} names no rail of the control")
        temp = -int(m["temp"]) if m["cold"] else int(m["temp"])
        out[name] = f"{m['proc']}/{RAILS[m['rail']]}/{temp}C"
    first = {name: i for i, name in enumerate(attempted)}
    return {name: out[name] for name in sorted(out, key=lambda n: (first.get(n, len(first)), n))}


def check_declared_grids(reports: Path) -> None:
    """Every ``grid-*`` entry under ``reports`` belongs to a rail or a declared one-corner request: a collected job
    whose request is gone is refused, never silently left out."""
    names = [*RAILS, *(n.replace("ramp-", "") for n in SUPPLEMENTARY)]
    known = {f"grid-{n}" for n in names} | {f"grid-{n}-{side}.klt-sim.report.json" for n in names for side in SIDES}
    unmatched = sorted(path.name for path in reports.glob("grid-*") if path.name not in known)
    check(not unmatched, f"collected files that no request under pextb-grid/ declares: {', '.join(unmatched)}")


def current_binding() -> dict[str, str]:
    """The collector pin and layout stream of this checkout."""
    pin = json.loads((REPO / "layout" / "pdk.json").read_text())["klt_commit_pin"]
    return {"collector_pin": pin, "layout_sha256": sha256_file(REPO / "layout" / "temp_por_top" / "temp_por_top.gds")}


def replay_binding() -> dict[str, str]:
    """What the record's reports are held to: the collector pin and layout stream of its producing revision, so a
    later upgrade does not turn committed evidence into drift.  The records that predate this file are listed in
    ``HISTORICAL_BINDINGS``; a later record commits ``comparison/replay-binding.json``, which its first derivation
    writes from the checkout."""
    if RECORD.name in HISTORICAL_BINDINGS:
        return HISTORICAL_BINDINGS[RECORD.name]
    committed = output_dir() / BINDING
    if not committed.is_file():
        return current_binding()
    binding = json.loads(committed.read_text())
    check(sorted(binding) == ["collector_pin", "layout_sha256"], f"{BINDING}: keys are {sorted(binding)}")
    check(re.fullmatch(r"[0-9a-f]{12,40}", str(binding["collector_pin"])) is not None, f"{BINDING}: {binding['collector_pin']!r} is not a commit pin")
    return binding


def binding_output() -> dict[str, str]:
    return {} if RECORD.name in HISTORICAL_BINDINGS else {BINDING: json.dumps(replay_binding(), indent=2, sort_keys=True) + "\n"}


def check_collector_pin(doc: dict, pin: str, label: str) -> None:
    check(str((doc.get("provenance") or {}).get("klt_git_commit") or "").startswith(pin), f"{label}: the collecting client is not the layout/pdk.json pin {pin} of the record's producing revision")


def configure(record: Path | str, input_origin: str | None = None, control: str | None = None) -> tuple[Path, str, str | None]:
    """Point the harness at a record: its directory, the record the inputs were copied from and the control record.
    Sets this module's ``RECORD``, ``INPUT_ORIGIN_RECORD``, ``CONTROL_RECORD`` and ``SUPPLEMENTARY`` (in place, so a
    module that bound the dict keeps seeing it) and returns the three."""
    global RECORD, INPUT_ORIGIN_RECORD, CONTROL_RECORD
    # Only a string with no path separator is a name to look up; ``./<name>`` or any other path that is missing is refused.
    if isinstance(record, str) and os.path.basename(record) == record and not Path(record).is_dir():
        RECORD = record_dir(record)
    else:
        RECORD = Path(record).resolve()
        check(RECORD.parent == RECORDS.resolve() and RECORD.is_dir(), f"{record} is not a record directory under {RECORDS.relative_to(REPO)}")
    check((RECORD / "pextb-grid").is_dir(), f"{RECORD.relative_to(REPO)} holds no pextb-grid/")
    INPUT_ORIGIN_RECORD = record_dir(input_origin).name if input_origin else None
    CONTROL_RECORD = record_dir(control or DEFAULT_CONTROL_RECORD).name
    SUPPLEMENTARY.clear()
    SUPPLEMENTARY.update(derive_supplementary(RECORD))
    return RECORD, CONTROL_RECORD, INPUT_ORIGIN_RECORD


def default_paths(reports: Path | None = None) -> dict:
    """``reports`` holds the collected grid reports (the record's by default); the committed inputs are always the record's."""
    reports = RECORD if reports is None else reports
    control = RECORDS / CONTROL_RECORD
    rel = RECORD.relative_to(REPO)
    present = list(SUPPLEMENTARY)
    check_declared_grids(reports)
    return {
        "tb": RECORD / "pextb-grid" / "tb-ramp.spice",
        "tb_control": control / "pextb-grid" / "tb-ramp.spice",
        "requests": {rail: RECORD / "pextb-grid" / f"request-ramp-{rail}.json" for rail in RAILS},
        "control_requests": {rail: control / "pextb-grid" / f"request-ramp-{rail}.json" for rail in RAILS},
        "supp_requests": {name: RECORD / "pextb-grid" / f"request-{name}.json" for name in present},
        "control_table": control / "comparison" / "release-stability.tsv",
        "control": {rail: control / f"grid-{rail}" / "klt-pex.report.json" for rail in RAILS},
        "control_supp": control / CONTROL_SUPP_REPORT,
        "run": {rail: reports / f"grid-{rail}" / "klt-pex.report.json" for rail in RAILS},
        "supp": collected_supp(reports, present),
        "decks": {side: RECORD / "preflight" / f"{side}.corner.cir" for side in SIDES},
        "testbenches": {side: RECORD / "preflight" / f"{side}.dut-testbench.spice" for side in SIDES},
        "logs": {side: RECORD / "preflight" / f"{side}.ngspice.log.txt" for side in SIDES},
        "probes": {side: RECORD / "preflight" / f"{side}.options-probe.cir" for side in SIDES},
        "probe_logs": {side: RECORD / "preflight" / f"{side}.options-probe.txt" for side in SIDES},
        "extraction": RECORDS / EXTRACTION_RECORD / "grid" / "temp_por_top.pex.spice",
        "layout": REPO / "layout" / "temp_por_top" / "temp_por_top.gds",
        "rel": rel,
    }


def load_docs(paths: dict) -> tuple[dict, dict]:
    docs = {
        "tb": paths["tb"].read_bytes(),
        "tb_control": paths["tb_control"].read_bytes(),
        "requests": {rail: json.loads(path.read_text()) for rail, path in paths["requests"].items()},
        "control_requests": {rail: json.loads(path.read_text()) for rail, path in paths["control_requests"].items()},
        "supp_requests": {name: json.loads(path.read_text()) for name, path in paths["supp_requests"].items()},
        "control_table": paths["control_table"].read_text(),
        "control": {rail: json.loads(path.read_text()) for rail, path in paths["control"].items()},
        "control_supp": json.loads(paths["control_supp"].read_text()),
        "run": {rail: json.loads(path.read_text()) for rail, path in paths["run"].items()},
        "supp": {name: json.loads(path.read_text()) for name, path in paths["supp"].items()},
        "decks": {side: path.read_text().splitlines() for side, path in paths["decks"].items()},
        "testbenches": {side: path.read_text().splitlines() for side, path in paths["testbenches"].items()},
        "logs": {side: path.read_text() for side, path in paths["logs"].items()},
        "probes": {side: path.read_text().splitlines() for side, path in paths["probes"].items()},
        "probe_logs": {side: path.read_text() for side, path in paths["probe_logs"].items()},
    }
    seen = {c for rail in RAILS for c, _ in index_rows(docs["control"][rail]["delta"], MEASUREMENTS)}
    rel = paths["rel"]
    expect = {
        "corners": sorted(seen, key=lambda c: (order_key(c), c)),
        "request_paths": paths["requests"],
        "request_rels": {rail: (rel / "pextb-grid" / f"request-ramp-{rail}.json").as_posix() for rail in RAILS},
        "supp_request_paths": paths["supp_requests"],
        "supp_request_rels": {name: (rel / "pextb-grid" / f"request-{name}.json").as_posix() for name in paths["supp_requests"]},
        "tb_sha256": sha256_bytes(docs["tb"]),
        "extraction_sha256": sha256_file(paths["extraction"]),
        "layout_sha256": replay_binding()["layout_sha256"],
    }
    return docs, expect


# ---------------------------------------------------------------------------- incomplete-leg cases

EXERCISE_CORNER = "tt/2.970V/-40C"


def exercise_incomplete(docs: dict, expect: dict, classifier) -> None:
    """Two incomplete legs, made from copies of the committed reports, through ``build``; nothing is written."""

    def edited(side: str, cards: tuple[str, ...], diagnostic: dict) -> tuple[dict, dict]:
        mutated = copy.deepcopy(docs)
        report = mutated["run"]["2p970"]
        for (corner, measurement), row in index_rows(report["delta"], MEASUREMENTS).items():
            if corner == EXERCISE_CORNER and measurement in cards:
                row[f"{side}_value"] = None
        corner_records(only_testbench(report, "exercise"), side)[EXERCISE_CORNER].setdefault("diagnostics", []).append(diagnostic)
        summary = json.loads(build(mutated, expect, classifier)["summary.json"])
        found = [r for r in summary["not_completed"] if (r["corner"], r["leg"]) == (EXERCISE_CORNER, side)]
        check(len(found) == 1, f"incomplete {side} leg of {EXERCISE_CORNER} is not listed once in not_completed")
        return found[0], summary

    entry, summary = edited("schematic", MEASUREMENTS, {"severity": "error", "code": "timestep_too_small"})
    check(entry["diagnostic"] == "timestep_too_small", f"aborted schematic leg reports {entry['diagnostic']!r}")
    check(summary["release_vs_schematic_pct"]["reltol_sustained"]["min"] is not None, "aborted schematic leg: no timing range over the comparable pairs")

    card = {"severity": "error", "code": "measurement", "message": f"measurement '{WINDOW_END}' produced no value -- ngspice reported: out of interval"}
    entry, _ = edited("extracted", (WINDOW_END,), card)
    check(entry["reltol_t_release_s"] is not None, "truncated extracted leg lost its measured release")
    check(entry["diagnostic"] == f"measurement: {card['message']}", f"truncated extracted leg reports {entry['diagnostic']!r}")


# ---------------------------------------------------------------------------- selftest


def _expect_error(name: str, fn, want: str) -> int:
    try:
        fn()
    except CheckError as e:
        if want in str(e):
            return 0
        print(f"FAIL {name}: message {str(e)!r} does not name {want!r}")
        return 1
    print(f"FAIL {name}: no CheckError")
    return 1


def selftest() -> int:
    """Synthetic inputs through the pure checks; no report is read and nothing is written."""
    failures = 0
    spec = importlib.util.spec_from_file_location("release_stability_selftest", PEX / "release_stability.py")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
        classifier = module
    except Exception:  # pragma: no cover - the classifier is beside every copy of this script
        classifier = None

    def base_request(rail: str) -> dict:
        return {
            "analysis": {"kind": "tran", "args": ANALYSIS_ARGS},
            "corners": {"process": list(PROC_ORDER), "temperature_c": [-40, 27, 125]},
            "measurements": [{"name": n, "spice": f".meas tran {n}", "optional": n not in REQUIRED} for n in MEASUREMENTS],
        }

    tb = f"* testbench\n{RUN_OPTIONS}\n.include x\n".encode()
    tb_control = f"* testbench\n{CONTROL_OPTIONS}\n.include x\n".encode()
    control = {rail: base_request(rail) for rail in RAILS}
    requests = copy.deepcopy(control)
    good = lambda: check_inputs(tb, tb_control, requests, control, {})  # noqa: E731
    good()
    bad = copy.deepcopy(requests)
    bad["2p970"]["options"] = {"timeout_s": 1}
    failures += _expect_error("request with another change", lambda: check_inputs(tb, tb_control, bad, control, {}), "differs from the control request")
    failures += _expect_error("testbench without reltol", lambda: check_inputs(tb_control, tb_control, requests, control, {}), "still carries the control's .options line")
    twice = f"* testbench\n{RUN_OPTIONS}\n{RUN_OPTIONS}\n.include x\n".encode()
    failures += _expect_error("testbench with the line twice", lambda: check_inputs(twice, tb_control, requests, control, {}), "exactly one")
    other = f"* testbench\n{RUN_OPTIONS}\n.trtol\n.include y\n".encode()
    failures += _expect_error("testbench with another change", lambda: check_inputs(other, tb_control, requests, control, {}), "beyond reltol=1e-4")
    # The one-corner requests are the record's: a fixture stands in for a configured record.
    saved = dict(SUPPLEMENTARY)
    SUPPLEMENTARY.clear()
    SUPPLEMENTARY.update({"ramp-2p970-ffn40c": "ff/2.970V/-40C"})
    try:
        name = next(iter(SUPPLEMENTARY))
        proc, temp = split_corner(SUPPLEMENTARY[name])[0], int(split_corner(SUPPLEMENTARY[name])[2][:-1])
        narrowed = copy.deepcopy(control[rail_of(SUPPLEMENTARY[name])])
        narrowed["corners"]["process"] = [proc]
        narrowed["corners"]["temperature_c"] = [temp]
        check_inputs(tb, tb_control, requests, control, {name: narrowed})
        bad = copy.deepcopy(narrowed)
        bad["corners"]["process"] = ["tt"]
        failures += _expect_error("one-corner request at another corner", lambda: check_inputs(tb, tb_control, requests, control, {name: bad}), "narrowed to")
        bad = copy.deepcopy(narrowed)
        bad["corners"]["temperature_c"] = sorted({-40, 27, 125})
        failures += _expect_error("one-corner request over three temperatures", lambda: check_inputs(tb, tb_control, requests, control, {name: bad}), "narrowed to")
        failures += _expect_error("request that names no one-corner run", lambda: check_inputs(tb, tb_control, requests, control, {"ramp-3p630-sf125c": narrowed}), "names no one-corner run")
        SUPPLEMENTARY["ramp-2p970-tt127c"] = "tt/2.970V/127C"
        outside = copy.deepcopy(control["2p970"])
        outside["corners"]["process"] = ["tt"]
        outside["corners"]["temperature_c"] = [127]
        failures += _expect_error("one-corner request off the control's grid", lambda: check_inputs(tb, tb_control, requests, control, {"ramp-2p970-tt127c": outside}), "not a corner of the control")
    finally:
        SUPPLEMENTARY.clear()
        SUPPLEMENTARY.update(saved)

    # ``SUPPLEMENTARY`` is read off the record: every request that is not a rail's, by its name, in ledger then name order;
    # a name that names neither is refused, and so is a rail the control does not have.
    with tempfile.TemporaryDirectory() as tmp:
        grid = Path(tmp) / "pextb-grid"
        grid.mkdir()
        for name in ("ramp-2p970", "ramp-3p300", "ramp-3p630", "ramp-3p630-ttn40c", "ramp-2p970-ffn40c", "ramp-3p300-ff27c", "ramp-3p630-sf125c"):
            (grid / f"request-{name}.json").write_text("{}")
        want = {"ramp-2p970-ffn40c": "ff/2.970V/-40C", "ramp-3p300-ff27c": "ff/3.300V/27C", "ramp-3p630-sf125c": "sf/3.630V/125C", "ramp-3p630-ttn40c": "tt/3.630V/-40C"}
        got = derive_supplementary(Path(tmp))
        if got != want:
            print(f"selftest: derive_supplementary gives {got}, expected {want}")
            failures += 1
        ledger = Path(tmp) / "fleet" / "submits.tsv"
        ledger.parent.mkdir()
        ledger.write_text("request\tattempt\nramp-3p630-ttn40c\t1\nramp-3p300\t1\nramp-3p300-ff27c\t1\nramp-3p630-ttn40c\t2\n")
        got = list(derive_supplementary(Path(tmp)))
        order = ["ramp-3p630-ttn40c", "ramp-3p300-ff27c", "ramp-2p970-ffn40c", "ramp-3p630-sf125c"]
        if got != order:
            print(f"selftest: derive_supplementary orders {got}, expected {order}")
            failures += 1
        (grid / "request-ramp-3p300-ff27c.json").unlink()
        failures += _expect_error("attempted request with no file", lambda: derive_supplementary(Path(tmp)), "no file under pextb-grid/: ramp-3p300-ff27c")
        ledger.unlink()
        (grid / "request-ramp-2p970-ff.json").write_text("{}")
        failures += _expect_error("request naming no corner", lambda: derive_supplementary(Path(tmp)), "names neither a rail request nor a one-corner request")
        (grid / "request-ramp-2p970-ff.json").unlink()
        (grid / "request-ramp-4p000-tt27c.json").write_text("{}")
        failures += _expect_error("one-corner request on a rail the control lacks", lambda: derive_supplementary(Path(tmp)), "names no rail of the control")

    # The origin record's path is offered only for a byte-identical copy there, and only on the record's own path.
    with tempfile.TemporaryDirectory() as tmp:
        here, origin = (Path(tmp) / r / "pextb-grid" for r in ("here-record", "origin-record"))
        here.mkdir(parents=True)
        origin.mkdir(parents=True)
        for request_name in ("copied", "added", "changed"):
            (here / f"request-{request_name}.json").write_text("{}")
        (origin / "request-copied.json").write_text("{}")
        (origin / "request-changed.json").write_text("{ }")
        for request_name, copied in (("copied", True), ("added", False), ("changed", False)):
            rel = f"records/here-record/pextb-grid/request-{request_name}.json"
            want = (rel, rel.replace("here-record", "origin-record")) if copied else (rel,)
            got = allowed_request_rels(here / f"request-{request_name}.json", rel, "origin-record", Path(tmp))
            if got != want:
                print(f"selftest: {request_name} request allows {got}, expected {want}")
                failures += 1
        rel = "records/here-record/pextb-grid/request-copied.json"
        if allowed_request_rels(here / "request-copied.json", rel, None, Path(tmp)) != (rel,):
            print("selftest: no origin record allows the record's own path alone")
            failures += 1
        other = "records/other-record/pextb-grid/request-copied.json"
        if allowed_request_rels(here / "request-copied.json", other, "origin-record", Path(tmp)) != (other,):
            print("selftest: a path of another record is not swapped for the origin's")
            failures += 1

    tb_lines = tb.decode().split("\n")
    include = ".include ../../../../../../design/netlist/temp_por_top.spice"

    def testbench(side: str) -> list[str]:
        return [f'.include "/tmp/{side}.spice"' if line == include else line for line in [*tb_lines[:2], include]]

    tb_lines_with_include = [*tb_lines[:2], include]
    deck = lambda side: [  # noqa: E731
        "* klt sim -- generated corner deck, do not edit",
        ".lib x tt",
        f".include /tmp/00-request.{side}-dut-testbench.spice",
        ".temp 27",
        ".control",
        "save all",
        "alter vset=3.3",
        f"tran {ANALYSIS_ARGS}",
        "quit",
        ".endc",
        ".end",
    ]
    probe = lambda side: [*deck(side)[:5], *PROBE_CONTROL, ".endc", ".end"]  # noqa: E731
    decks = {side: deck(side) for side in SIDES}
    testbenches = {side: testbench(side) for side in SIDES}
    probes = {side: probe(side) for side in SIDES}
    check_preflight_decks(decks, testbenches, tb_lines_with_include, probes)
    bad = copy.deepcopy(decks)
    bad["extracted"][7] = "tran 1u 0.03 0 1e-05"
    failures += _expect_error("deck without uic", lambda: check_preflight_decks(bad, testbenches, tb_lines_with_include, probes), "control block")
    bad = copy.deepcopy(decks)
    bad_probes = copy.deepcopy(probes)
    bad["schematic"][3] = bad_probes["schematic"][3] = ".nodeset v(ptat)=1"
    failures += _expect_error("deck with a .nodeset", lambda: check_preflight_decks(bad, testbenches, tb_lines_with_include, bad_probes), "start-state card")
    bad = copy.deepcopy(testbenches)
    bad["schematic"][1] = CONTROL_OPTIONS
    failures += _expect_error("generated testbench without reltol", lambda: check_preflight_decks(decks, bad, tb_lines_with_include, probes), "beyond the DUT include")
    bad = copy.deepcopy(testbenches)
    bad["extracted"][0] = "* edited"
    failures += _expect_error("generated testbench edited elsewhere", lambda: check_preflight_decks(decks, bad, tb_lines_with_include, probes), "beyond the DUT include")
    bad = copy.deepcopy(probes)
    bad["extracted"][5] = "tran 1u 0.03 0 1e-05 uic"
    failures += _expect_error("probe that runs the window", lambda: check_preflight_decks(decks, testbenches, tb_lines_with_include, bad), "control block")

    log = f"{SKIPPED_OP}\nngspice-47 done\n" + "".join(f"{n} =   1.00000e-03\n" for n in MEASUREMENTS)
    probe_log = "Integration Method = GEAR\nreltol      (current) = 0.0001\ntrtol = 50.000000\nngspice-47 done\n"
    vals = check_preflight_logs({"schematic": log, "extracted": log}, {"schematic": probe_log, "extracted": probe_log})
    failures += 0 if set(vals["extracted"]) == set(MEASUREMENTS) else 1
    negative = log.replace("v_ptat_at_30ms =   1.00000e-03", "v_ptat_at_30ms =  -2.09758e+00")
    vals = check_preflight_logs({"schematic": negative, "extracted": log}, {"schematic": probe_log, "extracted": probe_log})
    check(vals["schematic"]["v_ptat_at_30ms"] == -2.09758, "a negative card keeps its sign")
    failures += _expect_error("log with an operating point", lambda: check_preflight_logs({"schematic": log.replace(SKIPPED_OP, ""), "extracted": log}, {"schematic": probe_log, "extracted": probe_log}), "operating point was skipped")
    failures += _expect_error("probe at the default reltol", lambda: check_preflight_logs({"schematic": log, "extracted": log}, {"schematic": probe_log.replace("0.0001", "0.001"), "extracted": probe_log}), "does not report")
    failures += _expect_error("probe with trapezoidal", lambda: check_preflight_logs({"schematic": log, "extracted": log}, {"schematic": probe_log, "extracted": probe_log.replace("GEAR", "TRAPEZOIDAL")}, ), "does not report")

    fleet = {"job_id": "klt-sim-000000000001", "state": "done", "exit_code": "0"}
    sharded = {"sides": {"schematic": {"environment": {"remote": {"fleet": [fleet, None]}}}, "extracted": {"environment": {"remote": fleet}}}}
    check([j["job_id"] for j in fleet_jobs(sharded, "schematic", "t")] == ["klt-sim-000000000001"], "sharded leg: one job after an empty slot")
    check([j["job_id"] for j in fleet_jobs(sharded, "extracted", "t")] == ["klt-sim-000000000001"], "unsharded leg: its one job")
    failures += _expect_error("leg without a job", lambda: fleet_jobs({"sides": {"schematic": {"environment": {"remote": {"fleet": [None]}}}}}, "schematic", "t"), "no fleet job")

    hit = "dc_homotopy_recovery"
    codes = {"a": {("c1", "schematic"): hit, ("c1", "extracted"): ""}, "b": {("c2", "schematic"): f"measurement+{hit}"}, "c": {}}
    check(op_point_counts(codes, ["a", "b", "c"]) == {hit: 2}, "operating-point diagnostics: every named report, each leg once")
    check(op_point_counts(codes, ["c"]) == {}, "operating-point diagnostics: none")

    done = {"complete": True, "t_release_s": None, "v_resetn_end_v": 0.0}
    cut = {"complete": False, "t_release_s": 1e-3, "v_resetn_end_v": None}
    end_card = {"severity": "error", "code": "measurement", "message": f"measurement '{WINDOW_END}' produced no value -- out of interval"}
    check(first_failing([{"severity": "error", "code": "timestep_too_small"}], cut) == "timestep_too_small", "abort first")
    check("V_IH never crossed" in first_failing([{"severity": "info", "code": "measurement_absent"}, {"severity": "error", "code": "measurement"}], done), "completed leg without a release")
    check(first_failing([{"severity": "info", "code": "measurement_absent"}], {**done, "t_release_s": 1e-3}) == "", "released leg")
    check(first_failing([end_card], cut) == f"measurement: {end_card['message']}", "incomplete leg names the failed card")
    check(first_failing([], cut).startswith(f"incomplete: no {WINDOW_END}"), "incomplete leg names the missing endpoint")

    check(value_range([None, 2.0, 1.0]) == (1.0, 2.0) and value_range([None]) == (None, None), "ranges over comparable values")
    check(repeat_relative({"t": 0.0038054, "v": 3.63, "z": 0.0, "n": None}, {"t": 0.0038054, "v": 3.63, "z": 0.0, "n": None}, "x") == 0.0, "exact repeat")
    check(repeat_relative({"t": 0.0038054, "v": 3.63}, {"t": 0.0038064, "v": 3.63}, "x") > REPEAT_RTOL, "a time is scaled by itself, not by a voltage")
    check(repeat_relative({"z": 0.0}, {"z": 1e-9}, "x") == float("inf"), "zero reference")
    check(repeat_relative({"n": None}, {"n": None}, "x") is None, "no comparable card")
    failures += _expect_error("card in one run only", lambda: repeat_relative({"t": 1.0}, {"t": None}, "x"), "one report only")
    check(worst([]) == {"max": None, "at": None} and worst([("a", None), ("b", 1.0), ("c", 3.0)]) == {"max": 3.0, "at": "c"}, "largest value and its corner")
    check(group_of("incomplete", False) == "aborted_or_incomplete" and group_of("no_release", True) == "no_release", "groups")
    check(change_of("no_release", "sustained_release", True) == "recovered" and change_of("sustained_release", "no_release", True) == "regressed", "changes")
    check(change_of("no_release", "no_release", True) == "unchanged" and change_of("no_release", "incomplete", False) == "incomplete", "incomplete legs are their own change")

    local = {n: 1.0 for n in MEASUREMENTS}
    check(check_preflight_fleet(local, {n: 1.0 for n in MEASUREMENTS}, "t") == 0.0, "equal legs")
    check(check_preflight_fleet(local, {n: None for n in MEASUREMENTS}, "t") != check_preflight_fleet(local, {n: None for n in MEASUREMENTS}, "t"), "an incomplete fleet leg is skipped, not compared")
    failures += _expect_error("fleet row that differs", lambda: check_preflight_fleet(local, {**local, RELEASE: 1.1}, "t"), "disagrees")
    zero = {**local, RELEASE: 0.0}
    check(check_preflight_fleet(zero, dict(zero), "t") == 0.0, "an exactly-zero card that agrees")
    failures += _expect_error("zero fleet card that differs", lambda: check_preflight_fleet(local, zero, "t"), "disagrees")
    failures += _expect_error("card on one side only", lambda: check_preflight_fleet(local, {**local, RELEASE: None}, "t"), "one side only")

    if classifier is not None:
        aborted = classifier.classify({**{n: None for n in classifier.ROWS}, "vf": 3.63, WINDOW_END: None}, [{"severity": "error", "code": "timestep_too_small"}])
        failures += 0 if aborted["class"] == "incomplete" and not aborted["complete"] else 1
        lost = classifier.classify({**{n: None for n in classifier.ROWS}, "vf": 3.63}, [{"severity": "error", "code": LOST_CODE}])
        failures += 0 if lost["class"] == "incomplete" and not lost["complete"] else 1
    else:  # pragma: no cover
        failures += 1
    print("selftest: FAIL" if failures else "selftest: ok")
    return 1 if failures else 0


def exercise_on_control() -> int:
    """Run ``build`` end to end with the control's own reports standing in for the grid's.

    Not evidence.  It exists because no grid report exists yet, so the derive
    path has nothing real to read.  The checks that name the run's own identity
    (its testbench hash and its request paths) and the pre-flight-against-fleet
    comparison are relaxed for the stand-in; every other check runs as it will
    on the real reports, and nothing is written."""
    global check_preflight_fleet
    paths = default_paths()
    control = RECORDS / CONTROL_RECORD
    paths["run"] = {rail: control / report_name(rail) for rail in RAILS}
    paths["supp"] = {}  # their requests stay: planned one-corner runs with no report must not stop the harness
    try:
        docs, expect = load_docs(paths)
        expect["tb_sha256"] = sha256_bytes(docs["tb_control"])
        expect["request_rels"] = {rail: (control.relative_to(REPO) / "pextb-grid" / f"request-ramp-{rail}.json").as_posix() for rail in RAILS}
        classifier = load_classifier()
        saved, check_preflight_fleet = check_preflight_fleet, lambda local, fleet, side: 0.0
        try:
            outputs = build(docs, expect, classifier)
            exercise_incomplete(docs, expect, classifier)
        finally:
            check_preflight_fleet = saved
    except (CheckError, KeyError, IndexError, ValueError, TypeError, OSError, ZeroDivisionError, AttributeError) as e:
        print(f"FAIL {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    legs = outputs["reltol-comparison.tsv"].count("\n") - 1
    print(f"exercise on the control's reports: ok ({legs} legs, the control compared with itself; not evidence, nothing written)")
    return 0


# ---------------------------------------------------------------------------- command line


def record_args(parser: argparse.ArgumentParser) -> None:
    """The arguments that point the harness at a record; ``--record`` is required of every mode but ``--selftest``."""
    parser.add_argument("--record", metavar="DIR", help="the record directory under layout/temp_por_top/pex/records/, or its name")
    parser.add_argument("--input-origin", metavar="RECORD", help="the record whose pextb-grid/ this record's inputs were copied from: a report's request.path may name it when it holds a byte-identical copy")
    parser.add_argument("--control", metavar="RECORD", default=DEFAULT_CONTROL_RECORD, help=f"the control record (default {DEFAULT_CONTROL_RECORD})")


def output_dir() -> Path:
    """Where a record's derived files live."""
    return RECORD / "comparison"


def check_outputs(outputs: dict[str, str]) -> int:
    """Byte-compare the committed files with a fresh derivation; 0 when all agree, 1 on any drift."""
    out = output_dir()
    drift = []
    for name in outputs:
        if not (out / name).exists():
            drift.append(f"DRIFT {name} (not committed)")
        elif (out / name).read_bytes() != outputs[name].encode():
            drift.append(f"DRIFT {name}")
    for line in drift:
        print(line)
    print("check: FAIL" if drift else "check: ok")
    return 1 if drift else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="re-derive and byte-compare with the committed files; exit 1 on drift")
    mode.add_argument("--selftest", action="store_true", help="synthetic inputs; no repo files are read or written")
    mode.add_argument("--exercise-on-control", action="store_true", help="run the derive path on the control's reports standing in for the grid's; not evidence")
    record_args(parser)
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    try:
        check(args.record is not None, "--record DIR is required: it names the record to read")
        configure(args.record, args.input_origin, args.control)
        if args.exercise_on_control:
            return exercise_on_control()
        paths = default_paths()
        for path in [*paths["run"].values(), *paths["supp"].values()]:
            if not path.exists():
                raise CheckError(f"{path.relative_to(REPO)}: no grid report to read; the grid has not been collected")
        docs, expect = load_docs(paths)
        classifier = load_classifier()
        pin = replay_binding()["collector_pin"]
        for label, doc in [*docs["run"].items(), *docs["supp"].items()]:
            check_collector_pin(doc, pin, label)
        outputs = build(docs, expect, classifier)
    except (CheckError, KeyError, IndexError, ValueError, TypeError, OSError, ZeroDivisionError, AttributeError) as e:
        print(f"FAIL {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if args.check:
        return check_outputs(outputs)
    output_dir().mkdir(exist_ok=True)
    for name, text in outputs.items():
        (output_dir() / name).write_bytes(text.encode())
    print(f"wrote {', '.join(outputs)} into {output_dir().relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
