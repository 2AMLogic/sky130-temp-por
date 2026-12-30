#!/usr/bin/env python3
"""Chopped-amplifier residual input offset of the `chop-degen` temp_core variant (issue #461).

Question (DR-007 item 1): DR-007 recommends chopping (or auto-zeroing) the temp_core
amplifier so the residual input offset is <= 0.05 mV, and explicitly does NOT verify that
number ("design target, an assumption this DR does not verify").  This experiment builds
the chopped + degenerated-mirror deck (variant `chop-degen` of sim/temp-core-accuracy-mc:
the #284 mirror rewrite plus cross-coupled input/output choppers around the input pair)
and MEASURES the residual input-referred offset under local mismatch.

Method:

  static, two-phase DC   per mismatch sample, BOTH chop phases are solved as DC
                         temperature sweeps on the same physical draw (the phase A and B
                         decks are byte-identical except the four chopper control
                         literals, so two klt requests sharing corners/seed/N re-draw the
                         same devices per sample index -- klt derives the sample seed from
                         the corner index, the same property the #105 campaign's
                         per-process-section split already relies on).  Each phase is
                         guard-checked on its own; only complete, fully valid pairs are
                         averaged (PTAT and CTAT separately), the pair average is compared
                         against the variant's own phase-averaged nominal at the same PVT,
                         and the difference is referred to the amplifier input through
                         G = dPTAT/dVos = 26 V/V (DR-007's (R2+R2TRIM)/R1; the chopper
                         adds no device in that path).  An incomplete pair is counted as
                         invalid, never substituted.
  draw identity          `seed_mode: sequential` pins each sample's rndseed, and two isolated
                         mismatch sentinel devices in every chop deck fingerprint the draw in every
                         fleet sample, so DC phase A, phase B and the transient are matched by
                         measurement (issue #865).
  clocked transient      a small corner set (tt / 3.30 V, fs / 2.97 V / -40 C and the worst static
                         point) with a real make-before-break chopping clock: PTAT and
                         CTAT peak-to-peak ripple (charge injection + clock feedthrough +
                         loop response, reported separately) and the integer-cycle-average
                         residual vs the no-mismatch transient at the same PVT, input
                         referred through the same G.  The larger of the DC and transient
                         residuals is the reported one.

Negative control: the variant's own `none` term (every device wrapped to sigma = 0) is
graded phase-matched against the variant's `nominal` on the driver's expected 15-corner
grid, with the driver's existing three-state grader (a missing corner reads NOT VERIFIED).

Execution model (host rules): every grid is ONE `klt sim` request per (term, phase)
over all 15 corners -- or per (point, term) for the transient -- with a `monte_carlo` block,
`--backend batch` and `batch.capacity_wait_s` 600.  This script NEVER launches ngspice
over a grid itself and never falls back to a local grid if the fleet refuses; refusals are
recorded and the record says NOT-RUN.  `probe` runs SINGLE local points only.

Stages:  run --stage dc|tran|both | probe | record
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM_DIR = HERE.parent
REPO_ROOT = SIM_DIR.parent
sys.path.insert(0, str(SIM_DIR / "bin"))
sys.path.insert(0, str(SIM_DIR / "temp-core-accuracy-mc"))
import evidence_store  # noqa: E402
import sim_common  # noqa: E402
import run_accuracy_mc as m  # noqa: E402

cr = sim_common.load_corner_run()
SLUG = "temp-core-chop-offset"
BUILD = REPO_ROOT / "sim" / "build" / SLUG
say = sim_common.say

VARIANT = m.CHOP_VARIANT
PHASES = ["a", "b"]
TERMS = ["nominal", "none", "amp"]  # amp = amplifier group live: input pair + mirror load + chopper switches
DEFAULT_N = 100
DEFAULT_SEED = 20261121
N_TRAN = 8
# tt/3.30 V, the worst point of the November record 20261121-111224-58a328f9 (fs / 2.97 V / -40 C), and the worst static
# point OBSERVED on the current circuit by 20261230-043120-cda644eb (sf / 3.30 V / -40 C, sample sd 1.135 mV).
TRAN_PTS_DEFAULT = [("tt", 3.30, 27), ("fs", 2.97, -40), ("sf", 3.30, -40)]
TRAN_TIMEOUT = 3000

PREDECESSOR = "20261230-043120-cda644eb"  # the partial record this campaign completes (issue #865; same circuit)
# Draw identity across analysis modes (issue #865).  Every request pins `seed_mode: sequential`, so klt writes
# `.options seed=<proc_seed + sample_index>` regardless of the corner's position in the request (the DC requests
# have three supply corners, a transient request has one).  The same integer alone does not show that two decks
# draw the same devices, so every chop deck also carries two isolated mismatch "sentinel" transistors, expanded
# before and after the circuit, each diode-connected on its own ideal current: its voltage is a fingerprint of
# that sample's random draw, measured on the fleet in every DC phase and every transient.
SEED_MODE = "sequential"
SENTINELS = ("sent0", "sent1")
_SENT_DEV = ("0 0 sky130_fd_pr__nfet_g5v0d10v5 L=0.5 W=0.42 nf=1 ad=0.1218 as=0.1218 pd=1.42 ps=1.42 "
             "nrd=0.69 nrs=0.69 sa=0 sb=0 sd=0 mult=1 m=1")
# Two readings of one sentinel count as the same draw within this.  Solver error on an isolated diode-connected
# device is far below it; a different draw of this device moves it by millivolts.
SENT_TOL_V = 1e-4
DR007_RESIDUAL_MV = 0.05  # DR-007 item 1: residual input offset <= 0.05 mV (a sigma assumption there)
DR007_SENSITIVITY = 26.0  # DR-007: dPTAT/dVos = (R2+R2TRIM)/R1 V/V for this cell's PTAT path
# Pairing evidence.  For the SAME valid sample ids at the SAME temperature, phase residuals ra, rb have
# variances va, vb.  Independent draws give var(paired) = (va + vb) / 4, so
#     ratio = sd(paired) / (sqrt(va + vb) / 2)
# is ~1 for independent phases and falls toward 0 as the phases carry the same draw and cancel.  (Dividing by
# one phase's sd alone, as before, reads 0.559 for uncorrelated A = +-2 / B = +-1.)  The limit 0.707 is
# ratio^2 = 0.5.  It grades cancellation strength only: a shared, unreversed term raises the ratio under exact
# pairing, so draw identity comes from pair_identity_problems(), never from this number.
PAIRING_FACTOR_LIMIT = 0.707


def dc_units(run_dir, phase, term, procs=None):
    """The process-section keys one (phase, term) was submitted as: `[None]` for one request over every section
    (what `run` submits), else one per section (the earlier layout)."""
    d = dc_dir(run_dir, phase, term)
    if term == "nominal" or (d / "request.json").is_file() or (d / "report.json").is_file():
        return [None]
    return list(procs or m.PROCS)


def with_sentinels(deck):
    """Insert the two draw-fingerprint devices: one ahead of the circuit instances, one after everything."""
    lines = deck.rstrip("\n").split("\n")
    assert lines[-1].strip().lower() == ".end"
    first = next(i for i, ln in enumerate(lines) if ln.startswith("XBIAS "))
    block = lambda i: [f"ISENT{i} 0 SENT{i} 1u", f"XSENT{i} SENT{i} SENT{i} {_SENT_DEV}"]  # noqa: E731
    return "\n".join(lines[:first] + block(0) + lines[first:-1] + block(1) + [".end"]) + "\n"


def chop_netlist(term, phase=None, tran=None):
    return with_sentinels(m.build_netlist(term, VARIANT, phase=phase, tran=tran))


def build_dc_request(term, backend, n, seed, corners=None, capacity_wait_s=0):
    """The driver's DC request plus the sentinel measurements and the sequential seed mode."""
    req = m.build_request(term, backend, n, seed, corners, capacity_wait_s=capacity_wait_s, seed_mode=SEED_MODE)
    for t in m.TEMPS:
        req["measurements"] += [{"name": f"{s}_{m.tagT(t)}", "spice": f".meas dc {s}_{m.tagT(t)} FIND v({s}) AT={t}", "unit": "V"}
                                for s in SENTINELS]
    return req


def tran_measurements(tr):
    """The clocked measurements, the sentinels, and the two half-window averages (settling evidence)."""
    ms = m.tran_measurements(tr)
    t0, t1 = tr["settle_s"], tr["settle_s"] + tr["ncycles_avg"] * tr["period_s"]
    mid = 0.5 * (t0 + t1)
    for nm in ("ptat", "ctat"):
        for half, lo, hi in (("h1", t0, mid), ("h2", mid, t1)):
            ms.append({"name": f"{nm}_avg_{half}", "spice": f".meas tran {nm}_avg_{half} AVG v({nm}) FROM={lo:.6g} TO={hi:.6g}", "unit": "V"})
    ms += [{"name": s, "spice": f".meas tran {s} AVG v({s}) FROM={t0:.6g} TO={t1:.6g}", "unit": "V"} for s in SENTINELS]
    return ms


def sigma_interval(n, conf=0.95):
    """(lo, hi) multipliers of the sample sd bracketing sigma at confidence `conf` from n samples:
    sqrt((n-1)/chi2_{(1+conf)/2, n-1}) and sqrt((n-1)/chi2_{(1-conf)/2, n-1}).  Chi-square quantiles by the
    Wilson-Hilferty transform (stdlib only; exact for n = 2, 3; error < 0.002 on the factors for n >= 20).  n = 100 -> 0.878 / 1.162."""
    if n < 2:
        return (float("nan"), float("nan"))
    df = n - 1
    nd = statistics.NormalDist()

    def chi2_q(p):
        # Wilson-Hilferty goes negative for the lower quantile at df = 1 (n = 2): use the exact closed forms for
        # df = 1 (z^2 of the two-sided normal quantile) and df = 2 (exponential), the transform from df = 3 up.
        if df == 1:
            return nd.inv_cdf((1 + p) / 2) ** 2
        if df == 2:
            return -2 * math.log(1 - p)
        z = nd.inv_cdf(p)
        return df * (1 - 2 / (9 * df) + z * math.sqrt(2 / (9 * df))) ** 3
    return (math.sqrt(df / chi2_q((1 + conf) / 2)), math.sqrt(df / chi2_q((1 - conf) / 2)))


def dc_dir(run_dir, phase, term, proc=None):
    d = run_dir / "dc" / f"phase-{phase}" / term
    return d if proc is None else d / proc


def tran_tag(proc, supply, temp):
    return f"{proc}_{supply:.2f}v_{cr.fmt_temp(temp)}c"


def tran_dir(run_dir, proc, supply, temp, term):
    return run_dir / "tran" / tran_tag(proc, supply, temp) / term


def parse_tran_pt(s):
    proc, supply, temp = s.split(",")
    return (proc, float(supply), float(temp))


def build_tran_request(term, proc, supply, temp_c, n, seed, capacity_wait_s):
    tr = m.CHOP_TRAN_DEFAULT
    mm = term != "nominal"
    return sim_common.base_request(
        "netlist.spice", "batch",
        {"process": [f"{proc}_mm" if mm else proc], "supply_v": {"vsup": [supply]}, "temperature_c": [temp_c]},
        {"kind": "tran", "args": f"{tr['tmax_s']:.6g} {tr['tstop_s']:.6g} 0 {tr['tmax_s']:.6g} uic"},
        tran_measurements(tr),
        TRAN_TIMEOUT,
        capacity_wait_s=capacity_wait_s,
        waveforms=False,
        monte_carlo={"n": n, "seed": seed, "vary": "mismatch", "seed_mode": SEED_MODE} if mm else None,
    )


# Deck lines that legitimately differ between chop phase A and B (the four chopper control literals) and the
# generator banner that names the phase.  Everything else must be byte-identical for "same devices" to hold.
_PHASE_LINES = ("VCKA ", "VCKAB ", "VCKB ", "VCKBB ")


def deck_identity(text):
    """The deck with its phase-dependent lines removed: two phases of one term must agree on this."""
    lines = text.splitlines()
    return "\n".join(ln for i, ln in enumerate(lines) if i > 0 and not ln.startswith(_PHASE_LINES))


def _req_core(req):
    """The fields of a klt request that decide WHICH draws and corners a report holds (not the batch transport)."""
    return {k: req.get(k) for k in ("corners", "analysis", "measurements", "monte_carlo", "models")}


def _read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError):
        return None


def stale_reason(d, req, netlist):
    """Why the report in `d` may NOT be reused for the freshly built (req, netlist); None when it was produced
    by exactly this request and deck.  A usable report with no readable request.json is not reusable either."""
    old = _read_json(d / "request.json")
    if old is None:
        return "no readable request.json beside the report"
    if _req_core(old) != _req_core(req):
        oc, nc = _req_core(old), _req_core(req)
        diff = sorted(k for k in oc if oc[k] != nc[k])
        mc = f" (retained monte_carlo {oc.get('monte_carlo')} vs requested {nc.get('monte_carlo')})" if "monte_carlo" in diff else ""
        return f"retained request differs in {', '.join(diff)}{mc}"
    try:
        if (d / "netlist.spice").read_text() != netlist:
            return "retained deck differs from the deck this revision generates"
    except OSError:
        return "no readable netlist.spice beside the report"
    return None


def _control_lines(text):
    """The four chopper control source lines of a deck, whitespace-normalised, in file order."""
    return [" ".join(ln.split()) for ln in text.splitlines() if ln.startswith(_PHASE_LINES)]


def _by_corner(ids):
    """corner id list -> {corner key (id without its sample suffix): [ids in report order]}, plus the key order."""
    per = {}
    for cid in ids:
        per.setdefault(cid.rsplit("/", 1)[0], []).append(cid)
    return per


def pair_identity_problems(run_dir, procs=None):
    """Draw-identity check of every A/B request pair present in `run_dir` (never assumed).

    Pairing by sample index is only sound when the two requests carry the same seed, sample count, corner
    list (order included) and an identical device list -- the decks may differ ONLY in the four chopper control
    literals -- and each deck carries the control levels of ITS phase.  Every report used as evidence needs a
    readable request.json beside it.  The two reports need NOT hold the same samples: a sample returned by one
    phase only is an incomplete pair (graded as such), but the samples both hold must appear in the same order
    and no corner may exceed the requested n.  -> list of problem strings (empty = every pair present is
    draw-identical); a unit present in only one phase is a completeness matter, not an identity one."""
    problems = []
    for term in TERMS:
        units = dc_units(run_dir, "a", term, procs)
        if units != [None]:
            units = list(dict.fromkeys(units + dc_units(run_dir, "b", term, procs)))
        for pr in units:
            dirs = {ph: dc_dir(run_dir, ph, term, pr) for ph in PHASES}
            tag = f"{term}/{pr or 'all'}"
            reqs = {ph: _read_json(d / "request.json") for ph, d in dirs.items()}
            reps = {ph: _read_json(d / "report.json") for ph, d in dirs.items()}
            for ph in PHASES:
                if reps[ph] is not None and reqs[ph] is None:
                    problems.append(f"{tag}: phase {ph.upper()} has a report but no readable request.json beside it")
            decks = {}
            for ph, d in dirs.items():
                try:
                    decks[ph] = (d / "netlist.spice").read_text()
                except OSError:
                    decks[ph] = None
            for ph in PHASES:
                if decks[ph] is not None and _control_lines(decks[ph]) != [" ".join(x.split()) for x in m.chop_dc_control(ph)]:
                    problems.append(f"{tag}: phase {ph.upper()} deck does not carry phase {ph.upper()}'s four chopper control levels "
                                    f"(found {_control_lines(decks[ph])})")
            if reqs["a"] is None or reqs["b"] is None:
                continue
            ra, rb = reqs["a"], reqs["b"]
            if _req_core(ra) != _req_core(rb):
                problems.append(f"{tag}: phase A and B requests differ in seed/n/corners/measurements "
                                f"(A monte_carlo {ra.get('monte_carlo')}, B {rb.get('monte_carlo')})")
                continue
            if decks["a"] is None or decks["b"] is None:
                problems.append(f"{tag}: a phase deck is missing")
                continue
            if deck_identity(decks["a"]) != deck_identity(decks["b"]):
                problems.append(f"{tag}: phase decks differ beyond the four chopper control literals (device identity)")
            pa, pb = reps["a"], reps["b"]
            if pa is not None and pb is not None:
                ca, cb = ([c.get("corner_id") for c in (p.get("corners") or [])] for p in (pa, pb))
                for ph, ids in (("A", ca), ("B", cb)):
                    if len(set(ids)) != len(ids):
                        problems.append(f"{tag}: phase {ph} report repeats a corner id")
                sb_, sa_ = set(cb), set(ca)
                if [c for c in ca if c in sb_] != [c for c in cb if c in sa_]:
                    problems.append(f"{tag}: phase A and B reports hold the shared corner ids in a different order")
                n = (ra.get("monte_carlo") or {}).get("n")
                if n is not None and term != "nominal":
                    for ph, ids in (("A", ca), ("B", cb)):
                        if any(len(v) > n for v in _by_corner(ids).values()):
                            problems.append(f"{tag}: a phase {ph} corner holds more samples than the requested n = {n}")
    return problems


class StaleReport(RuntimeError):
    """A retained report that is not from the request/deck this invocation would submit."""


_RESUME_KEYS = ("variant", "n", "seed", "n_tran", "seed_mode")


def resume_conflicts(meta, this):
    """Settings that must not change across a resume: they decide which draws are paired.  -> list of strings."""
    base = {**meta}
    bad = [f"{k}: run has {base.get(k)!r}, resume asks {this.get(k)!r}" for k in _RESUME_KEYS if base.get(k) != this.get(k)]
    if (base.get("git") or {}).get("sha") != (this.get("git") or {}).get("sha"):
        bad.append(f"git sha: run started at {(base.get('git') or {}).get('sha')}, resume at {(this.get('git') or {}).get('sha')} "
                   "(both legs of a record must come from one circuit revision)")
    return bad


def cmd_run(args):
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    git = cr.git_state()
    sim_common.refuse_unsubmittable(git, args.allow_dirty)
    run_id, run_dir, now = sim_common.open_run(BUILD, args.run_id, git["sha"], reuse="allow" if args.resume else None)
    this = {"stage": args.stage, "variant": VARIANT, "n": args.n, "seed": args.seed, "n_tran": args.n_tran, "seed_mode": SEED_MODE,
            "capacity_wait_s": args.wait_for_capacity, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "klt_client": sim_common.klt_version(), "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"), "git": git}
    if args.resume and (run_dir / "run.json").is_file():
        meta = json.loads((run_dir / "run.json").read_text())
        bad = resume_conflicts(meta, this)
        if bad:
            sys.exit("refusing to resume: settings that decide the paired draws changed -- " + "; ".join(bad))
        meta.setdefault("resumes", []).append(this)
    else:
        meta = {"run_id": run_id, **this}
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")

    def usable(rp):
        try:
            return any(c.get("status") != "error" for c in json.loads(rp.read_text()).get("corners", []))
        except (OSError, json.JSONDecodeError):
            return False

    def outstanding(d, name):
        """A retained poll-timeout report names a job the fleet may still be running: attach to it by id, and
        while it has no terminal answer keep it outstanding -- never launch a second job beside it."""
        state = sim_common.reattach_polled(d) if d.is_dir() else None
        if state in (None, "answered"):
            return None
        return {"unit": name, "outstanding": state}

    results = []

    def one_dc(unit):
        phase, term, proc = unit
        d = dc_dir(run_dir, phase, term, proc)
        req = build_dc_request(term, "batch", args.n, args.seed, capacity_wait_s=args.wait_for_capacity)
        held = outstanding(d, f"dc/{phase}/{term}" + (f"/{proc}" if proc else ""))
        if held:
            return held
        if usable(d / "report.json"):
            why = stale_reason(d, req, chop_netlist(term, phase=phase))
            if why:
                raise StaleReport(f"dc/{phase}/{term}/{proc or 'all'}: usable report exists but is not from this request ({why}); "
                                 "use a new --run-id instead of resuming")
            return {"unit": f"dc/{phase}/{term}" + (f"/{proc}" if proc else ""), "skipped": "usable report exists"}
        units = (1 if term == "nominal" else args.n) * len(m.SUPPLIES) * len(m.PROCS)
        name = f"dc phase-{phase} {term}/{proc or 'all-proc'}"
        res = sim_common.submit_prepared(d, chop_netlist(term, phase=phase), req,
                                         f"{name}: {units} ngspice units -> batch fleet", name)
        return {"unit": name, **res}

    def one_tran(unit):
        (proc, supply, temp), term = unit
        d = tran_dir(run_dir, proc, supply, temp, term)
        n = 1 if term == "nominal" else args.n_tran
        req = build_tran_request(term, proc, supply, temp, n, args.seed, args.wait_for_capacity)
        held = outstanding(d, f"tran/{tran_tag(proc, supply, temp)}/{term}")
        if held:
            return held
        if usable(d / "report.json"):
            why = stale_reason(d, req, chop_netlist(term, tran=m.CHOP_TRAN_DEFAULT))
            if why:
                raise StaleReport(f"tran/{tran_tag(proc, supply, temp)}/{term}: usable report exists but is not from this request ({why}); "
                                 "use a new --run-id instead of resuming")
            return {"unit": f"tran/{tran_tag(proc, supply, temp)}/{term}", "skipped": "usable report exists"}
        name = f"tran {tran_tag(proc, supply, temp)} {term}"
        res = sim_common.submit_prepared(d, chop_netlist(term, tran=m.CHOP_TRAN_DEFAULT), req,
                                         f"{name}: {n} transient unit(s) -> batch fleet", name)
        return {"unit": name, **res}

    if args.stage in ("dc", "both"):
        dc_terms = args.term or TERMS
        units = [(ph, t, None) for t in dc_terms for ph in PHASES]  # one request per (phase, term): 15 corners each
        results += sim_common.fan_out(one_dc, units, args.jobs, label=lambda u: f"dc/{u[0]}/{u[1]}/{u[2] or 'all'}")
    if args.stage in ("tran", "both"):
        pts = [parse_tran_pt(s) for s in (args.tran_pt or [])] or TRAN_PTS_DEFAULT
        units = [(pt, t) for pt in pts for t in ("nominal", "amp")]
        results += sim_common.fan_out(one_tran, units, args.jobs, label=lambda u: f"tran/{tran_tag(*u[0])}/{u[1]}")
    meta.setdefault("submit_results", []).extend(results)
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"raw outputs: {run_dir}")
    stale = [r for r in results if "StaleReport" in str(r.get("error", ""))]
    if stale:
        sys.exit("refusing to reuse retained reports that are not from this request:\n  " + "\n  ".join(r["error"] for r in stale))
    return 0


def cmd_probe(args):
    """SINGLE-corner LOCAL probe (never a grid): one DC phase or one transient point, one process/supply."""
    run_dir = BUILD / args.run_id
    proc, supply, temp = parse_tran_pt(args.point)
    for term in args.term:
        if args.mode == "dc":
            d = run_dir / "probe" / f"phase-{args.phase}" / term
            d.mkdir(parents=True, exist_ok=True)
            (d / "netlist.spice").write_text(chop_netlist(term, phase=args.phase))
            req = build_dc_request(term, "local", args.n, args.seed, ([proc], [supply]))
        else:
            d = run_dir / "probe" / "tran" / tran_tag(proc, supply, temp) / term
            d.mkdir(parents=True, exist_ok=True)
            (d / "netlist.spice").write_text(chop_netlist(term, tran=m.CHOP_TRAN_DEFAULT))
            req = build_tran_request(term, proc, supply, temp, args.n, args.seed, 0)
            req["backend"] = "local"
            req.pop("batch", None)
        (d / "request.json").write_text(json.dumps(req, indent=2) + "\n")
        say(f"[probe] local single corner {args.mode} {term} {proc} {supply} V"
            + (f" phase {args.phase}" if args.mode == "dc" else f" @ {temp:g} C") + f", n={args.n}")
        pr = sim_common.run_local_probe(d)
        say(f"[probe] exit {pr.returncode}")
    return 0


# ---------------------------------------------------------------------------------------------
# analysis
# ---------------------------------------------------------------------------------------------

def load_dc(run_dir):
    return {ph: {t: m.load_term(run_dir / "dc" / f"phase-{ph}", t, merged=dc_units(run_dir, ph, t) == [None]) for t in TERMS}
            for ph in PHASES}


def _nominal_of(ent):
    """-> {(proc, supply): (value dict or None, guard reasons)}"""
    out = {}
    for key, samples in ent["corners"].items():
        v = samples.get(None)
        if v is None:
            out[key] = (None, ["nominal point missing"])
        else:
            why = m.guard_check(v)
            out[key] = (None, why) if why else (v, [])
    return out


def pair_phases(ents, nominal_ents):
    """Phase-pair the `amp` term against the variant's phase-averaged nominal.

    -> per-corner dict: n_total (union of sample ids), n_pairs, incomplete (sample ids with a
    missing phase), invalid ({sample, reasons per phase}), nominal_invalid (reasons per phase),
    pairs (sample -> averaged value dict), nom_avg (phase-averaged nominal or None).
    """
    res = {}
    ea, eb = ents["a"]["corners"], ents["b"]["corners"]
    noma, nomb = _nominal_of(nominal_ents["a"]), _nominal_of(nominal_ents["b"])
    for key in sorted(set(ea) | set(eb)):
        sa, sb = ea.get(key, {}), eb.get(key, {})
        (na, whya), (nb, whyb) = noma.get(key, (None, ["nominal point missing"])), nomb.get(key, (None, ["nominal point missing"]))
        sids = [s for s in sorted((set(sa) | set(sb)) - {None}) if s is not None]
        incomplete, invalid, pairs = [], [], {}
        raw = {smp: {"a": sa.get(smp), "b": sb.get(smp)} for smp in sids}
        for smp in sids:
            va, vb = sa.get(smp), sb.get(smp)
            if va is None or vb is None:
                incomplete.append(smp)
                continue
            why = {"a": m.guard_check(va), "b": m.guard_check(vb)}
            if why["a"] or why["b"]:
                invalid.append({"sample": smp, "reasons": {p: w for p, w in why.items() if w}})
                continue
            pairs[smp] = {f: 0.5 * (va[f] + vb[f]) for f in va if f in vb}
        res[key] = {"n_total": len(sids), "n_pairs": len(pairs), "incomplete": incomplete, "invalid": invalid,
                    "nominal_invalid": {"a": whya, "b": whyb},
                    "pairs": pairs, "raw": raw, "nom_phase": {"a": na, "b": nb},
                    "nom_avg": {f: 0.5 * (na[f] + nb[f]) for f in na} if na and nb else None}
    return res


def residual_mV(pairing, sens=DR007_SENSITIVITY):
    """Per-corner, per-temperature, per-sample input-referred residual (mV) of every valid pair."""
    out = {}
    for key, cs in pairing.items():
        nom = cs["nom_avg"]
        if nom is None or not cs["pairs"]:
            out[key] = None
            continue
        r = {t: {} for t in m.TEMPS}
        for smp, v in sorted(cs["pairs"].items()):
            for t in m.TEMPS:
                g = m.tagT(t)
                r[t][smp] = 1e3 * (v[f"ptat_{g}"] - nom[f"ptat_{g}"]) / sens
        out[key] = r
    return out


def pair_cancellation(cs, sens=DR007_SENSITIVITY):
    """Per temperature, on the SAME valid pair ids: both phases' input-referred residuals (each vs its own
    phase nominal), their sample variances, the paired sd, and ratio = sd(paired) / (sqrt(va + vb) / 2).

    The ratio is 1 for independent phases and -> 0 for the same draw cancelling; it uses BOTH phase variances,
    so unequal phase spreads cannot fake a cancellation.  -> {T: {n, sd_a, sd_b, sd_pair, ratio}}; a temperature
    with fewer than 2 valid pairs, or a missing nominal, is absent."""
    nom = cs.get("nom_phase") or {}
    na, nb = nom.get("a"), nom.get("b")
    out = {}
    if not na or not nb:
        return out
    ids = sorted(cs["pairs"])
    for t in m.TEMPS:
        g = m.tagT(t)
        ra = [1e3 * (cs["raw"][i]["a"][f"ptat_{g}"] - na[f"ptat_{g}"]) / sens for i in ids]
        rb = [1e3 * (cs["raw"][i]["b"][f"ptat_{g}"] - nb[f"ptat_{g}"]) / sens for i in ids]
        if len(ids) < 2:
            continue
        va, vb = statistics.variance(ra), statistics.variance(rb)
        sp = statistics.stdev([0.5 * (x + y) for x, y in zip(ra, rb)])
        ref = math.sqrt(va + vb) / 2
        out[t] = {"n": len(ids), "sd_a": math.sqrt(va), "sd_b": math.sqrt(vb), "sd_pair": sp,
                  "ratio": sp / ref if ref > 0 else float("nan")}
    return out


def stat_mV(xs):
    n = len(xs)
    return {"n": n, "mean": statistics.fmean(xs) if n else float("nan"),
            "sd": statistics.stdev(xs) if n > 1 else float("nan"),
            "k3sd": 3 * statistics.stdev(xs) if n > 1 else float("nan"),
            "max_abs": max((abs(x) for x in xs), default=float("nan"))}


def _stat_from_dict(d):
    return stat_mV(list(d.values())) if d else None


def _report_env(rep):
    """The per-job provenance of one klt report, in the shape `load_term` keeps for DC jobs."""
    env = rep.get("environment") or {}
    return {"remote": env.get("remote") or {}, "engine": env.get("engine_version")}


def tran_provenance_ents(tran):
    """Transient jobs as `observed_provenance()` entries (`jobs` / `engines`), keyed `tran/<point>/<term>`."""
    out = {}
    for (proc, supply, temp), d in sorted(tran.items()):
        for term in ("nominal", "amp"):
            rp = d[term].get("report")
            if rp:
                out[f"tran/{tran_tag(proc, supply, temp)}/{term}"] = {"report": rp, "jobs": {"all": rp["remote"]},
                                                                      "engines": {"all": rp["engine"]}, "missing_procs": []}
    return out


def load_tran(run_dir):
    """-> {(proc, supply, temp): {'nominal': vals|None, 'samples': {sid: vals}, 'error': str|None}}"""
    out = {}
    if not (run_dir / "tran").is_dir():
        return out
    for d in sorted((run_dir / "tran").iterdir()):
        if not d.is_dir():
            continue
        proc, supply, temp = d.name.split("_")[0], float(d.name.split("_")[1].rstrip("v")), float(d.name.split("_")[2].rstrip("c").replace("m", "-"))
        pt = {"nominal": {"vals": None, "error": None, "report": None}, "amp": {"samples": {}, "error": None, "report": None}}
        rep_path = d / "nominal" / "report.json"
        try:
            rep = json.loads(rep_path.read_text())
            pt["nominal"]["report"] = _report_env(rep)
            c = next((c for c in rep.get("corners", []) if c.get("status") != "error"), None)
            pt["nominal"]["vals"] = {mm["name"]: mm.get("value") for mm in c["measurements"]} if c else None
            pt["nominal"]["error"] = None if c else "no usable corner in report"
        except (OSError, json.JSONDecodeError, StopIteration) as err:
            pt["nominal"]["error"] = repr(err)
        rep_path = d / "amp" / "report.json"
        try:
            rep = json.loads(rep_path.read_text())
            pt["amp"]["report"] = _report_env(rep)
            for c in rep.get("corners", []):
                sid = m.parse_cid(c["corner_id"])[2]
                vals = {mm["name"]: mm.get("value") for mm in c["measurements"]}
                if c.get("status") == "error" or any(v is None for v in vals.values()):
                    pt["amp"]["samples"][sid] = {**vals, "_error": "unextractable"}
                else:
                    pt["amp"]["samples"][sid] = vals
        except (OSError, json.JSONDecodeError) as err:
            pt["amp"]["error"] = repr(err)
        out[(proc, supply, temp)] = pt
    return out


def tran_residual_mV(tran):
    """Per transient point: nominal ripple, per-sample input-referred cycle-average residual (mV, via the
    same sensitivity as the DC statistic) and ripple (mV output-referred)."""
    out = {}
    for pt, d in tran.items():
        nom = d["nominal"]["vals"]
        rows = []
        for sid, v in sorted(d["amp"]["samples"].items()):
            if "_error" in v or nom is None or nom.get("ptat_avg") is None:
                rows.append({"sample": sid, "valid": False, "reason": "unextractable" if "_error" in v else "no nominal transient"})
                continue
            rows.append({"sample": sid, "valid": True,
                         "resid_in_mV": 1e3 * (v["ptat_avg"] - nom["ptat_avg"]) / DR007_SENSITIVITY,
                         "ptat_pp_mV": 1e3 * v["ptat_pp"], "ctat_pp_mV": 1e3 * v["ctat_pp"],
                         "ctat_resid_mV": 1e3 * (v["ctat_avg"] - nom["ctat_avg"])})
        valid = [r for r in rows if r.get("valid")]
        out[pt] = {"nominal": nom, "rows": rows,
                   "nom_ptat_pp_mV": 1e3 * nom["ptat_pp"] if nom and nom.get("ptat_pp") is not None else None,
                   "nom_ctat_pp_mV": 1e3 * nom["ctat_pp"] if nom and nom.get("ctat_pp") is not None else None,
                   "resid_stats": stat_mV([r["resid_in_mV"] for r in valid]),
                   "ptat_pp_stats": stat_mV([r["ptat_pp_mV"] for r in valid]),
                   "ctat_pp_stats": stat_mV([r["ctat_pp_mV"] for r in valid])}
    return out


def _corner_draws(report_path):
    """One klt report -> {(proc, supply, temp_of_corner_id, sample): (rndseed, {measurement: value})}."""
    out = {}
    for c in (_read_json(report_path) or {}).get("corners", []):
        proc, supply, sid = m.parse_cid(c["corner_id"])
        temp = float(c["corner_id"].split("/")[2].rstrip("C"))
        out[(proc, supply, temp, sid)] = ((c.get("monte_carlo") or {}).get("seed"),
                                          {x["name"]: x.get("value") for x in c.get("measurements", [])})
    return out


def load_draws(run_dir):
    """-> (dc, tran): dc = {phase: {(proc, supply, sample): {rndseed, sent: {T: (s0, s1)}}}};
    tran = {(proc, supply, temp): {sample: {rndseed, sent: (s0, s1)}}}.  A sample without both sentinels is absent."""
    dc = {ph: {} for ph in PHASES}
    for ph in PHASES:
        for pr in dc_units(run_dir, ph, "amp"):
            for (proc, supply, _t, sid), (seed, v) in _corner_draws(dc_dir(run_dir, ph, "amp", pr) / "report.json").items():
                sent = {t: tuple(v.get(f"{s}_{m.tagT(t)}") for s in SENTINELS) for t in m.TEMPS}
                if all(x is not None for pair in sent.values() for x in pair):
                    dc[ph][(proc, supply, sid)] = {"rndseed": seed, "sent": sent}
    tran = {}
    for d in sorted((run_dir / "tran").glob("*")) if (run_dir / "tran").is_dir() else []:
        for (proc, supply, temp, sid), (seed, v) in _corner_draws(d / "amp" / "report.json").items():
            sent = tuple(v.get(s) for s in SENTINELS)
            if all(x is not None for x in sent):
                tran.setdefault((proc, supply, temp), {})[sid] = {"rndseed": seed, "sent": sent}
    return dc, tran


def _dv(x, y):
    return max(abs(a - b) for a, b in zip(x, y))


def draw_identity(dc, tran, base_seed, static_ids=()):
    """Measured same-draw verdicts, never inferred from seeds or sample labels alone.

    DC phases: for every sample both phases returned, equal rndseed (= the expected one) and both sentinels equal
    within SENT_TOL_V at every temperature.  Each transient point: the same three-way test of each transient sample
    against both DC phases at the point's temperature, plus separation -- a transient sample must NOT also match
    any OTHER DC sample of that corner, otherwise the sentinels could not tell draws apart.

    `static_ids` are the (process, supply, sample) of every static pair that enters a statistic: one without sentinel
    readings in both phases was never checked, so the DC verdict is not established."""
    a, b = dc["a"], dc["b"]
    shared = sorted(set(a) & set(b))
    bad, worst = [], 0.0
    for k in shared:
        d = max(_dv(a[k]["sent"][t], b[k]["sent"][t]) for t in m.TEMPS)
        worst = max(worst, d)
        want = base_seed + k[2]
        if d > SENT_TOL_V or not a[k]["rndseed"] == b[k]["rndseed"] == want:
            bad.append(f"{k[0]}_{k[1]:.2f}V mc{k[2]}")
    unchecked = sorted(set(static_ids) - set(shared))
    dc_res = {"n_pairs_checked": len(shared), "max_sentinel_diff_V": worst if shared else None, "mismatches": bad,
              "n_static_pairs_unchecked": len(unchecked), "established": bool(shared) and not bad and not unchecked}
    points = {}
    for (proc, supply, temp), samples in sorted(tran.items()):
        rows, seps = [], []
        t = int(temp)
        for sid, tr in sorted(samples.items()):
            k = (proc, supply, sid)
            if k not in a or k not in b or t not in m.TEMPS:
                continue
            want = base_seed + sid
            da, db = _dv(tr["sent"], a[k]["sent"][t]), _dv(tr["sent"], b[k]["sent"][t])
            others = [_dv(tr["sent"], v["sent"][t]) for kk, v in a.items() if kk[:2] == k[:2] and kk[2] != sid]
            sep = min(others, default=None)
            if sep is not None:
                seps.append(sep)
            rows.append({"sample": sid, "expected_rndseed": want, "rndseed_a": a[k]["rndseed"], "rndseed_b": b[k]["rndseed"],
                         "rndseed_tran": tr["rndseed"], "sentinels_tran_V": list(tr["sent"]),
                         "sentinel_diff_a_V": da, "sentinel_diff_b_V": db, "nearest_other_draw_V": sep,
                         "match": (a[k]["rndseed"] == b[k]["rndseed"] == tr["rndseed"] == want and da <= SENT_TOL_V
                                   and db <= SENT_TOL_V and sep is not None and sep > SENT_TOL_V)})
        points[(proc, supply, temp)] = {"rows": rows, "min_separation_V": min(seps, default=None),
                                        "established": dc_res["established"] and bool(rows) and all(r["match"] for r in rows)}
    return {"tolerance_V": SENT_TOL_V, "dc_phases": dc_res, "points": points}


def matched_comparison(identity, per_corner, resid, tran, headline, static_missing, n_static, n_tran):
    """Static vs clocked on the SAME draws: at each clocked point, the samples whose draw identity is established AND
    that have both a valid static phase pair and a valid transient.  The full-grid static maximum is kept apart."""
    points = {}
    required = [("tt", 3.3, 27.0), ("fs", 2.97, -40.0)]
    if headline:
        pr_, sv_ = headline["worst_sd"]["corner"].split("_")
        required.append((pr_, float(sv_.rstrip("V")), float(headline["worst_sd"]["T"])))
    for key in sorted(set(tran) | set(required)):
        proc, supply, temp = key
        t = int(temp)
        ident = identity["points"].get(key) or {"rows": [], "established": False, "min_separation_V": None}
        r = resid.get((proc, supply)) or {}
        clocked = {row["sample"]: row["resid_in_mV"] for row in tran.get(key, {}).get("rows", []) if row.get("valid")}
        matched = [row["sample"] for row in ident["rows"] if row["match"] and row["sample"] in r.get(t, {}) and row["sample"] in clocked]
        st = stat_mV([r[t][i] for i in matched]) if matched else stat_mV([])
        ck = stat_mV([clocked[i] for i in matched]) if matched else stat_mV([])
        full = ((per_corner.get((proc, supply)) or {}).get("stats") or {}).get(str(t))
        points[f"{proc}_{supply:.2f}V_{temp:g}C"] = {
            "required": key in required, "identity_established": ident["established"], "n_requested": n_tran,
            "n_clocked_valid": len(clocked), "n_static_pairs": len(r.get(t, {})), "n_static_requested": n_static,
            "matched_samples": matched, "n_matched": len(matched), "static": st, "clocked": ck,
            "clocked_minus_static": stat_mV([clocked[i] - r[t][i] for i in matched]),
            "full_static": full, "complete": ident["established"] and len(matched) >= 2 and _fin(st["sd"]) and _fin(ck["sd"])}
    need = [p for p in points.values() if p["required"]]
    verified = identity["dc_phases"]["established"]  # A/B pairing of the static values, measured
    complete = bool(headline) and verified and not static_missing and all(p["complete"] for p in need)
    cands = [(p["clocked"]["sd"], f"clocked, {k}, matched n = {p['n_matched']}") for k, p in points.items() if p["complete"]]
    if headline and verified:  # an unverified static figure stays descriptive: it never governs
        w = headline["worst_sd"]
        cands.append((w["value"], f"static, full grid, {w['corner']} / {w['T']} C, n = {headline['n_at_worst']}"))
    gov = max(cands, default=None)
    return {"points": points, "complete": complete, "dr007_mV": DR007_RESIDUAL_MV,
            "static_full_grid_status": "verified" if verified else "unverified",
            "governing_sd_mV": gov[0] if gov else None, "governing_source": gov[1] if gov else None,
            "exceeds_dr007": gov[0] > DR007_RESIDUAL_MV if gov else None}


def apply_matched_verdict(comparison, matched):
    """The json `comparison` flags, taken from the same draw-aware grade the record's prose states."""
    need = [(k, p) for k, p in matched["points"].items() if p["required"]]
    done = {k for k, p in need if p["complete"]}
    sp = comparison.get("static_worst_point")
    worst = None
    if sp:
        proc, supply, temp = (x.strip() for x in sp.split("/"))
        worst = f"{proc}_{float(supply.split()[0]):.2f}V_{float(temp.split()[0]):g}C"
    return {**comparison, "comparison_complete": matched["complete"],
            "transient_covers_static_worst": worst in done, "transient_covers_tt_nominal": "tt_3.30V_27C" in done}


def submitted_xrt(deck_paths):
    """The bias_core XRT length(s) found in the submitted decks."""
    found = set()
    for p in deck_paths:
        found.update(re.findall(r"(?mi)^XRT\s.*?\bL=([\d.]+)", p.read_text()))
    return sorted(found)


def render_matched(rec):
    c, ident = rec["matched"], rec["draw_identity"]
    d = ident["dc_phases"]
    L = ["## Same-draw identity (measured)", "",
         f"Every request pins `seed_mode: sequential`: sample i runs with `.options seed=` {rec['seed']} + i "
         "at every process/supply corner and in both analysis modes. The seed alone is not the evidence. "
         "Every chop deck carries two isolated mismatch sentinel transistors (diode-connected nfet on an ideal 1 uA, expanded before and after "
         f"the circuit), and their voltages are read back from every fleet sample. Tolerance {ident['tolerance_V'] * 1e6:g} uV.", "",
         f"- DC phase A vs B: {d['n_pairs_checked']} (corner, sample) pairs checked at -40/27/125 C, largest sentinel difference "
         f"{(d['max_sentinel_diff_V'] or 0) * 1e6:.3g} uV, {len(d['mismatches'])} mismatch(es) -> **{'established' if d['established'] else 'NOT established'}**.", "",
         "| clocked point | samples compared | rndseeds | largest sentinel diff vs DC A / B (uV) | nearest OTHER DC draw (mV) | draw identity |",
         "|---|---|---|---|---|---|"]
    for k, p in ident["points"].items():
        rows = p["rows"]
        sds = f"{rows[0]['rndseed_tran']}..{rows[-1]['rndseed_tran']}" if rows else "none"
        da = max((r["sentinel_diff_a_V"] for r in rows), default=float("nan")) * 1e6
        db = max((r["sentinel_diff_b_V"] for r in rows), default=float("nan")) * 1e6
        sep = p["min_separation_V"]
        L.append(f"| {k} | {len(rows)} | {sds} | {da:.3g} / {db:.3g} | {f3(None if sep is None else sep * 1e3)} | "
                 f"**{'established' if p['established'] else 'NOT established'}** |")
    L += ["", "Mapping: DC sample i at a corner index (process/supply) and clocked sample i at its single-corner point both carry rndseed "
          f"{rec['seed']} + i; the corner index does not enter it. Mismatch devices are expanded in deck order: sentinel 0, the circuit instances, "
          "sentinel 1, identically for DC phase A, phase B and the transient (compare the deck snapshots). Every sample's rndseed and both "
          "sentinel readings are in `samples-draws.csv`. The 100 uV tolerance bounds solver noise, not device parameters: two isolated devices "
          "fingerprint the random stream and cannot show that each individual device drew the same value.", "",
          "| point | requests and deck snapshots (under `netlist-snapshots/" + rec["record_id"] + "/`) |", "|---|---|"]
    for k, p in c["points"].items():
        proc, supply, temp = k.split("_")
        tag = tran_tag(proc, float(supply.rstrip("V")), float(temp.rstrip("C")))
        L.append(f"| {k} | DC `phase-a-amp`, `phase-b-amp`, `phase-a-nominal`, `phase-b-nominal` (`.request.json` / `.spice`); "
                 f"clocked `tran-{tag}-amp`, `tran-{tag}-nominal` |")
    L += ["", "## Static vs clocked on the matched samples (input-referred mV)", "",
          f"G = {rec['sensitivity_v_per_v']:g} V/V. Static = two-phase DC average; clocked = cycle average; each vs its own no-mismatch reference.", "",
          "| point | matched / requested clocked | static pairs valid / requested | clocked valid / requested | static mean | static sd | clocked mean | clocked sd | sd of (clocked - static) | full-n static sd at this PVT |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for k, p in c["points"].items():
        full = p["full_static"]
        L.append(f"| {k}{'' if p['required'] else ' (extra)'} | {p['n_matched']} / {p['n_requested']} | {p['n_static_pairs']} / {p['n_static_requested']} | "
                 f"{p['n_clocked_valid']} / {p['n_requested']} | {f3(p['static']['mean'])} | {f3(p['static']['sd'])} | {f3(p['clocked']['mean'])} | "
                 f"{f3(p['clocked']['sd'])} | {f3(p['clocked_minus_static']['sd'])} | {f3(full['sd'] if full else None)} (n = {full['n'] if full else 0}) |")
    n = max((p["n_matched"] for p in c["points"].values()), default=0)
    L += ["", f"Comparison: **{'COMPLETE' if c['complete'] else 'INCOMPLETE'}** (needs tt/3.30 V/27 C, fs/2.97 V/-40 C and the observed static worst "
          "point, each with established draw identity and at least two matched samples, and a static sd at all 15 corners)."]
    if c["governing_sd_mV"] is not None:
        L += [f"Governing measured residual within this coverage: **{f3(c['governing_sd_mV'])} mV** sample sd ({c['governing_source']}), "
              f"which **{'exceeds' if c['exceeds_dr007'] else 'is within'}** DR-007 item 1's {c['dr007_mV']} mV assumption."]
    if c.get("static_full_grid_status") == "unverified":
        L += ["The static figures are **UNVERIFIED** (DC phase A/B pairing not established): they are descriptive only and do not govern."]
    L += ["", f"Limits of the clocked sample: at most {n} matched draws per point, so a clocked sd carries a 95 % chi-square interval of "
          f"{_fmt_sigma_interval(n)} its value; only the listed PVT points are clocked, so the clocked residual is unmeasured elsewhere.", "",
          "## Clock, window and settling", ""]
    tc = m.CHOP_TRAN_DEFAULT
    L += [f"- Clock: period {tc['period_s'] * 1e6:g} us, duty {tc['duty']:.2f} (make-before-break), edges {tc['rise_s'] * 1e6:g} us, swing 0/{m.CHOP_VHI:g} V.",
          f"- Transient: `uic` start, max step {tc['tmax_s'] * 1e6:g} us, stop {tc['tstop_s'] * 1e3:g} ms; settle {tc['settle_s'] * 1e3:g} ms, then "
          f"average and peak-to-peak over {tc['ncycles_avg']} integer cycles.", "",
          "| point | largest change of the average between the two half windows, any sample, input-referred (mV) | nominal (mV) |", "|---|---|---|"]
    for k, v in rec["settling"].items():
        L.append(f"| {k} | {f3(v['worst_sample_mV'], 4)} | {f3(v['nominal_mV'], 4)} |")
    return L + [""]


def settling(tran_raw):
    out = {}
    def half(v):
        if not v or v.get("ptat_avg_h1") is None or v.get("ptat_avg_h2") is None:
            return None
        return 1e3 * abs(v["ptat_avg_h2"] - v["ptat_avg_h1"]) / DR007_SENSITIVITY
    for (proc, supply, temp), d in sorted(tran_raw.items()):
        xs = [half(v) for v in d["amp"]["samples"].values()]
        out[f"{proc}_{supply:.2f}V_{temp:g}C"] = {"worst_sample_mV": max((x for x in xs if x is not None), default=None),
                                                 "nominal_mV": half(d["nominal"]["vals"])}
    return out


def f3(x, nd=3):
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{nd}f}"


def _fmt_sigma_interval(n):
    lo, hi = sigma_interval(n)
    return "unavailable (n < 2) for" if math.isnan(lo) else f"{lo:.3f} to {hi:.3f} times"


def render_md(rec):
    rid = rec["record_id"]
    N = rec["n_per_corner"]
    L = [f"# Record {rid}", "",
         f"- **Record ID**: {rid}",
         *([f"- **Predecessor**: `{rec['supersedes']}` (same experiment and circuit, one required clocked point NOT-RUN; left intact, as is `20261121-111224-58a328f9` on the earlier circuit)",
            f"- **Circuit**: source revision `{rec['git']['sha']}`; `bias_core` XRT `L={', '.join(rec['xrt_l'])}` in every submitted deck"]
           if rec.get("matched") else []),
         f"- **Experiment**: `{SLUG}` -- chopped-amplifier residual input offset of the `{VARIANT}` temp_core deck (issue #{rec.get('issue', 461)}{', part a of #456' if rec.get('issue', 461) == 461 else ''}; measures the DR-007 item 1 assumption)",
         "- **Claim**: NOT a spec claim and no `spec/` or `design/` edit. Measures the residual input-referred offset of a chopped, degenerated-mirror `temp_core` amplifier under local mismatch, against DR-007 item 1's <= 0.05 mV design target (there a sigma assumption). A miss is a valid outcome; DR-007 is not edited.",
         f"- **Variant `{VARIANT}`** (a rewrite of the generated deck only): {m.VARIANT_DESC[VARIANT]}",
         f"- **Method -- static**: per mismatch sample, BOTH chop phases solved as DC temperature sweeps on the same physical draw (phase A/B decks differ only in the four chopper control literals; two klt requests sharing corners/seed/N re-draw the same devices per sample index -- {'`seed_mode: sequential`, verified by the sentinel readings below' if rec.get('seed_mode') else "klt derives the sample seed from the corner index, the property the #105 campaign's per-process-section split already relies on"}). Each phase guard-checked on its own (the #105 guard set); only complete, fully valid pairs averaged; the pair average vs the variant's own phase-averaged nominal at the same PVT; referred to the input through G = dPTAT/dVos = {DR007_SENSITIVITY:g} V/V (DR-007's (R2+R2TRIM)/R1 = {DR007_SENSITIVITY:g}; the chopper adds no device in the R1/R2 path, so the unchopped figure applies to the chopped deck too).",
         f"- **Method -- clocked**: real make-before-break chopping clock ({m.CHOP_TRAN_DEFAULT['period_s'] * 1e3:g} ms period = {1 / m.CHOP_TRAN_DEFAULT['period_s'] / 1e3:g} kHz, {m.CHOP_TRAN_DEFAULT['duty']:.2f} duty overlap so a chopper gate is never floating, {m.CHOP_TRAN_DEFAULT['rise_s'] * 1e6:g} us edges, control swing 0/{m.CHOP_VHI:g} V); settle {m.CHOP_TRAN_DEFAULT['settle_s'] * 1e3:g} ms ({round(m.CHOP_TRAN_DEFAULT['settle_s'] / m.CHOP_TRAN_DEFAULT['period_s'])} cycles), average over {m.CHOP_TRAN_DEFAULT['ncycles_avg']} integer cycles; PTAT/CTAT peak-to-peak ripple reported separately from the input-referred cycle-average residual; the residual is vs the no-mismatch transient at the same PVT, through the same G.",
         f"- **PVT + MC**: static: process tt/ss/ff/sf/fs (`_mm`) x 2.97/3.30/3.63 V = 15 corners, temperature swept -40..125 C in-process, evaluated at -40/27/125 C, `vary: mismatch`, **N = {N} per corner per phase** (200 draws per corner, paired), seed {rec['seed']} (phase A and B share it; {'sample i runs with rndseed seed + i at every corner' if rec.get('seed_mode') else 'process section k uses seed + k'}). Clocked: the small corner set below, **N = {rec['n_tran']}** samples per point.",
         "- **Statistical convention**: the residual is reported as sample mean (a systematic offset stays visible), sample sd (1 sigma -- the quantity DR-007's 0.05 mV assumption is about), 3 sigma and max |.|, input-referred, per corner and temperature.",
         *render_prov_lines(rec),
         f"- **Repo state**: run `{rec['git']['sha']}` (working tree clean at run time); graded at `{rec['graded_at_git']['sha']}` (working tree {'DIRTY' if rec['graded_at_git']['dirty'] else 'clean'})", ""]
    # headline
    L += ["## Headline: residual input-referred offset vs DR-007's 0.05 mV (static, two-phase DC)", ""]
    h = rec["headline_static"]
    if h:
        L += ["| statistic (input-referred mV) | worst corner | temperature | tt / 3.30 V |", "|---|---|---|---|",
              f"| mean (systematic) | {f3(h['worst_mean']['value'])} | {h['worst_mean']['T']} C | {f3(h['tt_mean'])} |",
              f"| **sample sd (1 sigma)** | **{f3(h['worst_sd']['value'])}** | {h['worst_sd']['T']} C | {f3(h['tt_sd'])} |",
              f"| 3 sigma | {f3(h['worst_k3sd']['value'])} | {h['worst_k3sd']['T']} C | {f3(h['tt_k3sd'])} |",
              f"| max abs | {f3(h['worst_max']['value'])} | {h['worst_max']['T']} C | {f3(h['tt_max'])} |", "",
              f"DR-007 item 1's design target is a residual input offset <= {DR007_RESIDUAL_MV} mV (used there as a sigma assumption). "
              f"Measured sample sd, worst corner/temperature ({h['worst_sd']['corner']}, {h['worst_sd']['T']} C): **{f3(h['worst_sd']['value'])} mV** -- "
              + ("WITHIN the assumption." if h['worst_sd']['value'] <= DR007_RESIDUAL_MV
                 else "EXCEEDS the assumption (a valid outcome; DR-007's amplifier projection would need re-derivation).")
              + f" 95 % chi-square interval for sigma at n = {h['n_at_worst']} valid pairs: {_fmt_sigma_interval(h['n_at_worst'])} the sample sd.", ""]
    else:
        L += ["**NOT AVAILABLE**: no corner produced a valid phase pair; no static figure is claimed.", ""]
    # cancellation evidence
    L += ["## Pairing evidence (the same-draw assumption, checked from the data itself)", ""]
    ce = rec["cancellation"]
    legacy = any("sd_a" not in r for r in ce["rows"])  # a committed pre-review record: single-phase-A statistic
    if ce["rows"]:
        if legacy:
            L += ["LEGACY statistic of the record this twin belongs to (superseded in method by later records): paired sd over the single-phase "
                  "sd, worst temperature per corner; it is NOT a same-ids, both-variance comparison.", "",
                  "| corner | single-phase sd (mV) | paired sd (mV) | ratio |", "|---|---|---|---|"]
            for r in ce["rows"]:
                L.append(f"| {r['corner']} | {f3(r['single_sd'])} | {f3(r['paired_sd'])} | {f3(r['ratio'])} |")
        else:
            L += ["On the SAME valid sample ids and the SAME temperature, the paired sd is compared with what independent draws would give from "
                  "BOTH phases' own variances, sqrt(var A + var B) / 2 (ratio ~1 for independent draws, -> 0 for the same draw cancelling). "
                  "Draw identity itself is established from the request/deck/seed mapping before grading (seed, n, corner order and device list "
                  "of every A/B request pair), not inferred from this ratio.", "",
                  "| corner | T (C) | n | sd A (mV) | sd B (mV) | paired sd (mV) | ratio |", "|---|---|---|---|---|---|---|"]
            for r in ce["rows"]:
                L.append(f"| {r['corner']} | {r['T']} | {r['n']} | {f3(r['sd_a'])} | {f3(r['sd_b'])} | {f3(r['paired_sd'])} | {f3(r['ratio'])} |")
        L += ["", f"Worst ratio {f3(ce['worst_ratio'])}. No pass or fail is drawn from this legacy number: it can read below "
                  f"{PAIRING_FACTOR_LIMIT:.3f} for uncorrelated phases, so it says nothing about whether the phases carry the same draw.", ""] if legacy else [
              "", f"Worst measured ratio **{f3(ce['worst_ratio'])}**; cancellation-strength threshold {PAIRING_FACTOR_LIMIT:.3f}: "
              + ("at or above" if ce["worst_ratio"] >= PAIRING_FACTOR_LIMIT else "below")
              + " the threshold (independent phases read ~1). This describes how much of the offset cancels, not whether the phases "
                "carry the same draw: a term shared by both phases that the chopper does not reverse raises it under exact pairing. "
                "Draw identity is the structural request/deck check's verdict, reported separately.", ""]
    else:
        L += ["NOT AVAILABLE (no corner with at least two valid pairs).", ""]
    # per corner
    L += ["## Static residual per corner (input-referred mV, sample sd; each row = worst of -40/27/125 C)", "",
          "| corner | n pairs / total | incomplete pairs | invalid pairs | sd (worst T) | mean (worst T) | max abs |", "|---|---|---|---|---|---|---|"]
    for key in sorted(rec["per_corner"]):
        row = rec["per_corner"][key]
        L.append(f"| {key} | {row['n_pairs']} / {row['n_total']} | {row['n_incomplete']} | {row['n_invalid']} | "
                 f"{f3(row['worst_sd'])} ({row['worst_sd_T']} C) | {f3(row['worst_mean'])} ({row['worst_mean_T']} C) | {f3(row['worst_max'])} |")
    nb = rec["nominal_bad_corners"]
    L += ["", "Corners whose NOMINAL reference failed a guard in either phase (all their pairs excluded): " + (", ".join(nb) or "none") + ".", "",
          ("Per-temperature detail and every pair's validity, averaged readings and residual are in the stored `samples-dc.csv` (not each phase's raw readings)"
           if legacy else "Per-temperature detail, every valid pair and both phases' raw readings (and the paired averages and residuals) are in the stored `samples-dc.csv`")
          + "; the json twin carries the per-corner statistics.",
          "Corners with no valid pair (not graded): " + (", ".join(rec.get("corners_without_pairs") or []) or "none") + ".", ""]
    # controls
    L += ["## Controls", ""]
    for ph in PHASES:
        L.append(m.compare_control_line(f"chop-degen phase-{ph} (DC deck)", rec["none_control"][ph]))
    L += [f"- Phase-pair completeness: {sum(r['n_incomplete'] for r in rec['per_corner'].values())} incomplete pair(s) over all corners "
          "(a sample with only one phase solved is counted invalid, never substituted); "
          f"{sum(r['n_invalid'] for r in rec['per_corner'].values())} pair(s) excluded by operating-point guards.",
          f"- Liveness `amp` (chopper switches + input pair + mirror load live): see the single-phase column of the pairing table -- "
          "the unpaired offset this experiment exists to cancel.", ""]
    # transient
    L += ["## Clocked-transient check (charge injection, clock feedthrough, ripple)", ""]
    tr = rec["transient"]
    if tr:
        L += ["| point | n valid | input-referred cycle-avg residual: mean / sd (mV) | PTAT ripple pp (mV): nominal / worst sample | CTAT ripple pp (mV): nominal / worst sample |", "|---|---|---|---|---|"]
        for pt, r in sorted(tr.items()):
            label = pt if isinstance(pt, str) else f"{pt[0]} / {pt[1]:.2f} V / {pt[2]:g} C"
            L.append(f"| {label} | {r['resid_stats']['n']} | {f3(r['resid_stats']['mean'])} / {f3(r['resid_stats']['sd'])} | "
                     f"{f3(r['nom_ptat_pp_mV'])} / {f3(r['ptat_pp_stats']['max_abs'])} | {f3(r['nom_ctat_pp_mV'])} / {f3(r['ctat_pp_stats']['max_abs'])} |")
        L += [""]
        cmpn = rec["comparison"]
        missing_sd = corners_without_sd(rec["per_corner"])
        if rec.get("matched"):
            L += render_matched(rec)
            cmpn = {}
        if cmpn.get("static_worst_point"):
            L += [f"Observed static worst point: **{cmpn['static_worst_point']}**. "
                  + ("The clocked run covers it (a finite graded clocked sd exists there)." if cmpn.get("transient_covers_static_worst")
                     else "**The clocked run does NOT cover it** (no point with a usable nominal reference and at least two valid mismatch samples there): the clocked residual is not measured at the observed worst point and the larger-of comparison below is incomplete."), ""]
        worst_dc, worst_tran = rec["comparison"]["worst_static_sd_mV"], rec["comparison"]["worst_transient_sd_mV"]
        complete = not missing_sd and cmpn.get("comparison_complete", bool(cmpn.get("transient_covers_static_worst")) and worst_dc is not None and worst_tran is not None)
        if rec.get("matched"):
            pass  # the matched-sample section above states the governing residual
        elif complete:
            bigger = "transient" if worst_tran > worst_dc else "static two-phase DC"
            L += [f"Same statistic and units on both legs (input-referred sample sd vs the no-mismatch reference at the same PVT): "
                  f"static {f3(worst_dc)} mV, transient {f3(worst_tran)} mV -> the reported residual is the larger, the **{bigger}** figure.", ""]
        elif missing_sd:
            L += [f"**Larger-of comparison INCOMPLETE**: observed static maximum {f3(worst_dc)} mV, transient {f3(worst_tran)} mV; no static sd at "
                  f"{', '.join(missing_sd)}, so the grid-wide worst point is open and no winner is selected.", ""]
        else:
            L += [f"**Larger-of comparison INCOMPLETE**: static {f3(worst_dc)} mV, transient {f3(worst_tran)} mV; a required clocked point "
                  "(the static worst point, tt / 3.30 V / 27 C) lacks a finite graded sd, so no winner is selected and the clocked residual is not claimed.", ""]
    else:
        L += ["**NOT AVAILABLE** (no transient point produced usable results); only the static figure is claimed.", ""]
    # fleet / not run
    if rec["not_run_units"]:
        L += [f"**PARTIAL: units NOT-RUN (fleet refusal/timeout): {', '.join(rec['not_run_units'])}.** Nothing was substituted by a local grid.", ""]
    if rec.get("run_history"):
        L += ["## Run history (operator notes for this run)", "", *[f"- {note}" for note in rec["run_history"]], ""]
    # limits
    L += ["## Not measured / limits of this record", "",
          f"- **Sensitivity G**: referred through DR-007's dPTAT/dVos = {DR007_SENSITIVITY:g} V/V ((R2+R2TRIM)/R1), not re-extracted from this deck; the chopper adds no device in the R1/R2 path, but any error in that figure scales every input-referred number here linearly.",
          "- **Same-draw pairing**: the two-phase cancellation assumes klt's per-sample draw is a function of "
          + ("the rndseed" if rec.get("matched") else "(seed, corner index, sample index)") + " and the deck's device list, not of the deck's control-source literals. "
          + ("Measured here by the sentinel readings (see Same-draw identity); they fingerprint the random stream, not each device one by one." if rec.get("matched") else
             "This legacy record has no usable empirical cross-check, and was graded without the request/deck identity check." if legacy else
             "Draw identity is checked from the request/deck/seed mapping before grading (a mismatch refuses the record); the ratio above (paired sd over sqrt(var A + var B)/2, ~1 for independent draws) measures cancellation strength, not draw identity."),
          "- **Switch model**: pass gates are sky130 g5v0d10v5 L=0.5 W=2 nfet+pfet halves; the pfet half is near threshold at the 0.6-0.9 V signal swing (control hi 2.5 V, lo 0 V). Charge injection and clock feedthrough are only as good as the compact model's transient behaviour of those devices; no layout parasitics, no clock wiring capacitance, and the clock is an ideal source, not a real clock generator.",
          "- **Auto-zero alternative not built**: DR-007 allows chop OR auto-zero; only the chopper is measured here.",
          f"- **Clocked coverage**: {sum(_fin(r['resid_stats']['sd']) for r in tr.values())} of {len(tr)} attempted corner point(s) have a graded clocked sd (N = {rec['n_tran']} requested per point); the static figure covers {15 - len(corners_without_sd(rec['per_corner']))} of the 15 grid corners. {'The transient draws are matched to DC draws (see Same-draw identity)' if rec.get('matched') else "The transient's mismatch draws are NOT the DC run's draws (different corner-axis shape)"}; its reference is the no-mismatch transient at the same PVT, the same statistic in the same units.",
          f"- **Statistical resolution**: N = {N} pairs per corner (95 % chi-square interval for sigma: {_fmt_sigma_interval(N)} the sample sd at N = {N}); N = {rec['n_tran']} transient samples per point.",
          "- **Everything the #105 campaign does not measure** (global process MC, systematic/gradient mismatch, trim ladder, readout chain) is unmeasured here too; the ripple reported must be filtered by whatever reads PTAT/CTAT downstream (not this experiment's business).",
          *(["- **klt limitation**: klt reports each sample's rndseed but not the drawn device parameters, so draw identity rests on "
             "the harness's sentinel devices."] if rec.get("matched") else [
          "- **klt capability gaps**: none hit -- the two-phase solve is two ordinary `klt sim` requests differing only in netlist literals, and the clocked check is a `tran` analysis with a PULSE-driven deck and a `monte_carlo` block (the same shape `sim/por-comparator-thresholds/` already submits); no gap to file at 2AMLogic/klayout-tools for this experiment."]),
          ""]
    artifact = (f"per-pair DC samples (`samples-dc.csv`) and transient rows (`samples-tran.csv`) are in the fleet artifact store: manifest `{rec['links']['artifact_manifest']}`, summary `{rec['links']['artifact_summary']}` (check with `klt artifact verify {rec['links']['artifact_manifest']}`)"
                if rec["links"]["artifact_manifest"] else "no staged samples (nothing was graded), so this record has no artifact manifest")
    L += [f"- **Run id**: `{rec['run_id']}` (seed {rec['seed']}, N = {N}/corner/phase) -- #462's all-terms campaign reuses this variant and seed",
          *([f"- **Stored samples**: `samples-draws.csv` (same artifact manifest) holds every sample id's rndseed and sentinel readings per DC phase and clocked point"] if rec.get("matched") else []),
          "- **Related evidence**: DR-007 `spec/decision-records/DR-007-temp-core-accuracy-recommendation.md` (item 1, untouched); baseline record `sim/temp-core-accuracy-mc/records/20261011-165907-69d13ac.md`; mirror rewrite record `sim/temp-core-accuracy-mc/records/20261107-235128-679442ca.md`", ""]
    L += sim_common.record_footer_lines(
        {"supersedes": None, **rec}, f"sim/{SLUG}/run_chop_offset.py",
        links=[f"driver `sim/{SLUG}/run_chop_offset.py`; variant + deck builder `sim/temp-core-accuracy-mc/run_accuracy_mc.py` (`--variant {VARIANT}`, `--phase`); json twin `records/{rec['record_id']}.json`; decks and requests `netlist-snapshots/{rec['record_id']}/`",
               artifact])
    return "\n".join(L)


def render_prov_lines(rec):
    prov = rec["provenance"]
    jobs = ", ".join(f"{u}={j.get('job_id')}" for u, j in sorted(rec["fleet_jobs"].items()) if j.get("job_id"))
    return [f"- **PDK**: {rec['pdk']['variant']} @ open_pdks `{rec['pdk']['installed_commit']}` ({sim_common.pin_state(rec['pdk']['matches_pin'])}) on the host that wrote this record"
            + "; fleet side: " + sim_common.fleet_pdk_sentence(prov, "this record has no evidence on the runner's model library itself", mid_sentence=True),
            f"- **Tools**: {rec['klt']} (client); backend `{rec['backend']}`; fleet engine {prov['fleet_engine']}; fleet jobs: {jobs or 'none usable'}"]


def _fin(x):
    return x is not None and math.isfinite(x)


def missing_units(ents, tran_raw):
    """Every fleet unit with no usable report: `phase/term` for nominal, `phase/term/proc` per missing process
    section of a mismatch term, and transient legs of an expected point that did not report."""
    out = []
    for ph in PHASES:
        for t in TERMS:
            if t == "nominal":
                if ents[ph][t]["report"] is None:
                    out.append(f"{ph}/{t}")
            else:
                out += [f"{ph}/{t}/{pr}" for pr in (ents[ph][t].get("missing_procs") or [])]
                if ents[ph][t]["report"] is None and not ents[ph][t].get("missing_procs"):
                    out.append(f"{ph}/{t}")
    for pt, d in sorted(tran_raw.items()):
        for term in ("nominal", "amp"):
            if d[term].get("report") is None:
                out.append(f"tran/{tran_tag(*pt)}/{term}")
    return out


def corners_without_sd(per_corner):
    """Grid corners with no finite static sd (no usable nominal or fewer than two valid pairs).  `per_corner` is keyed
    by (process, supply) while grading and by "tt_3.30V" in a record."""
    have = {k if isinstance(k, str) else f"{k[0]}_{k[1]:.2f}V" for k, r in per_corner.items() if _fin(r.get("worst_sd"))}
    return sorted(f"{p}_{sv:.2f}V" for p in m.PROCS for sv in m.SUPPLIES if f"{p}_{sv:.2f}V" not in have)


def grade_static(amp_ents, nom_ents):
    """The static (two-phase DC) grade from per-phase `amp` and `nominal` entries ({phase: ent}).

    Partial campaigns are first-class: a corner with no valid pair, a corner with one pair (no sd), or a
    missing tt / 3.30 V corner yields `None` for the statistic it cannot support, never a KeyError or a NaN
    selected as a worst case.  Every worst-case choice is made among FINITE estimates only."""
    pairing = pair_phases(amp_ents, nom_ents)
    resid = residual_mV(pairing)
    per_corner, canc_rows = {}, []
    for key, cs in pairing.items():
        r = resid.get(key)
        row = {"n_total": cs["n_total"], "n_pairs": cs["n_pairs"], "n_incomplete": len(cs["incomplete"]),
               "n_invalid": len(cs["invalid"]),
               "nominal_invalid": {p: v for p, v in cs["nominal_invalid"].items() if v}}
        sts = {t: _stat_from_dict(r[t]) for t in m.TEMPS} if r else {}
        sts = {t: s for t, s in sts.items() if s and s["n"] >= 1}
        fin_sd = {t: s for t, s in sts.items() if _fin(s["sd"])}
        row.update({"worst_sd": None, "worst_sd_T": None, "worst_mean": None, "worst_mean_T": None,
                    "worst_max": None, "worst_max_T": None, "stats": {str(t): s for t, s in sts.items()}})
        if fin_sd:
            ws = max(fin_sd, key=lambda t: fin_sd[t]["sd"])
            row.update({"worst_sd": fin_sd[ws]["sd"], "worst_sd_T": ws})
        if sts:
            wm = max(sts, key=lambda t: abs(sts[t]["mean"]))
            wk = max(sts, key=lambda t: sts[t]["max_abs"])
            row.update({"worst_mean": sts[wm]["mean"], "worst_mean_T": wm,
                        "worst_max": sts[wk]["max_abs"], "worst_max_T": wk})
        per_corner[key] = row
        # cancellation evidence: same valid ids, same temperature, both phase variances
        canc = pair_cancellation(cs)
        canc = {t: c for t, c in canc.items() if _fin(c["ratio"]) and _fin(c["sd_pair"])}
        if canc:
            tw = max(canc, key=lambda t: canc[t]["sd_pair"])  # the temperature of the headline sd
            c = canc[tw]
            canc_rows.append({"corner": f"{key[0]}_{key[1]:.2f}V", "T": tw, "n": c["n"], "sd_a": c["sd_a"], "sd_b": c["sd_b"],
                              "paired_sd": c["sd_pair"], "ratio": c["ratio"]})
    ratios = [c["ratio"] for c in canc_rows]
    cancellation = {"rows": sorted(canc_rows, key=lambda c: c["corner"]), "worst_ratio": max(ratios) if ratios else None}
    headline = None
    keys_sd = [k for k in per_corner if per_corner[k]["worst_sd"] is not None]
    if keys_sd:
        wk_sd = max(keys_sd, key=lambda k: per_corner[k]["worst_sd"])
        keys_mean = [k for k in per_corner if per_corner[k]["worst_mean"] is not None]
        keys_max = [k for k in per_corner if per_corner[k]["worst_max"] is not None]
        wk_mean = max(keys_mean, key=lambda k: abs(per_corner[k]["worst_mean"]))
        wk_max = max(keys_max, key=lambda k: per_corner[k]["worst_max"])

        def tt_stat(f):
            s = (per_corner.get(("tt", 3.3)) or {}).get("stats", {}).get("27")
            v = s[f] if s else None
            return v if _fin(v) else None
        lab = lambda k: f"{k[0]}_{k[1]:.2f}V"  # noqa: E731
        tt_sd = tt_stat("sd")
        headline = {"worst_sd": {"corner": lab(wk_sd), "value": per_corner[wk_sd]["worst_sd"], "T": per_corner[wk_sd]["worst_sd_T"]},
                    "worst_mean": {"corner": lab(wk_mean), "value": per_corner[wk_mean]["worst_mean"], "T": per_corner[wk_mean]["worst_mean_T"]},
                    "worst_k3sd": {"corner": lab(wk_sd), "value": 3 * per_corner[wk_sd]["worst_sd"], "T": per_corner[wk_sd]["worst_sd_T"]},
                    "worst_max": {"corner": lab(wk_max), "value": per_corner[wk_max]["worst_max"], "T": per_corner[wk_max]["worst_max_T"]},
                    "tt_sd": tt_sd, "tt_mean": tt_stat("mean"), "tt_k3sd": 3 * tt_sd if tt_sd is not None else None,
                    "tt_max": tt_stat("max_abs"), "n_at_worst": per_corner[wk_sd]["n_pairs"]}
    nominal_bad = sorted({f"{k[0]}_{k[1]:.2f}V" for k, r in per_corner.items() if r["nominal_invalid"]})
    present = {k for k, r in per_corner.items() if r["n_pairs"]}
    missing = sorted(f"{p}_{sv:.2f}V" for p in m.PROCS for sv in m.SUPPLIES if (p, sv) not in present)
    return {"pairing": pairing, "resid": resid, "per_corner": per_corner,
            "corners_without_sd": corners_without_sd(per_corner), "cancellation": cancellation,
            "headline": headline, "nominal_bad": nominal_bad, "corners_without_pairs": missing}


def compare_static_transient(headline, tran, static_missing):
    """Static-vs-clocked comparison at the two points #461 requires: the observed worst static point and tt / 3.30 V / 27 C.

    A point is COVERED only when its graded clocked residual sd is finite (nominal reference usable AND at least two
    valid mismatch samples); a report that merely exists, or one valid sample, does not cover it.  The comparison is
    `complete` only when every grid corner has a finite static sd (`static_missing` empty: otherwise the observed
    worst point need not be the grid's), both required clocked points are covered and the static worst sd is finite;
    the larger-of winner is selected only then."""
    sp = None
    if headline:
        wc = headline["worst_sd"]
        sp = {"corner": wc["corner"], "T": wc["T"]}

    def sd_at(key):
        r = tran.get(key)
        sd = r["resid_stats"]["sd"] if r else None
        return sd if _fin(sd) else None
    worst_sd_tran = None
    if sp:
        pr_, sv_ = sp["corner"].split("_")
        key = next((k for k in tran if (k[0], round(k[1], 2), float(k[2])) == (pr_, round(float(sv_.rstrip("V")), 2), float(sp["T"]))), None)
        worst_sd_tran = sd_at(key) if key is not None else None
    tt_key = next((k for k in tran if (k[0], round(k[1], 2), float(k[2])) == ("tt", 3.3, 27.0)), None)
    tt_sd_tran = sd_at(tt_key) if tt_key is not None else None
    covered = worst_sd_tran is not None
    worst_dc = headline["worst_sd"]["value"] if headline else None
    complete = bool(sp) and not static_missing and covered and tt_sd_tran is not None and _fin(worst_dc)
    return {"static_worst_point": f"{sp['corner'].replace('_', ' / ').replace('V', ' V')} / {sp['T']} C" if sp else None,
            "transient_covers_static_worst": covered,
            "transient_covers_tt_nominal": tt_sd_tran is not None,
            "comparison_complete": complete,
            "static_missing_corners": list(static_missing),
            "worst_static_sd_mV": worst_dc,
            "worst_transient_sd_mV": max((r["resid_stats"]["sd"] for r in tran.values() if _fin(r["resid_stats"]["sd"])), default=None),
            "static_worst_point_transient_sd_mV": worst_sd_tran, "tt_transient_sd_mV": tt_sd_tran}


def cmd_record(args):
    evidence_store.preflight_or_exit()
    run_dir = BUILD / args.run_id
    meta = json.loads((run_dir / "run.json").read_text())
    last = meta.get("resumes", [None])[-1] or meta
    git = last["git"]
    if git.get("dirty") and not args.allow_dirty:
        sys.exit("the run was made from a DIRTY tree: this record would not be provenance-clean")
    grade_git = cr.git_state()
    if grade_git.get("dirty") and not args.allow_dirty:
        sys.exit("the grading tree is DIRTY: commit the analysis code first so the record is provenance-clean")
    pdk = cr.resolve_pdk(cr.load_pin())
    now = datetime.now(timezone.utc)
    rid = f"{now:%Y%m%d-%H%M%S}-{git['sha']}"
    rec_dir = SIM_DIR / SLUG
    sim_common.refuse_existing((rec_dir / "records" / f"{rid}.md", rec_dir / "records" / f"{rid}.json",
                                rec_dir / "netlist-snapshots" / rid,
                                evidence_store.stage_dir_for(SLUG, rid), evidence_store.manifest_path(SLUG, rid)))
    ents = load_dc(run_dir)
    # --- grading: phase-paired residual
    g = grade_static({ph: ents[ph]["amp"] for ph in PHASES}, {ph: ents[ph]["nominal"] for ph in PHASES})
    pairing, resid, per_corner, cancellation, headline, nominal_bad = (
        g["pairing"], g["resid"], g["per_corner"], g["cancellation"], g["headline"], g["nominal_bad"])
    # --- controls, transient, provenance
    ctrl = {}
    for ph in PHASES:
        a_none = m.analyse_term(ents[ph]["none"], ents[ph]["nominal"]) if ents[ph]["none"]["report"] and ents[ph]["nominal"]["report"] else None
        ctrl[ph] = m.none_control(a_none) if a_none else None
    tran_raw = load_tran(run_dir)
    tran = tran_residual_mV(tran_raw)
    ident = pair_identity_problems(run_dir)
    if ident:
        sys.exit("refusing to grade: phase A/B requests are not draw-identical (pairing by sample index would mix draws):\n  "
                 + "\n  ".join(ident))
    flat_ents = {f"{ph}/{t}": ents[ph][t] for ph in PHASES for t in TERMS}
    flat_ents.update(tran_provenance_ents(tran_raw))  # the clocked workers are evidence too
    prov = m.observed_provenance(flat_ents, pdk.pin)
    fleet_jobs = {f"{ph}/{t}/{pr or 'all'}": env for ph in PHASES for t in TERMS
                  for pr, env in ((ents[ph][t].get("jobs") or {}).items())}
    for k, e in tran_provenance_ents(tran_raw).items():
        fleet_jobs[k] = e["jobs"]["all"]
    not_run = missing_units(ents, tran_raw)
    # --- stage csvs + snapshots, then store
    snap, cdir = rec_dir / "netlist-snapshots" / rid, evidence_store.stage_dir_for(SLUG, rid)
    (rec_dir / "records").mkdir(exist_ok=True)
    snap.mkdir(parents=True)
    cdir.mkdir(parents=True)
    for ph in PHASES:
        for t in TERMS:
            for pr, d in [(p, dc_dir(run_dir, ph, t, p)) for p in dc_units(run_dir, ph, t)]:
                if (d / "netlist.spice").is_file():
                    tag = t if pr is None else f"{t}.{pr}"
                    (snap / f"phase-{ph}-{tag}.spice").write_text(sim_common.scrub((d / "netlist.spice").read_text(), run_dir, REPO_ROOT))
                    (snap / f"phase-{ph}-{tag}.request.json").write_text(sim_common.scrub((d / "request.json").read_text(), run_dir, REPO_ROOT))
    if (run_dir / "tran").is_dir():
        for d in sorted((run_dir / "tran").iterdir()):
            for t in ("nominal", "amp"):
                if (d / t / "netlist.spice").is_file():
                    (snap / f"tran-{d.name}-{t}.spice").write_text(sim_common.scrub((d / t / "netlist.spice").read_text(), run_dir, REPO_ROOT))
                    (snap / f"tran-{d.name}-{t}.request.json").write_text(sim_common.scrub((d / t / "request.json").read_text(), run_dir, REPO_ROOT))
    write_dc_csv(cdir / "samples-dc.csv", pairing, resid)
    write_tran_csv(cdir / "samples-tran.csv", tran)
    dc_draws, tran_draws = load_draws(run_dir)
    write_draws_csv(cdir / "samples-draws.csv", dc_draws, tran_draws)
    static_ids = [(p, sv, sid) for (p, sv), by_t in resid.items() for sid in set().union(*by_t.values())]
    identity = draw_identity(dc_draws, tran_draws, meta.get("seed", DEFAULT_SEED), static_ids)
    matched = matched_comparison(identity, per_corner, resid, tran, headline, g["corners_without_sd"],
                                 meta.get("n", DEFAULT_N), meta.get("n_tran", N_TRAN))
    identity["points"] = {f"{k[0]}_{k[1]:.2f}V_{k[2]:g}C": v for k, v in identity["points"].items()}
    art_manifest, art_summary = evidence_store.store_or_exit(SLUG, rid, cdir)
    sp = None
    if headline:
        wc = headline["worst_sd"]
        sp = {"corner": wc["corner"], "T": wc["T"]}
    comparison = apply_matched_verdict(compare_static_transient(headline, tran, g["corners_without_sd"]), matched)
    rec = {"record_id": rid, "experiment": SLUG, "issue": 865, "supersedes": PREDECESSOR, "seed_mode": meta.get("seed_mode"),
           "matched": matched, "draw_identity": identity, "settling": settling(tran_raw), "xrt_l": submitted_xrt(sorted(snap.glob("*.spice"))), "variant": VARIANT,
           "links": {"record": f"sim/{SLUG}/records/{rid}.md", "json": f"sim/{SLUG}/records/{rid}.json",
                     "driver": f"sim/{SLUG}/run_chop_offset.py", "deck_builder": "sim/temp-core-accuracy-mc/run_accuracy_mc.py",
                     "netlist_snapshots": f"sim/{SLUG}/netlist-snapshots/{rid}/",
                     "artifact_manifest": str(art_manifest.relative_to(REPO_ROOT)),
                     "artifact_summary": str(art_summary.relative_to(REPO_ROOT))},
           "variant_description": m.VARIANT_DESC[VARIANT], "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
           "run_id": args.run_id, "git": git, "graded_at_git": grade_git, "klt": last.get("klt_client"),
           "backend": last.get("klt_sim_backend_env"), "n_per_corner": meta.get("n", DEFAULT_N),
           "seed": meta.get("seed", DEFAULT_SEED), "n_tran": meta.get("n_tran", N_TRAN),
           "sensitivity_v_per_v": DR007_SENSITIVITY, "dr007_residual_mV": DR007_RESIDUAL_MV,
           "headline_static": headline, "cancellation": cancellation,
           "per_corner": {f"{k[0]}_{k[1]:.2f}V": {kk: vv for kk, vv in v.items() if kk != "nominal_invalid"} | {"nominal_invalid": v["nominal_invalid"]}
                          for k, v in per_corner.items()},
           "nominal_bad_corners": nominal_bad, "corners_without_pairs": g["corners_without_pairs"], "pair_identity_problems": ident, "none_control": ctrl, "transient": {f"{p[0]}_{p[1]:.2f}V_{p[2]:g}C": v for p, v in tran.items()},
           "comparison": comparison, "provenance": prov,
           "fleet_jobs": {u: {k: j.get(k) for k in ("job_id", "instance_type", "lifecycle", "state", "elapsed_seconds")} for u, j in fleet_jobs.items()},
           "not_run_units": not_run, "resumes": meta.get("resumes", []), "run_history": args.history_note or [],
           "pdk": {"variant": pdk.variant, "installed_commit": pdk.installed_commit, "matches_pin": pdk.matches_pin, "pin": pdk.pin},
           "author": cr.default_author()}
    md = render_md(rec)  # render BEFORE publishing anything: a renderer failure must not leave a lone json twin
    (rec_dir / "records" / f"{rid}.md").write_text(md + "\n")
    (rec_dir / "records" / f"{rid}.json").write_text(m.dump_twin(rec))  # strict JSON: unavailable stats are null, never NaN
    print(rid)
    return 0


def write_draws_csv(path, dc, tran):
    """Every returned sample's rndseed and sentinel readings, per phase / transient point."""
    lines = ["mode,corner,temp_C,sample,rndseed,sent0_V,sent1_V"]
    for ph in PHASES:
        for (proc, supply, sid), v in sorted(dc[ph].items()):
            lines += [f"dc-{ph},{proc}_{supply:.2f}V,{t},{sid},{v['rndseed']},{v['sent'][t][0]:.9g},{v['sent'][t][1]:.9g}" for t in m.TEMPS]
    for (proc, supply, temp), samples in sorted(tran.items()):
        lines += [f"tran,{proc}_{supply:.2f}V,{temp:g},{sid},{v['rndseed']},{v['sent'][0]:.9g},{v['sent'][1]:.9g}"
                  for sid, v in sorted(samples.items())]
    path.write_text("\n".join(lines) + "\n")


def write_dc_csv(path, pairing, resid):
    """One row per (corner, sample): validity, then per temperature BOTH phases' raw ptat/ctat readings (whatever each
    phase produced, even for an invalid or incomplete pair), the paired averages and the input-referred residual."""
    cols = []
    for t in m.TEMPS:
        g = m.tagT(t)
        cols += [f"a_ptat_{g}", f"a_ctat_{g}", f"b_ptat_{g}", f"b_ctat_{g}", f"ptat_avg_{g}", f"ctat_avg_{g}", f"resid_in_mV_{g}"]
    lines = ["corner,sample,valid,reason," + ",".join(cols)]

    def num(v, k):
        x = (v or {}).get(k)
        return "" if x is None else f"{x:.7g}"
    for key, cs in sorted(pairing.items()):
        r = resid.get(key) or {}
        inv = {i["sample"]: ";".join(f"phase {p}: {'; '.join(w)}" for p, w in i["reasons"].items()) for i in cs["invalid"]}
        sids = sorted(set(cs["pairs"]) | set(cs["incomplete"]) | set(inv), key=lambda s: (s is None, s))
        for smp in sids:
            v = cs["pairs"].get(smp)
            raw = cs["raw"].get(smp) or {}
            if smp in cs["incomplete"]:
                ok, why = 0, "incomplete pair (other phase missing)"
            elif smp in inv:
                ok, why = 0, inv[smp]
            else:
                ok, why = 1, ""
            row = [f"{key[0]}_{key[1]:.2f}V", str(smp), str(ok), why.replace(",", ";")]
            for t in m.TEMPS:
                g = m.tagT(t)
                rv = r.get(t, {}).get(smp)
                row += [num(raw.get("a"), f"ptat_{g}"), num(raw.get("a"), f"ctat_{g}"),
                        num(raw.get("b"), f"ptat_{g}"), num(raw.get("b"), f"ctat_{g}"),
                        num(v, f"ptat_{g}"), num(v, f"ctat_{g}"), "" if rv is None else f"{rv:.6g}"]
            lines.append(",".join(row))
    path.write_text("\n".join(lines) + "\n")


def write_tran_csv(path, tran):
    lines = ["point,sample,valid,resid_in_mV,ptat_pp_mV,ctat_pp_mV,ctat_resid_mV"]
    for pt, r in sorted(tran.items()):
        for row in r["rows"]:
            lines.append(",".join([f"{pt[0]}_{pt[1]:.2f}V_{pt[2]:g}C", str(row["sample"]), str(int(bool(row.get("valid")))),
                                   "" if not row.get("valid") else f"{row['resid_in_mV']:.6g}",
                                   "" if not row.get("valid") else f"{row['ptat_pp_mV']:.6g}",
                                   "" if not row.get("valid") else f"{row['ctat_pp_mV']:.6g}",
                                   "" if not row.get("valid") else f"{row['ctat_resid_mV']:.6g}"]))
    path.write_text("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--run-id")
    r.add_argument("--resume", action="store_true")
    r.add_argument("--stage", choices=["dc", "tran", "both"], default="both")
    r.add_argument("--tran-pt", action="append", default=None, metavar="PROC,SUPPLY,TEMP",
                   help="transient corner point (repeatable); default "
                                                      + " and ".join(f"{p},{s:.2f},{c:g}" for p, s, c in TRAN_PTS_DEFAULT))
    r.add_argument("--term", action="append", choices=TERMS)
    r.add_argument("--n", type=int, default=DEFAULT_N)
    r.add_argument("--n-tran", type=int, default=N_TRAN)
    r.add_argument("--seed", type=int, default=DEFAULT_SEED)
    r.add_argument("--jobs", type=int, default=2)
    r.add_argument("--allow-dirty", action="store_true")
    sim_common.add_capacity_wait_arg(r)
    r.set_defaults(fn=cmd_run)
    p = sub.add_parser("probe")
    p.add_argument("--run-id", required=True)
    p.add_argument("--term", action="append", required=True, choices=TERMS)
    p.add_argument("--mode", choices=["dc", "tran"], default="dc")
    p.add_argument("--phase", choices=PHASES, default="a")
    p.add_argument("--point", default="tt,3.30,27")
    p.add_argument("--n", type=int, default=3)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p.set_defaults(fn=cmd_probe)
    rc = sub.add_parser("record")
    rc.add_argument("--run-id", required=True)
    rc.add_argument("--allow-dirty", action="store_true")
    rc.add_argument("--history-note", action="append", metavar="TEXT",
                    help="what happened in THIS run (refusals, retries, abandoned runs); repeatable, rendered in the record")
    rc.set_defaults(fn=cmd_record)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
