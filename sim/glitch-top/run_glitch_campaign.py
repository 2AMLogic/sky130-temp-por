#!/usr/bin/env python3
"""Driver for the assembled temp_por_top glitch campaign (issue #117).

Two glitch classes are planned, submitted, graded and RECORDED SEPARATELY:

  por_raw_inject  POR_RAW-domain finite-impedance pulse injection (instrumented
                  assembly: two instrument lines spliced into the DUT subckt).
  vdd_level       symmetric-edge VDD glitch on the unmodified assembly.

Each glitch point is ONE ``klt sim`` request whose corner axes are process x
supply x temperature (45 points); the request goes to the Spot batch fleet.
This script never launches ngspice over a grid.

Subcommands
  plan       print the declared request/point counts per class (no simulation).
  run        build netlists + requests and submit to the fleet (``--backend
             batch``).  Refuses a dirty tree or an unpushed source SHA unless
             ``--allow-dirty``.  A submit failure is kept as evidence -- there is
             NO local fallback.  ``--submit-only`` launches each request and
             returns at once: the jobs then run on the fleet in parallel and
             outlive the session that launched them.  ``--retry-failed`` launches
             again only the requests that hold no report and no uncollected
             launch receipt.  ``--netlist-snapshot <record-id>`` is the
             like-for-like re-run of one class: every request of that
             record's class runs the netlist the superseded record itself
             committed.
  collect    attach to every launched (``--submit-only``) request of a run that
             holds no usable report yet and write its report; nothing is launched.
  probe      ONE single-corner LOCAL request (``--backend local``): netlist /
             channel-name validation only, never a grid.
  record     grade every retrieved waveform with glitch_checker.py and write the
             append-only evidence, ONE record (md + json) PER CLASS.  Unsubmitted
             / refused / missing points are NOT_COVERED.  ``--only-class``
             writes that class's record alone, so each successor names its own
             predecessor through the scalar ``--supersedes``.
  selftest   run the checker's synthetic cases and write a self-test record.

Append-only: ``record`` and ``selftest`` refuse to overwrite any existing path.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import functools
import hashlib
import json
import os
import re
import shutil
import sys
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM_DIR = HERE.parent
REPO_ROOT = SIM_DIR.parent
sys.path.insert(0, str(SIM_DIR / "bin"))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SIM_DIR / "brownout-top"))

import evidence_store  # noqa: E402
import glitch_checker as gc  # noqa: E402
import run_brownout_campaign as rb  # noqa: E402  (generic helpers: provenance, corner ids, outcomes)
import sim_common  # noqa: E402

cr = sim_common.load_corner_run()
say = sim_common.say
fmt = sim_common.fmt

SLUG = "glitch-top"
MANIFEST = HERE / "experiment.json"
TB_SCH = HERE / "testbench" / "tb_temp_por_glitch.sch"
DUT_NETLIST = sim_common.DUT_NETLIST
BUILD = REPO_ROOT / "sim" / "build" / SLUG
MODEL_LIB = sim_common.MODEL_LIB
CLASSES = (gc.CLASS_A, gc.CLASS_B)
OUTCOMES = rb.OUTCOMES
DECK_INPUTS = ("design/netlist", "sim/glitch-top/testbench", "sim/spiceinit", "sim/pdk.json")
PRE_NODE_PHASES = ("pre-glitch", "pre-dip")
POST_NODE_PHASES = ("post-glitch", "post-dip")

corner_id, corners_of = rb.corner_id, rb.corners_of
source_state = rb.source_state

# the two instrument lines (exact text; the selftest and the deck attribution check compare against these)
INJ_MARK = "* GLITCH-TOP INSTRUMENT (not part of the design): POR_RAW injection"
INJ_B = "BINJ INJD VSS V=v(POR_RAW)*(1-v(ginj))"
INJ_R = "RINJ INJD POR_RAW {rinj:g}"
INJ_SAVE = ".save @r.xdut.rinj[i]"


def _g(x: float) -> str:
    return f"{x:g}".replace("+", "").replace("-", "m")


# --------------------------------------------------------------------------
# the declared matrix
# --------------------------------------------------------------------------


def plan_requests(man: dict, cls: str | None = None) -> list[dict]:
    """Declared glitch points.  Every axis is a separate parameter; class A and B never share a request."""
    g, s = man["grid"], man["stimulus"]
    out: list[dict] = []
    # defaults for parameters a class does not use (inert: vlow=99 -> no dip, gen=0 -> no injection)
    inert = {"vlow": 99.0, "th": 0.0, "sf": 1e5, "gen": 0, "tw": 1e-5, "te": 1e-5, "rinj": 1e3}
    base = {"rup": s["power_up_rate_v_per_s"], "t0": s["t0_s"]}

    if cls in (None, gc.CLASS_A):
        a = g["por_raw_inject"]

        def add_a(kind, rinj, tw, te, gen=1):
            tag = "por_raw_control" if kind == "control" else f"por_raw_{kind}_r{_g(rinj)}_w{_g(tw)}_e{_g(te)}"
            out.append({"cls": gc.CLASS_A, "tag": tag, "kind": kind, **base, **inert, "gen": gen, "rinj": rinj, "tw": tw, "te": te})

        for rinj in a["rinj_ohm"]:
            for tw in a["flat_widths_s"]:
                add_a("cube", rinj, tw, a["edge_default_s"])
        c = a["edge_variant_center"]
        for te in a["edge_variants_s"]:
            add_a("edge", c["rinj"], c["tw"], te)
        add_a("control", a["rinj_ohm"][0], a["flat_widths_s"][0], a["edge_default_s"], gen=0)

    if cls in (None, gc.CLASS_B):
        b = g["vdd_level"]

        def add_b(kind, vlow, th, sf):
            tag = "vdd_control" if kind == "control" else f"vdd_{kind}_v{_g(vlow)}_h{_g(th)}_s{_g(sf)}"
            out.append({"cls": gc.CLASS_B, "tag": tag, "kind": kind, **base, **inert, "vlow": vlow, "th": th, "sf": sf})

        for vlow in b["floors_v"]:
            for th in b["holds_s"]:
                add_b("cube", vlow, th, b["slew_default_v_per_s"])
        c = b["slew_variant_center"]
        for sf in b["slew_variants_v_per_s"]:
            add_b("slew", c["vlow"], c["th"], sf)
        add_b("control", 99.0, b["holds_s"][0], b["slew_default_v_per_s"])

    tags = [r["tag"] for r in out]
    if len(set(tags)) != len(tags):
        raise SystemExit("request tag collision in the declared matrix")
    return out


def declared_counts(man: dict, cls: str | None = None) -> dict:
    reqs = plan_requests(man, cls)
    n_corner = len(corners_of(man))
    return {"requests": len(reqs), "points_per_request": n_corner, "points": len(reqs) * n_corner}


def stim_of(req: dict) -> dict:
    if req["cls"] == gc.CLASS_A:
        return {k: req[k] for k in ("rup", "t0", "te", "tw", "rinj", "gen")}
    return {k: req[k] for k in ("rup", "t0", "vlow", "th", "sf")}


def tstop_of(req: dict, man: dict) -> float:
    t_obs = man["stimulus"]["observation_after_recovery_s"]
    if req["cls"] == gc.CLASS_A:
        return gc.tstop_a(stim_of(req), t_obs)
    return gc.tstop_b(max(man["corners"]["supply_v"]), stim_of(req), t_obs)


def tmax_of(req: dict, man: dict) -> float:
    if req["cls"] == gc.CLASS_A:
        return gc.tmax_a(stim_of(req))
    return gc.tmax_b(stim_of(req), min(man["corners"]["supply_v"]))


# --------------------------------------------------------------------------
# netlists and requests
# --------------------------------------------------------------------------


def tb_netlist_head(run_dir: Path, pdk) -> str:
    return sim_common.netlist_tb_head(TB_SCH, run_dir / "tb", pdk)


def splice_injection(dut: str, rinj: float) -> str:
    """Insert the two instrument lines at the end of the temp_por_top subckt (before its .ends).  Nothing else changes."""
    lines = dut.splitlines()
    out, inside, done = [], False, False
    for ln in lines:
        low = ln.strip().lower()
        if low.startswith(".subckt temp_por_top"):
            inside = True
        if inside and not done and low.startswith(".ends"):
            out += [INJ_MARK, INJ_B, INJ_R.format(rinj=rinj)]
            done = True
            inside = False
        out.append(ln)
    if not done:
        raise SystemExit("could not find the temp_por_top subckt end in the committed netlist")
    return "\n".join(out) + "\n"


def build_netlist(head: str, req: dict) -> str:
    dut = sim_common.load_dut_netlist(DUT_NETLIST)
    A = req["cls"] == gc.CLASS_A
    sr = req["sf"]  # symmetric edges: the testbench sr is the class's sf
    params = (f".param rup={req['rup']:g} t0={req['t0']:g} vlow={req['vlow']:g} th={req['th']:g} sf={req['sf']:g} sr={sr:g} "
              f"gen={req['gen']:g} tw={req['tw']:g} te={req['te']:g} rinj={req['rinj']:g}")
    banner = (
        f"* {SLUG}: generated by sim/glitch-top/run_glitch_campaign.py -- do not edit\n"
        f"* request {req['tag']} (class {req['cls']}, {req['kind']}): "
        + ("committed design/netlist/temp_por_top.spice + two POR_RAW injection instrument lines (INSTRUMENTED assembly), PTAT/CTAT open\n"
           if A else "unchanged committed design/netlist/temp_por_top.spice (UNMODIFIED assembly), PTAT/CTAT open\n")
        + params + "\n"
        "* ng_nomodcheck: same setting as sim/spiceinit; carried in the netlist because the fleet runner\n"
        "* ignores options.ngspice_init (see experiment.json fleet.ngspice_note)\n"
        + sim_common.NOMODCHECK_CONTROL
    )
    if A:
        # GINJ must be global so the drive inside the DUT subckt is the testbench's GINJ node
        banner += ".global GINJ\n" + INJ_SAVE + "\n"
        dut = splice_injection(dut, req["rinj"])
    return banner + head + "\n" + dut


DEFAULT_TIMEOUT_S = 7200


def build_request(req: dict, man: dict, backend: str, capacity_wait_s: float = 0, timeout_s: int = DEFAULT_TIMEOUT_S) -> dict:
    tstop, tmax = tstop_of(req, man), tmax_of(req, man)
    c = man["corners"]
    t0 = req["t0"]
    return sim_common.base_request(
        "netlist.spice", backend,
        {"process": c["process"], "supply_v": {"vset": c["supply_v"]}, "temperature_c": c["temperature_c"]},
        {"kind": "tran", "args": f"{min(1e-6, tmax):.3g} {tstop:.9g} 0 {tmax:.3g}"},
        [
            {"name": "vdd_min", "spice": ".meas tran vdd_min MIN v(vdd)", "unit": "V"},
            {"name": "resetn_end", "spice": f".meas tran resetn_end FIND v(resetn) AT={(tstop - 0.1e-3):.9g}", "unit": "V"},
            {"name": "resetn_min_after_t0", "spice": f".meas tran resetn_min_after_t0 MIN v(resetn) FROM={t0:g} TO={tstop:.9g}", "unit": "V"},
        ],
        timeout_s, capacity_wait_s,
    )


def submit_one(req: dict, head: str | None, man: dict, run_dir: Path, capacity_wait_s: float = 0, timeout_s: int = DEFAULT_TIMEOUT_S,
               submit_only: bool = False, netlist: str | None = None) -> dict:
    """Write netlist + request and run ``klt sim --backend batch``; an earlier attempt is archived, never overwritten.

    With ``submit_only`` the job is only launched (``klt sim --submit-only``): the receipt is kept as ``job.json``
    and ``collect --run-id`` attaches to it later.  ``netlist`` is a predecessor's committed deck (a like-for-like
    run) and is then submitted as-is instead of netlisting the live testbench and DUT."""
    d = run_dir / req["tag"]
    res = sim_common.submit_prepared(
        d, netlist if netlist is not None else build_netlist(head, req), build_request(req, man, "batch", capacity_wait_s, timeout_s),
        f"{req['tag']}: {len(corners_of(man))} points -> batch fleet" + (" (launch only)" if submit_only else ""), req["tag"],
        submit_only=submit_only)
    return {"tag": req["tag"], **res}


def pending_launch(d: Path) -> bool:
    """Whether request directory ``d`` of a ``--submit-only`` run holds a launch receipt naming a job id and no USABLE report yet:
    its fleet job is still outstanding.

    An empty or unusable ``report.json`` (a failed attach writes one and keeps the receipt) does not release the
    job, and neither does a report whose attach ran out of its poll budget: it stays pending so ``collect`` re-attaches
    instead of a retry launching the same work twice.  A report that says the fleet reclaimed the job is usable and releases
    it here; ``--retry-failed`` judges a reclaim on its own.

    The one rule for both glitch runners and the tightened-tolerance rerun (issue #871).  The report is read once and the poll
    timeout is judged on that document: a ``collect`` that attaches again archives ``report.json`` and publishes the job's answer
    in its place, so a second read need not return the document that passed the usability test."""
    rep = sim_common.usable_report(d / "report.json")
    if rep is not None and not sim_common.body_poll_timeout(rep):
        return False
    rc = sim_common.launch_receipt(d)  # None without a receipt file: nothing was launched from here
    return bool(rc and rc["job_id"])


def pending_launches(run_dir: Path, reqs: list[dict]) -> list[str]:
    """Tags of ``reqs`` whose request directory under ``run_dir`` is a ``pending_launch``, in request order."""
    return [r["tag"] for r in reqs if pending_launch(run_dir / r["tag"])]


@contextlib.contextmanager
def request_lock(run_dir: Path, tag: str):
    """Exclusive, non-blocking per-request lock; yields False when another command holds it.

    A ``collect`` holds it from choosing the receipt's job id until its report is published; a retry holds it from
    deciding the request needs a new job until the new receipt is published.  Without it, a collector that read
    ``job-old`` could publish the interrupted report beside a retry's ``job-new`` receipt, and two collectors could
    attach to one job and let the later (failed) attach overwrite the earlier successful report.
    Independent request tags never share a lock, so they still run in parallel."""
    with open(run_dir / f".{tag}.request.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def update_run_json(path: Path, mutate) -> dict:
    """Read-modify-write ``run.json`` under an exclusive lock, replacing the file atomically.

    A launch, a retry and a ``collect`` can overlap (``collect`` is meant to run while the launching step
    finishes); each applies ``mutate`` to the LATEST on-disk metadata, so no entry written by another command is lost,
    and a reader never sees a half-written file."""
    with open(path.with_name(path.name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(path.read_text())
        mutate(data)
        tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n")
        os.replace(tmp, path)
    return data


def run_submit_mode(run_dir: Path, meta: dict) -> str:
    """``submit-only`` or ``blocking``: the run's recorded mode, else (a run that predates ``submit_mode``)
    inferred from the launch receipts it holds."""
    mode = meta.get("submit_mode")
    if mode in ("submit-only", "blocking"):
        return mode
    return "submit-only" if any(run_dir.glob("*/job.json")) else "blocking"


def collect_locked(run_dir: Path, d: Path, name: str, reattach: bool | Callable[[], bool], *, foreign=None, noun: str = "request",
                   reclaimed_note: str = " (Spot interruption, no corner observed)",
                   no_receipt: str = "its launch receipt names no job id (the launch was refused)") -> dict:
    """Collect ONE launched request for either glitch runner: the attachment result, or ``{"skipped": reason}``.

    The receipt is read, the report judged and the attach published under the request's lock and nowhere else
    (``request_lock``), and both runners collect through this one sequence, so a fix to it reaches both.  ``d`` is the
    request directory, ``name`` its lock identity (a solver unit is locked under its unit name), ``reattach`` attaches
    again over a usable report.  A decision that reads the directory must be made under the lock, so ``reattach`` may be a
    callable, and ``foreign(d, job_id)`` (when given and true) attaches even over a report that reads as reclaimed; ``noun``, ``reclaimed_note`` and ``no_receipt`` (what a receipt that is gone under the lock says) word the diagnostics and nothing else.  A reclaimed
    report is skipped even under ``reattach``: ``--retry-failed`` submits that job again.  The caller chooses what to
    collect and adds its own result identity (``tag`` or ``unit``)."""
    with request_lock(run_dir, name) as held:
        if not held:
            say(f"[skip]   {name}: another collect or a retry holds this {noun}")
            return {"skipped": "held by another collect or retry"}
        rc = sim_common.launch_receipt(d)
        job_id = rc["job_id"] if rc else None
        if rc is None:
            say(f"[skip]   {name}: {no_receipt}")
        elif not job_id:
            say(f"[skip]   {name}: its launch receipt names no job id (the launch was refused)")
        elif foreign and foreign(d, job_id):
            return sim_common.attach_submitted(d, job_id)
        elif sim_common.report_interrupted(d / "report.json"):
            say(f"[skip]   {name}: the fleet reclaimed this job{reclaimed_note}; `run --retry-failed` submits it again")
        elif sim_common.report_usable(d / "report.json") and not (reattach() if callable(reattach) else reattach) and not sim_common.report_poll_timeout(d / "report.json"):
            # (a report whose attach ran out of poll budget holds no result: the job is outstanding, so it is attached to again)
            say(f"[skip]   {name}: already collected (--reattach attaches again)")
        else:
            return sim_common.attach_submitted(d, job_id)
        return {"skipped": "nothing to attach"}


# --------------------------------------------------------------------------
# like-for-like: the netlists a superseded record itself ran
# --------------------------------------------------------------------------

TRANSPORT_KEYS = ("batch.capacity_wait_s", "options.timeout_s")


def _flatten(obj, path: str = "") -> dict:
    if isinstance(obj, dict):
        return {k: v for name, x in obj.items() for k, v in _flatten(x, f"{path}{name}.").items()}
    if isinstance(obj, list):
        return {k: v for i, x in enumerate(obj) for k, v in _flatten(x, f"{path}{i}.").items()}
    return {path[:-1]: obj}


def changed_keys(submitted: dict, archived: dict) -> dict:
    """``{dotted key: [archived, submitted]}`` for every key where two request documents differ, in key order.

    This is the one comparison of an archived request both glitch drivers read (the solver's disposition sweep imports this
    module); each applies its own allowlist to it.  A key one document lacks reads ``None``."""
    a, b = _flatten(submitted), _flatten(archived)
    return {k: [b.get(k), a.get(k)] for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)}


def request_differences(built: dict, ran: dict) -> list[str]:
    """Dotted keys where a request built from today's manifest differs from the one a predecessor ran.

    Two settings are left out of the refusal: how long a launch waits for fleet capacity and the
    per-unit time limit guard the transport, reach no simulator and are reported beside the comparison."""
    return simulation_keys(changed_keys(built, ran))


def transport_differences(submitted: dict, ran: dict) -> dict:
    """The transport-guard settings (``TRANSPORT_KEYS``) that differ, as ``{key: [ran, submitted]}``."""
    return transport_values(changed_keys(submitted, ran))


def simulation_keys(changed: dict) -> list[str]:
    """The keys of a ``changed_keys`` mapping that reach a simulator (everything but the transport guards)."""
    return [k for k in changed if k not in TRANSPORT_KEYS]


def transport_values(changed: dict) -> dict:
    """The transport-guard entries of a ``changed_keys`` mapping, as ``{key: [ran, submitted]}``."""
    return {k: v for k, v in changed.items() if k in TRANSPORT_KEYS}


def archived_netlists(pred: str, only_class: str | None = None) -> dict:
    """The netlist and request each declared request of one class ran for record ``pred``, read from one commit.

    A like-for-like re-run submits the decks the superseded record itself ran, so a circuit that has
    since changed in the tree is not what gets measured.  The predecessor's record, its netlist
    snapshots and their requests are all read from HEAD -- never the index or the working copy --
    the working copy must still equal that commit, and the predecessor's own record must show it
    submitted exactly those bytes and had the fleet report them back (``netlist_sha256_submitted``
    and ``netlist_sha256_reported``), archived under its own record id.  ``only_class`` must be the
    predecessor's class when given; the class is the predecessor's either way."""
    head = cr.git("rev-parse", "--verify", "HEAD^{commit}")
    if not head:
        raise SystemExit("--netlist-snapshot: cannot resolve HEAD to pin the evidence read")
    rel = HERE.relative_to(REPO_ROOT).as_posix()
    pred_rel = f"{rel}/records/{pred}.json"
    blob = cr.committed_blob(pred_rel, head)
    if blob is None:
        raise SystemExit(f"--netlist-snapshot: predecessor record {pred_rel} is not committed at HEAD; only a committed record can own the netlists")
    try:
        rec = json.loads(blob)
        cls, snap = rec["class"], rec["links"]["netlist_snapshots"]
    except (ValueError, KeyError, TypeError):
        raise SystemExit(f"--netlist-snapshot: cannot read the class or the netlist snapshot link of predecessor {pred} ({pred_rel} at HEAD)") from None
    if rec.get("record_id") != pred or snap != f"{rel}/netlist-snapshots/{pred}/":
        raise SystemExit(f"--netlist-snapshot: record {pred} archives its netlists under {snap!r}, not {rel}/netlist-snapshots/{pred}/")
    if cls not in CLASSES:
        raise SystemExit(f"--netlist-snapshot: predecessor {pred} is a {cls!r} record, not one glitch class")
    if only_class and only_class != cls:
        raise SystemExit(f"--netlist-snapshot: record {pred} is the {cls} record; --only-class {only_class} is not its class")
    own = {q["tag"]: q for q in rec.get("requests", [])}
    planned = plan_requests(sim_common.load_manifest(MANIFEST), cls)
    dropped = sorted(set(own) - {r["tag"] for r in planned})
    if dropped:
        raise SystemExit(f"--netlist-snapshot: today's manifest no longer declares {len(dropped)} request(s) record {pred} ran "
                         f"({', '.join(dropped)}); a like-for-like re-run keeps every request of its predecessor -- restore them before submitting")
    out = {"record": pred, "class": cls, "commit": head, "netlists": {}, "requests": {}, "sha256": {}, "paths": {}}
    for r in planned:
        tag = r["tag"]
        n_rel, q_rel = f"{snap}{tag}.netlist.spice", f"{snap}{tag}.request.json"
        n_blob, q_blob = cr.committed_blob(n_rel, head), cr.committed_blob(q_rel, head)
        if n_blob is None or q_blob is None:
            raise SystemExit(f"--netlist-snapshot: {pred} archived no committed netlist and request for {tag} under {snap}")
        disk = REPO_ROOT / n_rel
        if not disk.is_file() or disk.read_bytes() != n_blob:
            raise SystemExit(f"--netlist-snapshot: {n_rel} differs from its committed copy at HEAD; commit or discard the change so the run submits the bytes it cites")
        sha = hashlib.sha256(n_blob).hexdigest()
        q = own.get(tag)
        if q is None or q.get("netlist_sha256_submitted") != sha or q.get("netlist_sha256_reported") != sha:
            raise SystemExit(f"--netlist-snapshot: {n_rel} is not what record {pred} ran for {tag}: it submitted "
                             f"{(q or {}).get('netlist_sha256_submitted')} and the fleet reported {(q or {}).get('netlist_sha256_reported')}; "
                             f"the committed snapshot hashes {sha}")
        out["netlists"][tag], out["requests"][tag], out["sha256"][tag], out["paths"][tag] = n_blob.decode(), json.loads(q_blob), sha, n_rel
    return out


def netlist_source(archived: dict, run_dir: Path, requests: list[dict], launch_commit: str | None = None) -> dict:
    """What a like-for-like run actually submitted, against the predecessor's committed netlists.

    Read from the run directory at record time, so a retry or a re-attach is what is compared: the
    netlist each request has on disk against the archived sha256, and each request's submitted
    request document against the archived one (simulation-bearing keys, then the transport guards).

    ``commit`` is the commit the snapshot was read from AT LAUNCH (``run.json``'s ``netlist_source.commit``); the commit
    this record's grading re-read it from is ``verified_at_commit``, kept apart so a later verification commit is never
    cited as the deck's source."""
    src = {"kind": "predecessor_snapshot", "record": archived["record"], "class": archived["class"], "commit": launch_commit or archived["commit"],
           "verified_at_commit": archived["commit"],
           "n_requests": len(requests), "n_netlist_identical": 0, "n_request_identical": 0, "request_differences": {}, "transport_differences": {}}
    for q in requests:
        tag = q["tag"]
        if q.get("netlist_sha256_submitted") and q["netlist_sha256_submitted"] == archived["sha256"].get(tag):
            src["n_netlist_identical"] += 1
        p = run_dir / tag / "request.json"
        try:
            submitted = json.loads(p.read_text()) if p.is_file() else None
        except json.JSONDecodeError:
            submitted = None
        if not isinstance(submitted, dict) or tag not in archived["requests"]:
            continue
        changed = changed_keys(submitted, archived["requests"][tag])
        diffs = simulation_keys(changed)
        if diffs:
            src["request_differences"][tag] = diffs
        else:
            src["n_request_identical"] += 1
        td = transport_values(changed)
        if td:
            src["transport_differences"][tag] = td
    return src


# --------------------------------------------------------------------------
# provenance + deck attribution
# --------------------------------------------------------------------------


deck_drift = functools.partial(sim_common.deck_drift, REPO_ROOT, DECK_INPUTS)


def deck_attribution(deck: str, req: dict) -> list[str]:
    """Problems that would let a point be credited to the wrong DUT / class (empty = attributable)."""
    bad = []
    if f"* {SLUG}: generated by" not in deck or f"request {req['tag']} (class {req['cls']}" not in deck:
        bad.append("banner/request tag missing")
    if not re.search(r"XMN1\b[^\n]*\bL=20\b[^\n]*\bW=0\.42\b", deck, re.I) and not re.search(r"XMN1\b[^\n]*\bW=0\.42\b[^\n]*\bL=20\b", deck, re.I):
        bad.append("committed XMN1 L=20 W=0.42 not found")
    if re.search(r"diag-mn1|diagnostic", deck, re.I):
        bad.append("diagnostic marker present")
    has_inj = INJ_B in deck and INJ_R.format(rinj=req["rinj"]) in deck
    if req["cls"] == gc.CLASS_A and not has_inj:
        bad.append("class por_raw_inject deck lacks the injection element")
    if req["cls"] == gc.CLASS_B and (INJ_B in deck or INJ_MARK in deck or re.search(r"^RINJ\b", deck, re.M)):
        bad.append("class vdd_level deck contains an injection element (DUT not unmodified)")
    if f"rinj={req['rinj']:g}" not in deck or f"tw={req['tw']:g}" not in deck or f"vlow={req['vlow']:g}" not in deck:
        bad.append("declared .param line differs from the request")
    return bad


def attribute_point(netlist_text: str, matches_report: bool, corner_deck: str, req: dict, proc: str, temp: float) -> list[str]:
    """Attribution of one fleet point.  The fleet's retrieved corner deck only wraps the submitted netlist (``.include``), so the exact
    DUT/class evidence is the submitted netlist, accepted only when its sha256 equals the fleet-reported netlist sha256."""
    if not netlist_text:
        return ["submitted netlist not on disk: cannot attribute the point to this experiment/class"]
    bad = [] if matches_report else ["submitted netlist sha256 differs from the fleet-reported netlist sha256"]
    bad += deck_attribution(netlist_text, req)
    if not corner_deck:
        bad.append("retrieved corner deck missing")
    else:
        if not re.search(rf"^\.lib\s+\S*sky130\.lib\.spice\s+{re.escape(proc)}\s*$", corner_deck, re.M):
            bad.append(f"corner deck does not load the {proc} process corner")
        if not re.search(rf"^\.temp\s+{re.escape(f'{temp:g}')}\s*$", corner_deck, re.M):
            bad.append(f"corner deck temperature differs from {temp:g}")
        if not re.search(r"^\.include\s+\S*netlist", corner_deck, re.M):
            bad.append("corner deck does not include the submitted netlist")
    return bad


def cmd_plan(args) -> int:
    man = sim_common.load_manifest(MANIFEST)
    for cls in CLASSES:
        cnt = declared_counts(man, cls)
        print(f"class {cls}: {cnt['requests']} requests x {cnt['points_per_request']} PVT points = {cnt['points']} points")
        for r in plan_requests(man, cls):
            print(f"  {r['tag']:<40} tstop {tstop_of(r, man) * 1e3:7.3f} ms  tmax {tmax_of(r, man) * 1e6:7.3f} us")
    tot = declared_counts(man)
    print(f"total: {tot['requests']} requests, {tot['points']} points")
    return 0


def cmd_run(args) -> int:
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    man = sim_common.load_manifest(MANIFEST)
    pdk = cr.resolve_pdk(cr.load_pin())
    gi = source_state()
    sim_common.refuse_unsubmittable(gi, args.allow_dirty, require_pushed=True)
    run_id, run_dir, now = sim_common.open_run(
        BUILD, args.run_id, gi["sha"], reuse="require" if args.retry_failed else None)
    # One submitter per run: the retry decision (which receipts exist) and the receipt write must not interleave with another
    # launch of the same run, or both launch a request and the later receipt hides the earlier job from `collect`.
    with open(run_dir / ".submit.lock", "w") as submit_lock:
        try:
            fcntl.flock(submit_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"run {run_id}: another submit or retry of this run is in progress; wait for it to return its receipts, then retry") from None
        return _launch_locked(args, man, pdk, run_id, run_dir, now, gi)


def _launch_locked(args, man: dict, pdk: dict, run_id: str, run_dir: Path, now: datetime, gi: dict) -> int:
    earlier = json.loads((run_dir / "run.json").read_text()) if args.retry_failed else {}
    launched = (earlier.get("netlist_source") or {}).get("record")
    pred = args.netlist_snapshot or launched
    if earlier and pred != launched:
        raise SystemExit(f"run {run_id} was launched from {'record ' + launched if launched else 'the live netlist'}; "
                         "a retry cannot change the netlist source of a run")
    archived, cls = None, args.only_class
    if pred:
        archived = archived_netlists(pred, cls)
        cls = archived["class"]
    reqs = plan_requests(man, cls)
    if archived:
        bad = {r["tag"]: d for r in reqs
               if (d := request_differences(build_request(r, man, "batch", args.wait_for_capacity, args.timeout_s), archived["requests"][r["tag"]]))}
        if bad:
            raise SystemExit(f"refusing to submit: the request built from today's manifest differs from the one record {pred} ran -- "
                             "a like-for-like re-run submits that record's inputs: " + "; ".join(f"{t}: {d}" for t, d in bad.items()))
    if args.only:
        reqs = [r for r in reqs if r["tag"] in args.only]
        if not reqs:
            raise SystemExit("--only matched no declared request")
    if args.retry_failed:
        mode = run_submit_mode(run_dir, earlier)
        if mode != ("submit-only" if args.submit_only else "blocking"):
            raise SystemExit(f"run {run_id} was launched in {mode} mode; a retry cannot switch it "
                             f"({'drop' if mode == 'blocking' else 'add'} --submit-only), or `collect` could not follow its receipts")
        if mode == "blocking":  # a poll-timed-out blocking request has no receipt for `collect`: attach to its job here
            for r in reqs:
                with request_lock(run_dir, r["tag"]) as held:
                    if held and (run_dir / r["tag"]).is_dir():
                        sim_common.reattach_polled(run_dir / r["tag"])
        kept = pending_launches(run_dir, reqs)
        for tag in kept:
            say(f"[kept]   {tag}: launched with --submit-only and not collected yet; `collect --run-id {run_id}` attaches to it, a retry would launch it twice")
        # submitted again: no usable report, or a report that says the fleet Spot-reclaimed the job (no corner observed);
        # submit_prepared archives the earlier attempt (report, stderr, receipt) as attemptN/ first
        reclaimed = [r["tag"] for r in reqs if r["tag"] not in kept and sim_common.report_interrupted(run_dir / r["tag"] / "report.json")]
        reqs = [r for r in reqs if r["tag"] not in kept and (r["tag"] in reclaimed or not sim_common.report_usable(run_dir / r["tag"] / "report.json"))]
        say(f"retrying {len(reqs)} request(s) without a usable report, capacity_wait_s={args.wait_for_capacity}"
            + (f"; {len(reclaimed)} of them Spot-reclaimed on their last launch" if reclaimed else ""))
    head = None if archived else tb_netlist_head(run_dir / ("retry" if args.retry_failed else "."), pdk)
    meta = {"run_id": run_id, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": gi, "klt_client": sim_common.klt_version(),
            "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"), "request_timeout_s": args.timeout_s,
            "submit_mode": "submit-only" if args.submit_only else "blocking", "declared": declared_counts(man, cls), "submitted_tags": [r["tag"] for r in reqs],
            "netlist_source": None if not archived else {"kind": "predecessor_snapshot", "record": pred, "class": cls, "commit": archived["commit"],
                                                         "netlist_sha256": archived["sha256"], "paths": archived["paths"]}}
    if not args.retry_failed:
        (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    if archived:
        say(f"like-for-like: every request runs the committed netlist of record {pred} ({cls}); the live testbench is not netlisted")
    say(f"run id {run_id}: {len(reqs)} request(s)")
    def launch(r: dict) -> dict:
        with request_lock(run_dir, r["tag"]) as held:
            if not held:
                say(f"[kept]   {r['tag']}: a collect or another launch holds this request; not launched again")
                return {"tag": r["tag"], "skipped": "request is being collected or launched by another command"}
            if args.retry_failed:  # decided again under the lock: a collect may have published a report or a receipt since the selection above
                rp = run_dir / r["tag"] / "report.json"
                if pending_launch(run_dir / r["tag"]) or (sim_common.report_usable(rp) and not sim_common.report_interrupted(rp)):
                    say(f"[kept]   {r['tag']}: collected or launched since the retry was selected; not launched again")
                    return {"tag": r["tag"], "skipped": "collected or launched by another command since the retry was selected"}
            return submit_one(r, head, man, run_dir, args.wait_for_capacity, args.timeout_s, args.submit_only,
                              archived["netlists"][r["tag"]] if archived else None)

    results = sim_common.fan_out(launch, reqs, args.jobs)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def record_launch(data: dict) -> None:
        if args.retry_failed:
            data.setdefault("retries", []).append({"at_utc": stamp, "capacity_wait_s": args.wait_for_capacity, "results": results})
        else:
            data["submit_results"] = results

    update_run_json(run_dir / "run.json", record_launch)
    print(f"raw outputs: {run_dir}")
    return 0


def cmd_collect(args) -> int:
    """Attach to every launched (``--submit-only``) request of a run that holds no usable report yet.

    ``klt sim --attach`` waits for each job and never launches anything.  A receipt without a job id (a refused
    launch) and a request already collected are skipped and said so; ``--reattach`` attaches again."""
    run_dir = BUILD / args.run_id
    rp = run_dir / "run.json"
    if not rp.is_file():
        raise SystemExit(f"{rp} does not exist")
    if run_submit_mode(run_dir, json.loads(rp.read_text())) != "submit-only":
        raise SystemExit(f"run {args.run_id} was not launched with --submit-only; there is nothing to attach to")
    declared = {r["tag"] for r in plan_requests(sim_common.load_manifest(MANIFEST))}
    units = []
    for receipt in sorted(run_dir.glob("*/job.json")):
        d = receipt.parent
        if d.name not in declared:
            raise SystemExit(f"{d.name}: a launch receipt for no declared request of this manifest -- refusing to attach an unknown job")
        units.append(d)
    if not units:
        print(f"nothing to collect for run {args.run_id}")
        return 0

    def collect_one(d: Path) -> dict:
        return {"tag": d.name, **collect_locked(run_dir, d, d.name, args.reattach)}

    say(f"collecting {len(units)} launched request(s) of run {args.run_id}; klt waits for each, nothing is launched")
    results = [r for r in sim_common.fan_out(collect_one, units, args.jobs, label=lambda d: d.name) if "skipped" not in r]
    if not results:
        print(f"nothing to collect for run {args.run_id}")
        return 0
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    update_run_json(rp, lambda data: data.setdefault("collects", []).append({"at_utc": stamp, "results": results}))
    print(f"raw outputs: {run_dir}")
    return 0


def cmd_probe(args) -> int:
    """ONE single-corner local request for netlist/channel validation.  Never a grid."""
    man = sim_common.load_manifest(MANIFEST)
    pdk = cr.resolve_pdk(cr.load_pin())
    reqs = {r["tag"]: r for r in plan_requests(man)}
    if args.tag not in reqs:
        raise SystemExit(f"unknown request tag {args.tag}")
    req = reqs[args.tag]
    d = BUILD / "probe" / args.tag
    d.mkdir(parents=True, exist_ok=True)
    (d / "netlist.spice").write_text(build_netlist(tb_netlist_head(d, pdk), req))
    r = build_request(req, man, "local")
    r["corners"] = {"process": ["tt"], "supply_v": {"vset": [3.3]}, "temperature_c": [27]}
    if args.tstop:
        r["analysis"]["args"] = f"1e-6 {args.tstop:g} 0 5e-6"
        r["measurements"] = []
    r["options"]["ngspice_init"] = sim_common.spiceinit_lines(SIM_DIR)
    (d / "request.json").write_text(json.dumps(r, indent=2) + "\n")
    say(f"[probe] one LOCAL corner tt/27C/3.30V for {args.tag}")
    p = sim_common.run_local_probe(d)
    print(f"exit {p.returncode}; {d}")
    return 0


# --------------------------------------------------------------------------
# record
# --------------------------------------------------------------------------


def analyze_request(req: dict, run_dir: Path, man: dict, corners_dir: Path, write: bool) -> dict:
    """All 45 declared points of one request.  Every declared point appears, covered or not."""
    d, cls = run_dir / req["tag"], req["cls"]
    A = cls == gc.CLASS_A
    st, t_obs = stim_of(req), man["stimulus"]["observation_after_recovery_s"]
    with_inj = A and bool(st["gen"])
    tstop = tstop_of(req, man)
    info = {"tag": req["tag"], "class": cls, "kind": req["kind"], "stimulus": st, "tstop_s": tstop, "tmax_s": tmax_of(req, man)}

    def refuse(c, deck_text, proc, temp, matches_report):
        bad = attribute_point((d / "netlist.spice").read_text() if (d / "netlist.spice").is_file() else "", matches_report, deck_text, req, proc, temp)
        return ({"verdict": "ERROR", "fail_codes": [], "unresolved_reasons": [], "class": cls, "detail": "deck_attribution: " + "; ".join(bad), "error_class": "deck_attribution"}
                if bad else None)

    def log_header(c, pt, proc, temp, vf):
        desc = (f"rinj={st['rinj']:g}ohm flat_width={st['tw']:g}s edge={st['te']:g}s gen={st['gen']:g}" if A
                else f"vlow={st['vlow']:g}V hold={st['th']:g}s slew(sf=sr)={st['sf']:g}V/s")
        return [f"# point: {SLUG} {cls} {req['tag']} {pt['id']}",
                f"# process={proc} temp={cr.fmt_temp(temp)}C start_supply={vf:.2f}V {desc} tstop={tstop:.6g}s",
                f"# klt status: {c.get('status')}   runtime on runner: {c.get('runtime_s')} s   outcome: {pt['outcome']}"]

    return sim_common.walk_request(
        req, run_dir, REPO_ROOT, corners_of(man), info, st["t0"],
        grade=lambda wave, vf: gc.analyze(cls, wave, vf, st, t_obs), refuse=refuse,
        compress=functools.partial(gc.compress, with_inj=with_inj), transitions=gc.bc.transitions_from_stored,
        write_trace=functools.partial(gc.write_trace, with_inj=with_inj), log_header=log_header,
        row_keys={"class": cls},
        report_fields=lambda rep: {"request_id": (rep.get("environment") or {}).get("request_id") or rep.get("request_id")},
        corners_dir=corners_dir, write=write)


def summarize(points: list[dict]) -> dict:
    """Per-request and per-corner (process x temperature x supply) outcome counts for ONE class."""
    by_req: dict = {}
    by_corner: dict = {}
    codes: dict = {}
    for p in points:
        by_req.setdefault(p["tag"], {o: 0 for o in OUTCOMES})[p["outcome"]] += 1
        by_corner.setdefault(p["id"], {o: 0 for o in OUTCOMES})[p["outcome"]] += 1
        for c in (p.get("check") or {}).get("fail_codes", []):
            codes[c] = codes.get(c, 0) + 1
    total = {o: sum(s[o] for s in by_req.values()) for o in OUTCOMES}
    nonphys = {"pre-glitch node violation": 0, "post-glitch node violation": 0, "supply current reversed at end": 0, "supply current reversed at baseline": 0, "NONPHYSICAL total": 0}
    for p in points:
        ph = (p.get("check") or {}).get("physical")
        if p["outcome"] == "NONPHYSICAL" and ph:
            nonphys["NONPHYSICAL total"] += 1
            phase = ph.get("node_violation_phase")
            nonphys["pre-glitch node violation"] += phase in PRE_NODE_PHASES
            nonphys["post-glitch node violation"] += phase in POST_NODE_PHASES
            nonphys["supply current reversed at end"] += bool(ph.get("supply_current_reversed_at_end"))
            nonphys["supply current reversed at baseline"] += bool(ph.get("supply_current_reversed_at_baseline"))
    return {"by_request": by_req, "by_corner": by_corner, "total": total, "fail_codes": codes, "nonphysical_breakdown": nonphys}


def _uA(x):
    return "n/a" if x is None else f"{x * 1e6:.3g}"


def _ms(x):
    return "n/a" if x is None else f"{x * 1e3:.5g}"


def point_row(p: dict, A: bool) -> str:
    c = p.get("check")
    if p["outcome"] == "NOT_COVERED":
        return f"| {p['id']} | NOT_COVERED | " + " | ".join(["-"] * 10) + f" | {p.get('reason', '')[:80]} |"
    if p["outcome"] == "ERROR":
        return f"| {p['id']} | ERROR | " + " | ".join(["-"] * 10) + f" | {c.get('error_class', '')} {c.get('detail', '')[:80]} |"
    rs, db, ibn, rz, bl = c["resetn"], c["delivered_bias"], c["ibias_node"], c["resolution"], c["baseline"]
    if A:
        ex = c["expectation"]["call"]
        det = f"dwell {c['expectation']['dwell_raw_below_vmid_s'] * 1e6:.3g} us"
        inj = f"min {fmt(c['injection']['por_raw_min_v'], '.3f')} V / peak {_uA(c['injection']['peak_injected_current_a'])} uA"
        gap = rz["max_dt_glitch_window_s"]
        assert_v = ""
    else:
        ex = c["detectability"]["call"]
        det = f"VDD dwell<V_MUST {c['detectability']['dwell_below_vmust_s'] * 1e6:.3g} us"
        inj = "rail collapse" if c.get("regime", {}).get("rail_collapse") else ("POR_RAW fell, RESETn held" if c.get("regime", {}).get("dwell_rejection_visible") else "-")
        gap = rz["max_dt_dip_window_s"]
        assert_v = f" VDD@assert {fmt(rs.get('vdd_at_assert_v'), '.3f')}{'*' if rs.get('assertion_rail_limited') else ''}"
    note = ",".join(c["fail_codes"]) or "; ".join(c["unresolved_reasons"])[:90]
    if p["outcome"] == "NONPHYSICAL":
        ph = c["physical"]
        note = (f"NONPHYSICAL {ph['node_violation_phase'] or 'no node violation'}"
                + (f" [{','.join(sorted(ph['violations_after_t0']))}]" if ph["violations_after_t0"] else "")
                + (" supply-current-reversed(end)" if ph["supply_current_reversed_at_end"] else "")
                + (" delivered-bias-sign" if not ph["delivered_bias_sign_ok"] else ""))[:140]
    sp = 1 if "premature_release" in c["fail_codes"] else rs.get("spurious_releases", 0)
    return (f"| {p['id']} | {p['outcome']} | {ex} | {det} | {rs['n_assert']}{assert_v} | {_ms(rs['t_assert_s'])}/{_ms(rs['t_release_s'])} | {sp} | "
            f"{'ok' if bl['ok'] else 'UNREADY'} | {_uA(db['baseline_a'])}/{_uA(db['min_after_t0_a'])}/{_uA(db['end_a'])} | "
            f"{fmt(ibn['baseline_v'], '.3f')}/{fmt(ibn['min_after_t0_v'], '.3f')} | {inj} | {gap * 1e6:.3g}/{rz['required_max_dt_s'] * 1e6:.3g} | {note} |")


def netlist_hash_summary(requests: list[dict]) -> str:
    """Digest pairs with BOTH digests present, MISMATCH only for two unequal digests, and every incomplete
    pair or launched job without a report named as not compared (incomplete evidence is never a match)."""
    reported = [q for q in requests if "netlist_matches_report" in q]
    both = [q for q in reported if q.get("netlist_sha256_submitted") and q.get("netlist_sha256_reported")]
    bad = [q["tag"] for q in both if q["netlist_sha256_submitted"] != q["netlist_sha256_reported"]]
    missing = {q["tag"]: " and ".join(n for n, k in (("submitted deck", "netlist_sha256_submitted"), ("fleet-reported", "netlist_sha256_reported")) if not q.get(k))
               for q in reported if q not in both}
    pend = [q["tag"] for q in requests if q.get("job_id") and "netlist_matches_report" not in q]
    return (f"{len(both) - len(bad)} of {len(both)} compared pair(s) match" + (f"; MISMATCH for {bad}" if bad else "")
            + (f"; digest missing, not compared: {missing}" if missing else "")
            + (f"; not compared (no usable report) for {pend}" if pend else ""))


def render_md(rec: dict) -> str:
    cls = rec["class"]
    A = cls == gc.CLASS_A
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], rec["experiment"]["slug"], rec["experiment"]["title"])
    L.append(f"- **Glitch class (this record covers ONLY this class)**: `{cls}` -- {rec['class_info']['label']}. {rec['class_info']['purpose']}")
    if A:
        L.append("- **Evidence kind**: INSTRUMENTED assembly -- two instrument lines are spliced into the DUT subckt (see Injection). This is NOT as-drawn immunity evidence.")
    else:
        L.append("- **Evidence kind**: UNMODIFIED assembly -- the DUT netlist is spliced byte-identical; only the supply stimulus differs.")
    L.append(f"- **Claim**: {rec['experiment']['claim']}")
    L.append(f"- **Netlist provenance**: {rec['experiment']['provenance']} (`{rec['experiment']['provenance_source']}`)")
    ns = rec.get("netlist_source")
    if ns:
        L.append(f"- **Netlist source**: archived netlist snapshots of superseded record `{ns['record']}` "
                 f"(`sim/glitch-top/netlist-snapshots/{ns['record']}/<request>.netlist.spice`, read at launch from commit `{ns['commit']}`; "
                 f"re-verified at grading from `{ns.get('verified_at_commit') or ns['commit']}`) -- that record's own "
                 "frozen decks, run unchanged for a like-for-like comparison; the live testbench and `design/netlist/temp_por_top.spice` "
                 f"were not netlisted for this record. {ns['n_netlist_identical']} of {ns['n_requests']} submitted netlists are byte-identical "
                 f"(sha256) to the archived ones; {ns['n_request_identical']} of {ns['n_requests']} submitted requests equal the archived requests "
                 "apart from the transport guards"
                 + (f"; request differences {ns['request_differences']}" if ns["request_differences"] else "")
                 + (f"; transport guards that differ [ran, submitted] {ns['transport_differences']}" if ns["transport_differences"] else "") + ".")
    L += sim_common.render_pdk_tools_repo_state(rec)
    t, g = rec["tools"], rec["git"]
    rs = rec["run_source"]
    L.append(f"- **Simulation source commit** (grid submitted from): `{rs.get('sha_full')}` (dirty at submit: {rs.get('dirty')}; pushed to a remote branch at submit: {rs.get('pushed_to_remote')})")
    L.append(f"- **Grading source commit**: `{g['sha_full']}` (dirty at grading: {g['dirty']}; pushed: {g['pushed_to_remote']})")
    dd = rec["deck_drift"]
    L.append("- **Deck inputs between the two commits** (" + ", ".join(f"`{x}`" for x in DECK_INPUTS) + "): "
             + ("identical" if dd == [] else f"CHANGED {dd}" if dd else "not determinable"))
    L.append("- **Submitted netlist vs fleet report sha256**: " + netlist_hash_summary(rec["requests"]))
    L.append(f"- **Fleet runner**: klt `{t['fleet_runner_klt']}` / `{t['fleet_ngspice']}` (client klt `{t['klt_client']}`); {t['fleet_note']}")
    L.append(f"- **Host tool caveat**: {t['xschem_note']}")
    m = rec["matrix"]
    L.append("- **Corner matrix**: process " + ", ".join(m["process"]) + "; temperature " + ", ".join(f"{cr.fmt_temp(x)} C" for x in m["temperature_c"]) + "; starting supply " + ", ".join(f"{v:.2f} V" for v in m["supply_v"]))
    L.append(f"- **Declared**: {m['n_requests']} request(s) x {m['points_per_request']} = {m['n_points']} points; {m['n_requests_submitted']} request(s) with a fleet job id; {m['n_points_graded']} points graded, {m['n_points_not_covered']} NOT_COVERED (never counted as covered).")
    L.append("- **PTAT/CTAT loading**: open; RESETn unloaded; no ideal bias/sensor substitution; committed XMN1 L=20 W=0.42, no diagnostic edits.")
    L.append("")
    if A:
        inj = rec["injection"]
        L.append("## Injection (instrument, disclosed departure from the uninstrumented assembly)")
        L.append(f"- **Status**: {inj['status']}")
        L.append("- **Elements**: " + "; ".join(f"`{e}`" for e in inj["elements"]))
        L.append(f"- **Mechanism**: {inj['mechanism']}")
        L.append(f"- **Loading**: {inj['loading']}")
        L.append(f"- **Limit rule**: {inj['limit_rule']}")
        L.append(f"- **Measured per point**: {inj['measured_injection']}")
        L.append("")
    L.append("## Measurement definitions (exploratory; none is a ratified bound)")
    for k, v in rec["definitions"].items():
        L.append(f"- **{k}**: {v}")
    L.append("")
    s = rec["summary"]
    L.append("## Outcome totals (this class only)")
    L.append("| " + " | ".join(OUTCOMES) + " |")
    L.append("|" + "---|" * len(OUTCOMES))
    L.append("| " + " | ".join(str(s["total"][o]) for o in OUTCOMES) + " |")
    L.append(f"\nFailure codes (graded points): {s['fail_codes'] or 'none'}")
    L.append(f"\nNONPHYSICAL breakdown (a point may count in several rows): {s['nonphysical_breakdown']}")
    L.append("")
    L.append("## Per-corner summary (all requests of this class, per PVT corner)")
    L.append("| corner | " + " | ".join(OUTCOMES) + " |")
    L.append("|---|" + "---|" * len(OUTCOMES))
    for cid, cnt in s["by_corner"].items():
        L.append(f"| {cid} | " + " | ".join(str(cnt[o]) for o in OUTCOMES) + " |")
    L.append("")
    L.append("## Per-request fleet submissions and outcome counts")
    if A:
        L.append("| request | kind | RINJ ohm | flat width s | edge s | gen | tstop ms | tmax us | fleet outcome | job id | " + " | ".join(OUTCOMES) + " |")
    else:
        L.append("| request | kind | floor V | hold s | slew V/s | - | tstop ms | tmax us | fleet outcome | job id | " + " | ".join(OUTCOMES) + " |")
    L.append("|" + "---|" * (10 + len(OUTCOMES)))
    for r in rec["requests"]:
        st, c = r["stimulus"], s["by_request"][r["tag"]]
        axes = (f"{st['rinj']:g} | {st['tw']:g} | {st['te']:g} | {st['gen']:g}" if A else f"{st['vlow']:g} | {st['th']:g} | {st['sf']:g} | -")
        L.append(f"| {r['tag']} | {r['kind']} | {axes} | {r['tstop_s'] * 1e3:.4g} | {r['tmax_s'] * 1e6:.3g} | {str(r.get('outcome'))[:60]} | {r.get('job_id')} | " + " | ".join(str(c[o]) for o in OUTCOMES) + " |")
    L.append("")
    L.append("## Per-point table")
    L.append("Columns: outcome; call = what the stimulus calls for; detectability dwell; asserts (+VDD at assertion for VDD-level; `*` rail-limited); t_assert/t_release ms; spurious releases; baseline; delivered bias (+id of XMPIB, uA) baseline/min/end; IBIAS node V baseline/min; injection or regime observation; max sample gap vs required (us); note.")
    for r in rec["requests"]:
        L.append("")
        L.append(f"### {r['tag']}")
        L.append("| point | outcome | call | detectability | asserts | t_assert/t_release (ms) | spurious rel | baseline | Ibias base/min/end (uA) | IBIAS node base/min (V) | injection / regime | gap/req (us) | note |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for p in (q for q in rec["points"] if q["tag"] == r["tag"]):
            L.append(point_row(p, A))
    L.append("")
    if rec.get("submit_failures"):
        L.append("## Fleet submit failures / refusals (recorded, no local fallback)")
        for f in rec["submit_failures"]:
            L.append(f"- `{f['tag']}`: {f['reason']}")
        L.append("")
    if rec.get("pending_collection"):
        L.append("## Launched, not collected (no report yet; zero graded points until `collect` attaches)")
        for q in rec["requests"]:
            if q.get("launch_pending"):
                L.append(f"- `{q['tag']}`: fleet job `{q['job_id']}`")
        L.append("")
    L.append("## Absent coverage (stated, not hidden)")
    for a in rec["absent_coverage"]:
        L.append(f"- {a}")
    L.append("")
    if rec.get("follow_on"):
        L += ["## Notes", rec["follow_on"], ""]
    L += sim_common.record_footer_lines(
        rec, "sim/glitch-top/run_glitch_campaign.py",
        after_links=["- **Evidence bytes**: none stored -- no point of this class was graded"
                     + (f" and {len(rec['pending_collection'])} launched request(s) hold no report yet (all points NOT_COVERED)." if rec.get("pending_collection")
                        else " and no request was submitted (all points NOT_COVERED).")]
        if not rec["links"].get("artifact_manifest") else ())
    return "\n".join(L)


def absent(man: dict, cls: str) -> list[str]:
    common = [
        "The initial grid is exploratory and bounded (see experiment.json grid.not_covered); no glitch-immunity envelope is claimed or ratified (DR-003 Sec8). The expansion policy is declared in the manifest.",
        "Edge/slew is varied one-factor-at-a-time around the center point only, not crossed with the full cube.",
        "ll/hh passive skew and mismatch Monte Carlo are not exercised; PTAT/CTAT are open; no post-layout parasitics; default solver settings only.",
        "temp_core startup artifacts of #86 are not presumed fixed: an affected point shows up as an UNRESOLVED baseline, a NONPHYSICAL node or an ERROR, not as a PASS.",
    ]
    if cls == gc.CLASS_A:
        return common + ["This class is INSTRUMENTED-assembly evidence: it says how the deglitch dwell reacts to a finite-impedance disturbance at POR_RAW, not that the as-drawn block tolerates any physical disturbance source.",
                         "The VDD-level class is a separate record; neither class stands in for the other."]
    return common + ["The POR_RAW-domain injection class is a separate record; a VDD-level result says nothing about the deglitch dwell in isolation."]


def apply_launch_receipt(res: dict, d: Path) -> dict:
    """Keep what a ``--submit-only`` launch receipt says when its request has no report to grade.

    Without a report the walk can only say "NOT SUBMITTED / no report", which loses a launched job's id (it is
    uncollected, not unsubmitted) and a refused launch's klt diagnostic.  A launched job keeps its ``job_id`` and a
    pending status (``launch_pending``), a refused one its refusal code and message; both still have zero graded
    points.  A request with a report, or no receipt, is returned unchanged."""
    info = res["info"]
    rc = sim_common.launch_receipt(d)
    if "netlist_matches_report" in info:  # the walk loaded a usable report: it is graded; the receipt only supplies a job id the report omits
        if rc and rc["job_id"] and not info.get("job_id"):
            info["job_id"] = rc["job_id"]
        return res
    if rc is None:
        return res
    if rc["job_id"] and sim_common.report_interrupted(d / "report.json"):
        # the fleet reclaimed this launched job and klt's report says so: the walk already kept the interruption (outcome, reason, job id and last
        # observed state) on the row, and nothing is outstanding to attach to -- only a retry resubmits it, so it is not marked for collection
        if not info.get("job_id"):
            info["job_id"] = rc["job_id"]
        return res
    prior = info.get("outcome")
    if rc["job_id"]:
        why = f"LAUNCHED, NOT COLLECTED: fleet job {rc['job_id']} has no report yet (`collect --run-id` attaches to it)"
        if prior and prior != sim_common.NOT_SUBMITTED:
            why = f"LAUNCHED, NOT COLLECTED: fleet job {rc['job_id']} has no usable report (attach diagnostic: {prior})"
        info.update({"job_id": rc["job_id"], "launch_pending": True})
    else:
        ref = rc["refusal"]
        why = f"LAUNCH REFUSED ({ref['code'] or 'no klt error code'}): {ref['message']}"
        info.update({"launch_refusal": ref})
    info["outcome"] = why
    for p in res["points"]:
        if p["outcome"] == "NOT_COVERED":
            p["reason"] = why
    return res


def cmd_record(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    meta = json.loads((run_dir / "run.json").read_text())
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    gi = source_state()
    drift = deck_drift((meta.get("source") or {}).get("sha_full"), gi.get("sha_full"))
    sim_common.refuse_unrecordable(gi, drift, args.allow_dirty, args.allow_deck_drift)
    now = datetime.now(timezone.utc)
    ph = man["grading"]
    wrote = []
    ns, archived = meta.get("netlist_source"), None
    classes = (args.only_class,) if args.only_class else CLASSES
    if ns:
        if args.supersedes != ns["record"]:
            raise SystemExit(f"run {args.run_id} executed the committed netlists of record {ns['record']}; record it with "
                             f"--supersedes {ns['record']} so the record names the predecessor whose decks it ran")
        if args.only_class not in (None, ns["class"]):
            raise SystemExit(f"run {args.run_id} ran only the {ns['class']} netlists of record {ns['record']}; --only-class {args.only_class} was not run")
        classes = (ns["class"],)
        archived = archived_netlists(ns["record"])
        if archived["sha256"] != ns.get("netlist_sha256"):
            raise SystemExit(f"the committed netlists of record {ns['record']} differ from the ones run {args.run_id} submitted; the record would mis-attribute the evidence")
    for cls in classes:
        record_id = f"{now:%Y%m%d}-{now:%H%M%S}-{gi['sha']}-{cls}" + (f"-{args.suffix}" if isinstance(args.suffix, str) and args.suffix else "")
        rec_dir = HERE / "records"
        corners_dir = evidence_store.stage_dir_for(SLUG, record_id)  # git-ignored scratch; stored below
        snap_dir = HERE / "netlist-snapshots" / record_id
        sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", corners_dir, snap_dir, evidence_store.manifest_path(SLUG, record_id)))
        points, requests = [], []
        for r in plan_requests(man, cls):
            res = analyze_request(r, run_dir, man, corners_dir, write=True)
            res = apply_launch_receipt(res, run_dir / r["tag"])
            points += res["points"]
            requests.append(res["info"])
            src = run_dir / r["tag"]
            sim_common.snapshot_request_artifacts(src, r["tag"], snap_dir, corners_dir, run_dir, REPO_ROOT)
        # A class with nothing submitted/graded (a --only subset run) stages no bytes: record it as NOT_COVERED
        # with null artifact links rather than tripping the store's fail-closed empty-manifest refusal.
        staged = corners_dir.is_dir() and any(corners_dir.rglob("*"))
        if staged or snap_dir.is_dir():
            snap_dir.mkdir(parents=True, exist_ok=True)
            if (run_dir / "run.json").is_file():
                shutil.copyfile(run_dir / "run.json", snap_dir / "run.json")
        source = netlist_source(archived, run_dir, requests, ns.get("commit")) if archived else None
        fails = sim_common.submit_failures(requests)
        pdk_d, tools_d = sim_common.record_pdk_tools(pdk, pin, meta, points, requests)
        # The fleet half of the PDK block: the SET of stamps the runners that executed
        # this class's requests reported, with its coverage.  Each request's own stamp and
        # the client-resolved PDK it was submitted with stay beside it under `requests`.
        pdk_d.update(sim_common.fleet_pdk_fields((sim_common.answered_runner_pdk(q) for q in requests), pin))
        cnt = declared_counts(man, cls)
        n_graded = sum(1 for p in points if p["outcome"] != "NOT_COVERED")
        art_manifest, art_summary = evidence_store.store_or_exit(SLUG, record_id, corners_dir) if staged else (None, None)
        record = {
            "record_id": record_id, "class": cls, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(), "supersedes": args.supersedes,
            "experiment": {k: man[k] for k in ("slug", "title", "claim", "provenance", "provenance_source", "statistical_convention")},
            "class_info": man["classes"][cls],
            "injection": man["injection"] if cls == gc.CLASS_A else None,
            "pdk": pdk_d,
            "tools": tools_d,
            "git": gi, "run_source": meta.get("source", {}), "deck_drift": drift, "run_meta": {k: meta.get(k) for k in ("run_id", "started_utc", "submitted_tags", "retries", "submit_mode")},
            "matrix": {"process": man["corners"]["process"], "temperature_c": man["corners"]["temperature_c"], "supply_v": man["corners"]["supply_v"],
                       "n_requests": cnt["requests"], "points_per_request": cnt["points_per_request"], "n_points": cnt["points"],
                       "n_requests_submitted": sum(1 for q in requests if q.get("job_id")), "n_points_graded": n_graded, "n_points_not_covered": cnt["points"] - n_graded,
                       "is_subset": n_graded != cnt["points"], "subset_reason": None if n_graded == cnt["points"] else "see NOT_COVERED rows and submit failures"},
            "definitions": {"levels": ph["levels"], "assertion": ph["assertion"], "detectability": ph["detectability"], "expectation": ph["expectation"], "baseline": ph["baseline"],
                            "recovery": ph["recovery"], "delivered bias": ph["delivered_bias"], "resolution": ph["resolution"], "physicality": ph["physicality"],
                            "verdicts": ph["verdicts"], "deck attribution": ph["deck_attribution"], "stimulus": man["stimulus"]["construction"],
                            "observation": man["stimulus"]["observation_rationale"], "grid": man["grid"][cls]["rationale"], "expansion policy": man["grid"]["expansion_policy"],
                            "trace storage": ph["trace_storage"]},
            "requests": requests, "points": points, "summary": summarize(points), "submit_failures": fails, "pending_collection": [q["tag"] for q in requests if q.get("launch_pending")], "netlist_source": source,
            "absent_coverage": absent(man, cls), "follow_on": Path(args.notes_file).read_text().strip() if args.notes_file else "",
            "links": {"testbench": "sim/glitch-top/testbench/tb_temp_por_glitch.sch", "manifest": "sim/glitch-top/experiment.json",
                      "driver": "sim/glitch-top/run_glitch_campaign.py", "checker": "sim/glitch-top/glitch_checker.py",
                      "netlist_snapshots": f"sim/glitch-top/netlist-snapshots/{record_id}/" if snap_dir.is_dir() else None,
                      "artifact_manifest": str(art_manifest.relative_to(REPO_ROOT)) if art_manifest else None, "artifact_summary": str(art_summary.relative_to(REPO_ROOT)) if art_summary else None,
                      "json": f"sim/glitch-top/records/{record_id}.json", "record": f"sim/glitch-top/records/{record_id}.md"},
        }
        rec_dir.mkdir(parents=True, exist_ok=True)
        (rec_dir / f"{record_id}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=float) + "\n")
        (rec_dir / f"{record_id}.md").write_text(render_md(record))
        wrote.append(record_id)
        print(f"record {record_id}: {n_graded}/{cnt['points']} graded; totals {record['summary']['total']}")
    return 0


# --------------------------------------------------------------------------
# selftest record
# --------------------------------------------------------------------------


def cmd_selftest(args) -> int:
    gi = source_state()
    now = datetime.now(timezone.utc)
    record_id = sim_common.selftest_record_id(now, gi["sha"])
    results = gc.run_selftest(HERE / "selftest")
    ok = all(r["ok"] for r in results)
    doc = {"record_id": record_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(), "supersedes": args.supersedes,
           "kind": "glitch checker self-test (synthetic behavioural stand-ins, no simulation)", "git": gi, "cases": results, "overall_pass": ok}
    L = [f"# Record {record_id}", "", f"- **Record ID**: {record_id}", "- **Experiment**: `glitch-top` -- checker self-test",
         "- **Claim**: proves `glitch_checker.py` produces PASS / FAIL / ERROR / NONPHYSICAL / UNRESOLVED with the intended precedence for both glitch classes on controlled synthetic waveforms with known answers (clean cases and controls PASS, so the checker is not vacuous). No simulation is involved.",
         f"- **Repo state**: `{gi['sha']}` on `{gi['branch']}`" + (" (working tree dirty at run time)" if gi["dirty"] else " (clean working tree)"),
         "", "| case | class | expected | got | failure codes | ok |", "|---|---|---|---|---|---|"]
    for r in results:
        L.append(f"| {r['case']} | {r['class']} | {r['expected_verdict']} | {r['verdict']} | {', '.join(r['fail_codes']) or '-'} | {'yes' if r['ok'] else 'NO'} |")
    L += sim_common.selftest_footer_lines(doc, ok, "sim/glitch-top/run_glitch_campaign.py selftest")
    sim_common.write_selftest_record(HERE / "records", record_id, doc, L)
    print(f"selftest record {record_id}: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 2


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("plan")
    r = sub.add_parser("run")
    r.add_argument("--jobs", type=int, default=2, help="concurrent fleet submissions (max 2)")
    r.add_argument("--run-id")
    r.add_argument("--only", action="append", help="submit only this declared request tag (repeatable); the rest stay NOT_COVERED")
    r.add_argument("--only-class", choices=CLASSES)
    r.add_argument("--retry-failed", action="store_true")
    r.add_argument("--submit-only", action="store_true", help="launch each selected request and return at once (klt sim --submit-only); collect later with `collect --run-id`")
    sim_common.add_capacity_wait_arg(r)
    r.add_argument("--timeout-s", type=int, default=DEFAULT_TIMEOUT_S, help="per-unit options.timeout_s; the fleet whole-job ceiling is 3600 s, so a re-run of a timed-out request needs <= 3480")
    r.add_argument("--allow-dirty", action="store_true")
    r.add_argument("--netlist-snapshot", metavar="RECORD",
                   help="like-for-like re-run of a superseded glitch class record: submit each declared request of that record's class on the "
                        "netlist it archived under sim/glitch-top/netlist-snapshots/<RECORD>/ (read from HEAD, never the working copy), instead of "
                        "netlisting the live testbench and DUT; the request built from today's manifest must equal the one it ran")
    a = sub.add_parser("collect")
    a.add_argument("--run-id", required=True, help="a run launched with `run --submit-only`; attaches to each of its jobs and writes the reports")
    a.add_argument("--jobs", type=int, default=2, help="concurrent attaches (max 2)")
    a.add_argument("--reattach", action="store_true", help="attach again to requests that already hold a usable report (the earlier report is archived)")
    x = sub.add_parser("probe")
    x.add_argument("--tag", required=True)
    x.add_argument("--tstop", type=float, help="shortened stop time (s) for a quick channel-name validation; such a probe is never graded")
    c = sub.add_parser("record")
    c.add_argument("--run-id", required=True)
    c.add_argument("--notes-file")
    sim_common.add_record_args(c)
    c.add_argument("--allow-dirty", action="store_true")
    c.add_argument("--only-class", choices=CLASSES, help="write only this class's record (a class of its own run, or one class of a shared run); the other class is not written")
    c.add_argument("--suffix", help="append -<suffix> to each record id (e.g. rerun181 for a --only re-run record)")
    c.add_argument("--allow-deck-drift", action="store_true")
    s = sub.add_parser("selftest")
    sim_common.add_record_args(s)
    args = ap.parse_args(argv)
    return {"plan": cmd_plan, "run": cmd_run, "collect": cmd_collect, "probe": cmd_probe, "record": cmd_record, "selftest": cmd_selftest}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
