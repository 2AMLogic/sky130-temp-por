#!/usr/bin/env python3
"""Predecessor-to-successor comparison for temp-core-startup-solver records.

An evidence re-qualification supersedes a committed record with a new one under the
current PDK pin.  This reads the two records' committed evidence -- the `.json` twins,
their frozen netlist snapshots and the predecessor's per-corner logs -- and states,
like for like:

  * the open_pdks commits each record's `PDK` line names;
  * whether the inputs are equivalent: the windows, the variants and the DUT
    subcircuit text embedded in each shared snapshot deck;
  * per (scenario, variant) combo: pass counts, failing sets, every verdict change;
  * the largest |old - new| of PTAT / CTAT / ISUP over the points that pass in both,
    at the predecessor's recorded resolution;
  * the six issue points' verdicts.

Nothing is simulated and nothing is written.  Exit 2 when the inputs are not
equivalent: such a pair is not a like-for-like re-qualification.

Run: python3 -I sim/temp-core-startup-solver/compare_records.py --predecessor <record-id> --successor <record-id>
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_solver_sweep as rss  # noqa: E402

EXP = rss.SIM_DIR / rss.SLUG
PIN = re.compile(r"\b[0-9a-f]{40}\b")
PAIR = re.compile(r"(\w+)=(-?[\d.]+(?:[eE][-+]?\d+)?|nan|-?inf)")
DELTA_KEYS = ("ptat", "ctat", "isup")
SOURCES = (JSON_SIX, JSON_FAILING, LOG, NONE) = (
    "json twin (six issue points)", "json twin (failing points)", "corner log (6 significant digits)", "no predecessor value")


def load(record_id):
    doc = json.loads((EXP / "records" / f"{record_id}.json").read_text())
    pdk_line = next((ln for ln in (EXP / "records" / f"{record_id}.md").read_text().splitlines()
                     if ln.startswith("- **PDK**:")), "")
    return {"id": record_id, "json": doc, "pins": sorted(set(PIN.findall(pdk_line))), "supersedes": doc.get("supersedes")}


def graded(text):
    """The `k=v` pairs of a `graded:` line, as floats."""
    return {k: float(v) for k, v in PAIR.findall(text)}


def predecessor_value(old, combo, corner, log_text):
    """`(values, source)` the predecessor recorded for one point.

    Its `.json` twin holds full precision only for its six issue points and its failing
    points; every other point survives at 6 significant digits in its committed corner log.
    """
    scen, var = combo.split("__")
    six = old["six_points"].get(f"{scen}:{corner}", {}).get("variants", {}).get(var, {}).get("m")
    if six:
        return six, JSON_SIX
    failing = old["summary"].get(combo, {}).get("failing", {}).get(corner)
    if failing:
        return {k: failing[k] for k in DELTA_KEYS if k in failing}, JSON_FAILING
    line = next((ln for ln in (log_text or "").splitlines() if ln.startswith("graded:")), "")
    return (graded(line), LOG) if "ptat=" in line else (None, NONE)


def combo_row(old, new, combo, log_text):
    """One combo: both records' outcomes, every point verdict change, and the deltas over the points passing in both."""
    o, n = old["summary"].get(combo, {}), new["summary"].get(combo, {})
    row = {"old": o.get("status", "absent"), "new": n.get("status", "absent"), "changes": [], "delta": {}}
    if row["old"] != "ran" or row["new"] != "ran":
        if row["new"] == "ran":  # no predecessor result to compare against; its own outcome is still stated
            row.update(new_pass=n["n_pass"], n_points=len(n["points"]), new_failing=sorted(n["failing"]))
        return row
    row.update(old_pass=o["n_pass"], new_pass=n["n_pass"], n_points=len(n["points"]),
               old_failing=sorted(o["failing"]), new_failing=sorted(n["failing"]))
    for corner in sorted(set(o["failing"]) | set(n["failing"])):
        was, now = corner not in o["failing"], corner not in n["failing"]
        if was != now:
            ov, src = predecessor_value(old, combo, corner, log_text(combo, corner))
            row["changes"].append({"corner": corner, "from": "pass" if was else o["failing"][corner]["status"],
                                   "to": "pass" if now else n["failing"][corner]["status"],
                                   "old": ov, "old_source": src, "new": graded(n["points"][corner].get("graded", ""))})
    worst = {k: [None, None, None] for k in DELTA_KEYS}
    sources = dict.fromkeys(SOURCES, 0)
    for corner, point in n["points"].items():
        if corner in o["failing"] or point["status"] != "pass":
            continue
        ov, src = predecessor_value(old, combo, corner, log_text(combo, corner))
        sources[src] += 1
        nv = graded(point.get("graded", ""))
        for k in DELTA_KEYS:
            d = abs(nv[k] - ov[k]) if ov and k in ov and k in nv else None
            if d is not None and (worst[k][0] is None or d > worst[k][0]):
                worst[k] = [d, corner, src]
    row["delta"] = {k: dict(zip(("abs", "at", "source"), w)) for k, w in worst.items()}
    row["value_sources"] = sources
    return row


def dut_sha(text, name):
    block = rss.embedded_subckt(text, name)
    return rss.sha256(block) if block else None


def deck_identity(old_file, new_file):
    """Whether two snapshot decks carry the same DUT subcircuits, and which non-comment lines otherwise differ."""
    old, new = old_file.read_text(), new_file.read_text()
    return {"dut_identical": all(a is not None and a == b for a, b in
                                 ((dut_sha(old, n), dut_sha(new, n)) for n in rss.DUTS)),
            "dut_sha256": {n: [dut_sha(old, n), dut_sha(new, n)] for n in rss.DUTS},
            "noncomment_diff_lines": sorted({ln for ln in difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm="", n=0)
                                             if ln[:1] in "+-" and not ln.startswith(("+++", "---")) and not ln[1:].startswith("*")})}


def compare(old, new, log_text, old_snapshot, new_snapshot):
    """The whole comparison.  `log_text(combo, corner)` is the predecessor's corner log text or None."""
    equivalent = old["json"]["windows"] == new["json"]["windows"] and old["json"]["variants"] == new["json"]["variants"]
    shared = sorted(p.name for p in old_snapshot.glob("*.spice") if (new_snapshot / p.name).is_file())
    decks = {name: deck_identity(old_snapshot / name, new_snapshot / name) for name in shared}
    rows = {f"{s}__{v}": combo_row(old["json"], new["json"], f"{s}__{v}", log_text) for s in rss.SCENARIOS for v in rss.VARIANTS}
    six = {f"{scen}:{cid}": {"old": old["json"]["six_points"].get(f"{scen}:{cid}", {}).get("verdict"),
                             "new": new["json"]["six_points"].get(f"{scen}:{cid}", {}).get("verdict")}
           for scen, cids in rss.SIX.items() for cid in cids}
    return {"old": old, "new": new, "inputs_equivalent": equivalent, "decks": decks, "rows": rows, "six": six,
            "dut_identical": bool(decks) and all(d["dut_identical"] for d in decks.values()),
            "changes": [dict(combo=c, **ch) for c, r in rows.items() for ch in r["changes"]],
            "six_changed": [k for k, v in six.items() if v["old"] != v["new"]]}


def outcome(row, key):
    return "NOT-RUN" if row[key] != "ran" else f"{row[key + '_pass']}/{row['n_points']} PASS"


def fmt(x):
    return "n/a" if not x else ", ".join(f"{k}={v:.6g}" for k, v in x.items())


def render(c):
    o, n = c["old"], c["new"]
    ran = [r for r in c["rows"].values() if r["delta"]]
    worst = {k: max((tuple(r["delta"][k].values()) for r in ran if r["delta"][k]["at"] is not None), default=(0.0, None, None),
                    key=lambda w: w[0]) for k in DELTA_KEYS}
    srcs = {s: sum(r["value_sources"][s] for r in ran) for s in SOURCES}
    pins = "; ".join(f"{side} {', '.join('`' + p + '`' for p in r['pins']) or 'none'}" for side, r in (("predecessor", o), ("successor", n)))
    deck_notes = "".join(f"; {name}: {len(d['noncomment_diff_lines'])} non-comment line(s) differ"
                         for name, d in c["decks"].items() if d["noncomment_diff_lines"])
    largest = "; ".join(f"{k} {w[0]:.3g} at `{w[1]}` ({w[2]})" if w[1] is not None else f"{k} none compared" for k, w in worst.items())
    six_changed = f"{len(c['six_changed'])}" + (f" ({', '.join(c['six_changed'])})" if c["six_changed"] else "")
    L = [f"Predecessor `{o['id']}` -> successor `{n['id']}` (successor `Supersedes`: `{n['supersedes'] or '(none)'}`)", "",
         f"- open_pdks commits named by each `PDK` line: {pins}",
         f"- inputs equivalent (windows, variants): **{c['inputs_equivalent']}**",
         (f"- DUT subcircuits byte-identical in {sum(d['dut_identical'] for d in c['decks'].values())}/{len(c['decks'])} shared snapshot decks: "
          f"**{c['dut_identical']}**{deck_notes}"),
         "", "| combo | predecessor | successor | pass->fail | fail->pass | max abs(old-new) PTAT / CTAT / ISUP over points passing in both |",
         "|---|---|---|---|---|---|"]
    for combo, r in c["rows"].items():
        if not r["delta"]:
            L.append(f"| {combo} | {outcome(r, 'old')} | {outcome(r, 'new')} | - | - | - |")
            continue
        p2f = ", ".join(f"`{ch['corner']}`" for ch in r["changes"] if ch["from"] == "pass") or "none"
        f2p = ", ".join(f"`{ch['corner']}`" for ch in r["changes"] if ch["to"] == "pass") or "none"
        L.append(f"| {combo} | {outcome(r, 'old')} | {outcome(r, 'new')} | {p2f} | {f2p} | "
                 + " / ".join(f"{r['delta'][k]['abs']:.3g}" for k in DELTA_KEYS) + " |")
    changes = ["- none"] if not c["changes"] else [
        f"- `{ch['combo']}` `{ch['corner']}`: {ch['from']} -> {ch['to']}; old {fmt(ch['old'])} ({ch['old_source']}); new {fmt(ch['new'])}"
        for ch in c["changes"]]
    L += ["", "Verdict changes (pass <-> non-pass), old -> new values:", *changes, "",
          (f"Largest |old - new| over all points passing in both: {largest}.  Predecessor values compared from: {srcs[JSON_SIX]} at full "
           f"precision (six issue points), {srcs[JSON_FAILING]} failing-point entries, {srcs[LOG]} corner logs at 6 significant digits; "
           f"{srcs[NONE]} points have no predecessor value."),
          "", "| issue point | predecessor verdict | successor verdict |", "|---|---|---|"]
    L += [f"| `{k}` | {v['old']} | {v['new']} |" for k, v in c["six"].items()]
    L += ["", f"Issue-point verdict changes: {six_changed}.",
          (f"Point verdict changes: {len(c['changes'])}.  The records carry no numeric tolerance beyond their unchanged windows, "
           f"so {len(c['changes'])} point(s) moved beyond them.")]
    return L


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--predecessor", required=True)
    ap.add_argument("--successor", required=True)
    a = ap.parse_args()
    old, new = load(a.predecessor), load(a.successor)

    def log_text(combo, corner):
        p = EXP / "corners" / a.predecessor / combo / f"{corner}.log"
        return p.read_text() if p.is_file() else None

    c = compare(old, new, log_text, EXP / "netlist-snapshots" / a.predecessor, EXP / "netlist-snapshots" / a.successor)
    print("\n".join(render(c)))
    if not c["inputs_equivalent"] or not c["dut_identical"]:
        print("not a like-for-like pair: inputs or DUT differ", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
