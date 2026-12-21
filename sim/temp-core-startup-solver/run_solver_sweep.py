#!/usr/bin/env python3
"""Solver / ramp-rate discrimination sweep for the temp_core cold-start FAILs (issue #86).

Question: are the six Overall-FAIL points in sim/temp-core-startup/ and
sim/temp-core-startup-en-delayed/ (record ee63b45, dirty tree) solver artifacts (a
non-physical branch landing that moves with integration settings) or real failures?

Every (EN scenario x solver/ramp variant) is ONE ``klt sim`` corner request over the FULL
45-point PVT matrix, submitted to the Spot batch fleet with an explicit ``--backend batch``
(sim/README.md rule 6: a solver sweep over only the six points proves little).  This script
never launches ngspice over a grid itself and never falls back to a local grid if the fleet
refuses; refusals are recorded.  ``probe`` runs SINGLE local points only.

Stages:  run | probe | record

A run directory need not hold every combo (issue #688): ``record --reuse RECORD-ID`` takes the grades of
every combo this run did not collect from a committed record's ``.json`` twin, with that record named as
their source, so a sweep completed across several fleet runs is accounted for as one 10-combo record.
``run --waveform-vectors`` bounds the waveform artifact a corner exports (``options.waveform_vectors``:
the saved set, the solver settings and the grading windows are untouched), which is how a corner whose
full ``save all`` rawfile runs to gigabytes becomes gradable.

``run --corner CORNER-ID`` submits only the named corner(s) of each combo to the fleet (a targeted re-run of
the corner a 45-point job could not integrate; the deck, the solver settings and the grading are unchanged).
A grid corner such a submission did not request is never ``missing`` from its record: with ``record --reuse``
it is that committed record's grade, marked ``reused_from``, so one corner can be replaced inside a combo
while the other 44 keep their provenance.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import itertools
import json
import math
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM_DIR = HERE.parent
REPO_ROOT = SIM_DIR.parent
sys.path.insert(0, str(SIM_DIR / "bin"))
import evidence_store  # noqa: E402
import sim_common  # noqa: E402

cr = sim_common.load_corner_run()
SLUG = "temp-core-startup-solver"
BUILD = REPO_ROOT / "sim" / "build" / SLUG
MODEL_LIB = sim_common.MODEL_LIB
say = sim_common.say
corner_id = sim_common.corner_id

PROCS = ["tt", "ss", "ff", "sf", "fs"]
TEMPS = [-40, 27, 125]
SUPPLIES = [2.97, 3.3, 3.63]
TSTOP = 10e-3
STEP = 10e-6

# The six FAIL points the issue names (EN scenario, corner id)
SIX = {
    "en-high": ["tt_-40c_3.30v", "tt_125c_3.30v", "ff_-40c_3.30v"],
    "en-delayed": ["tt_27c_3.63v", "tt_125c_3.63v", "sf_-40c_2.97v"],
}

# variant -> (.options extra, tramp seconds).  base = the deck of the ee63b45 records.
VARIANTS = {
    "base": ("method=gear trtol=50", 100e-6),
    "trtol7": ("method=gear trtol=7", 100e-6),
    "reltol2e-4": ("method=gear trtol=50 reltol=2e-4", 100e-6),
    "ramp1u": ("method=gear trtol=50", 1e-6),
    "ramp2m": ("method=gear trtol=50", 2e-3),
}
SCENARIOS = ["en-high", "en-delayed"]
DUTS = ("bias_core", "temp_core")

# Measurement windows: copied from the existing experiment.json files (NOT relaxed).
WINDOWS = {
    "ptat": (0.3, 2.6), "ctat": (0.2, 1.1), "na": (-1.0, 4.7), "nb": (-1.0, 4.7),
    "isup": (1e-8, 5e-5), "bias_ok": (2.0, 3.7), "ptat_settled": (0.0, 1e-3), "ctat_settled": (0.0, 1e-3),
}

# What `grade_wave` reads out of a saved waveform, and the two stimulus nodes kept beside them in a
# bounded artifact (the supply and the EN release, so the transient that produced a sampling pattern is visible)
WAVE_SIGNALS = ["v(ptat)", "v(ctat)", "v(xdut.na)", "v(xdut.nb)", "i(bvdd)", "v(bias_ok)"]
TRACE_SIGNALS = ["v(vdd)", "v(en)"]
DEFAULT_WAVEFORM_VECTORS = TRACE_SIGNALS + WAVE_SIGNALS
VECTOR_RE = re.compile(r"[vi]\([\w.\-]+\)")
GRADED_RE = re.compile(r"(\w+)=([^;]+?)(?=; |$)")


def grid():
    return [(p, t, v) for p in PROCS for t in TEMPS for v in SUPPLIES]


def subckt_text(name):
    txt = (REPO_ROOT / "design" / "netlist" / f"{name}.spice").read_text()
    return sim_common.drop_end(txt)


def embedded_subckt(text, name):
    """One DUT's text as `subckt_text()` embeds it in a deck: its comment header through `.ends` (None if absent)."""
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.startswith(f".subckt {name}")), None)
    if start is None:
        return None
    while start > 0 and lines[start - 1].startswith("*"):
        start -= 1
    end = next((i for i in range(start, len(lines)) if lines[i].strip() == ".ends"), None)
    return None if end is None else "\n".join(lines[start:end + 1]) + "\n"


def sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


def dut_from_snapshot(snapshot_id):
    """`(texts, info)`: every DUT's text byte-for-byte out of a prior record's frozen netlist snapshot."""
    snap = SIM_DIR / SLUG / "netlist-snapshots" / snapshot_id
    files = sorted(snap.glob("*.spice"))
    if not files:
        raise SystemExit(f"{snap} holds no netlist snapshot")
    texts = None
    for f in files:
        got = {n: embedded_subckt(f.read_text(), n) for n in DUTS}
        if None in got.values():
            raise SystemExit(f"{f.name} in {snap} carries no .subckt block for every DUT")
        if texts is not None and got != texts:
            raise SystemExit(f"{snap}: the snapshot files disagree on the DUT subcircuits")
        texts = got
    return texts, {"snapshot": snapshot_id, "source": f"sim/{SLUG}/netlist-snapshots/{snapshot_id}",
                   "files": len(files), "sha256": {n: sha256(t) for n, t in texts.items()}}


def submitted_duts(run_dir):
    """The DUT subcircuits the run's own decks carry, or None when it submitted none / the decks disagree."""
    got = None
    for f in sorted(Path(run_dir).glob("*__*/netlist.spice")):
        cur = {n: embedded_subckt(f.read_text(), n) for n in DUTS}
        if None in cur.values() or (got is not None and cur != got):
            raise SystemExit(f"{f}: the run's submitted decks carry no single consistent DUT")
        got = cur
    return got


def dut_block(info, run_dir=None):
    """The record's `dut` block: the run's DUT source, and how each DUT compares with the committed netlist.

    With no snapshot the DUT is read off the run's own submitted decks when they exist, never off the
    recording checkout, so a netlist change between submit and record cannot re-attribute the run."""
    current = {n: embedded_subckt(subckt_text(n), n) for n in DUTS}
    if info is None:
        used = submitted_duts(run_dir) if run_dir else None
        used = used or current
        return {"snapshot": None, "source": "design/netlist/{bias_core,temp_core}.spice (as submitted in the run's decks)",
                "sha256": {n: sha256(t) for n, t in used.items()},
                "vs_current_committed": {n: {"identical": used[n] == current[n]} for n in DUTS}}
    texts, again = dut_from_snapshot(info["snapshot"])
    if again != info:
        raise SystemExit(f"snapshot {info['snapshot']} no longer hashes to the DUT this run submitted")
    vs = {}
    for n in DUTS:
        changed = [] if texts[n] == current[n] else [
            ln for ln in difflib.unified_diff(current[n].splitlines(), texts[n].splitlines(), lineterm="", n=0)
            if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
        vs[n] = {"identical": texts[n] == current[n], "changed_lines": changed}
    return {**info, "vs_current_committed": vs}


def netlist_provenance_line(rid, dut):
    base = f"in a generated testbench (see `netlist-snapshots/{rid}/`); per-DUT sha256 in the `.json` twin"
    if dut["snapshot"] is None:
        return f"- **Netlist provenance**: schematic-derived committed `design/netlist/{{bias_core,temp_core}}.spice` {base}"
    parts = [f"`{n}` " + ("is byte-identical to the current committed netlist" if vs["identical"] else
             f"differs from the current committed `design/netlist/{n}.spice` ({len(vs['changed_lines'])} changed lines, listed in the `.json` twin)")
             for n, vs in dut["vs_current_committed"].items()]
    return (f"- **Netlist provenance**: DUT subcircuits taken byte-for-byte from the frozen netlist snapshot "
            f"`netlist-snapshots/{dut['snapshot']}/` (the historical circuit revision, held fixed across the PDK re-pin) {base}; "
            + "; ".join(parts) + "; the historical revision is what ran")


def supersedes_dut_note(dut):
    """The clause a superseding record's `Supersedes` line adds when the run kept the historical DUT."""
    if dut["snapshot"] is None:
        return ""
    return (f", under the current `sim/pdk.json` pin and with the DUT subcircuits of frozen snapshot "
            f"`{dut['snapshot']}` (so the circuit is the predecessor's, not the current committed one)")


def build_netlist(scenario, variant, dut=None):
    opts, tramp = VARIANTS[variant]
    ten_start = tramp + 200e-6
    ten_end = ten_start + 50e-6
    en_node = "VDD" if scenario == "en-high" else "EN"
    texts, info = dut if dut else ({n: subckt_text(n) for n in DUTS}, None)
    src = ("committed design/netlist/{bias,temp}_core.spice" if info is None
           else "the {bias,temp}_core subcircuits frozen in " + info["source"] + " (historical circuit revision)" if info.get("snapshot")
           else "the {bias,temp}_core subcircuits as submitted in " + info["source"])
    lines = [
        f"* {SLUG} ({scenario}, {variant}): generated by sim/{SLUG}/run_solver_sweep.py -- do not edit",
        "* Same circuit/topology as sim/temp-core-startup{,-en-delayed}/testbench (V1 PWL ramp 0->vsup over tramp;",
        "* XBIAS + XDUT; EN tied to VDD or released after the supply is up). VDD is a behavioural source equal",
        "* to that PWL ramp, driven from klt's swept VSET source. DUT = " + src + ".",
        f".param tramp={tramp:.9g}",
        f".param ten_start={ten_start:.9g}",
        f".param ten_end={ten_end:.9g}",
        f".param tstop={TSTOP:.9g}",
        f".options wnflag=1 {opts}",
        "* ng_nomodcheck: same as sim/spiceinit; carried in the netlist because the fleet runner ignores options.ngspice_init",
        *sim_common.NOMODCHECK_CONTROL.splitlines(),
        "VSET vsetn 0 3.3",
        "* unit PWL ramp keeps the exact breakpoint at tramp that the original V1 PWL source had; BVDD scales it by the swept VSET",
        "VRAMP rampn 0 PWL(0 0 {tramp} 1 {tstop} 1)",
        "BVDD VDD 0 V = v(vsetn)*v(rampn)",
    ]
    if scenario == "en-delayed":
        lines += ["VENR enrampn 0 PWL(0 0 {ten_start} 0 {ten_end} 1 {tstop} 1)", "BEN EN 0 V = v(vsetn)*v(enrampn)"]
    lines += [
        "XBIAS VDD 0 IBIAS VREF BIAS_OK bias_core",
        f"XDUT VDD 0 IBIAS {en_node} PTAT CTAT temp_core",
        "",
        texts["bias_core"],
        texts["temp_core"],
        ".end",
    ]
    return "\n".join(lines) + "\n"


def parse_waveform_vectors(text):
    """`options.waveform_vectors` for a request: the comma-separated list given, else the driver's own default.

    The artifact must still carry every signal `grade_wave` reads, so a list that drops one is refused
    rather than submitted: such a corner would come back ungradable.  Nothing here touches the deck."""
    names = [n.strip().lower() for n in (text or ",".join(DEFAULT_WAVEFORM_VECTORS)).split(",") if n.strip()]
    bad = [n for n in names if not VECTOR_RE.fullmatch(n)]
    if bad:
        raise SystemExit(f"--waveform-vectors: not ngspice vector names: {bad}")
    out = []
    for n in names:
        if n not in out:
            out.append(n)
    lack = [n for n in WAVE_SIGNALS if n not in out]
    if lack:
        raise SystemExit(f"--waveform-vectors must keep every graded signal; missing {lack}")
    return out


def vectors_for(scenario, wavevec):
    """The vectors to request for one scenario's deck: `v(en)` exists only where the DUT enable is its own node
    (EN-delayed); the EN-high deck ties the enable straight to VDD, so asking for it makes klt report
    `waveform_vectors_missing` and return no waveform at all.  The graded signals are never dropped."""
    return [n for n in wavevec if not (n == "v(en)" and scenario == "en-high")]


def build_request(backend, corners=None, timeout=3000, capacity_wait_s=0, waveform_vectors=None):
    p, t, v = (corners or (PROCS, TEMPS, SUPPLIES))
    req = sim_common.base_request(
        "netlist.spice", backend,
        {"process": p, "supply_v": {"vset": v}, "temperature_c": t},
        {"kind": "tran", "args": f"{STEP:.6g} {TSTOP:.6g} uic"},
        [{"name": "vdd_end", "spice": f".meas tran vdd_end FIND v(vdd) AT={TSTOP:.6g}", "unit": "V"}],
        timeout, capacity_wait_s,
    )
    if waveform_vectors:
        req["options"]["waveform_vectors"] = list(waveform_vectors)  # bounds the exported artifact only
    return req


def parse_corners(values):
    """`run --corner`: the listed grid corners as `(process, temperature, supply)` tuples, de-duplicated in the order given;
    None when none was given, which is the full grid.  A corner off the declared grid is refused: it has no grade to compare with."""
    if not values:
        return None
    out = []
    for cid in values:
        try:
            p, t, v = parse_cid(cid)
        except ValueError:
            p, t, v = None, None, None
        if (p, t, v) not in grid():
            raise SystemExit(f"--corner {cid!r}: not a corner of the declared grid (process {PROCS}, temperature {TEMPS} C, supply {SUPPLIES} V)")
        if (p, t, v) not in out:
            out.append((p, t, v))
    return out


def corner_axes(corners):
    """The request axes holding the listed corners: the sorted union of each axis.  A request declares a cross product, so
    several listed corners can bring unlisted ones along; those run and are graded like the listed ones."""
    procs, temps, volts = zip(*corners)
    return sorted(set(procs)), sorted(set(temps)), sorted(set(volts))


def requested_corners(run_dir, combo):
    """The grid corners the combo's own saved request declared (the cross product of its corner axes), or None when no
    request can be read: then the whole grid is what the run asked for.  A grid corner outside this set was never
    submitted by this run, which is a different fact from a requested corner the report omitted."""
    axes = saved_axes(run_dir, combo)  # refuses off-grid numeric axes before any display id is made
    if axes is not None:
        return {corner_id(p, t, v) for p, t, v in itertools.product(*axes)}
    return history_corners(run_dir, combo)  # no readable request: what the run's own history says it submitted, if it says


def declared_coordinates(run_dir, combo):
    """The exact `(process, temperature, supply)` coordinates the combo asked the fleet for: the cross product of its saved
    request's axes, else of the corners its run history recorded, else the whole grid.  Numeric, never the rounded display id."""
    axes = saved_axes(run_dir, combo)
    if axes is None:
        ids = history_corners(run_dir, combo)
        axes = corner_axes([parse_cid(c) for c in ids]) if ids else corner_axes(grid())
    return set(itertools.product(*axes))


def _run_invocations(run_dir):
    """The run's invocations (`run.json` and each resume), or [] when its history cannot be read."""
    try:
        meta = json.loads((run_dir / "run.json").read_text())
        return [meta, *meta.get("resumes", [])]
    except (OSError, ValueError, AttributeError):
        return []


def _real_submission(r, combo):
    return isinstance(r, dict) and r.get("combo") == combo and "skipped" not in r and "error" not in r


def _target_ids(ids):
    """The corner ids a recorded selection asked for (the cross product of its axes), or None for the whole grid."""
    if not ids:
        return None
    got = {corner_id(p, t, v) for p, t, v in itertools.product(*corner_axes(parse_corners(list(ids))))}
    return None if got == {corner_id(*g) for g in grid()} else got


def history_corners(run_dir, combo):
    """The grid corners the run's saved history says the combo's latest real submission asked for (the cross product of the
    corner ids it recorded), or None when that submission was the whole grid or the history holds none for the combo.
    A run saved before targeted submissions recorded no corners, which reads as the whole grid, as it always did.

    `submit_results` is saved only after an invocation's batch finishes, so an invocation interrupted after an older real
    submission leaves no entry of its own: the retained report may be the older attempt's or the interrupted one's.  When
    such a later invocation targeted the combo differently, the history cannot identify the attempt that produced the
    report and the lookup is refused, never resolved by taking the older entry."""
    sub, after = None, []  # the latest real submission, and the invocations after it that included the combo unrecorded
    for inv in _run_invocations(run_dir):
        subs = [r for r in inv.get("submit_results") or [] if _real_submission(r, combo)]
        errs = [r for r in inv.get("submit_results") or [] if isinstance(r, dict) and r.get("combo") == combo
                and "error" in r and "skipped" not in r]
        if subs:
            sub, after = subs[-1], []  # the latest submission of the combo wins
        elif errs:
            after.append(inv)  # an errored attempt may have published a report before it failed: its target is uncertain too
        elif "submit_results" not in inv and combo.split("__") in [list(c) for c in inv.get("combos") or []]:
            after.append(inv)
    older = _target_ids(sub.get("corners")) if sub is not None else None
    if sub is not None:
        for inv in after:
            pick = (inv.get("inherited_corners") or {}).get(combo) or inv.get("corners")
            if _target_ids(pick) != older:
                raise SystemExit(f"{combo}: has no saved request, and an invocation of this run that targeted it differently "
                                 f"({', '.join(pick) if pick else 'the whole grid'}) was interrupted before its submission was "
                                 f"recorded, after an earlier submission ({', '.join(sub.get('corners') or []) or 'the whole grid'}): "
                                 f"the history cannot show which attempt produced the retained report. Nothing is recorded or "
                                 f"resumed; restore request.json or use a new --run-id")
    return older


def unrecoverable_target(run_dir, combo):
    """True when the combo has no readable request and no submission in the run's history, yet an invocation that included it
    was targeted: the selection cannot be recovered, so the run is ambiguous and is not to be read as the whole grid."""
    if saved_axes(run_dir, combo) is not None:
        return False
    invs = _run_invocations(run_dir)
    if any(_real_submission(r, combo) for inv in invs for r in inv.get("submit_results") or []):
        return False
    pair = combo.split("__")
    return any((inv.get("inherited_corners") or {}).get(combo)
               or (inv.get("corners") and pair in [list(c) for c in inv.get("combos") or []]) for inv in invs)


def saved_axes(run_dir, combo):
    """`(process, temperature, supply)` axes of the combo's own saved request, or None when none can be read."""
    try:
        ax = json.loads((run_dir / combo / "request.json").read_text())["corners"]
        axes = list(ax["process"]), list(ax["temperature_c"]), list(ax["supply_v"]["vset"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    # the exact numeric axes must be declared grid values: a supply of 2.974 V would otherwise display as `2.97v`
    on_grid = set(grid())
    off = sorted(f"{p}/{t}C/{v}V" for p, t, v in itertools.product(*axes) if (p, t, v) not in on_grid)
    if off:
        raise SystemExit(f"{combo}: the saved request names coordinates off the declared grid ({', '.join(off)}); "
                         f"refusing to reuse, record or grade it. Restore request.json or use a new --run-id")
    return axes


def inherited_axes(run_dir, combos):
    """`{combo: [corner ids]}` for each combo a resume would submit that has no saved request of its own (the invocation was interrupted
    before reaching it) and that an earlier invocation of this run targeted.  The earlier invocations' `--corner` selections
    for the combo must agree; a combo whose selections differ is refused before anything is submitted, never guessed."""
    meta = json.loads((run_dir / "run.json").read_text())
    out = {}
    for s_, v_ in combos:
        name = f"{s_}__{v_}"
        if sim_common.report_usable(run_dir / name / "report.json") or saved_axes(run_dir, name) is not None:
            continue
        picks = {tuple((inv.get("inherited_corners") or {}).get(name) or inv.get("corners") or ()) for inv in [meta, *meta.get("resumes", [])]
                 if [s_, v_] in [list(c) for c in inv.get("combos") or []]}
        if len(picks) > 1:
            raise SystemExit(f"{name}: the run's earlier invocations selected different corners for it "
                             f"({'; '.join(sorted(', '.join(p) or 'the whole grid' for p in picks))}) and it has no saved request: "
                             f"nothing is submitted. Pass --corner to choose, or use a new --run-id")
        pick = next(iter(picks), ())
        if pick:
            parse_corners(list(pick))  # a saved id that no longer parses is refused here, before any submit
            out[name] = list(pick)
    return out


def cmd_run(args):
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    git = cr.git_state()
    sim_common.refuse_unsubmittable(git, args.allow_dirty)
    dut = dut_from_snapshot(args.dut_snapshot) if args.dut_snapshot else None
    wavevec = parse_waveform_vectors(args.waveform_vectors) if args.waveform_vectors is not None else []
    corners = parse_corners(args.corner)
    run_id, run_dir, now = sim_common.open_run(
        BUILD, args.run_id, git["sha"], reuse="allow" if args.resume else None)
    if args.resume and not dut:  # checked on the resolved run directory: --run-id is optional
        prior = submitted_duts(run_dir)
        if prior and prior != {n: embedded_subckt(subckt_text(n), n) for n in DUTS}:
            raise SystemExit("a resume keeps the run's DUT: the committed netlist changed since this run was submitted; "
                             "pass --dut-snapshot for the original, or start a new run")
    combos = [(s, v) for s in (args.scenario or SCENARIOS) for v in (args.variant or list(VARIANTS))]
    if args.resume and corners:
        # an explicit target must not be silently dropped because the combo already holds a usable report of another one
        want = {corner_id(p, t, v) for p, t, v in itertools.product(*corner_axes(corners))}
        clash = []
        for s_, v_ in combos:
            d_ = run_dir / f"{s_}__{v_}"
            if not sim_common.report_usable(d_ / "report.json"):
                continue  # nothing is kept for this combo, so there is no report whose target could clash (and no history to reconcile)
            had = requested_corners(run_dir, f"{s_}__{v_}")
            if had is None and any(_real_submission(r, f"{s_}__{v_}") for inv in _run_invocations(run_dir) for r in inv.get("submit_results") or []):
                had = {corner_id(*g_) for g_ in grid()}  # a known whole-grid submission, even with its request file gone
            no_history = had is None  # no saved request, no corners in history and no recorded submission of the combo
            rows = None
            if no_history and sim_common.report_usable(d_ / "report.json"):
                try:  # the only evidence left of what was submitted is what the retained report returned
                    rows = {corner_id(c["process"], c["temperature_c"], c["supply_v"]["vset"])
                            for c in json.loads((d_ / "report.json").read_text())["corners"]}
                except (OSError, ValueError, KeyError, TypeError):
                    rows = set()
            if rows is not None and not want <= rows:
                clash.append(f"{s_}__{v_} (no saved request or recorded submission; its retained report lacks "
                             f"{', '.join(sorted(want - rows))}, so it cannot be shown to match --corner)")
            elif rows is not None:
                # the display id rounds the supply (2.970 V and 2.974 V share `2.97v`), and the skip this resume would take
                # appends a targeted invocation with no submission history, which `record` then refuses for the same report:
                # the ambiguity is refused here, before run.json is touched, never resolved by guessing
                clash.append(f"{s_}__{v_} (no saved request or recorded submission: the retained report cannot show which "
                             f"coordinates were submitted, and skipping it would leave a targeted run `record` refuses; "
                             f"record the run as it is, or use a new --run-id)")
            elif sim_common.report_usable(d_ / "report.json") and unrecoverable_target(run_dir, f"{s_}__{v_}"):
                clash.append(f"{s_}__{v_} (its earlier target is not recoverable from the run's history)")
            elif sim_common.report_usable(d_ / "report.json") and had is not None and had != want:
                clash.append(f"{s_}__{v_} (saved request: {len(had)} corner(s), --corner: {len(want)})")
        if clash:
            raise SystemExit("a resume keeps a usable report, and its saved request names other corners than --corner: "
                             + ", ".join(clash) + "; nothing is submitted. Use a new --run-id for the new target")
    inherit = {}  # combo -> corner ids: a resume without --corner keeps the selection the run's earlier invocations made for the combo
    if args.resume and not corners and (run_dir / "run.json").is_file():
        inherit = inherited_axes(run_dir, combos)  # ids; each is recorded below so a later resume reads the same selection
    this = {"started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "klt_client": sim_common.klt_version(),
            "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"), "git": git, "combos": combos,
            "dut": dut[1] if dut else None, "waveform_vectors": wavevec,
            "corners": [corner_id(*c) for c in corners] if corners else None,
            **({"inherited_corners": inherit} if inherit else {})}
    if args.resume and (run_dir / "run.json").is_file():
        # keep the original run's provenance; a resume is appended, never overwrites it
        meta = json.loads((run_dir / "run.json").read_text())
        if meta.get("dut") != this["dut"]:
            raise SystemExit("a resume keeps the run's DUT source: pass the same --dut-snapshot, or none")
        meta.setdefault("resumes", []).append(this)
        cur = this
    else:
        meta = {"run_id": run_id, **this}
        cur = meta
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")

    def one(sv):
        s, v = sv
        name = f"{s}__{v}"
        d = run_dir / name
        if sim_common.report_usable(d / "report.json"):
            return {"combo": name, "skipped": "usable report exists"}
        # submit_prepared archives an unusable earlier report as attemptN/ instead of
        # overwriting it, so a --resume keeps the refusal that made the resume necessary
        axes = corner_axes(corners) if corners else None
        from_saved = None
        if axes is None and args.resume:
            from_saved = saved_axes(run_dir, name)
            axes = from_saved or (corner_axes(parse_corners(inherit[name])) if name in inherit else None)  # a resume without --corner re-submits what the combo was asked for
            if axes is not None and len(axes[0]) * len(axes[1]) * len(axes[2]) == len(grid()):
                axes = None
        n_sub = len(axes[0]) * len(axes[1]) * len(axes[2]) if axes else len(grid())  # the cross product is what the fleet runs
        res = sim_common.submit_prepared(
            d, build_netlist(s, v, dut),
            build_request("batch", corners=axes,
                          capacity_wait_s=args.wait_for_capacity, waveform_vectors=vectors_for(s, wavevec)),
            f"{name}: {n_sub} point{'s' if n_sub != 1 else ''} -> batch fleet"
            + (f" ({len(corners)} listed; the request is their cross product)" if corners and n_sub != len(corners) else ""), name)
        return {"combo": name, **res, "waveform_vectors": vectors_for(s, wavevec),
                **({"corners": this["corners"]} if corners else
                   {"corners": [corner_id(p, t, v) for p, t, v in itertools.product(*axes)],
                    "corners_from": "saved request" if from_saved else "saved run"} if axes else {})}

    results = sim_common.fan_out(one, combos, args.jobs, label=lambda sv: f"{sv[0]}__{sv[1]}", tag="combo")
    cur["submit_results"] = results
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"raw outputs: {run_dir}")
    return 0


CID_RE = re.compile(r"([a-z]+)_(-?[0-9]+)c_([0-9]+(?:\.[0-9]+)?)v")


def parse_cid(cid):
    """`(process, temperature, supply)` of a corner id such as `ff_-40c_2.97v`; ValueError for anything not of that exact
    form, so a missing or wrong unit suffix is refused rather than read as a different operating point."""
    m = CID_RE.fullmatch(cid or "")
    if not m:
        raise ValueError(f"not a corner id: {cid!r}")
    return m.group(1), int(m.group(2)), float(m.group(3))


def run_dut(run_dir):
    """The DUT a saved run submitted: `(texts, info)` from its `run.json` snapshot id, or None for the committed netlist."""
    meta = json.loads((run_dir / "run.json").read_text())
    info = meta.get("dut")
    if not info:
        # a legacy / default run: its DUT is whatever its own submitted decks carry (as the record path reads it), never the checkout
        used = submitted_duts(run_dir)
        return None if used is None else (used, {"snapshot": None, "source": "the run's own submitted decks"})
    texts, again = dut_from_snapshot(info["snapshot"])
    if again != info:
        raise SystemExit(f"snapshot {info['snapshot']} no longer hashes to the DUT run {run_dir.name} submitted")
    return texts, again


def cmd_probe(args):
    """Single-corner LOCAL probes (never a grid)."""
    run_dir = BUILD / args.run_id
    dut = run_dut(run_dir)  # a probe of a run decks the DUT that run submitted
    wavevec = parse_waveform_vectors(args.waveform_vectors) if args.waveform_vectors is not None else []
    for item in args.point:
        scen, variant, cid = item.split(":")
        p, t, v = parse_cid(cid)
        d = run_dir / "probe" / f"{scen}__{variant}__{cid}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "netlist.spice").write_text(build_netlist(scen, variant, dut))
        req = build_request("local", ([p], [t], [v]), waveform_vectors=vectors_for(scen, wavevec))
        (d / "request.json").write_text(json.dumps(req, indent=2) + "\n")
        say(f"[probe] local single corner {scen} {variant} {cid}")
        pr = sim_common.run_local_probe(d)
        say(f"[probe] exit {pr.returncode}")
    return 0


def reversals(t, xs, t_from, eps):
    """How often `xs` turns back on itself after `t_from` (both legs longer than `eps`): a chattering node counts
    nearly once per row, a settling one a handful of times, a flat one not at all."""
    n, last = 0, 0.0
    for i in range(2, len(t)):
        if t[i] <= t_from:
            continue
        d = xs[i] - xs[i - 1]
        if abs(d) <= eps:
            continue
        if last and (d > 0) != (last > 0):
            n += 1
        last = d
    return n


def wave_shape(wave, variant):
    """How a saved waveform sampled its own run: the row count, the smallest timestep and where it fell, and how
    the rows and the three loop nodes behave across the deck's phases -- the supply ramp (to `tramp`), the supply
    up with EN still low, the EN release (ten_start..ten_end after this variant's ramp) and the settled remainder.
    This is the evidence behind a "chattering or numerical artifact" reading; it grades nothing."""
    t = wave["time"]
    tramp = VARIANTS[variant][1]
    en0, en1 = tramp + 200e-6, tramp + 250e-6
    dts = [t[i] - t[i - 1] for i in range(1, len(t))]
    i_min = min(range(len(dts)), key=dts.__getitem__) if dts else None
    rows = {"ramp": sum(1 for x in t if x <= tramp), "en_low": sum(1 for x in t if tramp < x <= en0),
            "en_release": sum(1 for x in t if en0 < x <= en1), "settled": sum(1 for x in t if x > en1)}
    nodes = {}
    for key, sig in (("ptat", "v(ptat)"), ("na", "v(xdut.na)"), ("nb", "v(xdut.nb)")):
        xs = [x for x, tt in zip(wave[sig], t) if tt > en1]
        if xs:
            eps = 1e-6 * max(1.0, max(abs(x) for x in xs))
            nodes[key] = {"reversals_after_en_release": reversals(t, wave[sig], en1, eps), "reversal_eps": eps,
                          "span_after_en_release": max(xs) - min(xs)}
    # the supply current the chatter rides on: a non-physical landing keeps isup <= 0, whatever the loop nodes do
    isup = [-x for x, tt in zip(wave["i(bvdd)"], t) if tt > en1]
    supply = {"min": min(isup), "max": max(isup), "fraction_nonpositive": sum(1 for x in isup if x <= 0) / len(isup)} if isup else None
    return {"n_rows": len(t), "t_end": t[-1], "min_dt": dts[i_min] if dts else None,
            "min_dt_at": t[i_min + 1] if dts else None, "rows_by_phase": rows,
            "loop_nodes_after_en_release": nodes, "isup_after_en_release": supply}


def grade_wave(wave, scenario, variant):
    """Same quantities and windows as the experiment.json measurements, read from the saved waveform."""
    import math
    t = wave.get("time", [])
    need = WAVE_SIGNALS
    miss = [n for n in need if n not in wave]
    if len(t) < 20 or miss:
        return {"status": "nonconverged", "reason": f"waveform short/missing (n={len(t)}, missing={miss})"}
    if any((not math.isfinite(x)) for n in need for x in wave[n]):
        return {"status": "nonconverged", "reason": "non-finite samples"}
    if t[-1] < TSTOP * 0.999:
        return {"status": "nonconverged", "reason": f"ended at {t[-1]:.4g}s < tstop"}
    tb = t[-1] - 1e-3
    m = {
        "ptat": wave["v(ptat)"][-1], "ctat": wave["v(ctat)"][-1],
        "na": wave["v(xdut.na)"][-1], "nb": wave["v(xdut.nb)"][-1],
        "isup": -wave["i(bvdd)"][-1], "bias_ok": wave["v(bias_ok)"][-1],
        "ptat_settled": abs(wave["v(ptat)"][-1] - sim_common.interp_at(t, wave["v(ptat)"], tb)),
        "ctat_settled": abs(wave["v(ctat)"][-1] - sim_common.interp_at(t, wave["v(ctat)"], tb)),
    }
    fails = [k for k, (lo, hi) in WINDOWS.items() if not (lo <= m[k] <= hi)]
    # the settling checks compare the final sample with tstop - 1 ms; keep that earlier sample beside the final one
    one_ms = {"ptat": sim_common.interp_at(t, wave["v(ptat)"], tb), "ctat": sim_common.interp_at(t, wave["v(ctat)"], tb),
              "na": sim_common.interp_at(t, wave["v(xdut.na)"], tb), "nb": sim_common.interp_at(t, wave["v(xdut.nb)"], tb),
              "isup": -sim_common.interp_at(t, wave["i(bvdd)"], tb), "bias_ok": sim_common.interp_at(t, wave["v(bias_ok)"], tb)}
    return {"status": "pass" if not fails else "fail", "m": m, "fails": fails,
            "one_ms_earlier": one_ms, "shape": wave_shape(wave, variant)}


ORIG = {  # the six issue-#86 points: (record file, scenario) and the originally recorded failure (ee63b45, dirty tree)
    "en-high": ("sim/temp-core-startup/records/20260826-053032-ee63b45.json", "temp-core-startup"),
    "en-delayed": ("sim/temp-core-startup-en-delayed/records/20260826-054047-ee63b45.json", "temp-core-startup-en-delayed"),
}


def reused_entry(doc, record_id, scen, var):
    """One combo's `load_results()`-shaped entry rebuilt from a committed record's `.json` twin.

    Every grade that record holds comes across at the precision it holds it (a `graded:` string is built
    from Python reprs, so the floats round-trip), together with the twin's own fleet block.  The raw klt
    reports behind it were never committed, so the entry's `report` carries only what the twin states
    and names the record: nothing is re-read, re-graded or re-stamped here.  None when the record did
    not run that combo -- a NOT-RUN combo is not evidence and is never reused."""
    combo = f"{scen}__{var}"
    s = doc.get("summary", {}).get(combo)
    if not s or s.get("status") != "ran":
        return None
    # a combo the twin itself reused keeps naming the record that collected it, so a second reuse never re-attributes it
    record_id = s.get("reused_from") or record_id
    pts = {}
    for cid, gp in s["points"].items():
        # a point its record itself took from an earlier one keeps naming that one: a second reuse never re-attributes it
        g = {"reused_from": gp.get("reused_from") or record_id, "klt_status": None, "log": None, "deck": None}
        # a gap in its record, not a grade it collected: no job to credit, so none is named.  A combo that record itself reused
        # whole (`reused_from`) drops `targeted` but leaves an omitted point unnamed, so that too stays a gap on every later reuse
        if is_not_requested(gp) or (is_omitted(gp) and (s.get("targeted") or (s.get("reused_from") and not gp.get("reused_from")))):
            g["reused_from"] = None
        if gp["status"] in ("pass", "fail"):
            m = {k: float(v) for k, v in GRADED_RE.findall(gp["graded"])}
            if set(m) != set(WINDOWS):
                raise SystemExit(f"record {record_id}: {combo} {cid} carries a grade this driver cannot read back")
            g.update(status=gp["status"], m=m, fails=s.get("failing", {}).get(cid, {}).get("fails", []))
        else:
            g.update(status=gp["status"], reason=gp.get("reason"))
        pts[cid] = g
    return {"scenario": scen, "variant": var, "points": pts, "refusal": None, "reused_from": record_id,
            "report": {"environment": {"remote": dict(s.get("fleet") or {}), "engine_version": s.get("ngspice_engine_version")},
                       "reused_from": record_id}}


def engine_diagnostic(corner):
    """`; engine diagnostic: ...` from klt's own record of why a corner stopped -- each code it raised and, for a
    `timestep_too_small`, when it struck, the timestep it collapsed to and the node it names -- or an empty string when
    klt raised nothing.  An aborted corner exports no waveform to read an endpoint from, so this is where its endpoint is stated."""
    diags = [d for d in (corner.get("diagnostics") or []) if isinstance(d, dict) and d.get("code")]
    if not diags:
        return ""
    parts = []
    for d in diags:
        if d["code"] == "timestep_too_small" and d.get("time_s") is not None:
            parts.append(f"{d['code']} at {d['time_s']:.6g} s"
                         + (f", timestep {d['timestep_s']:.3g} s" if d.get("timestep_s") is not None else "")
                         + (f", node {d['node']}" if d.get("node") else ""))
        else:
            parts.append(str(d["code"]))
    return "; engine diagnostic: " + "; ".join(parts)


def wave_end(wave):
    """Where a waveform that stopped before tstop ended: its last sample time, its row count, its smallest timestep and where that
    fell, and the six graded signals at the last sample.  An ungraded corner's waveform is still evidence of how the corner ended."""
    t = wave["time"]
    dts = [t[i] - t[i - 1] for i in range(1, len(t))]
    i_min = min(range(len(dts)), key=lambda i: dts[i]) if dts else None
    return {"t_end": t[-1], "n_rows": len(t), "min_dt": dts[i_min] if dts else None, "min_dt_at": t[i_min + 1] if dts else None,
            "last": {"ptat": wave["v(ptat)"][-1], "ctat": wave["v(ctat)"][-1], "na": wave["v(xdut.na)"][-1], "nb": wave["v(xdut.nb)"][-1],
                     "isup": -wave["i(bvdd)"][-1], "bias_ok": wave["v(bias_ok)"][-1]}}


def early_end_of(wave):
    """`wave_end(wave)` for a waveform that really stopped before tstop, else None: the time axis must be there, finite and
    non-decreasing, the six graded signals as long as it, and the last sample short of tstop with every signal finite there.
    A waveform that is ungraded for another reason (a non-finite sample inside it, a missing column) did not end early."""
    t = wave.get("time")
    if not t or not all(k in wave and len(wave[k]) == len(t) for k in WAVE_SIGNALS):
        return None
    if not all(math.isfinite(x) for x in t) or any(b < a for a, b in zip(t, t[1:])):
        return None
    if not t[-1] < TSTOP * 0.999 or not all(math.isfinite(wave[k][-1]) for k in WAVE_SIGNALS):
        return None
    return wave_end(wave)


def load_results(run_dir, reuse=None):
    """{combo: {'report': dict|None, 'points': {cid: graded}}} -- graded from the retrieved waveforms.

    With `reuse` (`{'record': id, 'doc': twin}`) a combo this run directory holds no usable report for is
    taken from that committed record instead (`reused_entry()`), so nothing the record ran is left NOT-RUN.
    Inside a combo this run did collect, a grid corner its own request never declared (a `run --corner`
    submission) is that record's grade too, marked `reused_from` under `reused_points` -- never `missing`,
    which is what a requested corner the report omitted is."""
    out = {}
    for scen in SCENARIOS:
        for var in VARIANTS:
            combo = f"{scen}__{var}"
            rp = run_dir / combo / "report.json"
            ent = {"scenario": scen, "variant": var, "report": None, "points": {}, "refusal": None}
            if sim_common.report_usable(rp):
                rep = json.loads(rp.read_text())
                ent["report"] = rep
                if unrecoverable_target(run_dir, combo):
                    raise SystemExit(f"{combo}: the run targeted specific corners but neither its saved request nor its submission "
                                     f"history says which; recording it would read a one-corner run as the whole grid. "
                                     f"Restore {combo}/request.json or use a new --run-id")
                asked = requested_corners(run_dir, combo)
                if asked is not None:
                    # a row for a corner the saved request never declared is not this run's answer: it must not replace the
                    # reuse record's grade for that corner, so a mismatched report is refused rather than accepted in part
                    stray = sorted({corner_id(c["process"], c["temperature_c"], c["supply_v"]["vset"]) for c in rep["corners"]} - asked)
                    if stray:
                        raise SystemExit(f"{combo}: the report returned corner(s) its saved request did not declare "
                                         f"({', '.join(stray)}); refusing to grade them or to replace any earlier grade with them")
                # the display id rounds the supply, so 2.970 V and 2.974 V share `2.97v`: the returned coordinates themselves
                # must be the declared ones before any row is graded or credited to a corner
                declared = declared_coordinates(run_dir, combo)
                off = sorted({f"{c['process']}/{c['temperature_c']}C/{c['supply_v']['vset']}V" for c in rep["corners"]
                              if (c["process"], c["temperature_c"], c["supply_v"]["vset"]) not in declared})
                if off:
                    raise SystemExit(f"{combo}: the report returned corner(s) whose process/temperature/supply coordinates are not "
                                     f"the declared ones ({', '.join(off)}); refusing to grade them under a declared corner's id")
                for c in rep["corners"]:
                    cid = corner_id(c["process"], c["temperature_c"], c["supply_v"]["vset"])
                    art = c.get("artifacts") or {}
                    wave = art.get("waveform")
                    w = None  # the loaded waveform when one was read: an ungraded corner's still says how the corner ended
                    try:
                        if not wave:
                            raise OSError(f"no waveform artifact named in the report (klt status {c.get('status')}, raw {art.get('raw_bytes')} bytes)")
                        if not Path(wave).is_file():
                            raise OSError(f"waveform named by the report but not available locally: {wave}")
                        w = sim_common.load_wave(wave)
                        ent.setdefault("wave_columns", {})[cid] = sorted(n for n in w if n != "time")
                        g = grade_wave(w, scen, var)
                    except (ValueError, OSError, KeyError, TypeError) as err:
                        g = {"status": "nonconverged", "reason": f"waveform unreadable: {err}"}
                    if g["status"] == "nonconverged":  # why the engine stopped travels with the grade, and how the waveform ended
                        g["reason"] += engine_diagnostic(c)
                        end = early_end_of(w) if w else None
                        if end:
                            g["end"] = end
                    g["klt_status"] = c.get("status")
                    g["log"] = art.get("log")
                    g["deck"] = art.get("deck")
                    ent["points"][cid] = g
                # reconcile the returned rows with the declared grid: a requested corner the report omits is
                # ungraded coverage (kept visible with its reason), never silently absent; a corner the run's own
                # request never declared was not submitted by it, and is the reuse record's grade when there is one
                src = reused_entry(reuse["doc"], reuse["record"], scen, var) if (reuse and asked) else None
                ent["targeted_request"] = asked is not None and asked != {corner_id(*g_) for g_ in grid()}
                for p_, t_, v_ in grid():
                    cid = corner_id(p_, t_, v_)
                    if cid in ent["points"]:
                        continue
                    # only a grade the source collected is inherited: its own placeholders for corners it never graded stay gaps here
                    if src is not None and cid not in asked and cid in src["points"] and src["points"][cid]["status"] != "missing":
                        ent["points"][cid] = dict(src["points"][cid])
                        ent.setdefault("reused_points", {})[cid] = src["points"][cid]["reused_from"]
                        continue
                    unasked = asked is not None and cid not in asked
                    ent["points"][cid] = {"status": "missing",
                                          "reason": NOT_REQUESTED_REASON if unasked else OMITTED_REASON,
                                          "klt_status": None, "log": None, "deck": None}
            else:
                got = reused_entry(reuse["doc"], reuse["record"], scen, var) if reuse else None
                if got is not None:
                    out[combo] = got
                    continue
                try:
                    ent["refusal"] = json.loads((run_dir / combo / "klt.stderr").read_text() or "{}").get("error", {})
                except (OSError, json.JSONDecodeError):
                    ent["refusal"] = {"message": "no usable report", "code": "unknown"}
                if not ent["refusal"]:
                    # klt writes the error envelope on stdout (report.json) or stderr depending on version
                    try:
                        ent["refusal"] = json.loads((run_dir / combo / "report.json").read_text()).get("error", {})
                    except (OSError, json.JSONDecodeError):
                        ent["refusal"] = {"message": "no report", "code": "unknown"}
            out[combo] = ent
    return out


def graded_point(g):
    """A point's status and graded values on one line, in the grammar of the staged log's `graded:` line."""
    mark = {"reused_from": g["reused_from"]} if g.get("reused_from") else {}
    if "m" not in g:
        return {"status": g["status"], "reason": g.get("reason"), **mark}
    return {"status": g["status"], "graded": "; ".join(f"{k}={v!r}" for k, v in g["m"].items()), **mark}


def nonphysical(m):
    """The README rule-4 signature: negative supply current or a loop node outside the rails (+1 V)."""
    if not m:
        return None
    return m["isup"] <= 0 or not (-1.0 <= m["na"] <= 4.7) or not (-1.0 <= m["nb"] <= 4.7) \
        or not (-1.0 <= m["ptat"] <= 4.7) or not (-1.0 <= m["ctat"] <= 4.7)


def matrix_context(res):
    """Matrix-level evidence per scenario, stated only as far as the variants that actually ran support it."""
    ctx = {}
    for scen in SCENARIOS:
        ran = [v for v in VARIANTS if res[f"{scen}__{v}"]["report"] is not None]
        # a failure is a GRADED failure; a corner with no usable waveform is ungraded coverage, kept visible but never a failure
        failsets = {v: sorted(c for c, g in res[f"{scen}__{v}"]["points"].items() if g["status"] == "fail") for v in ran}
        ungraded = {v: sorted(c for c, g in res[f"{scen}__{v}"]["points"].items() if g["status"] not in ("pass", "fail")) for v in ran}
        count = {}
        for v, cs in failsets.items():
            for c in cs:
                count.setdefault(c, []).append(v)
        ctx[scen] = {
            "variants_run": ran,
            "failing_sets": failsets,
            "ungraded_sets": ungraded,
            # only meaningful with >= 2 variants run
            "failing_sets_pairwise_disjoint": (all(len(vs) == 1 for vs in count.values()) if len(ran) >= 2 else None),
            "repeats_within_scenario": {c: vs for c, vs in sorted(count.items()) if len(vs) > 1},
            # over the graded failures only; ungraded corners are reported in `ungraded_sets`, not folded in here
            "all_failures_nonphysical": all(nonphysical(g.get("m")) for v in ran for g in res[f"{scen}__{v}"]["points"].values()
                                            if g["status"] == "fail"),
        }
    return ctx


def repeats_across_combos(res):
    """{corner: [combo, ...]} for every PVT corner that fails in more than one combo (any scenario)."""
    seen = {}
    for combo, ent in res.items():
        for cid, g in ent["points"].items():
            if g["status"] == "fail":  # a nonconverged (ungraded) point is not a failure
                seen.setdefault(cid, []).append(combo)
    return {c: cs for c, cs in sorted(seen.items()) if len(cs) > 1}


def base_caveat(res):
    st = "ran" if res["en-high__base"]["report"] is not None else "was NOT run (no collected result)"
    return ("`base`, and with it every variant in this sweep, re-expresses the original deck's supply source (behavioural "
            "`BVDD` = swept `VSET` x unit PWL ramp instead of the original `V1` PWL source), so the six points not recurring here "
            "is also consistent with a deck/supply-source difference and is not by itself proof of a solver artifact; the control "
            f"that would tie the original failures to the old deck is the EN-high `base` combo, which {st}")


def verdict_for_point(cid, scen, res, ctx=None):
    """Per-point verdict from the variant outcomes at one (scenario, corner)."""
    ctx = ctx or matrix_context(res)
    rows = {}
    for var in VARIANTS:
        g = res[f"{scen}__{var}"]["points"].get(cid)
        rows[var] = g
    ran = {v: g for v, g in rows.items() if g is not None}
    passes = {v: g for v, g in ran.items() if g["status"] == "pass"}
    fails = {v: g for v, g in ran.items() if g["status"] != "pass"}
    graded = {v: g for v, g in fails.items() if g["status"] == "fail"}  # measured failures; the rest of `fails` is ungraded
    np_fails = {v: g for v, g in graded.items() if nonphysical(g["m"])}
    ungraded_note = ("; no usable waveform in " + ",".join(x for x in fails if x not in graded) + " (ungraded, not counted as a failure)"
                     ) if len(graded) != len(fails) else ""
    # physical-branch agreement: all passing variants must agree on PTAT/CTAT (a single stable branch)
    ptats = [g["m"]["ptat"] for g in passes.values()]
    spread = (max(ptats) - min(ptats)) if len(ptats) >= 2 else None  # None = not assessed (< 2 physical landings)
    if not ran:
        v, why = "NOT-RUN", "no variant produced a collected result for this point"
    elif not passes and not any(g["status"] == "fail" for g in fails.values()):
        v, why = "UNGRADED", "no variant that ran produced a usable waveform at this point; nothing is concluded about it"
    elif not passes and any(g["status"] != "fail" for g in fails.values()):
        v, why = "UNGRADED-PARTIAL", ("graded failures in " + ",".join(x for x, g in fails.items() if g["status"] == "fail")
                                      + " but no usable waveform in " + ",".join(x for x, g in fails.items() if g["status"] != "fail")
                                      + "; not concluded to be a real failure")
    elif not passes:
        v, why = "REAL-FAILURE", "fails in every variant that ran; operating point recorded below"
    elif graded and len(np_fails) == len(graded):
        v, why = "SOLVER-ARTIFACT", ("fails (non-physical signature) in "
                                     + ",".join(np_fails) + " and lands on the physical branch in " + ",".join(passes) + ungraded_note)
    elif graded:
        v = "MIXED"
        why = (f"fails in {','.join(x for x in graded if x not in np_fails)} without the non-physical signature" + ungraded_note
               + "; needs a look")
    elif fails:  # passes plus only ungraded corners: nothing failed, but coverage is incomplete
        v = "MIXED"
        why = f"produced no usable waveform in {','.join(fails)}; needs a look"
    else:
        v = "NOT-REPRODUCED"
        sc = ctx[scen]
        nrun = len(sc["variants_run"])
        if nrun >= 2:
            disj = sc["failing_sets_pairwise_disjoint"]
            mtx = (f"the matrix-level checks across the {nrun} {scen} variants run ({', '.join(sc['variants_run'])}): the failing sets "
                   + ("differ between those variants and no point fails in more than one of them"
                      if disj else "differ between those variants, but some points fail in more than one of them (listed under Repeats)")
                   + (", every failure is non-physical, and " if sc["all_failures_nonphysical"]
                      else ", NOT every failure is non-physical (see the matrix table), and "))
            if len(passes) >= 2:
                mtx += f"physical-branch landings at this point agree to {spread:.2g} V"
            else:
                mtx += "physical-branch agreement at this point is not assessed (fewer than 2 landings)"
        else:
            mtx = ("the observation that " + ("every failure" if sc["all_failures_nonphysical"] else "NOT every failure")
                   + f" in the {nrun} {scen} variant run ({', '.join(sc['variants_run'])}) is non-physical; cross-variant checks "
                   f"(whether the failing set moves with the setting, physical-branch agreement) are not assessed ({nrun} variant)")
        why = (f"passes on the physical branch in all {len(ran)} variant(s) run ({', '.join(ran)}); the `base` deck "
               + ("was among them" if "base" in ran else "was NOT run for this scenario (no collected result)")
               + ". The original non-physical landing did not recur at this point, so the artifact explanation is NOT demonstrated at this point itself. "
               "What supports it is limited to " + mtx + ". Caveat: " + base_caveat(res) + ". No real failure was observed here")
    return {"verdict": v, "why": why, "n_variants_run": len(ran), "n_pass": len(passes), "ptat_spread_across_passing_V": spread,
            "variants": {k: (None if g is None else {"status": g["status"], **({"m": g["m"]} if "m" in g else {"reason": g.get("reason")}),
                                                     **({"reused_from": g["reused_from"]} if g.get("reused_from") else {})})
                         for k, g in rows.items()}}


def observed_provenance(summary, res, pin):
    """Everything the record's `PDK` / `Tools` lines say about tools, derived from what
    this run observed -- never a literal (issue #306).

    `summary` is the per-combo block `cmd_record()` assembles (a NOT-RUN combo carries no
    `fleet` key at all); `res` is `load_results()`'s per-combo entry, carrying the job's
    klt `report.json`.  Every field falls back to the string `unknown` -- the convention
    `sim_common.joined_versions()` enforces -- rather than to a default version, so a tool
    nobody observed reads as unobserved instead of as whatever was current when this code
    was written.

    The fleet PDK comes from `sim_common.runner_pdk()`, the repo's one reader of the
    runner's own stamp (never the client-resolved `provenance.pdk`); a combo with no
    usable report is passed as `None`, because the fleet refused it and it is therefore
    not one of the jobs `fleet_pdk_jobs` counts (issue #328).

    `pin` is the `sim/pdk.json` pin the stamps are compared against, so the record states
    a three-state `fleet_matches_pin` verdict instead of leaving "the fleet ran under the
    pinned PDK" as an assumption disclosed in prose (issue #333).
    """
    # a combo reused from several records is every collecting job, never the republishing record's own placeholder fleet
    fleets = [f for s in summary.values() for f in (list((s.get("fleet_by_origin") or {}).values()) or [s.get("fleet")])
              + list(((s.get("inherited_jobs") or {}).get("fleet_by_origin") or {}).values())]
    jv = sim_common.joined_versions
    # `ngspice_engine_version` is the bare engine number ("46"); tag it here so a sweep
    # served by two engines reads as a set of engine tokens, not a list of numbers.
    engines = [{"tag": f"ngspice-{v}"} for s in summary.values()
               for v in (list((s.get("engine_by_origin") or {}).values()) or [s.get("ngspice_engine_version")])
               + list(((s.get("inherited_jobs") or {}).get("engine_by_origin") or {}).values()) if v]
    # The client raises its version-mismatch warning only for a job whose runner klt
    # differs from the client's own, so the record states it only when that was observed.
    skew = sorted({(f["runner_klt_version"], f["client_klt_version"]) for f in fleets
                   if f and f.get("runner_klt_version") and f.get("client_klt_version")
                   and f["runner_klt_version"] != f["client_klt_version"]})
    return {
        "fleet_ngspice": jv(engines, "tag"),
        "fleet_runner_klt": jv(fleets, "runner_klt_version"),
        "fleet_instance_type": jv(fleets, "instance_type"),
        **sim_common.fleet_pdk_fields(
            # a combo whose grades a `--reuse` record supplied has no report here to read a stamp from: not a job
            # this record observed (its fleet PDK is the reused record's own statement, under `pdk.reused_fleet_pdk`)
            (sim_common.runner_pdk(e["report"]) if (e or {}).get("report") and not e.get("reused_from") else None
             for e in res.values()),
            pin,
        ),
        "klt_skew": skew,
    }


def render_provenance_lines(prov, pdk, klt_client, backend):
    """The record's `PDK` and `Tools` header lines, from `observed_provenance()` and the
    PDK `corner-run` resolved on the host writing the record.

    The grid itself ran on the fleet, so the PDK line names both halves explicitly: the
    recording host's resolved install (with the same `sim_common.pin_state()` ternary
    `sim_common.render_pdk_tools_repo_state()` uses) and the fleet half rendered by the
    shared `sim_common.fleet_pdk_sentence()` (issue #368) over what `runner_pdk()`
    observed -- never the client-side `provenance.pdk`.  Neither is
    invented when absent, and the fleet half closes on what this record does NOT have:
    no evidence on the runner's model library itself.
    """
    skew_note = ""
    if prov["klt_skew"]:
        pairs = "; ".join(f"runner {r} vs client {c}" for r, c in prov["klt_skew"])
        skew_note = f" (client/runner klt mismatch warning observed on at least one job: {pairs}; reported per job below)"
    return [
        f"- **PDK**: {pdk.variant} @ open_pdks `{pdk.installed_commit}` ({sim_common.pin_state(pdk.matches_pin)}) on the host that wrote this"
        f" record, models `{pdk.pin['ngspice_lib']}`; "
        + sim_common.fleet_pdk_sentence(
            prov, "this record has no evidence on the runner's model library itself",
            mid_sentence=True),
        f"- **Tools**: {klt_client} (client); fleet `{prov['fleet_ngspice']}` on Spot `{prov['fleet_instance_type']}`,"
        f" fleet runner klt `{prov['fleet_runner_klt']}`{skew_note}; backend `{backend}`",
    ]


def acceptance(not_run, n_ungraded):
    """`complete` only when every combo returned AND every corner of every returned combo was graded."""
    return "partial" if (not_run or n_ungraded) else "complete"


def load_reuse(record_id, dut_info, pin=None):
    """The committed record whose grades a sweep completed across several runs reuses: its twin, after checking
    it is like-for-like with this run (same windows, same variants, same DUT snapshot), else nothing is written."""
    doc = json.loads((SIM_DIR / SLUG / "records" / f"{record_id}.json").read_text())
    variants = {k: {"options": v[0], "tramp_s": v[1]} for k, v in VARIANTS.items()}
    same_dut = (doc.get("dut") or {}).get("snapshot") == (dut_info or {}).get("snapshot")
    # the twin's windows come back from JSON with lists where WINDOWS holds tuples: compare like with like
    if doc.get("windows") != {k: list(v) for k, v in WINDOWS.items()} or doc.get("variants") != variants or not same_dut:
        raise SystemExit(f"record {record_id} is not a like-for-like source: windows, variants or DUT snapshot differ from this run")
    # a record from before per-point grades were committed cannot supply any: refuse it here, by name, not mid-record
    old = sorted(c for c, s in (doc.get("summary") or {}).items() if s.get("status") == "ran" and "points" not in s)
    if old:
        raise SystemExit(f"record {record_id} is not a reusable source: its ran combo(s) {', '.join(old)} carry no per-point `points` "
                         "grades (a record written before this driver committed them)")
    # every combo's grades belong to the record that collected them: this one, or the one its own `reused_from` names
    origins = {c: s.get("reused_from") or record_id for c, s in (doc.get("summary") or {}).items() if s.get("status") == "ran"}
    # a combo the record collected in part also holds grades it took from an earlier record: each point names its collector
    point_origins_ = {gp["reused_from"] for s in (doc.get("summary") or {}).values() if s.get("status") == "ran"
                      for gp in (s.get("points") or {}).values() if gp.get("reused_from")}
    all_origins = set(origins.values()) | point_origins_
    origin_docs = {record_id: doc}
    for oid in sorted(all_origins - {record_id}):
        origin_docs[oid] = json.loads((SIM_DIR / SLUG / "records" / f"{oid}.json").read_text())
    # grades pooled into a single-pin re-qualification must come from runners on that same pin, and the stamp
    # verdict covers only the jobs that reported one: every job behind a reused grade has to have reported
    if pin is not None:
        want = f"open_pdks {pin['open_pdks_commit']}"
        for oid in sorted(all_origins):
            rp = origin_docs[oid].get("pdk") or {}
            jobs, reporting = rp.get("fleet_pdk_jobs"), rp.get("fleet_pdk_reporting")
            if rp.get("fleet_pdk") != want or rp.get("fleet_matches_pin") != "match":
                raise SystemExit(f"record {record_id} is not a reusable source: the runner PDK of {oid} is {rp.get('fleet_pdk')!r} "
                                 f"(verdict {rp.get('fleet_matches_pin')!r}), not the target pin {want!r}")
            if not jobs or reporting != jobs:
                raise SystemExit(f"record {record_id} is not a reusable source: only {reporting!r} of {jobs!r} fleet jobs of {oid} "
                                 f"reported a runner PDK stamp, so its `match` verdict does not cover every reused grade")
    return {"record": record_id, "doc": doc, "origins": origins, "origin_docs": origin_docs}


def submitted_waveform_vectors(meta, run_dir=None):
    """`{combo: [vectors]}` for every combo a run actually submitted with a bounded waveform artifact
    (a skipped combo was not submitted by that invocation); the latest submission of a combo wins.

    `submit_results` is saved only after every combo's submission returns, so a run interrupted part-way
    leaves no entry for the combos that did finish. With `run_dir`, each combo's own `request.json` (written
    before its submit, and the request of the attempt a resume keeps) is therefore the authority where present."""
    out = {}
    for inv in [meta, *meta.get("resumes", [])]:
        for r in inv.get("submit_results") or []:
            if "skipped" in r or "combo" not in r or "error" in r:
                # not submitted by that invocation (or the submit raised, and run histories saved before the
                # pool tagged errors carry an error-only entry with no combo): the earlier claim stands
                continue
            if r.get("waveform_vectors"):
                out[r["combo"]] = r["waveform_vectors"]
            else:
                out.pop(r["combo"], None)  # a real unbounded submission replaces any earlier bounded one
    if run_dir is not None:
        for req_path in sorted(Path(run_dir).glob("*/request.json")):
            try:
                vec = (json.loads(req_path.read_text()).get("options") or {}).get("waveform_vectors")
            except (OSError, ValueError):
                continue  # unreadable request: keep whatever the saved results say
            if vec:
                out[req_path.parent.name] = list(vec)
            else:
                out.pop(req_path.parent.name, None)
    return out


def bounded_by_evidence(ent, requested):
    """True when the combo's collected waveforms prove a bounded export: at least one was read and none carries a
    column outside `requested` (and `time`).  A combo with nothing collected makes no export claim."""
    cols = (ent or {}).get("wave_columns") or {}
    return bool(cols) and all(set(c) <= set(requested) for c in cols.values())


def observed_vectors(ent, requested):
    """The requested vectors some collected waveform of the combo actually carries (request order): the columns a
    bounded combo's traces, JSON and Markdown name.  A requested vector no corner exported (e.g. `v(en)` of an
    EN-high deck) is not listed as exported."""
    seen = {n for cols in ((ent or {}).get("wave_columns") or {}).values() for n in cols}
    return [n for n in requested if n in seen]


OMITTED_REASON = "corner requested but absent from the returned report"
NOT_REQUESTED_REASON = "corner not requested by this run's submission of the combo"
# causes of a corner without a gradable waveform: the report omitted it / the submission never asked for it / the report named
# no artifact / it named one this host does not hold / a legacy reason that cannot tell the last two apart / a file arrived and failed to load
OUTCOME_KINDS = ("omitted", "not_requested", "no_artifact", "unavailable", "unattributed", "unreadable")
# the reuse block's key for each kind
OUTCOME_KEYS = {"omitted": "omitted_corners", "not_requested": "not_requested_corners", "no_artifact": "missing_waveforms",
                "unavailable": "unavailable_waveforms", "unattributed": "unattributed_waveforms", "unreadable": "unreadable_waveforms"}


def is_not_requested(g):
    """A placeholder for a grid corner the submission never asked for: a visible gap, not a collected or inherited grade."""
    return (g or {}).get("status") == "missing" and str((g or {}).get("reason") or "").startswith(NOT_REQUESTED_REASON)


def is_omitted(g):
    """A placeholder for a corner the request declared but the returned report carried no row for: requested, never collected."""
    return (g or {}).get("status") == "missing" and str((g or {}).get("reason") or "").startswith(OMITTED_REASON)


def collected_points(ent):
    """`own_points()` less the placeholders for corners no submission asked for and for corners the report returned no row
    for: only what the fleet actually answered, so no count, staged log, job credit or sampling claim covers a corner nobody ran."""
    narrow = bool((ent or {}).get("targeted_request"))  # a whole-grid run keeps an omitted corner as requested coverage
    return {c: g for c, g in own_points(ent).items() if not is_not_requested(g) and not (narrow and is_omitted(g))}


def own_points(ent):
    """The points of a combo entry that this run collected itself: every point, less the ones a targeted submission did not
    request and took from an earlier record (`reused_points`).  Only those say anything about this run's own export; a
    whole-combo reuse (`reused_from` on the entry) is read as the record that collected it, which is what its points are."""
    took = (ent or {}).get("reused_points") or {}
    took = took.get("corners", took)  # a summary entry names them under `corners`; a run entry maps each to its source
    return {c: g for c, g in ((ent or {}).get("points") or {}).items() if c not in took}


def waveform_outcomes(ent):
    """`{kind: [corners]}` for the corners of a combo that have no gradable waveform, by what happened to them:
    `omitted` (the report carries no row for a requested corner), `not_requested` (a targeted submission never asked for
    it), `no_artifact` (the runner supplied no waveform file) and `unreadable` (a file arrived and failed to load).
    Different facts, so a reader can tell a short report from a narrow submission, a runner that exported nothing and a
    file that was corrupt.  Reads the points this run collected only, so it also classifies the corners of a record
    written before the distinction was published."""
    out = {k: [] for k in OUTCOME_KINDS}
    for cid, g in sorted(own_points(ent).items()):
        reason = str((g or {}).get("reason") or "")
        if (g or {}).get("status") == "missing" and reason.startswith(NOT_REQUESTED_REASON):
            out["not_requested"].append(cid)
        elif (g or {}).get("status") == "missing" and reason.startswith(OMITTED_REASON):
            out["omitted"].append(cid)
        elif reason.startswith("waveform unreadable"):
            if "no waveform artifact named in the report" in reason:
                out["no_artifact"].append(cid)
            elif "named by the report but not available locally" in reason:
                out["unavailable"].append(cid)
            elif "no waveform artifact" in reason:
                # a legacy reason: the file was absent, but the text cannot say whether the report named none or the
                # named file was missing here, so it is not attributed to the runner
                out["unattributed"].append(cid)
            else:
                out["unreadable"].append(cid)
    return {k: v for k, v in out.items() if v}


def missing_waveforms(ent):
    """The corners whose klt report carried no waveform artifact at all (`waveform_outcomes()["no_artifact"]`): export
    evidence the runner never supplied, which is not the same as an export that was full."""
    return waveform_outcomes(ent).get("no_artifact", [])


def outcome_counts(ent):
    """`{kind: n}` plus `reported` (corners the report carried a row for) and `of` (the declared grid) when any corner lacks a waveform.
    A grade a targeted submission took from the reuse record is neither: it is not a row of this run's report."""
    oc = waveform_outcomes(ent)
    if not oc:
        return {}
    own = len(own_points(ent))
    n = len((ent or {}).get("points") or {})
    return {**oc, "reported": own - len(oc.get("omitted", [])) - len(oc.get("not_requested", [])), "of": n}


def trace_columns_of(ent, vectors):
    """`{corner: [columns]}` each graded corner's own trace carries (request order): `observed_vectors()` is the union
    over corners, and corners may differ (EN-high decks have no `v(en)`), so the per-corner list is what a reader of one
    trace checks its header against."""
    pts = (ent or {}).get("points") or {}
    return {cid: [n for n in vectors if n in set(cols)]
            for cid, cols in sorted(((ent or {}).get("wave_columns") or {}).items()) if "m" in (pts.get(cid) or {})}


def reused_export(od, combo):
    """How the record `od` that collected a reused combo exported its waveforms: `"full"` when nothing was asked for and
    every corner returned one, else a dict that keeps the request (`requested`), the bounded export observed (`bounded`),
    the column count of a full export the runner returned despite a request (`observed_columns`) and the corners
    without a waveform by cause (`omitted_corners`, `missing_waveforms` = no artifact supplied, `unreadable_waveforms`)
    with the number of corners the report carried (`reported_corners` of `grid_corners`).  Older records carry no
    `bounded_waveforms` block, so their gaps are read from the combo's own graded points."""
    bw = od.get("bounded_waveforms") or {}
    vec = (bw.get("combos") or {}).get(combo)
    asked = (bw.get("requested") or {}).get(combo)
    full = (bw.get("full_despite_request") or {}).get(combo)
    oc = waveform_outcomes((od.get("summary") or {}).get(combo))
    if not (vec or asked or full or oc):
        return "full"
    out = {"bounded": vec} if vec else {}
    if asked:
        out["requested"] = asked  # kept beside the observed export: the request is not the columns the traces carry
    if vec:
        own = (bw.get("trace_columns") or {}).get(combo) or {}
        if any(c != vec for c in own.values()):
            out["trace_columns"] = own  # the union above hides that corners differ: carry each trace's own columns
    if full and not vec:
        out["observed_columns"] = full
    if oc:
        counts = outcome_counts((od.get("summary") or {}).get(combo))  # the same accounting the record itself published
        for kind, key in OUTCOME_KEYS.items():
            if oc.get(kind):
                out[key] = oc[kind]
        out["reported_corners"] = counts["reported"]
        out["grid_corners"] = counts["of"]
    return out


def outcome_sentences(omitted=(), none=(), unreadable=(), reported=None, grid_n=None, unavailable=(), unattributed=(),
                     not_requested=()):
    """The clauses naming corners that have no gradable waveform, one per cause (shared by the notes and the reuse sentence)."""
    fmt = lambda xs: ", ".join(f"`{c}`" for c in xs)
    out = []
    if omitted:
        out.append(f"{len(omitted)} corner(s) the report omitted entirely"
                   + (f" (it carried {reported} of {grid_n})" if reported is not None else "") + " (ungraded): " + fmt(omitted))
    if not_requested:
        out.append(f"{len(not_requested)} corner(s) this run's submission of the combo did not ask for (ungraded): " + fmt(not_requested))
    if none:
        out.append(f"{len(none)} corner(s) for which the runner supplied no waveform artifact (ungraded): " + fmt(none))
    if unavailable:
        out.append(f"{len(unavailable)} corner(s) whose waveform the report named but this host does not hold (ungraded; restoring the file would recover the grade): " + fmt(unavailable))
    if unattributed:
        out.append(f"{len(unattributed)} corner(s) with no waveform available to the driver, the record not saying whether the report named none or the named file was missing (ungraded): " + fmt(unattributed))
    if unreadable:
        out.append(f"{len(unreadable)} corner(s) whose waveform file arrived but failed to load (ungraded): " + fmt(unreadable))
    return out


def export_phrase(e):
    """The Markdown sentence for one reused combo's `reused_export()`."""
    if e == "full":
        return "exported in full"
    parts = []
    if e.get("bounded"):
        asked = e.get("requested") or e["bounded"]
        own = e.get("trace_columns") or {}
        differ = any(c != e["bounded"] for c in own.values())
        ph = "bounded to " + ", ".join(f"`{v}`" for v in e["bounded"])
        if differ:
            ph += " (the union over the graded corners; each trace carries: " + "; ".join(
                f"`{cid}`: " + ", ".join(f"`{v}`" for v in c) for cid, c in sorted(own.items())) + ")"
        if set(asked) != set(e["bounded"]):
            ph += "; requested " + ", ".join(f"`{v}`" for v in asked)
        parts.append(ph)
    elif e.get("requested") and e.get("observed_columns"):
        parts.append("asked to bound to " + ", ".join(f"`{v}`" for v in e["requested"])
                     + f" but the runner returned every column ({e['observed_columns']} columns), so not recorded as bounded")
    elif e.get("requested"):
        parts.append("asked to bound to " + ", ".join(f"`{v}`" for v in e["requested"]) + " but not recorded as bounded")
    else:
        parts.append("no bounded export was recorded for the corners that returned a waveform")
    parts += outcome_sentences(e.get("omitted_corners", ()), e.get("missing_waveforms", ()), e.get("unreadable_waveforms", ()),
                               e.get("reported_corners"), e.get("grid_corners"), e.get("unavailable_waveforms", ()),
                               e.get("unattributed_waveforms", ()), e.get("not_requested_corners", ()))
    return "; ".join(parts)


def unbounded_notes(bounded):
    """Sentences for every combo that asked for a bounded export and did not get a bounded one, or lost corners."""
    notes = []
    full = bounded.get("full_despite_request") or {}
    if full:
        notes.append("the runner returned every column (the full export) for "
                     + ", ".join(f"`{c}` ({n} columns)" for c, n in sorted(full.items())) + ", so they are not recorded as bounded")
    none = bounded.get("no_waveform_returned") or {}
    if none:
        notes.append("the runner returned no waveform for any corner of " + ", ".join(f"`{c}` ({n} corners)" for c, n in sorted(none.items())))
    for c, o in sorted((bounded.get("waveform_outcomes") or {}).items()):
        if c in none:
            continue
        cl = outcome_sentences(o.get("omitted", ()), o.get("no_artifact", ()), o.get("unreadable", ()), o.get("reported"), o.get("of"),
                               o.get("unavailable", ()), o.get("unattributed", ()), o.get("not_requested", ()))
        if cl:
            notes.append(f"`{c}`: " + "; ".join(cl))
    return notes


def point_sources(ent):
    """`{record: [corners]}` for the points of a reused combo entry, by the record that collected each (a point names it in
    `reused_from`; a combo reused whole falls back to the entry's own), so a mixed-source combo reused whole is never
    credited to the one record that republished it."""
    out = {}
    for cid, g in sorted((ent.get("points") or {}).items()):
        if (is_not_requested(g) or is_omitted(g)) and not g.get("reused_from"):
            continue  # uncovered: no collecting job
        out.setdefault(g.get("reused_from") or ent["reused_from"], []).append(cid)
    return out


def reused_deck(reuse, combo, deck, origins=None):
    """The deck a reused combo ran: the reused record's own committed snapshot deck, copied forward unchanged.

    `deck` is what the current generator builds for that combo; the two are compared so a generator change
    since that record ran is stated (a comment-only difference is recorded, a live-line difference refuses
    the record: the reused grades would then not be the grades this driver's deck produces).  The deck is the
    one the combo's own origin record committed, which differs from the record named by `--reuse` when that
    record had itself reused the combo.

    `origins` names every record whose grades of this combo are reused (a combo collected in part can hold grades of
    several); each one's committed deck is compared, and the deck returned is the first one's."""
    origins = origins or [(reuse.get("origins") or {}).get(combo, reuse["record"])]
    ran = []
    for origin in origins:
        pth = SIM_DIR / SLUG / "netlist-snapshots" / origin / f"{combo}.spice"
        text = pth.read_text()  # no committed deck for that combo: nothing is invented
        live = sorted({ln for ln in difflib.unified_diff(text.splitlines(), deck.splitlines(), lineterm="", n=0)
                       if ln[:1] in "+-" and not ln.startswith(("+++", "---")) and not ln[1:].startswith("*")})
        if live:
            raise SystemExit(f"reused combo {combo}: the deck compared with differs from the one record "
                             f"{origin} ran on non-comment lines: {live}")
        ran.append(text)
    return ran[0], all(deck == t for t in ran)


def sampling_block(combo, ent, wavevec):
    """`{corner: evidence}` for every graded corner of a combo whose waveform artifact was bounded: the values the
    grade read (final and tstop - 1 ms) and the waveform's own sampling pattern (`wave_shape()`)."""
    if not wavevec:
        return {}
    out = {}
    for cid, g in sorted(ent["points"].items()):
        if "m" in g and "one_ms_earlier" in g:  # a reused grade carries no sampling data: only a collected waveform does
            out[cid] = {"status": g["status"], "final": {k: g["m"][k] for k in ("ptat", "ctat", "na", "nb", "isup", "bias_ok")},
                        "one_ms_earlier": g["one_ms_earlier"], "shape": g["shape"]}
    return out


TRACE_MAX_ROWS = 100_000  # a thinned trace keeps at most this many rows (first and last always)


def store_traces(cdir, combo, ent, wavevec, run_dir):
    """A trace (`time` + the bounded vectors, `%.6g` CSV, gzip) per graded corner of a bounded combo, so the sampling
    pattern the record states can be looked at: change-triggered (every row where a loop node moved by >= 1 mV or the
    supply current by >= 1 uA, every 1 us otherwise, first and last always), then thinned to `TRACE_MAX_ROWS` rows by
    a uniform stride when the chatter keeps more -- a view of the pattern, not a re-grading input."""
    if not wavevec or ent.get("report") is None:  # a combo this run submitted but did not collect stages no trace
        return
    th = {"v(ptat)": 1e-3, "v(ctat)": 1e-3, "v(xdut.na)": 1e-3, "v(xdut.nb)": 1e-3, "i(bvdd)": 1e-6}
    for c in ent["report"]["corners"]:
        cid = corner_id(c["process"], c["temperature_c"], c["supply_v"]["vset"])
        art = c.get("artifacts") or {}
        wave = art.get("waveform")
        if cid not in ent["points"] or "m" not in ent["points"][cid] or not wave or not Path(wave).is_file():
            continue
        w = sim_common.load_wave(wave)
        names = [n for n in wavevec if n in w]  # what this artifact actually carries
        cols = [w["time"], *[w[n] for n in names]]
        rows = sim_common.decimate(cols, 1e-6, [None, *[th.get(n) for n in names]])
        if len(rows) > TRACE_MAX_ROWS:
            stride = -(-(len(rows) - 1) // (TRACE_MAX_ROWS - 1))  # room for the final row, emitted once
            rows = rows[:-1][::stride] + [rows[-1]]
        sim_common.write_gz_rows(cdir / combo / f"{cid}.trace.csv.gz", ",".join(["time", *names]), rows,
                                  time_fmt=".12g")  # distinct retained sample times (ns apart at ms offsets) must round-trip


def cmd_record(args):
    evidence_store.preflight_or_exit()
    run_dir = BUILD / args.run_id
    meta = json.loads((run_dir / "run.json").read_text())
    # Resolved before anything is written: a record whose PDK line cannot be derived is a
    # record that must not exist, and failing here leaves no half-written record behind.
    pdk = cr.resolve_pdk(cr.load_pin())
    # Headline provenance = the LATEST invocation of this run (a run.json whose first
    # invocation predates a client upgrade or carried an uncommitted driver edit would
    # otherwise headline a state that submitted nothing). Every invocation's own state
    # is still rendered in the resume list below -- nothing is dropped or rewritten.
    last = meta.get("resumes", [None])[-1] or meta
    git = last["git"]
    klt_client = last.get("klt_client", meta["klt_client"])
    dut = dut_block(meta.get("dut"), run_dir)  # the run's identity is fixed by its first submit; a resume must match it
    reuse = load_reuse(args.reuse, meta.get("dut"), pdk.pin) if args.reuse else None
    res = load_results(run_dir, reuse)
    # a bounded export is a claim about a combo this record collected; a combo whose grades were reused has no waveform here
    wavevec = {c: v for c, v in submitted_waveform_vectors(meta, run_dir).items() if not res.get(c, {}).get("reused_from")}
    # the request is only what was asked for: a runner that ignores `options.waveform_vectors` returns the full export,
    # so a combo counts as bounded only when every waveform actually collected carries no column beyond the request.
    # `requested` keeps what was asked; `wavevec` is what the collected waveforms of the bounded combos actually carry.
    requested = wavevec
    wavevec = {c: observed_vectors(res.get(c, {}), v) for c, v in requested.items() if bounded_by_evidence(res.get(c, {}), v)}
    now = datetime.now(timezone.utc)
    rid = f"{now:%Y%m%d-%H%M%S}-{git['sha']}"
    rec_dir = SIM_DIR / SLUG
    for d in ("records", "netlist-snapshots"):
        (rec_dir / d).mkdir(exist_ok=True)
    snap = rec_dir / "netlist-snapshots" / rid
    # Raw per-point logs stage in git-ignored scratch and are stored below; only the
    # manifest and its summary are committed (sim/README.md, sim/bin/evidence_store.py).
    cdir = evidence_store.stage_dir_for(SLUG, rid)
    sim_common.refuse_existing((rec_dir / "records" / f"{rid}.md", rec_dir / "records" / f"{rid}.json",
                                snap, cdir, evidence_store.manifest_path(SLUG, rid)))
    texts = run_dut(run_dir)  # the DUT this run submitted, for the decks the reused combos are compared with
    # every reused deck is checked before any snapshot file is published: a refusal must leave no orphan
    # `netlist-snapshots/<rid>/` behind (append-only evidence path).  A combo a targeted submission collected in
    # part is checked too: the grades it reuses were earned on the deck that record committed.
    # The deck compared is the one that produced the grades: the generator's for a combo reused whole, and for a combo
    # collected in part the deck this run actually submitted (a different checkout may build a different one), which must exist.
    reused_decks = {}
    for combo, ent in res.items():
        if not reuse or not (ent.get("reused_from") or ent.get("reused_points")):
            continue
        if ent.get("reused_from"):
            reused_decks[combo] = reused_deck(reuse, combo, build_netlist(ent["scenario"], ent["variant"], texts),
                                              list(point_sources(ent)))
            continue
        nl = run_dir / combo / "netlist.spice"
        if not nl.is_file():
            raise SystemExit(f"combo {combo} reuses {len(ent['reused_points'])} grade(s) but this run kept no submitted deck "
                             f"({nl}) to check them against: nothing is written")
        reused_decks[combo] = reused_deck(reuse, combo, sim_common.scrub(nl.read_text(), run_dir, REPO_ROOT),
                                          sorted(set(ent["reused_points"].values())))
    snap.mkdir()
    cdir.mkdir(parents=True)
    reused_combos, decks_identical = [], {}
    for combo, ent in res.items():
        nl = run_dir / combo / "netlist.spice"
        if nl.is_file():
            (snap / f"{combo}.spice").write_text(sim_common.scrub(nl.read_text(), run_dir, REPO_ROOT))
        if ent.get("reused_from"):
            # its grades, decks and per-point logs are that record's committed evidence: copied forward, never re-staged
            reused_combos.append(combo)
            text, decks_identical[combo] = reused_decks[combo]
            (snap / f"{combo}.spice").write_text(text)
            continue
        own = collected_points(ent)
        if ent.get("reused_points"):
            decks_identical[combo] = reused_decks[combo][1]
        (cdir / combo).mkdir()
        for cid, g in own.items():
            parts = [f"corner {cid}  combo {combo}  verdict-input status={g['status']}"]
            if "m" in g:
                parts.append("graded: " + "; ".join(f"{k}={v:.6g}" for k, v in g["m"].items()) + f"  fails={g['fails']}")
            else:
                parts.append("graded: " + g.get("reason", ""))
            for key, tag in (("deck", "deck"), ("log", "ngspice log")):
                pth = g.get(key)
                if pth and Path(pth).is_file():
                    parts.append(f"--- {tag} ---\n" + sim_common.scrub(Path(pth).read_text(), run_dir, REPO_ROOT))
            (cdir / combo / f"{cid}.log").write_text("\n".join(parts) + "\n")
        store_traces(cdir, combo, ent, wavevec.get(combo), run_dir)

    # ---- per-scenario full-matrix summaries
    summary = {}
    sampling = {}
    for combo, ent in res.items():
        if ent["report"] is None:
            summary[combo] = {"status": "NOT-RUN", "refusal": ent["refusal"]}
            continue
        pts = ent["points"]
        # `failing` holds measured (graded) failures only; a corner with no usable waveform is ungraded coverage and
        # is listed apart under `ungraded`, with its reason, so a failure count never includes it
        bad = {c: g for c, g in pts.items() if g["status"] == "fail"}
        unbad = {c: g for c, g in pts.items() if g["status"] not in ("pass", "fail")}
        remote = ent["report"]["environment"].get("remote", {})
        summary[combo] = {
            "status": "ran", "n_points": len(pts), "n_pass": sum(g["status"] == "pass" for g in pts.values()),
            "failing": {c: {"status": g["status"], "nonphysical": nonphysical(g.get("m")), "fails": g.get("fails"),
                            **({k: g["m"][k] for k in ("ptat", "ctat", "na", "nb", "isup")} if "m" in g else {"reason": g.get("reason")})}
                        for c, g in sorted(bad.items())},
            "ungraded": {c: {"status": g["status"], "reason": g.get("reason"), **({"waveform_end": g["end"]} if g.get("end") else {})}
                         for c, g in sorted(unbad.items())},
            "points": {c: graded_point(g) for c, g in sorted(pts.items())},
            "fleet": {k: remote.get(k) for k in ("job_id", "instance_type", "lifecycle", "runner_klt_version", "client_klt_version", "elapsed_seconds")},
            "ngspice_engine_version": ent["report"]["environment"].get("engine_version"),
        }
        if ent.get("reused_from"):
            summary[combo]["reused_from"] = ent["reused_from"]
            srcs = point_sources(ent)
            if len(srcs) > 1 or (srcs and set(srcs) != {ent["reused_from"]}):  # grades of several records, or of one that is not the republished record: each one's own fleet job, not the republishing record's alone
                summary[combo]["reused_by_origin"] = srcs
                summary[combo]["fleet_by_origin"] = {
                    o: (((reuse["origin_docs"][o].get("summary") or {}).get(combo) or {}).get("fleet") or {}) for o in srcs}
                summary[combo]["engine_by_origin"] = {
                    o: ((reuse["origin_docs"][o].get("summary") or {}).get(combo) or {}).get("ngspice_engine_version") for o in srcs}
                if len(srcs) == 1:  # the one job that collected every inherited grade is the combo's job, not the republished record's (it may be an empty retry)
                    (only,) = srcs
                    summary[combo]["fleet"] = summary[combo]["fleet_by_origin"][only]
                    summary[combo]["ngspice_engine_version"] = summary[combo]["engine_by_origin"][only]
        asked = None if ent.get("reused_from") else requested_corners(run_dir, combo)  # a wholly inherited combo has no request of this run to read
        # a targeted submission: its request names the corners that ran for this record -- unless the whole combo was reused
        # (no usable report), when nothing of this request ran and the fleet job above is the predecessor's, at its own coverage
        if asked is not None and asked != set(pts) and not ent.get("reused_from"):
            summary[combo]["targeted"] = {"requested": sorted(asked & set(pts)), "of": len(pts)}
        if ent.get("reused_points"):
            took = ent["reused_points"]
            by_src = {}
            for cid_, oid_ in sorted(took.items()):
                by_src.setdefault(oid_, []).append(cid_)
            summary[combo]["reused_points"] = {"reused_from": next(iter(by_src)), "n": len(took), "corners": sorted(took),
                                               "collected": sorted(collected_points(ent)),
                                               "requested": sorted(asked & set(pts)) if asked is not None else sorted(collected_points(ent))}
            if len(by_src) > 1:  # grades of one combo taken from several records, each still named by the record that collected it
                summary[combo]["reused_points"]["by_origin"] = by_src
            # the jobs and engines behind the inherited grades are part of this record's evidence even though the combo's own
            # job collected only its requested corners: each collecting record's own job for the combo, never the placeholder
            summary[combo]["inherited_jobs"] = {"fleet_by_origin": {
                o: (((reuse["origin_docs"][o].get("summary") or {}).get(combo) or {}).get("fleet") or {}) for o in by_src},
                "engine_by_origin": {
                o: ((reuse["origin_docs"][o].get("summary") or {}).get(combo) or {}).get("ngspice_engine_version") for o in by_src}}
        if wavevec.get(combo):
            summary[combo]["waveform_vectors"] = wavevec[combo]
            sampling[combo] = sampling_block(combo, ent, wavevec[combo])

    # ---- physical-branch stability across ALL 45 points: passing variants must agree per point
    stab = {}
    for scen in SCENARIOS:
        worst, n_cmp = (0.0, None), 0
        for p, t, v in grid():
            cid = corner_id(p, t, v)
            vals = [res[f"{scen}__{x}"]["points"][cid]["m"]["ptat"] for x in VARIANTS
                    if cid in res[f"{scen}__{x}"]["points"] and res[f"{scen}__{x}"]["points"][cid]["status"] == "pass"]
            n_cmp += len(vals) > 1
            if len(vals) > 1 and max(vals) - min(vals) >= worst[0]:
                worst = (max(vals) - min(vals), cid)
        # None = not assessed: no point had >= 2 variants landing on the physical branch (e.g. only 1 variant ran)
        stab[scen] = {"max_ptat_spread_between_passing_variants_V": worst[0] if n_cmp else None, "at": worst[1],
                      "n_points_compared": n_cmp}

    # ---- the six points
    ctx = matrix_context(res)
    repeats = repeats_across_combos(res)
    not_run = [c for c, s_ in summary.items() if s_["status"] == "NOT-RUN"]
    six = {}
    for scen, cids in SIX.items():
        orec = json.loads((REPO_ROOT / ORIG[scen][0]).read_text())
        for cid in cids:
            oc = next(c for c in orec["corners"] if c["corner_id"] == cid)
            om = {m["name"]: m.get("value") for m in oc["measurements"]}
            vd = verdict_for_point(cid, scen, res, ctx)
            vd["original"] = {"record": ORIG[scen][0], "values": om}
            six[f"{scen}:{cid}"] = vd

    # ---- every failure anywhere has the non-physical signature, and passes somewhere else?
    all_fail, ungraded_corners = [], []
    for combo, ent in res.items():
        for cid, g in ent["points"].items():
            if g["status"] not in ("pass", "fail"):
                ungraded_corners.append({"combo": combo, "corner": cid, "status": g["status"], "reason": g.get("reason"),
                                          **({"reused_from": g["reused_from"]} if g.get("reused_from") else {}),
                                          **({"waveform_end": g["end"]} if g.get("end") else {})})
            elif g["status"] == "fail":
                other = [v for v in VARIANTS if f"{ent['scenario']}__{v}" != combo
                         and res[f"{ent['scenario']}__{v}"]["points"].get(cid, {}).get("status") == "pass"]
                all_fail.append({"combo": combo, "corner": cid, "status": g["status"], "nonphysical": nonphysical(g.get("m")), "passes_in": other,
                                 **({"reused_from": g["reused_from"]} if g.get("reused_from") else {})})
    sig_all = all(f["nonphysical"] for f in all_fail if f["status"] == "fail")
    n_graded_fail = len(all_fail)
    n_ungraded = len(ungraded_corners)
    # A run whose every unit was refused stages no bytes: record it with null artifact
    # links rather than tripping the store's fail-closed empty-manifest refusal (the
    # convention run_glitch_campaign.py uses for a class with nothing graded).
    staged = any(p.is_file() for p in cdir.rglob("*"))
    art_manifest, art_summary = evidence_store.store_or_exit(SLUG, rid, cdir) if staged else (None, None)
    n_reused_pts = sum(sum(len(v) for v in point_sources(res[c]).values()) for c in reused_combos)
    # a targeted submission collects part of a combo: the grid corners it did not request, taken from the reuse record
    partial = {c: summary[c]["reused_points"] for c, s in summary.items() if s.get("reused_points")}
    reuse_block = None
    if reuse:
        # per origin record (the one that collected the grades, which is not always the record `--reuse` named):
        # its manifest, its runner-stamp statement, and how each of its combos' waveforms was exported
        by_origin = {}
        for combo, oid in [*((c, o) for c in reused_combos for o in point_sources(res[c])),
                           *((c, o) for c, t in partial.items() for o in point_origins(t))]:
            od = reuse["origin_docs"][oid]
            rp = od.get("pdk") or {}
            o = by_origin.setdefault(oid, {
                "combos": [], "source": f"sim/{SLUG}/records/{oid}.json",
                "artifact_manifest": (od.get("links") or {}).get("artifact_manifest"),
                "fleet_pdk": rp.get("fleet_pdk"), "fleet_pdk_jobs": rp.get("fleet_pdk_jobs"),
                "fleet_pdk_reporting": rp.get("fleet_pdk_reporting"), "fleet_matches_pin": rp.get("fleet_matches_pin"),
                "waveform_export": {}})
            if combo in partial:
                o.setdefault("point_combos", {})[combo] = point_origins(partial[combo])[oid]  # the combo ran here; these grades are the origin's
            elif len(point_sources(res[combo])) > 1:
                o.setdefault("point_combos", {})[combo] = point_sources(res[combo])[oid]  # reused whole, but collected by several records
            else:
                o["combos"].append(combo)
            o["waveform_export"][combo] = reused_export(od, combo)
        reuse_block = {
            "record": reuse["record"], "combos": reused_combos, "n_points": n_reused_pts + sum(p["n"] for p in partial.values()),
            "points": partial,
            "source": f"sim/{SLUG}/records/{reuse['record']}.json",
            "fleet": {c: summary[c].get("fleet_by_origin") or summary[c]["fleet"] for c in reused_combos},
            "by_origin": by_origin,
            "decks_identical_to_current_generator": decks_identical,
            # the reused jobs' runner stamps are those records' statement; their raw fleet reports are not re-read here
            "fleet_pdk": " + ".join(sorted({o["fleet_pdk"] for o in by_origin.values()})),
            "fleet_pdk_jobs": sum(o["fleet_pdk_jobs"] for o in by_origin.values()),
            "fleet_matches_pin": "match" if all(o["fleet_matches_pin"] == "match" for o in by_origin.values()) else "mismatch",
        }
    # the combos a targeted submission collected (its request), and the grades it took from the reuse record
    targeted = {c: s["targeted"]["requested"] for c, s in summary.items() if s["status"] == "ran" and s.get("targeted")}
    # the ungraded corners whose waveform arrived but stopped before tstop: where and how each one ended
    early_end = {c: {cid: g["end"] for cid, g in res[c]["points"].items() if g.get("end")}
                 for c, s in summary.items() if s["status"] == "ran"}
    early_end = {c: e for c, e in early_end.items() if e}
    rec = {
        "record_id": rid, "experiment": SLUG, "issue": 86, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git": git, "klt": klt_client, "backend": meta["klt_sim_backend_env"], "run_id": args.run_id,
        "windows": WINDOWS, "variants": {k: {"options": v[0], "tramp_s": v[1]} for k, v in VARIANTS.items()},
        "summary": summary, "stability": stab, "six_points": six, "all_failures": all_fail,
        "ungraded_corners": ungraded_corners,
        "all_failures_nonphysical_signature": sig_all, "n_graded_failures": n_graded_fail, "n_ungraded_corners": n_ungraded,
        "matrix_context": ctx, "repeats_across_combos": repeats,
        "repeats_cross_scenario": {c: cs for c, cs in repeats.items() if len({x.split("__")[0] for x in cs}) > 1},
        "not_run_combos": not_run, "acceptance": acceptance(not_run, n_ungraded),
        "caveats": [base_caveat(res)], "resumes": meta.get("resumes", []),
        "supersedes": args.supersedes, "reuse": reuse_block,
        "bounded_waveforms": {"combos": {c: v for c, v in wavevec.items() if c in summary and summary[c]["status"] == "ran"},
                              # what was asked for, kept apart from what the runner exported (`combos`): a combo asked to
                              # bound its export that came back with every column is listed here and not in `combos`
                              "requested": {c: v for c, v in requested.items() if c in summary and summary[c]["status"] == "ran"},
                              "full_despite_request": {c: max(len(x) for x in (res[c].get("wave_columns") or {}).values())
                                                      for c in requested if c in summary and summary[c]["status"] == "ran"
                                                      and c not in wavevec and res.get(c, {}).get("wave_columns")},
                              # the corners of a requested combo that returned no waveform (ungraded, no trace), and the combos
                              # that returned none anywhere: absent evidence, kept apart from a full or a bounded export
                              "missing_waveforms": {c: m for c in requested if c in summary and summary[c]["status"] == "ran"
                                                    and (m := missing_waveforms(res[c]))},
                              "no_waveform_returned": {c: len(collected_points(res[c])) for c in requested if c in summary and summary[c]["status"] == "ran"
                                                       and not res[c].get("wave_columns") and collected_points(res[c])
                                                       and len(missing_waveforms(res[c])) == len(collected_points(res[c]))},
                              # every requested combo's gaps by cause (report omitted the corner / the submission never asked for it /
                              # runner supplied no artifact / the file failed to load) with the corner count the report carried
                              "waveform_outcomes": {c: oc for c in requested if c in summary and summary[c]["status"] == "ran"
                                                    and (oc := outcome_counts(res[c]))},
                              # each trace's own columns (`combos` is their union over the corners)
                              "trace_columns": {c: trace_columns_of(res[c], v) for c, v in wavevec.items() if c in summary and summary[c]["status"] == "ran"},
                              # a targeted submission's request, and the grades of that combo it took from the reuse record
                              **({"targeted": targeted, "reused_points": partial} if targeted else {}),
                              **({"early_end": early_end} if early_end else {}),
                              "sampling": sampling},
        "author": cr.default_author(),
        "dut": dut,
        "links": {"record": f"sim/{SLUG}/records/{rid}.md", "json": f"sim/{SLUG}/records/{rid}.json",
                  "driver": f"sim/{SLUG}/run_solver_sweep.py",
                  "netlist_snapshots": f"sim/{SLUG}/netlist-snapshots/{rid}/",
                  "artifact_manifest": str(art_manifest.relative_to(REPO_ROOT)) if art_manifest else None,
                  "artifact_summary": str(art_summary.relative_to(REPO_ROOT)) if art_summary else None,
                  **({"reused_record": f"sim/{SLUG}/records/{reuse['record']}.md",
                     "reused_netlist_snapshots": [f"sim/{SLUG}/netlist-snapshots/{o}/" for o in reuse_block["by_origin"]],
                     "reused_artifact_manifests": [o["artifact_manifest"] for o in reuse_block["by_origin"].values()]}
                    if reuse_block else {})},
    }
    prov = observed_provenance(summary, res, pdk.pin)
    # the runner PDK verdict is computed once and feeds both outputs (the twin's `pdk` block and the `PDK` line)
    rec["pdk"] = {"installed_commit": pdk.installed_commit, "matches_pin": pdk.matches_pin,
                  "pin": pdk.pin,
                  **{k: prov[k] for k in ("fleet_pdk", "fleet_pdk_jobs", "fleet_pdk_reporting", "fleet_matches_pin")},
                  "fleet_ngspice": prov["fleet_ngspice"], "fleet_runner_klt": prov["fleet_runner_klt"],
                  "fleet_instance_type": prov["fleet_instance_type"],
                  **({"reused_fleet_pdk": {**{k: reuse_block[k] for k in ("record", "fleet_pdk", "fleet_pdk_jobs", "fleet_matches_pin")},
                                       "by_origin": {oid: {k: o[k] for k in ("combos", "fleet_pdk", "fleet_pdk_jobs", "fleet_pdk_reporting", "fleet_matches_pin")}
                                                     for oid, o in reuse_block["by_origin"].items()}}}
                     if reuse_block else {})}
    (rec_dir / "records" / f"{rid}.json").write_text(json.dumps(rec, indent=2, default=str) + "\n")

    prov_lines = render_provenance_lines(prov, pdk, klt_client, meta["klt_sim_backend_env"])
    if reuse_block:
        stamps = "; ".join(f"`{o}` ({origin_combos(d)}): runners stamped PDK `{d['fleet_pdk']}` as that record states "
                           f"(verdict {d['fleet_matches_pin']} over its {d['fleet_pdk_jobs']} jobs, {d['fleet_pdk_reporting']} reporting)"
                           for o, d in reuse_block["by_origin"].items())
        prov_lines[0] = prov_lines[0].rstrip(".") + (f". The {len(reused_combos)} combo(s) whose grades this record reuses did not run "
                          f"for this record; per record that collected them -- {stamps}; those raw fleet reports are not re-read here")
        if partial:
            prov_lines[0] += (f". A further {sum(t['n'] for t in partial.values())} grade(s), of {', '.join(f'`{c}`' for c in partial)}, are those "
                              "records' too: this record's targeted submission of each of those combos did not ask for those corners")
    this_run = [c for c, s in summary.items() if s["status"] == "ran" and not s.get("reused_from")]
    bounded = sorted(rec["bounded_waveforms"]["combos"])
    reuse_note = (f"; {len(reused_combos)} combo(s) did not run for this record and their grades are reused unchanged from "
                  f"{origin_list(reuse_block)} ({n_reused_pts} points, with those records' own fleet jobs and per-point evidence)") if reuse_block else ""
    targeted_note = "".join("; " + targeted_clause(c, summary[c]) for c in targeted)
    bounded_note = (f"; {len(bounded)} combo(s) exported a bounded waveform artifact (`options.waveform_vectors`: the saved set, "
                    "the solver settings and the grading windows are unchanged)") if bounded else ""
    L = [f"# Record {rid}", "",
         f"- **Record ID**: {rid}",
         f"- **Experiment**: `{SLUG}` -- solver / ramp-rate discrimination of the six temp_core cold-start FAILs (issue #86)",
         "- **Claim**: NOT a spec claim. Decides, per point, whether each of the six Overall-FAIL points of `sim/temp-core-startup/` and `sim/temp-core-startup-en-delayed/` (record `ee63b45`, dirty tree) is a solver artifact (non-physical branch landing that moves with integration settings) or a real failure, by re-running the FULL 45-point PVT matrix under five solver/ramp variants for each of the two EN scenarios and checking the physicality guards (isup > 0, loop nodes inside the rails +1 V) and the unchanged `experiment.json` windows.",
         netlist_provenance_line(rid, dut),
         *prov_lines,
         f"- **Repo state**: `{git['sha']}` on `{git['branch']}` (working tree {'DIRTY' if git['dirty'] else 'clean'} at run time)"
         + "".join(f"; resumed {r['started_utc']} at `{r['git']['sha']}` (working tree {'DIRTY' if r['git']['dirty'] else 'clean'})" for r in meta.get("resumes", [])),
         f"- **Coverage**: {10 - len(not_run)} of 10 (scenario, variant) combos ran" + (f"; NOT-RUN (no collected result: refused, or launched and not collected): {', '.join(not_run)}. This record is PARTIAL and does not by itself complete issue #86" if not_run else "")
         + reuse_note + targeted_note + bounded_note
         + (f"; {n_ungraded} corner(s) have no usable waveform (ungraded), so the measurements are incomplete and this record is PARTIAL" if n_ungraded else ""),
         "- **Corner matrix run**: process tt, ss, ff, sf, fs x -40/27/125 C x 2.97/3.30/3.63 V = 45 points per (scenario, variant); a combo with no collected result is listed as NOT-RUN below, never substituted locally",
         "- **Statistical convention**: N/A (corner-matrix check)",
         "", "## Variants", "",
         "| variant | `.options` | supply ramp time |", "|---|---|---|"]
    for k, v in VARIANTS.items():
        L.append(f"| `{k}` | `{v[0]}` | {v[1]*1e6:g} us |")
    L += ["", "`base` is the deck of the `ee63b45` records re-expressed for `klt sim` (the supply is a behavioural source equal to the original PWL ramp scaled by klt's swept `VSET`; this is a different realisation of the same circuit, so a changed failing set under `base` is itself a solver-sensitivity datum, not a reproduction).", "",
          "Caveat: " + base_caveat(res) + ".", "",
          "## Full-matrix outcome per (scenario, variant)", "", "| combo | result | graded failing points (PVT corner: ptat / isup / signature); ungraded corners (no usable waveform) listed after `ungraded:` |", "|---|---|---|"]
    for combo, s in summary.items():
        if s["status"] == "NOT-RUN":
            why = s["refusal"].get("code") or str(s["refusal"].get("message", "no report")).replace("|", "/")[:200]
            L.append(f"| {combo} | NOT-RUN: no collected result ({why}; a launched job whose result was not collected also lands here) | - |")
        else:
            f = "; ".join((f"`{c}`: {d.get('ptat', float('nan')):.3g} V / {d.get('isup', float('nan')):.3g} A / "
                           f"{'non-physical' if d['nonphysical'] else 'physical-but-out-of-window'}")
                          if "ptat" in d else f"`{c}`: {d['status']} -- {d.get('reason')}" for c, d in s["failing"].items()) or "none"
            if s["ungraded"]:
                f += "; ungraded: " + ", ".join(f"`{c}` ({d['status']}: {str(d['reason']).replace('|', '/')})" for c, d in s["ungraded"].items())
            tag = (f"; grades reused from `{s['reused_from']}`" if s.get("reused_from") else "")
            if s.get("reused_points"):
                tag += (f"; {s['reused_points']['n']} grades reused from {took_text(s['reused_points'])} "
                        f"(targeted submission of {len(s['targeted']['requested'])} corner(s))")
            tag += "; bounded waveform artifact" if s.get("waveform_vectors") else ""
            L.append(f"| {combo} | {s['n_pass']}/{s['n_points']} PASS{tag} | {f} |")
    jobs = ", ".join(job_of(summary, c) for c in summary if summary[c]["status"] == "ran")
    if reuse_block:
        jobs += (f" -- of which {len(reused_combos)} are the jobs of reused record(s) {origin_list(reuse_block)}; "
                 f"this record's own jobs: " + ", ".join(job_of(summary, c) for c in this_run))
    L += ["", "Fleet jobs (`environment.remote`): " + jobs, ""]
    L += sampling_lines(rec["bounded_waveforms"], reuse_block)
    L += ["## Physical-branch stability (all 45 points, passing variants only)", ""]
    for scen, d in stab.items():
        if d["max_ptat_spread_between_passing_variants_V"] is None:
            L.append(f"- {scen}: not assessed ({len(ctx[scen]['variants_run'])} variant run; no point has two physical-branch landings to compare)")
        else:
            L.append(f"- {scen}: largest PTAT spread between variants that landed on the physical branch = {d['max_ptat_spread_between_passing_variants_V']:.3g} V (at `{d['at']}`, over {d['n_points_compared']} points with >= 2 landings)")
    L += ["", f"Every FAIL anywhere in the sweep has the non-physical signature (isup <= 0 or a node outside the rails +1 V): **{sig_all}** (over the {n_graded_fail} graded failures; the {n_ungraded} ungraded corners, which produced no usable waveform, are excluded from this and from every circuit-failure conclusion).", "",
          "## Does the failing set move with the setting?", ""]
    for scen in SCENARIOS:
        sc = ctx[scen]
        if len(sc["variants_run"]) < 2:
            L.append(f"- {scen}: not assessed ({len(sc['variants_run'])} variant run: {', '.join(sc['variants_run']) or 'none'})")
        else:
            L.append(f"- {scen} (across the {len(sc['variants_run'])} variants run: {', '.join(sc['variants_run'])}): failing sets "
                     + ("are pairwise disjoint (no point fails in more than one of these variants)" if sc["failing_sets_pairwise_disjoint"]
                        else "overlap at " + ", ".join(f"`{c}` ({', '.join(v)})" for c, v in sc["repeats_within_scenario"].items())))
    L += ["", "## Repeats (PVT corners failing in more than one combo)", ""]
    if repeats:
        for c, cs in repeats.items():
            scens = sorted({x.split("__")[0] for x in cs})
            L.append(f"- `{c}`: fails in {', '.join(cs)} ({'cross-scenario' if len(scens) > 1 else 'within ' + scens[0]})")
        rep_np = all(nonphysical(res[x]["points"][c].get("m")) for c, cs in repeats.items() for x in cs)  # repeats hold graded failures only
        L.append("- Recorded as observed. " + ("Every repeated failure carries the non-physical signature, so the repeats do not "
                 "by themselves indicate a real failure; they do mean the failures are not fully scattered at random across the matrix "
                 "and should be rechecked when the NOT-RUN combos run." if rep_np else
                 "Some repeated failures do NOT carry the non-physical signature; those points need a look."))
    else:
        L.append("- none")
    L += ["",
          "## Per-point verdict for the six issue points", ""]
    for key, d in six.items():
        scen, cid = key.split(":")
        ov = d["original"]["values"]
        L += [f"### {scen} `{cid}`: **{d['verdict']}**", "",
              f"- Original (`ee63b45`, dirty): ptat={ov.get('ptat')} V, ctat={ov.get('ctat')} V, isup={ov.get('isup')} A",
              f"- {d['why']}",
              f"- variants run: {d['n_variants_run']}, physical-branch landings: {d['n_pass']}; PTAT spread across the passing variants: {('%.3g V' % d['ptat_spread_across_passing_V']) if d['ptat_spread_across_passing_V'] is not None else 'not assessed (' + str(d['n_pass']) + ' landing)'}", "",
              "| variant | PVT corner | status | ptat (V) | ctat (V) | isup (A) | na / nb (V) |", "|---|---|---|---|---|---|---|"]
        for var, g in d["variants"].items():
            if g is None:
                L.append(f"| {var} | {cid} | NOT-RUN | | | | |")
            elif "m" in g:
                m = g["m"]
                L.append(f"| {var} | {cid} | {g['status']} | {m['ptat']:.5g} | {m['ctat']:.5g} | {m['isup']:.4g} | {m['na']:.4g} / {m['nb']:.4g} |")
            else:
                L.append(f"| {var} | {cid} | {g['status']}: {g.get('reason')} | | | | |")
        L.append("")
    L += ["## Links", "", f"- driver: `sim/{SLUG}/run_solver_sweep.py`; json twin `records/{rid}.json`; netlists `netlist-snapshots/{rid}/`",
          (f"- per-point logs are in the fleet artifact store as `<scenario>__<variant>/<corner>.log`: manifest `{rec['links']['artifact_manifest']}`, summary `{rec['links']['artifact_summary']}` (check with `klt artifact verify {rec['links']['artifact_manifest']}`)"
           if rec["links"]["artifact_manifest"] else "- no per-point logs were produced (every combo was refused), so this record has no artifact manifest"),
          trace_links(rec["bounded_waveforms"], bounded),
          (f"- reused record `{reuse['record']}`: `{rec['links']['reused_record']}`; the records that collected its reused combos are {origin_list(reuse_block)}: decks under "
           + ", ".join(f"`{d}`" for d in rec['links']['reused_netlist_snapshots']) + ", per-point evidence under "
           + ", ".join(f"`{m}`" for m in rec['links']['reused_artifact_manifests'])
           if reuse_block else "- no grade in this record is reused from another record"),
          "- windows are copied unchanged from the two `experiment.json` files (no relaxation)", "",
          f"- **Timestamp**: {rec['timestamp']}", f"- **Author**: {rec['author']}",
          f"- **Supersedes**: {rec['supersedes'] or '(none)'}"
          + (f" -- re-runs that record's coverage on this host at {10 - len(not_run)} of 10 combos ({'including' if not 'en-high__base' in not_run else 'without'} the EN-high `base` control){supersedes_dut_note(dut)}; the superseded record is untouched and remains the evidence for its own run"
             if args.supersedes else " -- adds evidence next to `ee63b45`; those records are untouched")
          + (f"; {len(reused_combos)} of those combos are the superseded record's own grades, reused unchanged and marked `reused_from` in the `.json` twin, and {len(this_run)} ran for this record"
             if reuse_block and args.supersedes == reuse['record'] else
             (f"; {len(reused_combos)} combo(s) are the grades of `{reuse['record']}`, reused unchanged and marked `reused_from` in the `.json` twin"
              if reuse_block else ""))
          + "".join(f"; in `{c}` only {len(t['collected'])} corner(s) ran for this record and the other {t['n']} grades are the superseded "
                        "record's own, marked `reused_from` per point in the `.json` twin"
                        for c, t in partial.items() if args.supersedes and t["reused_from"] == args.supersedes)]
    (rec_dir / "records" / f"{rid}.md").write_text("\n".join(L) + "\n")
    print(rid)
    return 0


def trace_links(bounded, combos):
    """The Links sentence for the change-triggered traces: the bounded combos that staged one, with their columns.  A bounded combo
    whose collected corners are all ungraded staged none, which is said rather than left to the manifest to imply."""
    notes = "".join(f"; {n}" for n in unbounded_notes(bounded))
    traced = [c for c in combos if bounded["trace_columns"].get(c)]
    if not combos:
        if not unbounded_notes(bounded):
            return "- no bounded waveform artifact was requested for this record's own jobs"
        return "- a bounded waveform artifact was requested but " + "; ".join(unbounded_notes(bounded)) + "; no trace was staged for them"
    if not traced:
        return (f"- {', '.join(f'`{c}`' for c in combos)} returned a bounded waveform artifact but staged no trace: every corner this run "
                "collected in it is ungraded (see Bounded waveform artifacts and sampling)" + notes)
    none = "".join(f"; no trace was staged for `{c}`, whose collected corners are all ungraded" for c in combos if c not in traced)
    return (f"- the bounded combos' change-triggered traces (`<scenario>__<variant>/<corner>.trace.csv.gz`; columns per combo, the union over its "
            "corners -- `bounded_waveforms.trace_columns` in the `.json` twin and the sampling section give each corner's own: "
            + "; ".join(f"`{c}`: time, {', '.join(bounded['combos'][c])}" for c in traced)
            + f"; every row where a loop node moved >= 1 mV or the supply current >= 1 uA, else every 1 us, thinned to at most {TRACE_MAX_ROWS:,} rows) "
            "are in the same store, under the same manifest" + none + notes)


def point_origins(took):
    """`{record: [corners]}` for the grades a targeted submission took: one record when they share one, else each record's own."""
    return took.get("by_origin") or {took["reused_from"]: took["corners"]}


def took_text(took):
    return ", ".join(f"`{o}`" for o in point_origins(took))


def origin_combos(origin):
    """An origin record's reused combos for the PDK line: those reused whole by name, and those a targeted submission
    collected in part by name with how many of that combo's grades are the origin's."""
    return ", ".join([*origin["combos"], *(f"{c} ({len(cs)} of its 45 grades)" for c, cs in origin.get("point_combos", {}).items())])


def targeted_clause(combo, s):
    """The Coverage clause for a combo a targeted submission collected: the corners its request asked for, and where the
    grades of the rest of the grid come from -- the reuse record where it holds them, else nowhere (then they are ungraded)."""
    req = s["targeted"]["requested"]
    head = (f"`{combo}` ran for this record as a targeted submission of {len(req)} corner(s) of its {s['targeted']['of']} "
            f"({', '.join(f'`{c}`' for c in req)}); of its other {s['targeted']['of'] - len(req)} corner(s)")
    took = s.get("reused_points")
    return f"{head}, {took['n']} grade(s) are reused unchanged from {took_text(took)}" if took else f"{head}, none is reused"


def job_of(summary, combo):
    """`combo=job` for the fleet-jobs line, a targeted submission's job saying how many of the combo's corners it requested."""
    s = summary[combo]
    text = f"{combo}={s['fleet']['job_id']}"
    if s.get("fleet_by_origin"):  # reused whole from several records: the jobs that collected the grades, with their own coverage
        text = f"{combo}=" + " + ".join(f"{(f or {}).get('job_id')} (`{o}`: {len(s['reused_by_origin'][o])} corner(s))"
                                       for o, f in s["fleet_by_origin"].items())
    if s.get("targeted"):
        text += f" (targeted: {len(s['targeted']['requested'])} of {s['n_points']} corner(s) requested)"
    ij, rp = s.get("inherited_jobs") or {}, s.get("reused_points") or {}
    if ij.get("fleet_by_origin"):  # a partial combo: the new job above collected only its requested corners; the rest are inherited
        by = rp.get("by_origin") or {rp["reused_from"]: rp["corners"]}
        text += "; inherited from " + " + ".join(f"{(f or {}).get('job_id')} (`{o}`: {len(by[o])} corner(s))"
                                                 for o, f in ij["fleet_by_origin"].items())
    return text


def origin_list(reuse_block):
    """The records that collected the reused combos, as inline code, in the order the combos were first reused."""
    return ", ".join(f"`{o}`" for o in reuse_block["by_origin"])


def sampling_lines(bounded, reuse_block):
    """The Markdown section stating, per combo whose waveform artifact was bounded, how each graded corner sampled
    its run and what the graded signals held at the end and 1 ms earlier -- the evidence a chattering reading rests on."""
    combos = bounded["combos"]
    notes = unbounded_notes(bounded)
    reused_lines = []
    if reuse_block:
        reused_lines = ["The other combos' grades are reused (see Coverage); the waveform export of each is that of the record that collected it:", ""]
        for oid, o in reuse_block["by_origin"].items():
            reused_lines += [f"- `{oid}`: " + "; ".join(f"`{c}` " + export_phrase(e) for c, e in o["waveform_export"].items())]
        reused_lines.append("")
    if not combos:
        # no bounded combo of this run's own: still say what was asked, and what each reused combo's source exported
        # (a reused combo's missing corners and unbounded export are evidence whether or not this run bounded anything)
        reused_has_claim = any(e != "full" for o in (reuse_block or {"by_origin": {}})["by_origin"].values() for e in o["waveform_export"].values())
        if not notes and not reused_has_claim:
            return []
        L = ["## Bounded waveform artifacts and sampling", ""]
        if notes:
            L += ["`options.waveform_vectors` was requested for " + ", ".join(f"`{c}`" for c in sorted(bounded.get("requested") or {})) + " but no combo "
                  "is recorded as bounded: " + "; ".join(notes) + ".", ""]
        else:
            L += ["No combo of this record's own jobs is recorded as a bounded export.", ""]
        return L + reused_lines
    L = ["## Bounded waveform artifacts and sampling", "",
         "These combos were submitted with `options.waveform_vectors` so the runner exports only the vectors below "
         "(`waveform.raw.json`); the full `save all` rawfile of such a corner ran to gigabytes and was never converted. "
         "The saved set, the solver `.options`, the `.tran` card and the grading windows are those of the other combos: "
         "the bound changes what is exported, not what is solved. `rows` is the number of saved samples; `min dt` the "
         "smallest timestep and `at` when it fell; the phase columns count rows in the supply ramp, with the supply up and EN "
         "still low, in the EN release window (ten_start..ten_end after the variant's ramp; the same time bands for EN-high) and after it; `rev` counts "
         "how often a loop node turns back on itself after the EN release with both legs longer than `eps` (1e-6 of the "
         "node's largest magnitude), and `span` its range there. A chattering node reverses nearly once per row with a "
         "span of millivolts or more; a settling one a few times; a flat one not at all. The last column is the supply "
         "current after the EN release (min / max, and the fraction of rows with `isup <= 0`): a chatter that rides on a "
         "reversed supply current is the sweep's non-physical signature, not a circuit oscillation.", ""]
    if notes:
        L += ["Requested but not recorded as a bounded export: " + "; ".join(notes) + ".", ""]
    for combo in combos:
        pts = bounded["sampling"].get(combo, {})
        asked = bounded.get("requested", {}).get(combo, combos[combo])
        L += [f"### `{combo}`", "", f"- waveform vectors exported (the trace columns): {', '.join(f'`{v}`' for v in combos[combo])}"
              + (f"; requested but not exported: {', '.join(f'`{v}`' for v in asked if v not in combos[combo])}"
                 if set(asked) != set(combos[combo]) else ""
                 ) + (" (the union over the graded corners)" if bounded.get("trace_columns", {}).get(combo) else ""), ""]
        own = bounded.get("trace_columns", {}).get(combo, {})
        differ = {cid: c for cid, c in own.items() if c != combos[combo]}
        L += [("- the corners' traces differ in their columns; each carries: " + "; ".join(f"`{cid}`: " + ", ".join(f"`{v}`" for v in c) for cid, c in sorted(own.items()))
               if differ else "- every graded corner's trace carries all of those columns"), ""]
        o = (bounded.get("waveform_outcomes") or {}).get(combo) or {}
        for sent in outcome_sentences(o.get("omitted", ()), o.get("no_artifact", ()), o.get("unreadable", ()), o.get("reported"), o.get("of"),
                                      o.get("unavailable", ()), o.get("unattributed", ()), o.get("not_requested", ())):
            L += [f"- no trace staged for {sent}", ""]
        took = (bounded.get("reused_points") or {}).get(combo)
        if took:
            n_grid = len(list(grid()))
            asked_ = took.get("requested", took["collected"])
            n_gap = n_grid - len(asked_) - took['n']
            n_short = len(asked_) - len(took['collected'])
            L += [f"- a targeted submission: this run requested {len(asked_)} of the {n_grid} corners "
                  f"({', '.join(f'`{c}`' for c in asked_)}); {took['n']} other grade(s) are reused unchanged from "
                  f"{took_text(took)} and are neither collected nor traced here (see Coverage)"
                  + (f"; {n_short} requested corner(s) came back with no row and are ungraded, credited to no job" if n_short else "")
                  + (f"; the remaining {n_gap} corner(s) are covered by no job" if n_gap else ""), ""]
        for cid, end in sorted((bounded.get("early_end") or {}).get(combo, {}).items()):
            last = end["last"]
            dt_note = (f"smallest timestep {end['min_dt']:.3g} s at {end['min_dt_at']:.6g} s" if end.get("min_dt") is not None
                       else "no timestep: fewer than two rows")
            L += [f"- `{cid}` ended early: its waveform stops at {end['t_end']:.6g} s of {TSTOP:.6g} s ({end['n_rows']} rows, "
                  f"{dt_note}); last sample ptat {last['ptat']:.6g} V, ctat {last['ctat']:.6g} V, "
                  f"na {last['na']:.6g} V, nb {last['nb']:.6g} V, isup {last['isup']:.6g} A, bias_ok {last['bias_ok']:.6g} V; "
                  "ungraded, and no trace is staged for it", ""]
        L += [
              "| corner | status | rows | min dt (s) | at (s) | rows: ramp / EN low / EN release / after | ptat rev (span V) | na rev (span V) | nb rev (span V) | isup after EN release: min / max (A), fraction <= 0 |",
              "|---|---|---:|---:|---:|---|---|---|---|---|"]
        for cid, e in sorted(pts.items()):
            s = e["shape"]
            r = s["rows_by_phase"]
            nd = s["loop_nodes_after_en_release"]
            rev = [f"{nd[k]['reversals_after_en_release']} ({nd[k]['span_after_en_release']:.3g})" if k in nd else "n/a" for k in ("ptat", "na", "nb")]
            sup = s.get("isup_after_en_release")
            sup_s = f"{sup['min']:.3g} / {sup['max']:.3g}, {sup['fraction_nonpositive']:.3g}" if sup else "n/a"
            L.append(f"| `{cid}` | {e['status']} | {s['n_rows']} | {s['min_dt']:.3g} | {s['min_dt_at']:.3g} | "
                     f"{r['ramp']} / {r['en_low']} / {r['en_release']} / {r['settled']} | " + " | ".join(rev) + f" | {sup_s} |")
        L += ["", "| corner | final ptat / ctat / na / nb (V) | final isup (A) | final bias_ok (V) | 1 ms earlier ptat / ctat / na / nb (V) | 1 ms earlier isup (A) / bias_ok (V) |",
              "|---|---|---:|---:|---|---|"]
        for cid, e in sorted(pts.items()):
            fin, ear = e["final"], e["one_ms_earlier"]
            L.append(f"| `{cid}` | {fin['ptat']:.5g} / {fin['ctat']:.5g} / {fin['na']:.5g} / {fin['nb']:.5g} | {fin['isup']:.4g} | {fin['bias_ok']:.4g} | "
                     f"{ear['ptat']:.5g} / {ear['ctat']:.5g} / {ear['na']:.5g} / {ear['nb']:.5g} | {ear['isup']:.4g} / {ear['bias_ok']:.4g} |")
        L.append("")
    return L + reused_lines


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--run-id")
    r.add_argument("--resume", action="store_true")
    r.add_argument("--scenario", action="append", choices=SCENARIOS)
    r.add_argument("--variant", action="append", choices=list(VARIANTS))
    r.add_argument("--jobs", type=int, default=2)
    r.add_argument("--allow-dirty", action="store_true", help="submit from a dirty tree (debugging only; such a run's source revision does not resolve)")
    r.add_argument("--dut-snapshot", default=None, metavar="RECORD-ID",
                   help="take every DUT subcircuit byte-for-byte from this prior record's frozen netlist snapshot (the historical circuit revision) instead of the committed design/netlist/ export")
    r.add_argument("--waveform-vectors", nargs="?", const="", default=None, metavar="CSV",
                   help="export only these ngspice vectors as each corner's waveform artifact (options.waveform_vectors; "
                        f"the flag alone selects {','.join(DEFAULT_WAVEFORM_VECTORS)}). Bounds the artifact of a corner whose full "
                        "rawfile is too large to convert; the saved set, the simulation and the grading are unchanged")
    r.add_argument("--corner", action="append", metavar="CORNER-ID",
                   help="submit only this corner of the grid (repeatable, e.g. ff_-40c_2.97v): a targeted fleet re-run of the corners a "
                        "45-point job could not grade, with the deck, the solver settings and the grading unchanged. A submission declares a "
                        "cross product of axis unions, so several listed corners can bring unlisted ones along; they run as well. Record the "
                        "run with `record --reuse`: every grid corner it did not request comes from that record, marked reused_from")
    sim_common.add_capacity_wait_arg(r)
    r.set_defaults(fn=cmd_run)
    p = sub.add_parser("probe")
    p.add_argument("--run-id", required=True)
    p.add_argument("--waveform-vectors", nargs="?", const="", default=None, metavar="CSV", help="as for `run`")
    p.add_argument("point", nargs="+", help="scenario:variant:cornerid")
    p.set_defaults(fn=cmd_probe)
    rc = sub.add_parser("record")
    rc.add_argument("--run-id", required=True)
    rc.add_argument("--supersedes", default=None, help="record id this record replaces (append-only: the old record is untouched)")
    rc.add_argument("--reuse", default=None, metavar="RECORD-ID",
                    help="take the grades of every combo this run did not collect from this committed record's .json twin "
                         "(same windows, variants and DUT snapshot), each marked reused_from; nothing of that record is rewritten")
    rc.set_defaults(fn=cmd_record)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
