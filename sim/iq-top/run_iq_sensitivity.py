#!/usr/bin/env python3
"""Full-grid solver-sensitivity replicate of the natural-release iq-total state (issue #160).

DR-006 requires a solver-sensitivity replicate before the 17 non-physical iq-total points of
record 20261009-191705-df85523 can support an Iq recommendation.  This driver re-runs the WHOLE
45-point iq-total grid (never only the 17 exclusions: a solver change can move the failure set)
under three solver settings -- the unchanged control and two documented integration/tolerance
variants (experiment.json ``solver_sensitivity``) -- as ONE ``klt sim --backend batch`` corner
request per variant.  It never launches ngspice over the grid and has no local fallback: a
fleet refusal is recorded as an explicit unknown.

The physical-start diagnostic instead repeats the 18 initially out-of-bounds E12c Gear corners
with one testbench .ic card. All variants share the DUT, analysis card, measurement windows,
guards and grading code (iq_checker.grade on the full-resolution waveform, via
run_iq_campaign.analyze_state).

Stages:  run | record | selftest-free unit tests live in test_solver_sensitivity.py
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import gzip
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_iq_campaign as rc  # noqa: E402

sim_common, cr, qc = rc.sim_common, rc.cr, rc.qc
evidence_store = rc.evidence_store
STATE = "iq-total"
PHYSICAL_START = "physical-start"
ORIGINAL_RECORD = HERE / "records" / "20261009-191705-df85523.json"
E12_CONTROL_RECORD = HERE / "records" / "20261011-073715-9d8605a-solver-sensitivity.json"
START_RECORD = HERE / "records" / "20261226-032515-eb1de212-solver-sensitivity.json"  # the 18-corner physical-start diagnostic
NOMINAL_CID = "tt_27c_3.30v"
SLUG_SUFFIX = "solver-sensitivity"
BUILD = rc.BUILD / "sensitivity"


def sens(man: dict) -> dict:
    return man["solver_sensitivity"]


def variant_names(man: dict) -> list[str]:
    return list(sens(man)["variants"])


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# --------------------------------------------------------------------------
# deck / request generation (variant selection must reach both)
# --------------------------------------------------------------------------


def variant_head(head: str, variant: str, man: dict) -> str:
    """Replace the testbench options line and insert any declared initialization there."""
    s = sens(man)
    if variant not in s["variants"]:
        raise SystemExit(f"unknown solver variant {variant!r}")
    opts = s["variants"][variant]["options"]
    find = s["options_line_in_testbench"]
    if head.count(find) != 1:
        raise SystemExit(f"testbench options line {find!r} must occur exactly once in the generated head (found {head.count(find)})")
    block = f".options {opts}" if opts else find
    ic = s["variants"][variant].get("initial_conditions")
    if ic:
        block += "\n" + ic
    return head.replace(find, block)


def variant_spec(man: dict, variant: str) -> dict:
    return sens(man)["variants"][variant]


def variant_ic(man: dict, variant: str) -> str | None:
    """The `.ic` card a variant declares, or None for a deck without initialization."""
    return variant_spec(man, variant).get("initial_conditions") or None


def ic_nodes(man: dict, variant: str) -> list[str]:
    ic = variant_ic(man, variant)
    return [term.split("=")[0] for term in ic.split()[1:]] if ic else []


def is_diagnostic(man: dict, variant: str) -> bool:
    """A declared changed-stimulus run: recorded beside its control, never a grid setting."""
    return variant_spec(man, variant).get("role") == "diagnostic"


def forced_processes(man: dict, variant: str) -> list[str] | None:
    """The processes a variant's own corner selection names; None when the campaign chooses them."""
    sel = variant_spec(man, variant).get("corners")
    return list(sel["process"]) if sel else None


def variant_rate(man: dict, variant: str) -> float:
    return variant_spec(man, variant).get("rate_v_per_s", man["measurement"]["rate_v_per_s"])


def variant_tag(man: dict, variant: str) -> str:
    return sim_common.rate_tag(variant_rate(man, variant))


def evidence_windows(man: dict, variant: str) -> dict[str, tuple[float, float]]:
    """Corner ID -> the time window a trace keeps at full resolution: a diagnostic's own and its control's."""
    out: dict[str, tuple[float, float]] = {}
    for name, spec in sens(man)["variants"].items():
        window, sel = spec.get("evidence_window_s"), spec.get("corners")
        if not window or not sel or variant not in (name, spec.get("control")):
            continue
        for pr in sel["process"]:
            for t in sel["temperature_c"]:
                for v in sel["supply_v"]:
                    out[rc.corner_id(pr, t, v)] = (window[0], window[1])
    return out


def variant_tmax(man: dict, variant: str) -> float:
    """The maximum timestep of the variant's analysis request: the resolution its samples have to show."""
    args = variant_spec(man, variant).get("analysis_args")
    return float(args.split()[3]) if args else man["measurement"]["tmax_s"]


def build_variant_netlist(head: str, variant: str, man: dict) -> str:
    return rc.build_netlist(variant_head(head, variant, man), STATE, man, rate=variant_spec(man, variant).get("rate_v_per_s"))


def build_variant_request(man: dict, capacity_wait_s: float = 0, process: str | None = None,
                          variant: str = "baseline") -> dict:
    """Build the shared batch request with the selected process and the variant's declared corners."""
    spec = variant_spec(man, variant)
    req = rc.build_request("netlist.spice", man, "batch", capacity_wait_s)
    if process is not None:
        if process not in req["corners"]["process"]:
            raise SystemExit(f"unknown process corner {process!r}")
        req["corners"]["process"] = [process]
    if variant_ic(man, variant):
        if capacity_wait_s != 600:
            raise SystemExit(f"{variant} requires --wait-for-capacity 600 on every submit")
        if variant == PHYSICAL_START:
            if process is None:
                raise SystemExit("physical-start requires process splits and a 600 s capacity wait")
            req["corners"]["temperature_c"] = spec["temperature_c_by_process"][process]
    sel = spec.get("corners")
    if sel:
        if process is not None and [process] != sel["process"]:
            raise SystemExit(f"{variant} is declared for process {sel['process']} alone")
        req["corners"].update(process=list(sel["process"]), temperature_c=list(sel["temperature_c"]),
                              supply_v={"vset": list(sel["supply_v"])})
    if spec.get("analysis_args"):
        req["analysis"]["args"] = spec["analysis_args"]
    if spec.get("save_vectors"):
        req["options"]["save_vectors"] = list(spec["save_vectors"])
    return req


# --------------------------------------------------------------------------
# comparison (criterion predeclared in experiment.json, not tuned to results)
# --------------------------------------------------------------------------


def rel_diff(a: float, b: float) -> float:
    return abs(a - b) / min(abs(a), abs(b))


def usable(pt: dict | None, *, current_key: str = "i_total_a") -> bool:
    """A measurement is usable only if graded `ok` AND carries a finite current; invalid input never is.

    ``current_key`` names the current field: ``i_total_a`` on a raw point, ``i_a`` on a comparison-row cell.
    """
    if not pt or pt.get("status") != "ok" or pt.get("invalid_input"):
        return False
    current = pt.get(current_key)
    return type(current) in (int, float) and math.isfinite(current) and current > 0


GRADED = ("ok", "non-physical-branch", "unsettled")


def graded(p: dict | None) -> bool:
    """A point graded from a valid full-resolution waveform: any status but `nonconverged`."""
    return bool(p) and p.get("status") in GRADED and not p.get("invalid_input")


def onset_summary(per: dict, fresh_names: list[str], ids: list[str]) -> dict:
    """Where each fresh non-physical landing is first visible, per setting and across the fresh settings.

    The onset block is written by ``iq_checker.grade``. A landing is *born out of bounds* when a saved
    node is already outside the checker's node bounds in the engine's first stored sample (its initial
    solution at VDD = 0 V, before any integration step), and *departs later* when every node starts
    inside and one leaves during the run. ``first_sample_sha256`` is compared across the fresh settings
    at each corner: an identical first sample means both settings started from the same initial
    solution, so any difference between their landings arose during integration. ``born_physical_in``
    lists a corner born out of bounds under one setting that still landed physically under another; it
    is the direct test of whether a non-physical start can be left behind. Descriptive only: no status
    and no decision depends on it.
    """
    out: dict = {"per_variant": {}, "first_sample_differs_at": [], "without_onset": []}
    hashes: dict[str, set[str]] = {cid: set() for cid in ids}
    have_onset: dict[str, set[str]] = {cid: set() for cid in ids}
    born: dict[str, set[str]] = {}
    for n in fresh_names:
        v = {"non_physical": 0, "out_of_bounds_at_first_sample": [], "clean_start_departed_later": [],
             "physical_landings": 0, "physical_clean_at_first_sample": 0}
        born[n] = set()
        for cid in ids:
            p = per[n]["points"].get(cid)
            if not graded(p):
                continue
            o = p.get("onset")
            if not isinstance(o, dict) or not o.get("first_sample_sha256"):
                o = None
                out["without_onset"].append(f"{n}/{cid}")
            else:
                hashes[cid].add(o["first_sample_sha256"])
                have_onset[cid].add(n)
            if p["status"] == "non-physical-branch":
                v["non_physical"] += 1
                if o is not None:
                    if o["first_sample_out_of_bounds"]:
                        v["out_of_bounds_at_first_sample"].append(cid)
                        born[n].add(cid)
                    elif o["trailing_out_of_bounds"]:
                        v["clean_start_departed_later"].append(cid)
            else:
                v["physical_landings"] += 1
                if o is not None and not o["first_sample_out_of_bounds"]:
                    v["physical_clean_at_first_sample"] += 1
        out["per_variant"][n] = v
    physical = {n: {cid for cid in ids if per[n]["points"].get(cid, {}).get("status") in ("ok", "unsettled")} for n in fresh_names}
    out["born_in_any_fresh"] = sorted(set().union(*born.values())) if born else []
    out["born_physical_in"] = {cid: sorted(n for n in fresh_names if cid in physical[n]) for cid in out["born_in_any_fresh"]}
    out["first_sample_differs_at"] = [cid for cid in ids if len(hashes[cid]) > 1]
    out["first_sample_missing_in"] = {
        cid: [n for n in fresh_names if n not in have_onset[cid]]
        for cid in ids
        if len(have_onset[cid]) < len(fresh_names)
    }
    out["first_sample_not_compared_at"] = [
        cid for cid in ids if len(fresh_names) < 2 or len(have_onset[cid]) < len(fresh_names)
    ]
    # Reserve the all-corners agreement claim for comparisons with onset evidence from every fresh setting.
    out["first_sample_identical_across_fresh"] = (
        len(fresh_names) >= 2
        and bool(ids)
        and not out["first_sample_differs_at"]
        and not out["first_sample_not_compared_at"]
    )
    return out


INSPECTED_HEAD = 5
INSPECTED_KEYS = ("status", "i_total_a", "drift_rel", "pk_pk_rel", "vdd_trail_v", "resetn_trail_v", "unsettled_reasons")


def inspect_points(points: dict[str, dict], original: dict) -> dict:
    """The nominal corner and the original record's largest ``ok`` corner, under every fresh setting.

    RESETn release, the checker's node excursions, window-to-window drift and trailing ripple for the
    two corners a reader must be able to check by hand, with each onset block. ``points`` is
    variant -> ``{corner_id: point}`` for the fresh settings; ``original`` is the original record's
    ``iq-total`` points, joined by corner ID.
    """
    landed = {cid: p["i_total_a"] for cid, p in original.items() if usable(p)}
    peak = max(landed, key=landed.get) if landed else None
    out = {"original_maximum": {"corner_id": peak, "i_total_a": landed.get(peak)} if peak else None, "corners": {}}
    for cid in dict.fromkeys([NOMINAL_CID, peak]):
        row = {}
        for n, pts in points.items():
            p = pts.get(cid) or {}
            reasons = list(p.get("nonphysical_reasons", []))
            row[n] = {**{k: p.get(k) for k in INSPECTED_KEYS}, "n_nonphysical_reasons": len(reasons),
                      "nonphysical_reasons_head": reasons[:INSPECTED_HEAD], "onset": p.get("onset")}
        out["corners"][cid] = row
    return out


def same_deck_controls(variant_sources: dict, fresh_names: list[str]) -> dict[str, list[tuple[str, str]]]:
    """Joined controls that share a fresh setting's name and its one deck hash: ``{fresh: [(control, deck)]}``.

    A replicate is two campaigns of ONE deck. A control of the same name under another deck hash is a
    different DUT or testbench vintage, and a control recorded under several deck hashes is not one deck.
    """
    decks = {k: {h["deck_sha256"] for h in (s.get("hashes") or {}).values()} for k, s in variant_sources.items()}
    out: dict[str, list[tuple[str, str]]] = {}
    for n in fresh_names:
        out[n] = [(k, next(iter(decks[k]))) for k, s in variant_sources.items()
                  if s.get("kind") == "control-record" and s.get("source_variant") == n
                  and len(decks[k]) == 1 and decks[k] == decks[n]]
    return out


def reconcile(rows: list[dict], fresh_names: list[str], man: dict) -> dict:
    """Each fresh setting against the declared grid: ``ok`` per temperature, and every expected ID accounted for.

    ``compare`` builds ``rows`` in ``rc.grid(man)`` order, so a row is matched to its axes by position.
    A setting is complete only when every one of the ``expected_per_setting`` IDs is graded; the
    per-temperature ``ok`` counts sum to the setting's ``ok`` total.
    """
    points = list(rc.grid(man))
    if [r["id"] for r in rows] != [rc.corner_id(*g) for g in points]:
        raise ValueError("comparison rows do not follow the declared grid")
    expected = {str(t): 0 for t in man["corners"]["temperature_c"]}
    for _, t, _ in points:
        expected[str(t)] += 1
    out = {"expected_per_setting": len(points), "per_temperature_expected": expected, "per_setting": {}}
    for n in fresh_names:
        by_t = {str(t): 0 for t in man["corners"]["temperature_c"]}
        counts: dict[str, int] = {}
        for r, (_, t, _) in zip(rows, points):
            cell = r["runs"][n]
            counts[cell["status"]] = counts.get(cell["status"], 0) + 1
            if usable(cell, current_key="i_a"):
                by_t[str(t)] += 1
        out["per_setting"][n] = {
            "expected": len(points), "graded": sum(counts.get(s, 0) for s in GRADED), "status_counts": counts,
            "ok": sum(by_t.values()), "ok_by_temperature_c": by_t,
            "ungraded": [r["id"] for r in rows if r["runs"][n]["status"] not in GRADED],
        }
    return out


def replicate(rows: list[dict], fresh: str, controls: list[str], tol: float, deck: str) -> dict:
    """A fresh setting against a joined control of the same name and deck: the same ``ok`` IDs, the same currents?

    Two campaigns of one deck on one engine should land identically; a control that moved shows that the
    landing set is not reproduced between campaigns, whatever the settings compared inside one.
    """
    out = {}
    for c in controls:
        ok = {v: {r["id"] for r in rows if usable(r["runs"][v], current_key="i_a")} for v in (fresh, c)}
        rel = {r["id"]: rel_diff(r["runs"][fresh]["i_a"], r["runs"][c]["i_a"]) for r in rows if r["id"] in ok[fresh] & ok[c]}
        out[c] = {
            "fresh_variant": fresh, "deck_sha256": deck, "ok_fresh": len(ok[fresh]), "ok_control": len(ok[c]),
            "ok_sets_identical": ok[fresh] == ok[c],
            "ok_only_in_fresh": sorted(ok[fresh] - ok[c]), "ok_only_in_control": sorted(ok[c] - ok[fresh]),
            "common_ok": len(rel), "agree_within_tol": sum(1 for x in rel.values() if x <= tol), "max_rel": max(rel.values(), default=None),
            "status_differs_at": [r["id"] for r in rows if r["runs"][fresh]["status"] != r["runs"][c]["status"]],
        }
    return out


def agreement(currents: dict[str, float], tol: float) -> dict:
    """Pairwise agreement among the usable currents of one corner."""
    names = sorted(currents)
    if len(names) < 2:
        return {"n_ok": len(names), "agree": None, "max_rel": None}
    worst = max(rel_diff(currents[a], currents[b]) for i, a in enumerate(names) for b in names[i + 1:])
    return {"n_ok": len(names), "agree": worst <= tol, "max_rel": worst}


def classify_exclusion(runs: dict[str, dict | None], tol: float) -> tuple[str, str]:
    """Classify one originally excluded point from the statuses of all runs (rules: experiment.json, in order)."""
    got = {v: p for v, p in runs.items() if p and p.get("status") in ("ok", "non-physical-branch", "unsettled") and not p.get("invalid_input")}
    ok = {v: p["i_total_a"] for v, p in got.items() if usable(p)}
    missing = [v for v in runs if v not in got]
    if not ok and missing:
        return "unresolved", f"no run is ok and no graded result from: {', '.join(missing)}"
    if len(ok) >= 2:
        ag = agreement(ok, tol)
        if not ag["agree"]:
            return "unresolved", f"physical disagreement between ok runs (max relative difference {ag['max_rel']:.3%} > {tol:.0%})"
    if ok:
        others = {v: p["status"] for v, p in got.items() if v not in ok}
        extra = f"; not ok: {others}" if others else ""
        extra += f"; no result: {missing}" if missing else ""
        return "recovered-solver-sensitive", f"physical settled landing in {sorted(ok)}{extra} (existence only; cause of the original artifact not established)"
    sts = {p["status"] for p in got.values()}
    if sts == {"non-physical-branch"}:
        return "reproduced-non-physical", "non-physical-branch in every run"
    if "non-physical-branch" not in sts and "ok" not in sts:
        return "physical-failure", f"physical landing failing the unchanged settling/state checks ({', '.join(sorted(sts))}) in every run"
    return "unresolved", f"mixed non-ok statuses across runs: {', '.join(f'{v}={p['status']}' for v, p in sorted(got.items()))}"


def compare(
    per: dict[str, dict],
    original: dict | None,
    man: dict,
    names: list[str] | None = None,
    *,
    baseline_name: str = "baseline",
    fresh_names: list[str] | None = None,
    prior_classes: dict[str, dict] | None = None,
) -> dict:
    """Per-corner table + exclusion classification.  per: variant -> {"points": {cid: point}}; original: cid -> point."""
    tol = sens(man)["comparison_criterion"]["agreement_rel_tol"]
    names = list(names) if names is not None else variant_names(man)
    fresh = list(fresh_names) if fresh_names is not None else None
    rows, classes, new_fail = [], {}, []
    fresh_classes: dict[str, dict] = {}
    fresh_new_fail: list[dict] = []
    for p, t, v in rc.grid(man):
        cid = rc.corner_id(p, t, v)
        runs = {n: per[n]["points"].get(cid) for n in names}
        orig = (original or {}).get(cid)
        cur = {n: runs[n]["i_total_a"] for n in names if usable(runs[n])}
        ag = agreement(cur, tol)
        orig_excl = bool(orig) and orig["status"] != "ok"
        row = {"id": cid, "original_status": orig["status"] if orig else None, "original_i_a": orig.get("i_total_a") if orig else None,
               "original_excluded": orig_excl,
               "runs": {n: {"status": (runs[n] or {}).get("status", "no-result"), "i_a": (runs[n] or {}).get("i_total_a"), "invalid_input": bool((runs[n] or {}).get("invalid_input")),
                            "reason": "; ".join((runs[n] or {}).get("nonphysical_reasons", []) + (runs[n] or {}).get("unsettled_reasons", []) + ([runs[n]["reason"]] if (runs[n] or {}).get("reason") else []))}
                        for n in names},
               "agreement": ag}
        if fresh is not None:
            fcur = {n: runs[n]["i_total_a"] for n in fresh if usable(runs[n])}
            row["fresh_agreement"] = agreement(fcur, tol)
        if baseline_name in cur and orig and usable(orig):
            row["baseline_vs_original_rel"] = rel_diff(cur[baseline_name], orig["i_total_a"])
        for n in names:
            if n != baseline_name and n in cur and baseline_name in cur:
                row.setdefault("vs_baseline_rel", {})[n] = rel_diff(cur[n], cur[baseline_name])
        if orig and orig["status"] == "ok":
            bad = {n: row["runs"][n]["status"] for n in names if not usable(runs[n])}
            if bad:
                new_fail.append({"id": cid, "runs": bad})
            row["newly_failing_in"] = sorted(bad)
            if fresh is not None:
                fbad = {n: row["runs"][n]["status"] for n in fresh if not usable(runs[n])}
                if fbad:
                    fresh_new_fail.append({"id": cid, "runs": fbad})
                row["fresh_newly_failing_in"] = sorted(fbad)
        if orig_excl:
            cls, why = classify_exclusion(runs, tol)
            entry = {"class": cls, "why": why}
            if prior_classes and cid in prior_classes:
                entry["prior_class"] = prior_classes[cid].get("class")
            classes[cid] = entry
            row["classification"] = cls
            if fresh is not None:
                fcls, fwhy = classify_exclusion({n: runs[n] for n in fresh}, tol)
                fresh_classes[cid] = {"class": fcls, "why": fwhy}
                row["fresh_classification"] = fcls
        rows.append(row)
    nom_row = next((r for r in rows if r["id"] == NOMINAL_CID), None)
    nominal = None
    if nom_row is not None:
        nominal = {
            "id": NOMINAL_CID,
            "original_status": nom_row["original_status"],
            "original_i_a": nom_row["original_i_a"],
            "prior_class": (prior_classes or {}).get(NOMINAL_CID, {}).get("class"),
            "runs": nom_row["runs"],
            "agreement": nom_row["agreement"],
            "classification": nom_row.get("classification"),
            "why": classes.get(NOMINAL_CID, {}).get("why"),
        }
        if fresh is not None:
            nominal["fresh_agreement"] = nom_row.get("fresh_agreement")
            nominal["fresh_classification"] = nom_row.get("fresh_classification")
            nominal["fresh_why"] = fresh_classes.get(NOMINAL_CID, {}).get("why")
    out = {
        "tolerance": tol,
        "rows": rows,
        "classes": classes,
        "newly_failing": new_fail,
        "nominal": nominal,
        "summary": summarize(rows, per, names, classes, fresh_names=fresh, fresh_classes=fresh_classes if fresh is not None else None),
    }
    if fresh is not None:
        out["fresh_classes"] = fresh_classes
        out["fresh_newly_failing"] = fresh_new_fail
        out["summary"]["fresh_reconciliation"] = reconcile(rows, fresh, man)
    return out


def summarize(
    rows: list[dict],
    per: dict,
    names: list[str],
    classes: dict,
    *,
    fresh_names: list[str] | None = None,
    fresh_classes: dict | None = None,
) -> dict:
    out: dict = {"per_variant_counts": {}, "classes": {}}
    for n in names:
        c: dict[str, int] = {}
        for r in rows:
            c[r["runs"][n]["status"]] = c.get(r["runs"][n]["status"], 0) + 1
        out["per_variant_counts"][n] = c
    for v in classes.values():
        out["classes"][v["class"]] = out["classes"].get(v["class"], 0) + 1
    multi = [r for r in rows if r["agreement"]["n_ok"] >= 2]
    out["corners_with_ge2_ok"] = len(multi)
    out["corners_agree"] = sum(1 for r in multi if r["agreement"]["agree"])
    out["corners_disagree"] = [r["id"] for r in multi if not r["agreement"]["agree"]]
    out["corners_all_variants_ok"] = sum(1 for r in rows if r["agreement"]["n_ok"] == len(names))
    out["status_differs_between_runs"] = [r["id"] for r in rows if len({r["runs"][n]["status"] for n in names}) > 1]
    if fresh_names is not None:
        fmulti = [r for r in rows if r["fresh_agreement"]["n_ok"] >= 2]
        out["fresh_corners_with_ge2_ok"] = len(fmulti)
        out["fresh_corners_agree"] = sum(1 for r in fmulti if r["fresh_agreement"]["agree"])
        out["fresh_corners_disagree"] = [r["id"] for r in fmulti if not r["fresh_agreement"]["agree"]]
        out["fresh_corners_all_ok"] = sum(1 for r in rows if r["fresh_agreement"]["n_ok"] == len(fresh_names))
        out["fresh_status_differs"] = [r["id"] for r in rows if len({r["runs"][n]["status"] for n in fresh_names}) > 1]
        out["fresh_ok_set_differs_at"] = [
            r["id"] for r in rows if 0 < r["fresh_agreement"]["n_ok"] < len(fresh_names)
        ]
        out["fresh_onset"] = onset_summary(per, fresh_names, [r["id"] for r in rows])
        out["fresh_maximum"] = None
        complete_and_agree = out["fresh_corners_all_ok"] == out["fresh_corners_agree"] == len(rows)
        if rows and len(fresh_names) >= 2 and complete_and_agree:
            current, cid, variant = max(
                (r["runs"][n]["i_a"], r["id"], n) for r in rows for n in fresh_names
            )
            out["fresh_maximum"] = {"variant": variant, "corner_id": cid, "i_total_a": current}
        if fresh_classes is not None:
            fc: dict[str, int] = {}
            for v in fresh_classes.values():
                fc[v["class"]] = fc.get(v["class"], 0) + 1
            out["fresh_classes"] = fc
    return out


# --------------------------------------------------------------------------
# run / record
# --------------------------------------------------------------------------


def head_for_run(run_dir: Path, pdk) -> str:
    return rc.tb_netlist_head(STATE, run_dir, pdk)


def _read_request_capacity_wait(d: Path) -> float | None:
    rf = d / "request.json"
    if not rf.is_file():
        return None
    try:
        request = json.loads(rf.read_text())
        batch = request.get("batch") if isinstance(request, dict) else None
        return batch.get("capacity_wait_s") if isinstance(batch, dict) else None
    except (ValueError, OSError):
        return None


def load_control_record(
    control_path: Path,
    man: dict,
    *,
    prefix: str = "",
    only: list[str] | None = None,
) -> tuple[dict[str, dict], dict[str, dict], dict[str, str | None], dict]:
    """Load committed control variants from an earlier solver-sensitivity record, joined by corner ID.

    Verifies that every loaded control variant carries all 45 corner IDs of the grid.
    Returns ``(per_ctrl, sources, options, ctrl_summary)``.
    """
    ctrl = json.loads(control_path.read_text())
    expected = {rc.corner_id(p, t, v) for p, t, v in rc.grid(man)}
    want = list(only) if only else list(ctrl["variants"])
    rel = str(control_path.resolve().relative_to(rc.REPO_ROOT.resolve())) if control_path.resolve().is_relative_to(rc.REPO_ROOT.resolve()) else str(control_path)
    per_ctrl: dict[str, dict] = {}
    sources: dict[str, dict] = {}
    options: dict[str, str | None] = {}
    ctrl_hashes = (ctrl.get("provenance") or {}).get("hashes") or {}
    for orig_name in want:
        if orig_name not in ctrl["points"]:
            raise SystemExit(f"control record {rel} has no variant {orig_name!r}")
        pts = ctrl["points"][orig_name]
        got = set(pts)
        if got != expected:
            missing = sorted(expected - got)
            extra = sorted(got - expected)
            raise SystemExit(f"control record {rel} variant {orig_name!r} corner-ID mismatch (missing={missing[:5]}, extra={extra[:5]})")
        key = f"{prefix}{orig_name}"
        per_ctrl[key] = {"requests": copy.deepcopy(ctrl["requests"][orig_name]), "points": copy.deepcopy(pts)}
        source = (ctrl.get("variant_sources") or {}).get(orig_name) or {}
        v_hashes = {}
        for hk, hv in (source.get("hashes") or ctrl_hashes).items():
            if hk == orig_name:
                v_hashes[key] = hv
            elif hk.startswith(orig_name + "/"):
                v_hashes[f"{key}/{hk[len(orig_name) + 1:]}"] = hv
        sources[key] = {
            "kind": "control-record",
            "source_variant": orig_name,
            "record_id": ctrl["record_id"],
            "record_path": rel,
            "dut_sha256": (ctrl.get("provenance") or {}).get("dut_sha256"),
            "hashes": v_hashes,
        }
        if source.get("kind") == "control-record":
            # A joined E12 column in E12b retains its original DUT and source record.
            sources[key] = {**source, "hashes": v_hashes}
        options[key] = (ctrl.get("variant_options") or {}).get(orig_name)
    pdk_block = ctrl.get("pdk") or {}
    ctrl_pdk_commit = pdk_block.get("pinned_commit") or pdk_block.get("installed_commit") or pdk_block.get("open_pdks_commit") or "unknown"
    ctrl_ngspice = (ctrl.get("tools") or {}).get("fleet_ngspice")
    if not ctrl_ngspice:
        ng_vals = sorted({p.get("ngspice") for v in want for p in ctrl["points"][v].values() if p.get("ngspice")})
        ctrl_ngspice = ", ".join(ng_vals) if ng_vals else "unknown"
    ctrl_summary = {
        "record_id": ctrl["record_id"],
        "record_path": rel,
        "dut_sha256": (ctrl.get("provenance") or {}).get("dut_sha256"),
        "pdk_commit": ctrl_pdk_commit,
        "fleet_ngspice": ctrl_ngspice,
        "pdk": pdk_block,
        "tools": ctrl.get("tools"),
        "git": ctrl.get("git"),
        "prior_classes": (ctrl.get("comparison") or {}).get("classes") or {},
        "loaded_variants": {f"{prefix}{v}": v for v in want},
    }
    return per_ctrl, sources, options, ctrl_summary


def verify_waveform_sign_units(run_dir: Path, variant: str, man: dict, *, corner_id: str | None = None) -> dict | None:
    """Independently integrate ``-i(BVDD)`` over the trailing window on one returned waveform.

    Checks sign and units directly from the raw waveform file: trapezoid time-weighted mean of
    ``-i(bvdd)`` over ``trail_window_s`` vs ``iq_checker.grade`` (A), rendered ``uA = A * 1e6``,
    and the klt envelope's ``iq_trail_neg`` (which averages ``i(bvdd)`` with the opposite sign).
    Prefers an ``ok`` waveform (and ``tt_27c_3.30v`` when available).
    """
    rate_tag = variant_tag(man, variant)
    tw = man["measurement"]["trail_window_s"]
    split_dirs = [run_dir / variant / f"split-{pr}" for pr in (forced_processes(man, variant) or man["corners"]["process"])]
    # Use the same attempt as analyze_variant when a whole-grid run was retried in splits.
    rep_dirs = [d / STATE / rate_tag for d in split_dirs if d.is_dir()] or [run_dir / variant / STATE / rate_tag]
    candidates: list[tuple[int, str, float, Path, float | None]] = []
    for d in rep_dirs:
        rep, _ = sim_common.load_request_report(d, run_dir, rc.REPO_ROOT)
        if rep is None:
            continue
        for c in rep["corners"]:
            art = c.get("artifacts") or {}
            wp = Path(art["waveform"]) if art.get("waveform") else None
            is_raw = False
            if wp is None or not wp.is_file():
                # a rawfile klt refused to convert (waveform_max_bytes) is the only waveform such a corner has: it is
                # checked from the rawfile itself, never skipped (a maximum graded from it needs its own check)
                wp = Path(art["raw"]) if art.get("raw") else None
                if wp is None or not wp.is_file():
                    continue
                is_raw = True
            cid = rc.corner_id(c["process"], c["temperature_c"], c["supply_v"]["vset"])
            if corner_id is not None and cid != corner_id:
                continue
            vf = c["supply_v"]["vset"]
            iq_meas = next((m.get("value") for m in c.get("measurements", []) if m.get("name") == "iq_trail_neg"), None)
            prio = (0 if cid == NOMINAL_CID else 1) + (2 if is_raw else 0)  # a streamed rawfile is the slower read: after waveforms
            candidates.append((prio, cid, vf, wp, iq_meas, is_raw, d))
    best_non_ok = None
    for _, cid, vf, wp, iq_meas, is_raw, d in sorted(candidates, key=lambda x: (x[0], x[1])):
        if is_raw:
            try:
                g = rc.grade_raw_cached(wp, d.parent / "grade-cache", cid, STATE, vf, man)
                g.pop("_reduced", None)
            except (ValueError, OSError, EOFError):
                continue
            if g.get("status") == "nonconverged" or g.get("invalid_input"):
                continue
            # independent of the grader's accumulators: a plain trapezoid of -i(BVDD) over the trailing window
            try:
                names, _ = sim_common.raw_header(wp)
                if qc.TOTAL_VEC not in names:
                    continue
                col = names.index(qc.TOTAL_VEC)
                pairs = [(row[0], -row[1]) for n, vals in sim_common.iter_raw_batches(wp, columns=[col])
                         for row in (vals[k * 2:k * 2 + 2] for k in range(n)) if tw[0] <= row[0] <= tw[1]]
            except (ValueError, OSError, EOFError):
                continue
        else:
            try:
                wave = qc.load_wave(wp)
            except (ValueError, OSError, EOFError):
                continue
            g = qc.grade(wave, STATE, vf, man)
            if g.get("status") == "nonconverged" or g.get("invalid_input"):
                continue
            pairs = [(ti, -ii) for ti, ii in zip(wave["time"], wave[qc.TOTAL_VEC]) if tw[0] <= ti <= tw[1]]
        if len(pairs) < 2:
            continue
        area = sum((pairs[i + 1][0] - pairs[i][0]) * (pairs[i + 1][1] + pairs[i][1]) / 2.0 for i in range(len(pairs) - 1))
        indep_a = area / (pairs[-1][0] - pairs[0][0])
        checker_a = g["i_total_a"]
        rec_out = {
            "variant": variant,
            "corner_id": cid,
            "source": "rawfile" if is_raw else "waveform",
            "status": g["status"],
            "window_s": list(tw),
            "samples": len(pairs),
            "independent_neg_ibvdd_mean_a": indep_a,
            "checker_i_total_a": checker_a,
            "abs_diff_a": abs(indep_a - checker_a),
            "rendered_ua": f_ua(checker_a),
            "rendered_ua_value": round(checker_a * 1e6, 3),
            "envelope_iq_trail_neg_a": iq_meas,
            "envelope_sign_opposite": (iq_meas is not None and ((iq_meas < 0 < indep_a) or (indep_a < 0 < iq_meas))),
            "envelope_negated_rel_diff": (abs((-iq_meas) - indep_a) / abs(indep_a)) if (iq_meas is not None and indep_a) else None,
        }
        if g["status"] == "ok":
            return rec_out
        if best_non_ok is None:
            best_non_ok = rec_out
    return best_non_ok


def request_key(variant: str, process: str | None) -> str:
    return variant if process is None else f"{variant}/split-{process}"


def request_hash(request: dict) -> str:
    return sha256(json.dumps(request, indent=2, sort_keys=True))


def variant_hashes(meta: dict, variant: str) -> dict:
    return {k: v for k, v in (meta.get("hashes") or {}).items() if k == variant or k.startswith(variant + "/")}


def submitted_manifest(run_dir: Path, meta: dict) -> str:
    """Recover the exact grading manifest, including for runs predating the snapshot."""
    expected = meta["manifest_sha256"]
    snapshot = run_dir / "experiment.json"
    for path in (snapshot, rc.MANIFEST):
        if path.is_file():
            manifest = path.read_text()
            if sha256(manifest) == expected:
                return manifest
    revision = meta["git"]["sha"]
    blob = subprocess.run(["git", "cat-file", "blob", f"{revision}:sim/iq-top/experiment.json"],
                          cwd=rc.REPO_ROOT, capture_output=True, text=True)
    if blob.returncode == 0 and sha256(blob.stdout) == expected:
        return blob.stdout
    raise SystemExit(f"Cannot grade this run: restore the submitted experiment.json (sha256 {expected}) to {snapshot}")


def retained_hashes(meta: dict, variant: str) -> dict:
    """The deck/request hashes a run holds for ``variant``: those of the splits it collected (`hashes`) and the inputs
    of the splits it only expects (`expected_hashes`, e.g. a partial assembled run's uncollected splits)."""
    held = {**(meta.get("expected_hashes") or {}), **(meta.get("hashes") or {})}
    return {k: v for k, v in held.items() if k == variant or k.startswith(variant + "/")}


def selected_keys(meta: dict) -> set[str]:
    """The requests a run was submitted or assembled FOR (its original selection), independent of the inputs it retains.

    A partial assembly retains the hashes of the splits it left out (to validate a later import), so `retained_hashes`
    cannot say which splits a retry may submit.  Runs predating `submission_keys` fall back to what they held: an
    assembled run's collected splits, any other run's collected and planned ones."""
    if meta.get("submission_keys") is not None:
        return set(meta["submission_keys"])
    held = meta.get("hashes") or {}
    return set(held) if meta.get("assembled") else {*held, *(meta.get("expected_hashes") or {})}


def check_retry_inputs(meta: dict, decks: dict[str, str], man: dict, wait_now: int | None = None,
                       keys: set[str] | None = None) -> None:
    """Check all original inputs before changing any hash or submitting any retry.

    A retry may split a whole grid or change the fleet wait. Recreate each saved request
    with its original process axis and a recorded wait to compare the simulation inputs.
    ``keys`` names the requests being retried: an assembled run is checked per selected split against that split's own
    retained hashes (including one only in `expected_hashes`), whatever wait the run's other splits were made with.
    """
    if sha256(rc.dut_source_text()) != meta["dut_sha256"]:
        raise SystemExit("retry DUT differs from the original campaign")
    waits = {meta.get("capacity_wait_s", 0)}
    waits.update(r["capacity_wait_s"] for r in meta.get("retries", []))
    assembled = bool(meta.get("assembled"))
    for n, deck in decks.items():
        saved = retained_hashes(meta, n)
        if {h["deck_sha256"] for h in saved.values()} != {sha256(deck)}:
            raise SystemExit(f"{n}: regenerated deck does not match the original campaign")
        for key, h in saved.items():
            if assembled and keys is not None and key not in keys:
                continue  # an assembled run's unselected splits are not submitted
            proc = None if key == n else key.removeprefix(f"{n}/split-")
            if assembled:
                # replayed against its recorded request hashes (`expected_hashes`): the selected split is retried with
                # exactly the request it recorded -- a retry at another wait would store a job under a request the
                # replay cannot validate, and a split whose recorded wait is not the run's campaign-wide one must work
                if request_hash(build_variant_request(man, wait_now, proc, n)) != h["request_sha256"]:
                    raise SystemExit(f"{key}: --wait-for-capacity {wait_now} (or the regenerated request) differs from the request "
                                     "this assembled split recorded; retry with the recorded wait")
                continue
            if not any(request_hash(build_variant_request(man, wait, proc, n)) == h["request_sha256"] for wait in waits):
                raise SystemExit(f"{key}: regenerated request does not match the original campaign")


def physical_start_control(man: dict) -> dict:
    spec = sens(man)["variants"][PHYSICAL_START]
    control = json.loads((rc.REPO_ROOT / spec["control_record"]).read_text())
    folder = rc.REPO_ROOT / control["links"]["netlist_snapshots"]
    original = json.loads((folder / "experiment.json").read_text())
    if man["measurement"] != original["measurement"] or man["corners"] != original["corners"]:
        raise SystemExit("physical-start requires the E12c grid and measurement definitions")
    return control


def verify_physical_start_inputs(deck: str, request: dict, process: str, man: dict, control: dict,
                                variant: str = PHYSICAL_START) -> None:
    """Compare submitted bytes and request fields directly with the archived Gear split of the same process.

    With the variant's declared changes undone (its options line restored to the testbench's, its ramp rate
    to the manifest's) and its `.ic` card removed, the deck must be the archived E12c Gear split byte for byte.
    A grid setting's request is that split's own request; a diagnostic's is the one its declaration builds.
    """
    spec = variant_spec(man, variant)
    hashes = control["provenance"]["hashes"][request_key("baseline", process)]
    ic = spec["initial_conditions"]
    anchor = sens(man)["options_line_in_testbench"] + "\n"
    opts = spec["options"]
    rate = spec.get("rate_v_per_s")
    declared = "its declared .ic card" + (", options line" if opts else "") + (" and ramp rate" if rate else "")
    block = (f".options {opts}\n" if opts else anchor) + ic + "\n"
    if deck.count(block) != 1:
        raise ValueError(f"deck must carry {declared} once, in that order")
    undone = deck.replace(block, anchor, 1)
    if rate is not None:
        changed = f".param rate={rate:g}\n"
        if undone.count(changed) != 1:
            raise ValueError("deck must carry its declared ramp rate once")
        undone = undone.replace(changed, f".param rate={man['measurement']['rate_v_per_s']:g}\n", 1)
    if sha256(undone) != hashes["deck_sha256"]:
        raise ValueError(f"deck must match E12c Gear apart from {declared}")
    folder = rc.REPO_ROOT / control["links"]["netlist_snapshots"]
    baseline = json.loads((folder / f"baseline.split-{process}.request.json").read_text())
    if request_hash(baseline) != hashes["request_sha256"]:
        raise ValueError("E12c split request hash mismatch")
    if variant == PHYSICAL_START:
        baseline["corners"]["temperature_c"] = spec["temperature_c_by_process"][process]
    if is_diagnostic(man, variant):
        if request != build_variant_request(man, 600, process, variant):
            raise ValueError("request must match the diagnostic's declared corners, analysis, saved vectors and 600 s capacity wait")
    elif request != baseline:
        raise ValueError("request must match the E12c Gear split apart from the selected temperatures")


def input_errors_by_request(run_dir: Path, meta: dict, man: dict, per_fresh: dict) -> dict[str, list[str]]:
    """Verify the inputs behind the grades, including split runs made by older drivers."""
    errors = {}
    common_decks = set()
    baseline_option = sens(man)["options_line_in_testbench"]
    control = physical_start_control(man) if any(variant_ic(man, n) for n in per_fresh) else None
    for n, result in per_fresh.items():
        saved = variant_hashes(meta, n)
        if len({h["deck_sha256"] for h in saved.values()}) > 1:
            errors.setdefault(n, []).append(f"{n} has multiple recorded deck hashes")
        opts = sens(man)["variants"][n]["options"]
        option_line = "\n" + (f".options {opts}" if opts else baseline_option) + "\n"
        tag = variant_tag(man, n)
        forced = forced_processes(man, n)
        requests = result["requests"]
        for proc, report in requests.get("split_by_process", {None: requests}).items():
            key = request_key(n, proc)
            d = run_dir / key / STATE / tag
            if "corner_count" not in report and (n != PHYSICAL_START or not d.exists()):  # analyze_state found no gradeable report
                continue
            try:
                deck = (d / "netlist.spice").read_text()
                request = json.loads((d / "request.json").read_text())
            except (ValueError, OSError):
                errors.setdefault(key, []).append(f"{key} is missing readable deck or request evidence")
                continue
            if saved.get(key) != {"deck_sha256": sha256(deck), "request_sha256": request_hash(request)}:
                errors.setdefault(key, []).append(f"{key} inputs differ from the recorded hashes")
            if control is not None and variant_ic(man, n):
                try:
                    verify_physical_start_inputs(deck, request, proc, man, control, n)
                except ValueError as exc:
                    errors.setdefault(key, []).append(f"{key}: {exc}")
                if not is_diagnostic(man, n) and deck.count(option_line) == 1:
                    common_decks.add(sha256(deck.replace(option_line, f"\n{baseline_option}\n", 1)))
                continue
            if request != build_variant_request(man, report.get("capacity_wait_s", 0), proc, n):
                errors.setdefault(key, []).append(f"{key} request differs from the declared simulation inputs")
            if deck.count(option_line) != 1:
                errors.setdefault(key, []).append(f"{key} lacks the declared solver option")
            else:
                common_decks.add(sha256(deck.replace(option_line, f"\n{baseline_option}\n", 1)))
    if len(common_decks) > 1:
        errors.setdefault("campaign", []).append("Fresh decks differ beyond the declared solver option")
    return errors


def record_input_errors(run_dir: Path, meta: dict, man: dict, per_fresh: dict) -> list[str]:
    by_request = input_errors_by_request(run_dir, meta, man, per_fresh)
    return [message for messages in by_request.values() for message in messages]


def cmd_run(args) -> int:
    """Submit (or, with ``--retry-failed``, re-submit) a campaign's requests.

    The campaign's run directory is owned (``sim_common.run_lock``) from work selection through the publication of
    ``run.json``: an overlapping `run --retry-failed` on the same run ID would otherwise read the same metadata and the
    later write would drop what the earlier one recorded.  The lock is an OS `flock`, so it dies with its holder."""
    with contextlib.ExitStack() as locks:
        return _run(args, locks)


def _run(args, locks: contextlib.ExitStack) -> int:
    if args.retry_failed and not args.run_id:
        raise SystemExit("--retry-failed continues an existing run: pass --run-id <the run to retry>")
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    manifest = rc.MANIFEST.read_text()
    man = json.loads(manifest)
    pdk = cr.resolve_pdk(cr.load_pin())
    gi = cr.git_state()
    sim_common.refuse_unsubmittable(gi, args.allow_dirty)
    if subprocess.run(["git", "rev-parse", "--verify", "--quiet", gi["sha"] + "^{commit}"], capture_output=True, cwd=rc.REPO_ROOT).returncode != 0:
        raise SystemExit(f"source revision {gi['sha']} does not resolve")
    def pick_dut() -> dict:
        # A retry continues the run's own DUT: default to the recorded revision (hash and request checks stay).
        if args.retry_failed:
            saved = json.loads((BUILD / args.run_id / "run.json").read_text()) if (BUILD / args.run_id / "run.json").is_file() else {}
            if saved and not saved.get("dut_source") and saved.get("dut_sha256"):
                # older run: it recorded the submitted DUT's hash (not a revision); the hash must be reproduced
                return rc.select_dut(args.dut_revision, args.dut_sha256 or saved["dut_sha256"])
            return rc.select_dut_for_run(BUILD / args.run_id, args.dut_revision, args.dut_sha256, "retry")
        return rc.select_dut(args.dut_revision, args.dut_sha256)

    pick_dut()  # validate before the run ID is reserved
    run_id, run_dir, now = sim_common.open_run(
        BUILD, args.run_id, gi["sha"], reuse="require" if args.retry_failed else None)
    try:
        locks.enter_context(sim_common.run_lock(run_dir))  # before run.json is read for the retry selection
    except sim_common.SubmitInFlight as err:
        raise SystemExit(f"{run_dir.name}: {err}; nothing was changed") from None
    dut_source = pick_dut()
    meta_path = run_dir / "run.json"
    previous = json.loads(meta_path.read_text()) if args.retry_failed else {}
    names = args.variant or previous.get("variants") or sens(man)["default_variants"]
    if PHYSICAL_START in names or PHYSICAL_START in previous.get("variants", []):
        if names != [PHYSICAL_START] or (previous and previous["variants"] != names):
            raise SystemExit("use a separate run ID for the physical-start diagnostic")
        if args.wait_for_capacity != 600:
            raise SystemExit("physical-start requires --wait-for-capacity 600 on every submit")
    for n in names:
        if n not in sens(man)["variants"]:
            raise SystemExit(f"unknown solver variant {n!r}")
    work: dict[tuple[str, str | None], dict] = {}
    for n in names:
        if args.retry_failed \
                and (previous.get("submission_keys") is not None or previous.get("assembled")) \
                and not any(k == n or k.startswith(f"{n}/") for k in selected_keys(previous)):
            continue  # a variant the run was never submitted or assembled for (a partial assembly lists every variant);
            # an explicit --variant narrows the saved selection, it does not extend it
        # A whole-grid campaign can have been converted to splits for just this variant.
        saved_processes = [key.removeprefix(f"{n}/split-") for key in selected_keys(previous)
                           if key != n and key.startswith(f"{n}/split-")]
        # The original whole-grid key stays in the saved selection after a first conversion, so an explicit
        # --split-process may keep converting the remaining requested processes in stages.
        whole_grid_saved = args.retry_failed and n in selected_keys(previous)
        if args.split_process and (whole_grid_saved or not (args.retry_failed and saved_processes)):
            processes = args.process or man["corners"]["process"]  # intentional whole-grid conversion
        elif args.retry_failed and saved_processes:
            # --process narrows the saved (variant, process) pairs; it never adds a split the run was not made for
            processes = [p for p in saved_processes if not args.process or p in args.process]
        elif saved_processes or previous.get("split_process"):
            processes = args.process or saved_processes or man["corners"]["process"]
        elif args.process:
            raise SystemExit("--process requires a process-split campaign or --split-process")
        else:
            processes = [None]
        forced = forced_processes(man, n)
        if forced is not None:
            processes = [p for p in forced if not args.process or p in args.process]
        elif variant_ic(man, n):
            if processes == [None]:
                raise SystemExit(f"{n} is checked against the archived E12c Gear process splits: pass --split-process")
            if args.wait_for_capacity != 600:
                raise SystemExit(f"{n} requires --wait-for-capacity 600 on every submit")
        vtag = variant_tag(man, n)
        for pr in processes:
            key = request_key(n, pr)
            if args.retry_failed and sim_common.report_usable(run_dir / key / STATE / vtag / "report.json",
                                                              require_corner_result=True):
                continue
            work[n, pr] = build_variant_request(man, args.wait_for_capacity, pr, n)
    if args.retry_failed:
        sim_common.say(f"retrying {len(work)} request(s) without a usable report, capacity_wait_s={args.wait_for_capacity}")
        if not work:
            return 0
    head = head_for_run(run_dir / "retry" if args.retry_failed else run_dir, pdk)
    work_variants = {n for n, _ in work}
    decks = {n: build_variant_netlist(head, n, man) for n in work_variants}
    control = None
    for n in sorted(work_variants):
        if variant_ic(man, n):
            control = control or physical_start_control(man)
            for (vn, pr), request in work.items():
                if vn == n:
                    verify_physical_start_inputs(decks[n], request, pr, man, control, n)
    if args.retry_failed:
        check_retry_inputs(previous, decks, man, args.wait_for_capacity, {request_key(n, pr) for n, pr in work})
    meta = previous if args.retry_failed else {
        "run_id": run_id, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "variants": names, "capacity_wait_s": args.wait_for_capacity,
        "split_process": args.split_process, "klt_client": sim_common.klt_version(),
        "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"), "git": gi, "dut_sha256": sha256(rc.dut_source_text()), "dut_source": dut_source,
        "testbench_sha256": sha256((rc.HERE / "testbench" / "tb_temp_por_iq_total.sch").read_text()), "manifest_sha256": sha256(manifest),
        "variant_rates": {n: variant_rate(man, n) for n in names}}
    meta.setdefault("variant_rates", {}).update({n: variant_rate(man, n) for n in names})
    if not args.retry_failed:
        (run_dir / "experiment.json").write_text(manifest)
    # A request is recorded as submitted only once its split's submit lock is held (`on_locked`): a retry that cannot get
    # the lock changes nothing in that split, so neither its planned hashes nor its submission time may describe it.
    # The retry entry itself is written up front (history, and the marker an interrupted retry leaves), naming only the
    # requests that acquired their lock; a refused one is listed under `refused`.
    meta_lock = threading.Lock()
    retry = None
    if args.retry_failed:
        retry = {"at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "capacity_wait_s": args.wait_for_capacity,
                 "split_process": any(pr is not None for _, pr in work), "processes": [], "keys": []}
        retries = meta.setdefault("retries", [])
        retry_index = len(retries)
        retries.append(retry)
    # The inputs every selected request is expected to carry are persisted BEFORE fan-out (`expected_hashes`, beside the
    # `hashes` of the requests that actually ran): an interrupted run leaves its never-submitted splits -- explicit
    # process subsets included -- recoverable by `--retry-failed`, which reads its selection and deck check from them.
    # A key already held (collected, or expected by an earlier run) keeps its entry, so a retry that cannot get its split
    # lock changes nothing for that split.
    held = {**(meta.get("expected_hashes") or {}), **(meta.get("hashes") or {})}
    planned = {request_key(n, pr): {"deck_sha256": sha256(decks[n]), "request_sha256": request_hash(req)}
               for (n, pr), req in work.items() if request_key(n, pr) not in held}
    if planned:
        meta["expected_hashes"] = {**(meta.get("expected_hashes") or {}), **planned}
    meta["submission_keys"] = sorted(selected_keys(meta) | {request_key(n, pr) for n, pr in work})
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")

    def record_submit(n, pr, key, req) -> None:
        # Staged: the change is applied to a copy, published atomically, and only then committed to the shared in-memory
        # `meta`.  A publication that fails (ENOSPC) makes this split's preparation roll back, so a sibling's later write must
        # never carry this split's hash, submission time or retry key (review of #711).
        def apply(m: dict, r: dict | None) -> None:
            m.setdefault("hashes", {})[key] = {"deck_sha256": sha256(decks[n]), "request_sha256": request_hash(req)}
            # the request that actually ran is the split's one authoritative declaration: the plan keeps only work that
            # never started, or a replay would find a retry at another wait contradicting its own planned hash
            m.setdefault("expected_hashes", {})[key] = m["hashes"][key]
            # this split's own submission time (its lock is held, the klt launch follows): never the campaign's or the
            # retry's shared start, which predates every later submit (review of #711)
            m.setdefault("submit_times", {})[key] = stamp
            if r is not None:
                r["keys"] = sorted({*r["keys"], key})
                r["processes"] = list(dict.fromkeys([*r["processes"], pr]))

        with meta_lock:
            stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            staged = copy.deepcopy(meta)
            apply(staged, staged["retries"][retry_index] if retry is not None else None)
            sim_common._write_atomic(meta_path, json.dumps(staged, indent=2) + "\n")
            apply(meta, retry)

    def one(item):
        n, pr = item
        key = request_key(n, pr)
        req = work[item]
        corners = req["corners"]
        npts = len(corners["process"]) * len(corners["temperature_c"]) * len(corners["supply_v"]["vset"])
        return sim_common.submit_request(f"{key}/{STATE}", variant_rate(man, n), run_dir, decks[n], req, f" [{key}]", npts,
                                         on_locked=lambda: record_submit(n, pr, key, req))

    results = sim_common.fan_out(one, work, args.jobs, label=lambda item: request_key(*item), tag="variant")
    meta = json.loads(meta_path.read_text())
    if args.retry_failed:
        meta["retries"][retry_index]["results"] = results
        refused = sorted(request_key(n, pr) for n, pr in work if request_key(n, pr) not in retry["keys"])
        if refused:
            meta["retries"][retry_index]["refused"] = refused
        asm = meta.get("assembled")
        if asm:
            # An assembled run's job map names the job each split was assembled from.  A retry replaced that split's current
            # outcome (the assembled job stays in its archived attempt), so the map follows what the split's directory now
            # holds: the job the retry got (its report's, else its launch receipt's), or none after a refusal -- never the
            # superseded job, and never its submission time.
            for (n, pr) in work:
                if request_key(n, pr) not in retry["keys"]:
                    continue  # its submit lock was refused: nothing in that split changed, the job map stays as it was
                _follow_retry_in_job_map(asm, run_dir, run_dir / request_key(n, pr) / STATE / variant_tag(man, n),
                                         request_key(n, pr), (meta.get("submit_times") or {}).get(request_key(n, pr)))
    else:
        meta["submit_results"] = results
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    print(f"raw outputs: {run_dir}")
    return 0


def _follow_retry_in_job_map(asm: dict, run_dir: Path, d: Path, key: str, retry_at: str | None) -> None:
    """Make an assembled run's job map name what split ``key``'s directory holds after a retry: the job the retry got
    (its report's, else its launch receipt's) with the retry's own submission time, or none after a refusal or a client
    timeout -- never the superseded job and never its submission time.  A job the directory still holds is the one
    already mapped (no submission happened, e.g. the submit lock was held) and keeps its time."""
    rep, _ = sim_common.load_request_report(d, run_dir, rc.REPO_ROOT)
    job = (((rep or {}).get("environment") or {}).get("remote") or {}).get("job_id") if rep else None
    job = job or (sim_common.launch_receipt(d) or {}).get("job_id")
    kept = job is not None and job == (asm.get("jobs") or {}).get(key)
    asm.setdefault("jobs", {})[key] = job
    asm.setdefault("submitted_utc", {})[key] = (asm.get("submitted_utc") or {}).get(key) if kept else (retry_at if job else None)
    if not kept:  # the job's source record cites the job it imported: a retry's job (or none) is in no committed record
        (asm.get("job_records") or {}).pop(key, None)


def reconcile_unfinished_retries(meta: dict, run_dir: Path) -> dict:
    """Finish, in memory, the job-map update of a retry whose driver stopped after the split's directory changed.

    A retry is written to `retries` before it submits and gets its `results` only after the batch, so one without
    `results` may have left the split holding a newer attempt than the job map names.  The map is then derived from the
    directory exactly as the batch would have, so the job and its submission time always come from the same attempt in
    the record and in every replay of the run directory."""
    asm = meta.get("assembled")
    if not asm:
        return meta
    unfinished = any("results" not in r for r in meta.get("retries") or [])
    if not unfinished and not asm.get("superseded"):
        return meta  # every retry finished its job-map update and no replacement is pending: nothing to derive
    man = json.loads(submitted_manifest(run_dir, meta))

    def split_dir(key: str) -> Path:
        return run_dir / key / STATE / split_tag(man, key.partition("/")[0])
    # An `assemble --add` interrupted before its replacement's receipt was durable leaves the job map naming the
    # replacement while the split still holds the superseded job's receipt.  The map follows the receipt, with that
    # job's own submission time (the pair `superseded` kept), exactly as `_splits_from_run` replays it.
    for key, old in sorted((asm.get("superseded") or {}).items()):
        d = split_dir(key)
        if not d.is_dir():
            continue
        rep, _ = sim_common.load_request_report(d, run_dir, rc.REPO_ROOT)
        held = ((((rep or {}).get("environment") or {}).get("remote") or {}).get("job_id")
                or (sim_common.launch_receipt(d) or {}).get("job_id"))
        if held and held == old.get("job_id"):
            if (asm.get("jobs") or {}).get(key) != held:
                asm["jobs"][key] = held
                asm.setdefault("submitted_utc", {})[key] = old.get("submitted_utc")
                jr = asm.setdefault("job_records", {})  # the superseded job's own source record goes back with it
                if old.get("record_id"):
                    jr[key] = old["record_id"]
                else:
                    jr.pop(key, None)
        elif (not held and (asm.get("jobs") or {}).get(key) == old.get("job_id")
              and any((d / n).is_file() for n in OUTCOME_FILES)):
            # A source with no job (a client timeout, a capacity refusal) replaced the job this split held: its worker
            # archived the job's receipt (history) and left the no-receipt outcome as the split's current one before the
            # parent saved its results.  The map follows the directory: no job, and no submission time.
            asm["jobs"][key] = None
            asm.setdefault("submitted_utc", {})[key] = None
            (asm.get("job_records") or {}).pop(key, None)
    if not unfinished:
        return meta
    latest: dict[str, dict] = {}
    for r in meta.get("retries") or []:
        for key in r.get("keys") or []:
            latest[key] = r
    for key, r in sorted(latest.items()):
        if "results" not in r and split_dir(key).is_dir():
            _follow_retry_in_job_map(asm, run_dir, split_dir(key), key, (meta.get("submit_times") or {}).get(key))
    return meta


def analyze_variant(n: str, run_dir: Path, man: dict, traces: dict, raw_check=None) -> dict:
    """Same grading as the original campaign: run_iq_campaign.analyze_state over this variant's subtree.

    If the variant was resubmitted split by MOS corner (``<variant>/split-<proc>/``), each split is
    graded with the same code and the points are merged back into the full 45-point grid; the earlier
    whole-grid attempt (if any) is kept in the request's ``failed_earlier_attempts``.  A variant with
    its own corner selection (the 18-ID diagnostic, a changed-stimulus run) returns those corners alone.
    """
    rate_tag = variant_tag(man, n)
    forced = forced_processes(man, n)
    subset = forced is not None or n == PHYSICAL_START
    initial_nodes = ic_nodes(man, n)
    windows = evidence_windows(man, n)
    pair = sens(man).get("physical_start_pair") or {}
    # the pair and its diagnostics date events, so they are held to the requested timestep
    resolution = variant_tmax(man, n) if n in [*pair.get("grid_variants", []), *pair.get("diagnostics", [])] else None
    splits = {pr: run_dir / n / f"split-{pr}" for pr in (forced or man["corners"]["process"]) if (run_dir / n / f"split-{pr}").is_dir()}
    tr = traces.setdefault(n, {})
    if not splits and not subset:
        res = rc.analyze_state(STATE, run_dir / n, man, tr, raw_check=raw_check, rate=variant_rate(man, n), dense=windows)
        cw = _read_request_capacity_wait(run_dir / n / STATE / rate_tag)
        if cw is not None:
            res["requests"]["capacity_wait_s"] = cw
        return res
    whole = rc.analyze_state(STATE, run_dir / n, man, {})
    wcw = _read_request_capacity_wait(run_dir / n / STATE / rate_tag)
    if wcw is not None:
        whole["requests"]["capacity_wait_s"] = wcw
    pts, reqs = {}, {}
    for pr in (forced or man["corners"]["process"]):
        if pr not in splits and not subset:
            continue
        sub = copy.deepcopy(man)
        sub["corners"]["process"] = [pr]
        if n == PHYSICAL_START:
            sub["corners"]["temperature_c"] = variant_spec(man, n)["temperature_c_by_process"][pr]
        elif forced is not None:
            sub["corners"]["temperature_c"] = variant_spec(man, n)["corners"]["temperature_c"]
            sub["corners"]["supply_v"] = variant_spec(man, n)["corners"]["supply_v"]
        split_dir = run_dir / n / f"split-{pr}"
        res = rc.analyze_state(STATE, split_dir, sub, tr, initial_nodes=initial_nodes, raw_check=raw_check, dense=windows,
                               rate=variant_rate(man, n), resolution_s=resolution)
        cw = _read_request_capacity_wait(split_dir / STATE / rate_tag)
        if cw is not None:
            res["requests"]["capacity_wait_s"] = cw
        pts.update(res["points"])
        reqs[pr] = res["requests"]
        # which occurrence each refusal is (this run, this split, its attempt number), so a replay of the record and a
        # replay of this run directory count one refusal once
        ids, cur = _occurrence_ids(split_dir / STATE / rate_tag, f"{_run_identity(run_dir)}/{n}/split-{pr}")
        if reqs[pr].get("failed_earlier_attempts"):
            reqs[pr]["failed_earlier_attempt_ids"] = ids
        if "outcome" in reqs[pr] or reqs[pr].get("state") == "interrupted":
            reqs[pr]["outcome_id"] = cur
    full = {}
    for p, t, v in rc.grid(man):
        cid = rc.corner_id(p, t, v)
        full[cid] = pts.get(cid) or {"id": cid, "process": p, "temperature_c": t, "supply_v": v, "status": "nonconverged", "reason": "NOT SUBMITTED in the split resubmission"}
    outcomes = {pr: r.get("outcome") for pr, r in reqs.items()}
    first_diag = next((p["diagnostics"][0] for p in whole["points"].values() if p.get("diagnostics")), "")
    whole["requests"]["first_attempt_diagnostic"] = first_diag
    req = {"split_by_process": reqs, "outcome": outcomes, "job_id": {pr: r.get("job_id") for pr, r in reqs.items()},
           "capacity_wait_s": {pr: r.get("capacity_wait_s") for pr, r in reqs.items()},
           "instance_type": sorted({r.get("instance_type") for r in reqs.values() if r.get("instance_type")}),
           "runner_klt_version": next((r.get("runner_klt_version") for r in reqs.values() if r.get("runner_klt_version")), None),
           "first_whole_grid_attempt": whole["requests"]}
    return {"requests": req, "points": pts if subset else full}


def runner_pdks(req: dict) -> list:
    """Every fleet job's runner-PDK stamp in ONE variant's request record.

    A variant resubmitted split by MOS corner is one fleet job per split (plus the earlier
    whole-grid attempt, which ran on its own machine), so a single stamp per variant would
    hide a split whose runners disagreed -- the shape issue #315 found in accuracy-MC.  The
    stamps themselves are read by `run_iq_campaign.analyze_state()` through
    `sim_common.runner_pdk()`; `None` here means that job never reached the fleet and is
    therefore not one of the jobs `sim_common.fleet_pdk_fields()` counts (issue #328).
    """
    if "split_by_process" in req:
        return [r.get("runner_pdk") for r in req["split_by_process"].values()] + \
               [(req.get("first_whole_grid_attempt") or {}).get("runner_pdk")]
    return [req.get("runner_pdk")]


def f_ua(x):
    return "-" if x is None else f"{x * 1e6:.3f}"


def _rel(x):
    return "-" if x is None else f"{x:.2e}"


def _si(x):
    return "-" if x is None else f"{x:.4g}"


def _render_onset(o: dict) -> list[str]:
    """One inspected landing's onset block as indented bullet lines."""
    L = []
    born = o["first_sample_out_of_bounds"]
    worst = o["first_sample_worst"]
    L.append(f"  - First stored sample (t = {o['first_sample_s']:g} s): "
             + (f"{len(born)} saved node(s) already out of bounds"
                + (f", worst `{worst['node']}` at {worst['v']:.4g} V" if worst else "")
                if born else "every saved node inside the bounds")
             + f"; `-i(BVDD)` there = {_si(o['first_sample_supply_current_a'])} A; sha256 `{o['first_sample_sha256']}`.")
    never = o["never_inside_bounds"]
    if never:
        L.append(f"  - Out of bounds in the trailing window and never inside during the run ({len(never)}): "
                 + ", ".join(f"`{x}`" for x in never) + ".")
    left = [x for x in o["trailing_out_of_bounds"] if x not in never]
    if left:
        L.append(f"  - Out of bounds in the trailing window after starting or returning inside ({len(left)}): "
                 + ", ".join(f"`{x}`" for x in left) + ".")
    first = o.get("first_exit")
    if first:
        L.append(f"  - Earliest final departure: `{first['node']}` at t = {first['t_s']:.4g} s ({first['v']:.4g} V).")
    return L


def _render_inspection(rec: dict) -> list[str]:
    """The nominal and original-maximum corners under each fresh setting, with their joined columns."""
    ins = rec["inspection"]
    L = ["## Inspected corners", ""]
    om = ins.get("original_maximum")
    if om:
        L.append(f"- Largest `ok` current of the original record: `{om['corner_id']}` ({f_ua(om['i_total_a'])} uA).")
    by_id = {r["id"]: r for r in rec["comparison"]["rows"]}
    for cid, per_n in ins["corners"].items():
        row = by_id.get(cid)
        if row:
            joined = "; ".join(f"`{n}` {row['runs'][n]['status']} {f_ua(row['runs'][n]['i_a'])}" for n in rec["variants"])
            L.append(f"- `{cid}`: original {row['original_status']} ({f_ua(row['original_i_a'])} uA); joined by corner ID: {joined}.")
        else:
            L.append(f"- `{cid}`: not in the comparison rows.")
    L.append("")
    for cid, per_n in ins["corners"].items():
        L += [f"**`{cid}`**", ""]
        for n, e in per_n.items():
            L.append(f"- `{n}`: `{e['status']}`, {f_ua(e['i_total_a'])} uA; window-to-window drift {_rel(e['drift_rel'])}, "
                     f"trailing pk-pk {_rel(e['pk_pk_rel'])}, VDD {_si(e['vdd_trail_v'])} V, RESETn {_si(e['resetn_trail_v'])} V.")
            for reason in e["nonphysical_reasons_head"]:
                L.append(f"  - non-physical: {reason}")
            if e["n_nonphysical_reasons"] > len(e["nonphysical_reasons_head"]):
                L.append(f"  - ... {e['n_nonphysical_reasons'] - len(e['nonphysical_reasons_head'])} more in the JSON twin.")
            for reason in e["unsettled_reasons"] or []:
                L.append(f"  - unsettled: {reason}")
            if e.get("onset"):
                L += _render_onset(e["onset"])
        L.append("")
    return L


def _variant_source_label(n: str, rec: dict) -> str:
    src = (rec.get("variant_sources") or {}).get(n)
    if not src:
        return "fleet run"
    if src.get("kind") == "control-record":
        return f"control `{src['record_id']}` ({src.get('source_variant', n)})"
    cw = src.get("capacity_wait_s")
    cw_txt = f", wait={cw:g}s" if cw is not None else ""
    rt = src.get("retries") or []
    if src.get("assembled_utc"):
        subs = ", ".join(f"{p}={t or 'submission time not recorded'}" for p, t in (src.get("split_submitted_utc") or {}).items())
        return (f"fleet run directory `{src.get('run_id', '-')}`{cw_txt}, assembled at {src['assembled_utc']} from jobs submitted earlier "
                f"(nothing was submitted by the assembly); split submissions: {subs or 'none recorded'}")
    rt_txt = (f", started {src.get('started_utc')}, then {len(rt)} later submit(s) into the same run directory at "
              + ", ".join(f"{r.get('at_utc')} (wait={r.get('capacity_wait_s')}, processes={r.get('processes')})" for r in rt)) if rt else ""
    return f"fleet run directory `{src.get('run_id', '-')}`{cw_txt}{rt_txt}"


def effective_options(override: str | None, manifest_sens: dict | None) -> str | None:
    """The `.options` a variant ran: its own override, else the testbench line the record's manifest
    declares (a baseline inherits it).  None when neither is recorded -- unknown, never assumed."""
    if override:
        return override
    line = ((manifest_sens or {}).get("options_line_in_testbench") or "").strip()
    return line[len(".options"):].strip() or None if line.startswith(".options") else None


def solver_settings_claim(supersedes: str | None, fresh_names: list[str], variant_options: dict,
                          fresh_manifest: dict | None = None, effective: dict | None = None) -> str:
    """How this record's selected solver settings relate to the superseded record's, read from both records.

    Equivalence is claimed per variant only when the same-named variant carries the same options; a variant
    the predecessor never ran is reported as having no counterpart, and an unreadable predecessor as unknown."""
    if not supersedes:
        return ""
    try:
        old = json.loads((rc.HERE / "records" / f"{supersedes}.json").read_text())
        old_opts = old["variant_options"]
    except (OSError, ValueError, KeyError, TypeError):
        return f"solver settings versus `{supersedes}` could not be compared (its record is unreadable or lists no variant options)"
    old_man = old.get("manifest_sensitivity") or {}
    show = lambda o: o or "unrecorded"  # noqa: E731
    parts = []
    for n in fresh_names:
        mine = (effective or {}).get(n) or effective_options(variant_options.get(n), fresh_manifest)
        if n not in old_opts:
            parts.append(f"`{n}` ({show(mine)}) has no counterpart in it")
            continue
        theirs = effective_options(old_opts[n], old_man)
        if not mine or not theirs:
            parts.append(f"`{n}` ({show(mine)}) could not be compared with its `{n}` ({show(theirs)}): effective options not recorded")
        elif theirs == mine:
            parts.append(f"`{n}` ({mine}) has the same effective options as its `{n}`")
        else:
            parts.append(f"`{n}` ({mine}) differs from its `{n}` ({theirs})")
    return f"solver settings versus `{supersedes}` (variants it ran: {', '.join(old_opts)}): " + "; ".join(parts)


def working_tree_dut_claim(dut_source: dict | None) -> str:
    """Whether the DUT this record ran is the working tree's current export, from the two digests alone."""
    mine = (dut_source or {}).get("sha256")
    try:
        now = sha256(rc.DUT_NETLIST.read_text())
    except OSError:
        return "whether the working tree's DUT export matches is unknown (it could not be read)"
    if not mine:
        return "whether the working tree's DUT export matches is unknown (this record carries no DUT digest)"
    if mine == now:
        return "the DUT's sha256 equals the working tree's current export, so these figures describe the working tree's design as of this record"
    return f"the working tree's current DUT export (sha256 `{now}`) differs from the one run here, so these figures are not a measurement of the working tree's design"


def dut_phrase(dut_source: dict | None, supersedes: str | None = None) -> str:
    """Which circuit a record ran, for its claim and limitations.  The predecessor clause appears
    only when a predecessor was given."""
    src = dut_source or {}
    if src.get("kind") == "committed-revision":
        cmp_txt = "; whether it equals the superseded record's circuit is established by the deck comparison, not assumed" if supersedes else ""
        return f"the DUT as committed at `{src.get('revision')}` (sha256 `{src.get('sha256')}`, the revision selected with `--dut-revision`{cmp_txt})"
    if src.get("kind") == "unrecorded-revision":
        return (f"the DUT with sha256 `{src.get('sha256')}`, whose source revision was not recorded by the record it was recovered from "
                "(the bytes are identified by that digest alone)")
    return "the current as-drawn DUT"


def dut_suffix(dut_source: dict | None, cmp: dict | None = None, supersedes: str | None = None, tools: dict | None = None, pdk: dict | None = None) -> str:
    rel = f"; {rc.tool_change_claim(supersedes, tools, pdk)}; {rc.held_claim(cmp)}" if supersedes else ""
    return f", read with `git show` at committed revision `{dut_source.get('revision')}` -- not the working tree's copy (issue #679{rel})" \
        if (dut_source or {}).get("kind") == "committed-revision" else ""


def render_md(rec: dict) -> str:
    if "pairs" in rec:
        return render_physical_start(rec)
    man = rec["manifest_sensitivity"]
    S = rec["comparison"]["summary"]
    names = rec["variants"]
    has_sources = bool(rec.get("variant_sources"))
    base_name = rec.get("baseline_variant", "baseline")
    fresh_names = rec.get("fresh_variants") or []
    title = rec.get("title") or f"Solver-sensitivity replicate of the natural-release iq-total state (45-point grid, {len(names)} solver settings)"
    claim = rec.get("claim") or "EVIDENCE ONLY, NOT a spec claim and NOT a proposed ceiling. Issue #160 / DR-006: re-run the whole 45-point iq-total grid under the control and two solver variants and compare physical settled landings; no Iq ceiling is proposed and no ratified row is changed."
    rev_note = rec.get("source_revision_note") or (
        f"`{rec['run_git']['sha']}` on `{rec['run_git']['branch']}` (working tree dirty at submit time: {rec['run_git']['dirty']}); "
        f"record written at `{rec['git']['sha']}` (dirty: {rec['git']['dirty']}). "
        "Split resubmissions ran from later commits of the same branch that changed only `run_iq_sensitivity.py` (the `--split-process` / `--process` options); each deck/request is identified by the sha256 values below."
    )
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], rc.SLUG, title)
    L += [f"- **Claim**: {claim}",
          f"- **Netlist provenance**: schematic (`sim/iq-top/testbench/tb_temp_por_iq_total.sch`; DUT `design/netlist/temp_por_top.spice`, sha256 `{rec['provenance']['dut_sha256']}`{dut_suffix(rec.get('dut_source'), rec.get('predecessor_deck_comparison'), rec.get('supersedes'), rec.get('tools'), rec.get('pdk'))})"]
    L += sim_common.render_pdk_tools_repo_state(rec)
    L += rc.deck_comparison_lines(rec.get("predecessor_deck_comparison"))
    L += [f"- **Source revision of the first submissions**: {rev_note}",
          f"- **Fleet PDK commit**: {rec['fleet_pdk_note']}",
          f"- **Fleet**: {rec['fleet_note']}"]
    ctrl = rec.get("control_record")
    prior_source = "record" if "fresh_ok_set_differs_at" in S else "E12"
    if ctrl:
        ctrl_pdk = ctrl.get("pdk_commit") or (ctrl.get("pdk") or {}).get("pinned_commit") or (ctrl.get("pdk") or {}).get("installed_commit") or "unknown"
        ctrl_ng = ctrl.get("fleet_ngspice") or (ctrl.get("tools") or {}).get("fleet_ngspice") or "unknown"
        L.append(
            f"- **Control record joined by corner ID**: `{ctrl['record_id']}` (`{ctrl['record_path']}`; "
            f"DUT sha256 `{ctrl.get('dut_sha256')}`; host PDK pin `{ctrl_pdk}`; fleet ngspice `{ctrl_ng}`; "
            f"loaded variants {ctrl.get('loaded_variants')})"
        )
    L += ["- **Statistical convention**: N/A (corner-matrix measurement)"]
    L += citation_lineage_lines(rec)  # the body, not the trailer: the footer's field set is fixed
    L.append("")
    if has_sources:
        L += ["## Variants (only the testbench `.options` line differs within a campaign)",
              "| variant | source | `.options` | deck sha256 | request sha256 | outcome | job id |",
              "|---|---|---|---|---|---|---|"]
    else:
        L += ["## Variants (only the testbench `.options` line differs)",
              "| variant | `.options` | deck sha256 | request sha256 | outcome | job id |",
              "|---|---|---|---|---|---|"]
    all_hashes = dict(rec["provenance"].get("hashes") or {})
    for src in (rec.get("variant_sources") or {}).values():
        all_hashes.update(src.get("hashes") or {})
    for n in names:
        r = rec["requests"][n]
        h = all_hashes.get(n, {})
        outcome, job = r.get("outcome"), r.get("job_id")
        if "split_by_process" in r:
            first = r.get("first_whole_grid_attempt", {})
            outcome = f"whole-grid attempt: {first.get('outcome')} ({(first.get('first_attempt_diagnostic') or '')[:200]}); resubmitted split by MOS corner: {r['outcome']}"
            job = f"whole-grid {first.get('job_id')}; split {r['job_id']}"
            if first.get("outcome") == sim_common.NOT_SUBMITTED:
                outcome, job = r["outcome"], r["job_id"]
        opt_txt = rec["variant_options"][n]
        if not opt_txt:
            eff = (rec.get("variant_effective_options") or {}).get(n)
            if eff is None and (rec.get("variant_sources") or {}).get(n, {}).get("kind") != "control-record":
                eff = effective_options(None, man)
            opt_txt = f"{eff} (inherited testbench line)" if eff else "inherited testbench line (not recorded)"
        if has_sources:
            L.append(f"| {n} | {_variant_source_label(n, rec)} | `{opt_txt}` | `{h.get('deck_sha256', '-')}` | `{h.get('request_sha256', '-')}` | {outcome} | {job} |")
            for k, hh in sorted(all_hashes.items()):
                if k.startswith(n + "/"):
                    L.append(f"|  |  | {k} (45-point grid split into one request per MOS corner) | `{hh['deck_sha256']}` | `{hh['request_sha256']}` | | |")
            for a in r.get("failed_earlier_attempts", []):
                L.append(f"|  |  | earlier attempt: {a} | | | | |")
        else:
            L.append(f"| {n} | `{opt_txt}` | `{h.get('deck_sha256', '-')}` | `{h.get('request_sha256', '-')}` | {outcome} | {job} |")
            for k, hh in sorted(all_hashes.items()):
                if k.startswith(n + "/"):
                    L.append(f"|  | {k} (45-point grid split into one request per MOS corner) | `{hh['deck_sha256']}` | `{hh['request_sha256']}` | | |")
            for a in r.get("failed_earlier_attempts", []):
                L.append(f"|  | earlier attempt: {a} | | | | |")
    L += ["", f"Unchanged across variants: {man['unchanged_across_variants']}", ""]
    L += ["## Predeclared comparison criterion (fixed before any result; see `experiment.json` `solver_sensitivity`)",
          f"- {man['comparison_criterion']['rule']}", f"- Rationale: {man['comparison_criterion']['rationale']}", ""]
    L += ["## Accounting (all 45 points per variant)", "| variant | status counts |", "|---|---|"]
    for n in names:
        L.append(f"| {n} | {S['per_variant_counts'][n]} |")
    L += ["", f"- Corners with >= 2 `ok` landings: {S['corners_with_ge2_ok']}; of those agree within {rec['comparison']['tolerance']:.0%}: {S['corners_agree']}; disagree: {S['corners_disagree'] or 'none'}.",
          f"- Corners `ok` in all {len(names)} runs: {S['corners_all_variants_ok']}.",
          f"- Corners whose status differs between runs: {len(S['status_differs_between_runs'])} ({', '.join(S['status_differs_between_runs']) or 'none'}).",
          f"- Newly failing (`ok` in the original record, not `ok` in some run here): {len(rec['comparison']['newly_failing'])}" + ("".join(f"; `{x['id']}` {x['runs']}" for x in rec["comparison"]["newly_failing"])) + "."]
    if "fresh_corners_with_ge2_ok" in S:
        fnf = rec["comparison"].get("fresh_newly_failing") or []
        L += [
            f"- Same-campaign fresh runs ({', '.join(fresh_names)}) only: >= 2 `ok` at {S['fresh_corners_with_ge2_ok']} corner(s); agree within {rec['comparison']['tolerance']:.0%}: {S['fresh_corners_agree']}; disagree: {S['fresh_corners_disagree'] or 'none'}; all fresh `ok`: {S['fresh_corners_all_ok']}.",
            f"- Newly failing in fresh runs only (`ok` in E10, not `ok` in {', '.join(fresh_names)}): {len(fnf)}" + ("".join(f"; `{x['id']}` {x['runs']}" for x in fnf)) + ".",
        ]
        tol = rec["comparison"]["tolerance"]
        if "fresh_ok_set_differs_at" in S:
            differing = S["fresh_ok_set_differs_at"]
            L.append(f"- Fresh physical, settled ID sets differ at {len(differing)} corners ({', '.join(differing) or 'none'}).")
        grid = S.get("fresh_reconciliation")
        if grid:
            temps = list(grid["per_temperature_expected"])
            L += ["", "| setting | " + " | ".join(f"{t} C `ok` / {grid['per_temperature_expected'][t]}" for t in temps)
                  + f" | `ok` / {grid['expected_per_setting']} | graded | status counts |",
                  "|---|" + "---|" * (len(temps) + 3)]
            for n in fresh_names:
                e = grid["per_setting"][n]
                L.append(f"| {n} | " + " | ".join(str(e["ok_by_temperature_c"][t]) for t in temps)
                         + f" | {e['ok']} | {e['graded']} | {e['status_counts']} |")
            L.append("")
        for ctrl_name, rp in (S.get("control_replicates") or {}).items():
            L.append(
                f"- Same-deck control (deck sha256 `{rp['deck_sha256']}`): fresh `{rp['fresh_variant']}` vs `{ctrl_name}` has "
                f"{'identical' if rp['ok_sets_identical'] else 'NOT identical'} `ok` sets ({rp['ok_fresh']} vs {rp['ok_control']}; "
                f"only fresh: {', '.join(rp['ok_only_in_fresh']) or 'none'}; only control: {', '.join(rp['ok_only_in_control']) or 'none'}); "
                f"{rp['agree_within_tol']} of {rp['common_ok']} common `ok` corners agree within {tol:.0%} (max rel diff {_rel(rp['max_rel'])}); "
                f"status differs at {len(rp['status_differs_at'])} corner(s).")
        if rec.get("physical_start_replicate"):
            L += replicate_lines(rec["physical_start_replicate"])
        onset = S.get("fresh_onset")
        if onset:
            L += ["", "## Failure onset (where each fresh non-physical landing is first visible)", "",
                  "The first stored sample of a transient is the engine's initial solution at VDD = 0 V, taken before any "
                  "integration step. A landing is *born out of bounds* when a saved node is already outside the checker's "
                  "node bounds at that sample, and *departs later* when every saved node starts inside and one leaves during "
                  "the run. Descriptive only: no status depends on it.", "",
                  "| setting | non-physical landings | born out of bounds | clean start, departed later | physical landings | of those, clean at the first sample |",
                  "|---|---|---|---|---|---|"]
            for n in fresh_names:
                v = onset["per_variant"][n]
                L.append(f"| {n} | {v['non_physical']} | {len(v['out_of_bounds_at_first_sample'])} | "
                         f"{len(v['clean_start_departed_later'])} | {v['physical_landings']} | {v['physical_clean_at_first_sample']} |")
            L.append("")
            for key, label in (("out_of_bounds_at_first_sample", "Born out of bounds at the first sample"),
                               ("clean_start_departed_later", "Clean start, departed later")):
                for n in fresh_names:
                    found = onset["per_variant"][n][key]
                    L.append(f"- {label}, `{n}` ({len(found)}): " + (", ".join(f"`{c}`" for c in found) or "none") + ".")
            born_any = onset.get("born_in_any_fresh")
            if born_any is not None:
                left_behind = {c: v for c, v in onset["born_physical_in"].items() if v}
                L.append(f"- Corners born out of bounds under at least one fresh setting: {len(born_any)}; of those, physical under another setting: "
                         + (", ".join(f"`{c}` ({', '.join(v)})" for c, v in left_behind.items()) or "none") + ".")
                started_dirty = sum(v["physical_landings"] - v["physical_clean_at_first_sample"] for v in onset["per_variant"].values())
                L.append("- " + ("Every physical landing under each fresh setting started with every saved node inside the bounds."
                                 if started_dirty == 0 else
                                 f"{started_dirty} physical landing(s) under the fresh settings started with a saved node out of bounds and recovered."))
            if "first_sample_not_compared_at" in onset:
                not_compared = onset["first_sample_not_compared_at"]
            else:
                not_compared = list(dict.fromkeys(x.split("/", 1)[-1] for x in onset.get("without_onset", [])))
            missing_in = onset.get("first_sample_missing_in") or {}
            if onset["first_sample_identical_across_fresh"]:
                L.append(f"- First stored sample identical across the fresh settings ({', '.join(fresh_names)}) at every graded corner.")
            elif onset["first_sample_differs_at"]:
                L.append(f"- First stored sample differs across the fresh settings ({', '.join(fresh_names)}) at "
                         f"{len(onset['first_sample_differs_at'])} corner(s): "
                         + ", ".join(f"`{c}`" for c in onset["first_sample_differs_at"]) + ".")
            elif len(fresh_names) < 2:
                L.append(f"- First stored sample not compared across fresh settings (fewer than 2 fresh settings: {', '.join(fresh_names) or 'none'}).")
            else:
                n_total = len(rec["comparison"]["rows"])
                n_compared = max(0, n_total - len(not_compared))
                if n_compared > 0:
                    L.append(f"- First stored sample equal across the fresh settings ({', '.join(fresh_names)}) at the "
                             f"{n_compared}/{n_total} corner(s) with onset data in every fresh setting; not compared at "
                             f"{len(not_compared)} corner(s) (" + ", ".join(f"`{c}`" for c in not_compared) + ").")
                else:
                    L.append(f"- First stored sample not compared across every fresh setting ({', '.join(fresh_names)}) at any corner "
                             f"(0/{n_total} corners have onset data in every fresh setting).")
            missing_txt = ", ".join(
                f"`{c}` (missing {', '.join(missing_in[c])})" if missing_in.get(c) else f"`{c}`"
                for c in not_compared
            ) or "none"
            L.append(f"- Corners lacking comparable onset data across every fresh setting ({len(not_compared)}): {missing_txt}.")
            L.append("- Graded without an onset block: " + (", ".join(onset["without_onset"]) or "none") + ".")
        peak = S.get("fresh_maximum")
        if S.get("fresh_input_errors"):
            L.append("- Maximum withheld because the fresh inputs could not be verified. "
                     + ". ".join(S["fresh_input_errors"]) + ".")
        elif peak:
            L.append(f"- Natural-release iq-total across the agreeing fresh grids is largest at "
                     f"`{peak['corner_id']}` under `{peak['variant']}` ({f_ua(peak['i_total_a'])} µA).")
        elif "fresh_ok_set_differs_at" in S:
            L.append("- No complete pair of fresh grids: "
                     + "; ".join(f"`{n}` {S['per_variant_counts'][n].get('ok', 0)}/{len(rec['comparison']['rows'])} `ok`" for n in fresh_names)
                     + f"; `ok` in every fresh setting: {S['fresh_corners_all_ok']}. The predeclared rule releases no maximum "
                     "and no ceiling is proposed.")
    L.append("")
    nom = rec["comparison"].get("nominal")
    if nom:
        L += [f"## Nominal corner (`{nom['id']}`)",
              f"- E10 original: `{nom['original_status']}` ({f_ua(nom['original_i_a'])} uA)."]
        if nom.get("prior_class"):
            L.append(f"- Prior {prior_source} classification: **{nom['prior_class']}**.")
        for n in names:
            rn = nom["runs"][n]
            why = f" — {rn['reason']}" if rn.get("reason") else ""
            L.append(f"- `{n}`: `{rn['status']}` ({f_ua(rn['i_a'])} uA){why}")
        L.append(f"- Combined classification: **{nom.get('classification')}** ({nom.get('why')}).")
        if nom.get("fresh_classification"):
            L.append(f"- Same-campaign fresh-runs classification: **{nom['fresh_classification']}** ({nom.get('fresh_why')}).")
        L.append("")
    if rec.get("inspection"):
        L += _render_inspection(rec)
    if rec.get("diagnostics"):
        L += render_diagnostics(rec["diagnostics"])
    L += ["## Classification of the original iq-total exclusions", f"Counts: {S['classes'] or 'none (no original exclusions found)'}"]
    if "fresh_classes" in S:
        L.append(f"Same-campaign fresh-runs counts: {S['fresh_classes']}")
    L += ["",
          "A `recovered` label records that a physical settled landing exists under a solver setting; it does not prove the original artifact's cause. Unknowns and physical disagreements are preserved.", ""]
    has_prior = any("prior_class" in c for c in rec["comparison"]["classes"].values())
    has_fresh_cls = bool(rec["comparison"].get("fresh_classes"))
    if has_prior and has_fresh_cls:
        L += [f"| point | prior {prior_source} class | fresh-runs class | combined class | why |", "|---|---|---|---|---|"]
        fc = rec["comparison"]["fresh_classes"]
        for cid, c in rec["comparison"]["classes"].items():
            L.append(f"| {cid} | {c.get('prior_class', '-')} | {fc.get(cid, {}).get('class', '-')} | **{c['class']}** | {c['why']} |")
    else:
        L += ["| point | class | why |", "|---|---|---|"]
        for cid, c in rec["comparison"]["classes"].items():
            L.append(f"| {cid} | **{c['class']}** | {c['why']} |")
    L += ["", "## Per-corner baseline-versus-variant table (uA; * = originally excluded)", "| point | original | " + " | ".join(names) + " | ok-landings agree | max rel diff | " + " | ".join(f"{n} vs {base_name}" for n in names if n != base_name) + " |",
          "|---|---|" + "---|" * (len(names) + 2 + len(names) - 1)]
    for r in rec["comparison"]["rows"]:
        cells = [f"{r['id']}{'*' if r['original_excluded'] else ''}", f"{r['original_status']} {f_ua(r['original_i_a'])}"]
        for n in names:
            x = r["runs"][n]
            cells.append(f"{x['status']} {f_ua(x['i_a'])}" + (" (invalid input)" if x["invalid_input"] else ""))
        ag = r["agreement"]
        cells += ["n/a (<2 ok)" if ag["agree"] is None else ("agree" if ag["agree"] else "**DISAGREE**"), "-" if ag["max_rel"] is None else f"{ag['max_rel']:.2e}"]
        cells += [f"{r.get('vs_baseline_rel', {}).get(n, float('nan')):.2e}" if n in r.get("vs_baseline_rel", {}) else "-" for n in names if n != base_name]
        L.append("| " + " | ".join(cells) + " |")
    L += ["", "## Baseline replicate vs original record", f"- {rec['baseline_vs_original_text']}"]
    if rec.get("recovery"):
        L += recovery_lines(rec["recovery"], rec.get("requests"))
    sign_check = rec.get("sign_units_check")
    if sign_check:
        L += ["", "## Current sign and units check (independent `-i(BVDD)` integration over 25-30 ms)"]
        for chk in (sign_check if isinstance(sign_check, list) else [sign_check]):
            neg_rel = f"{chk['envelope_negated_rel_diff']:.3e}" if chk.get("envelope_negated_rel_diff") is not None else "n/a"
            L.append(
                f"- `{chk['variant']}` / `{chk['corner_id']}` (`{chk['status']}`, {chk['samples']} samples in {chk['window_s']} s): "
                f"independent trapezoid mean of `-i(BVDD)` = `{chk['independent_neg_ibvdd_mean_a']:.9e}` A, "
                f"`iq_checker.grade` = `{chk['checker_i_total_a']:.9e}` A (|diff| = `{chk['abs_diff_a']:.3e}` A), "
                f"rendered = `{chk['rendered_ua']}` uA (`A * 1e6`); "
                f"klt envelope `iq_trail_neg` = `{chk['envelope_iq_trail_neg_a']}` A "
                f"(opposite sign: {chk['envelope_sign_opposite']}; relative diff vs `-iq_trail_neg`: `{neg_rel}`)."
            )
    L += ["", "## Limitations (stated, not hidden)"]
    L += [f"- {a}" for a in rec["limitations"]]
    L += [""] + sim_common.record_footer_lines(rec, "sim/iq-top/run_iq_sensitivity.py record")
    return "\n".join(L)


def citation_lineage_lines(rec: dict) -> list[str]:
    """The citation-lineage bullet of the record body: the append-only corrections a citation must carry too."""
    lin = rec.get("citation_lineage")
    if not lin:
        return []
    others = ", ".join(f"`{r}`" for r in lin["family"] if r != lin["superseded"]) or "none"
    corrections = ", ".join(f"`{c}`" for c in lin["corrections"]) or "none"
    return [f"- **Citation lineage**: cite this record together with the append-only corrections that stand for "
            f"`{lin['superseded']}` and for the original record's other successor(s) ({others}): {corrections}; "
            "their text corrections carry over."]


def _snapshot_variant_outputs(n: str, run_dir: Path, man: dict, sdir: Path, cdir: Path, traces: dict) -> None:
    rate_tag = variant_tag(man, n)
    d = run_dir / n / STATE / rate_tag
    wrote_deck = False
    for name in ("netlist.spice", "request.json"):
        if (d / name).is_file():
            (sdir / f"{n}.{name}").write_text(rc.scrub((d / name).read_text(), run_dir))
            if name == "netlist.spice":
                wrote_deck = True
    rc.stage_klt_outputs(d, run_dir, cdir, n)
    for pr in (forced_processes(man, n) or man["corners"]["process"]):
        sd = run_dir / n / f"split-{pr}" / STATE / rate_tag
        if not sd.is_dir():
            continue
        if (sd / "netlist.spice").is_file() and not wrote_deck:
            (sdir / f"{n}.netlist.spice").write_text(rc.scrub((sd / "netlist.spice").read_text(), run_dir))
            wrote_deck = True
        if (sd / "request.json").is_file():
            (sdir / f"{n}.split-{pr}.request.json").write_text(rc.scrub((sd / "request.json").read_text(), run_dir))
        rc.stage_klt_outputs(sd, run_dir, cdir, f"{n}.split-{pr}")
    if traces.get(n):
        with gzip.open(cdir / f"{n}.traces.json.gz", "wt") as fh:
            json.dump(traces[n], fh)


def e12c_traces(control: dict) -> tuple[dict, str, str | None]:
    """Read the authenticated first time/VDD sample omitted from the E12c onset JSON."""
    manifest = rc.REPO_ROOT / control["links"]["artifact_manifest"]
    entry, = [e for e in json.loads(manifest.read_text())["entries"]
              if Path(e["name"]).name == "baseline.traces.json.gz"]
    digest = entry["sha256"]
    get = subprocess.run(["klt", "artifact", "get", f"{manifest}#{digest}", "-o", "-"],
                         cwd=rc.REPO_ROOT, capture_output=True, timeout=1800)
    if get.returncode:
        return {}, digest, f"klt artifact get exited {get.returncode} for the E12c Gear trace"
    if hashlib.sha256(get.stdout).hexdigest() != digest:
        raise ValueError("E12c Gear trace digest mismatch")
    return json.loads(gzip.decompress(get.stdout))[STATE], digest, None


def paired_outcome(old: dict, new: dict, trace: dict, same_inputs: bool) -> str:
    old_onset = old.get("onset") or {}
    start = new.get("initial_sample")
    if not (same_inputs and old.get("status") == "non-physical-branch"
            and old_onset.get("first_sample_out_of_bounds") and trace.get("time_s") and trace.get("v(vdd)")
            and trace["time_s"][0] == old_onset["first_sample_s"] == 0 and trace["v(vdd)"][0] == 0
            and start and not start["missing_nodes"]):
        return "unassessable"
    if start["time_s"] != 0 or start["vdd_v"] != 0 or start["outside_start_rails_v"]:
        return "physical-start-not-established"
    if new["status"] == "ok" and start["first_later_excursion"]:
        return "recovered-after-excursion"
    return {"ok": "recovered", "non-physical-branch": "physical-start-nonphysical-landing",
            "unsettled": "physical-start-unsettled",
            "nonconverged": "physical-start-nonconverged"}[new["status"]]


def executed_pdk_stamp(job: dict) -> tuple[str, str, str] | None:
    """Identify the runner PDK only when the receipt says the simulator used its models."""
    pdk = job.get("runner_pdk") or {}
    if pdk.get("stamp_scope") != "executed" or pdk.get("models_staged") is not False:
        return None
    stamp = (pdk.get("variant"), pdk.get("stamp_scheme"), pdk.get("stamp_sha256"))
    return stamp if all(stamp) else None


def pair_pdk_errors(man: dict, per_fresh: dict) -> list[str]:
    """Why the pair's splits are not shown to share one executed PDK; each entry names the split (none = they do)."""
    pair = sens(man).get("physical_start_pair") or {}
    stamps = {}
    for n in pair.get("grid_variants", []):
        req = (per_fresh.get(n) or {}).get("requests")
        if req is None:
            continue
        for proc, job in (req.get("split_by_process") or {None: req}).items():
            stamps[f"{n}/split-{proc}" if proc else n] = executed_pdk_stamp(job)
    seen = [s for s in stamps.values() if s]
    common = max(seen, key=seen.count) if seen else None
    return [f"{split}: " + ("no executed PDK stamp" if stamp is None else
                            f"executed PDK stamp {stamp[2]} differs from the other splits' {common[2]}")
            for split, stamp in stamps.items() if stamp is None or stamp != common]


def split_stamp(result: dict, process: str) -> tuple[str, str, str] | None:
    """The executed PDK stamp of the job that ran ``process`` in one variant's result."""
    req = result.get("requests") or {}
    splits = req.get("split_by_process")
    return executed_pdk_stamp((splits.get(process) or {}) if splits else req)


def control_pdk_errors(name: str, result: dict, control: str, control_result: dict, process: str) -> list[str]:
    """Why a diagnostic and its control are not shown to share one executed PDK; each entry names the split."""
    mine, theirs = split_stamp(result, process), split_stamp(control_result, process)
    out = [f"{n}/split-{process}: no executed PDK stamp" for n, stamp in ((name, mine), (control, theirs)) if stamp is None]
    if mine and theirs and mine != theirs:
        out.append(f"{name}/split-{process}: executed PDK stamp {mine[2]} differs from {control}/split-{process}'s {theirs[2]}")
    return out


def physical_start_fields(man: dict, fresh: dict, input_errors: dict[str, list[str]]) -> dict:
    spec = sens(man)["variants"][PHYSICAL_START]
    control = physical_start_control(man)
    traces, digest, trace_error = e12c_traces(control)
    pairs, outcomes = {}, {}
    for cid, new in fresh["points"].items():
        proc = new["process"]
        old = control["points"]["baseline"].get(cid, {})
        trace = traces.get(cid, {})
        original_job = control["requests"]["baseline"]["split_by_process"][proc]
        job = fresh["requests"]["split_by_process"][proc]
        old_stamp = executed_pdk_stamp(original_job)
        new_stamp = executed_pdk_stamp(job)
        key = request_key(PHYSICAL_START, proc)
        errors = input_errors.get(key, []) + input_errors.get(PHYSICAL_START, [])
        if not old_stamp or not new_stamp:
            errors.append("PDK comparison requires an executed-scope stamp for unstaged models on both splits")
        elif new_stamp != old_stamp:
            errors.append("Executed PDK stamp differs from E12c")
        if not new.get("ngspice") or new["ngspice"] != old.get("ngspice"):
            errors.append("Executing ngspice version missing or different from E12c")
        if not trace:
            errors.append(trace_error or "E12c Gear trace missing at this corner")
        outcome = paired_outcome(old, new, trace, not errors)
        outcomes.setdefault(outcome, []).append(cid)
        pairs[cid] = {
            "outcome": outcome, "comparison_errors": errors,
            "control": {"first_sample_s": (trace.get("time_s") or [None])[0],
                        "first_sample_vdd_v": (trace.get("v(vdd)") or [None])[0],
                        "onset": old.get("onset"), "status": old.get("status"),
                        "resetn_trail_v": old.get("resetn_trail_v"), "i_total_a": old.get("i_total_a")},
            "fresh": new,
        }
    return {
        "title": "Effect of zero-volt initialization on the 18 initially out-of-bounds E12c Gear corners",
        "kind": "physical-start diagnostic (issue #619)",
        "claim": "Test whether the initial operating point explains the 18 E12c Gear failures "
                 "that already violate node bounds at zero supply. DR-006 TBD-6 remains open.",
        "fresh_variants": [PHYSICAL_START], "initial_conditions": spec["initial_conditions"],
        "control_record": {"record_path": spec["control_record"], "source_variant": "baseline",
                           "trace_sha256": digest, "artifact_manifest": control["links"]["artifact_manifest"]},
        "requests": {PHYSICAL_START: fresh["requests"]}, "pairs": pairs, "outcomes": outcomes,
        "input_errors": input_errors, "control_trace_error": trace_error, "fresh_maximum": None,
    }


def render_physical_start(rec: dict) -> str:
    lines = [f"# Record {rec['record_id']}", "",
             *sim_common.render_record_id_experiment(rec["record_id"], rc.SLUG, rec["title"]),
             f"- **Claim**: {rec['claim']}",
             f"- **Netlist provenance**: schematic, `design/netlist/temp_por_top.spice` "
             f"(SHA-256 `{rec['provenance']['dut_sha256']}`)",
             *sim_common.render_pdk_tools_repo_state(rec),
             "- **Statistical convention**: N/A for a corner matrix.", "", f"E12c Gear control: `{rec['control_record']['record_path']}`.",
             f"Submitted initialization: `{rec['initial_conditions']}`.", "",
             rec["source_revision_note"], rec["fleet_pdk_note"], "",
             "| Split | Job ID | Capacity wait (s) | Deck SHA-256 | Request SHA-256 |",
             "|---|---|---:|---|---|"]
    for proc, job in rec["requests"][PHYSICAL_START]["split_by_process"].items():
        hashes = rec["provenance"]["hashes"].get(request_key(PHYSICAL_START, proc), {})
        lines.append(f"| {proc} | {job.get('job_id') or '-'} | {_si(job.get('capacity_wait_s'))} | "
                     f"{hashes.get('deck_sha256', '-')} | {hashes.get('request_sha256', '-')} |")
    lines += ["",
             "A recovery requires a verified zero-supply start and an `ok` natural-release grade at the same corner. "
             "The two RESETn columns give the 25–30 ms means in volts (released above 0.8 × final supply). "
             "TBD-6 remains open. This 18-corner diagnostic cannot supply a grid maximum.", "",
             "| Corner | E12c start (s / V) | E12c initial violations | E12c RESETn / grade | "
             "Fresh start (s / V) | Fresh initial violations | Fresh RESETn / grade | Fresh Iq (µA) | Outcome |",
             "|---|---|---|---|---|---|---|---|---|"]
    for cid, pair in rec["pairs"].items():
        old, new = pair["control"], pair["fresh"]
        onset, start = old["onset"] or {}, new.get("initial_sample") or {}
        bad = ", ".join(onset.get("first_sample_out_of_bounds", [])) if onset else "unknown"
        violations = start.get("outside_start_rails_v")
        current_bad = (", ".join(violations) or "none") if violations is not None else "unknown"
        if start.get("missing_nodes"):
            current_bad += " (missing " + ", ".join(start["missing_nodes"]) + ")"
        lines.append(f"| {cid} | {_si(old['first_sample_s'])} / {_si(old['first_sample_vdd_v'])} | {bad} | "
                     f"{_si(old['resetn_trail_v'])} / {old['status']} | "
                     f"{_si(start.get('time_s'))} / {_si(start.get('vdd_v'))} | {current_bad} | "
                     f"{_si(new.get('resetn_trail_v'))} / {new['status']} | {f_ua(new.get('i_total_a'))} | {pair['outcome']} |")
    if rec.get("control_trace_error"):
        lines += ["", rec["control_trace_error"]]
    lines += ["", "## Effect of initialization", ""]
    for outcome, ids in rec["outcomes"].items():
        lines.append(f"- {outcome} ({len(ids)}): {', '.join(ids)}.")
    lines += ["", "The recovered groups identify where changing the initial operating point recovered the settled landing. "
              "A physical start followed by failure leaves the later startup trajectory to explain. "
              "Other unresolved pairs require a measured physical start and comparable waveforms."]
    lines += citation_lineage_lines(rec)
    if rec.get("recovery"):
        lines += recovery_lines(rec["recovery"], rec.get("requests"))
    if rec.get("limitations"):
        lines += ["", "## Limitations (stated, not hidden)", *[f"- {a}" for a in rec["limitations"]]]
    lines += sim_common.record_footer_lines(rec, "sim/iq-top/run_iq_sensitivity.py record")
    return "\n".join(lines)


def landing(p: dict | None) -> dict | None:
    """What a diagnostic comparison reads from one graded point: its landing, its start and its first departure."""
    if not p:
        return None
    start = p.get("initial_sample") or {}
    first = dict(start.get("first_later_excursion") or {})
    if first and start.get("first_later_excursion_vdd_v") is not None:
        first["vdd_v"] = start["first_later_excursion_vdd_v"]
    return {
        "status": p.get("status"), "i_total_a": p.get("i_total_a"), "reason": p.get("reason"),
        "resetn_trail_v": p.get("resetn_trail_v"), "resetn_release_s": start.get("resetn_release_s"),
        "drift_rel": p.get("drift_rel"), "pk_pk_rel": p.get("pk_pk_rel"),
        "first_departure": first or None, "first_exits": start.get("first_exits"),
        "physical_start": {k: start.get(k) for k in ("time_s", "vdd_v", "outside_start_rails_v", "missing_nodes")} if start else None,
        "trailing_out_of_bounds": (p.get("onset") or {}).get("trailing_out_of_bounds"),
        "nonphysical_reasons": p.get("nonphysical_reasons"),
        # no source is named for a run no waveform was read from
        "graded_from": p.get("graded_from") or (p.get("evidence_window") or {}).get("source")
        or ("waveform json" if start or p.get("status") in GRADED else None),
        "evidence_window": p.get("evidence_window"), "runtime_s": p.get("runtime_s"),
    }


def onset_tracking(old: dict | None, new: dict | None, tol: float = 0.1) -> dict:
    """Whether a corner's first departure moved with supply or with time between two runs (rule: experiment.json).

    The onset tracks supply when the changed run departs at a VDD within ``tol`` of the control's, and tracks
    time when it departs within ``tol`` of the control's time.  A departure at another node, a run without a
    departure or a missing control leaves the question open.
    """
    a = ((landing(old) or {}).get("first_departure")) if old else None
    b = ((landing(new) or {}).get("first_departure")) if new else None
    out: dict = {"tolerance_rel": tol}
    if not a or not b or not a.get("time_s") or not b.get("time_s"):
        return {**out, "verdict": "open", "why": "both runs need a first departure read from their waveforms"}
    undated = sorted({n for p in (old, new) for n in (p.get("initial_sample") or {}).get("undated_nodes") or ()})
    if undated:
        return {**out, "verdict": "open", "why": f"already outside the bounds at a first sample, so undated: {', '.join(undated)}"}
    if a.get("vdd_v") is None or b.get("vdd_v") is None:
        return {**out, "verdict": "open", "why": "both departures need the VDD sample beside them"}
    out.update(
        control={k: a.get(k) for k in ("node", "time_s", "vdd_v")},
        diagnostic={k: b.get(k) for k in ("node", "time_s", "vdd_v")},
        time_ratio=b["time_s"] / a["time_s"],
        vdd_ratio=(b["vdd_v"] / a["vdd_v"]) if a["vdd_v"] else None,
        control_node_exit_in_diagnostic=((new or {}).get("initial_sample") or {}).get("first_exits", {}).get(a["node"]),
        control_node_departs_in_diagnostic=node_departs((new or {}).get("initial_sample"), a["node"]),
    )
    # nodes departing on one sample are compared as a set, never by which column the waveform lists first
    if set(a.get("nodes") or [a["node"]]) != set(b.get("nodes") or [b["node"]]):
        return {**out, "verdict": "open", "why": "the two runs first depart at different nodes"}
    if out["vdd_ratio"] is not None and abs(out["vdd_ratio"] - 1) <= tol:
        out["verdict"] = "tracks-supply"
    elif abs(out["time_ratio"] - 1) <= tol:
        out["verdict"] = "tracks-time"
    else:
        out["verdict"] = "mixed"
    return out


def node_departs(start: dict | None, node: str) -> bool | None:
    """Whether ``node`` left the bounds in a run's observation; None when that is unknown.

    Unknown: the run never observed it, or saw no departure but has a sampling gap that could hide one.
    """
    start = start or {}
    if node in (start.get("first_exits") or {}) or node in (start.get("departed_nodes") or ()):
        return True
    return False if node in (start.get("checked_nodes") or ()) and not start.get("sampling_gap_s") else None


def missing_vectors(point: dict, declared: list[str] = ()) -> str | None:
    """Why one point's waveform does not show every node it has to (None: it does).

    A graded run needs a node observation.  Any observation needs VDD, RESETn and every saved vector present
    (``declared`` are the vectors a diagnostic's request adds to its deck).
    """
    start = point.get("initial_sample")
    if not start:  # an ungraded run without one is already reported as having no graded landing
        return "no node observation was read from its waveform" if point.get("status") in GRADED else None
    needed = {"v(vdd)", "v(resetn)", *declared}
    missing = sorted({*(start.get("missing_nodes") or ()), *(needed - set(start.get("checked_nodes") or ()))})
    why = [f"saved vectors missing from its waveform: {', '.join(missing)}"] if missing else []
    resolution = start.get("resolution_s") or qc.STARTUP_MAX_S  # the run's own requested maximum timestep
    if point.get("status") in GRADED:
        uncovered = point.get("window_uncovered_s")
        if uncovered is None:
            why.append("sample coverage of its measurement windows is not recorded")
        elif uncovered > resolution * qc.SAMPLING_SLACK:
            why.append(f"measurement windows not covered: {uncovered:.4g} s without a sample")
    if gap := start.get("sampling_gap_s"):
        why.append(f"sampling gap from t = {gap[0]:.4g} to {gap[1]:.4g} s: events after it are not dated and a departure inside it cannot be excluded")
    if (first_s := start.get("time_s")) is not None and first_s > resolution:
        why.append(f"startup interval missing: its waveform starts at t = {first_s:.4g} s")
    return "; ".join(why) or None


def split_job_claims(run_dir: Path, meta: dict, man: dict) -> dict[str, set[str]]:
    """The fleet job IDs each split of the campaign claims, by request key, whatever the record selects or grades.

    Read from every split's reports and receipts (its current ones and its archived attempts) and from an assembled
    run's job map, so neither an ungradeable waveform nor ``--variant`` can hide who else claims a job.
    """
    claims: dict[str, set[str]] = {}
    for key, job_id in ((meta.get("assembled") or {}).get("jobs") or {}).items():
        if job_id:
            claims.setdefault(key, set()).add(job_id)
    for n in variant_names(man):
        splits = {d.name.removeprefix("split-"): d for d in sorted((run_dir / n).glob("split-*"))}
        for proc, split in (splits or {None: run_dir / n}).items():
            d = split / STATE / variant_tag(man, n)
            for attempt in (d, *sorted(d.glob("attempt*"))):
                f = attempt / "report.json"
                rep = sim_common._json_document(f.read_text()) if f.is_file() else None
                remote = ((rep.get("environment") or {}).get("remote") or {}) if isinstance(rep, dict) else {}
                for job_id in (remote.get("job_id"), (sim_common.launch_receipt(attempt) or {}).get("job_id")):
                    if job_id:
                        claims.setdefault(request_key(n, proc), set()).add(job_id)
    return claims


def job_errors(per_fresh: dict, claims: dict[str, set[str]]) -> dict[str, str]:
    """Splits whose fleet job does not identify them, by request key.

    Every split differs from every other in its options or corners, so one job cannot stand for two of them:
    ``claims`` (``split_job_claims``) names every split of the campaign that claims a job.  A split of
    ``per_fresh`` with graded points must also name a job at all.
    """
    out: dict[str, list[str]] = {}
    for n, result in per_fresh.items():
        req = result.get("requests") or {}
        for proc, job in (req.get("split_by_process") or {None: req}).items():
            if not job.get("job_id") and any(p.get("status") in GRADED and proc in (None, p.get("process"))
                                             for p in (result.get("points") or {}).values()):
                out[request_key(n, proc)] = ["no fleet job ID"]
    claimants: dict[str, list[str]] = {}
    for key, job_ids in sorted(claims.items()):
        for job_id in sorted(job_ids):
            claimants.setdefault(job_id, []).append(key)
    for job_id, keys in claimants.items():
        if len(keys) > 1:
            for key in keys:
                out.setdefault(key, []).append(f"fleet job {job_id} is also reported by {', '.join(o for o in keys if o != key)}")
    return {key: f"{key}: {'; '.join(why)}" for key, why in out.items()}


def pair_job_errors(man: dict, per_fresh: dict, claims: dict[str, set[str]]) -> list[str]:
    grid = (sens(man).get("physical_start_pair") or {}).get("grid_variants", [])
    return [why for key, why in job_errors(per_fresh, claims).items() if key.partition("/")[0] in grid]


def pair_observation_errors(man: dict, per_fresh: dict) -> list[str]:
    """The pair's grid points whose node evidence is incomplete: their grade did not check every saved node.

    The decks ``save all``, so the channels a point has to show are not only the ones named explicitly: every
    node voltage any grid point of the pair observed is required at each of them.
    """
    pair = sens(man).get("physical_start_pair") or {}
    points = [(n, cid, point) for n in pair.get("grid_variants", [])
              for cid, point in ((per_fresh.get(n) or {}).get("points") or {}).items()]
    expected = {name for _, _, p in points for name in (p.get("initial_sample") or {}).get("checked_nodes") or ()}
    out = []
    for n, cid, point in points:
        why = [w] if (w := missing_vectors(point)) else []
        start = point.get("initial_sample")
        if start and (gone := sorted(expected - set(start.get("checked_nodes") or ()) - set(start.get("missing_nodes") or ()))):
            why.append(f"node voltages observed elsewhere in the pair but not here: {', '.join(gone)}")
        if why:
            out.append(f"{n}/{cid}: {'; '.join(why)}")
    return out


def missing_observations(old: dict | None, new: dict, declared: list[str] = ()) -> list[str]:
    """What a control/diagnostic comparison needs and the waveforms did not give.  Any entry leaves it open.

    Each side needs what ``missing_vectors`` requires (``declared`` for the diagnostic), and the diagnostic has
    to observe every node the control was found outside the bounds at; one that declares no ``save_vectors``
    saves all, so it has to observe every node the control checked.
    """
    out = []
    for side, point in (("control", old), ("diagnostic", new)):
        if point and (why := missing_vectors(point, declared if side == "diagnostic" else ())):
            out.append(f"{side}: {why}")
    if old and new.get("initial_sample"):
        first = (old.get("initial_sample") or {}).get("first_later_excursion") or {}
        cited = {*((old.get("onset") or {}).get("trailing_out_of_bounds") or ()), *([first["node"]] if first else [])}
        if not declared:
            cited.update((old.get("initial_sample") or {}).get("checked_nodes") or ())
        unseen = sorted(n for n in cited if node_departs({**new["initial_sample"], "sampling_gap_s": None}, n) is None)  # a gap is reported above
        if unseen:
            out.append(f"diagnostic: does not observe control node(s) {', '.join(unseen)}")
    return out


def diagnostic_fields(man: dict, meta: dict, per_fresh: dict, grid_names: list[str], run_dir: Path,
                      claims: dict[str, set[str]]) -> dict:
    """Each declared changed-stimulus run, beside the same-campaign grid setting it names as its control."""
    out: dict = {}
    jobs = job_errors(per_fresh, claims)
    names = [n for n in per_fresh if is_diagnostic(man, n)]
    checked = {*names, *(c for n in names if (c := variant_spec(man, n).get("control")) in grid_names)}
    errors = input_errors_by_request(run_dir, meta, man, {n: per_fresh[n] for n in per_fresh if n in checked})
    grid_gaps = pair_observation_errors(man, per_fresh)  # a control short of a channel the other setting observed
    for n in names:
        spec, result = variant_spec(man, n), per_fresh[n]
        control = spec.get("control")
        control_points = per_fresh[control]["points"] if control in grid_names else {}
        pairs = {}
        for cid, new in result["points"].items():
            old = control_points.get(cid)
            sides = [n, *([control] if control in grid_names else [])]
            here = [e for key in ("campaign", *(k for s in sides for k in (s, request_key(s, new["process"])))) for e in errors.get(key, [])]
            here += [jobs[k] for s in sides for k in (s, request_key(s, new["process"])) if k in jobs]
            here += missing_observations(old, new, spec.get("save_vectors") or ())
            here += [e for e in grid_gaps if e.startswith(f"{control}/{cid}: ")]
            if control in grid_names:
                here += control_pdk_errors(n, result, control, per_fresh[control], new["process"])
            unverified = bool(here)
            if control not in grid_names:
                here.append(f"control setting {control} is not part of this record")
            elif old is None:
                here.append("no control landing at this corner")
            tracking = onset_tracking(old, new) if "rate_v_per_s" in spec else None
            if tracking and unverified:
                tracking.update(verdict="open", why="an input failed verification or an observation is missing (see comparison errors)")
            pairs[cid] = {
                "control": landing(old), "diagnostic": landing(new), "comparison_errors": here,
                "onset_tracking": tracking,
                "sign_units_check": verify_waveform_sign_units(run_dir, n, man, corner_id=cid),
            }
        out[n] = {
            "description": spec["description"], "decision": spec["decision"],
            "control_variant": control, "control_present": control in grid_names,
            "changed_inputs": {k: spec[k] for k in ("rate_v_per_s", "analysis_args", "save_vectors", "corners") if k in spec},
            "evidence_window_s": spec.get("evidence_window_s"),
            "requests": result["requests"], "points": result["points"], "pairs": pairs,
            "split_submitted_utc": {k.partition("/split-")[2]: v for k, v in sorted((meta.get("submit_times") or {}).items())
                                    if k.partition("/split-")[0] == n},
            **_assembly_source_fields(meta, n),
        }
    return out


def physical_start_replicate(per_fresh: dict, meta: dict, man: dict, tol: float) -> dict | None:
    """The setting that shares the 18-corner diagnostic's deck, against that record, joined by corner ID.

    The same deck on the same engine should land identically in two campaigns; a landing that moved is
    reported, never averaged.  A split whose saved deck is not the diagnostic record's is named.
    """
    pair = sens(man).get("physical_start_pair")  # absent from a campaign submitted before the pair was declared
    variant = pair["grid_variants"][0] if pair else None
    path = START_RECORD
    if variant not in per_fresh or not path.is_file():
        return None
    prior = json.loads(path.read_text())
    mine = meta.get("hashes") or {}
    same_deck = {key.partition("/")[2]: bool((h2 := mine.get(f"{variant}/{key.partition('/')[2]}")) and h2["deck_sha256"] == h["deck_sha256"])
                 for key, h in (prior.get("provenance") or {}).get("hashes", {}).items()}
    out: dict = {"record": prior["record_id"], "variant": variant, "same_deck": same_deck, "tolerance_rel": tol,
                 "prior_ok": [], "now_ok": [], "verdict_changes": [], "beyond_tolerance": [], "max_rel": None}
    rel = []
    for cid, pair in prior["pairs"].items():
        old, new = pair.get("fresh") or {}, per_fresh[variant]["points"].get(cid) or {}
        if usable(old):
            out["prior_ok"].append(cid)
        if usable(new):
            out["now_ok"].append(cid)
        if old.get("status") != new.get("status"):
            out["verdict_changes"].append({"id": cid, "from": old.get("status"), "to": new.get("status")})
        if usable(old) and usable(new):
            r = rel_diff(old["i_total_a"], new["i_total_a"])
            rel.append(r)
            if r > tol:
                out["beyond_tolerance"].append({"id": cid, "rel": r})
    out["max_rel"] = max(rel) if rel else None
    out["ok_sets_identical"] = set(out["prior_ok"]) == set(out["now_ok"])
    return out


def replicate_lines(rep: dict) -> list[str]:
    changes = "; ".join(f"`{x['id']}` {x['from']} -> {x['to']}" for x in rep["verdict_changes"])
    beyond = "; ".join(f"`{x['id']}` {x['rel']:.2e}" for x in rep["beyond_tolerance"])
    return [f"- Same-deck replicate: `{rep['variant']}` against the 18-corner diagnostic record `{rep['record']}` by corner ID "
            f"(same saved deck in {sum(rep['same_deck'].values())} of {len(rep['same_deck'])} splits): `ok` there "
            f"{len(rep['prior_ok'])}, here {len(rep['now_ok'])}, identical `ok` sets: {rep['ok_sets_identical']}; status changes "
            f"{len(rep['verdict_changes'])}" + (f" ({changes})" if changes else "") + f"; common `ok` currents beyond "
            f"{rep['tolerance_rel']:.0%}: {len(rep['beyond_tolerance'])}" + (f" ({beyond})" if beyond else "")
            + f"; max rel diff {_rel(rep['max_rel'])}."]


def coverage_text(cov: dict | None) -> str:
    """What a trace holds of its evidence window, and what it was read from."""
    if not cov:
        return "coverage not recorded"
    if not cov.get("source"):
        return "no waveform was read; nothing is kept"
    whole = "every sample" if cov["samples_kept"] >= cov["samples_in_window"] else "a strided subset"
    return f"{whole} ({cov['samples_kept']} of {cov['samples_in_window']}), read from the {cov['source']}"


def render_diagnostics(diag: dict) -> list[str]:
    L = ["## Changed-stimulus diagnostics (issue #619)", "",
         "Each diagnostic changes declared inputs of its control setting at one corner and is evidence about a failure "
         "signature; it is not a grid setting and qualifies nothing. How much of the evidence window each run's trace "
         "holds is stated per run.", ""]
    for n, d in diag.items():
        ctrl = f"`{d['control_variant']}`"
        L += [f"### `{n}`", "", d["description"], "", f"Decision rule: {d['decision']}", ""]
        changed = "; ".join(f"`{k}` = `{json.dumps(v)}`" for k, v in d["changed_inputs"].items())
        L += [f"- Changed inputs against {ctrl}: {changed}.", f"- Control present in this campaign: {d['control_present']}.",
              f"- Evidence window (s): `{d['evidence_window_s']}`."]
        for proc, job in (d["requests"].get("split_by_process") or {None: d["requests"]}).items():
            L.append(f"- Job `{job.get('job_id')}` ({proc or 'whole grid'}): outcome {job.get('outcome')}, capacity wait {_si(job.get('capacity_wait_s'))} s.")
        L += ["", "| Corner | Run | First departure: node, t (s), VDD (V) | RESETn release (s) | RESETn 25–30 ms (V) | Grade | Iq (µA) |",
              "|---|---|---|---|---|---|---|"]
        for cid, pair in d["pairs"].items():
            for label, run in (("control", pair["control"]), ("diagnostic", pair["diagnostic"])):
                if run is None:
                    L.append(f"| {cid} | {label} | - | - | - | - | - |")
                    continue
                f = run["first_departure"]
                if f:
                    tied = [x for x in f.get("nodes") or () if x != f["node"]]
                    also = f" (with {', '.join(f'`{x}`' for x in tied)} at the same sample)" if tied else ""
                    dep = f"`{f['node']}`{also}, {f['time_s']:.4g}, {_si(f.get('vdd_v'))}"
                else:
                    dep = "none"
                L.append(f"| {cid} | {label} | {dep} | {_si(run['resetn_release_s'])} | {_si(run['resetn_trail_v'])} | "
                         f"{run['status']} | {f_ua(run['i_total_a'])} |")
        L.append("")
        for cid, pair in d["pairs"].items():
            for label in ("control", "diagnostic"):
                L.append(f"- `{cid}` {label} window: {coverage_text((pair[label] or {}).get('evidence_window'))}.")
        for cid, pair in d["pairs"].items():
            tr = pair.get("onset_tracking")
            if tr:
                if tr["verdict"] == "open":
                    gone = tr.get("control_node_departs_in_diagnostic")
                    L.append(f"- `{cid}` onset: **open** ({tr['why']})"
                             + (f"; the control's departing node `{tr['control']['node']}` {departure_text(tr)}"
                                if "control" in tr else "") + ".")
                else:
                    L.append(f"- `{cid}` onset: control t = {tr['control']['time_s']:.4g} s at VDD = {tr['control']['vdd_v']:.4g} V; "
                             f"diagnostic t = {tr['diagnostic']['time_s']:.4g} s at VDD = {tr['diagnostic']['vdd_v']:.4g} V; "
                             f"time ratio {tr['time_ratio']:.3g}, VDD ratio {ratio_text(tr['vdd_ratio'])} (tolerance {tr['tolerance_rel']:.0%}): "
                             f"**{tr['verdict']}**.")
            new, old = pair["diagnostic"], pair["control"]
            if new and old and tr is None:
                L.append(persistence_verdict(cid, old, new, pair["comparison_errors"]))
            errs = pair["comparison_errors"]
            if errs:
                L.append(f"- `{cid}` comparison errors: " + "; ".join(errs) + ".")
        L.append("")
    return L


def ratio_text(ratio: float | None) -> str:
    return "undefined (the control departs at VDD = 0 V)" if ratio is None else f"{ratio:.3g}"


def departure_text(tr: dict) -> str:
    gone, at = tr.get("control_node_departs_in_diagnostic"), tr.get("control_node_exit_in_diagnostic")
    if gone is None:
        return "is unknown in the diagnostic (not observed there, or a sampling gap could hide it)"
    if not gone:
        return "never leaves the bounds in the diagnostic"
    return "leaves the bounds in the diagnostic" + (f" at t = {at['time_s']:.4g} s" if at else "")


def persistence_verdict(cid: str, old: dict, new: dict, errors: list[str] = ()) -> str:
    """Whether a control's node runaway reproduces under a diagnostic's changed inputs.

    The declared rule is about where each run's node voltages land, so it reads both runs' trailing-window
    node-bound evidence and not the aggregate grade, which the supply current alone can fail.  A current
    failure of the diagnostic is reported beside the conclusion.
    """
    text = (f"- `{cid}`: control `{old['status']}` ({f_ua(old['i_total_a'])} µA), diagnostic `{new['status']}` "
            f"({f_ua(new['i_total_a'])} µA)")
    if errors:
        return text + "; an input failed verification or an observation is missing, so the question stays open"
    before, after = old.get("trailing_out_of_bounds"), new.get("trailing_out_of_bounds")
    if len([r for r in (old, new) if r["status"] in GRADED]) != 2 or before is None or after is None:
        return text + "; a run has no graded landing, so the question stays open"
    unreleased = [side for side, run in (("control", old), ("diagnostic", new)) if run.get("resetn_release_s") is None]
    if unreleased:
        seen = ", ".join(f"`{n}`" for n in after) or "no node"
        return (text + f"; no RESETn release was witnessed in the {' or the '.join(unreleased)}, so the release-edge question stays open "
                f"(the diagnostic lands with {seen} outside the bounds)")
    if not before:
        text += "; the control lands with no node outside the bounds, so there is no node runaway to reproduce"
    elif after:
        text += f"; the node runaway persists under the diagnostic's inputs ({', '.join(f'`{n}`' for n in after)})"
    else:
        text += "; the control's node runaway does not reproduce under the diagnostic's inputs"
    other = [r for r in new.get("nonphysical_reasons") or () if not r.startswith("v(")]  # node reasons name their vector
    return text + (f"; separately, the diagnostic fails on current: {'; '.join(other)}" if other else "")


def _assembly_source_fields(meta: dict, variant: str) -> dict:
    """An assembled run submitted nothing: its source entry dates the assembly and each split's own submission (null =
    the source does not say), instead of a start time borrowed from the record it was assembled from."""
    asm = meta.get("assembled")
    if not asm:
        return {}
    sub = asm.get("submitted_utc") or {}
    return {"assembled_utc": asm.get("at_utc"),
            "split_submitted_utc": {k.partition("/split-")[2]: v for k, v in sorted(sub.items()) if k.partition("/split-")[0] == variant}}


PHYSICAL_START_TRIED = ("every setting here starts from the declared `.ic` card. Why a landing changes with initialization is "
                        "unresolved, as is what any other initial solution would give.")


def full_grid_fields(args, run_dir, meta, man, per_fresh, pdk_d, tools_d, pin, claims=None):
    """The E10/E12 full-grid comparisons and their decision criteria.

    ``per_fresh`` holds the grid settings; ``claims`` the job IDs of every split of the campaign
    (``split_job_claims``), across which one fleet job must not stand for two splits.
    """
    fresh_names = list(per_fresh)
    variant_sources: dict[str, dict] = {}
    variant_options: dict[str, str | None] = {}
    variant_effective: dict[str, str | None] = {}  # fresh variants: override, else the manifest's testbench line
    per: dict[str, dict] = {}
    names: list[str] = []
    ctrl_summary = None
    prior_classes = None
    if args.control_record:
        ctrl_path = Path(args.control_record)
        if not ctrl_path.is_absolute():
            ctrl_path = rc.REPO_ROOT / ctrl_path
        per_ctrl, ctrl_sources, ctrl_opts, ctrl_summary = load_control_record(
            ctrl_path, man, prefix=args.control_prefix, only=args.control_variant)
        for k in per_ctrl:
            if k in per_fresh:
                raise SystemExit(f"control variant {k!r} collides with fresh variant; pass --control-prefix (e.g. e12_)")
            names.append(k)
            per[k] = per_ctrl[k]
            variant_sources[k] = ctrl_sources[k]
            variant_options[k] = ctrl_opts[k]
        prior_classes = ctrl_summary["prior_classes"]
    for n in fresh_names:
        names.append(n)
        per[n] = per_fresh[n]
        variant_options[n] = sens(man)["variants"][n]["options"]
        variant_effective[n] = effective_options(variant_options[n], sens(man))
        variant_sources[n] = {
            "kind": "fleet-run",
            "run_id": args.run_id,
            "capacity_wait_s": meta.get("capacity_wait_s"),
            "started_utc": meta.get("started_utc"),
            "split_submitted_utc": {k.partition("/split-")[2] if "/split-" in k else k: v for k, v in sorted((meta.get("submit_times") or {}).items())
                                    if k.partition("/split-")[0] == n},
            **_assembly_source_fields(meta, n),
            # every later submit into this run directory (a retry or a split), so the assembly is reproducible
            "retries": [{"at_utc": r.get("at_utc"), "capacity_wait_s": r.get("capacity_wait_s"), "processes": r.get("processes"), "keys": r.get("keys")}
                        for r in meta.get("retries", [])],
            "hashes": variant_hashes(meta, n),
        }
    orig = json.loads(ORIGINAL_RECORD.read_text())["points"][STATE]
    base_name = "baseline" if "baseline" in per else (names[0] if names else "baseline")
    cmp_ = compare(
        per, orig, man, names,
        baseline_name=base_name,
        fresh_names=fresh_names,
        prior_classes=prior_classes,
    )
    input_errors = (record_input_errors(run_dir, meta, man, per_fresh) + pair_pdk_errors(man, per_fresh)
                    + pair_observation_errors(man, per_fresh) + pair_job_errors(man, per_fresh, claims or {}))
    if input_errors:
        cmp_["summary"]["fresh_maximum"] = None
        cmp_["summary"]["fresh_input_errors"] = input_errors
    tol = cmp_["tolerance"]
    replicates: dict[str, dict] = {}
    for n, controls in same_deck_controls(variant_sources, fresh_names).items():
        for control, deck in controls:
            replicates.update(replicate(cmp_["rows"], n, [control], tol, deck))
    if replicates:
        cmp_["summary"]["control_replicates"] = replicates
    inspection = inspect_points({n: per_fresh[n]["points"] for n in fresh_names}, orig)
    bo = [r["baseline_vs_original_rel"] for r in cmp_["rows"] if "baseline_vs_original_rel" in r]
    both_ok = [r["id"] for r in cmp_["rows"] if "baseline_vs_original_rel" in r]
    flips = [r["id"] for r in cmp_["rows"] if r["original_status"] and r["runs"][base_name]["status"] != r["original_status"]]
    bvo = (f"{len(both_ok)} corners are `ok` in both (`{base_name}` vs E10); max relative current difference {max(bo):.3e}" if bo else "no corner is `ok` in both") + \
          f"; status differs from the original record at {len(flips)} corner(s): {', '.join(flips) or 'none'}."
    allp = [p for n in names for p in per[n]["points"].values()]
    n_total = len(allp)
    n_res = sum(1 for p in allp if p.get("i_total_a") is not None)
    n_fresh_total = sum(len(per_fresh[n]["points"]) for n in fresh_names)
    n_fresh_res = sum(1 for n in fresh_names for p in per_fresh[n]["points"].values() if p.get("i_total_a") is not None)
    maximum = cmp_["summary"].get("fresh_maximum")
    sign_checks = []
    unverified_maximum = None
    for n in fresh_names:
        binding_id = maximum["corner_id"] if maximum and maximum["variant"] == n else None
        check = verify_waveform_sign_units(run_dir, n, man, corner_id=binding_id)
        if check is not None:
            sign_checks.append(check)
        elif binding_id is not None:
            unverified_maximum = (n, binding_id)
    limits = [
        "Natural-release iq-total only; forced-low por-iq contention and the definition of incremental temp-iq (DR-006 blockers) are not addressed.",
        f"{len(names)} compared solver runs ({len(fresh_names)} fresh in this campaign) are a bounded sample, not an exhaustive sweep; a point that is non-physical in all runs is `reproduced-non-physical` for THESE settings only.",
        "A passing variant shows that a physical settled landing exists under that setting; it does not by itself prove the cause of the original artifact.",
        sim_common.fleet_pdk_sentence(
            pdk_d, "the fleet model library itself is therefore still assumed, not"
                   " verified, to match this host's"),
        "Constant-VDD settled current only (supply-ramp behavior is out of scope); no mismatch Monte Carlo; no ll/hh axis; no ceiling is proposed.",
        f"{n_fresh_total - n_fresh_res} of {n_fresh_total} fresh point-runs ({n_total - n_res} of {n_total} including joined controls) produced no settled-window value (see the table; these are explicit unknowns).",
    ]
    if unverified_maximum:
        limits.append(f"The measured maximum (`{unverified_maximum[1]}` under `{unverified_maximum[0]}`) is NOT qualified: its binding corner has no "
                      "independent `-i(BVDD)` sign and units check (no readable waveform or rawfile), so it must not be cited as a verified maximum.")
    if "fresh_onset" in cmp_["summary"]:
        limits.append(
            "The failure-onset split says where a non-physical state is first visible in the saved waveform. A first stored sample "
            "that is already out of bounds is an observation about the transient's starting point, not a demonstrated cause of the "
            "landing: " + (PHYSICAL_START_TRIED if all(variant_ic(man, n) for n in fresh_names) else
                           "no other starting point was tried, so whether a physical initial solution would land physically is untested."))
    historical = (meta.get("dut_source") or {}).get("kind") == "committed-revision"
    if ctrl_summary and ctrl_summary.get("dut_sha256") != meta["dut_sha256"]:
        limits.append(
            f"DUT and PDK vintage difference vs joined control `{ctrl_summary['record_id']}`: E10/E12 ran on pre-#455 DUT sha256 `{ctrl_summary.get('dut_sha256')}` under the earlier open_pdks pin (`{ctrl_summary.get('pdk_commit')}`) and fleet ngspice `{ctrl_summary.get('fleet_ngspice')}`, whereas this run uses {dut_phrase(meta.get('dut_source'))} sha256 `{meta['dut_sha256']}`, open_pdks pin `{pin['open_pdks_commit']}`, and fleet ngspice `{tools_d['fleet_ngspice']}`. Same-campaign agreement between fresh variants is therefore reported alongside the combined comparison."
        )
    if historical and not args.supersedes:
        limits.append(
            f"The circuit is {dut_phrase(meta.get('dut_source'))}; no predecessor record was given, so this record makes no claim about the circuit, PDK or tool versions of any earlier record; {working_tree_dut_claim(meta.get('dut_source'))}.")
    if historical and args.supersedes:
        limits.append(
            f"PDK re-qualification of `{args.supersedes}` (issue #679): the circuit is {dut_phrase(meta.get('dut_source'), args.supersedes)}, so a difference from that record may come from the PDK pin, the tool versions, the solver settings or the DUT ({rc.tool_change_claim(args.supersedes, tools_d, pdk_d)}; {solver_settings_claim(args.supersedes, fresh_names, variant_options, sens(man), variant_effective)}); the DUT section of each saved deck is compared with the predecessor's in the deck comparison, and only a byte-identical result lets the circuit be treated as held; {working_tree_dut_claim(meta.get('dut_source'))}."
        )
    reqs = {n: per[n]["requests"] for n in names}
    issue_num = args.issue or (sens(man).get("followup_608", {}).get("issue") if ctrl_summary else sens(man).get("issue", 160))
    title = (
        f"Solver-sensitivity follow-up of the natural-release iq-total state (45-point grid; fresh {', '.join(fresh_names)} joined to {ctrl_summary['record_id']})"
        if ctrl_summary else
        f"Solver-sensitivity replicate of the natural-release iq-total state (45-point grid, {len(names)} solver settings)"
    )
    requalify = (f"PDK re-qualification of `{args.supersedes}` (issue #679): solver settings {', '.join(fresh_names)} on {dut_phrase(meta.get('dut_source'), args.supersedes)}; {rc.tool_change_claim(args.supersedes, tools_d, pdk_d)}; {solver_settings_claim(args.supersedes, fresh_names, variant_options, sens(man), variant_effective)}; whether the circuit is unchanged is stated only by the deck comparison. " if args.supersedes else
                 f"Solver settings {', '.join(fresh_names)} on {dut_phrase(meta.get('dut_source'))}. ") if historical else ""
    claim = (
        f"{requalify}Issue #{issue_num} / DR-006. Compare natural-release iq-total for {', '.join(fresh_names)} on {dut_phrase(meta.get('dut_source'))} under the predeclared 1 % rule. Historical columns come from E10 and `{ctrl_summary['record_id']}`. The specification decision is recorded separately."
        if ctrl_summary else
        f"{requalify}EVIDENCE ONLY, NOT a spec claim and NOT a proposed ceiling. Issue #{issue_num} / DR-006: re-run the whole 45-point iq-total grid under the control and solver variants and compare physical settled landings; no Iq ceiling is proposed and no ratified row is changed."
    )
    return {
        "kind": f"solver-sensitivity follow-up (issue #{issue_num})" if ctrl_summary else f"solver-sensitivity replicate (issue #{issue_num})",
        "title": title,
        "claim": claim,
        "variants": names,
        "fresh_variants": fresh_names,
        "baseline_variant": base_name,
        "variant_sources": variant_sources,
        "variant_options": variant_options,
        "variant_effective_options": variant_effective,
        "manifest_sensitivity": sens(man),
        "control_record": ctrl_summary,
        "requests": reqs,
        "points": {n: per[n]["points"] for n in names},
        "comparison": cmp_,
        "baseline_vs_original_text": bvo,
        "sign_units_check": sign_checks,
        "inspection": inspection,
        "limitations": limits,
        "original_record": "sim/iq-top/records/20261009-191705-df85523.json",
    }


def citation_lineage(supersedes: str | None, original: str) -> dict | None:
    """The records a citation of this one has to carry (issue #679): the record it supersedes, and the
    append-only corrections of that record and of the original E10 record's other successors.

    A correction is a record whose ``kind`` says so and whose ``supersedes`` names the record it
    corrects; nothing here edits or re-reads their text, the ids are only listed.
    """
    if not supersedes:
        return None
    recs: dict[str, dict] = {}
    for p in (HERE / "records").glob("*.json"):
        try:
            d = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(d, dict) and d.get("record_id"):
            recs[d["record_id"]] = d
    chain, cur = [], supersedes  # the whole predecessor chain, so corrections of every earlier link are carried too
    while cur and cur not in chain and (cur == supersedes or cur in recs):
        chain.append(cur)
        cur = (recs.get(cur) or {}).get("supersedes")
    family = set(chain) | {rid for rid, d in recs.items() if d.get("supersedes") == original and rid != supersedes}
    corrections = sorted(rid for rid, d in recs.items()
                         if "correction" in str(d.get("kind", "")).lower() and d.get("supersedes") in family)
    return {"superseded": supersedes, "family": sorted(family), "corrections": corrections}


def supersession_fields(pred_id: str | None, per_fresh: dict, fresh_names: list[str], tol: float) -> dict | None:
    """What this record changes against the fresh points of the record it supersedes (issue #679).

    Per fresh variant and corner: whether the superseded record had a settled-window value, whether this
    one does, and the relative current difference where both have one.  A point without a value is an
    unknown (a refused request, or a waveform that could not be graded), never a measured landing, so a
    verdict is compared only where both records graded the point.
    """
    if not pred_id:
        return None
    path = HERE / "records" / f"{pred_id}.json"
    if not path.is_file():
        return None
    pred = json.loads(path.read_text())
    out = {"record": pred_id, "tolerance_rel": tol, "per_variant": {}, "verdict_changes": [], "recovered": [],
           "still_unknown": [], "no_longer_graded": [], "beyond_tolerance": []}
    # A record that predates `fresh_variants` lists the runs it executed under `variants`: the same legacy selection
    # `assemble` uses (`recorded_variants`), so such a predecessor (the original E12 record) is compared, not skipped.
    pred_variants = (pred.get("fresh_variants") if "fresh_variants" in pred else pred.get("variants")) or []
    for n in fresh_names:
        if n not in pred_variants:
            continue
        if n in (pred.get("points") or {}):
            old = pred["points"][n]
        elif n == PHYSICAL_START and pred.get("pairs"):  # a physical-start record keeps its measurements per corner pair
            old = {cid: pair.get("fresh") or {} for cid, pair in pred["pairs"].items()}
        else:
            continue
        new = per_fresh[n]["points"]
        both, worst = 0, None  # None = no pair of physical `ok` currents was compared: unavailable, not a measured zero
        for cid in sorted(new):
            p0, p1 = old.get(cid) or {}, new[cid]
            had, has = p0.get("i_total_a") is not None, p1.get("i_total_a") is not None
            if had and has:
                both += 1
                # The predeclared agreement rule (experiment.json comparison_criterion) is defined on two physical
                # `ok` currents with the smaller one as the denominator; any other pair has no agreement verdict.
                if usable(p0) and usable(p1):
                    rel = rel_diff(p0["i_total_a"], p1["i_total_a"])
                    worst = rel if worst is None else max(worst, rel)
                    if rel > tol:
                        out["beyond_tolerance"].append({"id": cid, "variant": n, "rel": rel})
                if p0["status"] != p1["status"]:
                    out["verdict_changes"].append({"id": cid, "variant": n, "from": p0["status"], "to": p1["status"]})
            elif has:
                out["recovered"].append({"id": cid, "variant": n, "status": p1["status"], "i_total_a": p1["i_total_a"],
                                         "graded_from": p1.get("graded_from", "waveform json"), "previous_reason": p0.get("reason", "")})
            elif had:
                out["no_longer_graded"].append({"id": cid, "variant": n, "previous_status": p0["status"], "reason": p1.get("reason", "")})
            else:
                out["still_unknown"].append({"id": cid, "variant": n, "reason": p1.get("reason", ""), "klt_status": p1.get("klt_status")})
        out["per_variant"][n] = {"points": len(new), "graded_before": sum(p.get("i_total_a") is not None for p in old.values()),
                                 "graded_now": sum(p.get("i_total_a") is not None for p in new.values()), "graded_in_both": both, "max_rel_diff": worst}
    if not out["per_variant"]:  # nothing was compared: no numerical conclusion (not "0 currents beyond tolerance") may be published
        return {"record": pred_id, "tolerance_rel": tol, "unavailable": "the predecessor shares no fresh variant with this record"}
    return out


def recovery_fields(meta: dict, per_fresh: dict, fresh_names: list[str], raw_check: list | None, supersedes: str | None,
                    tol: float) -> dict | None:
    """How this run re-collected and graded evidence a predecessor lost (issue #679); None for an ordinary campaign."""
    raw_points = [{"variant": n, "id": cid, "status": p["status"], "i_total_a": p.get("i_total_a"), "raw_bytes": p.get("raw_bytes"),
                   "raw_points": p.get("raw_points"), "raw_sha256": p.get("raw_sha256"), "reason": p.get("reason", ""),
                   "diagnostics": p.get("diagnostics", [])}
                  for n in fresh_names for cid, p in sorted(per_fresh[n]["points"].items()) if p.get("graded_from") == "rawfile-stream"]
    # A rawfile the stream refused (non-finite sample, bad header, ...) yields no settled current and no hash: it is an
    # unknown with its reason, never a grade (review of #711), so the two are kept in separate lists.
    raw_graded = [x for x in raw_points if x["i_total_a"] is not None and x["raw_sha256"]]
    raw_rejected = [x for x in raw_points if x not in raw_graded]
    assembled = meta.get("assembled")
    # A named, comparable predecessor is always compared: a fresh JSON-only run re-collected by an equivalent fleet job
    # supersedes it just as an assembled or rawfile-graded one does (review of #711).
    supersession = supersession_fields(supersedes, per_fresh, fresh_names, tol)
    if not assembled and not raw_points and not supersession:
        return None
    eq = None
    if raw_check:
        bad = [e for e in raw_check if not e["equal"]]
        rels = [e["rel"] for e in raw_check if e.get("rel") is not None]
        eq = {"corners": len(raw_check), "equal": len(raw_check) - len(bad), "worst_rel": max(rels) if rels else None, "mismatches": bad}
    # what klt itself reported about the missing conversion, per rawfile point: claimed only where a diagnostic says so
    too_large = sum(any("waveform_too_large" in str(dg) for dg in x["diagnostics"]) for x in raw_points)
    return {"assembled": assembled, "raw_graded": raw_graded, "raw_rejected": raw_rejected, "raw_equivalence": eq,
            "raw_equivalence_checked": raw_check is not None,
            "raw_conversion": {"rawfile_points": len(raw_points), "waveform_too_large": too_large},
            "supersession": supersession}


def raw_equivalence_statement(rec: dict) -> str:
    """What the live check of `grade_raw` against klt's converted corners actually showed, from the measured counts only."""
    eq = rec.get("raw_equivalence")
    if not eq and rec.get("raw_equivalence_checked") is False:
        return ("no live equivalence check of `grade_raw` was run on this record (the comparison against klt's converted "
                "waveform is enabled only for assembled runs), so the rawfile grade is not shown equal to the JSON-waveform grade here")
    if not eq:
        return ("no live equivalence check of `grade_raw` was obtained on this run (no corner had both a klt-converted waveform "
                "and a kept rawfile), so the rawfile grade is not shown equal to the JSON-waveform grade here")
    if eq["equal"] == eq["corners"]:
        return (f"`grade_raw` gave the identical grade as the JSON waveform at {eq['equal']} of {eq['corners']} corner(s) that "
                "had both (live equivalence above); that is the whole evidence of equivalence")
    return (f"`grade_raw` gave the identical grade as the JSON waveform at only {eq['equal']} of {eq['corners']} corner(s) that "
            "had both (live equivalence above, mismatches listed): the rawfile grade is NOT shown equivalent")


def raw_conversion_statement(rec: dict) -> str:
    """Why these points have no JSON waveform, from klt's recorded diagnostics only."""
    conv = rec.get("raw_conversion") or {}
    n, big = conv.get("rawfile_points", 0), conv.get("waveform_too_large", 0)
    if n and big == n:
        return "klt reported `waveform_too_large` (a rawfile over `options.waveform_max_bytes`, 1 GiB) for each, and delivered no JSON conversion"
    if big:
        return (f"klt reported `waveform_too_large` (a rawfile over `options.waveform_max_bytes`, 1 GiB) for {big} of {n}; "
                f"for the other {n - big} it delivered no JSON waveform and recorded no size-limit diagnostic")
    return "klt delivered no JSON waveform for them and recorded no size-limit (`waveform_too_large`) diagnostic, so the cause is not established"


def recovery_lines(rec: dict, requests: dict | None = None) -> list[str]:
    """The record's re-covered evidence: assembled jobs, rawfile-graded points, their live equivalence, the delta.

    ``requests`` is the record's own ``requests`` block: the CURRENT outcome of a split that holds no job is read from it
    (what the request directory holds now, after any retry), and only a split it does not describe falls back to the
    assembly's collect history, which is the earlier outcome a later retry may have replaced."""
    asm, raw, eq, sup = rec.get("assembled"), rec.get("raw_graded") or [], rec.get("raw_equivalence"), rec.get("supersession")
    L = ["", "## Re-covered evidence (issue #679)"]
    if asm:
        # the latest recorded outcome of each split; "refused" language only for an established refusal, else the outcome itself
        standing = {r["split"]: r for r in asm.get("results", []) if r.get("split")}
        def current(k: str) -> dict | None:
            split = _split_key(k)
            req = (((requests or {}).get(split[0]) or {}).get("split_by_process") or {}).get(split[1]) if split else None
            return req if req and req.get("outcome") and req["outcome"] != sim_common.NOT_SUBMITTED else None

        def no_job(k: str) -> str:
            r = standing.get(k) or {}
            if (cur := current(k)) is not None:  # the split's present state: a retry may have replaced the assembled outcome
                r = {"status": cur["outcome"], "refused": cur.get("outcome_error_code") == "batch_no_capacity"}
            if r.get("refused"):
                return "no job (refused before launch)"
            return f"no job id recorded; outcome: {str(r.get('status') or 'not recorded')[:160]}; whether any corner ran is unknown"
        jrec = asm.get("job_records") or {}
        jobs = ", ".join(f"`{k}` -> {'`' + j + '`' if j else no_job(k)}"
                         + (f" (from record `{jrec[k]}`)" if j and jrec.get(k) else "")
                         for k, j in sorted((asm.get("jobs") or {}).items()))
        frs = asm.get("from_records") or ([asm["from_record"]] if asm.get("from_record") else [])
        from_txt = ", ".join(f"`{r}`" for r in frs) if frs else f"`{asm.get('from_record')}`"
        runs = f" and run directories {', '.join(f'`{Path(r).name}`' for r in asm.get('from_runs', []))}" if asm.get("from_runs") else ""
        L += [f"- **Run directory assembled; nothing re-submitted for its re-collected splits**: `{asm.get('at_utc')}`, from record(s) "
              f"{from_txt}{runs}. Each split's saved deck and request were checked against the campaign's recorded "
              f"sha256 values before any fleet job was re-collected with `klt sim --attach` (a split with no job id re-collected nothing). Jobs: {jobs}.",
              "- Collect history of the run directory (in order; a killed attach is kept as that split's `attemptN/`, its refusal as its `klt.stderr`):"]
        L += [f"  - `{r.get('split')}`: job {('`' + r['job_id'] + '`') if r.get('job_id') else 'none'}, exit {r.get('exit')}, {r.get('status')}"
              for r in asm.get("results", [])]
    rej = rec.get("raw_rejected") or []
    if raw or rej:
        L += [f"- **{len(raw)} point(s) graded from the runner's ASCII rawfile** (`graded_from: rawfile-stream`)"
              + (f"; {len(rej)} more rawfile(s) were refused and stay unknown" if rej else "")
              + f": {raw_conversion_statement(rec)}, so the rawfile the "
              "job kept was streamed once with bounded memory, every sample validated as `load_wave` + `validate_wave` would, and "
              "`grade` run on the first points, the settling windows and the last point; each graded point carries the rawfile's sha256, "
              "size and point count."]
    if raw:
        L += ["| variant | point | status | settled I (uA) | raw bytes | raw points | raw sha256 |", "|---|---|---|---|---|---|---|"]
        L += [f"| {p['variant']} | {p['id']} | {p['status']} | {f_ua(p['i_total_a'])} | {p['raw_bytes']} | {p['raw_points']} | `{p['raw_sha256']}` |" for p in raw]
    if rej:
        L += [f"- **Rawfile(s) refused, no grade (unknown, not a measured landing)**: {len(rej)}.",
              "| variant | point | status | reason |", "|---|---|---|---|"]
        L += [f"| {p['variant']} | {p['id']} | {p['status']} | {str(p.get('reason') or 'no reason recorded')[:200]} |" for p in rej]
    if raw or rej:
        L += [f"- **Equivalence of the rawfile-stream grade**: {raw_equivalence_statement(rec)}."]
    if eq:
        worst = f"; worst relative settled-current difference {eq['worst_rel']:.2e}" if eq.get("worst_rel") is not None else ""
        bad = f"; MISMATCHES: {eq['mismatches']}" if eq.get("mismatches") else ""
        L += [f"- **Equivalence of the rawfile-stream grade, live on this run**: {eq['equal']} of {eq['corners']} corner(s) that klt "
              f"converted and also kept the rawfile for give the identical grade dict (`onset` included){worst}{bad}."]
    if sup and sup.get("unavailable"):
        L += [f"- **Delta against the superseded record `{sup['record']}`**: unavailable ({sup['unavailable']}); no agreement-rule conclusion is drawn."]
    elif sup:
        L += [f"- **Delta against the superseded record `{sup['record']}`** (its fresh points; agreement rule {sup['tolerance_rel']:.0%}):",
              "| variant | points | graded before | graded now | graded in both | max rel diff |", "|---|---|---|---|---|---|"]
        L += [f"| {n} | {v['points']} | {v['graded_before']} | {v['graded_now']} | {v['graded_in_both']} | {'N/A' if v['max_rel_diff'] is None else format(v['max_rel_diff'], '.2e')} |"
              for n, v in sup["per_variant"].items()]
        L += [f"- Graded now, no value before (recovered): {len(sup['recovered'])}"
              + (": " + "; ".join(f"`{x['id']}` `{x['variant']}` -> {x['status']} {f_ua(x['i_total_a'])} uA" for x in sup["recovered"]) if sup["recovered"] else "") + ".",
              f"- Verdict changes where both records graded the point: {len(sup['verdict_changes'])}"
              + (": " + "; ".join(f"`{x['id']}` `{x['variant']}` {x['from']} -> {x['to']}" for x in sup["verdict_changes"]) if sup["verdict_changes"] else "") + ".",
              f"- Still without a value (unknown, not a measured landing): {len(sup['still_unknown'])}"
              + (": " + "; ".join(f"`{x['id']}` `{x['variant']}` ({x['klt_status'] or 'no report'}): {x['reason'][:160]}" for x in sup["still_unknown"]) if sup["still_unknown"] else "") + ".",
              f"- Graded before, no value now: {len(sup['no_longer_graded'])}"
              + (": " + "; ".join(f"`{x['id']}` `{x['variant']}` ({x['previous_status']}): {x['reason'][:160]}" for x in sup["no_longer_graded"]) if sup["no_longer_graded"] else "") + ".",
              f"- Settled currents beyond the agreement rule: {len(sup['beyond_tolerance'])}"
              + (": " + "; ".join(f"`{x['id']}` `{x['variant']}` {x['rel']:.2e}" for x in sup["beyond_tolerance"]) if sup["beyond_tolerance"] else "") + "."]
    return L


def _split_key(key: str) -> tuple[str, str] | None:
    """`(variant, process)` of a split request key, or None for a whole-grid key (not a split)."""
    variant, sep, process = key.partition("/split-")
    return (variant, process) if sep and process else None


def _check_split_bytes(key: str, deck: str, request_text: str, hashes: dict, whose: str = "recorded") -> None:
    """The saved deck and request must reproduce the hashes the campaign recorded for this split."""
    if sha256(deck) != hashes.get("deck_sha256") or request_hash(json.loads(request_text)) != hashes.get("request_sha256"):
        raise SystemExit(f"{key}: the split's saved deck/request does not reproduce its recorded hashes ({whose}); refusing to assemble")


CURRENT_MARK = sim_common.CURRENT_MARK  # beside a split's current report/stderr that `assemble` wrote from a source: that outcome's identity
IMPORT_MARK = sim_common.IMPORT_MARK  # inside an attemptN/ that `assemble` archived: the source identity it imported
ATTEMPT_FILES = ("report.json", "klt.stderr", "job.json", sim_common.SUBMISSION_NAME, sim_common.FLEET_STATUS_NAME, sim_common.ERROR_CODE_NAME)
OUTCOME_FILES = ("report.json", "klt.stderr", sim_common.SUBMISSION_NAME, sim_common.ERROR_CODE_NAME)  # what makes a split's current outcome
OCC = "occ:"  # an occurrence identity: names the one attempt that happened (run, split, attempt number), whatever copy of it is read


def _run_identity(run_dir: Path, meta: dict | None = None) -> str:
    """The run a directory holds, as its ``run.json`` names it (the directory's own name only when that names none).

    A run directory can be renamed or downloaded under any name, and two unrelated downloads can share one; the persisted
    ``run_id`` is what a record kept, so it alone names the run an occurrence belongs to."""
    if meta is None:
        try:
            meta = json.loads((run_dir / "run.json").read_text())
        except (OSError, ValueError):
            meta = {}
    rid = meta.get("run_id") if isinstance(meta, dict) else None
    return rid if isinstance(rid, str) and rid else run_dir.name


def _occurrence_ids(d: Path, origin: str) -> tuple[list[str], str]:
    """The occurrence identity of each ``attemptN/`` under ``d`` (oldest first) and of the outcome that would be archived next.

    An attempt `assemble` imported keeps the identity it was imported with (its mark); one a submitting run made itself is
    named by ``origin`` (that run and split) and its attempt number.  The standing outcome is named by the number it takes
    when archived, so it is the same occurrence before and after it becomes history.  A record carries these, so a record
    and the run it was recorded from name every refusal alike."""
    def order(p: Path) -> tuple[int, str]:
        n = p.name[len("attempt"):]
        return (int(n) if n.isdigit() else 0, p.name)

    dirs = sorted((p for p in d.glob("attempt*") if p.is_dir()), key=order)
    return ([_mark_src(ad / IMPORT_MARK, f"{OCC}{origin}#{ad.name}") for ad in dirs],
            _mark_src(d / CURRENT_MARK, f"{OCC}{origin}#{sim_common._next_attempt(d).name}"))


def _mark_src(mark: Path, default: str) -> str:
    """The original source an imported outcome names in its identity mark (``key|src|hash``), else ``default``.

    A directory `assemble` wrote carries the identity each of its outcomes was imported with: reading it again as a
    source must keep that identity, or one original occurrence would be counted again under the directory's name."""
    if mark.is_file():
        parts = mark.read_text().split("|", 2)
        if len(parts) == 3 and parts[1]:
            return parts[1]
    return default


def _source_attempts(d: Path, default_src: str | None = None) -> tuple[list[dict], list[str]]:
    """The earlier attempts a sibling run kept for one split (`attemptN/`, oldest first): each a {file name: text} map,
    with the source identity each carries (its import mark's, else ``default_src``)."""
    def order(p: Path) -> tuple[int, str]:
        n = p.name[len("attempt"):]
        return (int(n) if n.isdigit() else 0, p.name)

    dirs = sorted((p for p in d.glob("attempt*") if p.is_dir()), key=order)
    return ([{n: (ad / n).read_text() for n in ATTEMPT_FILES if (ad / n).is_file()} for ad in dirs],
            [_mark_src(ad / IMPORT_MARK, f"{OCC}{default_src}#{ad.name}" if default_src else str(d)) for ad in dirs])


def _split_submitted_utc(source: dict | None, key: str, process: str) -> str | None:
    """When a split's fleet job was submitted, from the source that submitted it; None when that source does not say.

    `source` is a fresh-variant `variant_sources` entry or a run.json: an assembled one carries each split's own
    submission time; a submitting run carries the time each split's lock was taken (`submit_times`)."""
    src = source or {}
    asm = src.get("assembled") or {}
    given = (asm.get("submitted_utc") or src.get("split_submitted_utc") or src.get("submit_times") or {})
    if key in given or process in given:
        return given.get(key, given.get(process))
    # No per-split receipt: the campaign's or a retry's shared start would date a queued split before its own submit
    # call began, so an older job that has neither is unknown.
    return None


def _splits_from_record(rec: dict, snap_dir: Path, selected=None) -> list[dict]:
    """The splits of a committed solver-sensitivity record: each one's snapshot request and deck, and the job that ran them.

    ``selected(variant, process)`` limits which splits are opened.  A record made with ``record --variant`` snapshots only
    the variants it recorded, yet its ``provenance.hashes`` keep every split's expected inputs for validating later imports,
    so an unselected split's snapshot files are never read (they may not exist)."""
    diags = rec.get("diagnostics") or {}  # a changed-stimulus run keeps its requests beside its comparison
    jobs = {**(rec.get("requests") or {}), **{n: d.get("requests") for n, d in diags.items()}}
    # a recovery record carries its own assembly provenance (per-job times where known); its variant_sources
    # entries only describe the run the jobs were first submitted from, so they must not date a replayed job
    rec_asm = (rec.get("recovery") or {}).get("assembled")
    out = []
    for key, hashes in sorted((rec.get("provenance") or {}).get("hashes", {}).items()):
        split = _split_key(key)
        if not split:
            continue  # a whole-grid attempt, superseded inside its own campaign by the splits
        variant, process = split
        if selected is not None and not selected(variant, process):
            continue
        job = ((jobs.get(variant) or {}).get("job_id") or {}).get(process)
        # the split's recorded history: its earlier attempts, then (a split that never got a job) its final outcome, which
        # is the refusal that ended it; each is archived as an attemptN/ naming this record as its source
        req = ((jobs.get(variant) or {}).get("split_by_process") or {}).get(process) or {}
        messages = [str(m) for m in req.get("failed_earlier_attempts") or []]
        codes = list(req.get("failed_earlier_attempt_codes") or [None] * len(messages))
        ids = list(req.get("failed_earlier_attempt_ids") or [])
        if len(ids) != len(messages) or len(codes) != len(messages):
            ids = [rec["record_id"]] * len(messages)  # an older record names no occurrences: told apart by content
            codes = codes if len(codes) == len(messages) else [None] * len(messages)
        outcome = req.get("outcome")
        out_id = req.get("outcome_id") or rec["record_id"]
        out_code = req.get("outcome_error_code")
        # the final outcome of a split that never got a job is its CURRENT state (what the recorder reads), not an archived attempt
        final = str(outcome) if not job and outcome and outcome != sim_common.NOT_SUBMITTED else None
        attempts = [_message_files(m, c) for m, c in zip(messages, codes)]
        if job and outcome and str(outcome).startswith(_UNGRADEABLE_PREFIXES):
            # a split that HAS a job but whose recorded outcome is a triage line (not a report status): that is the failed
            # collection of this job.  The job is collected again, so the failure is history -- archived once, as the
            # run-directory import archives it -- and never lost because the job id was present
            attempts.append(_outcome_files(str(outcome), out_code))
        if job and req.get("state") == "interrupted":
            # the job's report says the fleet reclaimed it: a later failed collection must not leave this unrecorded
            attempts.append(_interrupted_files(job))
        out.append({"key": key, "variant": variant, "process": process, "job_id": job, "hashes": hashes, "record_id": rec["record_id"],
                    "finals": [{"outcome": final, "src": out_id, "code": out_code}] if final else [], "attempts": attempts, "attempt_src": ids + ([out_id] if len(attempts) > len(ids) else []),
                    "submitted_utc": _split_submitted_utc({"assembled": rec_asm} if rec_asm else (rec.get("variant_sources") or {}).get(variant) or diags.get(variant), key, process) if job else None,
                    "request": _snapshot_split_request(snap_dir, key, variant, process, hashes),
                    "deck": (snap_dir / f"{variant}.netlist.spice").read_text()})
    return out


def _snapshot_split_request(snap_dir: Path, key: str, variant: str, process: str, hashes: dict) -> str:
    """A split's request as the record's snapshot kept it.

    A record made with split snapshots has ``{variant}.split-{process}.request.json``.  A legacy record saved one
    whole-grid ``{variant}.request.json`` per variant: the split is that request narrowed to its process axis -- exactly how
    the runner built it (`build_variant_request`) -- and is accepted only when it reproduces the split's recorded request
    hash, so the reconstruction is verified, never assumed."""
    split_file = snap_dir / f"{variant}.split-{process}.request.json"
    if split_file.is_file():
        return split_file.read_text()
    whole = snap_dir / f"{variant}.request.json"
    if not whole.is_file():
        return split_file.read_text()  # neither snapshot exists: the missing split file is the error (FileNotFoundError)
    req = json.loads(whole.read_text())
    if process not in (req.get("corners") or {}).get("process", []):
        raise SystemExit(f"{key}: the whole-grid snapshot {whole.name} has no process corner {process!r}")
    req["corners"]["process"] = [process]
    if request_hash(req) != hashes.get("request_sha256"):
        raise SystemExit(f"{key}: {whole.name} narrowed to process {process!r} does not reproduce the split's recorded request hash; refusing to assemble")
    return json.dumps(req, indent=2) + "\n"


_NO_JSON, _KLT_ERROR = "NO JSON (klt failed before a report existed): ", "klt error (no corners reported): "
# how `sim_common.load_request_report` words a report it cannot grade, and how `sim_common.request_failure` words a
# submission the client could not see through (a timeout, an interrupted call): none of them is a report status
_UNGRADEABLE_PREFIXES = (_NO_JSON, _KLT_ERROR, sim_common.CLIENT_TIMEOUT, sim_common.SUBMIT_UNRESOLVED)


def _submission_from_text(text: str) -> dict | None:
    """The client's submission record (``submission.json``) whose `sim_common.request_failure` / `attempt_message`
    wording is ``text``, or None when ``text`` is not one of those wordings."""
    if text.startswith(sim_common.CLIENT_TIMEOUT):
        m = re.search(r"within (\d+) s", text)
        return {"outcome": "client_timeout", "timeout_s": int(m.group(1))} if m else None
    if text.startswith(sim_common.SUBMIT_UNRESOLVED):
        m = re.search(r"klt returned exit (-?\d+)", text)
        return {"outcome": "returned", "exit": int(m.group(1))} if m else {"outcome": "submitting"}
    return None


def _message_files(message: str, code: str | None = None) -> dict[str, str]:
    """An archived attempt's files, rebuilt from the message a record kept for it (`sim_common.attempt_message`) and the
    structured ``error.code`` it recorded (None: klt printed none)."""
    sub = _submission_from_text(message)
    if sub is not None:  # the client's own record cannot hold klt's structured code: it rides in the sidecar
        return {sim_common.SUBMISSION_NAME: json.dumps(sub, indent=2) + "\n",
                **({sim_common.ERROR_CODE_NAME: json.dumps({"code": code})} if code else {})}
    return {"klt.stderr": json.dumps({"error": {"message": message, **({"code": code} if code else {})}})}


def _outcome_files(outcome: str, code: str | None = None) -> dict[str, str]:
    """The files whose triage (``sim_common.load_request_report``) yields exactly ``outcome``, and whose
    ``sim_common._error_code`` is ``code``: the envelope carries it where the outcome's wording leaves room, else a sidecar."""
    nj, ke = _NO_JSON, _KLT_ERROR
    sub = _submission_from_text(outcome)
    if sub is not None:  # the client's own record of the call is what yields this outcome (`sim_common.request_failure`)
        return {sim_common.SUBMISSION_NAME: json.dumps(sub, indent=2) + "\n",
                **({sim_common.ERROR_CODE_NAME: json.dumps({"code": code})} if code else {})}
    if outcome.startswith(nj):  # the stderr tail is the outcome's text verbatim, so the code cannot ride in it
        return {"report.json": "", "klt.stderr": outcome[len(nj):],
                **({sim_common.ERROR_CODE_NAME: json.dumps({"code": code})} if code else {})}
    if outcome.startswith(ke):
        return {"report.json": json.dumps({"error": {"message": outcome[len(ke):], **({"code": code} if code else {})}})}
    raise SystemExit(f"cannot replay the recorded outcome {outcome[:80]!r}")


def _interrupted_files(job_id: str) -> dict[str, str]:
    """The archived attempt that keeps a fleet interruption (``environment.remote.state`` ``interrupted``) of ``job_id``.

    Both import routes (a run directory's report, a record's request state) build the attempt from this one function, so
    the interruption is archived as the same content, once, however the split reaches the destination."""
    return {"report.json": json.dumps({"status": "error", "error": {"message": f"fleet job {job_id} interrupted: no corner was observed"},
                                       "environment": {"remote": {"job_id": job_id, "state": "interrupted"}}, "corners": []}, indent=2) + "\n"}


def _final_files(final: dict, *, current: bool) -> dict[str, str]:
    """A final outcome's files: a sibling run's own, or a record's recorded outcome replayed.

    A recorded outcome that cannot be replayed is refused while it would be the split's current one; as history
    (a job replaced it) it is kept as the message it recorded."""
    if final.get("files") is not None:
        return final["files"]
    try:
        return _outcome_files(final["outcome"], final.get("code"))
    except SystemExit:
        if current:
            raise
        return _message_files(final["outcome"], final.get("code"))


def _import_ident(key: str, src: str, files: dict[str, str]) -> str:
    """One imported refusal's identity: its split, its source and its content.

    A source that names the occurrence itself (``OCC``: the run and attempt that made it) identifies it alone: the same
    refusal read from a record and from the run it was recorded from is then one event, though the record kept only its
    message.  Any other source (an older record) is told apart by its content."""
    if src.startswith(OCC):
        return f"{key}|{src}|"
    # the submission record joins the identity only when there is one: an outcome without it keeps the identity it had
    sub = files.get(sim_common.SUBMISSION_NAME)
    return f"{key}|{src}|{sha256(files.get('klt.stderr', '') + chr(0) + files.get('report.json', '') + (chr(0) + sub if sub else ''))}"


def _archive_current(d: Path, job_id: str | None) -> None:
    """Archive the split's current report/stderr as the next ``attemptN/``, carrying the import identity it was written with.

    ``job_id`` is the job the split holds once this import is done (None: it never got one).  A launch receipt
    (``job.json``) naming any OTHER job -- or any job when the split has none -- is the superseded attempt's own: it
    moves into that attempt with its report, so the replacement (a refusal or another job) never inherits it."""
    mark = d / CURRENT_MARK
    names = [n for n in OUTCOME_FILES if (d / n).is_file()]
    old_receipt = sim_common.launch_receipt(d)
    if old_receipt and old_receipt["job_id"] and old_receipt["job_id"] != job_id:
        names.append("job.json")
    if names:
        ad = sim_common._next_attempt(d)
        tmp = d / f".import-{ad.name}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        for n in names:
            (tmp / n).write_text((d / n).read_text())
        if mark.is_file():
            (tmp / IMPORT_MARK).write_text(mark.read_text())
        tmp.rename(ad)
        for n in names:
            (d / n).unlink()
    mark.unlink(missing_ok=True)


def _run_manifest(run_dir: Path, meta: dict) -> str:
    """A sibling run's grading manifest: hash-verified (and recovered from its submission revision) when the run
    recorded the hash and revision; a run that recorded neither is read from its own snapshot."""
    if meta.get("manifest_sha256") and (meta.get("git") or {}).get("sha"):
        return submitted_manifest(run_dir, meta)
    return (run_dir / "experiment.json").read_text()


def _record_manifest(rec: dict, prov: dict) -> str:
    """The grading manifest a committed record names: the linked working-tree file when it still hashes to the record's
    ``manifest_sha256``, else the one recovered from the record's run revision by the same hash-verified fallback a run
    uses (`submitted_manifest`) -- a legacy record's link may have moved on since it was made."""
    linked = rc.REPO_ROOT / rec["links"]["manifest"]
    expected = prov.get("manifest_sha256")
    if linked.is_file() and (not expected or sha256(linked.read_text()) == expected):
        return linked.read_text()
    rev = ((rec.get("run_git") or rec.get("git") or {}).get("sha"))
    if expected and rev:
        return submitted_manifest(rc.REPO_ROOT / "build-absent", {"manifest_sha256": expected, "git": {"sha": rev}})
    return linked.read_text()


def split_tag(man: dict, variant: str) -> str:
    """The rate subdirectory of a variant's split: its own declared ramp rate, else the manifest's (older manifests)."""
    spec = ((man.get("solver_sensitivity") or {}).get("variants") or {}).get(variant) or {}
    return sim_common.rate_tag(spec.get("rate_v_per_s", man["measurement"]["rate_v_per_s"]))


def _splits_from_run(run_dir: Path, selected=None) -> list[dict]:
    """Every selected split of a sibling run directory of the same campaign (``run --split-process``), with its own job id.

    ``selected(variant, process)`` limits which splits are opened.  The run's ``hashes`` keep every split's expected
    inputs for validating later imports, so an unselected split's files are never read (one may be missing: a split
    whose preparation failed has no request or deck)."""
    meta = reconcile_unfinished_retries(json.loads((run_dir / "run.json").read_text()), run_dir)
    # the hash-verified manifest: a run that predates the per-run snapshot is recovered from its submission revision
    man = json.loads(_run_manifest(run_dir, meta))
    out = []
    for key, hashes in sorted((meta.get("hashes") or {}).items()):
        split = _split_key(key)
        if not split:
            continue
        variant, process = split
        if selected is not None and not selected(variant, process):
            continue
        d = run_dir / key / STATE / split_tag(man, variant)
        rep, _ = sim_common.load_request_report(d, run_dir, rc.REPO_ROOT)
        remote = ((rep or {}).get("environment") or {}).get("remote") or {}
        err = d / "klt.stderr"
        # its archived attempts are history; (a split that never got a job) its current report/stderr is its CURRENT
        # outcome, kept as such until a replacement arrives
        run_id = _run_identity(run_dir, meta)
        origin = f"{run_id}/{key}"
        attempts, attempt_srcs = _source_attempts(d, origin)
        files = {n: (d / n).read_text() for n in OUTCOME_FILES if (d / n).is_file()}
        collected = bool(rep and remote.get("job_id"))  # a collected job's report is its log, not an outcome of this split
        # The job a split was given outlives a failed collection: a collected report names it, else the launch receipt
        # the run kept, else the job map of an assembled run.  A split with none never got a job.
        job_id = remote.get("job_id") if rep else None
        if not job_id:
            job_id = (sim_common.launch_receipt(d) or {}).get("job_id")
        if not job_id and sim_common._error_code(d) != "batch_no_capacity":
            # an affirmative refusal is the split's newer outcome: a job map left stale by an interrupted retry must not
            # outvote it (the record route already reports no job)
            job_id = ((meta.get("assembled") or {}).get("jobs") or {}).get(key)
        # a refusal is the output of a split that never got a job; a failed collection of a known job is kept as history
        # (its diagnostic), and the job is collected again -- the corners stay unknown until a gradeable artifact arrives
        keep_final = bool(files) and not collected
        if collected and sim_common.report_dict_interrupted(rep):  # the interruption is history behind the job's next collection
            attempts.append(_interrupted_files(remote["job_id"]))
            attempt_srcs.append(_occurrence_ids(d, origin)[1])
        submitted = _split_submitted_utc(meta, key, process) if job_id else None
        old_pair = ((meta.get("assembled") or {}).get("superseded") or {}).get(key)
        if job_id and old_pair and old_pair.get("job_id") == job_id \
                and ((meta.get("assembled") or {}).get("jobs") or {}).get(key) != job_id:
            submitted = old_pair.get("submitted_utc")  # the receipt of an interrupted replacement: its own job's time
        # an assembled source run carries each job's verified source record: it follows the job it names, and only that job
        asm_src = meta.get("assembled") or {}
        job_record = (asm_src.get("job_records") or {}).get(key) if job_id and (asm_src.get("jobs") or {}).get(key) == job_id else None
        out.append({"key": key, "variant": variant, "process": process, "hashes": hashes, "run_id": run_id,
                    "job_id": job_id, "record_id": job_record,
                    "submitted_utc": submitted,
                    "request": (d / "request.json").read_text(), "deck": (d / "netlist.spice").read_text(),
                    "finals": [{"files": files, "src": _occurrence_ids(d, origin)[1]}] if keep_final else [],
                    "attempts": attempts, "attempt_src": attempt_srcs})
    return out


def _refuse_older_record_with_its_run(sources: list[dict], run_dir: Path | None, man: dict, pred: dict | None) -> None:
    """Refuse a split that holds refusals named only by a record id together with refusals of the run that record names.

    An older record names no occurrences, so the two cannot be told apart and each refusal would count twice.  ``run_dir``
    is the assembled run being continued, whose imported identities count too.  A record that is neither ``pred`` nor in
    ``records/`` is not recognised."""
    for key in sorted({s["key"] for s in sources}):
        srcs = {str(e["src"]) for s in sources if s["key"] == key for e in s["events"]}
        if run_dir:
            d = run_dir / key / STATE / split_tag(man, _split_key(key)[0])
            marks = list(d.glob(f"attempt*/{IMPORT_MARK}"))
            if any((d / n).is_file() for n in OUTCOME_FILES):
                marks.append(d / CURRENT_MARK)
            srcs |= {_mark_src(m, "") for m in marks}
        for rid in sorted(x for x in srcs if x and not x.startswith(OCC)):
            path = HERE / "records" / f"{rid}.json"
            rec = pred if pred and pred["record_id"] == rid else json.loads(path.read_text()) if path.is_file() else {}
            run = ((rec.get("variant_sources") or {}).get(_split_key(key)[0]) or {}).get("run_id")
            if run and any(x.startswith(f"{OCC}{run}/") for x in srcs):
                raise SystemExit(
                    f"split {key}: record {rid} does not identify its attempts, so it cannot be combined with run {run} "
                    f"that it was recorded from (or a copy assembled from that run): the same refusal would count twice. "
                    f"Import the run directory alone (it keeps each attempt's own files) or the record alone, into a new "
                    f"--run-id; nothing was changed")


def cmd_assemble(args) -> int:
    """Re-collect a finished split campaign's fleet jobs into ONE run directory; see `_assemble`.

    The split directories this command changes are owned (``sim_common.submit_lock``) before anything in the run
    directory is written, and stay owned until it returns."""
    with contextlib.ExitStack() as locks:
        return _assemble(args, locks)


def _assemble(args, locks: contextlib.ExitStack) -> int:
    """Re-collect a finished split campaign's fleet jobs into ONE run directory (issue #679).

    Nothing is submitted.  Each split is ``klt sim --attach JOB_ID`` (``sim_common.attach_submitted``),
    which re-downloads the job's kept artifacts -- the rawfile klt left unconverted included -- so
    ``record`` grades every corner from the artifact the recorded job produced.  ``--from-record``
    takes the committed split requests and decks of a solver-sensitivity record; ``--from-run`` a
    sibling run directory of the same campaign; ``--variant`` / ``--process`` select splits.  Every
    deck and request is checked against the hashes the source recorded before anything is reserved
    or downloaded.  A split that never got a job (a refused attempt) keeps its source's
    latest outcome -- klt's stdout and the ``klt.stderr`` carrying the refusal envelope -- as its
    CURRENT report, so the record quotes the refusal as that split's outcome, exactly as the
    submitting run would have; earlier refusals are its ``attemptN/``.  When a replacement job
    arrives, the standing outcome is archived as an ``attemptN/`` exactly once, whichever order
    the sources were imported in.  A split already in the run directory with a usable report is refused; one whose attach
    died (no usable report) is re-collected, its dead attempt archived.
    """
    evidence_store.preflight_or_exit()
    if not args.from_record and not args.from_run:
        raise SystemExit("assemble needs --from-record and/or --from-run")
    existing = None
    if args.add:
        saved = BUILD / args.run_id / "run.json" if args.run_id else None
        if saved is None or not saved.is_file():
            raise SystemExit("--add continues an assembled run directory: pass its --run-id")
        if not isinstance((json.loads(saved.read_text()).get("assembled") or {}).get("jobs"), dict):
            raise SystemExit(f"--add continues an ASSEMBLED run directory: {args.run_id} holds no assembly metadata; nothing was changed")
        # the run record is read, extended and published under one owner: a second `--add` would otherwise start from the
        # same record and the later write would drop the split the earlier one added
        try:
            locks.enter_context(sim_common.run_lock(BUILD / args.run_id))
        except sim_common.SubmitInFlight as err:
            raise SystemExit(f"{args.run_id}: {err}; nothing was changed") from None
        existing = reconcile_unfinished_retries(json.loads(saved.read_text()), saved.parent)
    pred = json.loads(Path(args.from_record).read_text()) if args.from_record else None
    snap_dir = rc.REPO_ROOT / pred["links"]["netlist_snapshots"] if pred else None
    # With no --variant the splits replayed are the variants the record itself recorded: a `record --variant X` writes
    # snapshots for X only, though its provenance.hashes keep every split's inputs.  Those omitted splits are never
    # opened here, yet their hashes still bind later imports through `expected` below.
    # A --variant selector narrows what is replayed from EACH source, never what the record is asked for beyond what it
    # recorded: it may name a split only a sibling run holds, and the record has no snapshot for that one.
    # `variants` of a committed record also lists its joined historical control columns, whose whole-grid job ids are not
    # per-process splits: only `fresh_variants` (when the record has it) names variants whose splits this record ran.
    recorded_variants = list(((pred or {}).get("fresh_variants") if "fresh_variants" in (pred or {}) else (pred or {}).get("variants")) or [])
    if recorded_variants:
        recorded_variants += list((pred or {}).get("diagnostics") or {})
    def cli_selected(variant: str, process: str) -> bool:  # the selection is applied before a source's split files are opened
        return (not args.variant or variant in args.variant) and (not args.process or process in args.process)

    def wanted(variant: str, process: str) -> bool:
        return (not recorded_variants or variant in recorded_variants) and cli_selected(variant, process)
    # Each source run directory is read (run.json, split reports, receipts, inputs) under its own run lock, held until
    # this command returns: an overlapping `run --retry-failed` on the source cannot change a split's job between the
    # job read and the later reads of its time or the validation.  The run being continued is already owned above.
    held = {(BUILD / args.run_id).resolve()} if existing is not None else set()
    for r in args.from_run:
        src_dir = Path(r).resolve()
        if not (src_dir / "run.json").is_file():
            raise SystemExit(f"--from-run {r}: no run.json there; nothing was changed")
        if src_dir in held:
            continue
        try:
            locks.enter_context(sim_common.run_lock(src_dir))
        except sim_common.SubmitInFlight as err:
            raise SystemExit(f"{src_dir.name}: {err}; nothing was changed") from None
        held.add(src_dir)
    sources = (_splits_from_record(pred, snap_dir, wanted) if pred else []) + \
              [s for r in args.from_run for s in _splits_from_run(Path(r).resolve(), cli_selected)]
    # The hashes a split MUST reproduce: what the run being continued already holds, else the predecessor record's,
    # else (a split no earlier source knew) the source's own.  A replacement is bound to these, never only to
    # hashes it carries itself, so a changed deck or request cannot be attached under the original split key.
    expected: dict[str, dict] = {}
    for k, h in {**((existing or {}).get("hashes") or {}), **((existing or {}).get("expected_hashes") or {})}.items():
        expected[k] = h
    for s in (x for x in sources if pred and x["key"] in ((pred.get("provenance") or {}).get("hashes") or {})):
        expected.setdefault(s["key"], s["hashes"])
    # A partial campaign still holds the inputs of the splits it has not collected (`expected_hashes`, beside the
    # `hashes` of those it has): a record's provenance and a run directory's run.json both carry them, and an
    # incoming split is checked against them whichever way the partial campaign is replayed.
    runs_meta = [json.loads((Path(r).resolve() / "run.json").read_text()) for r in args.from_run]
    for carried in ((pred.get("provenance") or {}) if pred else {}, *runs_meta):
        for k, h in {**(carried.get("hashes") or {}), **(carried.get("expected_hashes") or {})}.items():
            if _split_key(k):
                expected.setdefault(k, h)
    for s in sources:
        expected.setdefault(s["key"], s["hashes"])
    if args.variant or args.process:  # re-collect a selection: one re-submitted split, or the dead splits of an assembled run
        def selected(s: dict) -> bool:
            return (not args.variant or s["variant"] in args.variant) and (not args.process or s["process"] in args.process)
        # applied while loading, before merging: an unselected split's two jobs must not block recovering a selected one
        sources = [s for s in sources if selected(s)]
    for s in sources:  # one ordered event list per source: its archived attempts oldest first, then its latest outcome
        s["events"] = [*({"files": a, "src": src} for a, src in zip(s["attempts"], s["attempt_src"])), *s.get("finals", [])]
    merged: dict[str, dict] = {}
    for s in sources:  # a sibling run's split fills the record's own gap (job id); two jobs for one split is an error
        old = merged.get(s["key"])
        if old is None:
            merged[s["key"]] = dict(s)
            continue
        if s["job_id"] and old["job_id"] and s["job_id"] != old["job_id"]:
            raise SystemExit(f"split {s['key']} appears in two sources, both with a job")
        base, other = (s, old) if (s["job_id"] and not old["job_id"]) else (old, s)
        out = dict(base)
        if out["job_id"] and not out.get("submitted_utc") and other["job_id"] == out["job_id"]:
            out["submitted_utc"] = other.get("submitted_utc")  # one job named by two sources: whichever knows its time supplies it
        if out["job_id"] and not out.get("record_id") and other["job_id"] == out["job_id"]:
            out["record_id"] = other.get("record_id")  # likewise its citation: whichever source knows the record naming the job
        # every refusal is history of the split, whichever source supplies the job: all kept, each source's events in
        # their own order, sources in the order given (a source's standing outcome stays ahead of the next source's events)
        # an occurrence both sources carry (a record, and the assembled directory that imported it) is one event: per
        # identity the merged list holds as many as the source with the most; identical outcomes of distinct attempts
        # within one source still count separately
        held = {}
        for ev in old["events"]:
            ident = _import_ident(s["key"], ev["src"], _final_files(ev, current=False))
            held[ident] = held.get(ident, 0) + 1
        local: dict[str, int] = {}
        extra = []
        for ev in s["events"]:
            ident = _import_ident(s["key"], ev["src"], _final_files(ev, current=False))
            local[ident] = local.get(ident, 0) + 1
            if local[ident] > held.get(ident, 0):
                extra.append(ev)
        out["events"] = [*old["events"], *extra]
        merged[s["key"]] = out
    sources_all = sources
    sources = [merged[k] for k in sorted(merged) if merged[k]["job_id"] or merged[k]["events"]]
    if not sources:
        raise SystemExit("no split request found in the given sources")
    for s in sources_all:  # every contributing source, merged or not: its saved inputs, its own recorded hashes and the split's expected ones agree
        _check_split_bytes(s["key"], s["deck"], s["request"], s["hashes"], "the source's own record")
        _check_split_bytes(s["key"], s["deck"], s["request"], expected[s["key"]], "the split's expected inputs")
    # Every declaration of a split's inputs must agree with every other, in whatever order the sources were given: the
    # first-seen hash above only picks the one to bind to, so a replacement imported ahead of a partial campaign (or
    # added to it later) must not displace that campaign's conflicting declaration.
    declared: dict[str, list[tuple[str, dict]]] = {}
    def declare(key: str, hashes: dict, whose: str) -> None:
        if _split_key(key) and hashes:
            declared.setdefault(key, []).append((whose, hashes))
    for whose, m in (("the run being continued", existing), ("the predecessor record", (pred.get("provenance") or {}) if pred else None),
                     *((f"--from-run {r}", rm) for r, rm in zip(args.from_run, runs_meta))):
        for field in ("hashes", "expected_hashes"):
            for k, h in ((m or {}).get(field) or {}).items():
                declare(k, h, f"{whose} ({field})")
    for s in sources_all:
        declare(s["key"], s["hashes"], "a source's own record")
    for k, decls in sorted(declared.items()):
        clash = [w for w, h in decls[1:] if h != decls[0][1]]
        if clash:
            raise SystemExit(f"split {k}: the sources declare different inputs (deck/request hashes): "
                             f"{decls[0][0]} disagrees with {', '.join(clash)}; a replacement cannot rebind a split's inputs")
    identity = [(m.get("dut_sha256") or (m.get("provenance") or {}).get("dut_sha256"), m.get("manifest_sha256") or (m.get("provenance") or {}).get("manifest_sha256"))
                for m in ([e for e in (existing, pred) if e] + runs_meta)]
    if len(set(identity)) != 1:
        raise SystemExit(f"the sources are not one campaign (dut/manifest sha256 differ): {identity}")
    # `record` publishes ONE testbench hash for the whole run, so every source that names one must name the same: a
    # variant built on another schematic (a different load, say) is another campaign even when its DUT and manifest
    # match and each split matches its own deck.  A source that records none (a legacy record) says nothing either way.
    testbenches = sorted({t for m in ([e for e in (existing, pred) if e] + runs_meta)
                          if (t := m.get("testbench_sha256") or (m.get("provenance") or {}).get("testbench_sha256"))})
    if len(testbenches) > 1:
        raise SystemExit(f"the sources are not one campaign (testbench sha256 differ): {[t[:12] for t in testbenches]}")
    # One variant is one deck (`record` writes a single deck per variant): the splits of a variant, whichever process
    # key and whichever source declares them, must share it -- a source built on a different testbench load would
    # otherwise be accepted per split and then fail to replay from the one deck the record keeps.
    decks_by_variant: dict[str, dict[str, list[str]]] = {}
    for k, decls in declared.items():
        for whose, h in decls:
            if h.get("deck_sha256"):
                decks_by_variant.setdefault(_split_key(k)[0], {}).setdefault(h["deck_sha256"], []).append(f"{k} ({whose})")
    for variant, by_deck in sorted(decks_by_variant.items()):
        if len(by_deck) > 1:
            seen_decks = "; ".join("%s: %s" % (d[:12], ", ".join(w[:2])) for d, w in sorted(by_deck.items()))
            raise SystemExit(f"variant {variant}: the sources' splits were built from different decks ({seen_decks}); "
                             "one variant has one deck")
    base = existing or pred or runs_meta[0]
    prov = base.get("provenance") or base
    manifest_text = _record_manifest(pred, prov) if pred else _run_manifest(Path(args.from_run[0]).resolve(), runs_meta[0])
    if sha256(manifest_text) != prov["manifest_sha256"]:
        raise SystemExit("the submitted experiment.json does not reproduce the campaign's recorded manifest hash")
    gi = cr.git_state()
    submitted = json.loads(manifest_text)

    def split_dir_of(run: Path, key: str) -> Path:
        return run / key / STATE / split_tag(submitted, _split_key(key)[0])

    def collected(s: dict) -> bool:  # a split with a usable report is in the run; a dead attach (killed, empty report) is re-collected
        # the IQ campaign's own retry test: a report whose every corner errored (a reclaimed job) holds no result
        return sim_common.report_usable(split_dir_of(BUILD / args.run_id, s["key"]) / "report.json", require_corner_result=True)

    def own_splits(run_dir: Path) -> None:
        """Own every split directory this command will change, or refuse without having changed anything.

        An overlapping `assemble` (or a `run`/attach) on the same split holds its lock: this command must not update the
        job map, archive the receipt or write a report under it -- the active collection stays intact."""
        for s in sources:
            try:
                locks.enter_context(sim_common.submit_lock(split_dir_of(run_dir, s["key"])))
            except sim_common.SubmitInFlight as err:
                raise SystemExit(f"{s['key']}: {err}; nothing was changed") from None

    if existing:
        own_splits(BUILD / args.run_id)  # the run directory exists: owned before the taken check and every write
    taken = [s["key"] for s in sources if args.run_id and collected(s)]
    if taken:
        raise SystemExit(f"splits already in {BUILD / args.run_id}: {taken}")
    _refuse_older_record_with_its_run(sources_all, BUILD / args.run_id if existing else None, submitted, pred)
    # Everything the new run.json needs is read here, before the run ID is reserved: a source missing one of these
    # must not leave a run directory that refuses the same ID on retry.
    absent = [k for k in ("dut_sha256", "testbench_sha256", "manifest_sha256") if not prov.get(k)]
    if absent and not existing:
        raise SystemExit(f"the source records no {', '.join(absent)}; cannot assemble a run from it")
    dut_source = base.get("dut_source") or (  # a record from before `dut_source` existed: keep its known hash, say the revision is not known
        {"kind": "unrecorded-revision", "sha256": prov["dut_sha256"], "revision": None,
         "note": "the source record predates dut_source and names no committed revision; the DUT is identified by its sha256 only"}
        if not existing else None)
    run_id, run_dir, now = sim_common.open_run(BUILD, args.run_id, gi["sha"], reuse="allow" if existing else None)
    if not existing:
        locks.enter_context(sim_common.run_lock(run_dir))  # just reserved: nothing else holds it yet
        own_splits(run_dir)
    def fresh_of(m: dict) -> list:  # a committed record's `variants` lists its joined control columns too; a run.json's are fresh
        return list(m.get("fresh_variants") or []) if "fresh_variants" in m else list(m.get("variants") or [])

    variants = list(dict.fromkeys([*fresh_of(existing or {}), *fresh_of(base), *(s["variant"] for s in sources)]))
    assembled = (existing or {}).get("assembled") or {
        "at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "from_record": pred["record_id"] if pred else None, "from_runs": [], "jobs": {}, "results": []}
    # A source with no job (a replayed refusal) never takes a split's job away: a job, once held, is the split's current
    # outcome and an older source's refusal is only history behind it.
    if pred:  # every record a job is imported from stays cited: an added split's job is found in ITS source record
        from_records = assembled.setdefault("from_records", [assembled["from_record"]] if assembled.get("from_record") else [])
        if pred["record_id"] not in from_records:
            from_records.append(pred["record_id"])
        assembled["from_record"] = assembled.get("from_record") or pred["record_id"]
    held = {k for k, j in assembled["jobs"].items() if j}
    prior_jobs = dict(assembled["jobs"])
    prior_times = dict(assembled.get("submitted_utc") or {})
    prior_records = dict(assembled.get("job_records") or {})
    assembled["jobs"].update({s["key"]: s["job_id"] for s in sources if s["job_id"] or s["key"] not in held})
    job_records = assembled.setdefault("job_records", {})  # split key -> the committed record its job was imported from
    for s in sources:
        if s["job_id"]:
            if s.get("record_id"):
                job_records[s["key"]] = s["record_id"]
            elif prior_jobs.get(s["key"]) != s["job_id"]:
                job_records.pop(s["key"], None)  # a run directory's job: no record names it
            # (the same job recollected from a run directory keeps the record already known to name it)
    # when each split's job was submitted, as its source says (None = the source does not say, or the split holds no job
    # now: a superseded job's time never stays on its refusal); never the assembly time
    assembled.setdefault("submitted_utc", {}).update(
        {s["key"]: (s.get("submitted_utc") or (prior_times.get(s["key"]) if prior_jobs.get(s["key"]) == s["job_id"] else None))
         if s["job_id"] else None for s in sources if s["job_id"] or s["key"] not in held})
    # (the same job re-imported keeps a time already known; a replacement job gets only its own source's time)
    # The replacement map is on disk before any worker attaches: a job a replacement is about to supersede keeps its
    # (job, time) pair until the replacement's receipt is durable, so an interruption in between replays the receipt
    # that is actually on disk under its own submission time (`_splits_from_run`); cleared once this command completes.
    # (a source with no job over a split that holds one is pending too: its worker may archive the held job's receipt and
    # leave a no-receipt outcome before the map is saved, which `reconcile_unfinished_retries` then follows)
    superseded = {k: {"job_id": j, "submitted_utc": prior_times.get(k), "record_id": prior_records.get(k)} for k, j in prior_jobs.items()
                  if j and (assembled["jobs"].get(k) != j or any(s["key"] == k and not s["job_id"] for s in sources))}
    if superseded:
        assembled["superseded"] = {**(assembled.get("superseded") or {}), **superseded}
    assembled["from_runs"] = list(dict.fromkeys([*assembled["from_runs"], *(str(Path(r).resolve()) for r in args.from_run)]))
    prior_selection = selected_keys(existing) if existing else set()
    meta = existing or {
        "run_id": run_id, "started_utc": None,  # an assembled run submitted nothing: its dates are `assembled.at_utc` and the per-split `assembled.submitted_utc`
        "capacity_wait_s": prov.get("capacity_wait_s"), "split_process": True, "retries": [],
        "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"), "git": base.get("run_git") or base.get("git"),
        "dut_sha256": prov["dut_sha256"], "dut_source": dut_source, "testbench_sha256": prov["testbench_sha256"],
        "manifest_sha256": prov["manifest_sha256"],
    }
    meta.update({"variants": variants, "klt_client": sim_common.klt_version(), "assembled": assembled})
    meta["submission_keys"] = sorted(prior_selection | {s["key"] for s in sources})  # what this assembly selected, not what it retains
    meta.setdefault("hashes", {}).update({s["key"]: expected[s["key"]] for s in sources})
    meta["expected_hashes"] = {**(meta.get("expected_hashes") or {}), **expected}  # also the splits no job came back for yet
    (run_dir / "experiment.json").write_text(manifest_text)
    sim_common._write_atomic(run_dir / "run.json", json.dumps(meta, indent=2) + "\n")

    def one(s: dict) -> dict:  # attach_submitted archives a dead attempt's report and stderr as attemptN/ before re-collecting
        d = split_dir_of(run_dir, s["key"])
        d.mkdir(parents=True, exist_ok=True)
        (d / "netlist.spice").write_text(s["deck"])
        (d / "request.json").write_text(s["request"])
        # A refusal is one event however often its source is re-read: the same run directory is imported again after the
        # refused split was retried there (the refusal moved from its current stderr to `attempt1/`).  What this split's
        # directory already imported is read from the attempts themselves -- each carries its source identity
        # (`IMPORT_MARK`) and appears only once complete (written aside, then renamed) -- so an interrupted import
        # leaves nothing counted and a retry archives it; a refusal beyond the imported count is a genuinely separate one.
        imported: dict[str, int] = {}
        for mark in d.glob(f"attempt*/{IMPORT_MARK}"):
            ident = mark.read_text()
            imported[ident] = imported.get(ident, 0) + 1
        cur_ident = None  # the outcome this import left as the split's current one: it stands at its own place in the order
        cur_mark = d / CURRENT_MARK
        if cur_mark.is_file():
            if any((d / n).is_file() for n in OUTCOME_FILES):  # a receipt alone is an outcome
                cur_ident = cur_mark.read_text()
            else:
                cur_mark.unlink()
        events = s.get("events") or []
        idents = [_import_ident(s["key"], ev["src"], _final_files(ev, current=not s["job_id"] and k == len(events) - 1))
                  for k, ev in enumerate(events)]
        tally: dict[str, int] = {}
        adds_new = False  # does this input carry any event the run directory has not already imported (or stands as current)?
        for ident in idents:
            tally[ident] = tally.get(ident, 0) + 1
            if tally[ident] > imported.get(ident, 0) + (1 if ident == cur_ident else 0):
                adds_new = True
        if cur_ident is not None and cur_ident not in idents and adds_new:
            # This input does not carry the outcome standing from an earlier import (the predecessor was imported by a
            # separate command) and adds something newer: the standing outcome is older than everything this input adds,
            # so it is archived first and keeps its place ahead of the new input's refusals.  An input of only
            # already-recorded events (a replayed older source) leaves the standing outcome where it is.
            _archive_current(d, s["job_id"])
            cur_ident = None
        seen: dict[str, int] = {}
        for k, ev in enumerate(events):
            is_current = not s["job_id"] and k == len(events) - 1  # with no job the latest outcome is the split's current one
            files = _final_files(ev, current=is_current)
            ident = _import_ident(s["key"], ev["src"], files)
            seen[ident] = seen.get(ident, 0) + 1
            if cur_ident == ident and seen[ident] == imported.get(ident, 0) + 1:
                # this event is the outcome already standing: it is history once a later event follows, archived in its own place
                if not is_current:
                    _archive_current(d, s["job_id"])
                    cur_ident = None
                continue
            if seen[ident] <= imported.get(ident, 0):
                continue
            if is_current:
                # the newer outcome supersedes the one standing: that one is history now
                _archive_current(d, s["job_id"])
                cur_ident = None
                for name, text in files.items():
                    (d / name).write_text(text)
                cur_mark.write_text(ident)
                continue
            # each refusal archived as its own attemptN/, the shape `attempt_messages` reads (before any attach)
            ad = sim_common._next_attempt(d)
            tmp = d / f".import-{ad.name}"
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir()
            for name, text in files.items():
                (tmp / name).write_text(text)
            (tmp / IMPORT_MARK).write_text(ident)
            tmp.rename(ad)
        if s["job_id"]:
            _archive_current(d, s["job_id"])  # an outcome this import left standing is replaced by the job: history, once (attach archives any other)
            if not (sim_common.launch_receipt(d) or {}).get("job_id"):
                (d / "job.json").write_text(json.dumps({"job_id": s["job_id"]}))  # the current job's receipt, before any collection can fail
            try:
                return sim_common.attach_submitted(d, s["job_id"], locked=True)  # owned since `own_splits`
            except Exception as err:  # noqa: BLE001 -- the job is known: keep its id and the collection error as the split's outcome
                (d / "job.json").write_text(json.dumps({"job_id": s["job_id"]}))  # the launch receipt: a job that may still be running
                (d / "report.json").write_text("")  # no report: the corners stay unknown, and a re-run re-collects the split
                (d / "klt.stderr").write_text(f"collecting fleet job {s['job_id']} failed: {err!r}")
                sim_common.say(f"[error] attach {s['key']} (job {s['job_id']}) raised: {err!r}")
                return {"job_id": s["job_id"], "exit": None, "status": f"collection failed: {err!r}"}
        held_job = (sim_common.launch_receipt(d) or {}).get("job_id")
        if held_job:  # an older source replayed over a split that already holds a job: the job stays its current outcome
            return {"job_id": held_job, "exit": None, "status": "collection failed: the job's report is not collected"}
        _, saved = sim_common.load_request_report(d, run_dir, rc.REPO_ROOT)  # the refusal this split now stands on
        # the same receipt-aware wording `analyze_state` gives the request: an attempted submission is never "not submitted"
        status = sim_common.request_failure(d, saved)["outcome"] if saved else sim_common.NOT_SUBMITTED
        return {"job_id": None, "exit": None, "status": status,
                "refused": sim_common._error_code(d) == "batch_no_capacity"}  # only the fleet's own structured refusal is one

    results = sim_common.fan_out(one, sources, args.jobs, label=lambda s: s["key"], tag="split")
    meta = json.loads((run_dir / "run.json").read_text())
    for s, r in zip(sources, results):
        if not s["job_id"] and s["key"] in held and "error" not in r:
            # a source with no job over a split that held one: the job map follows what the split's directory ends up
            # holding -- the job still, after an older source was replayed; none, once a newer refusal replaced it
            meta["assembled"]["jobs"][s["key"]] = r.get("job_id")
            if not r.get("job_id"):
                meta["assembled"].setdefault("submitted_utc", {})[s["key"]] = None
                meta["assembled"].setdefault("job_records", {}).pop(s["key"], None)
    for s, r in zip(sources, results):
        if "error" in r:
            # the split's preparation raised: its directory still holds whatever receipt it held, so the job map and the
            # job's submission time follow that receipt -- never a replacement job beside the old job's receipt, which a
            # replay would attach under the replacement's time
            k = s["key"]
            cur = (sim_common.launch_receipt(split_dir_of(run_dir, k)) or {}).get("job_id")
            if s["job_id"] and cur == s["job_id"]:
                continue
            job = cur or prior_jobs.get(k)
            meta["assembled"]["jobs"][k] = job
            times = meta["assembled"].setdefault("submitted_utc", {})
            records = meta["assembled"].setdefault("job_records", {})
            if job and job == prior_jobs.get(k):
                times[k] = prior_times.get(k)
                if prior_records.get(k):  # the job and its source record come back together
                    records[k] = prior_records[k]
                else:
                    records.pop(k, None)
            else:
                times[k] = None
                records.pop(k, None)
    meta["assembled"]["results"].extend(results)
    for s in sources:  # the job map now follows each split's receipt: no superseded pair is needed any more
        (meta["assembled"].get("superseded") or {}).pop(s["key"], None)
    if not meta["assembled"].get("superseded"):
        meta["assembled"].pop("superseded", None)
    sim_common._write_atomic(run_dir / "run.json", json.dumps(meta, indent=2) + "\n")
    print(f"assembled run: {run_dir}")
    return 0


def cmd_record(args) -> int:
    """Record a run.  The run directory is owned (``sim_common.run_lock``) from the read of run.json through the
    snapshot of the split outputs, so an overlapping retry cannot change a job or its measurements between them."""
    evidence_store.preflight_or_exit()
    if not (BUILD / args.run_id / "run.json").is_file():  # before the lock: taking it would create the missing directory
        raise SystemExit(f"{args.run_id}: no such run (no run.json); nothing was recorded")
    with contextlib.ExitStack() as locks:
        try:
            locks.enter_context(sim_common.run_lock(BUILD / args.run_id))
        except sim_common.SubmitInFlight as err:
            raise SystemExit(f"{args.run_id}: {err}; nothing was recorded") from None
        return _record(args)


def _record(args) -> int:
    run_dir = BUILD / args.run_id
    meta = reconcile_unfinished_retries(json.loads((run_dir / "run.json").read_text()), run_dir)
    manifest = submitted_manifest(run_dir, meta)
    man = json.loads(manifest)
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    gi = cr.git_state()
    now = datetime.now(timezone.utc)
    record_id = f"{now:%Y%m%d}-{now:%H%M%S}-{meta['git']['sha']}-{SLUG_SUFFIX}"
    rec_dir, sdir = HERE / "records", HERE / "netlist-snapshots" / record_id
    cdir = evidence_store.stage_dir_for(rc.SLUG, record_id)  # git-ignored scratch; stored below
    sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", cdir, sdir,
                                evidence_store.manifest_path(rc.SLUG, record_id)))
    fresh_names = list(args.variant) if args.variant else list(meta.get("variants") or variant_names(man))
    if PHYSICAL_START in fresh_names or PHYSICAL_START in meta.get("variants", []):
        if meta["variants"] != [PHYSICAL_START] or fresh_names != meta["variants"]:
            raise SystemExit("record the physical-start diagnostic on its own")
        if args.control_record or args.control_variant or args.control_prefix:
            raise SystemExit("physical-start uses its predeclared E12c Gear control")
    grid_names = [n for n in fresh_names if not is_diagnostic(man, n)]
    if not grid_names:
        raise SystemExit("record a changed-stimulus run together with the grid setting it is declared against")
    claims = split_job_claims(run_dir, meta, man)  # the whole campaign's, before anything is graded or selected
    traces: dict = {}
    raw_check = [] if meta.get("assembled") else None  # an assembled run also proves grade_raw against its converted corners
    per_fresh = {n: analyze_variant(n, run_dir, man, traces, raw_check=raw_check) for n in fresh_names}
    fresh_allp = [p for n in fresh_names for p in per_fresh[n]["points"].values()]
    pdk_d, tools_d = sim_common.record_pdk_tools(
        pdk, pin, meta, fresh_allp, [per_fresh[n]["requests"] for n in fresh_names],
        fleet_note=None, xschem_note=None,
    )
    pdk_d.update(sim_common.fleet_pdk_fields(
        (p for n in fresh_names for p in runner_pdks(per_fresh[n]["requests"])), pin))
    if fresh_names == [PHYSICAL_START]:
        errors = input_errors_by_request(run_dir, meta, man, per_fresh)
        fields = physical_start_fields(man, per_fresh[PHYSICAL_START], errors)
    else:
        grid = {n: per_fresh[n] for n in grid_names}
        fields = full_grid_fields(args, run_dir, meta, man, grid, pdk_d, tools_d, pin, claims=claims)
        fields["physical_start_replicate"] = physical_start_replicate(grid, meta, man, sens(man)["comparison_criterion"]["agreement_rel_tol"])
        if len(grid_names) != len(fresh_names):
            fields["diagnostics"] = diagnostic_fields(man, meta, per_fresh, grid_names, run_dir, claims)
            fields["title"] += " with changed-stimulus diagnostics"
            fields["claim"] += (f" The changed-stimulus runs {', '.join(n for n in fresh_names if n not in grid_names)} are "
                                "recorded beside setting A at one corner each; they are diagnostic evidence and qualify nothing.")
            fields["limitations"].append(
                "A changed-stimulus diagnostic alters one declared input at one corner. Its landing is compared with its "
                "control's by the same grading code, but it is not a grid setting and no maximum or agreement uses it.")
    cdir.mkdir(parents=True)
    sdir.mkdir(parents=True)
    (sdir / "experiment.json").write_text(manifest)
    for n in fresh_names:
        _snapshot_variant_outputs(n, run_dir, man, sdir, cdir, traces)
    fresh_decks = {f"{n}.netlist.spice": (sdir / f"{n}.netlist.spice").read_text()
                   for n in fresh_names if (sdir / f"{n}.netlist.spice").is_file()}
    deck_cmp = rc.predecessor_deck_comparison(args.supersedes, fresh_decks) if fresh_decks else None
    fresh_jobs = {n: per_fresh[n]["requests"].get("job_id") for n in grid_names}
    source_rev_note = (
        f"`{meta['git']['sha']}` on `{meta['git']['branch']}` (working tree dirty at submit time: {meta['git']['dirty']}); "
        f"record written at `{gi['sha']}` (dirty: {gi['dirty']}); `capacity_wait_s={meta.get('capacity_wait_s')}` on initial submit"
        + (f"; {len(meta.get('retries', []))} retry submission(s) recorded in run.json" if meta.get("retries") else "")
        + ". Each deck/request is identified by the sha256 values below."
    )
    staged = any(p.is_file() for p in cdir.rglob("*"))
    art_manifest, art_summary = evidence_store.store_or_exit(rc.SLUG, record_id, cdir) if staged else (None, None)
    links = {
        "record": f"sim/iq-top/records/{record_id}.md",
        "json": f"sim/iq-top/records/{record_id}.json",
        "artifact_manifest": str(art_manifest.relative_to(rc.REPO_ROOT)) if art_manifest else None,
        "artifact_summary": str(art_summary.relative_to(rc.REPO_ROOT)) if art_summary else None,
        "netlist_snapshots": f"sim/iq-top/netlist-snapshots/{record_id}/",
        "driver": "sim/iq-top/run_iq_sensitivity.py",
        "manifest": f"sim/iq-top/netlist-snapshots/{record_id}/experiment.json",
        "original_record": "sim/iq-top/records/20261009-191705-df85523.md",
    }
    ctrl_summary = fields.get("control_record")
    if ctrl_summary:
        links["control_record"] = ctrl_summary["record_path"].removesuffix(".json") + ".md"
    record = {
        "record_id": record_id,
        **fields,
        "source_revision_note": source_rev_note,
        "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": args.author or cr.default_author(),
        "supersedes": args.supersedes,
        "dut_source": meta.get("dut_source") or {**rc.WORKING_TREE_DUT, "sha256": None},
        "predecessor_deck_comparison": deck_cmp,
        "pdk": pdk_d,
        "tools": tools_d,
        "git": gi,
        "run_git": meta["git"],
        "provenance": {
            "dut_sha256": meta["dut_sha256"],
            "testbench_sha256": meta["testbench_sha256"],
            "manifest_sha256": meta["manifest_sha256"],
            "capacity_wait_s": meta.get("capacity_wait_s"),
            "retries": meta.get("retries", []),
            "hashes": meta.get("hashes", {}),
            # inputs of the splits of a partial campaign that no job came back for yet: a replay is bound to them too
            **({"expected_hashes": uncollected} if (uncollected := {k: h for k, h in (meta.get("expected_hashes") or {}).items()
                                                                    if k not in (meta.get("hashes") or {})}) else {}),
        },
        "fleet_pdk_note": sim_common.fleet_pdk_sentence(
            pdk_d, "the host pin is " + pin["open_pdks_commit"]),
        "fleet_note": f"fresh jobs {fresh_jobs}; runner klt {tools_d['fleet_runner_klt']}; fleet ngspice {tools_d['fleet_ngspice']}; client {meta['klt_client']}; capacity_wait_s={meta.get('capacity_wait_s')}; batch.runner_version_check=warn",
        "links": links,
    }
    if args.supersedes:
        # every record kind carries links["original_record"]; only the full-grid schema repeats it at the top level
        lineage = citation_lineage(args.supersedes, Path(record.get("original_record") or links["original_record"]).stem)
        if lineage:
            record["citation_lineage"] = lineage
            for rid in sorted(set(lineage["family"]) | set(lineage["corrections"])):
                links[f"lineage_{rid}"] = f"sim/iq-top/records/{rid}.md"
    tol = fields["comparison"]["tolerance"] if "comparison" in fields else sens(man)["comparison_criterion"]["agreement_rel_tol"]
    recovery = recovery_fields(meta, per_fresh, fresh_names, raw_check, args.supersedes, tol)
    if recovery:
        record["recovery"] = recovery
        raw_n, rej_n = len(recovery["raw_graded"]), len(recovery["raw_rejected"])
        if raw_n or rej_n:
            gb = sum(p["raw_bytes"] or 0 for p in recovery["raw_graded"]) / 1e9
            # the physical-start schema has no limitations list of its own; its record gets one for this text
            record.setdefault("limitations", []).append(
                f"{raw_n} point(s) are graded from the runner's ASCII rawfile, not from klt's JSON waveform "
                f"({raw_conversion_statement(recovery)})"
                + (f"; {rej_n} more rawfile(s) were refused and stay unknown, not graded" if rej_n else "")
                + f": {raw_equivalence_statement(recovery)}. No JSON waveform exists for the graded points in the evidence "
                f"envelope, and the rawfiles themselves ({gb:.1f} GB) are not stored -- each graded point's `raw_sha256` "
                "identifies the bytes in its fleet job's kept artifacts.")
    rec_dir.mkdir(parents=True, exist_ok=True)
    (rec_dir / f"{record_id}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=float) + "\n")
    (rec_dir / f"{record_id}.md").write_text(render_md(record))
    if fresh_names == [PHYSICAL_START]:
        print(f"record {record_id}: {fields['outcomes']}")
        return 0
    cmp_ = fields["comparison"]
    print(f"record {record_id}: {cmp_['summary']['per_variant_counts']}; classes {cmp_['summary']['classes']}; dirty={gi['dirty']}")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--variant", action="append")
    r.add_argument("--jobs", type=int, default=2)
    r.add_argument("--run-id")
    r.add_argument("--retry-failed", action="store_true")
    sim_common.add_capacity_wait_arg(r)
    r.add_argument("--allow-dirty", action="store_true")
    r.add_argument("--process", action="append", help="restrict a process-split run or retry to these MOS corners")
    r.add_argument("--split-process", action="store_true", help="one fleet request per MOS corner (9 points each) for a variant whose single 45-corner job exceeds the fleet wall-clock ceiling")
    rc.dut_args(r)
    a = sub.add_parser("assemble", help="re-collect a finished split campaign's fleet jobs (--attach, nothing submitted) into one run directory")
    a.add_argument("--run-id")
    a.add_argument("--jobs", type=int, default=2)
    a.add_argument("--from-record", help="committed solver-sensitivity record JSON: its split requests, decks and job ids are re-collected")
    a.add_argument("--from-run", action="append", default=[], help="sibling run directory of the same campaign; its splits are re-collected by their own job ids")
    a.add_argument("--add", action="store_true", help="add these splits to an existing assembled run directory (a split already in it is refused)")
    a.add_argument("--variant", action="append", help="re-collect only these variants")
    a.add_argument("--process", action="append", help="re-collect only these MOS corners")
    c = sub.add_parser("record")
    c.add_argument("--run-id", required=True)
    c.add_argument("--variant", action="append", help="fresh variants to read from run_dir (default: meta['variants'] in run.json)")
    c.add_argument("--control-record", help="committed solver-sensitivity record JSON whose variants are joined as controls by corner ID")
    c.add_argument("--control-prefix", default="", help="prefix for variant names loaded from --control-record (e.g. e12_)")
    c.add_argument("--control-variant", action="append", help="subset of variants to load from --control-record (default: all)")
    c.add_argument("--issue", type=int, help="issue number to cite in the record metadata")
    sim_common.add_record_args(c)
    args = ap.parse_args(argv)
    return {"run": cmd_run, "assemble": cmd_assemble, "record": cmd_record}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
