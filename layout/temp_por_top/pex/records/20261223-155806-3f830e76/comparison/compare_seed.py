#!/usr/bin/env python3
"""Compare the fixed-seed block PEX ramp grid (issue #454) with its unseeded control.

Pure standard library.  Reads the three committed ``klt pex`` ramp reports of
this record -- the #783 per-rail requests re-run on the batch fleet with one
``.nodeset`` line in the testbench and three ``optional`` rows in each request
-- beside their unseeded control: the three ramp reports, requests and
testbench of record ``20261223-132003-c70cdfd1``.  Every corner and leg of
both runs is classified with ``release_stability.py`` (#748, unchanged), and
three files are written beside this script:

* ``release-stability.tsv`` -- the classifier over the three seeded reports,
  one line per corner and leg; the same bytes as running the classifier from
  the record directory on the three reports.
* ``seed-comparison.tsv`` -- the 90 legs (45 corners x 2 legs): the control
  class, the seeded class, the change, both release times, the seeded release
  against the seeded schematic leg, RESETn at 30 ms on both runs, and the
  seeded RESETn maximum, PTAT and CTAT at 30 ms, fall and re-rise rows and
  diagnostic codes.
* ``summary.json`` -- the counts the record's README quotes, the 14 probed
  corners, every leg whose class differs from the control, and every fleet
  job of both runs.

Fail closed: the checks run before anything is written.  A seeded testbench
that is not the control's plus the one probe ``.nodeset`` line, a seeded
request that differs from the control's beyond ``netlist`` and the three probe
rows, a control whose failing extracted legs are not the issue's 14, a
control table that is not the one committed in the control record, a report
with a backend failure or an unfinished leg, a leg without a fleet job id, a
request or testbench hash that differs from its committed file, a rail whose
rows do not cover exactly the control's corners and its cards, an
error-severity abort diagnostic on any leg, extractions that are not the
control's committed netlist, an extracted MOS model set that differs from the
schematic's or carries an ``01v8`` model, or a layout hash that differs from
the committed stream exits 1 and writes nothing.

Usage:
  compare_seed.py            derive the three files beside this script
  compare_seed.py --check    re-derive and byte-compare with the committed
                             files; exit 1 on drift
  compare_seed.py --selftest synthetic inputs; no repo files are read or written
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import importlib.util
import io
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
RECORD = HERE.parent
PEX = RECORD.parents[1]
REPO = PEX.parents[2]

CONTROL_RECORD = "20261223-132003-c70cdfd1"
RAILS = {"2p970": "2.970V", "3p300": "3.300V", "3p630": "3.630V"}
RELEASE = "t_release_v_ih"
VDD_AT_RELEASE = "vdd_at_release"
FALLS = ("t_first_fall_v_il", "t_last_fall_v_il")
LAST_RISE = "t_last_rise_v_ih"
WINDOW_END = "v_resetn_at_30ms"
CONTROL_MEASUREMENTS = (RELEASE, VDD_AT_RELEASE, *FALLS, LAST_RISE, WINDOW_END)
SEED_ROWS = (
    ("v_resetn_max", ".meas tran v_resetn_max MAX v(resetn) FROM=0.001 TO=0.03"),
    ("v_ptat_at_30ms", ".meas tran v_ptat_at_30ms FIND v(ptat) AT=0.03"),
    ("v_ctat_at_30ms", ".meas tran v_ctat_at_30ms FIND v(ctat) AT=0.03"),
)
SEED_MEASUREMENTS = (*CONTROL_MEASUREMENTS, *(name for name, _ in SEED_ROWS))
REQUIRED = (RELEASE, VDD_AT_RELEASE)
SEEDED_NETLIST = "tb-ramp.nodeset.spice"
NODESET = ".nodeset v(ptat)=1.87649 v(ctat)=0.46613"
PROBE_REPEAT = "tt/3.630V/125C"
PROBED = (
    "ss/2.970V/-40C",
    "ff/2.970V/27C",
    "fs/3.300V/-40C",
    "tt/3.630V/-40C",
    "sf/3.630V/-40C",
    "sf/3.630V/27C",
    "sf/3.630V/125C",
    "fs/3.630V/125C",
    "sf/2.970V/-40C",
    "sf/2.970V/27C",
    "sf/3.300V/27C",
    "ss/3.630V/27C",
    "ff/3.630V/27C",
    PROBE_REPEAT,
)
SIDES = ("schematic", "extracted")
PROC_ORDER = {"tt": 0, "ss": 1, "ff": 2, "sf": 3, "fs": 4}
TEMP_ORDER = {"-40C": 0, "27C": 1, "125C": 2}
ABORT_CODES = frozenset({"singular_matrix", "timestep_too_small", "nonconvergence", "analysis_aborted"})
OUTPUTS = ("seed-comparison.tsv", "release-stability.tsv", "summary.json")

COLUMNS = (
    "rail",
    "corner",
    "leg",
    "control_class",
    "seeded_class",
    "change",
    "control_t_release_s",
    "seeded_t_release_s",
    "seeded_release_vs_schematic_pct",
    "control_v_resetn_end_v",
    "seeded_v_resetn_end_v",
    "seeded_v_resetn_max_v",
    "seeded_v_ptat_at_30ms_v",
    "seeded_v_ctat_at_30ms_v",
    "seeded_t_first_fall_s",
    "seeded_t_last_fall_s",
    "seeded_t_last_rise_s",
    "control_codes",
    "seeded_codes",
)
BRIEF = (
    "rail",
    "corner",
    "leg",
    "control_class",
    "seeded_class",
    "change",
    "control_t_release_s",
    "seeded_t_release_s",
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


def check_seeded_testbench(seeded: list[str], control: list[str], name: str) -> None:
    """The seeded testbench is the control's with the one probe line inserted."""
    check(len(seeded) == len(control) + 1, f"{name}: {len(seeded)} lines, the control has {len(control)}")
    inserted = [k for k in range(len(seeded)) if seeded[:k] + seeded[k + 1 :] == control]
    check(len(inserted) == 1, f"{name}: removing no single line gives the control testbench")
    check(seeded[inserted[0]] == NODESET, f"{name}: the inserted line is not the probe's nodeset")


def seed_row(name: str, spice: str) -> dict:
    return {"name": name, "spice": spice, "unit": "V", "optional": True}


def check_seeded_request(seeded: dict, control: dict, probe_rows: dict[str, str], name: str) -> None:
    """The seeded request is the control's with `netlist` redirected and the three probe rows appended."""
    for row, spice in SEED_ROWS:
        check(probe_rows.get(row) == spice, f"control probe request: card {row} is not {spice!r}")
    want = copy.deepcopy(control)
    want["netlist"] = SEEDED_NETLIST
    want["measurements"] = [*control["measurements"], *(seed_row(row, spice) for row, spice in SEED_ROWS)]
    check(seeded == want, f"{name}: differs from the control request beyond netlist and the three seed rows")
    check([m["name"] for m in control["measurements"]] == list(CONTROL_MEASUREMENTS), f"{name}: control cards differ from {CONTROL_MEASUREMENTS}")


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


def side_codes(testbench: dict) -> dict[tuple[str, str], str]:
    """(corner, side) -> ``+``-joined diagnostic codes of that leg's corner."""
    codes: dict[tuple[str, str], str] = {}
    for side in SIDES:
        for corner in testbench.get("sides", {}).get(side, {}).get("corners", []):
            codes[(corner["corner_id"], side)] = "+".join(d.get("code", "") for d in corner.get("diagnostics", []))
    return codes


def only_testbench(report: dict, name: str) -> dict:
    benches = report.get("testbenches") or []
    check(len(benches) == 1, f"{name}: expected one testbench, found {len(benches)}")
    return benches[0]


def fleet_jobs(testbench: dict, name: str) -> dict[str, list[dict]]:
    """Per side, the fleet jobs of that leg as the summary records them."""
    out: dict[str, list[dict]] = {}
    for side in SIDES:
        remote = testbench.get("sides", {}).get(side, {}).get("environment", {}).get("remote") or {}
        fleet = remote.get("fleet") or []
        check(fleet, f"{name}: {side} leg records no fleet job")
        jobs = []
        for job in fleet:
            check(job.get("job_id"), f"{name}: {side} leg has a fleet entry without a job id")
            environment = (job.get("worker_environment") or {}).get("simulator") or {}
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
                    "ngspice": environment.get("version_banner", "").splitlines()[1].split(":")[0].strip("* ") if environment.get("version_banner") else None,
                    "pdk_stamp": ((job.get("worker_environment") or {}).get("pdk") or {}).get("stamp_text"),
                }
            )
        out[side] = jobs
    return out


def check_report(report: dict, name: str, request: Path, tb_sha256: str, measurements: tuple[str, ...], corners: list[str]) -> dict[str, list[dict]]:
    """The fail-closed checks on one report; returns its per-side fleet jobs."""
    check(report.get("backend_failure") is None, f"{name}: backend_failure is set")
    check(report.get("unfinished") == [], f"{name}: unfinished legs {report.get('unfinished')}")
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
        testbench.get("request_sha256") == f"sha256:{sha256_bytes(request.read_bytes())}",
        f"{name}: request_sha256 differs from {request}",
    )
    check(testbench.get("netlist_sha256") == f"sha256:{tb_sha256}", f"{name}: netlist_sha256 is not the committed testbench's")
    rows = index_rows(report.get("delta") or [], measurements)
    check(len(rows) == len(corners) * len(measurements), f"{name}: {len(rows)} rows, expected {len(corners)} x {len(measurements)}")
    check(set(rows) == {(corner, m) for corner in corners for m in measurements}, f"{name}: (corner, measurement) key set differs from corners x cards")
    check(sorted({c for c, _ in rows}) == sorted(corners), f"{name}: corners differ from the control's")
    check(
        sorted(testbench.get("measurement_names") or []) == sorted(measurements),
        f"{name}: measurement_names differ from the expected cards",
    )
    for side in SIDES:
        for corner in testbench.get("sides", {}).get(side, {}).get("corners", []):
            for diagnostic in corner.get("diagnostics") or ():
                code = diagnostic.get("code")
                if code in ABORT_CODES and diagnostic.get("severity") == "error":
                    raise CheckError(f"{name}: {side} leg of {corner['corner_id']} carries the abort diagnostic {code}")
    return fleet_jobs(testbench, name)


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


def build(docs: dict, expect: dict, classifier) -> dict[str, str]:
    """Run the fail-closed checks, then derive the three outputs as text."""
    corners: list[str] = expect["corners"]
    by_rail: dict[str, list[str]] = {rail: [c for c in corners if rail_of(c) == rail] for rail in RAILS}
    for rail, members in by_rail.items():
        check(members, f"no corner on the {RAILS[rail]} rail")

    check_seeded_testbench(docs["tb_seeded"], docs["tb_control"], f"pextb-grid/{SEEDED_NETLIST}")
    check(docs["tb_seeded"] == docs["tb_probe"], f"pextb-grid/{SEEDED_NETLIST} differs from the control record's probe testbench")
    for rail in RAILS:
        check_seeded_request(docs["requests"][rail], docs["control_requests"][rail], docs["probe_rows"], f"pextb-grid/request-ramp-{rail}.json")

    control_rows = [r for rail in RAILS for r in classifier.pex_legs(docs["control"][rail], report_name(rail))]
    check(
        classifier.render_tsv(control_rows) == docs["control_table"],
        "control: the classifier table differs from the one committed in the control record",
    )
    control = {(r["corner_id"], r["leg"]): r for r in control_rows}
    seeded_rows = [r for rail in RAILS for r in classifier.pex_legs(docs["seeded"][rail], report_name(rail))]
    seeded = {(r["corner_id"], r["leg"]): r for r in seeded_rows}
    check(len(control) == len(seeded) == 2 * len(corners) and set(control) == set(seeded), "the two runs do not classify the same (corner, leg) set")
    failing_control = sorted(c for c in corners if control[(c, "extracted")]["class"] != "sustained_release")
    check(failing_control == sorted(PROBED), f"control failing corners {failing_control} differ from the issue's {len(PROBED)}")

    jobs: dict[str, dict] = {}
    extraction_hashes: set[str] = set()
    layout_hashes: set[str] = set()
    for rail in RAILS:
        name = report_name(rail)
        jobs[f"control/{name}"] = check_report(
            docs["control"][rail], f"control {name}", expect["control_request_paths"][rail], expect["control_tb_sha256"], CONTROL_MEASUREMENTS, by_rail[rail]
        )
        jobs[name] = check_report(docs["seeded"][rail], name, expect["seeded_request_paths"][rail], expect["seeded_tb_sha256"], SEED_MEASUREMENTS, by_rail[rail])
        for doc in (docs["control"][rail], docs["seeded"][rail]):
            extraction_hashes.add(doc["extraction"]["netlist_sha256"])
            layout_hashes.add(doc["provenance"]["input"]["content_hash"])
    check(extraction_hashes == {expect["extraction_sha256"]}, f"extractions {sorted(extraction_hashes)} are not the control's committed netlist")
    check(layout_hashes == {f"sha256:{expect['layout_sha256']}"}, f"layout hashes {sorted(layout_hashes)} differ from the committed stream")

    control_delta = {rail: index_rows(docs["control"][rail]["delta"], CONTROL_MEASUREMENTS) for rail in RAILS}
    seeded_delta = {rail: index_rows(docs["seeded"][rail]["delta"], SEED_MEASUREMENTS) for rail in RAILS}
    control_codes = {rail: side_codes(only_testbench(docs["control"][rail], "")) for rail in RAILS}
    seeded_codes = {rail: side_codes(only_testbench(docs["seeded"][rail], "")) for rail in RAILS}

    def value(delta: dict, corner: str, measurement: str, side: str):
        return delta[rail_of(corner)].get((corner, measurement), {}).get(f"{side}_value")

    def release_pct(delta: dict, corner: str) -> float | None:
        sch = value(delta, corner, RELEASE, "schematic")
        ext = value(delta, corner, RELEASE, "extracted")
        return (ext - sch) / sch * 100.0 if sch and ext is not None else None

    table: list[dict] = []
    for corner in sorted(corners, key=lambda c: (order_key(c), c)):
        rail = rail_of(corner)
        pct = release_pct(seeded_delta, corner)
        for leg in SIDES:
            before, after = control[(corner, leg)], seeded[(corner, leg)]
            table.append(
                {
                    "rail": rail,
                    "corner": corner,
                    "leg": leg,
                    "control_class": before["class"],
                    "seeded_class": after["class"],
                    "change": change_of(before["class"], after["class"]),
                    "control_t_release_s": before["t_release_s"],
                    "seeded_t_release_s": after["t_release_s"],
                    "seeded_release_vs_schematic_pct": pct if leg == "extracted" else None,
                    "control_v_resetn_end_v": before["v_resetn_end_v"],
                    "seeded_v_resetn_end_v": after["v_resetn_end_v"],
                    "seeded_v_resetn_max_v": value(seeded_delta, corner, "v_resetn_max", leg),
                    "seeded_v_ptat_at_30ms_v": value(seeded_delta, corner, "v_ptat_at_30ms", leg),
                    "seeded_v_ctat_at_30ms_v": value(seeded_delta, corner, "v_ctat_at_30ms", leg),
                    "seeded_t_first_fall_s": after["t_first_fall_s"],
                    "seeded_t_last_fall_s": after["t_last_fall_s"],
                    "seeded_t_last_rise_s": after["t_last_rise_s"],
                    "control_codes": control_codes[rail].get((corner, leg), ""),
                    "seeded_codes": seeded_codes[rail].get((corner, leg), ""),
                }
            )

    def leg_row(corner: str, leg: str) -> dict:
        return next(r for r in table if r["corner"] == corner and r["leg"] == leg)

    def brief(r: dict) -> dict:
        return {k: r[k] for k in BRIEF}

    def probed(corner: str) -> dict:
        r = leg_row(corner, "extracted")
        sch = leg_row(corner, "schematic")
        out = brief(r)
        out["control_class"] = control[(corner, "extracted")]["class"]
        out["seeded_schematic_t_release_s"] = sch["seeded_t_release_s"]
        for key in (
            "seeded_release_vs_schematic_pct",
            "seeded_v_resetn_max_v",
            "seeded_v_ptat_at_30ms_v",
            "seeded_v_ctat_at_30ms_v",
            "seeded_v_resetn_end_v",
            "seeded_t_first_fall_s",
            "seeded_t_last_fall_s",
            "seeded_t_last_rise_s",
        ):
            out[key] = r[key]
        return out

    probed_rows = [probed(c) for c in sorted(PROBED, key=lambda c: (order_key(c), c))]
    changes = [brief(r) for r in table if r["change"] != "unchanged"]
    sustained_seeded = [r for r in table if r["leg"] == "extracted" and r["seeded_class"] == "sustained_release"]
    sustained_control = [c for c in corners if control[(c, "extracted")]["class"] == "sustained_release"]
    pct_seeded = {r["corner"]: r["seeded_release_vs_schematic_pct"] for r in sustained_seeded}
    pct_control = {c: release_pct(control_delta, c) for c in sustained_control}
    sch_drift = [
        (
            c,
            abs(seeded[(c, "schematic")]["t_release_s"] - control[(c, "schematic")]["t_release_s"]) / control[(c, "schematic")]["t_release_s"],
        )
        for c in corners
        if control[(c, "schematic")]["t_release_s"] and seeded[(c, "schematic")]["t_release_s"]
    ]
    ptat_sign = {
        leg: {
            klass: count(
                "negative" if (leg_row(c, leg)["seeded_v_ptat_at_30ms_v"] or 0) < 0 else "non_negative"
                for c in corners
                if seeded[(c, leg)]["class"] == klass
            )
            for klass in sorted({seeded[(c, leg)]["class"] for c in corners})
        }
        for leg in SIDES
    }
    def codes_by_side(codes: dict) -> dict[str, dict[str, int]]:
        return {
            side: count(code for rail in RAILS for (_c, leg), joined in codes[rail].items() if leg == side for code in joined.split("+") if code)
            for side in SIDES
        }

    last_report = docs["seeded"]["3p630"]
    summary = {
        "record": RECORD.name,
        "control_record": CONTROL_RECORD,
        "seed": {"nodeset": NODESET, "legs": list(SIDES), "rows": [row for row, _ in SEED_ROWS]},
        "corners": len(corners),
        "reports": {f"grid-{rail}/klt-pex.report.json": report_counts(docs["seeded"][rail]) for rail in RAILS}
        | {f"control/grid-{rail}/klt-pex.report.json": report_counts(docs["control"][rail]) for rail in RAILS},
        "fleet": jobs,
        "extraction": {
            "netlist_sha256": expect["extraction_sha256"],
            "device_count": last_report["extraction"]["device_count"],
            "net_count": last_report["extraction"]["net_count"],
            "layout_content_hash": f"sha256:{expect['layout_sha256']}",
            "seeded_testbench_sha256": expect["seeded_tb_sha256"],
            "control_testbench_sha256": expect["control_tb_sha256"],
            "model_mismatch_kind": (last_report.get("model_mismatch") or {}).get("kind"),
            "mos_models": {m: n for m, n in sorted(((last_report.get("model_mismatch") or {}).get("counts") or {}).get("extracted", {}).items()) if "fet" in m},
            "body_bias_status": last_report["body_bias"]["status"],
            "body_bias_unbiased_device_count": last_report["body_bias"].get("unbiased_device_count"),
        },
        "required_rows": {
            "control": count(control_delta[rail_of(c)][(c, m)]["status"] for c in corners for m in REQUIRED),
            "seeded": count(seeded_delta[rail_of(c)][(c, m)]["status"] for c in corners for m in REQUIRED),
        },
        "class_counts": {
            "control": {leg: count(control[(c, leg)]["class"] for c in corners) for leg in SIDES},
            "seeded": {leg: count(seeded[(c, leg)]["class"] for c in corners) for leg in SIDES},
        },
        "change_counts": {leg: count(leg_row(c, leg)["change"].split(":")[0] for c in corners) for leg in SIDES},
        "class_changes": changes,
        "probed": {
            "probe_repeat": PROBE_REPEAT,
            "corners": probed_rows,
            "recovered": [r["corner"] for r in probed_rows if r["change"] == "recovered"],
            "not_recovered": [r["corner"] for r in probed_rows if r["change"] != "recovered"],
        },
        "release_vs_schematic_pct": {
            "seeded_sustained": {"corners": len(pct_seeded), "min": min(pct_seeded.values()), "max": max(pct_seeded.values())},
            "control_sustained": {"corners": len(pct_control), "min": min(pct_control.values()), "max": max(pct_control.values())},
            "seeded_over_10pct": sorted(c for c, p in pct_seeded.items() if p > 10.0),
            "control_over_10pct": sorted(c for c, p in pct_control.items() if p > 10.0),
        },
        "schematic_leg_t_release_drift": {
            "max_relative": max(d for _, d in sch_drift),
            "at": max(sch_drift, key=lambda x: x[1])[0],
        },
        "ptat_at_30ms_sign_by_seeded_class": ptat_sign,
        "diagnostics_by_side": {"control": codes_by_side(control_codes), "seeded": codes_by_side(seeded_codes)},
    }
    stability = classifier.render_tsv(seeded_rows)
    return {
        "seed-comparison.tsv": render_tsv(COLUMNS, table),
        "release-stability.tsv": stability,
        "summary.json": json.dumps(summary, indent=2, sort_keys=True) + "\n",
    }


def default_paths() -> dict:
    control = PEX / "records" / CONTROL_RECORD
    return {
        "tb_seeded": RECORD / "pextb-grid" / SEEDED_NETLIST,
        "tb_control": control / "pextb-grid" / "tb-ramp.spice",
        "tb_probe": control / "probe" / SEEDED_NETLIST,
        "requests": {rail: RECORD / "pextb-grid" / f"request-ramp-{rail}.json" for rail in RAILS},
        "control_requests": {rail: control / "pextb-grid" / f"request-ramp-{rail}.json" for rail in RAILS},
        "probe_request": control / "probe" / "request-probe-tt-3p630-125c-nodeset.json",
        "control_table": control / "comparison" / "release-stability.tsv",
        "control": {rail: control / f"grid-{rail}" / "klt-pex.report.json" for rail in RAILS},
        "seeded": {rail: RECORD / f"grid-{rail}" / "klt-pex.report.json" for rail in RAILS},
        "extraction": control / "grid" / "temp_por_top.pex.spice",
        "layout": REPO / "layout" / "temp_por_top" / "temp_por_top.gds",
    }


def load_docs(paths: dict) -> tuple[dict, dict]:
    docs = {
        "tb_seeded": paths["tb_seeded"].read_text().splitlines(),
        "tb_control": paths["tb_control"].read_text().splitlines(),
        "tb_probe": paths["tb_probe"].read_text().splitlines(),
        "requests": {rail: json.loads(path.read_text()) for rail, path in paths["requests"].items()},
        "control_requests": {rail: json.loads(path.read_text()) for rail, path in paths["control_requests"].items()},
        "probe_rows": {m["name"]: m["spice"] for m in json.loads(paths["probe_request"].read_text())["measurements"]},
        "control_table": paths["control_table"].read_text(),
        "control": {rail: json.loads(path.read_text()) for rail, path in paths["control"].items()},
        "seeded": {rail: json.loads(path.read_text()) for rail, path in paths["seeded"].items()},
    }
    control = {rail: docs["control"][rail] for rail in RAILS}
    seen = {c for rail in RAILS for c, _ in index_rows(control[rail]["delta"], CONTROL_MEASUREMENTS)}
    expect = {
        "corners": sorted(seen, key=lambda c: (order_key(c), c)),
        "control_request_paths": paths["control_requests"],
        "seeded_request_paths": paths["requests"],
        "control_tb_sha256": sha256_file(paths["tb_control"]),
        "seeded_tb_sha256": sha256_file(paths["tb_seeded"]),
        "extraction_sha256": sha256_file(paths["extraction"]),
        "layout_sha256": sha256_file(paths["layout"]),
    }
    return docs, expect


# ---------------------------------------------------------------------------- selftest


def _corner(rail: str, proc: str = "tt", temp: str = "27C") -> str:
    return f"{proc}/{RAILS[rail]}/{temp}"


def _all_corners() -> list[str]:
    return [_corner(rail, proc, temp) for rail in RAILS for proc in PROC_ORDER for temp in TEMP_ORDER]


def _legs(corner: str, klass: str, release: float) -> dict[str, float | None]:
    vf = float(split_corner(corner)[1][:-1])
    t = release
    if klass == "sustained_release":
        return {RELEASE: t, VDD_AT_RELEASE: vf, LAST_RISE: t, WINDOW_END: 0.95 * vf, "v_resetn_max": 0.95 * vf, "v_ptat_at_30ms": -1.0, "v_ctat_at_30ms": 0.5}
    if klass == "reasserted":
        return {RELEASE: t, VDD_AT_RELEASE: vf, FALLS[0]: t + 1e-6, FALLS[1]: t + 0.01, LAST_RISE: t, WINDOW_END: 0.0, "v_resetn_max": 0.9 * vf, "v_ptat_at_30ms": -3.0, "v_ctat_at_30ms": 0.02}
    return {WINDOW_END: 0.0, "v_resetn_max": 0.01, "v_ptat_at_30ms": -3.0, "v_ctat_at_30ms": 0.02}


def _pex_report(name: str, cards: tuple[str, ...], legs: dict[tuple[str, str], dict], request_sha: str, tb_sha: str, mos: str = "g5v0d10v5") -> dict:
    delta = []
    sides = {side: {"corners": [], "environment": {"remote": {"fleet": [{"job_id": f"klt-sim-{name}-{side[0]}", "state": "done", "exit_code": "0"}]}}} for side in SIDES}
    for (corner, side), values in sorted(legs.items()):
        if side != "schematic":
            continue
        for card in cards:
            sch = values.get(card)
            ext = legs[(corner, "extracted")].get(card)
            both = sch is not None and ext is not None
            delta.append(
                {
                    "spec_row": card,
                    "testbench": name,
                    "measurement": card,
                    "corner_id": corner,
                    "schematic_value": sch,
                    "extracted_value": ext,
                    "delta_pct": 0.0 if both and sch else None,
                    "status": "pass" if (both or (sch is None and ext is None)) else "error",
                    "schematic_status": "pass" if sch is not None else "absent",
                    "extracted_status": "pass" if ext is not None else ("absent" if sch is None else "error"),
                }
            )
    for (corner, side) in sorted(legs):
        sides[side]["corners"].append({"corner_id": corner, "status": "pass", "produced_value": True, "diagnostics": []})
    models = {f"sky130_fd_pr__nfet_{mos}": 61, f"sky130_fd_pr__pfet_{mos}": 53}
    return {
        "status": "error",
        "passed": len(delta),
        "failed": 0,
        "errored": 0,
        "backend_failure": None,
        "unfinished": [],
        "model_mismatch": {"kind": "count_only", "counts": {"reference": dict(models), "extracted": dict(models)}},
        "extraction": {"device_count": 154, "net_count": 71, "netlist_sha256": "ext", "model": {}},
        "body_bias": {"status": "biased", "unbiased_device_count": 0},
        "provenance": {"input": {"content_hash": "sha256:layout"}},
        "testbenches": [
            {
                "request": {"path": f"{name}.json", "scope": "repo"},
                "request_sha256": f"sha256:{request_sha}",
                "measurement_names": list(cards),
                "netlist": {"path": "tb", "scope": "repo"},
                "netlist_sha256": f"sha256:{tb_sha}",
                "sides": sides,
            }
        ],
        "delta": delta,
    }


class _FakePath:
    def __init__(self, digest: str) -> None:
        self.digest = digest

    def read_bytes(self) -> bytes:
        return self.digest.encode()

    def __str__(self) -> str:
        return "<selftest>"


def selftest() -> int:
    classifier = load_classifier()
    corners = _all_corners()
    no_release = [c for c in PROBED if c != PROBE_REPEAT][:8]
    reasserted = [c for c in PROBED if c != PROBE_REPEAT][8:]
    control_class = {c: "sustained_release" for c in corners}
    for c in no_release:
        control_class[c] = "no_release"
    for c in reasserted:
        control_class[c] = "reasserted"
    control_class[PROBE_REPEAT] = "no_release"
    recovered = [no_release[0], no_release[2], no_release[4], reasserted[1], reasserted[3], reasserted[4], PROBE_REPEAT]
    still = {no_release[1]: "reasserted", no_release[3]: "reasserted", no_release[5]: "reasserted", reasserted[0]: "no_release", reasserted[2]: "no_release"}
    same_failing = {no_release[6]: "no_release", no_release[7]: "no_release"}
    regressed = {c: klass for c, klass in zip([c for c in corners if control_class[c] == "sustained_release"][:6], ("no_release",) * 4 + ("reasserted",) * 2)}
    seeded_class = dict(control_class)
    for c in recovered:
        seeded_class[c] = "sustained_release"
    seeded_class.update(still)
    seeded_class.update(same_failing)
    seeded_class.update(regressed)
    release = {c: 0.002 + 0.0001 * corners.index(c) for c in corners}

    def cards(controls: bool) -> tuple[str, ...]:
        return CONTROL_MEASUREMENTS if controls else SEED_MEASUREMENTS

    def legs(classes: dict, seeded: bool) -> dict[tuple[str, str], dict]:
        out = {}
        for c in corners:
            out[(c, "schematic")] = _legs(c, "sustained_release", release[c] * (1.0005 if seeded else 1.0))
            out[(c, "extracted")] = _legs(c, classes[c], release[c] * (1.03 if seeded else 1.02) if classes[c] != "no_release" else release[c])
        return out

    docs = {
        "tb_control": [".param rate=10000", ".save v(vdd)", ".options method=gear", ".include x"],
        "tb_seeded": [".param rate=10000", ".save v(vdd)", NODESET, ".options method=gear", ".include x"],
        "tb_probe": [".param rate=10000", ".save v(vdd)", NODESET, ".options method=gear", ".include x"],
        "control_requests": {},
        "requests": {},
        "probe_rows": {row: spice for row, spice in SEED_ROWS},
        "control": {},
        "seeded": {},
    }
    for rail in RAILS:
        v_ih, v_il = float(RAILS[rail][:-1]) * 0.8, float(RAILS[rail][:-1]) * 0.2
        control_request = {
            "netlist": "tb-ramp.spice",
            "backend": "batch",
            "corners": {"process": list(PROC_ORDER), "supply_v": {"vset": [float(RAILS[rail][:-1])]}, "temperature_c": [-40, 27, 125]},
            "measurements": [
                {"name": RELEASE, "spice": f".meas tran {RELEASE} WHEN v(resetn)={v_ih} RISE=1", "unit": "s"},
                {"name": VDD_AT_RELEASE, "spice": f".meas tran {VDD_AT_RELEASE} FIND v(vdd) WHEN v(resetn)={v_ih} RISE=1", "unit": "V"},
                {"name": FALLS[0], "spice": f".meas tran {FALLS[0]} WHEN v(resetn)={v_il} FALL=1", "unit": "s", "optional": True},
                {"name": FALLS[1], "spice": f".meas tran {FALLS[1]} WHEN v(resetn)={v_il} FALL=LAST", "unit": "s", "optional": True},
                {"name": LAST_RISE, "spice": f".meas tran {LAST_RISE} WHEN v(resetn)={v_ih} RISE=LAST", "unit": "s", "optional": True},
                {"name": WINDOW_END, "spice": f".meas tran {WINDOW_END} FIND v(resetn) AT=0.03", "unit": "V", "optional": True},
            ],
        }
        seeded_request = copy.deepcopy(control_request)
        seeded_request["netlist"] = SEEDED_NETLIST
        seeded_request["measurements"].extend(seed_row(row, spice) for row, spice in SEED_ROWS)
        docs["control_requests"][rail] = control_request
        docs["requests"][rail] = seeded_request
        members = [c for c in corners if rail_of(c) == rail]
        docs["control"][rail] = _pex_report(f"request-ramp-{rail}", cards(True), {(c, s): v for (c, s), v in legs(control_class, False).items() if c in members}, sha256_bytes(f"req-{rail}".encode()), "tb-control")
        docs["seeded"][rail] = _pex_report(f"request-ramp-{rail}", cards(False), {(c, s): v for (c, s), v in legs(seeded_class, True).items() if c in members}, sha256_bytes(f"seed-{rail}".encode()), "tb-seeded")
    docs["control_table"] = classifier.render_tsv([r for rail in RAILS for r in classifier.pex_legs(docs["control"][rail], report_name(rail))])
    expect = {
        "corners": corners,
        "control_request_paths": {rail: _FakePath(f"req-{rail}") for rail in RAILS},
        "seeded_request_paths": {rail: _FakePath(f"seed-{rail}") for rail in RAILS},
        "control_tb_sha256": "tb-control",
        "seeded_tb_sha256": "tb-seeded",
        "extraction_sha256": "ext",
        "layout_sha256": "layout",
    }

    def run(d: dict) -> dict[str, str]:
        return build(d, expect, classifier)

    failures = 0

    def expect_ok(label: str, got, want) -> None:
        nonlocal failures
        if got != want:
            failures += 1
            print(f"FAIL {label}: got {got!r}, want {want!r}")

    def refused(label: str, mutate) -> None:
        nonlocal failures
        bad = copy.deepcopy(docs)
        mutate(bad)
        try:
            run(bad)
        except CheckError:
            return
        failures += 1
        print(f"FAIL {label}: not refused")

    out = run(docs)
    table = list(csv.DictReader(io.StringIO(out["seed-comparison.tsv"]), delimiter="\t"))
    expect_ok("table row count", len(table), 2 * len(corners))
    expect_ok("table columns", tuple(table[0]), COLUMNS)
    expect_ok("stability row count", len(out["release-stability.tsv"].splitlines()), 1 + 2 * len(corners))
    expect_ok(
        "stability is the classifier's own rendering",
        out["release-stability.tsv"],
        classifier.render_tsv([r for rail in RAILS for r in classifier.pex_legs(docs["seeded"][rail], report_name(rail))]),
    )
    by_leg = {(r["corner"], r["leg"]): r for r in table}
    expect_ok("schematic leg unchanged everywhere", {by_leg[(c, "schematic")]["change"] for c in corners}, {"unchanged"})
    expect_ok("recovered", sorted(c for c in corners if by_leg[(c, "extracted")]["change"] == "recovered"), sorted(recovered))
    expect_ok("regressed", sorted(c for c in corners if by_leg[(c, "extracted")]["change"] == "regressed"), sorted(regressed))
    expect_ok("still failing", {c: by_leg[(c, "extracted")]["change"] for c in still}, {c: f"still_failing:{control_class[c]}->{klass}" for c, klass in still.items()})
    expect_ok("same failing class reads unchanged", {by_leg[(c, "extracted")]["change"] for c in same_failing}, {"unchanged"})
    expect_ok("release pct on every extracted leg that releases", all((r["seeded_release_vs_schematic_pct"] != "") == (r["seeded_t_release_s"] != "") for r in table if r["leg"] == "extracted"), True)
    expect_ok("release pct absent on the schematic leg", all(by_leg[(c, "schematic")]["seeded_release_vs_schematic_pct"] == "" for c in corners), True)
    r = by_leg[(recovered[0], "extracted")]
    expect_ok("seeded ptat and ctat carried", (r["seeded_v_ptat_at_30ms_v"], r["seeded_v_ctat_at_30ms_v"]), ("-1.0", "0.5"))
    expect_ok("no release has an empty time", by_leg[(no_release[6], "extracted")]["seeded_t_release_s"], "")
    summary = json.loads(out["summary.json"])
    expect_ok("class counts, control extracted", summary["class_counts"]["control"]["extracted"], {"no_release": 9, "reasserted": 5, "sustained_release": 31})
    expect_ok(
        "class counts, seeded extracted",
        summary["class_counts"]["seeded"]["extracted"],
        {"no_release": len(same_failing) + 2 + 4, "reasserted": 3 + 2, "sustained_release": 31 - 6 + len(recovered)},
    )
    expect_ok("change counts, extracted", summary["change_counts"]["extracted"], {"recovered": len(recovered), "regressed": 6, "still_failing": len(still), "unchanged": 45 - len(recovered) - 6 - len(still)})
    expect_ok("class changes list every changed leg", len(summary["class_changes"]), len(recovered) + 6 + len(still))
    expect_ok("probed list", [p["corner"] for p in summary["probed"]["corners"]], sorted(PROBED, key=lambda c: (order_key(c), c)))
    expect_ok("probed recovered", sorted(summary["probed"]["recovered"]), sorted(recovered))
    expect_ok("probed not recovered", sorted(summary["probed"]["not_recovered"]), sorted([*still, *same_failing]))
    pct = round((1.03 - 1.0005) / 1.0005 * 100, 9)
    window = summary["release_vs_schematic_pct"]["seeded_sustained"]
    expect_ok("release pct window", (window["corners"], round(window["min"], 9), round(window["max"], 9)), (31 - 6 + len(recovered), pct, pct))
    expect_ok("ptat sign on sustained legs", summary["ptat_at_30ms_sign_by_seeded_class"]["extracted"]["sustained_release"], {"negative": 31 - 6 + len(recovered)})
    expect_ok("fleet jobs recorded", sorted(summary["fleet"]), sorted([f"control/{report_name(r)}" for r in RAILS] + [report_name(r) for r in RAILS]))
    expect_ok("schematic drift", abs(summary["schematic_leg_t_release_drift"]["max_relative"] - 0.0005) < 1e-12, True)

    refused("nodeset line missing", lambda d: d["tb_seeded"].pop(2))
    refused("nodeset value changed", lambda d: d["tb_seeded"].__setitem__(2, ".nodeset v(ptat)=1 v(ctat)=0"))
    refused("second testbench edit", lambda d: d["tb_seeded"].append(".options reltol=1e-4"))
    refused("probe testbench differs", lambda d: d["tb_probe"].pop(2))
    refused("fourth seed row", lambda d: d["requests"]["3p630"]["measurements"].append(seed_row("v_vdd_at_30ms", ".meas tran v_vdd_at_30ms FIND v(vdd) AT=0.03")))
    refused("seed row not optional", lambda d: d["requests"]["3p300"]["measurements"][-1].__setitem__("optional", False))
    refused("seed row text changed", lambda d: d["requests"]["2p970"]["measurements"][-2].__setitem__("spice", ".meas tran v_ptat_at_30ms FIND v(ptat) AT=0.029"))
    refused("threshold literal changed", lambda d: d["requests"]["3p630"]["measurements"][0].__setitem__("spice", ".meas tran t_release_v_ih WHEN v(resetn)=2.64 RISE=1"))
    refused("request netlist not redirected", lambda d: d["requests"]["3p630"].__setitem__("netlist", "tb-ramp.spice"))
    refused("probe card differs", lambda d: d["probe_rows"].__setitem__("v_ctat_at_30ms", ".meas tran v_ctat_at_30ms FIND v(ctat) AT=0.03 "))
    refused("control table drifts", lambda d: d.__setitem__("control_table", d["control_table"] + "\n"))
    refused("control failing set differs", lambda d: d["control"]["2p970"]["delta"].__setitem__(0, dict(d["control"]["2p970"]["delta"][0], extracted_value=None, extracted_status="error", status="error")))
    refused("backend failure", lambda d: d["seeded"]["3p300"].__setitem__("backend_failure", {"message": "x"}))
    refused("unfinished leg", lambda d: d["seeded"]["3p300"].__setitem__("unfinished", ["x"]))
    refused("request hash", lambda d: d["seeded"]["3p300"]["testbenches"][0].__setitem__("request_sha256", "sha256:other"))
    refused("fleet ran another testbench", lambda d: d["seeded"]["3p300"]["testbenches"][0].__setitem__("netlist_sha256", "sha256:other"))
    refused("missing row", lambda d: d["seeded"]["3p300"]["delta"].pop())
    refused("duplicate row", lambda d: d["seeded"]["3p300"]["delta"].append(copy.deepcopy(d["seeded"]["3p300"]["delta"][0])))
    refused("no fleet job", lambda d: d["seeded"]["3p300"]["testbenches"][0]["sides"]["extracted"].__setitem__("environment", {"remote": {"fleet": []}}))
    refused("fleet entry without an id", lambda d: d["seeded"]["3p300"]["testbenches"][0]["sides"]["schematic"]["environment"]["remote"]["fleet"][0].pop("job_id"))
    refused(
        "abort diagnostic",
        lambda d: d["seeded"]["3p300"]["testbenches"][0]["sides"]["extracted"]["corners"][0].__setitem__(
            "diagnostics", [{"severity": "error", "code": "timestep_too_small", "message": ""}]
        ),
    )
    refused("01v8 model", lambda d: d["seeded"]["3p300"]["model_mismatch"]["counts"]["extracted"].update({"sky130_fd_pr__nfet_01v8": 61}))
    refused("model counts differ between legs", lambda d: d["seeded"]["3p300"]["model_mismatch"]["counts"]["extracted"].update({"sky130_fd_pr__nfet_g5v0d10v5": 60}))
    refused("second extraction", lambda d: d["seeded"]["3p300"]["extraction"].__setitem__("netlist_sha256", "other"))
    refused("layout hash", lambda d: d["seeded"]["3p300"]["provenance"]["input"].__setitem__("content_hash", "sha256:old"))
    if failures:
        print(f"compare_seed.py selftest: {failures} failure(s)")
        return 1
    print("compare_seed.py selftest: ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare the fixed-seed block PEX ramp grid (issue #454) with its unseeded control.")
    parser.add_argument("--check", action="store_true", help="re-derive and byte-compare with the committed files; exit 1 on drift")
    parser.add_argument("--selftest", action="store_true", help="synthetic inputs; no repo files are read or written")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    try:
        docs, expect = load_docs(default_paths())
        derived = build(docs, expect, load_classifier())
    except (CheckError, OSError, ValueError, KeyError, TypeError, IndexError) as e:
        print(f"compare_seed.py: refused: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if not args.check:
        for name, text in derived.items():
            (HERE / name).write_text(text)
        print(f"wrote {', '.join(OUTPUTS)} beside {Path(__file__).name}")
        return 0
    drift = [name for name in OUTPUTS if not (HERE / name).exists() or (HERE / name).read_text() != derived[name]]
    if drift:
        for name in drift:
            print(f"{HERE / name}: committed file differs from the one derived from the committed reports", file=sys.stderr)
        return 1
    print(f"{', '.join(OUTPUTS)}: match {len(derived['seed-comparison.tsv'].splitlines()) - 1} legs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
