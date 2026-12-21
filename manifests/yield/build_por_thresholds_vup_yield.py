#!/usr/bin/env python3
"""Build the `klt yield` sample-set document of the issue #749 POR-threshold yield campaign.

The successor of `build_por_thresholds_vup_samples.py`.  That builder turned the N = 20
mismatch record into the report T1 item 6 grades `undersized_sample`; this one turns the
larger seeded campaign planned in `sim/por-comparator-thresholds/plans/` into the report's
successor.  No simulation is run here: the document is derived from the committed,
append-only record, so the chain record -> sample set -> report is reproducible from the tree.

What it writes, per corner, in record order:

  * one measurement `vup_<process>_<temperature>C`, unit V, whose `samples` are that
    corner's VALID draws' `vup`, carried exactly as the record stores them;
  * `failed_unmeasurable` = the corner's excluded draws (no clean single rising edge), so
    `klt yield` counts each as a failure -- never dropped, never parked in `errored`;
  * `negative_control` = the SAME corner's known-bad control population (the record's
    `control.corners`), as its own sample list and its own failure count, never pooled into
    the nominal samples; a corner whose control request returned nothing declares no control
    and is named in `provenance.control.corners_without_draws`;
  * `limits` = the one-sided provisional 2.97 V reference of DR-004 section 2b and no
    `target_yield` (the row is unratified);
  * a `provenance` block carrying both populations' seeds, the planned-against-returned draw
    accounting of every corner, the worker PDK stamps, the plan and the predecessor.

A missing draw (planned, absent from the fleet's report) enters no count: it is disclosed
through `provenance.draw_accounting`, which the record computed from its own planned N.  A
corner whose request returned no draw at all gets no measurement and is named in
`provenance.corners_without_draws`; a corner that returned draws but fewer than two valid
ones is refused, because a document must never carry a sample set nobody can interval.

Usage:
  build_por_thresholds_vup_yield.py          write OUT from the record
  build_por_thresholds_vup_yield.py --check  rebuild in memory and exit 1 if OUT differs
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]

RECORD = "sim/por-comparator-thresholds/records/20261221-225231-999676dc-real-bias-core-mismatch-mc.json"
PLAN = "sim/por-comparator-thresholds/plans/20261221-issue-749-yield-campaign.md"
PREDECESSOR_RECORD = ("sim/por-comparator-thresholds/records/"
                      "20261123-210355-a21a8ca0-real-bias-core-mismatch-mc.json")
PREDECESSOR_REPORT = "manifests/yield/por-thresholds-vup-a21a8ca0/report.json"
OUT_DIR = HERE / "por-thresholds-vup-999676dc"
OUT = OUT_DIR / "samples.json"

SPEC_ROW = "por-thresholds"
QUANTITY = "vup"
LIMIT_V = 2.97
LIMIT_SOURCE = (
    "spec/decision-records/DR-004-por-threshold-hysteresis-ramp-recommendation.md"
    " section 2b (proposed, not ratified): one-sided reference VPOR-up below the"
    " DR-001 2.97 V low rail"
)

_MC_SUFFIX = re.compile(r"/mc\d+$")


def measurement_name(process: str, temperature_c) -> str:
    t = int(temperature_c)
    return f"{QUANTITY}_{process}_{'n' if t < 0 else ''}{abs(t)}C"


def corner_label(c: dict) -> str:
    return f"{c['process']}/{int(c['temperature_c'])}C"


def origin_corner(corner_id: str) -> str:
    """The operating corner a draw came from: its id minus the `/mc<n>` index.

    `klt yield` reads each `source_corners` entry as a distinct population and warns of
    pooled worst-case yield; N draws of one corner are one population."""
    return _MC_SUFFIX.sub("", corner_id)


def is_failed_release(sample: dict) -> bool:
    """The record driver's rule: no transition on the rising sweep and POR_RAW stayed low."""
    up = (sample.get("extract") or {}).get("up") or {}
    return up.get("result") == "no_transition" and up.get("state_throughout") == "low"


def population(corner: dict, where: str) -> dict:
    """One corner's draws as `klt yield` sees them: valid values, and the failures split by kind.

    A valid draw must carry a numeric `vup`; one that does not is refused, because a
    sample set must never carry a `null` or invented value.  An excluded draw is a
    failure (`failed_unmeasurable`); it is also counted here as `failed_release` (reset
    never released: see `is_failed_release`) or `excluded_other` (any other exclusion), the same
    split the record's draw accounting states, so the two can be checked against each
    other."""
    values: list[float] = []
    failed = failed_release = excluded_other = 0
    ids: list[str] = []
    for s in corner["samples"]:
        if s.get("valid") is True:
            vup = s.get("vup")
            if not isinstance(vup, (int, float)) or isinstance(vup, bool):
                raise ValueError(
                    f"{where}: sample {s.get('sample')} is valid but carries no "
                    f"numeric vup ({vup!r}); refusing to build a sample set from it")
            values.append(float(vup))
        else:
            failed += 1
            if is_failed_release(s):
                failed_release += 1
            else:
                excluded_other += 1
        origin = origin_corner(str(s.get("corner_id")))
        if origin not in ids:
            ids.append(origin)
    return {"samples": values, "failed": failed, "failed_release": failed_release,
            "excluded_other": excluded_other, "source_corners": ids}


def _seeds(requests: list[dict]) -> dict:
    return {f"{r['process']}/{int(r['temperature_c'])}C": r["seed"] for r in requests}


def _accounting(rows: list[dict]) -> dict:
    return {f"{a['process']}/{int(a['temperature_c'])}C": {
        k: a[k] for k in ("requested", "returned", "measured", "failed_release", "excluded_other", "missing")}
        for a in rows}


def build(record: dict) -> dict:
    mc = record["monte_carlo"]
    control = record.get("control")
    acc = record["draw_accounting"]
    control_by = ({(c["process"], c["temperature_c"]): c for c in control["corners"]} if control else {})
    acc_by = {(a["process"], a["temperature_c"]): a for a in acc["nominal"]}
    measurements, without_control, without_draws = [], [], []
    for c in record["corners"]:
        label = corner_label(c)
        where = f"corner {label}"
        pop = population(c, where)
        a = acc_by[(c["process"], c["temperature_c"])]
        if len(pop["samples"]) < 2:
            if a["returned"] == 0:
                # the corner's request never returned a draw: nothing to grade, so no measurement.  Disclosed
                # by name; its planned draws stay `missing` in the accounting and enter no count.
                without_draws.append(label)
                continue
            raise ValueError(
                f"{where}: fewer than two valid draws of {a['returned']} returned, so no "
                f"confidence interval exists; refusing to emit a measurement for it")
        if (a["measured"], a["failed_release"], a["excluded_other"]) != (
                len(pop["samples"]), pop["failed_release"], pop["excluded_other"]):
            raise ValueError(f"{where}: the record's draw accounting disagrees with its own samples")
        m = {
            "name": measurement_name(c["process"], c["temperature_c"]),
            "unit": "V",
            "samples": pop["samples"],
            "errored": 0,
            "failed_unmeasurable": pop["failed"],
            "limits": {"max": LIMIT_V},
            "source_corners": pop["source_corners"],
            "spec_row": SPEC_ROW,
        }
        if control:
            cc = control_by[(c["process"], c["temperature_c"])]
            if cc["samples"]:
                cp = population(cc, f"{where}, control")
                m["negative_control"] = {
                    "samples": cp["samples"],
                    "errored": 0,
                    "failed_unmeasurable": cp["failed"],
                    "censored": 0,
                    "description": (
                        f"known-bad comparator (issue #749): the same real-bias-core testbench, stimulus, "
                        f"corner and extraction path with monte_carlo.mismatch_scale "
                        f"{control['mismatch_scale']:g} x nominal local-mismatch sigma, base seed "
                        f"{control['seed']} (expected: lower yield against the same limit)"),
                }
            else:
                without_control.append(label)
        measurements.append(m)
    labels = [corner_label(c) for c in record["corners"]]
    rates = record["matrix"]["rates_v_per_s"]
    pdk = record["pdk"]
    prov = {
        "seed": mc["seed"],
        "rng": record["tools"]["fleet_ngspice"],
        "draws_per_population": mc["n_per_corner"],
        "common_random_numbers": False,
        "corner_matrix": labels,
        "request_seeds": _seeds(record["requests"]),
        "vary": mc["vary"],
        "rate_v_per_s": rates[0] if len(rates) == 1 else rates,
        "variant": record["variant"]["name"],
        "record": RECORD,
        "plan": PLAN,
        "quantity": "VPOR-up: VDD at which POR_RAW rises on the constant-rate"
                    " VDD up-sweep (V)",
        "limit_source": LIMIT_SOURCE,
        "predecessor": {"record": PREDECESSOR_RECORD, "report": PREDECESSOR_REPORT,
                        "planning_estimates": "its sample_size.required_n per corner, used as the planning estimate"},
        "design": {"run_git": record.get("run_git"), "record_git": record.get("git")},
        "pdk": {"pinned_commit": pdk.get("pinned_commit"), "fleet_pdk": pdk.get("fleet_pdk"),
                "fleet_pdk_jobs": pdk.get("fleet_pdk_jobs"), "fleet_pdk_reporting": pdk.get("fleet_pdk_reporting"),
                "fleet_matches_pin": pdk.get("fleet_matches_pin")},
        "draw_accounting": {"nominal": _accounting(acc["nominal"])},
        "corners_without_draws": without_draws,
    }
    if control:
        prov["draw_accounting"]["control"] = _accounting(acc.get("control", []))
        prov["control"] = {
            "mismatch_scale": control["mismatch_scale"],
            "seed": control["seed"],
            "n_per_population": control["n_per_corner"],
            "request_seeds": _seeds(control["requests"]),
            "vary": control["vary"],
            "independent_seed": control.get("independent_seed"),
            "expected_direction": control["expected_direction"],
            "corners_without_draws": without_control,
            "runner_pdk": sorted({(p or {}).get("stamp_text") or "unknown" for p in control.get("runner_pdks", [])}),
        }
    return {"provenance": prov, "measurements": measurements}


def render(doc: dict) -> str:
    return json.dumps(doc, indent=2) + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true",
                    help="rebuild in memory and exit 1 if OUT differs")
    args = ap.parse_args(argv)
    try:
        text = render(build(json.loads((REPO / RECORD).read_text())))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"build_por_thresholds_vup_yield: refused: {exc}", file=sys.stderr)
        return 1
    if args.check:
        try:
            committed = OUT.read_text()
        except OSError as exc:
            print(f"build_por_thresholds_vup_yield: cannot read {OUT}: {exc}", file=sys.stderr)
            return 1
        if committed != text:
            print(f"build_por_thresholds_vup_yield: {OUT.relative_to(REPO)} does not match the "
                  f"record {RECORD}; re-run this script without --check", file=sys.stderr)
            return 1
        print(f"build_por_thresholds_vup_yield: {OUT.relative_to(REPO)} rebuilds byte-for-byte from {RECORD}")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text)
    print(f"wrote {OUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
