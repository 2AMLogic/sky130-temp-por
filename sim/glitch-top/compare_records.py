#!/usr/bin/env python3
"""Predecessor-to-successor comparison of two glitch-top records of the same class.

    python3 sim/glitch-top/compare_records.py OLD.json NEW.json          # markdown
    python3 sim/glitch-top/compare_records.py OLD.json NEW.json --json   # the same mapping, machine-readable

Every declared point of the successor is paired with the predecessor's point of the same
request and corner.  Each pair carries both verdicts, both graded calls and the old/new
values of the measurements the grading reads: the class's dwell, class A's POR_RAW minimum
and peak injected current, the baseline delivered bias, the release after t0 and the
recovery delay.  A point the predecessor does not carry is listed as absent; nothing is
graded here -- the verdicts are the two records' own.

Relative deltas are reported only for points graded on both sides (a measurement under a
NONPHYSICAL / UNRESOLVED verdict is not a physical reading of the circuit).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

OUTCOMES = ("PASS", "FAIL", "ERROR", "NONPHYSICAL", "UNRESOLVED", "NOT_COVERED")
ABSENT = "ABSENT"
#: (label, key path into a point's `check`, unit, scale to print in)
FIELDS = (
    ("POR_RAW dwell < V_MID", ("expectation", "dwell_raw_below_vmid_s"), "us", 1e6),
    ("VDD dwell < V_MUST", ("detectability", "dwell_below_vmust_s"), "us", 1e6),
    ("POR_RAW min", ("injection", "por_raw_min_v"), "V", 1.0),
    ("peak injected current", ("injection", "peak_injected_current_a"), "uA", 1e6),
    ("VDD min after t0", ("vdd", "min_after_t0_v"), "V", 1.0),
    ("baseline delivered bias", ("baseline", "delivered_bias_a"), "uA", 1e6),
    ("release before t0", ("baseline", "t_release_s"), "ms", 1e3),
    ("release after t0", ("resetn", "t_release_s"), "ms", 1e3),
    ("recovery delay", ("resetn", "recovery_delay_after_pulse_end_s"), "ms", 1e3),
)


def dig(d: dict, path: tuple):
    for k in path:
        d = (d or {}).get(k)
        if d is None:
            return None
    return d


def provenance(rec: dict) -> dict:
    pdk = rec.get("pdk") or {}
    fleet = pdk.get("fleet_pdk")
    if fleet is None:  # records written before the runner stamp was read store the CLIENT's resolution under this key
        fleet = f"(client-side report, not a runner stamp) {(pdk.get('fleet_pdk_report') or {}).get('version')}"
    return {"record_id": rec["record_id"], "class": rec.get("class"), "timestamp": rec.get("timestamp"), "supersedes": rec.get("supersedes"),
            "installed_commit": pdk.get("installed_commit"), "pinned_commit": pdk.get("pinned_commit"),
            "runner_pdk_stamps": fleet,
            "fleet_matches_pin": pdk.get("fleet_matches_pin"),
            "circuit_revision": (rec.get("run_source") or {}).get("sha_full"), "grading_revision": (rec.get("git") or {}).get("sha_full"),
            "fleet_ngspice": (rec.get("tools") or {}).get("fleet_ngspice"), "fleet_runner_klt": (rec.get("tools") or {}).get("fleet_runner_klt"),
            "totals": ((rec.get("summary") or {}).get("total"))}


def index(rec: dict) -> dict:
    return {(p["tag"], p["id"]): p for p in rec.get("points", [])}


def pair(old: dict | None, new: dict) -> dict:
    oc, nc = (old or {}).get("check") or {}, new.get("check") or {}
    graded = bool(old) and old["outcome"] not in ("NOT_COVERED",) and new["outcome"] not in ("NOT_COVERED",) and bool(oc) and bool(nc)
    values = {}
    for label, path, unit, scale in FIELDS:
        o, n = dig(oc, path), dig(nc, path)
        rel = None
        if graded and o not in (None, 0) and n is not None:
            rel = (n - o) / abs(o)
        if o is not None or n is not None:
            values[label] = {"unit": unit, "old": None if o is None else o * scale, "new": None if n is None else n * scale, "relative_delta": rel}
    call = "expectation" if "expectation" in nc or "expectation" in oc else "detectability"
    return {"tag": new["tag"], "id": new["id"], "old_outcome": old["outcome"] if old else ABSENT, "new_outcome": new["outcome"],
            "old_call": dig(oc, (call, "call")), "new_call": dig(nc, (call, "call")),
            "old_fail_codes": oc.get("fail_codes") or [], "new_fail_codes": nc.get("fail_codes") or [],
            "old_unresolved_reasons": oc.get("unresolved_reasons") or [], "new_unresolved_reasons": nc.get("unresolved_reasons") or [],
            "old_error": oc.get("error_class") or (old or {}).get("reason"), "new_error": nc.get("error_class") or new.get("reason"),
            "verdict_changed": bool(old) and old["outcome"] != new["outcome"], "graded_both": graded, "values": values}


def compare(old: dict, new: dict) -> dict:
    if old.get("class") != new.get("class"):
        raise SystemExit(f"records are not the same class: {old.get('class')} vs {new.get('class')}")
    oi = index(old)
    pairs = [pair(oi.get((p["tag"], p["id"])), p) for p in new.get("points", [])]
    states = (*OUTCOMES, ABSENT)
    matrix = {o: {n: 0 for n in states} for o in states}
    for p in pairs:
        matrix[p["old_outcome"]][p["new_outcome"]] += 1
    by_request = {}
    for p in pairs:
        by_request.setdefault(p["tag"], []).append(p)
    deltas = {}
    for label, _, _, _ in FIELDS:
        rels = [p["values"][label]["relative_delta"] for p in pairs if label in p["values"] and not p["verdict_changed"] and p["values"][label]["relative_delta"] is not None]
        if rels:
            deltas[label] = {"points": len(rels), "min_relative_delta": min(rels), "max_relative_delta": max(rels)}
    new_tags = sorted({p["tag"] for p in pairs} - {t for t, _ in oi})
    return {"predecessor": provenance(old), "successor": provenance(new), "verdict_matrix": matrix, "points": pairs,
            "requests": [{"tag": t, "points": len(ps), "changed": sum(p["verdict_changed"] for p in ps),
                          "old": {o: sum(p["old_outcome"] == o for p in ps) for o in states},
                          "new": {o: sum(p["new_outcome"] == o for p in ps) for o in states}} for t, ps in by_request.items()],
            "unchanged_verdict_deltas": deltas, "requests_absent_from_predecessor": new_tags}


def _counts(d: dict) -> str:
    return " ".join(f"{o[:4]} {d.get(o, 0)}" for o in OUTCOMES if d.get(o)) + (f" ABS {d[ABSENT]}" if d.get(ABSENT) else "")


def _v(x) -> str:
    return "-" if x is None else f"{x:.4g}"


def render(c: dict) -> str:
    L = ["| | predecessor | successor |", "|---|---|---|"]
    for k, label in (("record_id", "record"), ("timestamp", "recorded"), ("supersedes", "supersedes"), ("installed_commit", "client PDK commit"),
                     ("pinned_commit", "pinned commit"), ("runner_pdk_stamps", "runner PDK stamps"), ("fleet_matches_pin", "fleet stamps vs pin"),
                     ("circuit_revision", "circuit / submit revision"), ("grading_revision", "grading revision"), ("fleet_ngspice", "fleet ngspice"),
                     ("fleet_runner_klt", "fleet runner klt")):
        L.append(f"| {label} | `{c['predecessor'][k]}` | `{c['successor'][k]}` |")
    L.append(f"| totals | {_counts(c['predecessor']['totals'])} | {_counts(c['successor']['totals'])} |")
    states = [o for o in (*OUTCOMES, ABSENT) if any(c["verdict_matrix"][o].values())]
    L += ["", "Verdict transitions (rows predecessor, columns successor):", "| predecessor \\ successor | " + " | ".join(states) + " |",
          "|---|" + "---|" * len(states)]
    for o in states:
        L.append(f"| {o} | " + " | ".join(str(c["verdict_matrix"][o][n]) for n in states) + " |")
    L += ["", "| request | predecessor | successor | verdict changes |", "|---|---|---|---|"]
    for r in c["requests"]:
        L.append(f"| `{r['tag']}` | {_counts(r['old'])} | {_counts(r['new'])} | {r['changed']} |")
    if c["requests_absent_from_predecessor"]:
        L += ["", "Requests the predecessor does not carry: " + ", ".join(f"`{t}`" for t in c["requests_absent_from_predecessor"]) + "."]
    changed = [p for p in c["points"] if p["verdict_changed"]]
    graded = [p for p in changed if p["old_outcome"] not in ("NOT_COVERED", ABSENT) and p["new_outcome"] != "NOT_COVERED"]
    lost = {}
    for p in changed:
        if p["old_outcome"] not in ("NOT_COVERED", ABSENT) and p["new_outcome"] == "NOT_COVERED":
            lost.setdefault(p["tag"], []).append(p["id"])
    gained = {}
    for p in changed:
        if p["old_outcome"] in ("NOT_COVERED", ABSENT) and p["new_outcome"] != "NOT_COVERED":
            gained.setdefault(p["tag"], []).append(p["id"])
    L += ["", f"Points whose verdict changed: {len(changed)} of {len(c['points'])} ({len(graded)} graded on both sides, "
          f"{sum(len(v) for v in lost.values())} lost coverage, {sum(len(v) for v in gained.values())} gained coverage)."]
    for p in graded:
        why = p["new_fail_codes"] or p["new_unresolved_reasons"] or ([p["new_error"]] if p["new_error"] else [])
        L.append(f"- `{p['tag']}` {p['id']}: {p['old_outcome']} -> {p['new_outcome']}" + (f" (call {p['old_call']} -> {p['new_call']})" if p["old_call"] != p["new_call"] else "")
                 + (f"; {why[0][:110]}" if why else ""))
    for tag, ids in lost.items():
        L.append(f"- coverage lost, `{tag}`: {len(ids)} point(s) now NOT_COVERED ({', '.join(ids[:6])}{', ...' if len(ids) > 6 else ''}); reason: "
                 f"{next(p['new_error'] for p in changed if p['tag'] == tag and p['id'] == ids[0])}")
    for tag, ids in gained.items():
        L.append(f"- coverage gained, `{tag}`: {len(ids)} point(s) now graded ({', '.join(ids[:6])}{', ...' if len(ids) > 6 else ''})")
    L += ["", "Measured old/new on the changed points (graded on both sides):", "| request / point | verdicts | " + " | ".join(f[0] for f in FIELDS if any(f[0] in p["values"] for p in graded)) + " |",
          "|---|---|" + "---|" * sum(any(f[0] in p["values"] for p in graded) for f in FIELDS)]
    for p in graded:
        L.append(f"| `{p['tag']}` {p['id']} | {p['old_outcome']} -> {p['new_outcome']} | "
                 + " | ".join(f"{_v(p['values'][f[0]]['old'])} / {_v(p['values'][f[0]]['new'])}" if f[0] in p["values"] else "-" for f in FIELDS if any(f[0] in q["values"] for q in graded)) + " |")
    L += ["", "Relative deltas (new - old) / |old| over points graded on both sides whose verdict did not change:", "| measurement | points | min | max |", "|---|---:|---:|---:|"]
    for label, _, unit, _ in FIELDS:
        d = c["unchanged_verdict_deltas"].get(label)
        if d:
            L.append(f"| {label} ({unit}) | {d['points']} | {d['min_relative_delta']:+.3%} | {d['max_relative_delta']:+.3%} |")
    return "\n".join(L)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("predecessor", type=Path)
    ap.add_argument("successor", type=Path)
    ap.add_argument("--json", action="store_true", help="print the whole mapping as JSON instead of markdown")
    a = ap.parse_args(argv)
    c = compare(json.loads(a.predecessor.read_text()), json.loads(a.successor.read_text()))
    print(json.dumps(c, indent=1) if a.json else render(c))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
