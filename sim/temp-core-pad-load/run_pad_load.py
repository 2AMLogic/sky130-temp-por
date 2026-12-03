#!/usr/bin/env python3
"""temp_core PTAT/CTAT pad-load bench: the cost of the unbuffered pads at the DR-005 loads (issue #598).

DR-005 delivers PTAT and CTAT unbuffered, proposes a 1 GOhm consumer load on PTAT "to be
confirmed or moved by the evidence", and asks for the measured cost of having no buffer at
1 GOhm, 100 MOhm and a small Cload on each pad at one nominal corner.  This bench answers
that with one ``klt sim`` request: temp_core beside bias_core on the shared IBIAS node
(the core connections of sim/temp-core-accuracy-mc/run_accuracy_mc.py), under the supply
ramp of sim/temp-core-startup/testbench/tb_temp_core_startup.sch, with each pad loaded to
VSS by an ideal R and C whose values are the request's ``corners.params`` axis -- one
parameter row per load case, one ngspice unit per row, all under one stimulus.

Every PTAT/CTAT pad-voltage measurement is tagged ``spec_row: "sensor-output"`` and
carries NO limit: DR-005 sets no numeric bound on loading error, so this envelope grades
nothing against the row (#599 owns the graded citation).  The only limited measurements
are the untagged operating-point guards, whose windows are the harness liveness windows
sim/temp-core-startup and sim/temp-core-accuracy-mc already use; a case that fails one has
an unusable operating point and the record says so instead of comparing it.

Execution model (host rules): the whole case list is ONE ``klt sim`` request submitted to
the Spot batch fleet with ``--wait-for-capacity``; this script never launches ngspice over
a grid and never falls back to a local grid when the fleet refuses.  ``--probe CASE`` runs
ONE case locally as a debug check (nothing recorded); ``--dry-run`` prints the request.

    run_pad_load.py --probe ref
    run_pad_load.py --dry-run
    run_pad_load.py --wait-for-capacity 600

Raw outputs go to the fleet artifact store through sim/bin/evidence_store.py; git keeps
the append-only record (``.md`` + ``.json``), the generated deck and request under
``netlist-snapshots/``, and the ``manifests/artifacts/`` manifest + summary pair.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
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
SLUG = "temp-core-pad-load"
MANIFEST = HERE / "experiment.json"
BUILD = REPO_ROOT / "sim" / "build" / SLUG
RECORDS = HERE / "records"
SNAPSHOTS = HERE / "netlist-snapshots"
SPEC_ROW = "sensor-output"
PADS = ("ptat", "ctat")
# the four corners.params names, in request order; each case row zips by index
PARAMS = ("rptat", "cptat", "rctat", "cctat")
# The two `set` lines ride in the netlist's own .control block because the fleet runner
# ignores options.ngspice_init (sim_common.FLEET_NOTE): ngspice prints a `.meas` result to
# six significant digits by default, which is 10 uV at a 1.4 V pad -- too coarse for a
# 1 GOhm loading effect of a few mV.  measureprec governs `.meas` output, numdgt the
# `print`ed scalars of `expr` measurements; neither changes the solver's accuracy.
PREC_CONTROL = ".control\nset numdgt=7\nset measureprec=7\n.endc\n"
# (name, expr, unit, window key in experiment.json operating_point_guards).  The settled
# guards read 100 solver output steps (about 1 ms at the deck's 10 us step) before tstop,
# the convention sim/temp-core-startup's own ptat_settled uses.
GUARDS = (
    ("guard_ptat", "v(ptat)[length(v(ptat))-1]", "V", "ptat_V"),
    ("guard_ctat", "v(ctat)[length(v(ctat))-1]", "V", "ctat_V"),
    ("guard_na", "v(xdut.na)[length(v(xdut.na))-1]", "V", "na_V"),
    ("guard_nb", "v(xdut.nb)[length(v(xdut.nb))-1]", "V", "nb_V"),
    ("guard_na_nb_diff", "abs(guard_na - guard_nb)", "V", "na_nb_abs_diff_V"),
    ("guard_isup", "-i(v1)[length(i(v1))-1]", "A", "isup_A"),
    ("guard_bias_ok", "v(bias_ok)[length(v(bias_ok))-1]", "V", "bias_ok_V"),
    ("guard_ptat_settled", "abs(guard_ptat - v(ptat)[length(v(ptat))-101])", "V", "settled_V"),
    ("guard_ctat_settled", "abs(guard_ctat - v(ctat)[length(v(ctat))-101])", "V", "settled_V"),
)
GUARD_NAMES = tuple(name for name, *_ in GUARDS)
SAVE_VECTORS = ["v(ptat)", "v(ctat)", "v(vdd)", "i(v1)", "v(ibias)", "v(bias_ok)", "v(xdut.na)", "v(xdut.nb)"]
# a pad counts as settled onto the reference transient once |dV| stays below this
SETTLED_BAND_V = 1e-3
# the case that loads each pad resistively on its own, from which that pad's source
# resistance is derived (the 100 MOhm row: the larger effect, so the better signal)
SOURCE_CASE = {"ptat": "ptat_100m", "ctat": "ctat_100m"}
SOURCE_KEY = {"ptat": "rs_ptat_ohm", "ctat": "riso_ctat_ohm"}


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text())


def time_tag(t_s: float) -> str:
    """Sample-time tag in a `.meas ... AT=` spelling and a measurement name: 100u, 1m, 10m."""
    return f"{round(t_s * 1e3)}m" if t_s >= 1e-3 else f"{round(t_s * 1e6)}u"


def case_params(case: dict) -> dict:
    return {"rptat": case["r_ptat_ohm"], "cptat": case["c_ptat_f"], "rctat": case["r_ctat_ohm"], "cctat": case["c_ctat_f"]}


def loads_of(case: dict) -> dict:
    return {pad: {"r_ohm": case[f"r_{pad}_ohm"], "c_f": case[f"c_{pad}_f"]} for pad in PADS}


def build_deck(man: dict) -> str:
    """The bench: the committed bias_core and temp_core exports (`.end` dropped) beside the
    startup testbench's PWL supply, with the four pad loads as ideal elements reading the
    top-level `.param` defaults that `corners.params` overrides per case."""
    stim = man["stimulus"]
    op = man["operating_point"]
    body = [sim_common.drop_end((REPO_ROOT / "design" / "netlist" / f"{n}.spice").read_text()) for n in ("bias_core", "temp_core")]
    return "\n".join([
        f"* {SLUG} bench -- generated by sim/{SLUG}/run_pad_load.py, do not edit",
        "* bias_core + temp_core as in sim/temp-core-accuracy-mc (IBIAS shared, EN tied to VDD);",
        "* supply ramp from sim/temp-core-startup/testbench/tb_temp_core_startup.sch; each pad",
        "* loaded to VSS by an ideal R and C.  .lib and .temp come from the klt corner; the load",
        "* values come from the request's corners.params rows (alterparam + reset before the run).",
        sim_common.NOMODCHECK_CONTROL.rstrip(),
        PREC_CONTROL.rstrip(),
        ".options wnflag=1 method=gear trtol=50",
        f".param vsup={op['supply_v']:g} tramp={stim['tramp_s']:g} tstop={stim['tstop_s']:g}",
        ".param rptat=1e12 cptat=0 rctat=1e12 cctat=0",
        "V1 VDD 0 PWL(0 0 'tramp' 'vsup' 'tstop' 'vsup')",
        "XBIAS VDD 0 IBIAS VREF BIAS_OK bias_core",
        "XDUT VDD 0 IBIAS VDD PTAT CTAT temp_core",
        "RPTAT PTAT 0 {rptat}",
        "CPTAT PTAT 0 {cptat}",
        "RCTAT CTAT 0 {rctat}",
        "CCTAT CTAT 0 {cctat}",
        *body,
        ".end",
        "",
    ])


def measurements(man: dict) -> list[dict]:
    """The pad voltages at every sample time (tagged, unlimited) then the guards (limited, untagged)."""
    ms = []
    for t_s in man["sample_times_s"]:
        tag = time_tag(t_s)
        for pad in PADS:
            ms.append({"name": f"{pad}_{tag}", "spice": f".meas tran {pad}_{tag} FIND v({pad}) AT={tag}",
                       "unit": "V", "spec_row": SPEC_ROW})
    win = man["operating_point_guards"]
    for name, expr, unit, key in GUARDS:
        lo, hi = win[key]
        ms.append({"name": name, "expr": expr, "unit": unit, "limits": {"min": lo, "max": hi}})
    return ms


def build_request(man: dict, backend: str, cases: list[dict], capacity_wait_s: float, timeout_s: int) -> dict:
    stim = man["stimulus"]
    op = man["operating_point"]
    _, tstep, tstop, _ = f"tran {stim['analysis_args']}".split()
    req = sim_common.base_request(
        "netlist.spice", backend,
        {"process": [op["process"]], "temperature_c": [op["temperature_c"]],
         "params": {p: [case_params(c)[p] for c in cases] for p in PARAMS}},
        {"kind": "tran", "args": f"{tstep} {tstop} uic"},
        measurements(man), timeout_s, capacity_wait_s=capacity_wait_s, waveforms=True)
    req["options"]["save_vectors"] = SAVE_VECTORS
    return req


# ---------------------------------------------------------------------------------------------
# grading
# ---------------------------------------------------------------------------------------------


def case_for_corner(corner: dict, cases: list[dict]) -> dict | None:
    """The case whose load row a klt corner echoes back under `params` (None when it echoes none)."""
    got = corner.get("params") or {}
    for c in cases:
        want = case_params(c)
        if set(got) == set(want) and all(abs(float(got[k]) - float(want[k])) <= 1e-12 * max(1.0, abs(float(want[k]))) for k in want):
            return c
    return None


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def parse_corner(corner: dict, case: dict, man: dict) -> dict:
    """One case's result off its klt corner: the pad voltages, the guard outcomes and whether the
    operating point is usable.  A value klt did not extract is kept as None and marks the case
    unusable with klt's own diagnostics -- never dropped and never read as a number."""
    vals = {m["name"]: m for m in corner.get("measurements") or []}
    diag = [f"{d.get('severity')}/{d.get('code')}: {d.get('message')}" for d in corner.get("diagnostics") or []]
    res = {"id": case["id"], "loads": loads_of(case), "corner_id": corner.get("corner_id"), "klt_status": corner.get("status"),
           "runtime_s": corner.get("runtime_s"), "diagnostics": diag,
           "v": {pad: {time_tag(t): _f(vals.get(f"{pad}_{time_tag(t)}", {}).get("value")) for t in man["sample_times_s"]} for pad in PADS},
           "guards": {name: {"value": _f(vals.get(name, {}).get("value")), "status": vals.get(name, {}).get("status")} for name in GUARD_NAMES}}
    bad = [f"klt corner status {corner.get('status')}"] if corner.get("status") == "error" else []
    bad += [f"{pad}_{time_tag(t)} not extracted" for pad in PADS for t in man["sample_times_s"] if res["v"][pad][time_tag(t)] is None]
    bad += [f"{name} guard {g['status']} (value {g['value']})" for name, g in res["guards"].items() if g["status"] != "pass"]
    res["op_usable"] = not bad
    res["unusable_reasons"] = bad
    return res


def missing_case(case: dict, man: dict) -> dict:
    return {"id": case["id"], "loads": loads_of(case), "corner_id": None, "klt_status": "missing", "runtime_s": None, "diagnostics": [],
            "v": {pad: {time_tag(t): None for t in man["sample_times_s"]} for pad in PADS},
            "guards": {name: {"value": None, "status": None} for name in GUARD_NAMES},
            "op_usable": False, "unusable_reasons": ["no corner in the report for this case"]}


def first_settled_sample(dv: list, times: list) -> float | None:
    """The first sample after the last one outside the band (None when never inside it)."""
    last_outside = max((i for i, d in enumerate(dv) if d is None or abs(d) >= SETTLED_BAND_V), default=-1)
    return times[last_outside + 1] if last_outside + 1 < len(dv) else None


def compare(results: list[dict], man: dict) -> dict:
    """Signed changes of every case against the reference case at the same operating point.

    At a fixed temperature the PTAT fractional change is (V_loaded - V_ref) / V_ref at the
    same sample time; CTAT's is reported as a voltage change and as the same fraction.  The
    settled sample (the last one) is what the resistive comparisons quote.  A resistive load
    R on one pad, the other pad untouched, also yields that pad's source resistance directly:
    Rsource = R * (V_ref / V_loaded - 1).  A pad whose C differs from the reference's gets a
    lag summary whatever the other pad carries.  A case, or the reference, with an unusable
    operating point is compared with nothing -- its entry says why rather than showing a number.
    """
    ref = next((r for r in results if r["id"] == man["reference_case"]), None)
    times = man["sample_times_s"]
    out = {"reference": man["reference_case"], "settled_tag": time_tag(times[-1]), "band_v": SETTLED_BAND_V, "per_case": {}}
    for r in results:
        e: dict = {"op_usable": r["op_usable"], "unusable_reasons": r["unusable_reasons"]}
        out["per_case"][r["id"]] = e
        if r["id"] == man["reference_case"]:
            continue
        if ref is None or not ref["op_usable"] or not r["op_usable"]:
            e["compared"] = False
            e["why"] = ("reference case missing from the report" if ref is None else
                        "reference operating point unusable" if not ref["op_usable"] else
                        "this case's operating point unusable: " + "; ".join(r["unusable_reasons"]))
            continue
        e["compared"] = True
        for pad in PADS:
            e[pad] = {}
            for t in times:
                tag = time_tag(t)
                vr, v = ref["v"][pad][tag], r["v"][pad][tag]
                dv = None if (vr is None or v is None) else v - vr
                e[pad][tag] = {"v_ref": vr, "v": v, "dv": dv, "frac": None if (dv is None or not vr) else dv / vr}
            other = [p for p in PADS if p != pad][0]
            rload, rref = r["loads"][pad]["r_ohm"], ref["loads"][pad]["r_ohm"]
            v, vr = e[pad][out["settled_tag"]]["v"], e[pad][out["settled_tag"]]["v_ref"]
            isolated = r["loads"][other] == ref["loads"][other] and r["loads"][pad]["c_f"] == ref["loads"][pad]["c_f"]
            if isolated and rload != rref and v and v != vr:
                e[SOURCE_KEY[pad]] = rload * (vr / v - 1.0)
            if r["loads"][pad]["c_f"] != ref["loads"][pad]["c_f"]:
                dv = [e[pad][time_tag(t)]["dv"] for t in times]
                e[f"cap_{pad}"] = {"c_f": r["loads"][pad]["c_f"], "max_abs_dv_v": max((abs(d) for d in dv if d is not None), default=None),
                                   "first_settled_sample_s": first_settled_sample(dv, times)}
    return out


def source_resistance(cmp: dict, pad: str) -> float | None:
    """The pad's derived source resistance, from the case that loads that pad alone."""
    return cmp["per_case"].get(SOURCE_CASE[pad], {}).get(SOURCE_KEY[pad])


def verdict(results: list[dict], cmp: dict, man: dict) -> str:
    op = man["operating_point"]
    bad = [r["id"] for r in results if not r["op_usable"]]
    s = (f"INFORMATIONAL: DR-005 (b.3) cost-of-no-buffer sweep at {op['process']} / {op['temperature_c']} C / {op['supply_v']} V. "
         "No limit is graded (DR-005 sets none; #599 owns the graded citation). "
         f"Operating point usable in {len(results) - len(bad)} of {len(results)} cases"
         + (f"; unusable: {', '.join(bad)}" if bad else "") + ". ")
    if not cmp["per_case"].get(man["reference_case"], {}).get("op_usable"):
        return s + "The reference case has no usable operating point, so no loading change is reported."
    st = cmp["settled_tag"]
    for r in results:
        e = cmp["per_case"][r["id"]]
        if r["id"] == man["reference_case"]:
            continue
        if not e.get("compared"):
            s += f"`{r['id']}`: not compared ({e['why']}). "
            continue
        s += (f"`{r['id']}`: PTAT dV/V_ref {e['ptat'][st]['frac']:+.3e} ({e['ptat'][st]['dv'] * 1e3:+.3f} mV), "
              f"CTAT dV {e['ctat'][st]['dv'] * 1e3:+.3f} mV at the settled sample. ")
    return s


def observed_provenance(report: dict | None, pin: dict) -> dict:
    """The fleet half of the record's `pdk` block: what the runner that executed the request
    stamped, read by `sim_common.runner_pdk()` and compared with the pin by the shared
    `fleet_pdk_fields()` (one request, so at most one job -- and none at all when the
    report carries no `remote` block, i.e. the request never reached the fleet)."""
    remote = ((report or {}).get("environment") or {}).get("remote")
    return sim_common.fleet_pdk_fields([sim_common.runner_pdk(remote)] if remote else [], pin)


# ---------------------------------------------------------------------------------------------
# record
# ---------------------------------------------------------------------------------------------


def sci(x, nd=3):
    return "n/a" if x is None else f"{x:+.{nd}e}"


def num(x, nd=3):
    return "-" if x is None else f"{x:.{nd}f}"


def ohms(x):
    if x is None:
        return "-"
    for scale, unit in ((1e12, "TOhm"), (1e9, "GOhm"), (1e6, "MOhm"), (1e3, "kOhm")):
        if x >= scale:
            return f"{x / scale:.4g} {unit}"
    return f"{x:.4g} Ohm"


def farads(x):
    return "0 F" if x == 0 else f"{x * 1e12:g} pF"


def render_md(rec: dict) -> str:
    man, cmp, res = rec["experiment_manifest"], rec["comparison"], rec["cases"]
    pdk, tools, op, stim = rec["pdk"], rec["tools"], man["operating_point"], man["stimulus"]
    st = cmp["settled_tag"]
    tags = [time_tag(t) for t in man["sample_times_s"]]
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], SLUG, rec["experiment"]["title"])
    if rec.get("correction_note"):
        L.append(f"- **Record correction**: {rec['correction_note']}")
    L += [f"- **Claim**: {rec['experiment']['claim']}",
          f"- **Netlist provenance**: {rec['experiment']['provenance']} (`{rec['experiment']['provenance_source']}`)",
          f"- **Statistical convention**: {rec['experiment']['statistical_convention']}",
          f"- **Operating point**: {op['process']} / {op['temperature_c']} C / {op['supply_v']} V ({op['note']})",
          f"- **Stimulus**: {stim['kind']}; `{stim['source']}`, tramp = {stim['tramp_s'] * 1e6:g} us, tstop = {stim['tstop_s'] * 1e3:g} ms; `tran {stim['analysis_args']}` ({stim['analysis_note']})",
          f"- **Sample times**: {', '.join(tags)} (the first is the end of the ramp, the last is tstop)",
          f"- **Spec row tag**: `{SPEC_ROW}` on every PTAT/CTAT pad-voltage measurement, none of which carries a limit; "
          "the only limited measurements are the untagged operating-point guards",
          f"- **PDK**: {pdk['variant']} @ open_pdks `{pdk['installed_commit']}` ({sim_common.pin_state(pdk['matches_pin'])}) on the simulation client,"
          f" models `{pdk['lib_file']}`; "
          + sim_common.fleet_pdk_sentence(rec["fleet"], "this record has no evidence on the runner's model library itself", mid_sentence=True),
          f"- **Tools**: {tools['ngspice']}; {tools['xschem']}; {tools['platform']}; klt client `{tools['klt_client']}`; "
          f"fleet runner klt `{tools['fleet_runner_klt']}`, fleet engine `{tools['fleet_ngspice']}`; backend `{rec['backend']}`",
          f"- **Repo state**: `{rec['git']['sha']}` on `{rec['git']['branch']}`"
          + (" (working tree dirty at run time)" if rec["git"]["dirty"] else " (clean working tree)"),
          f"- **Fleet job**: `{rec['batch']['job_id']}` ({rec['batch']['lifecycle']} {rec['batch']['instance_type']}, state {rec['batch']['state']}); "
          f"report status `{rec['batch']['outcome']}`, {rec['batch']['corner_count']} units, capacity wait {rec['batch']['capacity_wait_s']:g} s",
          "", "## Verdict", "", rec["verdict"].rstrip(), "",
          "## Loads and results", "",
          "Every load is an ideal resistor and capacitor from the pad to VSS. The reference is the `ref` case "
          "(1 TOhm / 0 F on both pads) at the same operating point, stimulus and sample time. "
          "PTAT fractional change = (V_loaded - V_ref) / V_ref, signed; CTAT is quoted as a voltage change. "
          "The settled column is the sample at tstop. Rsource is the source resistance a pad presents to its load, "
          "derived from the case that loads that pad alone: Rsource = Rload * (V_ref / V_loaded - 1).", "",
          "| case | PTAT load | CTAT load | V_PTAT settled (V) | V_CTAT settled (V) | PTAT dV/V_ref | PTAT dV (mV) | CTAT dV (mV) | CTAT dV/V_ref | Rsource PTAT | Rsource CTAT | operating point |",
          "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for r in res:
        e = cmp["per_case"][r["id"]]
        lp, lc = r["loads"]["ptat"], r["loads"]["ctat"]
        loads = f"| `{r['id']}` | {ohms(lp['r_ohm'])} / {farads(lp['c_f'])} | {ohms(lc['r_ohm'])} / {farads(lc['c_f'])} "
        volts = f"| {num(r['v']['ptat'][st], 7)} | {num(r['v']['ctat'][st], 7)} "
        state = "usable" if r["op_usable"] else "UNUSABLE"
        if r["id"] == cmp["reference"]:
            L.append(loads + volts + f"| 0 (by definition) | 0 | 0 | 0 | - | - | {state} (reference) |")
        elif e.get("compared"):
            L.append(loads + volts + f"| {sci(e['ptat'][st]['frac'])} | {num(e['ptat'][st]['dv'] * 1e3)} | {num(e['ctat'][st]['dv'] * 1e3)} "
                     f"| {sci(e['ctat'][st]['frac'])} | {ohms(e.get('rs_ptat_ohm')) if 'rs_ptat_ohm' in e else '-'} "
                     f"| {ohms(e.get('riso_ctat_ohm')) if 'riso_ctat_ohm' in e else '-'} | {state} |")
        else:
            L.append(loads + volts + f"| - | - | - | - | - | - | not compared: {e['why']} |")
    L += ["", "## Capacitive loading: transient against the matched C = 0 reference", "",
          f"Signed change against the reference transient at the same sample time, in mV. A capacitor is open at DC, so "
          f"the settled sample shows the load's effect only through the resistance kept beside it; the lag shows in the "
          f"settling window. Rsource * C, with Rsource from the resistive rows above, is the first-order time constant "
          f"quoted for scale. At the first settled sample and every later sample, |dV| is below {cmp['band_v'] * 1e3:g} mV.", ""]
    caps = [(r, pad, cmp["per_case"][r["id"]][f"cap_{pad}"]) for r in res for pad in PADS if f"cap_{pad}" in cmp["per_case"][r["id"]]]
    if caps:
        L += ["| case | pad | C | " + " | ".join(f"dV @ {t}" for t in tags) + " | max abs dV (mV) | first settled sample | Rsource * C (us) |",
              "|---|---|---|" + "---:|" * len(tags) + "---:|---|---:|"]
        for r, pad, c in caps:
            e = cmp["per_case"][r["id"]]
            rs = source_resistance(cmp, pad)
            tau = f"{rs * c['c_f'] * 1e6:.3g}" if rs else "-"
            first = c["first_settled_sample_s"]
            L.append(f"| `{r['id']}` | {pad.upper()} | {farads(c['c_f'])} | " + " | ".join(f"{e[pad][t]['dv'] * 1e3:.6g}" for t in tags)
                     + f" | {num((c['max_abs_dv_v'] or 0) * 1e3)} | {'-' if first is None else f'{first * 1e6:g} us'} | {tau} |")
    else:
        L.append("No capacitive case was compared against the reference.")
    L += ["", "## Operating-point guards", "",
          "Graded by klt on every case at tstop from the windows `sim/temp-core-startup` and `sim/temp-core-accuracy-mc` use: "
          "PTAT and CTAT inside their liveness windows, NA and NB inside the rails plus a volt, the amplifier loop closed "
          "(|V(NA) - V(NB)| under 100 mV), the supply current positive, BIAS_OK high, and both pads settled to within 1 mV "
          "over the last ~1 ms. A case failing any guard has an unusable operating point: it is named above and compared "
          "with nothing. These are harness windows, not spec limits; none carries a spec row.", "",
          "| case | klt status | " + " | ".join(GUARD_NAMES) + " |",
          "|---|---|" + "---|" * len(GUARDS)]
    for r in res:
        cells = []
        for name in GUARD_NAMES:
            g = r["guards"][name]
            cells.append("-" if g["value"] is None else f"{g['value']:.4g} {g['status']}")
        L.append(f"| `{r['id']}` | {r['klt_status']} | " + " | ".join(cells) + " |")
    L += ["", "## Not measured", ""] + [f"- {x}" for x in man["not_measured"]] + [
        "", "## Where the raw output is", "",
        "The raw fleet report, the exact deck each case ran, each ngspice log and each pad waveform are in the "
        "artifact store under the manifest below; the generated bench deck and the request as submitted are committed "
        "under `netlist-snapshots/` (the request is not duplicated into the store). The JSON twin carries every parsed value.", ""]
    L += sim_common.record_footer_lines(rec, f"sim/{SLUG}/run_pad_load.py")
    return "\n".join(L)


# ---------------------------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------------------------


def parse_args(argv):
    p = argparse.ArgumentParser(description=f"{SLUG}: temp_core PTAT/CTAT pad loading at the DR-005 loads (issue #598)")
    p.add_argument("--probe", metavar="CASE", help="run ONE case locally (debug check; nothing recorded)")
    p.add_argument("--allow-dirty", action="store_true", help="submit from a dirty tree (debug; the state is recorded)")
    sim_common.add_common_args(p, timeout_default=1800)
    return p.parse_args(argv)


def run_probe(args, man: dict, pdk) -> int:
    case = next((c for c in man["cases"] if c["id"] == args.probe), None)
    if case is None:
        raise cr.HarnessError(f"no case {args.probe!r}; cases: {', '.join(c['id'] for c in man['cases'])}")
    d = BUILD / "probe" / case["id"]
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    (d / "netlist.spice").write_text(build_deck(man))
    req = build_request(man, "local", [case], 0, args.timeout)
    (d / "request.json").write_text(json.dumps(req, indent=2) + "\n")
    print(f"[probe] local single case {case['id']} (debug only, nothing recorded); PDK {pdk.dir}")
    proc = sim_common.run_local_probe(d)
    try:
        rep = json.loads(proc.stdout)
    except json.JSONDecodeError:
        rep = None
    print(f"[probe] klt exit {proc.returncode}; stderr tail: {(proc.stderr or '').strip()[-400:]}")
    if isinstance(rep, dict):
        for c in rep.get("corners") or []:
            r = parse_corner(c, case, man)
            print(f"{c.get('corner_id')} status={c.get('status')} op_usable={r['op_usable']} {r['unusable_reasons']}")
            for pad in PADS:
                print("  ", pad, r["v"][pad])
            print("   guards", {k: (g["value"], g["status"]) for k, g in r["guards"].items()})
            print("   diagnostics", r["diagnostics"])
            for k, v in (c.get("artifacts") or {}).items():
                print("   artifact", k, v)
    return 0 if proc.returncode == 0 else 1


def main(argv) -> int:
    args = parse_args(argv)
    man = load_manifest()
    if not (args.dry_run or args.probe):
        evidence_store.preflight_or_exit()
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    if not pdk.matches_pin and not args.allow_pdk_mismatch:
        raise cr.HarnessError(cr.pdk_mismatch_message(pdk, pin) + "\n  or re-run with --allow-pdk-mismatch")
    if args.probe:
        return run_probe(args, man, pdk)
    cases = man["cases"]
    deck = build_deck(man)
    if args.dry_run:
        req = build_request(man, "batch", cases, args.wait_for_capacity, args.timeout)
        print(f"{len(cases)} cases, one `klt sim` request ({len(req['measurements'])} measurements: "
              f"{len(req['measurements']) - len(GUARDS)} tagged `{SPEC_ROW}`, {len(GUARDS)} guards):")
        for c in cases:
            print(f"  {c['id']:<12} {case_params(c)}")
        print(json.dumps(req, indent=2))
        print(deck)
        print("(dry run: nothing submitted, nothing written)")
        return 0
    git = cr.git_state()
    sim_common.refuse_unsubmittable(git, args.allow_dirty)
    now = datetime.now(timezone.utc)
    record_id = f"{now:%Y%m%d-%H%M%S}-{git['sha']}"
    run_dir = BUILD / record_id
    stage = evidence_store.stage_dir_for(SLUG, record_id)
    rec_md, rec_json = RECORDS / f"{record_id}.md", RECORDS / f"{record_id}.json"
    snap = SNAPSHOTS / record_id
    sim_common.refuse_existing((rec_md, rec_json, snap, stage, run_dir, evidence_store.manifest_path(SLUG, record_id)))
    req = build_request(man, "batch", cases, args.wait_for_capacity, args.timeout)
    outcome = sim_common.submit_prepared(run_dir, deck, req, f"{SLUG}: {len(cases)} cases -> batch fleet", SLUG)
    report, why = sim_common.load_request_report(run_dir, run_dir, REPO_ROOT)
    if report is None:
        raise cr.HarnessError(f"batch submit produced no gradeable report (klt exit {outcome['exit']}, report status {outcome['status']}): {why}\n"
                              f"  NOT falling back to a local grid.  request: {run_dir / 'request.json'}")
    # grade before anything is stored: a report that cannot be graded leaves no manifest behind
    by_case = {c["id"]: [] for c in cases}
    unattributed = []
    for corner in report.get("corners") or []:
        c = case_for_corner(corner, cases)
        (by_case[c["id"]] if c else unattributed).append(corner)
    results, points, staged = [], [], []
    for case in cases:
        corners = by_case[case["id"]]
        if not corners:
            results.append(missing_case(case, man))
            continue
        r = parse_corner(corners[0], case, man)
        if len(corners) > 1:
            r["unusable_reasons"].append(f"{len(corners)} corners echo this case's parameter row")
            r["op_usable"] = False
        art = corners[0].get("artifacts") or {}
        log_text = Path(art["log"]).read_text() if art.get("log") and Path(art["log"]).is_file() else "(no ngspice log retrieved)"
        r["ngspice"] = sim_common.fleet_ngspice(log_text)
        r["solver"] = sim_common.log_solver(log_text)
        staged.append((case["id"], sim_common.point_log(corners[0], [f"# {SLUG} case {case['id']}: loads {loads_of(case)}"], run_dir, REPO_ROOT), art))
        results.append(r)
        points.append({"ngspice": r["ngspice"]})
    cmp = compare(results, man)
    stage.mkdir(parents=True)
    for cid, text, art in staged:
        (stage / f"{cid}.log").write_text(text)
        wf = art.get("waveform")
        if wf and Path(wf).is_file():
            shutil.copyfile(wf, stage / f"{cid}.waveform.json")
    # the request is committed under netlist-snapshots/, never also staged here: CI's
    # artifact-manifest check rejects a stored object whose bytes are tracked in the same
    # experiment, and the request is the reproducible source a reader needs in-tree
    (stage / "report.json").write_text(sim_common.scrub((run_dir / "report.json").read_text(), run_dir, REPO_ROOT))
    (stage / "klt.stderr").write_text(sim_common.scrub((run_dir / "klt.stderr").read_text(), run_dir, REPO_ROOT))
    art_manifest, art_summary = evidence_store.store_or_exit(SLUG, record_id, stage)
    snap.mkdir(parents=True)
    (snap / "netlist.spice").write_text(deck)
    (snap / "request.json").write_text(json.dumps(req, indent=2) + "\n")
    pdk_d, tools_d = sim_common.record_pdk_tools(pdk, pin, {"klt_client": sim_common.klt_version()}, points=points,
                                                 requests=[(report.get("environment") or {}).get("remote") or {}],
                                                 xschem_note=None)
    fleet = observed_provenance(report, pin)
    pdk_d.update(fleet)
    rec = {
        "record_id": record_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(),
        "supersedes": args.supersedes,
        "experiment": {"slug": SLUG, "title": man["title"], "claim": man["claim"], "provenance": man["provenance"],
                       "provenance_source": man["provenance_source"], "statistical_convention": man["statistical_convention"], "spec_row": SPEC_ROW},
        "experiment_manifest": man,
        "pdk": pdk_d, "tools": tools_d, "fleet": fleet,
        "backend": "batch", "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"),
        "batch": {**sim_common.fleet_job_fields(report), "capacity_wait_s": args.wait_for_capacity,
                  "failed_earlier_attempts": sim_common.attempt_messages(run_dir, run_dir, REPO_ROOT)},
        "git": git, "cases": results, "unattributed_corners": [c.get("corner_id") for c in unattributed], "comparison": cmp,
        "verdict": verdict(results, cmp, man),
        "links": {"experiment": str(MANIFEST.relative_to(REPO_ROOT)), "runner": str(Path(__file__).resolve().relative_to(REPO_ROOT)),
                  "netlist_snapshot": str((snap / "netlist.spice").relative_to(REPO_ROOT)), "request": str((snap / "request.json").relative_to(REPO_ROOT)),
                  "json": str(rec_json.relative_to(REPO_ROOT)), "record": str(rec_md.relative_to(REPO_ROOT)),
                  "artifact_manifest": str(art_manifest.relative_to(REPO_ROOT)), "artifact_summary": str(art_summary.relative_to(REPO_ROOT))},
    }
    RECORDS.mkdir(exist_ok=True)
    rec_json.write_text(json.dumps(rec, indent=2, sort_keys=True, default=str) + "\n")
    rec_md.write_text(render_md(rec))
    for r in results:
        print(f"{r['id']:<12} {r['klt_status']:<7} op_usable={r['op_usable']} ptat={num(r['v']['ptat'][cmp['settled_tag']], 7)} "
              f"ctat={num(r['v']['ctat'][cmp['settled_tag']], 7)} {r['unusable_reasons']}")
    print(f"record: {rec_md.relative_to(REPO_ROOT)}\nverdict: {rec['verdict']}")
    return 0 if all(r["op_usable"] for r in results) else 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except cr.HarnessError as err:
        print(f"run_pad_load: error: {err}", file=sys.stderr)
        sys.exit(1)
