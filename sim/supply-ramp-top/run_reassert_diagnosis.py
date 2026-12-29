#!/usr/bin/env python3
"""Focused diagnosis of the two RESETn re-assertions in the as-drawn supply-ramp campaign (issue #142).

Source campaign: record 20261010-015905-fbd6329 (issue #101), where exactly two of 360 points released
RESETn once and then re-asserted it:

    A  ss, -40 C, 3.63 V, 500 kV/s        B  fs, 27 C, 2.97 V, 5 kV/s

Question: are these design-level behaviour of the RESETn -> temp_core.EN -> shared IBIAS -> POR_RAW loop,
or an artifact of the simulator landing on the nonphysical temp_core branch (issue #86)?

The matrix is declared in experiment.json (``reassert_diagnosis``).  Every case is ONE single-corner
``klt sim --backend batch`` request on the UNCHANGED assembled netlist (same testbench, same
design/netlist/temp_por_top.spice, nothing replaced by an ideal source).  The only deck additions are
extra ``.save`` cards (internal nodes for event ordering) and, for solver discriminators, a trailing
``.options`` card / a different ``tmax``.  This script never launches ngspice over the matrix and never
falls back to local runs: a refused / failed case is a recorded outcome.

Waveform export: every request carries ``options.waveform_vectors`` = its deck's own ``.save`` set
(``export_vectors``).  klt's default ``save all`` makes an unfiltered waveform hold every node of
the flattened design, which is what pushed two cases of PR #723 past ``options.waveform_max_bytes``
with no grade; the subset is exactly what the grading reads, and the run is untouched.

Grades reused (``record --reuse``): a run that re-submits only some cases of a
committed record (``run --only ...``) records beside its own grades that record's other cases as
published, once it has checked both runs share the frozen decks and inputs.

Stages:  matrix | run | record
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ramp_checker as rc  # noqa: E402
import run_ramp_campaign as camp  # noqa: E402

sim_common = camp.sim_common
evidence_store = camp.evidence_store
cr = camp.cr
SLUG = camp.SLUG
MANIFEST = camp.MANIFEST
BUILD = camp.BUILD
say = camp.say
fmt = sim_common.fmt


def source_record(man: dict) -> str:
    """The campaign record whose re-assertions this matrix diagnoses (one source: the manifest)."""
    return man["reassert_diagnosis"]["source_record"]


def record_variant(record_id: str) -> str:
    """The variant name of a committed campaign record, read from HEAD."""
    blob = cr.committed_blob(f"sim/supply-ramp-top/records/{record_id}.json")
    if blob is None:
        raise SystemExit(f"source record {record_id} is not committed at HEAD")
    try:
        return json.loads(blob)["variant"]["name"]
    except (ValueError, KeyError, TypeError):
        raise SystemExit(f"cannot read the variant of record {record_id}") from None


def frozen_base(record_id: str, rate: float, exact_rate: float) -> str:
    """The source campaign's own frozen deck for ``rate`` (testbench + DUT, read from HEAD).

    A campaign rate has its own snapshot deck.  An adjacent-rate control that is not a
    campaign rate takes the deck of the point's exact campaign rate with only the rate
    parameter rewritten -- the two lines ``run_ramp_campaign.build_netlist`` derives from
    the rate -- so the testbench and the DUT bytes are the campaign's, never a live build.
    """
    variant = record_variant(record_id)
    rel = f"sim/supply-ramp-top/netlist-snapshots/{record_id}/{variant}_{sim_common.rate_tag(rate)}.spice"
    blob = cr.committed_blob(rel)
    if blob is not None:
        return blob.decode()
    if rate == exact_rate:
        raise SystemExit(f"--netlist-snapshot: {rel} is not committed at HEAD")
    rel = f"sim/supply-ramp-top/netlist-snapshots/{record_id}/{variant}_{sim_common.rate_tag(exact_rate)}.spice"
    blob = cr.committed_blob(rel)
    if blob is None:
        raise SystemExit(f"--netlist-snapshot: {rel} is not committed at HEAD")
    text = blob.decode()
    for old, new in ((f"* ramp rate (V/s): {exact_rate:g}   ", f"* ramp rate (V/s): {rate:g}   "),
                     (f"\n.param rate={exact_rate:g}\n", f"\n.param rate={rate:g}\n")):
        if text.count(old) != 1:
            raise SystemExit(f"--netlist-snapshot: cannot rewrite the rate of {rel}: {old!r} found {text.count(old)} time(s)")
        text = text.replace(old, new)
    return text

EXTRA_SAVES = [
    "v(xdut.xcmp.cmpo)", "v(xdut.xcmp.n1)", "v(xdut.xcmp.sns)", "v(xdut.xcmp.snsb)", "v(xdut.xcmp.tn)",
    "v(xdut.xpor.pdn)", "v(xdut.xpor.ndl)", "v(xdut.xpor.ndg)", "v(xdut.xpor.pgdg)", "v(xdut.xpor.pgdgb)",
    "v(xdut.xpor.tim)", "v(xdut.xpor.nd1)", "v(xdut.xpor.trip)", "v(xdut.xpor.rstb)",
]
# nodes that enter the event-order timeline (name -> label); the V_MID crossings of each are ordered
TIMELINE_NODES = [
    "v(resetn)", "v(xdut.por_raw)", "v(xdut.xcmp.cmpo)", "v(xdut.xcmp.n1)", "v(xdut.xpor.ndg)",
    "v(xdut.xpor.pgdg)", "v(xdut.xpor.pgdgb)", "v(xdut.xpor.tim)", "v(xdut.xpor.nd1)",
    "v(xdut.xpor.trip)", "v(xdut.xpor.rstb)", "v(xdut.xpor.pdn)", "v(xdut.xpor.ndl)",
]
TRACE_COLS = (
    "time", "v(vdd)", "v(resetn)", "v(xdut.por_raw)", "v(xdut.ibias)", "i(bvdd)", "v(ptat)", "v(ctat)",
    "v(xdut.vref)", "v(xdut.bias_ok)", "v(xdut.xbias.na)", "v(xdut.xbias.nb)", "v(xdut.xbias.pb)", "v(xdut.xbias.pg)",
    "v(xdut.xtemp.na)", "v(xdut.xtemp.nb)", *EXTRA_SAVES,
)
TRACE_DV = 5e-3
TRACE_DT = 1e-3
REL_SPREAD_TOL = 0.05  # physical-branch release-time agreement (fraction); a measurement definition, not a bound

#: every vector the grading reads: ``ramp_checker.analyze`` (CORE, PHYS_NODES and the end
#: values), the stored-trace codec, ``first_violation`` and ``timeline``.  A waveform that
#: lacks one of these is not graded by the rules the other cases were, because
#: ``analyze`` skips a PHYS_NODE the waveform does not carry instead of failing.
GRADING_VECTORS = tuple(dict.fromkeys(
    [n for n in rc.CORE if n != "time"] + list(rc.PHYS_NODES) + [n for n in TRACE_COLS if n != "time"] + list(TIMELINE_NODES)))


# --------------------------------------------------------------------------
# waveform export
# --------------------------------------------------------------------------


def saved_vectors(deck_text: str) -> list[str]:
    """The vectors a deck's top-level ``.save`` cards name: lower-cased, first-seen order.

    ``all`` restricts nothing and is dropped.  A ``+`` continuation extends the card
    before it; a card inside a ``.subckt`` body is not the deck's own.  A deck with no
    restricting card returns ``[]``.
    """
    out: list[str] = []
    depth, in_save = 0, False
    for line in deck_text.splitlines():
        s = line.strip()
        if not s or s.startswith("*"):
            continue
        lead = s.split()[0].lower()
        if s.startswith("+"):
            if in_save:
                out += [t.lower() for t in s[1:].split() if t.lower() != "all" and t.lower() not in out]
            continue
        in_save = False
        if lead == ".subckt":
            depth += 1
        elif lead == ".ends":
            depth = max(0, depth - 1)
        elif depth == 0 and lead == ".save":
            in_save = True
            out += [t.lower() for t in s.split()[1:] if t.lower() != "all" and t.lower() not in out]
    return out


def uncovered_vectors(names) -> list[str]:
    """The grading vectors a waveform carrying only ``names`` would lack."""
    have = set(names)
    return [v for v in GRADING_VECTORS if v not in have]


def export_vectors(deck_text: str) -> list[str] | None:
    """``options.waveform_vectors`` for a deck: its own ``.save`` set, or ``None`` to export every vector.

    klt's default ``save all`` supersedes the deck's ``.save`` cards, so an unfiltered
    waveform holds every node of the flattened design -- an order of magnitude more than
    the deck saves -- and the two chattering cases of PR #723 blew past
    ``options.waveform_max_bytes``.  Naming the deck's saved set exports exactly what the
    grading reads and nothing else, and leaves the run alone: the resident set, every
    measurement and the simulation are unchanged (klayout-tools #8317).

    The subset is taken only when it covers every grading vector (``GRADING_VECTORS``); a
    deck that saves nothing, or less than the grading reads, exports every vector as
    before -- a superset grades identically, a subset that dropped a PHYS_NODE would not.
    """
    saved = saved_vectors(deck_text)
    if not saved or uncovered_vectors(saved):
        return None
    return saved


# --------------------------------------------------------------------------
# matrix
# --------------------------------------------------------------------------


def case_id(point: str, variant: str, rate: float) -> str:
    return f"{point}__{variant}__{sim_common.rate_tag(rate)}"


def build_matrix(man: dict) -> list[dict]:
    d = man["reassert_diagnosis"]
    cases = []
    for pname, pt in d["points"].items():
        for vname in d["solver_variants_at_exact_rate"]:
            cases.append({"point": pname, "variant": vname, "rate": pt["rate_v_per_s"], "role": "exact" if vname == "base" else "solver"})
        for rate in pt["adjacent_rates_v_per_s"]:
            for vname in d["adjacent_rate_variants"]:
                cases.append({"point": pname, "variant": vname, "rate": rate, "role": "adjacent-rate"})
    for c in cases:
        c["id"] = case_id(c["point"], c["variant"], c["rate"])
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)), "duplicate matrix case"
    return cases


def netlist_for(head: str | None, man: dict, case: dict, base: str | None = None) -> str:
    d = man["reassert_diagnosis"]
    v = d["variants"][case["variant"]]
    if base is None:
        base = camp.build_netlist(head, {"netlist_edit": None}, case["rate"])
    marker = "\n* temp_por_top -- generated by design/netlist.py"
    if base.count(marker) != 1:
        raise SystemExit("cannot locate the DUT splice point in the generated netlist")
    pre, post = base.split(marker)
    extra = ["", f"* ---- issue #142 diagnostic additions (case {case['id']}); circuit untouched ----",
             ".save " + " ".join(EXTRA_SAVES[:7]), ".save " + " ".join(EXTRA_SAVES[7:])]
    if v.get("options"):
        extra.append(f".options {v['options']}")
    return pre + "\n".join(extra) + "\n" + marker + post


def request_for(man: dict, case: dict, backend: str = "batch", capacity_wait_s: float = 0, vectors: list[str] | None = None) -> dict:
    d = man["reassert_diagnosis"]
    pt = d["points"][case["point"]]
    v = d["variants"][case["variant"]]
    req = camp.build_request("netlist.spice", case["rate"], man, backend, capacity_wait_s)
    req["corners"] = {"process": [pt["process"]], "supply_v": {"vset": [pt["supply_v"]]}, "temperature_c": [pt["temperature_c"]]}
    tstop = camp.tstop_for(case["rate"])
    tmax = v.get("tmax_s", camp.TMAX_S)
    req["analysis"] = {"kind": "tran", "args": f"1u {tstop:.9g} 0 {tmax:.3g}"}
    req["options"]["timeout_s"] = 2400
    # the waveform export subset (see export_vectors); last, so the request a run without it keeps its key order
    if vectors:
        req["options"]["waveform_vectors"] = list(vectors)
    return req


# --------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------


def cmd_matrix(args) -> int:
    man = sim_common.load_manifest(MANIFEST)
    for c in build_matrix(man):
        print(f"{c['id']:40s} {c['role']:14s} rate={c['rate']:g}")
    return 0


def with_capacity_wait(req: dict, capacity_wait_s: float) -> dict:
    """A copy of a case's digest-normalised request carrying the fleet capacity wait to send.

    The wait tells the submitting client how long to stand off a capacity refusal; it is not
    part of the experiment, so it stays out of the request a digest is frozen or verified over
    and is added to the copy klt receives, in the key order ``base_request`` writes it.
    """
    out = copy.deepcopy(req)
    if capacity_wait_s:
        out["batch"]["capacity_wait_s"] = capacity_wait_s
    return out


def submit_case(case, inputs, run_dir, capacity_wait_s=0):
    """Submit the ``(deck, request)`` ``cmd_run`` assembled and checked for ``case``."""
    deck, req = inputs
    out = sim_common.submit_prepared(
        run_dir / case["id"], deck, with_capacity_wait(req, capacity_wait_s),
        f"{case['id']} -> batch fleet", case["id"])
    out["deck_sha256"] = sim_common.file_sha256(run_dir / case["id"] / "netlist.spice")
    return out


def request_digest(req: dict) -> str:
    """The ``request_sha256`` of a case's request: the hash of its sorted-key JSON bytes.

    ``req`` is taken as already normalised -- the capacity wait left out, the export mode
    chosen -- so this one encoding is what a submission freezes, a retry and a record verify
    against, and a legacy replay selects the export mode by.  A second copy of the encoding
    could drift in whitespace alone and refuse the same experiment.
    """
    return hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()


def case_inputs(man: dict, case: dict, head: str | None, base: str | None, saved: dict | None = None, d: Path | None = None) -> tuple[str, dict]:
    """The fully assembled deck and the request (minus the fleet capacity wait) one case submits.

    The request's waveform export subset is read off the assembled deck, so the digest
    frozen over the two together covers which vectors the waveform was asked to carry.

    A resume (``saved``: the run being retried; ``d``: the case's prepared directory) keeps the
    export mode the case was first submitted in: a run saved before the subset existed froze an
    unfiltered request, and rebuilding it with a subset would read as a changed input.  The mode
    is the one whose request hashes as the frozen digest, else the prepared ``request.json``'s
    (a run saved before input freezing); every other setting is still compared as before.
    """
    deck = netlist_for(head, man, case, base)
    vecs = export_vectors(deck)
    req = request_for(man, case, vectors=vecs)
    req.get("batch", {}).pop("capacity_wait_s", None)
    if saved is not None and vecs:
        want = (saved.get("case_inputs") or {}).get(case["id"])
        whole = request_for(man, case)
        whole.get("batch", {}).pop("capacity_wait_s", None)
        if want is not None:
            if request_digest(req) != want["request_sha256"] and request_digest(whole) == want["request_sha256"]:
                req = whole
        elif d is not None and (d / "request.json").is_file() and not asked_vectors(d):
            req = whole
    return deck, req


def prepared_request_for(man: dict, case: dict, d: Path) -> dict:
    """The request ``request_for`` builds for ``case`` over the deck prepared in ``d``, without the capacity wait.

    The export mode is the one the case was submitted in: a prepared ``request.json`` that names
    no subset was an unfiltered submission and is rebuilt unfiltered (its digest was already
    verified against the frozen one); one that names a subset must name the deck's own.
    """
    nl, rq = d / "netlist.spice", d / "request.json"
    vecs = export_vectors(nl.read_text()) if nl.is_file() else None
    if vecs and rq.is_file() and not asked_vectors(d):
        vecs = None
    req = request_for(man, case, vectors=vecs)
    req.get("batch", {}).pop("capacity_wait_s", None)
    return req


def prepared_deck_mismatch(d: Path, deck: str | None) -> str | None:
    """Why the deck already prepared in ``d`` is not ``deck``, or None; ``deck=None`` compares nothing.

    Text, not bytes: the prepared deck is read with its line endings normalised, so a legacy
    CRLF deck of the same text passes here and is told apart only by its digest.
    """
    nl = d / "netlist.spice"
    if deck is not None and nl.is_file() and nl.read_text() != deck:
        return "the prepared deck differs from the deck assembled now"
    return None


def prepared_mismatch(d: Path, deck: str, req: dict) -> str | None:
    """Why the deck/request already prepared in ``d`` is not the one this case assembles now, or None.

    The stored digest of a frozen base covers only the base deck, before the case's solver
    options and extra saves are added; the prepared ``netlist.spice`` / ``request.json`` are the
    whole inputs of the first attempt, so a retry or a record must agree with them.
    """
    why = prepared_deck_mismatch(d, deck)
    if why:
        return why
    rq = d / "request.json"
    if rq.is_file():
        try:
            on_disk = json.loads(rq.read_text())
        except ValueError:
            return "the prepared request.json is unreadable"
        on_disk.get("batch", {}).pop("capacity_wait_s", None)
        if on_disk != req:
            return "the prepared request differs from the request built now"
    return None


def deck_options_mismatch(deck_text: str, man: dict, case: dict) -> str | None:
    """Why the solver ``.options`` card in a prepared deck is not the one the manifest declares for this case, or None.

    A live-build run has no frozen base to rebuild the deck from, and the request does not carry
    the solver settings (they live only in the deck), so a recorded solver label must be checked
    against the diagnostic-additions block of the deck that was actually submitted.
    """
    head = "* ---- issue #142 diagnostic additions"
    marker = "\n* temp_por_top -- generated by design/netlist.py"
    i = deck_text.find(head)
    j = deck_text.find(marker, i) if i >= 0 else -1
    if i < 0 or j < 0:
        return "the prepared deck has no diagnostic-additions block to verify its solver options against"
    got = [ln.strip() for ln in deck_text[i:j].splitlines() if ln.strip().lower().startswith(".options")]
    opts = man["reassert_diagnosis"]["variants"][case["variant"]].get("options")
    want = [f".options {opts}"] if opts else []
    if got != want:
        return f"the prepared deck's solver options {got} differ from the manifest's {want}"
    return None


def saved_inputs_mismatch(saved: dict, case_id: str, deck: str, req: dict) -> str | None:
    """Why the inputs assembled now differ from the digests frozen when the run was submitted, or None.

    Covers a declared case the fleet never reached (nothing prepared on disk): its solver
    settings come from today's manifest, so they are compared with the submission-time digest.
    """
    want = (saved.get("case_inputs") or {}).get(case_id)
    if want is None:
        return "the saved run froze no input digest for this case (it predates input freezing); re-run it rather than resume"
    if hashlib.sha256(deck.encode()).hexdigest() != want["deck_sha256"]:
        return "the deck assembled now differs from the deck frozen at submission"
    if request_digest(req) != want["request_sha256"]:
        return "the request built now differs from the request frozen at submission"
    return None


def disk_digest_mismatch(saved: dict, case_id: str, d: Path) -> str | None:
    """Why the deck/request prepared in ``d`` differ from the digests frozen at submission, or None.

    A run saved before input freezing carries no digest for the case and is not checked here.
    """
    want = (saved.get("case_inputs") or {}).get(case_id)
    if want is None:
        return None
    nl, rq = d / "netlist.spice", d / "request.json"
    if nl.is_file() and sim_common.file_sha256(nl) != want["deck_sha256"]:
        return "the prepared deck does not hash as the deck frozen at submission"
    if rq.is_file():
        try:
            on_disk = json.loads(rq.read_text())
        except ValueError:
            return "the prepared request.json is unreadable"
        on_disk.get("batch", {}).pop("capacity_wait_s", None)
        if request_digest(on_disk) != want["request_sha256"]:
            return "the prepared request does not hash as the request frozen at submission"
    return None


def recovered_roles(saved: dict) -> dict[str, str]:
    """Case roles of a run saved before roles were frozen, read from the manifest committed at the
    revision each case was first submitted under: the initial cases at the run's own revision, a
    case first added by a retry at that retry's revision. A case whose revision, manifest or
    matrix cannot be read is left out, so the caller refuses it rather than guessing."""
    steps = [((saved.get("git") or {}).get("sha"), saved.get("cases") or [])]
    steps += [((r.get("git") or {}).get("sha"), r.get("cases") or []) for r in saved.get("retries") or []]
    out: dict[str, str] = {}
    for rev, ids in steps:
        blob = cr.committed_blob("sim/supply-ramp-top/experiment.json", rev) if rev else None
        if blob is None:
            continue
        try:
            roles = {c["id"]: c["role"] for c in build_matrix(json.loads(blob))}
        except (ValueError, KeyError, TypeError, AssertionError):
            continue
        for i in ids:
            if i in roles:
                out.setdefault(i, roles[i])
    return out


def roles_mismatch(saved: dict, matrix: list[dict]) -> dict[str, str]:
    """Cases whose role in today's matrix differs from the role the run was submitted under.

    A case's role decides whether its run counts as exact-rate evidence, so it must be the one the
    run was submitted under. A run saved before roles were frozen has its roles recovered from the
    manifest at its recorded revisions; a case whose role cannot be recovered is refused.
    """
    was = saved.get("case_roles")
    if not was:
        was = recovered_roles(saved)
    out = {}
    for c in matrix:
        if c["id"] not in was:
            out[c["id"]] = "the saved run froze no role for this case and none is recoverable from its recorded revision"
        elif was[c["id"]] != c["role"]:
            out[c["id"]] = f"submitted as {was[c['id']]!r}, manifest now builds {c['role']!r}"
    return out


def deck_identity_mismatch(deck_text: str, case: dict) -> str | None:
    """Why a prepared deck is not this case's deck, or None.

    A run saved before input digests has nothing frozen to hash against, so the deck must at least
    name this very case and carry this case's ramp rate; an ambiguous deck is refused.
    """
    tag = f"diagnostic additions (case {case['id']})"
    if deck_text.count(tag) != 1 or deck_text.count("* ---- issue #142 diagnostic additions (case ") != 1:
        return "the prepared deck does not identify itself as this case"
    want = f"\n.param rate={case['rate']:g}\n"
    if deck_text.count(want) != 1 or deck_text.count("\n.param rate=") != 1:
        return f"the prepared deck's ramp rate is not this case's {case['rate']:g} V/s"
    return None


def declared_ids(saved: dict) -> list[str] | None:
    """Every case id a saved run declared: its initial ``cases`` plus any ids a retry recorded.

    ``None`` only for legacy metadata with no ``cases`` key at all; an explicit empty list is a
    run that declared nothing and stays ``[]``.
    """
    if saved.get("cases") is None:
        return None
    ids = list(saved["cases"])
    for r in saved.get("retries") or []:
        ids += [i for i in r.get("cases") or [] if i not in ids]
    return ids


def undeclared_cases(ids: list[str], man: dict) -> list[str]:
    """Saved case ids the manifest no longer builds: a reduced matrix must never pass as the saved experiment."""
    have = {c["id"] for c in build_matrix(man)}
    return [i for i in ids if i not in have]


def saved_source_record(saved: dict) -> str | None:
    """The campaign record a saved run diagnosed: its own ``source_record``, or for a run saved before that
    field existed, the one named by the manifest committed at its recorded submission revision."""
    if saved.get("source_record"):
        return saved["source_record"]
    rev = (saved.get("git") or {}).get("sha")
    blob = cr.committed_blob("sim/supply-ramp-top/experiment.json", rev) if rev else None
    if blob is None:
        return None
    try:
        return json.loads(blob)["reassert_diagnosis"]["source_record"]
    except (ValueError, KeyError, TypeError):
        return None


def incomplete_cases(matrix: list[dict], run_dir: Path) -> dict[str, str]:
    """Cases that left a report or one prepared input but not both the deck and the request.

    A case with none of the three is genuinely unsubmitted and is not listed.
    """
    out = {}
    for c in matrix:
        d = run_dir / c["id"]
        have = {n: (d / n).is_file() for n in ("netlist.spice", "request.json")}
        reported = (d / "report.json").is_file() and (d / "report.json").stat().st_size > 0
        if (reported or any(have.values())) and not all(have.values()):
            out[c["id"]] = "missing " + " and ".join(n for n, ok in have.items() if not ok)
    return out


def retry_selection(saved: dict, snapshot_arg: str | None, only: list[str] | None, src: str) -> tuple[str | None, list[str]]:
    """The replay source and case ids a ``--retry-failed`` run resumes: the saved run's own.

    The saved ``run.json`` decides the circuit; a command line that names another snapshot, a
    snapshot for a run that was a live build, or cases the saved run never declared is refused
    before anything is submitted.
    """
    if saved_source_record(saved) != src:
        raise SystemExit(f"--retry-failed: the saved run diagnosed record {saved_source_record(saved)}, but experiment.json now names {src}")
    saved_snap = (saved.get("netlist_snapshot") or {}).get("snapshot_record")
    if snapshot_arg and snapshot_arg != saved_snap:
        raise SystemExit(f"--retry-failed: the saved run {'replayed record ' + saved_snap if saved_snap else 'was a live build'}; --netlist-snapshot {snapshot_arg} would switch circuits")
    ids = declared_ids(saved)
    if ids is None:
        raise SystemExit("--retry-failed: the saved run.json declares no case list; re-run it rather than resume")
    stray = [o for o in (only or []) if o not in ids]
    if stray:
        raise SystemExit(f"--retry-failed: --only names case(s) the saved run never declared: {stray}")
    return saved_snap, ids


def cmd_run(args) -> int:
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    man = sim_common.load_manifest(MANIFEST)
    pdk = cr.resolve_pdk(cr.load_pin())
    git_info = cr.git_state()
    sim_common.refuse_unsubmittable(git_info, args.allow_dirty)
    retry = args.retry_failed
    src = source_record(man)
    snap = args.netlist_snapshot
    if snap and snap != src:
        raise SystemExit(f"--netlist-snapshot {snap} is not the source campaign record {src} named by experiment.json")
    if args.live_build and snap:
        raise SystemExit("--live-build and --netlist-snapshot are contradictory")
    if not retry and not args.live_build and not snap:
        # The manifest's claim is a frozen-deck diagnosis, so the frozen decks are the default;
        # a live build of today's design export is an explicit, separately-disclosed experiment.
        snap = src
    run_id, run_dir, now = sim_common.open_run(
        BUILD, args.run_id, git_info["sha"], reuse="require" if retry else None)
    saved, saved_ids = None, None
    if retry:
        if not (run_dir / "run.json").is_file():
            raise SystemExit(f"--retry-failed: {run_dir / 'run.json'} is missing; nothing to resume")
        saved = json.loads((run_dir / "run.json").read_text())
        snap, saved_ids = retry_selection(saved, snap, args.only, src)
        if args.live_build and snap:
            raise SystemExit(f"--retry-failed: the saved run replayed record {snap}; --live-build would switch circuits")
    if saved_ids is not None and undeclared_cases(saved_ids, man):
        raise SystemExit(f"--retry-failed: the saved run declared case(s) the manifest no longer builds: {undeclared_cases(saved_ids, man)}; refusing to resume a reduced experiment")
    head = None if snap else camp.tb_netlist_head(run_dir / ("retry" if retry else "."), pdk)
    cases = build_matrix(man)
    unknown = [o for o in (args.only or []) if o not in {c["id"] for c in cases}]
    if unknown:
        raise SystemExit(f"--only names case(s) the manifest does not build: {unknown} (see the `matrix` command)")
    if saved_ids is not None:
        cases = [c for c in cases if c["id"] in saved_ids]
    if args.only:
        cases = [c for c in cases if c["id"] in args.only]
    if not cases and not retry:
        raise SystemExit("the selection leaves no case to submit; refusing to save an empty run")
    if retry:
        cases = [c for c in cases if not sim_common.report_usable(run_dir / c["id"] / "report.json")]
        say(f"retrying {len(cases)} case(s) without a usable report")
    bases = {}
    if snap:
        bases = {c["id"]: frozen_base(snap, c["rate"], man["reassert_diagnosis"]["points"][c["point"]]["rate_v_per_s"]) for c in cases}
    if saved and snap:
        was = saved["netlist_snapshot"].get("base_sha256", {})
        drift = [k for k, v in bases.items() if k in was and was[k] != hashlib.sha256(v.encode()).hexdigest()]
        if drift:
            raise SystemExit(f"--retry-failed: the frozen base deck for {drift} no longer hashes as the saved run recorded; refusing to resume on different bytes")
    # Assemble each selected case's deck and request once.  These are the inputs the digests are
    # frozen from, or verified against, and the same objects go to the submit workers: a live
    # build rereads the DUT export on every assembly, so one repeated inside a worker could send
    # a deck that was never checked.
    inputs = {c["id"]: case_inputs(man, c, head, bases.get(c["id"]), saved if retry else None, run_dir / c["id"]) for c in cases}
    if retry:
        bad_roles = roles_mismatch(saved, cases)
        if bad_roles:
            raise SystemExit(f"--retry-failed: case roles differ from the first attempt's: {bad_roles}")
        bad = {}
        for c in cases:
            deck, req = inputs[c["id"]]
            why = prepared_mismatch(run_dir / c["id"], deck, req)
            if not why:
                d = run_dir / c["id"]
                legacy_ok = (not (saved.get("case_inputs") or {})
                             and (d / "netlist.spice").is_file() and (d / "request.json").is_file())
                # A run saved before input freezing is resumable only for a case whose prepared
                # deck/request just matched today's assembly (on the verified frozen base, when replayed).
                why = None if legacy_ok else saved_inputs_mismatch(saved, c["id"], deck, req)
            if why:
                bad[c["id"]] = why
        if bad:
            raise SystemExit(f"--retry-failed: refusing to resubmit on inputs that differ from the first attempt's: {bad}")
    if not retry:
        # Freeze the fully assembled inputs of EVERY declared case now, including those the fleet
        # never reaches, so a retry of an unprepared case is checked like one with files on disk.
        case_digests = {cid: {"deck_sha256": hashlib.sha256(deck.encode()).hexdigest(),
                              "request_sha256": request_digest(req)}
                        for cid, (deck, req) in inputs.items()}
    meta = {"run_id": run_id, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "git": git_info,
            "klt_client": sim_common.klt_version(), "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"),
            "cases": [c["id"] for c in cases], "source_record": src}
    if not retry:
        meta["case_inputs"] = case_digests
        meta["case_roles"] = {c["id"]: c["role"] for c in cases}
    if snap:
        meta["netlist_snapshot"] = {"snapshot_record": snap, "snapshot_dir": camp.snapshot_dir_rel(snap),
                                    "base_sha256": {k: hashlib.sha256(v.encode()).hexdigest() for k, v in bases.items()}}
    mp = run_dir / "run.json"
    if retry:
        old = json.loads(mp.read_text())
        old.setdefault("retries", []).append({"at_utc": meta["started_utc"], "git": git_info, "cases": meta["cases"]})
        meta = old
    else:
        mp.write_text(json.dumps(meta, indent=2) + "\n")
    results = sim_common.fan_out(
        lambda c: submit_case(c, inputs[c["id"]], run_dir, args.wait_for_capacity),
        cases, args.jobs, label=lambda c: c["id"], tag="case")
    key = "retry_results" if retry else "submit_results"
    meta.setdefault(key, [])
    meta[key] = (meta[key] + results) if retry else results
    mp.write_text(json.dumps(meta, indent=2) + "\n")
    print(f"raw outputs: {run_dir}")
    return 0


# --------------------------------------------------------------------------
# grading and event order
# --------------------------------------------------------------------------


def first_violation(w, vf):
    """Per saved node: time of the first sample (t>0) outside [PHYS_LO, vf+PHYS_HI_MARGIN]."""
    hi = vf + rc.PHYS_HI_MARGIN
    t = w["time"]
    out = {}
    for name in rc.PHYS_NODES + tuple(EXTRA_SAVES):
        col = w.get(name)
        if col is None:
            continue
        for tt, x in zip(t, col):
            if tt > 0 and not (rc.PHYS_LO <= x <= hi):
                out[name] = {"t_s": tt, "v": x}
                break
    return out


def timeline(w, vf, res, window=200e-6):
    """Event order around each RESETn transition from the full-resolution trace (no inference)."""
    t = w["time"]
    v_mid = rc.FRAC_MID * vf
    rst = w["v(resetn)"]
    rel, fall = rc.schmitt(t, rst, rc.FRAC_IL * vf, rc.FRAC_IH * vf)
    ev = []
    for node in TIMELINE_NODES:
        col = w.get(node)
        if col is None:
            continue
        for d in ("rise", "fall"):
            for tc in rc.crossings(t, col, v_mid, d):
                ev.append({"t_s": tc, "node": node, "event": f"V_MID {d}"})
    viol_all = first_violation(w, vf)
    for node, vv in viol_all.items():
        ev.append({"t_s": vv["t_s"], "node": node, "event": f"FIRST out-of-window sample ({vv['v']:.3g} V)"})
    for tc in rel:
        ev.append({"t_s": tc, "node": "v(resetn)", "event": "RELEASE (V_IH rise)"})
    for tc in fall:
        ev.append({"t_s": tc, "node": "v(resetn)", "event": "RE-ASSERT (V_IL fall)"})
    ev.sort(key=lambda e: e["t_s"])
    out = {"anchors": [], "viol": viol_all}
    anchors = [("release", x) for x in rel] + [("reassert", x) for x in fall]
    for kind, ta in sorted(anchors, key=lambda a: a[1]):
        win = [e for e in ev if ta - window <= e["t_s"] <= ta + window]
        out["anchors"].append({
            "kind": kind, "t_s": ta,
            "ibias_v": {off: rc.interp_at(t, w["v(xdut.ibias)"], ta + off) for off in (-200e-6, -20e-6, 0.0, 20e-6, 200e-6)},
            "events_pm_200us": win,
        })
    # supply-current sign change (physicality onset by current) and PTAT/CTAT excursion onset are in 'viol'
    isup = [-x for x in w["i(bvdd)"]]
    first_neg = next((tt for tt, x in zip(t, isup) if tt > 0 and x < 0), None)
    out["first_negative_isup_s"] = first_neg
    return out


TRIGGER_COLS = ("v(vdd)", "v(resetn)", "v(xdut.por_raw)", "v(xdut.ibias)")  # PTAT/CTAT ride along (they chatter by volts on the nonphysical branch)
WINDOW_S = 100e-6  # every sample within +-WINDOW_S of a RESETn release/re-assert is kept (all columns)


def compress_ext(w, vf):
    names = [c for c in TRACE_COLS if c in w]
    cols = [w[c] for c in names]
    t = w["time"]
    rel, fall = rc.schmitt(t, w["v(resetn)"], rc.FRAC_IL * vf, rc.FRAC_IH * vf)
    anchors = rel + fall
    trig = [names.index(c) for c in TRIGGER_COLS if c in names]
    th = [TRACE_DV if k in trig else None for k in range(len(cols))]
    rows = rc.decimate(cols, TRACE_DT, th, keep_at=lambda x: any(abs(x - a) <= WINDOW_S for a in anchors))
    return names, rows


def write_ext_trace(path, names, rows):
    rc.write_gz_rows(path, f"# {','.join(names)}  (change-triggered: dV>={TRACE_DV * 1e3:g} mV on vdd/resetn/por_raw/ibias or dt>={TRACE_DT * 1e3:g} ms; every sample within +-100 us of a RESETn release/re-assert is kept)", rows)


def classify(res):
    """Per-run flags used by the verdict rules."""
    if res is None or "resetn" not in res:
        return {"usable": False}
    rs = res["resetn"]
    return {
        "usable": True,
        "physical": res["physical"]["ok"],
        "resolved": res["resolution_ok"] and res["ramp_ok"],
        "reasserts": rs["n_reassert"] > 0 or rs["n_release"] > 1 or rs["n_runt"] > 0,
        "n_release": rs["n_release"],
        "n_reassert": rs["n_reassert"],
        "t_release_s": rs["t_release_s"],
    }


def verdict_for_point(runs):
    """Strict rules from issue #142.

    design-level  : re-assertion (or repeated release / runt) on a run that is physical AND resolved.
    artifact      : at least one run exhibits the re-assertion on a NONphysical branch, AND at least
                    two physical+resolved runs at the exact rate (different solver settings) show a
                    single clean release with release times within REL_SPREAD_TOL of each other, AND
                    no physical+resolved run anywhere in this point's matrix (adjacent-rate
                    controls included) re-asserts.
    unresolved    : anything else.
    """
    flags = {r["id"]: classify(r.get("check")) for r in runs}
    good = [r for r in runs if flags[r["id"]].get("usable") and flags[r["id"]]["physical"] and flags[r["id"]]["resolved"]]
    design = [r["id"] for r in good if flags[r["id"]]["reasserts"]]
    if design:
        return "physical design-level re-assertion", f"re-assertion on physical, resolved run(s): {', '.join(design)}", flags
    exhibits = [r["id"] for r in runs if flags[r["id"]].get("usable") and flags[r["id"]]["reasserts"] and not flags[r["id"]]["physical"]]
    exact_good = [r for r in good if r["role"] in ("exact", "solver") and flags[r["id"]]["n_release"] == 1 and flags[r["id"]]["n_reassert"] == 0]
    if not exhibits:
        return "unresolved", "no run in this matrix reproduced the re-assertion (not even the original case), so there is no re-assertion whose disappearance could be shown", flags
    if len(exact_good) < 2:
        return "unresolved", f"re-assertion exhibited on a nonphysical branch ({', '.join(exhibits)}) but fewer than two physical+resolved single-release runs at the exact rate ({len(exact_good)}), so physical-branch stability is not demonstrated", flags
    tr = [flags[r["id"]]["t_release_s"] for r in exact_good]
    spread = (max(tr) - min(tr)) / (sum(tr) / len(tr))
    if spread > REL_SPREAD_TOL:
        return "unresolved", f"physical-branch release times disagree by {spread:.1%} (> {REL_SPREAD_TOL:.0%}) across {', '.join(r['id'] for r in exact_good)}", flags
    return "solver/nonphysical artifact", (
        f"re-assertion exhibited only on nonphysical run(s) {', '.join(exhibits)}; {len(exact_good)} physical+resolved exact-rate runs "
        f"({', '.join(r['id'] for r in exact_good)}) show one clean release with release-time spread {spread:.2%}; "
        "no physical+resolved run in the matrix re-asserts"), flags


def ordering_summary(runs):
    out = []
    phys = [r for r in runs if r.get("check") and "resetn" in r["check"] and r["check"]["physical"]["ok"] and r["role"] in ("exact", "solver")]
    for r in runs:
        c = r.get("check")
        if not c or "resetn" not in c or not c["resetn"]["n_reassert"]:
            continue
        tl = r["timeline"]
        rel = c["resetn"]["t_release_s"]
        mid = c["resetn"]["t_release_mid_s"]
        first = min(tl["viol"].items(), key=lambda kv: kv[1]["t_s"]) if tl["viol"] else None
        ev = [e for a in tl["anchors"] for e in a["events_pm_200us"]]
        pf = [e["t_s"] for e in ev if e["node"] == "v(xdut.por_raw)" and e["event"] == "V_MID fall"]
        trip = [e["t_s"] for e in ev if e["node"] == "v(xdut.xpor.trip)" and e["event"] == "V_MID rise"]
        ra = [a["t_s"] for a in tl["anchors"] if a["kind"] == "reassert"]
        bits = [f"`{r['id']}`: RESETn V_MID rise at {mid * 1e3:.6g} ms (release V_IH at {rel * 1e3:.6g} ms)"]
        if trip:
            bits.append(f"TRIP V_MID rise {(trip[0] - mid) * 1e6:+.3g} us")
        if first:
            bits.append(f"first out-of-window sample ({first[0]}, {first[1]['v']:.3g} V) {(first[1]['t_s'] - mid) * 1e6:+.3g} us")
        if pf:
            bits.append(f"POR_RAW V_MID fall {(pf[0] - mid) * 1e6:+.3g} us")
        if ra:
            bits.append(f"RE-ASSERT (V_IL fall) {(ra[0] - mid) * 1e6:+.3g} us (all offsets relative to the release V_MID crossing)")
        bits.append(f"IBIAS release step {c['ibias']['release_step_v'] * 1e3:.4g} mV")
        out.append("; ".join(bits))
    if phys:
        steps = ", ".join(f"{x['variant']}: {x['check']['ibias']['release_step_v'] * 1e3:.4g} mV" for x in phys)
        out.append(f"physical-branch exact-rate runs, IBIAS step across the release: {steps}")
    return out


def ungraded_reason(case: dict) -> str:
    """Why one ungraded case could not be graded, on one line.

    The grader's own reason when it rejected the waveform it read (``check`` is one of
    ``ramp_checker.analyze``'s ERROR results); otherwise, with no waveform graded at all, the
    recorded outcome.  The diagnostics the fleet reported for the corner follow either way: an
    informational one (a solver recovery) is no explanation for a missing grade, so it never
    replaces the outcome.  A case with neither states that nothing was recorded.
    """
    parts = []
    check = case.get("check")
    if isinstance(check, dict) and "resetn" not in check:
        parts.append(f"ungradable waveform: {check.get('detail') or check.get('verdict')}")
    elif case.get("outcome"):
        parts.append(str(case["outcome"]))
    for g in case.get("diagnostics") or []:
        label = g.get("code") or g.get("severity") or "diagnostic"
        parts.append(f"`{label}`: {g['message']}" if g.get("message") else f"`{label}`")
    return "; ".join(parts) or "no grade and no diagnostic recorded"


def ungraded_coverage(cases: list[dict]) -> list[str]:
    """One "Absent coverage" entry per point whose matrix holds cases the point's verdict could not see.

    ``verdict_for_point`` grades a point over its usable runs only (``classify``), so a case
    whose waveform was never graded drops out of "no physical+resolved run in the matrix
    re-asserts" without a trace in the verdict text.  This names those cases beside it, in the
    matrix's point order, each with its role and the diagnostic that kept it from a grade.
    """
    out = []
    for pname in dict.fromkeys(c["point"] for c in cases):
        runs = [c for c in cases if c["point"] == pname]
        lost = [c for c in runs if not classify(c.get("check")).get("usable")]
        if lost:
            entry = (f"Point `{pname}`: {len(lost)} of the {len(runs)} case(s) this run declared for it could not be graded, "
                     "so its verdict does not rest on them: "
                     + "; ".join(f"`{c['id']}` ({c['role']}) -- {ungraded_reason(c)}" for c in lost))
            out.append(" ".join(entry.split()))  # one Markdown bullet, whatever a recorded outcome held
    return out


# --------------------------------------------------------------------------
# grades reused from a committed record
# --------------------------------------------------------------------------

#: the one request key a re-grade may add beside the predecessor's frozen inputs: the
#: waveform export subset, which changes what the artifact carries and nothing the run does
EXPORT_KEY = "options.waveform_vectors"


def committed_record(record_id: str) -> dict:
    """A committed diagnosis record, read from HEAD: what the repository shows, never a working copy."""
    rel = f"sim/supply-ramp-top/records/{record_id}.json"
    blob = cr.committed_blob(rel)
    if blob is None:
        raise SystemExit(f"--reuse: {rel} is not committed at HEAD")
    try:
        rec = json.loads(blob)
    except ValueError:
        raise SystemExit(f"--reuse: {rel} is not a JSON record") from None
    if not isinstance(rec, dict) or not isinstance(rec.get("cases"), list) or not rec.get("record_id"):
        raise SystemExit(f"--reuse: {rel} carries no record id or no case list")
    return rec


def request_delta(now: dict, was: dict) -> dict:
    """How request ``now`` differs from request ``was``: ``{dotted.key: [was, now]}`` for every leaf that differs."""
    out = {}
    for k in sorted(set(now) | set(was)):
        a, b = was.get(k), now.get(k)
        if isinstance(a, dict) and isinstance(b, dict):
            for kk, v in request_delta(b, a).items():
                out[f"{k}.{kk}"] = v
        elif a != b:
            out[k] = [a, b]
    return out


def reused_settings_mismatch(pid: str, man: dict, reused: list[dict]) -> dict[str, str]:
    """Why a reused case's settings today are not the ones its grade was earned under, by case id.

    The grade a record reuses was measured on the request and deck ``pid`` archived beside it.
    Today's manifest must still build that request (corner, analysis and its timestep, options;
    the export subset and capacity wait are not settings) and declare that deck's solver
    ``.options`` card, else the reused grade would stand for a configuration that never ran.
    """
    bad = {}
    for c in reused:
        rel = f"sim/supply-ramp-top/netlist-snapshots/{pid}/{c['id']}"
        rq, dk = cr.committed_blob(rel + ".request.json"), cr.committed_blob(rel + ".spice")
        if rq is None or dk is None:
            bad[c["id"]] = f"{rel}.request.json / .spice are not committed at HEAD, so its archived settings cannot be checked"
            continue
        was = json.loads(rq)
        was.get("batch", {}).pop("capacity_wait_s", None)
        now = request_for(man, c)
        now.get("batch", {}).pop("capacity_wait_s", None)
        delta = {k: v for k, v in request_delta(now, was).items() if k != EXPORT_KEY}
        why = deck_options_mismatch(dk.decode() if isinstance(dk, bytes) else dk, man, c)
        if delta:
            bad[c["id"]] = f"request differs from the archived one: {delta}"
        elif why:
            bad[c["id"]] = why
    return bad


def reuse_plan(pred: dict, meta: dict, planned: list[dict], requests: dict, src: str, snap: dict | None, man: dict | None = None,
               run_cases: list[dict] | None = None) -> tuple[dict, dict[str, dict]]:
    """The grades a ``--reuse`` record takes from ``pred`` beside the ones this run re-graded.

    ``pred`` is a committed diagnosis record; this run re-submitted some of its cases
    (``meta["cases"]``), and every other case of ``pred`` is reused as published, verbatim,
    so the record covers the whole planned matrix.  ``requests`` maps each re-graded id to
    the request this run sent (no capacity wait).  Returns ``(plan, {id: published case})``;
    ``plan`` is the record's ``reuse`` block.  Refuses, nothing published, unless both runs
    are the same experiment on the same frozen inputs:

        a live-build run                no frozen decks for the reused grades to share
        another ``cites`` / snapshot    the predecessor graded another circuit
        a re-graded case ``pred`` never declared, a planned case neither source covers,
                                        a source case outside the planned matrix, duplicate ids
        a reused role that is not today's matrix role
        a re-graded deck whose sha256 is not the one ``pred`` froze for that case
        a re-graded request that differs from ``pred``'s archived one by more than
        ``options.waveform_vectors``
        a reused case whose request or solver ``.options`` card, built from today's manifest
        (``man``), differs from the request and deck ``pred`` archived for it: its grade
        was earned by the archived settings, not by a changed corner, timestep or solver
    """
    pid = pred["record_id"]
    if not snap:
        raise SystemExit("--reuse: a live-build run shares no frozen decks with the record whose grades it would reuse")
    ar = pred.get("archived_netlist") or {}
    if pred.get("cites") != src or ar.get("snapshot_record") != snap.get("snapshot_record"):
        raise SystemExit(f"--reuse: record {pid} diagnosed source {pred.get('cites')} on snapshot {ar.get('snapshot_record')}, "
                         f"but this run replays {src} on {snap.get('snapshot_record')}")
    # the same declared ids record loads: the initial cases plus any a retry added
    run_ids = list(declared_ids(meta) or [])
    by_id = {c["id"]: c for c in pred["cases"]}
    planned_ids = [c["id"] for c in planned]
    if len(by_id) != len(pred["cases"]) or len(set(planned_ids)) != len(planned_ids):
        raise SystemExit("--reuse: duplicate case ids in the predecessor record or the planned matrix")
    stray = [i for i in run_ids if i not in by_id]
    if stray:
        raise SystemExit(f"--reuse: this run re-grades case(s) record {pid} never declared: {stray}")
    reused = {c["id"]: c for c in pred["cases"] if c["id"] not in run_ids}
    gap = [i for i in planned_ids if i not in reused and i not in run_ids]
    extra = [i for i in list(reused) + run_ids if i not in set(planned_ids)]
    if gap or extra:
        raise SystemExit(f"--reuse: the combined evidence must cover the planned matrix exactly: uncovered {gap}, outside it {extra}")
    bad_roles = roles_mismatch(pred.get("run_meta") or {}, [c for c in planned if c["id"] in reused])
    if bad_roles:
        raise SystemExit(f"--reuse: reused case roles differ from today's matrix, nothing published: {bad_roles}")
    was_inputs = (pred.get("run_meta") or {}).get("case_inputs") or {}
    now_inputs = meta.get("case_inputs") or {}
    regraded = []
    for cid in run_ids:
        was, now = was_inputs.get(cid), now_inputs.get(cid)
        if not was or not now:
            raise SystemExit(f"--reuse: no frozen input digest for `{cid}` in both records, so its inputs cannot be tied together")
        if was["deck_sha256"] != now["deck_sha256"]:
            raise SystemExit(f"--reuse: the deck submitted for `{cid}` does not hash as the one record {pid} froze; "
                             "refusing to reuse grades beside a different circuit")
        mine = next((c for c in run_cases or [] if c["id"] == cid), None)
        # a case with no submission attempt sent no request: ``requests[cid]`` was rebuilt, not sent, so nothing is compared
        submitted = not (mine and str(mine.get("outcome")).startswith(sim_common.NOT_SUBMITTED))
        delta = None
        if submitted:
            rel = f"sim/supply-ramp-top/netlist-snapshots/{pid}/{cid}.request.json"
            blob = cr.committed_blob(rel)
            if blob is None:
                raise SystemExit(f"--reuse: {rel} is not committed at HEAD; the re-graded request cannot be compared with the predecessor's")
            was_req = json.loads(blob)
            was_req.get("batch", {}).pop("capacity_wait_s", None)
            delta = request_delta(requests[cid], was_req)
            if set(delta) - {EXPORT_KEY}:
                raise SystemExit(f"--reuse: the request submitted for `{cid}` differs from record {pid}'s by more than the waveform export: "
                                 f"{sorted(delta)}; refusing to claim the same frozen inputs")
        regraded.append({"id": cid, "original_job_id": by_id[cid].get("job_id"), "original_outcome": by_id[cid].get("outcome"),
                         # a completed grade is one the checker produced; a failed or unsubmitted case is not a re-grade
                         "submitted": submitted,
                         "graded": bool(mine.get("check") and "resetn" in mine["check"]) if mine else True,
                         "outcome": mine.get("outcome") if mine else None,
                         "deck_sha256": now["deck_sha256"], "deck_identical_to_predecessor": True, "request_delta": delta})
    if man is not None:
        bad_settings = reused_settings_mismatch(pid, man, [c for c in planned if c["id"] in reused])
        if bad_settings:
            raise SystemExit(f"--reuse: reused cases' settings differ from the evidence record {pid} archived for them, nothing published: {bad_settings}")
    plan = {
        "record": pid, "run_id": pred.get("run_id"), "git": pred.get("git"),
        "cases": [c["id"] for c in pred["cases"] if c["id"] in reused],
        "regraded": regraded,
        "artifact_manifest": (pred.get("links") or {}).get("artifact_manifest"),
        "json": f"sim/supply-ramp-top/records/{pid}.json",
        "record_md": f"sim/supply-ramp-top/records/{pid}.md",
        "netlist_snapshots": f"sim/supply-ramp-top/netlist-snapshots/{pid}/",
    }
    return plan, reused


def combine_cases(planned: list[dict], reused: dict[str, dict], run_cases: list[dict]) -> list[dict]:
    """The planned matrix in order: each case is this run's own grade or the published one reused."""
    own = {c["id"]: c for c in run_cases}
    return [own[c["id"]] if c["id"] in own else reused[c["id"]] for c in planned]


def asked_vectors(d: Path) -> list[str]:
    """``options.waveform_vectors`` of the request prepared in ``d``: ``[]`` when it asked for every vector."""
    rq = d / "request.json"
    if not rq.is_file():
        return []
    try:
        asked = (json.loads(rq.read_text()).get("options") or {}).get("waveform_vectors")
    except ValueError:
        return []
    return [str(v) for v in asked] if isinstance(asked, list) else []


def load_case(case, run_dir, man, corners_dir, write):
    d = run_dir / case["id"]
    rec = dict(case)
    rec.update({"tstop_s": camp.tstop_for(case["rate"])})
    attempts = sim_common.attempt_messages(d, run_dir, camp.REPO_ROOT)
    if attempts:
        rec["failed_earlier_attempts"] = attempts
    rep, why = sim_common.load_request_report(d, run_dir, camp.REPO_ROOT)
    if rep is None:
        rec["outcome"] = why
        rec["check"] = None
        return rec
    rec.update(sim_common.fleet_job_fields(rep))
    # The worker's own PDK stamp is read as soon as a report exists, independent of whether any
    # waveform is graded below: an error corner with no waveform still ran on a worker.
    rec["runner_pdk"] = sim_common.runner_pdk(rep)
    # `outcome` is reused below for this case's verdict, so the report's own status is
    # also kept under `klt_status` -- the key this renderer's records have always used.
    rec["klt_status"] = rep.get("status")
    pt = man["reassert_diagnosis"]["points"][case["point"]]
    vf = pt["supply_v"]
    c = (rep.get("corners") or [None])[0]
    rec["diagnostics"] = [{"severity": g.get("severity"), "code": g.get("code"), "message": camp.scrub(g.get("message", ""), run_dir)[:300]} for g in (c or {}).get("diagnostics", [])]
    rec["runtime_s"] = (c or {}).get("runtime_s")
    art = (c or {}).get("artifacts") or {}
    log_text = Path(art["log"]).read_text() if art.get("log") and Path(art["log"]).is_file() else ""
    rec["ngspice"] = sim_common.fleet_ngspice(log_text)
    wp = Path(art["waveform"]) if art.get("waveform") else None
    if wp is None or not wp.is_file():
        rec["outcome"] = "ERROR (no waveform retrieved)"
        rec["check"] = None
        return rec
    w = rc.load_wave(wp)
    # The worker echoes the export subset its deck applied (None: every vector was exported,
    # or the worker predates the option).  A waveform lacking a vector the request asked for
    # is not graded: `analyze` skips a PHYS_NODE the waveform does not carry instead of failing.
    rec["waveform_vectors"] = (c or {}).get("waveform_vectors")
    lost = [v for v in asked_vectors(d) if v not in w]
    if lost:
        rec["check"] = {"verdict": "ERROR", "fail_codes": [], "detail": f"waveform lacks {lost}"}
        rec["outcome"] = "ERROR (waveform lacks requested vectors)"
        return rec
    res = rc.analyze(w, vf, case["rate"])
    rec["check"] = res
    rec["outcome"] = res["verdict"]
    if "resetn" in res:
        rows = rc.compress(w)
        res["stored_trace"] = rc.stored_trace_summary(rows, vf, res)
        rec["timeline"] = timeline(w, vf, res)
        rec["missing_extra_saves"] = [n for n in EXTRA_SAVES if n not in w]
        if write:
            names, erows = compress_ext(w, vf)
            write_ext_trace(corners_dir / f"{case['id']}.trace.csv.gz", names, erows)
            rec["trace_file"] = f"{case['id']}.trace.csv.gz"
            rec["trace_rows"] = len(erows)
            (corners_dir / f"{case['id']}.log").write_text(camp.scrub(log_text or "(no log)", run_dir))
    return rec


def n_submitted(cf: dict) -> int:
    """Re-graded cases this run actually sent (an unsubmitted one has no request to compare)."""
    return sum(r.get("submitted", True) for r in cf["regraded"])


def n_graded(cf: dict) -> int:
    return sum(r.get("graded", True) for r in cf["regraded"])


def reused_graded_ids(rec: dict) -> list[str]:
    """The inherited cases that carry a completed checker result (the others are carried as published, ungraded)."""
    cf = rec["reuse"]
    by_id = {c["id"]: c for c in rec["cases"]}
    return [i for i in cf["cases"] if by_id[i].get("check") and "resetn" in by_id[i]["check"]]


def deck_scope(rec: dict) -> str:
    """Which of the record's cases this run itself prepared a deck for, for the deck-match bullet.

    A record that reuses another's grades covers more cases than this run submitted: the
    decks counted in ``archived_netlist`` are the re-graded ones only, and the reused
    cases' decks are the predecessor record's to vouch for.
    """
    cf = rec.get("reuse")
    n = len(rec["cases"])
    if cf:
        return (f"of the {len(cf['regraded'])} case(s) this run re-{'graded' if all(r.get('graded', True) for r in cf['regraded']) else 'submitted (' + str(n_submitted(cf)) + ' sent, ' + str(n_graded(cf)) + ' completed a grade)'} -- the other {len(cf['cases'])} of the {n} case(s) "
                f"this record covers are reused from `{cf['record']}`, whose own record states its decks' provenance")
    return f"of {n} cases this run declared{'' if rec['archived_netlist'].get('planned_cases', n) == n else ' -- the manifest plans ' + str(rec['archived_netlist']['planned_cases']) + ', the rest were not part of this run'}"


def netlist_provenance_lines(rec: dict) -> list[str]:
    ar = rec.get("archived_netlist")
    if ar:
        lines = [
            f"- **Netlist provenance**: archived netlist snapshot `{ar['snapshot']}` -- the source campaign record `{ar['snapshot_record']}`'s own frozen decks (circuit revision as committed then); each case's deck is that base byte-for-byte plus only the disclosed diagnostic additions (the deck bytes are the campaign's; the pin and the runner toolchain are not asserted to be the only differences); decks under `netlist-snapshots/{rec['record_id']}/`",
            f"- **Spliced decks match the snapshot base**: {ar['spliced_decks_match_frozen_base']} ({deck_scope(rec)}: {ar['decks_prepared']} deck(s) prepared on disk -- the submitter writes the deck before calling klt, so a prepared deck is not a submission; {ar['attempts_evidenced']} case(s) with a submission attempt evidenced by a klt result or klt failure; {ar['cases_measured']} case(s) measured, i.e. with a retrieved waveform)",
        ]
        return lines + reused_grades_lines(rec)
    return [f"- **Netlist provenance**: schematic (`sim/supply-ramp-top/testbench/tb_temp_por_ramp.sch`, DUT `design/netlist/temp_por_top.spice`, unchanged); decks under `netlist-snapshots/{rec['record_id']}/`"]


def reused_grades_lines(rec: dict) -> list[str]:
    """The one bullet a record that reuses another's grades owes its reader (none for a plain record).

    Says how many of the cases are another record's published grades, which record and
    manifest hold their evidence bytes, and that the re-graded cases went out on decks
    sha256-identical to that record's with a request differing only in the waveform export.
    """
    cf = rec.get("reuse")
    if not cf:
        return []
    regraded = [r["id"] for r in cf["regraded"]]
    deltas = sorted({k for r in cf["regraded"] for k in (r["request_delta"] or {})})
    graded = len(reused_graded_ids(rec))
    return [
        f"- **Grades reused**: {len(cf['cases'])} of the {len(rec['cases'])} case(s) are carried from record `{cf['record']}` "
        f"({graded} with a published grade, {len(cf['cases']) - graded} without a completed checker result; "
        f"run `{cf['run_id']}`, git `{(cf.get('git') or {}).get('sha')}`; evidence bytes in its artifact manifest `{cf['artifact_manifest']}`), "
        f"copied verbatim with their job ids and worker PDK stamps; the other {len(regraded)} case(s) ({', '.join(f'`{i}`' for i in regraded)}) "
        f"were targeted by this run ({n_submitted(cf)} submitted, {n_graded(cf)} completed a grade) on decks sha256-identical to that record's (original job(s) "
        f"{', '.join(f'`{r['original_job_id']}`' for r in cf['regraded'])}), the requests sent differing from its archived ones only in "
        f"{', '.join(f'`{k}`' for k in deltas) or 'nothing'}. The per-point verdicts and the event ordering below are recomputed over all "
        f"{len(rec['cases'])} case(s) by the unchanged rules.",
    ]


def waveform_export_lines(rec: dict) -> list[str]:
    """The waveform-export disclosure: which cases' waveforms carried only the deck's saved set.

    A case whose worker echoed ``waveform_vectors`` was exported as a subset; ``export_vectors``
    names one only when it covers every vector the grading reads.  Nothing to say for a record
    whose every waveform carried every vector.
    """
    echoed = [c for c in rec["cases"] if c.get("waveform_vectors")]
    if not echoed:
        return []
    with_wave = [c for c in rec["cases"] if c.get("check") is not None or c.get("waveform_vectors")]
    sizes = "/".join(str(n) for n in sorted({len(c["waveform_vectors"]) for c in echoed}))
    names = ", ".join(f"`{c['id']}`" for c in echoed)
    rest = len(with_wave) - len(echoed)
    return [
        f"- **Waveform export**: `options.waveform_vectors` limited the waveform of {len(echoed)} of the {len(rec['cases'])} case(s) "
        f"({names}) to its deck's own `.save` set ({sizes} vectors, echoed by the worker), which is every "
        f"vector the grading reads ({len(GRADING_VECTORS)}: `ramp_checker.analyze`'s CORE and PHYS_NODES and end values, the stored trace, "
        "the first-violation and timeline nodes); the run, its resident saved set and its measurements are unchanged, "
        "and the physicality rule sees exactly the nodes it saw in the unfiltered waveforms. "
        + (f"The other {rest} case(s)' waveforms carried every vector of the plot." if rest else ""),
    ]


def _delta_value(key: str, value) -> str:
    """One side of a request delta as the Markdown states it: absent, a vector count, or the value."""
    if value is None:
        return "absent"
    if key == EXPORT_KEY:
        return f"{len(value)} vectors"
    return repr(value)[:60]


def grade_provenance_lines(rec: dict) -> list[str]:
    """The per-case section a record that carries grades forward renders: who graded what, on which job."""
    cf = rec.get("reuse")
    if not cf:
        return []
    by_id = {c["id"]: c for c in rec["cases"]}
    done = reused_graded_ids(rec)
    L = ["## Grade provenance (this run's re-grades beside the record it reuses)", "",
         f"- **This run** (`{rec['run_id']}`, git `{rec['git']['sha']}`) re-graded {n_graded(cf)} of the {len(cf['regraded'])} case(s) it targeted ({n_submitted(cf)} submitted):"]
    for r in cf["regraded"]:
        c = by_id[r["id"]]
        delta = "; ".join(f"`{k}`: {_delta_value(k, was)} -> {_delta_value(k, now)}"
                          for k, (was, now) in sorted((r["request_delta"] or {}).items())) or "identical"
        if r["request_delta"] is None:
            delta = "unavailable (no request was sent)"
        L.append(f"  - `{r['id']}`: {'' if r.get('graded', True) else 'NOT GRADED (' + str(r.get('outcome')) + '); '}job `{c.get('job_id')}` ({c.get('state')}), deck sha256 `{r['deck_sha256'][:16]}`... identical to the one "
                 f"`{cf['record']}` froze for it; original job `{r['original_job_id']}` ({r['original_outcome']}); "
                 f"request vs that record's archived one: {delta}")
    L += [f"- **Reused verbatim** from `{cf['record']}` (run `{cf['run_id']}`, git `{(cf.get('git') or {}).get('sha')}`): "
          f"{len(cf['cases'])} case(s), {', '.join(f'`{i}`' for i in cf['cases'])}. Of these, {len(done)} carry a completed grade"
          + (f" ({', '.join(f'`{i}`' for i in done)}), whose `.klt-report.json`, `.log` and `.trace.csv.gz` are that record's evidence bytes" if done else "")
          + f", under its artifact manifest `{cf['artifact_manifest']}`; the other {len(cf['cases']) - len(done)} have no checker result and carry only the evidence that manifest holds for them.", ""]
    return L


def fleet_pdk_line(pdk: dict) -> str:
    """The fleet half of the PDK header line.

    A saved record that predates the worker-stamp fields (`fleet_pdk`, `fleet_matches_pin`,
    and the two coverage counts) carries no observation of the runners' PDK, so the shared
    sentence cannot be built from it; say so rather than raising, because a renderer change
    must not retroactively break a committed record.  When the fields are present the
    shared sentence, and with it the fleet-pin comparison, is rendered unchanged.
    """
    if not all(k in pdk for k in ("fleet_pdk", "fleet_matches_pin", "fleet_pdk_jobs", "fleet_pdk_reporting")):
        return ("the worker-side PDK is unobserved: this record carries no fleet PDK stamp and no fleet-pin comparison "
                "(it predates those fields), and has no evidence on the runner's model library itself")
    return sim_common.fleet_pdk_sentence(pdk, "this record has no evidence on the runner's model library itself", mid_sentence=True)


def render_md(rec):
    cf = rec.get("reuse")
    reused = set(cf["cases"]) if cf else None
    # a record that reuses another's grades marks each row with who graded it; a plain record keeps its table
    by = (" graded by |", "---|") if cf else ("", "")
    def _by(r):
        if r["id"] in reused:
            return "reused from `" + cf["record"] + "`"
        g = next((x for x in cf["regraded"] if x["id"] == r["id"]), {})
        return "this run" if g.get("graded", True) else ("this run (not submitted)" if not g.get("submitted", True) else "this run (not graded)")
    who = (lambda r: f" {_by(r)} |") if cf else (lambda r: "")
    L = [f"# Record {rec['record_id']}", "",
         f"- **Record ID**: {rec['record_id']}",
         f"- **Experiment**: `supply-ramp-top` -- re-assertion diagnosis (issue #142); cites source record `{rec['cites']}`",
         "- **Claim**: " + rec["claim"],
         *netlist_provenance_lines(rec),
         *waveform_export_lines(rec),
         f"- **PDK**: client-resolved sky130A @ open_pdks `{rec['pdk']['installed_commit']}` (matches pin: {rec['pdk']['matches_pin']}) -- this is the submitting client's own install, not a worker observation; "
         + fleet_pdk_line(rec["pdk"]),
         f"- **Tools**: klt client `{rec['tools']['klt_client']}`; fleet runner klt `{rec['tools']['fleet_runner_klt']}`, `{rec['tools']['fleet_ngspice']}`; backend batch (explicit `--backend batch`; `KLT_SIM_BACKEND={rec['tools']['klt_sim_backend_env']}`)",
         f"- **Repo state**: `{rec['git']['sha']}` on `{rec['git']['branch']}` ({'DIRTY' if rec['git']['dirty'] else 'clean working tree'}); run id `{rec['run_id']}`",
         "- **Statistical convention**: N/A (diagnostic cases, not a distribution claim)",
         "- **Status**: EXPLORATORY. No ratified ramp envelope exists (DR-003 Sec8); nothing here is a spec claim, no gf180 numeric limit is used, `spec/` and circuit geometry are untouched.", "",
         "## Matrix (all declared cases, none dropped)", "",
         "| case | role | point | rate (V/s) | variant | outcome | job id | state |" + by[0], "|---|---|---|---|---|---|---|---|" + by[1]]
    for r in rec["cases"]:
        L.append(f"| {r['id']} | {r['role']} | {r['point']} | {r['rate']:g} | {r['variant']} | {str(r['outcome'])[:90]} | {r.get('job_id')} | {r.get('state')} |" + who(r))
    L += ["", "Variants:", ""]
    for k, v in rec["variants"].items():
        L.append(f"- `{k}`: {v['description']}")
    L += [""] + grade_provenance_lines(rec)
    L += ["## Per-case grading (full-resolution waveforms)", "",
          "| case | physical | resolved | n_rel | n_re | t_rel (ms) | POR_RAW rises/falls | IBIAS step (mV) | settled isup (A) | first nonphys. node (t ms) | first isup<0 (ms) | stored trace agrees |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rec["cases"]:
        c = r.get("check")
        if not c or "resetn" not in c:
            L.append(f"| {r['id']} | - | - | - | - | - | - | - | - | - | - | - |")
            continue
        tl = r["timeline"]
        viol = tl["viol"]
        fv = min(viol.items(), key=lambda kv: kv[1]["t_s"]) if viol else None
        L.append(
            f"| {r['id']} | {'ok' if c['physical']['ok'] else 'NONPHYSICAL'} | {'yes' if c['resolution_ok'] and c['ramp_ok'] else 'NO'} | {c['resetn']['n_release']} | {c['resetn']['n_reassert']} | "
            f"{fmt(c['resetn']['t_release_s'] and c['resetn']['t_release_s'] * 1e3)} | {c['por_raw']['n_rise']}/{c['por_raw']['n_fall']} | "
            f"{fmt(c['ibias']['release_step_v'] and c['ibias']['release_step_v'] * 1e3, '.3g')} | {c['physical']['isup_end_a']:.3g} | "
            f"{(fv[0] + ' @ ' + format(fv[1]['t_s'] * 1e3, '.4g')) if fv else '-'} | {fmt(tl['first_negative_isup_s'] and tl['first_negative_isup_s'] * 1e3)} | {c['stored_trace']['agrees_with_full_resolution']} |")
    L += ["", "## Event order around RESETn transitions (measured from the trace)", "",
          "Each line is a V_MID crossing (0.5 x final supply) of the listed internal node within +-200 us of a RESETn release / re-assert, in time order. Only listed, measured orderings are claimed; any mechanism beyond them is UNVERIFIED."]
    for r in rec["cases"]:
        c = r.get("check")
        if not c or "resetn" not in c or not r["timeline"]["anchors"]:
            continue
        ref = r["id"] in rec.get("reference_physical_cases", [])
        if not (c["resetn"]["n_reassert"] or c["resetn"]["n_release"] > 1) and r["role"] != "exact" and not ref:
            continue
        L += ["", f"### {r['id']}"]
        for a in r["timeline"]["anchors"]:
            L.append(f"- **{a['kind']}** at {a['t_s'] * 1e3:.5g} ms; IBIAS (V) at t{{-200,-20,0,+20,+200}} us = " + ", ".join(f"{v:.4g}" for v in a["ibias_v"].values()))
            for e in a["events_pm_200us"]:
                L.append(f"  - {e['t_s'] * 1e3:.6g} ms  {e['node']}  {e['event']}")
        viol = r["timeline"]["viol"]
        if viol:
            L.append("- first out-of-window sample per node: " + "; ".join(f"{k} @ {v['t_s'] * 1e3:.4g} ms ({v['v']:.3g} V)" for k, v in sorted(viol.items(), key=lambda kv: kv[1]["t_s"])))
    L += ["", "## Per-point verdicts", ""]
    if rec.get("post_hoc_note"):
        L += ["**Disclosure (matrix extension)**: " + rec["post_hoc_note"], ""]
    for pname, v in rec["verdicts"].items():
        L += [f"### {pname}: **{v['verdict']}**", "", v["basis"], ""]
        for line in v.get("ordering_summary", []):
            L.append("- " + line)
        L.append("")
    L += ["Mechanism statement (UNVERIFIED beyond the measured orderings above): the traces show WHEN the out-of-window state appears relative to the release; they do not by themselves prove which element of the RESETn -> temp_core.EN -> IBIAS path is responsible, and no per-device current attribution was done.", ""]
    L += ["Verdict rules (issue #142, applied mechanically by `run_reassert_diagnosis.py`):", "",
          "- `physical design-level re-assertion`: a re-assertion (or repeated release / runt) on a run that passes both the physicality guard and the resolution guard.",
          f"- `solver/nonphysical artifact`: re-assertion appears only on nonphysical run(s); at least two physical+resolved exact-rate runs show one clean release agreeing within {REL_SPREAD_TOL:.0%}; no physical+resolved run in the point's matrix (adjacent rates included) re-asserts.",
          "- `unresolved`: anything else.", ""]
    L += ["## Absent coverage (stated, not hidden)"]
    for a in rec["absent_coverage"]:
        L.append(f"- {a}")
    L += [""] + sim_common.record_footer_lines(
        rec, "sim/supply-ramp-top/run_reassert_diagnosis.py")
    return "\n".join(L)


def cmd_record(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    meta = json.loads((run_dir / "run.json").read_text())
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    git_info = cr.git_state()
    if git_info["dirty"]:
        raise SystemExit("working tree is dirty: commit the driver/manifest before recording")
    now = datetime.now(timezone.utc)
    src = source_record(man)
    if saved_source_record(meta) != src:
        raise SystemExit(f"this run diagnosed the re-assertions of record {saved_source_record(meta)}, but experiment.json now names {src}: restore the manifest this run was submitted under")
    snap = meta.get("netlist_snapshot")
    record_id = f"{now:%Y%m%d-%H%M%S}-{git_info['sha']}-reassert-diagnosis"
    rec_dir = HERE / "records"
    corners_dir = evidence_store.stage_dir_for(SLUG, record_id)  # git-ignored scratch; stored below
    snap_dir = HERE / "netlist-snapshots" / record_id
    sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", corners_dir, snap_dir,
                                evidence_store.manifest_path(SLUG, record_id)))
    planned = build_matrix(man)
    ids_declared = declared_ids(meta)
    if ids_declared is not None and not ids_declared:
        raise SystemExit("refusing to record: the run declared no cases (an empty saved selection is not the whole matrix)")
    declared_gone = undeclared_cases(ids_declared or [], man)
    if declared_gone:
        raise SystemExit(f"refusing to record: the run declared case(s) the manifest no longer builds: {declared_gone}; restore the manifest this run was submitted under")
    # The cases this run saved at submission are the experiment: a case added to the manifest
    # since, or left out by --only, is planned coverage, not part of this run's grading.
    saved_ids = set(ids_declared) if ids_declared is not None else None
    matrix = [c for c in planned if saved_ids is None or c["id"] in saved_ids]
    # Every case that left evidence (a report, a deck or a request) needs the complete verified
    # deck/request pair before anything is graded or written; only a case with none of them is
    # genuinely unsubmitted.
    incomplete = incomplete_cases(matrix, run_dir)
    if incomplete:
        raise SystemExit(f"refusing to record: case(s) with a report or a prepared input but no complete deck/request pair, nothing published: {incomplete}")
    # Roles decide which runs count as exact-rate evidence; they must be the submission-time ones.
    bad_roles = roles_mismatch(meta, matrix)
    if bad_roles:
        raise SystemExit(f"refusing to record: case roles differ from those the run was submitted under, nothing published: {bad_roles}")
    # The prepared deck and request must still be the bytes frozen at submission, in both modes.
    bad_disk = {}
    for c in matrix:
        why = disk_digest_mismatch(meta, c["id"], run_dir / c["id"])
        if why:
            bad_disk[c["id"]] = why
    if bad_disk:
        raise SystemExit(f"refusing to record: prepared inputs differ from the submission-time digests, nothing published: {bad_disk}")
    # The request names the corner the fleet ran; grading takes its supply from today's manifest,
    # so a prepared request that disagrees (either mode) must refuse rather than publish at the
    # wrong voltage. The request's waveform export subset is read off the prepared deck, which the
    # digest check above already tied to the submission, so the request does not depend on the
    # deck source and this holds live-build too.
    bad_req = {}
    for c in matrix:
        if (run_dir / c["id"] / "request.json").is_file():
            why = prepared_mismatch(run_dir / c["id"], None, prepared_request_for(man, c, run_dir / c["id"]))
            if why:
                bad_req[c["id"]] = why
    if bad_req:
        raise SystemExit(f"refusing to record: prepared requests disagree with the manifest's corner and settings, nothing published: {bad_req}")
    # The solver settings live only in the deck, so the request check above cannot see them; verify
    # them in the submitted deck in both modes (the frozen-snapshot check below is stricter still).
    bad_opts = {}
    for c in matrix:
        nl = run_dir / c["id"] / "netlist.spice"
        if nl.is_file():
            # A run saved before input digests cannot be hashed; the deck must still be this case's own.
            why = deck_identity_mismatch(nl.read_text(), c) or deck_options_mismatch(nl.read_text(), man, c)
            if why:
                bad_opts[c["id"]] = why
    if bad_opts:
        raise SystemExit(f"refusing to record: prepared decks disagree with the manifest's solver options, nothing published: {bad_opts}")
    # A fleet report names the deck it simulated; it must be the deck archived beside it, in both modes
    # and for runs saved before input digests alike (the case-id/rate check above cannot see a circuit swap).
    bad_rep = {c["id"]: why for c in matrix if (why := sim_common.report_deck_mismatch(run_dir / c["id"]))}
    if bad_rep:
        raise SystemExit(f"refusing to record: fleet reports do not match the prepared decks, nothing published: {bad_rep}")
    if snap:
        pts = man["reassert_diagnosis"]["points"]
        decks = {c["id"]: netlist_for(None, man, c, frozen_base(src, c["rate"], pts[c["point"]]["rate_v_per_s"]))
                 for c in matrix if (run_dir / c["id"] / "netlist.spice").is_file()}
        bad = {cid: why for cid, deck in decks.items() if (why := prepared_deck_mismatch(run_dir / cid, deck))}
        if bad:
            raise SystemExit(f"refusing to record: prepared inputs disagree with the frozen snapshot plus the declared additions, nothing published: {bad}")
    run_cases = [load_case(c, run_dir, man, corners_dir, True) for c in matrix]
    # A record that reuses a predecessor's grades covers the whole planned matrix: this run's own
    # re-grades beside the predecessor's other cases, as published.
    cf = reused = None
    if args.reuse:
        requests = {c["id"]: prepared_request_for(man, c, run_dir / c["id"]) for c in matrix}
        cf, reused = reuse_plan(committed_record(args.reuse), meta, planned, requests, src, snap, man, run_cases)
    cases = combine_cases(planned, reused, run_cases) if cf else run_cases
    archived = None
    if snap:
        archived = {
            "snapshot": snap["snapshot_dir"], "snapshot_record": snap["snapshot_record"],
            "decks_prepared": len(decks), "planned_cases": len(planned),
            "attempts_evidenced": sum(1 for c in run_cases if not str(c.get("outcome")).startswith(sim_common.NOT_SUBMITTED)),
            "cases_measured": sum(1 for c in run_cases if c.get("check") and "resetn" in c["check"]),
            "spliced_decks_match_frozen_base": all(
                hashlib.sha256(deck.encode()).hexdigest() == sim_common.file_sha256(run_dir / cid / "netlist.spice")
                for cid, deck in decks.items()),
        }
    snap_dir.mkdir(parents=True, exist_ok=True)
    corners_dir.mkdir(parents=True, exist_ok=True)
    for c in run_cases:  # only this run's own files: a reused case's bytes are its record's
        d = run_dir / c["id"]
        if (d / "netlist.spice").is_file():
            shutil.copyfile(d / "netlist.spice", snap_dir / f"{c['id']}.spice")
            shutil.copyfile(d / "request.json", snap_dir / f"{c['id']}.request.json")
        if (d / "report.json").is_file() and (d / "report.json").stat().st_size:  # a refused submit leaves klt's stdout empty
            (corners_dir / f"{c['id']}.klt-report.json").write_text(camp.scrub((d / "report.json").read_text(), run_dir))
    verdicts = {}
    for pname in man["reassert_diagnosis"]["points"]:
        runs = [c for c in cases if c["point"] == pname]
        v, basis, flags = verdict_for_point(runs)
        verdicts[pname] = {"verdict": v, "basis": basis, "per_case_flags": flags, "ordering_summary": ordering_summary(runs)}
    # This driver never invokes ngspice or xschem itself (see the module docstring), so it
    # records no host engine versions and no library path -- only what the fleet reported.
    pdk_d, tools_d = sim_common.record_pdk_tools(
        pdk, pin, meta, cases, cases,
        lib_file=None, root=None, host_tools=False, fleet_note=None, xschem_note=None,
    )
    tools_d["klt_sim_backend_env"] = meta.get("klt_sim_backend_env")
    # Compared with the pin by the one shared function, from every case that returned a report
    # (a case that never reached a worker has no `runner_pdk` and is not counted as a job).
    pdk_d.update(sim_common.fleet_pdk_fields((c.get("runner_pdk") for c in cases), pin))
    d = man["reassert_diagnosis"]
    claim = d["claim"] if snap else (
        "LIVE-BUILD EXPERIMENT: the decks were built from today's design export, NOT the source campaign's frozen decks, "
        "so the frozen-deck diagnosis described by the manifest claim below was not run. Manifest claim, for reference only: " + d["claim"])
    # A run whose every unit was refused stages no bytes: record it with null artifact
    # links rather than tripping the store's fail-closed empty-manifest refusal (the
    # convention run_glitch_campaign.py uses for a class with nothing graded).
    staged = corners_dir.is_dir() and any(p.is_file() for p in corners_dir.rglob("*"))
    art_manifest, art_summary = evidence_store.store_or_exit(SLUG, record_id, corners_dir) if staged else (None, None)
    links = {"manifest": "sim/supply-ramp-top/experiment.json", "driver": "sim/supply-ramp-top/run_reassert_diagnosis.py",
             "source_record": f"sim/supply-ramp-top/records/{src}.md",
             "netlist_snapshots": f"sim/supply-ramp-top/netlist-snapshots/{record_id}/",
             "archived_netlist": (archived or {}).get("snapshot"),
             "artifact_manifest": str(art_manifest.relative_to(camp.REPO_ROOT)) if art_manifest else None,
             "artifact_summary": str(art_summary.relative_to(camp.REPO_ROOT)) if art_summary else None,
             "json": f"sim/supply-ramp-top/records/{record_id}.json", "record": f"sim/supply-ramp-top/records/{record_id}.md"}
    if cf:
        links.update({"reused_record": cf["record_md"], "reused_json": cf["json"],
                      "reused_artifact_manifest": cf["artifact_manifest"],
                      "reused_netlist_snapshots": cf["netlist_snapshots"]})
    record = {
        "record_id": record_id, "run_id": args.run_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": args.author or cr.default_author(), "supersedes": args.supersedes, "cites": src,
        "claim": claim, "git": git_info,
        "archived_netlist": archived,
        **({"reuse": cf} if cf else {}),
        "pdk": pdk_d,
        "tools": tools_d,
        "run_meta": meta, "variants": d["variants"], "points": d["points"],
        "cases": cases, "verdicts": verdicts, "post_hoc_note": d.get("post_hoc_note"),
        "reference_physical_cases": [c["id"] for pname in d["points"] for c in [next((x for x in cases if x["point"] == pname and x["role"] == "solver" and x.get("check") and "resetn" in x["check"] and x["check"]["physical"]["ok"]), None)] if c],
        "absent_coverage": list(d["absent_coverage"]) + ungraded_coverage(cases),
        "links": links,
    }
    (rec_dir / f"{record_id}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=float) + "\n")
    (rec_dir / f"{record_id}.md").write_text(render_md(record))
    print(f"record {record_id}")
    if cf:
        print(f"  cases carried from {cf['record']}: {len(cf['cases'])} ({len(reused_graded_ids({'reuse': cf, 'cases': cases}))} with a completed grade); submitted here: {n_submitted(cf)}; re-graded here: {', '.join(r['id'] for r in cf['regraded'] if r.get('graded', True)) or 'none'}")
        for r in cf["regraded"]:
            if not r.get("graded", True):
                print(f"  {'re-submitted' if r.get('submitted', True) else 'never submitted'} but NOT graded: {r['id']} ({r['outcome']})")
    for k, v in verdicts.items():
        print(f"  {k}: {v['verdict']} -- {v['basis']}")
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("matrix")
    r = sub.add_parser("run")
    r.add_argument("--jobs", type=int, default=2)
    r.add_argument("--run-id")
    r.add_argument("--netlist-snapshot", metavar="RECORD-ID",
                   help="splice the diagnostic additions into the source campaign record's own frozen decks (netlist-snapshots/<id>/); this is the default, and must equal reassert_diagnosis.source_record")
    r.add_argument("--live-build", action="store_true",
                   help="build the decks from today's design export instead of the source record's frozen decks (the default); the record then discloses that its manifest claim does not describe this run")
    r.add_argument("--retry-failed", action="store_true")
    r.add_argument("--only", action="append")
    r.add_argument("--allow-dirty", action="store_true")
    sim_common.add_capacity_wait_arg(r)
    c = sub.add_parser("record")
    c.add_argument("--run-id", required=True)
    c.add_argument("--reuse", metavar="RECORD-ID",
                   help="take the grades of every case this run did not re-grade from this committed record's .json twin, "
                        "verbatim, so the record covers the whole planned matrix; the re-graded cases must go out on that "
                        "record's own frozen decks, their requests differing only in the waveform export")
    sim_common.add_record_args(c)
    a = ap.parse_args(argv)
    return {"matrix": cmd_matrix, "run": cmd_run, "record": cmd_record}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
