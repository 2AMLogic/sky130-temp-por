#!/usr/bin/env python3
"""Append the operator ruling's disposition of the solver sweep to an evidence chain (issue #688).

Ruling ``d21-f20`` (below) accepts 449 of the 450 corner grades of the PR #716 records and records
``en-delayed__trtol7 / ff_-40c_2.97v`` as ungraded (unknown), never as a pass.  This writes that
disposition as a successor Markdown/JSON record pair of the record it disposes, built from
committed evidence only: nothing is simulated, re-graded or re-staged, and the driver that ran the
sweep (``run_solver_sweep.py``) is neither run nor changed.

What the successor holds:

  * every one of the source's 450 corner-grades at the resolution it holds them, each still marked
    ``reused_from`` the record that collected it, and its six issue-point verdicts, verbatim;
  * as the only additions, the ``reused_from`` marks on the one corner the source itself collected,
    which now names the source as its collector as every later reuse of a collected grade does
    (``reused_entry()``); they are listed under ``disposition.added_marks``, so a diff of the two
    twins finds exactly those;
  * a ``disposition`` block: the ruling verbatim, the accounting (10 combos, 450 corners, 449
    graded, 1 ungraded), the accepted gap with its recorded status, the engine diagnostic, the
    retry job and the committed evidence, and the source's decks copied byte-for-byte into the new
    snapshot (per-deck sha256), so ``compare_records.py`` states the pair like-for-like with no
    grade change.

A source that is not the record the ruling describes is refused by name and nothing is written.
``acceptance`` stays ``partial``: the measurement is unchanged, and a record that counted the
corner as a pass, a fail or a recovery would contradict the ruling.

The ruling says "record the disposition in both record chains", so `--source` is repeatable: every source is validated and
every record built before either is written (a refusal on one writes neither), and each record is minted in its own second,
because two records minted in one second would share one record id.

Run: python3 -I sim/temp-core-startup-solver/record_ruling_disposition.py --source RECORD-ID [--source RECORD-ID ...] [--dry-run] [--allow-dirty]
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import fcntl
import hashlib
import json
import shutil
import sys
import time
from datetime import datetime, timezone
import os
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_solver_sweep as rss  # noqa: E402

cr = rss.cr
SLUG = rss.SLUG
EXP = rss.SIM_DIR / SLUG
REPO_ROOT = rss.REPO_ROOT
COMBOS = [f"{s}__{v}" for s in rss.SCENARIOS for v in rss.VARIANTS]
KIND = "ruling-disposition"
RECORDED_AS = "ungraded (unknown), never as a pass"  # the ruling's own phrase
COLLISION_WAIT_S = 3.0  # how long to wait for the clock to leave the previous record's second before refusing

# The operator ruling, verbatim.  A disposition record is a statement of ONE ruling, so its words are
# pinned here and quoted into every record this writes; the source comment is the authority.
RULING = {
    "id": "d21-f20",
    "decided_on": "2026-12-21",
    "by": "rjwalters",
    "round": "decide-20261221T022858Z",
    "url": "https://github.com/2AMLogic/sky130-temp-por/issues/688#issuecomment-7900741400",
    "text": ("Operator ruling (@rjwalters, 2026-12-21, attended `/fleet:decide` round `decide-20261221T022858Z`, "
             "`d21-f20`; the operator approved the round's recommendation): accept 449 of 450 corner grades. "
             "The `en-delayed__trtol7` / `ff_-40c_2.97v` corner is recorded as ungraded (unknown), never as a pass, "
             "with the reproduced engine abort (a non-physical solver branch, 'Timestep too small' at 5.5946 ms) "
             "as its evidence. Record the disposition in both record chains."),
}

# What the ruling names: the one corner left ungraded, how the source records it, and the fleet retry that is its evidence.
GAP = {"combo": "en-delayed__trtol7", "corner": "ff_-40c_2.97v", "status": "nonconverged",
       "diagnostic": "timestep_too_small at 0.0055946 s", "fleet_retry_job": "klt-sim-ff1a3a02f8e4"}

# The shape of the record the ruling disposes; a source that differs is not that record.
ACCOUNTING = {"combos": 10, "corners": 450, "graded": 449, "ungraded": 1}

def NOW():
    """The mint time: timezone-aware UTC, as the simulation driver's clock is (the `Z` suffix and the record id are UTC)."""
    return datetime.now(timezone.utc)


def write_bytes(path: Path, data: bytes) -> int:
    return path.write_bytes(data)


def tick(prev):
    """The time the next record is minted at: never the same second as the previous one, which would mint the same record id."""
    now = NOW()
    waited = 0.0
    while prev is not None and f"{now:%Y%m%d-%H%M%S}" == f"{prev:%Y%m%d-%H%M%S}":
        if waited >= COLLISION_WAIT_S:
            raise SystemExit(f"two records would be minted in the same second and share one record id (the clock stayed in "
                             f"{prev:%Y%m%d-%H%M%S} for {COLLISION_WAIT_S:g} s); nothing is written, rerun")
        time.sleep(0.2)
        waited += 0.2
        now = NOW()
    return now


def load_source(source_id):
    path = EXP / "records" / f"{source_id}.json"
    if not path.is_file():
        raise SystemExit(f"record {source_id} has no .json twin at {path}: nothing to dispose, nothing is written")
    return json.loads(path.read_text())


def check_source(source_id, doc):
    """Refuse unless the twin is the record the ruling describes; return its accounting.  Nothing is written on a refusal."""
    def refuse(what):
        raise SystemExit(f"record {source_id} is not the record ruling {RULING['id']} disposes: {what}; nothing is written")

    summary = doc.get("summary") or {}
    ran = [c for c in COMBOS if (summary.get(c) or {}).get("status") == "ran"]
    if len(ran) != ACCOUNTING["combos"]:
        refuse(f"{len(ran)} ran of {ACCOUNTING['combos']} (scenario, variant) combos; not ran: {', '.join(c for c in COMBOS if c not in ran)}")
    pts = [(c, cid, g) for c in COMBOS for cid, g in summary[c]["points"].items()]
    graded = [(c, cid, g) for c, cid, g in pts if g["status"] in ("pass", "fail")]
    ungraded = [(c, cid, g) for c, cid, g in pts if g["status"] not in ("pass", "fail")]
    if len(pts) != ACCOUNTING["corners"]:
        refuse(f"it holds {len(pts)} corner-grades, not {ACCOUNTING['corners']}")
    if len(ungraded) != ACCOUNTING["ungraded"] or len(graded) != ACCOUNTING["graded"]:
        refuse(f"{len(ungraded)} ungraded and {len(graded)} graded corners, not {ACCOUNTING['ungraded']} ungraded and "
               f"{ACCOUNTING['graded']} graded")
    combo, corner, g = ungraded[0]
    if (combo, corner) != (GAP["combo"], GAP["corner"]):
        refuse(f"its ungraded corner is {combo} / {corner}, not {GAP['combo']} / {GAP['corner']}")
    if g["status"] != GAP["status"]:
        refuse(f"{combo} / {corner} is recorded `{g['status']}`, not `{GAP['status']}`")
    if GAP["diagnostic"] not in str(g.get("reason") or ""):
        refuse(f"{combo} / {corner} carries no engine diagnostic `{GAP['diagnostic']}`")
    job = (summary[combo].get("fleet") or {}).get("job_id")
    if job != GAP["fleet_retry_job"]:
        refuse(f"the fleet job of {combo} is {job!r}, not the retry `{GAP['fleet_retry_job']}`")
    missing = [f"{s}:{c}" for s, cids in rss.SIX.items() for c in cids if not (doc.get("six_points") or {}).get(f"{s}:{c}", {}).get("verdict")]
    if missing:
        refuse(f"issue point(s) without a verdict: {', '.join(missing)}")
    return {"combos": len(ran), "corners": len(pts), "graded": len(graded), "ungraded": len(ungraded),
            "pass": sum(g["status"] == "pass" for _, _, g in graded), "fail": sum(g["status"] == "fail" for _, _, g in graded)}


def committed_evidence(source_id, doc):
    """Where the retry's evidence is committed: the source record pair, its artifact manifest and summary, and the
    stored per-point log of the gap.  A link that names no committed file is a refusal."""
    links = doc.get("links") or {}
    ev = {k: links.get(k) for k in ("record", "json", "artifact_manifest", "artifact_summary")}
    for key, rel in ev.items():
        if not rel or not (REPO_ROOT / rel).is_file():
            raise SystemExit(f"record {source_id}: its `links.{key}` names no committed file ({rel!r}); the ruling's "
                             "evidence must be in the tree, nothing is written")
    entries = json.loads((REPO_ROOT / ev["artifact_manifest"]).read_text()).get("entries") or []
    want = f"/{GAP['combo']}/{GAP['corner']}.log"
    hits = [e for e in entries if str(e.get("name") or "").endswith(want)]
    if len(hits) != 1:
        raise SystemExit(f"record {source_id}: its artifact manifest holds {len(hits)} stored object(s) named `...{want}`, "
                         "not the one retry log the ruling cites; nothing is written")
    ev["stored_log"] = {"name": hits[0]["name"], "sha256": hits[0]["sha256"], "size": hits[0]["size"]}
    return ev


def original_job_of(doc):
    """The job that first returned the corner ungraded: the fleet job of the record the source took the combo's other
    grades from (None when that twin is not in the tree; nothing is invented)."""
    origin = (doc["summary"][GAP["combo"]].get("reused_points") or {}).get("reused_from")
    path = EXP / "records" / f"{origin}.json" if origin else None
    if not path or not path.is_file():
        return None
    return (((json.loads(path.read_text()).get("summary") or {}).get(GAP["combo"]) or {}).get("fleet") or {}).get("job_id")


def source_decks(source_id, doc):
    """`{file name: sha256}` of the source's committed snapshot; every ran combo must have its deck there."""
    snap = EXP / "netlist-snapshots" / source_id
    decks = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(snap.iterdir()) if p.is_file()} if snap.is_dir() else {}
    missing = [f"{c}.spice" for c in COMBOS if f"{c}.spice" not in decks]
    if missing:
        raise SystemExit(f"record {source_id}: its netlist snapshot {snap} holds no deck for {', '.join(missing)}; nothing is written")
    return decks


def build_record(source_id, doc, rid, git, author, now, acc, stored):
    """The disposition record's `.json` document: the source's twin carried forward, the marks below added, the
    `disposition` block and this record's own identity.  `doc` is not modified."""
    combo, corner = GAP["combo"], GAP["corner"]
    summary = copy.deepcopy(doc["summary"])
    s = summary[combo]
    # the corner the source collected itself is now the source's evidence in this record, so it names the source as its
    # collector; every other grade keeps the collector it already names (a second carry never re-attributes it)
    s["reused_from"] = source_id
    s["points"][corner]["reused_from"] = source_id
    marks = [f"/summary/{combo}/reused_from", f"/summary/{combo}/points/{corner}/reused_from"]
    if corner in s.get("ungraded", {}):
        s["ungraded"][corner]["reused_from"] = source_id
        marks.append(f"/summary/{combo}/ungraded/{corner}/reused_from")
    ungraded = copy.deepcopy(doc.get("ungraded_corners") or [])
    for i, u in enumerate(ungraded):
        if (u.get("combo"), u.get("corner")) == (combo, corner) and not u.get("reused_from"):
            u["reused_from"] = source_id
            marks.append(f"/ungraded_corners/{i}/reused_from")
    rec = copy.deepcopy(doc)
    rec.update(record_id=rid, timestamp=now.strftime("%Y-%m-%dT%H:%M:%SZ"), git=git, author=author, klt=None, backend=None,
               run_id=None, resumes=[], supersedes=source_id, summary=summary, ungraded_corners=ungraded)
    decks = source_decks(source_id, doc)
    digest = hashlib.sha256("".join(f"{sha}  {name}\n" for name, sha in sorted(decks.items())).encode()).hexdigest()
    g = s["points"][corner]
    reason = str(g.get("reason") or "")
    end = ((s.get("ungraded") or {}).get(corner) or {}).get("waveform_end") \
        or (((rec.get("bounded_waveforms") or {}).get("early_end") or {}).get(combo) or {}).get(corner)
    rec["disposition"] = {
        "kind": "operator-ruling",
        "of_record": source_id,
        "ruling": dict(RULING),
        "decision": "accept-evidence-with-one-ungraded-corner",
        "nothing_ran": True,
        "accounting": acc,
        "accepted_gap": {
            "combo": combo, "corner": corner, "recorded_as": RECORDED_AS,
            "status": g["status"], "reason": reason,
            "engine_diagnostic": reason.split("engine diagnostic: ", 1)[1] if "engine diagnostic: " in reason else None,
            "waveform_end": end,
            "fleet_retry_job": s["fleet"]["job_id"],
            "original_job": original_job_of(doc),
            "evidence": stored,
        },
        "grades_carried_from": source_id,
        # the run that produced the evidence, as the source states it: this record's own `klt` / `backend` / `run_id` are null
        "source_run": {"record": source_id, "timestamp": doc.get("timestamp"), "git": doc.get("git"), "klt_client": doc.get("klt"),
                       "backend": doc.get("backend"), "run_id": doc.get("run_id")},
        "added_marks": marks,
        "source_snapshot": f"sim/{SLUG}/netlist-snapshots/{source_id}/",
        "source_snapshot_sha256": digest,
        "decks": {name[:-len(".spice")]: sha for name, sha in decks.items() if name.endswith(".spice")},
    }
    sim = f"sim/{SLUG}"
    rec["links"] = {
        "record": f"{sim}/records/{rid}.md", "json": f"{sim}/records/{rid}.json",
        "driver": f"{sim}/record_ruling_disposition.py",
        "netlist_snapshots": f"{sim}/netlist-snapshots/{rid}/",
        # nothing was staged for this record: it has no artifact manifest of its own
        "artifact_manifest": None, "artifact_summary": None,
        "source_record": stored["record"], "source_json": stored["json"],
        "source_netlist_snapshots": f"{sim}/netlist-snapshots/{source_id}/",
        "source_artifact_manifest": stored["artifact_manifest"], "source_artifact_summary": stored["artifact_summary"],
        "ruling": RULING["url"],
        "comparison": f"python3 -I {sim}/compare_records.py --predecessor {source_id} --successor {rid}",
    }
    return rec


def collectors(s):
    """`{collector: n}` over a combo's points, by the `reused_from` each one names (None: the record itself collected it)."""
    out = {}
    for g in s["points"].values():
        out[g.get("reused_from")] = out.get(g.get("reused_from"), 0) + 1
    return out


def render_markdown(rec):
    """The `.md` twin of a disposition record, from the record document alone."""
    d = rec["disposition"]
    src, gap, acc = d["of_record"], d["accepted_gap"], d["accounting"]
    rid = rec["record_id"]
    combo, corner = gap["combo"], gap["corner"]
    pdk = rec.get("pdk") or {}
    pin = (pdk.get("pin") or {}).get("open_pdks_commit")
    s = rec["summary"][combo]
    end = gap.get("waveform_end") or {}
    ev = gap["evidence"]
    log = ev["stored_log"]
    r = RULING

    def grades(c):
        pts = rec["summary"][c]["points"]
        return (len(pts), sum(g["status"] == "pass" for g in pts.values()), sum(g["status"] == "fail" for g in pts.values()),
                sum(g["status"] not in ("pass", "fail") for g in pts.values()))

    def collectors_text(c):
        counts = collectors(rec["summary"][c])
        parts = []
        for o, n in sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0]))):
            parts.append(f"`{o}` ({n})")
        return ", ".join(parts) or "none"

    total = {}
    for c in COMBOS:
        for o, n in collectors(rec["summary"][c]).items():
            total[o] = total.get(o, 0) + n
    total_parts = [f"`{o}` ({n})" for o, n in sorted(total.items(), key=lambda kv: (-kv[1], str(kv[0])))]
    rows = []
    for c in COMBOS:
        n, p, f, u = grades(c)
        job = (rec["summary"][c].get("fleet") or {}).get("job_id")
        job_text = f"`{job}`" if job else "(none stated)"
        if c == combo and gap.get("original_job"):
            job_text += (f" -- the retry; the combo's other {len(s.get('reused_points', {}).get('corners', []))} grades are "
                         f"`{s['reused_points']['reused_from']}`'s, from job `{gap['original_job']}`")
        rows.append(f"| {c} | {n} | {p} | {f} | {u} | {collectors_text(c)} | {job_text} |")
    tn, tp, tf, tu = (sum(x) for x in zip(*(grades(c) for c in COMBOS)))
    rows.append(f"| **total** | **{tn}** | **{tp}** | **{tf}** | **{tu}** | {', '.join(total_parts)} | "
                f"{len(rec['summary'])} jobs as `{src}` states them |")

    six_rows = [f"| `{k}` | {v['verdict']} | {v['verdict']} |" for k, v in rec["six_points"].items()]
    variant_rows = [f"| `{k}` | `{v['options']}` | {v['tramp_s'] * 1e6:g} us |" for k, v in rec["variants"].items()]

    reused = pdk.get("reused_fleet_pdk") or {}
    by_origin = reused.get("by_origin") or {}
    reused_verdict = (f"`{reused.get('fleet_matches_pin')}` over {reused.get('fleet_pdk_jobs')} job(s) of "
                      f"{', '.join(f'`{o}` ({v.get('fleet_matches_pin')}, {v.get('fleet_pdk_reporting')} of {v.get('fleet_pdk_jobs')} reporting)' for o, v in by_origin.items())}"
                      if by_origin else "not stated by the source record")
    last = end.get("last") or {}
    L = [
        f"# Record {rid}", "",
        f"- **Record ID**: {rid}",
        f"- **Experiment**: `{SLUG}` -- solver / ramp-rate discrimination of the six temp_core cold-start FAILs (issue #86)",
        f"- **Kind**: operator-ruling disposition of record `{src}` (issue #688). Nothing ran for this record: no submission, no fleet job, "
        f"no re-grade, no re-staged artifact. Its {acc['corners']} corner-grades, their provenance and the six issue-point verdicts are "
        f"record `{src}`'s, carried forward unchanged, and this record adds the operator's disposition of that evidence: ruling `{r['id']}` "
        f"accepts {acc['graded']} of the {acc['corners']} and records `{combo}` / `{corner}` as ungraded (unknown) -- never as a pass.",
        f"- **Ruling**: `{r['id']}` ({r['by']}, {r['decided_on']}; `/fleet:decide` round `{r['round']}`), {r['url']}:",
        "", f"> {r['text']}", "",
        "- **Claim**: NOT a spec claim. The evidence is the sweep record `" + src + "` states -- whether each of the six Overall-FAIL points of "
        "`sim/temp-core-startup/` and `sim/temp-core-startup-en-delayed/` (record `ee63b45`, dirty tree) is a solver artifact (non-physical branch "
        "landing that moves with integration settings) or a real failure, from the FULL 45-point PVT matrix under five solver/ramp variants for "
        "each of the two EN scenarios with the physicality guards (isup > 0, loop nodes inside the rails +1 V) and the unchanged `experiment.json` "
        "windows. This record adds no measurement and changes no verdict.",
        f"- **Netlist provenance**: the {len(d['decks'])} committed decks of `{d['source_snapshot']}` copied byte-for-byte into "
        f"`{rec['links']['netlist_snapshots']}` (per-deck sha256 in the `.json` twin under `disposition.decks`; the source snapshot's digest, "
        f"sha256 over its sorted `<sha256>  <name>` lines, is `{d['source_snapshot_sha256']}`); the DUT subcircuits are those the source record "
        f"states: frozen snapshot `{rec['dut']['snapshot']}` (the historical circuit revision, held fixed across the PDK re-pin), per-DUT sha256 in "
        "the `.json` twin. No deck was netlisted for this record.",
        f"- **PDK**: sky130A @ open_pdks `{pin}` -- the stamp every fleet runner behind these grades reported, as record `{src}` states it "
        f"(verdict {pdk.get('fleet_matches_pin')} over its own {pdk.get('fleet_pdk_jobs')} job(s), {pdk.get('fleet_pdk_reporting')} reporting; "
        f"its reused grades': {reused_verdict}). Nothing ran for this record: the pin was not re-resolved on the host that wrote it, and that "
        "comparison is of commits only, as the source record says.",
        f"- **Tools**: none ran for this record (its own `klt`, `backend` and `run_id` are null). The jobs and engines behind every grade are "
        f"those of the records that collected them, as `{src}` states them: fleet `{pdk.get('fleet_ngspice')}`, runner klt "
        f"`{pdk.get('fleet_runner_klt')}`, instances `{pdk.get('fleet_instance_type')}`; the source's own run was client "
        f"`{d['source_run']['klt_client']}`, backend `{d['source_run']['backend']}`, run `{d['source_run']['run_id']}`, at "
        f"`{d['source_run']['git']['sha']}` on `{d['source_run']['git']['branch']}` ({d['source_run']['timestamp']}).",
        f"- **Repo state**: `{rec['git']['sha']}` on `{rec['git']['branch']}` (working tree "
        f"{'DIRTY' if rec['git']['dirty'] else 'clean'} when this record was written)",
        f"- **Coverage**: {acc['combos']} of 10 (scenario, variant) combos accounted for; {acc['corners']} corners: {acc['graded']} graded "
        f"({acc['pass']} PASS, {acc['fail']} FAIL) and {acc['ungraded']} ungraded (`{combo}` / `{corner}`); 0 collected for this record. "
        f"The measurement is PARTIAL (one corner ungraded), and ruling `{r['id']}` accepts the evidence as it stands, with that corner "
        "recorded as ungraded (unknown), never as a pass.",
        "- **Corner matrix accounted**: process tt, ss, ff, sf, fs x -40/27/125 C x 2.97/3.30/3.63 V = 45 points per (scenario, variant); "
        "every corner is listed with its grade and its collector below",
        "- **Statistical convention**: N/A (corner-matrix check)", "",
        "## Disposition", "",
        f"- **What the ruling decides.** Ruling `{r['id']}` accepts {acc['graded']} of the {acc['corners']} corner grades of `{src}` and records "
        f"`{combo}` / `{corner}` as **ungraded (unknown)**, never as a pass. Its evidence is the reproduced engine abort: the `trtol7` "
        f"integration of the committed deck lands on a non-physical solver branch and stops with `Timestep too small` at "
        f"{end.get('t_end', 0.0055946) * 1e3:.4f} ms" + (f", {(rss.TSTOP - end['t_end']) * 1e3:.1f} ms before tstop" if end else "") + ".",
        f"- **What this record does.** It appends that disposition to this evidence chain as the successor of `{src}` (`Supersedes`, below): "
        "the superseded record is untouched and remains the evidence for its own run. Every one of the 450 corner-grades below is `"
        + src + "`'s, at the resolution it holds them, each still marked `reused_from` the record that collected it, and the six issue-point "
        "verdicts are its. The only marks added are the ones listed under `disposition.added_marks` in the `.json` twin: the one corner `"
        + src + "` collected itself now names `" + src + "` as its collector, as every later reuse of a collected grade does.",
        "- **What this record does not do.** It grades nothing. The ungraded corner stays `" + gap["status"] + "`; it is counted in no pass "
        "count, in no failure count and in no issue-point verdict, and `acceptance` stays `partial`. A record that counted it as a pass, a "
        "fail or a recovery would contradict the ruling.",
        f"- **Why no run can change it.** The corner was re-run alone on the fleet with the frozen historical DUT `{rec['dut']['snapshot']}`, "
        f"open_pdks `{pin}` and the committed `trtol7` deck (job `{gap['fleet_retry_job']}`), and the abort reproduced: the retry ends at "
        f"{end.get('t_end', float('nan')):.6g} s, the same end time as the first job" + (f" `{gap['original_job']}`" if gap.get("original_job") else "")
        + f", with the diagnostic `{gap['engine_diagnostic']}`. The ruling resolves the experimental decision on that existing fleet "
        "evidence (issue #688's scope: no further re-run of this deck, no solver experiment, and a changed solver configuration does not "
        "stand in for `trtol7` evidence).", "",
        f"## The accepted gap: `{combo}` / `{corner}`", "",
        f"- recorded as: **{RECORDED_AS}**",
        f"- status: `{gap['status']}`",
        f"- reason, as recorded: `{gap['reason']}`",
        f"- engine diagnostic: `{gap['engine_diagnostic']}`",
        (f"- waveform end: {end['t_end']:.6g} s of the {rss.TSTOP * 1e3:g} ms transient ({end['n_rows']} rows; smallest timestep "
         f"{end['min_dt']:.3g} s at {end['min_dt_at']:.6g} s); last sample ptat {last.get('ptat'):.6g} V, ctat {last.get('ctat'):.6g} V, "
         f"na {last.get('na'):.6g} V, nb {last.get('nb'):.6g} V, isup {last.get('isup'):.6g} A, bias_ok {last.get('bias_ok'):.6g} V"
         if end and last else "- waveform end: not stated by the source record"),
        f"- fleet retry, the evidence: `{gap['fleet_retry_job']}` ({s['fleet'].get('instance_type')} {s['fleet'].get('lifecycle')}, "
        f"{s['fleet'].get('elapsed_seconds')} s, runner klt {s['fleet'].get('runner_klt_version')}, ngspice-{rec['summary'][combo].get('ngspice_engine_version')})",
        (f"- first job, same end time: `{gap['original_job']}` (record `{s.get('reused_points', {}).get('reused_from')}`, whose job supplied "
         f"the combo's other 44 grades)" if gap.get("original_job") else "- first job: not stated by a committed record"),
        f"- committed evidence: record `{ev['record']}` and `{ev['json']}`; manifest `{ev['artifact_manifest']}`, summary "
        f"`{ev['artifact_summary']}` (check with `klt artifact verify {ev['artifact_manifest']}`); the retry's per-point log is the stored "
        f"object `{log['name']}` ({log['size']} bytes, sha256 `{log['sha256']}`)", "",
        f"## Accounting of all {acc['corners']} corners ({acc['combos']} combos)", "",
        "Every grade is `" + src + "`'s. `PASS` / `FAIL` / `ungraded` are counted from the points themselves; `grades collected by` counts "
        "each point's `reused_from`, which names the record that collected it and is never re-attributed by a later carry; the fleet job is "
        "the one `" + src + "` states for the combo.", "",
        "| combo | corners | PASS | FAIL | ungraded | grades collected by (`reused_from`) | fleet job, as `" + src + "` states it |",
        "|---|---:|---:|---:|---:|---|---|", *rows, "",
        f"`{combo}` is 1 PASS / 43 FAIL / 1 ungraded as recorded: the ungraded corner is in no count of `{src}`'s but its own.", "",
        "## Six issue points (carried unchanged from `" + src + "`)", "",
        "| issue point | verdict in `" + src + "` | verdict here |", "|---|---|---|", *six_rows, "",
        "## Variants (unchanged)", "",
        "| variant | `.options` | supply ramp time |", "|---|---|---|", *variant_rows, "",
        "## Links", "",
        f"- disposition driver: `{rec['links']['driver']}`; json twin `records/{rid}.json`; decks `netlist-snapshots/{rid}/`",
        f"- source record: `{ev['record']}`, `{ev['json']}`; its decks `{d['source_snapshot']}`; its per-point evidence: manifest "
        f"`{ev['artifact_manifest']}`, summary `{ev['artifact_summary']}`",
        f"- ruling `{r['id']}`: {r['url']}",
        f"- comparison: `{rec['links']['comparison']}` (inputs equivalent; no grade change; the six verdicts unchanged)",
        "- nothing was staged for this record, so it has no artifact manifest of its own (`links.artifact_manifest` is null)",
        "- windows are the source record's (copied unchanged from the two `experiment.json` files; no relaxation)", "",
        f"- **Timestamp**: {rec['timestamp']}",
        f"- **Author**: {rec['author']}",
        f"- **Supersedes**: {rec['supersedes'] or '(none)'} -- appends the operator's disposition (`{r['id']}`) to that record's evidence; "
        "nothing re-run, nothing re-graded: the superseded record is untouched and remains the evidence for its own run, and every grade "
        "here is its own, marked `reused_from` per point in the `.json` twin",
    ]
    return "\n".join(L) + "\n"


def existing_dispositions(source_id):
    """Ids of the committed records that already dispose `source_id` under this ruling."""
    found = []
    for js in sorted((EXP / "records").glob("*.json")):
        try:
            d = (json.loads(js.read_text()).get("disposition") or {})
        except ValueError:
            continue
        if d.get("of_record") == source_id and (d.get("ruling") or {}).get("id") == RULING["id"]:
            found.append(js.stem)
    return found


def canonical_source(arg, doc):
    """The record id `arg` names, as the loaded record itself states it (`record_id`), never as the command line spelled it.

    `./ID` and `ID` open the same file; only the record's own id may be used for the one-disposition-per-source check and for
    the `supersedes` / `of_record` provenance, or two spellings of one source would mint two dispositions in one chain."""
    sid = doc.get("record_id")
    if not isinstance(sid, str) or not sid:
        raise SystemExit(f"record {arg} states no record_id: cannot tell which record it is, nothing is written")
    recs = EXP / "records"
    if (recs / f"{sid}.json").resolve() != (recs / f"{arg}.json").resolve():
        raise SystemExit(f"--source {arg} opens a record whose own record_id is {sid}, which is a different file; "
                         f"name it by its record id; nothing is written")
    return sid


@contextlib.contextmanager
def exclusive_chain_lock():
    """Serialise writers of this experiment: the duplicate check and the publication it guards are one critical section.

    An advisory flock on the experiment directory itself (no lock file is left in the append-only tree); it is released with
    the descriptor, so a crashed writer never leaves a stale lock."""
    fd = os.open(EXP, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def cmd(args):
    git = cr.git_state()
    if git["dirty"] and not args.allow_dirty:
        raise SystemExit("refusing to write from a dirty tree (commit first so the record cites a resolvable source revision, "
                         "or --allow-dirty; the state is recorded either way)")
    # Resolved before anything is written: a source that is not the record the ruling describes, a missing evidence link or
    # a missing deck in ANY source must leave no half-written record behind, in either chain.
    loaded = {}
    for arg in args.source:
        doc = load_source(arg)
        sid = canonical_source(arg, doc)
        if sid in loaded:
            raise SystemExit(f"--source names record {sid} twice (as {loaded[sid][0]} and {arg}); "
                             "one disposition per chain, nothing is written")
        loaded[sid] = (arg, doc)
    validated = [(sid, doc, check_source(sid, doc), committed_evidence(sid, doc)) for sid, (_, doc) in loaded.items()]
    # The duplicate check and the publication are one critical section: two overlapping writers must not both pass the check.
    with exclusive_chain_lock():
        return write_dispositions(args, git, validated)


def write_dispositions(args, git, validated):
    for source_id, *_ in validated:
        existing = existing_dispositions(source_id)
        if existing:
            raise SystemExit(f"record {source_id} already has a disposition for ruling {RULING['id']} ({', '.join(existing)}); "
                             "one disposition per chain, nothing is written")
    author = cr.default_author()
    plans, prev = [], None
    for source_id, doc, acc, stored in validated:
        now = tick(prev)
        prev = now
        rid = f"{now:%Y%m%d-%H%M%S}-{git['sha']}-{KIND}"
        plans.append((rid, build_record(source_id, doc, rid, git, author, now, acc, stored)))
    if args.dry_run:
        for _, rec in plans:
            sys.stdout.write(render_markdown(rec))
        return 0
    rec_dir = EXP / "records"
    snaps = {rid: EXP / "netlist-snapshots" / rid for rid, _ in plans}
    rss.sim_common.refuse_existing([p for rid, _ in plans for p in (rec_dir / f"{rid}.md", rec_dir / f"{rid}.json", snaps[rid])])
    # Everything is built and verified in a staging directory first; nothing is published until every chain is complete.
    stage = Path(tempfile.mkdtemp(prefix=".stage-ruling-disposition-", dir=EXP))
    published = []
    try:
        for (source_id, doc, _, _), (rid, rec) in zip(validated, plans):
            src_snap, sdir = EXP / "netlist-snapshots" / source_id, stage / "snap" / rid
            sdir.mkdir(parents=True)
            for name, sha in sorted(source_decks(source_id, doc).items()):
                write_bytes(sdir / name, (src_snap / name).read_bytes())
                if hashlib.sha256((sdir / name).read_bytes()).hexdigest() != sha:
                    raise SystemExit(f"{name}: the copied deck does not hash to its source's {sha[:12]}...; nothing is written")
            (stage / f"{rid}.json").write_text(json.dumps(rec, indent=2) + "\n")
            (stage / f"{rid}.md").write_text(render_markdown(rec))
        for rid, _ in plans:
            for src, dst in ((stage / "snap" / rid, snaps[rid]), (stage / f"{rid}.json", rec_dir / f"{rid}.json"),
                             (stage / f"{rid}.md", rec_dir / f"{rid}.md")):
                os.rename(src, dst)
                published.append(dst)
    except BaseException:
        for dst in reversed(published):
            shutil.rmtree(dst) if dst.is_dir() else dst.unlink()
        raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    for rid, _ in plans:
        print(rid)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, action="append", metavar="RECORD-ID",
                    help="the committed record the ruling disposes: the PR #716 record of one evidence chain (repeat for both chains; "
                         "every source is validated before either record is written)")
    ap.add_argument("--dry-run", action="store_true", help="print the Markdown record and write nothing")
    ap.add_argument("--allow-dirty", action="store_true",
                    help="write from a dirty tree (debugging only; the state is recorded either way)")
    a = ap.parse_args(argv)
    return cmd(a)


if __name__ == "__main__":
    sys.exit(main())
