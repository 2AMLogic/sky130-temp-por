#!/usr/bin/env python3
"""Driver for the por_comparator VPOR-up / VPOR-down / hysteresis campaign (issue #102).

The process x temperature grid is expressed as ``klt sim`` requests (one request
per sweep rate and bias variant; process and temperature are klt's own corner
axes) and goes to the Spot batch fleet.  This script never launches ngspice over
a grid itself.  The sweep-rate axis is a ``.param rate`` written into one
generated netlist per request, not an extension of sim/bin/corner-run.py.

Stages (each is a subcommand):

  run      build netlists + requests, submit them to the fleet (explicit
           ``--backend batch``); raw outputs stay under sim/build/.
           --axis mc submits the mismatch Monte Carlo supplement instead
           (one request per (process, temperature), N mismatch samples each).
           --replay-record <id> re-submits a committed record's OWN archived
           decks instead of netlisting the live tree (issue #678).
  probe    ONE single-corner LOCAL run (``--backend local``): a debug probe /
           cross-check of the fleet result; never a grid.
  record   extract the edges from every retrieved waveform
           (threshold_extractor.py) and write the append-only evidence:
           netlist snapshots, per-point logs, change-triggered traces,
           markdown + JSON record.  An mc run writes the mismatch-distribution
           record (per-corner mean/sigma, per-sample hysteresis) instead; a
           replay run writes its predecessor comparison beside the results.
  selftest run the extractor on synthetic sweeps with known answers.

A batch submit failure is reported in the record; there is no local fallback.
"""

from __future__ import annotations

import argparse
from collections import Counter
import concurrent.futures
import functools
import gzip
import hashlib
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM_DIR = HERE.parent
REPO_ROOT = SIM_DIR.parent
sys.path.insert(0, str(SIM_DIR / "bin"))
sys.path.insert(0, str(HERE))

import evidence_store  # noqa: E402
import sim_common  # noqa: E402
import threshold_extractor as tx  # noqa: E402

cr = sim_common.load_corner_run()

SLUG = "por-comparator-thresholds"
MANIFEST = HERE / "experiment.json"
BUILD = REPO_ROOT / "sim" / "build" / SLUG
NETLIST_DIR = REPO_ROOT / "design" / "netlist"
MODEL_LIB = sim_common.MODEL_LIB


say = sim_common.say
rate_tag = sim_common.rate_tag
scrub = functools.partial(sim_common.scrub, repo_root=REPO_ROOT)


def corner_id(proc: str, temp: float) -> str:
    return f"{proc}_{cr.fmt_temp(temp)}c"


AXES = ("main", "passive-skew", "mc")


def processes(man: dict, axis: str) -> list[str]:
    """Process sections of one corner axis.  'main' = the 5 MOS corners (the issue's 5x3 grid);
    'passive-skew' = the ll/hh resistor/capacitor sections (tt MOS), a separately-recorded supplement;
    'mc' = the mismatch Monte Carlo sections (the `_mm` libraries, real-bias-core only, issue #348)."""
    if axis == "mc":
        return man["monte_carlo"]["process"]
    return man["corners"]["process"] if axis == "main" else man["corners"]["passive_skew"]["process"]


def all_rates(man: dict) -> list[tuple[float, float | None]]:
    """[(rate, primary_or_None)]: each primary rate followed by its half-rate guard."""
    f = man["rates"]["half_rate_guard_factor"]
    out = []
    for r in man["rates"]["primary_v_per_s"]:
        out += [(r, None), (r * f, r)]
    return out


def tstop_for(rate: float, man: dict) -> float:
    return 2 * man["sweep"]["peak_v"] / rate


# --------------------------------------------------------------------------
# mismatch Monte Carlo supplement (issue #348; --axis mc)
# --------------------------------------------------------------------------


def mc_effective(man: dict, meta_mc: dict | None = None) -> dict:
    """The monte_carlo block this run/record uses: manifest defaults, overridden by the
    run's recorded overrides (issue #455: the fresh-seed tt/ss/ff/sf/fs campaign must be
    a separately-recorded axis without re-editing the shared manifest between run and
    record).  Returns a copy; the manifest itself is never mutated."""
    mc = dict(man["monte_carlo"])
    if meta_mc:
        if meta_mc.get("process_override"):
            mc["process"] = list(meta_mc["process_override"])
        if meta_mc.get("seed_override") is not None:
            mc["seed"] = int(meta_mc["seed_override"])
        if meta_mc.get("n_override") is not None:
            mc["n_per_corner"] = int(meta_mc["n_override"])
    return mc


def mc_control_effective(mc: dict, control: dict | None) -> dict | None:
    """The known-bad control population's monte_carlo block (issue #749), or None when the run declared none.

    Same sections, temperatures, rate, `vary` and startup as the nominal block; only three
    things differ, and each is recorded in run.json: `monte_carlo.mismatch_scale` (klt writes
    the PDK's mismatch switch at `scale` x nominal sigma into every sample's deck), the base
    seed and the draws per corner.  A control sharing a request seed with the nominal
    population would re-draw the nominal realisations, so overlapping request seeds are
    refused here, before anything is submitted."""
    if not control:
        return None
    # `n` is the run flag's shape, `n_per_corner` the block run.json records (the record reads it back)
    out = {**mc, "seed": int(control["seed"]), "n_per_corner": int(control.get("n", control.get("n_per_corner"))),
           "mismatch_scale": float(control["mismatch_scale"])}
    nominal_seeds = {mc_request_seed(mc, o) for _, _, o in mc_units_for(mc)}
    control_seeds = {mc_request_seed(out, o) for _, _, o in mc_units_for(out)}
    if nominal_seeds & control_seeds:
        raise SystemExit("--mc-control-seed: the control population's request seeds overlap the nominal "
                         "population's; the control must draw independent realisations")
    return out


def mc_units_for(mc: dict) -> list[tuple[str, float, int]]:
    """mc_units() from a block alone (the block's own process / temperature lists)."""
    return [(p, t, i + 1) for i, (p, t) in enumerate((p, t) for p in mc["process"] for t in mc["temperature_c"])]


def mc_effective_prose(man: dict, mc: dict) -> dict:
    """Prose fields describing the grid this run/record actually used (issue #481).

    mc_effective() overrides only the numeric grid; the manifest's claim / convention /
    sizing / seed-offset / absent-coverage strings describe the DEFAULT grid.  With no
    effective difference from the manifest these are returned verbatim (default-grid records
    stay byte-identical); otherwise the grid-dependent parts are re-derived from `mc`."""
    d = man["monte_carlo"]
    out = {"claim": man["claim"], "statistical_convention": d["statistical_convention"],
           "request_sizing": d["request_sizing"], "seed_offsets": d["seed_offsets"],
           "absent_coverage": list(man["absent_coverage"])}
    n_note = ("" if mc["n_per_corner"] == d["n_per_corner"] else
              f" [Run override: N = {mc['n_per_corner']} mismatch samples per request; the manifest default is "
              f"N = {d['n_per_corner']}. One request holds all N draws of its corner: the fleet worker runs the "
              f"samples on its local-parallel pool, so the serial bound the default sizing quotes does not apply "
              f"(issue #749).]")
    if mc["process"] == d["process"] and mc["seed"] == d["seed"]:
        if n_note:
            for k in ("statistical_convention", "request_sizing", "seed_offsets"):
                out[k] += n_note
            out["claim"] += n_note
        return out
    units = mc_units(man, mc)
    n, old_n = len(units), len(d["process"]) * len(d["temperature_c"])
    procs, old_procs = "/".join(mc["process"]), "/".join(d["process"])
    unsampled = [p for p in man["corners"]["process"] if p not in mc["process"]]
    old_unsampled = [p for p in man["corners"]["process"] if p not in d["process"]]
    note = (f" [Run override: sections {procs}, base seed {mc['seed']}; the manifest default is "
            f"{old_procs}, base seed {d['seed']}.]") + n_note

    def sections(text: str) -> str:
        old = f"the {'/'.join(old_unsampled)} sections, "
        return text.replace(old, f"the {'/'.join(unsampled)} sections, " if unsampled else "")

    if mc["process"] != d["process"]:
        out["claim"] = man["claim"].replace(f"on {old_procs};", f"on {procs} (run override);")
    out["statistical_convention"] = sections(d["statistical_convention"])
    out["request_sizing"] = d["request_sizing"].replace(f"= {old_n} requests", f"= {n} requests") + note
    head, sep, tail = d["seed_offsets"].partition(". klt derives")
    mapping = ", ".join(f"{p}/{cr.fmt_temp(t)}C -> {mc_request_seed(mc, o)}" for p, t, o in units)
    out["seed_offsets"] = (f"Seed for request k = seed + k, k = 1..{n} in (process, temperature) order: {mapping}" + sep
                           + tail.replace("the six requests", f"the {n} requests").replace("the six realisation sets", f"the {n} realisation sets")
                           + note)
    out["absent_coverage"] = [sections(a).replace(f"{old_procs} sections", f"{procs} sections") for a in man["absent_coverage"]]
    return out


def mc_units(man: dict, mc: dict | None = None) -> list[tuple[str, float, int]]:
    """[(process, temperature, seed_offset)]: one klt request per (process, temperature), never a bigger grid.

    Request sizing (recorded in experiment.json monte_carlo.request_sizing): the measured
    worst-corner cost of the real-bias-core 100 V/s grid is 142 s
    (corners/20261009-054331-79eebd4-real-bias-core/r100/klt-report.json, per-corner
    runtime_s), so one request holds N x 142 s of serial fleet wall clock: N = 20 ->
    2840 s, 21% under the fleet's 3600 s per-job ceiling.  Folding the three temperatures
    into one request would be 60 x 142 s = 8520 s -> batch_job_timeout, the exact failure
    temp-core-accuracy-mc recorded for its first 3000-unit requests.

    The seed offset is distinct per request because klt derives each sample's seed from
    the corner index, which is 0 inside every one-corner request here: a shared base seed
    would re-draw the SAME realisations in all six requests, silently halving the
    effective N behind a full-N claim.  Offset = 1 + index in (process x temperature)
    order, so the six realisation sets are distinct and the mapping is stated in the
    record.
    """
    mc = mc or man["monte_carlo"]
    return [(p, t, i + 1) for i, (p, t) in enumerate((p, t) for p in mc["process"] for t in mc["temperature_c"])]


def mc_request_seed(mc: dict, offset: int) -> int:
    return mc["seed"] + offset


def build_mc_request(proc: str, temp: float, offset: int, mc: dict, man: dict, backend: str, capacity_wait_s: float = 0,
                     mismatch_scale: float | None = None, save_vectors: list[str] | None = None) -> dict:
    """ONE mismatch Monte Carlo request: one `_mm` process section, one temperature, N mismatch samples.

    The `_mm` .lib section turns on the model library's local-mismatch sigmas and klt's
    `monte_carlo` block (vary=mismatch) re-runs the single corner point N times with
    per-sample seeds derived from `seed`.  Local mismatch only -- this is never
    MC_PR_SWITCH global process Monte Carlo.

    `mismatch_scale` (issue #749) is the known-bad control's only difference from the nominal
    request: klt writes the sky130 mismatch switch at `scale` x nominal sigma into every
    sample's deck and echoes it on the report (`environment.monte_carlo.mismatch_scale`).

    `save_vectors` (the enlarged campaign) restricts the saved set to the vectors the extraction
    and the failed-release diagnostics read (`MC_SAVE_VECTORS`): the simulation, the circuit and
    the measurements are unchanged, and every number this record derives is the same; only the
    waveform artifact shrinks, so a thousand draws per corner stay storable and reducible."""
    sw = man["sweep"]
    rate = mc["rate_v_per_s"]
    tstop = tstop_for(rate, man)
    block = {"n": mc["n_per_corner"], "seed": mc_request_seed(mc, offset), "vary": mc["vary"]}
    if mismatch_scale is not None:
        block["mismatch_scale"] = mismatch_scale
    req = sim_common.base_request(
        "netlist.spice", backend,
        {"process": [f"{proc}_mm"], "supply_v": {"vset": [sw["peak_v"]]}, "temperature_c": [temp]},
        # Issue #474: the supply starts at a physical 0 V, so every node starts at 0 V; `uic` starts the
        # transient from that state instead of a DC operating point that fails to converge on some cold draws.
        {"kind": "tran", "args": f"1u {tstop:.9g} 0 {sw['tmax_s']:.3g}" + (" uic" if mc.get("tran_uic") else "")},
        [
            {"name": "vdd_end", "spice": f".meas tran vdd_end FIND v(vdd) AT={tstop - 1e-6:.9g}", "unit": "V"},
            {"name": "por_raw_max", "spice": ".meas tran por_raw_max MAX v(por_raw)", "unit": "V"},
        ],
        1500, capacity_wait_s,
        monte_carlo=block,
    )
    if save_vectors:
        req["options"]["save_vectors"] = list(save_vectors)
    return req


POPULATIONS = ("nominal", "control")


def mc_dir(run_dir: Path, variant_name: str, proc: str, temp: float, population: str = "nominal") -> Path:
    """One MC request's directory, under the run dir next to the rate-tag dirs the main axis uses.

    The known-bad control population (issue #749) gets its own `mc-control_` prefix so its
    draws, deck and report are never read as the nominal population's."""
    prefix = "mc" if population == "nominal" else "mc-control"
    return run_dir / variant_name / f"{prefix}_{proc}_{cr.fmt_temp(temp)}c"


def holds_requests(run_dir: Path, man: dict) -> bool:
    """The run directory holds at least one request directory of any axis (`<variant>/<request>`); the netlisting
    scratch beside them (`tb/`, `retry/tb/`) is not one."""
    return any(any((run_dir / v).glob("*")) for v in man["variants"])


def holds_mc_work(run_dir: Path) -> bool:
    """The run directory holds at least one mc request directory (`mc_dir`, either population), submitted or not."""
    return any(p.name.startswith(("mc_", "mc-control_")) for p in run_dir.glob("*/*"))


def submit_mc(unit: tuple[str, float, int], variant_name: str, head: str, mc: dict, man: dict, run_dir: Path, capacity_wait_s: float,
              population: str = "nominal", save_vectors: list[str] | None = None) -> dict:
    proc, temp, offset = unit
    netlist = build_netlist(head, man["variants"][variant_name], mc["rate_v_per_s"])
    scale = mc.get("mismatch_scale") if population == "control" else None
    req = build_mc_request(proc, temp, offset, mc, man, "batch", capacity_wait_s, mismatch_scale=scale, save_vectors=save_vectors)
    d = mc_dir(run_dir, variant_name, proc, temp, population)
    label = f"{proc}/{cr.fmt_temp(temp)}C"
    what = f"mismatch samples" + (f" at mismatch_scale {scale:g}" if scale is not None else "")
    res = sim_common.submit_prepared(
        d, netlist, req,
        f"{variant_name} mc {population} {label}: N={mc['n_per_corner']} {what}, seed {req['monte_carlo']['seed']} -> batch fleet",
        f"{variant_name} mc {population} {label}", return_client_timeout=True)
    return {"variant": variant_name, "process": proc, "temperature_c": temp, "population": population,
            "seed_offset": offset, "seed": req["monte_carlo"]["seed"], "n": mc["n_per_corner"],
            "mismatch_scale": scale, **res}


# --------------------------------------------------------------------------
# netlists and requests
# --------------------------------------------------------------------------


def tb_netlist_head(variant: dict, run_dir: Path, pdk) -> str:
    """Netlist the variant's testbench schematic with xschem; keep only the testbench part."""
    return sim_common.netlist_tb_head(HERE / variant["schematic"], run_dir / "tb" / variant["schematic"].split("/")[-1][:-4], pdk)


def build_netlist(head: str, variant: dict, rate: float) -> str:
    dut = ""
    for name in variant["dut_netlists"]:
        # bare name = design/netlist export; a path with "/" is repo-relative (post-layout extracted DUT, issue #124)
        txt = ((REPO_ROOT / name) if "/" in name else (NETLIST_DIR / name)).read_text()
        dut += sim_common.drop_end(txt)
    banner = (
        f"* {SLUG}: generated by sim/{SLUG}/run_thresholds_campaign.py -- do not edit\n"
        f"* sweep rate (V/s, up and down): {rate:g}\n"
        f".param rate={rate:g}\n"
        "* ng_nomodcheck: same setting as sim/spiceinit; carried in the netlist because the\n"
        "* fleet runner ignores options.ngspice_init (see experiment.json ngspice_note)\n"
        + sim_common.NOMODCHECK_CONTROL
    )
    return banner + head + "\n" + dut


def build_request(rate: float, man: dict, backend: str, corners: dict | None = None, capacity_wait_s: float = 0, axis: str = "main") -> dict:
    sw = man["sweep"]
    tstop = tstop_for(rate, man)
    c = man["corners"]
    return sim_common.base_request(
        "netlist.spice", backend,
        corners
        or {
            "process": processes(man, axis),
            "supply_v": {"vset": [sw["peak_v"]]},
            "temperature_c": c["temperature_c"],
        },
        {"kind": "tran", "args": f"1u {tstop:.9g} 0 {sw['tmax_s']:.3g}"},
        [
            {"name": "vdd_end", "spice": f".meas tran vdd_end FIND v(vdd) AT={tstop - 1e-6:.9g}", "unit": "V"},
            {"name": "por_raw_max", "spice": ".meas tran por_raw_max MAX v(por_raw)", "unit": "V"},
        ],
        1500, capacity_wait_s,
    )


def submit(variant_name: str, rate: float, head: str, man: dict, run_dir: Path, capacity_wait_s: float, axis: str = "main") -> dict:
    netlist = build_netlist(head, man["variants"][variant_name], rate)
    req = build_request(rate, man, "batch", capacity_wait_s=capacity_wait_s, axis=axis)
    points = len(processes(man, axis)) * len(man["corners"]["temperature_c"])
    return sim_common.submit_request(variant_name, rate, run_dir, netlist, req, f" ({axis})", points)


# --------------------------------------------------------------------------
# replay of a superseded record's own archived decks (issue #678)
# --------------------------------------------------------------------------


def committed_head() -> str:
    """HEAD's commit hash ("" when git cannot resolve it): the one revision every replay read is held to."""
    return cr.git("rev-parse", "--verify", "HEAD^{commit}") or ""


def snapshot_rel(record_id: str, name: str) -> str:
    return f"sim/{SLUG}/netlist-snapshots/{record_id}/{name}"


def load_predecessor(record_id: str) -> dict:
    """The record a replay re-runs: its `.json` twin as COMMITTED at HEAD, never the working copy.

    Only a committed record is archived evidence a replay may cite -- the rule
    `corner-run.py --netlist-snapshot` applies -- so an edited working copy cannot stand
    in for what the repository shows."""
    head = committed_head()
    blob = cr.committed_blob(f"sim/{SLUG}/records/{record_id}.json", head) if head else None
    if blob is None:
        raise SystemExit(f"--replay-record: sim/{SLUG}/records/{record_id}.json is not committed at HEAD; only a committed record can be replayed")
    old = json.loads(blob)
    if old.get("record_id") != record_id:
        raise SystemExit(f"--replay-record: the committed record names itself {old.get('record_id')!r}, not {record_id!r}")
    if (old.get("matrix") or {}).get("axis") == "mc":
        raise SystemExit("--replay-record: the mismatch-MC axis replays through `run --axis mc` + `record --against-record`; "
                         "--replay-record is for the deterministic corner-matrix records")
    return old


def predecessor_guard_tolerances(old: dict) -> list[float]:
    """The numeric half-rate guard tolerance(s) the predecessor's own rows were graded with (`guard.tolerance_v`).

    The definition TEXT states the tolerance, but the number that graded the rows is the one stored beside each grade;
    a successor graded with another number is not the same grading even when every text matches."""
    return sorted({g["tolerance_v"] for r in old.get("table") or [] if (g := r.get("guard") or {}).get("tolerance_v") is not None})


def replay_agrees_with_manifest(old: dict, man: dict) -> None:
    """Refuse a replay whose predecessor grid the live manifest no longer carries.

    `record` grades a deterministic record with the live manifest's rates, process list
    and temperatures (`analyze_variant`, `point_table`), so a replay is like-for-like
    only while those equal the predecessor's own matrix.  A manifest that has moved on
    is a reason to extend the replay, never to grade the old deck on a new grid."""
    m = old["matrix"]
    live = {"rates_v_per_s": [r for r, _ in all_rates(man)],
            "process": processes(man, m.get("axis", "main")),
            "temperature_c": man["corners"]["temperature_c"], "peak_v": man["sweep"]["peak_v"]}
    for key, value in live.items():
        if m.get(key) != value:
            raise SystemExit(f"--replay-record {old['record_id']}: the live manifest's {key} {value!r} differs from the "
                             f"predecessor's {m.get(key)!r}; the replay would not be graded on the predecessor's grid")
    old_tol, live_tol = predecessor_guard_tolerances(old), man["grading"]["rate_guard_tolerance_v"]
    if old_tol and old_tol != [live_tol]:
        raise SystemExit(f"--replay-record {old['record_id']}: the live manifest's grading.rate_guard_tolerance_v {live_tol!r} V differs from the "
                         f"half-rate guard tolerance the predecessor's rows were graded with ({old_tol!r} V); the replay would not be graded like-for-like")


def replay_units(old: dict) -> list[dict]:
    """One unit per sweep rate of a replayed record: its ARCHIVED deck and request, read from the commit at HEAD.

    The deck is the record's own committed `netlist-snapshots/<record-id>/<variant>_<rate>.spice`
    -- the circuit revision that record ran, whatever the live testbench and DUT exports
    hold today -- so a replay changes the PDK (and the tool versions, which the record
    states beside it) and nothing else.  A snapshot the record did not commit is refused:
    a deck regenerated from the live tree would be a different circuit, not a replay."""
    rid, variant = old["record_id"], old["variant"]["name"]
    folder = f"sim/{SLUG}/netlist-snapshots/{rid}/"
    recorded = (old.get("links") or {}).get("netlist_snapshots")
    if recorded != folder:
        raise SystemExit(f"--replay-record {rid}: the record names no committed netlist snapshot folder ({recorded!r}); its decks cannot be replayed")
    head = committed_head()
    units = []
    for rate in old["matrix"]["rates_v_per_s"]:
        tag = rate_tag(rate)
        deck_rel = snapshot_rel(rid, f"{variant}_{tag}.spice")
        req_rel = snapshot_rel(rid, f"{variant}_{tag}.request.json")
        deck, req = cr.committed_blob(deck_rel, head), cr.committed_blob(req_rel, head)
        if deck is None or req is None:
            raise SystemExit(f"--replay-record {rid}: {deck_rel if deck is None else req_rel} is not committed at HEAD")
        units.append({"rate_v_per_s": rate, "tag": tag, "deck": deck_rel, "deck_text": deck.decode(),
                      "deck_sha256": hashlib.sha256(deck).hexdigest(),
                      "request": req_rel, "request_dict": json.loads(req)})
    return units


def replay_request(predecessor_request: dict, capacity_wait_s: float) -> dict:
    """The predecessor's request with ONE field replaced: `batch.capacity_wait_s`.

    Models, corners, analysis, measurements and options are the predecessor's own, so
    the replay asks the fleet for the same simulation inputs.  The capacity wait is how
    long klt queues for a Spot instance, never a simulation input; the host rule (600 s
    on every batch submit) governs the replay, and the predecessor's own value predates it."""
    req = json.loads(json.dumps(predecessor_request))
    batch = req.setdefault("batch", {})
    if capacity_wait_s:
        batch["capacity_wait_s"] = capacity_wait_s
    else:
        batch.pop("capacity_wait_s", None)
    return req


def request_equivalence(before: dict, after: dict) -> dict:
    """Which top-level request keys differ between the predecessor's request and the replay's (pure).

    `simulation_inputs_identical` holds only while every differing key is `batch` AND
    that block differs in `capacity_wait_s` alone; anything else means the replay did
    not ask the fleet for the predecessor's simulation, and the record says so."""
    bb, ab = before.get("batch") or {}, after.get("batch") or {}
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    batch_changed = sorted(k for k in set(bb) | set(ab) if bb.get(k) != ab.get(k))
    return {"changed_keys": changed, "batch_fields_changed": batch_changed,
            "capacity_wait_s": [bb.get("capacity_wait_s"), ab.get("capacity_wait_s")],
            "simulation_inputs_identical": changed == [] or (changed == ["batch"] and set(batch_changed) <= {"capacity_wait_s"})}


def submit_replay(variant: str, rate: float, unit: dict, predecessor_id: str, run_dir: Path, capacity_wait_s: float) -> dict:
    """Re-submit ONE archived deck + request to the fleet, under run_dir/<variant>/<rate tag> like any other request."""
    req = replay_request(unit["request_dict"], capacity_wait_s)
    res = sim_common.submit_prepared(
        run_dir / variant / unit["tag"], unit["deck_text"], req,
        f"{variant} {unit['tag']} (replay of {predecessor_id}): archived deck sha256 {unit['deck_sha256'][:12]} -> batch fleet",
        f"{variant} {unit['tag']}", return_client_timeout=True)
    return {"variant": variant, "rate": rate, "tag": unit["tag"], **res}


def replay_meta(old: dict, units: list[dict]) -> dict:
    """The `replay` block of a replay run's run.json: what was re-submitted, by sha256."""
    return {"record_id": old["record_id"], "variant": old["variant"]["name"], "axis": old["matrix"].get("axis", "main"),
            "units": [{k: u[k] for k in ("rate_v_per_s", "tag", "deck", "deck_sha256", "request")} for u in units]}


def replay_of_run(args, man: dict) -> tuple[dict, list[dict]] | tuple[None, None]:
    """(predecessor record, replay units) of `run --replay-record`, or (None, None) for an ordinary run."""
    record_id = args.replay_record
    if args.retry_failed and record_id and not (args.run_id and (BUILD / args.run_id / "run.json").is_file()):
        # a replay run writes run.json (binding it to its predecessor) before either rate is submitted, so a retry with
        # none has no original run: refuse before any fan-out rather than submit decks no run.json names
        if not args.run_id or not any((BUILD / args.run_id).glob("*/*")):
            raise SystemExit(f"--replay-record {record_id}: --retry-failed needs the original replay run "
                             f"({'--run-id' if not args.run_id else 'run ' + args.run_id} has no run.json); "
                             "start a fresh replay without --retry-failed")
        raise SystemExit(f"--replay-record {record_id}: run {args.run_id} holds submitted work but no run.json, so its "
                         "predecessor cannot be established; a retry would mix decks of unknown origin. Start a fresh run")
    if args.retry_failed and args.run_id and (BUILD / args.run_id / "run.json").is_file():
        run_of = json.loads((BUILD / args.run_id / "run.json").read_text()).get("replay_of")  # a retry keeps the run's own decks
        if record_id and run_of and record_id != run_of:
            raise SystemExit(f"--replay-record {record_id}: run {args.run_id} is a replay of {run_of}, and a retry re-submits that "
                             "run's own decks only; retry it without --replay-record or with the same record")
        if record_id and not run_of:
            raise SystemExit(f"--replay-record {record_id}: run {args.run_id} is not a replay, and a retry cannot turn it into one")
        record_id = record_id or run_of
    if not record_id:
        return None, None
    if args.axis != "main" or args.variant or args.mc_process or args.mc_seed is not None:
        raise SystemExit("--replay-record takes none of --axis / --variant / --mc-process / --mc-seed: the replayed record's "
                         "own axis, variant and grid are what is re-run")
    old = load_predecessor(record_id)
    replay_agrees_with_manifest(old, man)
    return old, replay_units(old)


METRICS = (("vpor_up", "vup"), ("vpor_down", "vdn"), ("hysteresis", "hys"))
METRIC_LABEL = {"vpor_up": "VPOR-up", "vpor_down": "VPOR-down", "hysteresis": "hysteresis"}
MARGIN_KEYS = ("rail_v", "margin_mv", "vpor_up_max_v", "vpor_up_max_corner", "vpor_up_min_v", "vpor_up_min_corner")
MATRIX_KEYS = ("axis", "process", "temperature_c", "peak_v", "rates_v_per_s", "n_corners")
TOOL_KEYS = ("fleet_ngspice", "fleet_runner_klt", "klt_client")
COMPARISON_CAP = 40  # status / guard / beyond-tolerance changes listed in full; beyond that, counted only


def earlier_attempts_cell(r: dict) -> str:
    """`refused / not established` earlier submit attempts.  A refusal is the fleet's structured capacity refusal; a
    client timeout, interrupted submit or any other failure is an attempt whose execution is not established.  A record
    that predates `refused_earlier_attempts` cannot split them: its total is shown as not established."""
    total = len(r.get("failed_earlier_attempts", []))
    refused = r.get("refused_earlier_attempts")
    return f"0 / {total}" if refused is None and total else f"{refused or 0} / {total - (refused or 0)}"


def _delta(a, b):
    return None if a is None or b is None else b - a


def _changes(key: str, before, after) -> list[str]:
    """`key old -> new` when they differ, `key` alone when they held; None renders as `unknown`."""
    a, b = f"`{before}`" if before is not None else "`unknown`", f"`{after}`" if after is not None else "`unknown`"
    return [key if a == b else f"{key} {a} -> {b}"]


def ran_archived_deck(q: dict, archived_sha256: str) -> bool | None:
    """Did the WORKER execute the archived deck?  True / False on worker evidence, None when there is none.

    The only worker-side evidence is `remote.runner_netlist_closure`, and only when klt marks it
    `netlist_closure_verified_by == "worker"`.  The outer `environment.netlist_sha256` is the submitting client's digest
    of what it staged, so it never answers this; a report without worker evidence leaves execution identity unverified
    (None), not "yes" and not "no"."""
    closure = q.get("runner_netlist_closure_sha256") or []
    if q.get("netlist_closure_verified_by") != "worker" or not closure:
        return None
    return closure == [archived_sha256]


def confirmed_not_executed(q: dict) -> bool:
    """True only for a CONFIRMED pre-launch failure: the fleet's own capacity refusal (the structured `error_code`
    klt printed, never a substring of its message), or no report ever written and no submit attempt on record (no client timeout, no interrupted submit).  A
    client timeout, an unreadable / truncated report or any other klt error leaves it unestablished whether a worker ran."""
    if (q.get("submission") or {}).get("outcome") in sim_common.UNRESOLVED_OUTCOMES:
        return False  # a client timeout, or a submit left `submitting` (interrupted / still in flight): a worker may have run
    if q.get("error_code") == "batch_no_capacity":
        return True
    o = str(q.get("outcome") or "")
    return o.startswith(sim_common.NOT_SUBMITTED) or o == "batch_no_capacity"  # a record written before `error_code` existed


def predecessor_comparison(old: dict, new: dict, units: list[dict], submitted: dict[str, dict],
                           old_reports: list[dict] | None, pin: dict, rate_guard_tolerance_v: float) -> dict:
    """What a replay changed against the record it re-runs, and what it held (pure).

    Every statement is computed from the two records, never asserted: the deck each
    fleet job ran (sha256 of the archived deck against the one the runner reports for
    the same request), the request fields, the corner matrix, the stated definitions
    (which carry the campaign's tolerances), then per corner old / new / delta of the
    three metrics with every status change, the binding corners and the low-rail margin.

    `rate_guard_tolerance_v` is the campaign's ONE stated tolerance.  It is reported as
    the reference scale of the cross-PDK deltas (`corners_beyond_rate_guard_tolerance`),
    a flag for a follow-up and never a grade: no ratified VPOR window exists.
    `old_reports` are the predecessor's own committed per-job klt reports
    (`predecessor_reports()`), or None when it committed none; its fleet-PDK block is
    derived from them here."""
    reqs = {q["tag"]: q for q in new["requests"]}
    decks = []
    for u in units:
        q = reqs.get(u["tag"]) or {}
        closure = q.get("runner_netlist_closure_sha256") or []
        decks.append({
            "rate_v_per_s": u["rate_v_per_s"], "tag": u["tag"], "archived_deck": u["deck"],
            "archived_deck_sha256": u["deck_sha256"], "submitted_deck_sha256": q.get("netlist_sha256_submitted"),
            "client_reported_sha256": q.get("netlist_sha256_client_reported"),
            "runner_netlist_closure_sha256": closure, "netlist_closure_verified_by": q.get("netlist_closure_verified_by"),
            # True: a report loaded.  False: a CONFIRMED pre-launch failure (no report was ever written, or the fleet's own
            # capacity refusal).  None: a result exists but could not be read (truncated / klt error) -- whether a worker ran
            # is not established, so it is never counted or worded as "did not execute".
            "executed": True if q.get("runner_pdk") is not None else (False if confirmed_not_executed(q) else None),
            "runner_ran_archived_deck": ran_archived_deck(q, u["deck_sha256"]),
            "archived_request": u["request"], "job_id": q.get("job_id"), "outcome": q.get("outcome"),
            "error_code": q.get("error_code"), "submission": q.get("submission"),
            "request": request_equivalence(u["request_dict"], submitted.get(u["tag"]) or {}),
        })
    om, nm = old.get("matrix") or {}, new.get("matrix") or {}
    matrix = {"identical": all(om.get(k) == nm.get(k) for k in MATRIX_KEYS),
              "differing_keys": [k for k in MATRIX_KEYS if om.get(k) != nm.get(k)]}
    od, nd = old.get("definitions") or {}, new.get("definitions") or {}
    differing = [k for k in sorted(set(od) | set(nd)) if od.get(k) != nd.get(k)]
    definitions = {"identical": not differing, "differing_keys": differing,
                   "old": {k: od.get(k) for k in differing}, "new": {k: nd.get(k) for k in differing}}
    ot = {r["id"]: r for r in old.get("table") or []}
    rows = []
    for r in new["table"]:
        o = ot.get(r["id"]) or {}
        row = {"id": r["id"], "status_old": o.get("status"), "status_new": r["status"],
               "guard_old": (o.get("guard") or {}).get("grade"), "guard_new": (r.get("guard") or {}).get("grade")}
        for key, fld in METRICS:
            a, b = o.get(fld), r.get(fld)
            row[f"{key}_old_v"], row[f"{key}_new_v"], row[f"{key}_delta_v"] = a, b, _delta(a, b)
        rows.append(row)
    status_changes = [{"id": r["id"], "old": r["status_old"], "new": r["status_new"]} for r in rows if r["status_old"] != r["status_new"]]
    guard_changes = [{"id": r["id"], "old": r["guard_old"], "new": r["guard_new"]} for r in rows if r["guard_old"] != r["guard_new"]]

    # Every (corner, rate) point both records extracted -- the primary-rate table is only one of the two rates, and the
    # half-rate segment is what the guard grade compares against, so a delta hidden there must not read as "none".
    def edge_map(rec: dict) -> dict:
        out = {}
        for pt in rec.get("points") or []:
            ex = pt.get("extract")
            if ex:
                # a metric exists only where the extractor ACCEPTED the edge (`result == "edge"`): an unresolved edge's
                # provisional vdd_v, or a hysteresis computed against one, is not a measurement and never enters a delta
                def accepted(seg):
                    seg = seg or {}
                    return seg.get("vdd_v") if seg.get("result", "edge") == "edge" else None
                up_v, dn_v = accepted(ex.get("up")), accepted(ex.get("down"))
                out[(pt["id"], pt["rate_v_per_s"])] = {"vpor_up": up_v, "vpor_down": dn_v,
                                                       "hysteresis": ex.get("hysteresis_v") if up_v is not None and dn_v is not None else None}
        return out

    oe, ne = edge_map(old), edge_map(new)
    primary_rate = (nm.get("rates_v_per_s") or [None])[0]
    if oe:
        # every (corner, rate) the two matrices define, not only those both records happen to carry an edge for: a point a
        # capacity refusal left without an extract is a comparison that could not be made, and is counted as such
        none_edges = {k: None for k, _ in METRICS}
        keys = sorted({(r["id"], rate) for r in rows for rate in nm.get("rates_v_per_s") or []} | set(ne) | set(oe),
                      key=lambda t: (t[0], -t[1]))
        rate_rows = [{"id": cid, "rate_v_per_s": rate,
                      **{f"{k}_delta_v": _delta(oe.get((cid, rate), none_edges)[k], ne.get((cid, rate), none_edges)[k]) for k, _ in METRICS}}
                     for (cid, rate) in keys]
    else:  # records that carry no per-point extracts: the primary-rate table is all there is to compare
        rate_rows = [{"id": r["id"], "rate_v_per_s": primary_rate, **{f"{k}_delta_v": r[f"{k}_delta_v"] for k, _ in METRICS}} for r in rows]

    # How much of the tolerance comparison could be made: a point is compared only when all three metrics have an edge in
    # both records.  Everything the conclusion says about the tolerance is scoped to these points.
    unmeasured = [{"id": r["id"], "rate_v_per_s": r["rate_v_per_s"]} for r in rate_rows
                  if any(r[f"{k}_delta_v"] is None for k, _ in METRICS)]
    comparison_coverage = {"expected": len(rate_rows), "compared": len(rate_rows) - len(unmeasured), "not_compared": unmeasured,
                           # per metric: a valid edge on both sides of ONE metric is a comparison even when another is missing
                           "per_metric_compared": {k: sum(1 for r in rate_rows if r[f"{k}_delta_v"] is not None) for k, _ in METRICS}}

    def widest(key: str) -> dict | None:
        vals = [(abs(r[f"{key}_delta_v"]), r["id"], r["rate_v_per_s"]) for r in rate_rows if r[f"{key}_delta_v"] is not None]
        if not vals:
            return None
        top = max(vals, key=lambda t: t[0])
        return {"max_abs_delta_v": top[0], "corner": top[1], "rate_v_per_s": top[2]}

    # The exceedance reference is the guard the PREDECESSOR was graded with (its rows store the number); only when the
    # predecessor stored none is this record's tolerance used, and then it is flagged as unverified.
    old_tols = predecessor_guard_tolerances(old)
    guard_tolerance = {"predecessor_v": old_tols, "this_record_v": rate_guard_tolerance_v,
                       "held": (old_tols == [rate_guard_tolerance_v]) if old_tols else None,
                       "edge_resolution_limit_v": tx.MAX_BRACKET_V}
    reference_tol = old_tols[0] if len(old_tols) == 1 else rate_guard_tolerance_v
    beyond = []
    for r in rate_rows:
        over = {k: r[f"{k}_delta_v"] for k, _ in METRICS
                if r[f"{k}_delta_v"] is not None and abs(r[f"{k}_delta_v"]) > reference_tol}
        if over:
            beyond.append({"id": r["id"], "rate_v_per_s": r["rate_v_per_s"], **over})

    def binding_view(b: dict | None) -> dict:
        b = b or {}
        return {"n_ok": b.get("n_ok"), "n_total": b.get("n_total"),
                **{k: {f: b[k][f] for f in ("min_v", "min_corner", "max_v", "max_corner")} for k, _ in METRICS if k in b}}

    ob, nb = binding_view(old.get("binding")), binding_view(new.get("binding"))
    binding = {"old": ob, "new": nb,
               "delta": {k: {"min_delta_v": _delta(ob[k]["min_v"], nb[k]["min_v"]), "max_delta_v": _delta(ob[k]["max_v"], nb[k]["max_v"]),
                             "min_corner_changed": ob[k]["min_corner"] != nb[k]["min_corner"],
                             "max_corner_changed": ob[k]["max_corner"] != nb[k]["max_corner"]}
                         for k, _ in METRICS if k in ob and k in nb}}
    omd, nmd = old.get("margin") or {}, new.get("margin") or {}
    both = omd.get("margin_mv") is not None and nmd.get("margin_mv") is not None
    margin = {"old": {k: omd.get(k) for k in MARGIN_KEYS}, "new": {k: nmd.get(k) for k in MARGIN_KEYS},
              "margin_delta_mv": _delta(omd.get("margin_mv"), nmd.get("margin_mv")),
              "sign_changed": (omd["margin_mv"] > 0) != (nmd["margin_mv"] > 0) if both else None}
    op, npd = old.get("pdk") or {}, new.get("pdk") or {}
    ot_, nt_ = old.get("tools") or {}, new.get("tools") or {}

    def lib_hashes(items, *keys) -> list[str]:
        return sorted({v for it in items or [] for k in keys if (v := (it or {}).get(k))})

    def old_client_libs(reports) -> list[str]:
        """The model-library hashes the predecessor's own reports carry (either field klt has used)."""
        out = set()
        for r in reports or []:
            deck = (r.get("provenance") or {}).get("deck") or {}
            out.add(str(deck.get("content_hash") or "").removeprefix("sha256:"))
            out.add((r.get("environment") or {}).get("models_lib_sha256"))
        return sorted(out - {None, ""})

    old_lib = old_client_libs(old_reports) or lib_hashes(old.get("requests"), "models_lib_sha256_client")
    new_client = lib_hashes(new["requests"], "models_lib_sha256_client")
    new_runner = lib_hashes(new["requests"], "models_lib_sha256_runner")
    # each job against ITS OWN client's hash: a runner that reported nothing is missing evidence, not a mismatch
    # only a request that EXECUTED (its report loaded) is a job; a capacity refusal has no hashes to compare.  A hash that
    # either side did not report makes the pair unavailable -- never a mismatch
    executed = [q for q in new["requests"] if q.get("runner_pdk") is not None]
    per_job = Counter("missing" if not q.get("models_lib_sha256_runner") or not q.get("models_lib_sha256_client") else
                      "match" if q.get("models_lib_sha256_runner") == q.get("models_lib_sha256_client") else "differ"
                      for q in executed)
    runner_cover = {"jobs": len(executed), "matched": per_job["match"], "differed": per_job["differ"],
                    "missing": per_job["missing"]}
    provenance = {
        "open_pdks": {"predecessor_client": op.get("installed_commit"), "successor_client": npd.get("installed_commit"),
                      "successor_fleet": npd.get("fleet_pdk"), "successor_fleet_verdict": npd.get("fleet_matches_pin")},
        "models_lib": {"predecessor_client_sha256": old_lib, "successor_client_sha256": new_client,
                       "successor_runner_sha256": new_runner, "successor_runner_coverage": runner_cover,
                       "client_libraries_identical": bool(old_lib and new_client and old_lib == new_client),
                       "successor_runner_equals_client": bool(runner_cover["jobs"] and runner_cover["matched"] == runner_cover["jobs"])},
        "tools": {k: {"old": ot_.get(k), "new": nt_.get(k)} for k in TOOL_KEYS},
    }
    if old_reports is not None:
        old_fleet = sim_common.fleet_pdk_fields([sim_common.runner_pdk(rep) for rep in old_reports], pin) | {"source": "reports"}
    elif any("runner_pdk" in q for q in old.get("requests") or []):
        # a record minted since issue #678 keeps its raw reports in the artifact store but states each executed
        # runner stamp in its own requests: reduce those with the same reader, so a replay of a replay keeps them
        old_fleet = sim_common.fleet_pdk_fields([q.get("runner_pdk") for q in old["requests"]], pin) | {"source": "requests"}
    else:
        old_fleet = None
    return {
        "record_id": old["record_id"],
        "deck_source": "archived snapshot selected for replay; the live testbench and DUT exports were not netlisted",
        "archived_netlist": {"snapshot_dir": f"sim/{SLUG}/netlist-snapshots/{old['record_id']}/",
                             "live_testbench_not_netlisted": new["variant"]["schematic"]},
        "decks": decks,
        "decks_ran_other_bytes": any(d["runner_ran_archived_deck"] is False for d in decks),
        "decks_all_ran_as_archived": bool(decks) and all(d["runner_ran_archived_deck"] is True for d in decks),
        "decks_execution_verified": bool(decks) and all(d["runner_ran_archived_deck"] is not None for d in decks),
        "decks_execution_unverified": sum(1 for d in decks if d["executed"] is True and d["runner_ran_archived_deck"] is None),
        "decks_not_executed": sum(1 for d in decks if d["executed"] is False),
        "decks_result_unavailable": sum(1 for d in decks if d["executed"] is None),
        "requests_all_equivalent": all(d["request"]["simulation_inputs_identical"] for d in decks),
        "matrix": matrix, "definitions": definitions,
        "rate_guard_tolerance_v": reference_tol, "guard_tolerance": guard_tolerance,
        "corners": rows, "rate_points": rate_rows, "corners_missing_from_successor": sorted(set(ot) - {r["id"] for r in rows}),
        "max_abs_delta": {k: widest(k) for k, _ in METRICS},
        "status_changes": status_changes, "guard_grade_changes": guard_changes,
        "corners_beyond_rate_guard_tolerance": beyond, "comparison_coverage": comparison_coverage,
        "binding": binding, "margin": margin, "provenance": provenance,
        "predecessor_fleet": old_fleet,
    }


def _runner_lib_clause(c: dict) -> str:
    """Summarize per-job library hash matches, mismatches, and missing evidence."""
    n = c["jobs"]
    if n and c["matched"] == n:
        return "every job's runner library sha256 equals its client's (klt's `models_lib_comparison` per request is in the `.json` twin)"
    parts = [f"{c['matched']} of {n} jobs' runner library sha256 equal their client's"]
    if c["differed"]:
        parts.append(f"{c['differed']} DIFFER from their client's")
    if c["missing"]:
        parts.append(f"{c['missing']} lacked a comparable runner/client hash pair (no evidence either way)")
    return ", ".join(parts)


def predecessor_reports(old: dict) -> list[dict] | None:
    """The predecessor's COMMITTED per-job klt reports (None when it committed none).

    A record written before the fleet stamped its PDK carries no `fleet_*` fields, but
    the klt reports it committed under `corners/<record-id>/<rate tag>/klt-report.json`
    still say what each runner named and which library each client resolved.  They are
    read at HEAD and reduced with the same `runner_pdk()` / `fleet_pdk_fields()` every
    record uses, so the predecessor's verdict is derived from its evidence rather than
    assumed from the client's pin."""
    head = committed_head()
    reports = []
    for rate in old["matrix"]["rates_v_per_s"]:
        blob = cr.committed_blob(f"sim/{SLUG}/corners/{old['record_id']}/{rate_tag(rate)}/klt-report.json", head) if head else None
        if blob is None:
            return None
        try:
            reports.append(json.loads(blob))
        except ValueError:
            return None
    return reports


def fleet_models_lib_fields(rec: dict) -> dict:
    """The runner-side model-library coverage of a record, counted from its per-request fields
    (`models_lib_comparison`, `models_lib_sha256_runner`) in the shape `sim_common.fleet_models_lib_evidence()` reads."""
    reqs = [q for q in rec["requests"] if q.get("runner_pdk") is not None]  # executed jobs only, as `fleet_pdk_jobs` counts them
    comparisons = [q.get("models_lib_comparison") or {} for q in reqs]
    return {"fleet_models_lib_jobs": len(reqs),
            "fleet_models_lib_reporting": sum(1 for c in comparisons if c.get("status")),
            "fleet_models_lib_comparison": sim_common.joined_versions(comparisons, "status"),
            "fleet_runner_models_lib_hash_reporting": sum(1 for q in reqs if q.get("models_lib_sha256_runner"))}


def render_fleet_pdk(rec: dict) -> list[str]:
    """The fleet-PDK sentence of a record whose `pdk` block carries the fleet half (records since issue #678).

    The evidence tail and the commit-comparison hand-off are both derived from the runner-side hash and comparison
    each request carries, so a record whose runners reported their own library hash is not rendered as having only
    the client's."""
    pdk = rec["pdk"]
    if "fleet_matches_pin" not in pdk:
        return []
    fleet = {k: pdk[k] for k in ("fleet_pdk", "fleet_pdk_jobs", "fleet_pdk_reporting", "fleet_matches_pin")}
    fleet |= fleet_models_lib_fields(rec)
    return ["## Fleet PDK provenance (the machines that executed this grid)",
            f"- {sim_common.fleet_pdk_sentence(fleet, sim_common.fleet_models_lib_evidence(fleet))}", ""]


def _mv(x) -> str:
    return "n/a" if x is None else f"{x * 1e3:+.2f}"


def _s(x) -> str:
    return "absent" if x is None else f"{x:g}"


def _metric(key: str, x) -> str:
    """A binding value in its table's unit: hysteresis in mV, the two thresholds in V."""
    if x is None:
        return "n/a"
    return f"{x * 1e3:.1f}" if key == "hysteresis" else f"{x:.4f}"


def _row_metric(key: str, r: dict, side: str) -> str:
    return _metric(key, r[f"{key}_{side}_v"])


def _or_unknown(x) -> str:
    return "unknown" if x is None else str(x)


def replay_deck_source(p: dict) -> str:
    """The deck-source sentence, its execution claim gated on the worker evidence of every rate."""
    base = "archived snapshot selected for replay; the live testbench and DUT exports were not netlisted"
    if p.get("decks_ran_other_bytes"):
        return base + "; NOT every job ran the archived bytes (worker-verified closure differs)"
    if p["decks_all_ran_as_archived"]:
        return "archived snapshot replayed byte-for-byte; the live testbench and DUT exports were not netlisted"
    n_ne, n_ua = p.get("decks_not_executed", 0), p.get("decks_result_unavailable", 0)
    if n_ne or n_ua:
        bits = []
        if n_ne:
            bits.append(f"{n_ne} of {len(p['decks'])} job(s) did NOT EXECUTE (confirmed: no report came back)")
        if n_ua:
            bits.append(f"{n_ua} of {len(p['decks'])} job(s) have an unreadable or unavailable result, so whether a worker ran is not established")
        return (base + "; " + "; ".join(bits) + f"; execution identity is unverified for {p['decks_execution_unverified']} that did")
    return base + f"; execution identity is unverified for {p['decks_execution_unverified']} of {len(p['decks'])} job(s)"


def render_predecessor(rec: dict) -> list[str]:
    """The `Predecessor comparison` section of a replay record, every line read from `rec['predecessor']`."""
    p = rec.get("predecessor")
    if not p:
        return []
    rid = p["record_id"]
    tol = p["rate_guard_tolerance_v"]
    an = p["archived_netlist"]
    L = [f"## Predecessor comparison (replay of `{rid}`)", ""]
    like = bool(p["requests_all_equivalent"] and p["decks_all_ran_as_archived"])
    # Source and execution are separate claims: "replayed byte-for-byte" / "like-for-like" hold only on worker evidence.
    L.append(f"- **Deck source**: {replay_deck_source(p)}. Each request re-submitted one deck of `{rid}` from "
             f"`{an['snapshot_dir']}` (sha256 below); the live testbench `{an['live_testbench_not_netlisted']}` and the DUT "
             "exports were NOT netlisted, so the circuit revision is the predecessor's own"
             + (" and the comparison below is like-for-like. What differs is stated under Provenance -- the PDK and the tool "
                "versions, never claimed to be the PDK alone."
                if like else
                ". Like-for-like is NOT established -- see `Decks the fleet ran` below. What differs is stated under Provenance, "
                "and is not claimed to be the PDK alone."))
    if not p["requests_all_equivalent"]:
        ran = "NOT every request is the predecessor's own simulation inputs -- see the table; the comparison below is not like-for-like where they differ."
    elif p.get("decks_ran_other_bytes"):
        ran = "NOT every job ran the archived bytes (worker-verified closure differs) -- see the table; the comparison below is not like-for-like where they differ."
    elif p["decks_all_ran_as_archived"]:
        ran = ("every job's worker-verified netlist closure (`remote.runner_netlist_closure`, `netlist_closure_verified_by: worker`) "
               "equals the archived deck's sha256, and every request is the predecessor's own simulation inputs.")
    elif not p["decks_execution_verified"]:
        n_un, n_ne, n_ua = p["decks_execution_unverified"], p.get("decks_not_executed", 0), p.get("decks_result_unavailable", 0)
        parts = []
        # the client-side statement is derived from the same staged-digest comparison as the table's "submitted = archived" column
        unver = [d for d in p["decks"] if d.get("executed", True) is True and d["runner_ran_archived_deck"] is None]
        eq = [d for d in unver if d["submitted_deck_sha256"] == d["archived_deck_sha256"]]
        ne = [d for d in unver if d["submitted_deck_sha256"] not in (None, d["archived_deck_sha256"])]
        unk = len(unver) - len(eq) - len(ne)
        client = []
        if eq:
            client.append(f"the submitted bytes equal the archived deck (client-side) for {len(eq)}")
        if ne:
            rates = ", ".join(f"{d['rate_v_per_s']:g}" for d in ne)
            client.append(f"the submitted bytes DIFFER from the archived deck for {len(ne)} ({rates} V/s)")
        if unk:
            client.append(f"no staged deck digest exists for {unk}")
        if n_ua:
            parts.append(f"{n_ua} of {len(p['decks'])} job(s) have an unreadable or unavailable result (a truncated or unparseable report or a klt error): "
                         "whether a worker ran them is not established")
        if n_ne:
            parts.append(f"{n_ne} of {len(p['decks'])} job(s) did NOT EXECUTE (a capacity refusal or failed submission: no report, so no "
                         "worker evidence of any kind exists for them; the submitted-deck column is the local digest of the staged file only)")
        if n_un:
            parts.append(f"EXECUTION IDENTITY UNVERIFIED for {n_un} of {len(p['decks'])} job(s): no worker-verified netlist closure came back, "
                         "so " + "; ".join(client) + "; what the worker executed is not evidenced")
        ran = "; ".join(parts) + "; every request is the predecessor's own simulation inputs."
    else:
        ran = "NOT every job ran the archived bytes (worker-verified closure differs) -- see the table; the comparison below is not like-for-like where they differ."  # pragma: no cover - unreachable
    L.append("- **Decks the fleet ran**: " + ran)
    L.append("")
    L.append("| rate (V/s) | archived deck (sha256) | submitted = archived | runner ran archived | job id | outcome | request vs predecessor |")
    L.append("|---|---|---|---|---|---|---|")
    for d in p["decks"]:
        rq = d["request"]
        note = "equivalent" if rq["simulation_inputs_identical"] else "DIFFERS in " + ", ".join(rq["changed_keys"])
        if rq["capacity_wait_s"][0] != rq["capacity_wait_s"][1]:
            note += (f" (only `batch.capacity_wait_s` {_s(rq['capacity_wait_s'][0])} -> {_s(rq['capacity_wait_s'][1])} s: "
                     "a queue wait, never a simulation input)")
        sub = d["submitted_deck_sha256"]
        submitted_cell = "unknown (no staged deck)" if sub is None else "yes" if sub == d["archived_deck_sha256"] else "NO"
        if d.get("executed", True) is None:
            ran_cell = "unavailable (result unreadable; whether it ran is not established)"
        elif d.get("executed", True):
            ran_cell = {True: 'yes (worker closure)', False: 'NO (worker closure differs)', None: 'unverified (no worker closure)'}[d['runner_ran_archived_deck']]
        else:
            ran_cell = "not executed (no report)"
        L.append(f"| {d['rate_v_per_s']:g} | `{d['archived_deck']}` (`{d['archived_deck_sha256'][:16]}...`) | "
                 f"{submitted_cell} | {ran_cell} | {d.get('job_id')} | {d.get('outcome')} | {note} |")
    L.append("")
    mx = p["matrix"]
    L.append("- **Corner matrix**: " + ("held -- axis, process list, temperatures, sweep peak, rates and point count equal the predecessor's."
                                       if mx["identical"] else "DIFFERS in " + ", ".join(mx["differing_keys"]) + "."))
    df = p["definitions"]
    # a twin written before this block existed carries no numeric comparison: it renders as it was written, without a new claim
    gt = p.get("guard_tolerance") or {"predecessor_v": [], "this_record_v": tol, "held": True, "edge_resolution_limit_v": None}
    if df["identical"] and gt["held"] is not False:
        L.append(f"- **Definitions and tolerances**: held -- every measurement-definition text (which states the {tol * 1e3:g} mV "
                 "edge-resolution and half-rate-guard tolerances) equals the predecessor's, and the same extractor and grading code "
                 "graded both records.")
        if gt["held"] is None:
            L.append(f"- **Half-rate guard tolerance**: the predecessor's rows store no numeric `guard.tolerance_v`, so this record's "
                     f"{gt['this_record_v'] * 1e3:g} mV is the exceedance reference and its equality with the predecessor's grading is NOT verified.")
    elif gt["held"] is False:
        L.append("- **Definitions and tolerances**: the half-rate guard tolerance DIFFERS -- the predecessor's rows were graded with "
                 + ", ".join(f"{x * 1e3:g} mV" for x in gt["predecessor_v"]) + f" (`guard.tolerance_v`), this record with {gt['this_record_v'] * 1e3:g} mV; "
                 "its guard grades are not like-for-like, and the exceedance list below uses the predecessor's tolerance"
                 + ("; the measurement-definition texts also DIFFER for " + ", ".join(f"`{k}`" for k in df["differing_keys"]) if not df["identical"] else "") + ".")
    else:
        L.append("- **Definitions and tolerances**: DIFFER for " + ", ".join(f"`{k}`" for k in df["differing_keys"])
                 + " (old and new text in the `.json` twin).")
    if gt.get("edge_resolution_limit_v") is not None:
        L.append(f"- **Edge-resolution limit** (extractor `MAX_BRACKET_V`, a separate quantity from the guard tolerance): {gt['edge_resolution_limit_v'] * 1e3:g} mV "
                 "of VDD between the samples bracketing an edge.")
    oa = p["provenance"]["open_pdks"]
    L.append(f"- **Provenance, open_pdks**: client-resolved pin `{_or_unknown(oa['predecessor_client'])}` -> "
             f"`{_or_unknown(oa['successor_client'])}`; this record's runners: "
             + sim_common.fleet_pdk_clause(oa["successor_fleet"] or "unknown", oa["successor_fleet_verdict"] or "not-reported") + ".")
    held, moved = [], []
    for key in TOOL_KEYS:
        old, new = p["provenance"]["tools"][key]["old"], p["provenance"]["tools"][key]["new"]
        (held if old == new else moved).extend(_changes(key, old, new))
    tools_line = "changed -- " + "; ".join(moved) if moved else "no tool version differs"
    L.append("- **Provenance, tools**: " + tools_line + ("; held -- " + ", ".join(held) if held else "") + ".")
    ml = p["provenance"]["models_lib"]
    old_libs, new_libs = ml["predecessor_client_sha256"], ml["successor_client_sha256"]
    if not old_libs or not new_libs:
        lib_line = ("a model-library hash is missing from one side's klt reports (predecessor client "
                    + (", ".join(f"`{x}`" for x in old_libs) or "none") + "; this record's client "
                    + (", ".join(f"`{x}`" for x in new_libs) or "none") + ")")
    elif ml["client_libraries_identical"]:
        lib_line = (f"the model library file (`sky130.lib.spice`) the two submitting clients resolved is byte-identical "
                    f"(sha256 `{new_libs[0]}` in both records' klt reports)"
                    + "; " + _runner_lib_clause(ml["successor_runner_coverage"])
                    + ". The per-device include files carry no hash in either report: for them the reproduction below is the evidence")
    else:
        lib_line = ("the model library file DIFFERS between the two records' klt reports (predecessor client "
                    + ", ".join(f"`{x}`" for x in old_libs) + "; this record's client " + ", ".join(f"`{x}`" for x in new_libs) + ")")
    L.append(f"- **Provenance, model library**: {lib_line}.")
    pf = p["predecessor_fleet"]
    if pf:
        pf_line = (sim_common.fleet_pdk_clause(pf["fleet_pdk"], pf["fleet_matches_pin"])
                   + (f", derived from the executed runner stamps in `{rid}`'s own per-request records"
                      if pf.get("source") == "requests" else
                      f", derived from the per-job reports committed under `sim/{SLUG}/corners/{rid}/`"))
    else:
        pf_line = (f"`{rid}` committed no per-job klt report to derive a runner stamp from; its client-resolved pin is all "
                   "its record states")
    L.append(f"- **Predecessor's own fleet PDK**: {pf_line}.")
    L.append("")
    L.append(f"### Per-corner old / new (primary rate {rec['matrix']['rates_v_per_s'][0]:g} V/s; delta = successor - predecessor, mV)")
    L.append("| corner | VPOR-up old (V) | new (V) | delta (mV) | VPOR-down old (V) | new (V) | delta (mV) | "
             "hysteresis old (mV) | new (mV) | delta (mV) | guard old | new | status old | new |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in p["corners"]:
        cells = [r["id"]]
        for key, _ in METRICS:
            cells += [_row_metric(key, r, "old"), _row_metric(key, r, "new"), _mv(r[f"{key}_delta_v"])]
        cells += [r["guard_old"] or "-", r["guard_new"] or "-", str(r["status_old"]), str(r["status_new"])]
        L.append("| " + " | ".join(cells) + " |")
    L.append("")
    for cid in p["corners_missing_from_successor"]:
        L.append(f"- corner `{cid}` of the predecessor is ABSENT from this record.")
    L.append("### Deltas, verdicts and tolerance")
    widest = []
    for key, _ in METRICS:
        w = p["max_abs_delta"][key]
        widest.append(f"{METRIC_LABEL[key]} {w['max_abs_delta_v'] * 1e3:.2f} mV at {w['corner']} ({w['rate_v_per_s']:g} V/s)" if w else f"{METRIC_LABEL[key]} n/a")
    L.append("- **Largest absolute delta** (over the corner-and-rate points with a value in both records): " + ", ".join(widest) + ".")
    cov0 = p.get("comparison_coverage")
    if cov0:
        pm0 = cov0.get("per_metric_compared")
        pm0_txt = (" Per metric: " + ", ".join(f"{METRIC_LABEL[k]} {pm0[k]} of {cov0['expected']}" for k in METRIC_LABEL if k in pm0) + "."
                   if pm0 else "")
        L.append(f"- **Comparison coverage**: {cov0['compared']} of {cov0['expected']} (corner, rate) points had VPOR-up, VPOR-down and "
                 "hysteresis edges in both records" + ("." if cov0["compared"] == cov0["expected"] else
                 "; the rest (a missing or refused rate, or an edge the extractor did not find) are not compared on every metric and are listed in the `.json` twin.")
                 + pm0_txt)
    sc = p["status_changes"]
    L.append("- **Status changes**: " + (
        "none -- every corner carries the predecessor's status." if not sc else
        "; ".join(f"`{c['id']}` {c['old']} -> {c['new']}" for c in sc[:COMPARISON_CAP])
        + (f" (and {len(sc) - COMPARISON_CAP} more, in the `.json` twin)" if len(sc) > COMPARISON_CAP else "")))
    gc = p["guard_grade_changes"]
    L.append("- **Half-rate guard grade changes**: " + (
        "none." if not gc else
        "; ".join(f"`{c['id']}` {c['old']} -> {c['new']}" for c in gc[:COMPARISON_CAP])
        + (f" (and {len(gc) - COMPARISON_CAP} more, in the `.json` twin)" if len(gc) > COMPARISON_CAP else "")))
    beyond = p["corners_beyond_rate_guard_tolerance"]
    head = (f"- **Against the campaign's stated tolerance** ({tol * 1e3:g} mV, the half-rate guard's -- the one tolerance this "
            "campaign states, quoted here as the reference scale of the cross-PDK delta, not a ratified VPOR window): ")
    cov = p.get("comparison_coverage")  # a twin written before the coverage count existed renders as it was written
    partial = bool(cov and cov["compared"] < cov["expected"])
    pm = (cov or {}).get("per_metric_compared")
    uniform = bool(pm) and all(pm.get(k) == cov["compared"] for k in pm)  # every metric missing at the same points
    if partial and pm and not uniform:
        # per metric, not all-or-nothing: a metric with an edge in both records at a point WAS compared there
        done = [f"{METRIC_LABEL[k]} at {pm[k]} of {cov['expected']}" for k in METRIC_LABEL if pm.get(k)]
        gone = [METRIC_LABEL[k] for k in METRIC_LABEL if k in pm and not pm[k]]
        scope = (" Assessed: " + (", ".join(done) if done else "no metric") + "; the rest (listed in the `.json` twin) could not be compared"
                 + (f", and {', '.join(gone)} {'was' if len(gone) == 1 else 'were'} unavailable at every point" if gone else "") + ".")
    else:
        scope = (f" Only {cov['compared']} of {cov['expected']} (corner, rate) points had an edge in both records; the other "
                 f"{cov['expected'] - cov['compared']} (listed in the `.json` twin) could not be compared." if partial else "")
    pm_txt = ""
    if cov and pm:
        pm_txt = " Compared per metric: " + ", ".join(f"{METRIC_LABEL[k]} {pm[k]} of {cov['expected']}" for k in METRIC_LABEL if k in pm) + "."
    if beyond:
        listed = ["`" + b["id"] + f"` @ {b['rate_v_per_s']:g} V/s " + ", ".join(f"{METRIC_LABEL[k]} {b[k] * 1e3:+.2f} mV" for k in METRIC_LABEL if k in b)
                  for b in beyond[:COMPARISON_CAP]]
        more = f" (and {len(beyond) - COMPARISON_CAP} more, in the `.json` twin)" if len(beyond) > COMPARISON_CAP else ""
        L.append(head + "; ".join(listed) + more + " -- outside the stated tolerance; a follow-up is required and nothing here relaxes the grading."
                 + (pm_txt if partial else ""))
    elif cov and pm and not any(pm.values()):
        L.append(head + f"**NOT ASSESSED** -- no (corner, rate) point has an accepted edge on both sides for any metric (0 of {cov['expected']} compared), "
                 "so no delta exists to hold against the tolerance, and nothing here supports a claim that it holds.")
    elif cov and cov["compared"] == 0 and not pm:
        L.append(head + f"**NOT ASSESSED** -- no (corner, rate) point has all three edges in both records (0 of {cov['expected']} compared), "
                 "so no delta exists to hold against the tolerance, and nothing here supports a claim that it holds.")
    elif partial:
        L.append(head + "**none among the " + ("deltas" if pm and not uniform else "points") + " compared**"
                 + ("" if pm and not uniform else f" ({cov['compared']} of {cov['expected']})") + f" -- the tolerance is NOT assessed for the rest.{scope}")
    else:
        L.append(head + "**none** -- no (corner, rate) point's old-to-new delta of VPOR-up, VPOR-down or hysteresis, at either swept rate, exceeds it.")
    ob, nb, bd = p["binding"]["old"], p["binding"]["new"], p["binding"]["delta"]
    L.append("")
    L.append("### Binding corners and low-rail margin, old / new")
    L.append(f"Clean, rate-consistent corners: {ob['n_ok']} of {ob['n_total']} (predecessor) -> {nb['n_ok']} of {nb['n_total']} (successor).")
    L.append("")
    L.append("| metric | min old | min new | delta (mV) | min corner old -> new | max old | max new | delta (mV) | max corner old -> new |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for key, _ in METRICS:
        if key not in bd:
            continue
        unit = " mV" if key == "hysteresis" else " V"
        L.append(f"| {METRIC_LABEL[key]}{unit} | {_metric(key, ob[key]['min_v'])} | {_metric(key, nb[key]['min_v'])} | {_mv(bd[key]['min_delta_v'])} | "
                 f"{ob[key]['min_corner']} -> {nb[key]['min_corner']} | {_metric(key, ob[key]['max_v'])} | {_metric(key, nb[key]['max_v'])} | "
                 f"{_mv(bd[key]['max_delta_v'])} | {ob[key]['max_corner']} -> {nb[key]['max_corner']} |")
    mg = p["margin"]
    if mg["old"].get("margin_mv") is not None and mg["new"].get("margin_mv") is not None:
        L.append("")
        L.append(f"Margin vs the DR-001 low rail ({mg['old']['rail_v']:g} V): {mg['old']['margin_mv']:+.0f} mV ({mg['old']['vpor_up_max_corner']}) -> "
                 f"{mg['new']['margin_mv']:+.0f} mV ({mg['new']['vpor_up_max_corner']}), delta {mg['margin_delta_mv']:+.0f} mV; the sign is "
                 + ("CHANGED." if mg["sign_changed"] else "unchanged."))
    L.append("")
    return L


SUBMIT_GIT_FILE = "submit-git.json"


def needs_retry(report: Path) -> bool:
    """``--retry-failed`` work test: no usable report, or one the fleet reclaimed (``interrupted``) with no corner observed."""
    return not sim_common.report_usable(report) or sim_common.report_interrupted(report)


def retry_work(units: list, dir_of) -> list:
    """The ``units`` a ``--retry-failed`` submits again.  A request whose blocking submit ran out of poll budget is attached to first
    (``sim_common.reattach_polled``, nothing submitted); it is submitted again only if that job's answer is a reclaim."""
    out = []
    for u in units:
        d = dir_of(u)
        if d.is_dir():
            sim_common.reattach_polled(d)
        if needs_retry(d / "report.json"):
            out.append(u)
    return out


def stamp_submit_git(d: Path, git_info: dict) -> None:
    """Record the commit a request was just submitted at, in the request's own directory, the moment its submit returns.

    ``run*.json`` is written only after the whole fan-out; a retry interrupted before that write would otherwise leave a
    now-successful job attributable only to an earlier attempt's commit.  Written for every attempt (a refusal, a stderr-only
    refusal included), so the newest file always names the latest attempt's commit."""
    d.mkdir(parents=True, exist_ok=True)
    sim_common._write_atomic(d / SUBMIT_GIT_FILE, json.dumps({"sha": git_info["sha"], "dirty": bool(git_info.get("dirty"))}) + "\n")


def submit_git_of_dir(d: Path) -> str | None:
    f = d / SUBMIT_GIT_FILE
    if not f.is_file():
        return None
    g = json.loads(f.read_text())
    return g["sha"] + (" (DIRTY)" if g.get("dirty") else " (clean)")


def submit_result_key(s: dict) -> tuple:
    """Identity of one submitted request inside a run (deterministic: variant+tag; MC: process+temperature+population)."""
    return (s.get("variant"), s.get("tag"), s.get("process"), s.get("temperature_c"), s.get("population"))


def carry_prior_retry_results(path: Path, results: list[dict]) -> list[dict]:
    """This retry's submit results plus the earlier retries' results this one did not resubmit.

    Every retry rewrites ``run.retry.json``; a later retry that submits nothing (every request already usable) or only
    some of the work must not erase the earlier retry's record of WHICH commit a now-successful request ran at.  A carried
    result keeps its own submit commit in ``git`` (the file's ``git`` describes only its last writer); a result this retry
    resubmitted supersedes the earlier one.
    """
    if not path.is_file():
        return results
    prior = json.loads(path.read_text())
    again = {submit_result_key(r) for r in results}
    carried = [{**s, "git": s.get("git") or prior.get("git")} for s in prior.get("submit_results", [])
               if submit_result_key(s) not in again]
    return carried + results


def submit_git_by_key(run_dir: Path, key_of) -> dict[str, str]:
    """Submit commit of each request that was actually submitted, newest run file last.

    ``key_of(result)`` names the request (None = not one of the requested units).  A result carries its own ``git`` when
    ``carry_prior_retry_results`` kept it across a later retry; otherwise the file's ``git`` is the one it ran at.
    """
    out = {}
    for mf in sorted(run_dir.glob("run*.json"), key=lambda p: p.stat().st_mtime):
        m = json.loads(mf.read_text())
        for s in m.get("submit_results", []):
            key = key_of(s)
            if key is not None and s.get("status") is not None:  # NO-JSON (stderr-only refusal) was still a submit attempt
                g = s.get("git") or m["git"]
                out[key] = g["sha"] + (" (DIRTY)" if g.get("dirty") else " (clean)")
    return out


def cmd_run(args) -> int:
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    man = sim_common.load_manifest(MANIFEST)
    pdk = cr.resolve_pdk(cr.load_pin())
    git_info = cr.git_state()
    sim_common.refuse_unsubmittable(git_info, args.allow_dirty)
    # A retry only ever opens an EXISTING run ("require"): it never creates a run directory, so it can never clean one up
    # either -- a refused retry that raced an initial command's directory creation must not unlink that command's lock
    # file and directory out from under it.
    run_id, run_dir, now = sim_common.open_run(
        BUILD, args.run_id, git_info["sha"], reuse="require" if args.retry_failed else None)
    try:
        # one writer per run ID, from predecessor resolution through publication: an overlapping retry would otherwise
        # select the same unusable work and submit a queued rate twice, and a predecessor read before the lock can be
        # stale by the time the work is selected (run.json may appear in between)
        with sim_common.run_lock(run_dir):
            if args.retry_failed and not (run_dir / "run.json").is_file() and not holds_requests(run_dir, man):
                # A retry that finds no request in its run directory has no original run to retry: netlisting scratch
                # alone does not say what was planned, not even the axis (issue #756).  This is also the window in
                # which an initial command (a replay included) has created the directory but not yet taken the lock or
                # written run.json: selecting work now would submit live decks under a run ID the original is about to
                # bind to archived ones.  Refuse before anything is submitted.
                raise SystemExit(f"--retry-failed: run {run_id} has no run.json and no submitted work, so there is nothing to "
                                 "retry (or its original command has not bound it yet); start a fresh run without --retry-failed")
            old, replay = replay_of_run(args, man)  # (None, None) unless --replay-record, or a retry of one
            return _run_locked(args, man, pdk, git_info, old, replay, run_id, run_dir, now)
    except sim_common.SubmitInFlight as exc:
        raise SystemExit(f"run {run_id} is already being submitted by another command: {exc}")


def _stamped(d: Path, git_info: dict, result: dict) -> dict:
    stamp_submit_git(d, git_info)
    return result


MC_SUBMIT_JOBS_CAP = 8


def _fan_out_mc(fn, units, jobs: int) -> list[dict]:
    """``sim_common.fan_out`` for the mc axis's one-corner requests, with this axis's own bound.

    The shared pool caps at 2 because its requests are multi-corner grids against a
    vCPU-budgeted fleet.  The enlarged one-corner campaign (issue #749) is 30+ blocking
    submits of ONE corner each; two in flight serialise them into hours.  ``--jobs`` above 2
    widens the pool to at most ``MC_SUBMIT_JOBS_CAP`` for this axis only -- each request still
    waits out a capacity refusal through its own ``batch.capacity_wait_s`` -- and at the
    default this is exactly ``sim_common.fan_out``.  Same result contract: units order, an
    exception becomes an ``{"error": ...}`` entry and never abandons the rest."""
    if jobs <= 2:
        return sim_common.fan_out(fn, units, jobs)
    results: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(MC_SUBMIT_JOBS_CAP, jobs)) as ex:
        for unit, fut in [(u, ex.submit(fn, u)) for u in units]:
            try:
                results.append(fut.result())
            except Exception as err:  # noqa: BLE001 -- recorded, never swallowed
                failed = {"error": repr(err)}
                if isinstance(unit, tuple) and len(unit) == 3:
                    failed.update(process=unit[0], temperature_c=unit[1])
                    say(f"[error] submit {unit[0]}/{cr.fmt_temp(unit[1])}C raised: {err!r}")
                else:
                    say(f"[error] submit {unit!r} raised: {err!r}")
                results.append(failed)
    return results


def restore_bound_mc(args, man: dict, bound: dict) -> None:
    """Make a ``--retry-failed`` of an mc run submit exactly what the run's ``run.json`` bound.

    A retry resubmits part of an existing campaign, so the sections, seeds, draw counts, saved
    vectors and the known-bad control come from the bound run, never from the retry's command
    line.  A flag that names a different value is refused before anything is submitted, as is
    a manifest that no longer derives the bound requests."""
    meta_mc = bound.get("monte_carlo") or {}
    mc = mc_effective(man, meta_mc)
    control = meta_mc.get("control")
    ctl = control or {}
    for flag, given, want in (
            ("--mc-process", args.mc_process, mc["process"]), ("--mc-seed", args.mc_seed, mc["seed"]),
            ("--mc-n", args.mc_n, mc["n_per_corner"]),
            ("--mc-control-scale", args.mc_control_scale, ctl.get("mismatch_scale")),
            ("--mc-control-seed", args.mc_control_seed, ctl.get("seed")),
            ("--mc-control-n", args.mc_control_n, ctl.get("n_per_corner"))):
        if given is not None and (list(given) if isinstance(want, list) else given) != want:
            raise SystemExit(f"--retry-failed: {flag} {given} conflicts with the bound run ({want}); "
                             "omit it, a retry takes its settings from run.json")
    def requests(block):
        return [(p, t, mc_request_seed(block, o), block["n_per_corner"]) for p, t, o in mc_units(man, block)]

    blocks = [("nominal", mc, meta_mc)]
    if control:
        blocks.append(("control", mc_control_effective(mc, control), control))
    for name, block, was in blocks:
        planned = [(r["process"], r["temperature_c"], r["seed"], r["n"]) for r in was.get("requests", [])]
        if planned and planned != requests(block):
            raise SystemExit(f"--retry-failed: the manifest no longer derives the bound run's {name} requests")
    for key in ("vary", "rate_v_per_s", "tran_uic"):
        if key in meta_mc and meta_mc[key] != (bool(mc.get(key)) if key == "tran_uic" else mc.get(key)):
            raise SystemExit(f"--retry-failed: the manifest's monte_carlo.{key} differs from the bound run's")
    args.mc_process = meta_mc.get("process_override")
    args.mc_seed = meta_mc.get("seed_override")
    args.mc_n = meta_mc.get("n_override")
    args.mc_control_scale = ctl.get("mismatch_scale")
    args.mc_control_seed = ctl.get("seed")
    args.mc_control_n = ctl.get("n_per_corner")


def _run_locked(args, man, pdk, git_info, old, replay, run_id, run_dir, now) -> int:
    axis = old["matrix"].get("axis", "main") if old else args.axis
    if args.retry_failed and not old and (run_dir / "run.json").is_file():
        axis = json.loads((run_dir / "run.json").read_text()).get("axis", "main")  # a retry keeps the run's own axis
    mc, mc_c, cwork, by_tag, bound = None, None, [], None, None
    if args.retry_failed and not replay and not (run_dir / "run.json").is_file() and (axis == "mc" or holds_mc_work(run_dir)):
        # no bound plan: before issue #756 a control-less run wrote run.json only after its fan-out, so one interrupted
        # mid-fan-out holds submitted work and no plan.  restore_bound_mc never runs for it and the sections, seeds, draws
        # and saved vectors would silently come from THIS command line -- the manifest defaults when the overrides are
        # omitted.  Refuse before anything is submitted rather than resubmit a different population under the run id
        raise SystemExit(f"--retry-failed: run {run_id} has work on disk but no run.json, so the mc plan to retry "
                         "(processes, per-corner seeds, draws per corner, saved vectors) cannot be established; a retry "
                         "would submit the manifest defaults in its place. Start a fresh run")
    if args.retry_failed and axis == "mc" and not replay and (run_dir / "run.json").is_file():
        bound = json.loads((run_dir / "run.json").read_text())
        restore_bound_mc(args, man, bound)
    if replay:
        variants = [old["variant"]["name"]]
        by_tag = {u["tag"]: u for u in replay}
        work = [(variants[0], u["rate_v_per_s"]) for u in replay]
        if args.retry_failed:
            work = retry_work(work, lambda vr: run_dir / vr[0] / rate_tag(vr[1]))
    elif axis == "mc":
        if args.variant:
            raise SystemExit("--axis mc runs only the monte_carlo.variant (real-bias-core); drop --variant")
        variants = [man["monte_carlo"]["variant"]]
        mc = mc_effective(man, {"process_override": args.mc_process, "seed_override": args.mc_seed,
                                "n_override": args.mc_n})
        control = None
        if args.mc_control_scale is not None:
            if args.mc_control_seed is None:
                raise SystemExit("--mc-control-scale needs --mc-control-seed: the control population draws its "
                                 "own realisations from its own base seed")
            control = {"mismatch_scale": args.mc_control_scale, "seed": args.mc_control_seed,
                       "n": args.mc_control_n if args.mc_control_n is not None else mc["n_per_corner"]}
        mc_c = mc_control_effective(mc, control)
        # the enlarged campaign (issue #749): many draws per corner in one request, so each sample's
        # waveform keeps only the vectors the record reads (MC_SAVE_VECTORS)
        save_vectors = list(MC_SAVE_VECTORS) if (mc_c or args.mc_n is not None) else None
        if bound:
            save_vectors = (bound.get("monte_carlo") or {}).get("save_vectors")
        work = list(mc_units(man, mc))
        if mc_c:
            cwork = list(mc_units(man, mc_c))
        if args.retry_failed:
            work = retry_work(work, lambda u: mc_dir(run_dir, variants[0], u[0], u[1]))
            cwork = retry_work(cwork, lambda u: mc_dir(run_dir, variants[0], u[0], u[1], "control"))
    else:
        variants = args.variant or [v for v in man["variants"] if not v.endswith(("-postlayout", "-biaspex"))]  # post-layout variants only on explicit --variant
        work = [(v, r) for v in variants for r, _ in all_rates(man)]
        if args.retry_failed:
            work = retry_work(work, lambda vr: run_dir / vr[0] / rate_tag(vr[1]))
    heads = ({} if replay else
             {v: tb_netlist_head(man["variants"][v], run_dir / ("retry" if args.retry_failed else "."), pdk) for v in variants})
    meta = {
        "run_id": run_id,
        "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "variants": variants,
        "axis": axis,
        "process": mc["process"] if axis == "mc" else processes(man, axis),
        "git": git_info,
        "klt_client": sim_common.klt_version(),
        "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"),
        "work": [list(item) for item in work],
    }
    if replay:
        meta["replay_of"] = old["record_id"]
        meta["replay"] = replay_meta(old, replay)
        meta["capacity_wait_s"] = args.wait_for_capacity
    if axis == "mc":
        meta.update({
            "monte_carlo": {"n_per_corner": mc["n_per_corner"], "seed": mc["seed"], "vary": mc["vary"],
                            **({"save_vectors": save_vectors} if save_vectors else {}),
                            "rate_v_per_s": mc["rate_v_per_s"], "variant": variants[0],
                            "process_override": args.mc_process or None,
                            "seed_override": args.mc_seed,
                            "n_override": args.mc_n,
                            "tran_uic": bool(mc.get("tran_uic")),
                            "requests": [{"process": p, "temperature_c": t, "seed_offset": o, "seed": mc_request_seed(mc, o),
                                          "n": mc["n_per_corner"]} for p, t, o in mc_units(man, mc)],
                            "request_sizing": mc_effective_prose(man, mc)["request_sizing"]},
        })
        if mc_c:
            # the known-bad control population (issue #749): planned before submission, kept in its own
            # request directories, and read by `record` into its own per-corner populations
            meta["monte_carlo"]["control"] = {
                "mismatch_scale": mc_c["mismatch_scale"], "seed": mc_c["seed"], "n_per_corner": mc_c["n_per_corner"],
                "vary": mc_c["vary"],
                "requests": [{"process": p, "temperature_c": t, "seed_offset": o, "seed": mc_request_seed(mc_c, o),
                              "n": mc_c["n_per_corner"]} for p, t, o in cwork]}
            meta["control_work"] = [list(u) for u in cwork]
    n_units = (f"{len(work)} archived deck(s) of {old['record_id']}" if replay else
               f"{len(work)} requests x N={mc['n_per_corner']} mismatch samples" if axis == "mc" else f"{len(work)} request(s)")
    if axis == "mc" and cwork:
        n_units += f" + {len(cwork)} known-bad control requests x N={mc_c['n_per_corner']} (mismatch_scale {mc_c['mismatch_scale']:g})"
    say(f"run id {run_id}: {n_units}")
    if replay and not args.retry_failed:
        # bind the run to its predecessor BEFORE either rate is submitted: an interruption after one rate
        # leaves a run.json whose `replay_of` a retry checks (retry selection reads it)
        sim_common._write_atomic(run_dir / "run.json", json.dumps(meta, indent=2) + "\n")
    if axis == "mc" and not args.retry_failed:
        # bind every mc run to its plan BEFORE anything is submitted (issues #749, #756): the planned draws and seeds
        # per corner, the saved vectors, the control definition when one is declared and the submit commit exist from
        # the first request on, so a run interrupted mid-fan-out -- a control-less one too -- is retried and recorded
        # against what it planned
        sim_common._write_atomic(run_dir / "run.json", json.dumps(meta, indent=2) + "\n")
    if replay:
        results = sim_common.fan_out(
            lambda vr: _stamped(run_dir / vr[0] / rate_tag(vr[1]), git_info,
                                submit_replay(vr[0], vr[1], by_tag[rate_tag(vr[1])], old["record_id"], run_dir, args.wait_for_capacity)),
            work, args.jobs)
    elif axis == "mc":
        results = _fan_out_mc(
            lambda u: _stamped(mc_dir(run_dir, variants[0], u[0], u[1]), git_info,
                               submit_mc(u, variants[0], heads[variants[0]], mc, man, run_dir, args.wait_for_capacity,
                                         save_vectors=save_vectors)), work, args.jobs)
        if cwork:
            # the nominal population first: it is the evidence the yield report is built from, the control only
            # checks that the same extraction and grading would see a degraded design
            results += _fan_out_mc(
                lambda u: _stamped(mc_dir(run_dir, variants[0], u[0], u[1], "control"), git_info,
                                   submit_mc(u, variants[0], heads[variants[0]], mc_c, man, run_dir, args.wait_for_capacity, "control",
                                             save_vectors=save_vectors)),
                cwork, args.jobs)
    else:
        results = sim_common.fan_out(
            lambda vr: _stamped(run_dir / vr[0] / rate_tag(vr[1]), git_info,
                                submit(vr[0], vr[1], heads[vr[0]], man, run_dir, args.wait_for_capacity, axis)), work, args.jobs)
    path = run_dir / ("run.retry.json" if args.retry_failed else "run.json")
    meta["submit_results"] = carry_prior_retry_results(path, results) if args.retry_failed else results
    sim_common._write_atomic(path, json.dumps(meta, indent=2) + "\n")  # old content or all of the new, never truncated
    print(f"raw outputs: {run_dir}")
    return 0


def cmd_probe(args) -> int:
    """One single-corner LOCAL run (debug probe / cross-check)."""
    man = sim_common.load_manifest(MANIFEST)
    pdk = cr.resolve_pdk(cr.load_pin())
    variant = args.variant
    rate = args.rate or man["rates"]["primary_v_per_s"][0]
    run_dir = BUILD / (args.run_id or "probe")
    d = run_dir / "probe" / f"{variant}_{rate_tag(rate)}_{args.process}_{cr.fmt_temp(args.temp)}c"
    d.mkdir(parents=True, exist_ok=True)
    head = tb_netlist_head(man["variants"][variant], d, pdk)
    (d / "netlist.spice").write_text(build_netlist(head, man["variants"][variant], rate))
    req = build_request(
        rate, man, "local",
        corners={"process": [args.process], "supply_v": {"vset": [man["sweep"]["peak_v"]]}, "temperature_c": [args.temp]},
    )
    req["options"]["ngspice_init"] = sim_common.spiceinit_lines(SIM_DIR)
    (d / "request.json").write_text(json.dumps(req, indent=2) + "\n")
    say(f"[probe] one local corner {args.process}/{args.temp}C, {rate:g} V/s, variant {variant}")
    p = sim_common.run_local_probe(d)
    print(f"exit {p.returncode}; report {d / 'report.json'}")
    try:
        rep = json.loads(p.stdout)
        for c in rep.get("corners", []):
            art = c.get("artifacts") or {}
            if art.get("waveform"):
                res = tx.analyze(sim_common.load_wave(Path(art["waveform"])), man["polarity"]["up"], man["polarity"]["down"])
                print(json.dumps({k: res.get(k) for k in ("verdict", "hysteresis_v", "max_vdd_step_v")}, indent=1))
                print("up:", {k: v for k, v in res["up"].items() if k != "edges"})
                print("down:", {k: v for k, v in res["down"].items() if k != "edges"})
    except Exception as err:  # noqa: BLE001
        print("could not analyze probe:", err)
    return 0


# --------------------------------------------------------------------------
# mismatch Monte Carlo statistics reduction (pure; selftest test_mc_statistics.py pins it)
# --------------------------------------------------------------------------


def sigma_resolution(n: int) -> float | None:
    """Relative standard error of a sigma estimated from n samples: 1/sqrt(2(N-1)) (~16% at N = 20).

    Stated as a number in the record, never as prose.  None when fewer than two valid
    samples carry it: the resolution of a sigma that could not be computed is not a
    number either."""
    return 1.0 / math.sqrt(2 * (n - 1)) if n >= 2 else None


def classify_mc_sample(extract: dict | None) -> tuple[bool, str | None]:
    """(valid, exclusion reason) for one MC sample's extractor verdict.

    A sample enters the statistics only with a clean, single, correctly-directed pair of
    edges (verdict OK, hysteresis computed).  A sample graded no_transition,
    multiple_transitions, unresolved or wrong_direction is excluded AND counted via the
    verdict text -- never silently dropped, never folded into a 0 sigma."""
    if extract is None:
        return False, "no waveform retrieved"
    if extract.get("verdict") == "OK" and extract.get("hysteresis_v") is not None:
        return True, None
    return False, extract.get("verdict") or "unextractable waveform"


# Enable/clamp-path diagnostic reduction (issue #401): the netlist already saves
# v(bias_ok) and the comparator-internal nodes; these fields keep them per sample
# instead of discarding them at reduction time, so a failed-release ("no_transition")
# realisation can be attributed to a mechanism from data.
# The v(xbias.*) nodes (issue #455) instrument the OK-detector itself: the input pair's
# gates (NA vs NBTOP -- the R_T drop is the whole settle signal), the TOK tail source,
# the mirror diode (NOKL) and its output (NOKO), the NOKX output-stage node and the
# start-up clamp gate (NKG).  They are conditionally consumed exactly like the others:
# a netlist that does not save them simply reports no fields, never zeros.
MC_DIAG_NODES = (
    "v(bias_ok)", "v(xdut.cmpo)", "v(xdut.n1)", "v(xdut.sns)",
    "v(xbias.na)", "v(xbias.nbtop)", "v(xbias.pb)", "v(xbias.tok)",
    "v(xbias.noko)", "v(xbias.nokl)", "v(xbias.nokx)", "v(xbias.nkg)",
)
# The saved set of an enlarged-campaign request (issue #749): the testbench body's own six
# vectors plus every diagnostic node above, i.e. exactly what write_trace, mc_diag_fields and the
# extractor read.  Nothing the record derives lies outside this list.
MC_SAVE_VECTORS = tuple(dict.fromkeys(
    ("v(vdd)", "v(por_raw)", "v(vref)", "v(ibias)", "v(bias_ok)", "i(bvdd)", "v(xdut.snsb)") + MC_DIAG_NODES))
# Diagnostic classification criteria -- labels on recorded evidence, never thresholds:
# the raw per-sample values are recorded beside every label, so the classification can
# be re-derived from the record without agreeing with the criterion.
# BIAS_OK is bias_core's rail-swing OK output, but it ALSO follows VDD through the weak
# XMO1P pullup whenever NOKX has not turned XMO1N on, so "ever above an absolute level"
# is not an assertion test.  Asserted AT THE PEAK means the at-peak level is a rail
# swing: >= MC_BIAS_OK_ASSERTED_FRAC of the at-peak supply (measured 0.9998 on the
# healthy tt/27C probe; a never-asserted sample holds near 0 against the XMO1N pulldown).
MC_BIAS_OK_ASSERTED_FRAC = 0.9
MC_CMPO_RELEASED_V = 0.5  # CMPO held at VSS by XMDCMPO vs swung toward the VDDA load rail


def mc_diag_fields(wave: dict, tpeak_s: float) -> dict:
    """Per-sample diagnostic fields of the enable/clamp path, from one sample's waveform.

    For each saved node: the sweep max (did it ever get there?) and the value at the
    sweep peak (t = tstop/2, where VDD tops out at its 3.63 V peak), linearly
    interpolated at that time.  `vdd_at_peak_v` is the at-peak supply itself, so the
    BIAS_OK assertion criterion can be stated relative to the actual peak (mismatch or
    not, the sweep peaks at 3.63 V by construction).  Nodes the netlist does not save
    are simply absent -- never invented as 0.  Field names lowercase the node with
    `.` -> `_` (`v(xdut.cmpo)` -> `xdut_cmpo_max_v` / `xdut_cmpo_at_peak_v`)."""
    out: dict = {}
    if "time" not in wave:
        return out
    if "v(vdd)" in wave:
        out["vdd_at_peak_v"] = sim_common.interp_at(wave["time"], wave["v(vdd)"], tpeak_s)
    for col in MC_DIAG_NODES:
        if col not in wave:
            continue
        key = col[2:-1].replace(".", "_")  # strip "v(" ... ")"; flatten subcircuit dots
        out[f"{key}_max_v"] = max(wave[col])
        out[f"{key}_at_peak_v"] = sim_common.interp_at(wave["time"], wave[col], tpeak_s)
    return out


def mc_stuck_class(diag: dict | None) -> str | None:
    """Mechanism class of ONE failed-release realisation, from its diagnostic fields.

    `enable-clamp`: BIAS_OK never asserted -- at the sweep peak its level is not a rail
    swing (below MC_BIAS_OK_ASSERTED_FRAC of the at-peak supply), so BIAS_OKB stayed
    high, XMDCMPO kept CMPO pulled to VSS and XMENSRC kept the load supply VDDA
    disconnected: the comparator never had a chance, whatever its inputs did (the
    issue's leading candidate).  `comparator-stuck`: BIAS_OK asserted (clamp released)
    yet CMPO never rose -- the comparator's own bias/tail path held the output low,
    refuting the enable-path candidate for that realisation.  `extractor-miss`: BIAS_OK
    asserted AND CMPO rose, yet the sweep was graded no_transition -- a contradiction
    against the extractor, flagged, never folded away.  None when the diagnostic data is
    missing: absence of evidence is not evidence of any mechanism."""
    if not diag or diag.get("bias_ok_at_peak_v") is None or diag.get("vdd_at_peak_v") is None:
        return None
    if diag["bias_ok_at_peak_v"] < MC_BIAS_OK_ASSERTED_FRAC * diag["vdd_at_peak_v"]:
        return "enable-clamp"
    cmpo_max = diag.get("xdut_cmpo_max_v")
    if cmpo_max is None:
        return None
    if cmpo_max < MC_CMPO_RELEASED_V:
        return "comparator-stuck"
    return "extractor-miss"


# OK-detector sub-attribution (issue #455): WHERE inside the enable path an
# `enable-clamp` realisation is stuck, from the xbias.* nodes.  The levels below are
# diagnostic labels on recorded evidence (the raw per-sample values sit beside every
# label in the record), measured against the healthy tt/27C operating point
# (TOK 1.96 V, NOKL 0.75 V, NOKO 1.50 V, NOKX 1.8 mV, NKG ~0 V) and the devices'
# threshold magnitudes, not against any spec.
MC_TOK_PRESENT_V = 1.0     # TOK (XMPOK tail source) is delivering headroom
MC_NOKO_DRIVEN_V = 0.5     # NOKO high enough that XMOK2 can conduct (> |Vth|)
MC_NOKX_LOW_V = 0.5        # NOKX discharged (output stage won the ratio fight)
MC_NKG_LOW_V = 0.1         # start-up clamp XMOKC off (XKICK holding NKG down)


def mc_okdet_subclass(diag: dict | None) -> str | None:
    """Sub-mechanism of ONE `enable-clamp` realisation, inside bias_core's OK-detector.

    `first-stage-unbalanced` (the dominant candidate): TOK is present and the clamp is
    off, yet NOKO never rose -- the XMOKA/XMOKB pair + XML1/XML2 mirror stage never
    delivered net current to NOKO, i.e. the mismatch offset of that stage exceeded the
    R_T settle signal.  `output-stage-fight`: NOKO rose but NOKX never discharged --
    XMOK2 vs XMOK2P lost the ratio fight (the issue's alternative candidate).  `tok-
    collapsed`: the XMPOK tail source never delivered headroom.  `clamp-on`: the
    start-up clamp (NKG/XMOKC) was still holding NOKO down.  None when the xbias.*
    nodes were not saved -- the coarse `stuck_class` still applies."""
    if not diag or diag.get("xbias_tok_at_peak_v") is None:
        return None
    tok = diag["xbias_tok_at_peak_v"]
    nkg = diag.get("xbias_nkg_at_peak_v")
    noko = diag.get("xbias_noko_at_peak_v")
    nokx = diag.get("xbias_nokx_at_peak_v")
    if tok is None or noko is None or nokx is None:
        return None
    if tok < MC_TOK_PRESENT_V:
        return "tok-collapsed"
    if nkg is not None and nkg > MC_NKG_LOW_V:
        return "clamp-on"
    if noko < MC_NOKO_DRIVEN_V:
        return "first-stage-unbalanced"
    if nokx > MC_NOKX_LOW_V:
        return "output-stage-fight"
    return "contradiction-nokx-low"


def okdet_attribution(corners: list[dict]) -> dict:
    """Aggregate OK-detector sub-attribution over an MC record's corners (pure).

    Splits the no_transition realisations by their recorded `okdet_class`
    (`mc_okdet_subclass`), and collects the measured settle signal (NBTOP - NA at the
    sweep peak) and NOKO levels of the releasing samples beside the failing ones, so
    the record can state the margin the detector actually had.  An enable-clamp sample
    without xbias.* data is counted as `uninstrumented`, never folded into a class."""
    sub_counts: dict[str | None, int] = {}
    fail_signal, fail_noko, ok_noko, ok_signal = [], [], [], []
    for c in corners:
        for s in c["samples"]:
            if s["valid"]:
                if s.get("xbias_noko_at_peak_v") is not None:
                    ok_noko.append(s["xbias_noko_at_peak_v"])
                if s.get("xbias_nbtop_at_peak_v") is not None and s.get("xbias_na_at_peak_v") is not None:
                    ok_signal.append(s["xbias_nbtop_at_peak_v"] - s["xbias_na_at_peak_v"])
                continue
            if "no_transition" not in (s.get("reason") or ""):
                continue
            if s.get("stuck_class") != "enable-clamp":
                sub = "not-enable-clamp"
            else:
                sub = s.get("okdet_class")
                if sub is None:
                    sub = "uninstrumented"
            sub_counts[sub] = sub_counts.get(sub, 0) + 1
            if s.get("xbias_nbtop_at_peak_v") is not None and s.get("xbias_na_at_peak_v") is not None:
                fail_signal.append(s["xbias_nbtop_at_peak_v"] - s["xbias_na_at_peak_v"])
            if s.get("xbias_noko_at_peak_v") is not None:
                fail_noko.append(s["xbias_noko_at_peak_v"])

    def rng(v):
        return None if not v else {"min": min(v), "max": max(v), "n": len(v)}

    return {
        "sub_counts": sub_counts,
        "n_failed": sum(sub_counts.values()),
        "failing_settle_signal_v": rng(fail_signal),
        "failing_noko_at_peak_v": rng(fail_noko),
        "releasing_noko_at_peak_v": rng(ok_noko),
        "releasing_settle_signal_v": rng(ok_signal),
    }


def corner_mc_stats(samples: list[dict]) -> dict:
    """Mean and sample sigma (Bessel, n-1) of VPOR-up / VPOR-down / hysteresis over the VALID samples of one corner.

    Hysteresis is per sample (VPOR-up - VPOR-down of ONE realisation), never a combination
    of the two marginal sigmas: comparator offset moves both edges of the same
    realisation in the same direction, so the marginal combination overstates the
    hysteresis spread.  N counts valid samples only; the excluded samples stay listed
    with their reasons.  An all-invalid corner is a three-state NO-RESULT -- no mean, no
    sigma, never a spurious sigma = 0.  A corner with no gradeable report at all gets
    result NOT-RUN from the caller (refusal recorded verbatim)."""
    valid = [s for s in samples if s["valid"]]
    out: dict = {
        "n_samples": len(samples),
        "n_valid": len(valid),
        "excluded": [{"sample": s["sample"], "reason": s["reason"]} for s in samples if not s["valid"]],
        "sigma_resolution": sigma_resolution(len(valid)),
    }
    if not valid:
        out["result"] = "NO-RESULT (no valid sample at this corner)"
        out["stats"] = None
        return out
    out["result"] = "OK"
    out["stats"] = {
        key: {"mean_v": statistics.fmean(s[fld] for s in valid),
              "sigma_v": statistics.stdev([s[fld] for s in valid]) if len(valid) > 1 else None}
        for key, fld in (("vpor_up_v", "vup"), ("vpor_down_v", "vdn"), ("hysteresis_v", "hys"))
    }
    return out


REPRO_TOL_V = 1e-4  # 0.1 mV: a seed-for-seed replay is deterministic; anything above this is a difference
REPRO_MISMATCH_CAP = 10  # mismatches listed in full in the record; beyond that, counted only


def mc_reproduction(old: dict, new: dict) -> dict:
    """Seed-for-seed reproduction check of a regenerated MC record against its predecessor.

    Aligns corners by (process, temperature_c) and samples by index, then compares, per
    sample: the three derived seeds, the pass/fail pattern (valid flag + exclusion
    reason verbatim), and the extracted values (vup / vdn / hys / vref_max) within
    REPRO_TOL_V.  Pure; the record renders the result verbatim -- a non-reproduction is
    stated, never quietly re-baselined (issue #401, finding 6's caveat)."""
    fields = ("seed", "process_seed", "mismatch_seed", "valid", "reason", "vup", "vdn", "hys", "vref_max_v")
    tol = {"vup": REPRO_TOL_V, "vdn": REPRO_TOL_V, "hys": REPRO_TOL_V, "vref_max_v": REPRO_TOL_V}
    old_c = {(c["process"], c["temperature_c"]): {s["sample"]: s for s in c["samples"]} for c in old["corners"]}
    mismatches, n_cmp, max_delta = [], 0, None
    seeds_ok = pattern_ok = values_ok = True
    for nc in new["corners"]:
        key = (nc["process"], nc["temperature_c"])
        osmp = old_c.get(key, {})
        for ns in nc["samples"]:
            o = osmp.get(ns["sample"])
            if o is None:
                continue
            n_cmp += 1
            diff = {}
            for f in fields:
                a, b = o.get(f), ns.get(f)
                if f in tol and a is not None and b is not None:
                    d = abs(a - b)
                    max_delta = d if max_delta is None else max(max_delta, d)
                    if d > tol[f]:
                        values_ok = False
                        diff[f] = {"old": a, "new": b}
                elif a != b:
                    if f in ("seed", "process_seed", "mismatch_seed"):
                        seeds_ok = False
                    if f in ("valid", "reason"):
                        pattern_ok = False
                    diff[f] = {"old": a, "new": b}
            if diff:
                mismatches.append({"corner": f"{nc['process']}/{nc['temperature_c']}C", "sample": ns["sample"], "fields": diff})
    # Coverage: the loop above only visits samples the successor HAS, so a successor with no samples (every request timed
    # out) or a missing corner would otherwise compare nothing and still look reproduced.  Every predecessor sample must
    # be present in the successor for the pattern to count as reproduced.
    new_keys = {(c["process"], c["temperature_c"], s["sample"]) for c in new["corners"] for s in c["samples"]}
    old_keys = [(k[0], k[1], i) for k, smp in old_c.items() for i in smp]
    missing = [k for k in old_keys if k not in new_keys]
    new_corner_keys = {(c["process"], c["temperature_c"]) for c in new["corners"] if c["samples"]}
    corners_missing = sorted(f"{p}/{t}C" for (p, t) in old_c if (p, t) not in new_corner_keys)
    covered = bool(old_keys) and not missing
    out = {
        "against": old["record_id"],
        "tol_v": REPRO_TOL_V,
        "corners_compared": sum(1 for c in new["corners"] if (c["process"], c["temperature_c"]) in old_c),
        "samples_expected": len(old_keys),
        "samples_missing": len(missing),
        "corners_missing": corners_missing,
        "samples_compared": n_cmp,
        "seeds_all_match": seeds_ok,
        "pattern_all_match": pattern_ok,
        "values_all_within_tol": values_ok,
        "max_abs_delta_v": max_delta,
        "pattern_reproduced": seeds_ok and pattern_ok and covered,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches[:REPRO_MISMATCH_CAP],
    }
    return out


MC_COMPACT_VALID_FIELDS = ("sample", "corner_id", "klt_status", "runtime_s", "seed", "process_seed", "mismatch_seed",
                           "ngspice", "valid", "reason", "vup", "vdn", "hys", "vref_max_v")
MC_TRACE_VALID_CAP = 20
MC_TRACE_POLICY = (f"compact (issue #749): a valid draw keeps its seeds, status and the three extracted edges; the "
                   f"enable/clamp-path diagnostics are kept for every excluded draw; a per-sample log and a "
                   f"change-triggered trace are staged for every excluded draw and for the first {MC_TRACE_VALID_CAP} "
                   f"valid draws of each corner. The klt report of each request (every draw's own seeds and status) is "
                   f"staged in full beside them, and each corner's samples.csv lists every draw.")


def mc_samples(rep: dict, man: dict, corners_dir: Path, run_dir: Path, compact: bool = False) -> list[dict]:
    """Per-sample extraction of ONE mismatch-MC request's report (one (process, temperature) corner).

    Each sample is its own `corners[]` entry with its own waveform artifact, so VPOR-up /
    VPOR-down are extracted from each realisation's own transient and hysteresis is formed
    WITHIN the sample.  A per-sample log and change-triggered trace are staged as fleet
    evidence; the returned list is sorted by sample index.

    `compact` (the enlarged campaign, issue #749) keeps every field for an excluded draw but
    only `MC_COMPACT_VALID_FIELDS` for a valid one, and stages a trace for every excluded
    draw plus the first `MC_TRACE_VALID_CAP` valid draws of the corner -- a corner of a
    thousand draws would otherwise stage a thousand 270 kB traces to say the same thing.
    Nothing that feeds a statistic is dropped: `vup` / `vdn` / `hys` and the seeds are the
    same numbers either way."""
    out = []
    tpeak_s = 0.5 * tstop_for(man["monte_carlo"]["rate_v_per_s"], man)
    for c in rep["corners"]:
        mcj = c.get("monte_carlo") or {}
        smp = mcj.get("sample_index")
        idx = 0 if smp is None else smp
        art = c.get("artifacts") or {}
        log_text = Path(art["log"]).read_text() if art.get("log") and Path(art["log"]).is_file() else ""
        pt = {
            "sample": smp, "corner_id": c.get("corner_id"), "klt_status": c.get("status"), "runtime_s": c.get("runtime_s"),
            "seed": mcj.get("seed"), "process_seed": mcj.get("process_seed"), "mismatch_seed": mcj.get("mismatch_seed"),
            "ngspice": sim_common.fleet_ngspice(log_text),
            "diagnostics": [{"severity": g.get("severity"), "code": g.get("code"), "message": scrub(g.get("message", ""), run_dir)[:400]} for g in c.get("diagnostics", [])],
        }
        if mcj.get("mismatch_scale") is not None:
            pt["mismatch_scale"] = mcj.get("mismatch_scale")
        wp = Path(art["waveform"]) if art.get("waveform") else None
        wave = None
        if c.get("status") == "error" or wp is None or not wp.is_file():
            pt["extract"] = None
            pt["error_class"] = "klt status error" if c.get("status") == "error" else "no waveform retrieved"
        else:
            wave = sim_common.load_wave(wp)
            pt["extract"] = tx.analyze(wave, man["polarity"]["up"], man["polarity"]["down"])
            if not compact:
                pt["trace_rows"] = write_trace(corners_dir / f"mc{idx}.trace.csv.gz", wave)
            pt["vref_max_v"] = max(wave["v(vref)"]) if "v(vref)" in wave else None
            pt.update(mc_diag_fields(wave, tpeak_s))
        pt["valid"], pt["reason"] = classify_mc_sample(pt["extract"])
        if compact and wave is not None and (not pt["valid"] or idx < MC_TRACE_VALID_CAP):
            pt["trace_rows"] = write_trace(corners_dir / f"mc{idx}.trace.csv.gz", wave)
        pt["stuck_class"] = mc_stuck_class(pt) if not pt["valid"] and "no_transition" in (pt["reason"] or "") else None
        pt["okdet_class"] = mc_okdet_subclass(pt) if pt.get("stuck_class") == "enable-clamp" else None
        ex = pt.get("extract") or {}
        pt["vup"] = ex.get("up", {}).get("vdd_v")
        pt["vdn"] = ex.get("down", {}).get("vdd_v")
        pt["hys"] = ex.get("hysteresis_v")
        lines = [f"# sample: {SLUG} mismatch-mc mc{idx}  corner_id {c.get('corner_id')}",
                 f"# klt status: {c.get('status')}  seed {mcj.get('seed')} (process {mcj.get('process_seed')}, mismatch {mcj.get('mismatch_seed')})  ngspice {pt['ngspice']}",
                 f"# valid: {pt['valid']}" + (f"  reason: {pt['reason']}" if pt["reason"] else "")]
        if pt.get("extract"):
            ex = pt["extract"]
            lines += ["# up: " + json.dumps({k: v for k, v in ex["up"].items() if k != "edges"}),
                      "# down: " + json.dumps({k: v for k, v in ex["down"].items() if k != "edges"}),
                      f"# hysteresis_v: {ex.get('hysteresis_v')}"]
        if any(k.endswith("_max_v") for k in pt):
            lines.append("# diag (issue #401): " + json.dumps({k: pt[k] for k in pt if k.endswith(("_max_v", "_at_peak_v")) or k == "stuck_class"}))
        lines += ["", "# ==== klt diagnostics ===="] + [f"| {d['severity']}/{d['code']}: {d['message']}" for d in pt["diagnostics"]]
        if not compact or not pt["valid"] or idx < MC_TRACE_VALID_CAP:
            corners_dir.mkdir(parents=True, exist_ok=True)
            (corners_dir / f"mc{idx}.log").write_text("\n".join(lines) + "\n")
        if compact and pt["valid"]:
            scale = pt.get("mismatch_scale")
            pt = {k: pt[k] for k in MC_COMPACT_VALID_FIELDS if k in pt}
            if scale is not None:
                pt["mismatch_scale"] = scale
        out.append(pt)
    out.sort(key=lambda s: (s["sample"] is None, s["sample"] or 0))
    return out


# --------------------------------------------------------------------------
# record
# --------------------------------------------------------------------------


def write_trace(path: Path, wave: dict, dv: float = 0.002, anchor_s: float = 0.2e-3) -> int:
    """Change-triggered trace (VDD, POR_RAW, VREF, IBIAS, plus the enable/clamp-path
    diagnostic nodes when the netlist saves them): a row whenever a column moved >= dv,
    or an anchor.  The diagnostic nodes (issue #401) are conditionally included so a
    netlist without the extra `.save` lines still writes the original four-column trace."""
    cols = [c for c in ("time", "v(vdd)", "v(por_raw)", "v(vref)", "v(ibias)") + MC_DIAG_NODES if c in wave]
    rows = sim_common.decimate([wave[c] for c in cols], anchor_s, [None] + [dv] * (len(cols) - 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt") as fh:
        fh.write(",".join(cols) + "\n")
        for r in rows:
            fh.write(",".join(f"{x:.9g}" for x in r) + "\n")
    return len(rows)


def analyze_variant(variant: str, run_dir: Path, man: dict, corners_dir: Path) -> dict:
    points, requests = [], []
    for rate, primary in all_rates(man):
        tag = rate_tag(rate)
        d = run_dir / variant / tag
        rq = {"rate_v_per_s": rate, "tag": tag, "primary_rate": primary, "tstop_s": tstop_for(rate, man)}
        attempts = sim_common.attempt_messages(d, run_dir, REPO_ROOT)
        if attempts:
            rq["failed_earlier_attempts"] = attempts
            rq["refused_earlier_attempts"] = sim_common.refused_attempt_count(d)
        # the local digest of the deck this client staged is local evidence: it exists whether or not the fleet ever ran
        # the job, so a capacity refusal keeps it (None only when no staged file exists)
        rq["netlist_sha256_submitted"] = sim_common.file_sha256(d / "netlist.spice")
        rep, why = sim_common.load_request_report(d, run_dir, REPO_ROOT)
        if rep is None:
            # the cause survives: klt's structured error code and the client's own submission outcome, not only the message
            rq.update(sim_common.request_failure(d, why))
            requests.append(rq)
            continue
        rq.update(sim_common.fleet_job_fields(rep))
        # per-job provenance (issue #678): the PDK install of the machine that RAN this job, the
        # deck it reports against the one submitted, and klt's own library comparison
        rq["runner_pdk"] = sim_common.runner_pdk(rep)
        # `environment.netlist_sha256` is the SUBMITTING client's digest of what it staged (`netlist_sha256_scope: staged`);
        # it is not evidence of what the worker executed.  The worker's own evidence is `remote.runner_netlist_closure`,
        # and only when `remote.netlist_closure_verified_by == "worker"`: a collector accepts a worker report with no closure.
        rq["netlist_sha256_client_reported"] = (rep.get("environment") or {}).get("netlist_sha256")
        rq["netlist_matches_report"] = (rq["netlist_sha256_submitted"] is not None
                                        and rq["netlist_sha256_submitted"] == rq["netlist_sha256_client_reported"])
        remote = (rep.get("environment") or {}).get("remote") or {}
        rq["netlist_closure_verified_by"] = remote.get("netlist_closure_verified_by")
        rq["runner_netlist_closure_sha256"] = [e.get("sha256") for e in remote.get("runner_netlist_closure") or [] if e.get("sha256")]
        rq["models_lib_comparison"] = ((rep.get("environment") or {}).get("remote") or {}).get("models_lib_comparison")
        rq["models_lib_sha256_client"] = (rep.get("environment") or {}).get("models_lib_sha256")
        rq["models_lib_sha256_runner"] = ((rep.get("environment") or {}).get("remote") or {}).get("runner_models_lib_sha256")
        requests.append(rq)
        for c in rep["corners"]:
            proc, temp = c["process"], c["temperature_c"]
            cid = corner_id(proc, temp)
            art = c.get("artifacts") or {}
            log_text = Path(art["log"]).read_text() if art.get("log") and Path(art["log"]).is_file() else ""
            pt = {
                "id": cid, "variant": variant, "rate_v_per_s": rate, "rate_tag": tag, "primary_rate": primary,
                "process": proc, "temperature_c": temp, "klt_status": c.get("status"), "runtime_s": c.get("runtime_s"),
                "ngspice": sim_common.fleet_ngspice(log_text),
                "diagnostics": [{"severity": g.get("severity"), "code": g.get("code"), "message": scrub(g.get("message", ""), run_dir)[:400]} for g in c.get("diagnostics", [])],
            }
            wp = Path(art["waveform"]) if art.get("waveform") else None
            if wp is not None and wp.is_file():
                wave = sim_common.load_wave(wp)
                pt["extract"] = tx.analyze(wave, man["polarity"]["up"], man["polarity"]["down"])
                pt["trace_rows"] = write_trace(corners_dir / tag / f"{cid}.trace.csv.gz", wave)
                pt["vref_end_v"] = wave.get("v(vref)", [None])[-1]
            else:
                pt["extract"] = None
                pt["error_class"] = sim_common.classify_error(c, log_text)
            header = [f"# point: {SLUG} {variant} {tag} {cid}", f"# process={proc} temp={cr.fmt_temp(temp)}C rate={rate:g} V/s tstop={tstop_for(rate, man):.6g}s klt status: {c.get('status')}"]
            (corners_dir / tag).mkdir(parents=True, exist_ok=True)
            (corners_dir / tag / f"{cid}.log").write_text(sim_common.point_log(c, header, run_dir, REPO_ROOT))
            points.append(pt)
    return {"points": points, "requests": requests}


def f3(x, spec=".4f"):
    return "n/a" if x is None else f"{x:{spec}}"


def point_table(man: dict, points: list[dict], procs: list[str] | None = None) -> list[dict]:
    """One row per (process, temperature): primary-rate edges + guard grade. Never drops a corner."""
    prim = man["rates"]["primary_v_per_s"][0]
    half = prim * man["rates"]["half_rate_guard_factor"]
    tol = man["grading"]["rate_guard_tolerance_v"]
    by = {(p["rate_v_per_s"], p["id"]): p for p in points}
    rows = []
    for proc in procs or man["corners"]["process"]:
        for temp in man["corners"]["temperature_c"]:
            cid = corner_id(proc, temp)
            a, b = by.get((prim, cid)), by.get((half, cid))
            row = {"id": cid, "process": proc, "temperature_c": temp}
            ea = (a or {}).get("extract")
            eb = (b or {}).get("extract")
            if not ea:
                row.update(status="NO_RESULT (primary-rate segment: " + ((a or {}).get("error_class") or "not run / no report") + ")",
                           vup=None, vdn=None, hys=None, up_res="-", down_res="-")
            else:
                row.update(vup=ea["up"]["vdd_v"], vdn=ea["down"]["vdd_v"], hys=ea["hysteresis_v"],
                           up_res=ea["up"]["result"], down_res=ea["down"]["result"], max_step_v=ea["max_vdd_step_v"],
                           status="OK" if ea["verdict"] == "OK" else ea["verdict"])
                if eb:
                    g = tx.compare_rates(ea, eb, tol)
                    row["guard"] = g
                    if row["status"] == "OK" and g["grade"] != "consistent":
                        row["status"] = "RATE-DEPENDENT (not graded as a quasi-static result)"
                else:
                    row["guard"] = {"grade": "n/a (no half-rate waveform)"}
                    if row["status"] == "OK":
                        # no guard evidence -> not a graded quasi-static result (kept in the table, out of the binding set)
                        row["status"] = "UNGUARDED (half-rate sweep missing; not graded as a quasi-static result)"
            rows.append(row)
    return rows


def binding(rows: list[dict]) -> dict:
    ok = [r for r in rows if r["vup"] is not None and r["vdn"] is not None and r["hys"] is not None and r["status"] == "OK"]
    out = {"n_ok": len(ok), "n_total": len(rows)}
    if not ok:
        return out
    for key, fld in (("vpor_up", "vup"), ("vpor_down", "vdn"), ("hysteresis", "hys")):
        lo = min(ok, key=lambda r: r[fld])
        hi = max(ok, key=lambda r: r[fld])
        out[key] = {"min_v": lo[fld], "min_corner": lo["id"], "max_v": hi[fld], "max_corner": hi["id"]}
    return out


def serialize_record(record: dict, render=None) -> tuple[str, str]:
    """(`.json` text, `.md` text) of one record, the Markdown rendered from the SERIALIZED record.

    ``sort_keys`` reorders every dict (and ``default=float`` coerces), and ``render_md`` walks some of them in order
    (``definitions``), so rendering the in-memory dict can differ line-for-line from what a reader re-renders from the
    ``.json`` twin.  Rendering the round-tripped record makes the two agree by construction.
    """
    record_json = json.dumps(record, indent=1, sort_keys=True, default=float) + "\n"
    return record_json, (render or render_md)(json.loads(record_json))


def render_md(rec: dict) -> str:
    man = rec["manifest_excerpt"]
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], SLUG, man["title"])
    L.append(f"- **Claim**: {man['claim']}")
    L.append(f"- **Variant**: `{rec['variant']['name']}` -- {rec['variant']['description']}")
    L.append(f"- **Bias treatment**: {rec['variant']['bias_treatment']}")
    duts = ', '.join('`' + (n if '/' in n else 'design/netlist/' + n) + '`' for n in rec['variant']['dut_netlists'])
    L.append(f"- **Netlist provenance**: {rec['variant'].get('provenance') or 'schematic'} (testbench `{rec['variant']['schematic']}`; DUT spliced from {duts})")
    pre = rec.get("predecessor")
    if pre:
        ran = ("ran unchanged" if pre["decks_all_ran_as_archived"] else
               "were selected for replay but NOT every job ran the archived bytes (worker-verified closure differs)" if pre.get("decks_ran_other_bytes") else
               f"were selected for replay; execution identity is unverified for {pre['decks_execution_unverified']} of {len(pre['decks'])} job(s)")
        L.append(f"- **Netlist source**: REPLAY of `{pre['archived_netlist']['snapshot_dir']}` -- the archived decks of `{pre['record_id']}` "
                 f"{ran}; the live testbench `{pre['archived_netlist']['live_testbench_not_netlisted']}` was NOT netlisted "
                 "(see Predecessor comparison)")
    L += sim_common.render_pdk_tools_repo_state(rec)
    rg = rec.get("run_git") or {}
    if rg:
        L.append(f"- **Repo state at fleet-submit time**: `{rg.get('sha')}` on `{rg.get('branch')}`"
                 + (" (working tree DIRTY at submit time)" if rg.get("dirty") else " (clean working tree)")
                 + " -- the commit whose netlists the fleet simulated; the line above is the commit that extracted and wrote this record")
    t = rec["tools"]
    L.append(f"- **Fleet runner**: klt `{t['fleet_runner_klt']}` / `{t['fleet_ngspice']}` (client klt `{t['klt_client']}`); {t['fleet_note']}")
    L.append(f"- **Corner axis**: `{rec['matrix'].get('axis', 'main')}` -- {rec['matrix'].get('axis_note', '').rstrip('.')}. Never merged with the other axis's table.")
    L.append("- **Corner matrix run**: process " + ", ".join(rec["matrix"]["process"]) + "; temperature " + ", ".join(f"{cr.fmt_temp(x)} C" for x in rec["matrix"]["temperature_c"]) +
             f"; VDD is the swept variable (0 -> {rec['matrix']['peak_v']} V -> 0), no separate supply axis; sweep rates {', '.join(f'{r:g}' for r in rec['matrix']['rates_v_per_s'])} V/s (primary + half-rate guard). " +
             f"{rec['matrix']['n_corners']} process x temperature points; full matrix, no subset.")
    L.append("- **Statistical convention**: N/A (corner-matrix check; no mismatch Monte Carlo)")
    L.append("")
    L.append("## Measurement definitions (this campaign; none is a ratified bound)")
    for k, v in rec["definitions"].items():
        L.append(f"- **{k}**: {v}")
    L.append("")
    L.append("## Fleet submissions")
    L.append("| rate (V/s) | tstop (ms) | outcome | job id | runner klt | state | submitted at commit | earlier attempts (refused / not established) |")
    L.append("|---|---|---|---|---|---|---|---|")
    for r in rec["requests"]:
        L.append(f"| {r['rate_v_per_s']:g} | {r['tstop_s'] * 1e3:.4g} | {r.get('outcome')} | {r.get('job_id')} | {r.get('runner_klt_version')} | {r.get('state')} | "
                 f"{r.get('submit_git') or 'unknown'} | {earlier_attempts_cell(r)} |")
    L.append("")
    L += render_fleet_pdk(rec)
    prim = man["primary_rate"]
    L.append(f"## Per-corner results (primary rate {prim:g} V/s; all {len(rec['table'])} process x temperature points)")
    L.append("| corner | VPOR-up (V) | VPOR-down (V) | hysteresis (mV) | up edge | down edge | half-rate guard (up/down delta, mV) | status |")
    L.append("|---|---|---|---|---|---|---|---|")
    for r in rec["table"]:
        g = r.get("guard") or {}
        gtxt = g.get("grade", "-")
        if "up_delta_v" in g and "down_delta_v" in g:
            gtxt += f" ({g['up_delta_v'] * 1e3:+.2f}/{g['down_delta_v'] * 1e3:+.2f})"
        L.append(f"| {r['id']} | {f3(r['vup'])} | {f3(r['vdn'])} | {f3(None if r['hys'] is None else r['hys'] * 1e3, '.1f')} | {r['up_res']} | {r['down_res']} | {gtxt} | {r['status']} |")
    L.append("")
    b = rec["binding"]
    L.append("## Binding-corner table (EVIDENCE for a follow-on DR-003 amendment; not ratified, `spec/` untouched)")
    L.append(f"Computed over the {b['n_ok']} of {b['n_total']} corners with a clean, rate-consistent result.")
    if "vpor_up" in b:
        L.append("| metric | min (V or mV) | corner setting the min | max (V or mV) | corner setting the max |")
        L.append("|---|---|---|---|---|")
        L.append(f"| VPOR-up | {b['vpor_up']['min_v']:.4f} V | {b['vpor_up']['min_corner']} | {b['vpor_up']['max_v']:.4f} V | {b['vpor_up']['max_corner']} |")
        L.append(f"| VPOR-down | {b['vpor_down']['min_v']:.4f} V | {b['vpor_down']['min_corner']} | {b['vpor_down']['max_v']:.4f} V | {b['vpor_down']['max_corner']} |")
        L.append(f"| hysteresis | {b['hysteresis']['min_v'] * 1e3:.1f} mV | {b['hysteresis']['min_corner']} | {b['hysteresis']['max_v'] * 1e3:.1f} mV | {b['hysteresis']['max_corner']} |")
        m = rec["margin"]
        L.append("")
        L.append(f"Margin vs the DR-001 low rail ({m['rail_v']} V): VPOR-up,max = {m['vpor_up_max_v']:.4f} V ({m['vpor_up_max_corner']}) -> margin = rail - max(VPOR-up) = **{m['margin_mv']:+.0f} mV** "
                 f"(a positive number means the rail clears the worst-case-high rising threshold; a NEGATIVE number means VPOR-up exceeds the rail at that corner and the block would not release at the low rail). "
                 f"VPOR-up,min = {m['vpor_up_min_v']:.4f} V ({m['vpor_up_min_corner']}), i.e. {m['vpor_up_min_below_rail_mv']:+.0f} mV below the rail; the DR-001 high rail ({m['rail_hi_v']} V) is {m['vpor_up_max_below_hi_mv']:+.0f} mV above max(VPOR-up). "
                 "The binding side for 'release at the low rail' is max(VPOR-up); the binding side for 'not tripping inside the operating range' is VPOR-down,min.")
    else:
        L.append("No corner produced a clean result; no binding table can be formed.")
    L.append("")
    if rec.get("probe"):
        L.append("## Local single-corner cross-check (`--backend local`)")
        L.append(rec["probe"])
        L.append("")
    L += render_predecessor(rec)
    L.append("## Absent coverage (stated, not hidden)")
    for a in rec["absent_coverage"]:
        L.append(f"- {a}")
    L.append("")
    L += sim_common.record_footer_lines(rec, f"sim/{SLUG}/run_thresholds_campaign.py")
    return "\n".join(L)


# --------------------------------------------------------------------------
# mismatch Monte Carlo record (issue #348)
# --------------------------------------------------------------------------


MC_MARGIN_CONTEXT = (
    "DR-004's margin `2.97 V - max(VPOR-up)` = +257 mV (real-bias-core, ss, 27 C) is a CORNER number "
    "with no sigma attached; the distributions below put a mismatch spread beside it. This is evidence "
    "toward a possible future amendment of that recommendation. It is NOT a spec claim: no threshold is "
    "proposed or ratified here, `spec/` is untouched and DR-004 is not edited."
)


def mc_per_sample_csv(path: Path, samples: list[dict], proc: str, temp: float) -> None:
    cols = ["process", "temperature_c", "sample", "valid", "reason", "vpor_up_v", "vpor_down_v", "hysteresis_v",
            "vref_max_v", "klt_status", "runtime_s", "seed", "process_seed", "mismatch_seed",
            "stuck_class", "okdet_class", "bias_ok_max_v", "bias_ok_at_peak_v", "xdut_cmpo_max_v", "xdut_cmpo_at_peak_v",
            "xdut_n1_at_peak_v", "xdut_sns_at_peak_v",
            "xbias_na_at_peak_v", "xbias_nbtop_at_peak_v", "settle_signal_at_peak_v",
            "xbias_tok_at_peak_v", "xbias_nokl_at_peak_v", "xbias_noko_at_peak_v", "xbias_nokx_at_peak_v",
            "xbias_nkg_at_peak_v", "xbias_pb_at_peak_v"]
    lines = [",".join(cols)]
    for s in samples:
        # a compact valid draw (MC_COMPACT_VALID_FIELDS) keeps vup / vdn / hys and no `extract`
        ex = s.get("extract") or {}
        up = s["vup"] if "vup" in s else (ex.get("up") or {}).get("vdd_v")
        dn = s["vdn"] if "vdn" in s else (ex.get("down") or {}).get("vdd_v")
        hys = s["hys"] if "hys" in s else ex.get("hysteresis_v")
        vref = s.get("vref_max_v")
        na, nbtop = s.get("xbias_na_at_peak_v"), s.get("xbias_nbtop_at_peak_v")
        sig = None if na is None or nbtop is None else nbtop - na
        fmt = lambda x: "" if x is None else f"{x:.7g}"  # noqa: E731
        lines.append(",".join([
            proc, f"{temp:g}", str(s["sample"]), str(int(s["valid"])), (s.get("reason") or "").replace(",", ";"),
            fmt(up), fmt(dn), fmt(hys), fmt(vref),
            str(s.get("klt_status")), f"{s.get('runtime_s'):g}" if s.get("runtime_s") is not None else "",
            str(s.get("seed")), str(s.get("process_seed")), str(s.get("mismatch_seed")),
            str(s.get("stuck_class") or ""), str(s.get("okdet_class") or ""),
            fmt(s.get("bias_ok_max_v")), fmt(s.get("bias_ok_at_peak_v")),
            fmt(s.get("xdut_cmpo_max_v")), fmt(s.get("xdut_cmpo_at_peak_v")),
            fmt(s.get("xdut_n1_at_peak_v")), fmt(s.get("xdut_sns_at_peak_v")),
            fmt(na), fmt(nbtop), fmt(sig),
            fmt(s.get("xbias_tok_at_peak_v")), fmt(s.get("xbias_nokl_at_peak_v")),
            fmt(s.get("xbias_noko_at_peak_v")), fmt(s.get("xbias_nokx_at_peak_v")),
            fmt(s.get("xbias_nkg_at_peak_v")), fmt(s.get("xbias_pb_at_peak_v")),
        ]))
    path.write_text("\n".join(lines) + "\n")


def fms(stats: dict | None, key: str, scale: float = 1.0, spec: str = ".4f") -> str:
    """`mean ± sigma` cell (or a three-state placeholder) for one metric of one corner."""
    if not stats:
        return "NO-RESULT"
    m, s = stats[key]["mean_v"], stats[key]["sigma_v"]
    txt = f"{m * scale:{spec}}"
    if s is not None:
        txt += f" ± {s * scale:{spec}}"
    return txt


def mc_mechanism_statement(stuck: list[tuple[dict, dict]]) -> str:
    """The mechanism statement this record's stuck-sample diagnostics support.

    Data-driven, never aspirational: the verdict is computed from the per-sample
    `stuck_class` fields (issue #401).  One mechanism named only when ALL failed-release
    realisations carry the same class; a mixed outcome is enumerated as a split; samples
    without diagnostic data are named as unestablished rather than absorbed into any
    class."""
    if not stuck:
        return ""
    n = len(stuck)
    classes = [s.get("stuck_class") for _, s in stuck]
    counts = {k: classes.count(k) for k in ("enable-clamp", "comparator-stuck", "extractor-miss", None)}
    sentences = {
        "enable-clamp": lambda k: f"in {k} the enable/clamp path never released (BIAS_OK never asserted -- at the sweep peak its level is "
        f"not a rail swing, below {MC_BIAS_OK_ASSERTED_FRAC:g} of the at-peak supply, so BIAS_OKB stayed high, XMDCMPO held CMPO at VSS and "
        "XMENSRC kept the load rail VDDA disconnected)",
        "comparator-stuck": lambda k: f"in {k} the clamp DID release (BIAS_OK asserted) yet CMPO never rose above {MC_CMPO_RELEASED_V:g} V -- "
        "the comparator's own bias/tail path held the output low, refuting the enable-path candidate for those realisations",
        "extractor-miss": lambda k: f"in {k} both the enable path released AND CMPO rose, yet the sweep graded no_transition -- "
        "a contradiction against the edge extractor, flagged here and not folded into any mechanism",
        None: lambda k: f"{k} carry no per-sample diagnostic data (no waveform retrieved), so no mechanism is established for them",
    }
    if all(c == "enable-clamp" for c in classes):
        return (f"**Mechanism established, all {n} failed-release realisations: the enable/clamp path never released** "
                f"(in all {n}, BIAS_OK never asserted -- at the sweep peak its level is not a rail swing, below {MC_BIAS_OK_ASSERTED_FRAC:g} "
                "of the at-peak supply, so BIAS_OKB stayed high, XMDCMPO held CMPO at VSS and XMENSRC kept the load rail VDDA disconnected).")
    if all(c == "comparator-stuck" for c in classes):
        return (f"**Mechanism established, all {n} failed-release realisations: the comparator's bias/tail path, not the enable path** "
                f"(in all {n} the clamp DID release -- BIAS_OK asserted -- yet CMPO never rose above {MC_CMPO_RELEASED_V:g} V; "
                "the comparator's own bias/tail path held the output low, refuting the enable-path candidate).")
    if all(c == "extractor-miss" for c in classes):
        return (f"**No circuit mechanism established, all {n} failed-release realisations: the instrumented data contradicts the grading** "
                f"(in all {n} both the enable path released AND CMPO rose, yet the sweep graded no_transition -- "
                "a contradiction against the edge extractor, flagged here and not folded into any mechanism).")
    if all(c is None for c in classes):
        return (f"**No mechanism established.** All {n} failed-release realisations carry no per-sample diagnostic data "
                "(no waveform retrieved), so no mechanism is established for them.")
    parts = [sentences[k](counts[k]) for k in ("enable-clamp", "comparator-stuck", "extractor-miss", None) if counts[k]]
    return "**Mechanism: mixed across the " + f"{n} failed-release realisations** -- " + "; ".join(parts) + "."


def mc_okdet_attribution_statement(att: dict) -> str:
    """Data-driven attribution sentence for the OK-detector sub-classes (issue #455).

    Reports the measured class split and the measured signal/NOKO ranges verbatim; the
    device-level interpretation (which devices inside the named stage dominate) is NOT
    asserted here -- the record's body carries that analysis beside its own arithmetic,
    and this statement only says what the waveforms say."""
    n = att["n_failed"]
    if not n:
        return "**No failed-release realisation to attribute.**"
    counts = att["sub_counts"]
    parts = [f"{v}x `{k}`" for k, v in sorted(counts.items(), key=lambda kv: -kv[1])]
    L = [f"**OK-detector sub-attribution of the {n} failed-release realisations: " + ", ".join(parts) + ".**"]
    fs, rs = att["failing_settle_signal_v"], att["releasing_settle_signal_v"]
    if fs:
        L.append(f"The failing realisations' own settle signal at the peak was {fs['min'] * 1e3:+.2f} to {fs['max'] * 1e3:+.2f} mV "
                 f"(n = {fs['n']} instrumented)" + (f", against {rs['min'] * 1e3:+.2f} to {rs['max'] * 1e3:+.2f} mV (n = {rs['n']}) "
                                                    "for the releasing realisations of the same corners" if rs else "") + ".")
    fn, rn = att["failing_noko_at_peak_v"], att["releasing_noko_at_peak_v"]
    if fn:
        L.append(f"Their NOKO at the peak sat at {fn['min']:.3f}-{fn['max']:.3f} V"
                 + (f", while every releasing realisation's NOKO sat at {rn['min']:.3f}-{rn['max']:.3f} V" if rn else "")
                 + " -- the stage output, not the output stage, is where the realisations separate.")
    return " ".join(L)


def render_control_accounting(rec: dict) -> list[str]:
    """Draw accounting and the known-bad control population (issue #749); empty for a record that carries neither."""
    acc, ctl = rec.get("draw_accounting") or {}, rec.get("control")
    if not acc and not ctl:
        return []
    L = ["## Draw accounting (planned against returned, per corner)", ""]
    L.append(rec["definitions"]["draw accounting"] + ".")
    L.append("")
    pops = [("nominal", acc.get("nominal", []), "nominal")]
    if ctl:
        pops.append(("control", acc.get("control", []), "known-bad control"))
    for key, rows, title in pops:
        if not rows:
            continue
        L.append(f"**{title} population**" + (f" (mismatch_scale {ctl['mismatch_scale']:g} x nominal sigma, base seed {ctl['seed']})" if key == "control" else "")
                 + ":")
        L.append("")
        L.append("| corner | requested | returned | measured | failed-release | excluded (other) | missing |")
        L.append("|---|---|---|---|---|---|---|")
        for r in rows:
            L.append(f"| {r['process']}/{cr.fmt_temp(r['temperature_c'])}C | {r['requested']} | {r['returned']} | {r['measured']} | "
                     f"{r['failed_release']} | {r['excluded_other']} | {r['missing']} |")
        tot = {k: sum(r[k] for r in rows) for k in ("requested", "returned", "measured", "failed_release", "excluded_other", "missing")}
        L.append(f"| **all corners** | **{tot['requested']}** | **{tot['returned']}** | **{tot['measured']}** | "
                 f"**{tot['failed_release']}** | **{tot['excluded_other']}** | **{tot['missing']}** |")
        L.append("")
    if ctl:
        L.append("## Negative control: the known-bad comparator (issue #749)")
        L.append(f"- **What it is**: {ctl['role']}.")
        L.append(f"- **The one deliberate difference**: `monte_carlo.mismatch_scale = {ctl['mismatch_scale']:g}` -- {ctl['mismatch_param']}. "
                 "Every other field of the request (testbench deck, DUT, stimulus, rate, `uic`, section, temperature, `vary`) is the nominal request's.")
        L.append(f"- **Expected direction**: {ctl['expected_direction']}.")
        L.append(f"- **Seeds**: base seed {ctl['seed']} (request k = seed + k), {'independent of' if ctl.get('independent_seed') else 'NOT independent of'} the nominal population's "
                 f"(base seed {rec['monte_carlo']['seed']}); N = {ctl['n_per_corner']} per corner.")
        L.append("- **Kept separate**: the control's draws are never pooled into the nominal populations; `klt yield` grades them as each measurement's "
                 "`negative_control` against the same 2.97 V reference (see the yield report that cites this record).")
        L.append("- **Detection is the report's verdict, not this record's**: `detected` needs the control's empirical yield lower than the nominal's with "
                 "non-overlapping Clopper-Pearson intervals; an undetected control is kept as such.")
        L.append("")
        L.append("| corner | N valid/N run | VPOR-up mean ± sigma (V) | draws over 2.97 V (valid draws) | job id | runner klt | outcome |")
        L.append("|---|---|---|---|---|---|---|")
        reqs = {(r["process"], r["temperature_c"]): r for r in ctl["requests"]}
        for c in ctl["corners"]:
            cid = f"{c['process']}/{cr.fmt_temp(c['temperature_c'])}C"
            st = c["stats"]
            over = sum(1 for s in c["samples"] if s["valid"] and s.get("vup") is not None and s["vup"] > DR004_REF_V)
            rq = reqs.get((c["process"], c["temperature_c"]), {})
            L.append(f"| {cid} | {st['n_valid']}/{st['n_samples']} | {fms(st['stats'], 'vpor_up_v')} | {over} | {rq.get('job_id')} | "
                     f"{rq.get('runner_klt_version')} | {rq.get('outcome')} |")
        L.append("")
        L.append(f"The nominal VPOR-up distribution of the same corners is in the table above; the reference is the DR-004 section 2b provisional "
                 f"{DR004_REF_V:g} V low rail (proposed, not ratified). The count of control draws over it is stated here for reading; the graded "
                 "comparison, with both intervals, is in the yield report.")
        L.append("")
    if rec.get("sample_storage"):
        L.append(f"- **Per-sample storage**: {rec['sample_storage']}")
        L.append("")
    return L


DR004_REF_V = 2.97


def render_mc_md(rec: dict) -> str:
    man = rec["manifest_excerpt"]
    mc = rec["monte_carlo"]
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], SLUG, man["title"])
    L.append(f"- **Claim**: {man['claim']}")
    L.append(f"- **Variant**: `{rec['variant']['name']}` -- {rec['variant']['description']}")
    L.append(f"- **Bias treatment**: {rec['variant']['bias_treatment']}")
    L += sim_common.render_pdk_tools_repo_state(rec)
    t = rec["tools"]
    L.append(f"- **Fleet runner**: klt `{t['fleet_runner_klt']}` / `{t['fleet_ngspice']}` (client klt `{t['klt_client']}`); {t['fleet_note']}")
    L.append(f"- **Corner axis**: `mc` (mismatch Monte Carlo supplement, issue #348) -- one request per (process, temperature), "
             f"process sections `{', '.join(p + '_mm' for p in rec['matrix']['process'])}` (local mismatch only, never MC_PR_SWITCH global process MC), "
             f"temperature {', '.join(f'{cr.fmt_temp(x)} C' for x in rec['matrix']['temperature_c'])}; "
             f"VDD is the swept variable (0 -> {rec['matrix']['peak_v']} V -> 0), no separate supply axis, at the primary {rec['matrix']['rates_v_per_s'][0]:g} V/s only.")
    L.append(f"- **Statistical convention**: {mc['statistical_convention']}")
    uic = mc.get("tran_uic")
    L.append("- **Transient startup**: " + ("`.tran ... uic` (all-zero initial state; the DC operating point at VDD=0 is skipped, issue #474)"
             if uic else "default (DC operating point at VDD=0 first)" if uic is False
             else "not recorded (run submitted before the startup flag was recorded)"))
    L.append("")
    L.append("## Request sizing and seeds (why this grid cannot be bigger)")
    L.append(f"- {mc['request_sizing']}")
    L.append("- Seed offsets: " + mc["seed_offsets"])
    L.append("")
    L.append("## Fleet submissions (one request per (process, temperature))")
    L.append("| request | N | seed (base + offset) | outcome | job id | runner klt | state | submitted at commit | earlier attempts (refused / not established) |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for r in rec["requests"]:
        L.append(f"| {r['process']}/{cr.fmt_temp(r['temperature_c'])}C | {mc['n_per_corner']} | {r.get('seed')} ({mc['seed']} + {r.get('seed_offset')}) | {r.get('outcome')} | "
                 f"{r.get('job_id')} | {r.get('runner_klt_version')} | {r.get('state')} | {r.get('submit_git') or 'unknown'} | {earlier_attempts_cell(r)} |")
    L.append("")
    L.append(f"## Per-corner mismatch distributions (N = {mc['n_per_corner']} samples per corner, Bessel (n-1) sigmas)")
    L.append("Hysteresis is per sample (VPOR-up - VPOR-down of ONE realisation). `resolution` is the statistical resolution of that corner's sigma, "
             "1/sqrt(2(N-1)) of its valid N -- the number a future amendment must quote with any sigma from this table.")
    L.append("| corner | N valid/N run | VPOR-up mean ± sigma (V) | VPOR-down mean ± sigma (V) | hysteresis mean ± sigma (mV) | sigma resolution | excluded (of N) |")
    L.append("|---|---|---|---|---|---|---|")
    any_uncond = any(c["stats"]["n_valid"] == c["stats"]["n_samples"] and c["stats"]["n_samples"] for c in rec["corners"])
    for c in rec["corners"]:
        cid = f"{c['process']}/{cr.fmt_temp(c['temperature_c'])}C"
        st = c["stats"]
        res = st["sigma_resolution"]
        uncond = " (unconditional)" if st["n_valid"] == st["n_samples"] and st["n_samples"] else ""
        L.append(f"| {cid} | {st['n_valid']}/{st['n_samples']} | {fms(st['stats'], 'vpor_up_v')} | {fms(st['stats'], 'vpor_down_v')} | "
                 f"{fms(st['stats'], 'hysteresis_v', 1e3, '.1f')} | {f'{res:.1%}' if res is not None else 'n/a'} | "
                 f"{len(st['excluded'])}{' (' + st['result'] + ')' if st['result'] != 'OK' else ''}{uncond} |")
    if any_uncond:
        L.append("")
        L.append("`unconditional` in the last column marks corners where **every** run sample carried both edges (0 exclusions): the "
                 "mean/sigma of that corner are over ALL N run samples, not a releasing subset (issue #455 acceptance: unconditional "
                 "sigmas, stated as such rather than inferred from the N valid/N run column).")
    L.append("")
    L += render_control_accounting(rec)
    excl = [(c, e) for c in rec["corners"] for e in c["stats"]["excluded"]]
    if excl:
        L.append("### Excluded samples (counted, never silently dropped)")
        L.append("| corner | sample | reason |")
        L.append("|---|---|---|")
        for c, e in excl:
            L.append(f"| {c['process']}/{cr.fmt_temp(c['temperature_c'])}C | mc{e['sample']} | {e['reason']} |")
        L.append("")
        stuck = [(c, s) for c in rec["corners"] for s in c["samples"]
                 if not s["valid"] and "no_transition" in (s.get("reason") or "")]
        if stuck:
            vrefs = [s["vref_max_v"] for _, s in stuck if s.get("vref_max_v") is not None]
            vref_txt = (f" In every one of them `bias_core`'s reference came up (max v(vref) over the sweep "
                        f"{min(vrefs):.3f}-{max(vrefs):.3f} V, the intended 1.25 V branch), so the failure is downstream of the "
                        "reference -- not a bias_core startup failure."
                        if vrefs and len(vrefs) == len(stuck) else
                        (f" Max v(vref) over the sweep among them: {min(vrefs):.3f}-{max(vrefs):.3f} V." if vrefs else
                         " No v(vref) waveform was retrieved for them, so a reference-side cause is not excluded."))
            L.append(f"**Failed-release realisations.** {len(stuck)} of the {sum(c['stats']['n_samples'] for c in rec['corners'])} samples "
                     f"graded `no_transition` with POR_RAW **held low through the entire sweep** -- in those realisations reset never "
                     f"releases within the 3.63 V peak.{vref_txt}")
            L.append(f"The per-corner distributions above therefore describe only the **releasing subset** of each corner; the failed-release "
                     f"fraction is part of the mismatch behaviour this record measures, and DR-004's corner margin does not capture it.")
            L.append("")
            L.append("### Failed-release mechanism diagnostics (issue #401)")
            L.append(f"Per-sample reduction of the enable/clamp path the netlist already saves (`v(bias_ok)`, `v(xdut.cmpo)`, `v(xdut.n1)`, "
                     f"`v(xdut.sns)`): each node's sweep max and its value at the sweep peak (t = tstop/2, interpolated; the VDD peak is "
                     f"{rec['matrix']['peak_v']:g} V). `BIAS_OK asserted` means its at-peak level is a rail swing -- at least "
                     f"{MC_BIAS_OK_ASSERTED_FRAC:g} of the at-peak supply; `CMPO released` means max v(xdut.cmpo) >= {MC_CMPO_RELEASED_V:g} V. "
                     "Both are diagnostic labels on recorded evidence, and the raw values below can be re-read against any other criterion. "
                     "`sns` at the peak carries the input-differential check: SNS sits at the divider ratio times the peak whether or not the "
                     "comparator trips, so a stuck sample still shows a release-direction differential.")
            L.append("")
            L.append("| corner | sample | class | BIAS_OK max (V) | BIAS_OK @peak (V) | VDD @peak (V) | CMPO max (V) | CMPO @peak (V) | N1 @peak (V) | SNS @peak (V) | vref max (V) |")
            L.append("|---|---|---|---|---|---|---|---|---|---|---|")
            for c, s in stuck:
                fmtv = lambda k: "n/a" if s.get(k) is None else f"{s[k]:.3f}"  # noqa: E731
                L.append(f"| {c['process']}/{cr.fmt_temp(c['temperature_c'])}C | mc{s['sample']} | {s.get('stuck_class') or 'n/a'} | "
                         f"{fmtv('bias_ok_max_v')} | {fmtv('bias_ok_at_peak_v')} | {fmtv('vdd_at_peak_v')} | {fmtv('xdut_cmpo_max_v')} | "
                         f"{fmtv('xdut_cmpo_at_peak_v')} | {fmtv('xdut_n1_at_peak_v')} | {fmtv('xdut_sns_at_peak_v')} | {fmtv('vref_max_v')} |")
            L.append("")
            L.append(mc_mechanism_statement(stuck))
            L.append("")
            # OK-detector sub-attribution (issue #455): where inside the enable path.
            instrumented = [(c, s) for c, s in stuck if s.get("xbias_noko_at_peak_v") is not None]
            if instrumented:
                L.append("### OK-detector sub-attribution (issue #455)")
                L.append(f"Per-sample levels of the bias_core OK-detector's own nodes at the sweep peak (linearly interpolated at "
                         f"t = tstop/2), for the failed-release realisations the netlist instruments (the testbench saves "
                         f"`v(xbias.*)` since issue #455; realisations from records before that change carry no such fields and are "
                         f"not guessed). `settle signal` is V(NBTOP) - V(NA) -- the I*RT drop across `XRT` is the detector's entire "
                         "input signal, so the table shows each failing realisation's own signal beside the stage that failed to "
                         "respond to it. Classification labels (criteria are constants of this driver, stated beside the raw values): "
                         f"`first-stage-unbalanced` = TOK >= {MC_TOK_PRESENT_V:g} V and NKG <= {MC_NKG_LOW_V:g} V (tail present, clamp off) "
                         f"yet NOKO < {MC_NOKO_DRIVEN_V:g} V -- the XMOKA/XMOKB + XML1/XML2 stage never delivered net current to NOKO; "
                         f"`output-stage-fight` = NOKO >= {MC_NOKO_DRIVEN_V:g} V yet NOKX > {MC_NOKX_LOW_V:g} V -- XMOK2 lost the ratio "
                         f"fight against XMOK2P; `tok-collapsed` = TOK < {MC_TOK_PRESENT_V:g} V; `clamp-on` = NKG > {MC_NKG_LOW_V:g} V.")
                L.append("")
                L.append("| corner | sample | class | NA @peak (V) | NBTOP @peak (V) | settle signal (mV) | TOK @peak (V) | NOKL @peak (V) | NOKO @peak (V) | NOKX @peak (V) | NKG @peak (V) |")
                L.append("|---|---|---|---|---|---|---|---|---|---|---|")
                for c, s in instrumented:
                    na, nbtop = s.get("xbias_na_at_peak_v"), s.get("xbias_nbtop_at_peak_v")
                    sig = None if na is None or nbtop is None else (nbtop - na) * 1e3
                    fmtv = lambda k: "n/a" if s.get(k) is None else f"{s[k]:.3f}"  # noqa: E731
                    L.append(f"| {c['process']}/{cr.fmt_temp(c['temperature_c'])}C | mc{s['sample']} | {s.get('okdet_class') or 'n/a'} | "
                             f"{fmtv('xbias_na_at_peak_v')} | {fmtv('xbias_nbtop_at_peak_v')} | "
                             f"{'n/a' if sig is None else f'{sig:+.2f}'} | {fmtv('xbias_tok_at_peak_v')} | {fmtv('xbias_nokl_at_peak_v')} | "
                             f"{fmtv('xbias_noko_at_peak_v')} | {fmtv('xbias_nokx_at_peak_v')} | {fmtv('xbias_nkg_at_peak_v')} |")
                L.append("")
                L.append(mc_okdet_attribution_statement(okdet_attribution(rec["corners"])))
                L.append("")
    if rec.get("probe"):
        L.append("## Local deterministic single-device cross-check (`--backend local`-class probes, one ngspice -b each)")
        L.append(rec["probe"])
        L.append("")
    if rec.get("reproduction"):
        r = rec["reproduction"]
        L.append(f"## Reproduction of record {r['against']} (seed-for-seed)")
        verdict = ("**Reproduced.** " if r["pattern_reproduced"] else "**NOT reproduced.** ")
        L.append(verdict + f"{r['samples_compared']} samples across {r['corners_compared']} corner entries compared against the predecessor record "
                 f"by (process, temperature, sample index): derived seeds {'all match' if r['seeds_all_match'] else 'DIFFER'}, "
                 f"pass/fail pattern (valid flag + exclusion reason) {'all match' if r['pattern_all_match'] else 'DIFFERS'}, "
                 f"extracted values {'all within' if r['values_all_within_tol'] else 'EXCEED'} the stated "
                 f"{r['tol_v'] * 1e3:.1f} mV tolerance"
                 + (f" (max absolute delta {r['max_abs_delta_v'] * 1e3:.3f} mV)" if r["max_abs_delta_v"] is not None else "")
                 + ". A non-reproduction is stated here, never quietly re-baselined: the predecessor record stands as committed evidence.")
        if r.get("samples_missing"):
            L.append("")
            L.append(f"Incomplete coverage: {r['samples_missing']} of the predecessor's {r['samples_expected']} samples are absent from "
                     "this record, so the predecessor is not reproduced"
                     + (f" (corners with no samples: {', '.join(r['corners_missing'])})" if r.get("corners_missing") else "") + ".")
        if r["mismatch_count"]:
            L.append("")
            L.append(f"Mismatching samples ({r['mismatch_count']}"
                     + (f", listing first {len(r['mismatches'])}):" if r["mismatch_count"] > len(r["mismatches"]) else "):"))
            L.append("")
            L.append("| corner | sample | field | old | new |")
            L.append("|---|---|---|---|---|")
            for m in r["mismatches"]:
                for f, d in m["fields"].items():
                    L.append(f"| {m['corner']} | mc{m['sample']} | {f} | {d['old']} | {d['new']} |")
        L.append("")
    L.append("## Statistical disclosures (stated, not hidden)")
    L.append("- **NOT a spec claim.** This record supplies a distribution as evidence; it proposes no threshold. `spec/` is untouched and DR-004 is not edited.")
    L.append("- **Independent realisation sets per temperature**: each temperature is its own transient run and its own request, so temperatures draw "
             "independent mismatch realisations. Per-corner statistics are valid; this record makes NO per-sample temperature-drift or temperature-correlation claim.")
    L.append("- **Unguarded points**: the MC grid runs the primary 100 V/s rate only, WITHOUT the half-rate quasi-staticity guard. That guard is what makes the "
             "corner-matrix results quasi-static evidence; the MC points inherit the rate choice the nominal campaign established 15/15 at every corner and are disclosed as unguarded.")
    unsampled_mos = [p for p in ("tt", "ss", "ff", "sf", "fs") if p not in rec["matrix"]["process"]]
    L.append("- **Not sampled**: global process Monte Carlo (MC_PR_SWITCH), the 50 V/s half-rate guard, the ideal-bias variant, the ll/hh passive-skew axis, "
             + (f"post-layout parasitics, and the {'/'.join(unsampled_mos)} process sections." if unsampled_mos else "and post-layout parasitics."))
    L.append("")
    L.append("## Margin context (evidence toward a possible future amendment; no proposal)")
    L.append(MC_MARGIN_CONTEXT)
    ss27 = next((c for c in rec["corners"] if c["process"] == "ss" and c["temperature_c"] == 27), None)
    n_samples_total = sum(c["stats"]["n_samples"] for c in rec["corners"])
    n_stuck_total = sum(1 for c in rec["corners"] for s in c["samples"] if not s["valid"] and "no_transition" in (s.get("reason") or ""))
    if ss27 and ss27["stats"]["result"] == "OK":
        st = ss27["stats"]["stats"]
        L.append(f"Beside it: the ss/27 C mismatch distribution of VPOR-up is {st['vpor_up_v']['mean_v']:.4f} ± "
                 f"{(st['vpor_up_v']['sigma_v'] or float('nan')):.4f} V over N = {ss27['stats']['n_valid']} (sigma resolution "
                 f"{ss27['stats']['sigma_resolution']:.1%}). No number here amends or replaces DR-004's corner margin.")
    if n_stuck_total:
        L.append(f"Note also the failed-release realisations counted above: {n_stuck_total} of {n_samples_total} samples never release reset at all. "
                 "A margin computed over releasing realisations -- corner or distribution -- does not describe those samples.")
    L.append("")
    L.append("## Absent coverage (stated, not hidden)")
    for a in rec["absent_coverage"]:
        L.append(f"- {a}")
    L.append("")
    L += sim_common.record_footer_lines(rec, f"sim/{SLUG}/run_thresholds_campaign.py run --axis mc")
    return "\n".join(L)


def mc_runner_pdks(reps) -> list[dict | None]:
    """One `runner_pdk()` per graded MC request report (the fleet half of the record's pdk block)."""
    return [sim_common.runner_pdk(rep) for rep in reps]


def stage_rate_evidence(d: Path, dest: Path, run_dir: Path) -> None:
    """Stage one request's evidence for the artifact store: its klt report, or -- when klt returned none (a client timeout,
    a failure ahead of its report, or a stderr-only refusal that left an EMPTY report.json) -- the submission receipt and klt's stderr, so the record can publish the unknown
    execution outcome instead of the store refusing an empty manifest."""
    report = d / "report.json"
    has_report = report.is_file() and bool(report.read_text().strip())  # the submitter writes an empty report for empty stdout
    # The superseded submits (`attemptN/`) are the evidence behind `refused_earlier_attempts` / `failed_earlier_attempts`:
    # stage them whether or not the final attempt returned a report.
    for ad in sorted(d.glob("attempt*")):
        if not ad.is_dir():
            continue
        for diag in ("report.json", "klt.stderr", "submission.json", "job.json"):
            f = ad / diag
            if f.is_file() and f.read_text(errors="replace").strip():
                (dest / ad.name).mkdir(parents=True, exist_ok=True)
                (dest / ad.name / diag).write_text(scrub(f.read_text(errors="replace"), run_dir))
    if has_report:
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "klt-report.json").write_text(scrub(report.read_text(), run_dir))
        if sim_common.report_usable(report):
            return
        # stdout held text that is no klt report (diagnostic prose): the refusal envelope on stderr and the submission
        # receipt are the evidence, so stage them beside it rather than let the two words stand for the outcome
    for diag in ("submission.json", "klt.stderr"):
        if (d / diag).is_file():
            dest.mkdir(parents=True, exist_ok=True)
            (dest / diag).write_text(scrub((d / diag).read_text(errors="replace"), run_dir))


def stage_mc_requests(units, variant: str, run_dir: Path, snap_dir: Path, corners_dir: Path, population: str = "nominal") -> None:
    """Stage every MC request's evidence: its deck and request under ``snap_dir``, and under ``corners_dir/mc_<corner>``
    the klt report when klt returned one -- otherwise (all-timeout, stderr-only refusal) the submission receipt, klt's stderr
    and every superseded attempt, so a run whose requests all failed can still publish that evidence.

    The control population (issue #749) stages under its own ``mc-control_<corner>`` tag, beside the nominal one's."""
    for proc, temp, _ in units:
        d = mc_dir(run_dir, variant, proc, temp, population)
        tag = f"{'mc' if population == 'nominal' else 'mc-control'}_{proc}_{cr.fmt_temp(temp)}c"
        for name in ("netlist.spice", "request.json"):
            if (d / name).is_file():
                shutil.copyfile(d / name, snap_dir / f"{tag}.{name}")
        stage_rate_evidence(d, corners_dir / tag, run_dir)


def mc_corner_request(proc: str, temp: float, offset: int, mc_pop: dict, variant: str, run_dir: Path, man: dict, corners_dir: Path,
                      *, population: str = "nominal", compact: bool = False, submit_git: dict | None = None):
    """Read ONE population's request for one (process, temperature): (request entry, corner entry, klt report or None).

    The nominal population and the known-bad control (issue #749) go through this same path -- the
    control's request directory, the same extractor, the same validity rule and the same per-corner
    statistics -- so "the control ran through the same extraction and grading path" is a property
    of the code, not a claim.  A request that never produced a gradeable report is a corner with
    no samples and a request entry carrying the refusal verbatim (NOT-RUN), never an omission."""
    d = mc_dir(run_dir, variant, proc, temp, population)
    cid = f"{proc}_{cr.fmt_temp(temp)}c"
    tag = f"{'mc' if population == 'nominal' else 'mc-control'}_{cid}"
    rq = {"process": proc, "temperature_c": temp, "seed_offset": offset, "seed": mc_request_seed(mc_pop, offset),
          "n": mc_pop["n_per_corner"], "tag": tag, "rate_v_per_s": mc_pop["rate_v_per_s"],
          "tstop_s": tstop_for(mc_pop["rate_v_per_s"], man)}
    if population == "control":
        rq["population"] = "control"
        rq["mismatch_scale"] = mc_pop["mismatch_scale"]
    attempts = sim_common.attempt_messages(d, run_dir, REPO_ROOT)
    if attempts:
        rq["failed_earlier_attempts"] = attempts
        rq["refused_earlier_attempts"] = sim_common.refused_attempt_count(d)
    rq["submit_git"] = submit_git_of_dir(d) or (submit_git or {}).get(tag)
    rep, why = sim_common.load_request_report(d, run_dir, REPO_ROOT)
    uc = corners_dir / (cid if population == "nominal" else f"control_{cid}")
    if rep is None:
        rq.update(sim_common.request_failure(d, why))
        why = rq["outcome"]
        st = {"result": f"NOT-RUN ({why})", "n_samples": 0, "n_valid": 0, "excluded": [], "sigma_resolution": None, "stats": None}
        return rq, {"process": proc, "temperature_c": temp, "seed_offset": offset, "stats": st, "samples": []}, None
    rq.update(sim_common.fleet_job_fields(rep))
    samples = mc_samples(rep, man, uc, run_dir, compact=compact)
    st = corner_mc_stats(samples)
    mc_per_sample_csv(uc / "samples.csv", samples, proc, temp)
    return rq, {"process": proc, "temperature_c": temp, "seed_offset": offset, "stats": st, "samples": samples}, rep


def is_failed_release(sample: dict) -> bool:
    """Reset never released: the RISING segment has no transition and POR_RAW stayed low.

    A draw that released and then never fell back (`down:no_transition`) is not one."""
    up = (sample.get("extract") or {}).get("up") or {}
    return up.get("result") == "no_transition" and up.get("state_throughout") == "low"


def draw_accounting(corner: dict, requested: int) -> dict:
    """Where every PLANNED draw of one population at one corner went (issue #749).

    ``requested`` is the planned N of the run's own record (run.json), fixed before anything was
    submitted.  ``returned`` is what the fleet's report holds for the corner; the difference is
    ``missing`` (a request that never ran, a job the fleet killed at its ceiling, a lost unit) and
    is stated, never folded into the measured draws.  Of the returned draws, ``measured`` carry a
    clean rising AND falling edge (the paired-edge eligibility rule), ``failed_release`` never
    released reset (``is_failed_release``), and ``excluded_other`` are the remaining exclusions
    (multiple edges, no falling edge, unresolved, wrong direction, no waveform), some of which
    have a clean rising edge.  Excluded draws are failures to the yield grading,
    never dropped; missing draws carry no information and are disclosed here only."""
    samples = corner["samples"]
    measured = sum(1 for s in samples if s["valid"])
    failed_release = sum(1 for s in samples if not s["valid"] and is_failed_release(s))
    return {"requested": requested, "returned": len(samples), "measured": measured,
            "failed_release": failed_release, "excluded_other": len(samples) - measured - failed_release,
            "missing": max(0, requested - len(samples))}


MC_RECORD_WORKERS = 2


def mc_population_requests(units, mc_pop, variant, run_dir, man, corners_dir, *, population="nominal", compact=False,
                           submit_git=None, workers: int = 1):
    """mc_corner_request over every unit of one population, in unit order.

    With ``workers`` above one the corners are reduced in a process pool of that size: a
    thousand-draw corner is about a minute of waveform parsing, and the enlarged campaign
    (issue #749) has thirty such corner-populations.  Each corner writes only under its own
    directory, so the reduction is order-independent; the results are returned in unit order
    either way, and the caller cannot tell a pooled run from a sequential one."""
    jobs = [(proc, temp, offset, mc_pop, variant, run_dir, man, corners_dir) for proc, temp, offset in units]
    kw = dict(population=population, compact=compact, submit_git=submit_git)
    if workers <= 1 or len(units) < 2:
        return [mc_corner_request(*j, **kw) for j in jobs]
    with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(_mc_corner_request_job, [(j, kw) for j in jobs]))


def _mc_corner_request_job(job):
    j, kw = job
    return mc_corner_request(*j, **kw)


def _mc_submit_git_key(s: dict) -> str | None:
    if not s.get("process"):
        return None
    # the request tag mc_corner_request looks the commit up by (and the request directory's name)
    prefix = "mc-control" if s.get("population") == "control" else "mc"
    return f"{prefix}_{s['process']}_{cr.fmt_temp(s['temperature_c'])}c"


def cmd_record_mc(args, man: dict, run_dir: Path, meta: dict) -> int:
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    git_info = cr.git_state()
    if git_info["dirty"] and not args.allow_dirty:
        raise SystemExit("working tree is dirty: commit first so the record carries a clean-tree SHA")
    now = datetime.now(timezone.utc)
    meta_mc = meta.get("monte_carlo") or {}
    mc = mc_effective(man, meta_mc)
    mc_c = mc_control_effective(mc, meta_mc.get("control"))
    compact = mc_c is not None or meta_mc.get("n_override") is not None
    prose = mc_effective_prose(man, mc)
    variant = meta["variants"][0]
    stamp = now
    record_id = f"{stamp:%Y%m%d}-{stamp:%H%M%S}-{git_info['sha']}-{variant}-mismatch-mc"
    rec_dir, snap_dir = HERE / "records", HERE / "netlist-snapshots" / record_id
    corners_dir = evidence_store.stage_dir_for(SLUG, record_id)  # git-ignored scratch; stored below
    sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", corners_dir, snap_dir, evidence_store.manifest_path(SLUG, record_id)))
    v = man["variants"][variant]
    units = [(p, t, o) for p, t, o in mc_units(man, mc)]
    cunits = [(p, t, o) for p, t, o in mc_units(man, mc_c)] if mc_c else []
    submit_git = submit_git_by_key(run_dir, _mc_submit_git_key)
    corners, requests, fleet_pdks, graded_reps = [], [], [], []
    c_corners, c_requests, c_pdks, c_graded = [], [], [], []
    workers = MC_RECORD_WORKERS if compact else 1
    for rq, corner, rep in mc_population_requests(units, mc, variant, run_dir, man, corners_dir, compact=compact,
                                                  submit_git=submit_git, workers=workers):
        requests.append(rq)
        corners.append(corner)
        if rep is not None:
            graded_reps.append(rep)
            fleet_pdks.append(sim_common.runner_pdk(rep))
    for rq, corner, rep in mc_population_requests(cunits, mc_c, variant, run_dir, man, corners_dir, population="control",
                                                  compact=True, submit_git=submit_git, workers=workers):
        c_requests.append(rq)
        c_corners.append(corner)
        if rep is not None:
            c_graded.append(rep)
            c_pdks.append(sim_common.runner_pdk(rep))
    snap_dir.mkdir(parents=True)
    stage_mc_requests(units, variant, run_dir, snap_dir, corners_dir)
    if mc_c:
        stage_mc_requests(cunits, variant, run_dir, snap_dir, corners_dir, "control")
    pdk_d, tools_d = sim_common.record_pdk_tools(
        pdk, pin, meta, [s for c in corners for s in c["samples"]] + [s for c in c_corners for s in c["samples"]],
        requests + c_requests,
        lib_file=f"$PDK_ROOT/{pdk.variant}/{pin['ngspice_lib']} (fleet: models.pdk={pdk.variant}, models.lib={MODEL_LIB})",
        xschem_note=None)
    pdk_d |= sim_common.fleet_pdk_fields(fleet_pdks + c_pdks, pin)
    v = man["variants"][variant]
    art_manifest, art_summary = evidence_store.store_or_exit(SLUG, record_id, corners_dir)
    record = {
        "record_id": record_id,
        "timestamp": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": args.author or cr.default_author(),
        "supersedes": args.supersedes,
        "manifest_excerpt": {"title": man["title"], "claim": prose["claim"], "primary_rate": man["rates"]["primary_v_per_s"][0]},
        "variant": {"name": variant, "description": v["description"], "bias_treatment": v["bias_treatment"], "schematic": "sim/" + SLUG + "/" + v["schematic"], "dut_netlists": v["dut_netlists"], "provenance": v.get("provenance"), "baseline_variant": v.get("baseline_variant")},
        "pdk": pdk_d,
        "tools": tools_d,
        "git": git_info,
        "run_git": meta.get("git"),
        "monte_carlo": {"n_per_corner": mc["n_per_corner"], "seed": mc["seed"], "vary": mc["vary"],
                        "statistical_convention": prose["statistical_convention"], "request_sizing": prose["request_sizing"],
                        "seed_offsets": prose["seed_offsets"],
                        "process_override": (meta.get("monte_carlo") or {}).get("process_override"),
                        "seed_override": (meta.get("monte_carlo") or {}).get("seed_override"),
                        "n_override": (meta.get("monte_carlo") or {}).get("n_override"),
                        # transient startup (issue #474); None = run submitted before the field existed
                        "tran_uic": (meta.get("monte_carlo") or {}).get("tran_uic")},
        "matrix": {"axis": "mc", "process": mc["process"], "temperature_c": mc["temperature_c"], "peak_v": man["sweep"]["peak_v"],
                   "rates_v_per_s": [mc["rate_v_per_s"]], "n_corners": len(units), "is_subset": True,
                   "axis_note": "mismatch Monte Carlo supplement: real-bias-core only, _mm sections (local mismatch), primary rate only, no half-rate guard"},
        "definitions": {**man["grading"]["definitions"],
                        "mismatch sample": mc["execution"],
                        "edge extraction": f"VDD sample step <= {tx.MAX_BRACKET_V * 1e3:g} mV around an edge, linear interpolation inside the bracket; POR_RAW state evaluated for VDD >= {tx.V_VALID:g} V only",
                        "BIAS_OK asserted (diagnostic)": f"at the sweep peak, v(bias_ok) >= {MC_BIAS_OK_ASSERTED_FRAC:g} x the at-peak supply -- a rail swing; a diagnostic label on recorded evidence, the raw per-sample max and at-peak values are recorded beside every label (issue #401). BIAS_OK follows VDD through bias_core's weak XMO1P pullup whenever the NOKX pulldown is off, so a max-over-sweep test cannot distinguish assertion",
                        "CMPO released (diagnostic)": f"max v(xdut.cmpo) over the sweep >= {MC_CMPO_RELEASED_V:g} V; while it is below, XMDCMPO holds CMPO at VSS (the clamp) when BIAS_OKB is high (issue #401)",
                        "sweep peak": f"t = tstop/2 of the {mc['rate_v_per_s']:g} V/s triangle, where VDD reaches its {man['sweep']['peak_v']:g} V peak; at-peak values are linearly interpolated at that time",
                        "stuck class": "mechanism class of a failed-release realisation from its diagnostics: enable-clamp (BIAS_OK never asserted), comparator-stuck (BIAS_OK asserted, CMPO never rose), extractor-miss (both released yet graded no_transition); None = no diagnostic data",
                        "draw accounting": "requested = planned N (run.json, fixed before submission); returned = samples in the fleet's report; measured = a clean rising and falling edge (numeric VPOR-up); failed_release = no transition on the rising sweep and POR_RAW stayed low (reset never released); excluded_other = any other exclusion (a falling-sweep failure included); missing = requested - returned. Excluded draws are failures to the yield grading, never dropped; missing draws are disclosed, never imputed"},
        "requests": requests,
        "corners": corners,
        "probe": (Path(args.probe_note_file).read_text().strip() if args.probe_note_file else ""),
        "absent_coverage": prose["absent_coverage"],
        "links": {
            "testbench": "sim/" + SLUG + "/" + v["schematic"], "manifest": f"sim/{SLUG}/experiment.json", "driver": f"sim/{SLUG}/run_thresholds_campaign.py",
            "extractor": f"sim/{SLUG}/threshold_extractor.py", "netlist_snapshots": f"sim/{SLUG}/netlist-snapshots/{record_id}/",
            "artifact_manifest": str(art_manifest.relative_to(REPO_ROOT)), "artifact_summary": str(art_summary.relative_to(REPO_ROOT)), "json": f"sim/{SLUG}/records/{record_id}.json", "record": f"sim/{SLUG}/records/{record_id}.md",
        },
    }
    if compact:
        record["sample_storage"] = MC_TRACE_POLICY
    record["draw_accounting"] = {
        "nominal": [{"process": c["process"], "temperature_c": c["temperature_c"], **draw_accounting(c, mc["n_per_corner"])} for c in corners]}
    if mc_c:
        record["draw_accounting"]["control"] = [
            {"process": c["process"], "temperature_c": c["temperature_c"], **draw_accounting(c, mc_c["n_per_corner"])} for c in c_corners]
        record["control"] = {
            "role": "negative control (issue #749): a known-bad variant of the SAME real-bias comparator, stimulus, corners and extraction path",
            "mismatch_scale": mc_c["mismatch_scale"],
            "mismatch_param": "mc_mm_switch (sky130 local-mismatch switch; klt writes it after the .lib in every sample's deck, so it wins over the section's own value of 1)",
            "expected_direction": "lower yield against the same 2.97 V reference: a wider VPOR-up spread puts more draws over the reference and more realisations fail to release at all",
            "seed": mc_c["seed"], "n_per_corner": mc_c["n_per_corner"], "vary": mc_c["vary"],
            "independent_seed": mc_c["seed"] != mc["seed"] and not ({mc_request_seed(mc, o) for _, _, o in units} & {mc_request_seed(mc_c, o) for _, _, o in cunits}),
            "requests": c_requests, "runner_pdks": c_pdks, "corners": c_corners}
    rec_dir.mkdir(parents=True, exist_ok=True)
    if args.against_record:
        old_path = HERE / "records" / f"{args.against_record}.json"
        if not old_path.is_file():
            raise SystemExit(f"--against-record: {old_path} not found")
        record["reproduction"] = mc_reproduction(json.loads(old_path.read_text()), record)
    record_json, markdown = serialize_record(record, render_mc_md)
    (rec_dir / f"{record_id}.json").write_text(record_json)
    (rec_dir / f"{record_id}.md").write_text(markdown)
    ok = sum(1 for c in corners if c["stats"]["result"] == "OK")
    repro_txt = ""
    if record.get("reproduction"):
        r = record["reproduction"]
        repro_txt = f"  (reproduction vs {r['against']}: {'REPRODUCED' if r['pattern_reproduced'] else 'NOT reproduced'}, {r['mismatch_count']} mismatching samples)"
    print(f"record {variant}: {record_id}  ({ok}/{len(corners)} corners with a distribution, "
          f"{sum(c['stats']['n_valid'] for c in corners)} valid samples of {mc['n_per_corner'] * len(units)})"
          + (f"; control {sum(c['stats']['n_valid'] for c in c_corners)} valid of {mc_c['n_per_corner'] * len(cunits)}" if mc_c else "")
          + repro_txt + ")")
    return 0


def cmd_record(args) -> int:
    evidence_store.preflight_or_exit()
    run_dir = BUILD / args.run_id
    if not (run_dir / "run.json").is_file():
        raise SystemExit(f"record: run {args.run_id} has no run.json (nothing to record)")
    # One stable run state from analysis through provenance and staging: a replay or retry still submitting this run
    # rewrites run.json and the request directories, so a record read while it works could contradict the reports it
    # archives.  Take the run lock (the writers' own) for the whole record -- deterministic and MC -- and refuse if held.
    try:
        with sim_common.run_lock(run_dir):
            return _cmd_record_locked(args, run_dir)
    except sim_common.SubmitInFlight as exc:
        raise SystemExit(f"record: run {args.run_id} is being submitted or retried by another command: {exc}")


def _cmd_record_locked(args, run_dir: Path) -> int:
    man = sim_common.load_manifest(MANIFEST)
    meta = json.loads((run_dir / "run.json").read_text())
    if meta.get("axis") == "mc":
        return cmd_record_mc(args, man, run_dir, meta)
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    git_info = cr.git_state()
    if git_info["dirty"] and not args.allow_dirty:
        raise SystemExit("working tree is dirty: commit first so the record carries a clean-tree SHA")
    now = datetime.now(timezone.utc)
    axis = meta.get("axis", "main")
    procs = processes(man, axis)
    old = units = None
    replay_of = meta.get("replay_of")
    if replay_of:
        if args.supersedes and args.supersedes != replay_of:
            raise SystemExit(f"--supersedes {args.supersedes}: a replay of {replay_of} supersedes that record and no other")
        args.supersedes = replay_of
        old = load_predecessor(replay_of)
        replay_agrees_with_manifest(old, man)
        units = replay_units(old)
        if args.variant and args.variant != [old["variant"]["name"]]:
            raise SystemExit(f"--variant {args.variant}: the replay of {replay_of} ran {old['variant']['name']} and nothing else")
    ids = []
    for idx, variant in enumerate(args.variant or meta["variants"]):
        stamp = now if idx == 0 else datetime.now(timezone.utc)
        record_id = f"{stamp:%Y%m%d}-{stamp:%H%M%S}-{git_info['sha']}-{variant}" + ("" if axis == "main" else f"-{axis}")
        rec_dir, snap_dir = HERE / "records", HERE / "netlist-snapshots" / record_id
        corners_dir = evidence_store.stage_dir_for(SLUG, record_id)  # git-ignored scratch; stored below
        sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", corners_dir, snap_dir, evidence_store.manifest_path(SLUG, record_id)))
        res = analyze_variant(variant, run_dir, man, corners_dir)
        # per-request submit commit: a retried request ran at the retry's (clean) commit, not run.json's
        submit_git = submit_git_by_key(run_dir, lambda s: s["tag"] if s.get("variant") == variant else None)
        for rq in res["requests"]:
            rq["submit_git"] = submit_git_of_dir(run_dir / variant / rq["tag"]) or submit_git.get(rq["tag"])
        table = point_table(man, res["points"], procs)
        b = binding(table)
        margin = None
        if "vpor_up" in b:
            lo, hi = man["rails"]["low_v"], man["rails"]["high_v"]
            margin = {
                "rail_v": lo, "rail_hi_v": hi,
                "vpor_up_max_v": b["vpor_up"]["max_v"], "vpor_up_max_corner": b["vpor_up"]["max_corner"],
                "vpor_up_min_v": b["vpor_up"]["min_v"], "vpor_up_min_corner": b["vpor_up"]["min_corner"],
                "margin_mv": (lo - b["vpor_up"]["max_v"]) * 1e3,
                "vpor_up_min_below_rail_mv": (lo - b["vpor_up"]["min_v"]) * 1e3,
                "vpor_up_max_below_hi_mv": (hi - b["vpor_up"]["max_v"]) * 1e3,
            }
        snap_dir.mkdir(parents=True, exist_ok=True)
        for rate, _ in all_rates(man):
            d = run_dir / variant / rate_tag(rate)
            if (d / "netlist.spice").is_file():
                shutil.copyfile(d / "netlist.spice", snap_dir / f"{variant}_{rate_tag(rate)}.spice")
                shutil.copyfile(d / "request.json", snap_dir / f"{variant}_{rate_tag(rate)}.request.json")
            stage_rate_evidence(d, corners_dir / rate_tag(rate), run_dir)
        probe_text = ""
        if args.probe_note_file:
            probe_text = Path(args.probe_note_file).read_text().strip()
        # This experiment's DUTs are per-variant (see `variant.dut_netlists` and the record's
        # `Netlist provenance` line), so the shared xschem note -- which names one committed
        # DUT export -- is not stated here.
        pdk_d, tools_d = sim_common.record_pdk_tools(
            pdk, pin, meta, res["points"], res["requests"],
            lib_file=f"$PDK_ROOT/{pdk.variant}/{pin['ngspice_lib']} (fleet: models.pdk={pdk.variant}, models.lib={MODEL_LIB})",
            xschem_note=None,
        )
        # the fleet half of the `pdk` block (issue #678): what the machines that RAN the jobs
        # reported, reduced with the one shared producer -- a request that never reached the
        # fleet carries None and is not a job
        pdk_d |= sim_common.fleet_pdk_fields([q.get("runner_pdk") for q in res["requests"]], pin)
        v = man["variants"][variant]
        record = {
            "record_id": record_id,
            "timestamp": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "author": args.author or cr.default_author(),
            "supersedes": args.supersedes,
            "manifest_excerpt": {"title": man["title"], "claim": man["claim"], "primary_rate": man["rates"]["primary_v_per_s"][0]},
            "variant": {"name": variant, "description": v["description"], "bias_treatment": v["bias_treatment"], "schematic": "sim/" + SLUG + "/" + v["schematic"], "dut_netlists": v["dut_netlists"], "provenance": v.get("provenance"), "baseline_variant": v.get("baseline_variant")},
            "pdk": pdk_d,
            "tools": tools_d,
            "git": git_info,
            "run_git": meta.get("git"),
            "matrix": {"axis": axis, "process": procs, "temperature_c": man["corners"]["temperature_c"], "peak_v": man["sweep"]["peak_v"],
                       "rates_v_per_s": [r for r, _ in all_rates(man)], "n_corners": len(procs) * len(man["corners"]["temperature_c"]), "is_subset": False,
                       "axis_note": "main = the 5 MOS process corners (the issue's 5x3 grid)" if axis == "main" else man["corners"]["passive_skew"]["note"]},
            "definitions": {**man["grading"]["definitions"], "sweep": man["sweep"]["construction"], "rates": man["rates"]["construction"], "edge extraction": f"VDD sample step <= {tx.MAX_BRACKET_V * 1e3:g} mV around an edge, linear interpolation inside the bracket; POR_RAW state evaluated for VDD >= {tx.V_VALID:g} V only"},
            "requests": res["requests"],
            "points": res["points"],
            "table": table,
            "binding": b,
            "margin": margin,
            "probe": probe_text,
            "absent_coverage": [c for c in man["absent_coverage"] if not (variant.endswith(("-postlayout", "-biaspex")) and c.startswith("Post-layout parasitics are not included"))]
            + (["Post-layout scope: only por_comparator is extracted (lumped RC star per net, vertical-overlap coupling only, no lateral coupling, no distributed RC); the MOS models are rewritten 01v8 -> g5v0d10v5 because the layout lacks the hvi marker; bias_core and the testbench stimulus are schematic-level."] if variant.endswith("-postlayout") else [])
            + (["Post-layout scope: only bias_core is extracted (lumped RC star per net, vertical-overlap coupling only, no lateral coupling, no distributed RC; the ~5.9 mm of res_xhigh_po bodies are the drawn-geometry model cards, so their own distributed capacitance is not extracted beyond the per-net lumped cap); the MOS models are rewritten 01v8 -> g5v0d10v5 because the layout lacks the hvi marker; por_comparator and the testbench stimulus are schematic-level."] if variant.endswith("-biaspex") else []),
        }
        if old:
            submitted = {}
            for u in units:
                path = run_dir / variant / u["tag"] / "request.json"
                submitted[u["tag"]] = json.loads(path.read_text()) if path.is_file() else {}
            record["predecessor"] = predecessor_comparison(
                old, record, units, submitted, predecessor_reports(old), pin, man["grading"]["rate_guard_tolerance_v"])
        record["links"] = {
            "testbench": "sim/" + SLUG + "/" + v["schematic"], "manifest": f"sim/{SLUG}/experiment.json", "driver": f"sim/{SLUG}/run_thresholds_campaign.py",
            "extractor": f"sim/{SLUG}/threshold_extractor.py", "netlist_snapshots": f"sim/{SLUG}/netlist-snapshots/{record_id}/",
            "artifact_manifest": str(evidence_store.manifest_path(SLUG, record_id).relative_to(REPO_ROOT)),
            "artifact_summary": str(evidence_store.summary_path(SLUG, record_id).relative_to(REPO_ROOT)),
            "json": f"sim/{SLUG}/records/{record_id}.json", "record": f"sim/{SLUG}/records/{record_id}.md",
        }
        if old:
            record["links"]["archived_netlist"] = record["predecessor"]["archived_netlist"]["snapshot_dir"]
        record_json, markdown = serialize_record(record)  # rendered before anything is stored: a failure here leaves no manifest behind
        evidence_store.store_or_exit(SLUG, record_id, corners_dir)
        rec_dir.mkdir(parents=True, exist_ok=True)
        (rec_dir / f"{record_id}.json").write_text(record_json)
        (rec_dir / f"{record_id}.md").write_text(markdown)
        ids.append(record_id)
        replay_txt = ""
        if old:
            pc = record["predecessor"]
            replay_txt = (f"  [replay of {old['record_id']}: decks ran as archived {pc['decks_all_ran_as_archived']} "
                          f"(execution verified {pc['decks_execution_verified']}), "
                          f"fleet {pc['provenance']['open_pdks']['successor_fleet_verdict']}, "
                          f"{len(pc['status_changes'])} status change(s), {len(pc['corners_beyond_rate_guard_tolerance'])} point(s) beyond the {pc['rate_guard_tolerance_v'] * 1e3:g} mV reference "
                          f"({pc['comparison_coverage']['compared']} of {pc['comparison_coverage']['expected']} points compared on all three metrics; per metric "
                          + ", ".join(f"{k} {v}" for k, v in (pc['comparison_coverage'].get('per_metric_compared') or {}).items()) + ""
                          + ("" if pc['comparison_coverage']['compared'] == pc['comparison_coverage']['expected'] else "; TOLERANCE NOT FULLY ASSESSED") + ")]")
        print(f"record {variant}: {record_id}  ({b['n_ok']}/{b['n_total']} corners with a clean result){replay_txt}")
    return 0


def cmd_selftest(_args) -> int:
    return subprocess.call([sys.executable, "-I", str(HERE / "threshold_extractor.py")])


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    variants = ["ideal-bias", "real-bias-core", "ideal-bias-postlayout", "real-bias-core-postlayout", "real-bias-core-biaspex"]
    r = sub.add_parser("run")
    r.add_argument("--variant", action="append", choices=variants)
    r.add_argument("--axis", choices=AXES, default="main", help="main = tt/ss/ff/sf/fs (the 5x3 grid); passive-skew = ll/hh resistor/cap sections (separate records); mc = mismatch Monte Carlo supplement (real-bias-core, tt/ss x -40/27/125 C, one request per (process, temperature), issue #348)")
    r.add_argument("--mc-process", action="append", help="mc axis only: override the monte_carlo.process list (repeat once per process, e.g. --mc-process tt --mc-process ff); recorded in run.json and honored by record (issue #455 fresh-seed ff/sf/fs extension)")
    r.add_argument("--mc-seed", type=int, help="mc axis only: override the monte_carlo.seed base (fresh-seed campaign; recorded in run.json and honored by record)")
    r.add_argument("--mc-n", type=int, help="mc axis only: override monte_carlo.n_per_corner -- all N draws of a corner in that corner's ONE request, run on the fleet worker's local-parallel pool (issue #749); recorded in run.json and honored by record")
    r.add_argument("--mc-control-scale", type=float, help="mc axis only: also submit a known-bad control population per corner, identical to the nominal request except monte_carlo.mismatch_scale = SCALE x nominal local-mismatch sigma and its own seeds (the klt yield negative control, issue #749); needs --mc-control-seed")
    r.add_argument("--mc-control-seed", type=int, help="mc axis only: base seed of the control population (request k = seed + k); must not overlap the nominal request seeds")
    r.add_argument("--mc-control-n", type=int, help="mc axis only: draws per corner in the control population (default: the nominal N)")
    r.add_argument("--jobs", type=int, default=2, help="concurrent fleet submissions (max 2; the one-corner mc axis allows up to 8, issue #749)")
    r.add_argument("--run-id")
    r.add_argument("--retry-failed", action="store_true")
    r.add_argument("--replay-record", metavar="RECORD-ID",
                   help="re-run a committed deterministic record's OWN archived decks (netlist-snapshots/<record-id>/) instead of netlisting the "
                        "live tree, so the successor holds the circuit while the PDK pin changes (issue #678); pair with "
                        "`record --supersedes <record-id>`. Takes none of --axis / --variant / --mc-process / --mc-seed")
    sim_common.add_capacity_wait_arg(r)
    r.add_argument("--allow-dirty", action="store_true", help="debugging only; such a run must not be recorded")
    p = sub.add_parser("probe")
    p.add_argument("--variant", choices=variants, default="ideal-bias")
    p.add_argument("--rate", type=float)
    p.add_argument("--process", default="tt")
    p.add_argument("--temp", type=float, default=27)
    p.add_argument("--run-id")
    r = sub.add_parser("record")
    r.add_argument("--run-id", required=True)
    r.add_argument("--variant", action="append", choices=variants)
    r.add_argument("--probe-note-file")
    sim_common.add_record_args(r)
    r.add_argument("--against-record", help="mc axis: compare this run seed-for-seed against a prior mismatch-mc record id (issue #401)")
    r.add_argument("--allow-dirty", action="store_true")
    sub.add_parser("selftest")
    args = ap.parse_args(argv)
    return {"run": cmd_run, "probe": cmd_probe, "record": cmd_record, "selftest": cmd_selftest}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
