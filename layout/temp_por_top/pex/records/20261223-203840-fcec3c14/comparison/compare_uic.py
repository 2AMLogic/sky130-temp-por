#!/usr/bin/env python3
"""Compare the discharged-node (``uic``) block PEX ramp grid (issue #454) with its two controls.

Pure standard library.  Reads the ``klt pex`` ramp reports of this record --
the #783 per-rail requests re-run on the batch fleet with ``uic`` added to the
transient and three ``optional`` rows in each request, every node discharged
and no operating-point solve -- beside the two committed runs of the same
corners: the unseeded control (record ``20261223-132003-c70cdfd1``, the
default operating-point start) and the fixed-seed run (record
``20261223-155806-3f830e76``, a ``.nodeset`` start).  Every corner and leg of
the three runs is classified with ``release_stability.py`` (#748, unchanged),
and three files are written beside this script:

* ``release-stability.tsv`` -- the classifier over the ``uic`` reports, one
  line per corner and leg; the same bytes as running the classifier from the
  record directory on the four reports.
* ``uic-comparison.tsv`` -- the 90 legs (45 corners x 2 legs): the unseeded
  class, the seeded class, the ``uic`` class, whether the ``uic`` leg completed
  the 30 ms window, the first failing diagnostic, the three release times, and
  the ``uic`` RESETn at 30 ms, RESETn maximum, PTAT and CTAT at 30 ms, fall and
  re-rise rows and diagnostic codes.
* ``summary.json`` -- the counts the record's README quotes, every leg whose
  class differs from either control, the legs that did not complete, the
  pre-flight against its fleet row, and every fleet job of the ``uic`` run.

Fail closed: the checks run before anything is written.  A testbench that is
not byte-identical to the control's, a request that differs from the control's
beyond ``uic`` and the three rows, a control table that is not the one
committed in its record, a report with a backend failure or an unfinished leg
other than the one this record names, a leg without a fleet job id, a request
or testbench hash that differs from its committed file, a rail whose rows do
not cover exactly the control's corners and its cards, a ``uic`` leg that
carries an operating-point diagnostic, a ``lost_shard`` anywhere but the named
leg, a one-corner report that is not the rail request narrowed to that corner
or whose schematic leg disagrees with the rail report's, extractions that are
not the control's committed netlist, an extracted MOS model set that differs
from the schematic's or carries an ``01v8`` model, a layout hash that differs
from the committed stream, or a pre-flight deck or log that does not show
``uic`` exits 1 and writes nothing.  A leg that aborts or does not reach 30 ms
is an outcome of this increment and is not refused: it is classified
``incomplete`` and listed with its first diagnostic.

Usage:
  compare_uic.py            derive the three files beside this script
  compare_uic.py --check    re-derive and byte-compare with the committed
                            files, then run two incomplete-leg cases made from
                            in-memory copies of the reports; exit 1 on drift
  compare_uic.py --selftest synthetic inputs; no report is read, nothing is written
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import importlib.util
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
RECORD = HERE.parent
PEX = RECORD.parents[1]
REPO = PEX.parents[2]

UNSEEDED_RECORD = "20261223-132003-c70cdfd1"
SEEDED_RECORD = "20261223-155806-3f830e76"
RAILS = {"2p970": "2.970V", "3p300": "3.300V", "3p630": "3.630V"}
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
UIC_MEASUREMENTS = (*CONTROL_MEASUREMENTS, *(name for name, _ in EXTRA_ROWS))
REQUIRED = (RELEASE, VDD_AT_RELEASE)
UIC_FLAG = "uic"
CONTROL_ARGS = "1u 0.03 0 1e-05"
LOST_CORNER = "fs/3.630V/125C"
SUPP_REQUEST = "request-ramp-3p630-fs125c.json"
SUPP_REPORT = "grid-3p630-fs125c/klt-pex.report.json"
PREFLIGHT_CORNER = "tt/3.630V/125C"
SEED_UNRECOVERED = ("sf/2.970V/-40C", "fs/3.300V/-40C", "ss/3.630V/27C", "sf/3.630V/-40C", "sf/3.630V/125C")
SIDES = ("schematic", "extracted")
PROC_ORDER = {"tt": 0, "ss": 1, "ff": 2, "sf": 3, "fs": 4}
TEMP_ORDER = {"-40C": 0, "27C": 1, "125C": 2}
ABORT_CODES = frozenset({"singular_matrix", "timestep_too_small", "nonconvergence", "analysis_aborted"})
OP_POINT_CODES = frozenset({"dc_homotopy_recovery"})
LOST_CODE = "lost_shard"
SKIPPED_OP = "Operating point simulation skipped by 'uic'"
OUTPUTS = ("uic-comparison.tsv", "release-stability.tsv", "summary.json")
PREFLIGHT_RTOL = 1e-6
FLEET_REPEAT_RTOL = 1e-6

COLUMNS = (
    "rail",
    "corner",
    "leg",
    "unseeded_class",
    "seeded_class",
    "uic_class",
    "uic_group",
    "change_vs_unseeded",
    "uic_source",
    "unseeded_t_release_s",
    "seeded_t_release_s",
    "uic_t_release_s",
    "uic_release_vs_schematic_pct",
    "unseeded_v_resetn_end_v",
    "seeded_v_resetn_end_v",
    "uic_v_resetn_end_v",
    "uic_v_resetn_max_v",
    "uic_v_ptat_at_30ms_v",
    "uic_v_ctat_at_30ms_v",
    "uic_t_first_fall_s",
    "uic_t_last_fall_s",
    "uic_t_last_rise_s",
    "uic_first_failing_diagnostic",
    "unseeded_codes",
    "seeded_codes",
    "uic_codes",
)
BRIEF = (
    "rail",
    "corner",
    "leg",
    "unseeded_class",
    "seeded_class",
    "uic_class",
    "uic_group",
    "change_vs_unseeded",
    "uic_t_release_s",
    "uic_v_ptat_at_30ms_v",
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


def change_of(before: str, after: str) -> str:
    if before == after:
        return "unchanged"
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


def check_inputs(tb: bytes, tb_control: bytes, requests: dict, control: dict, seeded: dict, supp: dict) -> None:
    """The testbench is the control's; each request is the control's plus ``uic`` and the three rows."""
    check(tb == tb_control, "pextb-grid/tb-ramp.spice is not byte-identical to the control's")
    for rail in RAILS:
        base = control[rail]
        check(base["analysis"] == {"kind": "tran", "args": CONTROL_ARGS}, f"control request {rail}: analysis is {base['analysis']!r}")
        rows = [m for m in seeded[rail]["measurements"] if m["name"] in {name for name, _ in EXTRA_ROWS}]
        check([m["name"] for m in rows] == [name for name, _ in EXTRA_ROWS], f"seeded request {rail}: the three rows are not {EXTRA_ROWS}")
        check(all(m.get("optional") is True and m.get("spice") == spice for m, (_, spice) in zip(rows, EXTRA_ROWS)), f"seeded request {rail}: a row is not optional or its card differs")
        check([m["name"] for m in base["measurements"]] == list(CONTROL_MEASUREMENTS), f"control request {rail}: cards differ from {CONTROL_MEASUREMENTS}")
        want = copy.deepcopy(base)
        want["analysis"]["args"] = f"{CONTROL_ARGS} {UIC_FLAG}"
        want["measurements"] = [*base["measurements"], *rows]
        check(requests[rail] == want, f"pextb-grid/request-ramp-{rail}.json differs from the control request beyond uic and the three rows")
    narrowed = copy.deepcopy(requests["3p630"])
    proc, temp = split_corner(LOST_CORNER)[0], split_corner(LOST_CORNER)[2]
    narrowed["corners"]["process"] = [proc]
    narrowed["corners"]["temperature_c"] = [int(temp[:-1])]
    check(supp == narrowed, f"pextb-grid/{SUPP_REQUEST} is not the 3.630 V request narrowed to {LOST_CORNER}")


def check_report(
    report: dict,
    name: str,
    request: Path,
    request_rel: str,
    tb_sha256: str,
    corners: list[str],
    lost: str | None,
) -> dict[str, list[dict]]:
    """The fail-closed checks on one ``uic`` report; returns its per-side fleet jobs.

    ``lost`` names the one corner whose extracted leg the report records as a
    lost shard, when the record names one for this report."""
    check(report.get("backend_failure") is None, f"{name}: backend_failure is set")
    unfinished = report.get("unfinished") or []
    if lost is None:
        check(unfinished == [], f"{name}: unfinished legs {unfinished}")
    else:
        check(
            len(unfinished) == 1
            and unfinished[0].get("side") == "extracted"
            and unfinished[0].get("corner_ids") == [lost]
            and unfinished[0].get("unfinished_shards") == []
            and unfinished[0].get("resumable") is True,
            f"{name}: unfinished {unfinished} is not the one lost extracted leg {lost}",
        )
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
    check((testbench.get("request") or {}).get("path") == request_rel, f"{name}: request path is not {request_rel}")
    rows = index_rows(report.get("delta") or [], UIC_MEASUREMENTS)
    check(len(rows) == len(corners) * len(UIC_MEASUREMENTS), f"{name}: {len(rows)} rows, expected {len(corners)} x {len(UIC_MEASUREMENTS)}")
    check(set(rows) == {(corner, m) for corner in corners for m in UIC_MEASUREMENTS}, f"{name}: (corner, measurement) key set differs from corners x cards")
    check(
        sorted(testbench.get("measurement_names") or []) == sorted(UIC_MEASUREMENTS),
        f"{name}: measurement_names differ from the expected cards",
    )
    for side in SIDES:
        records = corner_records(testbench, side)
        check(sorted(records) == sorted(corners), f"{name}: {side} leg corners differ from the expected corners")
        for corner, record in records.items():
            diags = record.get("diagnostics") or []
            codes = [d.get("code") for d in diags]
            for diagnostic in diags:
                code = diagnostic.get("code")
                check(code not in OP_POINT_CODES, f"{name}: {side} leg of {corner} carries the operating-point diagnostic {code}: the operating point was not skipped")
            if lost is not None and side == "extracted" and corner == lost:
                check(codes == [LOST_CODE] and diags[0].get("severity") == "error", f"{name}: the lost leg's diagnostics are {codes}, not one {LOST_CODE}")
                check(all(rows[(corner, m)].get("extracted_value") is None for m in UIC_MEASUREMENTS), f"{name}: the lost leg carries an extracted value")
            else:
                check(LOST_CODE not in codes, f"{name}: {side} leg of {corner} carries {LOST_CODE} outside the named lost leg")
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


def repeat_relative(reference: dict, repeat: dict) -> float | None:
    """Largest per-card relative difference between two runs of one leg, card -> value.

    Each card is scaled by its own reference value, so times and voltages are never
    mixed.  A card missing from one run only is refused; a card missing from both
    is skipped; against a zero reference only an exact zero agrees.  None when no
    card has a value."""
    diffs = []
    for card, a in reference.items():
        b = repeat[card]
        check((a is None) == (b is None), f"schematic {card} at {LOST_CORNER}: present in one report only")
        if a is None:
            continue
        diffs.append(0.0 if a == b else (abs(b - a) / abs(a) if a else float("inf")))
    return max(diffs, default=None)


def value_range(values) -> tuple[float | None, float | None]:
    """(min, max) over the values that exist; (None, None) when none does."""
    present = [v for v in values if v is not None]
    return (min(present), max(present)) if present else (None, None)


def drift_summary(drift: list[tuple[str, float]]) -> dict:
    """The largest release-time drift and its corner; nulls when no corner has both release times."""
    at, worst = max(drift, key=lambda x: x[1]) if drift else (None, None)
    return {"max_relative": worst, "at": at}


def group_of(klass: str, complete: bool) -> str:
    return klass if complete else "aborted_or_incomplete"


def relative(a, b) -> float | None:
    return None if not a or b is None else (b - a) / a * 100.0


MEAS_LINE = re.compile(r"^([a-z][a-z0-9_]+)\s*=\s*([0-9.]+e[+-][0-9]+)", re.IGNORECASE | re.MULTILINE)


def log_values(text: str) -> dict[str, float]:
    return {m.group(1).lower(): float(m.group(2)) for m in MEAS_LINE.finditer(text)}


PREFLIGHT_KEYS = {
    "schematic": (RELEASE, VDD_AT_RELEASE, LAST_RISE, WINDOW_END, "v_resetn_max", "v_ptat_at_30ms", "v_ctat_at_30ms"),
    "extracted": UIC_MEASUREMENTS,
}


def check_preflight(decks: dict[str, list[str]], logs: dict[str, str]) -> dict[str, dict]:
    """Both generated decks carry ``uic`` and no start-state card; both logs show the operating point skipped."""
    values = {}
    for side in SIDES:
        tran = [line for line in decks[side] if line.startswith("tran ")]
        check(tran == [f"tran {CONTROL_ARGS} {UIC_FLAG}"], f"preflight {side} deck: analysis line is {tran}")
        check(not any(line.startswith(".ic ") or line.startswith(".nodeset ") for line in decks[side]), f"preflight {side} deck: carries a start-state card")
        check(SKIPPED_OP in logs[side], f"preflight {side} log: does not state that the operating point was skipped")
        got = log_values(logs[side])
        check(set(got) <= set(UIC_MEASUREMENTS), f"preflight {side} log: unknown measurements {sorted(set(got) - set(UIC_MEASUREMENTS))}")
        check(set(PREFLIGHT_KEYS[side]) <= set(got), f"preflight {side} log: missing {sorted(set(PREFLIGHT_KEYS[side]) - set(got))}")
        values[side] = got
    return values


def check_preflight_fleet(local: dict, fleet: dict, side: str) -> float:
    """The local leg and its fleet row carry the same cards, to ``PREFLIGHT_RTOL``; returns the largest relative difference."""
    for measurement in UIC_MEASUREMENTS:
        check((measurement in local) == (fleet.get(measurement) is not None), f"preflight {side} leg: {measurement} is present on one side only")
    diffs = {m: abs(local[m] - fleet[m]) / abs(fleet[m]) for m in local}
    worst = max(diffs.values()) if diffs else 0.0
    check(worst <= PREFLIGHT_RTOL, f"preflight {side} leg: disagrees with its fleet row by up to {worst:.3g} relative")
    return worst


def build(docs: dict, expect: dict, classifier) -> dict[str, str]:
    """Run the fail-closed checks, then derive the three outputs as text."""
    corners: list[str] = expect["corners"]
    by_rail: dict[str, list[str]] = {rail: [c for c in corners if rail_of(c) == rail] for rail in RAILS}
    for rail, members in by_rail.items():
        check(members, f"no corner on the {RAILS[rail]} rail")
    check(LOST_CORNER in by_rail["3p630"], f"{LOST_CORNER} is not a corner of the 3.630 V rail")

    check_inputs(docs["tb"], docs["tb_control"], docs["requests"], docs["control_requests"], docs["seeded_requests"], docs["supp_request"])

    control_rows = [r for rail in RAILS for r in classifier.pex_legs(docs["control"][rail], report_name(rail))]
    check(
        classifier.render_tsv(control_rows) == docs["control_table"],
        "unseeded control: the classifier table differs from the one committed in the control record",
    )
    seeded_rows = [r for rail in RAILS for r in classifier.pex_legs(docs["seeded"][rail], report_name(rail))]
    check(
        classifier.render_tsv(seeded_rows) == docs["seeded_table"],
        "seeded control: the classifier table differs from the one committed in that record",
    )
    control = {(r["corner_id"], r["leg"]): r for r in control_rows}
    seeded = {(r["corner_id"], r["leg"]): r for r in seeded_rows}
    check(all(c in corners for c in SEED_UNRECOVERED), "the control corners do not include the issue's five seed-unrecovered corners")
    for c in SEED_UNRECOVERED:
        check(seeded[(c, "extracted")]["class"] != "sustained_release", f"seeded control: {c} is not one of the five unrecovered corners")

    # (report name, document, repo-relative request path, request file, the report's corners, its one lost leg)
    uic_reports = [
        (report_name(rail), docs["uic"][rail], expect["request_rels"][rail], expect["request_paths"][rail], by_rail[rail], LOST_CORNER if rail == "3p630" else None)
        for rail in RAILS
    ]
    uic_reports.append((SUPP_REPORT, docs["supp"], expect["supp_request_rel"], expect["supp_request_path"], [LOST_CORNER], None))
    docs_by_name = {name: doc for name, doc, *_ in uic_reports}
    jobs: dict[str, dict] = {}
    extraction_hashes: set[str] = set()
    layout_hashes: set[str] = set()
    for name, doc, request_rel, path, corners_of_report, lost in uic_reports:
        jobs[name] = check_report(doc, name, path, request_rel, expect["tb_sha256"], corners_of_report, lost)
        extraction_hashes.add(doc["extraction"]["netlist_sha256"])
        layout_hashes.add(doc["provenance"]["input"]["content_hash"])
    check(extraction_hashes == {expect["extraction_sha256"]}, f"extractions {sorted(extraction_hashes)} are not the control's committed netlist")
    check(layout_hashes == {f"sha256:{expect['layout_sha256']}"}, f"layout hashes {sorted(layout_hashes)} differ from the committed stream")

    control_codes = {rail: side_codes(only_testbench(docs["control"][rail], "")) for rail in RAILS}
    seeded_codes = {rail: side_codes(only_testbench(docs["seeded"][rail], "")) for rail in RAILS}
    uic_codes = {name: side_codes(only_testbench(doc, "")) for name, doc, *_ in uic_reports}
    op_point = {
        "unseeded": count(code for rail in RAILS for (_c, leg), joined in control_codes[rail].items() for code in joined.split("+") if code in OP_POINT_CODES),
        "seeded": count(code for rail in RAILS for (_c, leg), joined in seeded_codes[rail].items() for code in joined.split("+") if code in OP_POINT_CODES),
        "uic": count(code for name in uic_codes for (_c, leg), joined in uic_codes[name].items() for code in joined.split("+") if code in OP_POINT_CODES),
    }
    check(op_point["unseeded"], "unseeded control carries no operating-point diagnostic: the signature this record uses is absent")

    uic_all = [r for name, doc, *_ in uic_reports for r in classifier.pex_legs(doc, name)]
    uic_main = {(r["corner_id"], r["leg"]): r for r in uic_all if r["report"] != SUPP_REPORT}
    uic_supp = {(r["corner_id"], r["leg"]): r for r in uic_all if r["report"] == SUPP_REPORT}
    check(len(uic_main) == 2 * len(corners) and set(uic_main) == set(control), "the uic run does not classify the same (corner, leg) set as the controls")
    check((LOST_CORNER, "extracted") in uic_supp and (LOST_CORNER, "schematic") in uic_supp, "the one-corner report does not classify both legs")
    source = {(c, leg): report_name(rail_of(c)) for c in corners for leg in SIDES}
    source[(LOST_CORNER, "extracted")] = SUPP_REPORT
    uic = {key: uic_supp[key] if source[key] == SUPP_REPORT else uic_main[key] for key in uic_main}

    main_delta = {rail: index_rows(docs["uic"][rail]["delta"], UIC_MEASUREMENTS) for rail in RAILS}
    supp_delta = index_rows(docs["supp"]["delta"], UIC_MEASUREMENTS)

    def value(table: dict, corner: str, measurement: str, side: str):
        """One leg's value from a per-rail ``(corner, measurement)`` row table."""
        return table.get((corner, measurement), {}).get(f"{side}_value")

    def leg_diagnostics(name: str, corner: str, leg: str) -> list[dict]:
        return corner_records(only_testbench(docs_by_name[name], ""), leg).get(corner, {}).get("diagnostics") or []

    repeat = repeat_relative(
        {m: main_delta["3p630"][(LOST_CORNER, m)]["schematic_value"] for m in UIC_MEASUREMENTS},
        {m: supp_delta[(LOST_CORNER, m)]["schematic_value"] for m in UIC_MEASUREMENTS},
    )
    check(repeat is None or repeat <= FLEET_REPEAT_RTOL, f"the one-corner report's schematic leg disagrees with the rail report's at {LOST_CORNER}")

    preflight = check_preflight(docs["decks"], docs["logs"])

    table: list[dict] = []
    for corner in sorted(corners, key=lambda c: (order_key(c), c)):
        rail = rail_of(corner)
        for leg in SIDES:
            before, middle, after = control[(corner, leg)], seeded[(corner, leg)], uic[(corner, leg)]
            name = source[(corner, leg)]
            diags = leg_diagnostics(name, corner, leg)
            delta = supp_delta if name == SUPP_REPORT else main_delta[rail]
            row = {
                "rail": rail,
                "corner": corner,
                "leg": leg,
                "unseeded_class": before["class"],
                "seeded_class": middle["class"],
                "uic_class": after["class"],
                "uic_group": group_of(after["class"], after["complete"]),
                "change_vs_unseeded": change_of(before["class"], after["class"]),
                "uic_source": name,
                "unseeded_t_release_s": before["t_release_s"],
                "seeded_t_release_s": middle["t_release_s"],
                "uic_t_release_s": after["t_release_s"],
                "uic_release_vs_schematic_pct": None,
                "unseeded_v_resetn_end_v": before["v_resetn_end_v"],
                "seeded_v_resetn_end_v": middle["v_resetn_end_v"],
                "uic_v_resetn_end_v": after["v_resetn_end_v"],
                "uic_v_resetn_max_v": value(delta, corner, "v_resetn_max", leg),
                "uic_v_ptat_at_30ms_v": value(delta, corner, "v_ptat_at_30ms", leg),
                "uic_v_ctat_at_30ms_v": value(delta, corner, "v_ctat_at_30ms", leg),
                "uic_t_first_fall_s": after["t_first_fall_s"],
                "uic_t_last_fall_s": after["t_last_fall_s"],
                "uic_t_last_rise_s": after["t_last_rise_s"],
                "uic_first_failing_diagnostic": first_failing(diags, after),
                "unseeded_codes": control_codes[rail].get((corner, leg), ""),
                "seeded_codes": seeded_codes[rail].get((corner, leg), ""),
                "uic_codes": uic_codes[name].get((corner, leg), ""),
            }
            if leg == "extracted":
                row["uic_release_vs_schematic_pct"] = relative(uic[(corner, "schematic")]["t_release_s"], after["t_release_s"])
            table.append(row)

    def leg_row(corner: str, leg: str) -> dict:
        return next(r for r in table if r["corner"] == corner and r["leg"] == leg)

    def brief(r: dict) -> dict:
        return {k: r[k] for k in BRIEF}

    ext = [leg_row(c, "extracted") for c in corners]
    sch = [leg_row(c, "schematic") for c in corners]

    def group(c: str, leg: str) -> str:
        return leg_row(c, leg)["uic_group"]

    sustained_uic = [r["corner"] for r in ext if r["uic_class"] == "sustained_release"]
    pct = {r["corner"]: r["uic_release_vs_schematic_pct"] for r in ext if r["uic_class"] == "sustained_release"}
    pct_min, pct_max = value_range(pct.values())
    vf = {c: float(split_corner(c)[1][:-1]) for c in corners}

    def ptat_state(c: str, leg: str = "extracted") -> str:
        v = leg_row(c, leg)["uic_v_ptat_at_30ms_v"]
        if v is None:
            return "no_value"
        return "within_rails" if 0.0 <= v <= vf[c] else ("below_ground" if v < 0 else "above_rail")

    sch_drift = [
        (c, abs(uic[(c, "schematic")]["t_release_s"] - control[(c, "schematic")]["t_release_s"]) / control[(c, "schematic")]["t_release_s"])
        for c in corners
        if control[(c, "schematic")]["t_release_s"] and uic[(c, "schematic")]["t_release_s"]
    ]
    last = docs["uic"]["3p630"]
    uic_required = count((supp_delta if c == LOST_CORNER else main_delta[rail_of(c)])[(c, m)]["status"] for c in corners for m in REQUIRED)
    summary = {
        "record": RECORD.name,
        "controls": {"unseeded": UNSEEDED_RECORD, "seeded": SEEDED_RECORD},
        "start": {"analysis_args": f"{CONTROL_ARGS} {UIC_FLAG}", "rows": [row for row, _ in EXTRA_ROWS], "start_state_cards": "none: no .nodeset, no .ic"},
        "corners": len(corners),
        "reports": {name: report_counts(doc) for name, doc, *_ in uic_reports},
        "control_reports": {f"unseeded/{report_name(rail)}": report_counts(docs["control"][rail]) for rail in RAILS}
        | {f"seeded/{report_name(rail)}": report_counts(docs["seeded"][rail]) for rail in RAILS},
        "fleet": jobs,
        "lost_leg": {"corner": LOST_CORNER, "side": "extracted", "code": LOST_CODE, "taken_from": SUPP_REPORT, "schematic_repeat_max_relative": repeat},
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
            "unseeded": count(index_rows(docs["control"][rail_of(c)]["delta"], CONTROL_MEASUREMENTS)[(c, m)]["status"] for c in corners for m in REQUIRED),
            "seeded": count(index_rows(docs["seeded"][rail_of(c)]["delta"], UIC_MEASUREMENTS)[(c, m)]["status"] for c in corners for m in REQUIRED),
            "uic": uic_required,
        },
        "class_counts": {
            run: {leg: count(rows[(c, leg)]["class"] for c in corners) for leg in SIDES}
            for run, rows in (("unseeded", control), ("seeded", seeded), ("uic", uic))
        },
        "uic_groups": {leg: count(group(c, leg) for c in corners) for leg in SIDES},
        "change_counts": {
            "vs_unseeded": {leg: count(leg_row(c, leg)["change_vs_unseeded"].split(":")[0] for c in corners) for leg in SIDES},
            "vs_seeded": {leg: count(change_of(seeded[(c, leg)]["class"], uic[(c, leg)]["class"]).split(":")[0] for c in corners) for leg in SIDES},
        },
        "class_changes": {
            "vs_unseeded": [brief(r) for r in table if r["change_vs_unseeded"] != "unchanged"],
            "vs_seeded": [
                {k: r[k] for k in ("corner", "leg", "uic_group")} | {"seeded_class": r["seeded_class"], "uic_class": r["uic_class"], "change": change_of(r["seeded_class"], r["uic_class"])}
                for r in table
                if r["seeded_class"] != r["uic_class"]
            ],
        },
        "not_completed": [brief(r) | {"diagnostic": r["uic_first_failing_diagnostic"]} for r in table if r["uic_group"] == "aborted_or_incomplete"],
        "completed_without_release": [brief(r) | {"diagnostic": r["uic_first_failing_diagnostic"]} for r in ext if r["uic_class"] in ("no_release", "released_unsettled", "inconsistent")],
        "seed_unrecovered": {c: brief(leg_row(c, "extracted")) for c in SEED_UNRECOVERED},
        "release_vs_schematic_pct": {
            "uic_sustained": {"corners": len(pct), "min": pct_min, "max": pct_max},
            "uic_over_10pct": sorted(c for c, p in pct.items() if p is not None and p > 10.0),
        },
        "ptat_at_30ms": {
            "extracted_by_uic_class": {klass: count(ptat_state(c) for c in corners if uic[(c, "extracted")]["class"] == klass) for klass in sorted({uic[(c, "extracted")]["class"] for c in corners})},
            "extracted_within_rails": sorted(c for c in corners if ptat_state(c) == "within_rails"),
            "schematic_within_rails": sum(ptat_state(c, "schematic") == "within_rails" for c in corners),
            "extracted_max": max((leg_row(c, "extracted")["uic_v_ptat_at_30ms_v"] or 0.0) for c in corners),
            "extracted_min": min((leg_row(c, "extracted")["uic_v_ptat_at_30ms_v"] or 0.0) for c in corners),
        },
        "schematic_leg_t_release_drift_vs_unseeded": drift_summary(sch_drift),
        "operating_point_diagnostics": op_point,
        "preflight": {"corner": PREFLIGHT_CORNER, "legs": {}},
    }
    for leg in SIDES:
        fleet = {m: value(main_delta["3p630"], PREFLIGHT_CORNER, m, leg) for m in UIC_MEASUREMENTS}
        worst = check_preflight_fleet(preflight[leg], fleet, leg)
        summary["preflight"]["legs"][leg] = {"local": preflight[leg], "fleet": fleet, "max_relative": worst, "within": worst <= PREFLIGHT_RTOL}
    check(all(summary["preflight"]["legs"][leg]["within"] for leg in SIDES), "pre-flight: a local leg disagrees with its fleet row")

    abort = [r for r in table if any(code in ABORT_CODES for code in str(r["uic_codes"]).split("+"))]
    summary["abort_diagnostic_legs"] = [brief(r) for r in abort]
    stability = classifier.render_tsv(uic_all)
    return {
        "uic-comparison.tsv": render_tsv(COLUMNS, table),
        "release-stability.tsv": stability,
        "summary.json": json.dumps(summary, indent=2, sort_keys=True) + "\n",
    }


def default_paths() -> dict:
    control = PEX / "records" / UNSEEDED_RECORD
    seeded = PEX / "records" / SEEDED_RECORD
    rel = RECORD.relative_to(REPO)
    return {
        "tb": RECORD / "pextb-grid" / "tb-ramp.spice",
        "tb_control": control / "pextb-grid" / "tb-ramp.spice",
        "requests": {rail: RECORD / "pextb-grid" / f"request-ramp-{rail}.json" for rail in RAILS},
        "control_requests": {rail: control / "pextb-grid" / f"request-ramp-{rail}.json" for rail in RAILS},
        "seeded_requests": {rail: seeded / "pextb-grid" / f"request-ramp-{rail}.json" for rail in RAILS},
        "supp_request": RECORD / "pextb-grid" / SUPP_REQUEST,
        "control_table": control / "comparison" / "release-stability.tsv",
        "seeded_table": seeded / "comparison" / "release-stability.tsv",
        "control": {rail: control / f"grid-{rail}" / "klt-pex.report.json" for rail in RAILS},
        "seeded": {rail: seeded / f"grid-{rail}" / "klt-pex.report.json" for rail in RAILS},
        "uic": {rail: RECORD / f"grid-{rail}" / "klt-pex.report.json" for rail in RAILS},
        "supp": RECORD / SUPP_REPORT,
        "decks": {side: RECORD / "preflight" / f"{side}.corner.cir" for side in SIDES},
        "logs": {side: RECORD / "preflight" / f"{side}.ngspice.log.txt" for side in SIDES},
        "extraction": control / "grid" / "temp_por_top.pex.spice",
        "layout": REPO / "layout" / "temp_por_top" / "temp_por_top.gds",
        "rel": rel,
    }


def load_docs(paths: dict) -> tuple[dict, dict]:
    docs = {
        "tb": paths["tb"].read_bytes(),
        "tb_control": paths["tb_control"].read_bytes(),
        "requests": {rail: json.loads(path.read_text()) for rail, path in paths["requests"].items()},
        "control_requests": {rail: json.loads(path.read_text()) for rail, path in paths["control_requests"].items()},
        "seeded_requests": {rail: json.loads(path.read_text()) for rail, path in paths["seeded_requests"].items()},
        "supp_request": json.loads(paths["supp_request"].read_text()),
        "control_table": paths["control_table"].read_text(),
        "seeded_table": paths["seeded_table"].read_text(),
        "control": {rail: json.loads(path.read_text()) for rail, path in paths["control"].items()},
        "seeded": {rail: json.loads(path.read_text()) for rail, path in paths["seeded"].items()},
        "uic": {rail: json.loads(path.read_text()) for rail, path in paths["uic"].items()},
        "supp": json.loads(paths["supp"].read_text()),
        "decks": {side: path.read_text().splitlines() for side, path in paths["decks"].items()},
        "logs": {side: path.read_text() for side, path in paths["logs"].items()},
    }
    seen = {c for rail in RAILS for c, _ in index_rows(docs["control"][rail]["delta"], CONTROL_MEASUREMENTS)}
    rel = paths["rel"]
    expect = {
        "corners": sorted(seen, key=lambda c: (order_key(c), c)),
        "request_paths": paths["requests"],
        "request_rels": {rail: (rel / "pextb-grid" / f"request-ramp-{rail}.json").as_posix() for rail in RAILS},
        "supp_request_path": paths["supp_request"],
        "supp_request_rel": (rel / "pextb-grid" / SUPP_REQUEST).as_posix(),
        "tb_sha256": sha256_bytes(docs["tb"]),
        "extraction_sha256": sha256_file(paths["extraction"]),
        "layout_sha256": sha256_file(paths["layout"]),
    }
    return docs, expect


# ---------------------------------------------------------------------------- incomplete-leg cases

EXERCISE_CORNER = "tt/2.970V/-40C"


def exercise_incomplete(docs: dict, expect: dict, classifier) -> None:
    """Two incomplete legs, made from copies of the committed reports, through ``build``; nothing is written."""

    def edited(side: str, cards: tuple[str, ...], diagnostic: dict) -> tuple[dict, dict]:
        mutated = copy.deepcopy(docs)
        report = mutated["uic"]["2p970"]
        for (corner, measurement), row in index_rows(report["delta"], UIC_MEASUREMENTS).items():
            if corner == EXERCISE_CORNER and measurement in cards:
                row[f"{side}_value"] = None
        corner_records(only_testbench(report, "exercise"), side)[EXERCISE_CORNER].setdefault("diagnostics", []).append(diagnostic)
        summary = json.loads(build(mutated, expect, classifier)["summary.json"])
        found = [r for r in summary["not_completed"] if (r["corner"], r["leg"]) == (EXERCISE_CORNER, side)]
        check(len(found) == 1, f"incomplete {side} leg of {EXERCISE_CORNER} is not listed once in not_completed")
        return found[0], summary

    entry, summary = edited("schematic", UIC_MEASUREMENTS, {"severity": "error", "code": "timestep_too_small"})
    check(entry["diagnostic"] == "timestep_too_small", f"aborted schematic leg reports {entry['diagnostic']!r}")
    check(summary["release_vs_schematic_pct"]["uic_sustained"]["min"] is not None, "aborted schematic leg: no timing range over the comparable pairs")

    card = {"severity": "error", "code": "measurement", "message": f"measurement '{WINDOW_END}' produced no value -- ngspice reported: out of interval"}
    entry, _ = edited("extracted", (WINDOW_END,), card)
    check(entry["uic_t_release_s"] is not None, "truncated extracted leg lost its measured release")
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
            "analysis": {"kind": "tran", "args": CONTROL_ARGS},
            "corners": {"process": list(PROC_ORDER), "temperature_c": [-40, 27, 125]},
            "measurements": [{"name": n, "spice": f".meas tran {n}", "optional": n not in REQUIRED} for n in CONTROL_MEASUREMENTS],
        }

    tb = b"* testbench\n"
    control = {rail: base_request(rail) for rail in RAILS}
    seeded = copy.deepcopy(control)
    for rail in RAILS:
        seeded[rail]["measurements"] = [*seeded[rail]["measurements"], *({"name": n, "spice": s, "optional": True} for n, s in EXTRA_ROWS)]
    requests = copy.deepcopy(control)
    for rail in RAILS:
        requests[rail]["analysis"]["args"] = f"{CONTROL_ARGS} {UIC_FLAG}"
        requests[rail]["measurements"] = [*requests[rail]["measurements"], *({"name": n, "spice": s, "optional": True} for n, s in EXTRA_ROWS)]
    supp = copy.deepcopy(requests["3p630"])
    supp["corners"] = {"process": ["fs"], "temperature_c": [125]}
    good = lambda: check_inputs(tb, tb, requests, control, seeded, supp)  # noqa: E731
    good()
    bad = copy.deepcopy(requests)
    bad["2p970"]["analysis"]["args"] = CONTROL_ARGS
    failures += _expect_error("request without uic", lambda: check_inputs(tb, tb, bad, control, seeded, supp), "beyond uic")
    bad = copy.deepcopy(requests)
    bad["3p300"]["options"] = {"timeout_s": 1}
    failures += _expect_error("request with another change", lambda: check_inputs(tb, tb, bad, control, seeded, supp), "beyond uic")
    failures += _expect_error("edited testbench", lambda: check_inputs(b"* edited\n", tb, requests, control, seeded, supp), "byte-identical")
    bad = copy.deepcopy(supp)
    bad["corners"]["process"] = ["tt"]
    failures += _expect_error("one-corner request at another corner", lambda: check_inputs(tb, tb, requests, control, seeded, bad), "narrowed")

    deck = [f"tran {CONTROL_ARGS} {UIC_FLAG}"]
    log = f"{SKIPPED_OP}\n" + "".join(f"{n} =   1.00000e-03\n" for n in UIC_MEASUREMENTS)
    vals = check_preflight({"schematic": deck, "extracted": deck}, {"schematic": log, "extracted": log})
    failures += 0 if set(vals["extracted"]) == set(UIC_MEASUREMENTS) else 1
    failures += _expect_error("deck without uic", lambda: check_preflight({"schematic": [f"tran {CONTROL_ARGS}"], "extracted": deck}, {"schematic": log, "extracted": log}), "analysis line")
    failures += _expect_error("deck with an .ic card", lambda: check_preflight({"schematic": [".ic v(ptat)=1", *deck], "extracted": deck}, {"schematic": log, "extracted": log}), "start-state card")
    failures += _expect_error("log with an operating point", lambda: check_preflight({"schematic": deck, "extracted": deck}, {"schematic": log.replace(SKIPPED_OP, ""), "extracted": log}), "operating point was skipped")

    fleet = {"job_id": "klt-sim-000000000001", "state": "done", "exit_code": "0"}
    sharded = {"sides": {"schematic": {"environment": {"remote": {"fleet": [fleet, None]}}}, "extracted": {"environment": {"remote": fleet}}}}
    check([j["job_id"] for j in fleet_jobs(sharded, "schematic", "t")] == ["klt-sim-000000000001"], "sharded leg: one job after an empty slot")
    check([j["job_id"] for j in fleet_jobs(sharded, "extracted", "t")] == ["klt-sim-000000000001"], "unsharded leg: its one job")
    failures += _expect_error("leg without a job", lambda: fleet_jobs({"sides": {"schematic": {"environment": {"remote": {"fleet": [None]}}}}}, "schematic", "t"), "no fleet job")

    done = {"complete": True, "t_release_s": None, "v_resetn_end_v": 0.0}
    cut = {"complete": False, "t_release_s": 1e-3, "v_resetn_end_v": None}
    end_card = {"severity": "error", "code": "measurement", "message": f"measurement '{WINDOW_END}' produced no value -- out of interval"}
    check(first_failing([{"severity": "error", "code": "timestep_too_small"}], cut) == "timestep_too_small", "abort first")
    check("V_IH never crossed" in first_failing([{"severity": "info", "code": "measurement_absent"}, {"severity": "error", "code": "measurement"}], done), "completed leg without a release")
    check(first_failing([{"severity": "info", "code": "measurement_absent"}], {**done, "t_release_s": 1e-3}) == "", "released leg")
    check(first_failing([end_card], cut) == f"measurement: {end_card['message']}", "incomplete leg names the failed card")
    check(first_failing([], cut).startswith(f"incomplete: no {WINDOW_END}"), "incomplete leg names the missing endpoint")

    check(repeat_relative({"t": 0.0038054, "v": 3.63, "z": 0.0, "n": None}, {"t": 0.0038054, "v": 3.63, "z": 0.0, "n": None}) == 0.0, "exact repeat")
    check(repeat_relative({"t": 0.0038054, "v": 3.63}, {"t": 0.0038064, "v": 3.63}) > FLEET_REPEAT_RTOL, "a time is scaled by itself, not by a voltage")
    check(repeat_relative({"z": 0.0}, {"z": 1e-9}) == float("inf"), "zero reference")
    check(repeat_relative({"n": None}, {"n": None}) is None, "no comparable card")
    failures += _expect_error("card in one run only", lambda: repeat_relative({"t": 1.0}, {"t": None}), "one report only")
    check(value_range([None, 2.0, 1.0]) == (1.0, 2.0) and value_range([None]) == (None, None), "ranges over comparable values")
    check(drift_summary([]) == {"max_relative": None, "at": None}, "empty drift")
    check(group_of("incomplete", False) == "aborted_or_incomplete" and group_of("no_release", True) == "no_release", "groups")
    check(change_of("no_release", "sustained_release") == "recovered" and change_of("sustained_release", "no_release") == "regressed", "changes")

    if classifier is not None:
        aborted = classifier.classify({**{n: None for n in classifier.ROWS}, "vf": 3.63, WINDOW_END: None}, [{"severity": "error", "code": "timestep_too_small"}])
        failures += 0 if aborted["class"] == "incomplete" and not aborted["complete"] else 1
        lost = classifier.classify({**{n: None for n in classifier.ROWS}, "vf": 3.63}, [{"severity": "error", "code": LOST_CODE}])
        failures += 0 if lost["class"] == "incomplete" and not lost["complete"] else 1
    else:  # pragma: no cover
        failures += 1
    print("selftest: FAIL" if failures else "selftest: ok")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="re-derive and byte-compare with the committed files; exit 1 on drift")
    mode.add_argument("--selftest", action="store_true", help="synthetic inputs; no repo files are read or written")
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    try:
        docs, expect = load_docs(default_paths())
        classifier = load_classifier()
        outputs = build(docs, expect, classifier)
        if args.check:
            exercise_incomplete(docs, expect, classifier)
    except (CheckError, KeyError, IndexError, ValueError, TypeError, OSError) as e:
        print(f"FAIL {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if args.check:
        drift = [name for name in OUTPUTS if (HERE / name).read_text() != outputs[name]]
        for name in drift:
            print(f"DRIFT {name}")
        print("check: FAIL" if drift else "check: ok")
        return 1 if drift else 0
    for name in OUTPUTS:
        (HERE / name).write_text(outputs[name])
    print("wrote " + ", ".join(OUTPUTS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
