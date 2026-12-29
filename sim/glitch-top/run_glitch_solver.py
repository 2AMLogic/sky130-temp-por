#!/usr/bin/env python3
"""Numerical-setting (solver) disposition of the glitch-top verdict moves (issue #698).

Between the October class records (open_pdks c6d73a35) and their like-for-like
successors (open_pdks f6eeac7, running the successors' own committed decks,
sha256-identical to the predecessors') 22 class-A and 9 class-B points moved
PASS -> NONPHYSICAL and the 45 points of ``vdd_slew_v1.2_h0.0002_s200000`` moved
ERROR -> NONPHYSICAL.  This driver asks of each of those 76 points whether the
non-physical landing is a solver artifact or the circuit: it re-submits the SAME
committed deck (the successor's archived netlist) under the default solver (the
control) and under numerical variants that differ from it ONLY in the deck's single
``.options`` line, grades every returned waveform with the unchanged
``glitch_checker.py``, and writes a point-level disposition from the outcomes and
the checker's own physicality evidence (settled supply-current sign, saved-node rail
checks).

Stimulus, circuit, corner matrix, tstop/tmax and grading are fixed within the sweep;
the only things that vary are the ``.options`` tokens each variant declares.  A fleet
request covers all 45 PVT corners of its request tag; the investigation points are
reported by exact (request tag, corner id) key and every other corner is graded and
counted but carries no disposition row.

Subcommands
  plan      the investigation set (derived from the two saved record pairs with
            compare_records.py) and the declared (request, variant) units.  No simulation.
  run       submit each unit to the Spot fleet (``klt sim --backend batch
            --submit-only``).  Refuses a dirty tree or an unpushed source SHA.
  collect   attach to every launched unit and write its report; nothing is launched.
  record    grade, compare and dispose; ONE record (md + json) PER CLASS under
            sim/glitch-top/records/, with netlist snapshots and the stored evidence.

Append-only: ``record`` refuses to overwrite any existing path.
"""

from __future__ import annotations

import argparse
import copy
import fcntl
import functools
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM_DIR = HERE.parent
REPO_ROOT = SIM_DIR.parent
sys.path.insert(0, str(SIM_DIR / "bin"))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SIM_DIR / "brownout-top"))

import compare_records as cmp  # noqa: E402
import evidence_store  # noqa: E402
import glitch_checker as gc  # noqa: E402
import run_glitch_campaign as rg  # noqa: E402
import sim_common  # noqa: E402

cr = sim_common.load_corner_run()
say = sim_common.say
fmt = sim_common.fmt

SLUG = "glitch-top"
SCRIPT = "sim/glitch-top/run_glitch_solver.py"
BUILD = REPO_ROOT / "sim" / "build" / "glitch-top-solver"
MANIFEST = rg.MANIFEST
CLASSES = rg.CLASSES
OUTCOMES = rg.OUTCOMES
RESOLVED = cmp.RESOLVED
GRADED = ("PASS", "FAIL", "NONPHYSICAL", "UNRESOLVED")
ISSUE = 698

# The two saved record pairs whose verdict moves are the investigation set (issue #698).  The
# successor's archived netlists are the pinned deck every unit of this sweep re-submits.
PAIRS = {
    gc.CLASS_A: {"predecessor": "20261012-113515-25e2978-por_raw_inject", "successor": "20261220-003725-7dd3d970-por_raw_inject"},
    gc.CLASS_B: {"predecessor": "20261012-113515-25e2978-vdd_level", "successor": "20261220-010140-be5276e9-vdd_level"},
}
MOVES = (("PASS", "NONPHYSICAL"), ("ERROR", "NONPHYSICAL"))

# The deck's single declared options line, and the numerical variants: each names the COMPLETE
# options line its deck carries instead, so the difference from the archived deck is exactly that
# line.  Declared here before any submission; the dict order is the submission order.
ARCHIVED_OPTIONS = ".options method=gear trtol=50"
VARIANTS = {
    "default": (ARCHIVED_OPTIONS, "the archived deck unchanged: the control"),
    "klu": (".options method=gear trtol=50 klu",
            "linear solver only: KLU in place of the fleet's default (SPARSE); method, reltol and trtol unchanged"),
    "trap": (".options method=trap trtol=50",
             "integration method only: trapezoidal in place of gear; solver, reltol and trtol unchanged"),
    "reltol2e-4-klu": (".options method=gear trtol=50 reltol=2e-4 klu",
                       "relative tolerance 1e-3 -> 2e-4 plus KLU (the sim/brownout-top issue-#153 companion variant)"),
}

# A local single-corner probe (this host's ngspice, tt / 27 C / 3.3 V, request vdd_cube_v2_h2em05_s50000,
# options.save_mode netlist) of the two settings that are NOT submitted; stated in every record.
LOCAL_PROBE = {
    "request": "vdd_cube_v2_h2em05_s50000", "corner": "tt_27c_3.30v",
    "default": {"points": 9975, "runtime_s": 8.6}, "trtol7": {"points": 9975, "runtime_s": 8.6},
    "reltol2e-4": {"points": 173263, "runtime_s": 417.6},
}

# Every unit of the sweep exports the deck's own 21-vector `.save` set (exactly what the checker reads)
# instead of klt's `save all` widening: a transport setting that reaches no numerics, applied identically
# to the control and every variant.
SAVE_MODE = "netlist"
#: Request keys a unit may differ in from the archived request: they guard the transport or the export.
TRANSPORT_KEYS = ("batch.capacity_wait_s", "options.timeout_s", "options.save_mode")

#: Agreement bands for two readings of one point to count as the same physical reading (label -> relative,
#: absolute floor in the printed unit): a reading agrees when |new - old| <= max(relative x |old|, absolute).
AGREE_BANDS = {
    "POR_RAW dwell < V_MID": (0.01, 0.0),
    "VDD dwell < V_MUST": (0.01, 0.0),
    "POR_RAW min": (0.01, 1e-3),
    "peak injected current": (0.01, 0.0),
    "VDD min after t0": (0.0, 1e-3),
    "baseline delivered bias": (0.01, 1e-5),
    "release before t0": (0.01, 0.0),
    "release after t0": (0.01, 1e-3),
    "recovery delay": (0.01, 1e-3),
}

#: The observation at the slew point that is compared with the two saved values; the cube point's is the saved FAIL itself.
RELEASE_OBSERVATION = "the release after t0"
# The two class-B points the issue names for a reproduction check: (request tag, corner id, the saved observation).
NAMED_POINTS = (
    ("vdd_cube_v2_h2em05_s50000", "sf_-40c_3.30v", "a FAIL with reassert_after_recovery"),
    ("vdd_slew_v1.2_h0.0002_s20000", "ss_-40c_2.97v", RELEASE_OBSERVATION),
)
#: A release after t0 within this relative band of a saved value reproduces that value.
NAMED_RELEASE_BAND = 0.005
#: The record's link bullets in a fixed order (the committed `.json` twin is written key-sorted; a render must not depend on it).
#: The `named_*` links (one per `--named-record`) follow `successor_record`, in label order.
LINK_ORDER = ("testbench", "manifest", "driver", "checker", "comparer", "predecessor_record", "successor_record",
              "netlist_snapshots", "artifact_manifest", "artifact_summary", "json", "record")


# --------------------------------------------------------------------------
# the investigation set and the declared units
# --------------------------------------------------------------------------


def committed_record(record_id: str, head: str) -> dict:
    """A committed class record's `.json` twin, read from `head` (never the index or the working copy)."""
    rel = f"{HERE.relative_to(REPO_ROOT).as_posix()}/records/{record_id}.json"
    blob = cr.committed_blob(rel, head)
    if blob is None:
        raise SystemExit(f"record {record_id} is not committed at {head[:12]} ({rel}); only committed evidence can be a baseline")
    return json.loads(blob)


def moved_points(old: dict, new: dict) -> tuple[dict, dict]:
    """`({tag: {move: [corner ids]}}, verdict matrix)` for every point whose verdict moved from `old` to `new` along one of MOVES."""
    c = cmp.compare(old, new)
    out: dict = {}
    for p in c["points"]:
        if (p["old_outcome"], p["new_outcome"]) in MOVES:
            out.setdefault(p["tag"], {}).setdefault(f"{p['old_outcome']}->{p['new_outcome']}", []).append(p["id"])
    return {t: {k: sorted(v) for k, v in sorted(d.items())} for t, d in sorted(out.items())}, c["verdict_matrix"]


def count_moved(moved: dict) -> dict:
    tot: dict = {}
    for moves in moved.values():
        for k, ids in moves.items():
            tot[k] = tot.get(k, 0) + len(ids)
    return tot


def plan_units(args, head: str | None = None) -> dict:
    """The investigation set and the (request tag, variant) units to submit, per class."""
    head = head or cr.git("rev-parse", "--verify", "HEAD^{commit}")
    if not head:
        raise SystemExit("cannot resolve HEAD to pin the baseline records")
    variants = list(dict.fromkeys(args.variant or list(VARIANTS)))
    unknown = [v for v in variants if v not in VARIANTS]
    if unknown:
        raise SystemExit(f"undeclared numerical variant(s) {unknown}; declared: {list(VARIANTS)}")
    man = sim_common.load_manifest(MANIFEST)
    plan: dict = {"head": head, "variants": variants, "classes": {}}
    seen: set = set()
    for cls in ([args.only_class] if args.only_class else CLASSES):
        old = committed_record(PAIRS[cls]["predecessor"], head)
        new = committed_record(PAIRS[cls]["successor"], head)
        if old.get("class") != cls or new.get("class") != cls:
            raise SystemExit(f"the saved pair of class {cls} is not two {cls} records")
        moved, matrix = moved_points(old, new)
        tags = [t for t in moved if not args.only or t in args.only]
        if args.only and not tags:
            continue  # nothing of this class selected; the selection is validated across the classes below
        units = [{"name": f"{t}__{v}", "dir": f"{t}/{v}", "tag": t, "variant": v, "class": cls} for v in variants for t in tags]
        plan["classes"][cls] = {"predecessor": PAIRS[cls]["predecessor"], "successor": PAIRS[cls]["successor"],
                                "moved": {t: moved[t] for t in tags}, "moved_counts": count_moved({t: moved[t] for t in tags}),
                                "verdict_matrix": matrix, "n_points": len(new.get("points", [])),
                                "points_per_tag": len(rg.corners_of(man)), "units": units}
        seen.update(moved)
    if args.only and (miss := sorted(set(args.only) - seen)):
        raise SystemExit(f"--only names request(s) that hold no moved point of the selected class(es): {miss}")
    return plan


def cmd_plan(args) -> int:
    plan = plan_units(args)
    for cls, pc in plan["classes"].items():
        print(f"class {cls}: moved points {pc['moved_counts']} over {len(pc['moved'])} request tag(s); "
              f"{len(pc['units'])} unit(s) x {pc['points_per_tag']} PVT corners")
        for tag, moves in pc["moved"].items():
            print(f"  {tag:<40} " + ", ".join(f"{k}: {len(v)}" for k, v in moves.items()))
        for u in pc["units"]:
            print(f"    {u['name']:<56} {VARIANTS[u['variant']][0]}")
    return 0


# --------------------------------------------------------------------------
# decks and requests
# --------------------------------------------------------------------------


def variant_deck(archived: str, variant: str) -> str:
    """The archived deck with its single declared `.options` line replaced by the variant's; nothing else changes.

    `default` returns the archived text itself, so the control deck is byte-identical to the archived one."""
    line = VARIANTS[variant][0]
    if line == ARCHIVED_OPTIONS:
        return archived
    lines = archived.split("\n")
    hits = [i for i, ln in enumerate(lines) if ln.strip() == ARCHIVED_OPTIONS]
    if len(hits) != 1:
        raise SystemExit(f"the archived deck carries {len(hits)} lines equal to `{ARCHIVED_OPTIONS}` (need exactly 1) for variant {variant}")
    lines[hits[0]] = line
    return "\n".join(lines)


def variant_request(archived: dict, capacity_wait_s: float, timeout_s: int | None) -> dict:
    """The archived request with the capacity wait, the per-unit timeout and the export's saved set; nothing else changes."""
    r = copy.deepcopy(archived)
    r.setdefault("batch", {})
    if capacity_wait_s:
        r["batch"]["capacity_wait_s"] = capacity_wait_s
    else:
        r["batch"].pop("capacity_wait_s", None)
    if timeout_s is not None:
        r["options"]["timeout_s"] = timeout_s
    r["options"]["save_mode"] = SAVE_MODE
    return r


def request_differences(submitted: dict | None, archived: dict) -> dict:
    """`{declared: {key: [archived, submitted]}, undeclared: [key]}`: how a submitted request differs from the archived one.

    Read off the campaign's one comparison of an archived request; this driver's allowlist (``TRANSPORT_KEYS``) declares
    what it lets through.  A missing request document reads as no key at all: every archived key then differs, and lands
    on whichever side of the allowlist names it."""
    changed = rg.changed_keys(submitted or {}, archived)
    return {"declared": {k: v for k, v in changed.items() if k in TRANSPORT_KEYS},
            "undeclared": [k for k in changed if k not in TRANSPORT_KEYS]}


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def class_archives(plan: dict) -> dict:
    """`{class: archive}`: each selected class's archived decks and requests, resolved and validated ONCE per invocation.

    The campaign's loader reads the committed record and every declared deck and request of the class from one commit, compares the
    working copy with it and checks the predecessor's fleet hashes.  One call per class, made before any launch, keeps that whole
    validation ahead of the first submit and leaves one snapshot for the unit metadata and for every payload a worker submits; a
    retry calls it afresh."""
    return {cls: rg.archived_netlists(pc["successor"], cls) for cls, pc in plan["classes"].items()}


def prepared_units(plan: dict, archives: dict, capacity_wait_s: float, timeout_s: int | None) -> list[dict]:
    """One entry per planned unit: ``record``, the metadata ``run.json`` carries for it, beside ``deck`` and ``request``, what its
    worker submits.

    All three derive from the class's resolved archive in one pass: ``deck_sha256`` is the digest of the very bytes submitted, and
    nothing re-reads the repository between the hash and the submit.  The deck and the request stay in memory -- only the records
    are written to ``run.json``."""
    out = []
    for cls, pc in plan["classes"].items():
        archived = archives[cls]
        for u in pc["units"]:
            deck = variant_deck(archived["netlists"][u["tag"]], u["variant"])
            out.append({"record": {**u, "archived_record": archived["record"], "archived_commit": archived["commit"],
                                   "archived_sha256": archived["sha256"][u["tag"]], "deck_sha256": sha256(deck),
                                   "options_line": VARIANTS[u["variant"]][0]},
                        "deck": deck, "request": variant_request(archived["requests"][u["tag"]], capacity_wait_s, timeout_s)})
    return out


# --------------------------------------------------------------------------
# run / collect
# --------------------------------------------------------------------------


def pending(run_dir: Path, u: dict) -> bool:
    """A unit launched with `--submit-only` whose receipt names a job and that holds no usable report yet."""
    d = run_dir / u["dir"]
    if (sim_common.report_usable(d / "report.json") and not sim_common.report_poll_timeout(d / "report.json")) or not (d / "job.json").is_file():
        return False
    rc = sim_common.launch_receipt(d)
    return bool(rc and rc["job_id"])


def cmd_run(args) -> int:
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    cr.resolve_pdk(cr.load_pin())  # the pin is enforced before any deck is read
    gi = rg.source_state()
    sim_common.refuse_unsubmittable(gi, args.allow_dirty, require_pushed=True)
    run_id, run_dir, now = sim_common.open_run(
        BUILD, args.run_id, gi["sha"], reuse="require" if args.retry_failed else None)
    with open(run_dir / ".submit.lock", "w") as submit_lock:
        try:
            fcntl.flock(submit_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"run {run_id}: another submit or retry of this run is in progress") from None
        return _launch_locked(args, run_id, run_dir, now, gi)


def _launch_locked(args, run_id: str, run_dir: Path, now: datetime, gi: dict) -> int:
    earlier = json.loads((run_dir / "run.json").read_text()) if args.retry_failed else {}
    if args.retry_failed:
        # a retry keeps the run's own unit list: every deck is re-derived from HEAD and must hash to what was launched
        plan = {"head": earlier["head"], "variants": earlier["variants_run"], "classes": {
            cls: {**pc, "units": [u for u in earlier["units"] if u["class"] == cls]} for cls, pc in earlier["plan"]["classes"].items()}}
        timeout_s = earlier["request_timeout_s"]
    else:
        plan, timeout_s = plan_units(args, gi.get("sha_full")), args.timeout_s
    archives = class_archives(plan)
    prepared = prepared_units(plan, archives, args.wait_for_capacity, timeout_s)
    units = [p["record"] for p in prepared]
    if args.retry_failed and [u["deck_sha256"] for u in units] != [u["deck_sha256"] for u in earlier["units"]]:
        raise SystemExit(f"run {run_id}: a unit no longer hashes to the deck it was launched with")
    n_points = len(rg.corners_of(sim_common.load_manifest(MANIFEST)))
    if not args.retry_failed:
        meta = {"run_id": run_id, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": gi,
                "klt_client": sim_common.klt_version(), "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"),
                "submit_mode": "submit-only", "script": SCRIPT, "issue": ISSUE, "head": plan["head"],
                "request_timeout_s": timeout_s, "capacity_wait_s": args.wait_for_capacity, "save_mode": SAVE_MODE,
                "pairs": {cls: dict(PAIRS[cls]) for cls in plan["classes"]},
                "plan": {"variants": plan["variants"], "classes": {cls: {k: v for k, v in pc.items() if k != "units"} for cls, pc in plan["classes"].items()}},
                "variants_declared": {k: {"options_line": v[0], "changes": v[1]} for k, v in VARIANTS.items()},
                "variants_run": plan["variants"], "units": units}
        (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    say(f"run id {run_id}: {len(units)} unit(s); variants {', '.join(plan['variants'])}")
    say("deck: the archived netlists of " + ", ".join(pc["successor"] for pc in plan["classes"].values())
        + "; each unit differs from its archived deck in its .options line only")

    attempt = None
    if args.retry_failed:
        # the retry's source commits are persisted before any worker submits, so an interrupted retry still names them
        entry = {"at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "capacity_wait_s": args.wait_for_capacity,
                 "archived_commits": {cls: a["commit"] for cls, a in archives.items()}, "results": None}
        def begin(data):
            nonlocal attempt
            data.setdefault("retries", []).append(entry)
            attempt = len(data["retries"]) - 1
        rg.update_run_json(run_dir / "run.json", begin)  # the submit lock keeps the index stable

    def launch(p: dict) -> dict:
        u = p["record"]
        with rg.request_lock(run_dir, u["name"]) as held:
            if not held:
                return {"unit": u["name"], "skipped": "a collect or another launch holds this unit"}
            d = run_dir / u["dir"]
            if args.retry_failed and (pending(run_dir, u) or (
                    sim_common.report_usable(d / "report.json") and not sim_common.report_interrupted(d / "report.json"))):
                return {"unit": u["name"], "skipped": "collected or launched since the retry was selected"}
            res = sim_common.submit_prepared(
                d, p["deck"], p["request"],
                f"{u['name']}: {n_points} points -> batch fleet (launch only)", u["name"], submit_only=True)
            return {"unit": u["name"], **res}

    results = sim_common.fan_out(launch, prepared, args.jobs)
    if args.retry_failed:
        rg.update_run_json(run_dir / "run.json", lambda data: data["retries"][attempt].update({"results": results}))
    else:
        rg.update_run_json(run_dir / "run.json", lambda data: data.update({"submit_results": results}))
    print(f"raw outputs: {run_dir}")
    return 0


def cmd_collect(args) -> int:
    """Attach to every launched unit of a `--submit-only` run that holds no usable report; nothing is launched."""
    run_dir = BUILD / args.run_id
    rp = run_dir / "run.json"
    if not rp.is_file():
        raise SystemExit(f"{rp} does not exist")
    meta = json.loads(rp.read_text())
    if meta.get("submit_mode") != "submit-only":
        raise SystemExit(f"run {args.run_id} was not launched with --submit-only; there is nothing to attach to")

    def collect_one(u: dict) -> dict:
        return {"unit": u["name"], **rg.collect_locked(run_dir, run_dir / u["dir"], u["name"], args.reattach, noun="unit", reclaimed_note="", no_receipt="no launch receipt (not launched)")}

    say(f"collecting {len(meta['units'])} unit(s) of run {args.run_id}; klt waits for each, nothing is launched")
    results = [r for r in sim_common.fan_out(collect_one, meta["units"], args.jobs) if "skipped" not in r]
    if not results:
        print(f"nothing to collect for run {args.run_id}")
        return 0
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rg.update_run_json(rp, lambda data: data.setdefault("collects", []).append({"at_utc": stamp, "results": results}))
    print(f"raw outputs: {run_dir}")
    return 0


# --------------------------------------------------------------------------
# record: grading
# --------------------------------------------------------------------------


def supply_problem(corner_deck: str, vset: float) -> str | None:
    """Why the retrieved corner deck did not run at `vset`, or None.  The netlist declares its own `vset`, so the deck's one
    `alter` is what the engine ran; the report's corner is only what was asked for."""
    alters = re.findall(r"^[ \t]*alter\w*\b.*$", corner_deck, re.M | re.I)
    m = re.fullmatch(r"\s*alter\s+vset\s*=\s*(\S+)\s*", alters[0], re.I) if len(alters) == 1 else None
    try:
        if m and float(m.group(1)) == float(vset):
            return None
    except ValueError:
        pass
    return f"corner deck does not set vset={vset:g} (its alter lines: {', '.join(a.strip() for a in alters) or 'none'})"


def analyze_unit(u: dict, req: dict, man: dict, run_dir: Path, corners_dir: Path | None, archived: dict, write: bool,
                 *, declared: list | None = None, subdir: str | None = None, solver: str | None = None,
                 supply: bool = False) -> dict:
    """The declared corners (default: all 45) of one (request tag, variant) unit, graded with the unchanged checker.

    `subdir` names the unit's directory under its tag when that is not the variant (a single-corner unit, issue #811).

    A corner is attributable only when the deck on disk is the archived deck with this variant's options line, the
    request differs from the archived one in the declared transport/export keys only, and the fleet reported that
    deck's sha256 back; otherwise the unit's corners are ERROR (deck_attribution).  With `supply`, the retrieved corner
    deck must also set the corner's `vset`; with `solver`, the engine log of a corner with a waveform must announce it
    (ERROR solver_attribution).  Both refusals precede the trace and the log header, so no evidence carries another verdict."""
    cls, tag, key = u["class"], u["tag"], u["variant"]
    st, t_obs = rg.stim_of(req), man["stimulus"]["observation_after_recovery_s"]
    with_inj = cls == gc.CLASS_A and bool(st["gen"])
    expected = variant_deck(archived["netlists"][tag], key)
    d = run_dir / u["dir"]
    deck = (d / "netlist.spice").read_text() if (d / "netlist.spice").is_file() else ""
    try:
        submitted = json.loads((d / "request.json").read_text()) if (d / "request.json").is_file() else None
    except json.JSONDecodeError:
        submitted = None
    diffs = request_differences(submitted, archived["requests"][tag])
    info = {"tag": tag, "variant": key, "name": u["name"], "class": cls, "kind": req["kind"], "options_line": VARIANTS[key][0],
            "stimulus": st, "tstop_s": rg.tstop_of(req, man), "tmax_s": rg.tmax_of(req, man), "dir": u["dir"],
            "archived_record": archived["record"], "archived_netlist_sha256": archived["sha256"][tag],
            "deck_is_archived_with_this_options_line": bool(deck) and deck == expected,
            "deck_byte_identical_to_archived": bool(deck) and deck == archived["netlists"][tag],
            "request_differences": diffs, "request_sha256": sim_common.file_sha256(d / "request.json")}

    def refuse(c, corner_deck, proc, temp, matches_report):
        bad = rg.attribute_point(deck, matches_report, corner_deck, req, proc, temp)
        if deck and deck != expected:
            bad.append("submitted deck is not the archived deck with this variant's .options line")
        if diffs["undeclared"]:
            bad.append("submitted request differs from the archived one outside the declared transport/export keys: "
                       + ", ".join(diffs["undeclared"]))
        if supply and corner_deck and (why := supply_problem(corner_deck, c["supply_v"]["vset"])):
            bad.append(why)
        if bad:
            return error("deck_attribution", "; ".join(bad))
        art = c.get("artifacts") or {}
        if solver is None or not (art.get("waveform") and Path(art["waveform"]).is_file()):
            return None  # nothing was measured: the corner keeps its own classification
        log = Path(art["log"]) if art.get("log") else None
        said = sim_common.log_solver(log.read_text()) if log and log.is_file() else None
        if said == solver:
            return None
        return error("solver_attribution", f"`{key}` needs {solver}, the engine log announces {said or 'no solver'}")

    def error(error_class: str, detail: str) -> dict:
        return {"verdict": "ERROR", "fail_codes": [], "unresolved_reasons": [], "class": cls,
                "detail": f"{error_class}: {detail}", "error_class": error_class}

    def log_header(c, pt, proc, temp, vf):
        return [f"# point: {SLUG} solver disposition {cls} {tag} variant {key} {pt['id']}",
                f"# process={proc} temp={cr.fmt_temp(temp)}C start_supply={vf:.2f}V tstop={info['tstop_s']:.6g}s",
                f"# options line: {VARIANTS[key][0]}   (archived deck: {ARCHIVED_OPTIONS})",
                f"# klt status: {c.get('status')}   runtime on runner: {c.get('runtime_s')} s   outcome: {pt['outcome']}"]

    res = sim_common.walk_request(
        req, run_dir, REPO_ROOT, declared or rg.corners_of(man), info, st["t0"],
        grade=lambda wave, vf: gc.analyze(cls, wave, vf, st, t_obs), refuse=refuse,
        compress=functools.partial(gc.compress, with_inj=with_inj), transitions=gc.bc.transitions_from_stored,
        write_trace=functools.partial(gc.write_trace, with_inj=with_inj), log_header=log_header,
        row_keys={"class": cls, "variant": key},
        point_fields=lambda c, log_text: {"raw_bytes": (c.get("artifacts") or {}).get("raw_bytes"),
                                          "solver_announced": sim_common.log_solver(log_text)},
        report_fields=lambda rep: {"request_id": (rep.get("environment") or {}).get("request_id") or rep.get("request_id")},
        corners_dir=corners_dir, write=write, subdir=subdir or key, out_name=u["name"])
    return rg.apply_launch_receipt(res, d)


# --------------------------------------------------------------------------
# record: comparison and disposition (pure functions)
# --------------------------------------------------------------------------


def physical_summary(check: dict | None) -> dict | None:
    """The checker's physicality evidence of one graded point: the supply-current signs and the saved-node rail checks."""
    ph = (check or {}).get("physical")
    if not isinstance(ph, dict):
        return None
    return {"ok": ph.get("ok"), "isup_end_a": ph.get("isup_end_a"), "isup_baseline_a": ph.get("isup_baseline_a"),
            "supply_current_reversed_at_end": ph.get("supply_current_reversed_at_end"),
            "supply_current_reversed_at_baseline": ph.get("supply_current_reversed_at_baseline"),
            "delivered_bias_sign_ok": ph.get("delivered_bias_sign_ok"),
            "node_violation_phase": ph.get("node_violation_phase"), "node_violation_onset_s": ph.get("node_violation_onset_s"),
            "node_violations": {n: dict(v) for n, v in (ph.get("violations_after_t0") or {}).items()}}


def physical_text(ph: dict | None) -> str:
    """One cell of physicality evidence for the record tables."""
    if ph is None:
        return "-"
    if ph.get("ok"):
        return f"physical; settled supply current {fmt(ph.get('isup_end_a'), '.3g')} A"
    parts = []
    if ph.get("node_violations"):
        parts.append(f"{ph.get('node_violation_phase') or 'no phase'}: " + ", ".join(
            f"{n} [{fmt(v['min'], '.3g')}, {fmt(v['max'], '.3g')}] V" for n, v in ph["node_violations"].items()))
    if ph.get("supply_current_reversed_at_end"):
        parts.append(f"supply current reversed at end ({fmt(ph.get('isup_end_a'), '.3g')} A)")
    if ph.get("supply_current_reversed_at_baseline"):
        parts.append(f"reversed at baseline ({fmt(ph.get('isup_baseline_a'), '.3g')} A)")
    if ph.get("delivered_bias_sign_ok") is False:
        parts.append("delivered bias not positive at baseline")
    return "non-physical; " + ("; ".join(parts) or "no detail in the check")


def values_of(check: dict | None) -> dict:
    """The measurements the grading reads (compare_records.FIELDS, printed units) of one graded point."""
    out = {}
    for label, path, _, scale in cmp.FIELDS:
        v = cmp.dig(check or {}, path)
        if v is not None:
            out[label] = v * scale
    return out


def run_entry(p: dict | None, job_id: str | None = None) -> dict:
    """One point of one unit as the comparison carries it (a point the unit did not return is NOT_RUN)."""
    if p is None:
        return {"verdict": "NOT_RUN", "fail_codes": [], "unresolved_reasons": [], "job_id": job_id, "physical": None, "values": {}}
    c = p.get("check") or {}
    return {"verdict": p["outcome"], "fail_codes": c.get("fail_codes") or [], "unresolved_reasons": c.get("unresolved_reasons") or [],
            "error_class": c.get("error_class"), "detail": (c.get("detail") or p.get("reason") or "")[:200],
            "job_id": job_id, "klt_status": p.get("klt_status"), "runtime_s": p.get("runtime_s"), "raw_bytes": p.get("raw_bytes"),
            "solver_announced": p.get("solver_announced"), "physical": physical_summary(c), "values": values_of(c)}


def disagreements(ref: dict, got: dict) -> str:
    """The measured values on which two readings of one point differ beyond the agreement bands (empty = the same reading).

    Symmetric in presence: a measurement either side carries is compared, so a value that appears on one side only (an
    assertion pattern that changed, in either direction) is a disagreement and the result does not depend on argument order."""
    out = []
    for label, (rel, ab) in AGREE_BANDS.items():
        if label not in ref and label not in got:
            continue
        a, b = ref.get(label), got.get(label)
        if a is None and b is None:
            continue
        if a is None or b is None or abs(b - a) > max(rel * abs(a), ab):
            out.append(f"{label} {fmt(a)} -> {fmt(b)}")
    return "; ".join(out)


def disposition(pred: dict, succ: dict, runs: dict) -> tuple[str, str]:
    """`(disposition, basis)` of one investigation point from today's outcome under each numerical setting.

    SOLVER-ARTIFACT              a physical, PASSing landing exists today that reads the same as the predecessor's
                                 PASS reading (and as every other physical landing).
    PHYSICAL-LANDING-DISAGREES   a landing is physical but FAILs, or reads differently than the saved PASS reading
                                 or than another physical landing.  Unresolved; the basis names what disagrees.
    NONPHYSICAL-IN-EVERY-RUN     no setting that produced a result landed a physical point.  Unresolved.
    UNRESOLVED                   no graded physical landing, and a physical waveform lacks a grade (the checker's
                                 unresolved reasons are kept in the basis).  Unresolved.
    UNGRADED                     no setting produced a gradeable result.  Unresolved."""
    graded = {v: r for v, r in runs.items() if r.get("verdict") in GRADED}
    if not graded:
        return "UNGRADED", "no numerical setting produced a gradeable result at this point today (" + ", ".join(
            f"{v}: {r.get('verdict')}" + (f" ({r.get('error_class')})" if r.get("error_class") else "") + (f": {r['detail']}" if r.get("detail") and r.get("verdict") == "ERROR" else "")
            for v, r in runs.items()) + ")"
    nonphys = {v: r for v, r in graded.items() if r["verdict"] == "NONPHYSICAL"}
    unres = {v: r for v, r in graded.items() if r["verdict"] == "UNRESOLVED"}
    physical = {v: r for v, r in graded.items() if r["verdict"] in RESOLVED}
    tail = []
    if nonphys:
        tail.append("non-physical in " + ", ".join(nonphys) + ": "
                    + "; ".join(f"{v} [{physical_text(r['physical'])}]" for v, r in nonphys.items()))
    if unres:
        tail.append("also UNRESOLVED: " + "; ".join(f"{v} ({' / '.join(r['unresolved_reasons'])[:120]})" for v, r in unres.items()))
    ungraded_physical = {v: r for v, r in unres.items() if (r.get("physical") or {}).get("ok")}
    if not physical and ungraded_physical:
        return "UNRESOLVED", ("no setting produced a graded physical landing, and a physical waveform lacks a grade (" + "; ".join(
            f"{v}: {' / '.join(r['unresolved_reasons'])[:160] or 'no reason recorded'}" for v, r in ungraded_physical.items()) + ")"
            + "".join("; " + t for t in tail) + "; neither the solver-artifact nor the non-physical reading is established at this point")
    if not physical:
        return "NONPHYSICAL-IN-EVERY-RUN", ("no setting that produced a result landed this point physical (" + ", ".join(graded) + ")"
                                            + "".join("; " + t for t in tail) + "; the solver-artifact reading is NOT established at this point")
    problems = []
    if pred["verdict"] in RESOLVED and pred["values"]:
        for v, r in physical.items():
            if d := disagreements(pred["values"], r["values"]):
                problems.append(f"{v} reads differently from the predecessor's {pred['verdict']} reading: {d}")
    names = list(physical)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if d := disagreements(physical[a]["values"], physical[b]["values"]):
                problems.append(f"{a} and {b} read differently: {d}")
    for v, r in physical.items():
        if r["verdict"] == "FAIL":
            problems.append(f"{v} lands physical but FAILs ({', '.join(r['fail_codes'])})")
    where = "physical in " + ", ".join(physical)
    if problems:
        return "PHYSICAL-LANDING-DISAGREES", "; ".join(problems) + "".join("; " + t for t in tail)
    agree = ("within the agreement bands of the predecessor's PASS reading" if pred["verdict"] == "PASS" and pred["values"]
             else "with no predecessor reading to compare (the predecessor carries no graded result at this point)")
    return "SOLVER-ARTIFACT", f"{where}, PASSing and {agree}" + "".join("; " + t for t in tail)


def index_points(points: list[dict] | None) -> dict:
    return {(p["tag"], p["id"]): p for p in points or []}


def build_comparison(moved: dict, old: dict, new: dict, results: dict) -> list[dict]:
    """One row per investigation point: both saved verdicts, today's outcome and physicality under each setting, the disposition.

    `results` maps a variant to the union of its units' points, each point carrying its unit's fleet job id."""
    oi, ni = cmp.index(old), cmp.index(new)
    ri = {v: index_points(pts) for v, pts in results.items()}
    rows = []
    for tag, moves in moved.items():
        for move, ids in moves.items():
            for cid in ids:
                op, np_ = oi.get((tag, cid)), ni.get((tag, cid))
                runs = {}
                for v, idx in ri.items():
                    pt = idx.get((tag, cid))
                    runs[v] = run_entry(pt, pt.get("job_id") if pt else None)
                row = {"tag": tag, "id": cid, "move": move,
                       "predecessor": {"verdict": op["outcome"] if op else "ABSENT",
                                       "fail_codes": ((op or {}).get("check") or {}).get("fail_codes") or [],
                                       "values": values_of(op.get("check")) if op and op["outcome"] in RESOLVED else {}},
                       "successor": {"verdict": np_["outcome"] if np_ else "ABSENT",
                                     "fail_codes": ((np_ or {}).get("check") or {}).get("fail_codes") or [],
                                     "physical": physical_summary((np_ or {}).get("check"))},
                       "runs": runs}
                row["disposition"], row["basis"] = disposition(row["predecessor"], row["successor"], runs)
                rows.append(row)
    return rows


def context_matrix(new: dict, points: list[dict]) -> dict:
    """`compare_records` verdict matrix of the saved successor against one of today's variant results, over the requests both carry."""
    tags = {p["tag"] for p in points}
    return cmp.compare({**new, "points": [p for p in new.get("points", []) if p["tag"] in tags]},
                       {"record_id": "today", "class": new.get("class"), "points": points})["verdict_matrix"]


def disposition_totals(rows: list[dict]) -> dict:
    """`{disposition: {move: n}}` over the investigation points."""
    tot: dict = {}
    for r in rows:
        moves = tot.setdefault(r["disposition"], {})
        moves[r["move"]] = moves.get(r["move"], 0) + 1
    return tot


# --------------------------------------------------------------------------
# record: the two named class-B points
# --------------------------------------------------------------------------


def _ms(x):
    return None if x is None else x * 1e3


def named_row(source: str, deck_condition: str, p: dict | None, *, record_id: str | None = None, job_id: str | None = None,
              deck_sha256: str | None = None) -> dict:
    """What the issue names for one run of a named class-B point: verdict, RESETn timing against the VDD recovery, the release."""
    c = (p or {}).get("check") or {}
    rs, vd = c.get("resetn") or {}, c.get("vdd") or {}
    t_a, t_r, t_rec = rs.get("t_assert_s"), rs.get("t_release_s"), vd.get("t_recovered_s")
    job_id = job_id if job_id is not None else (p or {}).get("job_id")
    return {"source": source, "deck_condition": deck_condition, "record_id": record_id, "job_id": job_id, "deck_sha256": deck_sha256,
            "verdict": p["outcome"] if p else "ABSENT", "fail_codes": c.get("fail_codes") or [],
            "n_assert": rs.get("n_assert"), "t_assert_ms": _ms(t_a), "vdd_recovered_ms": _ms(t_rec),
            "assert_minus_recovery_us": (t_a - t_rec) * 1e6 if (t_a is not None and t_rec is not None) else None,
            "vdd_at_assert_v": rs.get("vdd_at_assert_v"), "release_after_t0_ms": _ms(t_r)}


def deck_condition_of(rec: dict) -> str:
    """How a campaign-driver class record names the deck it ran."""
    ns = rec.get("netlist_source")
    if ns:
        return f"archived decks of record {ns['record']} (byte-identical repeat; {ns.get('n_netlist_identical')} of {ns.get('n_requests')} decks identical)"
    return f"live testbench + design/netlist at {_short((rec.get('run_source') or {}).get('sha_full'))}"


def request_of(rec: dict, tag: str) -> dict:
    """The request entry of a class record for one request tag (empty when the record carries none)."""
    return next((q for q in rec.get("requests") or [] if q.get("tag") == tag), {})


def named_points(old: dict, new: dict, results: dict, extras: list[dict], units: list[dict] | None = None) -> list[dict]:
    """For each named class-B point: the saved readings, every extra record's reading and today's under each setting,
    with the reproduction calls against the saved predecessor and successor values.

    `extras` are `{label, record_id, deck_condition, record}` entries for class-B records the campaign driver wrote
    (the like-for-like repeat and the current-design run); `results` maps a variant to the union of its units' points.
    Every row carries the fleet job and the submitted deck hash of the request it came from: a campaign row joins its record's
    request by tag, a sweep row joins its unit (`units`, as the record carries them) by tag and variant."""
    oi, ni = cmp.index(old), cmp.index(new)
    out = []
    for tag, cid, what in NAMED_POINTS:
        saved = {"predecessor": oi.get((tag, cid)), "successor": ni.get((tag, cid))}
        saved_ms = {k: _ms(cmp.dig(p.get("check"), ("resetn", "t_release_s"))) for k, p in saved.items() if p}
        rows = [named_row("saved predecessor", deck_condition_of(old), saved["predecessor"], record_id=old["record_id"],
                          job_id=request_of(old, tag).get("job_id"), deck_sha256=request_of(old, tag).get("netlist_sha256_submitted")),
                named_row("saved successor", deck_condition_of(new), saved["successor"], record_id=new["record_id"],
                          job_id=request_of(new, tag).get("job_id"), deck_sha256=request_of(new, tag).get("netlist_sha256_submitted"))]
        for x in extras:
            rq = request_of(x["record"], tag)
            rows.append(named_row(x["label"], x["deck_condition"], index_points(x["record"].get("points")).get((tag, cid)),
                                  record_id=x["record_id"], job_id=rq.get("job_id"), deck_sha256=rq.get("netlist_sha256_submitted")))
        for v, pts in results.items():
            unit = next((u for u in units or [] if u.get("tag") == tag and u.get("variant") == v), {})
            rows.append(named_row(f"sweep: {v}", f"archived decks of record {new['record_id']} with {VARIANTS[v][0]}", index_points(pts).get((tag, cid)),
                                  job_id=unit.get("job_id"), deck_sha256=unit.get("netlist_sha256_submitted")))
        for r in rows:
            rel = r["release_after_t0_ms"]
            r["tag"], r["id"] = tag, cid
            r["release_delta_from_saved_ms"] = {k: (None if rel is None or m is None else rel - m) for k, m in saved_ms.items()}
            r["release_reproduces"] = [k for k, m in saved_ms.items() if rel is not None and m is not None and abs(rel - m) <= NAMED_RELEASE_BAND * m]
            r["reassert_after_recovery_reproduces"] = r["verdict"] == "FAIL" and "reassert_after_recovery" in r["fail_codes"]
            if r["verdict"] not in GRADED:
                r["observation_reproduces"] = f"not graded ({r['verdict']})"
            elif what == RELEASE_OBSERVATION:
                r["observation_reproduces"] = qualify_call(r, release_call(r))
            else:
                r["observation_reproduces"] = qualify_call(r, "reassert_after_recovery" if r["reassert_after_recovery_reproduces"] else "no reassert_after_recovery")
        out.append({"tag": tag, "id": cid, "observation": what, "saved_release_after_t0_ms": saved_ms, "band": NAMED_RELEASE_BAND, "rows": rows})
    return out


def qualify_call(r: dict, call: str) -> str:
    """A reproduction call, qualified when the waveform is not a physical landing: the measured timing is kept, the call is inconclusive."""
    if r["verdict"] in RESOLVED:
        return call
    return f"inconclusive ({r['verdict']} landing, not a physical reading; as measured: {call})"


def release_call(r: dict) -> str:
    """Which saved release value (if any) one run's release after t0 reproduces."""
    if r["release_after_t0_ms"] is None:
        return "no release recorded"
    hits = r["release_reproduces"]
    return " and ".join(f"the saved {k} value" for k in hits) if hits else "neither saved value"


# --------------------------------------------------------------------------
# record
# --------------------------------------------------------------------------


def _short(sha: str | None, n: int = 12) -> str:
    return "n/a" if not sha else sha[:n]


def _counts(d: dict | None) -> str:
    return " ".join(f"{o[:4]} {(d or {}).get(o, 0)}" for o in OUTCOMES if (d or {}).get(o)) or "none"


def _matrix(m: dict) -> str:
    """A compare_records verdict matrix as one line, in the fixed outcome order (so a render does not depend on dict order)."""
    order = (*OUTCOMES, "ABSENT")
    cells = [f"{o} to {n}: {m[o][n]}" for o in order if o in m for n in order if n in m[o] and m[o][n] and o != n]
    return ", ".join(cells) or "no verdict changed"


_VERDICT_CELL = {"PASS": "PASS", "FAIL": "**FAIL**", "NONPHYSICAL": "NONPHYS", "UNRESOLVED": "UNRESOLV", "ERROR": "ERROR",
                 "NOT_COVERED": "not covered", "NOT_RUN": "not run", "ABSENT": "absent"}


def _vc(v: str) -> str:
    return _VERDICT_CELL.get(v, v)


def absent(vs: list[str]) -> list[str]:
    lp = LOCAL_PROBE
    return [
        "Only the `.options` tokens of the declared variants vary. Not varied: tstep/tmax (declared per request and part of the "
        "checker's resolution contract), the DC operating-point continuation, gmin/abstol/vntol, the power-up rate (a stimulus "
        "axis), the corner matrix, tstop, the stimulus and every grading definition of `sim/glitch-top/experiment.json`.",
        f"`trtol=7` (a sim/temp-core-startup-solver variant) is not submitted: on a local single-corner probe of `{lp['request']}` "
        f"({lp['corner']}) it produced the same {lp['trtol7']['points']}-point trajectory as the default deck ({lp['default']['points']} "
        "points; the step is tmax-limited), so it cannot move a landing.",
        f"`reltol=2e-4` on the fleet's default SPARSE solver is not submitted: on the same probe it took {lp['reltol2e-4']['points']} "
        f"points and {lp['reltol2e-4']['runtime_s']} s against {lp['default']['runtime_s']} s for the default deck, which projects a "
        "45-corner job at or past the fleet's 3600 s whole-job ceiling (the wall the sim/brownout-top issue-#153 pilots hit). A point "
        "that stays non-physical under every setting that ran is left unresolved for that reason.",
        "A disposition rests on today's fleet runs only: a SOLVER-ARTIFACT call says a physical, agreeing landing exists at the point "
        "and names every setting that landed it non-physical; it does not predict which landing a later default-deck run takes.",
        "Every other corner of the submitted requests is graded and counted but carries no disposition row; no behavioural verdict, "
        "immunity claim or coverage is added to the class records.",
        "Shared report and signoff-manifest reconciliation is left to #683.",
    ]


def render_md(rec: dict) -> str:
    vs = rec["variants_run"]
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], rec["experiment"]["slug"], rec["experiment"]["title"])
    L.append(f"- **Kind**: numerical-setting (solver) disposition of the verdict moves between two saved class records (issue #{rec['issue']}); "
             f"class `{rec['class']}` only. A companion of the two class records it reads, not a replacement of either.")
    L.append(f"- **What this record is**: {rec['purpose']}.")
    L.append("- **Grading**: the unchanged `sim/glitch-top/glitch_checker.py` and the measurement definitions of "
             "`sim/glitch-top/experiment.json` as written. A PASS below re-grades one point under one numerical setting; no immunity claim is made.")
    p = rec["pairs"]
    L += ["", "## The two saved records this disposition reads", "", "| | predecessor | successor |", "|---|---|---|",
          f"| record | `{p['predecessor']['record_id']}` | `{p['successor']['record_id']}` |",
          f"| recorded | {p['predecessor']['timestamp']} | {p['successor']['timestamp']} |",
          f"| open_pdks (client) | `{_short(p['predecessor'].get('installed_commit'))}` | `{_short(p['successor'].get('installed_commit'))}` |",
          f"| runner PDK stamps | `{p['predecessor'].get('runner_pdk_stamps')}` | `{p['successor'].get('runner_pdk_stamps')}` |",
          f"| fleet stamps vs pin | {p['predecessor'].get('fleet_matches_pin')} | {p['successor'].get('fleet_matches_pin')} |",
          f"| fleet ngspice | `{p['predecessor'].get('fleet_ngspice')}` | `{p['successor'].get('fleet_ngspice')}` |",
          f"| fleet runner klt | `{p['predecessor'].get('fleet_runner_klt')}` | `{p['successor'].get('fleet_runner_klt')}` |",
          f"| totals | {_counts(p['predecessor'].get('totals'))} | {_counts(p['successor'].get('totals'))} |",
          f"| deck | live testbench at `{_short(p['predecessor'].get('submission_revision'))}` | "
          f"{(p['successor'].get('deck_source') or {}).get('kind')}: the predecessor's committed decks |",
          "", f"Verdict moves predecessor to successor over {p['points_compared']} paired points: {_matrix(p['verdict_matrix'])}.", ""]
    n = rec["investigation"]
    L += ["## Investigation set", "",
          f"Every point whose saved verdict moved PASS to NONPHYSICAL or ERROR to NONPHYSICAL: **{sum(len(ids) for m in n['moved'].values() for ids in m.values())} "
          f"point(s) in {len(n['moved'])} request(s)** ({'; '.join(f'{k.replace('->', ' to ')}: {v}' for k, v in sorted(n['counts'].items()))}). "
          f"A fleet request covers all {rec['matrix']['points_per_request']} PVT corners of its request; the disposition rows name the "
          "investigation points by exact (request tag, corner id) and every other corner is graded and counted in the unit table only.", "",
          "| request | moved | corners |", "|---|---|---|"]
    for tag, moves in n["moved"].items():
        L.append(f"| `{tag}` | " + ", ".join(f"{k.replace('->', ' to ')} {len(v)}" for k, v in moves.items()) + " | "
                 + "; ".join(f"{k.replace('->', ' to ')}: {', '.join(v)}" for k, v in moves.items()) + " |")
    ds = rec["deck_source"]
    L += ["", "## Deck source and what varies", "",
          f"- **Deck**: the archived netlists of record `{ds['record']}` (`sim/glitch-top/netlist-snapshots/{ds['record']}/<request>.netlist.spice`, "
          f"read at launch from commit `{ds['commit']}`), the circuit revision `{ds['circuit_revision']}` of the saved records; the live "
          "testbench and `design/netlist` were not netlisted.",
          f"- **What varies**: the deck's single `.options` line only. {ds['n_units_expected']} of {ds['n_units']} submitted decks are exactly the "
          "archived deck with their variant's options line, and no request differs from the archived one outside the declared transport/export keys"
          + (f" -- EXCEPT {ds['attribution_failures']}" if ds["attribution_failures"] else "") + ".",
          f"- **Export**: every unit's request carries `options.save_mode = \"{rec['request_settings']['save_mode']}\"` ({rec['request_settings']['note']}).",
          f"- **Local probe** behind the two settings not submitted (this host's ngspice, `{LOCAL_PROBE['request']}` `{LOCAL_PROBE['corner']}`): "
          + "; ".join(f"`{k}` {v['points']} points, {v['runtime_s']} s" for k, v in LOCAL_PROBE.items() if k not in ("request", "corner")) + ".", "",
          "| variant | `.options` line | what changes | units | fleet jobs | " + " | ".join(OUTCOMES) + " |",
          "|---|---|---|---:|---:|" + "---|" * len(OUTCOMES)]
    for v in vs:
        t, us = rec["outcome_totals"][v], [u for u in rec["units"] if u["variant"] == v]
        L.append(f"| `{v}` | `{VARIANTS[v][0]}` | {VARIANTS[v][1]} | {len(us)} | {sum(1 for u in us if u.get('job_id'))} | "
                 + " | ".join(str(t[o]) for o in OUTCOMES) + " |")
    L += ["", "Verdicts of the saved successor against today's result under each setting over the points both carry "
          "(a set that moves when only the `.options` line changes is the signature this sweep looks for):", ""]
    for v in vs:
        L.append(f"- successor to `{v}`: {_matrix(rec['context_matrices'][v])}")
    L += ["", "## Provenance", ""]
    L += sim_common.render_pdk_tools_repo_state(rec)
    t, g, rs = rec["tools"], rec["git"], rec["run_source"]
    L.append(f"- **Simulation source commit** (grid submitted from): `{rs.get('sha_full')}` (dirty at submit: {rs.get('dirty')}; "
             f"pushed to a remote branch at submit: {rs.get('pushed_to_remote')})")
    L.append(f"- **Grading source commit**: `{g.get('sha_full')}` (dirty at grading: {g['dirty']}; pushed: {g.get('pushed_to_remote')})")
    dd = rec["deck_drift"]
    L.append("- **Deck inputs between the two commits** (" + ", ".join(f"`{x}`" for x in rg.DECK_INPUTS) + "): "
             + ("identical" if dd == [] else f"CHANGED {dd}" if dd else "not determinable"))
    L.append("- **Submitted netlist vs fleet report sha256**: " + rg.netlist_hash_summary(rec["units"]))
    L.append(f"- **Fleet runner**: klt `{t['fleet_runner_klt']}` / `{t['fleet_ngspice']}` (client klt `{t['klt_client']}`); {t['fleet_note']}")
    m = rec["matrix"]
    L.append("- **Corner matrix**: process " + ", ".join(m["process"]) + "; temperature " + ", ".join(f"{cr.fmt_temp(x)} C" for x in m["temperature_c"])
             + "; starting supply " + ", ".join(f"{v:.2f} V" for v in m["supply_v"]))
    L.append("- **Agreement bands** (two readings count as one when |new - old| <= max(relative x |old|, absolute), in each measurement's "
             "printed unit): " + "; ".join(f"{k} {rec['agreement_bands'][k][0]:.0%} or {rec['agreement_bands'][k][1]:g}"
                                         for k in [f[0] for f in cmp.FIELDS if f[0] in rec["agreement_bands"]]) + ".")
    L += ["", "## Units: fleet submissions and outcome counts", "",
          "| unit (request / variant) | deck sha256 submitted / reported | archived modulo options | request differences [archived, submitted] | "
          "runner PDK stamp | fleet outcome | job id | instance | elapsed s | " + " | ".join(OUTCOMES) + " |",
          "|---|---|---|---|---|---|---|---|---|" + "---|" * len(OUTCOMES)]
    for u in rec["units"]:
        rd = "; ".join(f"{k} {v}" for k, v in (u.get("request_differences") or {}).get("declared", {}).items()) or "none"
        if (u.get("request_differences") or {}).get("undeclared"):
            rd += " UNDECLARED: " + ", ".join(u["request_differences"]["undeclared"])
        L.append(f"| `{u['tag']}` / `{u['variant']}` | `{_short(u.get('netlist_sha256_submitted'))}` / `{_short(u.get('netlist_sha256_reported'))}` | "
                 f"{'yes' if u.get('deck_is_archived_with_this_options_line') else 'NO'} | {rd} | "
                 f"`{(u.get('runner_pdk') or {}).get('stamp_text') or 'unknown'}` | {str(u.get('outcome'))[:60]} | {u.get('job_id')} | "
                 f"{u.get('instance_type')} | {u.get('elapsed_seconds')} | "
                 + " | ".join(str(rec["outcome_by_unit"][u["name"]][o]) for o in OUTCOMES) + " |")
    L += ["", f"Failure codes (graded points): {json.dumps(rec['summary']['fail_codes'], sort_keys=True) if rec['summary']['fail_codes'] else 'none'}",
          f"NONPHYSICAL breakdown (a point may count in several rows): {json.dumps(rec['summary']['nonphysical_breakdown'], sort_keys=True)}", ""]
    L += ["## Disposition of the investigation points", "",
          "Verdicts per setting (`default` is the control). The physicality rows then give, per point and setting, the checker's own evidence: "
          "the settled supply current `-i(BVDD)`, its reversal at the end or at baseline, and the saved nodes outside the rails band "
          "with their min/max.", "",
          "| request | corner | move | saved predecessor | saved successor | " + " | ".join(vs) + " | disposition |",
          "|---|---|---|---|---|" + "---|" * len(vs) + "---|"]
    for r in rec["comparison"]:
        L.append(f"| `{r['tag']}` | {r['id']} | {r['move'].replace('->', ' to ')} | {_vc(r['predecessor']['verdict'])} | "
                 f"{_vc(r['successor']['verdict'])} | " + " | ".join(_vc(r["runs"][v]["verdict"]) for v in vs)
                 + f" | **{r['disposition']}** |")
    L += ["", "### Physicality evidence per point and setting", "",
          "| request | corner | saved successor | " + " | ".join(vs) + " |", "|---|---|---|" + "---|" * len(vs)]
    for r in rec["comparison"]:
        L.append(f"| `{r['tag']}` | {r['id']} | {physical_text(r['successor']['physical'])} | "
                 + " | ".join(physical_text(r["runs"][v]["physical"]) for v in vs) + " |")
    L += ["", "### Basis of each disposition", ""]
    for r in rec["comparison"]:
        L.append(f"- `{r['tag']}` {r['id']}: **{r['disposition']}** -- {r['basis']}")
    phys_rows = [r for r in rec["comparison"] if any(r["runs"][v]["verdict"] in RESOLVED for v in vs)]
    if phys_rows:
        shown = [f[0] for f in cmp.FIELDS if any(f[0] in q["runs"][v]["values"] or f[0] in q["predecessor"]["values"] for q in phys_rows for v in vs)]
        L += ["", "### Readings of today's physical landings against the predecessor's", "",
              "The measurements the grading reads (`compare_records.py` fields, printed units); `vs saved` lists the ones outside the "
              "agreement bands.", "",
              "| request | corner | setting | verdict | " + " | ".join(shown) + " | vs saved |",
              "|---|---|---|---|" + "---|" * (len(shown) + 1)]
        for r in phys_rows:
            pv = r["predecessor"]["values"]
            if pv:
                L.append(f"| `{r['tag']}` | {r['id']} | saved predecessor | {_vc(r['predecessor']['verdict'])} | "
                         + " | ".join(fmt(pv.get(k)) for k in shown) + " | - |")
            for v in vs:
                q = r["runs"][v]
                if q["verdict"] in RESOLVED:
                    L.append(f"| `{r['tag']}` | {r['id']} | {v} | {_vc(q['verdict'])} | " + " | ".join(fmt(q["values"].get(k)) for k in shown)
                             + f" | {disagreements(pv, q['values']) or 'within bands'} |")
    L += ["", "### Disposition totals", "", "| disposition | " + " | ".join(k.replace('->', ' to ') for k in sorted(n["counts"])) + " | total |",
          "|---|" + "---|" * (len(n["counts"]) + 1)]
    for d, moves in sorted(rec["disposition_totals"].items()):
        L.append(f"| {d} | " + " | ".join(str(moves.get(k, 0)) for k in sorted(n["counts"])) + f" | {sum(moves.values())} |")
    if rec.get("named_points"):
        L += ["", "## The two named class-B points", "",
              "`assert - recovery` is RESETn's first assertion after t0 minus the instant VDD rose back through 0.98 x its starting supply "
              f"(negative: before the rail recovered). A release after t0 reproduces a saved value when it lies within {rec['named_band']:.1%} of it. "
              "The deck condition, the record and the fleet job are named per row.", ""]
        for np_ in rec["named_points"]:
            sm = np_["saved_release_after_t0_ms"]
            L += [f"### `{np_['tag']}` {np_['id']} ({np_['observation']})",
                  f"Saved release after t0: predecessor {fmt(sm.get('predecessor'), '.6f')} ms, successor {fmt(sm.get('successor'), '.6f')} ms.", "",
                  "| source | deck condition | record / fleet job | verdict | failure codes | asserts | t_assert ms | VDD recovered ms | "
                  "assert - recovery us | release after t0 ms | delta from saved ms (predecessor / successor) | reproduces |",
                  "|---|---|---|---|---|---:|---:|---:|---:|---:|---|---|"]
            for r in np_["rows"]:
                d = r["release_delta_from_saved_ms"]
                L.append(f"| {r['source']} | {r['deck_condition']} | {r['record_id'] or ''}{(' / ' + r['job_id']) if r.get('job_id') else ''} | "
                         f"{_vc(r['verdict'])} | {', '.join(r['fail_codes']) or '-'} | {r['n_assert']} | {fmt(r['t_assert_ms'], '.5g')} | "
                         f"{fmt(r['vdd_recovered_ms'], '.5g')} | {fmt(r['assert_minus_recovery_us'], '.4g')} | {fmt(r['release_after_t0_ms'], '.6f')} | "
                         f"{fmt(d.get('predecessor'), '+.5g')} / {fmt(d.get('successor'), '+.5g')} | {r['observation_reproduces']} |")
            L.append("")
    L += ["## Absent coverage (stated, not hidden)"] + [f"- {a}" for a in rec["absent_coverage"]] + [""]
    if rec.get("follow_on"):
        L += ["## Notes", rec["follow_on"], ""]
    L += sim_common.record_footer_lines(rec, SCRIPT, links=[(k, rec["links"][k]) for k in link_order(rec["links"]) if k in rec["links"]])
    return "\n".join(L)


def link_order(links: dict) -> list[str]:
    """The link keys in `LINK_ORDER`, the `named_*` links (one per `--named-record`) after `successor_record` in key order."""
    keys: list[str] = []
    for k in LINK_ORDER:
        keys.append(k)
        if k == "successor_record":
            keys.extend(sorted(x for x in links if x.startswith("named_")))
    return keys


def cmd_record(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    rp = run_dir / "run.json"
    if not rp.is_file():
        raise SystemExit(f"{rp} does not exist")
    meta = json.loads(rp.read_text())
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    gi = rg.source_state()
    drift = rg.deck_drift((meta.get("source") or {}).get("sha_full"), gi.get("sha_full"))
    sim_common.refuse_unrecordable(gi, drift, args.allow_dirty, args.allow_deck_drift)
    head = cr.git("rev-parse", "--verify", "HEAD^{commit}")
    if args.only_class and args.only_class not in meta["plan"]["classes"]:
        raise SystemExit(f"run {args.run_id} holds no {args.only_class} unit")
    classes = [c for c in ([args.only_class] if args.only_class else CLASSES) if c in meta["plan"]["classes"]]
    extras = []
    for item in args.named_record:
        label, _, rest = item.partition("=")
        record_id, _, condition = rest.partition(":")
        rec = committed_record(record_id, head)
        if rec.get("class") != gc.CLASS_B:
            raise SystemExit(f"--named-record {record_id} is a {rec.get('class')!r} record; the named points are class-B points")
        extras.append({"label": label, "record_id": record_id, "deck_condition": condition or deck_condition_of(rec), "record": rec})
    now = datetime.now(timezone.utc)
    wrote = []
    for cls in classes:
        record_id = f"{now:%Y%m%d}-{now:%H%M%S}-{gi['sha']}-{cls}-solver-disposition" + (f"-{args.suffix}" if args.suffix else "")
        rec_dir, snap_dir = HERE / "records", HERE / "netlist-snapshots" / record_id
        corners_dir = evidence_store.stage_dir_for(SLUG, record_id)
        sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", corners_dir, snap_dir, evidence_store.manifest_path(SLUG, record_id)))
        old = committed_record(meta["pairs"][cls]["predecessor"], head)
        new = committed_record(meta["pairs"][cls]["successor"], head)
        archived = rg.archived_netlists(meta["pairs"][cls]["successor"], cls)
        reqs = {r["tag"]: r for r in rg.plan_requests(man, cls)}
        moved = meta["plan"]["classes"][cls]["moved"]
        vs = [v for v in meta["variants_run"] if any(u["class"] == cls and u["variant"] == v for u in meta["units"])]
        results, points, units, unit_points = {}, [], [], {}
        for u in (u for u in meta["units"] if u["class"] == cls):
            if archived["sha256"][u["tag"]] != u["archived_sha256"] or sha256(variant_deck(archived["netlists"][u["tag"]], u["variant"])) != u["deck_sha256"]:
                raise SystemExit(f"unit {u['name']}: the archived deck at HEAD no longer hashes to the deck run {args.run_id} launched")
            res = analyze_unit(u, reqs[u["tag"]], man, run_dir, corners_dir, archived, write=True)
            # every point carries its unit's fleet job, and a variant's result is the UNION of its units' points
            for p in res["points"]:
                p["job_id"] = res["info"].get("job_id")
            results.setdefault(u["variant"], []).extend(res["points"])
            unit_points[u["name"]] = res["points"]
            points += res["points"]
            units.append(res["info"])
            sim_common.snapshot_request_artifacts(run_dir / u["dir"], u["name"], snap_dir, corners_dir, run_dir, REPO_ROOT)
        units.sort(key=lambda q: (vs.index(q["variant"]), q["tag"]))
        staged = corners_dir.is_dir() and any(corners_dir.rglob("*"))
        if staged or snap_dir.is_dir():
            snap_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(rp, snap_dir / "run.json")
        _, matrix = moved_points(old, new)
        comparison = build_comparison(moved, old, new, results)
        pdk_d, tools_d = sim_common.record_pdk_tools(pdk, pin, meta, points, units)
        pdk_d.update(sim_common.fleet_pdk_fields((sim_common.answered_runner_pdk(q) for q in units), pin))
        record = {
            "record_id": record_id, "kind": "solver-disposition", "class": cls, "issue": ISSUE,
            "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(), "supersedes": args.supersedes,
            "purpose": ("for every point whose saved verdict moved PASS to NONPHYSICAL or ERROR to NONPHYSICAL between the two records below: "
                        "today's verdict and physicality evidence under the default solver and under numerical variants of the same committed "
                        "deck, and a disposition (solver artifact; a disagreeing physical landing; non-physical under every setting; ungraded)"),
            "experiment": {k: man[k] for k in ("slug", "title", "claim", "provenance", "provenance_source", "statistical_convention")},
            "pairs": {"predecessor": cmp.provenance(old), "successor": cmp.provenance(new, old), "verdict_matrix": matrix, "points_compared": len(new.get("points", []))},
            "investigation": {"moved": moved, "counts": count_moved(moved)},
            "deck_source": {"kind": "predecessor_snapshot", "record": archived["record"], "commit": meta["head"],
                            "circuit_revision": (cmp.provenance(new, old).get("deck_source") or {}).get("record_circuit_revision") or (old.get("run_source") or {}).get("sha_full"),
                            "n_units": len(units), "n_units_expected": sum(1 for q in units if q.get("deck_is_archived_with_this_options_line")),
                            "attribution_failures": [q["name"] for q in units if not q.get("deck_is_archived_with_this_options_line")
                                                     or (q.get("request_differences") or {}).get("undeclared")]},
            "request_settings": {"save_mode": SAVE_MODE, "capacity_wait_s": meta.get("capacity_wait_s"), "request_timeout_s": meta.get("request_timeout_s"),
                                 "note": "the saved set is the deck's own 21-vector .save set, exactly the vectors the checker reads, instead of "
                                 "klt's `save all` widening; a transport setting that reaches no numerics, identical on the control and every variant"},
            "variants_declared": meta.get("variants_declared") or {k: {"options_line": v[0], "changes": v[1]} for k, v in VARIANTS.items()},
            "variants_run": vs, "agreement_bands": {k: list(b) for k, b in AGREE_BANDS.items()},
            "local_probe": LOCAL_PROBE,
            "pdk": pdk_d, "tools": tools_d, "git": gi, "run_source": meta.get("source", {}), "deck_drift": drift,
            "run_meta": {k: meta.get(k) for k in ("run_id", "started_utc", "head", "capacity_wait_s", "request_timeout_s", "save_mode", "submit_mode", "retries", "collects")},
            "matrix": {"process": man["corners"]["process"], "temperature_c": man["corners"]["temperature_c"], "supply_v": man["corners"]["supply_v"],
                       "points_per_request": len(rg.corners_of(man)), "n_units": len(units)},
            "units": units, "points": points, "summary": rg.summarize(points),
            "outcome_totals": {v: rg.summarize(results[v])["total"] for v in vs},
            "outcome_by_unit": {name: {o: sum(1 for p in pts if p["outcome"] == o) for o in OUTCOMES} for name, pts in unit_points.items()},
            "context_matrices": {v: context_matrix(new, results[v]) for v in vs},
            "comparison": comparison, "disposition_totals": disposition_totals(comparison),
            "named_band": NAMED_RELEASE_BAND,
            "named_points": named_points(old, new, results, extras, units) if cls == gc.CLASS_B else [],
            "absent_coverage": absent(vs),
            "follow_on": Path(args.notes_file).read_text().strip() if args.notes_file else "",
            "links": {"testbench": "sim/glitch-top/testbench/tb_temp_por_glitch.sch", "manifest": "sim/glitch-top/experiment.json",
                      "driver": SCRIPT, "checker": "sim/glitch-top/glitch_checker.py", "comparer": "sim/glitch-top/compare_records.py",
                      "predecessor_record": f"sim/glitch-top/records/{meta['pairs'][cls]['predecessor']}.json",
                      "successor_record": f"sim/glitch-top/records/{meta['pairs'][cls]['successor']}.json",
                      "netlist_snapshots": f"sim/glitch-top/netlist-snapshots/{record_id}/" if snap_dir.is_dir() else None,
                      "artifact_manifest": None, "artifact_summary": None,
                      "json": f"sim/glitch-top/records/{record_id}.json", "record": f"sim/glitch-top/records/{record_id}.md"},
        }
        for x in extras:
            record["links"][f"named_{x['label'].replace(' ', '_')}"] = f"sim/glitch-top/records/{x['record_id']}.json"
        if staged:
            art_manifest, art_summary = evidence_store.store_or_exit(SLUG, record_id, corners_dir)
            record["links"].update({"artifact_manifest": str(art_manifest.relative_to(REPO_ROOT)), "artifact_summary": str(art_summary.relative_to(REPO_ROOT))})
        rec_dir.mkdir(parents=True, exist_ok=True)
        (rec_dir / f"{record_id}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=float) + "\n")
        (rec_dir / f"{record_id}.md").write_text(render_md(record))
        wrote.append(record_id)
        totals = {d: sum(m.values()) for d, m in record["disposition_totals"].items()}
        print(f"record {record_id}: {len(units)} unit(s), {len(comparison)} investigation point(s); dispositions {totals}")
    if not wrote:
        raise SystemExit(f"run {args.run_id} holds no unit of the selected class")
    return 0


def _selection(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--only", action="append", help="submit only this request tag (repeatable)")
    parser.add_argument("--only-class", choices=CLASSES)
    parser.add_argument("--variant", action="append", help=f"numerical variant to run (repeatable; default: every declared variant {list(VARIANTS)})")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    _selection(p)
    r = sub.add_parser("run")
    _selection(r)
    r.add_argument("--jobs", type=int, default=2, help="concurrent fleet submissions (max 2)")
    r.add_argument("--run-id")
    r.add_argument("--retry-failed", action="store_true", help="launch again only the units that hold no report and no uncollected launch receipt")
    sim_common.add_capacity_wait_arg(r)
    r.add_argument("--timeout-s", type=int, default=None, help="per-unit options.timeout_s (default: the archived request's own)")
    r.add_argument("--allow-dirty", action="store_true")
    c = sub.add_parser("collect")
    c.add_argument("--run-id", required=True)
    c.add_argument("--jobs", type=int, default=2, help="concurrent attaches (max 2)")
    c.add_argument("--reattach", action="store_true")
    x = sub.add_parser("record")
    x.add_argument("--run-id", required=True)
    x.add_argument("--notes-file")
    sim_common.add_record_args(x)
    x.add_argument("--allow-dirty", action="store_true")
    x.add_argument("--only-class", choices=CLASSES)
    x.add_argument("--suffix", help="append -<suffix> to the record id")
    x.add_argument("--allow-deck-drift", action="store_true")
    x.add_argument("--named-record", action="append", default=[], metavar="LABEL=RECORD_ID[:DECK_CONDITION]",
                   help="a committed class-B record of the campaign driver whose reading of the two named points this record sets beside "
                        "today's (repeatable): the historical-deck repeat and the current-design run")
    args = ap.parse_args(argv)
    return {"plan": cmd_plan, "run": cmd_run, "collect": cmd_collect, "record": cmd_record}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
