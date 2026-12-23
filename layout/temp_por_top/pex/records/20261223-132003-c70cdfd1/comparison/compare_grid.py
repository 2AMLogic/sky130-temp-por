#!/usr/bin/env python3
"""Compare the post-#467 block PEX grid (issue #454) with its two predecessors.

Pure standard library.  Reads the four committed ``klt pex`` reports of record
``20261223-132003-c70cdfd1`` (one ramp report per supply rail, each carrying
the four #748 companion rows beside the #521 per-rail release threshold, and
the 45-corner por-Iq report), the fixed-2.64 V baseline grid of record
``20261124-092216-9307a231`` with its group A / B labels, and the per-rail
ramp grid of record ``20261126-122246-6640c3df`` (#521).  It joins their rows
on (corner, measurement) and writes beside itself:

* ``grid-comparison.tsv`` -- the 135 grid rows (45 corners x 3 measurements)
  with the baseline group, both predecessors' statuses and values, the new
  statuses, values, the extracted leg's release-stability class and the
  status change against the #521 run.
* ``release-stability.tsv`` -- ``release_stability.py`` (#748) over the three
  new ramp reports, one line per corner and leg; the same bytes as running
  the classifier from the record directory on the three reports.
* ``summary.json`` -- the counts the record's README quotes.

Fail closed: the checks run before anything is written.  A report with a
backend failure or an unfinished leg, a leg without a fleet job id, a
request hash that differs from its committed request, a rail whose rows do
not cover exactly its corners and the six measurement cards, a grid key set
that differs from the baseline's, a rail key set that differs from the #521
run's, an error-severity abort diagnostic on any leg, four extractions that
are not one netlist, an extracted MOS model set that differs from the
schematic's, or a layout hash that differs from the committed stream exits 1
and writes nothing.

Usage:
  compare_grid.py            derive the three files beside this script
  compare_grid.py --check    re-derive and byte-compare with the committed
                             files; exit 1 on drift
  compare_grid.py --selftest synthetic reports; no repo files are read or written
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

HERE = Path(__file__).resolve().parent  # <record>/comparison
RECORD = HERE.parent  # <record>
PEX = RECORD.parents[1]  # layout/temp_por_top/pex
REPO = PEX.parents[2]  # repository root

BASELINE_RECORD = "20261124-092216-9307a231"
RAIL_RECORD = "20261126-122246-6640c3df"
RAILS = {"2p970": "2.970V", "3p300": "3.300V", "3p630": "3.630V"}
LITERALS = {  # rail -> (V_IH = 0.8 x rail, V_IL = 0.2 x rail) as the requests spell them
    "2p970": ("2.376", "0.594"),
    "3p300": ("2.64", "0.66"),
    "3p630": ("2.904", "0.726"),
}
RELEASE = "t_release_v_ih"
VDD_AT_RELEASE = "vdd_at_release"
FALLS = ("t_first_fall_v_il", "t_last_fall_v_il")
LAST_RISE = "t_last_rise_v_ih"
WINDOW_END = "v_resetn_at_30ms"
RAMP_MEASUREMENTS = (RELEASE, VDD_AT_RELEASE, *FALLS, LAST_RISE, WINDOW_END)
IQ_MEASUREMENT = "iq_por_settled"
GRID_MEASUREMENTS = (RELEASE, VDD_AT_RELEASE, IQ_MEASUREMENT)
SIDES = ("schematic", "extracted")
PROC_ORDER = {"tt": 0, "ss": 1, "ff": 2, "sf": 3, "fs": 4}
TEMP_ORDER = {"-40C": 0, "27C": 1, "125C": 2}
ABORT_CODES = frozenset({"singular_matrix", "timestep_too_small", "nonconvergence", "analysis_aborted"})
OUTPUTS = ("grid-comparison.tsv", "release-stability.tsv", "summary.json")

STATUS_COLUMNS = (
    "status",
    "schematic_status",
    "extracted_status",
    "schematic_value",
    "extracted_value",
)
GRID_COLUMNS = (
    "corner",
    "measurement",
    "rail",
    "baseline_group",
    *(f"baseline_{c}" for c in STATUS_COLUMNS),
    "baseline_extracted_codes",
    *(f"rail_{c}" for c in STATUS_COLUMNS),
    *(f"new_{c}" for c in STATUS_COLUMNS),
    "new_delta_pct",
    "new_extracted_class",
    "new_extracted_codes",
    "change_vs_rail",
)


class CheckError(Exception):
    """A fail-closed coverage check did not hold."""


def check(condition: object, message: str) -> None:
    if not condition:
        raise CheckError(message)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def measurement_of(spec_row: str) -> str:
    """``request-ramp.t_release_v_ih`` (older reports) or bare ``t_release_v_ih``."""
    return spec_row.split(".", 1)[1] if "." in spec_row else spec_row


def row_key(row: dict) -> tuple[str, str]:
    return (row["corner_id"], measurement_of(row["spec_row"]))


def split_corner(corner: str) -> tuple[str, str, str]:
    parts = corner.split("/")
    return (parts[0], parts[1], parts[2]) if len(parts) == 3 else ("", corner, "")


def rail_of(corner: str) -> str:
    volt = split_corner(corner)[1]
    for rail, name in RAILS.items():
        if name == volt:
            return rail
    return ""


def order_key(corner: str, measurement: str) -> tuple[int, int, int, int]:
    proc, volt, temp = split_corner(corner)
    volts = list(RAILS.values())
    return (
        volts.index(volt) if volt in volts else len(volts),
        PROC_ORDER.get(proc, len(PROC_ORDER)),
        TEMP_ORDER.get(temp, len(TEMP_ORDER)),
        GRID_MEASUREMENTS.index(measurement) if measurement in GRID_MEASUREMENTS else len(GRID_MEASUREMENTS),
    )


def status_change(before: str, after: str) -> str:
    if before == after:
        return "unchanged"
    if after == "pass":
        return "recovered"
    if before == "pass":
        return "regressed"
    return f"changed:{before}->{after}"


def index_rows(delta: list[dict], measurements: tuple[str, ...]) -> dict[tuple[str, str], dict]:
    """(corner, measurement) -> row for the named measurements; a duplicate key is refused."""
    out: dict[tuple[str, str], dict] = {}
    for row in delta:
        key = row_key(row)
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


def testbench_stem(testbench: dict) -> str:
    """The delta rows' ``testbench`` value: the request file's stem."""
    return str(testbench.get("testbench") or Path(str((testbench.get("request") or {}).get("path") or "")).stem)


def report_codes(report: dict) -> dict[tuple[str, str, str], str]:
    """(testbench stem, corner, side) -> ``+``-joined diagnostic codes, over every testbench."""
    out: dict[tuple[str, str, str], str] = {}
    for testbench in report.get("testbenches") or []:
        stem = testbench_stem(testbench)
        for (corner, side), codes in side_codes(testbench).items():
            out[(stem, corner, side)] = codes
    return out


def only_testbench(report: dict, name: str) -> dict:
    benches = report.get("testbenches") or []
    check(len(benches) == 1, f"{name}: expected one testbench, found {len(benches)}")
    return benches[0]


def fleet_jobs(testbench: dict, name: str) -> dict[str, list[dict]]:
    """Per side, the fleet jobs of that leg as (job_id, state, instance_type, elapsed_seconds)."""
    out: dict[str, list[dict]] = {}
    for side in SIDES:
        remote = testbench.get("sides", {}).get(side, {}).get("environment", {}).get("remote") or {}
        fleet = remote.get("fleet") or []
        check(fleet, f"{name}: {side} leg records no fleet job")
        jobs = []
        for job in fleet:
            check(job.get("job_id"), f"{name}: {side} leg has a fleet entry without a job id")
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
                }
            )
        out[side] = jobs
    return out


def check_new_report(report: dict, name: str, request: Path, measurements: tuple[str, ...], corners: list[str]) -> dict:
    """The fail-closed checks on one new report; returns its per-side fleet jobs."""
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
        testbench.get("request_sha256") == f"sha256:{sha256_file(request)}",
        f"{name}: request_sha256 differs from {request}",
    )
    rows = index_rows(report.get("delta") or [], measurements)
    check(len(rows) == len(corners) * len(measurements), f"{name}: {len(rows)} rows, expected {len(corners) * len(measurements)}")
    expected = {(corner, m) for corner in corners for m in measurements}
    check(set(rows) == expected, f"{name}: (corner, measurement) key set differs from its corners x cards")
    seen = sorted({c for c, _ in rows})
    check(seen == sorted(corners), f"{name}: corners differ from the request's")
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


def check_request_cards(request: dict, rail: str, name: str) -> None:
    cards = {m["name"]: m["spice"] for m in request["measurements"]}
    check(tuple(cards) == RAMP_MEASUREMENTS, f"{name}: cards {tuple(cards)} differ from {RAMP_MEASUREMENTS}")
    v_ih, v_il = LITERALS[rail]
    for card in (RELEASE, VDD_AT_RELEASE, LAST_RISE):
        check(f"v(resetn)={v_ih}" in cards[card], f"{name}: {card} does not use V_IH {v_ih}")
    for card in FALLS:
        check(f"v(resetn)={v_il}" in cards[card], f"{name}: {card} does not use V_IL {v_il}")
    check("AT=0.03" in cards[WINDOW_END], f"{name}: {WINDOW_END} is not the harness window end")
    volts = request["corners"]["supply_v"]["vset"]
    check([float(v) for v in volts] == [float(RAILS[rail][:-1])], f"{name}: corners are not the {RAILS[rail]} rail")


def load_classifier():
    spec = importlib.util.spec_from_file_location("release_stability", PEX / "release_stability.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


def groups_from_tsv(path: Path) -> dict[tuple[str, str, str], str]:
    """(testbench, measurement, corner) -> ``A`` / ``B`` for the baseline's 51 error rows."""
    groups: dict[tuple[str, str, str], str] = {}
    with path.open(newline="") as fh:
        for row in csv.DictReader(fh, delimiter="\t"):
            label = row["group"].split(" ", 1)[0]
            check(label in ("A", "B"), f"{path}: unexpected group label {row['group']!r}")
            key = (row["testbench"], row["measurement"], row["corner"])
            check(key not in groups, f"{path}: duplicate row {key}")
            groups[key] = label
    return groups


def leg_values(rows: dict[tuple[str, str], dict], corner: str, measurement: str) -> dict:
    row = rows.get((corner, measurement), {})
    return {c: row.get(c) for c in STATUS_COLUMNS}


def build(docs: dict, expect: dict, classifier) -> dict[str, str]:
    """Run the fail-closed checks, then derive the three outputs as text."""
    corners: list[str] = expect["corners"]
    by_rail: dict[str, list[str]] = {rail: [c for c in corners if rail_of(c) == rail] for rail in RAILS}
    for rail, members in by_rail.items():
        check(members, f"no corner on the {RAILS[rail]} rail")

    baseline = index_rows(docs["baseline"]["delta"], GRID_MEASUREMENTS)
    check(set(baseline) == {(c, m) for c in corners for m in GRID_MEASUREMENTS}, "baseline key set differs from corners x grid measurements")
    rail_rows = {rail: index_rows(docs["rail"][rail]["delta"], (RELEASE, VDD_AT_RELEASE)) for rail in RAILS}
    jobs: dict[str, dict] = {}
    extraction_hashes: set[str] = set()
    layout_hashes: set[str] = set()
    new_ramp_rows: dict[str, dict] = {}
    new_codes: dict[str, dict] = {}
    for rail in RAILS:
        report = docs["new_ramp"][rail]
        name = f"grid-{rail}/klt-pex.report.json"
        check_request_cards(docs["requests"][rail], rail, f"pextb-grid/request-ramp-{rail}.json")
        jobs[name] = check_new_report(report, name, expect["request_paths"][rail], RAMP_MEASUREMENTS, by_rail[rail])
        new_ramp_rows[rail] = index_rows(report["delta"], RAMP_MEASUREMENTS)
        new_codes[rail] = side_codes(only_testbench(report, name))
        check(
            {(c, m) for c in by_rail[rail] for m in (RELEASE, VDD_AT_RELEASE)} == set(rail_rows[rail]),
            f"grid-{rail}: (corner, measurement) key set differs from the #521 rail report",
        )
        extraction_hashes.add(report["extraction"]["netlist_sha256"])
        layout_hashes.add(report["provenance"]["input"]["content_hash"])
    iq_report = docs["new_iq"]
    jobs["grid-iq-por/klt-pex.report.json"] = check_new_report(
        iq_report, "grid-iq-por/klt-pex.report.json", expect["request_paths"]["iq"], (IQ_MEASUREMENT,), corners
    )
    new_iq_rows = index_rows(iq_report["delta"], (IQ_MEASUREMENT,))
    extraction_hashes.add(iq_report["extraction"]["netlist_sha256"])
    layout_hashes.add(iq_report["provenance"]["input"]["content_hash"])
    check(extraction_hashes == {expect["extraction_sha256"]}, f"extractions {sorted(extraction_hashes)} are not the committed netlist")
    check(layout_hashes == {f"sha256:{expect['layout_sha256']}"}, f"layout hashes {sorted(layout_hashes)} differ from the committed stream")

    # -- grid-comparison.tsv ---------------------------------------------------
    groups = docs["groups"]
    classes = {(r["corner_id"], r["leg"]): r["class"] for r in classifier_rows(docs, classifier)}
    baseline_codes = report_codes(docs["baseline"])
    grid: list[dict] = []
    for corner in sorted(corners, key=lambda c: (order_key(c, RELEASE), c)):
        for measurement in GRID_MEASUREMENTS:
            base = baseline[(corner, measurement)]
            stem = base["spec_row"].split(".", 1)[0] if "." in base["spec_row"] else ""
            group = groups.get(("ramp" if measurement != IQ_MEASUREMENT else "iq-por", measurement, corner), "")
            is_ramp = measurement != IQ_MEASUREMENT
            rail = rail_of(corner)
            before = rail_rows[rail].get((corner, measurement), {}) if is_ramp else {}
            new = new_ramp_rows[rail][(corner, measurement)] if is_ramp else new_iq_rows[(corner, measurement)]
            row = {"corner": corner, "measurement": measurement, "rail": rail, "baseline_group": group or "pass"}
            row.update({f"baseline_{c}": base.get(c) for c in STATUS_COLUMNS})
            row["baseline_extracted_codes"] = baseline_codes.get((stem, corner, "extracted"), "")
            row.update({f"rail_{c}": before.get(c) for c in STATUS_COLUMNS})
            row.update({f"new_{c}": new.get(c) for c in STATUS_COLUMNS})
            row["new_delta_pct"] = new.get("delta_pct")
            row["new_extracted_class"] = classes.get((corner, "extracted"), "") if is_ramp else ""
            row["new_extracted_codes"] = new_codes[rail][(corner, "extracted")] if is_ramp else ""
            row["change_vs_rail"] = status_change(before.get("status", ""), new["status"]) if is_ramp else "not_run_in_521"
            grid.append(row)

    # -- summary.json -----------------------------------------------------------
    ramp_keys = [(c, m) for c in corners for m in (RELEASE, VDD_AT_RELEASE)]
    ss = [c for c in corners if split_corner(c)[0] == "ss"]
    new_status = {k: (new_ramp_rows[rail_of(k[0])][k]["status"] if k in new_ramp_rows[rail_of(k[0])] else None) for k in ramp_keys}

    def count(values) -> dict[str, int]:
        return dict(sorted(Counter(values).items()))

    class_by_corner = {c: classes[(c, "extracted")] for c in corners}
    base_status = {k: baseline[k]["status"] for k in ramp_keys}
    rail_status = {k: rail_rows[rail_of(k[0])][k]["status"] for k in ramp_keys}
    sch_drift = []
    for key in ramp_keys:
        rail = rail_of(key[0])
        before = rail_rows[rail][key]["schematic_value"]
        after = new_ramp_rows[rail][key]["schematic_value"]
        sch_drift.append(abs(after - before) / abs(before))
    iq_pct = [new_iq_rows[(c, IQ_MEASUREMENT)]["delta_pct"] for c in corners]
    def report_counts(doc: dict) -> dict:
        return {"status": doc["status"], "passed": doc["passed"], "failed": doc["failed"], "errored": doc["errored"]}

    summary = {
        "record": RECORD.name,
        "corners": len(corners),
        "reports": {f"grid-{rail}/klt-pex.report.json": report_counts(docs["new_ramp"][rail]) for rail in RAILS}
        | {"grid-iq-por/klt-pex.report.json": report_counts(iq_report)},
        "fleet": jobs,
        "extraction": {
            "netlist_sha256": expect["extraction_sha256"],
            "device_count": iq_report["extraction"]["device_count"],
            "net_count": iq_report["extraction"]["net_count"],
            "layout_content_hash": f"sha256:{expect['layout_sha256']}",
            "model_mismatch_kind": iq_report["model_mismatch"].get("kind") if iq_report.get("model_mismatch") else None,
            "mos_models": {m: n for m, n in sorted((iq_report["model_mismatch"].get("counts") or {}).get("extracted", {}).items()) if "fet" in m},
            "body_bias_status": iq_report["body_bias"]["status"],
        },
        "ramp_rows": {
            "total": len(ramp_keys),
            "baseline": count(base_status.values()),
            "rail_521": count(rail_status.values()),
            "new": count(new_status.values()),
            "change_vs_rail": count(status_change(rail_status[k], new_status[k]) for k in ramp_keys),
        },
        "companion_rows": {
            name: count(new_ramp_rows[rail_of(c)][(c, name)]["status"] for c in corners)
            for name in (*FALLS, LAST_RISE, WINDOW_END)
        },
        "iq_rows": {
            "total": len(corners),
            "baseline": count(baseline[(c, IQ_MEASUREMENT)]["status"] for c in corners),
            "new": count(new_iq_rows[(c, IQ_MEASUREMENT)]["status"] for c in corners),
            "delta_pct_min": min(iq_pct),
            "delta_pct_max": max(iq_pct),
            "delta_pct_mean": sum(iq_pct) / len(iq_pct),
        },
        "extracted_leg_class": count(class_by_corner.values()),
        "schematic_leg_class": count(classes[(c, "schematic")] for c in corners),
        "corners_by_class": {klass: sorted(c for c in corners if class_by_corner[c] == klass) for klass in sorted(set(class_by_corner.values()))},
        "group_a": {
            "total": sum(1 for k in ramp_keys if groups.get(("ramp", k[1], k[0])) == "A"),
            "new_status": count(new_status[k] for k in ramp_keys if groups.get(("ramp", k[1], k[0])) == "A"),
        },
        "group_b": {
            "total": sum(1 for k in ramp_keys if groups.get(("ramp", k[1], k[0])) == "B"),
            "new_status": count(new_status[k] for k in ramp_keys if groups.get(("ramp", k[1], k[0])) == "B"),
            "iq_new_status": count(new_iq_rows[(c, IQ_MEASUREMENT)]["status"] for c in ss),
        },
        "ss_corners": {
            "ramp_new_status": count(new_status[(c, m)] for c in ss for m in (RELEASE, VDD_AT_RELEASE)),
            "iq_new_status": count(new_iq_rows[(c, IQ_MEASUREMENT)]["status"] for c in ss),
            "extracted_leg_class": count(class_by_corner[c] for c in ss),
        },
        "schematic_leg_max_rel_drift_vs_rail": max(sch_drift),
        "ramp_diagnostics_by_side": {
            side: count(
                code
                for rail in RAILS
                for (_corner, leg), codes in new_codes[rail].items()
                if leg == side
                for code in codes.split("+")
                if code
            )
            for side in SIDES
        },
    }
    stability = classifier.render_tsv(
        [r for rail in RAILS for r in classifier.pex_legs(docs["new_ramp"][rail], f"grid-{rail}/klt-pex.report.json")]
    )
    return {
        "grid-comparison.tsv": render_tsv(GRID_COLUMNS, grid),
        "release-stability.tsv": stability,
        "summary.json": json.dumps(summary, indent=2, sort_keys=True) + "\n",
    }


def classifier_rows(docs: dict, classifier) -> list[dict]:
    return [r for rail in RAILS for r in classifier.pex_legs(docs["new_ramp"][rail], f"grid-{rail}/klt-pex.report.json")]


def load_docs(paths: dict) -> tuple[dict, dict]:
    docs = {
        "baseline": json.loads(paths["baseline"].read_text()),
        "rail": {rail: json.loads(path.read_text()) for rail, path in paths["rail"].items()},
        "new_ramp": {rail: json.loads(path.read_text()) for rail, path in paths["new_ramp"].items()},
        "new_iq": json.loads(paths["new_iq"].read_text()),
        "requests": {rail: json.loads(path.read_text()) for rail, path in paths["requests"].items() if rail != "iq"},
        "groups": groups_from_tsv(paths["baseline_groups"]),
    }
    expect = {
        "corners": sorted({c for c, _ in index_rows(docs["baseline"]["delta"], GRID_MEASUREMENTS)}, key=lambda c: (order_key(c, RELEASE), c)),
        "request_paths": {rail: paths["requests"][rail] for rail in RAILS} | {"iq": paths["requests"]["iq"]},
        "extraction_sha256": sha256_file(paths["extraction"]),
        "layout_sha256": sha256_file(paths["layout"]),
    }
    return docs, expect


def default_paths() -> dict:
    records = PEX / "records"
    return {
        "baseline": records / BASELINE_RECORD / "grid" / "klt-pex.report.json",
        "baseline_groups": records / BASELINE_RECORD / "diagnosis-454" / "error-rows.tsv",
        "rail": {rail: records / RAIL_RECORD / f"grid-{rail}" / "klt-pex.report.json" for rail in RAILS},
        "new_ramp": {rail: RECORD / f"grid-{rail}" / "klt-pex.report.json" for rail in RAILS},
        "new_iq": RECORD / "grid-iq-por" / "klt-pex.report.json",
        "requests": {**{rail: RECORD / "pextb-grid" / f"request-ramp-{rail}.json" for rail in RAILS}, "iq": RECORD / "pextb-grid" / "request-iq-por.json"},
        "extraction": RECORD / "grid" / "temp_por_top.pex.spice",
        "layout": REPO / "layout" / "temp_por_top" / "temp_por_top.gds",
    }


# ---------------------------------------------------------------------------- selftest


def _corner(rail: str, proc: str = "tt", temp: str = "27C") -> str:
    return f"{proc}/{RAILS[rail]}/{temp}"


def _leg(corner: str, values: dict, codes: tuple = ()) -> dict:
    return {
        "corner_id": corner,
        "status": "pass",
        "produced_value": True,
        "diagnostics": [{"severity": "info", "code": c, "message": ""} for c in codes],
    }


def _pex_report(name: str, corners: list[str], cards: dict[str, tuple[str, str]], release: float, end: float, fall=None, mos="g5v0d10v5") -> dict:
    """A minimal klt pex report: both legs release (unless `release` is None) and end at `end`."""
    delta = []
    legs = {"schematic": [], "extracted": []}
    for corner in corners:
        values = {}
        for card, (unit, _spice) in cards.items():
            sch = ext = None
            if card == RELEASE or card == VDD_AT_RELEASE:
                sch = ext = release
            elif card == IQ_MEASUREMENT:
                sch, ext = -7.9e-05, -7.0e-05
            elif card == WINDOW_END:
                sch = ext = 3.0
            elif card == LAST_RISE:
                sch = ext = release
            elif card in FALLS:
                sch, ext = None, fall
            if card == VDD_AT_RELEASE and release is not None:
                sch = ext = 3.3
            values[card] = (sch, ext)
            both = sch is not None and ext is not None
            delta.append(
                {
                    "spec_row": card,
                    "testbench": name,
                    "measurement": card,
                    "corner_id": corner,
                    "schematic_value": sch,
                    "extracted_value": ext,
                    "delta_pct": (0.0 if both and sch else None),
                    "status": "pass" if (both or (sch is None and ext is None)) else "error",
                    "schematic_status": "pass" if sch is not None else "absent",
                    "extracted_status": "pass" if ext is not None else ("absent" if sch is None else "error"),
                }
            )
        for side in SIDES:
            legs[side].append(_leg(corner, ()))
    models = {f"sky130_fd_pr__nfet_{mos}": 61, f"sky130_fd_pr__pfet_{mos}": 53}
    return {
        "status": "pass",
        "passed": len(delta),
        "failed": 0,
        "errored": 0,
        "backend_failure": None,
        "unfinished": [],
        "model_mismatch": {"kind": "count_only", "counts": {"reference": dict(models), "extracted": dict(models)}},
        "extraction": {"device_count": 154, "net_count": 71, "netlist_sha256": "ext"},
        "body_bias": {"status": "biased"},
        "provenance": {"input": {"content_hash": "sha256:layout"}},
        "testbenches": [
            {
                "request": {"path": f"{name}.json", "scope": "repo"},
                "request_sha256": f"sha256:{hashlib.sha256(b'req').hexdigest()}",
                "measurement_names": list(cards),
                "sides": {
                    side: {
                        "corners": legs[side],
                        "environment": {"remote": {"fleet": [{"job_id": f"klt-sim-{side[0]}", "state": "done", "exit_code": "0"}]}},
                    }
                    for side in SIDES
                },
            }
        ],
        "delta": delta,
    }


def _baseline(corners: list[str]) -> dict:
    delta = []
    for corner in corners:
        for tb, card in (("request-ramp", RELEASE), ("request-ramp", VDD_AT_RELEASE), ("request-iq-por", IQ_MEASUREMENT)):
            delta.append(
                {
                    "spec_row": f"{tb}.{card}",
                    "corner_id": corner,
                    "status": "error",
                    "schematic_status": "pass",
                    "extracted_status": "error",
                    "schematic_value": 0.0027,
                    "extracted_value": None,
                    "delta_pct": None,
                }
            )
    return {"delta": delta}


def selftest() -> int:
    classifier = load_classifier()
    corners = [_corner(rail) for rail in RAILS] + [_corner("3p300", "ss", "-40C")]
    ramp_cards = {m: ("s", "") for m in RAMP_MEASUREMENTS}
    requests = {}
    for rail in RAILS:
        v_ih, v_il = LITERALS[rail]
        requests[rail] = {
            "measurements": [
                {"name": RELEASE, "spice": f".meas tran x WHEN v(resetn)={v_ih} RISE=1"},
                {"name": VDD_AT_RELEASE, "spice": f".meas tran x FIND v(vdd) WHEN v(resetn)={v_ih} RISE=1"},
                {"name": FALLS[0], "spice": f".meas tran x WHEN v(resetn)={v_il} FALL=1"},
                {"name": FALLS[1], "spice": f".meas tran x WHEN v(resetn)={v_il} FALL=LAST"},
                {"name": LAST_RISE, "spice": f".meas tran x WHEN v(resetn)={v_ih} RISE=LAST"},
                {"name": WINDOW_END, "spice": ".meas tran x FIND v(resetn) AT=0.03"},
            ],
            "corners": {"supply_v": {"vset": [float(RAILS[rail][:-1])]}},
        }
    docs = {
        "baseline": _baseline(corners),
        "rail": {
            rail: _pex_report(
                f"request-ramp-{rail}",
                [c for c in corners if rail_of(c) == rail],
                {RELEASE: ("s", ""), VDD_AT_RELEASE: ("V", "")},
                0.0027,
                3.0,
                mos="01v8",
            )
            for rail in RAILS
        },
        "new_ramp": {rail: _pex_report(f"request-ramp-{rail}", [c for c in corners if rail_of(c) == rail], ramp_cards, 0.0028, 3.1) for rail in RAILS},
        "new_iq": _pex_report("request-iq-por", corners, {IQ_MEASUREMENT: ("A", "")}, 0.0028, 3.1),
        "requests": requests,
        "groups": {("ramp", RELEASE, _corner("3p300", "ss", "-40C")): "B", ("ramp", VDD_AT_RELEASE, _corner("3p300", "ss", "-40C")): "B"},
    }
    for rail in RAILS:
        docs["new_ramp"][rail]["testbenches"][0]["measurement_names"] = list(RAMP_MEASUREMENTS)
    docs["new_iq"]["testbenches"][0]["measurement_names"] = [IQ_MEASUREMENT]
    for row in docs["rail"]["3p300"]["delta"]:  # the #521 run errored the ss corner's two ramp rows
        if row["corner_id"] == _corner("3p300", "ss", "-40C"):
            row["status"], row["extracted_status"], row["extracted_value"] = "error", "error", None
    expect = {
        "corners": corners,
        "request_paths": None,
        "extraction_sha256": "ext",
        "layout_sha256": "layout",
    }

    class FakePath:
        def __init__(self, digest: str) -> None:
            self.digest = digest

        def read_bytes(self) -> bytes:
            return self.digest.encode()

        def __str__(self) -> str:
            return "<selftest>"

    expect["request_paths"] = {rail: FakePath("req") for rail in RAILS} | {"iq": FakePath("req")}

    def run(d: dict) -> dict[str, str]:
        return build(d, expect, classifier)

    out = run(docs)
    grid_lines = out["grid-comparison.tsv"].splitlines()
    assert len(grid_lines) == 1 + len(corners) * len(GRID_MEASUREMENTS), "grid table row count"
    assert len(out["release-stability.tsv"].splitlines()) == 1 + len(corners) * 2, "stability table row count"
    summary = json.loads(out["summary.json"])
    assert summary["ramp_rows"]["new"] == {"pass": len(corners) * 2}, summary["ramp_rows"]
    assert summary["ramp_rows"]["change_vs_rail"] == {"recovered": 2, "unchanged": len(corners) * 2 - 2}, summary["ramp_rows"]
    assert summary["extracted_leg_class"] == {"sustained_release": len(corners)}, summary["extracted_leg_class"]
    assert summary["group_b"]["new_status"] == {"pass": 2}, summary["group_b"]

    # a re-asserted extracted leg is named, and the fall rows read as error
    reasserted = copy.deepcopy(docs)
    rail_3p300 = reasserted["new_ramp"]["3p300"]
    for row in rail_3p300["delta"]:
        if row["corner_id"] == _corner("3p300") and row["measurement"] in FALLS:
            row["extracted_value"], row["extracted_status"], row["status"] = 0.004, "pass", "error"
    out = run(reasserted)
    summary = json.loads(out["summary.json"])
    assert summary["extracted_leg_class"] == {"reasserted": 1, "sustained_release": len(corners) - 1}, summary["extracted_leg_class"]
    assert summary["companion_rows"]["t_first_fall_v_il"] == {"error": 1, "pass": len(corners) - 1}, summary["companion_rows"]

    # no release on the extracted leg of one corner: both required rows error
    norel = copy.deepcopy(docs)
    for row in norel["new_ramp"]["3p300"]["delta"]:
        if row["corner_id"] == _corner("3p300") and row["measurement"] in (RELEASE, VDD_AT_RELEASE, LAST_RISE):
            row["extracted_value"], row["extracted_status"], row["status"] = None, "error", "error"
        if row["corner_id"] == _corner("3p300") and row["measurement"] == WINDOW_END:
            row["extracted_value"] = 0.0
    summary = json.loads(run(norel)["summary.json"])
    assert summary["ramp_rows"]["new"] == {"error": 2, "pass": len(corners) * 2 - 2}, summary["ramp_rows"]
    assert summary["extracted_leg_class"] == {"no_release": 1, "sustained_release": len(corners) - 1}, summary["extracted_leg_class"]

    def refused(mutate, label: str) -> None:
        bad = copy.deepcopy(docs)
        mutate(bad)
        try:
            run(bad)
        except CheckError:
            return
        raise AssertionError(f"{label}: not refused")

    refused(lambda d: d["new_ramp"]["3p300"].__setitem__("backend_failure", {"message": "x"}), "backend failure")
    refused(lambda d: d["new_ramp"]["3p300"]["delta"].pop(), "missing row")
    refused(lambda d: d["new_ramp"]["3p300"]["delta"].append(copy.deepcopy(d["new_ramp"]["3p300"]["delta"][0])), "duplicate row")
    refused(lambda d: d["new_ramp"]["3p300"]["testbenches"][0].__setitem__("request_sha256", "sha256:other"), "request hash")
    refused(
        lambda d: d["new_ramp"]["3p300"]["model_mismatch"]["counts"]["extracted"].update({"sky130_fd_pr__nfet_01v8": 61}),
        "01v8 model",
    )
    refused(lambda d: d["new_ramp"]["3p300"]["testbenches"][0]["sides"]["extracted"].__setitem__("environment", {"remote": {"fleet": []}}), "no fleet job")
    refused(
        lambda d: d["new_ramp"]["3p300"]["testbenches"][0]["sides"]["extracted"]["corners"][0].__setitem__(
            "diagnostics", [{"severity": "error", "code": "timestep_too_small", "message": ""}]
        ),
        "abort diagnostic",
    )
    refused(lambda d: d["new_ramp"]["3p300"]["extraction"].__setitem__("netlist_sha256", "other"), "second extraction")
    refused(lambda d: d["new_ramp"]["3p300"]["provenance"]["input"].__setitem__("content_hash", "sha256:old"), "layout hash")
    refused(lambda d: d["requests"]["3p630"]["measurements"][0].__setitem__("spice", ".meas tran x WHEN v(resetn)=2.64 RISE=1"), "threshold literal")
    print("compare_grid.py selftest: ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare the post-#467 block PEX grid (issue #454) with the baseline and the #521 per-rail run.")
    parser.add_argument("--check", action="store_true", help="re-derive and byte-compare with the committed files; exit 1 on drift")
    parser.add_argument("--selftest", action="store_true", help="synthetic reports; no repo files are read or written")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    try:
        docs, expect = load_docs(default_paths())
        derived = build(docs, expect, load_classifier())
    except (CheckError, OSError, ValueError, KeyError, TypeError) as e:
        print(f"compare_grid.py: refused: {type(e).__name__}: {e}", file=sys.stderr)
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
    print(f"{', '.join(OUTPUTS)}: match {len(derived['grid-comparison.tsv'].splitlines()) - 1} grid rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
