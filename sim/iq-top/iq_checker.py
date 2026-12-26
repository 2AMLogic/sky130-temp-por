#!/usr/bin/env python3
"""Settling / physicality grading of one assembled-Iq transient (issue #107).

Pure functions over a ``{name: samples}`` waveform dict (the shape
``load_wave`` returns for a klt waveform JSON).  Used by run_iq_campaign.py for
every grid point and by its ``selftest`` on synthetic constant / drifting
currents.  Nothing here is a spec limit: every threshold comes from
experiment.json ``measurement`` and is an exploratory measurement definition.

Statuses: ok | non-physical-branch | unsettled | nonconverged.  Structurally or
numerically invalid input (NaN/inf, unequal columns, non-increasing time) is
reported as ``nonconverged`` with ``invalid_input: True`` and a ``reason``; it
can never be graded ``ok``.

States (issue #618): ``por-iq`` is the historical FORCED bench, whose deck holds
RESETn low with a 0 V source and so must carry ``i(vrst)``; ``por-iq-natural``
is natural reset (VDD below the rising threshold, no force source in the deck)
and is graded WITHOUT a force-current vector -- RESETn must simply stay below
50 mV for the whole measurement window.  ``iq-total`` is the released state.
Settling and physicality checks are the same in all three.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import sim_common  # noqa: E402
from sim_common import load_wave, write_wave_fixture  # noqa: E402,F401  (shared hardened loader + fixture writer)

SUBCELLS = {
    "bias_core": "i(v.xdut.vsbias)",
    "por_comparator": "i(v.xdut.vscmp)",
    "por_output_chain": "i(v.xdut.vspor)",
    "temp_core": "i(v.xdut.vstemp)",
}
TOTAL_VEC = "i(bvdd)"  # supply current = -i(BVDD)
ITOT_KEY = "<itot>"  # `grade`'s stats key for the derived total current; no saved vector can be named so
FORCE_VEC = "i(vrst)"  # the forced bench only: current into the RESETn forcing source
POR_RAW_VEC = "v(xdut.por_raw)"  # comparator decision; descriptive in natural reset

FORCED = "por-iq"              # historical bench: VRST holds RESETn low, i(VRST) is required
NATURAL = "por-iq-natural"     # natural reset: no force source in the deck
RELEASED = "iq-total"
RESET_LOW_STATES = (FORCED, NATURAL)
RESET_LOW_MAX_V = 0.05  # RESETn is asserted while its trailing-window maximum is below this
STARTUP_MAX_S = 1e-5  # a waveform whose first sample is later than this (the grid's tmax) holds no startup to date from


def validate_wave(wave: dict) -> str | None:
    """Return a reason string if the waveform is structurally/numerically invalid, else None."""
    t = wave.get("time")
    if not isinstance(t, (list, tuple)):
        return "invalid input: no time vector"
    for name, y in wave.items():
        if not isinstance(y, (list, tuple)) or len(y) != len(t):
            return f"invalid input: column {name} has {len(y) if isinstance(y, (list, tuple)) else 'non-list'} samples, time has {len(t)}"
        for k, x in enumerate(y):
            if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
                return f"invalid input: non-finite or non-numeric sample {x!r} in {name} at index {k}"
    for k in range(len(t) - 1):
        if not t[k + 1] > t[k]:
            return f"invalid input: time not strictly increasing at index {k + 1} ({t[k]!r} -> {t[k + 1]!r})"
    return None


def window(t, y, lo, hi):
    """Samples with lo <= t <= hi (inclusive)."""
    pairs = [(a, b) for a, b in zip(t, y) if lo <= a <= hi]
    return [p[0] for p in pairs], [p[1] for p in pairs]


def tmean(t, y):
    """Time-weighted (trapezoid) mean; the sample grid is non-uniform."""
    if len(t) < 2:
        return y[0] if y else float("nan")
    area = sum((t[i + 1] - t[i]) * (y[i + 1] + y[i]) / 2 for i in range(len(t) - 1))
    return area / (t[-1] - t[0])


def wstats(t, y, w):
    tt, yy = window(t, y, w[0], w[1])
    if len(tt) < 3:
        return None
    return {"mean": tmean(tt, yy), "min": min(yy), "max": max(yy), "n": len(tt), "first_s": tt[0], "last_s": tt[-1], "max_gap_s": max(tt[i + 1] - tt[i] for i in range(len(tt) - 1))}


def is_node(name: str) -> bool:
    return name.startswith("v(") or name == "v(vdd)"


def first_later_excursion(wave, nodes, low, high):
    for k in range(1, len(wave["time"])):
        for name in nodes:
            voltage = wave[name][k]
            if not low <= voltage <= high:
                return {"node": name, "time_s": wave["time"][k], "v": voltage}
    return None


WATCHED = ("v(ptat)", "v(ctat)", "v(resetn)", "v(xdut.bias_ok)", "v(xdut.ibias)", "v(xdut.vref)", POR_RAW_VEC)


def node_exit(wave, name: str, low: float, high: float) -> dict | None:
    """The first sample after the start at which ``name`` lies outside ``[low, high]``, with VDD at that sample."""
    t, y = wave["time"], wave[name]
    rail = wave.get("v(vdd)")
    for k in range(1, len(t)):
        if not low <= y[k] <= high:
            return {"time_s": t[k], "v": y[k], "vdd_v": rail[k] if rail else None}
    return None


def release_time(wave: dict, vref: float) -> float | None:
    """The first sample at which RESETn reaches half of the final supply ``vref``; None when that never happens.

    The level is taken against the final supply, not the instantaneous one: early in the ramp RESETn can sit at
    the rising rail while the block is still in reset.  Only an observed low-to-high transition is dated: a
    waveform that already starts at or above the level did not witness the release.
    """
    rst, t = wave.get("v(resetn)"), wave.get("time", [])
    if not rst or rst[0] >= 0.5 * vref:
        return None
    return next((t[k] for k in range(1, len(t)) if rst[k] >= 0.5 * vref), None)


def raw_window(path: Path, lo: float, hi: float, max_rows: int) -> tuple[dict, int]:
    """The rawfile samples with time in ``[lo, hi]`` and how many the file holds there.

    At most about ``max_rows`` are returned (an even stride beyond that, the last one always kept).  The
    reduced waveform ``grade_raw`` returns holds no promised window before ``prev_window_s``, so a trace
    with an evidence window reads it from the file.
    """
    names, _ = sim_common.raw_header(path)
    nv = len(names)
    rows: list = []
    stride, seen, last = 1, 0, None
    for n, vals in sim_common.iter_raw_batches(path):
        for k in range(n):
            if not lo <= vals[k * nv] <= hi:
                continue
            last = vals[k * nv:(k + 1) * nv]
            if seen % stride == 0:
                rows.append(last)
                if len(rows) > max_rows:
                    rows, stride = rows[::2], stride * 2
            seen += 1
    if last is not None and rows[-1] != last:
        rows.append(last)
    return {name: [r[i] for r in rows] for i, name in enumerate(names)}, seen


def merge_waves(a: dict, b: dict) -> dict:
    """The samples of two reductions of one waveform, in time order, each time once."""
    rows = {t: (w, i) for w in (a, b) for i, t in enumerate(w["time"])}
    order = [rows[t] for t in sorted(rows)]
    return {k: [w[k][i] for w, i in order] for k in a if k in b}


SAMPLING_SLACK = 1.01  # ngspice never steps past tmax; this absorbs only the rounding of the stored times


def startup_observation(wave: dict, cfg: dict, initial_nodes, saved_nodes, final_vdd: float,
                        resolution_s: float | None = None) -> dict:
    """Check the DUT at the measured VDD. VSETN is the independently powered ramp setpoint.

    Besides the first excursion of any saved node (``first_later_excursion``) and the VDD sample beside it
    (``first_later_excursion_vdd_v``), each initialized or watched node reports its own first exit with its
    VDD sample (``first_exits``), and RESETn its release time, so an onset can be compared between two runs by
    supply as well as by time.

    A departure or release is dated only when it was witnessed: nothing is dated from a waveform that starts
    after ``STARTUP_MAX_S``, and a node already outside the bounds at the first sample (``undated_nodes``)
    has no dated departure.  With ``resolution_s`` (the requested maximum timestep) nothing is dated past the
    first interval wider than it either: an
    event there, or an earlier one hidden inside it, has no resolved time (``sampling_gap_s`` names the
    interval when it withheld a date).  When several nodes are outside at that sample,
    ``first_later_excursion["nodes"]`` lists them all, so nodes that depart together are not told apart by column order.
    """
    vdd = wave["v(vdd)"][0] if "v(vdd)" in wave else None
    low, headroom = cfg["measurement"]["non_physical_branch"]["range_v"]
    nodes = [name for name in wave if is_node(name) and name != "v(vsetn)"]
    rail = wave.get("v(vdd)")
    start_violations = None
    if vdd is not None:
        start_violations = {name: wave[name][0] for name in nodes if not low <= wave[name][0] <= vdd + headroom}
    # Check later excursions against the same final-supply bounds used by grade().
    covered = wave["time"][0] <= STARTUP_MAX_S
    undated = sorted(name for name in nodes if not low <= wave[name][0] <= final_vdd + headroom)
    datable = [name for name in nodes if covered and name not in undated]
    t = wave["time"]
    gap = next(([t[k - 1], t[k]] for k in range(1, len(t)) if t[k] - t[k - 1] > resolution_s * SAMPLING_SLACK), None) if resolution_s else None
    resolved = lambda when: gap is None or when < gap[1]
    first = first_later_excursion(wave, datable, low, final_vdd + headroom)
    withheld = False
    if first and not resolved(first["time_s"]):
        first, withheld = None, True
    if first:
        k = t.index(first["time_s"])
        tied = sorted(n for n in datable if not low <= wave[n][k] <= final_vdd + headroom)
        if len(tied) > 1:
            first["nodes"] = tied
    release = release_time(wave, final_vdd) if covered else None
    if release is not None and not resolved(release):
        release, withheld = None, True
    exits = {}
    for name in dict.fromkeys([*initial_nodes, *WATCHED]):
        if name in datable:
            exit_ = node_exit(wave, name, low, final_vdd + headroom)
            if exit_ is None:
                continue
            if resolved(exit_["time_s"]):
                exits[name] = exit_
            else:
                withheld = True
    # ``first_exits`` dates only initialized and watched nodes, so a node's absence from it says nothing by itself:
    # these two lists separate a node that was checked over the waveform and stayed inside from one never observed.
    departed = sorted(name for name in nodes if node_exit(wave, name, low, final_vdd + headroom) is not None)
    return {
        "first_later_excursion": first,
        "first_later_excursion_vdd_v": rail[wave["time"].index(first["time_s"])] if first and rail else None,
        "first_exits": exits,
        "checked_nodes": sorted(nodes),
        "departed_nodes": departed,
        "undated_nodes": undated,
        "resetn_release_s": release,
        "sampling_gap_s": gap if withheld else None,
        "time_s": wave["time"][0],
        "vdd_v": vdd,
        "ramp_setpoint_v": wave["v(vsetn)"][0] if "v(vsetn)" in wave else None,
        "initialized_nodes_v": {n: wave[n][0] for n in initial_nodes if n in wave},
        "missing_nodes": sorted(set(initial_nodes).union(saved_nodes) - wave.keys()),
        "outside_start_rails_v": start_violations,
    }


def onset(wave: dict, vf: float, cfg: dict, trailing_bad: list[str]) -> dict:
    """Where a waveform's non-physical state is first visible, read from the saved node voltages.

    The first stored sample of a transient is the engine's initial solution, taken before any
    integration step.  For this campaign's ramp it is the network at VDD = 0 V, where an unpowered
    passive circuit holds no current and no node outside the rails.  With the same node bounds as
    ``grade``, this reports which saved ``v(...)`` vectors are outside them at that sample and, for
    the vectors outside them in the trailing window (``trailing_bad``), whether each was ever inside
    and, if so, the sample at which it left them for the last time.  ``first_sample_sha256`` covers
    every saved node voltage at the first sample, so two settings can be compared on it.
    Descriptive only: no status depends on it.
    """
    t = wave.get("time", [])
    nodes = sorted(name for name in wave if is_node(name))
    rng = cfg["measurement"]["non_physical_branch"]["range_v"]
    lo, hi = rng[0], vf + rng[1]

    def inside(name, k):
        return lo <= wave[name][k] <= hi

    first = [name for name in nodes if not inside(name, 0)]
    worst = max(first, key=lambda name: abs(wave[name][0])) if first else None
    never, exits = [], []
    for name in trailing_bad:
        k = next((k for k in range(len(t) - 1, -1, -1) if inside(name, k)), None)
        if k is None:
            never.append(name)
        elif k + 1 < len(t):
            exits.append({"node": name, "t_s": t[k + 1], "v": wave[name][k + 1]})
    state = json.dumps([[name, wave[name][0]] for name in nodes], separators=(",", ":"))
    return {
        "first_sample_s": t[0],
        "first_sample_out_of_bounds": first,
        "first_sample_worst": {"node": worst, "v": wave[worst][0]} if worst else None,
        "first_sample_supply_current_a": -wave[TOTAL_VEC][0],
        "first_sample_sha256": hashlib.sha256(state.encode()).hexdigest(),
        "trailing_out_of_bounds": list(trailing_bad),
        "never_inside_bounds": never,
        "first_exit": min(exits, key=lambda e: e["t_s"]) if exits else None,
    }


def sample_index(t: list[float], when: float) -> int:
    try:
        return t.index(when)
    except ValueError:
        raise ValueError(f"cited time {when!r} is not a sample of the waveform") from None


def citations(wave: dict, point: dict) -> tuple[set[str], set[int]]:
    """The nodes and sample indices of ``wave`` that a graded ``point`` cites by name, time and voltage.

    ``onset`` names a node in ``first_sample_out_of_bounds``, ``first_sample_worst``,
    ``trailing_out_of_bounds``, ``never_inside_bounds`` and ``first_exit``; every
    ``nonphysical_reasons`` entry that reports a node is one of ``trailing_out_of_bounds``; and
    ``startup_observation`` names one in ``initial_sample.outside_start_rails_v`` and
    ``initial_sample.first_later_excursion`` (and reads ``ramp_setpoint_v`` from ``v(vsetn)``).
    The indices are the samples of the dated exits (``first_exit.t_s``,
    ``first_later_excursion.time_s``) and of the RESETn release (``resetn_release_s``) with the sample
    before it; the first sample (``first_sample_*``) is index 0.  A trace
    that keeps these columns and samples lets a reader look up every node, time and voltage the
    record cites (issue #821).
    """
    t = wave["time"]
    nodes: set[str] = set()
    idx: set[int] = set()
    onset = point.get("onset") or {}
    for key in ("first_sample_out_of_bounds", "trailing_out_of_bounds", "never_inside_bounds"):
        nodes.update(onset.get(key) or ())
    nodes.update(onset[key]["node"] for key in ("first_sample_worst", "first_exit") if onset.get(key))
    if onset.get("first_exit"):
        idx.add(sample_index(t, onset["first_exit"]["t_s"]))
    start = point.get("initial_sample") or {}
    nodes.update((start.get("outside_start_rails_v") or {}).keys())
    nodes.update(start.get("departed_nodes") or ())
    if start.get("first_later_excursion"):
        nodes.add(start["first_later_excursion"]["node"])
        idx.add(sample_index(t, start["first_later_excursion"]["time_s"]))
    for name, exit_ in (start.get("first_exits") or {}).items():
        nodes.add(name)
        idx.add(sample_index(t, exit_["time_s"]))
    if start.get("resetn_release_s") is not None:  # the crossing and the sample before it, so the time can be checked
        k = sample_index(t, start["resetn_release_s"])
        nodes.add("v(resetn)")
        idx.update((k - 1, k))
    if start.get("ramp_setpoint_v") is not None:
        nodes.add("v(vsetn)")
    return nodes, idx


class WStat:
    """Streaming twin of ``wstats``: the same values, bit for bit, from samples fed in time order in O(1) memory."""

    __slots__ = ("n", "t0", "tp", "yp", "area", "comp", "mn", "mx", "gap")

    def __init__(self):
        self.n, self.t0, self.tp, self.yp, self.area, self.comp, self.mn, self.mx, self.gap = 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0

    def _sum(self, x: float) -> None:
        """One term of the builtin ``sum`` of floats: Neumaier-compensated from CPython 3.12, plain before."""
        if sys.version_info < (3, 12):
            self.area += x
            return
        r = self.area + x
        if not math.isfinite(r):
            self.area = r
            self.comp = 0.0
            return
        self.comp += ((self.area - r) + x) if abs(self.area) >= abs(x) else ((x - r) + self.area)
        self.area = r

    def add(self, t: float, y: float) -> None:
        if self.n == 0:
            self.t0, self.mn, self.mx, self.gap = t, y, y, None
        else:
            self._sum((t - self.tp) * (y + self.yp) / 2)  # `tmean`'s own terms, summed in the same order
            self.mn, self.mx = min(self.mn, y), max(self.mx, y)
            d = t - self.tp
            self.gap = d if self.gap is None else max(self.gap, d)
        self.n, self.tp, self.yp = self.n + 1, t, y

    def result(self) -> dict | None:
        if self.n < 3:
            return None
        area = self.area + self.comp if (sys.version_info >= (3, 12) and self.comp and math.isfinite(self.comp)) else self.area
        return {"mean": area / (self.tp - self.t0), "min": self.mn, "max": self.mx, "n": self.n, "first_s": self.t0, "last_s": self.tp, "max_gap_s": self.gap}


def grade(wave: dict[str, list[float]], state: str, vf: float, cfg: dict, *, stats=None) -> dict:
    """Grade one point's waveform.  Returns a dict with ``status`` and the evidence.

    ``stats``, when given, is ``stats(key, which)`` -> the ``wstats`` result of that vector over the
    trailing (``"tw"``) or previous (``"pw"``) window; ``key`` is the vector's name, ``ITOT_KEY`` for
    the negated total supply current.  ``grade_raw`` passes the statistics it accumulated over the whole
    stream, so ``wave`` need only carry the first points and the last point.
    """
    m = cfg["measurement"]
    bad_input = validate_wave(wave)
    if bad_input:
        return {"status": "nonconverged", "invalid_input": True, "reason": bad_input}
    t = wave.get("time", [])
    # The force-current vector belongs to the forced bench alone; natural reset has no
    # force source, so requiring it there would grade every natural point nonconverged.
    need = [TOTAL_VEC, "v(vdd)", "v(resetn)", *SUBCELLS.values()] + ([FORCE_VEC] if state == FORCED else [])
    missing = [n for n in need if n not in wave]
    if len(t) < 10 or missing:
        return {"status": "nonconverged", "reason": f"waveform missing/short (samples={len(t)}, missing vectors={missing})"}
    if t[-1] < m["trail_window_s"][1] * 0.999:
        return {"status": "nonconverged", "reason": f"simulation ended at {t[-1]:.6g} s, before the trailing window end {m['trail_window_s'][1]} s"}
    tw, pw = m["trail_window_s"], m["prev_window_s"]
    itot = [-x for x in wave[TOTAL_VEC]]
    sub = {k: (v, wave[v]) for k, v in SUBCELLS.items()}
    out: dict = {"status": None, "reasons": []}
    def ws(key, y, which):
        return stats(key, which) if stats is not None else wstats(t, y, tw if which == "tw" else pw)

    s_t, s_p = ws(ITOT_KEY, itot, "tw"), ws(ITOT_KEY, itot, "pw")
    if s_t is None or s_p is None:
        return {"status": "nonconverged", "reason": "too few samples in the settling windows"}
    mean_t = s_t["mean"]
    out["i_total_a"] = mean_t
    out["prev_window_mean_a"] = s_p["mean"]
    out["drift_rel"] = abs(mean_t - s_p["mean"]) / abs(mean_t) if mean_t else float("inf")
    out["pk_pk_rel"] = (s_t["max"] - s_t["min"]) / abs(mean_t) if mean_t else float("inf")
    out["trail_samples"] = s_t["n"]
    out["trail_max_gap_s"] = s_t["max_gap_s"]
    # the widest stretch of either settling window with no sample: at its start, at its end or between two samples
    out["window_uncovered_s"] = max(max(s["first_s"] - w[0], w[1] - s["last_s"], s["max_gap_s"]) for s, w in ((s_t, tw), (s_p, pw)))
    attrib = {}
    for k, (vec, y) in sub.items():
        st = ws(vec, y, "tw")
        attrib[k] = st["mean"] if st else float("nan")
    out["subcell_a"] = attrib
    out["subcell_sum_a"] = sum(attrib.values())
    out["sum_minus_direct_rel"] = (out["subcell_sum_a"] - mean_t) / abs(mean_t) if mean_t else float("inf")
    vdd = ws("v(vdd)", wave["v(vdd)"], "tw")
    rst = ws("v(resetn)", wave["v(resetn)"], "tw")
    out["vdd_trail_v"] = vdd["mean"]
    out["resetn_trail_v"] = rst["mean"]
    out["resetn_trail_max_v"] = rst["max"]
    if state == FORCED:
        f = ws(FORCE_VEC, wave[FORCE_VEC], "tw")
        out["contention_a"] = f["mean"]  # current the DUT pushes into the forcing source
        out["i_total_less_contention_a"] = mean_t - f["mean"]
    if POR_RAW_VEC in wave:  # descriptive: the comparator's own decision over the window
        out["por_raw_trail_max_v"] = ws(POR_RAW_VEC, wave[POR_RAW_VEC], "tw")["max"]
    # ---- physicality (non-physical-branch signature)
    lo, hi = m["non_physical_branch"]["range_v"][0], vf + m["non_physical_branch"]["range_v"][1]
    bad = []
    bad_nodes = []
    for name, y in wave.items():
        if is_node(name):
            st = ws(name, y, "tw")
            if st and (st["min"] < lo or st["max"] > hi):
                bad.append(f"{name} in [{st['min']:.4g}, {st['max']:.4g}] V outside [{lo:.2f}, {hi:.2f}]")
                bad_nodes.append(name)
    if mean_t <= 0:
        bad.append(f"settled total supply current {mean_t:.4g} A <= 0")
    floor = m["non_physical_branch"]["min_subcell_current_a"]
    for k, v in attrib.items():
        if v < floor:
            bad.append(f"sub-cell {k} settled supply current {v:.4g} A < {floor:g}")
    out["nonphysical_reasons"] = bad
    out["onset"] = onset(wave, vf, cfg, bad_nodes)
    # ---- settling / state checks
    s = m["settling"]
    un = []
    if out["drift_rel"] > s["max_window_to_window_drift"]:
        un.append(f"window-to-window drift {out['drift_rel']:.3%} > {s['max_window_to_window_drift']:.0%}")
    if out["pk_pk_rel"] > s["max_trailing_window_pk_pk"]:
        un.append(f"trailing pk-pk {out['pk_pk_rel']:.3%} > {s['max_trailing_window_pk_pk']:.0%}")
    if abs(out["vdd_trail_v"] - vf) > s["vdd_tolerance_v"]:
        un.append(f"VDD {out['vdd_trail_v']:.4f} V not within {s['vdd_tolerance_v']} V of {vf}")
    if state == RELEASED and not out["resetn_trail_v"] > 0.8 * vf:
        un.append(f"RESETn not released (trailing mean {out['resetn_trail_v']:.3f} V <= 0.8*VDD)")
    if state == FORCED and out["resetn_trail_max_v"] > RESET_LOW_MAX_V:
        un.append(f"RESETn not held low (max {out['resetn_trail_max_v']:.3f} V)")
    if state == NATURAL and out["resetn_trail_max_v"] > RESET_LOW_MAX_V:
        # A release inside the measurement window means VDD is not below this corner's
        # rising threshold: the current is not an in-reset current, whatever its value.
        un.append(f"RESETn not asserted in natural reset (trailing max {out['resetn_trail_max_v']:.3f} V > {RESET_LOW_MAX_V:g} V)")
    out["unsettled_reasons"] = un
    out["status"] = "non-physical-branch" if bad else ("unsettled" if un else "ok")
    return out


RAW_HEAD = 10  # first points kept for `grade`: `grade` refuses a waveform under 10 samples, so the reduced one must too
RAW_TRACE_ROWS = 8192  # most window points the reduced trace keeps; the window STATISTICS are exact over every point


def grade_raw(path: Path, state: str, vf: float, cfg: dict, *, reduced: dict | None = None) -> dict:
    """Memory-bounded twin of ``grade(load_wave(json), ...)`` for a rawfile klt refused to convert.

    klt converts ``waveform.raw`` to JSON fully in memory and, over ``options.waveform_max_bytes``,
    skips the conversion and leaves the rawfile in place (issue #679: 15 E12 points).  This grades
    that rawfile by streaming it once: every sample is parsed and validated (finite values,
    strictly increasing time) exactly as ``load_wave`` + ``validate_wave`` would; the first
    ``RAW_HEAD`` points and the last point are kept and graded by ``grade`` itself, with the
    statistics of both settling windows (trapezoid mean, extremes, count, widest gap, of every
    saved vector) accumulated while streaming, bit-identical to ``wstats`` over all the window
    samples; so every status-bearing number is the one the JSON would have given in memory bounded
    by ``RAW_TRACE_ROWS`` whatever the sample distribution.  The reduced trace holds the head, at
    most ``RAW_TRACE_ROWS`` evenly strided points from ``prev_window_s[0]`` on, the last point
    (every window point when there are fewer) and the point at which each saved node voltage that
    ends outside the bounds last left them, whole row included, so the sample ``onset.first_exit``
    dates is in it.  ``onset`` reads the whole timeline, so it is tracked while streaming: per
    saved node voltage, whether it was ever inside the bounds and the row where it last left them.
    The result is ``grade``'s, plus ``graded_from``, ``raw_points``, ``raw_variables``,
    ``raw_bytes`` and ``raw_sha256``; ``reduced``, when a dict is given, receives the reduced
    waveform ``grade`` saw.
    """
    m = cfg["measurement"]
    pw = m["prev_window_s"]
    lo, hi = m["non_physical_branch"]["range_v"][0], vf + m["non_physical_branch"]["range_v"][1]
    names, declared = sim_common.raw_header(path)
    nv = len(names)
    if len(set(names)) != nv:  # the JSON twin merges same-named columns and refuses the ragged result; so does this
        counts: dict[str, int] = {}
        for nm in names:
            counts[nm] = counts.get(nm, 0) + 1
        t_len = counts.get("time", 1) * declared
        why = next((f"invalid input: column {nm} has {c * declared} samples, time has {t_len}" for nm, c in counts.items() if c * declared != t_len),
                   "invalid input: duplicate vector names")
        return {"status": "nonconverged", "invalid_input": True, "reason": why, "graded_from": "rawfile-stream", "raw_points": declared,
                "raw_variables": nv, "raw_bytes": path.stat().st_size, "raw_sha256": None}
    hasher = hashlib.sha256()
    head: list[list[float]] = []
    window: list[list[float]] = []
    stride, seen = 1, 0
    tw = m["trail_window_s"]
    acc_tw = {name: WStat() for name in names[1:]}
    acc_pw = {}
    itot_i = names.index(TOTAL_VEC) if TOTAL_VEC in names else None
    if itot_i is not None:
        acc_tw[ITOT_KEY], acc_pw[ITOT_KEY] = WStat(), WStat()
    first: list[float] | None = None
    last: list[float] | None = None
    prev_t = None
    npts = 0
    bad = None
    node_cols = [i for i, name in enumerate(names) if is_node(name)]
    was_inside = {i: False for i in node_cols}
    exit_row: dict[int, list[float] | None] = {i: None for i in node_cols}
    try:
        for n, vals in sim_common.iter_raw_batches(path, hasher=hasher):
            for k in range(n):
                row = vals[k * nv:(k + 1) * nv]
                t = row[0]
                if prev_t is not None and not t > prev_t:
                    bad = f"invalid input: time not strictly increasing at index {npts} ({prev_t!r} -> {t!r})"
                    break
                prev_t = t
                npts += 1
                last = row
                if first is None:
                    first = row
                for i in node_cols:
                    if lo <= row[i] <= hi:
                        was_inside[i] = True
                        exit_row[i] = None
                    elif was_inside[i] and exit_row[i] is None:
                        exit_row[i] = row
                if tw[0] <= t <= tw[1]:
                    for i in range(1, nv):
                        acc_tw[names[i]].add(t, row[i])
                    if itot_i is not None:
                        acc_tw[ITOT_KEY].add(t, -row[itot_i])
                if itot_i is not None and pw[0] <= t <= pw[1]:
                    acc_pw[ITOT_KEY].add(t, -row[itot_i])
                if npts <= RAW_HEAD:
                    head.append(row)
                elif t >= pw[0]:
                    if seen % stride == 0:
                        window.append(row)
                        if len(window) > RAW_TRACE_ROWS:
                            window, stride = window[::2], stride * 2
                    seen += 1
            if bad:
                break
    except ValueError as e:
        if not str(e).startswith("invalid input:"):
            raise  # a malformed rawfile is unreadable, the class `load_wave` raises for too
        bad = str(e)      # a non-finite sample: `validate_wave`'s own verdict, kept verbatim
    if not bad and npts != declared:  # the JSON would have carried exactly the points the engine wrote
        raise ValueError(f"malformed rawfile: {npts} points read, No. Points declares {declared}")
    prov = {"graded_from": "rawfile-stream", "raw_points": declared, "raw_variables": nv, "raw_bytes": path.stat().st_size,
            "raw_sha256": None if bad else hasher.hexdigest()}
    if bad:
        return {"status": "nonconverged", "invalid_input": True, "reason": bad, **prov}
    rows = {r[0]: r for r in head + window + [r for r in exit_row.values() if r is not None]}
    # The last point is always kept: `grade` reads the end of the timeline from it ("simulation ended at ..."),
    # and the JSON path would have carried it.
    if last is not None:
        rows[last[0]] = last
    ordered = [rows[t] for t in sorted(rows)]
    wave = {name: [r[i] for r in ordered] for i, name in enumerate(names)}
    if reduced is not None:  # the caller may thin this into the record's trace evidence
        reduced.update(wave)
    g = grade(wave, state, vf, cfg, stats=lambda key, which: (acc_tw if which == "tw" else acc_pw)[key].result())
    g.update(prov)
    if str(g.get("reason", "")).startswith("waveform missing/short (samples="):  # quote the file's points, not the reduced waveform's
        g["reason"] = re.sub(r"^waveform missing/short \(samples=\d+", f"waveform missing/short (samples={npts}", g["reason"])
    if "onset" not in g:
        return g

    def inside(v: float) -> bool:
        return lo <= v <= hi

    nodes = sorted(name for name in names if is_node(name))  # `onset`'s own node order
    first_nodes = dict(zip(nodes, (first[names.index(name)] for name in nodes)))
    out_of_bounds = [name for name in nodes if not inside(first_nodes[name])]
    worst = max(out_of_bounds, key=lambda name: abs(first_nodes[name])) if out_of_bounds else None
    trailing = list(g["onset"]["trailing_out_of_bounds"])
    col = {name: names.index(name) for name in trailing}
    exits = [{"node": name, "t_s": exit_row[col[name]][0], "v": exit_row[col[name]][col[name]]}
             for name in trailing if exit_row[col[name]] is not None]
    g["onset"] = {
        "first_sample_s": first[0],
        "first_sample_out_of_bounds": out_of_bounds,
        "first_sample_worst": {"node": worst, "v": first_nodes[worst]} if worst else None,
        "first_sample_supply_current_a": -first[names.index(TOTAL_VEC)],
        "first_sample_sha256": hashlib.sha256(json.dumps([[nm, first_nodes[nm]] for nm in nodes], separators=(",", ":")).encode()).hexdigest(),
        "trailing_out_of_bounds": trailing,
        "never_inside_bounds": [name for name in trailing if not was_inside[col[name]]],
        "first_exit": min(exits, key=lambda e: e["t_s"]) if exits else None,
    }
    return g


# --------------------------------------------------------------------------
# selftest: synthetic constant / drifting currents (no simulation involved)
# --------------------------------------------------------------------------


def synth(state: str, vf: float = 3.3, *, i0=20e-6, drift=0.0, ripple=0.0, released=True, neg=False, tstop=0.03, n=3001, ptat=1.4, release_at=None):
    """Synthetic one-state current.  ``release_at`` (fraction of tstop) makes RESETn rise
    at that instant and stay high -- a natural-reset trace that releases INSIDE the
    measurement window (``release_at=0.87`` is 26.1 ms of a 30 ms run) while the supply
    current stays constant, so only the RESETn check can catch it."""
    t = [tstop * k / (n - 1) for k in range(n)]

    def cur(base):
        sgn = -1.0 if neg else 1.0
        return [sgn * base * (1 + drift * (x / tstop) + ripple * (1 if k % 2 else -1)) for k, x in enumerate(t)]

    fr = {"bias_core": 0.1, "por_comparator": 0.2, "por_output_chain": 0.3, "temp_core": 0.4 if state == RELEASED else 0.0}
    tot = sum(fr.values())
    w = {"time": t, "v(vdd)": [vf] * n, "v(ptat)": [ptat] * n, "v(ctat)": [0.6] * n}
    if release_at is not None:
        w["v(resetn)"] = [(vf if x >= release_at * tstop else 0.0) for x in t]
    else:
        w["v(resetn)"] = [(vf if (state == RELEASED and released) else 0.0)] * n
    w["i(bvdd)"] = [-x for x in cur(i0)]
    for k, v in SUBCELLS.items():
        w[v] = cur(i0 * fr[k] / tot)
    if state == FORCED:
        w["i(vrst)"] = [0.0] * n
    return w


def selftest_cases(cfg: dict):
    """(name, waveform, state, vf, expected_status)"""
    cases = [
        ("settled_constant_por", synth(FORCED), FORCED, 3.3, "ok"),
        ("settled_constant_total", synth(RELEASED), RELEASED, 3.3, "ok"),
        ("drifting_total", synth(RELEASED, drift=0.5), RELEASED, 3.3, "unsettled"),
        ("drifting_por", synth(FORCED, drift=0.5), FORCED, 3.3, "unsettled"),
        ("ripple_5pct_total", synth(RELEASED, ripple=0.05), RELEASED, 3.3, "unsettled"),
        ("not_released_total", synth(RELEASED, released=False), RELEASED, 3.3, "unsettled"),
        ("negative_supply_current", synth(RELEASED, neg=True), RELEASED, 3.3, "non-physical-branch"),
        ("railed_ptat", synth(RELEASED, ptat=5.0), RELEASED, 3.3, "non-physical-branch"),
        # natural reset (issue #618): no force-current vector, RESETn low because VDD is low
        ("settled_constant_por_natural", synth(NATURAL, 2.68), NATURAL, 2.68, "ok"),
        ("released_in_window_por_natural", synth(NATURAL, 2.68, release_at=0.87), NATURAL, 2.68, "unsettled"),
        ("released_before_window_por_natural", synth(NATURAL, 2.68, release_at=0.5), NATURAL, 2.68, "unsettled"),
        ("drifting_por_natural", synth(NATURAL, 2.68, drift=0.5), NATURAL, 2.68, "unsettled"),
        ("negative_supply_current_por_natural", synth(NATURAL, 2.68, neg=True), NATURAL, 2.68, "non-physical-branch"),
        ("railed_ptat_por_natural", synth(NATURAL, 2.68, ptat=5.0), NATURAL, 2.68, "non-physical-branch"),
    ]
    short = synth("iq-total")
    cut = {k: v[:1500] for k, v in short.items()}
    cases.append(("ended_before_trailing_window", cut, "iq-total", 3.3, "nonconverged"))
    # the force-current requirement is specific to the forced bench: it still fails there
    noforce = {k: v for k, v in synth(FORCED).items() if k != FORCE_VEC}
    cases.append(("forced_por_without_force_vector", noforce, FORCED, 3.3, "nonconverged"))
    # and a natural-reset trace that still carries the force vector is graded on its RESETn
    cases.append(("natural_with_force_vector_graded", {**synth(NATURAL, 2.68), FORCE_VEC: [0.0] * 3001}, NATURAL, 2.68, "ok"))
    return cases + invalid_cases()


def _with(w, key, idx, val):
    w = {k: list(v) for k, v in w.items()}
    w[key][idx] = val
    return w


def invalid_cases():
    """Malformed / non-finite waveforms: must never grade ``ok``."""
    nan, inf = float("nan"), float("inf")
    base = synth("iq-total")
    n = len(base["time"])
    c = []
    allnan = {k: list(v) for k, v in base.items()}
    allnan["i(bvdd)"] = [nan] * n
    c.append(("invalid_nan_all_current", allnan, "iq-total", 3.3, "nonconverged"))
    c.append(("invalid_nan_one_current", _with(base, "i(bvdd)", n - 5, nan), "iq-total", 3.3, "nonconverged"))
    c.append(("invalid_inf_current", _with(base, "i(bvdd)", n - 5, inf), "iq-total", 3.3, "nonconverged"))
    c.append(("invalid_nan_voltage", _with(base, "v(vdd)", n - 5, nan), "iq-total", 3.3, "nonconverged"))
    c.append(("invalid_inf_voltage", _with(base, "v(resetn)", n - 5, -inf), "iq-total", 3.3, "nonconverged"))
    c.append(("invalid_nan_time", _with(base, "time", n // 2, nan), "iq-total", 3.3, "nonconverged"))
    c.append(("invalid_inf_time", _with(base, "time", n - 1, inf), "iq-total", 3.3, "nonconverged"))
    short = {k: list(v) for k, v in base.items()}
    short["i(bvdd)"] = short["i(bvdd)"][:-1]
    c.append(("invalid_unequal_columns", short, "iq-total", 3.3, "nonconverged"))
    c.append(("invalid_duplicate_time", _with(base, "time", n // 2, base["time"][n // 2 - 1]), "iq-total", 3.3, "nonconverged"))
    rev = _with(base, "time", n // 2, base["time"][n // 2 - 1] - 1e-6)
    c.append(("invalid_reversed_time", rev, "iq-total", 3.3, "nonconverged"))
    return c


def irregular_wave(state="iq-total"):
    """Valid non-uniform grid (dense then sparse); constant current, so mean is exact."""
    w = synth(state, n=3001)
    keep = sorted(set(list(range(0, 3001, 7)) + list(range(2000, 3001, 1)) + [3000]))
    return {k: [v[i] for i in keep] for k, v in w.items()}


def weighted_wave(cfg: dict, state="iq-total", vf=3.3, i0=20e-6, a=0.012):
    """Non-constant current on a non-uniform grid with an exactly known time-weighted mean.

    Grid: 10 us spacing everywhere, plus 0.5 us spacing in [25.0, 27.5] ms (dense where the
    current ramps).  Current: I0 up to 25.0 ms, a linear ramp to I0*(1+a) at 27.5 ms, then
    constant to 30 ms.  Both breakpoints are grid points and the window edges are hit exactly,
    so the trapezoid integral over the trailing window [25, 30] ms is exact:
        mean = I0 * (1 + a * (0.5*0.5 + 0.5)) = I0 * (1 + 0.75*a).
    The dense ramp samples pull a plain arithmetic mean of the window samples well below that
    (~I0*(1 + 0.53*a)), so the fixture discriminates time weighting from sample averaging.
    Returns (wave, exact_trailing_mean_a, arithmetic_trailing_mean_a).
    """
    tw = cfg["measurement"]["trail_window_s"]
    # integer grid in units of 0.5 us; k / 2e6 is the correctly rounded value, so it equals the
    # float literals 0.025 / 0.0275 / 0.03 used for the window edges exactly
    k0, k1, kend = round(tw[0] * 2e6), round((tw[0] + tw[1]) / 2 * 2e6), round(tw[1] * 2e6)
    ks = sorted(set(range(0, kend + 1, 20)) | set(range(k0, k1 + 1)))
    t = [k / 2e6 for k in ks]
    assert t[0] == 0.0 and tw[0] in t and tw[1] == t[-1]

    def shape(k):
        return 1.0 if k <= k0 else (1.0 + a * (k - k0) / (k1 - k0) if k <= k1 else 1.0 + a)

    n = len(t)
    fr = {"bias_core": 0.1, "por_comparator": 0.2, "por_output_chain": 0.3, "temp_core": 0.4 if state == "iq-total" else 0.0}
    tot = sum(fr.values())
    w = {"time": t, "v(vdd)": [vf] * n, "v(ptat)": [1.4] * n, "v(ctat)": [0.6] * n,
         "v(resetn)": [(vf if state == "iq-total" else 0.0)] * n, "i(bvdd)": [-i0 * shape(k) for k in ks]}
    for name, vec in SUBCELLS.items():
        w[vec] = [i0 * fr[name] / tot * shape(k) for k in ks]
    if state == "por-iq":
        w["i(vrst)"] = [0.0] * n
    exact = i0 * (1 + 0.75 * a)
    _, yy = window(t, [-x for x in w["i(bvdd)"]], tw[0], tw[1])
    return w, exact, sum(yy) / len(yy)


def run_selftest(cfg: dict, fixture_dir: Path | None = None):
    rows = []
    for name, wave, state, vf, want in selftest_cases(cfg):
        g = grade(wave, state, vf, cfg)
        rows.append({"case": name, "state": state, "expected": want, "got": g["status"], "ok": g["status"] == want,
                     "drift_rel": g.get("drift_rel"), "pk_pk_rel": g.get("pk_pk_rel"), "i_total_a": g.get("i_total_a"),
                     "sum_minus_direct_rel": g.get("sum_minus_direct_rel"), "reasons": g.get("unsettled_reasons", []) + g.get("nonphysical_reasons", []) + ([g["reason"]] if "reason" in g else [])})
        if fixture_dir is not None and name in ("settled_constant_total", "drifting_total", "settled_constant_por_natural"):
            names = list(wave)
            doc = {"variables": [{"name": n} for n in names], "points": [[wave[n][i] for n in names] for i in range(0, len(wave["time"]), 10)]}
            write_wave_fixture(fixture_dir / f"{name}.wave.json", doc)
    return rows


def selftest_load_wave_cases() -> list[tuple[str, bool]]:
    """load_wave must reject malformed documents (ValueError) and accept a valid one."""
    import tempfile

    docs = {
        "ragged_row_short": {"variables": [{"name": "time"}, {"name": "v(a)"}], "points": [[0, 1], [1]]},
        "ragged_row_long": {"variables": [{"name": "time"}, {"name": "v(a)"}], "points": [[0, 1], [1, 2, 3]]},
        "row_not_list": {"variables": [{"name": "time"}], "points": [5]},
        "non_numeric": {"variables": [{"name": "time"}], "points": [["abc"]]},
        "missing_points": {"variables": [{"name": "time"}]},
    }
    res = []
    with tempfile.TemporaryDirectory() as td:
        for name, doc in docs.items():
            p = Path(td) / f"{name}.json"
            p.write_text(json.dumps(doc))
            try:
                load_wave(p)
                res.append((f"load_wave_rejects_{name}", False))
            except ValueError:
                res.append((f"load_wave_rejects_{name}", True))
        good = Path(td) / "good.json"
        good.write_text(json.dumps({"variables": [{"name": "Time"}, {"name": "V(a)"}], "points": [[0, 1], [1, 2]]}))
        res.append(("load_wave_accepts_valid", load_wave(good) == {"time": [0.0, 1.0], "v(a)": [1.0, 2.0]}))
    return res


def main() -> int:
    """Stdlib CI selftest: no simulation, no records written."""
    cfg = json.loads((Path(__file__).resolve().parent / "experiment.json").read_text())
    fails = []
    for r in run_selftest(cfg):
        print(f"{'PASS' if r['ok'] else 'FAIL'} {r['case']}: expected {r['expected']}, got {r['got']}")
        if not r["ok"]:
            fails.append(r["case"])
    for name, wave, state, vf, _ in invalid_cases():
        g = grade(wave, state, vf, cfg)
        if g["status"] == "ok" or not g.get("invalid_input") or not g.get("reason"):
            fails.append(name + ":invalid-not-flagged")
    w = irregular_wave()
    g = grade(w, "iq-total", 3.3, cfg)
    ref = grade(synth("iq-total"), "iq-total", 3.3, cfg)
    good = g["status"] == "ok" and not g.get("invalid_input") and abs(g["i_total_a"] - ref["i_total_a"]) <= 1e-12 * abs(ref["i_total_a"])
    print(f"{'PASS' if good else 'FAIL'} irregular_sampling_time_weighted: {g['status']} i={g.get('i_total_a')} ref={ref['i_total_a']}")
    if not good:
        fails.append("irregular_sampling")
    # non-constant current on a non-uniform grid: must equal the exact trapezoid mean, which is
    # chosen to differ from the arithmetic sample mean (otherwise the check is not discriminating)
    ww, exact, arith = weighted_wave(cfg)
    gw = grade(ww, "iq-total", 3.3, cfg)
    discriminating = abs(exact - arith) > 1e-3 * abs(exact)
    good = (gw["status"] == "ok" and not gw.get("invalid_input") and discriminating
            and abs(gw["i_total_a"] - exact) <= 1e-9 * abs(exact) and abs(gw["i_total_a"] - arith) > 1e-3 * abs(exact))
    print(f"{'PASS' if good else 'FAIL'} irregular_nonconstant_time_weighted: {gw['status']} i={gw.get('i_total_a')} exact={exact} arith_mean={arith}")
    if not good:
        fails.append("irregular_nonconstant_time_weighted")
    # drifting irregular grid: time-weighting must still detect the drift
    wd = synth("iq-total", drift=0.5)
    keep = sorted(set(list(range(0, 3001, 7)) + list(range(2000, 3001)) + [3000]))
    gd = grade({k: [v[i] for i in keep] for k, v in wd.items()}, "iq-total", 3.3, cfg)
    if gd["status"] != "unsettled":
        fails.append("irregular_drift")
    # natural reset (issue #618): the ok trace has no force vector and no contention field;
    # the in-window release is caught by the RESETn check alone (its current is constant)
    gn = grade(synth(NATURAL, 2.68), NATURAL, 2.68, cfg)
    if FORCE_VEC in synth(NATURAL, 2.68) or "contention_a" in gn or gn["status"] != "ok":
        fails.append("natural_reset_no_force_vector")
        print(f"FAIL natural_reset_no_force_vector: status {gn['status']}")
    gr = grade(synth(NATURAL, 2.68, release_at=0.87), NATURAL, 2.68, cfg)
    why = gr.get("unsettled_reasons", [])
    if gr["status"] != "unsettled" or len(why) != 1 or "not asserted in natural reset" not in why[0] or gr["drift_rel"] > 1e-12:
        fails.append("natural_reset_release_detected_by_resetn_only")
        print(f"FAIL natural_reset_release_detected_by_resetn_only: status {gr['status']} reasons {why}")
    gf = grade({k: v for k, v in synth(FORCED).items() if k != FORCE_VEC}, FORCED, 3.3, cfg)
    if gf["status"] != "nonconverged" or FORCE_VEC not in gf.get("reason", ""):
        fails.append("forced_bench_requires_force_vector")
        print(f"FAIL forced_bench_requires_force_vector: {gf}")
    for name, ok in selftest_load_wave_cases():
        print(f"{'PASS' if ok else 'FAIL'} {name}")
        if not ok:
            fails.append(name)
    print("FAILED: " + ", ".join(fails) if fails else "all iq_checker selftests passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
