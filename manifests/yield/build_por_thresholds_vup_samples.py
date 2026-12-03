#!/usr/bin/env python3
"""Build the `klt yield` sample-set document for T1 item 6's `por-thresholds` row.

Issue #458 cites one `klt yield` report per statistical spec row.  The report
behind the `por-thresholds` row is not a new simulation: it is derived from the
committed real-bias-core mismatch-Monte-Carlo record, whose 15 requests (one
per process x temperature corner, N = 20 local-mismatch draws each at the
primary 100 V/s rate) carry every draw's rising POR threshold as `vup`.

This script turns that record into the sample-set document `klt yield` reads,
so the document is reproducible from append-only evidence instead of being
hand-assembled:

  * one measurement per corner, in record order, named
    `vup_<process>_<temperature>C`, unit V;
  * `samples` are that corner's VALID draws' `vup` values, in record order,
    carried exactly as the record stores them;
  * a draw the record excluded (no clean single rising transition) is counted
    as `failed_unmeasurable`, so `klt yield` counts it as a failure.  It is
    never dropped and never parked in `errored`, which would leave the yield
    denominator and overstate the yield;
  * `limits` is the one-sided `max` reference DR-004 section 2b names against
    the DR-001 low rail.  DR-004 is `proposed`, so the row stays unratified and
    the limit is named as provisional in `provenance.limit_source`.  No
    `target_yield` is ever written: none is ratified, and `klt yield` reports a
    measurement without one rather than failing it;
  * `provenance` carries the campaign's own seed, the per-request seeds (the
    record's base seed is never any request's actual seed), the corner matrix
    and the record path.  `klt yield` echoes the block verbatim.

A corner with no valid draw, no recorded request, or a valid draw carrying no
number is refused: the document must never carry an empty or `null` sample
set.  Stdlib only; it runs no simulation and needs no klt.  The `klt yield`
step itself is run with the pinned build and recorded beside the report (see
the README in OUT_DIR).

Usage:
  build_por_thresholds_vup_samples.py          write OUT from the record
  build_por_thresholds_vup_samples.py --check  rebuild in memory and exit 1
                                              if OUT differs
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]

RECORD = "sim/por-comparator-thresholds/records/20261123-210355-a21a8ca0-real-bias-core-mismatch-mc.json"
OUT_DIR = HERE / "por-thresholds-vup-a21a8ca0"
OUT = OUT_DIR / "samples.json"

SPEC_ROW = "por-thresholds"
QUANTITY = "vup"
LIMIT_V = 2.97
LIMIT_SOURCE = (
    "spec/decision-records/DR-004-por-threshold-hysteresis-ramp-recommendation.md"
    " section 2b (proposed, not ratified): one-sided reference VPOR-up below the"
    " DR-001 2.97 V low rail"
)


def measurement_name(process: str, temperature_c) -> str:
    t = int(temperature_c)
    return f"{QUANTITY}_{process}_{'n' if t < 0 else ''}{abs(t)}C"


def corner_label(request: dict) -> str:
    return f"{request['process']}/{int(request['temperature_c'])}C"


_MC_SUFFIX = re.compile(r"/mc\d+$")


def origin_corner(corner_id: str) -> str:
    """The operating corner a draw came from: its id minus the `/mc<n>` index.

    `klt yield` reads each `source_corners` entry as a distinct population and
    warns of pooled worst-case yield; N draws of one corner are one population.
    """
    return _MC_SUFFIX.sub("", corner_id)


def _samples(corner: dict, where: str) -> tuple[list[float], int, list[str]]:
    values: list[float] = []
    failed = 0
    ids: list[str] = []
    for s in corner["samples"]:
        vup = s.get("vup")
        if s.get("valid") is not True:
            failed += 1
            continue
        if not isinstance(vup, (int, float)) or isinstance(vup, bool):
            raise ValueError(
                f"{where}: sample {s.get('sample')} is valid but carries no "
                f"numeric vup ({vup!r}); refusing to build a sample set from it")
        values.append(float(vup))
        origin = origin_corner(str(s.get("corner_id")))
        if origin not in ids:
            ids.append(origin)
    return values, failed, ids


def build(record: dict) -> dict:
    mc = record["monte_carlo"]
    seeds = {corner_label(r): r["seed"] for r in record["requests"]}
    measurements = []
    for c in record["corners"]:
        where = f"corner {c['process']}/{c['temperature_c']}C"
        values, failed, ids = _samples(c, where)
        if len(values) < 2:
            raise ValueError(
                f"{where}: fewer than two valid draws, so no confidence interval "
                f"exists; refusing to emit a measurement for it")
        measurements.append({
            "name": measurement_name(c["process"], c["temperature_c"]),
            "unit": "V",
            "samples": values,
            "errored": 0,
            "failed_unmeasurable": failed,
            "limits": {"max": LIMIT_V},
            "source_corners": ids,
            "spec_row": SPEC_ROW,
        })
    labels = [corner_label(c) for c in record["corners"]]
    rates = record["matrix"]["rates_v_per_s"]
    return {
        "provenance": {
            "seed": mc["seed"],
            "rng": record["tools"]["fleet_ngspice"],
            "draws_per_population": mc["n_per_corner"],
            "common_random_numbers": False,
            "corner_matrix": labels,
            "request_seeds": {label: seeds[label] for label in labels},
            "vary": mc["vary"],
            "rate_v_per_s": rates[0] if len(rates) == 1 else rates,
            "variant": record["variant"]["name"],
            "record": RECORD,
            "quantity": "VPOR-up: VDD at which POR_RAW rises on the constant-rate"
                        " VDD up-sweep (V)",
            "limit_source": LIMIT_SOURCE,
        },
        "measurements": measurements,
    }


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
        print(f"build_por_thresholds_vup_samples: refused: {exc}",
              file=sys.stderr)
        return 1
    if args.check:
        try:
            committed = OUT.read_text()
        except OSError as exc:
            print(f"build_por_thresholds_vup_samples: cannot read {OUT}: {exc}",
                  file=sys.stderr)
            return 1
        if committed != text:
            print(f"build_por_thresholds_vup_samples: {OUT.relative_to(REPO)} "
                  f"does not match the record {RECORD}; re-run this script "
                  f"without --check", file=sys.stderr)
            return 1
        print(f"build_por_thresholds_vup_samples: {OUT.relative_to(REPO)} "
              f"rebuilds byte-for-byte from {RECORD}")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text)
    print(f"wrote {OUT.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
