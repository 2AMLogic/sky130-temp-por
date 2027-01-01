#!/usr/bin/env python3
"""Tightened-tolerance re-run of the 53 unresolved glitch-top points, one corner per fleet job (issue #811).

The points are the rows of the two #698 solver-disposition records whose disposition is not SOLVER-ARTIFACT.
Each job is the archived deck with its one ``.options`` line replaced by the already declared
``reltol2e-4-klu`` variant of ``run_glitch_solver.py``, and the archived request narrowed to one corner.
Grading is the unchanged ``glitch_checker.py``.  The plan and stop rule are in ``unresolved-rerun-plan.md``.

  plan     the points, pilots and controls.  No simulation.
  run      --stage pilot: the pilots and controls (with --run-id of a paced run, those not yet submitted).  --stage rest --run-id R: the remaining points of every
           group whose pilot landed physical.  --retry UNIT: resubmit one unit whose launch was
           refused, or (once) whose job the fleet reclaimed.
  collect  attach to every launched job; nothing is launched.
  record   one append-only record (md + json) per class, or of --class only (required with --supersedes).
  restate  --supersedes ID --notes-file F: a new record superseding a committed one, with corrected metadata and the same
           measurements.

    python3 -I sim/glitch-top/run_glitch_unresolved.py plan
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import fcntl
import functools
import json
import math
import os
import shutil
import sys
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import run_glitch_solver as rs  # noqa: E402
sys.path.append(str(HERE.parent / "supply-ramp-top"))
from run_release_delay_diagnosis import launch_failed, unrun_placeholder  # noqa: E402

rg, sim_common, gc, cr, cmp, evidence_store = rs.rg, rs.sim_common, rs.gc, rs.cr, rs.cmp, rs.evidence_store

SCRIPT = "sim/glitch-top/run_glitch_unresolved.py"
PLAN = "sim/glitch-top/unresolved-rerun-plan.md"
BUILD = rs.REPO_ROOT / "sim" / "build" / "glitch-top-unresolved"
VARIANT = "reltol2e-4-klu"
SOLVER = "KLU"  # what the engine log of a job run as `VARIANT` must announce
ISSUE = 811
SOURCES = {c: f"20261220-085751-8c67d6ec-{c}-solver-disposition" for c in rg.CLASSES}
N_POINTS = 53
JOB_LIMIT_S = 3600  # the plan's stop rule: a pilot opens its group only if it returned within this
# klt error codes that mean the fleet took nothing (the set `run_release_delay_diagnosis.REFUSAL_CODES` reads the same way)
REFUSED_BEFORE_LAUNCH = frozenset({"batch_no_capacity", "batch_concurrency_cap", "batch_launch_credentials"})
# corner diagnostic codes klt sets without having started a simulator (beside `launch_failed`, its own "could not launch")
NEVER_STARTED_CODES = frozenset({"batch_launch_credentials", "budget_exceeded", "orphaned", "timeout_budget_unreachable"})
LOG_TAIL = ".log tail: "  # klt quotes the engine log of a failed or timed-out job in the placeholder's message
LAUNCH_MARK = "launch-mark.json"  # in a unit directory: the id of the `run.json` invocation that last handed it to klt

SLEW = "vdd_slew_v1.2_h0.0002_s200000"
# group -> the pilot whose landing decides whether the rest of the group is submitted
PILOTS = {
    "por_raw": ("por_raw_cube_r1000_w0.0002_e2em05", "fs_27c_3.30v"),
    "slew": (SLEW, "tt_27c_3.30v"),
    "cube": ("vdd_cube_v2_h2em05_s50000", "ss_125c_3.30v"),
}
# points that land physical under `klu` in the #698 records
CONTROLS = (("por_raw_cube_r1000_w0.0002_e2em05", "sf_-40c_3.30v"), ("vdd_cube_v2_h2em05_s50000", "tt_27c_3.30v"))


def group_of(cls: str, tag: str) -> str:
    return "por_raw" if cls == gc.CLASS_A else "slew" if tag == SLEW else "cube"


def points(head: str) -> list[dict]:
    """The unresolved points and the controls, read from the committed #698 disposition records."""
    out = []
    for cls, rid in SOURCES.items():
        for r in rs.committed_record(rid, head)["comparison"]:
            key = (r["tag"], r["id"])
            role = ("control" if key in CONTROLS else
                    None if r["disposition"] == "SOLVER-ARTIFACT" else
                    "pilot" if key in PILOTS.values() else "rest")
            if role:
                out.append({"class": cls, "tag": r["tag"], "id": r["id"], "role": role, "group": group_of(cls, r["tag"]),
                            "move": r["move"], "earlier_disposition": r["disposition"],
                            "klu": {k: r["runs"]["klu"].get(k) for k in ("verdict", "values", "runtime_s")}})
    n = sum(p["role"] != "control" for p in out)
    if n != N_POINTS or sum(p["role"] == "control" for p in out) != len(CONTROLS) or sum(p["role"] == "pilot" for p in out) != len(PILOTS):
        raise SystemExit(f"the source records give {n} unresolved points (expected {N_POINTS}), or lack a pilot or control")
    return out


def unit_of(p: dict) -> dict:
    return {"name": f"{p['tag']}__{p['id']}__{VARIANT}", "dir": f"{p['tag']}/{p['id']}", "tag": p["tag"], "id": p["id"],
            "variant": VARIANT, "class": p["class"]}


def at_most(todo: list[dict], n: int) -> list[dict]:
    """The first `n` units to submit this invocation (all of them when `n` is 0); the ones left out are submitted by a later call.

    A pacing bound only: while the fleet refuses most launches, one invocation that waited out every unit's capacity wait
    would run for hours, so a builder submits a few, collects, and resubmits the refused ones with `--retry`."""
    return todo[:n] if n else todo


def corner_of(man: dict, cid: str) -> tuple:
    return next(c for c in rg.corners_of(man) if rg.corner_id(*c) == cid)


def narrowed(request: dict, corner: tuple) -> dict:
    """The archived request with its corner matrix narrowed to one corner: the declared difference of this re-run."""
    proc, temp, vf = corner
    r = copy.deepcopy(request)
    r["corners"] = {"process": [proc], "supply_v": {"vset": [vf]}, "temperature_c": [temp]}
    return r


def archives(classes) -> dict:
    return {c: rg.archived_netlists(rs.PAIRS[c]["successor"], c) for c in classes}


def grade(u: dict, man: dict, run_dir: Path, corners_dir: Path | None, archived: dict, write: bool,
          earlier: list[dict] | None = None) -> dict:
    """Grade the report in `u`'s directory.  `earlier` (`earlier_jobs`) are the jobs accepted before the one it answers: a
    replacement that never started its corner says nothing about theirs."""
    tag, corner = u["tag"], corner_of(man, u["id"])
    one = {**archived, "requests": {tag: narrowed(archived["requests"][tag], corner)}}
    req = next(r for r in rg.plan_requests(man, u["class"]) if r["tag"] == tag)

    def analyze(out: Path | None, write: bool) -> dict:
        return rs.analyze_unit(u, req, man, run_dir, out, one, write, declared=[corner], subdir=u["id"], solver=SOLVER,
                               supply=True)

    res = analyze(None, False)  # nothing is derived from a report before it is known to answer this corner
    # the id rounds the supply to 10 mV, so the numbers themselves are compared too
    got = [(pt["id"], pt["process"], pt["temperature_c"], pt["supply_v"]) for pt in res["points"]]
    answers = got == [(u["id"], *corner)]
    if answers and write:
        res = analyze(corners_dir, True)
    res["no_result"] = None
    if not answers:
        # the report does not answer the one requested corner exactly once (another unit's report, a duplicate): grade nothing
        proc, temp, vf = corner
        given = ", ".join(f"{i} (process {p}, {t} C, {v} V)" for i, p, t, v in got)
        detail = f"corner_attribution: requested {u['id']} (process {proc}, {temp} C, {vf} V), the report gives [{given}]"
        res["points"] = [{"id": u["id"], "tag": tag, "class": u["class"], "variant": u["variant"], "process": proc, "temperature_c": temp,
                          "supply_v": vf, "outcome": "ERROR", "check": {"verdict": "ERROR", "fail_codes": [], "unresolved_reasons": [],
                                                                         "error_class": "corner_attribution", "detail": detail}}]
    else:
        # only a report that answers this corner can say whether it ran; the gate, point, unit and comparison all read this one status
        d = run_dir / u["dir"]
        rep = sim_common.usable_report(d / "report.json")
        if res["points"][0]["outcome"] == "NOT_COVERED" and rep is not None and sim_common.report_dict_interrupted(rep):
            res["no_result"] = ("still unresolved", f"fleet job {res['info'].get('job_id')} was reclaimed (batch_job_interrupted) and returned "
                                                    "no corner result, so whether its corner ran is unknown")
        elif found := no_result(rep):
            res["no_result"] = found[0], sim_common.scrub(found[1], run_dir, rs.REPO_ROOT)
        if res["no_result"]:
            if earlier and res["no_result"][0] == "not run":
                res["no_result"] = "still unresolved", (f"{said_of(earlier)}; replacement job {res['info'].get('job_id')}: "
                                                        f"{res['no_result'][1]}")
            res["points"][0]["reason"] = res["info"]["outcome"] = res["no_result"][1]
    if earlier:
        res["info"]["earlier_jobs"] = earlier
    for pt in res["points"]:
        pt["job_id"] = res["info"].get("job_id")
    return res


def said_of(earlier: list[dict]) -> str:
    return "; ".join(f"earlier fleet job {e['job_id']} {e['evidence']}, so whether its corner ran is unknown" for e in earlier)


def earlier_jobs(meta: dict, run_dir: Path, u: dict) -> list[dict]:
    """`{job_id, evidence}` of every job accepted for `u` before the one its directory now holds (`launch_state` is `job`)."""
    current = launch_state(meta, run_dir, u)[1]
    return [{"job_id": j, "evidence": "was reclaimed (batch_job_interrupted) with no corner result"
             if reclaim_saved(run_dir / u["dir"], j) else "has no saved result"}
            for j in sorted(accepted_jobs(meta, run_dir, u) - {current})]


def netlist_check(u: dict, run_dir: Path, archived: dict) -> list[list[str]]:
    """Every `[archived line, submitted line]` pair that differs between the archived and the submitted netlist."""
    f = run_dir / u["dir"] / "netlist.spice"
    a, b = archived["netlists"][u["tag"]].split("\n"), (f.read_text().split("\n") if f.is_file() else [])
    return [[x, y] for x, y in zip(a, b) if x != y] + ([["<line count>", f"{len(a)} != {len(b)}"]] if len(a) != len(b) else [])


def landed_physical(res: dict) -> tuple[bool, str]:
    """Whether a pilot opens its group: a PASS/FAIL corner from a fleet job whose whole elapsed time (`elapsed_seconds`, not
    the corner's `runtime_s`) is within the job limit.  No job time, no opening."""
    pt = res["points"][0]
    why = pt["outcome"]
    if pt["outcome"] == "ERROR":
        why += f" ({(pt.get('check') or {}).get('error_class')})"
    if pt["outcome"] not in rs.RESOLVED:
        return False, why
    t = res["info"].get("elapsed_seconds")
    if not isinstance(t, (int, float)) or isinstance(t, bool) or not math.isfinite(t) or t < 0:
        return False, f"{why}, but no runtime shows it returned within the {JOB_LIMIT_S} s job limit (job elapsed_seconds: {t!r})"
    if t > JOB_LIMIT_S:
        return False, f"{why}, but its fleet job took {t} s, over the {JOB_LIMIT_S} s job limit"
    return True, why


def gate(meta: dict, man: dict, run_dir: Path, arch: dict) -> dict:
    """`{group: {proceed, pilot, outcome}}` from the collected pilot reports; a pilot not submitted yet keeps its group closed."""
    out = {}
    for g, (tag, cid) in PILOTS.items():
        u = next((u for u in meta["units"] if (u["tag"], u["id"]) == (tag, cid)), None)
        if u is None:
            out[g] = {"proceed": False, "pilot": f"{tag} {cid}", "outcome": "the pilot was never submitted"}
            continue
        if why := unsettled(meta, run_dir, u):
            raise SystemExit(f"pilot {u['name']}: {why}")
        if launch_state(meta, run_dir, u)[0] != "job":  # whatever report lies beside it answers no launch of this unit
            out[g] = {"proceed": False, "pilot": f"{tag} {cid}", "outcome": unlaunched_reason(meta, run_dir, u)}
            continue
        res = grade(u, man, run_dir, None, arch[u["class"]], False, earlier_jobs(meta, run_dir, u))
        ok, why = landed_physical(res)
        if res["no_result"]:
            why = res["no_result"][1]
        out[g] = {"proceed": ok, "pilot": f"{tag} {cid}", "outcome": why}
    return out


def history(meta: dict, name: str) -> list[dict | None]:
    """One entry per invocation that listed unit `name`: its saved result, or None when the invocation saved none for it (it
    stopped first; results are saved one by one, so a sibling's may be there).  Results are
    read by position, so rows written without a `unit` key are attributed too.  An invocation stopped before saving results
    lists in `entered` the units it handed to klt; a unit absent from that list was still queued and reads as never invoked."""
    out = []
    for s in meta["submits"]:
        results, entered = s.get("results") or [], s.get("entered")
        for i, n in enumerate(s.get("units", [])):
            if n != name:
                continue
            if i < len(results) and results[i] is not None:
                out.append(results[i])
            else:
                out.append({"unit": n, "klt_invoked": False, "queued": True} if entered is not None and n not in entered else None)
    return out


def attempts(meta: dict, name: str) -> list[dict | None]:
    """`history` without the invocations that stopped while the unit was still queued: those attempted nothing."""
    return [r for r in history(meta, name) if not (r and r.get("queued"))]


def left_queued(meta: dict, run_dir: Path, u: dict) -> bool:
    """Whether the latest invocation listing `u` stopped before handing it to klt, and nothing else forbids launching it."""
    hist = history(meta, u["name"])
    return bool(hist and hist[-1] and hist[-1].get("queued")) and launch_state(meta, run_dir, u)[0] == "no_job"


def accepted_jobs(meta: dict, run_dir: Path, u: dict) -> set[str]:
    """Every distinct fleet job accepted for `u`, from the saved results and the current and archived launch receipts.  A report
    alone does not count: it may be another job's."""
    d = run_dir / u["dir"]
    receipts = [sim_common.launch_receipt(a) for a in (d, *d.glob("attempt*"))]
    return {r["job_id"] for r in [*history(meta, u["name"]), *receipts] if r and r.get("job_id")}


def never_invoked(r: dict | None) -> bool:
    """Whether saved result `r` proves its attempt never started klt."""
    return bool(r) and r.get("klt_invoked") is False


def reclaim_saved(d: Path, job: str) -> bool:
    """Whether an archived attempt of `d` holds the report that says the fleet reclaimed `job`.  Each attempt's report is read once and
    judged as that one document: a file replaced under a later read takes no part (issue #842)."""
    return any(sim_common.report_dict_interrupted(rep) and report_job(rep) == job
               for rep in (sim_common.usable_report(a / "report.json") for a in d.glob("attempt*")) if rep is not None)


def launch_state(meta: dict, run_dir: Path, u: dict) -> tuple[str, str]:
    """What is known of `u`'s launches, from the run directory and the results saved in run.json together.

    `("job", id)`: the run directory holds the receipt of an accepted job, and run.json does not contradict it.
    `("no_job", "")`: affirmative evidence that the latest launch started nothing (klt never invoked, or every error klt answered
    with is a pre-launch refusal), and every job accepted before it has its reclaim report archived.  `("unknown", why)`:
    anything else -- a job may have started, evidence is missing, or the receipt and run.json disagree."""
    d = run_dir / u["dir"]
    hist = history(meta, u["name"])
    invoked = [r for r in hist if not never_invoked(r)]
    last = (invoked[-1] if invoked else None) or {}
    receipt = sim_common.launch_receipt(d)
    job = receipt["job_id"] if receipt else None
    if invoked and invoked[-1] is None and not latest_evidence(meta, run_dir, u):
        return "unknown", ("run.json saved no answer for the latest launch and nothing in the run directory is marked as that "
                           "launch's (restore its directory), so a job may have started")
    if job:
        conflict = f"the receipt in the run directory names job {job}, but run.json "
        if hist and not invoked:
            return "unknown", conflict + "says klt was never invoked for this unit"
        if last.get("job_id"):
            return ("job", job) if last["job_id"] == job else ("unknown", conflict + (
                f"saved job {last['job_id']} for the latest launch, whose receipt is missing (restore it first)"))
        if last.get("status") != "CLIENT-TIMEOUT" and ("job_id" in last or "error_envelopes" in last):
            return "unknown", conflict + "saved an answer with no accepted job for the latest launch"
        if any(r and r.get("job_id") == job for r in invoked[:-1]):
            return "unknown", conflict + "gives that job to an earlier launch"
        return "job", job

    def no_job() -> tuple[str, str]:
        lost = sorted(j for j in accepted_jobs(meta, run_dir, u) if not reclaim_saved(d, j))
        if lost:
            return "unknown", (f"job {', '.join(lost)} was launched and its receipt is missing from the run directory, with no "
                               "archived reclaim report (restore it first)")
        return "no_job", ""

    if hist and (not invoked or (never_invoked(hist[-1]) and last.get("job_id"))):
        return no_job()  # a replacement that never started klt leaves the reclaimed job's files in attemptN/
    if last.get("job_id"):
        return "unknown", f"job {last['job_id']} was launched and its receipt is missing from the run directory (restore it first)"
    if "error_envelopes" not in last and not ((d / "job.json").is_file() and (d / "klt.stderr").is_file()):
        # without the saved answer, both of klt's streams must have survived: either one alone is only part of what klt said
        return "unknown", "klt's response was not saved, so a job may have started"
    if "error_envelopes" not in last and not latest_evidence(meta, run_dir, u):
        return "unknown", "the files that would show a refusal are not marked as the latest launch's, so a job may have started"
    errors = list(last.get("error_envelopes") or [])
    for f in (d / "job.json", d / "klt.stderr"):
        doc = sim_common._json_document(f.read_text()) if f.is_file() else None
        if isinstance(doc, dict) and doc.get("error"):
            errors.append(doc["error"])
    if errors and all(isinstance(e, dict) and e.get("code") in REFUSED_BEFORE_LAUNCH for e in errors):
        return no_job()
    return "unknown", "nothing shows that its launch was refused, so a job may have started"


def report_job(rep: dict) -> str | None:
    """The fleet job the usable report `rep` says it answers, or None."""
    env = rep.get("environment") or {}
    return (env.get("remote") or {}).get("job_id")


def foreign_report(rep: dict | None, job: str) -> str | None:
    """Why the report beside accepted job `job` is not that job's, or None (also when there is no usable report).  `rep` is that report
    as `sim_common.usable_report` read it: the job it answers is taken from the document that passed the usability test (issue #842)."""
    if rep is None or (got := report_job(rep)) == job:
        return None
    return f"the report beside job {job} answers job {got}; job {job} still awaits collection (`collect` attaches again)"


def missing_inputs(d: Path, rep: dict | None) -> list[str]:
    """What grading this collected job needs and the run directory lacks, judging `rep`, the report in `d` as `sim_common.usable_report`
    read it (None: there is none usable): the submitted netlist and request, and the waveform, deck and log of each corner that succeeded
    or names a waveform (a file that is gone, a path the report does not give, an empty deck or log, a deck cut short of its closing
    `.end`, or the waveform of a successful corner that cannot be read, such as a truncated one)."""
    rp = d / "report.json"
    if rep is None or sim_common.report_dict_interrupted(rep):
        return []
    gone = [str(f) for f in (d / "netlist.spice", d / "request.json") if not f.is_file()]
    for c in rep.get("corners") or []:
        art = c.get("artifacts") or {}
        if c.get("status") in (None, "error") and not art.get("waveform"):
            continue
        for k in ("waveform", "deck", "log"):
            if not art.get(k):
                gone.append(f"the {k} path of a corner with status {c.get('status')} in {rp}")
            elif not Path(art[k]).is_file():
                gone.append(art[k])
            elif k != "waveform" and not Path(art[k]).stat().st_size:
                gone.append(f"{art[k]} (empty)")
            elif k == "deck" and not Path(art[k]).read_bytes().rstrip().endswith(b"\n.end"):
                gone.append(f"{art[k]} (truncated: no closing .end)")
            elif k == "waveform" and c.get("status") not in (None, "error"):
                try:
                    sim_common.load_wave(Path(art[k]))
                except Exception as err:  # noqa: BLE001 -- any unreadable waveform is an incomplete collection, named to the caller
                    gone.append(f"{art[k]} (unreadable: {err!r})")
    return gone


@functools.lru_cache(maxsize=None)
def pinned_request_source(cls: str) -> tuple[dict, dict]:
    return sim_common.load_manifest(rs.MANIFEST), archives([cls])[cls]["requests"]


def request_is_launched(u: dict, doc: object) -> bool:
    """Whether `doc` is the request `u` was launched with: its archived request narrowed to its own corner.  Only the capacity
    wait may differ (it is set per invocation and reaches no simulator)."""
    if not isinstance(doc, dict):
        return False
    man, requests = pinned_request_source(u["class"])
    want = rs.variant_request(narrowed(requests[u["tag"]], corner_of(man, u["id"])), 0, None)
    got = copy.deepcopy(doc)
    if isinstance(got.get("batch"), dict):
        got["batch"].pop("capacity_wait_s", None)
    return got == want


def damaged_inputs(d: Path, u: dict) -> list[str]:
    """The prepared files of `u` that are gone or no longer what was handed to klt: the netlist against the launch digest
    run.json holds, the request against the one derived from the pinned archive for this unit's corner
    (`request_is_launched`).  No attach restores either."""
    nl, rq = d / "netlist.spice", d / "request.json"
    out = []
    if (have := sim_common.file_sha256(nl)) != u["deck_sha256"]:
        out.append(f"{nl} (" + ("missing" if have is None else f"hashes {have[:12]}, launched as {u['deck_sha256'][:12]}") + ")")
    if not rq.is_file() or (doc := sim_common._json_document(rq.read_text())) is None:
        out.append(f"{rq} (missing or unreadable)")
    elif not request_is_launched(u, doc):
        out.append(f"{rq} (not the request of corner {u['id']} of `{u['tag']}`)")
    return out


def unsettled(meta: dict, run_dir: Path, u: dict) -> str | None:
    """Why `u` cannot be graded or published yet (a job not collected, a launch of unknown outcome, another job's report,
    a run directory and run.json that describe different launches, or one restored without the job's files), or None."""
    if rg.pending_launch(run_dir / u["dir"]):
        return "it is not collected yet"
    if why := ledger_conflict(meta, run_dir, u):
        return f"{why} (restore the current run.json and run directory)"
    d = run_dir / u["dir"]
    state, what = launch_state(meta, run_dir, u)
    if state == "unknown":
        return what
    if state != "job":
        return None
    rep = sim_common.usable_report(d / "report.json")
    if why := foreign_report(rep, what):
        return why
    if gone := missing_inputs(d, rep):
        return f"job {what} was collected and these files are missing or unreadable (restore them, or `collect` attaches again): " + ", ".join(gone)
    if bad := damaged_inputs(d, u):
        return f"the prepared files of job {what} are not the launched ones (restore them): " + ", ".join(bad)
    return None


def retry_refusal(meta: dict, run_dir: Path, u: dict) -> str | None:
    """Why the plan's stop rule forbids submitting `u` again, or None when it allows it.

    Allowed: a launch that provably started no job (`launch_state`), and one resubmission of a job the fleet reclaimed.
    A result, a timeout, an outstanding job or an attempt of unknown outcome is kept."""
    d = run_dir / u["dir"]
    if rg.pending_launch(d):
        return "its job is still outstanding (collect it)"
    state, what = launch_state(meta, run_dir, u)
    if state == "unknown":
        return what
    if state == "job":
        rep = sim_common.usable_report(d / "report.json")
        if why := foreign_report(rep, what):
            return why
        if rep is None or not sim_common.report_dict_interrupted(rep):
            return f"job {what} returned a result or a timeout"
    if len(accepted_jobs(meta, run_dir, u)) > 1:  # only a reclaim leads to a second accepted job
        return "its one resubmission after a fleet reclaim is already spent"
    return None


def submit_ids(meta: dict, name: str) -> list[str | None]:
    """The id of each invocation that listed unit `name`, parallel to `history`."""
    return [s.get("id") for s in meta["submits"] for n in s.get("units", []) if n == name]


def read_mark(d: Path) -> str | None:
    """The invocation id `d` is marked as last launched by (`LAUNCH_MARK`), or None."""
    f = d / LAUNCH_MARK
    doc = sim_common._json_document(f.read_text()) if f.is_file() else None
    return doc.get("submit") if isinstance(doc, dict) else None


def latest_evidence(meta: dict, run_dir: Path, u: dict) -> bool:
    """Whether the files in `u`'s directory can only be, or are marked as, those of the latest invocation that may have handed
    it to klt: after an earlier attempt, an unmarked (restored) directory may hold that earlier one's."""
    tried = [i for i, r in zip(submit_ids(meta, u["name"]), history(meta, u["name"])) if not never_invoked(r)]
    if len(tried) < 2:
        return True
    mark = read_mark(run_dir / u["dir"])
    return mark is not None and tried[-1] == mark


def marker_conflict(meta: dict, run_dir: Path, u: dict) -> str | None:
    """Why the attempt `u`'s directory was last launched by (`LAUNCH_MARK`) is not the latest one run.json knows of, or None
    (also without a marker: a directory launched before markers were written)."""
    f = run_dir / u["dir"] / LAUNCH_MARK
    if not f.is_file():
        return None
    mark = read_mark(run_dir / u["dir"])
    ids = submit_ids(meta, u["name"])
    hist = history(meta, u["name"])
    where = f"{f.relative_to(run_dir)} shows "
    if mark is None or mark not in ids:
        return where + "a launch that run.json does not record"
    i = ids.index(mark)
    if hist[i] and hist[i].get("queued"):
        return where + "a launch of it that run.json still lists as queued"
    if any(not never_invoked(r) for r in hist[i + 1:]):
        return where + "an earlier launch than the latest one run.json records (the directory is older than the ledger)"
    return None


def ledger_conflict(meta: dict, run_dir: Path, u: dict) -> str | None:
    """Why the files in `u`'s directory and run.json describe different launches (an older copy of either was restored), or None.

    Checked before every submission and every disposition: the selection reads run.json, so a launch it lacks would be
    submitted again, or recorded as though it had never been made."""
    d = run_dir / u["dir"]
    if why := marker_conflict(meta, run_dir, u):
        return why
    tried = [r for r in history(meta, u["name"]) if not never_invoked(r)]
    listed = any(e["name"] == u["name"] for e in meta.get("units", []))
    dirs = [d, *sorted(d.glob("attempt*"))]
    receipts = {a: r["job_id"] for a in dirs if (r := sim_common.launch_receipt(a)) and r["job_id"]}
    f = d / sim_common.SUBMISSION_NAME
    doc = sim_common._json_document(f.read_text()) if f.is_file() else None
    in_flight = isinstance(doc, dict) and doc.get("outcome") in ("submitting", "client_timeout")
    later = f"{f.relative_to(run_dir)} shows an unanswered launch later than the last one run.json saved"
    if not tried:  # never handed to klt as far as run.json knows, so klt can have left nothing here
        held = [f for a in dirs for f in (a / "job.json", a / "report.json", a / "klt.stderr")
                if f.is_file() and (f.name != "klt.stderr" or f.stat().st_size)]
        if not listed and d.is_dir():
            held = [f for f in d.rglob("*") if f.is_file()]
        if not held:
            return later if in_flight else None
        jobs = f" (receipt of job {', '.join(sorted(set(receipts.values())))})" if receipts else ""
        return f"run.json records no launch of it, but {', '.join(str(f.relative_to(run_dir)) for f in sorted(held))} exists{jobs}"
    saved = {r["job_id"] for r in tried if r and r.get("job_id")}
    # no answer was read: the invocation stopped, the client timed out, or the call raised after klt had started
    unanswered = sum(r is None or r.get("status") == "CLIENT-TIMEOUT" or bool(r.get("error") and r.get("klt_invoked")) for r in tried)
    if len(unsaved := sorted(set(receipts.values()) - saved)) > unanswered:
        return f"the receipt of job {', '.join(unsaved)} is in its directory, but run.json saved no launch that can have made it"
    last = tried[-1]
    # an answered launch leaves `submitting` behind only when one of its own receipts could not be written
    write_failed = bool(last and last.get("write_errors")) and latest_evidence(meta, run_dir, u)
    if in_flight and not write_failed and last and ("job_id" in last or "error_envelopes" in last) \
            and last.get("status") != "CLIENT-TIMEOUT":
        return later
    return None


def unlisted_conflicts(meta: dict, run_dir: Path) -> list[str]:
    """`ledger_conflict` of every point run.json does not list: a restored older ledger lacks units that were launched since."""
    listed = {u["name"] for u in meta["units"]}
    return [f"{u['name']}: {why}" for u in map(unit_of, points(meta["head"]) if "head" in meta else [])
            if u["name"] not in listed and (why := ledger_conflict(meta, run_dir, u))]


def history_conflict(run_id: str, meta: dict | None) -> str | None:
    """Why `meta` (None: there is no run.json) does not continue the submission history a record of run `run_id` published, or
    None (also for a run no record names).  Unit files can be gone or as old as the ledger, so only the records show this."""
    published = []
    for f in (HERE / "records").glob("*-unresolved-rerun.json"):
        was = json.loads(f.read_text()).get("run_meta") or {}
        if was.get("run_id") == run_id:
            published.append((len(was.get("submits") or []), f.stem, was))
    snap = HERE / "netlist-snapshots"
    for n, rid, was in sorted(published, key=lambda p: p[:2], reverse=True):
        if meta is None or any(meta.get(k) != was.get(k) for k in ("started_utc", "head")) or meta["submits"][:n] != was.get("submits"):
            kept = [r for m, r, _ in sorted(published, key=lambda p: p[:2], reverse=True) if (snap / r / "run.json").is_file()]
            where = f"restore {snap / kept[0] / 'run.json'}" if kept else f"restore the run.json behind record {rid}"
            state = "is missing" if meta is None else "does not continue it"
            return (f"run {run_id}: record {rid} published its submission history and the local run.json {state}; {where} "
                    "(or use an unused run id to start a new experiment)")
    return None


def check_run_id(run_id: str | None) -> None:
    """A run id is one plain directory name under `BUILD`.  Another spelling of a run's directory (a trailing slash, `./`, a
    link) would read its files while matching no record's run id."""
    if run_id is None:
        return
    if run_id in ("", ".", "..") or run_id != Path(run_id).name or (BUILD / run_id).resolve() != BUILD.resolve() / run_id:
        raise SystemExit(f"run id {run_id!r} is not the plain name of a run directory under {BUILD}")


def load_ledger(run_dir: Path, run_id: str) -> dict | None:
    """The run.json of run `run_id` (None: there is none), refused unless it is that run's own and continues every submission
    history published for it.  `run`, `collect` and `record` all read it through here, before acting."""
    rp = run_dir / "run.json"
    meta = json.loads(rp.read_text()) if rp.is_file() else None
    if meta is not None and meta.get("run_id") != run_id:
        raise SystemExit(f"{rp} is the ledger of run {meta.get('run_id')!r}, not of run {run_id!r}")
    if why := history_conflict(run_id, meta):
        raise SystemExit(why)
    return meta


def cmd_plan(args) -> int:
    for p in points(cr.git("rev-parse", "--verify", "HEAD^{commit}")):
        print(f"{p['role']:<8} {p['group']:<8} {p['tag']:<40} {p['id']:<16} {p['earlier_disposition']}")
    return 0


def cmd_run(args) -> int:
    evidence_store.preflight_or_exit()
    cr.resolve_pdk(cr.load_pin())
    gi = rg.source_state()
    sim_common.refuse_unsubmittable(gi, False, require_pushed=True)
    check_run_id(args.run_id)  # before a directory is created for it
    reuse = "require" if args.retry or args.stage == "rest" else "allow" if args.run_id else None
    run_id, run_dir, now = sim_common.open_run(BUILD, args.run_id, gi["sha"], reuse=reuse)
    with run_locked(run_dir, run_id):
        return _launch_locked(args, run_id, run_dir, now, gi)


@contextlib.contextmanager
def run_locked(run_dir: Path, run_id: str):
    """One `run` or `record` per run id at a time: every read, selection and write of run.json happens under this lock."""
    with open(run_dir / ".submit.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"run {run_id}: another submit, retry or record of this run is in progress") from None
        yield


@contextlib.contextmanager
def publishing():
    """One `record` or `restate` at a time across all runs: record ids have one-second resolution and name no run, so the
    existence check and the writes it guards must not interleave."""
    BUILD.mkdir(parents=True, exist_ok=True)
    with open(BUILD / ".record.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("another record or restate is publishing; run this again when it has finished") from None
        yield


def write_meta(path: Path, meta: dict) -> None:
    """Replace `path` atomically (the caller holds the run's submit lock)."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(meta, indent=2) + "\n")
    os.replace(tmp, path)


def _launch_locked(args, run_id: str, run_dir: Path, now: datetime, gi: dict) -> int:
    man = sim_common.load_manifest(rs.MANIFEST)
    rp = run_dir / "run.json"
    meta = load_ledger(run_dir, run_id)
    if meta is None:
        if args.retry or args.stage == "rest":
            raise SystemExit(f"{rp} does not exist")
        if held := sorted(f.name for f in run_dir.iterdir() if f.name not in (".submit.lock", rp.name + ".tmp")):
            raise SystemExit(f"run {run_id}: {rp} is missing but the run directory holds {', '.join(held)}; restore run.json "
                             "(a fresh ledger would submit those units again)")
        meta = {"run_id": run_id, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": gi, "head": gi["sha_full"],
                "klt_client": sim_common.klt_version(), "script": SCRIPT, "issue": ISSUE, "submit_mode": "submit-only",
                "capacity_wait_s": args.wait_for_capacity, "save_mode": rs.SAVE_MODE, "units": [], "submits": []}
    arch = archives(rg.CLASSES)
    all_points = points(meta["head"])
    if args.retry:
        todo = [u for u in meta["units"] if u["name"] in args.retry]
        if len(todo) != len(args.retry):
            raise SystemExit("--retry names a unit this run never launched")
        refused = [f"{u['name']}: {why}" for u in todo if (why := retry_refusal(meta, run_dir, u))]
        if refused:
            raise SystemExit("--retry is not allowed by the stop rule:\n  " + "\n  ".join(refused))
    else:
        if args.stage == "pilot":
            sel = [p for p in all_points if p["role"] in ("pilot", "control")]
        else:
            meta["gate"] = gate(meta, man, run_dir, arch)
            sel = [p for p in all_points if p["role"] == "rest" and meta["gate"][p["group"]]["proceed"]]
            print(json.dumps(meta["gate"], indent=1))
        have = {u["name"]: u for u in meta["units"]}
        todo = [u for u in map(unit_of, sel) if u["name"] not in have or left_queued(meta, run_dir, have[u["name"]])]
    todo = at_most(todo, args.at_most)
    if stale := [f"{u['name']}: {why}" for u in todo if (why := ledger_conflict(meta, run_dir, u))]:
        raise SystemExit(f"run {run_id}: nothing was submitted; {rp} does not match the run directory (restore the current "
                         "run.json):\n  " + "\n  ".join(stale))
    prepared = []
    for u in todo:
        a = arch[u["class"]]
        deck = rs.variant_deck(a["netlists"][u["tag"]], VARIANT)
        req = rs.variant_request(narrowed(a["requests"][u["tag"]], corner_of(man, u["id"])), args.wait_for_capacity, None)
        prepared.append(({**u, "archived_sha256": a["sha256"][u["tag"]], "deck_sha256": rs.sha256(deck)}, deck, req))
    launched = {u["name"]: u for u in meta["units"]}
    if moved := [p[0]["name"] for p in prepared if launched.get(p[0]["name"], p[0])["deck_sha256"] != p[0]["deck_sha256"]]:
        raise SystemExit("a unit no longer hashes to the deck it was first listed with: " + ", ".join(moved))
    meta["units"] += [p[0] for p in prepared if p[0]["name"] not in launched]
    meta["submits"].append({"id": uuid.uuid4().hex, "at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "stage": args.stage,
                            "retry": args.retry, "source_sha": gi["sha_full"], "units": [p[0]["name"] for p in prepared], "entered": []})
    write_meta(rp, meta)
    ledger = threading.Lock()

    saved: list[dict | None] = [None] * len(prepared)

    def keep(u, result):
        """Save a unit's result when it is known: an invocation stopped while a sibling waits must not lose it."""
        with ledger:
            saved[next(i for i, q in enumerate(prepared) if q[0]["name"] == u["name"])] = result
            meta["submits"][-1]["results"] = list(saved)
            try:
                write_meta(rp, meta)
            except OSError as err:  # the write after the batch tries again
                sim_common.say(f"[error] saving the result of {u['name']} raised: {err!r}")
        return result

    def launch(p):
        u, deck, req = p
        invoked = []

        def not_started():  # the OS started no klt process: withdraw the `submitting` receipt of this attempt
            invoked.clear()
            write_meta(run_dir / u["dir"] / sim_common.SUBMISSION_NAME, {"outcome": "not_started"})

        def entering():  # on disk before klt runs: an interrupted invocation then tells queued units from unanswered ones
            with ledger:
                meta["submits"][-1]["entered"].append(u["name"])
                write_meta(rp, meta)
                write_meta(run_dir / u["dir"] / LAUNCH_MARK, {"submit": meta["submits"][-1]["id"]})
            invoked.append(True)

        try:
            res = sim_common.submit_prepared(run_dir / u["dir"], deck, req, f"{u['name']} -> batch fleet (launch only)", u["name"],
                                             submit_only=True, before_launch=entering, on_not_started=not_started,
                                             keep_answer_on_write_error=True, return_client_timeout=True)
        except Exception as err:  # noqa: BLE001 -- recorded with the unit and whether klt ran, never swallowed
            sim_common.say(f"[error] submit {u['name']} raised: {err!r}")
            return keep(u, {"unit": u["name"], "error": repr(err), "klt_invoked": bool(invoked)})
        if res.get("write_errors"):
            res["write_errors"] = [sim_common.scrub(e, run_dir, rs.REPO_ROOT) for e in res["write_errors"]]
        return keep(u, {"unit": u["name"], **res})

    results = sim_common.fan_out(launch, prepared, 2)
    meta["submits"][-1]["results"] = results
    write_meta(rp, meta)
    print(f"run id {run_id}: {len(prepared)} unit(s) launched; raw outputs {run_dir}")
    return 0


def cmd_collect(args) -> int:
    check_run_id(args.run_id)
    run_dir = BUILD / args.run_id
    with run_locked(run_dir, args.run_id):  # a consistent ledger and receipts; the attaches run outside the lock
        if (meta := load_ledger(run_dir, args.run_id)) is None:
            raise SystemExit(f"{run_dir / 'run.json'} does not exist")
        conflicts, ambiguous = unlisted_conflicts(meta, run_dir), {}
        for u in meta["units"]:
            d = run_dir / u["dir"]
            receipts = [sim_common.launch_receipt(a) for a in (d, *d.glob("attempt*"))]
            held = {r["job_id"] for r in receipts if r and r.get("job_id")}
            lost = sorted({r["job_id"] for r in history(meta, u["name"]) if r and r.get("job_id")} - held)
            state, why = launch_state(meta, run_dir, u)
            accepted = bool(receipts[0] and receipts[0]["job_id"])
            if accepted and state != "job":
                conflicts.append(f"{u['name']}: {why}")
            elif lost:
                conflicts.append(f"{u['name']}: restore the receipt of job {', '.join(lost)}, which run.json saved as accepted")
            elif contradiction := ledger_conflict(meta, run_dir, u):
                conflicts.append(f"{u['name']}: {contradiction}")
            elif state == "unknown":
                ambiguous[u["name"]] = why  # nothing to attach to, and no proof that nothing was launched
        if conflicts:
            raise SystemExit("nothing was attached:\n  " + "\n  ".join(conflicts))
    units = [u for u in meta["units"] if u["name"] not in ambiguous]
    results = sim_common.fan_out(lambda u: {"unit": u["name"], **collect_unit(run_dir, u)}, units, args.jobs)
    # an attach that left its unit ungradeable is the caller's to see: `skipped` rows attached nothing
    failed = [f"{u['name']}: {why} (attach exit {r.get('exit')}, report status {r.get('status')})"
              for u, r in zip(units, results) if "skipped" not in r and (why := unsettled(meta, run_dir, u))]
    if failed:
        failed = ["attach did not settle every unit:", *failed]
    # a skipped unit attached nothing, but a damaged prepared file is still the caller's to restore
    if bad := [f"{u['name']}: {why}" for u, r in zip(units, results) if "skipped" in r and not rg.pending_launch(run_dir / u["dir"])
               and launch_state(meta, run_dir, u)[0] == "job" and (why := unsettled(meta, run_dir, u))]:
        failed += ["collected units that cannot be graded:", *bad]
    if ambiguous:
        failed += ["launch of unknown outcome, not attached:", *(f"{n}: {why}" for n, why in ambiguous.items())]
    if failed:
        raise SystemExit("\n  ".join(failed))
    return 0


def collect_unit(run_dir: Path, u: dict) -> dict:
    """Attach to one unit's job; again when the report beside it is another job's or files it names are gone.  The attach
    archives the earlier report, it does not delete it.  Both callbacks read the report when `collect_locked` calls them, under
    the unit's lock, and each judges the one document it read (issue #842)."""
    d = run_dir / u["dir"]
    return rg.collect_locked(run_dir, d, u["name"], lambda: bool(missing_inputs(d, sim_common.usable_report(d / "report.json"))),
                             foreign=lambda at, job: foreign_report(sim_common.usable_report(at / "report.json"), job), noun="unit",
                             reclaimed_note="", no_receipt="no launch receipt")


def last_failure(meta: dict, run_dir: Path, u: dict) -> str:
    """What the latest saved attempt of `u` says went wrong."""
    last = next((r for r in reversed(attempts(meta, u["name"])) if r), {})
    errors = last.get("error_envelopes") or []
    if not (errors or last.get("error")):
        rc = sim_common.launch_receipt(run_dir / u["dir"])
        errors = [rc["refusal"]] if rc and rc["refusal"] else []
    what = last.get("error") or "; ".join(f"{e.get('code')}: {e.get('message') or ''}" for e in errors) or "no saved error"
    return sim_common.scrub(str(what), run_dir, rs.REPO_ROOT)[:200]


def later_attempts(meta: dict, u: dict) -> int:
    """How many saved attempts of `u` followed the one that was accepted (all but the first when run.json names no job)."""
    hist = attempts(meta, u["name"])
    took = [i for i, r in enumerate(hist) if r and r.get("job_id")]
    return len(hist) - 1 - (took[-1] if took else 0)


def attempt_said(r: dict | None) -> str:
    """What saved submit result `r` (None: the invocation saved none) says about its attempt."""
    if r is None:
        return f"{sim_common.SUBMIT_UNRESOLVED}: no answer was saved for this submit; whether a worker ran is not established"
    if r.get("job_id"):
        return f"fleet job {r['job_id']} was accepted and reclaimed with no corner result"
    if r.get("status") == "CLIENT-TIMEOUT":
        return f"{sim_common.CLIENT_TIMEOUT}: klt did not return; whether a worker ran is not established"
    errors = "; ".join(str(e.get("message") or e.get("code")) for e in r.get("error_envelopes") or [])
    return errors or r.get("error") or f"klt exit {r.get('exit')}, report status {r.get('status')}, no error envelope"


def earlier_failures(meta: dict, name: str, job: str | None, run_dir: Path) -> list[str]:
    """A unit's `failed_earlier_attempts`: one line per submit in run.json other than the one that stands (the submit that
    was given `job`, else the latest).  Read from the submit ledger, not the `attemptN/` directories: `collect` archives
    there too, and an attach is not a submit."""
    tried = attempts(meta, name)
    took = [i for i, r in enumerate(tried) if job and r and r.get("job_id") == job]
    stands = took[-1] if took else len(tried) - 1
    return [sim_common.scrub(attempt_said(r), run_dir, rs.REPO_ROOT)[:400] for i, r in enumerate(tried) if i != stands]


def set_history(info: dict, lines: list[str]) -> None:
    info.pop("failed_earlier_attempts", None)
    if lines:
        info["failed_earlier_attempts"] = lines


def unlaunched_reason(meta: dict, run_dir: Path, u: dict) -> str | None:
    """Why `u` was not run when its latest launch started nothing (`launch_state` is `no_job`), from its saved attempts, naming
    a reclaimed job it was meant to replace; else None."""
    if launch_state(meta, run_dir, u)[0] != "no_job":
        return None
    what = last_failure(meta, run_dir, u)
    if jobs := sorted(accepted_jobs(meta, run_dir, u)):
        return (f"fleet job {', '.join(jobs)} was accepted and reclaimed, so whether its corner ran is unknown; no replacement was accepted in "
                f"{later_attempts(meta, u)} later attempt(s); last: {what}")
    if not (tried := attempts(meta, u["name"])):
        return "it was queued and never handed to klt"
    return f"no fleet job was accepted in {len(tried)} launch attempt(s); last: {what}"


def quotes_log(message: str) -> bool:
    """Whether a placeholder's message quotes a nonempty engine log (klt writes `[<name>.log tail: <lines>]`)."""
    _, found, tail = message.partition(LOG_TAIL)
    return bool(found) and not tail.lstrip().startswith("]") and bool(tail.strip())


def no_result(rep: dict | None) -> tuple[str, str] | None:
    """`(status, reason)` when every corner of the usable report `rep` (None: there is none) is klt's placeholder for a unit it has no
    result of, else None.

    klt writes the same placeholder for a unit it never started and for one whose job failed, timed out or was lost, so only
    affirmative evidence makes a point `not run`.  An engine log quoted in the diagnostic shows the simulator ran."""
    if rep is None:
        return None
    corners = rep.get("corners") or []
    if not corners or not all(unrun_placeholder(c) for c in corners):
        return None
    diags = [g for c in corners for g in c.get("diagnostics") or []]
    said = "; ".join(dict.fromkeys(f"{g.get('code')}: {g.get('message') or ''}" for g in diags)) or "no diagnostic"
    if all(launch_failed(c) or any(g.get("code") in NEVER_STARTED_CODES for g in c.get("diagnostics") or []) for c in corners):
        return "not run", "its corner never ran: " + said[:300]
    if any(quotes_log(str(g.get("message") or "")) for g in diags):
        return "still unresolved", "its simulator ran and left no result: " + said[:600]
    return "still unresolved", "the fleet returned no result, so whether its corner ran is unknown: " + said[:300]


def reached_client(meta: dict, u: dict) -> bool:
    """Whether any attempt of `u` may have invoked klt, so a prepared deck and request were handed to it."""
    hist = history(meta, u["name"])
    return not hist or not all(never_invoked(r) for r in hist)


def grade_refused(u: dict, man: dict, run_dir: Path, corners_dir: Path | None, archived: dict, snap_dir: Path | None) -> dict:
    """The deck check and `not submitted` point of a unit whose launch was refused: the prepared deck, request and receipt,
    graded and snapshotted without whatever report lies beside them."""
    d = run_dir / u["dir"]
    with tempfile.TemporaryDirectory() as td:
        view = Path(td)
        shutil.copytree(d, view / u["dir"], ignore=lambda at, names: {"report.json"} & set(names) if Path(at) == d else set())
        res = grade(u, man, view, corners_dir, archived, corners_dir is not None)
        res["info"]["netlist_lines_differing"] = netlist_check(u, view, archived)
        res["info"]["differences_from_the_45_corner_request"] = rg.changed_keys(
            json.loads((view / u["dir"] / "request.json").read_text()), archived["requests"][u["tag"]])
        if snap_dir is not None:
            sim_common.snapshot_request_artifacts(view / u["dir"], u["name"], snap_dir, corners_dir, run_dir, rs.REPO_ROOT)
    return res


def status_of(p: dict, row: dict, res: dict | None, control_ok: bool, gates: dict) -> tuple[str, str]:
    """`(resolved | still unresolved | not run, reason)` of one point, per the committed plan."""
    if res is None:
        g = gates.get(p["group"], {})
        if p.get("role") == "pilot":
            return "not run", "this pilot was never submitted"
        if g.get("proceed"):
            return "not run", "its pilot landed physical, but the point was never submitted: the builder session's launch window closed first"
        return "not run", f"the pilot of group `{p['group']}` ({g.get('pilot')}) kept it closed: {g.get('outcome')}"
    if res["info"].get("job_id") is None:
        return "not run", f"no fleet job answered for it: {str(res['info'].get('outcome'))[:200]}"
    pts = res.get("points") or []
    if pts and all(pt["outcome"] == "NOT_COVERED" for pt in pts):  # a job was accepted and returned no corner result (reclaimed)
        return "still unresolved", f"no corner result, so whether its corner ran is unknown: {pts[0].get('reason')}"
    if row["disposition"] != "SOLVER-ARTIFACT":
        return "still unresolved", row["basis"]
    if not control_ok:
        return "still unresolved", "a physical, passing, agreeing landing, but a negative control did not reproduce: " + row["basis"]
    return "resolved", row["basis"]


def predecessor(record_id: str, head: str, cls: str | None, run_id: str | None) -> dict:
    """The committed record `record_id`, refused unless it is an earlier record of this re-run: its kind, and (when given)
    its class and run id.  A source disposition of the same class is not superseded by its re-run."""
    old = rs.committed_record(record_id, head)
    if cls is not None and old.get("class") != cls:
        raise SystemExit(f"--supersedes {record_id} is a record of class {old.get('class')}, not {cls}")
    if old.get("kind") != "unresolved-rerun":
        raise SystemExit(f"--supersedes {record_id} is not an unresolved-rerun record; it stays current")
    if run_id is not None and (got := (old.get("run_meta") or {}).get("run_id")) != run_id:
        raise SystemExit(f"--supersedes {record_id} records run {got}, not run {run_id}")
    return old


def cmd_record(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(rs.MANIFEST)
    check_run_id(args.run_id)
    run_dir = BUILD / args.run_id
    if not (run_dir / "run.json").is_file():
        raise SystemExit(f"{run_dir / 'run.json'} does not exist")
    with run_locked(run_dir, args.run_id), publishing():
        return _record_locked(args, man, run_dir)


def _record_locked(args, man: dict, run_dir: Path) -> int:
    rp = run_dir / "run.json"
    meta = load_ledger(run_dir, args.run_id)
    if stale := unlisted_conflicts(meta, run_dir):  # one an older run.json lacks would read as never run
        raise SystemExit("\n  ".join(["restore the current run.json:", *(f"unit {c}" for c in stale)]))
    for u in meta["units"]:  # before anything is graded or written
        if why := unsettled(meta, run_dir, u):
            raise SystemExit(f"unit {u['name']}: {why}")
        d = run_dir / u["dir"]
        if unlaunched_reason(meta, run_dir, u) and reached_client(meta, u):
            if gone := damaged_inputs(d, u):
                raise SystemExit(f"unit {u['name']}: restore the prepared files of its refused launch: " + ", ".join(gone))
    if args.supersedes and not args.cls:
        raise SystemExit("--supersedes names one record: give --class too")
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    gi = rg.source_state()
    drift = rg.deck_drift(meta["source"]["sha_full"], gi["sha_full"])
    sim_common.refuse_unrecordable(gi, drift, False, False)
    head = cr.git("rev-parse", "--verify", "HEAD^{commit}")
    if args.supersedes:
        predecessor(args.supersedes, head, args.cls, meta["run_id"])
    wanted = [args.cls] if args.cls else list(rg.CLASSES)
    arch = archives(rg.CLASSES)
    all_points = points(meta["head"])
    launched = {(u["tag"], u["id"]): u for u in meta["units"]}
    now = datetime.now(timezone.utc)
    ids = {c: f"{now:%Y%m%d}-{now:%H%M%S}-{gi['sha']}-{c}-unresolved-rerun" for c in rg.CLASSES}

    graded, stage_dirs, snap_dirs, unlaunched, unanswered = {}, {}, {}, {}, {}
    for cls, rid in ids.items():
        snap_dirs[cls] = HERE / "netlist-snapshots" / rid
        stage_dirs[cls] = evidence_store.stage_dir_for(rs.SLUG, rid)
        write = cls in wanted  # the other class is still graded: the controls and the gate span both
        if write:
            sim_common.refuse_existing((HERE / "records" / f"{rid}.md", HERE / "records" / f"{rid}.json", stage_dirs[cls],
                                        snap_dirs[cls], evidence_store.manifest_path(rs.SLUG, rid)))
        corners_dir, snap_dir = (stage_dirs[cls], snap_dirs[cls]) if write else (None, None)
        for p in (p for p in all_points if p["class"] == cls):
            u = launched.get((p["tag"], p["id"]))
            if not u:
                continue
            why = unlaunched_reason(meta, run_dir, u)
            if why:  # a reclaimed job whose replacement never launched may have run
                unlaunched[(u["tag"], u["id"])] = ("still unresolved" if accepted_jobs(meta, run_dir, u) else "not run", why)
                if not reached_client(meta, u):
                    continue
            if rs.sha256(rs.variant_deck(arch[cls]["netlists"][u["tag"]], VARIANT)) != u["deck_sha256"]:
                raise SystemExit(f"unit {u['name']}: the archived deck no longer hashes to the launched deck")
            if why:
                res = graded[(u["tag"], u["id"])] = grade_refused(u, man, run_dir, corners_dir, arch[cls], snap_dir)
                set_history(res["info"], earlier_failures(meta, u["name"], None, run_dir))
                continue
            res = grade(u, man, run_dir, corners_dir, arch[cls], write, earlier_jobs(meta, run_dir, u))
            if res["no_result"]:
                unanswered[(u["tag"], u["id"])] = res["no_result"]
            elif (res["points"][0].get("check") or {}).get("error_class") == "corner_attribution":
                unanswered[(u["tag"], u["id"])] = "still unresolved", ("whether its corner ran is unknown: "
                                                                       + sim_common.scrub(res["points"][0]["check"]["detail"], run_dir, rs.REPO_ROOT))
            res["info"]["netlist_lines_differing"] = netlist_check(u, run_dir, arch[cls])
            submitted = json.loads((run_dir / u["dir"] / "request.json").read_text())
            res["info"]["differences_from_the_45_corner_request"] = rg.changed_keys(submitted, arch[cls]["requests"][u["tag"]])
            set_history(res["info"], earlier_failures(meta, u["name"], res["info"].get("job_id"), run_dir))
            graded[(u["tag"], u["id"])] = res
            if later_attempts(meta, u) > 0 and sim_common.report_interrupted(run_dir / u["dir"] / "report.json"):
                res["replacement"] = (f"{later_attempts(meta, u)} replacement attempt(s) started no job; last: "
                                      + last_failure(meta, run_dir, u))
            if write:
                sim_common.snapshot_request_artifacts(run_dir / u["dir"], u["name"], snap_dir, corners_dir, run_dir, rs.REPO_ROOT)

    gates = gate(meta, man, run_dir, arch)  # from the collected evidence, whether or not `run --stage rest` was called
    controls = []
    for p in (p for p in all_points if p["role"] == "control"):
        res = graded.get((p["tag"], p["id"]))
        entry = rs.run_entry(res["points"][0] if res else None, res["info"].get("job_id") if res else None)
        diff = rs.disagreements(p["klu"]["values"], entry["values"])
        controls.append({"class": p["class"], "tag": p["tag"], "id": p["id"], "klu_verdict": p["klu"]["verdict"], "verdict": entry["verdict"],
                         "differences_from_klu_reading": diff, "reproduces": entry["verdict"] == p["klu"]["verdict"] and not diff,
                         "klu_values": p["klu"]["values"], "values": entry["values"], "runtime_s": entry.get("runtime_s"), "job_id": entry.get("job_id")})
    control_ok = all(c["reproduces"] for c in controls)

    for cls, rid in ((c, ids[c]) for c in wanted):
        src = rs.committed_record(SOURCES[cls], head)
        old = rs.committed_record(rs.PAIRS[cls]["predecessor"], head)
        new = rs.committed_record(rs.PAIRS[cls]["successor"], head)
        rows, pts, units = [], [], []
        for p in (p for p in all_points if p["class"] == cls):
            res = graded.get((p["tag"], p["id"]))
            if res:
                pts += res["points"]
                units.append(res["info"])
            if p["role"] == "control":
                continue
            row = rs.build_comparison({p["tag"]: {p["move"]: [p["id"]]}}, old, new, {VARIANT: res["points"] if res else []})[0]
            key = (p["tag"], p["id"])
            status, reason = unlaunched.get(key) or unanswered.get(key) or status_of(p, row, res, control_ok, gates)
            entry = row["runs"][VARIANT]
            earlier = res["info"].get("earlier_jobs") if res else None
            if earlier and said_of(earlier) not in reason:
                reason += "; " + said_of(earlier)
            if res and res.get("replacement"):
                reason += "; " + res["replacement"]
            rows.append({**row, "group": p["group"], "role": p["role"], "earlier_disposition": p["earlier_disposition"], "status": status,
                         "reason": reason, "differences_from_klu_reading": (rs.disagreements(p["klu"]["values"], entry["values"])
                         if p["klu"]["verdict"] in rs.RESOLVED and entry["verdict"] in rs.RESOLVED else None)})
        if len(rows) != len(src["comparison"]) - sum(r["disposition"] == "SOLVER-ARTIFACT" for r in src["comparison"]):
            raise SystemExit(f"{cls}: the record does not list every unresolved point")
        pdk_d, tools_d = sim_common.record_pdk_tools(pdk, pin, meta, pts, units)
        pdk_d.update(sim_common.fleet_pdk_fields((sim_common.answered_runner_pdk(q) for q in units), pin))
        if any(u["class"] == cls for u in meta["units"]):  # the ledger is kept even when no launch of the class was accepted
            snap_dirs[cls].mkdir(parents=True, exist_ok=True)
            shutil.copyfile(rp, snap_dirs[cls] / "run.json")
        totals = {s: sum(r["status"] == s for r in rows) for s in ("resolved", "still unresolved", "not run")}
        rec = {"record_id": rid, "kind": "unresolved-rerun", "class": cls, "issue": ISSUE, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
               "author": args.author or cr.default_author(), "supersedes": args.supersedes,
               "experiment": {k: man[k] for k in ("slug", "title", "claim", "provenance", "provenance_source", "statistical_convention")},
               "variant": {"name": VARIANT, "options_line": rs.VARIANTS[VARIANT][0], "archived_options_line": rs.ARCHIVED_OPTIONS},
               "source_disposition": SOURCES[cls], "deck_record": arch[cls]["record"], "totals": totals, "comparison": rows, "controls": controls,
               "gate": gates, "points": pts, "units": units, "agreement_bands": {k: list(b) for k, b in rs.AGREE_BANDS.items()},
               "pdk": pdk_d, "tools": tools_d, "git": gi, "run_source": meta["source"], "deck_drift": drift,
               "run_meta": {k: meta.get(k) for k in ("run_id", "started_utc", "head", "capacity_wait_s", "save_mode", "submits")},
               "follow_on": Path(args.notes_file).read_text().strip() if args.notes_file else "",
               "links": {"plan": PLAN, "driver": SCRIPT, "checker": "sim/glitch-top/glitch_checker.py",
                         "source_disposition": f"sim/glitch-top/records/{SOURCES[cls]}.json",
                         "netlist_snapshots": f"sim/glitch-top/netlist-snapshots/{rid}/" if snap_dirs[cls].is_dir() else None,
                         "artifact_manifest": None, "artifact_summary": None,
                         "json": f"sim/glitch-top/records/{rid}.json", "record": f"sim/glitch-top/records/{rid}.md"}}
        if stage_dirs[cls].is_dir() and any(stage_dirs[cls].rglob("*")):
            manifest, summary = evidence_store.store_or_exit(rs.SLUG, rid, stage_dirs[cls])
            rec["links"].update({"artifact_manifest": str(manifest.relative_to(rs.REPO_ROOT)), "artifact_summary": str(summary.relative_to(rs.REPO_ROOT))})
        (HERE / "records" / f"{rid}.json").write_text(json.dumps(rec, indent=1, sort_keys=True, default=float) + "\n")
        (HERE / "records" / f"{rid}.md").write_text(render_md(rec))
        print(f"record {rid}: {totals}; controls reproduce: {control_ok}")
    return 0


def cmd_restate(args) -> int:
    with publishing():
        return _restate_locked(args)


def _restate_locked(args) -> int:
    """Append-only correction: a new record superseding a committed one.  Nothing is re-graded; every measurement, and the
    provenance of its grading, is carried forward.  A control job id the old record already attributes is kept; a
    missing one (both classes) is read from the old record's run history, and the netlist snapshots from the commit that holds the old record, never the working copy."""
    head = cr.git("rev-parse", "--verify", "HEAD^{commit}")
    if not args.supersedes:
        raise SystemExit("restate needs --supersedes <record id>")
    old = predecessor(args.supersedes, head, None, None)
    now = datetime.now(timezone.utc)
    rid = f"{now:%Y%m%d}-{now:%H%M%S}-{head[:8]}-{old['class']}-unresolved-rerun"
    snap = HERE / "netlist-snapshots" / rid
    sim_common.refuse_existing((HERE / "records" / f"{rid}.md", HERE / "records" / f"{rid}.json", snap))
    rec = copy.deepcopy(old)
    jobs = {r["unit"]: r["job_id"] for s in old["run_meta"]["submits"] for r in s.get("results") or [] if r and r.get("job_id")}
    graded = {u["name"]: u.get("job_id") for u in old.get("units", [])}
    for c in rec["controls"]:
        name = unit_of(c)["name"]
        kept = c.get("job_id") or graded.get(name)
        if kept and jobs.get(name) not in (None, kept):
            print(f"warning: control {name} keeps job {kept}, to which its measurement is attributed; the run history names {jobs[name]}")
        c["job_id"] = kept or jobs.get(name)
    run_dir = BUILD / str(old["run_meta"].get("run_id"))
    for u in rec.get("units", []):
        if history(old["run_meta"], u["name"]):  # without a ledger entry there is nothing better than what the record says
            set_history(u, earlier_failures(old["run_meta"], u["name"], u.get("job_id"), run_dir))
    old_snap = f"{HERE.relative_to(rs.REPO_ROOT).as_posix()}/netlist-snapshots/{args.supersedes}"
    names = cr.git("ls-tree", "-r", "--name-only", head, "--", old_snap).splitlines()
    blobs = {Path(n).relative_to(old_snap): cr.committed_blob(n, head) for n in names}
    if not blobs or None in blobs.values():
        raise SystemExit(f"the netlist snapshots of {args.supersedes} are not readable at {head[:12]}")
    rec.update({"record_id": rid, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(),
                "supersedes": args.supersedes, "carried_forward_from": args.supersedes,
                "follow_on": Path(args.notes_file).read_text().strip()})
    snap.mkdir(parents=True)
    for name, data in blobs.items():
        (snap / name).write_bytes(data)
    rec["links"].update({"netlist_snapshots": f"sim/glitch-top/netlist-snapshots/{rid}/",
                         "json": f"sim/glitch-top/records/{rid}.json", "record": f"sim/glitch-top/records/{rid}.md"})
    (HERE / "records" / f"{rid}.json").write_text(json.dumps(rec, indent=1, sort_keys=True, default=float) + "\n")
    (HERE / "records" / f"{rid}.md").write_text(render_md(rec))
    print(f"record {rid} supersedes {args.supersedes}")
    return 0


def render_md(rec: dict) -> str:
    v = rec["variant"]
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], rec["experiment"]["slug"], rec["experiment"]["title"])
    L += [f"- **Kind**: tightened-tolerance re-run of the unresolved points of `{rec['source_disposition']}` (issue #{rec['issue']}), class "
          f"`{rec['class']}`, one corner per fleet job. A companion of that record, not a replacement.",
          f"- **What varies**: the deck's `.options` line (`{v['archived_options_line']}` to `{v['options_line']}`), on the archived netlists of "
          f"`{rec['deck_record']}` (pre-#455 circuit). Each request is the archived one narrowed from 45 corners to one.",
          "- **Grading**: the unchanged `sim/glitch-top/glitch_checker.py`. No immunity claim is added."]
    if rec.get("carried_forward_from"):
        L.append(f"- **Carried forward**: the measurements, traces, artifact manifest and grading provenance are those of "
                 f"`{rec['carried_forward_from']}`, unchanged and not re-graded. Only the control job ids, the units' "
                 "earlier-attempt histories and the wording of the notes and table labels differ.")
    took = {u.get("job_id"): u.get("elapsed_seconds") for u in rec["units"] if u.get("job_id")}
    L.append("- **Timing**: `corner runtime s` is the corner's simulation time; `job elapsed s` is the whole fleet job, which the "
             f"{JOB_LIMIT_S} s job limit applies to.")
    L += ["", "## Result", "", "| status | points |", "|---|---:|"]
    L += [f"| {k} | {n} |" for k, n in rec["totals"].items()]
    L += ["", "## Pilot gate", "", "| group | pilot | outcome | rest of group eligible |", "|---|---|---|---|"]
    L += [f"| {g} | `{d['pilot']}` | {d['outcome']} | {'yes' if d['proceed'] else 'no'} |" for g, d in rec["gate"].items()]
    L += ["", "## Negative controls (physical under `klu` in the #698 record; both classes)", "",
          "| request | corner | `klu` verdict | this run | corner runtime s | differences beyond the agreement bands | reproduces |",
          "|---|---|---|---|---:|---|---|"]
    L += [f"| `{c['tag']}` | {c['id']} | {c['klu_verdict']} | {c['verdict']} | {c['runtime_s']} | {c['differences_from_klu_reading'] or 'none'} | "
          f"{'yes' if c['reproduces'] else 'NO'} |" for c in rec["controls"]]
    L += ["", "## Every point", "", "| request | corner | earlier disposition | this run | corner runtime s | job elapsed s | status |",
          "|---|---|---|---|---:|---:|---|"]
    for r in rec["comparison"]:
        q = r["runs"][v["name"]]
        L.append(f"| `{r['tag']}` | {r['id']} | {r['earlier_disposition']} | {q['verdict']}"
                 + (f" ({q['error_class']})" if q.get("error_class") else "") + f" | {q.get('runtime_s') or '-'} | {took.get(q.get('job_id')) or '-'} | **{r['status']}** |")
    L += ["", "## Reason per point", ""]
    for r in rec["comparison"]:
        extra = r["differences_from_klu_reading"]
        L.append(f"- `{r['tag']}` {r['id']}: **{r['status']}** -- {r['reason']}"
                 + ("" if extra is None else f" (against the `klu` reading: {extra or 'within bands'})"))
    L += ["", "## Deck check: submitted netlist against the archived one", "",
          "| request | corner | job id | lines differing | submitted sha256 = fleet-reported | other request differences |", "|---|---|---|---|---|---|"]
    for u in rec["units"]:
        lines = "; ".join(f"`{a}` to `{b}`" for a, b in u["netlist_lines_differing"]) or "none"
        keys = sorted(k for k in u["differences_from_the_45_corner_request"] if not k.startswith("corners."))
        same = u.get("netlist_sha256_reported")
        same = "no report" if same is None else "yes" if same == u.get("netlist_sha256_submitted") else "NO"
        L.append(f"| `{u['tag']}` | {u['dir'].split('/')[-1]} | {u.get('job_id')} | {lines} | {same} | {', '.join(keys) or 'none'} (plus `corners.*`) |")
    L += ["", "## Provenance", ""]
    L += sim_common.render_pdk_tools_repo_state(rec)
    L.append(f"- **Simulation source commit**: `{rec['run_source']['sha_full']}` (dirty at submit: {rec['run_source']['dirty']})")
    L.append(f"- **Fleet runner**: klt `{rec['tools']['fleet_runner_klt']}` / `{rec['tools']['fleet_ngspice']}`")
    L += [""]
    if rec["follow_on"]:
        L += ["## Notes", rec["follow_on"], ""]
    L += sim_common.record_footer_lines(rec, SCRIPT, links=[(k, x) for k, x in rec["links"].items()])
    return "\n".join(L)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    r = sub.add_parser("run")
    r.add_argument("--stage", choices=("pilot", "rest"), required=True)
    r.add_argument("--run-id")
    r.add_argument("--retry", action="append", default=[], metavar="UNIT")
    r.add_argument("--at-most", type=int, default=0, metavar="N",
                   help="submit at most N units this invocation, in the order given; submit the rest from a later call")
    sim_common.add_capacity_wait_arg(r)
    c = sub.add_parser("collect")
    c.add_argument("--run-id", required=True)
    c.add_argument("--jobs", type=int, default=2, help="concurrent attaches")
    x = sub.add_parser("record")
    x.add_argument("--run-id", required=True)
    x.add_argument("--notes-file")
    x.add_argument("--class", dest="cls", choices=list(rg.CLASSES), help="write one class's record only (required with --supersedes)")
    sim_common.add_record_args(x)
    y = sub.add_parser("restate")
    y.add_argument("--notes-file", required=True)
    sim_common.add_record_args(y)  # here --supersedes names the record being restated, and is required
    args = ap.parse_args(argv)
    return {"plan": cmd_plan, "run": cmd_run, "collect": cmd_collect, "record": cmd_record, "restate": cmd_restate}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
