#!/usr/bin/env python3
"""Driver for the assembled temp_por_top brown-out campaign (issue #116).

Each dip point (floor x hold x falling slew x recovery slew, plus the no-dip
control) is ONE ``klt sim`` request whose corner axes are process x supply x
temperature (45 points); the request goes to the Spot batch fleet.  This script
never launches ngspice over the grid.

Subcommands
  plan       print the declared request/point counts (no simulation).
  run        build netlists + requests and submit to the fleet (``--backend
             batch``).  Refuses a dirty tree or an unpushed source SHA unless
             ``--allow-dirty``; the state is recorded either way.  A submit
             failure is kept as evidence -- there is NO local fallback.
             ``--submit-only`` launches the selected jobs and returns at once
             (each receipt is kept as ``job.json``); ``collect`` attaches later.
  collect    attach to every launched (``--submit-only``) job of a run and
             write its report; ``klt sim --attach`` never launches anything.
             ``--grade`` grades each job as its attach returns (the record's
             own walk) and drops its waveform files from the run directory:
             the rows, per-point ``.log`` and trace stay in the run's grade
             cache, which ``record`` reads while it is fresh for the report.
             A collected job whose grade or store citation is not in the
             launch ledger yet (an earlier collect stopped part-way) is
             finished by the same command, without attaching again.
             A job the fleet reports Spot-reclaimed (``klt sim --job-status``)
             is recorded from that status, not attached; ``run --retry-failed``
             submits it again.  ``--only-job`` collects named jobs only.
  probe      ONE single-corner LOCAL request (``--backend local``): netlist /
             channel-name validation only, never a grid.
  record     grade every retrieved waveform with brownout_checker.py and write
             the append-only evidence: exact input decks, requests, per-point
             logs, event-preserving traces, markdown + JSON record twins.
             Unsubmitted / refused / missing points are listed as NOT_COVERED.
  selftest   run the checker's synthetic cases and write a self-test record.
  cost       (issue #153) project the tightened-solver rerun's per-job fleet time
             from pilot reports already in a run directory; no submission.
  restore    (issue #153) rebuild a run directory's missing job directories from
              the run's launch ledger (the ledger is the receipt of every fleet
              launch, kept inside the repository); ``collect`` and
              ``run --retry-failed`` do this themselves first.
  adopt      (issue #153) register fleet jobs whose launching host is gone, from
              the jobs' own uploaded inputs (``inputs/request.json`` +
              ``inputs/netlist.cir`` read from the job's S3 prefix); verifies
              each one against the declared job it is matched to.  Launches
              nothing.

Launch ledger (issue #153): every fleet launch is appended, as it happens, to
``launch-ledger/<run-id>.jsonl`` inside the repository (one JSON event per
line) -- declared job, fleet job id, deck and request digests, the commit it
was launched from, the klt receipt.  The run directory stays git-ignored, but
the receipt of what was launched no longer lives only in it: a step that ends
before its fleet jobs return (twice on #153) no longer strands the collection
on its own host.

Solver variants (issue #153): ``run/probe/record --variant <key>`` select a
variant declared in experiment.json ``solver_variants``; only the declared
extra ``.options`` are appended to the testbench's options line.  A tightened
run is restricted to ``tightened_rerun.rerun_tags`` and its record carries a
per-point default-vs-tightened comparison against the source record.

Frozen decks (issue #680): ``run/adopt/probe --decks-from <record-id>`` submit
a predecessor record's committed decks (``netlist-snapshots/<record-id>/``)
byte-for-byte instead of netlisting this tree, each verified against the
digests that record's runners reported and against the stimulus the
manifest declares for the request today.  A PDK re-qualification holds the
circuit at the predecessor's revision (the decks, not the runner's ngspice or klt,
are what is held constant); ``run.json`` and every launch-ledger event name the deck source, and
``restore`` / ``record`` read it back from there.  ``record --supersedes
<record-id>`` maps the predecessor against this record point by point
(``requalification``: verdict transitions and measured deltas).

Fleet jobs (issue #153, operator ruling 2026-12-06 -- option a, fewer points
per job): ``tightened_rerun.job_split`` in experiment.json declares how each
45-point request is cut into fleet jobs that fit the runner's whole-job limit.
Every job is one process corner x its temperatures x every starting supply, so
it is exactly a klt corner matrix; the jobs partition the request.  The deck is
the request's deck, unchanged.  Each job keeps its request tag and PVT identity
and gets its own fleet job id; ``run --pilot`` submits only the declared pilot
jobs, ``cost`` projects every job from their measured per-corner runtime, and
the remainder (``run --retry-failed``) is refused until that projection exists.

Append-only: ``record`` and ``selftest`` refuse to overwrite any existing path.
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import fcntl
import functools
import hashlib
import json
import os
import re
import shutil
import socket
import statistics
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM_DIR = HERE.parent
REPO_ROOT = SIM_DIR.parent
sys.path.insert(0, str(SIM_DIR / "bin"))
sys.path.insert(0, str(HERE))

import brownout_checker as bc  # noqa: E402
import evidence_store  # noqa: E402
import sim_common  # noqa: E402

cr = sim_common.load_corner_run()

SLUG = "brownout-top"
MANIFEST = HERE / "experiment.json"
TB_SCH = HERE / "testbench" / "tb_temp_por_brownout.sch"
DUT_NETLIST = sim_common.DUT_NETLIST
BUILD = REPO_ROOT / "sim" / "build" / SLUG
MODEL_LIB = sim_common.MODEL_LIB

say = sim_common.say
fmt = sim_common.fmt
corner_id = sim_common.corner_id


def corners_of(man: dict) -> list[tuple[str, float, float]]:
    c = man["corners"]
    return [(p, t, v) for p in c["process"] for t in c["temperature_c"] for v in c["supply_v"]]


# --------------------------------------------------------------------------
# the declared matrix
# --------------------------------------------------------------------------


def _g(x: float) -> str:
    return f"{x:g}".replace("+", "").replace("-", "m")


def plan_requests(man: dict) -> list[dict]:
    """The declared dip points.  Axes are independent: every value is a separate parameter."""
    g, s = man["grid"], man["stimulus"]
    base = {"rup": s["power_up_rate_v_per_s"], "t0": s["t0_s"]}
    out = []

    def add(kind, vlow, th, sf, sr):
        tag = "control" if kind == "control" else f"{kind}_v{_g(vlow)}_h{_g(th)}_f{_g(sf)}_r{_g(sr)}"
        out.append({"tag": tag, "kind": kind, **base, "vlow": vlow, "th": th, "sf": sf, "sr": sr})

    for vlow in g["floors_v"]:
        for th in g["holds_s"]:
            for sf in g["fall_slews_v_per_s"]:
                add("cube", vlow, th, sf, g["recovery_slew_default_v_per_s"])
    c = g["recovery_variant_center"]
    for sr in g["recovery_variants_v_per_s"]:
        add("recovery", c["vlow"], c["th"], c["sf"], sr)
    ref = out[0]
    add("control", 99.0, ref["th"], ref["sf"], g["recovery_slew_default_v_per_s"])
    tags = [r["tag"] for r in out]
    if len(set(tags)) != len(tags):
        raise SystemExit("request tag collision in the declared matrix")
    return out


def declared_counts(man: dict) -> dict:
    reqs = plan_requests(man)
    n_corner = len(corners_of(man))
    return {"requests": len(reqs), "points_per_request": n_corner, "points": len(reqs) * n_corner}


def stim_of(req: dict) -> dict:
    return {k: req[k] for k in ("rup", "t0", "vlow", "th", "sf", "sr")}


def tstop_of(req: dict, man: dict) -> float:
    vmax = max(man["corners"]["supply_v"])
    return bc.tstop_for(vmax, stim_of(req), man["stimulus"]["observation_after_recovery_s"])


def tmax_of(req: dict, man: dict) -> float:
    return bc.tmax_for(stim_of(req), min(man["corners"]["supply_v"]))


# --------------------------------------------------------------------------
# netlists and requests
# --------------------------------------------------------------------------


# --------------------------------------------------------------------------
# declared solver variants (experiment.json solver_variants)
# --------------------------------------------------------------------------


def variant_of(man: dict, key: str | None) -> dict:
    """Resolve a declared solver variant; an undeclared key is refused (predeclaration is enforced here)."""
    variants = man.get("solver_variants") or {}
    key = key or "default"
    if key not in variants:
        raise SystemExit(f"solver variant '{key}' is not declared in {MANIFEST.name} solver_variants (declared: {sorted(variants)})")
    return {"key": key, **variants[key]}


def selected_rerun_tags(man: dict) -> list[str]:
    """The predeclared tightened-rerun request set (experiment.json tightened_rerun.rerun_tags), validated against the matrix."""
    rr = man.get("tightened_rerun") or {}
    tags = list(rr.get("rerun_tags") or [])
    declared = [r["tag"] for r in plan_requests(man)]
    unknown = [t for t in tags if t not in declared]
    if not tags or unknown or len(set(tags)) != len(tags):
        raise SystemExit(f"tightened_rerun.rerun_tags must be a non-empty, duplicate-free list of declared request tags (unknown: {unknown})")
    return [t for t in declared if t in set(tags)]


def apply_variant(head: str, variant: dict) -> str:
    """Append the declared extra options to the testbench's single declared .options line.  Nothing else may change."""
    extra = list(variant.get("options_extra") or [])
    if not extra:
        return head
    marker = DEFAULT_OPTIONS_LINE
    if head.count(marker) != 1:
        raise SystemExit(f"solver variant {variant['key']}: expected exactly one '{marker}' line in the netlisted testbench head")
    return head.replace(marker, marker + " " + " ".join(extra), 1)


def tb_netlist_head(run_dir: Path, pdk) -> str:
    """Netlist the testbench with xschem; keep only the testbench part (DUT comes from the committed export)."""
    return sim_common.netlist_tb_head(TB_SCH, run_dir / "tb", pdk)


#: The testbench's one declared solver line; every default deck carries exactly this line (issue #153, #680).
DEFAULT_OPTIONS_LINE = ".options method=gear trtol=50"


def param_line(req: dict) -> str:
    """The one ``.param`` line every deck of request ``req`` carries: its declared stimulus."""
    return f".param rup={req['rup']:g} t0={req['t0']:g} vlow={req['vlow']:g} th={req['th']:g} sf={req['sf']:g} sr={req['sr']:g}"


def build_netlist(head: str, req: dict, man: dict | None = None, variant_key: str | None = None) -> str:
    dut = sim_common.load_dut_netlist(DUT_NETLIST)
    banner = (
        f"* {SLUG}: generated by sim/brownout-top/run_brownout_campaign.py -- do not edit\n"
        f"* request {req['tag']} ({req['kind']}): unchanged committed design/netlist/temp_por_top.spice, PTAT/CTAT open\n"
        f"{param_line(req)}\n"
        "* ng_nomodcheck: same setting as sim/spiceinit; carried in the netlist because the fleet runner\n"
        "* ignores options.ngspice_init (see experiment.json fleet.ngspice_note)\n"
        + sim_common.NOMODCHECK_CONTROL
    )
    if variant_key:
        if man is None:
            raise SystemExit("a solver variant needs the manifest")
        v = variant_of(man, variant_key)
        head = apply_variant(head, v)
        if v["key"] != "default":
            banner += (f"* solver variant {v['key']}: {v.get('label', '')}\n"
                       f"* .options {' '.join(v.get('options_extra') or [])} appended to the declared default line "
                       "(experiment.json solver_variants); circuit, stimulus, windows and checker unchanged\n")
    return banner + head + "\n" + dut


# --------------------------------------------------------------------------
# frozen decks (issue #680): a re-qualification re-submits a predecessor's committed decks
# --------------------------------------------------------------------------


def is_frozen(source: dict | None) -> bool:
    """Whether a deck source (``run.json`` / ledger ``deck_source``) names a predecessor record's committed decks."""
    return bool(source) and source.get("kind") == "frozen"


def deck_source_from_args(args) -> dict | None:
    """``--decks-from <record-id>`` as ``run.json`` and the launch ledger carry it; None when the decks come from this tree."""
    rid = (getattr(args, "decks_from", None) or "").strip()
    return {"kind": "frozen", "record": rid} if rid else None


def source_text(source: dict | None) -> str:
    return f"the committed decks of record {source['record']}" if is_frozen(source) else "decks netlisted from this tree"


def predecessor_record(record_id: str) -> dict:
    """A predecessor record's ``.json`` twin: where the digests of the decks its fleet jobs ran live."""
    p = HERE / "records" / f"{record_id}.json"
    if not p.is_file():
        raise SystemExit(f"record {record_id} has no .json twin at {_rel(p)}: a frozen deck source is verified against the digests that record carries")
    return json.loads(p.read_text())


def predecessor_request(rec: dict, tag: str) -> dict:
    """One request row of a predecessor record; refuses a record that does not list the request."""
    for q in rec.get("requests") or []:
        if q.get("tag") == tag:
            return q
    raise SystemExit(f"record {rec.get('record_id')} lists no request {tag}")


def snapshot_path(record_id: str, tag: str) -> Path:
    return HERE / "netlist-snapshots" / record_id / f"{tag}.netlist.spice"


def frozen_deck(record_id: str, req: dict) -> str:
    """Request ``req``'s deck exactly as record ``record_id`` committed and ran it.

    Three checks, each refusing rather than assuming.  The snapshot's sha256 equals BOTH digests the
    predecessor record carries for the request -- the deck submitted and the deck its fleet job reported
    -- so this is the deck that ran, not a later edit of it.  Its single ``.param`` line is the stimulus
    this manifest declares for the request today, so the declared point is the point the deck drives.
    Its single ``.options`` line is the declared default, so a frozen deck is a default deck.
    """
    rec = predecessor_record(record_id)
    row = predecessor_request(rec, req["tag"])
    p = snapshot_path(record_id, req["tag"])
    if not p.is_file():
        raise SystemExit(f"record {record_id} has no committed netlist snapshot for request {req['tag']} at {_rel(p)}")
    data = p.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    submitted, reported = row.get("netlist_sha256_submitted"), row.get("netlist_sha256_reported")
    if sha != submitted or sha != reported:
        raise SystemExit(f"the committed snapshot {_rel(p)} has sha256 {sha[:12]}, but record {record_id} carries submitted "
                         f"{(submitted or 'none')[:12]} / fleet-reported {(reported or 'none')[:12]} for request {req['tag']} -- "
                         "refusing to submit a deck that is not the one that record ran")
    text = data.decode("utf-8")
    lines = text.splitlines()
    if [ln for ln in lines if ln.startswith(".param ")] != [param_line(req)]:
        raise SystemExit(f"the committed snapshot {_rel(p)} does not carry exactly the stimulus this manifest declares for {req['tag']} "
                         f"(`{param_line(req)}`) -- refusing a deck that drives another point")
    if [ln for ln in lines if ln.startswith(".options")] != [DEFAULT_OPTIONS_LINE]:
        raise SystemExit(f"the committed snapshot {_rel(p)} is not a default deck (its .options line is not exactly `{DEFAULT_OPTIONS_LINE}`) "
                         "-- a frozen deck source carries no solver variant")
    return text


def deck_of(source: dict | None, head: str | None, req: dict, man: dict, variant_key: str | None) -> str:
    """The deck one request is submitted with: a predecessor record's committed snapshot (``--decks-from``), else this tree's."""
    if is_frozen(source):
        return frozen_deck(source["record"], req)
    return build_netlist(head, req, man, variant_key)


def refuse_variant_beside_frozen(source: dict | None, variant_key: str) -> None:
    if is_frozen(source) and variant_key != "default":
        raise SystemExit(f"--decks-from submits {source_text(source)} as they are: it cannot carry solver variant '{variant_key}' (a frozen deck is a default deck)")


def build_request(req: dict, man: dict, backend: str, capacity_wait_s: float = 0) -> dict:
    tstop, tmax = tstop_of(req, man), tmax_of(req, man)
    c = man["corners"]
    return sim_common.base_request(
        "netlist.spice", backend,
        {"process": c["process"], "supply_v": {"vset": c["supply_v"]}, "temperature_c": c["temperature_c"]},
        {"kind": "tran", "args": f"{min(1e-6, tmax):.3g} {tstop:.9g} 0 {tmax:.3g}"},
        [
            {"name": "vdd_min", "spice": ".meas tran vdd_min MIN v(vdd)", "unit": "V"},
            {"name": "resetn_end", "spice": f".meas tran resetn_end FIND v(resetn) AT={(tstop - 0.1e-3):.9g}", "unit": "V"},
            {"name": "resetn_min_after_t0", "spice": f".meas tran resetn_min_after_t0 MIN v(resetn) FROM={req['t0']:g} TO={tstop:.9g}", "unit": "V"},
        ],
        7200, capacity_wait_s,
    )


# --------------------------------------------------------------------------
# declared fleet jobs (issue #153, operator ruling 2026-12-06: fewer points per job)
# --------------------------------------------------------------------------


def corner_groups(man: dict) -> list[tuple[str, float]]:
    """(process, temperature) groups in matrix order; a group holds every starting supply."""
    c = man["corners"]
    return [(p, t) for p in c["process"] for t in c["temperature_c"]]


def job_split_of(man: dict) -> dict:
    """``tightened_rerun.job_split``, validated; ``{}`` when no split is declared (one job per request)."""
    js = (man.get("tightened_rerun") or {}).get("job_split") or {}
    if js:
        n = js.get("groups_per_job")
        n_t = len(man["corners"]["temperature_c"])
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= n_t:
            raise SystemExit(f"tightened_rerun.job_split.groups_per_job must be an integer in 1..{n_t} (declared: {n!r})")
    return js


def _job(man: dict, req: dict, proc: str, temps: list[float], pilot: bool) -> dict:
    span = f"{cr.fmt_temp(temps[0])}c" + (f"-{cr.fmt_temp(temps[-1])}c" if len(temps) > 1 else "")
    return {"job": f"{req['tag']}__{proc}_{span}", "tag": req["tag"], "process": proc, "temperatures_c": list(temps), "pilot": pilot,
            "corners": [(proc, t, v) for t in temps for v in man["corners"]["supply_v"]]}


def plan_jobs(man: dict, req: dict) -> list[dict]:
    """The declared fleet jobs of one request; together they partition the request's 45 corners.

    Without ``tightened_rerun.job_split`` the request is ONE job (``job`` None: the request's own
    directory, the layout of every record before the split).  With it the corners are grouped by
    (process, temperature) -- 15 groups x 3 starting supplies -- each declared pilot group is its
    own single-group job, and the remaining groups of a process corner, in matrix order, are packed
    consecutively into jobs of at most ``groups_per_job`` groups.  A job never spans two process
    corners, so it is exactly expressible as a klt corner matrix.  The deck, stimulus, tstop, tmax
    and timeout declaration are the request's, unchanged: only the corner matrix shrinks.
    """
    js = job_split_of(man)
    c = man["corners"]
    if not js:
        return [{"job": None, "tag": req["tag"], "process": None, "temperatures_c": list(c["temperature_c"]), "pilot": False, "corners": corners_of(man)}]
    pilots = {(g["tag"], g["process"], float(g["temperature_c"])) for g in js.get("pilot_groups") or []}
    known = {(r["tag"], p, t) for r in plan_requests(man) for p, t in corner_groups(man)}
    if pilots - known:
        raise SystemExit(f"tightened_rerun.job_split.pilot_groups names undeclared request/group(s): {sorted(pilots - known)}")
    jobs = []
    for p in c["process"]:
        rest = []
        for pp, t in corner_groups(man):
            if pp != p:
                continue
            if (req["tag"], p, t) in pilots:
                jobs.append(_job(man, req, p, [t], True))
            else:
                rest.append(t)
        for i in range(0, len(rest), js["groups_per_job"]):
            jobs.append(_job(man, req, p, rest[i:i + js["groups_per_job"]], False))
    flat = [x for j in jobs for x in j["corners"]]
    if sorted(flat) != sorted(corners_of(man)) or len(flat) != len(set(flat)):
        raise SystemExit(f"{req['tag']}: the declared jobs do not partition the corner matrix exactly once -- refusing")
    names = [j["job"] for j in jobs]
    if len(set(names)) != len(names):
        raise SystemExit(f"{req['tag']}: fleet job id collision in the declared split")
    return jobs


def job_dir(run_dir: Path, req: dict, job: dict) -> Path:
    """A job's run directory: the request's own when the request is one job, else a sub-directory named after the job."""
    d = run_dir / req["tag"]
    return d if job["job"] is None else d / job["job"]


def job_label(job: dict) -> str:
    return job["job"] or job["tag"]


def build_job_request(job: dict, req: dict, man: dict, backend: str, capacity_wait_s: float = 0, waveform_max_bytes: int | None = None) -> dict:
    """The request's fleet request with the corner matrix cut down to one declared job.  Nothing else differs.

    ``waveform_max_bytes`` (``tightened_rerun.waveform_cap``, see ``waveform_cap_of``) adds klt's
    ``options.waveform_max_bytes`` artifact-conversion cap; it is not part of the simulated deck.
    """
    r = build_request(req, man, backend, capacity_wait_s)
    if job["job"] is not None:
        r["corners"] = job_matrix(man, job)
    if waveform_max_bytes is not None:
        r["options"]["waveform_max_bytes"] = waveform_max_bytes
    return r


def job_matrix(man: dict, job: dict) -> dict:
    """One declared job's corner matrix: its process corner x its temperatures x every starting supply."""
    c = man["corners"]
    return {"process": [job["process"]], "supply_v": {"vset": list(c["supply_v"])}, "temperature_c": list(job["temperatures_c"])}


def waveform_cap_of(man: dict, variant_key: str | None) -> int | None:
    """``tightened_rerun.waveform_cap.bytes`` for the declared rerun variant; None for every other variant.

    Only the rerun variant's fleet jobs carry the cap: the default deck's request and the local
    probe stay byte-identical to the source record's.  A declared value that is not a positive
    integer refuses before anything is submitted.
    """
    rr = man.get("tightened_rerun") or {}
    cap = (rr.get("waveform_cap") or {}).get("bytes")
    if cap is None or variant_key != rr.get("variant"):
        return None
    if isinstance(cap, bool) or not isinstance(cap, int) or cap < 1:
        raise SystemExit(f"tightened_rerun.waveform_cap.bytes must be a positive integer byte count (declared: {cap!r})")
    return cap


def submit_one(req: dict, job: dict, head: str, man: dict, run_dir: Path, capacity_wait_s: float = 0, variant_key: str | None = None,
               submit_only: bool = False, source: dict | None = None, before_launch=None, on_not_started=None) -> dict:
    """Submit one declared job; klt waits out a fleet capacity refusal itself (``batch.capacity_wait_s``).

    An earlier attempt's report is archived (attemptN/), never overwritten or hidden.  With
    ``submit_only`` the job is only launched (``klt sim --submit-only``) and its receipt is kept as
    ``job.json``; ``collect`` attaches to it later, so the job can outlive this session.  ``source``
    (``--decks-from``) submits a predecessor record's committed deck instead of ``head``'s.  ``before_launch`` runs after the attempt's
    inputs are archived and written and immediately before klt is called (see ``sim_common.submit_prepared``).
    """
    d = job_dir(run_dir, req, job)
    extra = {k: v for k, v in (("before_launch", before_launch), ("on_not_started", on_not_started)) if v is not None}
    res = sim_common.submit_prepared(
        d, deck_of(source, head, req, man, variant_key),
        build_job_request(job, req, man, "batch", capacity_wait_s, waveform_cap_of(man, variant_key)),
        f"{job_label(job)}: {len(job['corners'])} points -> batch fleet" + (" (launch only)" if submit_only else ""), job_label(job), submit_only=submit_only,
        keep_answer_on_write_error=True, **extra)
    return {"tag": req["tag"], "job": job["job"], **res}


# --------------------------------------------------------------------------
# launch ledger (issue #153)
# --------------------------------------------------------------------------

LEDGER_NAME = "launch-ledger"
LAUNCH_EVENTS = ("launched", "adopted")
#: The withdrawal of a link between a lost submit and a fleet job (``unbind``): the link no longer settles the attempt.
UNBOUND_EVENT = "attempt_unbound"
#: The events a written record's launch-ledger citation may be re-read after (``amend-ledger``): they re-state what is known about a submit
#: attempt and change no launch, report or grade.
AMENDABLE_EVENTS = ("attempt_bound", UNBOUND_EVENT)
# The keys of a fleet job's uploaded request (klt's runner-side form) that must equal the client
# request this runner regenerates.  ``netlist``/``backend`` differ by construction (klt renames the
# deck to netlist.cir and the job instance runs ``local-parallel``) and the ``batch`` block is
# client-only, so neither is compared.
FLEET_REQUEST_KEYS = ("models", "corners", "analysis", "measurements", "options")
_ledger_lock = threading.Lock()


def _parse_utc(text) -> datetime | None:
    """A ledger timestamp (``2026-12-20T01:19:56Z``, or any ISO-8601 with an offset) as an aware datetime; None when absent or unparseable."""
    if not isinstance(text, str):
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _host() -> str:
    return os.environ.get("LOOM_HOST_ID") or socket.gethostname()


def _sha(text: str | bytes) -> str:
    return hashlib.sha256(text.encode() if isinstance(text, str) else text).hexdigest()


def _json_text(doc) -> str:
    return json.dumps(doc, indent=2) + "\n"


def ledger_path(run_id: str) -> Path:
    """A run's launch ledger: one JSON event per line, inside the repository (committed with the step)."""
    return HERE / LEDGER_NAME / f"{run_id}.jsonl"


def _rel(p: Path) -> str:
    """A ledger path as the repository cites it (relative when it lies inside it)."""
    try:
        return str(p.relative_to(REPO_ROOT))
    except ValueError:
        return str(p)


def ledger_key(tag: str, job: str | None) -> str:
    """A declared job's ledger key: ``<tag>/<job>`` with a split, the request tag without one (the run-directory layout)."""
    return f"{tag}/{job}" if job else tag


def _unterminated_tail(raw: bytes) -> tuple[int, bytes]:
    """The ledger's unterminated tail: ``(offset, bytes)`` of what follows the last newline (``(len, b"")`` when the file ends in one)."""
    off = raw.rfind(b"\n") + 1
    return off, raw[off:]


def _ledger_seal(p: Path) -> None:
    """Make the ledger end in a newline before an append (caller holds the ledger locks).  Every committed event ends in one, so bytes after
    the last newline are an append a short write cut off: a fragment that is a whole event only lacks its newline (it is completed), any
    other fragment never became an event and is cut away.  Bytes before the last newline are never touched."""
    if not p.is_file():
        return
    raw = p.read_bytes()
    off, tail = _unterminated_tail(raw)
    if not tail:
        return
    try:
        whole = isinstance(json.loads(tail), dict)
    except (UnicodeDecodeError, json.JSONDecodeError):
        whole = False
    with p.open("r+b") as fh:
        if whole:
            fh.seek(0, os.SEEK_END)
            fh.write(b"\n")
        else:
            fh.truncate(off)


def ledger_append(run_id: str, event: dict) -> dict:
    """Append one event to a run's launch ledger; returns it as written (``seq``, ``at_utc``, ``host``, ``run_id`` added).

    Thread-safe (``fan_out`` launches from a pool): one line per event, written whole under the lock.
    """
    p = ledger_path(run_id)
    with _ledger_lock, _file_lock(BUILD / ".ledger-locks" / f"{run_id}.lock"):  # a thread lock and an advisory one: another process may append too (kept outside the committed ledger directory)
        _ledger_seal(p)
        n = sum(1 for ln in p.read_text().splitlines() if ln.strip()) if p.is_file() else 0
        row = {"seq": n + 1, "at_utc": _utc(), "host": _host(), "run_id": run_id, **event}
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    return row


@contextlib.contextmanager
def _file_lock(path: Path):
    """An exclusive advisory lock on ``path`` (created when missing), held across processes that share the file system."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)  # closing releases the lock


def finish_lock_path(run_dir: Path, key: str) -> Path:
    """The lock under which one submit attempt is finished: recorded in the ledger and its marker removed.  The submitter and every recovery
    path (``reconcile_unrecorded``) take it, so an attempt is recorded exactly once whichever of them gets there first."""
    return run_dir / ".launch-locks" / (key.replace("/", "__") + ".finish.lock")


def run_json_lock_path(run_dir: Path) -> Path:
    return run_dir / ".launch-locks" / "run-json.lock"


def write_run_json(run_dir: Path, meta: dict) -> None:
    """Publish ``run.json`` atomically (a sibling file replaced in one step): a reader never sees a short write."""
    tmp = run_dir / "run.json.tmp"
    tmp.write_text(json.dumps(meta, indent=2) + "\n")
    os.replace(tmp, run_dir / "run.json")


def update_run_json(run_dir: Path, mutate) -> dict:
    """Read-modify-write ``run.json`` under the run's metadata lock, so concurrent writers (retries of different jobs, collections) each keep
    their own entry; ``mutate`` receives the current content and edits it in place."""
    with _file_lock(run_json_lock_path(run_dir)):
        meta = json.loads((run_dir / "run.json").read_text())
        mutate(meta)
        write_run_json(run_dir, meta)
    return meta


def finish_attempt(run_id: str, run_dir: Path, d: Path, key: str, record, attempt_id: str | None = None) -> bool:
    """Record one marked attempt in the ledger and remove its marker, exactly once.  Under the attempt's finish lock the marker is read again:
    gone (another process finished it) or already in the ledger by ``attempt_id`` means nothing is appended.  ``record(m)`` appends the event.
    With ``attempt_id`` (the submitter's own attempt) the finish is bound to that attempt: a marker that names a different attempt belongs to a
    later submit in flight, so it is left in place and this attempt is recorded (once) from the submitter's own data.
    Returns whether this call recorded it."""
    with _file_lock(finish_lock_path(run_dir, key)):
        try:
            m = json.loads((d / UNRECORDED_NAME).read_text())
        except FileNotFoundError:
            return False
        except (OSError, json.JSONDecodeError):
            raise OSError("unreadable marker")
        mine = attempt_id is None or m.get("attempt_id") == attempt_id
        subject = m if mine else {"attempt_id": attempt_id}
        recorded = False
        if not _attempt_recorded(run_id, subject):
            record(m)
            recorded = True
        if mine:
            (d / UNRECORDED_NAME).unlink(missing_ok=True)
        return recorded


def answer_mark(run_dir: Path, d: Path, key: str, attempt_id: str, write) -> None:
    """Rewrite this attempt's marker with the fleet's answer, only while the marker is still this attempt's: under the finish lock, a marker
    that is gone (finished by recovery) or names a later attempt is never recreated or overwritten.  ``write()`` publishes the new marker."""
    with _file_lock(finish_lock_path(run_dir, key)):
        try:
            m = json.loads((d / UNRECORDED_NAME).read_text())
        except FileNotFoundError:
            return
        except (OSError, json.JSONDecodeError):
            m = {"attempt_id": attempt_id}  # unreadable: this attempt's own half-written mark; the answer replaces it
        if m.get("attempt_id") == attempt_id:
            write()


def reservation_lock_path(run_dir: Path, key: str) -> Path:
    """The lock a retry holds while it decides a job is still to be launched and marks the attempt in flight."""
    return run_dir / ".launch-locks" / (key.replace("/", "__") + ".lock")


def ledger_read(run_id: str) -> list[dict]:
    """A run's ledger events in file order (oldest first); ``[]`` when there is none.  A damaged line refuses."""
    p = ledger_path(run_id)
    if not p.is_file():
        return []
    out = []
    with _ledger_lock, _file_lock(BUILD / ".ledger-locks" / f"{run_id}.lock"):  # never a half-written line: appends hold the same locks
        raw = p.read_bytes()
    off, tail = _unterminated_tail(raw)
    try:
        json.loads(tail) if tail else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        raw = raw[:off]  # an append a short write cut off: never an event (the next append cuts it away); every line before it is read as written
    text = raw.decode()
    for i, ln in enumerate(text.splitlines(), 1):
        if not ln.strip():
            continue
        try:
            row = json.loads(ln)
        except json.JSONDecodeError as err:
            raise SystemExit(f"{p}: line {i} is not JSON ({err}) -- refusing a damaged launch ledger") from err
        if not isinstance(row, dict) or not {"seq", "event", "tag", "job", "fleet_job_id"} <= set(row):
            raise SystemExit(f"{p}: line {i} is not a launch-ledger event -- refusing a damaged launch ledger")
        out.append(row)
    return out


def _envelope_code(message) -> str | None:
    """The error code of a retained klt error envelope: the whole envelope when the message parses as one, else the *last*
    ``"code": "..."`` field of its (possibly truncated) text, which klt prints after the message.  A code merely mentioned in
    prose (``earlier batch_no_capacity ...``) is not a field and is never read."""
    doc = sim_common._json_document(str(message or ""))
    if isinstance(doc, dict) and isinstance(doc.get("error"), dict):
        return _refusal_code(doc["error"])
    found = re.findall(r'"code"\s*:\s*"([^"\\]+)"', str(message or ""))
    return found[-1] if found else None


def refusal_definitive(refusal: dict) -> bool:
    """Whether a ledger refusal turned the submit away before any job existed.  The stored flag decides; an event written before
    the flag existed is definitive only when its own evidence -- its code, or the code field of the retained envelope -- names a
    pre-launch refusal.  Ambiguous evidence stays uncertain."""
    if "definitive" in refusal:
        return refusal["definitive"] is True
    return (refusal.get("code") or _envelope_code(refusal.get("message"))) in REFUSED_BEFORE_LAUNCH


_EPOCH = datetime.min.replace(tzinfo=timezone.utc)
# the states a fleet job's index entry can show once the job can no longer change: an adopted upload in any other state (running,
# queued, or unreported) may still produce a report, so it is not history
TERMINAL_FLEET_STATES = frozenset({"done", "failed", "timeout", "interrupted", "cancelled", "canceled", "error"})


def launch_time(e: dict) -> datetime | None:
    """When a ``launched`` or ``adopted`` event's fleet job began, as an aware datetime: the fleet's own upload time (``launched_at``), else
    for a launch this client made the time it was recorded.  None for an adoption with no usable upload time: its order against the
    other launches is unknown.  Adoption and the ledger both order launches with this, never by comparing the timestamp strings
    (``2026-12-20T08:27:05Z`` and ``2026-12-20T10:27:00+02:00`` sort the wrong way round as text)."""
    t = _parse_utc(e.get("launched_at"))
    if t is None and e.get("event") != "adopted":
        t = _parse_utc(e.get("at_utc"))
    return t


def launch_order_key(e: dict) -> tuple:
    """Oldest launch first.  An unorderable adoption sorts before every dated launch (it cannot be shown to be the newer one), and among
    unorderable ones the earlier-recorded wins, as adoption leaves the first one's receipt in place."""
    t = launch_time(e)
    return (t or _EPOCH, e["seq"] if t else -e["seq"])


def disposition_event(events: list | None) -> dict | None:
    """The ``collected`` event that carries a fleet job's last supported disposition: the latest one that names a state.  An attach that
    yielded no fleet state (a failed reattach: nonzero exit, empty answer) stays in the history but never erases an earlier supported state."""
    evs = events or []
    return next((e for e in reversed(evs) if e.get("state")), evs[-1] if evs else None)


def ledger_jobs(run_id: str) -> dict:
    """Fold a run's ledger into one row per declared job (keyed ``<tag>/<job>``).

    Each row keeps every event of a kind and derives the job's standing: ``launches`` (``launched`` and
    ``adopted`` events, oldest launch first by the fleet's own launch time), ``refused``, ``collected``
    (by fleet job id), ``abandoned`` (by fleet job id), ``fleet_job_id`` (the current launch: None once
    abandoned), ``pending`` (launched, not collected, not abandoned: a retry must not launch it twice),
    ``interrupted`` (the current launch ended by Spot reclamation, with the ``basis`` that says so) and
    ``receipt_event`` (the event a restored ``job.json`` is written from).
    """
    out: dict = {}
    for e in ledger_read(run_id):
        s = out.setdefault(ledger_key(e["tag"], e.get("job")), {"key": ledger_key(e["tag"], e.get("job")), "tag": e["tag"], "job": e.get("job"), "events": []})
        s["events"].append({"seq": e["seq"], "at_utc": e["at_utc"], "event": e["event"], "fleet_job_id": e.get("fleet_job_id")})
        if e["event"] == "collected":
            s.setdefault("collected", {}).setdefault(e.get("fleet_job_id"), []).append(e)
        elif e["event"] == "abandoned":
            s.setdefault("abandoned", {})[e.get("fleet_job_id")] = e
        else:
            s.setdefault(e["event"], []).append(e)
    for s in out.values():
        s["launches"] = sorted([*s.get("launched", []), *s.get("adopted", [])], key=launch_order_key)
        cur = s["launches"][-1] if s["launches"] else None
        fid = cur.get("fleet_job_id") if cur else None
        s["abandoned_current"] = False
        if fid in s.get("abandoned", {}):
            cur, fid = None, None
            s["abandoned_current"] = True
        s["fleet_job_id"] = fid
        # a blocking launch carries the fleet's final state it was answered with (``collect.state``).  A Spot-reclaimed job it names is
        # already collected on that word: the same per-job state a later ``collected`` event gives restore, retry and adoption, so the
        # job is neither pending (a capacity-refused retry may proceed) nor an active job an adoption must refuse to sit beside
        # the disposition is derived per fleet ID, for every blocking launch the ledger holds (not only the current one): an earlier
        # launch answered ``interrupted`` stays collected once a replacement is current
        for l in s["launches"]:
            lf = l.get("fleet_job_id")
            if (lf and not any(e.get("state") for e in s.get("collected", {}).get(lf, [])) and l.get("submit_mode") == "blocking"
                    and (l.get("collect") or {}).get("state") == "interrupted"):
                # ahead of any later attach that named no state: that attach stays in the history and does not erase the interruption
                s.setdefault("collected", {}).setdefault(lf, []).insert(0, {"event": "collected", "seq": l["seq"], "at_utc": l["at_utc"], "tag": l["tag"], "job": l.get("job"),
                                                      "fleet_job_id": lf, "state": "interrupted", "report_status": l["collect"].get("report_status"),
                                                      "basis": REPORT_BASIS, "derived_from_launch": True})
        # a fleet job is accounted for by a collection only when that attach yielded a state or a report; a failed attach (nonzero exit, empty
        # answer) stays in ``collected`` as history but leaves the job outstanding until a usable report, a terminal disposition or an abandonment
        s["closed"] = {f for f, evs in s.get("collected", {}).items() if any((e.get("state") or e.get("report_status") is not None) and not e.get("poll_timeout") for e in evs)}
        s["pending"] = bool(fid) and fid not in s["closed"]
        last = [e for e in [*s["launches"], *s.get("refused", [])]]
        s["receipt_event"] = cur if cur else (max(last, key=lambda e: e["seq"]) if last else None)
        # a launch that is already collected needs no receipt of its own: a refusal recorded AFTER it is the later attempt (a retry
        # the fleet turned away) and its receipt is the one that belongs in the working directory, never the collected launch's
        if s["abandoned_current"]:
            # the abandoned job's receipt is history kept in the ledger: no restore rebuilds it as the job's receipt (a later refusal's still may)
            later = [e for e in s.get("refused", []) if e["seq"] > max((l["seq"] for l in s["launches"]), default=0)]
            s["receipt_event"] = max(later, key=lambda e: e["seq"]) if later else None
        elif cur and not s["pending"]:
            later = [e for e in s.get("refused", []) if e["seq"] > cur["seq"]]
            if later:
                s["receipt_event"] = max(later, key=lambda e: e["seq"])
        # the refusals that FOLLOWED the accepted launch, by the order of the attempts in the ledger (the order the receipt above goes by):
        # those recorded after the current launch, after every launch once the current one is abandoned, and all of them while nothing was
        # accepted.  A refusal an accepted retry got past stays in ``refused`` as history; it is not the job's last word, and a record must
        # not read the accepted job's later end (a Spot reclamation) as a failed submission because of it
        since = cur["seq"] if cur else max((l["seq"] for l in s["launches"]), default=0)
        s["refused_since_launch"] = [e for e in s.get("refused", []) if e["seq"] > since]
        # a refusal (either submit mode) that is not definitive (no job id, no pre-launch refusal code) leaves acceptance unknown: the fleet
        # may hold the job, so a retry from any host could launch it twice.  Each attempt is judged alone: a definitive refusal or a
        # launch of a LATER attempt says nothing about this one (both leave a null or another fleet id).  Only evidence about the
        # fleet's own jobs settles it: an adoption of a fleet job, or the abandonment of one the ledger had not yet seen when the
        # refusal was recorded AND whose upload time shows it was submitted by this attempt (the lost launch's own job).  Abandoning a job launched BEFORE the refusal -- the attempt it retried --
        # is that attempt's disposition and says nothing about the lost one.  An event written before the flag existed reads as
        # definitive when its own evidence names a pre-launch refusal.
        def settled(r: dict) -> bool:
            before = {e.get("fleet_job_id") for e in s["launches"] if e["seq"] < r["seq"]}
            # a resolution (an adoption or an abandonment of a fleet job the ledger had not seen when the refusal was recorded) settles the
            # lost attempt only when that job's own upload time (``launched_at``, from the uploaded-inputs index) falls inside the attempt:
            # no earlier than it began and no later than the refusal that recorded the lost response.  The inputs establish a job's deck
            # and corners, not which submission it answers, so an older matching upload, a later one, or one with no upload time leaves
            # the attempt pending
            began = _parse_utc(r.get("attempt_started_utc")) or max(
                filter(None, (_parse_utc(e["at_utc"]) for e in s["events"] if e["seq"] < r["seq"])), default=None)
            ended = _parse_utc(r.get("at_utc"))
            disposed = {e.get("fleet_job_id") for e in [*s.get("adopted", []), *s.get("abandoned", {}).values()]}
            # a link withdrawn afterwards (``attempt_unbound`` naming this attempt and that fleet job: the evidence did not tie the job to the
            # attempt) settles nothing; a link recorded after the withdrawal is a new one and is judged on its own
            withdrawn = [w for w in s.get(UNBOUND_EVENT, []) if w.get("attempt_seq") == r["seq"]]
            # a link appended after the disposition (``attempt_bound``) counts only for a fleet job the ledger holds a disposition of
            for e in [*s.get("adopted", []), *s.get("abandoned", {}).values(), *(b for b in s.get("attempt_bound", []) if b.get("fleet_job_id") in disposed)]:
                up = _parse_utc(e.get("launched_at"))
                # the upload time only EXCLUDES a job (a time window cannot tell this attempt's upload from a concurrent run's identical one);
                # settling needs the disposition itself to name this attempt and give its evidence (``adopt --lost-attempt SEQ --attempt-evidence``)
                if (e["seq"] > r["seq"] and e.get("attempt_seq") == r["seq"] and str(e.get("attempt_evidence") or "").strip()
                        and e.get("fleet_job_id") not in before and up is not None
                        and (began is None or up >= began) and (ended is None or up <= ended)
                        and not any(w["seq"] > e["seq"] and w.get("fleet_job_id") == e.get("fleet_job_id") for w in withdrawn)):
                    return True
            return False
        s["unresolved_attempts"] = [e for e in s.get("refused", []) if not refusal_definitive(e.get("refusal") or {}) and not settled(e)]
        s["uncertain"] = bool(s["unresolved_attempts"])
        # the lost submits recorded AFTER the current launch (every one while nothing is launched): such an attempt may own the job directory.
        # One recorded before the current launch (its link was withdrawn after the replacement was launched) still holds the job against a
        # further launch, but the directory and the stored grade are the later launch's
        s["uncertain_since_launch"] = any(e["seq"] > since for e in s["unresolved_attempts"])
        # the current launch ended by Spot reclamation: `basis` says whether a report (every corner
        # batch_job_interrupted, after --reattach) or only the fleet's status (collect's job_status probe) records it
        col = disposition_event(s.get("collected", {}).get(fid)) if fid else None
        s["interrupted"] = {"fleet_job_id": fid, "basis": col.get("basis")} if (col or {}).get("state") == "interrupted" else None
    return out


def ledger_summary(run_id: str) -> dict | None:
    """The launch ledger of a run as a record cites it: path, digest, counts and one standing per declared job.  None without a ledger."""
    p = ledger_path(run_id)
    if not p.is_file():
        return None
    events = ledger_read(run_id)
    jobs = ledger_jobs(run_id)

    def standing(s: dict) -> dict:
        cur = s["launches"][-1] if s["launches"] else None
        col = disposition_event(s.get("collected", {}).get(s["fleet_job_id"])) if s["fleet_job_id"] else None
        return {"tag": s["tag"], "job": s["job"], "fleet_job_id": s["fleet_job_id"], "launch_event": cur["event"] if cur else None,
                "launched_at": cur.get("launched_at") if cur else None, "launch_source_sha": (cur.get("source") or {}).get("sha") if cur else None,
                "launch_host": cur.get("host") if cur else None, "collected_at": col["at_utc"] if col else None, "collected_state": (col or {}).get("state"),
                "interrupted": s["interrupted"], "pending": s["pending"], "uncertain": s["uncertain"], "n_launches": len(s["launches"]), "n_refused": len(s.get("refused", [])),
                "n_refused_since_launch": len(s["refused_since_launch"]), "abandoned": sorted(s.get("abandoned", {})), "last_event": s["events"][-1]["event"]}

    def refusal(e: dict) -> dict:
        r = e.get("refusal") or {}
        return {"at_utc": e["at_utc"], "tag": e["tag"], "job": e.get("job"), "code": r.get("code"), "message": (r.get("message") or "")[:200], "status": e.get("status")}

    def unresolved(s: dict, r: dict) -> dict:
        """One lost submit no record ties to a fleet job: the attempt, each withdrawn link, and the launch recorded after it (whose report and
        grade are that launch's own, whatever became of the lost attempt)."""
        later = [l for l in s["launches"] if l["seq"] > r["seq"]]
        return {"tag": s["tag"], "job": s["job"], "attempt_seq": r["seq"], "at_utc": r["at_utc"], "attempt_started_utc": r.get("attempt_started_utc"),
                "message": ((r.get("refusal") or {}).get("message") or "")[:200],
                "withdrawn_links": [{"seq": w["seq"], "at_utc": w["at_utc"], "fleet_job_id": w.get("fleet_job_id"), "withdraws_seq": w.get("withdraws_seq"),
                                     "reason": w.get("reason"), "observed": w.get("observed")}
                                    for w in s.get(UNBOUND_EVENT, []) if w.get("attempt_seq") == r["seq"]],
                "later_launches": [{"seq": l["seq"], "fleet_job_id": l.get("fleet_job_id")} for l in later]}
    return {"path": _rel(p), "sha256": sim_common.file_sha256(p), "events": len(events),
            "event_counts": {k: sum(1 for e in events if e["event"] == k) for k in sorted({e["event"] for e in events})},
            "jobs": {k: standing(s) for k, s in sorted(jobs.items())},
            "refusals": [refusal(e) for e in events if e["event"] == "refused"],
            "abandoned": [{"tag": e["tag"], "job": e.get("job"), "fleet_job_id": e.get("fleet_job_id"), "reason": e.get("reason"), "at_utc": e["at_utc"]}
                          for e in events if e["event"] == "abandoned"],
            "pending": [k for k, s in sorted(jobs.items()) if s["pending"]],
            "unresolved_attempts": [unresolved(s, r) for _, s in sorted(jobs.items()) for r in s["unresolved_attempts"]]}


def _receipt_body(d: Path, name: str) -> dict | None:
    # the tolerant parse (``launch_receipt``'s): a client notice ahead of the JSON receipt is still the receipt
    body = sim_common._json_document((d / name).read_text()) if (d / name).is_file() else None
    return body if isinstance(body, dict) else None


def ledger_launch(run_id: str, req: dict, job: dict, run_dir: Path, variant_key: str | None, capacity_wait_s: float, res: dict, gi: dict,
                  submit_only: bool, deck_source: dict | None = None, attempt_started_utc: str | None = None,
                  attempt_id: str | None = None, answer_kept: bool = True) -> dict:
    """Record one submit as the ledger event it is: ``launched`` (fleet job id, receipt) or ``refused`` (no job id).

    ``answer_kept`` False: the attempt's answer was never recorded (a replayed in-flight mark), so a receipt on disk may hold only part of it
    (a write that failed after the file was opened leaves an empty receipt beside a surviving error envelope).  A refusal read from such a
    receipt is never definitive: acceptance stays unknown and the job pending, since a retry could launch a second paid job."""
    d = job_dir(run_dir, req, job)
    body = _receipt_body(d, "job.json" if submit_only else "report.json")
    remote = ((body or {}).get("environment") or {}).get("remote") or {}
    fleet = res.get("job_id") or remote.get("job_id") or ((body or {}).get("job_id") if submit_only else None)
    err = (body or {}).get("error") or {}
    request = _receipt_body(d, "request.json") or {}
    stderr = (d / "klt.stderr").read_text()[-300:] if (d / "klt.stderr").is_file() else ""
    ev = {"event": "launched" if fleet else "refused", "tag": req["tag"], "job": job["job"], "fleet_job_id": fleet, "solver_variant": variant_key,
          "submit_mode": "submit-only" if submit_only else "blocking", "capacity_wait_s": capacity_wait_s, "klt_exit": res.get("exit"), "status": res.get("status"),
          "source": {k: gi.get(k) for k in ("sha", "sha_full", "branch", "dirty", "pushed_to_remote")}, "klt_client": sim_common.klt_version(),
          "netlist_sha256": sim_common.file_sha256(d / "netlist.spice"), "request_sha256": sim_common.file_sha256(d / "request.json"),
          "waveform_max_bytes": (request.get("options") or {}).get("waveform_max_bytes"), "launched_at": (body or {}).get("launched_at"),
          "receipt": body if (submit_only and body) else None,
          # `definitive`: the fleet turned the submit away before any job existed, by the fleet's own evidence (a pre-launch refusal code), in
          # either submit mode.  A refusal that is not definitive leaves acceptance unknown and keeps its job pending across hosts
          # (ledger_jobs' `uncertain`), so a restore cannot retry it.
          "refusal": None if fleet else {"code": err.get("code"), "message": str(err.get("message") or stderr)[:300],
                                         "definitive": answer_kept and refusal_from_answer(d, res, submit_only)},
          # a blocking run whose poll budget ran out holds the fleet's LAST OBSERVED state, not a disposition: it is kept as ``observed_state``
          # (never ``state``), so the job stays outstanding and no retry can launch a second one beside it
          "collect": None if submit_only else {"state": None if sim_common.body_poll_timeout(body) else report_state(d / "report.json", remote),
                                               **({"poll_timeout": True, "observed_state": remote.get("state")} if sim_common.body_poll_timeout(body) else {}),
                                               "elapsed_seconds": remote.get("elapsed_seconds"), "report_status": (body or {}).get("status")}}
    if deck_source is not None:  # a run netlisted from this tree keeps the event shape every earlier ledger carries
        ev["deck_source"] = deck_source
    if not fleet and attempt_started_utc:  # when this attempt began: only a job uploaded after it can be the lost one
        ev["attempt_started_utc"] = attempt_started_utc
    if attempt_id:  # the attempt's own identity: a replay after an interruption finds its event and records nothing twice
        ev["attempt_id"] = attempt_id
    return ledger_append(run_id, ev)


# A submit's ledger event is written AFTER the fleet answered, so a failed write (full disk, read-only mount) would leave a receipt on disk that
# the ledger does not account for -- and the older ledger would then override it (a lost response read as history, a restore replacing the
# accepted replacement's receipt).  The call's own arguments are therefore kept beside the receipt until the event is recorded: an
# unrecorded receipt holds its job pending, is never replaced by a restore, and is recorded as the event it is on the next reconcile.
UNRECORDED_NAME = "ledger-unrecorded.json"


def unrecorded_mark(d: Path, run_id: str, req: dict, job: dict, variant_key: str | None, capacity_wait_s: float, res: dict | None, gi: dict,
                    submit_only: bool, deck_source: dict | None, attempt_started_utc: str | None, attempt_id: str | None = None) -> None:
    """Keep this submit's call arguments beside the receipt.  Written BEFORE the fleet is called (``res`` None: the attempt is in flight, and
    a failed write stops the submit), then rewritten with the answer; a mark that never got its answer is reconciled as a lost attempt."""
    d.mkdir(parents=True, exist_ok=True)
    text = json.dumps(
        {"run_id": run_id, "tag": req["tag"], "job": job["job"], "variant_key": variant_key, "capacity_wait_s": capacity_wait_s, "res": res, "gi": gi,
         "submit_only": submit_only, "deck_source": deck_source, "attempt_started_utc": attempt_started_utc,
         "in_flight": res is None, "pid": os.getpid(), "host": _host(), "attempt_id": attempt_id}, indent=2, default=str) + "\n"
    # a sibling file replaced atomically: a short write or a failure after truncation leaves the previous COMPLETE marker in place (writing
    # the marker itself could destroy the one record that holds an accepted job pending)
    tmp = d / (UNRECORDED_NAME + ".tmp")
    try:
        tmp.write_text(text)
        os.replace(tmp, d / UNRECORDED_NAME)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


_inflight: set = set()  # job directories this process is submitting right now (their marks are not yet an answer-less attempt)


def _mark_live(d: Path, m: dict) -> bool:
    """Whether an in-flight mark belongs to a submit still running: in this process, or in another live process on this host."""
    if d in _inflight:
        return True
    pid = m.get("pid")
    if m.get("host") != _host() or not isinstance(pid, int) or pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def unrecorded_launches(run_dir: Path) -> list[Path]:
    """The job directories whose last submit is not in the ledger (``unrecorded_mark``), archived attempts excluded."""
    return sorted(p.parent for p in [*run_dir.glob(f"*/{UNRECORDED_NAME}"), *run_dir.glob(f"*/*/{UNRECORDED_NAME}")])


def _attempt_recorded(run_id: str, m: dict) -> bool:
    """Whether the ledger already holds the submit attempt a marker names: one event of the job carrying the marker's ``attempt_id``
    (every event written for an attempt carries it, so a replay after an interruption between the append and the marker's removal
    finds it and records nothing twice).  A marker without an id (written before ids existed) is never matched."""
    aid = m.get("attempt_id")
    return bool(aid) and any(e.get("attempt_id") == aid for e in ledger_read(run_id))


def _names_predecessor(run_id: str, d: Path, m: dict, receipt: Path) -> bool:
    """Whether the only receipt on disk is an earlier launch's, for an attempt that never kept its own answer.

    A marker still in flight (``res`` None) has no job id of its own; the fleet job a receipt names then identifies the attempt that wrote
    it only when no earlier event of this job already records that fleet job.  A report of the ledger's earlier launch (an attach that
    outlived the submit, a restore) is that launch's evidence, never this attempt's answer: this attempt stays an unanswered submission
    (acceptance unknown, the job pending) instead of inheriting the predecessor's job id.  An event carrying this attempt's own id is not
    a predecessor."""
    if (m.get("res") or {}).get("job_id"):
        return False
    body = _receipt_body(d, receipt.name) or {}
    fid = body.get("job_id") or ((body.get("environment") or {}).get("remote") or {}).get("job_id")
    return bool(fid) and any(e.get("fleet_job_id") == fid and e.get("tag") == m.get("tag") and e.get("job") == m.get("job")
                             and e.get("attempt_id") != m.get("attempt_id") for e in ledger_read(run_id))


def reconcile_unrecorded(run_id: str, run_dir: Path) -> list[str]:
    """Record every unrecorded submit of this run directory as the ledger event it is (``ledger_launch`` reads the receipt and the
    refusal evidence from the job directory, which nothing has touched since).  A write that still fails leaves the mark in place, so
    the job stays pending.  Returns the keys recorded."""
    done = []
    for d in unrecorded_launches(run_dir):
        try:
            m = json.loads((d / UNRECORDED_NAME).read_text())
        except (OSError, json.JSONDecodeError):
            continue  # unreadable: it keeps holding the job
        if m.get("run_id") != run_id:
            continue
        began = m.get("attempt_started_utc")
        receipt = next((d / n for n in ("job.json", "report.json") if (d / n).is_file()), None)
        fresh = receipt is not None and (began is None or (_parse_utc(began) is None) or receipt.stat().st_mtime >= _parse_utc(began).timestamp() - 1)
        if fresh and _names_predecessor(run_id, d, m, receipt):
            fresh = False  # a report of an earlier launch of this job, however recently written: not the answer of this attempt
        key = ledger_key(m["tag"], m["job"])
        try:
            if m.get("in_flight") and not fresh:
                if _mark_live(d, m):
                    continue  # still submitting: it holds the job until it answers
                # the fleet's answer never reached the ledger and no receipt of this attempt exists: whether the fleet took the job is unknown.
                # The event keeps the attempt's provenance (source commit, frozen deck source): adoption and a fresh-host restore read both.
                def record(_cur, m=m):  # the observed attempt's own data, never the marker found later under the lock
                    ev = {"event": "refused", "tag": m["tag"], "job": m["job"], "fleet_job_id": None, "solver_variant": m.get("variant_key"),
                          "submit_mode": "submit-only" if m.get("submit_only") else "blocking", "capacity_wait_s": m.get("capacity_wait_s") or 0,
                          "source": {k: (m.get("gi") or {}).get(k) for k in ("sha", "sha_full", "branch", "dirty", "pushed_to_remote")},
                          "klt_client": sim_common.klt_version(),
                          "refusal": {"code": None, "message": "no answer was recorded for this submit attempt (interrupted before the fleet's response was kept)",
                                      "definitive": False},
                          "attempt_started_utc": began, "attempt_id": m.get("attempt_id"), "status": None}
                    if m.get("deck_source") is not None:
                        ev["deck_source"] = m["deck_source"]
                    ledger_append(run_id, ev)
            else:
                if m.get("in_flight") and _mark_live(d, m):
                    continue
                def record(_cur, m=m):
                    ledger_launch(run_id, {"tag": m["tag"]}, {"job": m["job"]}, run_dir, m.get("variant_key"), m.get("capacity_wait_s") or 0, m.get("res") or {},
                                  m.get("gi") or {}, bool(m.get("submit_only")), m.get("deck_source"), m.get("attempt_started_utc"), m.get("attempt_id"),
                                  answer_kept=not (m.get("in_flight") and m.get("res") is None))
            # one finish per attempt: under the attempt's finish lock the marker is read again, so a submitter that recorded it meanwhile
            # (or a second recovery) leaves nothing to append twice
            # bound to the attempt observed above: a marker naming a different attempt once the lock is held is a later submit (in flight or
            # finished); it is left alone and evaluated afresh by the next pass, never classified with this attempt's decision
            finish_attempt(run_id, run_dir, d, key, record, attempt_id=m.get("attempt_id") or None)
        except OSError:
            continue
        done.append(str(d.relative_to(run_dir)))
    return done


def ledger_collected(run_id: str, req: dict, job: dict, d: Path, res: dict, from_disk: bool = False) -> dict:
    """Record one attach: the report's fleet state, whether its deck is the one on disk, and whether it ran this job's corners.

    ``from_disk`` marks an entry written from the report an earlier attach left in the job directory (``record_report_on_disk``): the
    same fields from the same bytes, with ``recorded_from_disk`` true so the ledger says no attach of this command produced it."""
    # the report this attach produced: a report that arrived after a later submit took the directory was kept elsewhere (``report_path``) and
    # ``d/report.json`` is that later submit's own
    rpath = Path(res["report_path"]) if res.get("report_path") else d / "report.json"
    # the body the attach itself received, when it carries one (the empty string included): ``d/report.json`` is re-read after the job's
    # reservation was released, and a retry that archived it (then was refused for capacity) leaves an empty path, which would record this
    # collection as ``state=None`` and lose the interruption that makes the job eligible for retry.  Without a body the report is read once
    # and every field, the interruption included, comes from that one text: a retry that replaces the report between two reads cannot put
    # its own interruption on this job's entry (#846)
    if res.get("report_text") is not None:
        text = res["report_text"]
    else:
        try:
            text = rpath.read_text()
        except OSError:
            text = ""  # no report to read: recorded like an attach that received none
    found = sim_common._json_document_text(text)
    rep = found[0] if found and isinstance(found[0], dict) else {}
    remote = (rep.get("environment") or {}).get("remote") or {}
    mine = {corner_id(*c) for c in job["corners"]}
    try:
        got = {corner_id(c["process"], c["temperature_c"], c["supply_v"]["vset"]) for c in rep.get("corners") or []}
    except (TypeError, KeyError):
        got = set()
    poll_timeout = sim_common.body_poll_timeout(rep)
    unrun = poll_timeout or sim_common.body_corners_interrupted(rep)  # klt's own entries per declared corner: no runner result to compare
    # a poll timeout names the last state klt observed, not a disposition: kept as ``observed_state`` and never as ``state``.  A plain JSON
    # report is the document a strict reader of ``report.json`` finds, so its interruption is decided as that reader decides it
    # (``report_dict_interrupted``); a legacy file with a client notice ahead of the document is found by no strict reader, and its state is
    # the one it names
    plain = found is not None and found[1] == text
    state = None if poll_timeout else ("interrupted" if plain and sim_common.report_dict_interrupted(rep) else remote.get("state"))
    sub = sim_common.file_sha256(d / "netlist.spice")
    reported = (rep.get("environment") or {}).get("netlist_sha256")
    return ledger_append(run_id, {"event": "collected", "tag": req["tag"], "job": job["job"], "fleet_job_id": res.get("job_id"), "klt_exit": res.get("exit"),
                                  "status": res.get("status"), "state": state,
                                  **({"poll_timeout": True, "observed_state": remote.get("state")} if poll_timeout else {}),
                                  "elapsed_seconds": remote.get("elapsed_seconds"), "report_status": rep.get("status"), "netlist_sha256": sub, "report_netlist_sha256": reported,
                                  # a comparison needs the runner's evidence: a poll timeout carries only the client's polling diagnostics (its "corners" are
                                  # polling entries, and it holds no digest), so both comparisons stay unknown (None), never a False mismatch
                                  "netlist_matches_report": None if unrun or reported is None else (sub is not None and sub == reported),
                                  "corners_match": None if unrun or not got else (got == mine), "basis": REPORT_BASIS,
                                  **({"recorded_from_disk": True} if from_disk else {})})


#: How a ``collected`` event learned the job's state: from the report klt attached, or from the fleet's own
#: ``status.json`` (``klt sim --job-status``) for a Spot-reclaimed job that never produced one.
REPORT_BASIS = "report"
JOB_STATUS_BASIS = "klt sim --job-status (the fleet reports the job interrupted; no report exists: the job never completed)"


def ledger_interrupted(run_id: str, req: dict, job: dict, d: Path, job_id: str, status: dict) -> dict:
    """Record a Spot-reclaimed launch as collected on the fleet's own word: its ``status.json``, read by ``job_status``.

    The job produced no report and never will, so there is nothing to grade; an attach would only poll until
    klt's ``batch.interrupted_grace_s`` runs out and then print what the status already says.  The event keeps the
    status fields and the digest of the deck that was launched, and says it has no report (``basis``).
    """
    return ledger_append(run_id, {"event": "collected", "tag": req["tag"], "job": job["job"], "fleet_job_id": job_id, "klt_exit": None,
                                  "status": "interrupted", "state": status.get("state"), "elapsed_seconds": status.get("elapsed_seconds"), "report_status": None,
                                  "netlist_sha256": sim_common.file_sha256(d / "netlist.spice"), "report_netlist_sha256": None,
                                  "netlist_matches_report": None, "corners_match": None, "basis": JOB_STATUS_BASIS,
                                  "fleet_status": {k: status.get(k) for k in ("job_id", "state", "terminal", "known_state", "detail", "started_at", "updated_at",
                                                                              "elapsed_seconds", "stale", "stale_seconds")}})


def interrupted_past_grace(status: dict, request: dict) -> bool:
    """A fleet status that says ``interrupted`` and has not changed for longer than klt's interrupted grace.

    klt keeps an attach polling a reclaimed job for ``batch.interrupted_grace_s`` (its default, 1800 s) in case the
    fleet's reconcile relaunches it; past that window klt itself resubmits the job under a new id.  The age is
    taken from the status's own ``updated_at`` (``stale_seconds`` when that does not parse).
    """
    if status.get("state") != "interrupted":
        return False
    try:
        seen = datetime.strptime(status["updated_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - seen).total_seconds()
    except (KeyError, TypeError, ValueError):
        age = status.get("stale_seconds")
    grace = (request.get("batch") or {}).get("interrupted_grace_s")
    grace = grace if isinstance(grace, (int, float)) and not isinstance(grace, bool) else 1800.0
    return isinstance(age, (int, float)) and not isinstance(age, bool) and age >= grace


def fleet_job_finished(info: dict, request: dict) -> bool:
    """Whether a fleet index entry shows a job that can no longer produce a report.  ``interrupted`` is final only past klt's interrupted
    grace (``interrupted_past_grace``): inside that window the fleet may still restart the job, so it is not finished.  An entry with
    no usable age is not finished either."""
    state = (info or {}).get("state")
    if state not in TERMINAL_FLEET_STATES:
        return False
    return state != "interrupted" or interrupted_past_grace(info, request)


report_interrupted = sim_common.report_interrupted  # shared with the glitch driver


def report_state(rp: Path, remote: dict) -> str | None:
    """The fleet state a report records for its job: ``environment.remote.state``, or ``interrupted`` when the report itself says the job was
    reclaimed (``report_interrupted``: every corner carries ``batch_job_interrupted``) though it names no top-level state.  The ledger keeps
    the same word the retry decision reads from the report, so the interruption survives the report being archived by a refused retry."""
    return "interrupted" if report_interrupted(rp) else remote.get("state")


def retry_decision(run_id: str, run_dir: Path, req: dict, job: dict, standing: dict) -> tuple[str, object]:
    """What ``run --retry-failed`` does with one declared job: ``("retry", reclaimed)`` (submitted again; ``reclaimed`` says its last launch was
    Spot-reclaimed), ``("kept", why)`` (a fleet job already collected before whose report is gone: attached again, never launched twice) or
    ``("done", None)`` (a usable report: nothing to submit)."""
    key = ledger_key(req["tag"], job["job"])
    s = standing.get(key) or {}
    rp = job_dir(run_dir, req, job) / "report.json"
    if s.get("pending") and s.get("fleet_job_id") and sim_common.report_poll_timeout(rp) and not report_of_other_job(rp, s["fleet_job_id"]):
        return "kept", f"{key}: fleet job {s['fleet_job_id']} is still outstanding (its last attach timed out polling; no final result, terminal disposition or abandonment is recorded)"
    if (s.get("interrupted") or {}).get("basis") == JOB_STATUS_BASIS:
        return "retry", True
    if (report_interrupted(rp) and not report_of_other_job(rp, s.get("fleet_job_id"))) or s.get("interrupted"):
        # the current launch ended by Spot reclamation (its report may already be archived by a retry the fleet then refused)
        return "retry", True
    if not sim_common.report_usable(rp) or sim_common.report_poll_timeout(rp):
        # a polling timeout is a diagnostic of an attach, never a result: once the job it polled is no longer outstanding (abandoned, or
        # replaced) it is exactly as good as no report, so the job is submitted again (the outstanding case is ``kept`` above)
        if s.get("fleet_job_id") in s.get("closed", set()):
            return "kept", f"{key}: fleet job {s['fleet_job_id']} was collected before but holds no usable report here"
        return "retry", False
    return "done", None


def job_held(run_id: str, run_dir: Path, req: dict, job: dict, standing: dict) -> bool:
    """Whether another attempt holds this one job right now: a submit marked in flight (or answered and not yet in the ledger) beside its receipt,
    or a ledger launch not yet collected (and not the report of that very job), or an unresolved lost submit.  The job-scoped part of
    ``pending_launches``, cheap and safe beside the sibling launches of this process (it records and removes nothing)."""
    s = standing.get(ledger_key(req["tag"], job["job"])) or {}
    d = job_dir(run_dir, req, job)
    if (d / UNRECORDED_NAME).is_file():
        return True
    return bool(s.get("uncertain")) or (bool(s.get("pending")) and not report_of_job(d / "report.json", s.get("fleet_job_id")))


def persist_report_interruption(run_id: str, run_dir: Path, req: dict, job: dict) -> dict | None:
    """Before a retry archives the report of a launch the ledger does not yet record as Spot-reclaimed (a ``launched`` blocking event or a
    ``collected`` event written before the interruption was kept), append the interruption the report states as a ``collected`` event of that
    launch, so a capacity refusal of the retry cannot lose it.  Nothing is written when the ledger already holds it or the report does not say so."""
    s = ledger_jobs(run_id).get(ledger_key(req["tag"], job["job"])) or {}
    fid = s.get("fleet_job_id")
    d = job_dir(run_dir, req, job)
    rp = d / "report.json"
    if not fid or s.get("interrupted") or not report_interrupted(rp) or report_of_other_job(rp, fid) or sim_common.report_poll_timeout(rp):
        return None
    return ledger_collected(run_id, req, job, d, {"job_id": fid, "exit": None, "status": "interrupted"})


def declared_requests(man: dict, variant_key: str | None) -> list[dict]:
    """Every declared request the variant may run: the whole matrix, or the predeclared rerun set for the rerun variant."""
    reqs = plan_requests(man)
    if variant_key != "default" and (man.get("tightened_rerun") or {}).get("variant") == variant_key:
        allowed = set(selected_rerun_tags(man))
        reqs = [r for r in reqs if r["tag"] in allowed]
    return reqs


def declared_units(man: dict, variant_key: str | None) -> dict:
    """``(tag, job id) -> (request, job)`` for every declared job the variant may run."""
    return {(r["tag"], j["job"]): (r, j) for r in declared_requests(man, variant_key) for j in plan_jobs(man, r)}


def restore_needed(run_id: str, run_dir: Path, man: dict, variant_key: str | None) -> list[tuple]:
    """The ledger's jobs with no directory here yet, or whose receipt is an earlier attempt's (``stale_receipt``):
    ``[(key, req, job, event), ...]``.  A directory holding the current launch's receipt or report is never rebuilt."""
    declared = declared_units(man, variant_key)
    out = []
    for key, s in sorted(ledger_jobs(run_id).items()):
        ev = s.get("receipt_event")
        if ev is None or (ev["event"] == "refused" and ev.get("receipt") is None):
            continue  # nothing to attach to and no refusal receipt to keep: a blocking submit left nothing to restore
        if (s.get("interrupted") or {}).get("basis") == JOB_STATUS_BASIS:
            continue  # a Spot-reclaimed launch recorded from the fleet's status: no report exists or will arrive, so there is nothing to attach to
        if (s["tag"], s["job"]) not in declared:
            raise SystemExit(f"launch ledger {ledger_path(run_id).name} names {key}, which the manifest does not declare -- refusing")
        req, job = declared[(s["tag"], s["job"])]
        d = job_dir(run_dir, req, job)
        if (d / UNRECORDED_NAME).is_file():
            continue  # this directory's receipt is a submit the ledger does not hold yet: the older ledger never replaces it
        if not ((d / "job.json").is_file() or (d / "report.json").is_file()) or stale_receipt(d, s):
            out.append((key, req, job, ev))
        elif s["pending"] and ev["event"] in LAUNCH_EVENTS and not (d / "job.json").is_file() and not report_of_job(d / "report.json", s["fleet_job_id"]):
            # a blocking answer that named the job but held no usable report (no corners): the job still needs collecting and there is no receipt
            # to attach with.  The answer is archived as the attempt it was and the ledger's receipt written beside the regenerated inputs
            out.append((key, req, job, ev))
    return out


def stale_receipt(d: Path, s: dict) -> bool:
    """A job directory whose ``job.json`` is an earlier attempt's: it names no fleet job (a refused or lost submit) or another one,
    while the ledger's current launch of the job names a fleet job whose report is not here -- whether that launch is still pending or
    another host already collected it.  Its receipt (and the earlier attempt's report beside it) hides the current fleet job from
    ``collect`` and from the retry decision, so the restore archives the earlier attempt and writes the ledger's receipt."""
    fid, ev = s.get("fleet_job_id"), s.get("receipt_event")
    if not fid or ev is None or ev["event"] not in LAUNCH_EVENTS or report_of_job(d / "report.json", fid):
        return False  # a collected launch whose later retry was refused or lost leaves that later attempt's receipt where it is
    if not (d / "job.json").is_file():
        # no receipt at all: a blocking submit leaves none, so what is here is that attempt's own answer (empty, or a generic failure) beside
        # the fleet job an adoption (or another host's restore) has since recorded -- not the current job's report
        return report_of_earlier_attempt(d / "report.json", fid)
    return (_receipt_body(d, "job.json") or {}).get("job_id") != fid


def restore_apply(run_id: str, run_dir: Path, man: dict, variant_key: str, head: str, plan: list[tuple]) -> dict:
    """Rebuild the job directories ``restore_needed`` listed, then ``run.json`` when missing.

    The deck and request are regenerated from the manifest (a frozen deck from its committed snapshot) and must
    hash to the digests the ledger recorded at launch (a deck the manifest no longer reproduces refuses); the
    receipt klt printed at launch is written back as ``job.json``.  ``run.json`` is created from the ledger's earliest launch: its source commit, the variant,
    the declared split.  Nothing is launched.
    """
    built = []
    for key, req, job, ev in plan:  # every deck and request is regenerated and verified before anything is written
        netlist = deck_of(ev.get("deck_source"), head, req, man, variant_key)
        request = _json_text(build_job_request(job, req, man, "batch", ev.get("capacity_wait_s") or 0, ev.get("waveform_max_bytes")))
        for name, text, sha in (("netlist.spice", netlist, ev.get("netlist_sha256")), ("request.json", request, ev.get("request_sha256"))):
            if sha and _sha(text) != sha:
                raise SystemExit(f"{key}: the manifest regenerates {name} with sha256 {_sha(text)[:12]}, but the ledger recorded {sha[:12]} at launch -- "
                                 "refusing to restore a job whose deck or request is not the one the fleet ran")
        receipt = ev.get("receipt") if ev.get("receipt") is not None else {"schema_version": 1, "status": "submitted", "job_id": ev.get("fleet_job_id")}
        built.append((key, job_dir(run_dir, req, job), netlist, request,
                      _json_text({**receipt, "restored_from_ledger": {"path": _rel(ledger_path(run_id)), "seq": ev["seq"], "at_utc": ev["at_utc"]}}), ev["seq"]))
    created = []
    for key, d, netlist, request, receipt, planned_seq in built:
        # the plan was drawn from the ledger and the directory some time ago: a retry of another process may have launched the job since.  Under the
        # job's reservation (the lock a submit holds from its last look at the ledger to its in-flight mark) the need is judged again from the
        # present marker, ledger and receipt, and a job whose standing moved is left to the next restore -- never overwritten with an older attempt
        with _file_lock(reservation_lock_path(run_dir, key)):
            if (d / UNRECORDED_NAME).is_file() or not any(k == key and e["seq"] == planned_seq for k, _r, _j, e in restore_needed(run_id, run_dir, man, variant_key)):
                continue
            d.mkdir(parents=True, exist_ok=True)
            if (d / "job.json").is_file() or (d / "report.json").is_file():  # an earlier attempt's receipt or report (restore_needed): kept as attemptN/, never overwritten
                sim_common._archive_attempt(d)
            (d / "netlist.spice").write_text(netlist)
            (d / "request.json").write_text(request)
            (d / "job.json").write_text(receipt)
        created.append(key)
    run_json = _run_json_from_ledger(run_id, run_dir, man, variant_key)
    return {"created": created, "events": len(ledger_read(run_id)), "run_json": run_json}


def provenance_events(events: list[dict]) -> list[dict]:
    """The events that say what a run was launched from (its source commit, solver variant, deck source): launches, adoptions and refusals, and
    an abandonment that recorded its own deck source (``deck_source`` key: an abandonment-only ledger is then enough to rebuild ``run.json``)."""
    return [e for e in events if e["event"] in (*LAUNCH_EVENTS, "refused") or (e["event"] == "abandoned" and "deck_source" in e)]


def _run_json_from_ledger(run_id: str, run_dir: Path, man: dict, variant_key: str) -> dict | None:
    """``run.json`` for a run directory rebuilt from its ledger: the earliest launch's source commit, the variant, the declared split.

    Written only when missing (an existing ``run.json`` is never touched); its ``restored_from_ledger`` block
    names the ledger and its digest.  None when the ledger is empty or the file already exists.
    """
    if (run_dir / "run.json").is_file():
        return None
    events = ledger_read(run_id)
    first = min(provenance_events(events), key=lambda e: e["seq"], default=None)
    if first is None:
        return None
    split = job_split_of(man)
    run_json = {"run_id": run_id, "started_utc": first["at_utc"], "source": first.get("source") or {}, "klt_client": first.get("klt_client") or sim_common.klt_version(),
                "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"), "declared": declared_counts(man), "solver_variant": variant_key,
                "capacity_wait_s": first.get("capacity_wait_s"), "submit_mode": "submit-only",
                "job_split": {"groups_per_job": split.get("groups_per_job"), "pilot_groups": list(split.get("pilot_groups") or [])} if split else None,
                "deck_source": first.get("deck_source"),
                "submitted_tags": list(dict.fromkeys(e["tag"] for e in events if e["event"] in LAUNCH_EVENTS)),
                "submitted_jobs": list(dict.fromkeys(ledger_key(e["tag"], e.get("job")) for e in events if e["event"] in LAUNCH_EVENTS)), "deferred_over_limit": [],
                "restored_from_ledger": {"at_utc": _utc(), "host": _host(), "events": len(events), "sha256": sim_common.file_sha256(ledger_path(run_id))}}
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run.json").write_text(_json_text(run_json))
    return run_json


def refuse_ledger_variant_mismatch(run_id: str, variant_key: str, action: str) -> None:
    """Refuse ``variant_key`` when the run's ledger already records another solver variant on a launch, adoption or refusal event."""
    seen = sorted({e.get("solver_variant") for e in ledger_read(run_id) if e["event"] in (*LAUNCH_EVENTS, "refused", "abandoned")} - {None})
    if any(v != variant_key for v in seen):
        raise SystemExit(f"run {run_id}: the launch ledger records solver variant(s) {seen}, not '{variant_key}' -- refusing to {action} under another "
                         "variant (a retry would submit a different deck under the same run id)")


def restore_run(run_id: str, run_dir: Path, man: dict, variant_key: str, pdk=None) -> dict:
    """``restore_needed`` + ``restore_apply`` (the PDK and the testbench netlist are resolved only when something is to be rebuilt),
    then ``restore_grades``: the stored grade caches and reports of jobs this run directory lacks, and
    ``restore_cost_projections``: the run's committed pilot cost projections."""
    refuse_ledger_variant_mismatch(run_id, variant_key, "restore it")
    reconcile_unrecorded(run_id, run_dir)  # a submit whose ledger write failed is recorded before the ledger is read for anything
    plan = restore_needed(run_id, run_dir, man, variant_key)
    if not plan:
        # nothing to rebuild (e.g. only refusals): run.json still comes from the ledger so `run --retry-failed` can continue the run
        res = {"created": [], "events": len(ledger_read(run_id)), "run_json": _run_json_from_ledger(run_id, run_dir, man, variant_key)}
    else:
        # a frozen deck is read from its snapshot; only a run netlisted from this tree needs xschem and the PDK here
        live = any(not is_frozen(ev.get("deck_source")) for *_, ev in plan)
        head = tb_netlist_head(run_dir / "restore", pdk or cr.resolve_pdk(cr.load_pin())) if live else None
        res = restore_apply(run_id, run_dir, man, variant_key, head, plan)
    res["grades"] = restore_grades(run_id, run_dir, man, variant_key)
    res["projections"] = restore_cost_projections(run_id, run_dir)
    return res


def restore_cost_projections(run_id: str, run_dir: Path) -> list[str]:
    """Copy a run's committed pilot cost projections from its records' netlist snapshots into a run directory that lacks them.

    ``run --retry-failed`` submits no non-pilot job of a split run before a ``cost-projection-*.json`` exists in the run
    directory, and ``record`` summarizes the ones it finds there.  A run directory rebuilt from the ledger on another host
    holds none, while each record of the run copied them into ``netlist-snapshots/<record id>/``.  A record belongs to the
    run when its ``run_meta.run_id`` and the projection's own ``run_id`` say so; a projection already in the run directory is
    never replaced.  The file names copied; nothing is projected or launched.
    """
    copied = []
    for rp in sorted((HERE / "records").glob("*.json")):
        try:
            rec = json.loads(rp.read_text())
        except json.JSONDecodeError:
            continue
        if not isinstance(rec, dict) or (rec.get("run_meta") or {}).get("run_id") != run_id:
            continue
        for cf in sorted((HERE / "netlist-snapshots" / rp.stem).glob("cost-projection-*.json")):
            if (run_dir / cf.name).is_file():
                continue
            try:
                own = json.loads(cf.read_text()).get("run_id")
            except (json.JSONDecodeError, AttributeError):
                continue
            if own != run_id:
                continue
            run_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cf, run_dir / cf.name)
            copied.append(cf.name)
    return copied


def refused_launch(d: Path, receipt: str = "job.json") -> bool:
    """A receipt of a launch the fleet refused: it names no job id and klt left its error envelope.

    ``receipt`` is ``job.json`` for a ``--submit-only`` launch and ``report.json`` for a blocking one (whose fleet job id, when it
    got one, is ``environment.remote.job_id``).  A blocking submit that timed out or returned nothing after the fleet took the job
    has no envelope, or a generic one, and so is not read as refused.

    Nothing is running on the fleet for it, so a retry cannot launch it twice.  klt prints a refusal as
    its error envelope on stdout (an older klt) or on stderr beside an empty stdout (klt 0.10, once
    ``--wait-for-capacity`` has run out).  A receipt that names no job id and carries no envelope is of
    unknown standing -- klt may have died after the fleet took the job -- and is NOT read as refused.
    """
    body = _receipt_body(d, receipt)
    if body is not None and (body.get("job_id") or ((body.get("environment") or {}).get("remote") or {}).get("job_id")):
        return False
    envs = []
    if body is not None and body.get("error"):
        envs.append(body["error"])
    f = d / "klt.stderr"
    if f.is_file():
        doc = sim_common._json_document(f.read_text())
        if isinstance(doc, dict) and doc.get("error"):
            envs.append(doc["error"])
    # Only a definitive pre-launch refusal clears the guard; any other envelope (a failure reading the launch
    # response, a generic submit failure) leaves acceptance unknown, and a retry could launch a second paid job.
    return bool(envs) and all(_refusal_code(e) in REFUSED_BEFORE_LAUNCH for e in envs)


def refusal_from_answer(d: Path, res: dict, submit_only: bool) -> bool:
    """Whether this attempt was turned away before any job existed.  When klt's whole answer is in hand (``res`` carries the ``error_envelopes`` of both streams, or the
    ``write_errors`` that left the receipt partial) it alone decides -- a receipt file left half-written on disk (stderr kept,
    stdout lost) carries only part of the answer and must not clear the guard when the full answer holds an ambiguous error.  Without
    an answer (a replayed mark) the receipt files on disk are the evidence."""
    if res.get("write_errors") or res.get("error_envelopes"):
        return refused_in_answer(res)
    return refused_launch(d, "job.json" if submit_only else "report.json")


def refused_in_answer(res: dict) -> bool:
    """Whether klt's own answer to this attempt (the error envelopes ``submit_prepared`` returned) is a pre-launch refusal and names no job: the
    evidence a receipt-file write that failed (a full disk) could not keep on disk.  An answer with no envelope, a job id or any other code is not."""
    envs = res.get("error_envelopes") or []
    return not res.get("job_id") and bool(envs) and all(_refusal_code(e) in REFUSED_BEFORE_LAUNCH for e in envs)


#: klt error codes that mean the fleet took nothing: the submit was turned away before any job existed.
REFUSED_BEFORE_LAUNCH = frozenset({"batch_no_capacity"})


def _refusal_code(err) -> str | None:
    if isinstance(err, dict):
        return err.get("code") or err.get("error") or err.get("type")
    return err if isinstance(err, str) else None


def receipt_abandoned(p: Path, standing: dict | None) -> bool:
    """A local launch receipt (``job.json``) naming a fleet job the ledger records as abandoned: history, kept as evidence, never attached,
    never pending, never rebuilt by a restore."""
    jid = (_receipt_body(p.parent, p.name) or {}).get("job_id")
    return bool(jid) and jid in ((standing or {}).get("abandoned") or {})


def pending_launches(run_id: str, run_dir: Path) -> list[str]:
    """Jobs launched (``--submit-only``, here or on another host) and not collected: a retry would launch them twice.

    The local receipts are the run directory's own, minus the launches the fleet refused (``refused_launch``:
    nothing is in flight for them); the launch ledger adds the ones another host launched, unless a report
    for that job has arrived here since.
    """
    reconcile_unrecorded(run_id, run_dir)
    standing = ledger_jobs(run_id)
    unrecorded = {str(d.relative_to(run_dir)) for d in unrecorded_launches(run_dir)}
    # a receipt that names no fleet job is a lost or refused submit; once the ledger resolves that attempt (an abandonment or an adoption
    # bound to it) the receipt is history, so the ledger alone decides and a retry may submit the job again
    # A receipt of a job the ledger records as ended by Spot reclamation is history too: a failed retry that had archived the attempt's report
    # leaves a restore to rebuild this receipt, and the documented path for that job is to submit it again.
    def reclaimed(p: Path, k: str) -> bool:
        gone = (standing.get(k) or {}).get("interrupted")
        return bool(gone) and gone["fleet_job_id"] == (_receipt_body(p.parent, "job.json") or {}).get("job_id")
    pending = [k for p in launched_receipts(run_dir) for k in [str(p.parent.relative_to(run_dir))]
               if not refused_launch(p.parent) and not (p.parent / "report.json").is_file() and not reclaimed(p, k)
               and not receipt_abandoned(p, standing.get(k))
               and not (k in standing and k not in unrecorded and not (_receipt_body(p.parent, "job.json") or {}).get("job_id") and not standing[k]["uncertain"])]
    # An uncertain submit (the fleet may hold a job whose launch response was lost) is resolved only by a later adoption or
    # abandonment in the ledger, never by a report.json on disk or another attempt's refusal.  A launched job is collected only
    # by a report that names ITS fleet job: a report left by an earlier attempt of the same job does not count.
    return sorted(set(pending) | unrecorded | {k for k, s in standing.items()
                                  if s["uncertain"] or (s["pending"] and not report_of_job(run_dir / k / "report.json", s["fleet_job_id"]))})


def _report_job_id(rep: dict) -> str | None:
    """The fleet job a report says produced it (``environment.remote.job_id``)."""
    return ((rep.get("environment") or {}).get("remote") or {}).get("job_id")


def report_of_job(rp: Path, fleet_job_id: str | None) -> bool:
    """A usable report that names ``fleet_job_id`` as the fleet job that produced it (``environment.remote.job_id``).  Decided on the
    one document ``sim_common.usable_report`` read and found usable (issue #833): a file replaced under a second read is never
    what this matched."""
    if not fleet_job_id:
        return False
    rep = sim_common.usable_report(rp)
    if rep is None:
        return False
    if sim_common.body_poll_timeout(rep):
        return False  # the attach ran out of poll budget: the fleet job has not answered, so it is neither collected nor held by this report
    return _report_job_id(rep) == fleet_job_id


def report_of_earlier_attempt(rp: Path, fleet_job_id: str | None) -> bool:
    """A ``report.json`` that is not the fleet job ``fleet_job_id``'s: unreadable or empty (a blocking submit whose answer was lost or was a
    generic failure, which klt printed as nothing or as an error envelope) or naming another fleet job.  False when there is no file, or
    when the report names ``fleet_job_id`` itself, usable or not.  Such a file belongs to an attempt that is over; it hides the current
    fleet job from ``collect`` and from the retry decision, so it is archived as the attempt it was."""
    if not rp.is_file():
        return False
    try:
        rep = json.loads(rp.read_text())
    except (OSError, json.JSONDecodeError):
        return True
    if not isinstance(rep, dict):
        return True
    return (((rep.get("environment") or {}).get("remote") or {}).get("job_id")) != fleet_job_id


def report_of_other_job(rp: Path, fleet_job_id: str | None) -> bool:
    """A usable report that names a fleet job other than ``fleet_job_id``, the ledger's current launch: an earlier attempt's report,
    which says nothing about the current launch (another host may have retried and collected it since).  Decided on the one document
    ``sim_common.usable_report`` read and found usable, like ``report_of_job``."""
    if not fleet_job_id:
        return False
    rep = sim_common.usable_report(rp)
    if rep is None:
        return False
    held = _report_job_id(rep)
    return bool(held) and held != fleet_job_id


# --------------------------------------------------------------------------
# provenance
# --------------------------------------------------------------------------


# Inputs that shape the simulated deck.  If any of them differs between the
# commit the grid was SUBMITTED from and the commit that GRADES it, the record
# would mis-attribute the evidence, so ``record`` refuses.
DECK_INPUTS = ("design/netlist", "sim/brownout-top/testbench", "sim/spiceinit", "sim/pdk.json")


deck_drift = functools.partial(sim_common.deck_drift, REPO_ROOT, DECK_INPUTS)


def _deck_commits(repo_root: Path, deck_inputs, a: str | None, b: str | None) -> list[str] | None:
    """Commits touching the deck inputs in ``git log a..b`` (newest first); None when git cannot list them."""
    if not a or not b:
        return None
    p = subprocess.run(["git", "-C", str(repo_root), "log", "--oneline", f"{a}..{b}", "--", *deck_inputs], capture_output=True, text=True)
    return None if p.returncode != 0 else [ln for ln in p.stdout.splitlines() if ln.strip()]


deck_commits = functools.partial(_deck_commits, REPO_ROOT, DECK_INPUTS)


def source_deck_drift(src_rec: dict, run_source: dict | None, later_sources=()) -> dict:
    """Tracked deck inputs that differ between the commits the two compared arms were SUBMITTED from.

    The endpoints are the comparison source record's ``run_source`` and this run's own (``run.json`` ``source``, the
    record's ``run_source``).  The commit a record is WRITTEN from is never an endpoint: an edit made after submission
    (``record --allow-deck-drift``) is that record's own ``deck_drift`` and says nothing about the simulated decks.
    ``paths`` is None (not determinable) when either submit commit is unknown or git cannot compare them; no other
    commit stands in for a missing one.  ``later_sources`` are the sources of this run's later submits (later batches,
    and every launch or adoption its ledger names); ``tightened_later_submit_paths`` is what differs between any of
    them whose commit is recorded and the first submit.  A later submit that recorded no commit is not dropped: it is
    counted in ``tightened_later_submit_unknown``, and ``[]`` says every job of the arm was submitted with the same
    tracked deck inputs only when that count is 0.
    """
    src_sha = (src_rec.get("run_source") or {}).get("sha_full")
    new_sha = (run_source or {}).get("sha_full")
    paths = deck_drift(src_sha, new_sha)
    later_shas = [(x or {}).get("sha_full") for x in later_sources or ()]
    later = [s for s in dict.fromkeys(later_shas) if s and s != new_sha]
    unknown = sum(1 for s in later_shas if not s)
    within: list[str] | None = [] if new_sha else None
    for s in later:
        d = deck_drift(new_sha, s)
        within = None if (d is None or within is None) else sorted(set(within) | set(d))
    return {"source_record": src_rec.get("record_id"), "deck_inputs": list(DECK_INPUTS),
            "basis": "submit commit of each arm (run_source.sha_full); the commit a record is written from is not an endpoint",
            "source_sha": src_sha, "tightened_sha": new_sha, "paths": paths, "commits": deck_commits(src_sha, new_sha) if paths else None,
            "tightened_later_submit_shas": later, "tightened_later_submit_unknown": unknown, "tightened_later_submit_paths": within}


def source_state() -> dict:
    g = cr.git_state()
    sha_full = cr.git("rev-parse", "HEAD")
    contains = cr.git("branch", "-r", "--contains", sha_full) if sha_full else ""
    g.update({"sha_full": sha_full, "pushed_to_remote": bool(contains.strip()), "remote_branches": [b.strip() for b in contains.splitlines()][:5]})
    return g


def cmd_plan(args) -> int:
    man = sim_common.load_manifest(MANIFEST)
    cnt = declared_counts(man)
    reqs = plan_requests(man)
    print(f"declared: {cnt['requests']} requests x {cnt['points_per_request']} PVT points = {cnt['points']} points")
    for r in reqs:
        print(f"  {r['tag']:<34} tstop {tstop_of(r, man) * 1e3:7.3f} ms  tmax {tmax_of(r, man) * 1e6:7.3f} us")
    return 0


def cmd_run(args) -> int:
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    man = sim_common.load_manifest(MANIFEST)
    gi = source_state()
    sim_common.refuse_unsubmittable(gi, args.allow_dirty, require_pushed=True)
    variant_key = args.variant or "default"
    variant_of(man, variant_key)  # refuse an undeclared variant before anything is submitted
    source = deck_source_from_args(args)
    refuse_variant_beside_frozen(source, variant_key)
    # a frozen deck is read from its snapshot: only a run netlisted from this tree needs the PDK (restore_run resolves it lazily too)
    pdk = None if is_frozen(source) else cr.resolve_pdk(cr.load_pin())
    # create=False: the run directory is created below, once the request selection is validated
    run_id, run_dir, now = sim_common.open_run(
        BUILD, args.run_id, gi["sha"], reuse="require" if args.retry_failed else None, create=False)
    if not args.retry_failed and ledger_path(run_id).is_file():
        raise SystemExit(f"run {run_id} already has a launch ledger ({_rel(ledger_path(run_id))}): another host (or an earlier session) submitted it. "
                         f"Restore and resume it (`restore --run-id {run_id}`, then `collect` / `run --retry-failed`); a fresh submit under the same run id "
                         "could launch a different deck beside a job that is still in flight")
    meta = None
    if args.retry_failed:
        meta = json.loads((run_dir / "run.json").read_text())
        prev = meta.get("solver_variant", "default")
        if prev != variant_key:
            raise SystemExit(f"run {run_id} was submitted with solver variant '{prev}'; refusing to mix variants in one run")
        if meta.get("deck_source") != source:
            raise SystemExit(f"run {run_id} was submitted with {source_text(meta.get('deck_source'))}; refusing to mix deck sources in one run "
                             f"(this submit: {source_text(source)})")
        drift = deck_drift((meta.get("source") or {}).get("sha_full"), gi.get("sha_full"))
        if drift is None or drift:
            raise SystemExit(f"refusing to continue run {run_id}: deck inputs differ from (or cannot be compared with) its first submit commit: {drift}")
    if args.retry_failed:
        # the launch ledger is the cross-host receipt: rebuild what another host launched before the
        # pending guard below judges anything, so no pending launch hides in a run directory that is gone
        restored = restore_run(run_id, run_dir, man, variant_key, pdk)
        if restored["created"]:
            say(f"restored {len(restored['created'])} launched job(s) of run {run_id} from {_rel(ledger_path(run_id))} (fleet job ids from the ledger; nothing launched)")
        if restored["grades"]:
            say(f"fetched {len(restored['grades'])} stored grade cache(s) of run {run_id} from the fleet artifact store (their reports are here now; nothing launched)")
        if restored["projections"]:
            say(f"restored {len(restored['projections'])} pilot cost projection(s) of run {run_id} from its records' netlist snapshots")
        pending = pending_launches(run_id, run_dir)
        if pending:
            raise SystemExit(f"refusing to continue run {run_id}: {len(pending)} job(s) were launched with --submit-only and are not collected yet "
                             f"(first: {pending[0]}); run `collect --run-id {run_id}` first -- a retry would launch them twice")
    reqs = plan_requests(man)
    rerun = man.get("tightened_rerun") or {}
    if variant_key != "default" and rerun.get("variant") == variant_key:
        allowed = set(selected_rerun_tags(man))
        if args.only and set(args.only) - allowed:
            raise SystemExit(f"--only names request(s) outside the predeclared tightened_rerun.rerun_tags: {sorted(set(args.only) - allowed)}")
        reqs = [r for r in reqs if r["tag"] in allowed]
    if args.only:
        reqs = [r for r in reqs if r["tag"] in args.only]
        if not reqs:
            raise SystemExit("--only matched no declared request")
    split = job_split_of(man)
    if (args.pilot or args.only_job) and not split:
        raise SystemExit("--pilot / --only-job need a declared tightened_rerun.job_split")
    units = [(r, j) for r in reqs for j in plan_jobs(man, r)]
    if args.only_job:
        want = set(args.only_job)
        unknown = want - {j["job"] for _, j in units}
        if unknown:
            raise SystemExit(f"--only-job names no declared job of the selected request(s): {sorted(unknown)}")
        units = [(r, j) for r, j in units if j["job"] in want]
    if args.pilot:
        units = [(r, j) for r, j in units if j["pilot"]]
        if not units:
            raise SystemExit("--pilot matched no declared pilot job (tightened_rerun.job_split.pilot_groups)")
    if args.retry_failed:
        retry, kept = [], []
        standing = ledger_jobs(run_id)
        for r, j in units:
            # submitted again: no usable report (never launched, refused, abandoned), a launch the fleet reports
            # Spot-reclaimed, or a report that says so (no corner observed)
            kind, what = retry_decision(run_id, run_dir, r, j, standing)
            if kind == "retry":
                retry.append((r, j, bool(what)))
            elif kind == "kept":
                kept.append(what)  # attached again, never launched twice
        units = [(r, j) for r, j, _ in retry]
        n_reclaimed = sum(1 for _, _, x in retry if x)
        say(f"retrying {len(units)} job(s) without a usable report (variant {variant_key}), capacity_wait_s={args.wait_for_capacity}"
            + (f"; {n_reclaimed} of them Spot-reclaimed on their last launch" if n_reclaimed else ""))
        for line in kept:
            say(f"[kept]   {line}; `collect --run-id {run_id}` attaches to it again, a retry would launch it twice")
    deferred = []
    if split and any(not j["pilot"] for _, j in units):
        # the declared cost rule: pilot jobs are timed and EVERY job is projected against the
        # per-job limit before any non-pilot job is submitted; a job projected over the limit is
        # deferred with that projection on record, not run into a certain whole-job timeout
        projections = sorted(run_dir.glob("cost-projection-*.json"))
        if not projections and not args.allow_unprojected:
            raise SystemExit(f"refusing to submit non-pilot job(s) of a split run before a pilot cost projection exists: run `cost --run-id {run_id}` "
                             "once the pilot jobs return (tightened_rerun.cost_rule in experiment.json); --allow-unprojected overrides")
        if projections and not args.allow_unprojected:
            # a projection that holds no estimate for a selected non-pilot job (no pilot measured anything, so the ratio is null) says nothing
            # about it: the job would launch with neither a projection nor the explicit override
            by_job = {x["job"]: x for x in json.loads(projections[-1].read_text()).get("projection", [])}
            unprojected = [job_label(j) for _, j in units if not j["pilot"] and (by_job.get(j["job"]) or {}).get("over_limit") is None]
            if unprojected:
                raise SystemExit(f"refusing to submit {len(unprojected)} non-pilot job(s) with no runtime estimate in {projections[-1].name} "
                                 f"(first: {unprojected[0]}): rerun `cost --run-id {run_id}` once a pilot job has returned a measurement; --allow-unprojected overrides")
        if projections and not args.allow_over_limit:
            latest = json.loads(projections[-1].read_text())
            over = {x["job"] for x in latest.get("projection", []) if x.get("over_limit")}
            deferred = [job_label(j) for _, j in units if j["job"] in over]
            units = [(r, j) for r, j in units if j["job"] not in over]
            if deferred:
                say(f"deferring {len(deferred)} job(s) the latest projection puts over the limit ({projections[-1].name}; --allow-over-limit submits them)")
    if not units and deferred:
        print(f"nothing to submit for run {run_id}: {len(deferred)} selected job(s) deferred as projected over the limit")
        (run_dir / "deferred-over-limit.json").write_text(json.dumps({"at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "jobs": deferred}, indent=2) + "\n")
        return 0
    if not units:
        print(f"nothing to submit for run {run_id}: every selected job already has a usable report")
        return 0
    if not args.retry_failed:
        run_dir.mkdir(parents=True)
    head = None if is_frozen(source) else tb_netlist_head(run_dir / ("retry" if args.retry_failed else "."), pdk)
    snap = {"groups_per_job": split.get("groups_per_job"), "pilot_groups": list(split.get("pilot_groups") or [])} if split else None
    if meta is None:
        meta = {"run_id": run_id, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": gi, "klt_client": sim_common.klt_version(),
                "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"), "declared": declared_counts(man), "solver_variant": variant_key, "capacity_wait_s": args.wait_for_capacity,
                "submit_mode": "submit-only" if args.submit_only else "blocking",
                "job_split": snap, "submitted_tags": list(dict.fromkeys(r["tag"] for r, _ in units)), "submitted_jobs": [job_label(j) for _, j in units],
                "deferred_over_limit": deferred}
        if source is not None:
            meta["deck_source"] = source
        write_run_json(run_dir, meta)
    elif snap and (meta.get("job_split") or {}).get("pilot_groups") != snap["pilot_groups"]:
        raise SystemExit(f"refusing to continue run {run_id}: tightened_rerun.job_split.pilot_groups differ from its first submit "
                         f"({(meta.get('job_split') or {}).get('pilot_groups')} -> {snap['pilot_groups']}); the pilot jobs already in the run would no longer be declared")
    say(f"run id {run_id}: {len(units)} fleet job(s) over {len(meta['submitted_tags'])} request(s), solver variant {variant_key}"
        + (f", {snap['groups_per_job']} group(s) per job" if snap else "") + (", launch only (--submit-only)" if args.submit_only else "")
        + (f", {source_text(source)}" if is_frozen(source) else ""))

    def launch(u):
        began = _utc()
        attempt = uuid.uuid4().hex
        d = job_dir(run_dir, u[0], u[1])
        key = ledger_key(u[0]["tag"], u[1]["job"])
        # the retry's selection above and the attempt's mark below are one reservation: held exclusively (across processes sharing this run) from
        # the last look at the ledger to the in-flight mark, so a second process that selected the same job waits, then finds the first one's mark
        # or launch and submits nothing.  Released as soon as the mark is written (or the attempt stops).
        reservation = contextlib.ExitStack()
        reservation.enter_context(_file_lock(reservation_lock_path(run_dir, key)))
        try:
            # both launch paths (the initial submit and a retry) respect an existing reservation or launch: a retry of another process may have
            # launched this job after the initial submit's earlier jobs were refused
            # the marker is read BEFORE the ledger: a submitter appends its event and only then removes the marker, so a marker seen gone means
            # the ledger read next already holds that attempt (a ledger read taken first could predate the event and miss the marker's removal)
            if (d / UNRECORDED_NAME).is_file():
                say(f"[skip]   {job_label(u[1])}: another process has launched or reserved it since this run selected it; nothing submitted")
                return {"tag": u[0]["tag"], "job": u[1]["job"], "exit": None, "status": "skipped", "job_id": None,
                        "skipped": "launched or reserved by another process after selection"}
            standing = ledger_jobs(run_id)
            if job_held(run_id, run_dir, u[0], u[1], standing) or retry_decision(run_id, run_dir, u[0], u[1], standing)[0] != "retry":
                say(f"[skip]   {job_label(u[1])}: another process has launched or reserved it since this run selected it; nothing submitted")
                return {"tag": u[0]["tag"], "job": u[1]["job"], "exit": None, "status": "skipped", "job_id": None,
                        "skipped": "launched or reserved by another process after selection"}
            if args.retry_failed:
                # the interruption the report states is kept in the (append-only) ledger BEFORE the attempt archives that report
                persist_report_interruption(run_id, run_dir, u[0], u[1])
            return launch_reserved(u, began, attempt, d, reservation)
        finally:
            reservation.close()

    def launch_reserved(u, began, attempt, d, reservation):
        # everything that can refuse locally (a frozen deck that does not match its record, a bad waveform cap) is checked BEFORE the attempt
        # is marked in flight: a rejection here proves nothing reached the fleet, so no marker may claim it might have
        deck_of(source, head, u[0], man, variant_key)
        build_job_request(u[1], u[0], man, "batch", args.wait_for_capacity, waveform_cap_of(man, variant_key))
        def mark_in_flight():
            # the attempt is persisted immediately BEFORE the fleet is called, and only after every local input is prepared (the earlier
            # attempt archived, the deck and request written): a failure while preparing proves nothing reached the fleet, so it leaves no
            # marker.  A write that fails here stops the submit, because a response lost after it could not be told from "never submitted"
            # and a retry would launch the job twice
            unrecorded_mark(d, run_id, u[0], u[1], variant_key, args.wait_for_capacity, None, gi, args.submit_only, source, began, attempt)
            _inflight.add(d)
            reservation.close()  # the mark now holds the job for every other process
        def withdraw_in_flight():
            # the operating system could not start the klt client: no process existed, so nothing reached the fleet and the marker written a
            # moment ago would only make a retry read an attempt that never happened as a lost one.  A client that started and then timed out
            # or died never comes here: its marker stays and the job stays pending.  A marker that cannot be removed keeps holding the job
            try:
                (d / UNRECORDED_NAME).unlink(missing_ok=True)
            except OSError:
                pass
        try:
            res = submit_one(u[0], u[1], head, man, run_dir, args.wait_for_capacity, variant_key, args.submit_only, source, before_launch=mark_in_flight,
                             on_not_started=withdraw_in_flight)
        finally:
            _inflight.discard(d)
        key = ledger_key(u[0]["tag"], u[1]["job"])
        try:
            answer_mark(run_dir, d, key, attempt, lambda: unrecorded_mark(d, run_id, u[0], u[1], variant_key, args.wait_for_capacity, res, gi,
                                                                          args.submit_only, source, began, attempt))
        except OSError:
            pass  # the in-flight mark still holds the job and reconcile records the attempt from its receipt
        # recorded exactly once with any concurrent recovery: whichever finishes the attempt first under its finish lock, the other finds it done
        try:
            finish_attempt(run_id, run_dir, d, key, lambda m: ledger_launch(run_id, u[0], u[1], run_dir, variant_key, args.wait_for_capacity, res, gi,
                                                                            args.submit_only, source, began, attempt), attempt_id=attempt)
        except OSError:
            # identity check, append and marker removal are one step under the finish lock, as in finish_attempt: a recovery or a later attempt
            # cannot interleave.  A write that still fails leaves the marker, so recovery records the attempt later
            try:
                with _file_lock(finish_lock_path(run_dir, key)):
                    if not _attempt_recorded(run_id, {"attempt_id": attempt}):
                        ledger_launch(run_id, u[0], u[1], run_dir, variant_key, args.wait_for_capacity, res, gi, args.submit_only, source, began, attempt)
                    try:  # remove only this attempt's own marker, never a later attempt's
                        if json.loads((d / UNRECORDED_NAME).read_text()).get("attempt_id") == attempt:
                            (d / UNRECORDED_NAME).unlink(missing_ok=True)
                    except (OSError, json.JSONDecodeError):
                        pass
            except OSError:
                pass  # the marker stays; reconcile records this attempt
        return res
    results = sim_common.fan_out(launch, units, args.jobs, label=lambda u: job_label(u[1]))
    if args.retry_failed:
        batch = {"at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "capacity_wait_s": args.wait_for_capacity,
                 "source": gi, "klt_client": sim_common.klt_version(), "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"),
                 "submit_mode": "submit-only" if args.submit_only else "blocking",
                 "job_split": snap, "submitted_tags": list(dict.fromkeys(r["tag"] for r, _ in units)),
                 "submitted_jobs": [job_label(j) for _, j in units], "deferred_over_limit": deferred, "results": results}
        if source is not None:
            batch["deck_source"] = source
        update_run_json(run_dir, lambda old: old.setdefault("retries", []).append(batch))
    else:
        # merged into the CURRENT run.json under the metadata lock: a retry that finished meanwhile keeps its history
        update_run_json(run_dir, lambda cur: cur.update({"submit_results": results}))
    print(f"raw outputs: {run_dir}")
    return 0


def project_cost(src_rec: dict, pilots: dict, tags: list[str], limit_s: float) -> dict:
    """Project every selected request's tightened fleet elapsed time from pilot jobs.

    ``pilots`` maps tag -> {"elapsed_s", "corner_runtime_sum_s", "timed_out"} measured on the tightened
    deck.  The ratio is taken per pilot against the same request in the source (default-deck) record,
    both on the fleet's whole-job elapsed time and on the summed per-corner runtime; the projection uses
    the LARGEST observed ratio (conservative) and flags any request whose projection exceeds ``limit_s``.
    A pilot that hit the job limit gives only a LOWER bound on its ratio (its corner runtimes are lost),
    so its corner-sum ratio is not used and the whole projection is marked ``lower_bound``.
    """
    src_req = {q["tag"]: q for q in src_rec.get("requests", [])}
    src_sum: dict = {}
    for p in src_rec.get("points", []):
        src_sum[p["tag"]] = src_sum.get(p["tag"], 0.0) + (p.get("runtime_s") or 0.0)
    pil = []
    for tag, m in pilots.items():
        d_el = (src_req.get(tag) or {}).get("elapsed_seconds")
        timed_out = bool(m.get("timed_out"))
        pil.append({"tag": tag, "tightened_elapsed_s": m.get("elapsed_s"), "default_elapsed_s": d_el, "timed_out": timed_out,
                    "elapsed_ratio": (m["elapsed_s"] / d_el) if m.get("elapsed_s") and d_el else None,
                    "tightened_corner_sum_s": m.get("corner_runtime_sum_s"), "default_corner_sum_s": src_sum.get(tag),
                    "corner_sum_ratio": (m["corner_runtime_sum_s"] / src_sum[tag]) if m.get("corner_runtime_sum_s") and src_sum.get(tag) and not timed_out else None})
    ratios = [x for p in pil for x in (p["elapsed_ratio"], p["corner_sum_ratio"]) if x]
    worst = max(ratios) if ratios else None
    proj = []
    for tag in tags:
        d_el = (src_req.get(tag) or {}).get("elapsed_seconds")
        est = d_el * worst if (d_el and worst) else None
        proj.append({"tag": tag, "default_elapsed_s": d_el, "projected_tightened_elapsed_s": est, "pilot": tag in pilots,
                     "over_limit": None if est is None else est > limit_s})
    return {"limit_s": limit_s, "pilots": pil, "worst_ratio": worst, "lower_bound": any(p["timed_out"] for p in pil), "projection": proj,
            "n_over_limit": sum(1 for p in proj if p["over_limit"]), "n_unprojected": sum(1 for p in proj if p["over_limit"] is None)}


def job_timed_out(rep: dict) -> bool:
    """A fleet report whose job hit the whole-job limit (status state or klt's per-corner diagnostic)."""
    remote = (rep.get("environment") or {}).get("remote") or {}
    return remote.get("state") == "timeout" or any(dg.get("code") == "batch_job_timeout" for c in rep.get("corners", []) for dg in c.get("diagnostics", []))


def launched_receipts(run_dir: Path) -> list[Path]:
    """The launch receipts (``job.json``) of a run: one per job directory, archived attempts excluded.  A ``--submit-only`` launch writes
    one, and so does an adoption of a fleet job a blocking run's lost submit left."""
    return sorted([*run_dir.glob("*/job.json"), *run_dir.glob("*/*/job.json")])


def _collect_unrecorded(s: dict | None, job_id: str) -> bool:
    """True when the launch ledger holds ``job_id`` as this job's current launch and no ``collected`` event that accounts for it.

    A report of that job on disk is then not a finished collect: an attach wrote it and the collect stopped before the ledger recorded
    it (the ledger append raised, or the process died first), so nothing was graded or stored.  When that report is a runner's answer
    the missing entry is written from it and nothing is attached (``record_report_on_disk``); klt's own diagnostic of an attach that
    measured nothing is no answer, and that job is attached again -- the same fleet job, never a launch.  Only a collection that
    yielded a state or a report accounts for the job (``closed``, the rule ``pending`` goes by): an earlier attach that timed out
    polling, or failed with an empty answer, stays in the job's history and records nothing about the report that is here now.  A job
    the ledger knows nothing of (a run with no ledger) keeps reading its report as collected."""
    return bool(s) and s.get("fleet_job_id") == job_id and job_id not in (s.get("closed") or set())


#: How ``collect`` takes up a launched job besides finishing its grade (``GRADE_RESUME``): an attach to the fleet job, or the ledger entry
#: of the terminal report an earlier attach already left in the job directory.
COLLECT_ATTACH, COLLECT_RECORD = "attach", "record"


def record_report_on_disk(run_id: str, run_dir: Path, req: dict, job: dict, d: Path, job_id: str) -> dict | None:
    """Write the ``collected`` event the launch ledger lacks for the terminal report already in ``d``.  Nothing is asked of the fleet.

    An attach published that report (last, after its notice and stderr: ``_publish_attached``) and the collect stopped before the
    ledger recorded it.  The report is what the fleet job answered, whole, and the waveforms it names came with it, so the entry is
    written from it as that attach would have written it: ``ledger_collected`` over the same bytes, with ``klt_exit`` None (the exit
    status of that attach was never recorded) and ``recorded_from_disk`` true.  Attaching again instead would archive the report
    before the fleet has answered; an attach that then fails or times out polling leaves the job directory without it, and a record
    reads the point NOT_COVERED while its evidence sits in ``attemptN/`` (review 7965367257).

    The check and the read are made under the directory's submit lock and the job's reservation, as an attach makes its own: ``d`` must
    still hold the receipt of ``job_id`` and a runner's answer that names it.  Returns the event, or None when that no longer holds or
    another collect recorded the job after this one selected it; nothing is written then and the caller reads the ledger again."""
    key = ledger_key(req["tag"], job["job"])
    with sim_common.submit_lock(d):
        with _file_lock(reservation_lock_path(run_dir, key)):
            if not (sim_common.holds_receipt_of(d, job_id) and report_of_job(d / "report.json", job_id) and _terminal_report_on_disk(d)):
                return None
            text = (d / "report.json").read_text()
        if not _collect_unrecorded(ledger_jobs(run_id).get(key), job_id):
            return None
        res = {"job_id": job_id, "exit": None, "status": sim_common._klt_report_status(text), "report_text": text}
        return ledger_collected(run_id, req, job, d, res, from_disk=True)


def cmd_collect(args) -> int:
    """Attach to every launched (``--submit-only``) job of a run that holds no usable report yet and write its report.

    ``klt sim --attach`` waits for each job and never launches anything; a receipt without a job id
    (a refused launch) and a job already collected are skipped and said so.  Each attach is recorded
    in the run's ``collects`` and in the launch ledger.  A run directory missing jobs the ledger says
    were launched (another host launched them) is rebuilt from the ledger first.

    Before an attach the fleet is asked for the job's state (``klt sim --job-status``): a job Spot reclaimed
    past klt's interrupted grace, which the fleet's reconcile has not relaunched, is recorded as collected
    from that status and its receipt archived as the attempt it was -- an attach would only poll out the
    grace to print the same state -- so ``run --retry-failed`` submits the declared job again.  ``--reattach``
    attaches regardless.  ``--only-job`` narrows a collect to the named declared jobs, so a long run can be
    collected in chunks whose grades are each stored (``--grade``) before the next chunk begins.

    A terminal report of the current fleet job that is on disk with no ``collected`` event (the append failed
    after the attach published it) is recorded from the bytes that are here (``record_report_on_disk``) and
    never attached again: the fleet is not asked, so the report and its waveforms cannot be set aside for an
    answer that may not come.  ``--reattach`` still attaches, as asked.

    With ``--grade`` a job is finished only once the ledger holds, for the report on disk, its ``collected``
    event, its ``graded`` event and the ``grade_stored`` event that cites the store.  A collect that stopped
    between two of them (a ledger append or the put failed) leaves a job the next ``collect --grade`` does not
    skip (``grade_owed``): the grade cache's own event is recorded when the ledger lacks it (after a waveform
    prune the earlier grade left unfinished is completed, ``drop_graded_waveforms``), a grade on record
    is stored -- or, when the earlier put did finish, cited from the manifest that put wrote -- and nothing is
    attached, graded or uploaded twice.  Only a job nothing on disk can grade (no fresh cache, its waveforms
    gone) is attached again.  A job whose record or grade step raised makes the collect exit 1, as a failed attach does.
    """
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    rp = run_dir / "run.json"
    if not rp.is_file() and not ledger_read(args.run_id):
        raise SystemExit(f"{rp} does not exist and run {args.run_id} has no launch ledger")
    variant_key = args.variant or (json.loads(rp.read_text()).get("solver_variant") if rp.is_file() else None)
    if not variant_key:
        raise SystemExit(f"give --variant when run {args.run_id} has no run.json yet")
    restored = restore_run(args.run_id, run_dir, man, variant_key)
    if restored["created"]:
        say(f"restored {len(restored['created'])} launched job(s) of run {args.run_id} from {_rel(ledger_path(args.run_id))} (fleet job ids from the ledger; nothing launched)")
    if restored["grades"]:
        say(f"fetched {len(restored['grades'])} stored grade cache(s) of run {args.run_id} from the fleet artifact store (cited in the launch ledger; nothing attached)")
    if restored["projections"]:
        say(f"restored {len(restored['projections'])} pilot cost projection(s) of run {args.run_id} from its records' netlist snapshots")
    meta = json.loads(rp.read_text())
    # eligibility is by receipt, not by the run's submit mode: a blocking run's lost submit that an adoption resolved holds a receipt too
    receipts = launched_receipts(run_dir)
    if not receipts:
        raise SystemExit(f"no launch receipt (job.json) under {run_dir}"
                         + ("" if meta.get("submit_mode") == "submit-only" else f"; run {args.run_id} was launched blocking, so only a job adopted from the fleet has one"))
    declared = {ledger_key(r["tag"], j["job"]): (r, j) for (r, j) in declared_units(man, meta.get("solver_variant")).values()}
    if args.only_job and set(args.only_job) - {j["job"] for _, j in declared.values()}:
        raise SystemExit(f"--only-job names no declared job of this manifest: {sorted(set(args.only_job) - {j['job'] for _, j in declared.values()})}")
    standing = ledger_jobs(args.run_id)
    units = []
    for rpath in receipts:
        d = rpath.parent
        job_id = (_receipt_body(d, rpath.name) or {}).get("job_id")
        name = str(d.relative_to(run_dir))
        # a job whose report is here and recorded is collected.  With --grade the grade and its store citation are part of what was asked
        # for, so a collected job that lacks either is not skipped: the step an earlier collect left unfinished is taken up (``grade_owed``)
        here = bool(job_id) and report_of_job(d / "report.json", job_id) and not args.reattach
        # the report is here and the ledger never recorded it: a runner's answer is recorded from disk, anything else is attached again
        unrecorded = here and _collect_unrecorded(standing.get(name), job_id)
        collected = here and not unrecorded
        selected = name in declared and (not args.only_job or declared[name][1]["job"] in args.only_job)
        owed = grade_owed(standing.get(name), run_dir, *declared[name]) if collected and selected and args.grade else None
        if not job_id:
            say(f"[skip]   {name}: its launch receipt names no job id (the launch was refused)")
        elif receipt_abandoned(rpath, standing.get(name)):
            say(f"[skip]   {name}: fleet job {job_id} is recorded as abandoned in the launch ledger (receipt kept as history; never attached)")
        elif collected and owed is None:
            say(f"[skip]   {name}: already collected (--reattach attaches again)")
        elif name not in declared:
            raise SystemExit(f"{name}: a launch receipt for no declared job of this manifest -- refusing to attach an unknown job")
        elif args.only_job and declared[name][1]["job"] not in args.only_job:
            continue
        else:
            how = GRADE_RESUME if owed == GRADE_RESUME else COLLECT_RECORD if unrecorded and _terminal_report_on_disk(d) else COLLECT_ATTACH
            units.append((d, job_id, *declared[name], how))
    if not units:
        print(f"nothing to collect for run {args.run_id}")
        return 0
    n_resume, n_record = (sum(1 for u in units if u[4] == how) for how in (GRADE_RESUME, COLLECT_RECORD))
    if n_resume + n_record < len(units):
        say(f"attaching to {len(units) - n_resume - n_record} fleet job(s) of run {args.run_id}; klt waits for each, nothing is launched")
    if n_record:
        say(f"recording {n_record} fleet job(s) of run {args.run_id} from the terminal report already here (an earlier collect published it and its "
            "`collected` entry never reached the launch ledger); nothing is attached or launched")
    if n_resume:
        say(f"finishing the grade of {n_resume} collected job(s) of run {args.run_id} from the report and grade cache already here; nothing is attached or launched")
    graded: list[tuple[dict, dict, dict]] = []  # (request, job, graded event): stored together once every attach has returned
    in_grade_step: set[str] = set()  # the jobs whose collection is on record and whose grade step began: an error past this point is the grade's, not the attach's
    in_record_step: set[str] = set()  # the jobs whose report on disk was being recorded (no attach): an error there left the report as it was

    def grade(name, req, job):
        # the record's own walk, now, while the waveforms are here; what it keeps stays in the run's grade cache
        in_grade_step.add(name)
        gev, why, made = finish_grade(args.run_id, req, job, run_dir, man)
        if gev is None:
            say(f"[skip]   {name}: {why}")
            return
        graded.append((req, job, gev))
        if made == "walk":
            say(f"[graded] {name}: " + ", ".join(f"{k} {n}" for k, n in gev["outcomes"].items())
                + f"; {gev['waveform_files_pruned']} waveform file(s) ({gev['waveform_bytes_pruned'] / 1024 ** 3:.2f} GiB) dropped after grading")
        elif made == "cache":
            say(f"[graded] {name}: " + ", ".join(f"{k} {n}" for k, n in gev["outcomes"].items())
                + "; recorded from the grade cache an earlier collect wrote for this report (its `graded` event never reached the launch ledger); nothing graded twice")
        else:
            say(f"[graded] {name}: already on record for this report (launch-ledger seq {gev['seq']}) and not yet stored; storing it now")

    def warn_mismatch(name, job_id, ev):
        if ev["corners_match"] is False or ev["netlist_matches_report"] is False:
            say(f"[warn]   {name}: fleet job {job_id} ran corners_match={ev['corners_match']} netlist_matches_report={ev['netlist_matches_report']} "
                "against this job's deck and corner matrix (recorded in the launch ledger)")

    def attach(u):
        d, job_id, req, job, how = u
        name = str(d.relative_to(run_dir))
        if how == GRADE_RESUME:
            grade(name, req, job)
            return {"job_id": job_id, "exit": None, "status": "resumed", "resumed": True}
        if how == COLLECT_RECORD:
            in_record_step.add(name)
            ev = record_report_on_disk(args.run_id, run_dir, req, job, d, job_id)
            s = ledger_jobs(args.run_id).get(name)
            if report_of_job(d / "report.json", job_id) and not _collect_unrecorded(s, job_id):
                # on record: by the entry just written, or by another collect since this one selected the job
                if ev is not None:
                    say(f"[recorded] {name}: fleet job {job_id} collected from the terminal report already here (state {ev['state']}, report status "
                        f"{ev['report_status']}); its `collected` entry had not reached the launch ledger -- nothing attached")
                    warn_mismatch(name, job_id, ev)
                owed = grade_owed(s, run_dir, req, job) if args.grade else None
                if owed != GRADE_ATTACH:
                    if owed == GRADE_RESUME:
                        grade(name, req, job)
                    return {"job_id": job_id, "exit": None, "status": "recorded", "recorded_from_disk": ev is not None}
                say(f"[attach] {name}: the report of fleet job {job_id} is on record, but it has no fresh grade cache and a waveform it names is not on disk; "
                    "attaching to the same fleet job for its outputs")
            in_record_step.discard(name)  # nothing here to record after all (the directory moved on): the attach below makes its own checks
        if not args.reattach:
            # the fleet's own word first: a job Spot reclaimed past klt's interrupted grace is recorded without an
            # attach (which would only poll out that grace to print the same state); --reattach attaches regardless
            status = sim_common.job_status(d, job_id)
            if status and interrupted_past_grace(status, json.loads((d / "request.json").read_text())):
                with _file_lock(reservation_lock_path(run_dir, ledger_key(req["tag"], job["job"]))):
                    if not sim_common.holds_receipt_of(d, job_id):  # a later submit took the directory since this collect chose it
                        say(f"[skip]   {name}: fleet job {job_id} is no longer this directory's attempt; nothing archived")
                        return {"job_id": job_id, "exit": None, "status": "superseded", "superseded": True}
                    sim_common.archive_interrupted(d, status)
                ev = ledger_interrupted(args.run_id, req, job, d, job_id, status)
                say(f"[reclaimed] {name}: fleet job {job_id} was reclaimed by Spot {ev['elapsed_seconds']} s into its run and the fleet has not "
                    "relaunched it; recorded in the launch ledger from `klt sim --job-status`, nothing attached -- `run --retry-failed` submits it again")
                return {"job_id": job_id, "exit": None, "status": "interrupted", "reclaimed": True}
        res = sim_common.attach_submitted(d, job_id, guard=lambda: _file_lock(reservation_lock_path(run_dir, ledger_key(req["tag"], job["job"]))), keep_report=True)
        if res.get("superseded"):
            # the job's directory belongs to a later submit: the report (when one arrived) is kept beside its own receipt and recorded as what the
            # fleet job answered; it is never the directory's current report, so nothing is graded from it
            if res.get("report_path"):
                ledger_collected(args.run_id, req, job, d, res)
            return {k: v for k, v in res.items() if k != "report_text"}
        ev = ledger_collected(args.run_id, req, job, d, res)
        res = {k: v for k, v in res.items() if k != "report_text"}  # the body is the ledger's evidence, not run.json's
        warn_mismatch(name, job_id, ev)
        if ev.get("poll_timeout"):
            say(f"[pending] {name}: the attach of fleet job {job_id} timed out polling (last observed state {ev.get('observed_state')}); the job stays outstanding -- "
                "`collect` attaches to it again, and adoption and `run --retry-failed` leave it alone until a final result, a terminal disposition or an abandonment")
        elif args.grade:
            grade(name, req, job)
        return res
    results = sim_common.fan_out(attach, units, args.jobs, label=lambda u: str(u[0].relative_to(run_dir)))
    if graded:
        # what was kept of each job leaves this host: a step that ends here no longer takes the grades with it
        st = store_grades(args.run_id, graded, run_dir)
        if st["jobs"]:
            say(f"[stored] {st['jobs']} graded job(s) in the fleet artifact store under {_rel(st['manifest'])}; each cited in the launch ledger ({STORE_EVENT})")
        for key, manifest in st["cited_existing"]:
            say(f"[stored] {key}: its grade is already in the fleet artifact store under {manifest} (an earlier collect put it there and its citation never "
                f"reached the launch ledger); cited now ({STORE_EVENT}), nothing uploaded twice")
    update_run_json(run_dir, lambda old: old.setdefault("collects", []).append({"at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "results": results}))
    print(f"raw outputs: {run_dir}")
    errored = [str(u[0].relative_to(run_dir)) for u, r in zip(units, results) if "error" in r]
    failed = [n for n in errored if n not in in_grade_step and n not in in_record_step]
    kept = [n for n in errored if n in in_record_step and n not in in_grade_step]
    ungraded = [n for n in errored if n in in_grade_step]
    if kept:
        # the terminal report on disk could not be recorded: nothing was attached, archived or removed, so the same command finds it again
        say(f"[error] {len(kept)} of {len(units)} job(s) hold a terminal report the launch ledger could not record (see above): {', '.join(kept)} -- "
            "the report and its waveforms are kept as they are; run `collect` again")
    if failed:
        # an attach that raised recorded nothing for its job: the collect is incomplete, and says so in its exit status
        say(f"[error] {len(failed)} of {len(units)} job(s) were not collected (the attach raised; see above): {', '.join(failed)} -- run `collect` again")
    if ungraded:
        # the collection is on record, the grade is not: `collect --grade` takes the grade up where it stopped, without attaching again
        say(f"[error] {len(ungraded)} of {len(units)} job(s) are collected but their grade step raised (see above): {', '.join(ungraded)} -- run `collect --grade` again")
    return 1 if errored else 0


def read_pilot_jobs(man: dict, run_dir: Path) -> dict:
    """Every declared pilot job that returned a report: ``"<tag>/<job>"`` -> its measured fleet evidence.

    ``corners`` maps corner id -> the runtime the runner measured for it on the tightened deck (a job
    that hit the whole-job limit reports an error entry per corner and no usable runtime).
    """
    out = {}
    for r in plan_requests(man):
        for j in plan_jobs(man, r):
            if not j["pilot"]:
                continue
            rp = job_dir(run_dir, r, j) / "report.json"
            if not sim_common.report_usable(rp) or _client_only_report(rp):
                continue  # a polling timeout or a reclaimed job's interruption entries measured nothing: klt's diagnostics, not a job that ran
            rep = json.loads(rp.read_text())
            remote = (rep.get("environment") or {}).get("remote") or {}
            out[f"{r['tag']}/{j['job']}"] = {
                "tag": r["tag"], "job": j["job"], "job_id": remote.get("job_id"), "state": remote.get("state"),
                "elapsed_seconds": remote.get("elapsed_seconds"), "instance_type": remote.get("instance_type"), "timed_out": job_timed_out(rep),
                "corners": {corner_id(c["process"], c["temperature_c"], c["supply_v"]["vset"]): c.get("runtime_s") for c in rep.get("corners", [])}}
    return out


def project_job_cost(src_rec: dict, pilots: dict, jobs: list[dict], limit_s: float) -> dict:
    """Project every declared job's tightened fleet elapsed time from per-corner pilot measurements.

    ``pilots`` is ``read_pilot_jobs`` over the run; ``jobs`` is ``plan_jobs`` over the rerun set.
    The per-corner ratio is the tightened runtime over the SAME point's default-deck runtime in the
    source record; the LARGEST measured ratio is applied to every corner's default-deck runtime,
    whichever corner it favours (conservative).  A job's projection is the list-scheduling makespan
    of its projected corner runtimes over ``workers`` parallel runners -- the smallest whole-job
    parallelism the source record shows (corner-runtime sum / elapsed) -- plus the largest job
    overhead the completed pilots show (elapsed minus the job's longest corner).  A pilot that hit
    the job limit lost its corner runtimes: it contributes only a LOWER bound, (elapsed - overhead)
    over its slowest default-deck corner, and the whole projection is marked ``lower_bound``.
    A job whose ``corner_over_limit`` is true holds a corner that alone outruns the limit: no
    split of the request can make that job fit.
    """
    src_rt = {(p["tag"], p["id"]): p.get("runtime_s") for p in src_rec.get("points", [])}
    sum_by: dict = {}
    for (tag, _), rt in src_rt.items():
        sum_by[tag] = sum_by.get(tag, 0.0) + (rt or 0.0)
    par = [sum_by[q["tag"]] / q["elapsed_seconds"] for q in src_rec.get("requests", []) if q.get("elapsed_seconds") and sum_by.get(q["tag"])]
    workers = max(1, int(min(par))) if par else 1
    done = [p for p in pilots.values() if not p["timed_out"]]
    overhead = max((p["elapsed_seconds"] - max((x or 0.0) for x in p["corners"].values()) for p in done
                    if p.get("elapsed_seconds") and p["corners"]), default=0.0)
    ratios, lost = [], []
    for key, p in pilots.items():
        mine = [(cid, rt) for cid, rt in p["corners"].items() if rt and src_rt.get((p["tag"], cid))]
        d = [src_rt[(p["tag"], cid)] for cid in p["corners"] if src_rt.get((p["tag"], cid))]
        if p["timed_out"] or not mine:
            lost.append({"pilot": key, "job_id": p["job_id"], "elapsed_s": p["elapsed_seconds"],
                         "lower_bound_ratio": ((p["elapsed_seconds"] - overhead) / min(d)) if (d and p.get("elapsed_seconds")) else None})
        else:
            ratios += [rt / src_rt[(p["tag"], cid)] for cid, rt in mine]
    worst = max(ratios) if ratios else None
    lb = max((x["lower_bound_ratio"] for x in lost if x["lower_bound_ratio"]), default=None)
    ratio = max((x for x in (worst, lb) if x is not None), default=None)

    def makespan(rts: list[float]) -> float:
        load = [0.0] * workers
        for x in sorted(rts, reverse=True):
            i = load.index(min(load))
            load[i] += x
        return max(load)

    proj = []
    for j in jobs:
        d = [src_rt.get((j["tag"], corner_id(*c))) for c in j["corners"]]
        rts = [x * ratio for x in d] if (ratio is not None and all(d)) else None
        est = makespan(rts) + overhead if rts is not None else None
        slow = max(rts) + overhead if rts is not None else None
        proj.append({"tag": j["tag"], "job": j["job"], "pilot": j["pilot"], "n_points": len(d), "default_corner_sum_s": sum(d) if all(d) else None,
                     "projected_elapsed_s": est, "over_limit": None if est is None else est > limit_s,
                     "slowest_corner_projected_s": slow, "corner_over_limit": None if slow is None else slow > limit_s})
    return {"basis": "per-corner pilot runtime over the same point's default-deck runtime (largest measured ratio, applied to every corner), "
                     "list-scheduled on the smallest whole-job parallelism the source record shows, plus the largest observed job overhead",
            "limit_s": limit_s, "workers": workers, "overhead_s": overhead, "ratio": ratio, "worst_measured_ratio": worst, "lower_bound_ratio": lb,
            "lower_bound": bool(lost), "pilots": list(pilots.values()), "lost_pilots": lost, "projection": proj,
            "n_over_limit": sum(1 for x in proj if x["over_limit"]),
            "n_unprojected": sum(1 for x in proj if x["over_limit"] is None),
            "n_corner_over_limit": sum(1 for x in proj if x["corner_over_limit"]),
            "points_no_split_can_fit": sum(x["n_points"] for x in proj if x["corner_over_limit"])}


def cmd_cost(args) -> int:
    """Pilot-based runtime projection for the tightened rerun (no submission; reads pilot reports of an existing run)."""
    man = sim_common.load_manifest(MANIFEST)
    rr = man.get("tightened_rerun") or {}
    run_dir = BUILD / args.run_id
    meta = json.loads((run_dir / "run.json").read_text())
    src_rec = json.loads((REPO_ROOT / rr["source_record"]).read_text())
    limit = float(args.limit_s) if args.limit_s else float(rr.get("job_limit_s", 7200))
    limit_source = f"--limit-s {args.limit_s:g} ({args.limit_note or 'no note given'})" if args.limit_s else f"{MANIFEST.name} tightened_rerun.job_limit_s"
    now = datetime.now(timezone.utc)
    if job_split_of(man):
        pilots = read_pilot_jobs(man, run_dir)
        if not pilots:
            raise SystemExit(f"no usable pilot job report under {run_dir}")
        jobs = [j for r in plan_requests(man) if r["tag"] in set(selected_rerun_tags(man)) for j in plan_jobs(man, r)]
        res = project_job_cost(src_rec, pilots, jobs, limit)
        res["groups_per_job"] = job_split_of(man).get("groups_per_job")
        for p in res["pilots"]:
            print(f"pilot {p['tag']}/{p['job']} job {p['job_id']} ({p['state']}) elapsed {fmt(p['elapsed_seconds'], '.0f')} s; "
                  + ("HIT THE JOB LIMIT, corner runtimes lost" if p["timed_out"] else "corner runtimes " + ", ".join(f"{cid} {fmt(rt, '.0f')} s" for cid, rt in p["corners"].items())))
        for x in res["lost_pilots"]:
            if x["lower_bound_ratio"]:
                print(f"  {x['pilot']}: ratio is at least x{x['lower_bound_ratio']:.2f} (lower bound from a {fmt(x['elapsed_s'], '.0f')} s timeout)")
        print(f"ratio x{'>=' if res['lower_bound'] else ''}{fmt(res['ratio'], '.2f')}{' (LOWER BOUND: a pilot hit the job limit)' if res['lower_bound'] else ''}"
              f" on {res['workers']} runner(s); job overhead {fmt(res['overhead_s'], '.0f')} s; limit {res['limit_s']:.0f} s")
        for x in res["projection"]:
            print(f"  {x['job']:<58} {x['n_points']:>2} pts  default sum {fmt(x['default_corner_sum_s'], '.0f'):>6} s -> projected {fmt(x['projected_elapsed_s'], '.0f'):>6} s"
                  f"{'  OVER LIMIT' if x['over_limit'] else ''}{'  CORNER ALONE OVER LIMIT' if x['corner_over_limit'] else ''}{'  (pilot)' if x['pilot'] else ''}")
        print(f"{res['n_over_limit']} job(s) projected over the limit; {res['n_corner_over_limit']} job(s) ({res['points_no_split_can_fit']} point(s)) hold a corner "
              f"that alone outruns it; {res['n_unprojected']} not projected")
    else:
        pilots = {}
        for tag in selected_rerun_tags(man):
            rp = run_dir / tag / "report.json"
            if not sim_common.report_usable(rp) or _client_only_report(rp):
                continue  # as in read_pilot_jobs: a polled-out or reclaimed pilot measured nothing
            rep = json.loads(rp.read_text())
            remote = (rep.get("environment") or {}).get("remote") or {}
            timed_out = remote.get("state") == "timeout" or any(dg.get("code") == "batch_job_timeout" for c in rep.get("corners", []) for dg in c.get("diagnostics", []))
            pilots[tag] = {"elapsed_s": remote.get("elapsed_seconds"), "corner_runtime_sum_s": sum((c.get("runtime_s") or 0.0) for c in rep.get("corners", [])),
                           "timed_out": timed_out, "job_id": remote.get("job_id"), "instance_type": remote.get("instance_type"), "state": remote.get("state")}
        if not pilots:
            raise SystemExit(f"no usable pilot report under {run_dir}")
        res = project_cost(src_rec, pilots, selected_rerun_tags(man), limit)
        res["limit_source"] = limit_source
        for p in res["pilots"]:
            p.update({k: pilots[p["tag"]][k] for k in ("job_id", "instance_type", "state")})
        for p in res["pilots"]:
            print(f"pilot {p['tag']:<36} job {p['job_id']} ({p['state']}) elapsed {fmt(p['default_elapsed_s'], '.0f')} -> {fmt(p['tightened_elapsed_s'], '.0f')} s "
                  f"(x{'>=' if p['timed_out'] else ''}{fmt(p['elapsed_ratio'], '.2f')}); corner-sum x{fmt(p['corner_sum_ratio'], '.2f')}")
        print(f"worst ratio x{'>=' if res['lower_bound'] else ''}{fmt(res['worst_ratio'], '.2f')}{' (LOWER BOUND: a pilot hit the job limit)' if res['lower_bound'] else ''}; limit {res['limit_s']:.0f} s")
        for p in res["projection"]:
            print(f"  {p['tag']:<36} default {fmt(p['default_elapsed_s'], '.0f'):>6} s -> projected {fmt(p['projected_tightened_elapsed_s'], '.0f'):>6} s"
                  f"{'  OVER LIMIT' if p['over_limit'] else ''}{'  (pilot)' if p['pilot'] else ''}")
        print(f"{res['n_over_limit']} request(s) projected over the limit")
    res.update({"at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "run_id": args.run_id, "solver_variant": meta.get("solver_variant"), "source_record": rr["source_record"],
                "scope": "jobs" if job_split_of(man) else "requests"})
    res.setdefault("limit_source", limit_source)
    out = run_dir / f"cost-projection-{now:%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(res, indent=2) + "\n")
    print(f"written {out}")
    return 0


def cmd_restore(args) -> int:
    """Rebuild a run directory from its launch ledger: the explicit form of what ``collect`` and ``run --retry-failed`` do first."""
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    rp = run_dir / "run.json"
    variant_key = args.variant or (json.loads(rp.read_text()).get("solver_variant") if rp.is_file() else None)
    if not variant_key:
        raise SystemExit(f"give --variant: run {args.run_id} has no run.json to read it from")
    variant_of(man, variant_key)
    if not ledger_read(args.run_id) and not unrecorded_launches(run_dir):
        raise SystemExit(f"run {args.run_id} has no launch ledger at {ledger_path(args.run_id)}")
    res = restore_run(args.run_id, run_dir, man, variant_key)
    if not ledger_read(args.run_id):
        raise SystemExit(f"run {args.run_id} has no launch ledger at {ledger_path(args.run_id)}: its unrecorded launch could not be written")
    jobs = ledger_jobs(args.run_id)
    print(f"run {args.run_id}: {res['events']} ledger event(s) over {len(jobs)} declared job(s); rebuilt {len(res['created'])} job director(y/ies) "
          f"and fetched {len(res['grades'])} stored grade cache(s) under {run_dir} from {_rel(ledger_path(args.run_id))}; "
          f"{len(pending_launches(args.run_id, run_dir))} launched and not collected (`collect --run-id {args.run_id}` attaches to them); nothing launched")
    for key in res["created"]:
        print(f"  restored {key}: fleet job {jobs[key]['fleet_job_id']}")
    for key in res["grades"]:
        print(f"  fetched grade cache {key}")
    for name in res["projections"]:
        print(f"  restored pilot cost projection {name}")
    return 0


def adopted_source(args) -> dict:
    """The git state of the commit adopted jobs were launched from, resolved with git; never assumed open or pushed."""
    sha = (args.source_sha or "").strip()
    if not sha:
        raise SystemExit("--source-sha is required: the commit the adopted jobs were launched from (the run refuses a dirty or unpushed tree at submit)")
    p = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "--verify", "--quiet", sha + "^{commit}"], capture_output=True, text=True)
    full = p.stdout.strip()
    if p.returncode != 0 or len(full) != 40:
        raise SystemExit(f"--source-sha {sha!r} is not a commit of this repository")
    contains = subprocess.run(["git", "-C", str(REPO_ROOT), "branch", "-r", "--contains", full], capture_output=True, text=True).stdout
    return {"sha": full[:7], "sha_full": full, "branch": None, "dirty": False, "pushed_to_remote": bool(contains.strip()),
            "remote_branches": [b.strip() for b in contains.splitlines()][:5],
            "basis": "the commit named by --source-sha, resolved with git; the run refuses a dirty or unpushed tree at submit"}


def fleet_job_other_run(fleet_job_id: str, run_id: str) -> str | None:
    """The other run whose launch ledger already records ``fleet_job_id`` as launched or adopted, else None.  A fleet job belongs to the run
    that launched it: another run must neither adopt nor abandon it, and it can never be the lost submit of this run's attempt."""
    for p in sorted((HERE / LEDGER_NAME).glob("*.jsonl")):
        if p.stem == run_id:
            continue
        if any(e.get("fleet_job_id") == fleet_job_id and e.get("event") in LAUNCH_EVENTS for e in ledger_read(p.stem)):
            return p.stem
    return None


def cmd_adopt(args) -> int:
    """Register fleet jobs launched by a step whose run directory is gone (their receipts stranded on another host).

    ``--job-inputs DIR`` holds, per fleet job, the inputs klt uploaded for it -- ``DIR/<fleet job id>/netlist.cir`` and
    ``DIR/<fleet job id>/request.json``, read from the job's S3 prefix ``inputs/`` -- and optionally ``DIR/index.json``
    (``{fleet job id: {...}}``, e.g. the prefix's upload time and ``status.json`` as read; kept as evidence).  Each job is
    matched to the ONE declared job whose regenerated deck hashes to its uploaded deck and whose corner matrix is its
    uploaded request's; every other key of the uploaded request must equal the regenerated one.  Every declared request's
    deck is built once per invocation (all of a request's jobs run the same deck) and indexed by digest under each of its
    jobs; the deck that matched is the one written and the one whose digest the ledger entry names, so the local deck is
    never a later read of the DUT export than the deck the fleet ran.  A fleet job named with
    ``--abandon`` is recorded as abandoned (``--abandon-reason``) and nothing is written for it.  Every adopted job is
    appended to the run's launch ledger as an ``adopted`` event and its job directory is rebuilt (deck, request, a receipt
    naming the fleet job id), so ``collect`` attaches to it.  Launches nothing; an existing job directory is never touched.
    """
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    rp = run_dir / "run.json"
    meta = json.loads(rp.read_text()) if rp.is_file() else {}
    variant_key = args.variant or meta.get("solver_variant")
    if not variant_key:
        raise SystemExit("give --variant: the solver variant the adopted jobs were launched with (run.json is absent)")
    if meta and meta.get("solver_variant") != variant_key:
        raise SystemExit(f"run {args.run_id} was submitted with solver variant '{meta.get('solver_variant')}'; refusing to mix variants in one run")
    variant_of(man, variant_key)
    refuse_ledger_variant_mismatch(args.run_id, variant_key, "adopt jobs")  # before any receipt or ledger event is written
    explicit = deck_source_from_args(args)
    # one deck source per run: run.json and every launched/adopted ledger event must agree with it (run.json may be gone)
    seen = {json.dumps(e.get("deck_source"), sort_keys=True): e.get("deck_source")
            for e in provenance_events(ledger_read(args.run_id))}
    recorded = [meta.get("deck_source")] if meta else []
    recorded += list(seen.values())
    source = explicit if explicit is not None else (recorded[0] if recorded else None)
    for prior in recorded:
        if prior != source:
            raise SystemExit(f"run {args.run_id} was submitted with {source_text(prior)}; refusing to adopt jobs under {source_text(source)} "
                             "(one deck source per run)")
    refuse_variant_beside_frozen(source, variant_key)
    ids = sorted(p.name for p in args.job_inputs.iterdir() if p.is_dir()) if args.job_inputs.is_dir() else []
    if not ids:
        raise SystemExit(f"--job-inputs {args.job_inputs} holds no <fleet job id>/ directory")
    if args.lost_attempt is not None and not (args.attempt_evidence or "").strip():
        raise SystemExit("--lost-attempt needs --attempt-evidence: the record that ties the fleet job to that submission attempt (e.g. the client's submit log naming the job id)")
    unknown = set(args.abandon or []) - set(ids)
    if unknown:
        raise SystemExit(f"--abandon names fleet job(s) absent from --job-inputs: {sorted(unknown)}")
    index_path = args.job_inputs / "index.json"
    index = json.loads(index_path.read_text()) if index_path.is_file() else {}
    source_sha = adopted_source(args)
    head = None if is_frozen(source) else tb_netlist_head(run_dir / "adopt", cr.resolve_pdk(cr.load_pin()))
    decks: dict = {}
    for r in declared_requests(man, variant_key):
        deck = deck_of(source, head, r, man, variant_key)
        deck_sha = _sha(deck)
        for j in plan_jobs(man, r):
            decks.setdefault(deck_sha, []).append((r, j, deck))
    # outstanding submit attempts are reconciled from their own files BEFORE adoption writes or archives any receipt: a dead submitter's marker
    # becomes its ledger event (a lost attempt stays pending), a live submitter keeps its reservation (guarded per job below)
    reconcile_unrecorded(args.run_id, run_dir)
    known = ledger_jobs(args.run_id)
    adopted, abandoned, kept, incomplete = [], [], [], []

    def bind_later(key, fid, s, disposition, base):
        """The disposition of ``fid`` is already recorded: a validated ``--lost-attempt`` link given now is appended as its own event (an
        ``attempt_bound`` event, so no recorded event is edited), also for a disposition recorded before links existed.  Repeating a link
        that is already recorded writes nothing.  Returns the line to report, or None when no link was asked for."""
        if args.lost_attempt is None:
            return None
        linked = [e for e in (disposition, *s.get("attempt_bound", [])) if e.get("fleet_job_id") == fid and e.get("attempt_seq") == args.lost_attempt
                  and str(e.get("attempt_evidence") or "").strip()]
        if linked:
            return f"{key}: {fid} (already linked to lost attempt {args.lost_attempt})"
        ledger_append(args.run_id, {**base, "event": "attempt_bound"})
        return f"{key}: {fid} (disposition already recorded; link to lost attempt {args.lost_attempt} appended)"
    for fid in ids:
        d = args.job_inputs / fid
        nl, rq = d / "netlist.cir", d / "request.json"
        if not (nl.is_file() and rq.is_file()):
            raise SystemExit(f"{fid}: {d} lacks netlist.cir or request.json (the job's uploaded inputs)")
        fleet_req = json.loads(rq.read_text())
        sha = sim_common.file_sha256(nl)
        cands = [(r, j, deck) for r, j, deck in decks.get(sha, []) if fleet_req.get("corners") == job_matrix(man, j)]
        if len(cands) != 1:
            raise SystemExit(f"{fid}: its uploaded deck and corner matrix match {len(cands)} declared job(s) of the manifest, need exactly one -- refusing to guess")
        req, job, deck = cands[0]
        key = ledger_key(req["tag"], job["job"])
        # the uploaded request is validated BEFORE either disposition: an abandonment of a job whose request differs from the one this run
        # would have sent (one option off) is not this run's job to dispose of
        cap = (fleet_req.get("options") or {}).get("waveform_max_bytes")
        request = build_job_request(job, req, man, "batch", args.wait_for_capacity, cap)
        bad = [k for k in FLEET_REQUEST_KEYS if json.loads(json.dumps(request.get(k))) != fleet_req.get(k)]
        if bad:
            raise SystemExit(f"{fid}: its uploaded request differs from the regenerated one in {bad} -- refusing to adopt or abandon it as {key}")
        owner = fleet_job_other_run(fid, args.run_id)
        if owner:
            raise SystemExit(f"{fid}: run {owner}'s launch ledger records it as that run's own fleet job -- refusing to adopt or abandon it under run {args.run_id}")
        info = index.get(fid) or {}
        base = {"tag": req["tag"], "job": job["job"], "fleet_job_id": fid, "solver_variant": variant_key, "source": source_sha,
                "launched_at": info.get("uploaded_at") or args.launched_at, "evidence": args.evidence, "klt_client": sim_common.klt_version(),
                "fleet_inputs": {"netlist_sha256": sha, "request_sha256": sim_common.file_sha256(rq), "index": info}}
        s = known.get(key) or {}
        if args.lost_attempt is not None:
            lost = [e for e in ledger_read(args.run_id) if e["seq"] == args.lost_attempt and e["event"] == "refused" and ledger_key(e["tag"], e.get("job")) == key
                    and not refusal_definitive(e.get("refusal") or {})]
            if not lost:
                raise SystemExit(f"{fid}: --lost-attempt {args.lost_attempt} is not an unresolved lost submit (a non-definitive refusal) of {key} in run {args.run_id}")
            base.update({"attempt_seq": args.lost_attempt, "attempt_evidence": args.attempt_evidence})
        if fid in (args.abandon or []):
            if fid in s.get("abandoned", {}):
                kept.append(bind_later(key, fid, s, s["abandoned"][fid], base) or f"{key}: {fid} (already abandoned in the ledger)")
            else:
                # the abandonment keeps the run's deck source and capacity wait (``deck_source`` None for a run netlisted from this tree): a ledger
                # holding nothing else still rebuilds ``run.json`` for a restore and a retry under the original run id
                ledger_append(args.run_id, {**base, "event": "abandoned", "reason": args.abandon_reason, "deck_source": source,
                                            "capacity_wait_s": args.wait_for_capacity})
                abandoned.append(f"{key}: {fid}")
            continue
        if any(e.get("fleet_job_id") == fid for e in s.get("launches", [])):
            prior = next(e for e in s["launches"] if e.get("fleet_job_id") == fid)
            kept.append(bind_later(key, fid, s, prior, base) or f"{key}: {fid} (already in the ledger)")
            continue
        # the job's submit reservation (the lock a submit holds from its last look at the marker and ledger to its in-flight mark) is held from
        # the check of the marker and the CURRENT ledger below through the receipt writes and the adoption's ledger append: a submit of another
        # process that accepted the job but lost its answer leaves its marker only after this process looked, and an adoption that wrote its
        # receipt beside that marker would later be recorded against the lost attempt, hiding the accepted job (two paid launches for one job)
        with _file_lock(reservation_lock_path(run_dir, key)):
            jd = job_dir(run_dir, req, job)
            # the marker is read BEFORE the ledger, as a submit's own launch does: a submitter appends its event and only then removes its marker, so
            # a marker seen gone means the ledger read next already holds that attempt.  Read the other way round, a submit that finished between
            # the two reads (its report published, its launch recorded, its marker removed) is missed by both, and this adoption would archive
            # the new job's report to write an older upload's receipt beside it
            if (jd / UNRECORDED_NAME).is_file():  # a submit still in flight (or one reconcile could not record): its reservation is not ours to write beside
                # the supplied job is not accounted for in the ledger: the retry that holds the marker may still be refused, and a retry after
                # that would submit the job again beside the running upload.  Incomplete (exit 1) until a later adoption records it
                incomplete.append(key)
                kept.append(f"{key}: {fid} (a submit attempt of this job is outstanding in {jd.name}; adopt after it answers or its submitter is gone)")
                continue
            s = ledger_jobs(args.run_id).get(key) or {}  # the ledger now, not as read before the lock was taken
            if any(e.get("fleet_job_id") == fid for e in s.get("launches", [])):
                prior = next(e for e in s["launches"] if e.get("fleet_job_id") == fid)
                kept.append(bind_later(key, fid, s, prior, base) or f"{key}: {fid} (already in the ledger)")
                continue
            # an attempt the ledger already closed (collected, e.g. Spot-interrupted, or abandoned) is history the adopted job may sit beside;
            # one still in flight is not
            others = sorted({e["fleet_job_id"] for e in s.get("launches", [])
                             if e.get("fleet_job_id") and e.get("fleet_job_id") != fid
                             and e["fleet_job_id"] not in s.get("closed", set()) and e["fleet_job_id"] not in s.get("abandoned", {})
                             and not e.get("history_only")})
            if others:
                raise SystemExit(f"{key}: the launch ledger already names fleet job(s) {others} for this job; refusing to adopt {fid} beside them")
            # which launch is current is decided BEFORE any evidence is archived: the ledger orders launches by the fleet's own upload time, so an
            # upload older than a launch the ledger already holds is history, never the job's current attempt.  Its adoption is recorded (the job
            # is accounted for) and the directory is left alone: the newer launch's receipt and report stay where ``collect`` reads them
            # (same ordering as the ledger's: ``launch_time``).  An upload whose time is unknown cannot be shown to be the newer one, so against
            # any launch the ledger holds it is history too: the evidence already in the directory is never archived on a guess
            mine_at = _parse_utc(base["launched_at"])
            newer = [e["fleet_job_id"] for e in s.get("launches", []) if mine_at is None or ((launch_time(e) or _EPOCH) > mine_at)]
            if newer:
                if not fleet_job_finished(info, request):
                    # a job that may still be running has no collection or retry guard once it is only history: recording it would let
                    # ``run --retry-failed`` submit the job again beside it.  Its disposition has to be known first
                    incomplete.append(key)
                    kept.append(f"{key}: {fid} (not adopted: its upload is older than launch {newer[-1]} the ledger holds, but the fleet reports it "
                                f"{info.get('state') or 'in no known state'}, so it may still produce a report; adopt it once it is done, or --abandon it)")
                    continue
                history = {"schema_version": 1, "status": "submitted", "job_id": fid, "unit_count": len(job["corners"]), "launched_at": base["launched_at"],
                           "request_sha256": base["fleet_inputs"]["request_sha256"], "adopted": {"at_utc": _utc(), "evidence": args.evidence}}
                adopted_ev = {**base, "event": "adopted", "capacity_wait_s": args.wait_for_capacity, "waveform_max_bytes": cap,
                              "netlist_sha256": sha, "request_sha256": _sha(_json_text(request)), "receipt": history,
                              "history_only": True, "fleet_final_state": info.get("state")}
                if source is not None:
                    adopted_ev["deck_source"] = source
                ledger_append(args.run_id, adopted_ev)
                kept.append(f"{key}: {fid} (recorded as history only: its upload is older than launch {newer[-1]} the ledger already holds; "
                            f"{jd.name} keeps that launch's receipt and report)")
                continue
            held = (_receipt_body(jd, "job.json") or {}).get("job_id")
            if ((jd / "job.json").is_file() and (not held or held in s.get("closed", set()) or held in s.get("abandoned", {}))
                    or (not (jd / "job.json").is_file() and report_of_earlier_attempt(jd / "report.json", fid))):
                # a receipt that names no fleet job (a refused or lost submit), or a fleet job the ledger already closed, is an earlier
                # attempt of this job, not the adopted one: archived as attemptN/ (with its report) so the adopted job's receipt can take its place.
                # A blocking submit leaves no receipt, only its own answer (empty, or a generic failure): that report is the lost attempt's, kept
                # in the archive beside the evidence, and never stands in for the adopted job's.  A report that names the adopted job stays
                sim_common._archive_attempt(jd)
            own = held == fid or report_of_job(jd / "report.json", fid)  # local evidence that IS the adopted job (an earlier adoption whose ledger write failed)
            if ((jd / "job.json").is_file() or (jd / "report.json").is_file()) and not own:
                incomplete.append(key)  # a different local receipt survives: the supplied job is not in the ledger yet
                kept.append(f"{key}: {jd.name} already has a receipt or a report here")
                continue
            if own:
                # finish the adoption: reconcile the matching receipt or report with the ledger, once.  The inputs on disk must be the ones adopted
                for name, text in (("netlist.spice", deck), ("request.json", _json_text(request))):
                    if (jd / name).is_file() and _sha((jd / name).read_text()) != _sha(text):
                        raise SystemExit(f"{key}: {jd.name}/{name} differs from the inputs of fleet job {fid} -- refusing to record the adoption over other evidence")
                jd.mkdir(parents=True, exist_ok=True)
                (jd / "netlist.spice").write_text(deck)
                (jd / "request.json").write_text(_json_text(request))
                (jd / "fleet-inputs").mkdir(exist_ok=True)
                shutil.copyfile(nl, jd / "fleet-inputs" / "netlist.cir")
                shutil.copyfile(rq, jd / "fleet-inputs" / "request.json")
                receipt = _receipt_body(jd, "job.json") or {"schema_version": 1, "status": "submitted", "job_id": fid, "unit_count": len(job["corners"]),
                                                           "launched_at": base["launched_at"], "request_sha256": base["fleet_inputs"]["request_sha256"],
                                                           "adopted": {"at_utc": _utc(), "evidence": args.evidence}}
                if not (jd / "job.json").is_file():  # a report alone: the receipt `collect` attaches with
                    (jd / "job.json").write_text(_json_text(receipt))
                adopted_ev = {**base, "event": "adopted", "capacity_wait_s": args.wait_for_capacity, "waveform_max_bytes": cap,
                              "netlist_sha256": sha, "request_sha256": _sha(_json_text(request)), "receipt": receipt}
                if source is not None:
                    adopted_ev["deck_source"] = source
                ledger_append(args.run_id, adopted_ev)
                adopted.append(f"{key}: {fid} (local receipt or report reconciled with the ledger)")
                continue
            jd.mkdir(parents=True, exist_ok=True)
            (jd / "netlist.spice").write_text(deck)
            (jd / "request.json").write_text(_json_text(request))
            (jd / "fleet-inputs").mkdir(exist_ok=True)
            shutil.copyfile(nl, jd / "fleet-inputs" / "netlist.cir")
            shutil.copyfile(rq, jd / "fleet-inputs" / "request.json")
            receipt = {"schema_version": 1, "status": "submitted", "job_id": fid, "unit_count": len(job["corners"]), "launched_at": base["launched_at"],
                       "request_sha256": base["fleet_inputs"]["request_sha256"], "adopted": {"at_utc": _utc(), "evidence": args.evidence}}
            (jd / "job.json").write_text(_json_text(receipt))
            adopted_ev = {**base, "event": "adopted", "capacity_wait_s": args.wait_for_capacity, "waveform_max_bytes": cap,
                          "netlist_sha256": sha, "request_sha256": _sha(_json_text(request)), "receipt": receipt}
            if source is not None:
                adopted_ev["deck_source"] = source
            ledger_append(args.run_id, adopted_ev)
            adopted.append(f"{key}: {fid}")
    run_json = _run_json_from_ledger(args.run_id, run_dir, man, variant_key)
    print(f"run {args.run_id}: adopted {len(adopted)} fleet job(s), {len(abandoned)} abandoned, {len(kept)} left as they are; ledger {_rel(ledger_path(args.run_id))}")
    for line in adopted:
        print(f"  adopted   {line}")
    for line in abandoned:
        print(f"  abandoned {line}")
    for line in kept:
        print(f"  kept      {line}")
    if run_json:
        print(f"run.json written from the ledger: source {run_json['source'].get('sha_full')}, solver variant {variant_key}")
    print(f"nothing launched; `collect --run-id {args.run_id}` attaches to the adopted jobs")
    if incomplete:
        # an automated caller must stop before a retry: the job the fleet still reports as live is not yet resolved
        print(f"INCOMPLETE: {len(incomplete)} job(s) not resolved ({', '.join(incomplete)}); adopt once done or --abandon, do not retry", file=sys.stderr)
        return 1
    return 0


def cmd_unbind(args) -> int:
    """Withdraw the link between a lost submit and a fleet job: the evidence recorded for it does not tie that job to that submission.

    Appends one ``attempt_unbound`` event (no recorded event is edited) that names the attempt (``--lost-attempt``, the ledger seq of the
    non-definitive refusal), the fleet job and the events whose link it withdraws.  From then on those links settle nothing: the attempt is an
    unresolved lost submit again (``uncertain``), its job is held against a further launch, and a record names it.  The fleet job's own
    disposition (abandoned, adopted) and every launch, report and grade stay as recorded.  A link given afterwards with the record that ties
    the job to the attempt (``adopt --lost-attempt --attempt-evidence``) settles it again.  Launches nothing."""
    reason = (args.reason or "").strip()
    if not reason:
        raise SystemExit("--reason is required: why the recorded evidence does not tie the fleet job to that submission attempt")
    lost = next((e for e in ledger_read(args.run_id) if e["seq"] == args.lost_attempt and e["event"] == "refused"
                 and not refusal_definitive(e.get("refusal") or {})), None)
    if lost is None:
        raise SystemExit(f"--lost-attempt {args.lost_attempt} is not a lost submit (a non-definitive refusal) of run {args.run_id}")
    key = ledger_key(lost["tag"], lost.get("job"))
    s = ledger_jobs(args.run_id)[key]
    links = sorted((e for e in [*s.get("adopted", []), *s.get("abandoned", {}).values(), *s.get("attempt_bound", [])]
                    if e.get("fleet_job_id") == args.fleet_job and e.get("attempt_seq") == args.lost_attempt and str(e.get("attempt_evidence") or "").strip()),
                   key=lambda e: e["seq"])
    if not links:
        raise SystemExit(f"{key}: the ledger holds no link between lost attempt {args.lost_attempt} and fleet job {args.fleet_job} -- nothing to withdraw")
    done = [w for w in s.get(UNBOUND_EVENT, []) if w.get("attempt_seq") == args.lost_attempt and w.get("fleet_job_id") == args.fleet_job and w["seq"] > links[-1]["seq"]]
    if done:
        print(f"{key}: the link between lost attempt {args.lost_attempt} and {args.fleet_job} is already withdrawn (seq {done[-1]['seq']}); nothing appended")
        return 0
    row = ledger_append(args.run_id, {"event": UNBOUND_EVENT, "tag": lost["tag"], "job": lost.get("job"), "fleet_job_id": args.fleet_job,
                                      "attempt_seq": args.lost_attempt, "withdraws_seq": [e["seq"] for e in links],
                                      "withdrawn_evidence": sorted({str(e["attempt_evidence"]) for e in links}), "reason": reason, "observed": args.observed})
    now = ledger_jobs(args.run_id)[key]
    print(f"{key}: link between lost attempt {args.lost_attempt} and {args.fleet_job} withdrawn (seq {row['seq']}, withdraws {row['withdraws_seq']}); "
          f"the attempt is {'unresolved' if any(e['seq'] == args.lost_attempt for e in now['unresolved_attempts']) else 'still settled by another link'}; nothing launched")
    return 0


def cmd_amend_ledger(args) -> int:
    """Re-read a written record's launch-ledger citation from the run's ledger as it stands now.

    A record cites the ledger as it was when the record was written.  While the only events appended since re-state what is known about a
    submit attempt (``AMENDABLE_EVENTS``: a link given or withdrawn), no launch, report or grade has changed, and the record can say what the
    ledger now says without being graded again: its ``launch_ledger`` block and each declared job's ``launch`` standing are replaced by the
    ledger's present summary, and the change is kept under ``amendments`` (when, at which commit, why, both ledger digests, each changed
    standing before and after).  Refused unless the tree is clean, the ledger the record cites is a byte-for-byte prefix of the present one,
    every appended event is amendable and no job's launch, fleet job or collection differs.  The Markdown twin is patched with the rendering's
    own difference, so every other line keeps its bytes.  Launches nothing and stores nothing; points, summary and mapping are not touched."""
    reason = (args.reason or "").strip()
    if not reason:
        raise SystemExit("--reason is required: why the record's launch-ledger citation is re-read")
    jp = HERE / "records" / f"{args.record_id}.json"
    mp = jp.with_suffix(".md")
    if not (jp.is_file() and mp.is_file()):
        raise SystemExit(f"{_rel(jp)} or its Markdown twin does not exist")
    rec = json.loads(jp.read_text())
    old, run_id = rec.get("launch_ledger"), (rec.get("run_meta") or {}).get("run_id")
    if not old or not run_id:
        raise SystemExit(f"record {args.record_id} cites no launch ledger")
    p = ledger_path(run_id)
    if _rel(p) != old["path"] or not p.is_file():
        raise SystemExit(f"record {args.record_id} cites {old['path']}, which is not the ledger of its run {run_id} here ({_rel(p)})")
    events = ledger_read(run_id)
    lines = p.read_bytes().splitlines(keepends=True)
    if len(lines) != len(events) or len(events) < old["events"] or _sha(b"".join(lines[:old["events"]])) != old["sha256"]:
        raise SystemExit(f"the ledger record {args.record_id} cites ({old['events']} event(s), sha256 {old['sha256']}) is not a prefix of {_rel(p)} as it stands -- "
                         "refusing: a ledger is only ever appended to")
    appended = events[old["events"]:]
    if not appended:
        print(f"record {args.record_id}: its launch-ledger citation is current ({old['events']} event(s)); nothing amended")
        return 0
    other = sorted({e["event"] for e in appended} - set(AMENDABLE_EVENTS))
    if other:
        raise SystemExit(f"record {args.record_id}: {other} event(s) were appended to {_rel(p)} since it was written -- they change what was launched, collected or "
                         "graded, which only a new record can state")
    gi = source_state()
    if gi.get("dirty"):
        raise SystemExit("refusing to amend a record from a dirty tree: commit the ledger (and the driver) first, so the amendment names the commit it was made at")
    new = ledger_summary(run_id)
    changed = {}
    if set(new["jobs"]) != set(old["jobs"]):
        raise SystemExit(f"record {args.record_id}: the declared jobs of the ledger differ from the ones it cites -- refusing")
    for k, a in old["jobs"].items():
        b = new["jobs"][k]
        moved = sorted(f for f in set(a) | set(b) if a.get(f) != b.get(f))
        if set(moved) - {"uncertain", "last_event"}:
            raise SystemExit(f"record {args.record_id}: {k} differs in {moved} -- more than the standing of a submit attempt; refusing")
        if moved:
            changed[k] = {"before": a, "after": b}
    before_md = render_md(rec).splitlines()
    amended = json.loads(json.dumps(rec))
    amended["launch_ledger"] = new
    for q in amended["requests"]:
        for row in [q, *(q.get("jobs") or [])]:
            if "launch" in row:
                row["launch"] = new["jobs"].get(ledger_key(q["tag"], row.get("job") if row is not q else None), row["launch"])
    counts: dict = {}
    for e in appended:
        counts[e["event"]] = counts.get(e["event"], 0) + 1
    amended.setdefault("amendments", []).append({
        "kind": "launch_ledger", "at_utc": _utc(), "host": _host(), "author": args.author or cr.default_author(),
        "git": {k: gi.get(k) for k in ("sha", "sha_full", "branch", "dirty")}, "reason": reason,
        "launch_ledger_before": {k: old.get(k) for k in ("path", "sha256", "events", "event_counts")},
        "launch_ledger_after": {k: new.get(k) for k in ("path", "sha256", "events", "event_counts")},
        "appended_seqs": [e["seq"] for e in appended], "appended_event_counts": counts, "jobs_changed": changed,
        "unchanged": "points, summary, per-request fleet outcomes, predecessor-to-successor mapping, stored evidence"})
    after_md = render_md(amended).splitlines()
    text = mp.read_text()
    cur = text.splitlines()
    if "\n".join(cur) + "\n" != text or len(cur) != len(before_md):
        raise SystemExit(f"{_rel(mp)} is not this driver's rendering of its JSON twin (line count) -- refusing to patch it")
    out: list[str] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=before_md, b=after_md, autojunk=False).get_opcodes():
        if op == "equal":
            out += cur[i1:i2]
            continue
        if cur[i1:i2] != before_md[i1:i2]:  # a line the amendment rewrites must be the rendering's own (key order aside, every line is)
            raise SystemExit(f"{_rel(mp)}: line(s) {i1 + 1}-{i2} are not this driver's rendering of the JSON twin -- refusing to patch them")
        out += after_md[j1:j2]
    jp.write_text(json.dumps(amended, indent=1, sort_keys=True, default=float) + "\n")
    mp.write_text("\n".join(out) + "\n")
    print(f"record {args.record_id}: launch-ledger citation re-read ({old['events']} -> {new['events']} event(s)); standing changed for {len(changed)} job(s); "
          f"{len(new.get('unresolved_attempts') or [])} unresolved lost submit(s); points and summary untouched")
    return 0


def cmd_probe(args) -> int:
    """ONE single-corner local request for netlist/channel validation.  Never a grid."""
    man = sim_common.load_manifest(MANIFEST)
    pdk = cr.resolve_pdk(cr.load_pin())
    reqs = {r["tag"]: r for r in plan_requests(man)}
    if args.tag not in reqs:
        raise SystemExit(f"unknown request tag {args.tag}")
    req = reqs[args.tag]
    proc, temp, vf = args.process or "tt", 27.0 if args.temp is None else args.temp, 3.3 if args.supply is None else args.supply
    if (proc, temp, vf) not in corners_of(man):
        raise SystemExit(f"probe corner {proc}/{temp:g}C/{vf:g}V is not in the declared corner matrix")
    d = BUILD / "probe" / f"{args.tag}{'-' + args.variant if args.variant else ''}-{corner_id(proc, temp, vf)}{'-fleeteq' if args.fleet_equivalent else ''}"
    d.mkdir(parents=True, exist_ok=True)
    source = deck_source_from_args(args)
    refuse_variant_beside_frozen(source, args.variant or "default")
    head = None if is_frozen(source) else tb_netlist_head(d, pdk)
    (d / "netlist.spice").write_text(deck_of(source, head, req, man, args.variant))
    r = build_request(req, man, "local")
    r["corners"] = {"process": [proc], "supply_v": {"vset": [vf]}, "temperature_c": [temp]}
    if args.tstop:  # channel/netlist validation only: a truncated record is never graded or recorded
        r["analysis"]["args"] = f"1e-6 {args.tstop:g} 0 5e-6"
        r["measurements"] = []
    if not args.fleet_equivalent:
        r["options"]["ngspice_init"] = sim_common.spiceinit_lines(SIM_DIR)
    # --fleet-equivalent: no ngspice_init, exactly as the fleet runner executes the deck (it ignores
    # options.ngspice_init, so ngspice falls back to its default SPARSE solver) -- for like-for-like timing
    (d / "request.json").write_text(json.dumps(r, indent=2) + "\n")
    say(f"[probe] one LOCAL corner {corner_id(proc, temp, vf)} for {args.tag} (variant {args.variant or 'default'}"
        + (f", {source_text(source)}" if is_frozen(source) else "") + ")")
    p = sim_common.run_local_probe(d)
    print(f"exit {p.returncode}; {d}")
    return 0


# --------------------------------------------------------------------------
# record
# --------------------------------------------------------------------------


def _uncovered(req: dict, job: dict, p, t, v, why: str, job_id=None) -> dict:
    return {"id": corner_id(p, t, v), "tag": req["tag"], "process": p, "temperature_c": t, "supply_v": v, "outcome": "NOT_COVERED",
            "job": job["job"], "job_id": job_id, "reason": why}


def _point_log_header(label: str, st: dict, tstop: float):
    """The per-point ``.log`` header of one job: ``label`` is the job id, or the request tag without a split."""
    def log_header(c, pt, proc, temp, vf):
        return [f"# point: {SLUG} {label} {pt['id']}",
                f"# process={proc} temp={cr.fmt_temp(temp)}C start_supply={vf:.2f}V vlow={st['vlow']:g} hold={st['th']:g}s fall={st['sf']:g}V/s recovery={st['sr']:g}V/s tstop={tstop:.6g}s",
                f"# klt status: {c.get('status')}   runtime on runner: {c.get('runtime_s')} s   outcome: {pt['outcome']}"]
    return log_header


def _refuse_broken_partition(req: dict, job: dict, d: Path, mine: set, claimed: set) -> None:
    """Refuse a job report that names a corner outside the job, or one another declared job (or this report twice) already delivered.

    Read before the walk, so a broken partition refuses the request before any trace or log is written.
    """
    rp = d / "report.json"
    if not sim_common.report_usable(rp):
        return
    seen = set()
    for c in json.loads(rp.read_text()).get("corners", []):
        cid = corner_id(c["process"], c["temperature_c"], c["supply_v"]["vset"])
        if cid not in mine:
            raise SystemExit(f"{req['tag']}/{job_label(job)}: the report names corner {cid} outside this job's declared corners -- refusing a broken partition")
        if cid in claimed or cid in seen:
            raise SystemExit(f"{req['tag']}: corner {cid} is reported by more than one declared job -- refusing a broken partition")
        seen.add(cid)
    claimed |= seen


def _walk_job(req: dict, job: dict, run_dir: Path, man: dict, row: dict, corners_dir: Path | None, write: bool, subdir: str | None) -> dict:
    """One declared job's walk: the request's grade, compress and trace callbacks over the job's own directory and corners.

    ``subdir`` None walks the request's own directory (no declared split); a split passes the job id.  The
    one grading path of this driver, shared by ``analyze_request`` (the record) and ``grade_job`` (a job
    graded as it is collected).
    """
    st = stim_of(req)
    t_obs = man["stimulus"]["observation_after_recovery_s"]
    return sim_common.walk_request(
        req, run_dir, REPO_ROOT, job["corners"], row, st["t0"],
        grade=lambda wave, vf: bc.analyze(wave, vf, st, t_obs),
        compress=bc.compress, transitions=bc.transitions_from_stored, write_trace=bc.write_trace,
        log_header=_point_log_header(job_label(job), st, tstop_of(req, man)),
        row_keys={"job": job["job"]},
        point_fields=lambda c, log_text: {"netlist_klu_announced": True if "Using KLU as Direct Linear Solver" in log_text else (False if log_text else None)},
        corners_dir=corners_dir, write=write, subdir=subdir, out_name=job_label(job))


def _waveform_paths(d: Path, rep: dict) -> list[Path]:
    """The waveform files a collected report names under its job directory: ``artifacts.waveform`` (the JSON the checker reads) and ``artifacts.raw``."""
    out = []
    for c in rep.get("corners", []) if isinstance(rep, dict) else []:
        art = c.get("artifacts") or {}
        for k in ("waveform", "raw"):
            if art.get(k):
                p = Path(art[k])
                if p.is_absolute() and d in p.parents and p not in out:
                    out.append(p)
    return out

def _refuse_pruned_waveforms(req: dict, job: dict, d: Path) -> None:
    """Refuse a report that names waveforms nobody holds: a corner would grade ERROR ``no waveform artifact`` and read as a simulation failure.

    It happens when a job's waveforms were dropped after it was graded (``collect --grade``) and the grade
    cache is stale (the report was replaced by a later attach) or gone with the run directory.  The fix is
    to attach and grade again, never to record an ERROR the runner did not produce.
    """
    rp = d / "report.json"
    if not sim_common.report_usable(rp):
        return
    try:
        rep = json.loads(rp.read_text())
    except json.JSONDecodeError:
        return
    gone = [p for p in _waveform_paths(d, rep) if not p.is_file()]
    if gone:
        raise SystemExit(f"{req['tag']}/{job_label(job)}: its report names {len(gone)} waveform file(s) that are not on disk (first: {gone[0].name}) and this "
                         "report has no fresh grade cache -- the waveforms were dropped after an earlier grade, or the run directory was rebuilt; "
                         f"attach and grade the job again: `collect --run-id <id> --grade --reattach`")


# --------------------------------------------------------------------------
# grade cache (issue #153): a job graded as it is collected
# --------------------------------------------------------------------------

GRADE_CACHE_NAME = "graded.json"


def grade_cache_dir(run_dir: Path) -> Path:
    """A run's grade cache: one directory per declared job graded by ``collect --grade`` (``graded/<job>/graded.json`` plus its ``.log`` and trace files)."""
    return run_dir / "graded"


def _client_only_report(rp: Path) -> bool:
    """A report that holds only klt's own diagnostics, no runner answer: every corner ``batch_poll_timeout`` or every corner ``batch_job_interrupted``.

    Such a report measured nothing.  A grade cached for the same bytes by an earlier driver (which walked it into ERROR rows) is never
    accepted for it, so a record reads it exactly as the corrected walk does."""
    try:
        rep = json.loads(rp.read_text())
    except (OSError, json.JSONDecodeError):
        return False
    return sim_common.body_poll_timeout(rep) or sim_common.body_corners_interrupted(rep)


def _terminal_report_on_disk(d: Path) -> bool:
    """True when job directory ``d`` holds a report a runner answered (a JSON object with per-corner results); False when it is absent or klt's own diagnostic only.

    A ``batch_poll_timeout`` or ``batch_job_interrupted`` report is the recording host's client-side record of an attach that ran out of budget; a failed attach
    that wrote nothing, a non-JSON answer or klt's error envelope (no ``corners``) is the same kind of record.  None of them is a terminal result, so none may stop a
    stored grade of the same fleet job from being restored over it (the restore sets the diagnostic aside first, ``_set_aside_unanswered_report``)."""
    rp = d / "report.json"
    return rp.is_file() and sim_common.report_usable(rp) and not _client_only_report(rp)


def _set_aside_unanswered_report(d: Path) -> Path | None:
    """Move a ``report.json`` that is not a runner's answer (see ``_terminal_report_on_disk``) to the first free ``report.unanswered-N.json`` beside it, so the
    failed attach's diagnostic survives the restore of the stored terminal report.  Returns the new path, or None when there was nothing to set aside."""
    rp = d / "report.json"
    if not rp.is_file():
        return None
    n = 1
    while (dst := d / f"report.unanswered-{n}.json").exists():
        n += 1
    shutil.move(str(rp), str(dst))
    return dst


def _fresh_grade(run_dir: Path, label: str, d: Path):
    """The cached grade of job ``label`` when it is fresh for the report in ``d`` (same sha256); None otherwise.

    None as well for a client-only report (``_client_only_report``): a cache written before that was recognised (or restored from the
    store) is a legacy grade of unrun corners, and the walk, not the cache, decides what such a report covers."""
    p = grade_cache_dir(run_dir) / label / GRADE_CACHE_NAME
    if not p.is_file() or not sim_common.report_usable(d / "report.json") or _client_only_report(d / "report.json"):
        return None
    try:
        g = json.loads(p.read_text())
    except json.JSONDecodeError:
        return None
    return g if isinstance(g, dict) and g.get("report_sha256") and g["report_sha256"] == sim_common.file_sha256(d / "report.json") else None


def checker_sha256() -> str:
    return sim_common.file_sha256(Path(bc.__file__))


def grading_provenance(man: dict, reqs: list[dict], run_dir: Path) -> dict:
    """Which checker graded what this record reads, as far as the evidence says.

    The commit a record is written from says nothing about a cached grade: that was made earlier, by
    whatever checker the grading host held.  A cache that recorded no checker digest counts as unknown.
    """
    known: dict = {}
    unknown = walked = 0
    for req in reqs:
        for job in plan_jobs(man, req):
            d = job_dir(run_dir, req, job)
            cached = _fresh_grade(run_dir, job_label(job), d)
            if cached is None:
                walked += _terminal_report_on_disk(d)  # klt's own poll-timeout or reclaim entries are not a job that was graded
            elif cached.get("checker_sha256"):
                known[cached["checker_sha256"]] = known.get(cached["checker_sha256"], 0) + 1
            else:
                unknown += 1
    return {"jobs_from_cache": sum(known.values()) + unknown, "cached_checker_sha256": known, "cached_checker_unknown": unknown,
            "jobs_graded_by_this_record": walked, "record_checker_sha256": checker_sha256()}


def grading_md(g: dict, gp: dict | None) -> list[str]:
    where = f"`{g['sha_full']}` (dirty when written: {g['dirty']}; pushed: {g['pushed_to_remote']})"
    if not gp or not gp["jobs_from_cache"]:
        return [f"- **Grading source commit** (checker/record written from): {where}"]
    parts = [f"{n} job(s) by checker sha256 `{sha}`" for sha, n in sorted(gp["cached_checker_sha256"].items())]
    if gp["cached_checker_unknown"]:
        parts.append(f"{gp['cached_checker_unknown']} job(s) by an **unknown** checker revision (the cache records the grading time and host, not the checker)")
    return [f"- **Record-writing commit** (this record was written from it; it does not identify the checker behind a cached grade): {where}",
            f"- **Checker revision behind the grades**: {gp['jobs_from_cache']} job(s) were read from stored grade caches: " + "; ".join(parts)
            + f". {gp['jobs_graded_by_this_record']} job(s) were graded while writing this record, by checker sha256 `{gp['record_checker_sha256']}`."]


def stage_cached_grade(run_dir: Path, label: str, corners_dir: Path | None) -> None:
    """Copy a cached job's ``.log`` and trace files into the record's evidence stage, where a fresh walk would have written them."""
    src = grade_cache_dir(run_dir) / label
    if corners_dir is None or not src.is_dir():
        return
    (corners_dir / label).mkdir(parents=True, exist_ok=True)
    for f in sorted(src.iterdir()):
        if f.is_file() and f.name != GRADE_CACHE_NAME:
            shutil.copyfile(f, corners_dir / label / f.name)


#: The key of a grade cache document that lists the waveform files a prune still has to account for (``drop_graded_waveforms``).  A cache
#: whose prune finished does not carry it.
PRUNE_PLAN = "waveforms_to_prune"


def _write_grade_doc(cache: Path, doc: dict) -> None:
    """Write a job's grade cache document whole: ``graded.json`` holds its previous content or all of the new one, never a torn file (a
    final write that fails must leave the plan it replaces readable)."""
    sim_common._write_atomic(cache / GRADE_CACHE_NAME, json.dumps(doc, indent=1, sort_keys=True, default=float) + "\n")


def drop_graded_waveforms(cache: Path, d: Path, doc: dict) -> tuple[dict, int]:
    """Remove the waveform files of the graded report in ``d`` and put the prune on record in its grade cache: ``(the cache document as
    written, the files this call removed)``.

    ``doc`` is the cache document (``graded.json``) that is fresh for the report.  Its ``waveforms_pruned`` lists the files dropped after
    the grade with the size each had, and the ``graded`` ledger event counts them.  While a prune is unfinished the document also
    carries ``PRUNE_PLAN``: the files it has yet to account for, written BEFORE the first one is removed.  A prune that stops part-way
    (an I/O error at one file, a full disk at the final write, a killed process) therefore loses neither the work that remains nor the
    size of a file that is already gone: the next call removes what is still on disk and records each planned file once, with the size
    it had when the grade was made (review 7965367257: a retry used to record zero files and leave the rest on disk).  A waveform the
    report names that is on disk and in neither list -- an attach of the same report brought it back, or the cache was written before
    the plan existed -- is sized and added to the plan first.

    Only paths the report itself names under ``d`` are removed (``_waveform_paths``).  A planned file that is still on disk afterwards
    (the report no longer names it there) stops the prune without marking it finished."""
    rep = json.loads((d / "report.json").read_text())
    paths = {str(p.relative_to(d)): p for p in _waveform_paths(d, rep)}
    done, plan = list(doc.get("waveforms_pruned") or []), list(doc.get(PRUNE_PLAN) or [])
    known = {x["file"] for x in [*done, *plan]}
    late = [{"file": rel, "bytes": p.stat().st_size} for rel, p in paths.items() if rel not in known and p.is_file()]
    if late:
        plan += late
        doc = {**doc, PRUNE_PLAN: plan}
        _write_grade_doc(cache, doc)
    removed = 0
    for p in paths.values():
        if p.is_file():
            p.unlink()
            removed += 1
    if PRUNE_PLAN in doc:
        left = [x["file"] for x in plan if (d / x["file"]).is_file()]
        if left:
            raise SystemExit(f"{d}: {len(left)} waveform file(s) the grade planned to drop are still on disk and the report does not name them there "
                             f"(first: {left[0]}) -- the prune is not marked finished")
        doc = {**{k: v for k, v in doc.items() if k != PRUNE_PLAN}, "waveforms_pruned": [*done, *plan]}
        _write_grade_doc(cache, doc)
    return doc, removed


def grade_job(run_id: str, req: dict, job: dict, run_dir: Path, man: dict) -> dict | None:
    """Grade one collected job now and drop its waveforms; returns the ``graded`` ledger event, or None without a usable report.

    A 9-point tightened job brings home 6-14 GiB of waveform (two files per corner) and the whole
    run is about 1 TiB, more than any worker holds at once.  The record needs each waveform once, so
    ``collect --grade`` runs the record's own walk (``_walk_job``: same checker, same callbacks) as
    the attach returns and keeps what the record keeps of the job -- its rows and each point's
    ``.log`` and trace -- under ``graded/<job>/``; the waveform files are removed only after the
    cache is written, and the cache names every file the prune is about to remove before the first
    one goes (``drop_graded_waveforms``), so a prune that stops part-way is finished by the next
    ``collect --grade`` with nothing lost from its counts.  ``record`` reads the cache while it is
    fresh for the job's report.
    """
    d = job_dir(run_dir, req, job)
    if not sim_common.report_usable(d / "report.json") or _client_only_report(d / "report.json"):
        return None  # nothing a runner answered: nothing to grade, publish or prune
    label = job_label(job)
    cache = grade_cache_dir(run_dir) / label
    if _fresh_grade(run_dir, label, d) is not None:
        return None  # already graded for exactly this report
    cache.mkdir(parents=True, exist_ok=True)
    checker = checker_sha256()  # the checker this grade is made with, kept in the cache for the record that reads it
    row = {"job": job["job"], "pilot": job["pilot"], "corners": [corner_id(*c) for c in job["corners"]]}
    rq = d / "request.json"
    if job["job"] is not None and rq.is_file():
        row["waveform_max_bytes"] = (json.loads(rq.read_text()).get("options") or {}).get("waveform_max_bytes")
    res = _walk_job(req, job, run_dir, man, row, grade_cache_dir(run_dir), True, job["job"])
    rep = json.loads((d / "report.json").read_text())
    doc = {"label": label, "tag": req["tag"], "job": job["job"], "fleet_job_id": row.get("job_id"), "report_sha256": sim_common.file_sha256(d / "report.json"),
           "graded_at_utc": _utc(), "host": _host(), "checker_sha256": checker, "info": res["info"], "points": res["points"], "waveforms_pruned": [],
           PRUNE_PLAN: [{"file": str(p.relative_to(d)), "bytes": p.stat().st_size} for p in _waveform_paths(d, rep) if p.is_file()]}
    _write_grade_doc(cache, doc)  # the grade and the prune it plans are on disk before the first waveform goes
    doc, _ = drop_graded_waveforms(cache, d, doc)
    return _graded_event(req, job, run_dir, doc)


def _graded_event(req: dict, job: dict, run_dir: Path, doc: dict) -> dict:
    """The ``graded`` ledger event of a job's grade: what its cache document (``graded.json``) and the report it is bound to say.

    ``grade_job`` returns it for the grade it has just made, and ``finish_grade`` builds the same event from a cache whose event never
    reached the ledger, so a grade recorded late reads exactly as one recorded at once."""
    rep = json.loads((job_dir(run_dir, req, job) / "report.json").read_text())
    remote = (rep.get("environment") or {}).get("remote") or {}
    pruned = doc.get("waveforms_pruned") or []
    return {"event": "graded", "tag": req["tag"], "job": job["job"], "fleet_job_id": doc.get("fleet_job_id"), "report_sha256": doc["report_sha256"],
            "state": remote.get("state"), "elapsed_seconds": remote.get("elapsed_seconds"), "report_status": rep.get("status"),
            "outcomes": _outcome_counts(doc["points"]), "cache": _rel(grade_cache_dir(run_dir) / job_label(job) / GRADE_CACHE_NAME),
            "waveform_files_pruned": len(pruned), "waveform_bytes_pruned": sum(x["bytes"] for x in pruned)}


STORE_EVENT = "grade_stored"
#: What ``collect --grade`` still owes a collected job (``grade_owed``): its grade can be finished from what is on disk, or needs the attach again.
GRADE_RESUME, GRADE_ATTACH = "resume", "attach"


def ledger_grade(s: dict | None, report_sha256: str | None) -> tuple[dict | None, dict | None]:
    """The ledger's grade of the report with this digest, from a job's ledger row ``s``: ``(graded event, the grade_stored event that answers it)``.

    The job's LATEST ``graded`` event is the one a restore reads (``restore_grades``), so it is the only one that counts: it is this
    report's grade when it names the report's digest, and it is stored when a ``grade_stored`` event cites its ``seq``.  Either is None
    when the ledger does not hold it."""
    ev = ((s or {}).get("graded") or [None])[-1]
    if ev is None or not report_sha256 or ev.get("report_sha256") != report_sha256:
        return None, None
    return ev, next((x for x in reversed((s or {}).get(STORE_EVENT, [])) if x.get("graded_seq") == ev["seq"]), None)


def grade_owed(s: dict | None, run_dir: Path, req: dict, job: dict) -> str | None:
    """What ``collect --grade`` still owes a job whose report is on disk and recorded as collected (``s``: its ledger row).

    None when nothing is owed: no runner answered (nothing to grade), or the ledger holds the report's ``graded`` event and the
    ``grade_stored`` event citing it.  Otherwise the grade step stopped part-way -- the ``graded`` append or the store's citation
    never reached the ledger, the put failed, or the job was collected without ``--grade`` -- and the job is not finished:

    - ``GRADE_RESUME``: what is on disk finishes it (``finish_grade``): the grade cache is fresh for the report, or every waveform
      the report names is still a file the walk can read.  Nothing is attached.
    - ``GRADE_ATTACH``: no fresh cache and a waveform the report names is gone (dropped after an earlier grade, or the report came
      from elsewhere), so only the fleet job's outputs can grade it: attached again.  Walking it instead would grade that corner
      ERROR ``no waveform artifact``, a failure the runner never reported (``_refuse_pruned_waveforms`` refuses the same for a record)."""
    d = job_dir(run_dir, req, job)
    if not _terminal_report_on_disk(d):
        return None
    gev, stored = ledger_grade(s, sim_common.file_sha256(d / "report.json"))
    if gev is not None and stored is not None:
        return None
    if _fresh_grade(run_dir, job_label(job), d) is not None:
        return GRADE_RESUME
    rep = json.loads((d / "report.json").read_text())
    # the walk's own read of a corner's waveform (``walk_request``): the path the report names, wherever it points
    named = [Path(w) for c in rep.get("corners") or [] if isinstance(c, dict) for w in [(c.get("artifacts") or {}).get("waveform")] if w]
    return GRADE_RESUME if all(w.is_file() for w in named) else GRADE_ATTACH


def finish_grade(run_id: str, req: dict, job: dict, run_dir: Path, man: dict) -> tuple[dict | None, str | None, str | None]:
    """The grade step of ``collect --grade`` for the report in a job's directory, taken up wherever it stands.

    Returns ``(graded event, None, how)`` for a grade that still has to be stored, or ``(None, why, None)`` when there is nothing to
    grade or store.  ``how`` says where the event came from:

    - ``"walk"``: graded now (``grade_job``) and appended to the ledger;
    - ``"cache"``: the grade cache is already fresh for this report but the ledger holds no ``graded`` event of it (the append failed
      after the cache was written, or the grade's waveform prune stopped part-way): the prune is finished first
      (``drop_graded_waveforms``), so no grade goes on record while a waveform of its report is still on disk, then the event is
      built from the cache and appended; nothing is graded twice;
    - ``"ledger"``: the ledger already holds the event and no ``grade_stored`` event answers it (the put, or its citation, failed).

    The caller stores every returned event (``store_grades``), so a job leaves here either stored or owed -- never skipped as done."""
    d = job_dir(run_dir, req, job)
    rp = d / "report.json"
    if not sim_common.report_usable(rp):
        return None, "no usable report to grade", None
    if _client_only_report(rp):
        return None, "klt's own interruption entries are the whole report (no runner result): nothing graded or stored", None
    gev, stored = ledger_grade(ledger_jobs(run_id).get(ledger_key(req["tag"], job["job"])), sim_common.file_sha256(rp))
    if gev is not None and stored is not None:
        return None, "already graded for this report", None
    cached = _fresh_grade(run_dir, job_label(job), d)
    if gev is not None and cached is not None:
        return gev, None, "ledger"
    # no event of this report, or one whose cache is not here to be stored: the walk when the cache is not fresh, else the cache's own event
    g = grade_job(run_id, req, job, run_dir, man)
    if g is not None:
        return ledger_append(run_id, g), None, "walk"
    cached = cached if cached is not None else _fresh_grade(run_dir, job_label(job), d)
    if cached is None:
        return None, "no usable report to grade", None
    unfinished = PRUNE_PLAN in cached
    cached, removed = drop_graded_waveforms(grade_cache_dir(run_dir) / job_label(job), d, cached)
    if unfinished or removed:
        pruned = cached["waveforms_pruned"]
        say(f"[pruned] {req['tag']}/{job_label(job)}: {removed} waveform file(s) of the graded report were still on disk and are removed now"
            + (" (the earlier grade stopped before its prune finished)" if unfinished else " (an attach brought them back after the grade, or its cache held no prune plan)")
            + f"; {len(pruned)} file(s), {sum(x['bytes'] for x in pruned)} bytes dropped in all")
    return ledger_append(run_id, _graded_event(req, job, run_dir, cached)), None, "cache"


def _manifest_grades(manifest: Path) -> dict:
    """A grade manifest's entries per job label: ``{label: {file name: {"entry": name in the manifest, "sha256": digest}}}``."""
    by_label: dict = {}
    for e in json.loads(manifest.read_text()).get("entries", []):
        parts = e["name"].split("/")
        if len(parts) >= 2:
            by_label.setdefault(parts[-2], {})[parts[-1]] = {"entry": e["name"], "sha256": e["sha256"]}
    return by_label


def _grade_files(run_dir: Path, req: dict, job: dict) -> dict:
    """What the store holds of one graded job, by entry file name: every file of its grade cache and the report the grade is bound to."""
    files = {f.name: f for f in sorted((grade_cache_dir(run_dir) / job_label(job)).iterdir()) if f.is_file()}
    files["report.json"] = job_dir(run_dir, req, job) / "report.json"
    return files


def _stored_grade(run_id: str, label: str, digests: dict) -> tuple[Path, Path, dict] | None:
    """A grade manifest of this run that already holds job ``label`` with exactly ``digests`` (entry file name -> sha256): ``(manifest, summary, entries)``.

    It is the put of an earlier ``collect --grade`` whose ``grade_stored`` event never reached the ledger (the append failed after the
    upload).  The bytes are in the store under that manifest, so the citation is all that is missing and nothing is uploaded twice.
    Only a finished put counts: ``store_run`` writes the summary last and removes both files when anything fails, so the manifest must
    have its summary beside it, and every entry must carry the digest of the file that is here now."""
    for manifest in sorted(evidence_store.MANIFEST_DIR.glob(f"{HERE.name}-{run_id}-graded-*.manifest.json"), reverse=True):
        summary = manifest.with_name(manifest.name[:-len(".manifest.json")] + ".summary.md")
        try:
            ent = _manifest_grades(manifest).get(label)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # not a grade manifest this driver can read: never cited
        if ent and summary.is_file() and {k: v["sha256"] for k, v in ent.items()} == digests:
            return manifest, summary, ent
    return None


def store_grades(run_id: str, graded: list[tuple[dict, dict, dict]], run_dir: Path) -> dict | None:
    """Put what ``collect --grade`` kept of each job into the fleet artifact store and cite it per job.

    ``graded`` is ``[(request, job, graded ledger event), ...]``.  One NEW manifest per collect
    (``manifests/artifacts/<slug>-<run-id>-graded-<UTC>.{manifest.json,summary.md}``; never merged into or edited
    afterwards, so the committed evidence stays append-only) holds every job staged under its label:
    ``graded.json``, each point's ``.log`` and trace, and the report the grade is bound to.  Each job then gets
    a ``grade_stored`` event naming the manifest and its digest, the job's entry prefix in it and the sha256 of
    every entry -- what ``restore_grades`` fetches on a host that never saw the waveforms.  The staged copy is
    removed once it is stored.  None when nothing was graded.

    A job an earlier collect already put -- a manifest of this run holds exactly the files that are here now, and only its
    ``grade_stored`` event is missing (``_stored_grade``) -- is cited from that manifest and not uploaded again.  The result's
    ``jobs`` counts the jobs put now (``manifest`` is None when there were none) and ``cited_existing`` lists the others.
    """
    if not graded:
        return None
    found = {}
    for req, job, _ in graded:
        label = job_label(job)
        hit = _stored_grade(run_id, label, {name: sim_common.file_sha256(f) for name, f in _grade_files(run_dir, req, job).items()})
        if hit is not None:
            found[label] = hit
    store_id = manifest = summary = None
    if len(found) < len(graded):
        store_id = f"{run_id}-graded-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}"
        stage = evidence_store.stage_dir_for(HERE.name, store_id)
        for req, job, _ in graded:
            if job_label(job) in found:
                continue
            dst = stage / job_label(job)
            dst.mkdir(parents=True, exist_ok=True)
            for name, f in _grade_files(run_dir, req, job).items():
                shutil.copyfile(f, dst / name)
        manifest, summary = evidence_store.store_or_exit(HERE.name, store_id, stage)
        by_label = _manifest_grades(manifest)
        shutil.rmtree(stage)
    stored, cited_existing = [], []
    for req, job, ev in graded:
        label = job_label(job)
        if label in found:
            m, sm, ent = found[label]
            sid = m.name[len(HERE.name) + 1:-len(".manifest.json")]
            cited_existing.append((ledger_key(req["tag"], job["job"]), _rel(m)))
        else:
            m, sm, sid, ent = manifest, summary, store_id, by_label.get(label)
            if not ent or "graded.json" not in ent or "report.json" not in ent:
                raise SystemExit(f"{req['tag']}/{label}: {manifest.name} holds no complete grade for this job -- refusing to cite a store that lacks it")
        stored.append(ledger_append(run_id, {"event": STORE_EVENT, "tag": req["tag"], "job": job["job"], "fleet_job_id": ev.get("fleet_job_id"), "graded_seq": ev["seq"],
                                            "report_sha256": ev["report_sha256"], "klt_client": sim_common.klt_version(),
                                            "store": {"id": sid, "manifest": _rel(m), "summary": _rel(sm), "manifest_sha256": sim_common.file_sha256(m),
                                                      "prefix": next(iter(ent.values()))["entry"].rsplit("/", 1)[0] + "/",
                                                      "entries": {k: v["sha256"] for k, v in sorted(ent.items())}}}))
    return {"id": store_id, "manifest": manifest, "summary": summary, "jobs": len(stored) - len(cited_existing), "cited_existing": cited_existing}


def _restore_settled(run_dir: Path, label: str, d: Path, store: dict) -> bool:
    """True when job directory ``d`` holds a runner's report that a restore of ``store`` (a ``grade_stored`` event's citation) must leave alone.

    A runner's report on disk is never replaced -- with one exception, which is no replacement: the report IS the stored one (its sha256 is the
    ledger's own digest of the store's ``report.json``) and the run's grade cache lacks an entry the ledger cites for it, or holds one that does
    not hash to the cited digest.  That is a restore that stopped part-way (a move failed after the report was in place), and a record written
    from it would publish the grade without the log or trace it cites.  It stays unsettled, so every restore fetches the job again until each
    cited entry is present and verified."""
    if not _terminal_report_on_disk(d):
        return False
    entries = store.get("entries") or {}
    if sim_common.file_sha256(d / "report.json") != entries.get("report.json"):
        return True  # some other report of a runner: the walk, not the restore, decides what its cache covers
    cache = grade_cache_dir(run_dir) / label
    return all((cache / name).is_file() and sim_common.file_sha256(cache / name) == sha for name, sha in entries.items() if name != "report.json")


def restore_grades(run_id: str, run_dir: Path, man: dict, variant_key: str) -> list[str]:
    """Fetch the stored grade caches this run directory lacks: the ``"<tag>/<job>"`` keys fetched.

    A job whose latest ``graded`` event a ``grade_stored`` event answers, and whose report is not on disk (the
    run directory was rebuilt here, or the job was graded on another host), gets its entries back from the
    manifest the ledger cites: ``klt artifact get`` writes a file only when it re-hashes to the manifest digest,
    and each file is hashed again against the ledger's own digest before it moves into the run's grade cache.
    The report then goes back into the job directory, where ``_fresh_grade`` binds it to the grade.  A report
    already on disk is never replaced (a client-only diagnostic or a failed attach's output of the same job is not a runner's report, and is replaced by the stored one,
    the diagnostic kept as ``report.unanswered-N.json``):
    a cache that does not match it is the walk's to refuse.  A job graded
    but never stored (the put or its citation failed, or it was graded before the store existed) is left alone:
    ``collect --grade`` finishes it -- stored from the grade cache on the host that holds it, attached and graded
    again anywhere else.  Launches and attaches nothing.
    """
    declared = declared_units(man, variant_key)
    fetched = []
    for key, s in sorted(ledger_jobs(run_id).items()):
        ev = (s.get("graded") or [None])[-1]
        if ev and ev.get("fleet_job_id") != s.get("fleet_job_id"):
            continue  # graded from an earlier attempt's report: the current launch (a retry) has its own report to attach and grade
        st = next((x for x in reversed(s.get(STORE_EVENT, [])) if x.get("graded_seq") == ev["seq"]), None) if ev else None
        if st is None:
            continue
        req, job = declared[(s["tag"], s["job"])]
        d = job_dir(run_dir, req, job)
        store = st["store"]
        label = job_label(job)
        if _restore_settled(run_dir, label, d, store) or (d / UNRECORDED_NAME).is_file() or s.get("uncertain_since_launch"):
            continue  # a runner's report here is never replaced (a client-only diagnostic is not one; the stored report with entries still missing is an unfinished restore); a marker, or a submit whose answer was lost after this launch, means a later attempt owns this directory
        manifest = REPO_ROOT / store["manifest"]
        if sim_common.file_sha256(manifest) != store["manifest_sha256"]:
            raise SystemExit(f"{key}: {store['manifest']} does not hash to the digest launch ledger {_rel(ledger_path(run_id))} recorded for it (seq {st['seq']}) -- "
                             "refusing a changed manifest")
        scratch = run_dir / "grade-fetch" / store["id"]
        try:
            evidence_store.fetch_run(manifest, scratch, store["prefix"])
        except evidence_store.StoreError as err:
            raise SystemExit(f"{key}: {err}") from err
        got = scratch / store["prefix"]
        files = {}
        for name, sha in store["entries"].items():
            p = got / name
            if sim_common.file_sha256(p) != sha:
                raise SystemExit(f"{key}: {store['manifest']}#{store['prefix']}{name} did not restore to the digest the launch ledger recorded -- refusing")
            files[name] = p
        # published under the job's reservation, judged afresh: a submit of this job that started while the grade was fetched (its marker beside
        # an archived report) or that was recorded since (the ledger's current launch is no longer the graded one) owns the directory, and the
        # earlier attempt's report must not be put back beside it
        with _file_lock(reservation_lock_path(run_dir, key)):
            held = (d / UNRECORDED_NAME).is_file()  # the marker is read BEFORE the ledger: a submitter appends its event, then removes the marker
            now = ledger_jobs(run_id).get(key) or {}
            if held or _restore_settled(run_dir, label, d, store) or now.get("uncertain_since_launch") or now.get("fleet_job_id") != ev.get("fleet_job_id"):
                shutil.rmtree(run_dir / "grade-fetch" / store["id"], ignore_errors=True)
                continue
            cache = grade_cache_dir(run_dir) / label
            shutil.rmtree(cache, ignore_errors=True)  # a stale cache: the report it was bound to is not the one restored
            cache.mkdir(parents=True)
            d.mkdir(parents=True, exist_ok=True)
            # the cache holds what the record stages as-is and is filled FIRST; the report goes back to the job directory LAST (the record stages its
            # scrubbed twin itself).  The report is what binds the grade and what the skip checks read, so a move that fails (a full disk) leaves no
            # restored report beside a cache that lacks a cited entry: the next restore fetches the job again and finishes it
            for name, p in files.items():
                if name != "report.json":
                    shutil.move(str(p), str(cache / name))
            if not _terminal_report_on_disk(d):
                _set_aside_unanswered_report(d)  # a failed attach's diagnostic is kept beside the report that replaces it
            # else the stored report itself, left by a restore that stopped part-way (``_restore_settled``): the verified copy replaces it in one rename
            shutil.move(str(files["report.json"]), str(d / "report.json"))
            shutil.rmtree(run_dir / "grade-fetch" / store["id"], ignore_errors=True)
            if _client_only_report(d / "report.json"):
                shutil.rmtree(cache, ignore_errors=True)  # a legacy grade of unrun corners: only the report returns; the walk reads it as NOT_COVERED
            elif _fresh_grade(run_dir, label, d) is None:
                raise SystemExit(f"{key}: the report restored from {store['manifest']} is not the one its stored grade is bound to -- refusing")
        fetched.append(key)
    return fetched


def _outcome_counts(points: list[dict]) -> dict:
    n: dict = {}
    for p in points:
        n[p["outcome"]] = n.get(p["outcome"], 0) + 1
    return {k: n[k] for k in OUTCOMES if k in n}


def grade_cache_summary(run_id: str) -> dict | None:
    """The ``graded`` and ``grade_stored`` events of a run's ledger as the record cites them; None when no job was graded as collected."""
    events = ledger_read(run_id)
    ev = [e for e in events if e["event"] == "graded"]
    if not ev:
        return None
    # a job can be graded more than once (a host that rebuilt the run directory from the ledger grades it again): every
    # per-job figure and total below counts each job once, from its latest ``graded`` event
    latest = {ledger_key(e["tag"], e.get("job")): e for e in ev}
    per_job = {k: {"fleet_job_id": e.get("fleet_job_id"), "outcomes": e.get("outcomes"), "waveform_files_pruned": e.get("waveform_files_pruned")} for k, e in latest.items()}
    ev = list(latest.values())
    stored = {ledger_key(e["tag"], e.get("job")): {k: (e.get("store") or {}).get(k) for k in ("id", "manifest", "manifest_sha256", "prefix")}
              for e in events if e["event"] == STORE_EVENT and isinstance(e.get("store"), dict)}
    return {"jobs": list(per_job), "per_job": per_job,
            "waveform_files_pruned": sum(e.get("waveform_files_pruned") or 0 for e in ev),
            "waveform_bytes_pruned": sum(e.get("waveform_bytes_pruned") or 0 for e in ev),
            "outcomes": {k: sum((e.get("outcomes") or {}).get(k, 0) for e in ev) for k in OUTCOMES if any((e.get("outcomes") or {}).get(k) for e in ev)},
            "store": {"jobs": sorted(stored), "manifests": sorted({v["manifest"] for v in stored.values() if v["manifest"]}), "per_job": stored,
                      "basis": "collect --grade put what it kept of each job (rows, per-point .log and trace, the report) into the fleet artifact store under one new "
                               "manifest per collect and cited it per job (`grade_stored`: manifest, its sha256, the job's entry prefix and digests); `restore` fetches a "
                               "job's entries back, re-hashes them against the ledger and writes its report into the job directory, so a host that never saw the "
                               "waveforms grades from the cache. A job graded but never stored is attached and graded again."},
            "basis": "collect --grade ran the record's own walk as each attach returned and kept each job's rows, per-point .log and trace "
                     "(run-local grade cache, read by `record` while fresh for the job's report sha256); the waveform files were then dropped "
                     "from the run directory. Each job's outputs remain under its S3 prefix for the fleet's artifact lifecycle."}


def _standing_job(standing: dict | None) -> str | None:
    """The fleet job the ledger still records as outstanding for a declared job (None: abandoned, collected, refused, or unknown to it)."""
    return standing.get("fleet_job_id") if standing is not None and standing.get("pending") else None


def _ledger_is_authoritative(standing: dict | None) -> bool:
    return standing is not None and bool(standing.get("n_launches") or standing.get("abandoned") or standing.get("n_refused"))


def _set_job_reason(row: dict, points: list, why: str) -> None:
    """One reason for the job row's outcome and each of its still-uncovered points (the glitch recorder's ``apply_launch_receipt`` does the same)."""
    row["outcome"] = why
    for p in points:
        if p["outcome"] == "NOT_COVERED":
            p["reason"] = why


def _keep_accepted_job_id(row: dict, d: Path, standing: dict | None, points: list | None = None) -> None:
    """Carry an accepted job's id into its row while its report has not arrived (before the first attach, or after an attach that left no report).

    The report names the job once it exists.  Without one, the ledger's outstanding fleet job for this declared job is the accepted job (an
    abandoned or already collected one, e.g. Spot-interrupted, is history, never pending; only a job the ledger knows nothing of falls back to
    the ``--submit-only`` receipt): the row keeps that id and ``launch_pending``, so the job is outstanding, not a failed submission, and the
    row's outcome and its points' reasons say so (LAUNCHED, NOT COLLECTED).  The uncovered grades stay NOT_COVERED; a refused launch (no id
    anywhere) is unchanged.

    A poll-only report (``batch_poll_timeout``: the attach ran out of its poll budget) names the polled job in its diagnostic, and the walk copies
    that id onto the row.  The ledger's later disposition outranks it: when the polled job was abandoned or collected since (or replaced by
    another launch), it is history -- the row, its points and so the successor mapping carry the ledger's current outstanding job (None when
    there is none), and the timeout and the old id stay in the row's attempt history and in the reason.
    """
    points = points if points is not None else []
    if row.get("job_id"):
        polled = row["job_id"]
        if row.get("launch_pending") or "netlist_matches_report" in row or not _ledger_is_authoritative(standing):
            return  # a graded report names its job; a poll-only one is reconciled only against a ledger that knows this job
        current = _standing_job(standing)
        if current == polled:
            return
        gone = ("abandoned" if polled in (standing.get("abandoned") or []) else
                "collected" if polled == standing.get("fleet_job_id") else "superseded by a later launch")
        last = row.get("state")
        # a reclaimed job's report (every corner batch_job_interrupted) is history the same way a polled-out one is; each says which it was
        why_gone = ("reclaimed (batch_job_interrupted)" if "reclaimed" in str(row.get("outcome")) else f"polled to batch_poll_timeout (last observed state {last})")
        past = f"{row.get('job') or 'job'}: fleet job {polled} {why_gone} and since {gone} in the launch ledger"
        row["failed_earlier_attempts"] = [*(row.get("failed_earlier_attempts") or []), past]
        row["job_id"], row["state"] = current, None
        if current:
            row["launch_pending"] = True
            _set_job_reason(row, points, f"LAUNCHED, NOT COLLECTED: fleet job {current} has no report yet (`collect --run-id` attaches to it); earlier job {polled} {why_gone} and is {gone}")
        else:
            _set_job_reason(row, points, f"NO PENDING FLEET JOB: job {polled} {why_gone} and is {gone}; no result")
        return
    if _ledger_is_authoritative(standing):
        # the ledger is authoritative for this job's current attempt: only a launch it still records as outstanding is accepted-but-unreported.
        # An abandoned or collected (e.g. Spot-interrupted) job is history, and a local receipt naming it must not revive it as pending.
        fid = _standing_job(standing)
    else:
        rc = sim_common.launch_receipt(d)
        fid = rc["job_id"] if rc else None
    if fid:
        row["job_id"] = fid
        row["launch_pending"] = True
        prior = row.get("outcome")
        why = f"LAUNCHED, NOT COLLECTED: fleet job {fid} has no report yet (`collect --run-id` attaches to it)"
        if prior and prior != sim_common.NOT_SUBMITTED:
            why = f"LAUNCHED, NOT COLLECTED: fleet job {fid} has no usable report (attach diagnostic: {prior})"
        _set_job_reason(row, points, why)


def analyze_request(req: dict, run_dir: Path, man: dict, corners_dir: Path, write: bool, ledger: dict | None = None) -> dict:
    """All 45 declared points of one request.  Every declared point appears exactly once, covered or not.

    One ``sim_common.walk_request`` per declared job (the walk the glitch driver shares), each over
    the job's own directory and its own slice of the matrix.  A split request
    (``tightened_rerun.job_split``) reads every declared job's own directory and a point carries the
    job that ran it (``job``) and that job's fleet id (``job_id``, None when that job never reached
    the fleet); the request's ``jobs`` rows hold each job's own provenance, attempts and outcome.
    A corner reported by two jobs, by a job it was not declared in, or one outside the declared
    matrix, refuses the request: the partition is broken.  ``ledger`` (the run's launch ledger,
    folded by ``ledger_jobs``) adds each job's launch standing to its row.

    A job that ``collect --grade`` graded as it was collected is read from the run's grade cache when
    the cache is fresh for the job's report (same sha256): the same rows the walk gave then, and with
    ``write`` the ``.log`` and trace it kept are staged in place of ones a fresh walk would write.
    A stale or absent cache falls back to the walk, which refuses waveforms that were dropped.
    """
    st = stim_of(req)
    declared = corners_of(man)
    info = {"tag": req["tag"], "kind": req["kind"], "stimulus": st, "tstop_s": tstop_of(req, man), "tmax_s": tmax_of(req, man)}
    jobs = plan_jobs(man, req)
    pts: dict = {}
    rows = []
    claimed: set = set()
    for job in jobs:
        label = job_label(job)
        mine = [corner_id(*c) for c in job["corners"]]
        d = job_dir(run_dir, req, job)
        _refuse_broken_partition(req, job, d, set(mine), claimed)
        row = {"job": job["job"], "pilot": job["pilot"], "corners": list(mine)}
        if ledger is not None and ledger_key(req["tag"], job["job"]) in ledger:
            # the launch standing the ledger recorded for this job (fleet job, launch time and commit, collected state)
            row["launch"] = ledger[ledger_key(req["tag"], job["job"])]
        if jobs[0]["job"] is not None:
            # a split run: the cap this job's request was submitted under (tightened_rerun.waveform_cap;
            # None = klt's default, every job launched before the declaration) -- read from the request, never assumed
            rq = d / "request.json"
            row["waveform_max_bytes"] = (json.loads(rq.read_text()).get("options") or {}).get("waveform_max_bytes") if rq.is_file() else None
        cached = _fresh_grade(run_dir, label, d)
        if cached is not None:
            row = {**cached["info"], **({"launch": row["launch"]} if "launch" in row else {})}
            res = {"info": row, "points": cached["points"]}
            if write:
                stage_cached_grade(run_dir, label, corners_dir)
        else:
            _refuse_pruned_waveforms(req, job, d)
            res = _walk_job(req, job, run_dir, man, row, corners_dir, write, job["job"])
        _keep_accepted_job_id(row, d, (ledger or {}).get(ledger_key(req["tag"], job["job"])), res["points"])
        for p in res["points"]:
            p["job_id"] = row.get("job_id")
            pts[p["id"]] = p
        rows.append(row)
    out = []
    for p, t, v in declared:
        cid = corner_id(p, t, v)
        out.append(pts.pop(cid) or _uncovered(req, {"job": None}, p, t, v, "not part of any declared job"))
    if pts:
        raise SystemExit(f"{req['tag']}: job report(s) name corner(s) outside the declared matrix: {sorted(pts)} -- refusing")
    if jobs[0]["job"] is None:
        # one job = the request itself: the job row's provenance IS the request's (every record before the split)
        info.update({k: v for k, v in rows[0].items() if k not in ("job", "pilot", "corners")})
    else:
        named = [x for x in rows if x.get("job_id")]
        ran = [x for x in named if not x.get("launch_pending")]  # a job with no report yet has no report-derived provenance to aggregate
        info["jobs"] = rows
        info["job_id"] = [x["job_id"] for x in named]
        info["elapsed_seconds"] = sum((x.get("elapsed_seconds") or 0.0) for x in ran) if ran else None
        info["state"] = ", ".join(sorted({str(x.get("state")) for x in ran})) if ran else None
        info["outcome"] = "pass" if rows and all(str(x.get("outcome")) == "pass" for x in rows) else \
            f"{sum(1 for x in rows if str(x.get('outcome')) == 'pass')}/{len(rows)} job(s) pass"
        for k in ("instance_type", "lifecycle", "runner_klt_version", "client_klt_version"):
            info[k] = sim_common.joined_versions(rows, k) if ran else None
        info["corner_count"] = sum((x.get("corner_count") or 0) for x in ran) if ran else None
        # only a job whose report returned a digest has a verdict: a pending or poll-only sibling is no evidence either way (None, never False)
        verdicts = [x.get("netlist_matches_report") for x in named]
        info["netlist_matches_report"] = False if any(v is False for v in verdicts) else True if verdicts and all(v is True for v in verdicts) else None
        reported = [x for x in ran if "netlist_matches_report" in x]
        info["runner_pdk"] = reported[0]["runner_pdk"] if reported else {}
        info["client_pdk_report"] = reported[0]["client_pdk_report"] if reported else {}
        info["failed_earlier_attempts"] = [f"{x['job']}: {m}" for x in rows for m in x.get("failed_earlier_attempts") or []]
    return {"info": info, "points": out}


def _job_accepted(j: dict) -> bool:
    """Whether the fleet accepted a launch of this job: its current fleet job id, or an accepted launch in the ledger's history (a reclaimed or
    abandoned job has no pending id but was accepted all the same)."""
    return bool(j.get("job_id")) or bool((j.get("launch") or {}).get("n_launches"))


def _refused_since_launch(j: dict) -> bool:
    """Whether the fleet refused an attempt made AFTER this job's accepted launch, by the order of its attempts in the ledger
    (``n_refused_since_launch``).  The lifetime count ``n_refused`` cannot say: it also counts a refusal the accepted retry got past.
    A standing written before the ordered count existed (a stored record's) carries only the lifetime count, which is read as before."""
    launch = j.get("launch") or {}
    return bool(launch.get("n_refused_since_launch", launch.get("n_refused")))


def submit_failures(requests: list[dict]) -> list[dict]:
    """Declared jobs that never got a fleet job id and ended in a non-passing outcome.

    Refused by the fleet, never submitted, or klt failing ahead of its report: each is recorded with
    its request tag and job, never dropped (a split request has one row per job).
    """
    out = []
    for q in requests:
        for j in q.get("jobs") or [dict(q, job=None)]:
            # an accepted launch that ended (reclaimed) is no failed submission unless a later attempt was refused: a refusal BEFORE that
            # launch is an earlier attempt the ledger keeps, and the same reclamation without it is no failure row either
            if j.get("job_id") is None and j.get("outcome") and j["outcome"] not in ("ok", "OK", "PASS", "pass") \
                    and not (_job_accepted(j) and not _refused_since_launch(j)):
                out.append({"tag": q["tag"], "job": j.get("job"), "reason": j["outcome"]})
    return out


FROZEN_XSCHEM_NOTE = "no netlisting on this host: every deck is a predecessor record's committed snapshot (see **Decks (frozen)**)"


def deck_provenance(source: dict | None, requests: list[dict], gi: dict) -> dict | None:
    """A frozen-deck run's deck evidence for its record; None for a run netlisted from this tree.

    Per request: the digest the predecessor record carries, and for each declared job of this run the
    digest it submitted with the walk's own submitted-vs-fleet-reported check.  A request ``matches`` when
    every one of its jobs submitted exactly the predecessor's digest and the fleet reported that digest
    back.  ``live_tree_differences`` names the deck inputs of this tree that differ from the predecessor's
    simulation commit -- disclosed, not hidden: the live design and pin have moved on since the
    predecessor ran, and this record holds the circuit at the predecessor's revision.
    """
    if not is_frozen(source):
        return None
    rid = source["record"]
    rec = predecessor_record(rid)
    rows = {}
    for q in requests:
        # a request this run never submitted did not pass frozen_deck's check at submit time: an absent
        # predecessor row is recorded as such (no deck to match), not assumed and not refused here
        row = next((x for x in rec.get("requests") or [] if x.get("tag") == q["tag"]), {})
        want = row.get("netlist_sha256_reported")
        jobs = q.get("jobs") or [q]
        rows[q["tag"]] = {"predecessor_sha256": want,
                          "jobs": {j.get("job") or q["tag"]: {"submitted_sha256": j.get("netlist_sha256_submitted"), "netlist_matches_report": j.get("netlist_matches_report"),
                                                                 "matches_predecessor": want is not None and j.get("netlist_sha256_submitted") == want and j.get("netlist_matches_report") is True}
                                   for j in jobs},
                          "matches": bool(jobs) and all(j.get("netlist_sha256_submitted") == want == row.get("netlist_sha256_submitted")
                                                        and j.get("netlist_matches_report") is True for j in jobs)}
    all_jobs = [j for r in rows.values() for j in r["jobs"].values()]
    return {"kind": "frozen", "record": rid, "predecessor_simulation_commit": (rec.get("run_source") or {}).get("sha_full"),
            "requests": rows, "n_requests": len(rows), "n_requests_matched": sum(r["matches"] for r in rows.values()),
            "n_jobs": len(all_jobs), "n_jobs_matched": sum(j["matches_predecessor"] for j in all_jobs),
            "all_match": bool(rows) and all(r["matches"] for r in rows.values()),
            "predecessor_toolchain": {"fleet_ngspice": (rec.get("tools") or {}).get("fleet_ngspice"), "fleet_runner_klt": (rec.get("tools") or {}).get("fleet_runner_klt")},
            "live_tree_differences": deck_drift((rec.get("run_source") or {}).get("sha_full"), gi.get("sha_full"))}


def frozen_deck_lines(ds: dict) -> list[str]:
    """The record's ``Decks (frozen)`` bullet: what was submitted, how it was verified, and what differs in the live tree."""
    diffs = ds.get("live_tree_differences")
    tail = "identical" if diffs == [] else (", ".join(f"`{x}`" for x in diffs) if diffs else "not determinable")
    tc = ds.get("predecessor_toolchain") or {}
    toolchain = (f" Toolchain: the deck hashes say nothing about the runner's tools; the predecessor ran on ngspice `{tc.get('fleet_ngspice')}` / runner klt "
                 f"`{tc.get('fleet_runner_klt')}`, and this record's own versions are on its Fleet runner line -- any difference between them is a variable beside the PDK pin.")
    if not ds.get("all_match"):  # verification failed or is missing: claim only what was verified, never that the PDK was the sole variable
        bad = sorted(f"{t}/{j}" for t, r in (ds.get("requests") or {}).items() for j, v in r["jobs"].items() if not v["matches_predecessor"])
        return [f"- **Decks (frozen)**: the jobs were submitted from the committed snapshots of predecessor record `{ds['record']}` "
                f"(`netlist-snapshots/{ds['record']}/<tag>.netlist.spice`), but the deck check is NOT satisfied: only {ds['n_jobs_matched']} of {ds['n_jobs']} job(s) over "
                f"{ds['n_requests_matched']} of {ds['n_requests']} request(s) carry a deck whose sha256 equals the digest that record's runner reported and came back "
                f"in this run's own reports. Missing or conflicting evidence: {', '.join(bad) or 'no job'}. "
                f"Deck inputs of this tree against the predecessor's simulation commit `{ds['predecessor_simulation_commit']}`: {tail}. "
                "That the runner-side PDK is the only variable is NOT established by this record." + toolchain]
    return [f"- **Decks (frozen)**: every job submitted the committed deck of predecessor record `{ds['record']}` "
            f"(`netlist-snapshots/{ds['record']}/<tag>.netlist.spice`) byte-for-byte: {ds['n_jobs_matched']} of {ds['n_jobs']} job(s) over "
            f"{ds['n_requests_matched']} of {ds['n_requests']} request(s) carry a deck whose sha256 equals the digest that record's runner "
            "reported, and the same digest came back in this run's own reports; nothing was netlisted from this tree (no xschem, no live DUT). "
            f"Deck inputs of this tree against the predecessor's simulation commit `{ds['predecessor_simulation_commit']}`: {tail} -- the live "
            "design and pin have moved on since the predecessor ran. What the hashes establish is that the decks are the predecessor's, byte for byte; "
            "the runner-side PDK pin is the variable this re-qualification changes, and it is not shown to be the only one." + toolchain]


# --------------------------------------------------------------------------
# supersession mapping (issue #680): a record that supersedes another maps it point by point
# --------------------------------------------------------------------------

#: Quantities read from a graded point's ``check`` block on both sides of a supersession: label (with its unit) -> key path.
MEASURED_PATHS = {
    "vdd_at_assert_v": ("resetn", "vdd_at_assert_v"),
    "t_assert_s": ("resetn", "t_assert_s"),
    "t_release_s": ("resetn", "t_release_s"),
    "n_assert": ("resetn", "n_assert"),
    "baseline_release_s": ("baseline", "t_release_s"),
    "delivered_bias_baseline_a": ("delivered_bias", "baseline_a"),
    "delivered_bias_end_a": ("delivered_bias", "end_a"),
    "ibias_node_baseline_v": ("ibias_node", "baseline_v"),
    "supply_current_end_a": ("physical", "isup_end_a"),
    "max_sample_gap_s": ("resolution", "max_dt_dip_window_s"),
}

NOT_GRADED = ("NOT_COVERED", "ERROR")

REL_MANIFEST = "sim/brownout-top/experiment.json"
REL_CHECKER = "sim/brownout-top/brownout_checker.py"
MANIFEST_SECTIONS = ("corners", "grid", "stimulus", "grading")

TOLERANCE_STATEMENT = ("The predecessor record declares no numeric tolerance on any measured value: its grid and grading are exploratory "
                       "(no ratified brown-out envelope), so no measured delta can exceed an original tolerance. The verdict transitions are "
                       "the statement; the measured deltas are reported, not judged.")


def graded(p: dict) -> bool:
    """Whether a point carries a checker result (NOT_COVERED and ERROR points do not)."""
    return p.get("outcome") not in NOT_GRADED and isinstance(p.get("check"), dict)


def measured(p: dict) -> dict:
    """The measured quantities of one graded point by ``MEASURED_PATHS``; ``{}`` when it was not graded."""
    if not graded(p):
        return {}
    out = {}
    for label, path in MEASURED_PATHS.items():
        v = p["check"]
        for key in path:
            v = v.get(key) if isinstance(v, dict) else None
        out[label] = v
    return out


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _git(*args: str) -> str | None:
    """One read-only ``git`` query's output, or None when it cannot be answered (no such commit, not a repository)."""
    p = subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True)
    return p.stdout if p.returncode == 0 else None


def commits_touching(since: str | None, path: str) -> list[str] | None:
    """``<sha> <subject>`` of every commit since ``since`` that touched ``path``; None when not determinable."""
    out = _git("log", "--format=%h %s", f"{since}..HEAD", "--", path) if since else None
    return out.splitlines() if out is not None else None


def record_side(rec: dict, label: str) -> dict:
    """One side of a supersession as the mapping states it: record, PDK pins, runner stamps, commits and outcome totals.

    The runner-side PDK is the record's own ``pdk.fleet_*`` block when it has one; a record written before
    runners stamped their PDK has none, so the stamps are read off the klt reports it committed under
    ``links.corners_dir`` -- which for runners that predate the stamp is no stamp at all, and is then said to be exactly that.
    """
    pdk = rec.get("pdk") or {}
    pin = pdk.get("pinned_commit") or pdk.get("installed_commit")
    side = {"label": label, "record_id": rec.get("record_id"), "pinned_commit": pin, "client_resolved_commit": pdk.get("installed_commit"),
            "simulation_source_commit": (rec.get("run_source") or {}).get("sha_full"), "grading_source_commit": (rec.get("git") or {}).get("sha_full"),
            "run_id": (rec.get("run_meta") or {}).get("run_id"), "totals": (rec.get("summary") or {}).get("total")}
    if "fleet_pdk" in pdk:
        side["runner_pdk"] = {**{k: pdk.get(k) for k in ("fleet_pdk", "fleet_pdk_jobs", "fleet_pdk_reporting", "fleet_matches_pin")}, "basis": "the record's own pdk block"}
        return side
    reports = committed_reports(rec)
    side["runner_pdk"] = {**sim_common.fleet_pdk_fields([sim_common.runner_pdk(json.loads(r.read_text())) for r in reports], {"open_pdks_commit": pin or ""}),
                          "basis": (f"read from {len(reports)} committed klt report(s) under links.corners_dir" if reports else
                                    "the record predates runner PDK stamps and holds no committed klt report")}
    return side


def committed_reports(rec: dict) -> list[Path]:
    """The klt reports a record committed in the tree (``links.corners_dir``, the pre-artifact-store layout); none otherwise."""
    cd = (rec.get("links") or {}).get("corners_dir")
    root = REPO_ROOT / cd if isinstance(cd, str) and cd else None
    return sorted(root.glob("*/klt-report.json")) if root is not None and root.is_dir() else []


def build_requalification(src_rec: dict, points: list[dict], requests: list[dict]) -> dict:
    """Join a predecessor record with this one on (request tag, corner id): what a supersession changes.

    Refuses a broken join in either direction, as ``build_comparison`` does: every predecessor point must
    have exactly one successor row and every successor point must be a predecessor point, so the declared
    matrix is proven unchanged rather than assumed.  A verdict counts as ``changed`` only when both sides
    were graded; a predecessor-graded point the successor did not grade is ``lost`` -- counted and listed,
    never dropped, and never read as either agreement or change.  Each row keeps both sides' measured
    quantities and their deltas (successor - predecessor, where both are numbers).
    """
    src: dict = {}
    for p in src_rec.get("points", []):
        k = (p.get("tag"), p.get("id"))
        if k in src:
            raise SystemExit(f"predecessor record lists {k[0]}/{k[1]} twice -- refusing a broken join")
        src[k] = p
    src_jobs = {q.get("tag"): q for q in src_rec.get("requests") or []}
    new_jobs = {q.get("tag"): q for q in (requests or [])}
    rows, missing = [], []
    for p in points:
        s = src.pop((p.get("tag"), p.get("id")), None)
        if s is None:
            missing.append(f"{p.get('tag')}/{p.get('id')}")
            continue
        old, new = measured(s), measured(p)
        rows.append({"tag": p["tag"], "id": p["id"], "process": p.get("process"), "temperature_c": p.get("temperature_c"), "supply_v": p.get("supply_v"),
                     "predecessor_outcome": s.get("outcome"), "successor_outcome": p.get("outcome"),
                     "verdict_changed": graded(s) and graded(p) and s.get("outcome") != p.get("outcome"),
                     "successor_lost": graded(s) and not graded(p),
                     "predecessor_physical": _physical_flag(s), "successor_physical": _physical_flag(p),
                     "predecessor_fail_codes": list((s.get("check") or {}).get("fail_codes") or []),
                     "successor_fail_codes": list((p.get("check") or {}).get("fail_codes") or []),
                     "predecessor_job_id": _job_ids(s.get("job_id") if "job" in s else (src_jobs.get(p["tag"]) or {}).get("job_id")),
                     "successor_job_id": _job_ids(p.get("job_id") if "job" in p else (new_jobs.get(p["tag"]) or {}).get("job_id")),
                     "predecessor_runtime_s": s.get("runtime_s"), "successor_runtime_s": p.get("runtime_s"),
                     "predecessor": old, "successor": new,
                     "delta": {k: new[k] - old[k] for k in MEASURED_PATHS if _num(old.get(k)) and _num(new.get(k))},
                     "predecessor_note": _cmp_note(s), "successor_note": _cmp_note(p)})
    if missing:
        raise SystemExit(f"successor point(s) absent from the predecessor record ({len(missing)}, first: {missing[:3]}) -- refusing a broken join")
    if src:
        first = [f"{k[0]}/{k[1]}" for k in list(src)[:3]]
        raise SystemExit(f"predecessor point(s) with no successor row ({len(src)}, first: {first}) -- the declared matrix changed; refusing")
    matrix: dict = {}
    for r in rows:
        matrix.setdefault(r["predecessor_outcome"], {}).setdefault(r["successor_outcome"], 0)
        matrix[r["predecessor_outcome"]][r["successor_outcome"]] += 1
    key = lambda r: f"{r['tag']}/{r['id']}"  # noqa: E731
    both = [r for r in rows if r["predecessor"] and r["successor"]]
    deltas = {}
    for k in MEASURED_PATHS:
        ds = sorted((abs(r["delta"][k]), key(r)) for r in both if k in r["delta"])
        if ds:
            deltas[k] = {"n": len(ds), "median_abs_delta": statistics.median(v for v, _ in ds), "max_abs_delta": ds[-1][0], "max_abs_at": ds[-1][1]}
    return {"predecessor_record": src_rec.get("record_id"), "predecessor": record_side(src_rec, "predecessor"), "points_compared": len(rows),
            "transition_matrix": matrix, "n_graded_both": len(both),
            "n_verdict_changed": sum(r["verdict_changed"] for r in rows), "verdict_changed": [key(r) for r in rows if r["verdict_changed"]],
            "n_successor_lost": sum(r["successor_lost"] for r in rows), "successor_lost": [key(r) for r in rows if r["successor_lost"]],
            "physicality_changed": [key(r) for r in both if r["predecessor_physical"] is not r["successor_physical"]],
            "measured_deltas": deltas, "rows": rows}


def request_equivalence(rid: str, requests: list[dict], run_dir: Path, man: dict) -> dict:
    """Per request: whether this run's fleet requests carry the predecessor's analysis, measurements and models.

    Each declared job's request on disk is compared with the predecessor's committed request of its tag:
    ``analysis``, ``measurements`` and ``models`` must be equal and ``options`` equal apart from klt's
    artifact cap, and the job's corner matrix must be a slice of the predecessor's (a split job carries only
    its own corners).  None when there is nothing to compare: no committed predecessor request, or no job
    of the request was ever submitted.
    """
    out = {}
    for r in plan_requests(man):
        pred = HERE / "netlist-snapshots" / rid / f"{r['tag']}.request.json"
        if not pred.is_file():
            out[r["tag"]] = None
            continue
        P = json.loads(pred.read_text())
        checks = []
        for j in plan_jobs(man, r):
            jp = job_dir(run_dir, r, j) / "request.json"
            if not jp.is_file():
                continue
            R = json.loads(jp.read_text())
            mine, theirs = R.get("corners") or {}, P.get("corners") or {}
            checks.append(all(R.get(k) == P.get(k) for k in ("analysis", "measurements", "models"))
                          and {k: v for k, v in (R.get("options") or {}).items() if k != "waveform_max_bytes"} == {k: v for k, v in (P.get("options") or {}).items() if k != "waveform_max_bytes"}
                          and set(mine.get("process") or []) <= set(theirs.get("process") or [])
                          and set(mine.get("temperature_c") or []) <= set(theirs.get("temperature_c") or [])
                          and mine.get("supply_v") == theirs.get("supply_v"))
        out[r["tag"]] = all(checks) if checks else None
    return out


def held_constant(src_rec: dict, decks: dict | None, requests: list[dict], run_dir: Path, man: dict) -> dict:
    """What a supersession kept equal between the two records, each item verified from files or git rather than asserted."""
    since = (src_rec.get("run_source") or {}).get("sha_full")
    shown = _git("show", f"{since}:{REL_MANIFEST}") if since else None
    try:
        old = json.loads(shown) if shown is not None else None
    except json.JSONDecodeError:
        old = None
    return {"decks": None if decks is None else {"frozen_from": decks["record"], "all_match": decks["all_match"], "n_jobs_matched": decks["n_jobs_matched"], "n_jobs": decks["n_jobs"],
                                                       "is_predecessor": decks["record"] == src_rec.get("record_id")},
            "manifest_sections_identical": None if old is None else {k: old.get(k) == man.get(k) for k in MANIFEST_SECTIONS},
            "requests_identical": request_equivalence(src_rec.get("record_id"), requests, run_dir, man),
            "checker_commits_since_predecessor_grading": commits_touching((src_rec.get("git") or {}).get("sha_full"), REL_CHECKER)}


def requalification_of(pred_id: str, points: list[dict], requests: list[dict], decks: dict | None, run_dir: Path, man: dict) -> dict:
    """``record --supersedes``: the predecessor's mapping and what was held constant; refuses a predecessor with no ``.json`` twin."""
    p = HERE / "records" / f"{pred_id}.json"
    if not p.is_file():
        raise SystemExit(f"--supersedes {pred_id} names a record with no .json twin at {_rel(p)}: a supersession maps its predecessor point by point")
    src_rec = json.loads(p.read_text())
    rq = build_requalification(src_rec, points, requests)
    rq["held_constant"] = held_constant(src_rec, decks, requests, run_dir, man)
    rq.update({"exceeded_original_tolerance": [], "tolerance_basis": man["grid"]["status"], "tolerance_statement": TOLERANCE_STATEMENT})
    return rq


def render_requalification_md(rq: dict) -> list[str]:
    """The record's mapping section, re-renderable from the ``.json`` twin alone."""
    p, s = rq["predecessor"], rq["successor"]

    def fleet(side: dict) -> str:
        f = side.get("runner_pdk") or {}
        return (f"`{f.get('fleet_pdk')}`, {f.get('fleet_pdk_reporting')} of {f.get('fleet_pdk_jobs')} job(s) with a stamp "
                f"({sim_common.fleet_pin_state(f.get('fleet_matches_pin'))}; {f.get('basis')})")

    def totals(side: dict) -> str:
        t = side.get("totals") or {}
        return ", ".join(f"{o} {t[o]}" for o in OUTCOMES if t.get(o)) or "none"

    def pair(r: dict, k: str, scale: float = 1.0, spec: str = ".3g") -> str:
        sc = lambda v: None if v is None else v * scale  # noqa: E731
        return f"{fmt(sc(r['predecessor'].get(k)), spec)} -> {fmt(sc(r['successor'].get(k)), spec)}"

    L = [f"## Predecessor-to-successor mapping (supersedes predecessor record `{rq['predecessor_record']}`)", "",
         "Every point of the predecessor record appears exactly once, joined to this record's point of the same request and corner. "
         "**predecessor** is that record's stored verdict and values, as recorded; **successor** is this record's own walk.", "",
         "| | predecessor | successor (this record) |", "|---|---|---|",
         f"| record | `{p['record_id']}` | `{s['record_id']}` |",
         f"| pinned open_pdks | `{p['pinned_commit']}` | `{s['pinned_commit']}` |",
         f"| runner-side PDK | {fleet(p)} | {fleet(s)} |",
         f"| simulation source commit | `{p['simulation_source_commit']}` | `{s['simulation_source_commit']}` |",
         f"| grading source commit | `{p['grading_source_commit']}` | `{s['grading_source_commit']}` |",
         f"| outcome totals | {totals(p)} | {totals(s)} |", ""]
    hc = rq.get("held_constant")
    if hc:
        d = hc.get("decks")
        decks = ("decks netlisted from this tree, not frozen from the predecessor" if d is None else
                 f"decks frozen from the predecessor's committed snapshots, {d['n_jobs_matched']} of {d['n_jobs']} job(s) byte-identical"
                 + ("; the runner's ngspice and klt versions are not held constant by the deck check" if d.get("all_match") else "; deck verification NOT satisfied, so the PDK being the only variable is not established")
                 if d["frozen_from"] == p["record_id"] else
                 f"decks frozen from record `{d['frozen_from']}`, NOT the predecessor: {d['n_jobs_matched']} of {d['n_jobs']} job(s) carry the "
                 f"deck digest of `{d['frozen_from']}`; the decks match the predecessor's only to the extent that record's do; the runner's ngspice and klt versions are not held constant by the deck check"
                 + ("" if d.get("all_match") else " (deck verification NOT satisfied)"))
        sec = hc.get("manifest_sections_identical")
        same = None if sec is None else [k for k in MANIFEST_SECTIONS if sec.get(k)]
        manifest = ("manifest sections vs the predecessor's simulation commit: not determinable" if sec is None else
                    "manifest sections " + ", ".join(MANIFEST_SECTIONS) + " identical to the predecessor's simulation commit" if len(same) == len(MANIFEST_SECTIONS) else
                    "manifest sections identical to the predecessor's simulation commit: " + (", ".join(same) or "none") + " (differ: " + ", ".join(k for k in MANIFEST_SECTIONS if not sec.get(k)) + ")")
        req = hc.get("requests_identical") or {}
        ident = [t for t, v in req.items() if v is True]
        differ = [t for t, v in req.items() if v is False]
        unverified = [t for t, v in req.items() if v is None]
        requests_line = (f"fleet requests carrying the predecessor's analysis, measurements, models and options: {len(ident)} of {len(req)} request(s) identical"
                         + (f"; differing: {', '.join(differ)}" if differ else "") + (f"; not comparable: {', '.join(unverified)}" if unverified else ""))
        ck = hc.get("checker_commits_since_predecessor_grading")
        checker = ("checker changes since the predecessor's grading commit: not determinable" if ck is None else
                   "checker unchanged since the predecessor's grading commit" if not ck else
                   "checker commits since the predecessor's grading commit: " + "; ".join(ck))
        L.append(f"- **Held constant**: {decks}; {manifest}; {requests_line}; {checker}.")
        L.append("")
    L += ["### Transition matrix (predecessor -> successor)", "", "| predecessor \\ successor | " + " | ".join(OUTCOMES) + " |",
          "|" + "---|" * (len(OUTCOMES) + 1)]
    for d in OUTCOMES:
        row = rq["transition_matrix"].get(d, {})
        L.append(f"| {d} | " + " | ".join(str(row.get(t, 0)) for t in OUTCOMES) + " |")
    L += ["",
          f"- **Verdict changes**: {rq['n_verdict_changed']} of {rq['points_compared']} point(s) ({rq['n_graded_both']} graded on both sides).",
          f"- **Lost**: {rq['n_successor_lost']} predecessor-graded point(s) the successor did not grade (NOT_COVERED or ERROR; neither agreement nor change)"
          + (f": {', '.join(rq['successor_lost'])}" if rq.get("successor_lost") else "") + ".",
          f"- **Physicality changes** (the checker's flag under unchanged bounds): {len(rq.get('physicality_changed') or [])}"
          + (f": {', '.join(rq['physicality_changed'])}" if rq.get("physicality_changed") else "") + ".",
          f"- **Exceeded original tolerance**: " + ("none. " if not rq.get("exceeded_original_tolerance") else ", ".join(rq['exceeded_original_tolerance']) + ". ")
          + str(rq.get("tolerance_statement") or ""), ""]
    if rq.get("verdict_changed"):
        L += ["### Changed verdicts", "", "| request | point | predecessor | successor | VDD@assert V | t_assert ms | t_release ms | assertions | successor note |",
              "|---|---|---|---|---|---|---|---|---|"]
        for r in rq["rows"]:
            if r["verdict_changed"]:
                L.append(f"| {r['tag']} | {r['id']} | {r['predecessor_outcome']} | {r['successor_outcome']} | {pair(r, 'vdd_at_assert_v')} | "
                         f"{pair(r, 't_assert_s', 1e3)} | {pair(r, 't_release_s', 1e3)} | {pair(r, 'n_assert')} | {r['successor_note'][:120]} |")
        L.append("")
    if rq.get("measured_deltas"):
        L += ["### Measured deltas (successor - predecessor, points graded on both sides)", "",
              "| quantity | points | median abs delta | max abs delta | max at |", "|---|---|---|---|---|"]
        for k, d in rq["measured_deltas"].items():
            L.append(f"| {k} | {d['n']} | {fmt(d['median_abs_delta'], '.3g')} | {fmt(d['max_abs_delta'], '.3g')} | {d['max_abs_at']} |")
        L.append("")
    L += ["### Per-point mapping", "",
          "| request | point | predecessor | successor | VDD@assert V | t_assert ms | t_release ms | assertions | Ibias baseline uA | runtime s | successor fleet job |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rq["rows"]:
        L.append(f"| {r['tag']} | {r['id']} | {r['predecessor_outcome']} | {r['successor_outcome']} | {pair(r, 'vdd_at_assert_v')} | {pair(r, 't_assert_s', 1e3)} | "
                 f"{pair(r, 't_release_s', 1e3)} | {pair(r, 'n_assert')} | {pair(r, 'delivered_bias_baseline_a', 1e6)} | "
                 f"{fmt(r['predecessor_runtime_s'], '.0f')} -> {fmt(r['successor_runtime_s'], '.0f')} | {r['successor_job_id']} |")
    L.append("")
    return L


OUTCOMES = ("PASS", "FAIL", "ERROR", "NONPHYSICAL", "UNRESOLVED", "NOT_COVERED")


def summarize(points: list[dict]) -> dict:
    by_req: dict = {}
    for p in points:
        s = by_req.setdefault(p["tag"], {o: 0 for o in OUTCOMES})
        s[p["outcome"]] += 1
    total = {o: sum(s[o] for s in by_req.values()) for o in OUTCOMES}
    codes: dict = {}
    nonphys = {"pre-dip node violation": 0, "post-dip node violation": 0, "supply current reversed at end": 0, "supply current reversed at baseline": 0, "NONPHYSICAL total": 0}
    for p in points:
        ph = (p.get("check") or {}).get("physical")
        if p["outcome"] == "NONPHYSICAL" and ph:
            nonphys["NONPHYSICAL total"] += 1
            if ph.get("node_violation_phase") == "pre-dip":
                nonphys["pre-dip node violation"] += 1
            elif ph.get("node_violation_phase") == "post-dip":
                nonphys["post-dip node violation"] += 1
            nonphys["supply current reversed at end"] += bool(ph.get("supply_current_reversed_at_end"))
            nonphys["supply current reversed at baseline"] += bool(ph.get("supply_current_reversed_at_baseline"))
    for p in points:
        for c in (p.get("check") or {}).get("fail_codes", []):
            codes[c] = codes.get(c, 0) + 1
    return {"by_request": by_req, "total": total, "fail_codes": codes, "nonphysical_breakdown": nonphys}


def _cmp_note(p: dict) -> str:
    c = p.get("check") or {}
    if p.get("outcome") == "NOT_COVERED":
        return (p.get("reason") or "")[:90]
    if p.get("outcome") == "ERROR":
        return f"{c.get('error_class', '')} {c.get('detail', '')[:70]}".strip()
    if c.get("fail_codes"):
        return ",".join(c["fail_codes"])
    if c.get("unresolved_reasons"):
        return "; ".join(c["unresolved_reasons"])[:90]
    ph = c.get("physical") or {}
    if p.get("outcome") == "NONPHYSICAL":
        return ("NONPHYSICAL " + (ph.get("node_violation_phase") or "no node violation")
                + (f" [{','.join(sorted(ph.get('violations_after_t0') or []))}]" if ph.get("violations_after_t0") else ""))[:120]
    return ""


def _physical_flag(p: dict):
    """True/False from the checker's physicality block; None when the point was never graded (NOT_COVERED / ERROR)."""
    if p.get("outcome") in ("NOT_COVERED", "ERROR"):
        return None
    return ((p.get("check") or {}).get("physical") or {}).get("ok")


def _job_ids(x):
    """A request's fleet job id(s) as one display string; None when it never reached the fleet."""
    if isinstance(x, (list, tuple)):
        return ", ".join(str(i) for i in x) or None
    return x


def _sentence(x) -> str:
    """Free text closed as a sentence, so the text rendered after it starts a new one."""
    t = str(x or "").strip()
    return t if not t or t[-1] in ".!?" else t + "."


def _launch_text(l: dict | None) -> str:
    """A job's launch standing from the ledger, for the per-job table: ``adopted 2026-12-07T17:23:14Z from c913bb71, not collected``."""
    if not l:
        return "-"
    if not l.get("launch_event"):
        return "not launched" + (f", {l['n_refused']} refusal(s)" if l.get("n_refused") else "")
    return (f"{l['launch_event']} {l.get('launched_at') or 'time unknown'} from {l.get('launch_source_sha') or '?'}"
            + (", Spot-reclaimed, no result" if l.get("interrupted") and l.get("collected_at") else
               f", collected {l['collected_state']}" if l.get("collected_at") else ", not collected")
            + ("; an earlier lost submit is unresolved" if l.get("uncertain") else ""))


def _cap_label(x) -> str:
    """A job's ``options.waveform_max_bytes`` for display: ``4 GiB``; ``klt default`` when its request carried none (every job launched before tightened_rerun.waveform_cap)."""
    return "klt default" if x is None else f"{x / 1024 ** 3:g} GiB"


def build_comparison(src_rec: dict, points: list[dict], requests: list[dict] | None = None, variant: dict | None = None,
                     selected_tags: list[str] | None = None) -> dict:
    """Join the source (default-deck) record with this run's tightened points on (request tag, corner id).

    Refuses a broken join in either direction: every declared point must appear exactly once on
    each side, so the comparison accounts for every selected point, including refusals and
    NOT_COVERED rows (kept, never dropped).  ``selected_tags`` is the predeclared rerun set (request
    tags); a point outside it is still listed, with ``selected`` False, so nothing disappears.
    Roles: a source-NONPHYSICAL point is a ``target``, a source-physical point a ``control``.
    A split run's rows carry the declared job that ran the point (``tightened_job``) and that
    job's fleet id; its per-request rows list every declared job with its own fleet provenance.
    """
    src: dict = {}
    for p in src_rec.get("points", []):
        k = (p.get("tag"), p.get("id"))
        if k in src:
            raise SystemExit(f"source record lists {k[0]}/{k[1]} twice -- refusing a broken join")
        src[k] = p
    src_jobs = {q.get("tag"): q for q in src_rec.get("requests", [])}
    new_jobs = {q.get("tag"): q for q in (requests or [])}
    sel = None if selected_tags is None else set(selected_tags)
    rows, missing = [], []
    for p in points:
        s = src.pop((p.get("tag"), p.get("id")), None)
        if s is None:
            missing.append(f"{p.get('tag')}/{p.get('id')}")
            continue
        outcome = p.get("outcome")
        rows.append({"tag": p["tag"], "id": p["id"], "process": p.get("process"), "temperature_c": p.get("temperature_c"), "supply_v": p.get("supply_v"),
                     "role": "target" if s.get("outcome") == "NONPHYSICAL" else "control",
                     "selected": True if sel is None else p["tag"] in sel,
                     "default_outcome": s.get("outcome"), "tightened_outcome": outcome,
                     "default_physical": _physical_flag(s), "tightened_physical": _physical_flag(p),
                     "default_job_id": _job_ids((src_jobs.get(p["tag"]) or {}).get("job_id")),
                     # a split point names its own job's fleet id (None when that job never ran); a whole-request
                     # point (no ``job`` key, every record before the split) takes its request's
                     "tightened_job": p.get("job"),
                     "tightened_job_id": _job_ids(p.get("job_id") if "job" in p else (new_jobs.get(p["tag"]) or {}).get("job_id")),
                     "default_runtime_s": s.get("runtime_s"), "tightened_runtime_s": p.get("runtime_s"),
                     "default_fail_codes": list((s.get("check") or {}).get("fail_codes") or []),
                     "tightened_fail_codes": list((p.get("check") or {}).get("fail_codes") or []),
                     "default_note": _cmp_note(s), "tightened_note": _cmp_note(p)})
    if missing:
        raise SystemExit(f"rerun point(s) absent from the source record ({len(missing)}, first: {missing[:3]}) -- refusing a broken join")
    if src:
        first = [f"{k[0]}/{k[1]}" for k in list(src)[:3]]
        raise SystemExit(f"source point(s) with no rerun row ({len(src)}, first: {first}) -- the rerun set must cover every selected point")
    matrix: dict = {}
    for r in rows:
        matrix.setdefault(r["default_outcome"], {}).setdefault(r["tightened_outcome"], 0)
        matrix[r["default_outcome"]][r["tightened_outcome"]] += 1
    targets = [r for r in rows if r["role"] == "target"]
    controls = [r for r in rows if r["role"] == "control"]
    # an uncovered or ERROR control (no waveform: never graded) is not a changed verdict: it is counted
    # separately, never as agreement either
    changed = [r for r in controls if r["tightened_outcome"] not in (r["default_outcome"], "NOT_COVERED", "ERROR")]
    ctl_uncovered = sum(1 for r in controls if r["tightened_outcome"] == "NOT_COVERED")
    ctl_error = sum(1 for r in controls if r["tightened_outcome"] == "ERROR")
    tgt: dict = {}
    for r in targets:
        tgt[r["tightened_outcome"]] = tgt.get(r["tightened_outcome"], 0) + 1
    ratios = sorted(r["tightened_runtime_s"] / r["default_runtime_s"] for r in rows
                    if r.get("default_runtime_s") and r.get("tightened_runtime_s"))
    runtime = {"n": len(ratios), "median_ratio": ratios[len(ratios) // 2] if ratios else None,
               "min_ratio": ratios[0] if ratios else None, "max_ratio": ratios[-1] if ratios else None}
    req_rows = []
    for tag in dict.fromkeys(r["tag"] for r in rows):
        sq, nq = src_jobs.get(tag) or {}, new_jobs.get(tag) or {}
        mine = [r for r in rows if r["tag"] == tag]
        job_rows = []
        for j in nq.get("jobs") or []:
            jm = [r for r in mine if r.get("tightened_job") == j["job"]]
            job_rows.append({"job": j["job"], "pilot": j.get("pilot"), "n_points": len(jm), "fleet_job_id": j.get("job_id"), "state": j.get("state"),
                             "elapsed_s": j.get("elapsed_seconds"), "outcome": j.get("outcome"), "earlier_attempts": j.get("failed_earlier_attempts") or [],
                             "waveform_max_bytes": j.get("waveform_max_bytes"),
                             "not_covered": sum(r["tightened_outcome"] == "NOT_COVERED" for r in jm), "error": sum(r["tightened_outcome"] == "ERROR" for r in jm)})
        req_rows.append({"tag": tag, "selected": mine[0]["selected"], "n_points": len(mine),
                         "n_targets": sum(r["role"] == "target" for r in mine), "n_controls": sum(r["role"] == "control" for r in mine),
                         "default_job_id": sq.get("job_id"), "default_elapsed_s": sq.get("elapsed_seconds"),
                         "tightened_job_id": _job_ids(nq.get("job_id")), "tightened_elapsed_s": nq.get("elapsed_seconds"),
                         "tightened_fleet_outcome": nq.get("outcome"), "tightened_earlier_attempts": nq.get("failed_earlier_attempts") or [],
                         "tightened_not_covered": sum(r["tightened_outcome"] == "NOT_COVERED" for r in mine),
                         "tightened_error": sum(r["tightened_outcome"] == "ERROR" for r in mine),
                         "tightened_jobs": job_rows})
    sel_rows = [r for r in rows if r["selected"]]
    accounting = {"selected_points": len(sel_rows), "selected_targets": sum(r["role"] == "target" for r in sel_rows),
                  "excluded_points": len(rows) - len(sel_rows),
                  "unselected_targets": sum(1 for r in rows if r["role"] == "target" and not r["selected"]),
                  "tightened_not_covered": sum(r["tightened_outcome"] == "NOT_COVERED" for r in rows),
                  "tightened_error": sum(r["tightened_outcome"] == "ERROR" for r in rows),
                  "points_lacking_usable_result": sum(r["tightened_outcome"] in ("NOT_COVERED", "ERROR") for r in rows),
                  "requests_without_job": [q["tag"] for q in req_rows if q["selected"] and not q["tightened_job_id"]]}
    all_jobs = [dict(j, tag=q["tag"]) for q in req_rows for j in q["tightened_jobs"]]
    accounting.update({"jobs_declared": len(all_jobs), "jobs_with_fleet_job": sum(1 for j in all_jobs if j["fleet_job_id"]),
                       "jobs_without_job": [f"{j['tag']}/{j['job']}" for j in all_jobs if not j["fleet_job_id"]],
                       "jobs_timed_out": [f"{j['tag']}/{j['job']}" for j in all_jobs if str(j.get("state")) == "timeout"]})
    solver = None
    if variant is not None:
        solver = {"default": {"key": "default", "options_extra": []},
                  "tightened": {"key": variant.get("key"), "options_extra": list(variant.get("options_extra") or [])}}
    return {"source_record": src_rec.get("record_id"), "solver": solver, "fleet_tools": fleet_tools_comparison(src_rec, points, requests),
            "points_compared": len(rows), "transition_matrix": matrix,
            "targets": {"n": len(targets), "transitions": tgt},
            "controls": {"n": len(controls), "n_changed": len(changed), "n_not_covered": ctl_uncovered, "n_error": ctl_error, "changed": changed},
            "accounting": accounting, "requests": req_rows,
            "runtime_ratio": runtime, "rows": rows}


NOT_REPORTED = "not reported"


def arm_fleet_tools(points, requests) -> dict:
    """What one arm's fleet runners reported, counted: the ngspice banner of each point's log and the runner klt of each fleet job."""
    def count(vals) -> dict:
        c: dict = {}
        for v in vals:
            c[v or NOT_REPORTED] = c.get(v or NOT_REPORTED, 0) + 1
        return dict(sorted(c.items()))
    jobs = [j for q in requests or () for j in (q.get("jobs") or [q])]
    return {"ngspice_points": count(p.get("ngspice") for p in points or ()), "runner_klt_jobs": count(j.get("runner_klt_version") for j in jobs)}


def fleet_tools_comparison(src_rec: dict, points, requests) -> dict:
    """The fleet tool versions of the two arms side by side.  ``*_same`` is None when an arm reported none (not comparable)."""
    d, t = arm_fleet_tools(src_rec.get("points"), src_rec.get("requests")), arm_fleet_tools(points, requests)

    def same(k: str) -> bool | None:
        a, b = set(d[k]) - {NOT_REPORTED}, set(t[k]) - {NOT_REPORTED}
        return a == b if a and b else None
    return {"default": d, "tightened": t, "ngspice_same": same("ngspice_points"), "runner_klt_same": same("runner_klt_jobs")}


def source_drift_md(sd: dict) -> list[str]:
    """The tracked-input line of a comparison: which deck inputs differ between the two arms' submit commits.

    It states the path-level measurement and its limits, and nothing that was not measured: a listed path says
    its content differs, not how the simulated circuit differs, and an empty list says nothing about the fleet's
    tools or the checker.
    """
    inputs = ", ".join(f"`{x}`" for x in sd.get("deck_inputs") or DECK_INPUTS)
    src, new = (sd.get("source_sha") or "unknown"), (sd.get("tightened_sha") or "unknown")
    span = f"between the commit the source record's grid was submitted from (`{src}`) and the commit this run's first jobs were submitted from (`{new}`), over {inputs}"
    scope = ("This compares those Git paths only. It does not cover the simulator or runner version on the fleet (reported below), "
             "the PDK tree a runner resolved, or the checker revision that graded each arm.")
    paths = sd.get("paths")
    if paths is None:
        L = [f"**Tracked deck inputs: NOT DETERMINABLE** {span}: a submit commit is missing from one of the two records, or git could not compare them. "
             f"The commit this record was written from does not stand in for it. The per-point deltas below are not attributed to the solver options. {scope}"]
    elif not paths:
        L = [f"**Tracked deck inputs: no path differs** {span}. {scope} "
             "On its own it does not establish that the solver options are the only difference between the two arms."]
    else:
        L = [f"**Tracked deck inputs: CHANGED** {span}: " + ", ".join(f"`{x}`" for x in paths) + ". "
             "A path is listed when its content differs at all (a comment-only edit is listed too), so this line names the changed inputs and does not say how the simulated circuit differs. "
             f"The per-point deltas below are not attributed to the solver options alone, and the control arm is not evidence that isolates the solver. {scope}"]
        commits = sd.get("commits")
        if commits is None:
            L += ["", "The commits touching those inputs could not be listed (`git log` gave no answer)."]
        elif not commits:
            L += ["", f"`git log {src[:8]}..{new[:8]}` lists no commit touching those inputs."]
        else:
            L += ["", f"Commits touching those inputs (`git log {src[:8]}..{new[:8]}`):", ""] + [f"- `{c}`" for c in commits]
    later = sd.get("tightened_later_submit_shas") or []
    unknown = sd.get("tightened_later_submit_unknown") or 0
    if later:
        within = sd.get("tightened_later_submit_paths")
        lead = "This run's later jobs were submitted from" if not unknown else "This run's later launches that recorded a submit commit came from"
        L += ["", f"{lead} {len(later)} further commit(s) (" + ", ".join(f"`{s[:8]}`" for s in later) + "): "
              + ("whether their tracked deck inputs match the first submit's is not determinable." if within is None else
                 "none of the tracked deck inputs differs between any of them and the first submit." if not within else
                 "these tracked inputs differ between them and the first submit, so the line above does not describe every job: " + ", ".join(f"`{x}`" for x in within) + ".")]
    if unknown:
        L += ["", f"{unknown} later launch(es) of this run recorded no submit commit" + (", so the sentence above does not cover them" if later else "") + ". "
              "Whether every job of this arm was submitted with the first submit's tracked deck inputs is not determinable."]
    return L + [""]


def fleet_tools_md(ft: dict) -> list[str]:
    """The fleet-tool line of a comparison: the simulator and runner versions each arm's runners reported."""
    def arm(a: dict) -> str:
        return ("ngspice " + (", ".join(f"`{k}` on {n} point(s)" for k, n in a["ngspice_points"].items()) or "on no point")
                + "; runner klt " + (", ".join(f"`{k}` on {n} job(s)" for k, n in a["runner_klt_jobs"].items()) or "on no job"))
    word = {True: "the same in both arms", False: "DIFFERENT between the arms", None: "not comparable (an arm reported none)"}
    return [f"**Fleet simulator and runner, as each arm's runners reported them**: default arm: {arm(ft['default'])}. Tightened arm: {arm(ft['tightened'])}. "
            f"ngspice version: {word[ft['ngspice_same']]}. Runner klt version: {word[ft['runner_klt_same']]}.", ""]


def render_comparison_md(cmp: dict) -> list[str]:
    L = [f"## Tightened-vs-default comparison (source record `{cmp['source_record']}`)", "",
         "Every declared point appears exactly once: the **default** verdict is the source record's outcome for that point, the **tightened** verdict is this record's. "
         "The solver options are the declared difference between the two arms. What else was measured about them follows: "
         "the tracked deck inputs at their submit commits and the tool versions their fleet runners reported.", ""]
    sd = cmp.get("source_deck_drift") or {}
    L += source_drift_md(sd)
    if cmp.get("fleet_tools"):
        L += fleet_tools_md(cmp["fleet_tools"])
    L.append("### Transition matrix (default -> tightened)")
    L.append("")
    L.append("| default \\ tightened | " + " | ".join(OUTCOMES) + " |")
    L.append("|---|" + "---|" * len(OUTCOMES))
    for d in OUTCOMES:
        row = cmp["transition_matrix"].get(d, {})
        L.append(f"| {d} | " + " | ".join(str(row.get(t, 0)) for t in OUTCOMES) + " |")
    L.append("")
    t, c = cmp["targets"], cmp["controls"]
    L.append(f"- **Targets (source NONPHYSICAL, {t['n']} points)**: " + (", ".join(f"{o} {n}" for o, n in sorted(t["transitions"].items())) or "none") + ".")
    L.append(f"- **Controls (source PASS/FAIL, {c['n']} points)**: {c['n'] - c['n_changed'] - c.get('n_not_covered', 0) - c.get('n_error', 0)} unchanged, {c['n_changed']} changed, {c.get('n_error', 0)} ERROR and {c.get('n_not_covered', 0)} NOT_COVERED in the tightened run (not graded, so neither agreement nor change). Changed control verdicts are retained below as evidence, not discarded; control agreement is not a precondition for this record.")
    a = cmp.get("accounting") or {}
    if a:
        L.append(f"- **Accounting**: {a['selected_points']} selected point(s) ({a['selected_targets']} source-NONPHYSICAL targets), {a['excluded_points']} excluded "
                 f"({a['unselected_targets']} of them targets); tightened NOT_COVERED {a['tightened_not_covered']}, ERROR {a['tightened_error']}; "
                 f"selected requests with no tightened fleet job: {', '.join(a['requests_without_job']) or 'none'}.")
        if a.get("jobs_declared"):
            L.append(f"- **Declared fleet jobs** (split per `tightened_rerun.job_split`): {a['jobs_declared']} job(s), {a['jobs_with_fleet_job']} with a fleet job id; "
                     f"{len(a['jobs_without_job'])} without one ({', '.join(a['jobs_without_job']) or 'none'}); {len(a['jobs_timed_out'])} hit the whole-job limit"
                     f" ({', '.join(a['jobs_timed_out']) or 'none'}); {a['points_lacking_usable_result']} point(s) still lack a usable tightened result (NOT_COVERED or ERROR)"
                     + (f"; {len(a['deferred_over_limit'])} job(s) deferred as projected over the limit ({', '.join(a['deferred_over_limit'])})" if a.get("deferred_over_limit") else "") + ".")
    if cmp.get("solver"):
        sv = cmp["solver"]["tightened"]
        L.append(f"- **Solver settings**: default = the testbench's declared `.options method=gear trtol=50`; tightened `{sv['key']}` = the same line + `{' '.join(sv['options_extra'])}`.")
    rt = cmp["runtime_ratio"]
    if rt["n"]:
        L.append(f"- **Runtime, tightened vs default** (per corner, {rt['n']} points with both measured): median x{rt['median_ratio']:.2f}, range x{rt['min_ratio']:.2f} - x{rt['max_ratio']:.2f}.")
    L.append("")
    if cmp.get("requests"):
        L.append("### Per-request fleet jobs (default -> tightened)")
        L.append("")
        L.append("| request | selected | targets / controls | default job | default elapsed (s) | tightened job | tightened elapsed (s) | tightened fleet outcome | NOT_COVERED | ERROR | earlier attempts |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for q in cmp["requests"]:
            L.append(f"| {q['tag']} | {'yes' if q['selected'] else 'no'} | {q['n_targets']} / {q['n_controls']} | {q['default_job_id']} | {fmt(q['default_elapsed_s'], '.0f')} | "
                     f"{q['tightened_job_id']} | {fmt(q['tightened_elapsed_s'], '.0f')} | {str(q['tightened_fleet_outcome'])[:60]} | {q['tightened_not_covered']} | {q['tightened_error']} | {len(q['tightened_earlier_attempts'])} |")
        L.append("")
        if any(q.get("tightened_jobs") for q in cmp["requests"]):
            L.append("### Tightened fleet jobs (the declared split; one row per job)")
            L.append("")
            L.append("| request | job | pilot | points | fleet job | state | elapsed (s) | fleet outcome | wave cap | NOT_COVERED | ERROR | earlier attempts |")
            L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
            for q in cmp["requests"]:
                for j in q.get("tightened_jobs", ()):
                    L.append(f"| {q['tag']} | {j['job']} | {'yes' if j['pilot'] else 'no'} | {j['n_points']} | {j['fleet_job_id']} | {j['state']} | {fmt(j['elapsed_s'], '.0f')} | "
                             f"{str(j['outcome'])[:60]} | {_cap_label(j.get('waveform_max_bytes'))} | {j['not_covered']} | {j['error']} | {len(j['earlier_attempts'])} |")
            L.append("")
    if c["changed"]:
        L.append("### Changed control points (source physical)")
        L.append("")
        L.append("| request | point | default | tightened | tightened physical | tightened fleet job | default note | tightened note |")
        L.append("|---|---|---|---|---|---|---|---|")
        for r in c["changed"]:
            L.append(f"| {r['tag']} | {r['id']} | {r['default_outcome']} | {r['tightened_outcome']} | {r['tightened_physical']} | {r.get('tightened_job_id')} | {r.get('default_note', '')} | {r['tightened_note']} |")
        L.append("")
    L.append("### Per-point comparison")
    L.append("")
    L.append("Physical = the checker's physicality flag under the unchanged bounds (None = not graded: NOT_COVERED or ERROR).")
    L.append("")
    L.append("| request | point | role | default | tightened | physical default -> tightened | runtime default -> tightened (s) | tightened fleet job | tightened note |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in cmp["rows"]:
        rt_s = f"{fmt(r['default_runtime_s'], '.0f')} -> {fmt(r['tightened_runtime_s'], '.0f')}" if r.get("tightened_runtime_s") else fmt(r["default_runtime_s"], ".0f")
        role = r.get("role", "") + ("" if r.get("selected", True) else " (excluded)")
        L.append(f"| {r['tag']} | {r['id']} | {role} | {r['default_outcome']} | {r['tightened_outcome']} | {r.get('default_physical')} -> {r['tightened_physical']} | {rt_s} | {r.get('tightened_job_id')} | {r['tightened_note']} |")
    L.append("")
    return L


def groups_per_job_text(rec: dict) -> str:
    """The ``groups_per_job`` a split run's submit batches used, for the record's Fleet-jobs line.

    One value when every batch declared the same split; otherwise the first batch's and each later
    batch's (a run is re-declared between its pilot and its remainder under ``tightened_rerun.sizing_rule``).
    """
    first = ((rec.get("matrix") or {}).get("job_split") or {}).get("groups_per_job")
    later = sorted({(b.get("job_split") or {}).get("groups_per_job") for b in (rec.get("run_meta") or {}).get("retries") or []} - {None})
    if not later or later == [first]:
        return str(first)
    return f"{first} in the first submit batch and {'/'.join(str(x) for x in later)} in the later one(s)"


def render_md(rec: dict) -> str:
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], rec["experiment"]["slug"], rec["experiment"]["title"])
    L.append(f"- **Claim**: {rec['experiment']['claim']}")
    L.append(f"- **Netlist provenance**: {rec['experiment']['provenance']} (`{rec['experiment']['provenance_source']}`)")
    if rec.get("deck_source"):
        L += frozen_deck_lines(rec["deck_source"])
    L += sim_common.render_pdk_tools_repo_state(rec)
    t, g = rec["tools"], rec["git"]
    rs = rec["run_source"]
    L.append(f"- **Simulation source commit** (grid submitted from): `{rs.get('sha_full')}` (dirty at submit: {rs.get('dirty')}; pushed to a remote branch at submit: {rs.get('pushed_to_remote')})")
    rl = (rec.get("run_meta") or {}).get("restored_from_ledger")
    if rl:
        L.append(f"- **Run directory rebuilt from the launch ledger** on {rl.get('host')} at {rl.get('at_utc')} ({rl.get('events')} event(s), ledger sha256 `{rl.get('sha256')}`): "
                 "the fleet job ids below come from the ledger, not from this host's receipts")
    gc = (rec.get("run_meta") or {}).get("grade_cache")
    if gc:
        oc = ", ".join(f"{k} {n}" for k, n in (gc.get("outcomes") or {}).items())
        L.append(f"- **Jobs graded as collected** (`collect --grade`): {len(gc['jobs'])} job(s) ({', '.join(f'`{j}`' for j in gc['jobs'])}) were graded by the record's own walk "
                 f"as their attach returned and read back from the run's grade cache (fresh for each report's sha256): {oc}. After grading, {gc['waveform_files_pruned']} waveform "
                 f"file(s) ({gc['waveform_bytes_pruned'] / 1024 ** 3:.1f} GiB) were dropped from the run directory; the per-point `.log` and trace of every such point are in this "
                 "record's evidence, and each job's outputs remain under its S3 prefix for the fleet's artifact lifecycle.")
        gs = gc.get("store") or {}
        if gs.get("jobs"):
            L.append(f"- **Grades kept in the fleet artifact store**: {len(gs['jobs'])} job(s) ({', '.join(f'`{j}`' for j in gs['jobs'])}) under "
                     f"{', '.join(f'`{m}`' for m in gs['manifests'])} (rows, per-point `.log` and trace, and the report each grade is bound to; one new manifest per "
                     "collect, each job cited in the launch ledger by manifest digest and entry digests). A host that never saw the waveforms fetches a job's entries "
                     "back, re-hashes them against the ledger and grades from them; a job graded but never stored is attached and graded again.")
    later = [(x.get("at_utc"), x.get("source") or {}, x.get("submitted_tags") or [], x.get("submitted_jobs") or [], x.get("job_split") or {}) for x in
             (rec.get("run_meta") or {}).get("retries") or [] if x.get("source")]
    if later:
        L.append("- **Later submit batches into this run** (each refused deck drift since the first submit): "
                 + "; ".join(f"{at} from `{src.get('sha_full')}` (dirty {src.get('dirty')}, pushed {src.get('pushed_to_remote')}), {len(tags)} request(s) / {len(jobs)} job(s)"
                             + (f" at {sp.get('groups_per_job')} group(s) per job" if sp else "") for at, src, tags, jobs, sp in later))
    L += grading_md(g, rec.get("grading_provenance"))
    dd = rec["deck_drift"]
    if is_frozen(rec.get("deck_source")):  # the submitted decks are the predecessor's snapshots, NOT what either commit's tree netlists
        reproduce = (f"identical between the two commits, but the submitted decks are NOT what a checkout of either commit regenerates: they are the committed "
                     f"snapshots of predecessor record `{rec['deck_source']['record']}` (`netlist-snapshots/{rec['deck_source']['record']}/<tag>.netlist.spice`), "
                     "which is where to reproduce them from")
    else:
        reproduce = "identical (the submitted decks are the ones a checkout of either commit regenerates)"
    L.append("- **Deck inputs between the two commits** (" + ", ".join(f"`{x}`" for x in DECK_INPUTS) + "): "
             + (reproduce if dd == [] else f"CHANGED {dd}" if dd else "not determinable"))
    nm = [q["tag"] for q in rec["requests"] if q.get("job_id") and q.get("netlist_matches_report") is False]
    pend = [q["tag"] for q in rec["requests"] if q.get("job_id") and q.get("netlist_matches_report") is None]
    L.append("- **Submitted netlist vs fleet report sha256**: " + ("MISMATCH for " + str(nm) if nm else "all match" if not pend else "no mismatch")
             + (f"; NOT YET COMPARED (no runner digest returned) for {pend}" if pend else ""))
    L.append(f"- **Fleet runner**: klt `{t['fleet_runner_klt']}` / `{t['fleet_ngspice']}` (client klt `{t['klt_client']}`); {t['fleet_note']}")
    klu_n = t.get("fleet_klu_points")
    if klu_n is not None and (klu_n or "klu" in (rec.get("solver_variant") or {}).get("options_extra", [])):
        L.append(f"- **Netlist-carried KLU on the runner**: ngspice announced `Using KLU as Direct Linear Solver` in {klu_n} of {rec['matrix']['n_points_graded']} graded point log(s); absence on a graded point means the SPARSE default solver ran there.")
    L.append(f"- **Host tool caveat**: {t['xschem_note']}")
    m = rec["matrix"]
    L.append("- **Corner matrix**: process " + ", ".join(m["process"]) + "; temperature " + ", ".join(f"{cr.fmt_temp(x)} C" for x in m["temperature_c"]) + "; starting supply " + ", ".join(f"{v:.2f} V" for v in m["supply_v"]))
    L.append(f"- **Declared**: {m['n_requests']} request(s) x {m['points_per_request']} = {m['n_points']} points; {m['n_requests_submitted']} request(s) accepted by the fleet, {m.get('n_requests_with_report')} with a usable report; {m['n_points_graded']} points graded, {m['n_points_not_covered']} NOT_COVERED (never counted as covered).")
    if m.get("job_split"):
        supplies_per_group = len(m["supply_v"])
        supply_label = "supply" if supplies_per_group == 1 else "supplies"
        L.append(f"- **Fleet jobs**: every request is submitted as declared jobs of at most {groups_per_job_text(rec)} (process, temperature) group(s), "
                 f"{supplies_per_group} starting {supply_label} per group, "
                 f"per the operator ruling of 2026-12-06 (option a: fewer points per job, same tolerance; experiment.json `tightened_rerun.job_split`): "
                 f"{m.get('n_jobs_declared')} job(s) declared, {m.get('n_jobs_with_fleet_job')} reached the fleet, {m.get('n_jobs_timed_out', 0)} hit the whole-job limit. "
                 "A pilot job is a declared single-group timing job; its points count like any other.")
    sv = rec.get("solver_variant") or {}
    if sv.get("key", "default") != "default":
        L.append(f"- **Solver variant**: `{sv['key']}` -- `.options {' '.join(sv.get('options_extra') or [])}` appended to the testbench's declared default options line (experiment.json `solver_variants`); the variant changes nothing else in the decks this run generates. What was measured to differ from the comparison source record (tracked deck inputs, fleet tool versions) is under the comparison heading. {sv.get('label', '')}")
    wc = rec.get("waveform_cap")
    if wc:
        L.append(f"- **Waveform artifact cap**: `options.waveform_max_bytes` = {_cap_label(wc['bytes'])} ({wc['bytes']} B) on every job submitted after the declaration in experiment.json `tightened_rerun.waveform_cap`; "
                 f"jobs launched before it ran under klt's default 1 GiB and are kept as they ran (per-job `wave cap` column below). A klt artifact-conversion cap, not part of the simulated deck: a rawfile over it is ERROR with the `waveform_too_large` diagnostic on record.")
    L.append("- **Statistical convention**: N/A (corner-matrix check)")
    L.append("- **PTAT/CTAT loading**: open (no output buffer exists); RESETn unloaded; no ideal bias/sensor substitution; committed XMN1 L=20 W=0.42, no diagnostic edits.")
    L.append("")
    L.append("## Measurement definitions (exploratory; none is a ratified bound)")
    for k, v in rec["definitions"].items():
        L.append(f"- **{k}**: {v}")
    L.append("")
    s = rec["summary"]
    L.append("## Outcome totals")
    L.append("| " + " | ".join(OUTCOMES) + " |")
    L.append("|" + "---|" * len(OUTCOMES))
    L.append("| " + " | ".join(str(s["total"][o]) for o in OUTCOMES) + " |")
    L.append(f"\nFailure codes (graded points): {s['fail_codes'] or 'none'}")
    L.append(f"\nNONPHYSICAL breakdown (a point may count in several rows): {s['nonphysical_breakdown']}")
    L.append("")
    L.append("## Per-request fleet submissions and outcome counts")
    L.append("| request | kind | floor V | hold | fall V/s | recov V/s | tstop ms | tmax us | fleet outcome | job id | " + " | ".join(OUTCOMES) + " |")
    L.append("|" + "---|" * (10 + len(OUTCOMES)))
    for r in rec["requests"]:
        st, c = r["stimulus"], s["by_request"][r["tag"]]
        L.append(f"| {r['tag']} | {r['kind']} | {st['vlow']:g} | {st['th']:g} | {st['sf']:g} | {st['sr']:g} | {r['tstop_s'] * 1e3:.4g} | {r['tmax_s'] * 1e6:.3g} | {str(r.get('outcome'))[:60]} | {_job_ids(r.get('job_id'))} | " + " | ".join(str(c[o]) for o in OUTCOMES) + " |")
    L.append("")
    if any(r.get("jobs") for r in rec["requests"]):
        L.append("## Per-job fleet submissions (the declared split)")
        L.append("Each request's 45 points are cut into declared jobs (one process corner x its temperatures x every starting supply). `job` is the declared job id, `pilot` marks a declared timing pilot job; an earlier attempt is a refused or failed submit that was archived, never overwritten.")
        L.append("")
        L.append("| request | job | pilot | points | fleet job | instance | state | elapsed (s) | fleet outcome | wave cap | netlist = report | earlier attempts | launch (ledger) |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in rec["requests"]:
            for j in r.get("jobs") or []:
                L.append(f"| {r['tag']} | {j['job']} | {'yes' if j.get('pilot') else 'no'} | {len(j['corners'])} | {j.get('job_id')} | {j.get('instance_type')} | {j.get('state')} | {fmt(j.get('elapsed_seconds'), '.0f')} | "
                         f"{str(j.get('outcome'))[:60]} | {_cap_label(j.get('waveform_max_bytes'))} | {j.get('netlist_matches_report')} | {len(j.get('failed_earlier_attempts') or [])} | {_launch_text(j.get('launch'))} |")
        L.append("")
        L.append("`wave cap` is the `options.waveform_max_bytes` the job's request carried (`klt default` = 1 GiB, every job launched before `tightened_rerun.waveform_cap` was declared): a klt artifact-conversion cap, not part of the simulated deck.")
        L.append("")
    ll = rec.get("launch_ledger")
    if ll:
        L.append("## Launch ledger")
        L.append("")
        c = ll.get("event_counts") or {}
        L.append(f"`{ll['path']}` (sha256 `{ll['sha256']}`, {ll['events']} event(s) when this record was {'last amended' if rec.get('amendments') else 'written'}: "
                 + ", ".join(f"{k} {c[k]}" for k in sorted(c)) + ") is the receipt of every fleet launch of this run, appended as each launch, "
                 "refusal, adoption or attach happened: declared job, fleet job id, deck and request digests, the commit launched from, the klt receipt. "
                 "It lives in the repository so a step that ends before its fleet jobs return does not strand the collection on its own host.")
        L.append("")
        L.append(f"Launched and not collected when this record was written: {len(ll.get('pending') or [])} job(s)" + (f" ({', '.join(ll['pending'])})" if ll.get("pending") else "") + ".")
        L.append("")
        L.append("| declared job | launch | fleet job | launched at | launch commit | launch host | collected at | fleet state | refusals |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for k, s in (ll.get("jobs") or {}).items():
            L.append(f"| {k} | {s.get('launch_event') or 'not launched'} | {s.get('fleet_job_id')} | {s.get('launched_at')} | {s.get('launch_source_sha')} | {s.get('launch_host')} | "
                     f"{s.get('collected_at')} | {s.get('collected_state')} | {s.get('n_refused', 0)} |")
        L.append("")
        for f in ll.get("refusals") or []:
            L.append(f"- refused {f['at_utc']} `{f['tag']}{'' if f.get('job') is None else '/' + f['job']}`: {f.get('code') or f.get('status')} {f.get('message', '')[:160]}")
        for f in ll.get("abandoned") or []:
            L.append(f"- abandoned `{f['tag']}{'' if f.get('job') is None else '/' + f['job']}` fleet job {f.get('fleet_job_id')} (recorded {f['at_utc']}): {f.get('reason')}")
        for u in ll.get("unresolved_attempts") or []:
            later = ", ".join(f"{l['fleet_job_id']} (seq {l['seq']})" for l in u.get("later_launches") or [])
            L.append(f"- **unresolved lost submit** `{u['tag']}{'' if u.get('job') is None else '/' + u['job']}` (ledger seq {u['attempt_seq']}, recorded {u['at_utc']}): "
                     "no record ties a fleet job to this submission, so whether it left a job on the fleet, and whether that job ran, is NOT known. "
                     + ("".join(f"The link to fleet job {w['fleet_job_id']} was withdrawn at seq {w['seq']} ({w['at_utc']}): {_sentence(w.get('reason'))} "
                                + (f"Observed then: {_sentence(w['observed'])} " if w.get("observed") else "") for w in u.get("withdrawn_links") or []))
                     + (f"Launched after it: {later}; the points below are graded from that launch's own report." if later else "Nothing was launched after it."))
        L.append("")
        for a in rec.get("amendments") or []:
            b, n = a["launch_ledger_before"], a["launch_ledger_after"]
            L.append(f"**Amended {a['at_utc']}** (`amend-ledger`, at `{a['git'].get('sha')}`, by {a.get('author')}): the launch-ledger citation above was re-read from the ledger "
                     f"after {n['events'] - b['events']} event(s) were appended to it ({', '.join(f'{k} {v}' for k, v in sorted(a['appended_event_counts'].items()))}); as written, "
                     f"this record cited {b['events']} event(s), sha256 `{b['sha256']}`. Reason: {_sentence(a.get('reason'))} Standing changed for {len(a['jobs_changed'])} declared job(s) "
                     f"({', '.join(f'`{k}`' for k in a['jobs_changed'])}); no launch, report, grade or point of this record changed (the earlier standing of each is in the JSON twin).")
            L.append("")
    L.append("## Per-corner table")
    L.append("Columns: outcome; asserts = RESETn assertions after t0; req = required-to-assert (dwell below V_MUST); VDD@assert; t_assert/t_release (ms, absolute); baseline ok; Ibias delivered baseline / min / end (uA, = +id of XMPIB); IBIAS node baseline / min (V); max sample gap vs required (us); note = failure codes, else unresolved reasons or error class.")
    for r in rec["requests"]:
        pts = [p for p in rec["points"] if p["tag"] == r["tag"]]
        L.append("")
        L.append(f"### {r['tag']}")
        L.append("| point | outcome | asserts | req | VDD@assert (V) | t_assert (ms) | t_release (ms) | baseline | Ibias base/min/end (uA) | IBIAS node base/min (V) | gap/req (us) | note |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for p in pts:
            c = p.get("check")
            if p["outcome"] == "NOT_COVERED":
                L.append(f"| {p['id']} | NOT_COVERED | - | - | - | - | - | - | - | - | - | {p.get('reason', '')[:80]} |")
                continue
            if p["outcome"] == "ERROR":
                L.append(f"| {p['id']} | ERROR | - | - | - | - | - | - | - | - | - | {c.get('error_class', '')} {c.get('detail', '')[:80]} |")
                continue
            rs, db, ibn, rz = c["resetn"], c["delivered_bias"], c["ibias_node"], c["resolution"]
            note = ",".join(c["fail_codes"]) or "; ".join(c["unresolved_reasons"])[:90] or ("NONPHYSICAL: " + ",".join(c["physical"]["violations_after_t0"]) if p["outcome"] == "NONPHYSICAL" else "")
            if p["outcome"] == "NONPHYSICAL":
                ph = c["physical"]
                note = (f"NONPHYSICAL {ph['node_violation_phase'] or 'no node violation'}"
                        + (f" [{','.join(sorted(ph['violations_after_t0']))}]" if ph["violations_after_t0"] else "")
                        + (" supply-current-reversed(end)" if ph["supply_current_reversed_at_end"] else "")
                        + (" delivered-bias-sign" if not ph["delivered_bias_sign_ok"] else ""))[:140]
            u = lambda x: "n/a" if x is None else f"{x * 1e6:.3g}"  # noqa: E731
            ms = lambda x: "n/a" if x is None else f"{x * 1e3:.5g}"  # noqa: E731
            L.append(f"| {p['id']} | {p['outcome']} | {rs['n_assert']} | {'y' if c['detectability']['required_to_assert'] else 'n'} | {fmt(rs['vdd_at_assert_v'], '.3f')}{'*' if rs['assertion_rail_limited'] else ''} | {ms(rs['t_assert_s'])} | {ms(rs['t_release_s'])} | "
                     f"{'ok' if c['baseline']['ok'] else 'UNREADY'} | {u(db['baseline_a'])}/{u(db['min_after_t0_a'])}/{u(db['end_a'])} | {fmt(ibn['baseline_v'], '.3f')}/{fmt(ibn['min_after_t0_v'], '.3f')} | {rz['max_dt_dip_window_s'] * 1e6:.3g}/{rz['required_max_dt_s'] * 1e6:.3g} | {note} |")
    L.append("")
    L.append("`*` = assertion was rail-limited (VDD <= V_IL at the crossing): RESETn could not stay high regardless of the comparator.")
    L.append("")
    if rec.get("cost_projections"):
        L.append("## Pilot runtime projection (made before the remaining requests were submitted)")
        L.append("")
        for cp in rec["cost_projections"]:
            if cp.get("scope") == "jobs":
                L.append(f"- {cp.get('at_utc')} (per-job projection at {cp.get('groups_per_job')} group(s) per job): " + "; ".join(
                    f"`{p['tag']}/{p['job']}` fleet job {p.get('job_id')} ({p.get('state')}) {fmt(p.get('elapsed_seconds'), '.0f')} s, "
                    + ("hit the whole-job limit, corner runtimes lost" if p.get("timed_out") else "corner runtimes " + ", ".join(f"{cid} {fmt(rt, '.0f')} s" for cid, rt in (p.get("corners") or {}).items()))
                    for p in cp["pilots"])
                    + f". Ratio x{'>=' if cp.get('lower_bound') else ''}{fmt(cp.get('ratio'), '.2f')} on {cp.get('workers')} runner(s), job overhead {fmt(cp.get('overhead_s'), '.0f')} s, against the {cp['limit_s']:.0f} s per-job limit: "
                    + f"{cp.get('n_over_limit')} job(s) projected over it, {cp.get('n_corner_over_limit')} job(s) ({cp.get('points_no_split_can_fit')} point(s)) holding a corner that alone outruns it, {cp.get('n_unprojected')} not projected. Basis: {cp.get('basis')}.")
                continue
            L.append(f"- {cp.get('at_utc')}: pilots " + ", ".join(f"`{p['tag']}` job {p.get('job_id')} {fmt(p['default_elapsed_s'], '.0f')} -> {fmt(p['tightened_elapsed_s'], '.0f')} s ({p.get('state') or 'done'}; elapsed x{'>=' if p.get('timed_out') else ''}{fmt(p['elapsed_ratio'], '.2f')}, corner-sum x{fmt(p['corner_sum_ratio'], '.2f')})" for p in cp["pilots"])
                     + (f"; limit from {cp['limit_source']}" if cp.get("limit_source") else "") + f"; worst ratio x{'>=' if cp.get('lower_bound') else ''}{fmt(cp['worst_ratio'], '.2f')}{' (lower bound: a pilot hit the job limit, its corner runtimes were lost)' if cp.get('lower_bound') else ''} against the {cp['limit_s']:.0f} s per-job limit; {cp['n_over_limit']} request(s) projected over it. "
                     + "Projected max: " + fmt(max((p["projected_tightened_elapsed_s"] or 0) for p in cp["projection"]), ".0f") + " s.")
        L.append("")
    if rec.get("comparison"):
        L += render_comparison_md(rec["comparison"])
    if rec.get("requalification"):
        L += render_requalification_md(rec["requalification"])
    if rec.get("submit_failures"):
        L.append("## Fleet submit failures / refusals (recorded, no local fallback)")
        for f in rec["submit_failures"]:
            L.append(f"- `{f['tag']}{'' if f.get('job') is None else '/' + f['job']}`: {f['reason']}")
        L.append("")
    L.append("## Absent coverage (stated, not hidden)")
    for a in rec["absent_coverage"]:
        L.append(f"- {a}")
    L.append("")
    if rec.get("follow_on"):
        L += ["## Notes", rec["follow_on"], ""]
        if rec.get("amendments"):  # the notes are kept as written: what they say of the launch history is read with the amendment
            L += [f"**Amended since these notes were written** ({', '.join(a['at_utc'] for a in rec['amendments'])}): the notes above are kept as written. Where they describe "
                  "how a lost submit was closed, the launch ledger section above is the statement that stands"
                  + (f": {len(rec['launch_ledger'].get('unresolved_attempts') or [])} lost submit(s) are unresolved, each named there." if rec.get("launch_ledger") else "."), ""]
    L += sim_common.record_footer_lines(
        rec, "sim/brownout-top/run_brownout_campaign.py",
        after_supersedes=[f"- **Companion of**: `{rec['companion_of']}` -- the default-deck record stays as evidence; this solver-variant record is reported beside it and does not replace it."]
        if rec.get("companion_of") else ())
    return "\n".join(L)


def absent(man: dict) -> list[str]:
    return [
        "The initial dip grid is exploratory and bounded (see experiment.json grid.not_covered); no brown-out envelope is claimed or ratified (DR-003 Sec8). The expansion policy is declared in the manifest.",
        "Recovery slew is varied one-factor-at-a-time around the center point only, not crossed with the full floor x hold x fall cube.",
        "The orthogonal ll/hh passive-skew axis and mismatch Monte Carlo are not exercised; PTAT/CTAT are open; no post-layout parasitics.",
        "temp_core startup artifacts of #86 are not presumed fixed: an affected point shows up as an UNRESOLVED baseline, a NONPHYSICAL node, or an ERROR in the table, not as a PASS.",
        "POR_RAW-referenced and VDD-level GLITCH characterization is the sibling child of #106 and is not exercised here.",
    ]


def cmd_record(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    rp = run_dir / "run.json"
    if not rp.is_file() and not ledger_read(args.run_id):
        raise SystemExit(f"{rp} does not exist and run {args.run_id} has no launch ledger")
    run_variant = json.loads(rp.read_text()).get("solver_variant", "default") if rp.is_file() else None
    variant_key = args.variant or run_variant
    if not variant_key:
        raise SystemExit(f"give --variant when run {args.run_id} has no run.json yet")
    variant = variant_of(man, variant_key)
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    # a host that never saw this run grades it from the ledger and the grade store: the job directories and
    # the stored grades are rebuilt here first (nothing is launched or attached)
    restored = restore_run(args.run_id, run_dir, man, variant_key, pdk)
    if restored["created"] or restored["grades"]:
        say(f"restored {len(restored['created'])} job director(y/ies) and fetched {len(restored['grades'])} stored grade cache(s) of run {args.run_id} "
            f"from {_rel(ledger_path(args.run_id))} (nothing launched, nothing attached)")
    if restored["projections"]:
        say(f"restored {len(restored['projections'])} pilot cost projection(s) of run {args.run_id} from its records' netlist snapshots")
    meta = json.loads(rp.read_text())
    if run_variant is not None and variant_key != run_variant:
        raise SystemExit(f"run {args.run_id} was submitted with solver variant '{run_variant}', not '{variant_key}'")
    gi = source_state()
    drift = deck_drift((meta.get("source") or {}).get("sha_full"), gi.get("sha_full"))
    sim_common.refuse_unrecordable(gi, drift, args.allow_dirty, args.allow_deck_drift)
    now = datetime.now(timezone.utc)
    record_id = f"{now:%Y%m%d}-{now:%H%M%S}-{gi['sha']}"
    rec_dir = HERE / "records"
    corners_dir = evidence_store.stage_dir_for(HERE.name, record_id)  # git-ignored scratch; stored below
    snap_dir = HERE / "netlist-snapshots" / record_id
    sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", corners_dir, snap_dir, evidence_store.manifest_path(HERE.name, record_id)))
    reqs = plan_requests(man)
    ledger = ledger_summary(args.run_id)
    points, requests = [], []
    for r in reqs:
        res = analyze_request(r, run_dir, man, corners_dir, write=True, ledger=(ledger or {}).get("jobs"))
        points += res["points"]
        requests.append(res["info"])
        for j in plan_jobs(man, r):
            sim_common.snapshot_request_artifacts(job_dir(run_dir, r, j), job_label(j), snap_dir, corners_dir, run_dir, REPO_ROOT)
    snap_dir.mkdir(parents=True, exist_ok=True)
    if (run_dir / "run.json").is_file():
        shutil.copyfile(run_dir / "run.json", snap_dir / "run.json")
    cost_files = sorted(run_dir.glob("cost-projection-*.json"))
    for cf in cost_files:
        shutil.copyfile(cf, snap_dir / cf.name)
    cost_projections = [json.loads(cf.read_text()) for cf in cost_files]
    fails = submit_failures(requests)
    source = meta.get("deck_source")
    pdk_d, tools_d = sim_common.record_pdk_tools(pdk, pin, meta, points, requests)
    if is_frozen(source):  # nothing was netlisted here: the usual xschem caveat would be false
        tools_d["xschem_note"] = FROZEN_XSCHEM_NOTE
    # The fleet half of the PDK block: the SET of stamps the runners that executed this
    # record's requests reported, with its coverage.  Each request's own stamp and the
    # client-resolved PDK it was submitted with stay beside that request under `requests`.
    # a job counts toward the PDK denominator only once a runner answered: a pending or poll-only job holds no stamp to be missing
    pdk_d.update(sim_common.fleet_pdk_fields((sim_common.answered_runner_pdk(j) for q in requests for j in (q.get("jobs") or [q])), pin))
    tools_d["fleet_klu_points"] = sum(1 for p in points if p.get("netlist_klu_announced"))
    decks = deck_provenance(source, requests, gi)
    cnt = declared_counts(man)
    n_graded = sum(1 for p in points if p["outcome"] != "NOT_COVERED")
    comparison = None
    rerun = man.get("tightened_rerun") or {}
    compare_source = args.compare_source
    if not compare_source and variant["key"] != "default" and rerun.get("variant") == variant["key"]:
        compare_source = str(REPO_ROOT / rerun["source_record"])  # a tightened-variant record is always a comparison
    if compare_source:
        src_path = Path(compare_source)
        if not src_path.is_file():
            raise SystemExit(f"--compare-source {src_path} does not exist")
        src_rec = json.loads(src_path.read_text())
        comparison = build_comparison(src_rec, points, requests, variant, selected_rerun_tags(man) if rerun.get("variant") == variant["key"] else None)
        later_sources = [b.get("source") for b in meta.get("retries") or []] + [e.get("source") for e in ledger_read(args.run_id) if e["event"] in ("launched", "adopted")]
        comparison["source_deck_drift"] = source_deck_drift(src_rec, meta.get("source"), later_sources)
        t, c = comparison["targets"], comparison["controls"]
        deferred = list(meta.get("deferred_over_limit") or [])
        for batch in meta.get("retries") or []:
            deferred += batch.get("deferred_over_limit") or []
        comparison["accounting"]["deferred_over_limit"] = sorted(set(deferred))
        say(f"comparison vs {comparison['source_record']}: {comparison['points_compared']} points; targets {t['n']} -> {t['transitions']}; controls {c['n']} with {c['n_changed']} changed, {c.get('n_error', 0)} ERROR, {c.get('n_not_covered', 0)} NOT_COVERED")
    requal = None
    if args.supersedes:  # mapped and refused here, before anything is stored or written
        try:
            requal = requalification_of(args.supersedes, points, requests, decks, run_dir, man)
        except SystemExit:  # this command created both directories (refuse_existing above): a refused mapping leaves no half record behind
            shutil.rmtree(snap_dir, ignore_errors=True)
            shutil.rmtree(corners_dir, ignore_errors=True)
            raise
        requal["successor"] = record_side({"record_id": record_id, "pdk": pdk_d, "git": gi, "run_source": meta.get("source") or {},
                                           "run_meta": {"run_id": meta.get("run_id")}, "summary": summarize(points)}, "successor")
        say(f"supersedes {requal['predecessor_record']}: {requal['points_compared']} point(s) mapped; {requal['n_verdict_changed']} verdict change(s), "
            f"{requal['n_successor_lost']} lost, {len(requal['physicality_changed'])} physicality change(s)")
    art_manifest, art_summary = evidence_store.store_or_exit(HERE.name, record_id, corners_dir)
    ph = man["grading"]
    record = {
        "record_id": record_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(), "supersedes": args.supersedes,
        "solver_variant": variant, "comparison": comparison, "cost_projections": cost_projections, "launch_ledger": ledger,
        "deck_source": decks, "requalification": requal,
        "waveform_cap": rerun.get("waveform_cap") if (rerun.get("variant") == variant["key"] and rerun.get("waveform_cap")) else None,
        "companion_of": (comparison or {}).get("source_record"),
        "experiment": {k: man[k] for k in ("slug", "title", "claim", "provenance", "provenance_source", "statistical_convention")},
        "pdk": pdk_d,
        "tools": tools_d,
        "git": gi, "run_source": meta.get("source", {}), "deck_drift": drift,
        "source_deck_drift": (comparison or {}).get("source_deck_drift"),
        "grading_provenance": grading_provenance(man, reqs, run_dir),
        "run_meta": {**{k: meta.get(k) for k in ("run_id", "started_utc", "submitted_tags", "submitted_jobs", "deferred_over_limit", "job_split", "retries", "submit_mode", "collects", "restored_from_ledger")},
                     "grade_cache": grade_cache_summary(args.run_id)},
        "matrix": {"process": man["corners"]["process"], "temperature_c": man["corners"]["temperature_c"], "supply_v": man["corners"]["supply_v"],
                   "n_requests": cnt["requests"], "points_per_request": cnt["points_per_request"], "n_points": cnt["points"],
                   "n_requests_submitted": sum(1 for q in requests if q.get("job_id") or any(_job_accepted(j) for j in (q.get("jobs") or [q]))),
                   # a usable report is one a runner answered with (it carries the report-derived provenance); an accepted job still pending or poll-timed-out is submitted only
                   "n_requests_with_report": sum(1 for q in requests if any("netlist_matches_report" in j for j in (q.get("jobs") or [q]))),
                   "n_points_graded": n_graded, "n_points_not_covered": cnt["points"] - n_graded,
                   "job_split": meta.get("job_split"), "n_jobs_declared": sum(len(q.get("jobs") or []) for q in requests) or None,
                   "n_jobs_with_fleet_job": sum(1 for q in requests for j in (q.get("jobs") or []) if _job_accepted(j)) if any(q.get("jobs") for q in requests) else None,
                   "n_jobs_timed_out": sum(1 for q in requests for j in (q.get("jobs") or []) if str(j.get("state")) == "timeout") if any(q.get("jobs") for q in requests) else None,
                   "is_subset": n_graded != cnt["points"], "subset_reason": None if n_graded == cnt["points"] else "see NOT_COVERED rows and submit failures"},
        "definitions": {"levels": ph["levels"], "assertion": ph["assertion"], "detectability": ph["detectability"], "baseline": ph["baseline"], "recovery": ph["recovery"],
                        "delivered bias": ph["delivered_bias"], "resolution": ph["resolution"], "physicality": ph["physicality"], "verdicts": ph["verdicts"],
                        "stimulus": man["stimulus"]["construction"], "observation": man["stimulus"]["observation_rationale"], "grid": man["grid"]["rationale"],
                        "expansion policy": man["grid"]["expansion_policy"], "trace storage": ph["trace_storage"]},
        "requests": requests, "points": points, "summary": summarize(points), "submit_failures": fails,
        "absent_coverage": absent(man), "follow_on": Path(args.notes_file).read_text().strip() if args.notes_file else "",
        "links": {"testbench": "sim/brownout-top/testbench/tb_temp_por_brownout.sch", "manifest": "sim/brownout-top/experiment.json",
                  "driver": "sim/brownout-top/run_brownout_campaign.py", "checker": "sim/brownout-top/brownout_checker.py",
                  "netlist_snapshots": f"sim/brownout-top/netlist-snapshots/{record_id}/", "artifact_manifest": _rel(art_manifest), "artifact_summary": _rel(art_summary),
                  "json": f"sim/brownout-top/records/{record_id}.json", "record": f"sim/brownout-top/records/{record_id}.md"},
    }
    rec_dir.mkdir(parents=True, exist_ok=True)
    (rec_dir / f"{record_id}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=float) + "\n")
    (rec_dir / f"{record_id}.md").write_text(render_md(record))
    print(f"record {record_id}: {n_graded}/{cnt['points']} graded; totals {record['summary']['total']}")
    return 0


# --------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------


def cmd_selftest(args) -> int:
    gi = source_state()
    now = datetime.now(timezone.utc)
    record_id = sim_common.selftest_record_id(now, gi["sha"])
    results = bc.run_selftest(HERE / "selftest")
    ok = all(r["ok"] for r in results)
    pred = None
    if args.supersedes:  # the predecessor's verdict per case, so a re-run self-test is a mapped successor
        p = HERE / "records" / f"{args.supersedes}.json"
        if not p.is_file():
            raise SystemExit(f"--supersedes {args.supersedes} names a record with no .json twin at {_rel(p)}: a superseded self-test is mapped case by case")
        pred = json.loads(p.read_text())
        if not (isinstance(pred.get("cases"), list) and pred["cases"] and "self-test" in str(pred.get("kind"))):
            raise SystemExit(f"--supersedes {args.supersedes} is not a checker self-test record (no cases, or kind {pred.get('kind')!r}): a self-test supersedes only a self-test")
        old_cases = {c["case"]: c for c in pred.get("cases") or []}
        dropped = sorted(set(old_cases) - {r["case"] for r in results})  # predecessor cases this run no longer has
        for r in results:
            o = old_cases.get(r["case"])
            r["predecessor_verdict"] = o.get("verdict") if o else None
            r["same_verdict"] = (o.get("verdict") == r["verdict"]) if o else None
    doc = {"record_id": record_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(), "supersedes": args.supersedes,
           "kind": "brown-out checker self-test (synthetic behavioural stand-ins, no simulation)", "git": gi, "cases": results, "overall_pass": ok}
    head = ["| case | expected | got | failure codes | ok |", "|---|---|---|---|---|"]
    if pred:
        cases = pred.get("cases") or []
        doc["predecessor"] = {"record_id": pred.get("record_id"), "timestamp": pred.get("timestamp"), "author": pred.get("author"), "overall_pass": pred.get("overall_pass"),
                              "git": (pred.get("git") or {}).get("sha"), "n_cases": len(cases),
                              "n_same_verdict": sum(1 for r in results if r["same_verdict"]), "n_changed": sum(1 for r in results if r["same_verdict"] is False),
                              "n_unmapped": sum(1 for r in results if r["same_verdict"] is None),
                              "n_dropped": len(dropped), "dropped": dropped,
                              "changed": [r["case"] for r in results if r["same_verdict"] is False]}
        head = ["| case | predecessor | expected | got | failure codes | ok |", "|---|---|---|---|---|---|"]
    L = [f"# Record {record_id}", "", f"- **Record ID**: {record_id}", "- **Experiment**: `brownout-top` -- checker self-test",
         "- **Claim**: proves `brownout_checker.py` produces PASS / FAIL / ERROR / NONPHYSICAL / UNRESOLVED with the intended precedence on controlled synthetic waveforms with known answers (a clean recovery and a no-dip control PASS, so the checker is not vacuous). No simulation is involved.",
         f"- **Repo state**: `{gi['sha']}` on `{gi['branch']}`" + (" (working tree dirty at run time)" if gi["dirty"] else " (clean working tree)"),
         ""]
    if pred:
        q = doc["predecessor"]
        L.append(f"- **Predecessor** (`supersedes`): `{q['record_id']}` (written {q['timestamp']} by {q['author']} at `{q['git']}`, overall {'PASS' if q['overall_pass'] else 'FAIL'}): "
                 f"its verdict is shown per case below -- {q['n_same_verdict']} of {len(results)} case(s) with the same verdict, {q['n_changed']} changed"
                 + (f" ({', '.join(q['changed'])})" if q["changed"] else "") + f", {q['n_unmapped']} case(s) of this run the predecessor does not list, "
                 f"{q['n_dropped']} predecessor case(s) this run does not have" + (f" ({', '.join(q['dropped'])})" if q["dropped"] else "") + ".")
        L.append("")
    L += head
    for r in results:
        mid = f"{r['predecessor_verdict']} | " if pred else ""
        L.append(f"| {r['case']} | {mid}{r['expected_verdict']} | {r['verdict']} | {', '.join(r['fail_codes']) or '-'} | {'yes' if r['ok'] else 'NO'} |")
    L += sim_common.selftest_footer_lines(doc, ok, "sim/brownout-top/run_brownout_campaign.py selftest")
    sim_common.write_selftest_record(HERE / "records", record_id, doc, L)
    print(f"selftest record {record_id}: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 2


def add_decks_from_arg(parser: argparse.ArgumentParser) -> None:
    """``--decks-from <record-id>``: submit that record's committed decks instead of netlisting this tree (issue #680)."""
    parser.add_argument("--decks-from", dest="decks_from", metavar="RECORD_ID", default=None,
                        help="submit the committed netlist snapshots of this predecessor record byte-for-byte, each verified against the "
                             "digests its runners reported and against the stimulus the manifest declares (a PDK re-qualification: the "
                             "circuit stays at that record's revision); default deck only, so no --variant beside it")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    r = sub.add_parser("run")
    r.add_argument("--jobs", type=int, default=2, help="concurrent fleet submissions (max 2)")
    r.add_argument("--run-id")
    r.add_argument("--variant", help="declared solver variant key (experiment.json solver_variants); default deck if omitted")
    r.add_argument("--only", action="append", help="submit only this declared request tag (repeatable); the rest stay NOT_COVERED")
    r.add_argument("--only-job", action="append", help="submit only this declared fleet job id (repeatable; needs tightened_rerun.job_split)")
    r.add_argument("--pilot", action="store_true", help="submit only the declared pilot jobs (tightened_rerun.job_split.pilot_groups) for timing")
    r.add_argument("--retry-failed", action="store_true")
    r.add_argument("--submit-only", action="store_true", help="launch each selected job and return at once (klt sim --submit-only); collect later with `collect --run-id`")
    r.add_argument("--allow-unprojected", action="store_true", help="submit non-pilot jobs of a split run without a pilot cost projection on disk, or with one that holds no estimate for them (the declared cost rule is otherwise enforced)")
    r.add_argument("--allow-over-limit", action="store_true", help="submit the jobs the latest cost projection puts over the per-job limit (they are deferred by default)")
    add_decks_from_arg(r)
    sim_common.add_capacity_wait_arg(r)
    r.add_argument("--allow-dirty", action="store_true")
    a = sub.add_parser("collect")
    a.add_argument("--run-id", required=True, help="a run launched with `run --submit-only`; attaches to each of its jobs and writes the reports")
    a.add_argument("--jobs", type=int, default=2, help="concurrent attaches (max 2)")
    a.add_argument("--reattach", action="store_true", help="attach again to jobs that already hold a usable report (the earlier report is archived); also attach to a job the fleet reports Spot-reclaimed")
    a.add_argument("--only-job", action="append", help="attach only to this declared fleet job id (repeatable); the other launched jobs stay uncollected")
    a.add_argument("--variant", help="needed only when the run has no run.json yet: the solver variant it was launched with")
    a.add_argument("--grade", action="store_true",
                   help="grade each job as its attach returns (the record's own walk) and drop its waveform files from the run directory; "
                        "the rows, per-point .log and trace stay in the run's grade cache for `record`. A collected job whose grade or store "
                        "citation is missing from the launch ledger is finished too, without attaching again")
    e = sub.add_parser("restore")
    e.add_argument("--run-id", required=True, help="rebuild this run's missing job directories from sim/brownout-top/launch-ledger/<run-id>.jsonl; nothing is launched")
    e.add_argument("--variant", help="needed only when the run has no run.json yet")
    a = sub.add_parser("adopt")
    a.add_argument("--run-id", required=True)
    a.add_argument("--variant", help="needed only when the run has no run.json yet: the solver variant the fleet jobs were launched with")
    a.add_argument("--job-inputs", type=Path, required=True,
                   help="directory holding <fleet job id>/netlist.cir + <fleet job id>/request.json as uploaded to the fleet (read from the job's S3 prefix inputs/), plus an optional index.json")
    a.add_argument("--source-sha", required=True, help="the commit the adopted jobs were launched from")
    a.add_argument("--abandon", action="append", help="record this fleet job of --job-inputs as abandoned (never attached); repeatable")
    a.add_argument("--abandon-reason", default="staged on the fleet but never launched; the client that staged it is gone")
    a.add_argument("--evidence", default="identity established from the job's uploaded inputs (netlist.cir + request.json read from its S3 prefix)")
    a.add_argument("--launched-at", help="launch time of the batch when index.json gives none")
    a.add_argument("--lost-attempt", type=int, help="ledger seq of the lost submit (a non-definitive refusal) that every fleet job of this call -- adopted or "
                   "abandoned -- answers; without it a disposition never settles a lost attempt, which stays pending")
    a.add_argument("--attempt-evidence", help="with --lost-attempt: the record tying the fleet job to that submission attempt")
    add_decks_from_arg(a)
    sim_common.add_capacity_wait_arg(a)
    u = sub.add_parser("unbind")
    u.add_argument("--run-id", required=True)
    u.add_argument("--lost-attempt", type=int, required=True, help="ledger seq of the lost submit (a non-definitive refusal) whose link is withdrawn")
    u.add_argument("--fleet-job", required=True, help="the fleet job the ledger links to that attempt")
    u.add_argument("--reason", required=True, help="why the recorded evidence does not tie the fleet job to that submission attempt")
    u.add_argument("--observed", help="what was observed of the fleet job when the link was withdrawn (kept beside the withdrawal)")
    m = sub.add_parser("amend-ledger")
    m.add_argument("--record-id", required=True, help="a written record whose launch-ledger citation is re-read from the ledger as it stands "
                   "(only link and withdrawal events may have been appended since)")
    m.add_argument("--reason", required=True)
    sim_common.add_record_args(m)
    x = sub.add_parser("probe")
    x.add_argument("--tag", required=True)
    x.add_argument("--variant", help="declared solver variant key (experiment.json solver_variants); default deck if omitted")
    add_decks_from_arg(x)
    x.add_argument("--process", help="one declared process corner (default tt)")
    x.add_argument("--fleet-equivalent", action="store_true", help="omit ngspice_init, as the fleet runner does (default SPARSE solver), for like-for-like single-corner timing")
    x.add_argument("--temp", type=float, help="one declared temperature in C (default 27)")
    x.add_argument("--supply", type=float, help="one declared starting supply in V (default 3.3)")
    x.add_argument("--tstop", type=float, help="shortened stop time (s) for a quick channel-name validation; such a probe is never graded")
    c = sub.add_parser("record")
    c.add_argument("--run-id", required=True)
    c.add_argument("--variant", help="must match the solver variant the run was submitted with (run.json solver_variant)")
    c.add_argument("--compare-source", help="path to the source (default-deck) record .json; writes a per-point default-vs-tightened comparison into this record")
    c.add_argument("--notes-file")
    sim_common.add_record_args(c)
    c.add_argument("--allow-dirty", action="store_true")
    c.add_argument("--allow-deck-drift", action="store_true", help="record even though deck inputs changed since the submit commit (stated in the record)")
    s = sub.add_parser("selftest")
    sim_common.add_record_args(s)
    k = sub.add_parser("cost")
    k.add_argument("--run-id", required=True, help="run holding the tightened pilot reports; projects every predeclared rerun request against tightened_rerun.job_limit_s")
    k.add_argument("--limit-s", type=float, help="project against this per-job limit instead (e.g. the limit the fleet harness actually enforced); recorded with --limit-note")
    k.add_argument("--limit-note", help="where the --limit-s value comes from")
    args = ap.parse_args(argv)
    return {"plan": cmd_plan, "run": cmd_run, "collect": cmd_collect, "restore": cmd_restore, "adopt": cmd_adopt, "unbind": cmd_unbind,
            "amend-ledger": cmd_amend_ledger, "probe": cmd_probe, "record": cmd_record, "selftest": cmd_selftest, "cost": cmd_cost}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
