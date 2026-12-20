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
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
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


def build_request(backend, corners=None, timeout=3000, capacity_wait_s=0):
    p, t, v = (corners or (PROCS, TEMPS, SUPPLIES))
    return sim_common.base_request(
        "netlist.spice", backend,
        {"process": p, "supply_v": {"vset": v}, "temperature_c": t},
        {"kind": "tran", "args": f"{STEP:.6g} {TSTOP:.6g} uic"},
        [{"name": "vdd_end", "spice": f".meas tran vdd_end FIND v(vdd) AT={TSTOP:.6g}", "unit": "V"}],
        timeout, capacity_wait_s,
    )


def cmd_run(args):
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    git = cr.git_state()
    sim_common.refuse_unsubmittable(git, args.allow_dirty)
    dut = dut_from_snapshot(args.dut_snapshot) if args.dut_snapshot else None
    run_id, run_dir, now = sim_common.open_run(
        BUILD, args.run_id, git["sha"], reuse="allow" if args.resume else None)
    if args.resume and not dut:  # checked on the resolved run directory: --run-id is optional
        prior = submitted_duts(run_dir)
        if prior and prior != {n: embedded_subckt(subckt_text(n), n) for n in DUTS}:
            raise SystemExit("a resume keeps the run's DUT: the committed netlist changed since this run was submitted; "
                             "pass --dut-snapshot for the original, or start a new run")
    combos = [(s, v) for s in (args.scenario or SCENARIOS) for v in (args.variant or list(VARIANTS))]
    this = {"started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "klt_client": sim_common.klt_version(),
            "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"), "git": git, "combos": combos,
            "dut": dut[1] if dut else None}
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
        res = sim_common.submit_prepared(
            d, build_netlist(s, v, dut), build_request("batch", capacity_wait_s=args.wait_for_capacity),
            f"{name}: 45 points -> batch fleet", name)
        return {"combo": name, **res}

    results = sim_common.fan_out(one, combos, args.jobs)
    cur["submit_results"] = results
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"raw outputs: {run_dir}")
    return 0


def parse_cid(cid):
    p, t, v = cid.split("_")
    return p, int(t[:-1]), float(v[:-1])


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
    for item in args.point:
        scen, variant, cid = item.split(":")
        p, t, v = parse_cid(cid)
        d = run_dir / "probe" / f"{scen}__{variant}__{cid}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "netlist.spice").write_text(build_netlist(scen, variant, dut))
        req = build_request("local", ([p], [t], [v]))
        (d / "request.json").write_text(json.dumps(req, indent=2) + "\n")
        say(f"[probe] local single corner {scen} {variant} {cid}")
        pr = sim_common.run_local_probe(d)
        say(f"[probe] exit {pr.returncode}")
    return 0


def grade_wave(wave, scenario, variant):
    """Same quantities and windows as the experiment.json measurements, read from the saved waveform."""
    import math
    t = wave.get("time", [])
    need = ["v(ptat)", "v(ctat)", "v(xdut.na)", "v(xdut.nb)", "i(bvdd)", "v(bias_ok)"]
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
    return {"status": "pass" if not fails else "fail", "m": m, "fails": fails}


ORIG = {  # the six issue-#86 points: (record file, scenario) and the originally recorded failure (ee63b45, dirty tree)
    "en-high": ("sim/temp-core-startup/records/20260826-053032-ee63b45.json", "temp-core-startup"),
    "en-delayed": ("sim/temp-core-startup-en-delayed/records/20260826-054047-ee63b45.json", "temp-core-startup-en-delayed"),
}


def load_results(run_dir):
    """{combo: {'report': dict|None, 'points': {cid: graded}}} -- graded from the retrieved waveforms."""
    out = {}
    for scen in SCENARIOS:
        for var in VARIANTS:
            combo = f"{scen}__{var}"
            rp = run_dir / combo / "report.json"
            ent = {"scenario": scen, "variant": var, "report": None, "points": {}, "refusal": None}
            if sim_common.report_usable(rp):
                rep = json.loads(rp.read_text())
                ent["report"] = rep
                for c in rep["corners"]:
                    cid = corner_id(c["process"], c["temperature_c"], c["supply_v"]["vset"])
                    art = c.get("artifacts") or {}
                    wave = art.get("waveform")
                    try:
                        if not wave or not Path(wave).is_file():
                            raise OSError(f"no waveform artifact (klt status {c.get('status')}, raw {art.get('raw_bytes')} bytes)")
                        w = sim_common.load_wave(wave)
                        g = grade_wave(w, scen, var)
                    except (ValueError, OSError, KeyError, TypeError) as err:
                        g = {"status": "nonconverged", "reason": f"waveform unreadable: {err}"}
                    g["klt_status"] = c.get("status")
                    g["log"] = art.get("log")
                    g["deck"] = art.get("deck")
                    ent["points"][cid] = g
                # reconcile the returned rows with the declared grid: a requested corner the report omits is
                # ungraded coverage (kept visible with its reason), never silently absent
                for p_, t_, v_ in grid():
                    cid = corner_id(p_, t_, v_)
                    if cid not in ent["points"]:
                        ent["points"][cid] = {"status": "missing", "reason": "corner requested but absent from the returned report",
                                              "klt_status": None, "log": None, "deck": None}
            else:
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
    if "m" not in g:
        return {"status": g["status"], "reason": g.get("reason")}
    return {"status": g["status"], "graded": "; ".join(f"{k}={v!r}" for k, v in g["m"].items())}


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
            "variants": {k: (None if g is None else {"status": g["status"], **({"m": g["m"]} if "m" in g else {"reason": g.get("reason")})})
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
    fleets = [s.get("fleet") for s in summary.values()]
    jv = sim_common.joined_versions
    # `ngspice_engine_version` is the bare engine number ("46"); tag it here so a sweep
    # served by two engines reads as a set of engine tokens, not a list of numbers.
    engines = [{"tag": f"ngspice-{v}"} for s in summary.values() if (v := s.get("ngspice_engine_version"))]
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
            (sim_common.runner_pdk(e["report"]) if (e or {}).get("report") else None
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
    res = load_results(run_dir)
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
    snap.mkdir()
    cdir.mkdir(parents=True)
    for combo, ent in res.items():
        nl = run_dir / combo / "netlist.spice"
        if nl.is_file():
            (snap / f"{combo}.spice").write_text(sim_common.scrub(nl.read_text(), run_dir, REPO_ROOT))
        (cdir / combo).mkdir()
        for cid, g in ent["points"].items():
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

    # ---- per-scenario full-matrix summaries
    summary = {}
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
            "ungraded": {c: {"status": g["status"], "reason": g.get("reason")} for c, g in sorted(unbad.items())},
            "points": {c: graded_point(g) for c, g in sorted(pts.items())},
            "fleet": {k: remote.get(k) for k in ("job_id", "instance_type", "lifecycle", "runner_klt_version", "client_klt_version", "elapsed_seconds")},
            "ngspice_engine_version": ent["report"]["environment"].get("engine_version"),
        }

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
                ungraded_corners.append({"combo": combo, "corner": cid, "status": g["status"], "reason": g.get("reason")})
            elif g["status"] == "fail":
                other = [v for v in VARIANTS if f"{ent['scenario']}__{v}" != combo
                         and res[f"{ent['scenario']}__{v}"]["points"].get(cid, {}).get("status") == "pass"]
                all_fail.append({"combo": combo, "corner": cid, "status": g["status"], "nonphysical": nonphysical(g.get("m")), "passes_in": other})
    sig_all = all(f["nonphysical"] for f in all_fail if f["status"] == "fail")
    n_graded_fail = len(all_fail)
    n_ungraded = len(ungraded_corners)
    # A run whose every unit was refused stages no bytes: record it with null artifact
    # links rather than tripping the store's fail-closed empty-manifest refusal (the
    # convention run_glitch_campaign.py uses for a class with nothing graded).
    staged = any(p.is_file() for p in cdir.rglob("*"))
    art_manifest, art_summary = evidence_store.store_or_exit(SLUG, rid, cdir) if staged else (None, None)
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
        "supersedes": args.supersedes,
        "author": cr.default_author(),
        "dut": dut,
        "links": {"record": f"sim/{SLUG}/records/{rid}.md", "json": f"sim/{SLUG}/records/{rid}.json",
                  "driver": f"sim/{SLUG}/run_solver_sweep.py",
                  "netlist_snapshots": f"sim/{SLUG}/netlist-snapshots/{rid}/",
                  "artifact_manifest": str(art_manifest.relative_to(REPO_ROOT)) if art_manifest else None,
                  "artifact_summary": str(art_summary.relative_to(REPO_ROOT)) if art_summary else None},
    }
    prov = observed_provenance(summary, res, pdk.pin)
    # the runner PDK verdict is computed once and feeds both outputs (the twin's `pdk` block and the `PDK` line)
    rec["pdk"] = {"installed_commit": pdk.installed_commit, "matches_pin": pdk.matches_pin,
                  "pin": pdk.pin,
                  **{k: prov[k] for k in ("fleet_pdk", "fleet_pdk_jobs", "fleet_pdk_reporting", "fleet_matches_pin")},
                  "fleet_ngspice": prov["fleet_ngspice"], "fleet_runner_klt": prov["fleet_runner_klt"],
                  "fleet_instance_type": prov["fleet_instance_type"]}
    (rec_dir / "records" / f"{rid}.json").write_text(json.dumps(rec, indent=2, default=str) + "\n")

    prov_lines = render_provenance_lines(prov, pdk, klt_client, meta["klt_sim_backend_env"])

    L = [f"# Record {rid}", "",
         f"- **Record ID**: {rid}",
         f"- **Experiment**: `{SLUG}` -- solver / ramp-rate discrimination of the six temp_core cold-start FAILs (issue #86)",
         "- **Claim**: NOT a spec claim. Decides, per point, whether each of the six Overall-FAIL points of `sim/temp-core-startup/` and `sim/temp-core-startup-en-delayed/` (record `ee63b45`, dirty tree) is a solver artifact (non-physical branch landing that moves with integration settings) or a real failure, by re-running the FULL 45-point PVT matrix under five solver/ramp variants for each of the two EN scenarios and checking the physicality guards (isup > 0, loop nodes inside the rails +1 V) and the unchanged `experiment.json` windows.",
         netlist_provenance_line(rid, dut),
         *prov_lines,
         f"- **Repo state**: `{git['sha']}` on `{git['branch']}` (working tree {'DIRTY' if git['dirty'] else 'clean'} at run time)"
         + "".join(f"; resumed {r['started_utc']} at `{r['git']['sha']}` (working tree {'DIRTY' if r['git']['dirty'] else 'clean'})" for r in meta.get("resumes", [])),
         f"- **Coverage**: {10 - len(not_run)} of 10 (scenario, variant) combos ran" + (f"; NOT-RUN (no collected result: refused, or launched and not collected): {', '.join(not_run)}. This record is PARTIAL and does not by itself complete issue #86" if not_run else "")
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
                f += "; ungraded: " + ", ".join(f"`{c}`" for c in s["ungraded"])
            L.append(f"| {combo} | {s['n_pass']}/{s['n_points']} PASS | {f} |")
    L += ["", "Fleet jobs (`environment.remote`): " + ", ".join(f"{c}={s['fleet']['job_id']}" for c, s in summary.items() if s["status"] == "ran"), "",
          "## Physical-branch stability (all 45 points, passing variants only)", ""]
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
          "- windows are copied unchanged from the two `experiment.json` files (no relaxation)", "",
          f"- **Timestamp**: {rec['timestamp']}", f"- **Author**: {rec['author']}",
          f"- **Supersedes**: {rec['supersedes'] or '(none)'}"
          + (f" -- re-runs that record's coverage on this host at {10 - len(not_run)} of 10 combos ({'including' if not 'en-high__base' in not_run else 'without'} the EN-high `base` control){supersedes_dut_note(dut)}; the superseded record is untouched and remains the evidence for its own run" if args.supersedes else " -- adds evidence next to `ee63b45`; those records are untouched")]
    (rec_dir / "records" / f"{rid}.md").write_text("\n".join(L) + "\n")
    print(rid)
    return 0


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
    sim_common.add_capacity_wait_arg(r)
    r.set_defaults(fn=cmd_run)
    p = sub.add_parser("probe")
    p.add_argument("--run-id", required=True)
    p.add_argument("point", nargs="+", help="scenario:variant:cornerid")
    p.set_defaults(fn=cmd_probe)
    rc = sub.add_parser("record")
    rc.add_argument("--run-id", required=True)
    rc.add_argument("--supersedes", default=None, help="record id this record replaces (append-only: the old record is untouched)")
    rc.set_defaults(fn=cmd_record)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
