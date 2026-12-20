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

A batch submit failure is reported in the record; there is no local fallback.
"""

from __future__ import annotations

import argparse
import difflib
import functools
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


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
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
    return {"run": cmd_run, "crosscheck": cmd_crosscheck, "record": cmd_record, "selftest": cmd_selftest}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
