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
SOURCES = (JSON_SIX, JSON_FAILING, JSON_POINTS, LOG, NONE) = (
    "json twin (six issue points)", "json twin (failing points)", "json twin (per-point list)",
    "corner log (6 significant digits)", "no predecessor value")


def load(record_id):
    doc = json.loads((EXP / "records" / f"{record_id}.json").read_text())
    pdk_line = next((ln for ln in (EXP / "records" / f"{record_id}.md").read_text().splitlines()
                     if ln.startswith("- **PDK**:")), "")
    return {"id": record_id, "json": doc, "pins": sorted(set(PIN.findall(pdk_line))), "supersedes": doc.get("supersedes")}


def graded(text):
    """The `k=v` pairs of a `graded:` line, as floats."""
    return {k: float(v) for k, v in PAIR.findall(text)}


def point_status(summ, corner):
    """One side's grade of a point: `pass`, `fail`, `nonconverged` (ungraded) or None (the side holds no grade for it).

    The writer records a requested corner the report omitted as `status: missing`; that is no grade, the same as an absent key."""
    if corner in summ.get("failing", {}):
        return summ["failing"][corner]["status"]
    if "points" in summ:  # a record that lists its points states each one's own grade, even when the list is empty
        st = summ["points"][corner]["status"] if corner in summ["points"] else None
        return None if st == "missing" else st
    return "pass"  # October-shape record: no per-point list, so a point not in `failing` passed


def corners_of(summ):
    """Every corner a side holds a grade for.  A record with no per-point list ran the whole grid (a point not in `failing`
    passed), so its corners are the grid's; a record with the list states its own."""
    listed = set(summ.get("points", {}))
    if "points" not in summ and summ.get("status") == "ran":
        listed = {rss.corner_id(p, t, v) for p, t, v in rss.grid()}
    return sorted(listed | set(summ.get("failing", {})))


def n_points(summ):
    return len(summ["points"]) if "points" in summ else summ.get("n_points")


def predecessor_value(old, combo, corner, log_text):
    """`(values, source)` a record holds for one point (either side of a pair; the name is historical).

    Reads whichever the record holds, by its own schema: the full-precision six issue points, its failing
    entries, the `graded:` string of its per-point list, else its committed corner log at 6 significant digits.
    """
    scen, var = combo.split("__")
    six = old["six_points"].get(f"{scen}:{corner}", {}).get("variants", {}).get(var, {}).get("m")
    if six:
        return six, JSON_SIX
    summ = old["summary"].get(combo, {})
    failing = summ.get("failing", {}).get(corner)
    if failing:
        return {k: failing[k] for k in DELTA_KEYS if k in failing}, JSON_FAILING
    listed = summ.get("points", {}).get(corner, {}).get("graded")
    if listed and "ptat=" in listed:
        return graded(listed), JSON_POINTS
    line = next((ln for ln in (log_text or "").splitlines() if ln.startswith("graded:")), "")
    return (graded(line), LOG) if "ptat=" in line else (None, NONE)


def transition(was, now):
    """Classify a point's grade change; None when it did not change in kind."""
    if was == now or None in (was, now):
        return None
    if "nonconverged" in (was, now):
        return "ungraded"
    return "regression" if was == "pass" else "recovery"


def combo_row(old, new, combo, log_text, new_log_text=None):
    """One combo: both records' outcomes, every grade change by kind, and the deltas over the points passing in both.

    Each side's values come from that side's own twin, else that side's own corner logs (`log_text` is the
    predecessor's, `new_log_text` the successor's; a successor with no logs simply contributes none)."""
    new_log_text = new_log_text or (lambda combo, corner: None)
    o, n = old["summary"].get(combo, {}), new["summary"].get(combo, {})
    row = {"old": o.get("status", "absent"), "new": n.get("status", "absent"), "changes": [], "delta": {}}
    for side, summ in (("old", o), ("new", n)):  # each side's counts from its own record, whatever the other holds
        if summ.get("status") == "ran":
            row[f"{side}_pass"], row["n_points_" + side] = summ["n_pass"], n_points(summ)
            row[f"{side}_failing"] = sorted(summ["failing"])
    row["n_points"] = row.get("n_points_new") or row.get("n_points_old")
    if row["old"] != "ran" or row["new"] != "ran":
        return row
    for corner in sorted(set(corners_of(o)) | set(corners_of(n))):
        was, now = point_status(o, corner), point_status(n, corner)
        kind = transition(was, now)
        if kind:
            ov, src = predecessor_value(old, combo, corner, log_text(combo, corner))
            row["changes"].append({"corner": corner, "kind": kind, "from": was, "to": now, "old": ov, "old_source": src,
                                   "new": (predecessor_value(new, combo, corner, new_log_text(combo, corner))[0] or {})})
    # coverage the declared grid expects but a side holds no grade for (an omitted corner is not a pass)
    grid_ids = [rss.corner_id(p, t, v) for p, t, v in rss.grid()]
    row["missing"] = {side: [c for c in grid_ids if point_status(summ, c) is None] for side, summ in (("old", o), ("new", n))}
    worst = {k: [None, None, None] for k in DELTA_KEYS}
    sources = dict.fromkeys(SOURCES, 0)
    for corner in sorted(set(corners_of(o)) | set(corners_of(n))):
        if point_status(n, corner) != "pass" or point_status(o, corner) != "pass":
            continue
        ov, src = predecessor_value(old, combo, corner, log_text(combo, corner))
        sources[src] += 1
        nv = predecessor_value(new, combo, corner, new_log_text(combo, corner))[0] or {}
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


def compare(old, new, log_text, old_snapshot, new_snapshot, new_log_text=None):
    """The whole comparison.  `log_text(combo, corner)` / `new_log_text` are each side's corner log text or None."""
    shared = sorted(p.name for p in old_snapshot.glob("*.spice") if (new_snapshot / p.name).is_file())
    decks = {name: deck_identity(old_snapshot / name, new_snapshot / name) for name in shared}
    rows = {f"{s}__{v}": combo_row(old["json"], new["json"], f"{s}__{v}", log_text, new_log_text) for s in rss.SCENARIOS for v in rss.VARIANTS}
    # every combo that ran on BOTH sides needs its own deck compared; a combo that ran on one side only has nothing to compare
    missing_decks = sorted(f"{combo}.spice" for combo, r in rows.items()
                           if r["old"] == "ran" and r["new"] == "ran" and f"{combo}.spice" not in decks)
    # the active testbench (stimulus, options, instances) is an input: any differing non-comment deck line breaks equivalence
    stimulus_same = all(not d["noncomment_diff_lines"] for d in decks.values())
    equivalent = (old["json"]["windows"] == new["json"]["windows"] and old["json"]["variants"] == new["json"]["variants"]
                  and bool(decks) and stimulus_same and not missing_decks)
    six = {f"{scen}:{cid}": {"old": old["json"]["six_points"].get(f"{scen}:{cid}", {}).get("verdict"),
                             "new": new["json"]["six_points"].get(f"{scen}:{cid}", {}).get("verdict")}
           for scen, cids in rss.SIX.items() for cid in cids}
    return {"old": old, "new": new, "inputs_equivalent": equivalent, "stimulus_same": stimulus_same, "decks": decks, "missing_decks": missing_decks, "rows": rows, "six": six,
            "dut_identical": bool(decks) and not missing_decks and all(d["dut_identical"] for d in decks.values()),
            "changes": [dict(combo=c, **ch) for c, r in rows.items() for ch in r["changes"]],
            "six_changed": [k for k, v in six.items() if v["old"] != v["new"]]}


def outcome(row, key):
    return "NOT-RUN" if row[key] != "ran" else f"{row[key + '_pass']}/{row['n_points_' + key]} PASS"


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
         f"- inputs equivalent (windows, variants, active testbench lines of every shared deck): **{c['inputs_equivalent']}**",
         (f"- DUT subcircuits byte-identical in {sum(d['dut_identical'] for d in c['decks'].values())}/{len(c['decks'])} shared snapshot decks: "
          f"**{c['dut_identical']}**{deck_notes}"),
         *([f"- **missing deck evidence** for combos that ran on both sides (no snapshot deck in one or both records): {', '.join(c['missing_decks'])}"]
           if c["missing_decks"] else []),
         "", "| combo | predecessor | successor | pass->fail | fail->pass | max abs(old-new) PTAT / CTAT / ISUP over points passing in both |",
         "|---|---|---|---|---|---|"]
    for combo, r in c["rows"].items():
        if not r["delta"]:
            L.append(f"| {combo} | {outcome(r, 'old')} | {outcome(r, 'new')} | - | - | - |")
            continue
        p2f = ", ".join(f"`{ch['corner']}`" for ch in r["changes"] if ch["kind"] == "regression") or "none"
        f2p = ", ".join(f"`{ch['corner']}`" for ch in r["changes"] if ch["kind"] == "recovery") or "none"
        L.append(f"| {combo} | {outcome(r, 'old')} | {outcome(r, 'new')} | {p2f} | {f2p} | "
                 + " / ".join("n/a" if r['delta'][k]['abs'] is None else f"{r['delta'][k]['abs']:.3g}" for k in DELTA_KEYS) + " |")
    gaps = [f"- `{combo}`: {side} holds no grade for {len(r['missing'][side])} of the grid's corners ({', '.join(r['missing'][side][:6])}"
            + (", ..." if len(r['missing'][side]) > 6 else "") + ")"
            for combo, r in c["rows"].items() for side in ("old", "new") if r.get("missing", {}).get(side)]
    changes = ["- none"] if not c["changes"] else [
        f"- `{ch['combo']}` `{ch['corner']}` ({ch['kind']}): {ch['from']} -> {ch['to']}; old {fmt(ch['old'])} ({ch['old_source']}); new {fmt(ch['new'])}"
        for ch in c["changes"]]
    L += ["", "Missing coverage (corners with no grade on a side; never counted as a pass or a recovery):", *(gaps or ["- none"]),
          "", "Verdict changes (pass <-> non-pass), old -> new values:", *changes, "",
          (f"Largest |old - new| over all points passing in both: {largest}.  Predecessor values compared from: {srcs[JSON_SIX]} at full "
           f"precision (six issue points), {srcs[JSON_FAILING]} failing-point entries, {srcs[JSON_POINTS]} per-point list entries, {srcs[LOG]} corner logs at 6 significant digits; "
           f"{srcs[NONE]} points have no predecessor value."),
          "", "| issue point | predecessor verdict | successor verdict |", "|---|---|---|"]
    L += [f"| `{k}` | {v['old']} | {v['new']} |" for k, v in c["six"].items()]
    kinds = {k: sum(ch["kind"] == k for ch in c["changes"]) for k in ("regression", "recovery", "ungraded")}
    L += ["", f"Issue-point verdict changes: {six_changed}.",
          (f"Point grade changes: {kinds['regression']} pass->fail (regressions), {kinds['recovery']} fail->pass (recoveries), "
           f"{kinds['ungraded']} involving an ungraded (no usable waveform) corner on either side.  The records carry no numeric "
           f"tolerance beyond their unchanged windows; a recovery is a point that now passes the same windows, not a point that moved.")]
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

    def new_log_text(combo, corner):
        p = EXP / "corners" / a.successor / combo / f"{corner}.log"
        return p.read_text() if p.is_file() else None

    c = compare(old, new, log_text, EXP / "netlist-snapshots" / a.predecessor, EXP / "netlist-snapshots" / a.successor, new_log_text)
    print("\n".join(render(c)))
    if not c["inputs_equivalent"] or not c["dut_identical"]:
        print("not a like-for-like pair: inputs or DUT differ", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
