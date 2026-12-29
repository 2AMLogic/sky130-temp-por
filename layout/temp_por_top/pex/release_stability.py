#!/usr/bin/env python3
"""Release-stability classifier for the ``temp_por_top`` block PEX ramp harness (issue #748).

Pure standard library.  ``pextb/request-ramp.json`` keeps the release rows of
the #454 / #521 ramp bench (``t_release_v_ih``, the first rising ``0.8 x vf``
crossing of RESETn, and ``vdd_at_release``) and adds four companion rows:

* ``t_first_fall_v_il``  -- first falling ``0.2 x vf`` crossing of RESETn
* ``t_last_fall_v_il``   -- last falling ``0.2 x vf`` crossing of RESETn
* ``t_last_rise_v_ih``   -- last rising ``0.8 x vf`` crossing of RESETn
* ``v_resetn_at_30ms``   -- RESETn at the end of the 30 ms observation window

The four rows are ``optional`` (a value that does not exist is data, not a
corner error), and the window-end row doubles as the completeness probe:
``FIND ... AT=0.03`` yields ``out of interval`` (no value) when the transient
stopped before 30 ms, so a truncated trace can never read as a sustained
release.  The first-crossing rows themselves are unchanged.

This script reads one or more ``klt sim`` or ``klt pex`` reports (plain or
``.gz``) and classifies every (testbench, corner, leg) separately, so a leg is
reported even when both legs behave the same.  Definitions (``vf`` = the
corner's final supply, parsed from the corner id ``<process>/<supply>V/<temp>C``;
``V_IH = 0.8 vf``, ``V_IL = 0.2 vf``):

* ``reasserted``       -- a release was observed and RESETn later fell through
                          ``V_IL`` (``t_last_fall_v_il > t_release_v_ih``).
                          Reported whether or not the trace is complete: an
                          observed re-assertion is a measurement, not a guess.
* ``incomplete``       -- the 30 ms window was not observed: the window-end row
                          has no value, the solver aborted, or a card failed
                          for a reason other than an unreached target.
* ``no_release``       -- complete window, no ``V_IH`` crossing.
* ``sustained_release``-- complete window, a release, no ``V_IL`` fall after
                          it, and RESETn ends at or above ``V_IH``.
* ``released_unsettled``-- complete window, a release, no ``V_IL`` fall after
                          it, but RESETn ends below ``V_IH`` (between the two
                          thresholds): not a re-assertion, not sustained.
* ``inconsistent``     -- the rows contradict each other (a last crossing
                          without a first, a last crossing earlier than the
                          first, a last release before the first one, ...).

Nothing here is graded: no bound is compared and no spec row is claimed.  The
per-rail thresholds are the literals of the request that produced the report
(#521); this script only re-derives them from the corner id to name the end
state.

Usage:
  release_stability.py REPORT.json [REPORT.json ...]      classify; TSV on stdout
  release_stability.py REPORT.json ... --format json      JSON lines on stdout
  release_stability.py --selftest                         synthetic reports; reads and writes nothing
  release_stability.py --check TABLE.tsv REPORT.json ...  re-derive and byte-compare with TABLE.tsv

A ``klt sim`` report is one leg.  Its leg label is the report's
``netlist_source`` when klt set one, else ``schematic`` or ``extracted`` when
the netlist path says so, else ``sim``; ``LEG=REPORT`` names one report's leg
and ``--leg`` names every unnamed one.  A ``klt pex`` report carries both
legs; testbenches without the ramp rows are skipped.  Exit codes: 0 ok, 1 a
``--check`` or ``--selftest`` mismatch, 2 an unreadable or malformed input.
"""

from __future__ import annotations

import argparse
import contextlib
import gzip
import io
import json
import math
import re
import sys
from pathlib import Path

RELEASE = "t_release_v_ih"
FIRST_FALL = "t_first_fall_v_il"
LAST_FALL = "t_last_fall_v_il"
LAST_RISE = "t_last_rise_v_ih"
END = "v_resetn_at_30ms"
ROWS = (RELEASE, FIRST_FALL, LAST_FALL, LAST_RISE, END)
COMPANION = (FIRST_FALL, LAST_FALL, LAST_RISE, END)
SIDES = ("schematic", "extracted")
FRAC_IH = 0.8
FRAC_IL = 0.2
WINDOW_MISS = "out of interval"
NARRATION = frozenset({"measurement", "measurement_absent", "measurement_not_reached", "singular_matrix", "nonconvergence"})
CLASSES = ("sustained_release", "reasserted", "no_release", "incomplete", "released_unsettled", "inconsistent")
END_STATES = ("high", "low", "mid", "unknown")
COLUMNS = (
    "report",
    "testbench",
    "corner_id",
    "leg",
    "class",
    "complete",
    "end_state",
    "t_release_s",
    "t_first_fall_s",
    "t_last_fall_s",
    "t_last_rise_s",
    "v_resetn_end_v",
    "t_first_reassert_s",
    "n_reassert_min",
    "rereleased",
    "v_ih_v",
    "v_il_v",
    "diagnostics",
)
CORNER_SUPPLY = re.compile(r"^[^/]+/([0-9]+(?:\.[0-9]+)?)V/")
EPS = 1e-15


def _fail(message: str) -> None:
    """Refuse an input the classifier cannot read; exit 2 from anywhere."""
    print(message, file=sys.stderr)
    raise SystemExit(2)


def load_report(path: Path) -> dict:
    """Parse a klt report (``.json`` or ``.json.gz``)."""
    opener = gzip.open if path.suffix == ".gz" else open
    try:
        with opener(path, "rt") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as e:
        _fail(f"{path}: unreadable report: {e}")
    if not isinstance(doc, dict):
        _fail(f"{path}: report is not a JSON object")
    return doc


def _num(x) -> float | None:
    """A finite measurement value, or None for an absent, null or non-numeric entry."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x) if math.isfinite(x) else None


def supply_from_corner(corner_id: str) -> float:
    """The corner's final supply in volts, from ``<process>/<supply>V/<temp>C``."""
    m = CORNER_SUPPLY.match(corner_id)
    if not m:
        _fail(f"cannot parse the supply from corner id {corner_id!r}")
    return float(m.group(1))


def _codes(diagnostics) -> tuple[list[str], bool]:
    """Diagnostic codes in report order, and whether any of them is a non-narration error or a card failure."""
    codes: list[str] = []
    broken = False
    for d in diagnostics or ():
        if not isinstance(d, dict):
            continue
        code = str(d.get("code") or "unknown")
        codes.append(code)
        severity = str(d.get("severity") or "")
        if code == "measurement" and WINDOW_MISS not in str(d.get("message") or ""):
            broken = True
        if severity == "error" and code not in NARRATION:
            broken = True
    return codes, broken


def classify(values: dict, diagnostics) -> dict:
    """Classify one leg of one corner from its ramp rows and corner diagnostics."""
    v_ih = round(FRAC_IH * values["vf"], 9)
    v_il = round(FRAC_IL * values["vf"], 9)
    t_rel = values.get(RELEASE)
    t_fall1 = values.get(FIRST_FALL)
    t_falln = values.get(LAST_FALL)
    t_risen = values.get(LAST_RISE)
    v_end = values.get(END)
    codes, broken = _codes(diagnostics)

    inconsistent = (
        (t_fall1 is None) != (t_falln is None)
        or (t_rel is None) != (t_risen is None)
        or (t_fall1 is not None and t_falln < t_fall1 - EPS)
        or (t_rel is not None and t_risen < t_rel - EPS)
    )
    reasserted = t_rel is not None and t_falln is not None and t_falln > t_rel
    complete = v_end is not None and not broken
    if inconsistent:
        klass = "inconsistent"
    elif reasserted:
        klass = "reasserted"
    elif not complete:
        klass = "incomplete"
    elif t_rel is None:
        klass = "no_release"
    elif v_end >= v_ih:
        klass = "sustained_release"
    else:
        klass = "released_unsettled"

    if v_end is None:
        end_state = "unknown"
    elif v_end >= v_ih:
        end_state = "high"
    elif v_end <= v_il:
        end_state = "low"
    else:
        end_state = "mid"
    first_reassert = t_fall1 if reasserted and t_fall1 is not None and t_fall1 > t_rel else None
    n_min = 0
    if reasserted:
        n_min = 2 if first_reassert is not None and t_falln > t_fall1 + EPS else 1
    return {
        "class": klass,
        "complete": complete,
        "end_state": end_state,
        "t_release_s": t_rel,
        "t_first_fall_s": t_fall1,
        "t_last_fall_s": t_falln,
        "t_last_rise_s": t_risen,
        "v_resetn_end_v": v_end,
        "t_first_reassert_s": first_reassert,
        "n_reassert_min": n_min,
        "rereleased": t_rel is not None and t_risen is not None and t_risen > t_rel + EPS,
        "v_ih_v": v_ih,
        "v_il_v": v_il,
        "diagnostics": ";".join(codes),
    }


def _leg(report: str, testbench: str, corner_id: str, leg: str, values: dict, diagnostics) -> dict:
    row = {"report": report, "testbench": testbench, "corner_id": corner_id, "leg": leg}
    row.update(classify(values, diagnostics))
    return row


def sim_legs(doc: dict, label: str, leg_name: str | None) -> list[dict]:
    """Every corner of a ``klt sim`` report as one leg."""
    out = []
    source = doc.get("netlist_source")
    stem = Path(str(doc.get("netlist") or "")).stem.lower()
    for corner in doc.get("corners") or ():
        if not isinstance(corner, dict):
            continue
        values = {m.get("name"): _num(m.get("value")) for m in corner.get("measurements") or () if isinstance(m, dict)}
        if RELEASE not in values:
            continue
        corner_id = str(corner.get("corner_id"))
        if leg_name:
            leg = leg_name
        elif source in SIDES:
            leg = source
        elif "extracted" in stem:
            leg = "extracted"
        elif "schematic" in stem:
            leg = "schematic"
        else:
            leg = "sim"
        values["vf"] = supply_from_corner(corner_id)
        out.append(_leg(label, "", corner_id, leg, values, corner.get("diagnostics")))
    return out


def pex_legs(doc: dict, label: str) -> list[dict]:
    """Every ramp testbench of a ``klt pex`` report, both legs of every corner."""
    out = []
    for tb in doc.get("testbenches") or ():
        if not isinstance(tb, dict):
            continue
        request = tb.get("request") or {}
        stem = tb.get("testbench") or Path(str(request.get("path") or "")).stem
        values: dict[tuple[str, str], dict] = {}
        present = set()
        for row in doc.get("delta") or ():
            if not isinstance(row, dict):
                continue
            row_tb = row.get("testbench")
            if row_tb is None:
                spec = str(row.get("spec_row") or "")
                name = spec[len(stem) + 1:] if stem and spec.startswith(stem + ".") else spec
            else:
                name = str(row.get("measurement") or row.get("spec_row"))
            if row_tb is not None and row_tb != stem:
                continue
            corner_id = str(row.get("corner_id"))
            present.add(name)
            for side in SIDES:
                key = (corner_id, side)
                values.setdefault(key, {}).setdefault(name, _num(row.get(f"{side}_value")))
        if RELEASE not in present:
            continue
        sides = tb.get("sides") or {}
        for (corner_id, side), vals in values.items():
            if RELEASE not in vals:
                continue
            diags = []
            for corner in sides.get(side, {}).get("corners") or ():
                if isinstance(corner, dict) and corner.get("corner_id") == corner_id:
                    diags = corner.get("diagnostics")
                    break
            vals["vf"] = supply_from_corner(corner_id)
            out.append(_leg(label, stem, corner_id, side, vals, diags))
    return out


LEG_PREFIX = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)=(.+)$")


def split_target(target: str) -> tuple[str, str | None]:
    """``LEG=REPORT`` names the leg of one ``klt sim`` report; a bare path carries no name."""
    m = LEG_PREFIX.match(target)
    return (m.group(2), m.group(1)) if m else (target, None)


def classify_report(path: Path, leg_name: str | None) -> list[dict]:
    doc = load_report(path)
    label = str(path)
    if "testbenches" in doc and "delta" in doc:
        return pex_legs(doc, label)
    return sim_legs(doc, label, leg_name)


def _fmt(x) -> str:
    if x is None:
        return ""
    if isinstance(x, bool):
        return "true" if x else "false"
    if isinstance(x, float):
        return format(x, ".10g")
    return str(x)


def render_tsv(rows: list[dict]) -> str:
    lines = ["\t".join(COLUMNS)]
    for r in rows:
        lines.append("\t".join(_fmt(r[c]) for c in COLUMNS))
    return "\n".join(lines) + "\n"


def render_json(rows: list[dict]) -> str:
    return "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)


def _sim_report(values: dict, corner_id: str = "tt/3.300V/27C", diagnostics: list | None = None) -> dict:
    return {
        "netlist": "tb-ramp.spice",
        "corners": [
            {
                "corner_id": corner_id,
                "status": "pass",
                "diagnostics": diagnostics or [],
                "measurements": [
                    {"name": n, "value": values.get(n), "unit": None, "status": "pass" if values.get(n) is not None else "absent"}
                    for n in ROWS
                ],
            }
        ],
    }


def _pex_report(sch: dict, ext: dict, corner_id: str = "tt/3.300V/27C", sch_diag: list | None = None, ext_diag: list | None = None) -> dict:
    def status(v):
        return "pass" if v is not None else "absent"

    delta = [
        {
            "spec_row": f"request-ramp.{n}",
            "testbench": "request-ramp",
            "measurement": n,
            "corner_id": corner_id,
            "schematic_value": sch.get(n),
            "extracted_value": ext.get(n),
            "schematic_status": status(sch.get(n)),
            "extracted_status": status(ext.get(n)),
            "status": "pass" if (sch.get(n) is None) == (ext.get(n) is None) else "error",
        }
        for n in ROWS
    ]
    return {
        "status": "pass",
        "testbenches": [
            {
                "request": {"path": "layout/temp_por_top/pex/pextb/request-ramp.json", "scope": "repo"},
                "sides": {
                    "schematic": {"corners": [{"corner_id": corner_id, "status": "pass", "diagnostics": sch_diag or [], "produced_value": True}]},
                    "extracted": {"corners": [{"corner_id": corner_id, "status": "pass", "diagnostics": ext_diag or [], "produced_value": True}]},
                },
            }
        ],
        "delta": delta,
    }


def selftest() -> int:
    """Synthetic reports through both report shapes; exit 1 on the first wrong verdict."""
    failures = 0

    def expect(name: str, got, want) -> None:
        nonlocal failures
        if got != want:
            failures += 1
            print(f"FAIL {name}: got {got!r}, want {want!r}")

    single = {RELEASE: 0.00098, LAST_RISE: 0.00098, END: 3.3}
    dip_high = {RELEASE: 0.00098, FIRST_FALL: 0.00198, LAST_FALL: 0.00198, LAST_RISE: 0.00298, END: 3.3}
    cold = {RELEASE: 0.00121387, FIRST_FALL: 0.00997836, LAST_FALL: 0.0199784, LAST_RISE: 0.0161605, END: 0.0}
    no_release = {END: 0.05}
    no_release_diag = [{"severity": "error", "code": "measurement", "message": "measurement 't_release_v_ih' produced no value -- ngspice reported: out of interval -- the analysis completed"}]
    runt = {RELEASE: 0.00098, FIRST_FALL: 0.000556, LAST_FALL: 0.000556, LAST_RISE: 0.00098, END: 3.3}
    truncated_single = {RELEASE: 0.00098, LAST_RISE: 0.00098}
    truncated_dip = {RELEASE: 0.00098, FIRST_FALL: 0.00198, LAST_FALL: 0.00198, LAST_RISE: 0.00098}
    aborted = {}
    aborted_diag = [
        {"severity": "error", "code": "timestep_too_small", "message": "ngspice aborted the transient: timestep too small"},
        {"severity": "error", "code": "analysis_aborted", "message": "transient aborted"},
        {"severity": "error", "code": "measurement", "message": "measurement 't_release_v_ih' produced no value"},
    ]
    mid = {RELEASE: 0.00098, LAST_RISE: 0.00098, END: 1.5}
    cases = [
        ("single release, complete", single, None, "sustained_release", True, "high", 0, False),
        ("release, dip, finish high", dip_high, None, "reasserted", True, "high", 1, True),
        ("cold-control shape: two falls, ends low", cold, None, "reasserted", True, "low", 2, True),
        ("no release, complete", no_release, no_release_diag, "no_release", True, "low", 0, False),
        ("runt before release, sustained", runt, None, "sustained_release", True, "high", 0, False),
        ("truncated single release", truncated_single, None, "incomplete", False, "unknown", 0, False),
        ("truncated dip", truncated_dip, None, "reasserted", False, "unknown", 1, False),
        ("aborted before any crossing", aborted, aborted_diag, "incomplete", False, "unknown", 0, False),
        ("ends between the thresholds", mid, None, "released_unsettled", True, "mid", 0, False),
        ("last fall without a first", {RELEASE: 0.001, LAST_FALL: 0.002, LAST_RISE: 0.001, END: 0.0}, None, "inconsistent", True, "low", 1, False),
        ("last release before the first", {RELEASE: 0.002, LAST_RISE: 0.001, END: 3.3}, None, "inconsistent", True, "high", 0, False),
        ("card failure beside a complete window", single, [{"severity": "error", "code": "measurement", "message": "measurement 't_first_fall_v_il' produced no value -- ngspice reported: Expressions like 0.5*1.62 are not supported."}], "incomplete", False, "high", 0, False),
    ]
    for name, values, diags, klass, complete, end_state, n_min, rereleased in cases:
        rows = sim_legs(_sim_report(values, diagnostics=diags), "r.json", "extracted")
        expect(f"sim: {name}", len(rows), 1)
        row = rows[0]
        expect(f"sim: {name} (class, complete, end, n, rereleased)", (row["class"], row["complete"], row["end_state"], row["n_reassert_min"], row["rereleased"]), (klass, complete, end_state, n_min, rereleased))
        expect(f"sim: {name} (leg label)", row["leg"], "extracted")
        both = pex_legs(_pex_report(values, values, sch_diag=diags, ext_diag=diags), "r.json")
        expect(f"pex: {name} (both legs same, still two rows)", [(r["leg"], r["class"], r["testbench"]) for r in both], [("schematic", klass, "request-ramp"), ("extracted", klass, "request-ramp")])
    mixed = pex_legs(_pex_report(single, cold), "r.json")
    expect("pex: legs differ", [(r["leg"], r["class"]) for r in mixed], [("schematic", "sustained_release"), ("extracted", "reasserted")])
    expect("pex: first re-assertion time", [r["t_first_reassert_s"] for r in mixed], [None, 0.00997836])
    late = {RELEASE: 0.002, FIRST_FALL: 0.001, LAST_FALL: 0.004, LAST_RISE: 0.003, END: 0.0}
    row = sim_legs(_sim_report(late), "r.json", "schematic")[0]
    expect("runt, release, re-assert: count floor 1, first re-assertion unknown", (row["class"], row["n_reassert_min"], row["t_first_reassert_s"], row["rereleased"]), ("reasserted", 1, None, True))
    low_rail = sim_legs(_sim_report(single, corner_id="sf/2.970V/-40C"), "r.json", "extracted")[0]
    expect("per-rail thresholds from the corner id", (low_rail["v_ih_v"], low_rail["v_il_v"], low_rail["end_state"]), (2.376, 0.594, "high"))
    expect("unknown corner id is refused", _refused(_sim_report(single, corner_id="weird")), True)
    unnamed = {"netlist": "/scratch/deck.cir", "corners": _sim_report(single)["corners"]}
    expect("unnamed klt sim leg is labelled sim", [r["leg"] for r in sim_legs(unnamed, "r.json", None)], ["sim"])
    expect("netlist path names the leg", [r["leg"] for r in sim_legs({"netlist": "/x/tb-ramp.schematic.spice", "corners": unnamed["corners"]}, "r.json", None)], ["schematic"])
    expect("netlist_source wins", [r["leg"] for r in sim_legs({"netlist": "/x/tb-ramp.schematic.spice", "netlist_source": "extracted", "corners": unnamed["corners"]}, "r.json", None)], ["extracted"])
    expect("non-numeric and null values read as absent", sim_legs(_sim_report({RELEASE: None, END: "3.3"}), "r.json", "extracted")[0]["class"], "incomplete")
    expect("LEG=REPORT names one report's leg", split_target("schematic=cold/report.json"), ("cold/report.json", "schematic"))
    expect("a bare path names no leg", split_target("cold/report.json"), ("cold/report.json", None))
    expect("a path with = but no leg prefix stays a path", split_target("/tmp/a=b/report.json"), ("/tmp/a=b/report.json", None))
    old_runner = [{"severity": "error", "code": "measurement", "message": "measurement 't_first_fall_v_il' produced no value -- ngspice reported: out of interval"}, {"severity": "error", "code": "measurement", "message": "measurement 't_last_fall_v_il' produced no value -- ngspice reported: out of interval"}]
    row = sim_legs(_sim_report(single, diagnostics=old_runner), "r.json", "extracted")[0]
    expect("older runner: non-optional misses still read as absent", (row["class"], row["diagnostics"]), ("sustained_release", "measurement;measurement"))
    iq = _pex_report(single, single)
    iq["delta"] = [dict(r, measurement="iq_por_settled", spec_row="request-iq-por.iq_por_settled") for r in iq["delta"]]
    iq["testbenches"][0]["request"]["path"] = "request-iq-por.json"
    expect("testbench without ramp rows is skipped", pex_legs(iq, "r.json"), [])
    bare = _pex_report(single, single)
    for r in bare["delta"]:
        r.pop("testbench")
        r.pop("measurement")
    expect("0.9.x pex rows (spec_row only)", [r["class"] for r in pex_legs(bare, "r.json")], ["sustained_release", "sustained_release"])
    expect("tsv header", render_tsv(mixed).splitlines()[0].split("\t"), list(COLUMNS))
    expect("tsv row count", len(render_tsv(mixed).splitlines()), 3)
    expect("numbers keep their digits", "\t0.00098\t" in render_tsv(mixed), True)
    if failures:
        print(f"release_stability selftest: {failures} failure(s)")
        return 1
    print("release_stability selftest: ok")
    return 0


def _refused(doc: dict) -> bool:
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            sim_legs(doc, "r.json", "extracted")
    except SystemExit as e:
        return e.code == 2
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Classify RESETn release stability per leg from klt ramp reports (issue #748).")
    parser.add_argument("reports", nargs="*", metavar="[LEG=]REPORT", help="klt sim or klt pex report JSON (.json or .json.gz); LEG= names a klt sim report's leg")
    parser.add_argument("--format", choices=("tsv", "json"), default="tsv")
    parser.add_argument("--leg", help="leg name for klt sim reports that name none (LEG=REPORT names one report's)")
    parser.add_argument("--check", metavar="TSV", help="re-derive and byte-compare with this committed table")
    parser.add_argument("--selftest", action="store_true", help="synthetic reports; no files are read or written")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if not args.reports:
        parser.error("no report given")
    rows: list[dict] = []
    for target in args.reports:
        name, prefix = split_target(target)
        rows.extend(classify_report(Path(name), prefix or args.leg))
    text = render_json(rows) if args.format == "json" else render_tsv(rows)
    if args.check:
        if args.format != "tsv":
            parser.error("--check compares the TSV rendering")
        try:
            committed = Path(args.check).read_text()
        except OSError as e:
            _fail(f"{args.check}: unreadable table: {e}")
        if committed != text:
            print(f"{args.check}: committed table differs from the one derived from {', '.join(args.reports)}", file=sys.stderr)
            return 1
        print(f"{args.check}: matches {len(rows)} derived row(s)")
        return 0
    sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
