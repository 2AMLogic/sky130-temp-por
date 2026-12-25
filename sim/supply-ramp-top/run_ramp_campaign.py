#!/usr/bin/env python3
"""Driver for the assembled temp_por_top supply-ramp campaign (issue #98).

The rate x process x temperature x supply grid is expressed as ``klt sim``
requests (one request per ramp rate: process x supply x temperature are klt's
own corner axes) and goes to the Spot batch fleet; this script never launches
ngspice over the grid itself.  The ramp-rate axis stays local to this
experiment: it is a ``.param rate`` written into one generated netlist per
request, not an extension of sim/bin/corner-run.py.

Stages (each is a subcommand):

  run        build netlists + requests, submit them to the fleet (explicit
             ``--backend batch``), keep the raw outputs under sim/build/.
             ``--netlist-snapshot <record-id>`` replays that committed
             record's own frozen decks byte-for-byte instead (the like-for-like
             re-run of a superseded record whose circuit has since changed, so
             the open_pdks pin is the only variable); the record then needs
             ``--supersedes <that record-id>``.
  crosscheck one single-corner LOCAL probe (``--backend local``) compared with
             the fleet's result for the same point.
  record     grade every retrieved waveform with ramp_checker.py and write the
             append-only evidence: netlist snapshots, per-point logs, event-
             preserving traces, markdown + JSON record twins.
  selftest   run the transition checker on controlled waveforms (including a
             deliberate double release) and write a self-test record.
  endpoints  (issue #616, DR-013) ONE bounded, row-tagged klt request: the 20
              DR-003 endpoint combinations at the 100 kV/s primary rate on a
              live build of the as-drawn block, submitted to the fleet.
              ``endpoints-record`` grades it (klt's bounds beside the
              full-resolution checker) and preserves the citable envelope;
              ``endpoint-solver`` / ``endpoint-solver-record`` hold each
              suspect endpoint fixed under the re-assertion diagnosis's solver
              discriminators and assign the per-endpoint verdict.

A batch submit failure is reported in the record; there is no local fallback.
"""

from __future__ import annotations

import argparse
import difflib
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

import evidence_store  # noqa: E402
import ramp_checker as rc  # noqa: E402
import sim_common  # noqa: E402

cr = sim_common.load_corner_run()

SLUG = "supply-ramp-top"
MANIFEST = HERE / "experiment.json"
TB_SCH = HERE / "testbench" / "tb_temp_por_ramp.sch"
DUT_NETLIST = sim_common.DUT_NETLIST
BUILD = REPO_ROOT / "sim" / "build" / SLUG
HOLD_S = 15e-3
RATE_CEIL_SUPPLY = 3.63
TMAX_S = 5e-6
MODEL_LIB = sim_common.MODEL_LIB

say = sim_common.say
corner_id = sim_common.corner_id
fmt = sim_common.fmt
rate_tag = sim_common.rate_tag
scrub = functools.partial(sim_common.scrub, repo_root=REPO_ROOT)


def tstop_for(rate: float) -> float:
    return RATE_CEIL_SUPPLY / rate + HOLD_S


def all_rates(man: dict) -> list[tuple[float, float | None]]:
    """[(rate, primary_rate_or_None)] -- primaries first, each followed by its half-rate guard."""
    out = []
    factor = man["rates"]["half_rate_guard_factor"]
    for r in man["rates"]["primary_v_per_s"]:
        out.append((r, None))
        out.append((r * factor, r))
    return out


def quasi_static_params(man: dict) -> dict:
    """The grading inputs that live outside the fleet request: they decide a recorded grade."""
    q = man["grading"]["quasi_static"]
    return {"vdd_at_por_raw_rise_tolerance_v": q["vdd_at_por_raw_rise_tolerance_v"],
            "release_delay_ratio_band": list(q["release_delay_ratio_band"])}


def quasi_static_sentence(man: dict) -> str:
    """The tolerance sentence a record's `definitions` states; also what a replay compares."""
    q = man["grading"]["quasi_static"]
    return f"Tolerances: VDD@POR_RAW within {q['vdd_at_por_raw_rise_tolerance_v']} V; delay ratio in {q['release_delay_ratio_band']}."


def run_signature(man: dict) -> dict:
    """What a run freezes at submission about the matrix, corners and grading, checked again at retry and record."""
    c = man["corners"]
    return {"matrix": [[r, p] for r, p in all_rates(man)], "grading": quasi_static_params(man),
            "corners": {"process": list(c["process"]), "temperature_c": list(c["temperature_c"]), "supply_v": list(c["supply_v"])}}


def verify_prepared_requests(run_dir: Path, variants: list[str], man: dict, what: str) -> int:
    """Refuse when a prepared request.json is not what today's manifest builds (beyond the capacity wait).

    The prepared requests are the experiment actually submitted, so the published corner axes and
    point count are derived from them, never from the manifest alone.  Returns how many were checked.
    """
    checked = 0
    for v in variants:
        for r, _ in all_rates(man):
            rp = run_dir / v / rate_tag(r) / "request.json"
            if not rp.is_file():
                continue
            req = json.loads(rp.read_text())
            req.get("batch", {}).pop("capacity_wait_s", None)
            if req != build_request("netlist.spice", r, man, "batch", 0):
                raise SystemExit(f"{what}: prepared request {rp} differs from what the manifest builds (corners, window, measurements or timeouts changed since submission); refusing to publish or resume on a different experiment")
            checked += 1
    return checked


def submission_revision(saved: dict) -> str | None:
    """The commit a pre-signature run was submitted from: ``git.sha`` if recorded, else the run id's ``-<sha>`` suffix."""
    sha = (saved.get("git") or {}).get("sha")
    if not sha:
        m = re.search(r"-([0-9a-f]{7,40})$", str(saved.get("run_id", "")))
        sha = m.group(1) if m else None
    return sha


def recovered_signature(saved: dict) -> dict | None:
    """The signature a pre-signature live run froze, rebuilt from the manifest committed at its submission revision.

    Accepted only when the revision resolves, carries a readable manifest, and the run's saved
    ``work`` list is exactly that manifest's variants x rates for the saved variants (so the
    saved list establishes what was submitted).  Anything else returns None: the run is ambiguous.
    """
    rev = submission_revision(saved)
    blob = cr.committed_blob("sim/supply-ramp-top/experiment.json", rev) if rev else None
    if blob is None:
        return None
    try:
        old = json.loads(blob)
        sig = run_signature(old)
        want = [[v, r] for v in saved["variants"] for r, _ in all_rates(old)]
        if not saved.get("work") or [list(w) for w in saved["work"]] != want:
            return None
        if any(v not in old["variants"] for v in saved["variants"]):
            return None
    except (ValueError, KeyError, TypeError):
        return None
    return sig


def verify_run_signature(saved: dict, man: dict, what: str, run_dir: Path | None = None) -> None:
    """Refuse when the manifest's rate matrix, corners or grading changed since the run was submitted.

    A run saved before signatures existed is accepted only when its inputs can be re-established:
    it replayed a committed record (whose grading, matrix and decks ``load_replay`` checked against
    that predecessor) and every prepared request matches today's manifest.
    """
    sig = saved.get("signature")
    recovered = False
    if not sig and not saved.get("netlist_snapshot") and run_dir is not None:
        # A live run from before signatures existed: its submission revision and saved work
        # list can establish the experiment; anything less is ambiguous and refused below.
        sig = recovered_signature(saved)
        recovered = bool(sig)
    if not sig:
        replay = saved.get("netlist_snapshot")
        if not (replay and run_dir is not None):
            raise SystemExit(f"{what}: run.json carries no submission-time matrix/grading signature and no cited predecessor to reconstruct it from, so it cannot be checked against today's manifest; re-run it")
        fresh = load_replay(replay["source_record"], list(replay["decks"]), man)  # matrix + grading vs predecessor
        verify_saved_replay(replay, fresh)
        if not verify_prepared_requests(run_dir, list(replay["decks"]), man, what):
            raise SystemExit(f"{what}: no prepared request to verify a signature-less run against")
        return
    live = run_signature(man)
    for k in ("matrix", "grading", "corners"):
        if k in sig and sig[k] != live[k]:
            raise SystemExit(f"{what}: the manifest's {k} changed since the run was submitted (saved {sig.get(k)}, now {live[k]}); refusing to publish or resume on a different experiment")
    if recovered and not verify_prepared_requests(run_dir, list(saved["variants"]), man, what):
        raise SystemExit(f"{what}: no prepared request to verify a signature-less run against")


# --------------------------------------------------------------------------
# frozen-deck replay (--netlist-snapshot): the like-for-like re-run of one record
# --------------------------------------------------------------------------

TB_REL = "sim/supply-ramp-top/testbench/tb_temp_por_ramp.sch"
LIVE_DIFF_CAP = 12


def snapshot_dir_rel(source_id: str) -> str:
    return f"sim/supply-ramp-top/netlist-snapshots/{source_id}/"


def snapshot_deck_rel(source_id: str, variant: str, rate: float) -> str:
    return f"{snapshot_dir_rel(source_id)}{variant}_{rate_tag(rate)}.spice"


def deck_diff(frozen: str, live: str) -> dict:
    """What differs between the frozen deck and what the live driver would build today."""
    a, b = frozen.splitlines(), live.splitlines()
    changed = [ln for ln in difflib.unified_diff(a, b, "frozen", "live_build_today", n=0, lineterm="")
               if not ln.startswith(("---", "+++", "@@"))]
    return {"identical": a == b, "frozen_lines": len(a), "live_lines": len(b),
            "changed_lines": len(changed), "diff": changed[:LIVE_DIFF_CAP],
            "diff_truncated": len(changed) > LIVE_DIFF_CAP}


def load_replay(source_id: str, variants: list[str] | None, man: dict) -> dict:
    """The committed frozen decks and requests of ``source_id``, read from HEAD.

    ``variants`` is None for "the predecessor's own variant(s)" -- exactly what it ran.

    Every byte is read from the commit, never the working copy, and the working copy must
    still match it (the same rule ``corner-run.py --netlist-snapshot`` applies): a record
    cites the snapshot as archived evidence, so the deck run is the snapshot's committed
    bytes.  The predecessor's own record (also read from HEAD) must name this snapshot
    directory and this variant, so a replay cannot attribute a deck to a record that never
    ran it.  Each frozen request must equal what today's manifest builds minus the fleet
    capacity wait -- corners, analysis window, measurements and timeouts are the original
    inputs -- or the replay refuses: a drifted manifest is a human decision, not a default.
    """
    rec_rel = f"sim/supply-ramp-top/records/{source_id}.json"
    rec_blob = cr.committed_blob(rec_rel)
    if rec_blob is None:
        raise SystemExit(f"--netlist-snapshot: {rec_rel} is not committed at HEAD; only a committed record owns a snapshot")
    try:
        pred = json.loads(rec_blob)
        recorded_dir = pred["links"]["netlist_snapshots"]
        pred_variants = [pred["variant"]["name"]] if "variant" in pred else []
    except (ValueError, KeyError, TypeError):
        raise SystemExit(f"--netlist-snapshot: cannot read the snapshot link of record {source_id}") from None
    if recorded_dir.rstrip("/") != snapshot_dir_rel(source_id).rstrip("/"):
        raise SystemExit(f"--netlist-snapshot: record {source_id} names snapshot `{recorded_dir}`, not `{snapshot_dir_rel(source_id)}`")
    try:
        pred_grid = [(rate_tag(q["rate_v_per_s"]), rate_tag(q["primary_rate"]) if q.get("primary_rate") else None) for q in pred["requests"]]
        pred_matrix = [rate_tag(r) for r in pred["matrix"]["rates_v_per_s"]]
    except (KeyError, TypeError, ValueError):
        raise SystemExit(f"--netlist-snapshot: cannot read the rate matrix of record {source_id}") from None
    live_grid = [(rate_tag(r), rate_tag(p) if p else None) for r, p in all_rates(man)]
    if pred_grid != live_grid or pred_matrix != [t for t, _ in live_grid]:
        raise SystemExit(f"--netlist-snapshot: record {source_id} ran rates/half-rate guards {pred_grid}, but today's manifest declares {live_grid}; a like-for-like replay needs the full predecessor matrix, so a reduced or extended grid is refused")
    try:
        pred_qs = pred["definitions"]["quasi-static"]
    except (KeyError, TypeError):
        raise SystemExit(f"--netlist-snapshot: cannot read the grading definitions of record {source_id}") from None
    if not pred_qs.endswith(quasi_static_sentence(man)):
        raise SystemExit(f"--netlist-snapshot: record {source_id} was graded with `{pred_qs[pred_qs.rfind('Tolerances:'):]}`, but today's manifest grades with `{quasi_static_sentence(man)}`; a like-for-like replay uses the predecessor's grading parameters")
    if variants is None:
        variants = pred_variants
    for v in variants:
        if v not in pred_variants:
            raise SystemExit(f"--netlist-snapshot: record {source_id} is variant {pred_variants}, not `{v}`")
    decks = {}
    for v in variants:
        decks[v] = {}
        for rate, _ in all_rates(man):
            tag = rate_tag(rate)
            drel, rrel = snapshot_deck_rel(source_id, v, rate), snapshot_deck_rel(source_id, v, rate)[:-6] + ".request.json"
            blob = cr.committed_blob(drel)
            if blob is None:
                raise SystemExit(f"--netlist-snapshot: {drel} is not committed at HEAD")
            if (REPO_ROOT / drel).read_bytes() != blob:
                raise SystemExit(f"--netlist-snapshot: {drel} differs from its committed copy at HEAD; commit or discard the change")
            rblob = cr.committed_blob(rrel)
            if rblob is None:
                raise SystemExit(f"--netlist-snapshot: {rrel} is not committed at HEAD")
            frozen_req = json.loads(rblob)
            frozen_req.get("batch", {}).pop("capacity_wait_s", None)
            if frozen_req != build_request("netlist.spice", rate, man, "batch", 0):
                raise SystemExit(f"--netlist-snapshot: {rrel} differs from what the live manifest builds (beyond batch.capacity_wait_s); the original inputs drifted, so a like-for-like replay needs a decision")
            decks[v][tag] = {"path": drel, "request_path": rrel, "text": blob.decode(),
                             "sha256": sim_common.file_sha256(REPO_ROOT / drel)}
    return {"source_record": source_id, "snapshot_dir": snapshot_dir_rel(source_id), "decks": decks}


def retry_selection(saved: dict, variant_arg: list[str] | None, snapshot_arg: str | None) -> tuple[list[str], str | None]:
    """What a ``--retry-failed`` run must resubmit: the saved run's own variants and replay source.

    A retry never re-chooses the circuit: the saved ``run.json`` decides, and a command line that
    names a different snapshot or variant set is refused before anything is submitted.
    """
    saved_variants = list(saved["variants"])
    saved_snap = (saved.get("netlist_snapshot") or {}).get("source_record")
    if snapshot_arg and snapshot_arg != saved_snap:
        raise SystemExit(f"--retry-failed: the saved run {'replayed record ' + saved_snap if saved_snap else 'was a live build'}; --netlist-snapshot {snapshot_arg} would switch circuits")
    if variant_arg and sorted(set(variant_arg)) != sorted(saved_variants):
        raise SystemExit(f"--retry-failed: the saved run covered variants {saved_variants}; --variant {sorted(set(variant_arg))} would change the selection")
    return saved_variants, saved_snap


def verify_saved_replay(saved: dict, fresh: dict) -> None:
    """Refuse to resume a replay whose committed decks no longer hash as the saved run recorded."""
    for v, per_rate in saved["decks"].items():
        for tag, d in per_rate.items():
            f = fresh["decks"].get(v, {}).get(tag)
            if f is None or f["sha256"] != d["sha256"] or f["path"] != d["path"]:
                raise SystemExit(f"--retry-failed: frozen deck {d['path']} no longer matches the saved run (sha256 {d['sha256']}); refusing to resume a replay on different bytes")
    if sorted(fresh["decks"]) != sorted(saved["decks"]):
        raise SystemExit("--retry-failed: the replayed variant set differs from the saved run")


def describe_live_build(replay: dict, head: str, man: dict) -> dict:
    """Per deck: the XMN1 line actually in the frozen deck, and its difference from a live build."""
    for v, per_rate in replay["decks"].items():
        for tag, d in per_rate.items():
            rate = next(r for r, _ in all_rates(man) if rate_tag(r) == tag)
            d["xmn1"] = next((ln for ln in d["text"].splitlines() if ln.startswith("XMN1 ")), None)
            try:
                d["live_build"] = deck_diff(d["text"], build_netlist(head, man["variants"][v], rate))
            except SystemExit as err:
                d["live_build"] = {"identical": False, "live_build_error": str(err.code)}
    return replay


def replay_summary(d: dict) -> str:
    lb = d["live_build"]
    if lb.get("identical"):
        return "byte-identical to what the live driver builds today"
    if "live_build_error" in lb:
        return f"cannot be built live today ({lb['live_build_error']})"
    s = f"{lb['changed_lines']} line(s) differ from a live build today"
    return s + (": " + "; ".join(ln.strip() for ln in lb["diff"][:4]) if lb["diff"] else "") + (" ..." if lb.get("diff_truncated") or len(lb["diff"]) > 4 else "")


# --------------------------------------------------------------------------
# netlists and requests
# --------------------------------------------------------------------------


def tb_netlist_head(run_dir: Path, pdk) -> str:
    """Netlist the testbench schematic with xschem; keep only the testbench part.

    The DUT subcircuits come from the committed design/netlist/temp_por_top.spice
    export: host xschem leaves ``expr()`` device-parameter forms that ngspice
    cannot evaluate, which the committed export does not carry.  The versions in
    play are recorded per run in the record's ``tools`` block, never stated here.
    """
    return sim_common.netlist_tb_head(TB_SCH, run_dir / "tb", pdk)


def build_netlist(head: str, variant: dict, rate: float) -> str:
    dut = sim_common.load_dut_netlist(DUT_NETLIST)
    edit = variant.get("netlist_edit")
    if edit:
        if dut.count(edit["find"]) != 1:
            raise SystemExit(f"variant edit target not found exactly once: {edit['find']!r}")
        dut = dut.replace(edit["find"], edit["replace"])
    banner = (
        f"* {SLUG}: generated by sim/supply-ramp-top/run_ramp_campaign.py -- do not edit\n"
        f"* ramp rate (V/s): {rate:g}   variant edit: {'none' if not edit else edit['find'] + ' -> ' + edit['replace']}\n"
        f".param rate={rate:g}\n"
        "* ng_nomodcheck: same setting as sim/spiceinit; carried in the netlist because the\n"
        "* fleet runner ignores options.ngspice_init (see experiment.json ngspice_note)\n"
        + sim_common.NOMODCHECK_CONTROL
    )
    return banner + head + "\n" + dut


def build_request(netlist_name: str, rate: float, man: dict, backend: str, capacity_wait_s: float = 0) -> dict:
    tstop = tstop_for(rate)
    t_at = f"{(tstop - 0.1e-3):.9g}"
    c = man["corners"]
    return sim_common.base_request(
        netlist_name, backend,
        {
            "process": c["process"],
            "supply_v": {"vset": c["supply_v"]},
            "temperature_c": c["temperature_c"],
        },
        {"kind": "tran", "args": f"1u {tstop:.9g} 0 {TMAX_S:.3g}"},
        [
            {"name": "vdd_end", "spice": f".meas tran vdd_end FIND v(vdd) AT={t_at}", "unit": "V"},
            {"name": "resetn_end", "spice": f".meas tran resetn_end FIND v(resetn) AT={t_at}", "unit": "V"},
            {"name": "resetn_max", "spice": ".meas tran resetn_max MAX v(resetn)", "unit": "V"},
            {"name": "por_raw_max", "spice": ".meas tran por_raw_max MAX v(xdut.por_raw)", "unit": "V"},
            {"name": "ibias_end", "spice": f".meas tran ibias_end FIND v(xdut.ibias) AT={t_at}", "unit": "V"},
        ],
        1500, capacity_wait_s,
    )


def submit(variant_name: str, rate: float, head: str, man: dict, run_dir: Path, capacity_wait_s: float = 0, deck: str | None = None) -> dict:
    netlist = build_netlist(head, man["variants"][variant_name], rate) if deck is None else deck
    req = build_request("netlist.spice", rate, man, "batch", capacity_wait_s)
    points = len(man["corners"]["process"]) * 9  # 3 temperatures x 3 supplies per process
    return sim_common.submit_request(variant_name, rate, run_dir, netlist, req, "", points)


def cmd_run(args) -> int:
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    man = sim_common.load_manifest(MANIFEST)
    pdk = cr.resolve_pdk(cr.load_pin())
    git_info = cr.git_state()
    sim_common.refuse_unsubmittable(git_info, args.allow_dirty)
    run_id, run_dir, now = sim_common.open_run(
        BUILD, args.run_id, git_info["sha"], reuse="require" if args.retry_failed else None)
    saved = None
    sel_variants, snap = args.variant, args.netlist_snapshot
    if args.retry_failed:
        if not (run_dir / "run.json").is_file():
            raise SystemExit(f"--retry-failed: {run_dir / 'run.json'} is missing; nothing to resume")
        saved = json.loads((run_dir / "run.json").read_text())
        sel_variants, snap = retry_selection(saved, args.variant, args.netlist_snapshot)
        verify_run_signature(saved, man, "--retry-failed", run_dir)
    head = tb_netlist_head(run_dir, pdk) if not args.retry_failed else tb_netlist_head(run_dir / "retry", pdk)
    variants = sel_variants or list(man["variants"])
    replay = None
    if snap:
        if saved:
            fresh = load_replay(snap, sel_variants, man)
            verify_saved_replay(saved["netlist_snapshot"], fresh)
            # Submit the committed bytes just loaded, never the text cached in run.json: the
            # digest check above covers the file, not a separately stored copy of its text.
            replay = fresh
        else:
            replay = describe_live_build(load_replay(snap, sel_variants, man), head, man)
        variants = list(replay["decks"])
    work = [(v, r) for v in variants for r, _ in all_rates(man)]
    if saved and saved.get("work"):
        work = [(v, r) for v, r in saved["work"]]
    if args.retry_failed:
        work = [(v, r) for v, r in work if not sim_common.report_usable(run_dir / v / rate_tag(r) / "report.json")]
        say(f"retrying {len(work)} request(s) without a usable report, capacity_wait_s={args.wait_for_capacity}")
    meta = {
        "run_id": run_id,
        "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "variants": variants,
        "klt_client": sim_common.klt_version(),
        "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"),
        "work": [[v, r] for v, r in work],
        "signature": run_signature(man),
    }
    if replay:
        meta["netlist_snapshot"] = replay
    if not args.retry_failed:
        (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    say(f"run id {run_id}: {len(work)} requests ({len(variants)} variant(s) x {len(work) // len(variants)} rates)"
        + (f"; replaying the frozen decks of record {replay['source_record']}" if replay else ""))
    results = sim_common.fan_out(
        lambda vr: submit(vr[0], vr[1], head, man, run_dir, args.wait_for_capacity,
                          deck=replay["decks"][vr[0]][rate_tag(vr[1])]["text"] if replay else None), work, args.jobs)
    meta["submit_results" if not args.retry_failed else "retry_results"] = results
    if args.retry_failed:
        old = json.loads((run_dir / "run.json").read_text())
        old.setdefault("retries", []).append({"at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "capacity_wait_s": args.wait_for_capacity, "results": results})
        meta = old
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"raw outputs: {run_dir}")
    return 0


# --------------------------------------------------------------------------
# local cross-check (one corner, --backend local)
# --------------------------------------------------------------------------


def cmd_crosscheck(args) -> int:
    man = sim_common.load_manifest(MANIFEST)
    pdk = cr.resolve_pdk(cr.load_pin())
    run_dir = BUILD / args.run_id
    if not run_dir.exists():
        raise SystemExit(f"no such run: {run_dir}")
    variant = args.variant
    rate = 1e4
    meta = json.loads((run_dir / "run.json").read_text()) if (run_dir / "run.json").is_file() else {}
    replay = meta.get("netlist_snapshot")
    if replay:
        if variant not in replay["decks"]:
            raise SystemExit(f"this run replayed {sorted(replay['decks'])}; the probe variant `{variant}` is not among them")
        # The committed bytes, re-read and re-verified against the saved digest -- not the
        # text cached in run.json, which the digest does not cover.
        fresh = load_replay(replay["source_record"], [variant], man)
        verify_saved_replay({"decks": {variant: replay["decks"][variant]}}, fresh)
        netlist = fresh["decks"][variant][rate_tag(rate)]["text"]
        say(f"[crosscheck] the frozen deck of record {replay['source_record']} ({variant}, {rate_tag(rate)})")
    else:
        netlist = build_netlist(tb_netlist_head(run_dir / "xc", pdk), man["variants"][variant], rate)
    d = run_dir / "crosscheck"
    d.mkdir(exist_ok=True)
    (d / "netlist.spice").write_text(netlist)
    (d / "variant.txt").write_text(variant + "\n")
    req = build_request("netlist.spice", rate, man, "local")
    req["corners"] = {"process": ["tt"], "supply_v": {"vset": [3.3]}, "temperature_c": [27]}
    req["options"]["ngspice_init"] = sim_common.spiceinit_lines(SIM_DIR)
    (d / "request.json").write_text(json.dumps(req, indent=2) + "\n")
    say(f"[crosscheck] one local corner (tt/27C/3.30V, 10 kV/s, {variant}) on local ngspice")
    p = sim_common.run_local_probe(d)
    print(f"exit {p.returncode}")
    return 0


# --------------------------------------------------------------------------
# record
# --------------------------------------------------------------------------


def analyze_variant(variant: str, run_dir: Path, man: dict, corners_dir: Path, write: bool) -> dict:
    points, requests = [], []
    for rate, primary in all_rates(man):
        tag = rate_tag(rate)
        d = run_dir / variant / tag
        req_rec = {"rate_v_per_s": rate, "tag": tag, "primary_rate": primary, "tstop_s": tstop_for(rate)}
        attempts = sim_common.attempt_messages(d, run_dir, REPO_ROOT)
        if attempts:
            req_rec["failed_earlier_attempts"] = attempts
        rep, why = sim_common.load_request_report(d, run_dir, REPO_ROOT)
        if rep is None:
            req_rec["outcome"] = why
            requests.append(req_rec)
            continue
        req_rec.update(sim_common.fleet_job_fields(rep))
        # Both PDK values this job's report carries, each under a key that says whose it
        # is: the stamp of the machine that RAN the corners (`sim_common.runner_pdk()`,
        # the repo's one reader of it) and, separately, the PDK the submitting CLIENT
        # resolved for itself.  This runner used to collect only the client's value, as
        # `fleet_pdk_report` (issue #328).  Only a request that reached the fleet carries
        # either key, so one that never ran is not counted as a job reporting no stamp.
        req_rec["runner_pdk"] = sim_common.runner_pdk(rep)
        req_rec["client_pdk_report"] = (rep.get("provenance") or {}).get("pdk") or {}
        requests.append(req_rec)
        for c in rep.get("corners", []):
            proc = c["process"]
            vf = c["supply_v"]["vset"]
            temp = c["temperature_c"]
            cid = corner_id(proc, temp, vf)
            art = c.get("artifacts") or {}
            wave_path = Path(art["waveform"]) if art.get("waveform") else None
            log_text = Path(art["log"]).read_text() if art.get("log") and Path(art["log"]).is_file() else ""
            pt = {
                "id": cid,
                "variant": variant,
                "rate_v_per_s": rate,
                "rate_tag": tag,
                "primary_rate": primary,
                "process": proc,
                "temperature_c": temp,
                "supply_v": vf,
                "klt_status": c.get("status"),
                "runtime_s": c.get("runtime_s"),
                "ngspice": sim_common.fleet_ngspice(log_text),
                "measurements": {m["name"]: m.get("value") for m in c.get("measurements", [])},
                "diagnostics": [{"severity": dg.get("severity"), "code": dg.get("code"), "message": scrub(dg.get("message", ""), run_dir)[:400]} for dg in c.get("diagnostics", [])],
            }
            res = None
            if wave_path is not None and wave_path.is_file():
                wave = rc.load_wave(wave_path)
                res = rc.analyze(wave, vf, rate)
                if "resetn" in res:
                    rows = rc.compress(wave)
                    res["stored_trace"] = rc.stored_trace_summary(rows, vf, res)
                    if write:
                        rc.write_trace(corners_dir / tag / f"{cid}.trace.csv.gz", rows)
            if res is None:
                pt["outcome"] = "ERROR"
                pt["error_class"] = sim_common.classify_error(c, log_text)
                pt["check"] = None
            else:
                pt["outcome"] = res["verdict"]
                pt["check"] = res
            if write:
                header = [
                    f"# point: {SLUG} {variant} {tag} {cid}",
                    f"# process={proc} temp={cr.fmt_temp(temp)}C final_supply={vf:.2f}V rate={rate:g} V/s tstop={tstop_for(rate):.6g}s",
                    f"# klt status: {c.get('status')}   runtime on runner: {c.get('runtime_s')} s   outcome: {pt['outcome']}",
                ]
                (corners_dir / tag).mkdir(parents=True, exist_ok=True)
                (corners_dir / tag / f"{cid}.log").write_text(sim_common.point_log(c, header, run_dir, REPO_ROOT))
            points.append(pt)
    return {"points": points, "requests": requests}


def grade_pairs(points: list[dict], man: dict) -> list[dict]:
    q = man["grading"]["quasi_static"]
    lo, hi = q["release_delay_ratio_band"]
    tol = q["vdd_at_por_raw_rise_tolerance_v"]
    by = {(p["rate_v_per_s"], p["id"]): p for p in points}
    pairs = []
    for p in points:
        if p["primary_rate"] is not None:
            continue
        half = by.get((p["rate_v_per_s"] * man["rates"]["half_rate_guard_factor"], p["id"]))
        rec = {"id": p["id"], "rate_v_per_s": p["rate_v_per_s"], "half_rate_v_per_s": p["rate_v_per_s"] * man["rates"]["half_rate_guard_factor"]}
        a, b = p.get("check"), (half or {}).get("check")
        if not a or not b or "resetn" not in a or "resetn" not in b:
            rec.update(grade="n/a (a segment has no waveform)", por_raw_vdd_grade="n/a", delay_grade="n/a")
            pairs.append(rec)
            continue
        ra, rb = a["por_raw"], b["por_raw"]
        if ra["t_rise_mid_s"] is None or rb["t_rise_mid_s"] is None:
            rec["por_raw_vdd_grade"] = "n/a (POR_RAW never rose in a segment)"
        elif ra["rise_after_ramp_end_censored"] or rb["rise_after_ramp_end_censored"]:
            rec["por_raw_vdd_grade"] = "censored (POR_RAW rose after the ramp ended in a segment: no VDD threshold measured)"
            rec["vdd_at_rise_full_v"], rec["vdd_at_rise_half_v"] = ra["vdd_at_rise_v"], rb["vdd_at_rise_v"]
        elif not (ra["vdd_at_rise_resolved"] and rb["vdd_at_rise_resolved"]):
            rec["por_raw_vdd_grade"] = "unresolved (too few ramp samples to interpolate the crossing)"
            rec["vdd_at_rise_full_v"], rec["vdd_at_rise_half_v"] = ra["vdd_at_rise_v"], rb["vdd_at_rise_v"]
        else:
            dv = ra["vdd_at_rise_v"] - rb["vdd_at_rise_v"]
            rec["vdd_at_rise_full_v"], rec["vdd_at_rise_half_v"], rec["vdd_at_rise_delta_v"] = ra["vdd_at_rise_v"], rb["vdd_at_rise_v"], dv
            rec["por_raw_vdd_grade"] = "consistent" if abs(dv) <= tol else "rate-dependent"
        da, db = a["release_delay_s"], b["release_delay_s"]
        if da is None or db is None or db == 0:
            rec["delay_grade"] = "n/a (a segment has no release)"
        else:
            ratio = da / db
            rec["release_delay_full_s"], rec["release_delay_half_s"], rec["release_delay_ratio"] = da, db, ratio
            rec["delay_grade"] = "consistent" if lo <= ratio <= hi else "rate-dependent"
        rec["grade"] = rec["por_raw_vdd_grade"] if not rec["por_raw_vdd_grade"].startswith("consistent") else rec["delay_grade"]
        pairs.append(rec)
    return pairs


def summarize(points: list[dict]) -> dict:
    out: dict = {}
    for p in points:
        s = out.setdefault(p["rate_tag"], {"rate_v_per_s": p["rate_v_per_s"], "n": 0, "outcome": {}, "transition_verdict": {}, "fail_codes": {}, "nonphysical": 0})
        s["n"] += 1
        s["outcome"][p["outcome"]] = s["outcome"].get(p["outcome"], 0) + 1
        if p["outcome"] == "ERROR":
            k = p.get("error_class", "error")
            s["fail_codes"][k] = s["fail_codes"].get(k, 0) + 1
            continue
        chk = p["check"]
        if "transition_verdict" not in chk:
            continue
        s["transition_verdict"][chk["transition_verdict"]] = s["transition_verdict"].get(chk["transition_verdict"], 0) + 1
        for code in chk["fail_codes"]:
            s["fail_codes"][code] = s["fail_codes"].get(code, 0) + 1
        if not chk["physical"]["ok"]:
            s["nonphysical"] += 1
    return out


def reports_returned(requests: list[dict]) -> tuple[int, int]:
    """(requests that returned a fleet report, all requests), from the per-request evidence.

    Only a request that reached the fleet and came back carries `runner_pdk` (see
    `analyze_variant`); a refused or capacity-rejected one carries only its outcome.  Tool
    versions are NOT evidence of this: either can be unobserved on a request that reported.
    """
    return sum(1 for r in requests if "runner_pdk" in r), len(requests)


def replay_netlist_lines(rec: dict) -> list[str]:
    """The provenance lines of a frozen-deck replay: what ran, and how it differs from a live build."""
    rp = rec.get("archived_netlist_replay")
    if not rp:
        return []
    ar = rec["experiment"]["archived_netlist"]
    decks = rp["decks"]
    tags = list(decks)
    if all(d["live_build"].get("identical") for d in decks.values()):
        vs_live = f"all {len(tags)} decks byte-identical to what the live driver builds today"
    elif all("live_build_error" in d["live_build"] for d in decks.values()):
        vs_live = "none can be built live today (" + decks[tags[0]]["live_build"]["live_build_error"] + ")"
    else:
        vs_live = "; ".join(f"{t}: {replay_summary(d)}" for t, d in decks.items())
    t = rec["tools"]
    n_rep, n_req = reports_returned(rec.get("requests") or [])
    klt, ngs = t.get("fleet_runner_klt", "unknown"), t.get("fleet_ngspice", "unknown")
    if n_rep == 0:
        toolchain_clause = "no request returned a report, so the runner toolchain was not observed and this record does not state whether it differs from the predecessor's"
    elif "unknown" not in (klt, ngs):
        toolchain_clause = "the open_pdks pin is NOT the only variable: the runner toolchain may also differ (see **Fleet runner** below for this record's klt/ngspice against the predecessor's)"
    else:
        seen = [f"klt {klt}" if klt != "unknown" else "klt not observed", f"ngspice {ngs}" if ngs != "unknown" else "ngspice not observed"]
        toolchain_clause = f"the runner toolchain was observed only in part ({'; '.join(seen)}), so this record does not state whether it differs from the predecessor's"
    return [
        f"- **Netlist source**: archived netlist snapshot `{ar['snapshot']}` -- the superseded record `{ar['snapshot_record']}`'s own frozen decks (circuit revision as committed then), resubmitted byte-for-byte; the deck bytes are therefore unchanged vs the predecessor, but {toolchain_clause}. The live testbench `{ar['live_testbench_not_netlisted']}` and live DUT export `{ar['live_dut_not_spliced']}` are compared against (\"vs a live build today\") but are not what was submitted to the fleet",
        f"- **Deck submitted** ({n_rep} of {n_req} request(s) returned a report; execution is confirmed only for those): `{decks[tags[0]]['xmn1']}`; the deck submitted for every request matches its snapshot bytes: {rp['replayed_decks_match_snapshot']}; vs a live build today: {vs_live}",
    ]


def render_md(rec: dict) -> str:
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], rec["experiment"]["slug"], rec["experiment"]["title"])
    L.append(f"- **Claim**: {rec['experiment']['claim']}")
    if rec.get("archived_netlist_replay"):
        rp0 = rec["archived_netlist_replay"]["decks"]
        L.append(f"- **Variant**: `{rec['variant']['name']}` -- live-manifest description (NOT derived from the archived deck): {rec['variant']['description']}; the archived deck submitted carries `{next(iter(rp0.values()))['xmn1']}`")
    else:
        L.append(f"- **Variant**: `{rec['variant']['name']}` -- {rec['variant']['description']}")
    L.append(f"- **Netlist provenance**: {rec['experiment']['provenance']} (`{rec['experiment']['provenance_source']}`)")
    L += replay_netlist_lines(rec)
    L += sim_common.render_pdk_tools_repo_state(rec)
    t = rec["tools"]
    L.append(f"- **Fleet runner**: klt `{t['fleet_runner_klt']}` / `{t['fleet_ngspice']}` (client klt `{t['klt_client']}`); {t['fleet_note']}")
    L.append(f"- **Host tool caveat**: {t['xschem_note']}")
    m = rec["matrix"]
    L.append("- **Corner matrix run**:")
    L.append(f"  - Process: {', '.join(m['process'])}  (PNP rides the same sections; no `ll`/`hh` resistor-skew cross product -- see Absent coverage)")
    L.append("  - Temperature: " + ", ".join(f"{cr.fmt_temp(x)} C" for x in m["temperature_c"]))
    L.append("  - Supply (final): " + ", ".join(f"{v:.2f} V" for v in m["supply_v"]))
    L.append("  - Ramp rates (V/s, EXPLORATORY): " + ", ".join(f"{r:g}" for r in m["rates_v_per_s"]) + "  (each primary paired with its half-rate guard)")
    if "n_points_returned" in m and "n_points_no_result" in m:
        L.append(f"  - {m['n_points']} point(s) declared; {m['n_points_returned']} returned a corner result ({m['n_points_with_waveform']} with a retrieved waveform, {m['n_points_error']} returned corner ERROR, listed below); {m['n_points_no_result']} have no returned result (their request was refused or returned no report -- a fleet gap, not a simulation error; see Per-request fleet submissions)")
    else:
        # Records written before the returned / no-result split carry only declared, waveform and
        # error counts, and that error count folded in points that returned nothing. Do not infer a
        # returned count from them: state what the record has and that the split is not recorded.
        L.append(f"  - {m['n_points']} point(s) declared; {m['n_points_with_waveform']} with a retrieved waveform, {m['n_points_error']} counted as ERROR (this record predates the returned / no-result split: the ERROR count includes points that returned no result, and how many returned a corner result is not recorded)")
    L.append("  - Full declared rate x PVT matrix; no subset.")
    L.append("- **Statistical convention**: N/A (corner-matrix check)")
    L.append("")
    L.append("## Measurement definitions (exploratory; none is a ratified bound)")
    for k, v in rec["definitions"].items():
        L.append(f"- **{k}**: {v}")
    L.append("")
    L.append("## Per-request fleet submissions")
    L.append("| rate (V/s) | tstop (ms) | outcome | job id | runner klt | state |")
    L.append("|---|---|---|---|---|---|")
    for r in rec["requests"]:
        L.append(f"| {r['rate_v_per_s']:g} | {r['tstop_s'] * 1e3:.4g} | {r.get('outcome')} | {r.get('job_id')} | {r.get('runner_klt_version')} | {r.get('state')} |")
    L.append("")
    L.append("## Result summary by rate")
    L.append("| rate (V/s) | points | outcomes | transition verdicts | failure codes / error classes | nonphysical-node points |")
    L.append("|---|---|---|---|---|---|")
    # the JSON twin is written with sorted keys, so order rates as the points were run, not as keyed
    tag_order = list(dict.fromkeys(p["rate_tag"] for p in rec["points"]))
    for tag in tag_order:
        s = rec["summary"][tag]
        L.append(f"| {s['rate_v_per_s']:g} | {s['n']} | {s['outcome']} | {s['transition_verdict']} | {s['fail_codes']} | {s['nonphysical']} |")
    L.append("")
    L.append("## Per-point results")
    L.append("Columns: transition verdict / overall; n_rel = RESETn releases (V_IH), n_re = re-asserts, t_rel = release time (V_IH crossing), VDD@raw = supply when POR_RAW crossed V_MID, delay = POR_RAW->RESETn (V_MID) delay, IBIAS step = IBIAS change across the release, swings = IBIAS reversals > 5 mV after POR_RAW rises.")
    for tag in tag_order:
        pts = [p for p in rec["points"] if p["rate_tag"] == tag]
        L.append("")
        L.append(f"### rate {pts[0]['rate_v_per_s']:g} V/s" + (f" (half-rate guard of {pts[0]['primary_rate']:g})" if pts[0]["primary_rate"] else ""))
        L.append("| point | outcome | transition | n_rel | n_re | t_rel (ms) | VDD@raw (V) | delay (ms) | IBIAS step (mV) | swings | physical | note |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for p in pts:
            c = p["check"]
            if not c or "resetn" not in c:
                L.append(f"| {p['id']} | {p['outcome']} | - | - | - | - | - | - | - | - | - | {p.get('error_class', '')} |")
                continue
            r, rw = c["resetn"], c["por_raw"]
            note = ",".join(c["fail_codes"]) or ",".join(c["unresolved_reasons"])
            vraw = fmt(rw["vdd_at_rise_v"], ".3f") + ("*" if rw["rise_after_ramp_end_censored"] else "")
            L.append(
                f"| {p['id']} | {p['outcome']} | {c['transition_verdict']} | {r['n_release']} | {r['n_reassert']} | {fmt(r['t_release_s'] and r['t_release_s'] * 1e3, '.4g')} | {vraw} | "
                f"{fmt(c['release_delay_s'] and c['release_delay_s'] * 1e3, '.4g')} | {fmt(c['ibias']['release_step_v'] and c['ibias']['release_step_v'] * 1e3, '.3g')} | {c['ibias']['swings_gt_5mV']} | {'ok' if c['physical']['ok'] else 'NONPHYSICAL'} | {note} |"
            )
    L.append("")
    L.append("`*` = POR_RAW rose after the ramp had ended (VDD at its final value): censored, not a VDD threshold.")
    L.append("")
    L.append("## Quasi-static (half-rate guard) grading")
    cnt = {}
    for pr in rec["pairs"]:
        k = (pr["rate_v_per_s"], pr["por_raw_vdd_grade"].split(" ")[0], pr["delay_grade"].split(" ")[0])
        cnt[k] = cnt.get(k, 0) + 1
    L.append("| primary rate (V/s) | VDD@POR_RAW grade | release-delay grade | points |")
    L.append("|---|---|---|---|")
    for (rate, g1, g2), n in sorted(cnt.items(), key=lambda kv: (-kv[0][0], kv[0][1], kv[0][2])):
        L.append(f"| {rate:g} | {g1} | {g2} | {n} |")
    L.append("")
    if rec.get("crosscheck"):
        x = rec["crosscheck"]
        L.append("## Local cross-check (single corner, `--backend local`)")
        L.append(x["text"])
        L.append("")
    L.append("## Absent coverage (stated, not hidden)")
    for a in rec["absent_coverage"]:
        L.append(f"- {a}")
    L.append("")
    if rec.get("follow_on"):
        L.append("## Measured follow-on recommendation")
        L.append(rec["follow_on"])
        L.append("")
    L += sim_common.record_footer_lines(rec, "sim/supply-ramp-top/run_ramp_campaign.py")
    return "\n".join(L)


def replay_xschem_note(n_reports: int, n_requests: int) -> str:
    ran = (f"{n_reports} of {n_requests} request(s) returned a report, so only those are known to have executed them"
           if n_reports else "no request returned a report, so whether any executed them is unconfirmed")
    return ("no DUT was spliced and no testbench netlisted for what was submitted to the fleet: it carried the archived frozen decks; " + ran + ". "
            "The live testbench was netlisted by host xschem only to compute the 'vs a live build today' comparison "
            "(host xschem leaves expr() parameters unevaluated); that live build was not submitted or executed.")


ABSENT = [
    "The orthogonal passive-skew (`ll`/`hh`) resistor/capacitor axis is NOT crossed with the ramp-rate axis: this first increment is not the complete spec/porting-plan.md Sec3.1 x Sec3.3 grid.",
    "Rates below 500 V/s and above 1 MV/s are not simulated; the primary rate set is exploratory and no numeric ramp envelope is claimed or ratified (DR-003 Sec8).",
    "Brownout / dip behavior (Sec3.4) and mismatch Monte Carlo statistics are separate follow-on scopes and are not exercised here.",
    "PTAT/CTAT are left open-circuit; the temp_core startup artifacts of issue #86 are not solved here -- any affected point shows up as a 'nonphysical' node, a klt diagnostic, or a missing result in the per-point tables.",
]


def cmd_record(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    meta = json.loads((run_dir / "run.json").read_text())
    replay = meta.get("netlist_snapshot")
    if replay and args.supersedes != replay["source_record"]:
        raise SystemExit(f"this run replayed the frozen decks of record {replay['source_record']}: record it with --supersedes {replay['source_record']} (append-only: the replay is that record's successor)")
    verify_run_signature(meta, man, "record", run_dir)
    variants = args.variant or meta["variants"]
    verify_prepared_requests(run_dir, variants, man, "record")
    # Every declared (variant, rate) must have been prepared by the run: a rate dropped from the
    # matrix between submission and recording is caught by the signature above, a missing request
    # here, so a record can never claim the full matrix over fewer inputs.
    missing = [f"{v}/{rate_tag(r)}" for v in variants for r, _ in all_rates(man)
               if not ((run_dir / v / rate_tag(r) / "netlist.spice").is_file() and (run_dir / v / rate_tag(r) / "request.json").is_file())]
    if missing:
        raise SystemExit(f"refusing to publish: no prepared deck/request for {missing}; the run did not cover the declared matrix")
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    git_info = cr.git_state()
    now = datetime.now(timezone.utc)
    follow = Path(args.follow_on_file).read_text().strip() if args.follow_on_file else ""
    xcp = run_dir / "crosscheck" / "report.json"
    out_ids = []
    for idx, variant in enumerate(variants):
        stamp = now if idx == 0 else datetime.now(timezone.utc)
        record_id = f"{stamp:%Y%m%d}-{stamp:%H%M%S}-{git_info['sha']}"
        if idx and record_id in out_ids:
            raise SystemExit("record id collision")
        rec_dir = HERE / "records"
        corners_dir = evidence_store.stage_dir_for(SLUG, record_id)  # git-ignored scratch; stored below
        snap_dir = HERE / "netlist-snapshots" / record_id
        sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", corners_dir, snap_dir, evidence_store.manifest_path(SLUG, record_id)))
        bad_rep = {f"{variant}/{rate_tag(r)}": why for r, _ in all_rates(man)
                   if (why := sim_common.report_deck_mismatch(run_dir / variant / rate_tag(r)))}
        if bad_rep:
            raise SystemExit(f"refusing to publish: fleet report(s) for {variant} do not match the prepared decks, nothing published: {bad_rep}")
        if replay:
            bad = [d["path"] for tag, d in replay["decks"][variant].items()
                   if not (run_dir / variant / tag / "netlist.spice").is_file()
                   or sim_common.file_sha256(run_dir / variant / tag / "netlist.spice") != d["sha256"]]
            if bad:
                raise SystemExit(f"refusing to publish: the deck(s) submitted for {variant} disagree with the frozen snapshot bytes: {bad}")
        res = analyze_variant(variant, run_dir, man, corners_dir, write=True)
        pts = res["points"]
        pairs = grade_pairs(pts, man)
        # What the machines that ran this variant reported about their own PDK install,
        # observed from their reports (`sim_common.runner_pdk()`), never the client's
        # resolution: the cross-check sentence below and the record's `pdk` block both
        # state this instead of the blanket literal they used to carry about the runner
        # never reporting one, which the runners have since made false (issue #328).
        # The pin goes in too, so `fleet_matches_pin` carries the three-state verdict and
        # the sentence states a comparison rather than declining to make one (#333).
        fleet_pdk = sim_common.fleet_pdk_fields((q.get("runner_pdk") for q in res["requests"]), pin)
        snap_dir.mkdir(parents=True, exist_ok=True)
        for rate, _ in all_rates(man):
            src = run_dir / variant / rate_tag(rate) / "netlist.spice"
            if src.is_file():
                shutil.copyfile(src, snap_dir / f"{variant}_{rate_tag(rate)}.spice")
                shutil.copyfile(run_dir / variant / rate_tag(rate) / "request.json", snap_dir / f"{variant}_{rate_tag(rate)}.request.json")
            rp = run_dir / variant / rate_tag(rate) / "report.json"
            if rp.is_file() and rp.stat().st_size:
                # a refused submit leaves klt's stdout empty (its diagnostic is klt.stderr, which
                # load_request_report() quotes as the request's outcome): nothing to stage
                (corners_dir / rate_tag(rate)).mkdir(parents=True, exist_ok=True)
                (corners_dir / rate_tag(rate) / "klt-report.json").write_text(scrub(rp.read_text(), run_dir))
        xc = None
        if xcp.is_file() and (xcp.parent / "variant.txt").is_file() and (xcp.parent / "variant.txt").read_text().strip() == variant:
            xrep = json.loads(xcp.read_text())
            xcor = (xrep.get("corners") or [None])[0]
            if xcor and xcor.get("artifacts", {}).get("waveform"):
                lw = rc.load_wave(Path(xcor["artifacts"]["waveform"]))
                la = rc.analyze(lw, 3.3, 1e4)
                fl = next((p for p in pts if p["id"] == "tt_27c_3.30v" and p["rate_v_per_s"] == 1e4), None)
                if fl and fl["check"]:
                    fc = fl["check"]
                    xc = {
                        "local": {"ngspice": f"{sim_common.host_ngspice_tag()} (host)", "t_release_s": la["resetn"]["t_release_s"], "end_v": la["resetn"]["end_v"], "por_raw_vdd_v": la["por_raw"]["vdd_at_rise_v"], "verdict": la["transition_verdict"]},
                        "fleet": {"ngspice": fl["ngspice"], "t_release_s": fc["resetn"]["t_release_s"], "end_v": fc["resetn"]["end_v"], "por_raw_vdd_v": fc["por_raw"]["vdd_at_rise_v"], "verdict": fc["transition_verdict"]},
                    }
                    xc["text"] = (
                        f"tt / 27 C / 3.30 V / 10 kV/s, variant {variant}: local {xc['local']['ngspice']} released at {xc['local']['t_release_s'] * 1e3:.5g} ms "
                        f"(RESETn end {xc['local']['end_v']:.5g} V, POR_RAW rose at VDD={xc['local']['por_raw_vdd_v']:.4g} V); fleet {xc['fleet']['ngspice']} released at "
                        f"{xc['fleet']['t_release_s'] * 1e3:.5g} ms (end {xc['fleet']['end_v']:.5g} V, VDD={xc['fleet']['por_raw_vdd_v']:.4g} V). "
                        + sim_common.fleet_pdk_sentence(
                            fleet_pdk,
                            "agreement of the two engines above is this record's only evidence"
                            " on the library itself")
                    )
        n_wave = sum(1 for p in pts if p["check"] and "resetn" in p["check"])
        v = man["variants"][variant]
        replayed = None
        if replay:
            rp = {tag: {k: v for k, v in d.items() if k != "text"} for tag, d in replay["decks"][variant].items()}
            replayed = {
                "source_record": replay["source_record"], "snapshot_dir": replay["snapshot_dir"], "decks": rp,
                "replayed_decks_match_snapshot": all(
                    sim_common.file_sha256(run_dir / variant / tag / "netlist.spice") == d["sha256"] for tag, d in rp.items()),
            }
        pdk_d, tools_d = sim_common.record_pdk_tools(pdk, pin, meta, pts, res["requests"])
        pdk_d.update(fleet_pdk)
        # The host engine's version says nothing about where the grid ran: a run whose every
        # request was refused ran nothing.  Execution is evidenced per request (`requests`) and
        # per point (`fleet_ngspice`), so the host field states only the host's own version.
        tools_d["ngspice"] = sim_common.host_tool_versions()["ngspice"] + " (host; not evidence of where, or whether, the grid ran -- see `requests` and `fleet_ngspice`)"
        if replay:
            tools_d["xschem_note"] = replay_xschem_note(*reports_returned(res["requests"]))
        # A run whose every request was refused stages no report bytes: record the per-rate
        # refusals (in `requests`) with null artifact links rather than tripping the store's
        # fail-closed empty-manifest refusal, as run_reassert_diagnosis.py does.
        staged = corners_dir.is_dir() and any(p.is_file() for p in corners_dir.rglob("*"))
        art_manifest, art_summary = evidence_store.store_or_exit(SLUG, record_id, corners_dir) if staged else (None, None)
        experiment = {k: man[k] for k in ("slug", "title", "claim", "provenance", "provenance_source", "statistical_convention")}
        if replay:
            experiment["provenance_source"] = (
                f"archived netlist snapshot {replay['snapshot_dir']} (record {replay['source_record']}); "
                f"the live testbench {TB_REL} was not netlisted into the submitted decks (host xschem netlisted it only to compute the 'vs a live build today' deck comparison; a replay cross-check reads the frozen deck)")
            experiment["archived_netlist"] = {
                "snapshot": replay["snapshot_dir"], "snapshot_record": replay["source_record"],
                "live_testbench_not_netlisted": TB_REL,
                "live_dut_not_spliced": "design/netlist/temp_por_top.spice",
            }
        record = {
            "record_id": record_id,
            "timestamp": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "author": args.author or cr.default_author(),
            "supersedes": args.supersedes,
            "experiment": experiment,
            "variant": {"name": variant, "description": v["description"], "netlist_edit": v["netlist_edit"]},
            "archived_netlist_replay": replayed,
            "pdk": pdk_d,
            "tools": tools_d,
            "git": git_info,
            "matrix": {
                "process": man["corners"]["process"],
                "temperature_c": man["corners"]["temperature_c"],
                "supply_v": man["corners"]["supply_v"],
                "rates_v_per_s": [r for r, _ in all_rates(man)],
                "n_points": len(all_rates(man)) * 45,
                "n_points_with_waveform": n_wave,
                "n_points_returned": len(pts),
                "n_points_error": sum(1 for p in pts if p["outcome"] == "ERROR"),
                "n_points_no_result": len(all_rates(man)) * 45 - len(pts),
                "is_subset": False,
                "subset_reason": None,
            },
            "definitions": {
                "levels": man["grading"]["levels"],
                "release/re-assert/runt": man["grading"]["release"],
                "premature": man["grading"]["premature"],
                "resolution": man["grading"]["resolution"],
                "physicality": man["grading"]["physicality"],
                "quasi-static": man["grading"]["quasi_static"]["note"] + " " + quasi_static_sentence(man),
                "rate/window": man["rates"]["construction"] + " " + man["rates"]["observation_window"],
                "trace storage": "committed traces are change-triggered (dV>=2 mV on any of VDD/RESETn/POR_RAW/IBIAS, or 1 ms anchor); the transition counts are re-derived from the stored trace and compared with the full-resolution result per point (`stored_trace.agrees_with_full_resolution`).",
            },
            "requests": res["requests"],
            "points": pts,
            "pairs": pairs,
            "summary": summarize(pts),
            "crosscheck": xc,
            "absent_coverage": ABSENT,
            "follow_on": follow,
            "links": {
                "testbench": "sim/supply-ramp-top/testbench/tb_temp_por_ramp.sch",
                "manifest": "sim/supply-ramp-top/experiment.json",
                "driver": "sim/supply-ramp-top/run_ramp_campaign.py",
                "checker": "sim/supply-ramp-top/ramp_checker.py",
                "netlist_snapshots": f"sim/supply-ramp-top/netlist-snapshots/{record_id}/",
                "artifact_manifest": str(art_manifest.relative_to(REPO_ROOT)) if art_manifest else None,
                "artifact_summary": str(art_summary.relative_to(REPO_ROOT)) if art_summary else None,
                "json": f"sim/supply-ramp-top/records/{record_id}.json",
                "record": f"sim/supply-ramp-top/records/{record_id}.md",
            },
        }
        if replay:
            record["links"]["archived_netlist"] = replay["snapshot_dir"]
            record["links"]["archived_netlist_record"] = f"sim/supply-ramp-top/records/{replay['source_record']}.md"
        rec_dir.mkdir(parents=True, exist_ok=True)
        (rec_dir / f"{record_id}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=float) + "\n")
        (rec_dir / f"{record_id}.md").write_text(render_md(record))
        out_ids.append(record_id)
        print(f"record {variant}: {record_id}  ({n_wave}/{len(pts)} with waveform)")
    return 0


# --------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------


def cmd_selftest(args) -> int:
    git_info = cr.git_state()
    now = datetime.now(timezone.utc)
    record_id = sim_common.selftest_record_id(now, git_info["sha"])
    results = rc.run_selftest(HERE / "selftest")
    # the committed double-release fixture is re-read from disk and re-graded: the on-disk waveform is the evidence
    fixture = HERE / "selftest" / "double_release.wave.json"
    again = rc.analyze(rc.load_wave(fixture), 3.3, 1e4)
    ok = all(r["ok"] for r in results) and again["resetn"]["n_release"] == 2 and "repeated_release" in again["fail_codes"]
    doc = {
        "record_id": record_id,
        "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": args.author or cr.default_author(),
        "supersedes": args.supersedes,
        "kind": "transition-checker self-test (controlled waveforms, no simulation)",
        "git": git_info,
        "cases": results,
        "double_release_fixture": {"path": "sim/supply-ramp-top/selftest/double_release.wave.json", "regraded_from_disk": {"verdict": again["verdict"], "n_release": again["resetn"]["n_release"], "n_reassert": again["resetn"]["n_reassert"], "fail_codes": again["fail_codes"]}},
        "overall_pass": ok,
    }
    L = [f"# Record {record_id}", "", f"- **Record ID**: {record_id}", "- **Experiment**: `supply-ramp-top` -- transition-checker self-test",
         "- **Claim**: proves `ramp_checker.py` detects the failure modes the campaign grades -- including a SECOND RELEASE -- on controlled synthetic waveforms with known answers (a clean single release must PASS, so the checker is not vacuous). No simulation is involved; the campaign records use the same code.",
         f"- **Repo state**: `{git_info['sha']}` on `{git_info['branch']}`" + (" (working tree dirty at run time)" if git_info["dirty"] else " (clean working tree)"),
         "- **Netlist provenance**: synthetic waveforms (klt waveform-JSON shape), generated by `ramp_checker.selftest_cases()`; the single-release and double-release waveforms are committed under `sim/supply-ramp-top/selftest/`.",
         "", "| case | expected | got | failure codes | releases | re-asserts | ok |", "|---|---|---|---|---|---|---|"]
    for r in results:
        L.append(f"| {r['case']} | {r['expected_verdict']} | {r['verdict']} | {', '.join(r['fail_codes']) or '-'} | {r['n_release']} | {r['n_reassert']} | {'yes' if r['ok'] else 'NO'} |")
    d = doc["double_release_fixture"]["regraded_from_disk"]
    L += ["", f"The committed double-release waveform, re-read from disk and re-graded: verdict **{d['verdict']}**, {d['n_release']} releases, {d['n_reassert']} re-assert, codes {d['fail_codes']}.",
          *sim_common.selftest_footer_lines(doc, ok, "sim/supply-ramp-top/run_ramp_campaign.py selftest")]
    sim_common.write_selftest_record(HERE / "records", record_id, doc, L)
    print(f"selftest record {record_id}: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 2


# --------------------------------------------------------------------------
# DR-003 endpoint envelope on the ASSEMBLED bench (issue #616, DR-013)
#
# One klt request: the four DR-003 endpoint combinations (-40 / 125 C x 2.97 /
# 3.63 V) over every process corner = 20 points, at the campaign's 100 kV/s
# primary rate, on a LIVE build of the as-drawn design (testbench + the
# committed DUT export), every measurement bounded and tagged for one of the two
# ratified rows.  `build_request` above is untouched: the rate campaign still
# emits its untagged scalar observations, and a frozen replay still compares
# against exactly what it built before.
# --------------------------------------------------------------------------

ENDPOINT_RATE = 1e5
ENDPOINT_TEMPS = (-40.0, 125.0)
ENDPOINT_SUPPLIES = (2.97, 3.63)
ENDPOINT_ROWS = ("operating-temperature", "supply")
#: klt measurement names carry no hyphen (DR-009 §3): the row id spelled with an underscore
ENDPOINT_ROW_TAG = {"operating-temperature": "operating_temperature", "supply": "supply"}
#: the two shared-core windows are DR-009's own, read from its committed manifest, never copied here
DR003_MANIFEST = SIM_DIR / "dr003-rows-startup-check" / "experiment.json"
#: the campaign's own end-of-window offset (``build_request`` samples at tstop - 0.1 ms)
ENDPOINT_END_MARGIN_S = 0.1e-3
#: the supply key the endpoint request sweeps and the supply-relative limits name
ENDPOINT_SUPPLY_KEY = "vset"
ENDPOINT_RECORD_SUFFIX = "endpoints"
SOLVER_RECORD_SUFFIX = "endpoint-solver"
DUT_SPLICE_MARKER = "\n* temp_por_top -- generated by design/netlist.py"


def endpoint_tstop() -> float:
    return tstop_for(ENDPOINT_RATE)


def endpoint_corner_axes(man: dict) -> dict:
    return {"process": list(man["corners"]["process"]),
            "supply_v": {ENDPOINT_SUPPLY_KEY: list(ENDPOINT_SUPPLIES)},
            "temperature_c": list(ENDPOINT_TEMPS)}


def endpoint_tuples(man: dict) -> list[tuple[str, float, float]]:
    """The 20 (process, temperature, final supply) points the request declares, in klt's axis order."""
    return [(p, t, v) for p in man["corners"]["process"] for v in ENDPOINT_SUPPLIES for t in ENDPOINT_TEMPS]


def row_checks(man: dict) -> list[dict]:
    """The six bounded checks of the assembled-bench reading (DR-013), each with the origin of its bound.

    Every bound is an existing definition: the two shared-core windows are DR-009's (read from
    its committed manifest), the release levels and the physicality window are
    ``ramp_checker``'s, i.e. ``experiment.json`` ``grading``.  Nothing here invents a limit.
    """
    dr009 = {m["name"]: m for m in sim_common.load_manifest(DR003_MANIFEST)["measurements"]}
    g = man["grading"]
    return [
        {"key": "vref_end", "unit": "V",
         "limits": {"min": dr009["vref_row_supply"]["min"], "max": dr009["vref_row_supply"]["max"]},
         "origin": "sim/dr003-rows-startup-check/experiment.json `vref_row_<row>` (the sim/bias-core-startup `vref` window, DR-009 §3), unchanged",
         "spice": ".meas tran {name} FIND v(xdut.vref) AT={t_at}",
         "role": "branch selection of the shared reference core, in the assembled block: the intended branch lands near 1.25 V"},
        {"key": "bias_ok_end", "unit": "V",
         "limits": {"min": dr009["bias_ok_row_supply"]["min"], "max": dr009["bias_ok_row_supply"]["max"]},
         "origin": "sim/dr003-rows-startup-check/experiment.json `bias_ok_row_<row>` (the sim/bias-core-startup `bias_ok` window, DR-009 §3), unchanged",
         "spice": ".meas tran {name} FIND v(xdut.bias_ok) AT={t_at}",
         "role": "startup assertion: the settle flag both por_comparator's enable path and the reading's release sequence need"},
        {"key": "ibias_end", "unit": "V",
         "limits": {"min": rc.PHYS_LO, "max": RATE_CEIL_SUPPLY + rc.PHYS_HI_MARGIN},
         "origin": f"ramp_checker.PHYS_LO ({rc.PHYS_LO:g} V) and PHYS_HI_MARGIN ({rc.PHYS_HI_MARGIN:g} V above vf, taken at vf = {RATE_CEIL_SUPPLY:g} V): experiment.json grading.physicality's node window at its loosest over the endpoints",
         "spice": ".meas tran {name} FIND v(xdut.ibias) AT={t_at}",
         "role": f"the shared IBIAS node settles inside the physicality window {g['physicality']}; the checker's per-corner window (vf + {rc.PHYS_HI_MARGIN:g} V) is tighter at 2.97 V and stays the authority"},
        {"key": "por_raw_max", "unit": "V",
         "limits": {"min": {"frac_of": ENDPOINT_SUPPLY_KEY, "fraction": rc.FRAC_MID}},
         "origin": f"ramp_checker.FRAC_MID ({rc.FRAC_MID:g}): experiment.json grading.levels V_MID = {rc.FRAC_MID:g}*vf, the POR_RAW rise crossing",
         "spice": ".meas tran {name} MAX v(xdut.por_raw)",
         "role": "POR_RAW rose through V_MID before the window ended: the release has comparator authority behind it"},
        {"key": "resetn_end", "unit": "V",
         "limits": {"min": {"frac_of": ENDPOINT_SUPPLY_KEY, "fraction": rc.FRAC_IH}},
         "origin": f"ramp_checker.FRAC_IH ({rc.FRAC_IH:g}): experiment.json grading.levels V_IH = {rc.FRAC_IH:g}*vf, the RESETn release level",
         "spice": ".meas tran {name} FIND v(resetn) AT={t_at}",
         "role": "RESETn is released and still above V_IH at the end of the window (a settled level alone cannot exclude a re-assertion: the waveform checker counts the transitions)"},
        {"key": "isup_end", "unit": "A",
         "limits": {"min": 0.0, "exclusive_min": True},
         "origin": f"ramp_checker physicality: settled supply current -i(BVDD) > 0, averaged over the trailing SETTLE_WINDOW ({rc.SETTLE_WINDOW:g} s) as the checker does (experiment.json grading.physicality)",
         "spice": ".meas tran {name} AVG par('-i(bvdd)') FROM={t_from} TO={t_at}",
         "role": "physicality: a strictly positive settled supply current rejects the zero-current state and a sign-flipped false convergence"},
    ]


def endpoint_measurements(man: dict) -> list[dict]:
    """The request's measurements: each check declared once per row (klt's `spec_row` is single-valued)."""
    t_at = endpoint_tstop() - ENDPOINT_END_MARGIN_S
    t_from = t_at - rc.SETTLE_WINDOW
    out = []
    for chk in row_checks(man):
        for row in ENDPOINT_ROWS:
            name = f"{chk['key']}_row_{ENDPOINT_ROW_TAG[row]}"
            out.append({"name": name, "unit": chk["unit"],
                        "spice": chk["spice"].format(name=name, t_at=f"{t_at:.9g}", t_from=f"{t_from:.9g}"),
                        "limits": json.loads(json.dumps(chk["limits"])), "spec_row": row})
    return out


def build_endpoint_request(man: dict, backend: str, capacity_wait_s: float = 0) -> dict:
    return sim_common.base_request(
        "netlist.spice", backend, endpoint_corner_axes(man),
        {"kind": "tran", "args": f"1u {endpoint_tstop():.9g} 0 {TMAX_S:.3g}"},
        endpoint_measurements(man), 1500, capacity_wait_s)


def build_endpoint_netlist(run_dir: Path, pdk, man: dict) -> str:
    """A live build of the as-drawn assembly at the endpoint rate: testbench + the committed DUT export."""
    return build_netlist(tb_netlist_head(run_dir, pdk), man["variants"]["as-drawn"], ENDPOINT_RATE)


def solver_variants(man: dict) -> dict:
    """The re-assertion diagnosis's solver discriminators (``reassert_diagnosis.variants``) minus ``base``."""
    return {k: dict(v) for k, v in man["reassert_diagnosis"]["variants"].items() if k != "base"}


def solver_deck(base: str, variant: dict) -> str:
    """``base`` (the endpoint deck) with the variant's trailing ``.options`` card; the circuit is untouched."""
    opts = variant.get("options")
    if not opts:
        return base
    if base.count(DUT_SPLICE_MARKER) != 1:
        raise SystemExit("cannot locate the DUT splice point in the endpoint deck")
    pre, post = base.split(DUT_SPLICE_MARKER)
    return pre + f"\n* ---- DR-013 solver discriminator {variant.get('options')}; circuit untouched ----\n.options {opts}\n" + DUT_SPLICE_MARKER + post


def solver_request(man: dict, point: dict, variant: dict, capacity_wait_s: float = 0) -> dict:
    """The endpoint request narrowed to one point, with the variant's maximum time step.

    Deck, window and the bounded row measurements are the endpoint request's own, so a variant's
    klt grade reads against the same bounds as the campaign landing it is compared with.
    """
    req = build_endpoint_request(man, "batch", capacity_wait_s)
    req["corners"] = {"process": [point["process"]], "supply_v": {ENDPOINT_SUPPLY_KEY: [point["supply_v"]]}, "temperature_c": [point["temperature_c"]]}
    tmax = variant.get("tmax_s", TMAX_S)
    # `uic` (the discharged-start variant, issue #810) skips the operating-point solve: every node starts at 0 V.
    uic = " uic" if variant.get("uic") else ""
    req["analysis"] = {"kind": "tran", "args": f"1u {endpoint_tstop():.9g} 0 {tmax:.3g}{uic}"}
    return req


def grade_corner(c: dict, run_dir: Path, corners_dir: Path | None, tag: str, write: bool) -> dict:
    """One returned corner: klt's own measurement results beside the full-resolution checker grade."""
    proc, vf, temp = c["process"], c["supply_v"]["vset"], c["temperature_c"]
    cid = corner_id(proc, temp, vf)
    art = c.get("artifacts") or {}
    log_text = Path(art["log"]).read_text() if art.get("log") and Path(art["log"]).is_file() else ""
    meas = {}
    for m in c.get("measurements", []):
        meas[m["name"]] = {"value": m.get("value"), "status": m.get("status"), "margin": m.get("margin"),
                           **({"limits_resolved": m["limits_resolved"]} if m.get("limits_resolved") is not None else {})}
    pt = {
        "id": cid, "process": proc, "temperature_c": temp, "supply_v": vf,
        "klt_status": c.get("status"), "runtime_s": c.get("runtime_s"),
        "ngspice": sim_common.fleet_ngspice(log_text), "measurements": meas,
        "klt_failed": sorted(n for n, m in meas.items() if m["status"] not in ("pass", None)),
        "diagnostics": [{"severity": dg.get("severity"), "code": dg.get("code"), "message": scrub(dg.get("message", ""), run_dir)[:400]} for dg in c.get("diagnostics", [])],
    }
    wave_path = Path(art["waveform"]) if art.get("waveform") else None
    res = None
    if wave_path is not None and wave_path.is_file():
        res = rc.analyze(rc.load_wave(wave_path), vf, ENDPOINT_RATE)
        if "resetn" in res:
            rows = rc.compress(rc.load_wave(wave_path))
            res["stored_trace"] = rc.stored_trace_summary(rows, vf, res)
            if write and corners_dir is not None:
                rc.write_trace(corners_dir / tag / f"{cid}.trace.csv.gz", rows)
    if res is None:
        pt["outcome"], pt["error_class"], pt["check"] = "ERROR", sim_common.classify_error(c, log_text), None
    else:
        pt["outcome"], pt["check"] = res["verdict"], res
    if write and corners_dir is not None:
        header = [f"# point: {SLUG} {tag} {cid}",
                  f"# process={proc} temp={cr.fmt_temp(temp)}C final_supply={vf:.2f}V rate={ENDPOINT_RATE:g} V/s tstop={endpoint_tstop():.6g}s",
                  f"# klt status: {c.get('status')}   runtime on runner: {c.get('runtime_s')} s   outcome: {pt['outcome']}"]
        (corners_dir / tag).mkdir(parents=True, exist_ok=True)
        (corners_dir / tag / f"{cid}.log").write_text(sim_common.point_log(c, header, run_dir, REPO_ROOT))
    return pt


def envelope_summary(rep: dict) -> dict:
    """What the returned envelope says about itself: status, counts and whether klt applied the bounds."""
    cov = rep.get("coverage") or {}
    per = []
    for m in rep.get("measurements", []):
        per.append({k: m.get(k) for k in ("name", "unit", "limits", "status", "spec_row", "min", "max", "worst_case")})
    return {
        "status": rep.get("status"), "corner_count": rep.get("corner_count"), "passed": rep.get("passed"),
        "failed": rep.get("failed"), "errored": rep.get("errored"), "inconclusive": rep.get("inconclusive"),
        "corners_simulated": cov.get("corners_simulated"), "measurements_declared": cov.get("measurements_declared"),
        "measurements_with_limits": cov.get("measurements_with_limits"), "checked_bounds": len(cov.get("checked") or []),
        "unrecognized_limit_keys": cov.get("unrecognized_limit_keys"), "coverage_known": cov.get("known"),
        "diagnostic_counts": rep.get("diagnostic_counts"),
        "diagnostics": [{k: d.get(k) for k in ("code", "severity", "message")} for d in rep.get("diagnostics", [])],
        "measurements": per,
    }


def summarize_points(points: list[dict]) -> dict:
    out = {"n": len(points), "outcome": {}, "transition_verdict": {}, "fail_codes": {}, "nonphysical": 0,
           "error": 0, "klt_status": {}, "klt_failed_measurements": {}}
    for p in points:
        out["outcome"][p["outcome"]] = out["outcome"].get(p["outcome"], 0) + 1
        out["klt_status"][str(p["klt_status"])] = out["klt_status"].get(str(p["klt_status"]), 0) + 1
        for n in p["klt_failed"]:
            out["klt_failed_measurements"][n] = out["klt_failed_measurements"].get(n, 0) + 1
        chk = p["check"]
        if not chk or "resetn" not in chk:
            out["error"] += 1
            continue
        out["transition_verdict"][chk["transition_verdict"]] = out["transition_verdict"].get(chk["transition_verdict"], 0) + 1
        for code in chk["fail_codes"]:
            out["fail_codes"][code] = out["fail_codes"].get(code, 0) + 1
        if not chk["physical"]["ok"]:
            out["nonphysical"] += 1
    return out


def suspects_of(points: list[dict]) -> list[str]:
    """Every endpoint whose campaign landing is not a clean PASS on both graders: a checker FAIL/ERROR/UNRESOLVED,
    a nonphysical node, or any klt measurement not passing.  These get the solver comparison."""
    out = []
    for p in points:
        chk = p["check"]
        clean = bool(chk) and "resetn" in chk and chk["verdict"] == "PASS" and chk["physical"]["ok"] and not p["klt_failed"]
        if not clean:
            out.append(p["id"])
    return out


def endpoint_record_id(stamp: datetime, sha: str, suffix: str = ENDPOINT_RECORD_SUFFIX) -> str:
    return f"{stamp:%Y%m%d}-{stamp:%H%M%S}-{sha}-{suffix}"


def endpoint_stimulus(man: dict) -> dict:
    return {"rate_v_per_s": ENDPOINT_RATE, "construction": man["rates"]["construction"],
            "observation_window": man["rates"]["observation_window"], "tstop_s": endpoint_tstop(),
            "tmax_s": TMAX_S, "sample_offset_s": ENDPOINT_END_MARGIN_S, "settle_window_s": rc.SETTLE_WINDOW,
            "vdd_expression": "V(VDD) = min(vf, rate*t) from a physical 0 V start"}


def endpoint_expected_sequence() -> list[str]:
    return [
        "bias_core starts from the 0 V cold start on its intended branch: VREF settles near 1.25 V and BIAS_OK asserts (the settle flag por_comparator's enable and clamp path waits for)",
        "the shared IBIAS node comes alive and settles at its loaded operating point inside the physicality window (both por_comparator and temp_core consume it)",
        "por_comparator releases POR_RAW: its first rising 0.5*vf (V_MID) crossing is the release's authority",
        "por_output_chain releases RESETn once: one rising 0.8*vf (V_IH) crossing, no falling 0.2*vf (V_IL) re-assertion, no runt above 0.1*vf, no release before POR_RAW rose",
        "RESETn high enables temp_core through the internal EN feedback; the released block settles with a strictly positive supply current",
    ]


ENDPOINT_ABSENT = [
    "One ramp rate (100 kV/s), the campaign's existing primary rate: this is a cold-start endpoint check at one representative rate under the campaign's solver settings, not ramp-rate coverage (the `supply-ramp` row, no ratified envelope, DR-003 Sec8).",
    "Two temperature and two supply points (the range endpoints) over five process corners: not a continuous range, no mismatch Monte Carlo, no ll/hh passive-skew axis.",
    "The interior point (27 C, 3.30 V) and every non-endpoint combination of the rate campaign are outside this envelope; the full 360-point grid is the rate campaign's own record.",
    "PTAT/CTAT are left open-circuit; no accuracy figure, brown-out, glitch or post-layout behaviour is exercised.",
    "The klt-graded bounds sample the waveform at its end (or its extremes); release, re-assertion, runt and premature-release counting, the 14-node physicality window, sample-gap and ramp-error resolution guards come from the full-resolution checker (ramp_checker.py) and are recorded per point beside klt's grade. A corner klt passes can still be nonphysical on a node klt does not sample.",
    "A nonphysical landing at an endpoint is a solver/starting-point observation (#86 lineage), not a demonstrated circuit failure; its disposition is the companion endpoint-solver record, and it stays outside any claim of physical coverage.",
]


def cmd_endpoint_run(args) -> int:
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    man = sim_common.load_manifest(MANIFEST)
    pdk = cr.resolve_pdk(cr.load_pin())
    git_info = cr.git_state()
    sim_common.refuse_unsubmittable(git_info, args.allow_dirty)
    run_id, run_dir, now = sim_common.open_run(BUILD, args.run_id, git_info["sha"])
    deck = build_endpoint_netlist(run_dir, pdk, man)
    req = build_endpoint_request(man, "batch", args.wait_for_capacity)
    tuples = endpoint_tuples(man)
    if len(tuples) != len(man["corners"]["process"]) * len(ENDPOINT_TEMPS) * len(ENDPOINT_SUPPLIES):
        raise SystemExit(f"internal: {len(tuples)} endpoint tuples")
    if args.dry_run:
        print(json.dumps(req, indent=2))
        print(f"--- {len(tuples)} tuples ---")
        for t in tuples:
            print(corner_id(*t))
        return 0
    meta = {"run_id": run_id, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "git": git_info, "klt_client": sim_common.klt_version(),
            "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"), "rate_v_per_s": ENDPOINT_RATE, "tuples": [list(t) for t in tuples],
            "rows": list(ENDPOINT_ROWS), "deck_sha256": hashlib.sha256(deck.encode()).hexdigest(),
            "request_sha256": hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()}
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    say(f"run id {run_id}: DR-003 endpoints on the assembled bench, {len(tuples)} points at {ENDPOINT_RATE:g} V/s -> batch fleet")
    res = sim_common.submit_prepared(run_dir / "endpoints", deck, req, f"endpoints: {len(tuples)} points -> batch fleet", "endpoints")
    meta["submit_results"] = [res]
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"raw outputs: {run_dir}")
    return 0


def _endpoint_inputs(man: dict, run_dir: Path, meta: dict, what: str) -> None:
    """Refuse to publish a run whose prepared request or deck is not what today's manifest and design build."""
    d = run_dir / "endpoints"
    prepared = json.loads((d / "request.json").read_text())
    prepared.get("batch", {}).pop("capacity_wait_s", None)
    if prepared != build_endpoint_request(man, "batch", 0):
        raise SystemExit(f"{what}: the prepared request differs from what the manifest builds (rows, bounds, window or corners changed since submission); refusing to publish on a different experiment")
    if meta.get("deck_sha256") and sim_common.file_sha256(d / "netlist.spice") != meta["deck_sha256"]:
        raise SystemExit(f"{what}: the prepared deck no longer hashes as the deck frozen at submission")
    bad = sim_common.report_deck_mismatch(d)
    if bad:
        raise SystemExit(f"{what}: refusing to publish: {bad}")


def cmd_endpoint_record(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    meta = json.loads((run_dir / "run.json").read_text())
    git_info = cr.git_state()
    sim_common.refuse_unrecordable(git_info, None, args.allow_dirty, False)
    if meta.get("git", {}).get("sha") and meta["git"]["sha"] != git_info["sha"] and not args.allow_dirty:
        raise SystemExit(f"refusing to record: submitted from {meta['git']['sha']} but HEAD is {git_info['sha']} (the record would mis-attribute the evidence; --allow-dirty overrides)")
    _endpoint_inputs(man, run_dir, meta, "endpoint record")
    d = run_dir / "endpoints"
    rep, why = sim_common.load_request_report(d, run_dir, REPO_ROOT)
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    now = datetime.now(timezone.utc)
    record_id = endpoint_record_id(now, git_info["sha"])
    rec_dir = HERE / "records"
    corners_dir = evidence_store.stage_dir_for(SLUG, record_id)
    snap_dir = HERE / "netlist-snapshots" / record_id / "batch"
    sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", corners_dir, snap_dir, evidence_store.manifest_path(SLUG, record_id)))
    points, request_rec = [], {"outcome": why}
    if rep is not None:
        request_rec.update(sim_common.fleet_job_fields(rep))
        request_rec["runner_pdk"] = sim_common.runner_pdk(rep)
        request_rec["client_pdk_report"] = (rep.get("provenance") or {}).get("pdk") or {}
        request_rec["rate_v_per_s"] = ENDPOINT_RATE
        request_rec["tstop_s"] = endpoint_tstop()
        for c in rep.get("corners", []):
            points.append(grade_corner(c, run_dir, corners_dir, "endpoints", write=True))
    declared = [corner_id(*t) for t in endpoint_tuples(man)]
    returned = [p["id"] for p in points]
    recon = {"declared": len(declared), "returned": len(returned), "missing": [i for i in declared if i not in returned],
             "unexpected": [i for i in returned if i not in declared], "duplicate": sorted({i for i in returned if returned.count(i) > 1}),
             "request_outcome": why or "report returned"}
    env = envelope_summary(rep) if rep is not None else None
    graded = bool(env) and env["measurements_with_limits"] == len(endpoint_measurements(man)) and env["checked_bounds"] > 0 and env["coverage_known"] is not False
    recon["klt_graded_the_bounds"] = graded
    summary = summarize_points(points)
    suspects = suspects_of(points)
    fleet_pdk = sim_common.fleet_pdk_fields([request_rec.get("runner_pdk")], pin)
    pdk_d, tools_d = sim_common.record_pdk_tools(pdk, pin, meta, points, [request_rec])
    pdk_d.update(fleet_pdk)
    tools_d["ngspice"] = sim_common.host_tool_versions()["ngspice"] + " (host; not evidence of where, or whether, the grid ran -- see `request` and the per-point `ngspice`)"
    # the citable envelope: netlist, request and klt report beside each other, as the DR-009 check preserves them
    if rep is not None:
        snap_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(d / "netlist.spice", snap_dir / "netlist.spice")
        shutil.copyfile(d / "request.json", snap_dir / "request.json")
        (snap_dir / "klt-report.json").write_text(scrub(json.dumps(rep, indent=1) + "\n", run_dir))
        (corners_dir / "endpoints").mkdir(parents=True, exist_ok=True)
        (corners_dir / "endpoints" / "klt-report.json").write_text(scrub(d.joinpath("report.json").read_text(), run_dir))
    checks = row_checks(man)
    record = {
        "record_id": record_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(),
        "supersedes": args.supersedes, "kind": "dr003-endpoint-envelope",
        "experiment": {k: man[k] for k in ("slug", "title", "claim", "provenance", "provenance_source", "statistical_convention")},
        "reading": {"decision_record": "spec/decision-records/DR-013-assembled-bench-endpoint-check.md",
                    "claim": "Issue #616, DR-013 -- the two rows DR-003 ratified (operating temperature -40...+125 C; supply 2.97-3.63 V) read on the ASSEMBLED temp_por_top per DR-009's reading: at each range endpoint the as-drawn block starts from a physical 0 V cold start, settles on its intended branch and releases RESETn once. NOT a ramp-rate claim (no ratified envelope, DR-003 Sec8) and not an accuracy claim. Each bounded measurement is declared once per row with its bound as klt `limits` and the row id as `spec_row`, so klt grades it; the transitions, the 14-node physicality window and the resolution guards are graded from the full-resolution waveforms by ramp_checker.py."},
        "stimulus": endpoint_stimulus(man), "expected_sequence": endpoint_expected_sequence(),
        "rows": list(ENDPOINT_ROWS), "corner_axes": endpoint_corner_axes(man), "n_tuples": len(declared),
        "checks": [{k: v for k, v in c.items() if k != "spice"} for c in checks],
        "measurements": endpoint_measurements(man),
        "pdk": pdk_d, "tools": tools_d, "git": git_info, "request": request_rec, "envelope": env,
        "points": points, "reconciliation": recon, "summary": summary, "suspects": suspects,
        "physical_coverage": {
            "endpoints": len(declared),
            "clean_pass_both_graders": sum(1 for p in points if p["id"] not in suspects),
            "nonphysical": summary["nonphysical"], "error": summary["error"],
            "outside_physical_coverage": suspects,
            "note": "only the clean-pass endpoints are inside any statement that the assembled block starts at the DR-003 endpoints; the others are recorded as nonphysical, unresolved or missing and are not claimed",
        },
        "absent_coverage": ENDPOINT_ABSENT,
        "links": {
            "testbench": TB_REL, "manifest": "sim/supply-ramp-top/experiment.json", "driver": "sim/supply-ramp-top/run_ramp_campaign.py",
            "checker": "sim/supply-ramp-top/ramp_checker.py", "decision_record": "spec/decision-records/DR-013-assembled-bench-endpoint-check.md",
            "netlist_snapshot": f"sim/supply-ramp-top/netlist-snapshots/{record_id}/batch/netlist.spice",
            "request": f"sim/supply-ramp-top/netlist-snapshots/{record_id}/batch/request.json",
            "klt_report": f"sim/supply-ramp-top/netlist-snapshots/{record_id}/batch/klt-report.json",
            "artifact_manifest": str(evidence_store.manifest_path(SLUG, record_id).relative_to(REPO_ROOT)) if points else None,
            "artifact_summary": str(evidence_store.summary_path(SLUG, record_id).relative_to(REPO_ROOT)) if points else None,
            "json": f"sim/supply-ramp-top/records/{record_id}.json", "record": f"sim/supply-ramp-top/records/{record_id}.md",
        },
    }
    if points and corners_dir.is_dir() and any(p.is_file() for p in corners_dir.rglob("*")):
        art_manifest, _ = evidence_store.store_or_exit(SLUG, record_id, corners_dir)
        record["links"]["artifact_manifest"] = str(art_manifest.relative_to(REPO_ROOT))
        record["links"]["artifact_summary"] = str(evidence_store.summary_path(SLUG, record_id).relative_to(REPO_ROOT))
    rec_dir.mkdir(parents=True, exist_ok=True)
    (rec_dir / f"{record_id}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=float) + "\n")
    (rec_dir / f"{record_id}.md").write_text(render_endpoint_md(record))
    print(f"record {record_id}: {len(points)}/{len(declared)} returned; klt graded the bounds: {graded}; suspects: {suspects}")
    return 0


def _fmt_v(x, spec=".4g"):
    return fmt(x, spec)


def render_endpoint_md(rec: dict) -> str:
    r = rec["reading"]
    st = rec["stimulus"]
    env = rec["envelope"] or {}
    s = rec["summary"]
    recon = rec["reconciliation"]
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], rec["experiment"]["slug"], rec["experiment"]["title"])
    L.append(f"- **Kind**: DR-003 endpoint envelope on the assembled bench ([DR-013](../../../{r['decision_record']}))")
    L.append(f"- **Claim**: {r['claim']}")
    L.append(f"- **Variant**: `as-drawn` -- live build of {rec['experiment']['provenance_source']}; nothing replaced by an ideal bias or ideal sensor load")
    L.append(f"- **Netlist provenance**: schematic (`{rec['experiment']['provenance_source']}`; the testbench netlisted by `klt netlist` and the DUT spliced from the committed export)")
    L += sim_common.render_pdk_tools_repo_state(rec)
    t = rec["tools"]
    L.append(f"- **Fleet runner**: klt `{t['fleet_runner_klt'] or 'not observed'}` / `{t['fleet_ngspice'] or 'not observed'}` (client klt `{t['klt_client']}`)")
    L.append(f"- **Stimulus**: {st['construction']} rate = {st['rate_v_per_s']:g} V/s. {st['observation_window']} tstop = {st['tstop_s']:.6g} s, maximum step {st['tmax_s']:g} s; measurements sample at tstop - {st['sample_offset_s'] * 1e3:g} ms, the settled current over the trailing {st['settle_window_s'] * 1e3:g} ms.")
    L.append(f"- **Corner matrix declared**: {', '.join(rec['corner_axes']['process'])} x {{-40, 125 C}} x {{2.97, 3.63 V}} = {rec['n_tuples']} tuples; {recon['returned']} returned; missing {recon['missing'] or 'none'}; unexpected {recon['unexpected'] or 'none'}; request: {recon['request_outcome']}")
    L.append(f"- **klt graded the declared bounds**: {'yes' if recon['klt_graded_the_bounds'] else 'NO'} ({env.get('measurements_with_limits')} of {env.get('measurements_declared')} measurements carry limits, {env.get('checked_bounds')} bounds checked, unrecognized keys {env.get('unrecognized_limit_keys')})")
    L.append(f"- **Envelope**: status `{env.get('status')}`, corners {env.get('corner_count')} (pass {env.get('passed')}, fail {env.get('failed')}, error {env.get('errored')}, inconclusive {env.get('inconclusive')}); diagnostics {env.get('diagnostic_counts')}")
    L.append("- **Expected branch and release sequence**:")
    L += [f"  {i + 1}. {x}" for i, x in enumerate(rec["expected_sequence"])]
    L.append("")
    L.append("## Bounded row checks (each declared once per row; the origin of every bound)")
    L.append("| measurement (per row) | unit | limits | origin of the bound | role |")
    L.append("|---|---|---|---|---|")
    for c in rec["checks"]:
        lim = "; ".join(f"{k}={v}" for k, v in c["limits"].items())
        L.append(f"| `{c['key']}_row_<row>` | {c['unit']} | {lim} | {c['origin']} | {c['role']} |")
    L.append("")
    L.append(f"`<row>` is `operating_temperature` or `supply` (the row id with its hyphen spelled as an underscore). The request's 12 measurements, with their `.meas` cards, are preserved verbatim beside the envelope (`{rec['links']['request']}`).")
    L.append("")
    L.append("## Per-measurement envelope summary")
    if env.get("measurements"):
        L.append("| measurement | row | status | min | max | worst corner |")
        L.append("|---|---|---|---|---|---|")
        for m in env["measurements"]:
            wc = m.get("worst_case") or {}
            L.append(f"| `{m['name']}` | {m.get('spec_row')} | {m.get('status')} | {_fmt_v((m.get('min') or {}).get('value'))} | {_fmt_v((m.get('max') or {}).get('value'))} | {wc.get('corner_id')} = {_fmt_v(wc.get('value'))} |")
    else:
        L.append("(no report returned)")
    L.append("")
    L.append("## Per-point outcomes")
    L.append("Columns: klt = the corner's klt status under the declared bounds (failed measurements named); checker verdict / transition verdict from the full-resolution waveform; n_rel = RESETn releases (V_IH), n_re = re-assertions (V_IL), runt = runts above V_RUNT, prem = release before POR_RAW rose; max dt = largest sample gap (guard <= 20 us); ramp err = |VDD - min(vf, rate*t)| (guard <= 20 mV); physical = every saved node inside [-0.3 V, vf + 0.5 V] for t > 0 and settled -i(BVDD) > 0.")
    L.append("| point | klt | checker | transition | n_rel | n_re | runt | prem | t_rel (ms) | VDD@raw (V) | resetn_end (V) | por_raw_max (V) | ibias_end (V) | isup_end (A) | max dt (us) | ramp err (V) | physical | note |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for p in rec["points"]:
        c = p["check"]
        klt = str(p["klt_status"]) + (f" ({', '.join(p['klt_failed'])})" if p["klt_failed"] else "")
        if not c or "resetn" not in c:
            L.append(f"| {p['id']} | {klt} | {p['outcome']} | - | - | - | - | - | - | - | - | - | - | - | - | - | - | {p.get('error_class', '')} |")
            continue
        r_, rw = c["resetn"], c["por_raw"]
        m = p["measurements"]
        note = ",".join(c["fail_codes"]) or ",".join(c["unresolved_reasons"])
        L.append(
            f"| {p['id']} | {klt} | {p['outcome']} | {c['transition_verdict']} | {r_['n_release']} | {r_['n_reassert']} | {r_['n_runt']} | {'yes' if r_['premature'] else 'no'} | "
            f"{fmt(r_['t_release_s'] and r_['t_release_s'] * 1e3, '.4g')} | {fmt(rw['vdd_at_rise_v'], '.3f')} | {_fmt_v(m.get('resetn_end_row_supply', {}).get('value'))} | "
            f"{_fmt_v(m.get('por_raw_max_row_supply', {}).get('value'))} | {_fmt_v(m.get('ibias_end_row_supply', {}).get('value'))} | {_fmt_v(m.get('isup_end_row_supply', {}).get('value'), '.4g')} | "
            f"{fmt(c['max_dt_s'] * 1e6, '.3g')} | {fmt(c['ramp_error_v'], '.3g')} | {'ok' if c['physical']['ok'] else 'NONPHYSICAL'} | {note} |"
        )
    L.append("")
    L.append("## Summary")
    L.append(f"- Checker outcomes over {s['n']} returned point(s): {s['outcome']}; transition verdicts {s['transition_verdict']}; failure codes {s['fail_codes']}; nonphysical-node points {s['nonphysical']}; error {s['error']}.")
    L.append(f"- klt corner statuses: {s['klt_status']}; measurements not passing: {s['klt_failed_measurements'] or 'none'}.")
    pc = rec["physical_coverage"]
    L.append(f"- **Physical coverage of the assembled endpoints: {pc['clean_pass_both_graders']} of {pc['endpoints']}** clean PASS on both graders. Outside any physical claim: {pc['outside_physical_coverage'] or 'none'} (kept visible; disposition in the companion endpoint-solver record).")
    L.append("")
    L.append("## Absent coverage (stated, not hidden)")
    L += [f"- {a}" for a in rec["absent_coverage"]]
    L.append("")
    L += sim_common.record_footer_lines(rec, "sim/supply-ramp-top/run_ramp_campaign.py endpoints")
    return "\n".join(L)


# ---- solver / physicality comparison at the suspect endpoints ----------------------------


def run_flags(pt: dict):
    """Per-run flags for the endpoint verdict: the re-assertion diagnosis's `classify` set, plus its transition codes.

    ``pt`` is one graded point (``grade_corner``'s shape, base landings carried from the companion record included)."""
    check = pt.get("check")
    if check is None or "resetn" not in check:
        return {"usable": False, "outcome": pt.get("outcome"), "error_class": pt.get("error_class")}
    rs = check["resetn"]
    return {"usable": True, "physical": check["physical"]["ok"], "resolved": check["resolution_ok"] and check["ramp_ok"],
            "transition_fail_codes": list(check["transition_fail_codes"]), "outcome": check["verdict"],
            "transition_verdict": check["transition_verdict"], "fail_codes": list(check["fail_codes"]),
            "n_release": rs["n_release"], "n_reassert": rs["n_reassert"], "n_runt": rs["n_runt"], "premature": rs["premature"],
            "t_release_s": rs["t_release_s"], "isup_end_a": check["physical"]["isup_end_a"],
            "violations": sorted(check["physical"]["violations_after_t0"]), "max_dt_s": check["max_dt_s"], "n_samples": check["n_samples"],
            "klt_status": pt.get("klt_status"), "klt_failed": list(pt.get("klt_failed") or [])}


def endpoint_verdict(runs: list[dict]) -> tuple[str, str, dict]:
    """The re-assertion diagnosis's rules (``run_reassert_diagnosis.verdict_for_point``), asked of the
    endpoint's whole landing rather than of a re-assertion alone.

    ``runs`` carry ``id``, ``role`` (``base`` = the endpoint campaign's own landing at this point) and
    ``check``.  physical design-level failure: any transition failure on a physical AND resolved run.
    solver/nonphysical artifact: the base landing is not clean, at least two physical+resolved runs at the
    fixed endpoint and stimulus (different solver settings) show one clean release agreeing within
    ``REL_SPREAD_TOL``, and no physical+resolved run fails a transition check.  unresolved: anything else.
    """
    import run_reassert_diagnosis as diag  # noqa: PLC0415 -- it imports this module at load; the deferral breaks the cycle

    if len({r["id"] for r in runs}) != len(runs):
        raise SystemExit("endpoint_verdict: duplicate run ids; every run must be named once")
    flags = {r["id"]: run_flags(r) for r in runs}
    good = [r for r in runs if flags[r["id"]].get("usable") and flags[r["id"]]["physical"] and flags[r["id"]]["resolved"]]
    design = [r["id"] for r in good if flags[r["id"]]["transition_fail_codes"]]
    if design:
        return "physical design-level failure", "transition failure on physical, resolved run(s): " + "; ".join(f"{i} ({', '.join(flags[i]['transition_fail_codes'])})" for i in design), flags
    clean = [r for r in good if not flags[r["id"]]["transition_fail_codes"] and flags[r["id"]]["n_release"] == 1]
    base = [r for r in runs if r["role"] == "base"]
    base_ids = [r["id"] for r in base if not (flags[r["id"]].get("usable") and flags[r["id"]]["physical"] and not flags[r["id"]]["transition_fail_codes"])]
    if len(clean) < 2:
        return "unresolved", f"fewer than two physical+resolved single-release runs at this endpoint ({len(clean)}: {', '.join(r['id'] for r in clean) or 'none'}), so physical-branch stability is not demonstrated", flags
    tr = [flags[r["id"]]["t_release_s"] for r in clean]
    spread = (max(tr) - min(tr)) / (sum(tr) / len(tr))
    if spread > diag.REL_SPREAD_TOL:
        return "unresolved", f"physical-branch release times disagree by {spread:.1%} (> {diag.REL_SPREAD_TOL:.0%}) across {', '.join(r['id'] for r in clean)}", flags
    if not base_ids:
        return "physical, single clean release", f"the campaign landing and {len(clean) - 1} solver run(s) are physical, resolved and show one clean release (spread {spread:.2%})", flags
    return "solver/nonphysical artifact", (
        f"the campaign landing {', '.join(base_ids)} is not clean ({'; '.join(f'{i}: ' + (', '.join(flags[i]['transition_fail_codes']) or 'nonphysical node ' + ', '.join(flags[i]['violations'])) for i in base_ids if flags[i].get('usable'))}); "
        f"{len(clean)} physical+resolved runs ({', '.join(r['id'] for r in clean)}) show one clean release with release-time spread {spread:.2%}; no physical+resolved run fails a transition check"), flags


def cmd_endpoint_solver_run(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    git_info = cr.git_state()
    sim_common.refuse_unsubmittable(git_info, args.allow_dirty)
    src_dir = BUILD / args.run_id / "endpoints"
    if not (src_dir / "netlist.spice").is_file():
        raise SystemExit(f"--run-id: {src_dir / 'netlist.spice'} is missing")
    base_deck = (src_dir / "netlist.spice").read_text()
    base_meta = json.loads((BUILD / args.run_id / "run.json").read_text())
    if base_meta.get("deck_sha256") and sim_common.file_sha256(src_dir / "netlist.spice") != base_meta["deck_sha256"]:
        raise SystemExit("the endpoint deck no longer hashes as it did at submission; refusing to build solver variants on other bytes")
    variants = solver_variants(man)
    sel_v = args.variant or list(variants)
    unknown = [v for v in sel_v if v not in variants]
    if unknown:
        raise SystemExit(f"--variant names solver variant(s) the manifest does not declare: {unknown} (declared: {list(variants)})")
    points = {corner_id(*t): {"process": t[0], "temperature_c": t[1], "supply_v": t[2]} for t in endpoint_tuples(man)}
    sel_p = args.point or list(points)
    unknown = [p for p in sel_p if p not in points]
    if unknown:
        raise SystemExit(f"--point names endpoint(s) the request does not declare: {unknown}")
    run_id, run_dir, now = sim_common.open_run(BUILD, args.solver_run_id, git_info["sha"])
    # variant-major, so a run cut short by fleet capacity leaves every suspect with the same
    # number of discriminators tried rather than the first suspect complete and the last untouched
    cases = [{"id": f"{p}__{v}", "point": p, "variant": v, "deck": solver_deck(base_deck, variants[v]),
              "request": solver_request(man, points[p], variants[v], args.wait_for_capacity)} for v in sel_v for p in sel_p]
    meta = {"run_id": run_id, "kind": "endpoint-solver", "source_run_id": args.run_id, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "git": git_info, "klt_client": sim_common.klt_version(), "base_deck_sha256": base_meta.get("deck_sha256"),
            "cases": {c["id"]: {"point": c["point"], "variant": c["variant"], "deck_sha256": hashlib.sha256(c["deck"].encode()).hexdigest(),
                                "request_sha256": hashlib.sha256(json.dumps(c["request"], sort_keys=True).encode()).hexdigest()} for c in cases},
            "points": {p: points[p] for p in sel_p}, "variants": {v: variants[v] for v in sel_v}}
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    say(f"run id {run_id}: {len(cases)} solver case(s) at {len(sel_p)} endpoint(s) -> batch fleet")
    results = sim_common.fan_out(
        lambda c: {"id": c["id"], **sim_common.submit_prepared(run_dir / c["id"], c["deck"], c["request"], f"{c['id']} -> batch fleet", c["id"])},
        cases, args.jobs)
    meta["submit_results"] = results
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"raw outputs: {run_dir}")
    return 0


def cmd_endpoint_solver_record(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    meta = json.loads((run_dir / "run.json").read_text())
    git_info = cr.git_state()
    sim_common.refuse_unrecordable(git_info, None, args.allow_dirty, False)
    # the base landings come from the companion endpoint record, read from its committed JSON twin
    base_rec = json.loads(cr.committed_blob(f"sim/supply-ramp-top/records/{args.endpoint_record}.json") or b"null") if args.endpoint_record else None
    if args.endpoint_record and (base_rec is None or base_rec.get("kind") != "dr003-endpoint-envelope"):
        raise SystemExit(f"--endpoint-record: sim/supply-ramp-top/records/{args.endpoint_record}.json is not a committed endpoint envelope record")
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    now = datetime.now(timezone.utc)
    record_id = endpoint_record_id(now, git_info["sha"], SOLVER_RECORD_SUFFIX)
    rec_dir = HERE / "records"
    corners_dir = evidence_store.stage_dir_for(SLUG, record_id)
    sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", corners_dir, evidence_store.manifest_path(SLUG, record_id)))
    cases, requests = [], []
    for cid, c in meta["cases"].items():
        d = run_dir / cid
        att = sim_common.attempt_messages(d, run_dir, REPO_ROOT)
        if sim_common.file_sha256(d / "netlist.spice") != c["deck_sha256"]:
            raise SystemExit(f"refusing to publish: the deck prepared for {cid} does not hash as the deck frozen at submission")
        req_rec = {"case": cid, "variant": c["variant"]}
        rep, why = sim_common.load_request_report(d, run_dir, REPO_ROOT)
        if rep is None:
            req_rec["outcome"] = why
            cases.append({"id": cid, "point": c["point"], "variant": c["variant"], "role": "solver", "outcome": why, "check": None, "error_class": "no report", "measurements": {}, "klt_failed": [], "klt_status": None, "diagnostics": [], "earlier_attempts": att})
            requests.append(req_rec)
            continue
        req_rec.update(sim_common.fleet_job_fields(rep))
        req_rec["runner_pdk"] = sim_common.runner_pdk(rep)
        req_rec["client_pdk_report"] = (rep.get("provenance") or {}).get("pdk") or {}
        bad = sim_common.report_deck_mismatch(d)
        if bad:
            raise SystemExit(f"refusing to publish, nothing published: {bad}")
        requests.append(req_rec)
        for cor in rep.get("corners", []):
            pt = grade_corner(cor, run_dir, corners_dir, cid, write=True)
            cases.append({**pt, "id": cid, "point": c["point"], "variant": c["variant"], "role": "solver", "earlier_attempts": att})
    by_point: dict[str, list[dict]] = {}
    for cse in cases:
        by_point.setdefault(cse["point"], []).append(cse)
    verdicts = {}
    for p, runs in by_point.items():
        if base_rec is not None:
            base = next((q for q in base_rec["points"] if q["id"] == p), None)
            if base is not None:
                runs = [{"id": f"{p}__base", "point": p, "variant": "base", "role": "base", **{k: base.get(k) for k in ("outcome", "check", "measurements", "klt_failed", "klt_status", "diagnostics", "error_class")}}, *runs]
        v, basis, flags = endpoint_verdict(runs)
        verdicts[p] = {"verdict": v, "basis": basis, "per_case_flags": flags}
    fleet_pdk = sim_common.fleet_pdk_fields([q.get("runner_pdk") for q in requests], pin)
    pdk_d, tools_d = sim_common.record_pdk_tools(pdk, pin, meta, [c for c in cases if c.get("check")], requests)
    pdk_d.update(fleet_pdk)
    staged = corners_dir.is_dir() and any(p.is_file() for p in corners_dir.rglob("*"))
    if staged:
        evidence_store.store_or_exit(SLUG, record_id, corners_dir)
    record = {
        "record_id": record_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(),
        "supersedes": args.supersedes, "kind": "dr003-endpoint-solver",
        "experiment": {k: man[k] for k in ("slug", "title", "provenance", "provenance_source", "statistical_convention")},
        "reading": {"decision_record": "spec/decision-records/DR-013-assembled-bench-endpoint-check.md",
                    "claim": "Issue #616, DR-013 -- solver/physicality comparison at the suspect endpoints of the assembled-bench DR-003 envelope: the endpoint and its stimulus held fixed while the re-assertion diagnosis's solver discriminators (experiment.json reassert_diagnosis.variants) vary, each a single-corner klt sim request on the same live deck. The per-endpoint verdict (solver/nonphysical artifact | physical design-level failure | physical, single clean release | unresolved) is assigned mechanically by run_ramp_campaign.endpoint_verdict under the re-assertion diagnosis's rules. NOT a spec claim; no ratified ramp envelope exists (DR-003 Sec8)."},
        "source_run_id": meta.get("source_run_id"), "endpoint_record": args.endpoint_record,
        "stimulus": endpoint_stimulus(man), "variants": meta["variants"], "points": meta["points"],
        "pdk": pdk_d, "tools": tools_d, "git": git_info, "requests": requests, "cases": cases, "verdicts": verdicts,
        "absent_coverage": ENDPOINT_ABSENT + [
            "Only the suspect endpoints are re-run; the clean endpoints are not re-graded here.",
            "Solver variants change integration settings only; none changes the circuit, and none removes the temp_core startup nonphysical-branch behaviour of #86 by construction, so a 'no physical-branch run exists' outcome is possible and is reported as unresolved.",
        ],
        "links": {
            "testbench": TB_REL, "manifest": "sim/supply-ramp-top/experiment.json", "driver": "sim/supply-ramp-top/run_ramp_campaign.py",
            "checker": "sim/supply-ramp-top/ramp_checker.py", "decision_record": "spec/decision-records/DR-013-assembled-bench-endpoint-check.md",
            "endpoint_record": f"sim/supply-ramp-top/records/{args.endpoint_record}.md" if args.endpoint_record else None,
            "artifact_manifest": str(evidence_store.manifest_path(SLUG, record_id).relative_to(REPO_ROOT)) if staged else None,
            "artifact_summary": str(evidence_store.summary_path(SLUG, record_id).relative_to(REPO_ROOT)) if staged else None,
            "json": f"sim/supply-ramp-top/records/{record_id}.json", "record": f"sim/supply-ramp-top/records/{record_id}.md",
        },
    }
    rec_dir.mkdir(parents=True, exist_ok=True)
    (rec_dir / f"{record_id}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=float) + "\n")
    (rec_dir / f"{record_id}.md").write_text(render_solver_md(record))
    for p, v in verdicts.items():
        print(f"  {p}: {v['verdict']} -- {v['basis']}")
    print(f"record {record_id}")
    return 0


CASE_HEADER = [
    "| case | klt | checker | transition | n_rel | n_re | runt | prem | t_rel (ms) | isup_end (A) | max dt (us) | physical | violated nodes (t > 0) | note |",
    "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
]


def case_row(cid: str, f: dict) -> str:
    """One row of a per-case outcome table, from ``run_flags``."""
    if not f.get("usable"):
        return f"| {cid} | - | - | - | - | - | - | - | - | - | - | - | - | no gradeable waveform |"
    klt = str(f.get("klt_status")) + (f" ({', '.join(f['klt_failed'])})" if f.get("klt_failed") else "")
    return f"| {cid} | {klt} | {f['outcome']} | {f['transition_verdict']} | {f['n_release']} | {f['n_reassert']} | {f['n_runt']} | {'yes' if f['premature'] else 'no'} | {fmt(f['t_release_s'] and f['t_release_s'] * 1e3, '.4g')} | {fmt(f['isup_end_a'], '.4g')} | {fmt(f['max_dt_s'] * 1e6, '.3g')} | {'ok' if f['physical'] else 'NONPHYSICAL'} | {', '.join(f['violations']) or '-'} | {', '.join(f['fail_codes']) or ','.join(f['transition_fail_codes'])} |"


def render_solver_md(rec: dict) -> str:
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], rec["experiment"]["slug"], rec["experiment"]["title"])
    L.append(f"- **Kind**: solver/physicality comparison at the suspect endpoints of the assembled-bench DR-003 envelope ([DR-013](../../../{rec['reading']['decision_record']}))")
    L.append(f"- **Claim**: {rec['reading']['claim']}")
    L.append(f"- **Companion endpoint record**: `{rec['endpoint_record']}` (run `{rec['source_run_id']}`); every case here is the same live deck at the same endpoint, rate and window, with one solver discriminator changed")
    L += sim_common.render_pdk_tools_repo_state(rec)
    t = rec["tools"]
    L.append(f"- **Fleet runner**: klt `{t['fleet_runner_klt'] or 'not observed'}` / `{t['fleet_ngspice'] or 'not observed'}` (client klt `{t['klt_client']}`)")
    L.append(f"- **Stimulus** (held fixed): rate {rec['stimulus']['rate_v_per_s']:g} V/s, tstop {rec['stimulus']['tstop_s']:.6g} s")
    L.append("- **Solver discriminators**: " + "; ".join(f"`{k}` = {v.get('options') or format('tmax %g s' % v['tmax_s'])}" for k, v in rec["variants"].items()))
    L.append("")
    L.append("## Per-endpoint verdicts")
    L.append("Rules (the re-assertion diagnosis's, asked of the whole landing): *physical design-level failure* = a transition failure on a physical AND resolved run; *solver/nonphysical artifact* = the campaign landing is not clean, at least two physical+resolved runs at the fixed endpoint show one clean release agreeing within 5 %, and no physical+resolved run fails a transition check; *unresolved* = anything else.")
    L.append("")
    for p, v in sorted(rec["verdicts"].items()):
        L.append(f"### {p}: **{v['verdict']}**")
        L.append("")
        L.append(v["basis"])
        L.append("")
    L.append("## Per-case outcomes")
    L.append("`base` is the endpoint campaign's own landing at that point, carried from the companion record; the others are this record's runs. Columns as in the endpoint record.")
    L += CASE_HEADER
    for p, v in sorted(rec["verdicts"].items()):
        L += [case_row(cid, f) for cid, f in v["per_case_flags"].items()]
    L.append("")
    L.append("## Requests")
    L.append("| case | outcome | job id | runner klt | state |")
    L.append("|---|---|---|---|---|")
    for q in rec["requests"]:
        L.append(f"| {q['case']} | {q.get('outcome')} | {q.get('job_id')} | {q.get('runner_klt_version')} | {q.get('state')} |")
    L.append("")
    L.append("## Absent coverage (stated, not hidden)")
    L += [f"- {a}" for a in rec["absent_coverage"]]
    L.append("")
    L += sim_common.record_footer_lines(rec, "sim/supply-ramp-top/run_ramp_campaign.py endpoint-solver")
    return "\n".join(L)


# --------------------------------------------------------------------------
# endpoint retry (issue #810): the refused solver cells again, plus one start from a
# discharged circuit, on the COMMITTED endpoint deck; graded with the earlier runs
# --------------------------------------------------------------------------

RETRY_RECORD_SUFFIX = "endpoint-retry"


def retry_deck(man: dict) -> str:
    """The committed endpoint deck, hash-checked: the bytes the endpoint campaign submitted."""
    spec = man["endpoint_retry"]
    path = REPO_ROOT / spec["deck"]
    if sim_common.file_sha256(path) != spec["deck_sha256"]:
        raise SystemExit(f"{spec['deck']} does not hash as experiment.json endpoint_retry.deck_sha256; refusing to run on other bytes")
    return path.read_text()


def retry_variants(man: dict) -> dict:
    """The declared solver discriminators plus this section's own variants (kept apart from ``reassert_diagnosis``)."""
    return {**solver_variants(man), **{k: dict(v) for k, v in man["endpoint_retry"]["variants"].items()}}


def retry_cases(man: dict, capacity_wait_s: float = 0) -> list[dict]:
    """The declared cells (selected per endpoint, never a variant x point product), with deck and request."""
    base_deck = retry_deck(man)
    variants = retry_variants(man)
    points = {corner_id(*t): {"process": t[0], "temperature_c": t[1], "supply_v": t[2]} for t in endpoint_tuples(man)}
    unknown = sorted(set(man["endpoint_retry"]["cells"]) - set(points))
    if unknown:
        raise SystemExit(f"endpoint_retry.cells names endpoint(s) the endpoint matrix does not declare: {unknown}")
    cases = []
    for point, names in man["endpoint_retry"]["cells"].items():
        for v in names:
            cases.append({"id": f"{point}__{v}", "point": point, "variant": v, "deck": solver_deck(base_deck, variants[v]),
                          "request": solver_request(man, points[point], variants[v], capacity_wait_s)})
    return cases


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def cmd_endpoint_retry_run(args) -> int:
    man = sim_common.load_manifest(MANIFEST)
    cases = retry_cases(man, args.wait_for_capacity)
    if args.dry_run:
        for c in cases:
            print(c["id"], c["request"]["analysis"]["args"])
        return 0
    evidence_store.preflight_or_exit()
    git_info = cr.git_state()
    sim_common.refuse_unsubmittable(git_info, args.allow_dirty)
    run_id, run_dir, now = sim_common.open_run(BUILD, args.run_id, git_info["sha"], reuse="require" if args.run_id else None)
    meta_path = run_dir / "run.json"
    frozen = {c["id"]: {"point": c["point"], "variant": c["variant"], "deck_sha256": _sha(c["deck"]),
                        "request_sha256": _sha(json.dumps(c["request"], sort_keys=True))} for c in retry_cases(man)}
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text())
        if meta.get("cases") != frozen:
            raise SystemExit(f"{meta_path}: the run was opened on different cells, decks or requests; start a new run")
    else:
        meta = {"run_id": run_id, "kind": RETRY_RECORD_SUFFIX, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "git": git_info,
                "klt_client": sim_common.klt_version(), "cases": frozen}
        meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    todo = [c for c in cases if not sim_common.report_usable(run_dir / c["id"] / "report.json", require_corner_result=True)]
    todo.sort(key=lambda c: c["variant"] != "discharged-start")  # the new observation first, should capacity run out
    say(f"run id {run_id}: {len(todo)} of {len(cases)} declared cell(s) without a corner result -> batch fleet")
    results = sim_common.fan_out(
        lambda c: {"id": c["id"], **sim_common.submit_prepared(run_dir / c["id"], c["deck"], c["request"], f"{c['id']} -> batch fleet", c["id"])},
        todo, args.jobs)
    meta.setdefault("submit_results", []).extend(results)
    meta_path.write_text(json.dumps(meta, indent=2) + "\n")
    print(f"raw outputs: {run_dir}")
    return 0


def merge_runs(point: str, base: dict, earlier: list[dict], new: list[dict]) -> list[dict]:
    """The runs behind one endpoint's verdict: campaign landing, earlier solver runs, new runs.

    A new run replaces an earlier cell of the same id only when that cell had no gradeable waveform; a
    graded earlier run is evidence and is never displaced."""
    runs = {f"{point}__base": {"id": f"{point}__base", "point": point, "variant": "base", "role": "base",
                               **{k: base.get(k) for k in ("outcome", "check", "measurements", "klt_failed", "klt_status", "diagnostics", "error_class")}}}
    for r in earlier:
        runs[r["id"]] = {**r, "source": "earlier"}
    for r in new:
        if runs.get(r["id"], {}).get("check") is not None:
            raise SystemExit(f"merge_runs: {r['id']} already has a graded run; it was not a refused cell")
        runs[r["id"]] = {**r, "source": "new"}
    return list(runs.values())


def release_comparison(reference: dict, run: dict) -> dict:
    """Release time of a run against the committed endpoint record's, under the verdict rule's band."""
    import run_reassert_diagnosis as diag  # noqa: PLC0415 -- same import cycle as endpoint_verdict

    ref = reference["check"]["resetn"]["t_release_s"]
    f = run_flags(run)
    got = f.get("t_release_s") if f.get("usable") else None
    diff = None if got is None or ref is None else abs(got - ref) / ((got + ref) / 2)
    return {"run": run["id"], "committed_t_release_s": ref, "t_release_s": got, "relative_difference": diff,
            "band": diag.REL_SPREAD_TOL, "agrees": None if diff is None else diff <= diag.REL_SPREAD_TOL,
            "physical": f.get("physical"), "resolved": f.get("resolved")}


def discharged_comparisons(base_points: list[dict], cases: list[dict]) -> dict:
    """One release comparison per endpoint; a second discharged-start run for an endpoint is refused."""
    base = {q["id"]: q for q in base_points}
    out: dict = {}
    for c in cases:
        if c["variant"] != "discharged-start":
            continue
        if c["point"] in out:
            raise SystemExit(f"refusing to publish: more than one discharged-start run for {c['point']}; one comparison would hide the other")
        out[c["point"]] = release_comparison(base[c["point"]], c)
    return out


def _committed_record(record_id: str, kind: str) -> dict:
    rec = json.loads(cr.committed_blob(f"sim/supply-ramp-top/records/{record_id}.json") or b"null")
    if rec is None or rec.get("kind") != kind:
        raise SystemExit(f"sim/supply-ramp-top/records/{record_id}.json is not a committed {kind} record")
    return rec


def cmd_endpoint_retry_record(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    spec = man["endpoint_retry"]
    run_dir = BUILD / args.run_id
    meta = json.loads((run_dir / "run.json").read_text())
    git_info = cr.git_state()
    sim_common.refuse_unrecordable(git_info, None, args.allow_dirty, False)
    base_rec = _committed_record(spec["endpoint_record"], "dr003-endpoint-envelope")
    solver_rec = _committed_record(spec["solver_record"], "dr003-endpoint-solver")
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    now = datetime.now(timezone.utc)
    record_id = endpoint_record_id(now, git_info["sha"], RETRY_RECORD_SUFFIX)
    rec_dir = HERE / "records"
    corners_dir = evidence_store.stage_dir_for(SLUG, record_id)
    sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", corners_dir, evidence_store.manifest_path(SLUG, record_id)))
    declared = retry_cases(man)
    if set(meta["cases"]) != {c["id"] for c in declared}:
        raise SystemExit("the run's cells are not the manifest's declared cells; every requested case needs an outcome")
    cases, requests = [], []
    for dc in declared:
        cid, d = dc["id"], run_dir / dc["id"]
        base_case = {"id": cid, "point": dc["point"], "variant": dc["variant"], "role": "solver"}
        missing = {**base_case, "check": None, "error_class": "no report", "measurements": {}, "klt_failed": [], "klt_status": None, "diagnostics": []}
        req_rec = {"case": cid, "variant": dc["variant"], "analysis": dc["request"]["analysis"]["args"]}
        requests.append(req_rec)
        if not (d / "netlist.spice").is_file():
            req_rec["outcome"] = "not submitted"
            cases.append({**missing, "outcome": "not submitted", "earlier_attempts": []})
            continue
        if sim_common.file_sha256(d / "netlist.spice") != meta["cases"][cid]["deck_sha256"]:
            raise SystemExit(f"refusing to publish: the deck prepared for {cid} does not hash as the deck frozen at submission")
        att = sim_common.attempt_messages(d, run_dir, REPO_ROOT)
        prepared = json.loads((d / "request.json").read_text())
        prepared.get("batch", {}).pop("capacity_wait_s", None)
        if prepared != dc["request"]:
            raise SystemExit(f"refusing to publish: the request prepared for {cid} differs from what the manifest builds")
        rep, why = sim_common.load_request_report(d, run_dir, REPO_ROOT)
        if rep is None:
            req_rec["outcome"] = why
            cases.append({**missing, "outcome": why, "earlier_attempts": att})
            continue
        bad = sim_common.report_deck_mismatch(d)
        if bad:
            raise SystemExit(f"refusing to publish, nothing published: {bad}")
        req_rec.update(sim_common.fleet_job_fields(rep))
        req_rec["runner_pdk"] = sim_common.runner_pdk(rep)
        req_rec["client_pdk_report"] = (rep.get("provenance") or {}).get("pdk") or {}
        if not rep.get("corners"):
            cases.append({**missing, "outcome": "report without a corner", "earlier_attempts": att})
        for cor in rep.get("corners", []):
            pt = grade_corner(cor, run_dir, corners_dir, cid, write=True)
            cases.append({**pt, **base_case, "earlier_attempts": att})
    verdicts = {}
    for point in spec["cells"]:
        base = next(q for q in base_rec["points"] if q["id"] == point)
        runs = merge_runs(point, base, [c for c in solver_rec["cases"] if c["point"] == point], [c for c in cases if c["point"] == point])
        v, basis, flags = endpoint_verdict(runs)
        verdicts[point] = {"verdict": v, "basis": basis, "per_case_flags": flags, "sources": {r["id"]: r.get("source", "campaign landing") for r in runs},
                           "role": "reference" if point in spec["reference_endpoints"] else "unresolved"}
    comparisons = discharged_comparisons(base_rec["points"], cases)
    missing_cases = [{"case": c["id"], "reason": _missing_reason(c)} for c in cases if not run_flags(c)["usable"]]
    fleet_pdk = sim_common.fleet_pdk_fields([q.get("runner_pdk") for q in requests], pin)
    pdk_d, tools_d = sim_common.record_pdk_tools(pdk, pin, meta, [c for c in cases if c.get("check")], requests)
    pdk_d.update(fleet_pdk)
    staged = corners_dir.is_dir() and any(p.is_file() for p in corners_dir.rglob("*"))
    if staged:
        evidence_store.store_or_exit(SLUG, record_id, corners_dir)
    record = {
        "record_id": record_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(),
        "supersedes": args.supersedes, "kind": "dr003-endpoint-retry",
        "experiment": {k: man[k] for k in ("slug", "title", "provenance", "provenance_source", "statistical_convention")},
        "reading": {"decision_record": "spec/decision-records/DR-013-assembled-bench-endpoint-check.md", "claim": spec["claim"]},
        "source_run_id": args.run_id, "endpoint_record": spec["endpoint_record"], "solver_record": spec["solver_record"],
        "deck": {"path": spec["deck"], "sha256": spec["deck_sha256"]},
        "stimulus": endpoint_stimulus(man), "variants": retry_variants(man), "cells": spec["cells"], "reference_endpoints": spec["reference_endpoints"],
        "pdk": pdk_d, "tools": tools_d, "git": git_info, "requests": requests, "cases": cases, "verdicts": verdicts,
        "release_comparisons": comparisons, "missing_cases": missing_cases,
        "absent_coverage": ENDPOINT_ABSENT + [
            "Only the four unresolved endpoints and the two named reference endpoints are run; the other endpoints are not re-graded here.",
            "The solver variants change integration settings only. `discharged-start` also leaves the deck unchanged but changes the initial state: the transient starts with every node at 0 V (`uic`) instead of from a solved operating point. None changes the circuit.",
            "One discharged-start run per endpoint, at the campaign's own integration settings: it is not crossed with the solver variants.",
        ],
        "links": {
            "testbench": TB_REL, "manifest": "sim/supply-ramp-top/experiment.json", "driver": "sim/supply-ramp-top/run_ramp_campaign.py",
            "checker": "sim/supply-ramp-top/ramp_checker.py", "decision_record": "spec/decision-records/DR-013-assembled-bench-endpoint-check.md",
            "endpoint_record": f"sim/supply-ramp-top/records/{spec['endpoint_record']}.md",
            "solver_record": f"sim/supply-ramp-top/records/{spec['solver_record']}.md",
            "artifact_manifest": str(evidence_store.manifest_path(SLUG, record_id).relative_to(REPO_ROOT)) if staged else None,
            "artifact_summary": str(evidence_store.summary_path(SLUG, record_id).relative_to(REPO_ROOT)) if staged else None,
            "json": f"sim/supply-ramp-top/records/{record_id}.json", "record": f"sim/supply-ramp-top/records/{record_id}.md",
        },
    }
    rec_dir.mkdir(parents=True, exist_ok=True)
    (rec_dir / f"{record_id}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=float) + "\n")
    (rec_dir / f"{record_id}.md").write_text(render_retry_md(record))
    for p, v in verdicts.items():
        print(f"  {p}: {v['verdict']} -- {v['basis']}")
    for p, c in comparisons.items():
        print(f"  {p}: discharged-start release {c['t_release_s']} vs committed {c['committed_t_release_s']} agrees={c['agrees']}")
    print(f"missing: {len(missing_cases)}\nrecord {record_id}")
    return 0


def _missing_reason(case: dict) -> str:
    """Why a requested case is not a result: the refusal code when klt gave one, else what came back."""
    text = str(case.get("outcome"))
    m = re.search(r'"code": "([a-z_]+)"', text)
    if m:
        return m.group(1)
    codes = sorted({d.get("code") for d in case.get("diagnostics") or [] if d.get("severity") == "error" and d.get("code")})
    return ", ".join(codes) or str(case.get("error_class") or text)[:200]


def render_retry_md(rec: dict) -> str:
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], rec["experiment"]["slug"], rec["experiment"]["title"])
    L.append(f"- **Kind**: retry of refused solver cells and a discharged-start check at assembled-bench endpoints ([DR-013](../../../{rec['reading']['decision_record']}))")
    L.append(f"- **Claim**: {rec['reading']['claim']}")
    L.append(f"- **Earlier records**: endpoint `{rec['endpoint_record']}`, solver `{rec['solver_record']}`")
    L.append(f"- **Deck**: `{rec['deck']['path']}` (sha256 `{rec['deck']['sha256']}`), the committed endpoint deck")
    L += sim_common.render_pdk_tools_repo_state(rec)
    t = rec["tools"]
    L.append(f"- **Fleet runner**: klt `{t['fleet_runner_klt'] or 'not observed'}` / `{t['fleet_ngspice'] or 'not observed'}` (client klt `{t['klt_client']}`)")
    L.append(f"- **Stimulus** (held fixed): rate {rec['stimulus']['rate_v_per_s']:g} V/s, tstop {rec['stimulus']['tstop_s']:.6g} s")
    L += ["", "## Per-endpoint verdicts", "`run_ramp_campaign.endpoint_verdict`, unchanged, over the campaign landing, the earlier solver runs and this record's runs.", ""]
    for p, v in sorted(rec["verdicts"].items()):
        L += [f"### {p} ({'reference, already passing' if v['role'] == 'reference' else 'unresolved before this record'}): **{v['verdict']}**", "", v["basis"], ""]
        L.append("Runs behind it: " + ", ".join(f"`{i}` ({s}{'' if v['per_case_flags'][i].get('usable') else ', missing'})" for i, s in v["sources"].items()))
        L.append("")
    L += ["## Discharged-start release time against the committed endpoint record", "",
          "| endpoint | role | committed t_rel (ms) | discharged t_rel (ms) | relative difference | within band | physical | resolved |",
          "|---|---|---|---|---|---|---|---|"]
    for p, c in rec["release_comparisons"].items():
        d = c["relative_difference"]
        L.append(f"| {p} | {rec['verdicts'][p]['role']} | {fmt(c['committed_t_release_s'] and c['committed_t_release_s'] * 1e3, '.5g')} | {fmt(c['t_release_s'] and c['t_release_s'] * 1e3, '.5g')} | "
                 f"{'-' if d is None else f'{d:.3%}'} (band {c['band']:.0%}) | {'-' if c['agrees'] is None else 'yes' if c['agrees'] else 'NO'} | {c['physical']} | {c['resolved']} |")
    L += ["", "## Missing cases (not results)"]
    L += [f"- `{m['case']}`: {m['reason']}" for m in rec["missing_cases"]] or ["None: every requested case returned a gradeable waveform."]
    L += ["", "## Per-case outcomes"] + CASE_HEADER
    for p, v in sorted(rec["verdicts"].items()):
        L += [case_row(cid, f) for cid, f in v["per_case_flags"].items()]
    L += ["", "## Requests", "| case | tran args | outcome | job id | runner klt | state |", "|---|---|---|---|---|---|"]
    for q in rec["requests"]:
        outcome = str(q.get("outcome"))
        L.append(f"| {q['case']} | `{q['analysis']}` | {outcome if len(outcome) < 40 else 'no report'} | {q.get('job_id')} | {q.get('runner_klt_version')} | {q.get('state')} |")
    L += ["", "## Absent coverage (stated, not hidden)"] + [f"- {a}" for a in rec["absent_coverage"]] + [""]
    L += sim_common.record_footer_lines(rec, "sim/supply-ramp-top/run_ramp_campaign.py endpoint-retry")
    return "\n".join(L)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("endpoints", help="DR-003 endpoint envelope on the assembled bench: one bounded, row-tagged 20-point request (issue #616, DR-013)")
    e.add_argument("--run-id")
    e.add_argument("--dry-run", action="store_true", help="print the request and the 20 tuples; submit nothing")
    sim_common.add_capacity_wait_arg(e)
    e.add_argument("--allow-dirty", action="store_true")
    er = sub.add_parser("endpoints-record", help="grade the endpoint run: klt bounds beside the full-resolution checker, write the record and the citable envelope")
    er.add_argument("--run-id", required=True)
    sim_common.add_record_args(er)
    er.add_argument("--allow-dirty", action="store_true")
    es = sub.add_parser("endpoint-solver", help="solver/physicality comparison at the suspect endpoints (single-corner requests on the same deck)")
    es.add_argument("--run-id", required=True, metavar="ENDPOINT-RUN-ID", help="the endpoint run whose prepared deck the variants build on")
    es.add_argument("--solver-run-id")
    es.add_argument("--point", action="append", metavar="POINT-ID", help="one endpoint corner id (default: every declared endpoint)")
    es.add_argument("--variant", action="append", metavar="NAME", help="a reassert_diagnosis variant other than base (default: all)")
    es.add_argument("--jobs", type=int, default=2)
    sim_common.add_capacity_wait_arg(es)
    es.add_argument("--allow-dirty", action="store_true")
    esr = sub.add_parser("endpoint-solver-record", help="grade the solver run and assign the per-endpoint verdicts")
    esr.add_argument("--run-id", required=True, metavar="SOLVER-RUN-ID")
    esr.add_argument("--endpoint-record", required=True, metavar="RECORD-ID", help="the committed endpoint envelope record whose base landings are compared")
    sim_common.add_record_args(esr)
    esr.add_argument("--allow-dirty", action="store_true")
    et = sub.add_parser("endpoint-retry", help="issue #810: the declared refused cells and discharged-start runs on the committed endpoint deck")
    et.add_argument("--run-id", help="reuse a run: only cells without a corner result are re-submitted")
    et.add_argument("--jobs", type=int, default=2)
    et.add_argument("--dry-run", action="store_true", help="print the cells and their tran args; submit nothing")
    sim_common.add_capacity_wait_arg(et)
    et.add_argument("--allow-dirty", action="store_true")
    etr = sub.add_parser("endpoint-retry-record", help="grade the retry with the earlier runs and assign the per-endpoint verdicts")
    etr.add_argument("--run-id", required=True)
    sim_common.add_record_args(etr)
    etr.add_argument("--allow-dirty", action="store_true")
    r = sub.add_parser("run")
    r.add_argument("--variant", action="append", choices=["as-drawn", "diag-mn1-l20"])
    r.add_argument("--jobs", type=int, default=2, help="concurrent fleet submissions (max 2)")
    r.add_argument("--run-id")
    r.add_argument("--netlist-snapshot", metavar="RECORD-ID",
                   help="replay this committed record's own frozen decks (netlist-snapshots/<id>/) byte-for-byte instead of netlisting the live testbench and DUT export; the record then needs --supersedes <id>")
    r.add_argument("--retry-failed", action="store_true", help="re-submit only requests with no usable report (fleet capacity refusals etc.); earlier attempts are archived")
    sim_common.add_capacity_wait_arg(r)
    r.add_argument("--allow-dirty", action="store_true", help="submit from a dirty tree (debugging only; such a run's source revision does not resolve)")
    x = sub.add_parser("crosscheck")
    x.add_argument("--run-id", required=True)
    x.add_argument("--variant", choices=["as-drawn", "diag-mn1-l20"], default="as-drawn")
    c = sub.add_parser("record")
    c.add_argument("--run-id", required=True)
    c.add_argument("--variant", action="append", choices=["as-drawn", "diag-mn1-l20"])
    c.add_argument("--follow-on-file")
    sim_common.add_record_args(c)
    s = sub.add_parser("selftest")
    sim_common.add_record_args(s)
    args = ap.parse_args(argv)
    return {"run": cmd_run, "crosscheck": cmd_crosscheck, "record": cmd_record, "selftest": cmd_selftest,
            "endpoints": cmd_endpoint_run, "endpoints-record": cmd_endpoint_record,
            "endpoint-solver": cmd_endpoint_solver_run, "endpoint-solver-record": cmd_endpoint_solver_record,
            "endpoint-retry": cmd_endpoint_retry_run, "endpoint-retry-record": cmd_endpoint_retry_record}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
