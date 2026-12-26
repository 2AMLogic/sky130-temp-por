#!/usr/bin/env python3
"""Driver for the assembled temp_por_top Iq campaign (issue #107).

The 45-point PVT grid, per state, is expressed as ONE ``klt sim`` corner
request per state (process x supply x temperature are klt's own corner axes)
and goes to the Spot batch fleet with an explicit ``--backend batch``; this
script never launches ngspice over the grid itself, and there is no local
fallback for the grid if the fleet refuses (the refusal is recorded).

Stages (each a subcommand):

  run         build the two generated decks + requests and submit them to the fleet.
  crosscheck  one single-corner (tt / 27 C / 3.30 V) LOCAL probe per state (``--backend local``).
  record      grade every retrieved waveform with iq_checker.py and write the append-only
              evidence (snapshots, scrubbed klt reports, thinned traces that keep every node and exit sample the record cites, md + json twins).
  selftest    run the settling/physicality checker on synthetic settled / drifting currents.

States: por-iq (RESETn forced low by a testbench source), iq-total (natural released
state); temp-iq is derived as iq-total - por-iq, labelled incremental.

Natural reset (issue #618, ``--state por-iq-natural``): the as-drawn DUT from 0 V with
NO reset clamp, VSET swept over the in-reset supply axis of experiment.json
``natural_reset`` x the shared process/temperature axes, submitted as one fleet request
in its own run.  Its ``record`` is a separate record kind (``por-iq-natural``) rendered by
``render_natural_md``: every point with its corner and status, the per-VDD statistics,
and an explicit statement that the single quoting VDD is the integrator's to choose --
no ceiling is proposed.
"""

from __future__ import annotations

import argparse
import difflib
import functools
import gzip
import hashlib
import json
import os
import re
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
import iq_checker as qc  # noqa: E402
import sim_common  # noqa: E402

cr = sim_common.load_corner_run()

SLUG = "iq-top"
MANIFEST = HERE / "experiment.json"
DUT_NETLIST = sim_common.DUT_NETLIST
DUT_PATH = "design/netlist/temp_por_top.spice"  # the committed DUT export, repo-relative
DUT_MARK = "\n* temp_por_top --"  # where a generated deck's DUT section starts
WORKING_TREE_DUT = {"kind": "working-tree", "path": DUT_PATH}
_DUT: dict = {}  # set by select_dut(): {"source": {...}, "text": <committed bytes>} for a revision
BUILD = REPO_ROOT / "sim" / "build" / SLUG
STATES = ["por-iq", "iq-total"]  # the two historical states of the 45-point grid
NATURAL = qc.NATURAL  # natural reset (issue #618): its own supply axis, its own run/record
ALL_STATES = [*STATES, NATURAL]
NATURAL_KIND = "por-iq-natural-record"  # record `kind` that routes render_md to render_natural_md
STATE_TAG = {"por-iq": "por", "iq-total": "total", NATURAL: "por_nat"}

say = sim_common.say
corner_id = sim_common.corner_id
scrub = functools.partial(sim_common.scrub, repo_root=REPO_ROOT)

# the four sub-cell instance lines in the committed top-level export, and the same
# lines with a 0 V ammeter in series with each VDD pin (see experiment.json measurement.attribution_instrumentation)
INSTRUMENT = [
    ("xbias VDD VSS IBIAS VREF BIAS_OK bias_core", "vsbias VDD VDDBIAS 0\nxbias VDDBIAS VSS IBIAS VREF BIAS_OK bias_core"),
    ("xcmp VDD VSS IBIAS VREF BIAS_OK POR_RAW por_comparator", "vscmp VDD VDDCMP 0\nxcmp VDDCMP VSS IBIAS VREF BIAS_OK POR_RAW por_comparator"),
    ("xpor VDD VSS IBIAS POR_RAW RESETn por_output_chain", "vspor VDD VDDPOR 0\nxpor VDDPOR VSS IBIAS POR_RAW RESETn por_output_chain"),
    ("xtemp VDD VSS IBIAS RESETn PTAT CTAT temp_core", "vstemp VDD VDDTEMP 0\nxtemp VDDTEMP VSS IBIAS RESETn PTAT CTAT temp_core"),
]


def supply_axis(man: dict, state: str | None) -> list:
    """The supply axis of one state: the historical grid's, or natural reset's own."""
    return man["natural_reset"]["supply_v"] if state == NATURAL else man["corners"]["supply_v"]


def grid(man: dict, state: str | None = None):
    """Corners of one state in submission order.  No state (or a historical one) is the
    45-point grid; natural reset shares the process/temperature axes and substitutes
    its in-reset supply axis (issue #618)."""
    c = man["corners"]
    return [(p, t, v) for p in c["process"] for t in c["temperature_c"] for v in supply_axis(man, state)]


# --------------------------------------------------------------------------
# netlists and requests
# --------------------------------------------------------------------------


def tb_netlist_head(state: str, run_dir: Path, pdk) -> str:
    """xschem-netlist the state's testbench; keep only the testbench part (DUT comes from the committed export)."""
    sch = HERE / "testbench" / f"tb_temp_por_iq_{STATE_TAG[state]}.sch"
    return sim_common.netlist_tb_head(sch, run_dir / "tb" / STATE_TAG[state], pdk)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def select_dut(revision: str | None, expected_sha256: str | None = None) -> dict:
    """Choose which committed bytes of the DUT export this process uses (issue #679).

    ``None`` is the working tree's ``design/netlist/temp_por_top.spice``: the as-drawn DUT
    every earlier campaign ran on.  A revision reads that commit's copy with ``git show``
    instead, so a successor can hold the circuit at the revision its superseded record
    measured, with the PDK pin and tools varying; ``expected_sha256`` pins those bytes to the hash the
    predecessor recorded.  Nothing here writes to the working tree.
    """
    if revision is None:
        digest = sha256_text(DUT_NETLIST.read_text())
        if expected_sha256 and digest != expected_sha256:  # a supplied hash is honored on every path
            raise SystemExit(f"the working tree's {DUT_PATH} hashes to {digest}, not the expected {expected_sha256}; "
                             "pass --dut-revision to run a committed revision's bytes")
        _DUT.clear()
        return {**WORKING_TREE_DUT, "sha256": digest}
    git = lambda *a: subprocess.run(["git", *a], cwd=REPO_ROOT, capture_output=True)  # noqa: E731
    full = git("rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}")
    if full.returncode:
        raise SystemExit(f"DUT revision {revision!r} does not resolve to a commit")
    blob = git("show", f"{full.stdout.decode().strip()}:{DUT_PATH}")
    if blob.returncode:
        raise SystemExit(f"{DUT_PATH} is not in commit {revision!r}")
    digest = hashlib.sha256(blob.stdout).hexdigest()
    if expected_sha256 and digest != expected_sha256:
        raise SystemExit(f"DUT revision {revision!r} hashes to {digest}, not the expected {expected_sha256}")
    source = {"kind": "committed-revision", "path": DUT_PATH, "revision": full.stdout.decode().strip(), "sha256": digest}
    _DUT.clear()
    _DUT.update(source=source, text=blob.stdout.decode())
    return source


def select_dut_for_run(run_dir: Path, revision: str | None, expected_sha256: str | None, what: str) -> dict:
    """``select_dut`` for a command that continues a run (a retry, a local probe): bind the DUT to the run's own.

    The circuit that was submitted is the one in the run's ``run.json`` (``dut_source``).  A run that
    recorded a committed revision is re-read at that revision unless the caller names one, and a
    named revision or hash must reproduce the recorded bytes.  A run from before ``dut_source``
    existed cannot say which bytes it ran, so a revision override is declined and the working tree
    is accepted only when it reproduces the DUT section of the run's saved decks.
    """
    meta_path = run_dir / "run.json"
    recorded = (json.loads(meta_path.read_text()).get("dut_source") if meta_path.is_file() else None) or {}
    want = recorded.get("sha256")
    if recorded.get("kind") == "committed-revision":
        src = select_dut(revision or recorded["revision"], expected_sha256 or want)
    else:
        if revision:
            raise SystemExit(f"{what}: run {run_dir.name} did not record a committed DUT revision (a run from before "
                             "--dut-revision existed, or a working-tree run), so a revision override cannot be matched "
                             "to the bytes it submitted; drop --dut-revision")
        src = select_dut(None, expected_sha256 or want)
    if want and src["sha256"] != want:
        raise SystemExit(f"{what}: the DUT ({src['sha256']}) differs from run {run_dir.name}'s recorded one ({want})")
    if not want:  # legacy run: it must prove the selected DUT against a deck it saved
        compared = 0
        # Fleet-submitted decks only: <state>/<rate tag>/netlist.spice.  The local probe's own
        # crosscheck/<tag>/netlist.spice (and xc/, tb/, retry/) is never evidence of what was submitted.
        for deck in sorted(d for st in STATE_TAG for d in run_dir.glob(f"{st}/r*/netlist.spice")):
            try:
                parts = deck_parts(deck.read_text())
            except (OSError, UnicodeError):
                parts = None
            if parts is None:
                continue  # no DUT marker: not comparable evidence
            if parts[1] != instrumented_dut():
                raise SystemExit(f"{what}: the DUT section of {deck.relative_to(run_dir)} differs from the selected DUT; "
                                 "this run's original bytes cannot be reproduced from the working tree")
            compared += 1
        if not compared:
            raise SystemExit(f"{what}: run {run_dir.name} recorded no DUT hash and saved no parseable deck whose DUT section "
                             "can be compared, so nothing shows the selected DUT is the one it submitted")
        src = {**src, "verified_against_run_decks": compared}
    return src


def dut_source_text() -> str:
    """The selected DUT export verbatim: a committed revision's bytes, else the working tree's file."""
    text = _DUT.get("text")
    return DUT_NETLIST.read_text() if text is None else text


def instrumented_dut() -> str:
    dut = sim_common.drop_end(dut_source_text())
    for find, repl in INSTRUMENT:
        if dut.count(find) != 1:
            raise SystemExit(f"instrumentation target not found exactly once in {DUT_NETLIST.name}: {find!r}")
        dut = dut.replace(find, repl)
    return dut


def build_netlist(head: str, state: str, man: dict, *, rate: float | None = None) -> str:
    """The generated deck; ``rate`` is the VDD ramp rate of the deck's ``.param rate`` line (the
    manifest's, unless a declared diagnostic variant states its own)."""
    m = man["measurement"]
    banner = (
        f"* {SLUG} ({state}): generated by sim/iq-top/run_iq_campaign.py -- do not edit\n"
        f"* DUT = design/netlist/temp_por_top.spice with 0 V ammeters in series with each sub-cell VDD pin (attribution only)\n"
        f".param rate={(m['rate_v_per_s'] if rate is None else rate):g}\n"
        "* ng_nomodcheck: same setting as sim/spiceinit; carried in the netlist because the\n"
        "* fleet runner ignores options.ngspice_init (see experiment.json ngspice_note)\n"
        + sim_common.NOMODCHECK_CONTROL
    )
    src = _DUT.get("source")
    if src:  # said in the deck itself, so the saved evidence names its own circuit revision
        banner += (f"* DUT source: committed revision {src['revision']} (sha256 {src['sha256']}), not the working tree's copy\n")
    return banner + head + "\n" + instrumented_dut()


def deck_parts(deck: str) -> tuple[str, str] | None:
    """A generated deck as ``(testbench section, DUT section)``; None when the DUT mark is absent."""
    i = deck.find(DUT_MARK)
    return None if i < 0 else (deck[:i + 1], deck[i + 1:])


def nonempty(path: Path) -> bool:
    """A request's `report.json` holds klt's stdout; a submit the fleet refused leaves it empty, and
    the artifact store takes no empty object (its `klt.stderr` carries the refusal envelope)."""
    return path.is_file() and path.stat().st_size > 0


def stage_klt_outputs(d: Path, run_dir: Path, corners_dir: Path, tag: str) -> None:
    """Stage request directory ``d``'s klt report and stderr, scrubbed, as ``<tag>.klt-report.json`` and
    ``<tag>.klt.stderr``. An empty report or a blank stderr is not staged (see nonempty())."""
    if nonempty(d / "report.json"):
        (corners_dir / f"{tag}.klt-report.json").write_text(scrub((d / "report.json").read_text(), run_dir))
    if (d / "klt.stderr").is_file() and (d / "klt.stderr").read_text().strip():
        (corners_dir / f"{tag}.klt.stderr").write_text(scrub((d / "klt.stderr").read_text(), run_dir))


def compare_with_predecessor_deck(fresh: str, predecessor: str) -> dict | None:
    """Like-for-like on the decks themselves (issue #679): is the DUT section the predecessor's bytes?

    A successor run on a historical circuit revision must differ from the superseded record's
    committed deck only in front of the DUT section (banner, and the testbench section the
    submitting host's xschem netlists).  Both halves are reported: the DUT sections compared
    byte for byte, and the testbench sections as their differing lines.  None when either deck
    lacks the DUT mark.
    """
    a, b = deck_parts(fresh), deck_parts(predecessor)
    if a is None or b is None:
        return None
    head_diff = [ln for ln in difflib.unified_diff(b[0].splitlines(), a[0].splitlines(), lineterm="", n=0)
                 if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    return {"dut_section_identical": a[1] == b[1], "testbench_section_identical": a[0] == b[0],
            "testbench_diff_lines": head_diff[:40], "n_testbench_diff_lines": len(head_diff)}


def deck_comparison_lines(cmp: dict | None) -> list[str]:
    """The like-for-like deck bullets of a record that supersedes another (nothing otherwise)."""
    if not cmp:
        return []
    L = ["- **Deck vs. the superseded record's committed snapshot** (same DUT section is the like-for-like check, issue #679):"]
    for name, c in cmp.items():
        if c is None:
            L.append(f"  - `{name}`: no comparable deck snapshot.")
            continue
        head = ("identical" if c["testbench_section_identical"]
                else f"differs at {c['n_testbench_diff_lines']} line(s) (banner and the testbench section the submitting host netlists; the DUT section excluded)")
        L.append(f"  - `{name}`: DUT section {'**byte-identical**' if c['dut_section_identical'] else '**DIFFERENT**'}; testbench section {head}.")
        L += [f"    - `{ln}`" for ln in c["testbench_diff_lines"]]
    return L


def dut_held(cmp: dict | None) -> bool:
    """True only when every compared deck's DUT section is byte-identical to the predecessor's saved deck."""
    return bool(cmp) and all(c is not None and c.get("dut_section_identical") for c in cmp.values())


def held_claim(cmp: dict | None) -> str:
    """What a record may say about its circuit versus the predecessor's, from the deck comparison alone."""
    if dut_held(cmp):
        return "the circuit is held: each saved deck's DUT section is byte-identical to the superseded record's committed snapshot"
    if cmp:
        return ("the circuit is NOT confirmed held: a saved deck's DUT section differs from, or has no comparable counterpart in, "
                "the superseded record's committed snapshot (see the deck comparison)")
    return "the circuit is NOT confirmed held: no predecessor deck snapshot was compared"


def known_version(v) -> str | None:
    """A recorded tool version, or None for the missing values (empty, or the "unknown" that
    `sim_common.joined_versions` returns for no observations)."""
    v = str(v).strip() if v is not None else ""
    return None if not v or v.lower() == "unknown" else v


def tool_change_claim(supersedes: str | None, tools: dict | None, pdk: dict | None = None) -> str:
    """Which tool/PDK versions differ from the superseded record, read from the two records' own
    provenance blocks.  Empty without a predecessor: a record selecting a revision alone claims no change."""
    if not supersedes:
        return ""
    try:
        old = json.loads((HERE / "records" / f"{supersedes}.json").read_text())
    except (OSError, ValueError):
        return f"tool and PDK versions versus `{supersedes}` could not be compared (its record is unreadable)"
    diffs, same, unknown = [], [], []
    old_tools = old.get("tools") or {}
    # The fleet engine that ran the grid: a current record carries tools.fleet_ngspice; an older one
    # states it only in its fleet_note (the text "fleet ngspice <engine>").  Neither -> unknown, never "same".
    old_fleet = known_version(old_tools.get("fleet_ngspice"))
    if not old_fleet:
        found = re.search(r"fleet ngspice (\S+?)(?:;|\s|$)", str(old.get("fleet_note") or ""))
        old_fleet = found.group(1) if found else None
    olds = {"ngspice": old_tools.get("ngspice"), "fleet_ngspice": old_fleet, "xschem": old_tools.get("xschem")}
    for label, key in (("host ngspice", "ngspice"), ("fleet ngspice", "fleet_ngspice"), ("xschem", "xschem")):
        a, b = known_version(olds[key]), known_version((tools or {}).get(key))
        if a and b:
            (same if a == b else diffs).append(f"{label} {str(a).split(' : ')[0]} -> {str(b).split(' : ')[0]}" if a != b else label)
        else:
            unknown.append(label)
    oc, nc = (old.get("pdk") or {}).get("installed_commit"), (pdk or {}).get("installed_commit")
    if oc and nc:
        (same if oc == nc else diffs).append(f"open_pdks {oc[:12]} -> {nc[:12]}" if oc != nc else "open_pdks")
    out = f"versus `{supersedes}` its provenance blocks show changed: {'; '.join(diffs) if diffs else 'nothing'}"
    out += f" (unchanged: {', '.join(same)})" if same else ""
    return out + (f" (not comparable, evidence missing from a record: {', '.join(unknown)})" if unknown else "")


def variant_text(dut_source: dict | None, cmp: dict | None = None, supersedes: str | None = None, tools: dict | None = None, pdk: dict | None = None) -> str:
    """The record's `Variant` bullet: which DUT bytes ran, then the one edit common to both."""
    tail = "no netlist edit other than the 0 V attribution ammeters (see Attribution)"
    src = dut_source or {}
    if src.get("kind") == "committed-revision":
        rel = f"; {tool_change_claim(supersedes, tools, pdk)}; {held_claim(cmp)}" if supersedes else ""
        return (f"historical circuit revision -- `{DUT_PATH}` as committed at `{src.get('revision')}` (sha256 `{src.get('sha256')}`), "
                f"read with `git show` and NOT the working tree's copy (issue #679{rel}); {tail}")
    return f"as-drawn -- the committed `{DUT_PATH}` (XMN1 at L=20 W=0.42 since #101/#111); {tail}"


def predecessor_deck_comparison(supersedes: str | None, decks: dict[str, str]) -> dict | None:
    """``{deck name: compare_with_predecessor_deck(...)}`` against the superseded record's committed
    snapshots; None without a superseded record or when it committed no deck to compare."""
    if not supersedes:
        return None
    out = {}
    for name, fresh in decks.items():
        old = HERE / "netlist-snapshots" / supersedes / name
        try:
            out[name] = compare_with_predecessor_deck(fresh, old.read_text()) if old.is_file() else None
        except (OSError, UnicodeError):
            out[name] = None
    return out


def build_request(netlist_name: str, man: dict, backend: str, capacity_wait_s: float = 0, state: str | None = None) -> dict:
    m = man["measurement"]
    c = man["corners"]
    tw = m["trail_window_s"]
    return sim_common.base_request(
        netlist_name, backend,
        {"process": c["process"], "supply_v": {"vset": supply_axis(man, state)}, "temperature_c": c["temperature_c"]},
        {"kind": "tran", "args": f"1u {m['tstop_s']:.9g} 0 {m['tmax_s']:.3g}"},
        [
            {"name": "iq_trail_neg", "spice": f".meas tran iq_trail_neg AVG i(bvdd) FROM={tw[0]:.9g} TO={tw[1]:.9g}", "unit": "A"},
            {"name": "vdd_trail", "spice": f".meas tran vdd_trail AVG v(vdd) FROM={tw[0]:.9g} TO={tw[1]:.9g}", "unit": "V"},
            {"name": "resetn_trail", "spice": f".meas tran resetn_trail AVG v(resetn) FROM={tw[0]:.9g} TO={tw[1]:.9g}", "unit": "V"},
        ],
        3000, capacity_wait_s,
    )


def probe_supply(man: dict, state: str) -> float:
    """The one supply a local cross-check probes: the historical 3.30 V, or natural reset's top point."""
    return supply_axis(man, state)[-1] if state == NATURAL else 3.3


def cmd_run(args) -> int:
    evidence_store.preflight_or_exit()  # fail closed before anything is submitted
    man = sim_common.load_manifest(MANIFEST)
    pdk = cr.resolve_pdk(cr.load_pin())
    git_info = cr.git_state()
    sim_common.refuse_unsubmittable(git_info, args.allow_dirty)
    if not args.retry_failed:
        select_dut(args.dut_revision, args.dut_sha256)  # validate before the run ID is reserved
    run_id, run_dir, now = sim_common.open_run(
        BUILD, args.run_id, git_info["sha"], reuse="require" if args.retry_failed else None)
    dut_source = (select_dut_for_run(run_dir, args.dut_revision, args.dut_sha256, "retry")
                  if args.retry_failed else select_dut(args.dut_revision, args.dut_sha256))
    states = args.state or STATES
    rate = man["measurement"]["rate_v_per_s"]
    work = list(states)
    if args.retry_failed:
        work = [s for s in states if not sim_common.report_usable(run_dir / s / sim_common.rate_tag(rate) / "report.json")]
        say(f"retrying {len(work)} request(s) without a usable report, capacity_wait_s={args.wait_for_capacity}")
    heads = {s: tb_netlist_head(s, run_dir if not args.retry_failed else run_dir / "retry", pdk) for s in work}
    meta = {"run_id": run_id, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "states": states, "klt_client": sim_common.klt_version(),
            "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"), "git": git_info, "dut_source": dut_source}
    if not args.retry_failed:
        (run_dir / "run.json").write_text(json.dumps(meta, indent=2) + "\n")

    def one(state):
        req = build_request("netlist.spice", man, "batch", args.wait_for_capacity, state)
        return sim_common.submit_request(state, rate, run_dir, build_netlist(heads[state], state, man), req, "", len(grid(man, state)))

    results = sim_common.fan_out(one, work, args.jobs)
    old = json.loads((run_dir / "run.json").read_text())
    if args.retry_failed:
        old.setdefault("retries", []).append({"at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "capacity_wait_s": args.wait_for_capacity, "results": results})
    else:
        old["submit_results"] = results
    (run_dir / "run.json").write_text(json.dumps(old, indent=2) + "\n")
    print(f"raw outputs: {run_dir}")
    return 0


def cmd_crosscheck(args) -> int:
    man = sim_common.load_manifest(MANIFEST)
    pdk = cr.resolve_pdk(cr.load_pin())
    run_dir = BUILD / args.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    dut_source = select_dut_for_run(run_dir, args.dut_revision, args.dut_sha256, "crosscheck")
    for state in args.state or STATES:
        d = run_dir / "crosscheck" / STATE_TAG[state]
        d.mkdir(parents=True, exist_ok=True)
        (d / "netlist.spice").write_text(build_netlist(tb_netlist_head(state, run_dir / "xc", pdk), state, man))
        for stale in ("report.json", "klt.stderr", "dut_source.json"):  # an earlier probe's pair must not survive an interrupted repeat
            (d / stale).unlink(missing_ok=True)
        req = build_request("netlist.spice", man, "local", 0, state)
        pv = probe_supply(man, state)
        req["corners"] = {"process": ["tt"], "supply_v": {"vset": [pv]}, "temperature_c": [27]}
        req["options"]["ngspice_init"] = sim_common.spiceinit_lines(SIM_DIR)
        (d / "request.json").write_text(json.dumps(req, indent=2) + "\n")
        say(f"[crosscheck] {state}: one local corner (tt/27C/{pv:g}V) on local ngspice")
        p = sim_common.run_local_probe(d)  # raises on timeout: no report, hence no sidecar
        (d / "dut_source.json").write_text(json.dumps(dut_source, indent=2) + "\n")  # published with the completed report; the recorder checks it
        say(f"[crosscheck] {state}: exit {p.returncode}")
    return 0


# --------------------------------------------------------------------------
# analysis
# --------------------------------------------------------------------------


DENSE_MAX = 20000  # most evidence-window samples a trace keeps


def thin_uniform(wave: dict, keep: list[str], n: int = 400, cited: set[int] = frozenset(),
                 dense: tuple[float, float] | None = None, dense_max: int = DENSE_MAX) -> dict:
    """Uniform-stride thinning to ~n samples (first and last kept) over the columns ``keep`` names, with every cited sample index added; NOT sim_common.decimate, which is change-triggered.

    ``dense`` is a time window ``[lo, hi]`` that also keeps every sample inside it (at most ``dense_max``, then an
    even stride), so an onset or release edge can be re-read from the trace at the simulator's own resolution.
    """
    t = wave["time"]
    step = max(1, len(t) // n)
    idx = set(range(0, len(t), step)) | set(cited) | {len(t) - 1}
    if dense is not None:
        head = [i for i, x in enumerate(t) if dense[0] <= x <= dense[1]]
        if len(head) > dense_max:
            head = head[::-(-len(head) // dense_max)] + [head[-1]]
        idx.update(head)
    idx = sorted(idx)
    return {"time_s": [t[i] for i in idx], **{k: [wave[k][i] for i in idx] for k in keep if k in wave},
            **({"dense_window_s": list(dense)} if dense is not None else {})}


def saved_voltage_nodes(deck: Path) -> set[str] | None:
    """Read the .save voltage vectors from the split deck that the recorder verifies against E12c."""
    try:
        lines = deck.read_text().lower().splitlines()
    except (OSError, UnicodeError):
        return None  # The recorder also reports the unreadable input in comparison_errors.
    nodes = set()
    for line in lines:
        fields = line.split()
        if fields[:1] == [".save"]:
            nodes.update(name for name in fields[1:] if qc.is_node(name))
    return nodes


RAW_PROV = ("graded_from", "raw_points", "raw_variables", "raw_bytes", "raw_sha256")  # what grade_raw adds to grade()
TRACE_KEEP = ["v(vdd)", "v(resetn)", "i(bvdd)", *qc.SUBCELLS.values(), "i(vrst)", "v(ptat)", "v(ctat)", qc.POR_RAW_VEC, "v(xdut.bias_ok)"]


def analyze_state(state: str, run_dir: Path, man: dict, traces: dict, *, initial_nodes=(), raw_check=None,
                  dense: dict[str, tuple[float, float]] | None = None, rate: float | None = None,
                  resolution_s: float | None = None) -> dict:
    """Grade one request directory.  ``dense`` maps a corner ID to the time window whose samples its trace keeps whole;
    ``rate`` is the ramp rate of the deck in it (the manifest's unless a declared variant states its own)."""
    rate = man["measurement"]["rate_v_per_s"] if rate is None else rate
    d = run_dir / state / sim_common.rate_tag(rate)
    req = {"state": state}
    pts: dict[str, dict] = {}
    for p, t, v in grid(man, state):
        pts[corner_id(p, t, v)] = {"id": corner_id(p, t, v), "process": p, "temperature_c": t, "supply_v": v, "status": "nonconverged", "reason": sim_common.NOT_SUBMITTED}
    for cid, window in (dense or {}).items():  # until a waveform is read, nothing of a promised window is kept
        if cid in pts:
            pts[cid]["evidence_window"] = {"window_s": list(window), "source": None, "samples_in_window": None, "samples_kept": 0}
    attempts = sim_common.attempt_messages(d, run_dir, REPO_ROOT)
    if attempts:
        req["failed_earlier_attempts"] = attempts
        codes = sim_common.attempt_error_codes(d)  # the structured refusal code of each, so a replay keeps a confirmed refusal confirmed
        if any(codes):
            req["failed_earlier_attempt_codes"] = codes
    rep, why = sim_common.load_request_report(d, run_dir, REPO_ROOT)
    if rep is None:
        # the client's own record of the submission (a timeout, an interrupted call) says why there is no report; a
        # bare "NOT SUBMITTED" is only for a request nothing was ever attempted for
        why = sim_common.request_failure(d, why)["outcome"]
        req["outcome"] = why
        code = sim_common.request_failure(d, "")["error_code"]  # klt's `error.code` (report.json, else klt.stderr); the outcome text alone never carries it
        if code:
            req["outcome_error_code"] = code
        receipt = sim_common.launch_receipt(d)
        if receipt and receipt["job_id"]:
            req["job_id"] = receipt["job_id"]  # a known job whose report could not be collected keeps its id
        # A request that never reached the fleet leaves the pre-seeded "NOT SUBMITTED" per-point reason.  Only an
        # ESTABLISHED refusal (the fleet's own structured `batch_no_capacity`) says no corner ran.  Anything else
        # without a report -- a client interrupted while waiting, a timeout, a job that exists but whose report could
        # not be collected -- is inconclusive about whether any corner ran, so its points say exactly that.
        if req.get("job_id") and why == sim_common.NOT_SUBMITTED:
            # a receipt names a job but no report file exists at all (collection interrupted before it wrote one): the
            # job is known, so the request is not "NOT SUBMITTED"; its current stays unknown and the record names the job
            req["outcome"] = f"no report collected for job {req['job_id']} (receipt present, report file missing)"
        if why != sim_common.NOT_SUBMITTED or req.get("job_id"):
            if req.get("job_id"):
                reason = f"report of job {req['job_id']} could not be collected (see request outcome); whether any corner ran is unknown"
            elif sim_common._error_code(d) == "batch_no_capacity":
                reason = "fleet refused/failed before any corner ran (see request outcome)"
            else:
                reason = "no report was collected for this request (see request outcome: the report is missing or its collection was interrupted); whether any corner ran is unknown"
            for pt in pts.values():
                pt["reason"] = reason
        return {"requests": req, "points": pts}
    req.update(sim_common.fleet_job_fields(rep))
    if sim_common.report_dict_interrupted(rep):
        req["state"] = "interrupted"  # an interruption the corners report (no remote state) is the same event: the record must name it
    # Both PDK values this job's report carries, each under a key that says whose it is:
    # the stamp of the machine that RAN the corners (`sim_common.runner_pdk()`, the repo's
    # one reader of it) and, separately, the PDK the submitting CLIENT resolved for itself.
    # Only a state that reached the fleet carries either key, so one that never ran is not
    # counted as a job that reported no stamp (issue #328).
    req["runner_pdk"] = sim_common.runner_pdk(rep)
    req["client_pdk_report"] = (rep.get("provenance") or {}).get("pdk") or {}
    saved_nodes = saved_voltage_nodes(d / "netlist.spice") if initial_nodes else None
    for c in rep.get("corners", []):
        cid = corner_id(c["process"], c["temperature_c"], c["supply_v"]["vset"])
        pt = pts.get(cid)
        if pt is None:
            continue
        art = c.get("artifacts") or {}
        log_text = Path(art["log"]).read_text() if art.get("log") and Path(art["log"]).is_file() else ""
        pt.update({"klt_status": c.get("status"), "runtime_s": c.get("runtime_s"), "ngspice": sim_common.fleet_ngspice(log_text),
                   "meas": {m["name"]: m.get("value") for m in c.get("measurements", [])},
                   "diagnostics": [f"{dg.get('severity')}/{dg.get('code')}: {scrub(dg.get('message', ''), run_dir)[:300]}" for dg in c.get("diagnostics", [])]})
        wp = Path(art["waveform"]) if art.get("waveform") else None
        rawp = Path(art["raw"]) if art.get("raw") else None
        if wp is not None and wp.is_file():
            try:
                wave = qc.load_wave(wp)
            except (ValueError, OSError, EOFError) as e:  # malformed/unreadable waveform: fail this point only
                pt.update({"status": "nonconverged", "invalid_input": True, "reason": f"invalid input: waveform unreadable: {e}"})
                continue
            g = qc.grade(wave, state, c["supply_v"]["vset"], man)
            if raw_check is not None and rawp is not None and rawp.is_file():
                raw_check.append(rawfile_equivalence(rawp, state, c["supply_v"]["vset"], man, g, cid))  # evidence only: the JSON grade stands
        elif rawp is not None and rawp.is_file():
            # The runner kept its rawfile but delivered no JSON (klt skips the conversion of a rawfile over
            # options.waveform_max_bytes): grade the rawfile itself, streamed with bounded memory (issue #679).
            reduced: dict = {}
            try:
                g = grade_raw_cached(rawp, d.parent / "grade-cache", cid, state, c["supply_v"]["vset"], man)
                reduced.update(g.pop("_reduced", {}))
            except (ValueError, OSError, EOFError) as e:
                # the attempt stays visible as a refused rawfile (graded_from + size), with its reason, never a grade
                pt.update({"status": "nonconverged", "invalid_input": True, "graded_from": "rawfile-stream",
                           "raw_bytes": rawp.stat().st_size, "reason": f"invalid input: waveform unreadable: {e}"})
                continue
            wave = reduced or None  # the first points and the settling windows at full resolution
        else:
            pt.update({"status": "nonconverged", "reason": "no waveform retrieved: " + sim_common.classify_error(c, log_text)})
            continue
        pt.pop("reason", None)
        pt.update(g)
        if saved_nodes is not None and wave and wave.get("time") and not g.get("invalid_input") and pt.get("graded_from") != "rawfile-stream":
            pt["initial_sample"] = qc.startup_observation(wave, man, initial_nodes, saved_nodes, pt["supply_v"], resolution_s)
        if g["status"] != "nonconverged":
            iq_meas = pt["meas"].get("iq_trail_neg")
            pt["meas_agree_rel"] = (abs((-iq_meas) - g["i_total_a"]) / abs(g["i_total_a"])) if iq_meas is not None and g.get("i_total_a") else None
        if not wave or not wave.get("time") or g.get("invalid_input"):  # Empty/NaN/inf/ragged samples: no trace, so no NaN/Infinity tokens reach the trace JSON
            continue
        window, in_window = (dense or {}).get(cid), None
        if window:
            if pt.get("graded_from") == "rawfile-stream":
                full, in_window = qc.raw_window(rawp, window[0], window[1], DENSE_MAX)
                wave = qc.merge_waves(wave, full)
            else:
                in_window = sum(window[0] <= x <= window[1] for x in wave["time"])
        nodes, cited = qc.citations(wave, pt)
        trace = thin_uniform(wave, [*TRACE_KEEP, *initial_nodes, *nodes], cited=cited, dense=window)
        traces.setdefault(state, {})[cid] = trace
        if window:
            pt["evidence_window"].update(source=pt.get("graded_from", "waveform json"), samples_in_window=in_window,
                                         samples_kept=sum(window[0] <= x <= window[1] for x in trace["time_s"]))
    return {"requests": req, "points": pts}


def grade_raw_cached(rawp: Path, cache_dir: Path, cid: str, state: str, vf: float, man: dict) -> dict:
    """``iq_checker.grade_raw`` of ``rawp``, kept per rawfile under ``cache_dir`` once it has been streamed.

    A multi-gigabyte rawfile takes minutes to grade, and a run directory is recorded more than once
    (a second ``record`` after a late split was added).  The cache key is the rawfile's path, size and
    content sha256 (never its mtime: a restore can preserve the timestamp of a different waveform), the
    grading inputs (state, supply, the manifest) and the bytes of the two grading modules, so a
    re-downloaded or replaced file, a changed manifest or a changed checker grades again.  Hashing the
    bytes is a sequential read, far cheaper than streaming the waveform through the grader.  The returned dict
    carries the reduced waveform under ``_reduced`` for the caller; nothing is cached for a rawfile
    that could not be read.  A cache that cannot be read or written only costs a re-grade: the
    grade is returned either way.
    """
    h = hashlib.sha256()
    with rawp.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    key = {"path": str(rawp), "size": rawp.stat().st_size, "raw_sha256": h.hexdigest(), "state": state, "vf": vf,
           "manifest_sha256": hashlib.sha256(json.dumps(man, sort_keys=True).encode()).hexdigest(),
           "grader_sha256": [hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest() for m in (qc, sim_common)]}
    cf = cache_dir / (cid.replace("/", "_") + ".json")  # corner ids carry the fleet's "p/t/v" spelling
    try:  # the whole lookup, the existence test included: an inaccessible cache directory raises from is_file()
        cached = json.loads(cf.read_text()) if cf.is_file() else None
    except (ValueError, OSError):  # corrupt or unreadable cache: grade the rawfile again (a cache is never evidence)
        cached = None
    if isinstance(cached, dict) and cached.get("key") == key and isinstance(cached.get("grade"), dict):
        return {**cached["grade"], "_reduced": cached["reduced"]}
    reduced: dict = {}
    g = qc.grade_raw(rawp, state, vf, man, reduced=reduced)
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cf.write_text(json.dumps({"key": key, "grade": g, "reduced": reduced}, default=float))
    except OSError:  # e.g. ENOSPC: the grade is already computed; failing to cache it must not reject the waveform
        try:
            cf.unlink()  # never leave a truncated entry behind
        except OSError:
            pass
    return {**g, "_reduced": reduced}


def rawfile_equivalence(rawp: Path, state: str, vf: float, man: dict, g: dict, cid: str) -> dict:
    """One corner that klt converted AND kept the rawfile for: is the rawfile-stream grade the JSON grade?

    The live check of `iq_checker.grade_raw` on real runner output (issue #679): the whole grade dict
    must be equal, `onset` included, except the provenance keys `grade_raw` adds.
    """
    try:
        gr = qc.grade_raw(rawp, state, vf, man)
    except (ValueError, OSError, EOFError) as e:
        return {"id": cid, "equal": False, "error": f"rawfile unreadable: {e}", "status": g["status"]}
    stripped = {k: v for k, v in gr.items() if k not in RAW_PROV}
    i0, i1 = g.get("i_total_a"), gr.get("i_total_a")
    return {"id": cid, "equal": stripped == g, "status": g["status"], "raw_status": gr.get("status"), "i_total_a": i0, "raw_i_total_a": i1,
            "rel": (abs(i0 - i1) / abs(i0)) if i0 and i1 else None, "raw_sha256": gr.get("raw_sha256"), "raw_points": gr.get("raw_points"),
            "differing_keys": sorted(k for k in set(stripped) | set(g) if stripped.get(k) != g.get(k)) if stripped != g else []}


def stats(vals: list[float]):
    if not vals:
        return None
    return {"n": len(vals), "min": min(vals), "median": statistics.median(vals), "max": max(vals)}


def derive_temp_iq(por: dict, tot: dict) -> dict:
    out = {}
    for cid in tot:
        a, b = por[cid], tot[cid]
        if a["status"] == "ok" and b["status"] == "ok":
            st, why = "ok", ""
        else:
            st = "excluded"
            why = f"por-iq {a['status']}, iq-total {b['status']}"
        if "i_total_a" in a and "i_total_a" in b:
            out[cid] = {"id": cid, "status": st, "reason": why, "temp_iq_a": b["i_total_a"] - a["i_total_a"],
                        "temp_core_attrib_delta_a": b["subcell_a"]["temp_core"] - a["subcell_a"]["temp_core"]}
        else:
            out[cid] = {"id": cid, "status": "excluded", "reason": why or "no value", "temp_iq_a": None}
    return out


def summarize(per: dict, temp: dict) -> dict:
    s = {}
    for state in STATES:
        pts = per[state]["points"]
        counts: dict[str, int] = {}
        for p in pts.values():
            counts[p["status"]] = counts.get(p["status"], 0) + 1
        ok = [p for p in pts.values() if p["status"] == "ok"]
        withval = [p for p in pts.values() if p.get("i_total_a") is not None]
        entry = {"counts": counts, "ok_only": stats([p["i_total_a"] for p in ok]), "all_with_value": stats([p["i_total_a"] for p in withval])}
        if ok:
            hi, lo = max(ok, key=lambda p: p["i_total_a"]), min(ok, key=lambda p: p["i_total_a"])
            entry["worst_corner_max"] = {"id": hi["id"], "i_total_a": hi["i_total_a"]}
            entry["best_corner_min"] = {"id": lo["id"], "i_total_a": lo["i_total_a"]}
        typ = pts.get("tt_27c_3.30v")
        entry["typ_tt_27c_3p30v"] = {"status": typ["status"], "i_total_a": typ.get("i_total_a")} if typ else None
        entry["excluded"] = [{"id": p["id"], "status": p["status"], "why": "; ".join(p.get("nonphysical_reasons", []) + p.get("unsettled_reasons", []) + ([p["reason"]] if p.get("reason") else []))} for p in pts.values() if p["status"] != "ok"]
        attr = {}
        for k in qc.SUBCELLS:
            vals = [p["subcell_a"][k] for p in ok]
            tv = typ["subcell_a"][k] if typ and typ.get("subcell_a") and typ["status"] == "ok" else None
            attr[k] = {"ok_only": stats(vals), "typ_tt_27c_3p30v": tv}
        entry["attribution"] = attr
        entry["sum_vs_direct_max_abs_rel"] = max((abs(p["sum_minus_direct_rel"]) for p in ok), default=None)
        if state == "por-iq":
            entry["contention_a"] = stats([p["contention_a"] for p in ok])
            entry["less_contention_a"] = stats([p["i_total_less_contention_a"] for p in ok])
            entry["contention_worst"] = max(((p["contention_a"], p["id"]) for p in ok), default=None)
        s[state] = entry
    tok = [t for t in temp.values() if t["status"] == "ok"]
    tall = [t for t in temp.values() if t.get("temp_iq_a") is not None]
    ent = {"counts": {"ok": len(tok), "excluded": len(temp) - len(tok)}, "ok_only": stats([t["temp_iq_a"] for t in tok]), "all_with_value": stats([t["temp_iq_a"] for t in tall])}
    if tok:
        ent["worst_corner_max"] = max(((t["temp_iq_a"], t["id"]) for t in tok))
        ent["best_corner_min"] = min(((t["temp_iq_a"], t["id"]) for t in tok))
    ent["typ_tt_27c_3p30v"] = temp.get("tt_27c_3.30v")
    s["temp-iq"] = ent
    return s


def ua(x):
    return "-" if x is None else f"{x * 1e6:.3f}"


def render_md(rec: dict) -> str:
    if rec.get("kind") == NATURAL_KIND:
        return render_natural_md(rec)
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], SLUG, rec["experiment"]["title"])
    L += [f"- **Claim**: {rec['experiment']['claim']}",
          f"- **Variant**: {variant_text(rec.get('dut_source'), rec.get('predecessor_deck_comparison'), rec.get('supersedes'), rec.get('tools'), rec.get('pdk'))}",
          f"- **Netlist provenance**: schematic (`{rec['experiment']['provenance_source']}`)"]
    L += sim_common.render_pdk_tools_repo_state(rec)
    L += deck_comparison_lines(rec.get("predecessor_deck_comparison"))
    L += [f"- **Fleet**: {rec['fleet_note']}",
          f"- **Corner matrix run**: process {', '.join(rec['matrix']['process'])}; temperature {rec['matrix']['temperature_c']} C; supply {rec['matrix']['supply_v']} V -- 45 points per state, 90 total; {rec['matrix']['n_with_value']} points have a settled-window value, {rec['matrix']['n_ok']} are `ok` (full declared grid; no subset).",
          "- **Statistical convention**: N/A (corner-matrix measurement)", ""]
    L += ["## Measurement definitions (exploratory; none is a ratified bound; no ceiling is proposed)"]
    m = rec["definitions"]
    for k, v in m.items():
        L.append(f"- **{k}**: {v}")
    L += ["", "## Per-request fleet submissions", "| state | outcome | job id | instance | lifecycle | runner klt | state | corners |", "|---|---|---|---|---|---|---|---|"]
    for st in STATES:
        r = rec["requests"][st]
        L.append(f"| {st} | {r.get('outcome')} | {r.get('job_id')} | {r.get('instance_type')} | {r.get('lifecycle')} | {r.get('runner_klt_version')} | {r.get('state')} | {r.get('corner_count')} |")
        for a in r.get("failed_earlier_attempts", []):
            L.append(f"|  | earlier attempt: {a} | | | | | | |")
    L.append("")
    S = rec["summary"]
    any_val = any(S[s]["all_with_value"] for s in STATES)
    L += ["## Result summary (uA; I = settled VDD supply current)"]
    if not any_val:
        L += ["**No point produced a value: the grid did not run (see the fleet outcome above).** No result is claimed; the issue stays open."]
    L += ["", "| quantity | n ok / 45 | min | median | max | worst (max) corner | typ tt/27C/3.30V | n incl. flagged | min..max incl. flagged |", "|---|---|---|---|---|---|---|---|---|"]
    for st, label in (("por-iq", "por-iq (RESETn forced low)"), ("temp-iq", "temp-iq (incremental = iq-total - por-iq)"), ("iq-total", "iq-total (direct)")):
        e = S[st]
        ok, al = e["ok_only"], e["all_with_value"]
        typ = e["typ_tt_27c_3p30v"]
        if st == "temp-iq":
            tv = ua(typ["temp_iq_a"]) if typ else "-"
            worst = f"{e['worst_corner_max'][1]} ({ua(e['worst_corner_max'][0])})" if e.get("worst_corner_max") else "-"
            nok = e["counts"]["ok"]
        else:
            tv = ua(typ["i_total_a"]) + (f" ({typ['status']})" if typ and typ["status"] != "ok" else "") if typ else "-"
            worst = f"{e['worst_corner_max']['id']} ({ua(e['worst_corner_max']['i_total_a'])})" if e.get("worst_corner_max") else "-"
            nok = e["counts"].get("ok", 0)
        L.append(f"| {label} | {nok} | {ua(ok and ok['min'])} | {ua(ok and ok['median'])} | {ua(ok and ok['max'])} | {worst} | {tv} | {al['n'] if al else 0} | {ua(al and al['min'])} .. {ua(al and al['max'])} |")
    L.append("")
    L.append("Status counts: " + "; ".join(f"{st}: {S[st]['counts']}" for st in STATES + ["temp-iq"]))
    L += ["", "### Excluded / flagged points (not `ok`), by state"]
    for st in STATES:
        ex = S[st]["excluded"]
        if not ex:
            L.append(f"- {st}: none.")
        for x in ex:
            L.append(f"- {st} `{x['id']}`: **{x['status']}** -- {x['why']}")
    L += ["", "Statistics above are given twice: `ok`-only (columns min/median/max) and over every point that produced a settled-window value, flagged ones included (last column). A non-physical-branch point is excluded from the `ok` statistics ONLY because it shows the documented signature (design/temp_core.md ~l.145-172; issue #86 still open), never because it is large or small.", ""]
    L += ["## Per-sub-cell attribution (ATTRIBUTION ONLY; never summed into iq-total) -- uA, `ok` points", "| state | sub-cell | min | median | max | typ tt/27C/3.30V |", "|---|---|---|---|---|---|"]
    for st in STATES:
        for k, v in S[st]["attribution"].items():
            o = v["ok_only"]
            L.append(f"| {st} | {k} | {ua(o and o['min'])} | {ua(o and o['median'])} | {ua(o and o['max'])} | {ua(v['typ_tt_27c_3p30v'])} |")
    L += ["", "## Direct-vs-attribution-sum discrepancy (iq-total is the direct -i(BVDD); the sum is the four sub-cell ammeters)"]
    for st in STATES:
        d = S[st]["sum_vs_direct_max_abs_rel"]
        L.append(f"- {st}: max |sum - direct| / direct over `ok` points = {('%.3e' % d) if d is not None else 'n/a'}. The deck has no other VDD consumer at the top level, so a small value confirms the instrumentation (KCL), it is not an independent physical result.")
    L += ["- NOTE on temp-iq sign: por-iq includes the forced-reset contention current (see below), which is absent in the released iq-total state, so the incremental temp-iq = iq-total - por-iq is NEGATIVE at every `ok` point. It is reported as measured and is NOT the sensor's own current; the temp_core attribution delta and the por-iq-less-contention figure are the meaningful comparisons.", ""]
    L += ["- temp-iq = iq-total - por-iq is the incremental difference of the two direct measurements, so `por-iq + temp-iq = iq-total` holds by construction for that row; the temp_core attribution delta (temp_core current in iq-total minus in por-iq) is in the JSON twin for comparison.", ""]
    L += ["## How RESETn was held low for por-iq, and the contention current"]
    L.append(rec["definitions"]["por-iq hold"])
    c = S["por-iq"].get("contention_a")
    if c:
        L.append(f"- Contention current i(VRST) (DUT pushing RESETn high against the force; INCLUDED in the por-iq above): min {ua(c['min'])} / median {ua(c['median'])} / max {ua(c['max'])} uA over `ok` points; worst corner {S['por-iq']['contention_worst'][1]}.")
        lc = S["por-iq"]["less_contention_a"]
        L.append(f"- por-iq less contention (VDD current minus i(VRST)): min {ua(lc['min'])} / median {ua(lc['median'])} / max {ua(lc['max'])} uA. Both numbers are reported; neither is a proposed ceiling.")
    else:
        L.append("- No contention data (no `ok` por-iq point).")
    L.append("")
    if rec.get("crosscheck"):
        L += ["## Local cross-check (single corner tt / 27 C / 3.30 V, `--backend local`)", rec["crosscheck"]["text"], ""]
    L += ["## Per-point status (all 45 points per state)"]
    for st in STATES:
        L += ["", f"### {st}", "| point | status | I (uA) | drift | pk-pk | bias_core | por_comparator | por_output_chain | temp_core | sum-direct | contention (uA) | note |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for pt in rec["points"][st].values():
            sc = pt.get("subcell_a") or {}
            note = "; ".join(pt.get("nonphysical_reasons", []) + pt.get("unsettled_reasons", []) + ([pt["reason"]] if pt.get("reason") else []))
            f = lambda x: "-" if x is None else f"{x:.2e}"  # noqa: E731
            L.append(f"| {pt['id']} | {pt['status']} | {ua(pt.get('i_total_a'))} | {f(pt.get('drift_rel'))} | {f(pt.get('pk_pk_rel'))} | {ua(sc.get('bias_core'))} | {ua(sc.get('por_comparator'))} | {ua(sc.get('por_output_chain'))} | {ua(sc.get('temp_core'))} | {f(pt.get('sum_minus_direct_rel'))} | {ua(pt.get('contention_a'))} | {note} |")
    L += ["", "### temp-iq (derived, incremental)", "| point | status | temp-iq (uA) | temp_core attribution delta (uA) | note |", "|---|---|---|---|---|"]
    for t in rec["temp_iq"].values():
        L.append(f"| {t['id']} | {t['status']} | {ua(t.get('temp_iq_a'))} | {ua(t.get('temp_core_attrib_delta_a'))} | {t.get('reason', '')} |")
    L += ["", "## Absent coverage (stated, not hidden)"]
    L += [f"- {a}" for a in rec["absent_coverage"]]
    L += [""] + sim_common.record_footer_lines(rec, "sim/iq-top/run_iq_campaign.py")
    return "\n".join(L)


def render_natural_md(rec: dict) -> str:
    """The natural-reset record (issue #618): the ruled condition, every point with its corner and
    status, per-VDD statistics, and the explicit statement that the quoting VDD is not chosen."""
    S, C, M = rec["summary"], rec["condition"], rec["matrix"]
    st = NATURAL
    r = rec["requests"][st]
    L = [f"# Record {rec['record_id']}", ""]
    L += sim_common.render_record_id_experiment(rec["record_id"], SLUG, rec["experiment"]["title"])
    L += [f"- **Claim**: {rec['experiment']['claim']}",
          f"- **Variant**: {variant_text(rec.get('dut_source'), rec.get('predecessor_deck_comparison'), rec.get('supersedes'), rec.get('tools'), rec.get('pdk'))}, and NO reset clamp anywhere in the deck.",
          f"- **Netlist provenance**: schematic (`{rec['experiment']['provenance_source']}`)"]
    L += sim_common.render_pdk_tools_repo_state(rec)
    L += deck_comparison_lines(rec.get("predecessor_deck_comparison"))
    sg = rec.get("submit_git") or {}
    L += [f"- **Submitted from**: `{sg.get('sha')}` on `{sg.get('branch')}`" + (" (working tree dirty at submit time)" if sg.get("dirty") else " (clean working tree at submit time)"),
          f"- **Fleet**: {rec['fleet_note']}",
          f"- **Corner matrix run**: process {', '.join(M['process'])}; temperature {M['temperature_c']} C; in-reset supply {M['supply_v']} V -- {M['n_points']} points in the natural-reset state; {M['n_with_value']} have a settled-window value, {M['n_ok']} are `ok` (full declared grid; no subset).",
          "- **Statistical convention**: N/A (corner-matrix measurement)", ""]
    L += ["## Ruled condition (issue #618)", f"- **Ruling**: {C['ruling']}", f"- **Status**: {C['status']}",
          f"- **In-reset supply axis**: {C['supply_v']} V. {C['supply_rationale']}",
          f"- **VDD choice**: {C['vdd_choice']}",
          f"- **Ramp history and window**: {C['measurement']} rate {C['rate_v_per_s']:g} V/s, tstop {C['tstop_s']:g} s, tmax {C['tmax_s']:g} s, previous window {C['prev_window_s']} s, trailing (measurement) window {C['trail_window_s']} s.",
          f"- **Load**: PTAT/CTAT open (no Rload, Cload = 0), as in the E10 benches; the DR-005 (b) loads are stated under temp-iq below.", ""]
    L += ["## Measurement definitions (exploratory; none is a ratified bound; no ceiling is proposed)"]
    for k, v in rec["definitions"].items():
        L.append(f"- **{k}**: {v}")
    L += ["", "## Per-request fleet submission", "| state | outcome | job id | instance | lifecycle | runner klt | state | corners |", "|---|---|---|---|---|---|---|---|"]
    L.append(f"| {st} | {r.get('outcome')} | {r.get('job_id')} | {r.get('instance_type')} | {r.get('lifecycle')} | {r.get('runner_klt_version')} | {r.get('state')} | {r.get('corner_count')} |")
    for a in r.get("failed_earlier_attempts", []):
        L.append(f"|  | earlier attempt: {a} | | | | | | |")
    L.append("")
    any_val = bool(S["all_with_value"])
    L += ["## Result summary (uA; I = settled VDD supply current in natural reset, RESETn asserted throughout the window)"]
    if not any_val:
        L += ["**No point produced a value: the grid did not run (see the fleet outcome above).** No result is claimed; the issue stays open."]
    L += ["", "| VDD | n ok / n | min | median | max | worst (max) corner | n incl. flagged | min..max incl. flagged |", "|---|---|---|---|---|---|---|---|"]
    for v, e in S["per_supply"].items():
        ok, al = e["ok_only"], e["all_with_value"]
        worst = f"{e['worst_corner_max']['id']} ({ua(e['worst_corner_max']['i_total_a'])})" if e.get("worst_corner_max") else "-"
        nok = e["counts"].get("ok", 0)
        L.append(f"| {v} V | {nok} / {e['n']} | {ua(ok and ok['min'])} | {ua(ok and ok['median'])} | {ua(ok and ok['max'])} | {worst} | {al['n'] if al else 0} | {ua(al and al['min'])} .. {ua(al and al['max'])} |")
    ok, al = S["ok_only"], S["all_with_value"]
    worst = f"{S['worst_corner_max']['id']} ({ua(S['worst_corner_max']['i_total_a'])})" if S.get("worst_corner_max") else "-"
    L.append(f"| all | {S['counts'].get('ok', 0)} / {S['n']} | {ua(ok and ok['min'])} | {ua(ok and ok['median'])} | {ua(ok and ok['max'])} | {worst} | {al['n'] if al else 0} | {ua(al and al['min'])} .. {ua(al and al['max'])} |")
    L.append("")
    L.append("Status counts: " + "; ".join(f"{k}: {v}" for k, v in sorted(S["counts"].items())) + ". Per VDD: " + "; ".join(f"{v} V {e['counts']}" for v, e in S["per_supply"].items()))
    L += ["", "### Excluded / flagged points (not `ok`)"]
    if not S["excluded"]:
        L.append("- none.")
    for x in S["excluded"]:
        L.append(f"- `{x['id']}`: **{x['status']}** -- {x['why']}")
    L += ["", "Statistics are given twice: `ok`-only and over every point that produced a settled-window value, flagged ones included. A point is excluded from the `ok` statistics ONLY by the documented checks (settling, RESETn assertion, the non-physical-branch signature), never because it is large or small.", ""]
    rn, pr = S.get("resetn_trail_max_v"), S.get("por_raw_trail_max_v")
    L += ["## RESETn stayed asserted (the state check, over the `ok` points)",
          f"- Largest trailing-window maximum of v(RESETn) over the `ok` points: {('%.3g V' % rn) if rn is not None else 'n/a'} (limit {C['reset_low_max_v']:g} V).",
          f"- Largest trailing-window maximum of the comparator output v(xdut.por_raw) over the `ok` points: {('%.3g V' % pr) if pr is not None else 'n/a'} (descriptive).",
          "- No force source is in the deck: RESETn is low because the block is below its rising threshold, which is what the historical forced bench could not measure.", ""]
    L += ["## Per-sub-cell attribution (ATTRIBUTION ONLY; never summed into the total) -- uA, `ok` points", "| VDD | bias_core min..max | por_comparator min..max | por_output_chain min..max | temp_core min..max |", "|---|---|---|---|---|"]
    rng = lambda s: "-" if not s else f"{ua(s['min'])} .. {ua(s['max'])}"  # noqa: E731
    for v in S["per_supply"]:
        L.append(f"| {v} V | " + " | ".join(rng(S["attribution"][k]["per_supply"].get(v)) for k in qc.SUBCELLS) + " |")
    L.append(f"| all | " + " | ".join(rng(S["attribution"][k]["ok_only"]) for k in qc.SUBCELLS) + " |")
    d = S["sum_vs_direct_max_abs_rel"]
    L += ["", f"- Direct-vs-attribution-sum discrepancy: max |sum - direct| / direct over `ok` points = {('%.3e' % d) if d is not None else 'n/a'} (a KCL check on the instrumentation, not an independent physical result).", ""]
    L += ["## temp-iq per the same ruling: the RELEASED temp_core supply current (read from the committed iq-total records, not re-simulated here)", rec["temp_iq_definition"], ""]
    L += ["| source record | points key | DUT git | n ok / n | min | median | max | worst (max) corner |", "|---|---|---|---|---|---|---|---|"]
    for label, e in rec["released_temp_core"].items():
        if "error" in e:
            L.append(f"| `{e['record']}` ({label}) | - | - | unreadable: {e['error']} | | | | |")
            continue
        o = e["ok_only"]
        w = f"{e['worst_corner_max'][1]} ({ua(e['worst_corner_max'][0])})" if e.get("worst_corner_max") else "-"
        g = e.get("git") or {}
        L.append(f"| `{e['record']}` ({label}) | `{e['points_key']}` | {g.get('sha')} ({g.get('branch')}) | {e['n_ok']} / {e['n_points']} | {ua(o and o['min'])} | {ua(o and o['median'])} | {ua(o and o['max'])} | {w} |")
    L += ["", "These are attribution figures (the vstemp ammeter of the same deck), reported with their shared-bias boundary and loads as the definition requires; they are not a proposed ceiling, and the `ok` sets they come from are the iq-total records' own (DR-006 TBD-6, issue #619).", ""]
    if rec.get("crosscheck"):
        L += ["## Local cross-check (single corner tt / 27 C at the top in-reset supply, `--backend local`)", rec["crosscheck"]["text"], ""]
    L += [f"## Per-point status (all {M['n_points']} points)", "", "| point | status | I (uA) | RESETn max (mV) | POR_RAW max (V) | drift | pk-pk | bias_core | por_comparator | por_output_chain | temp_core | note |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for pt in rec["points"][st].values():
        sc = pt.get("subcell_a") or {}
        note = "; ".join(pt.get("nonphysical_reasons", []) + pt.get("unsettled_reasons", []) + ([pt["reason"]] if pt.get("reason") else []))
        f = lambda x: "-" if x is None else f"{x:.2e}"  # noqa: E731
        rn_ = f"{pt['resetn_trail_max_v'] * 1e3:.3f}" if pt.get("resetn_trail_max_v") is not None else "-"
        pr_ = f(pt.get("por_raw_trail_max_v"))
        L.append(f"| {pt['id']} | {pt['status']} | {ua(pt.get('i_total_a'))} | {rn_} | {pr_} | {f(pt.get('drift_rel'))} | {f(pt.get('pk_pk_rel'))} | {ua(sc.get('bias_core'))} | {ua(sc.get('por_comparator'))} | {ua(sc.get('por_output_chain'))} | {ua(sc.get('temp_core'))} | {note} |")
    L += ["", "## Absent coverage (stated, not hidden)"]
    L += [f"- {a}" for a in rec["absent_coverage"]]
    L += ["", f"## Not proposed", rec["not_proposed"], ""]
    L += sim_common.record_footer_lines(rec, "sim/iq-top/run_iq_campaign.py")
    return "\n".join(L)


XC_TOLERANCE = 0.02  # |fleet - local| / local at or below this counts as the cross-check agreeing


def absent(pdk_d: dict, xc_agreed: bool = False) -> list[str]:
    """Five static limitations plus the one that depends on what this run observed.

    The PDK entry used to be a literal claiming the runner never reports its PDK commit.
    It does report one -- so the claim was stated, not observed, and went stale into
    append-only records that can no longer be corrected (issue #328).  Its replacement
    then declined to make the pin comparison, which issue #333 made available.  Both
    halves are derived from this record's own `pdk` block now, through the shared
    renderer (`sim_common.fleet_pdk_sentence()`, issue #368), which also states what
    the commit comparison does not establish and closes on the evidence this record
    does have: the local cross-check, but only when a local value was actually compared with
    a fleet value and agreed (``xc_agreed``); a rejected, unusable or disagreeing probe is not evidence.
    """
    return [
        "Constant-VDD settled current only: supply-ramp behavior (inrush, release timing) is sim/supply-ramp-top, not measured here.",
        "No ll/hh passive-skew axis and no mismatch Monte Carlo: this is the {tt,ss,ff,sf,fs} x temperature x supply corner grid only.",
        "PTAT/CTAT are left open (no output buffer exists), so no sensor-output load current is included in temp-iq.",
        "MASSIST's current is inside the por_output_chain attribution; it is not separated from the rest of that sub-cell here.",
        "No numeric ceiling is proposed; a follow-on decision record would use these records as evidence (DR-003 TBD-4/5/6).",
        sim_common.fleet_pdk_sentence(
            pdk_d, "agreement with the local cross-check is this record's only evidence"
                   " on the library itself" if xc_agreed
            else "no local cross-check agreed with a fleet value in this record, so the fleet waveforms are its only evidence on the library itself"),
    ]


DEFS = {
    "state definitions": "por-iq = RESETn asserted (low), directly simulated; iq-total = natural released state, directly simulated in its own run (never a sum); temp-iq = iq-total - por-iq, labelled incremental.",
    "por-iq hold": "- RESETn is a DUT output (releases by itself above VPOR-rise), so the por-iq testbench (`testbench/tb_temp_por_iq_por.sch`) forces it low with a 0 V voltage source VRST from RESETn to VSS for the whole run. The DUT netlist is untouched. VRST's current is not part of the VDD measurement; the output stage's contention against it IS inside -i(BVDD) and is read as i(VRST).",
    "measurement": "transient from a physical 0 V start, VDD = min(final, 1e4 V/s * t), held to 30 ms; I = -i(BVDD) time-averaged over the trailing 25-30 ms window.",
    "settling": "ok only if trailing-window mean is within 1% of the 20-25 ms window mean, trailing pk-pk <= 2% of the mean, VDD within 5 mV of target, and the asked-for state holds (iq-total: RESETn > 0.8*VDD; por-iq: RESETn <= 50 mV). Otherwise `unsettled`.",
    "non-physical-branch": "any saved node outside [-0.3 V, VDD+0.5 V] in the trailing window, settled total current <= 0, or a settled sub-cell current < -1 nA (the issue #19/#22/#86 signature documented in design/temp_core.md ~l.145-172). Applied identically in both states.",
    "nonconverged": "klt/ngspice produced no waveform for the point, or the run ended before the trailing window.",
    "attribution": "four 0 V ammeters in series with each sub-cell's VDD pin, inserted by the driver in the generated deck (electrically ideal; same deck both states).",
}

DEFS_NATURAL = {
    "state": "por-iq-natural = natural reset: RESETn asserted because VDD is held below the POR rising threshold. NO force source is in the deck (the historical forced bench and its i(VRST) contention do not apply); temp_core.EN follows RESETn, so the sensor is off.",
    "reset check": f"`ok` requires RESETn to stay <= {qc.RESET_LOW_MAX_V:g} V for the WHOLE trailing (measurement) window, checked on the saved v(resetn) maximum, never assumed from VDD: a corner that releases inside the window is `unsettled` whatever its current. The comparator's own v(xdut.por_raw) maximum over the window is reported per point as description only.",
    "measurement": DEFS["measurement"],
    "settling": "the same settling and physicality rules as the historical states (1 % window-to-window drift, 2 % trailing pk-pk, 5 mV VDD tolerance, node bounds [-0.3 V, VDD+0.5 V], settled current > 0, sub-cell current >= -1 nA).",
    "nonconverged": DEFS["nonconverged"],
    "attribution": DEFS["attribution"],
}


def run_states(meta: dict) -> list[str]:
    """The states a run submitted, which must form ONE record shape: the historical two-state
    campaign, or the natural-reset run on its own (its grid and record differ)."""
    states = list(meta.get("states", STATES))
    if states not in (STATES, [NATURAL]):
        raise SystemExit(f"run {meta.get('run_id')} holds states {states}: record the natural-reset run on its own (`run --state {NATURAL}`)")
    return states


def summarize_natural(pts: dict) -> dict:
    """Per-supply and overall statistics of the natural-reset grid, `ok`-only and all-with-value."""
    by_v: dict[float, list[dict]] = {}
    for p in pts.values():
        by_v.setdefault(p["supply_v"], []).append(p)

    def block(items):
        ok = [p for p in items if p["status"] == "ok"]
        withval = [p for p in items if p.get("i_total_a") is not None]
        b = {"n": len(items), "counts": {}, "ok_only": stats([p["i_total_a"] for p in ok]), "all_with_value": stats([p["i_total_a"] for p in withval])}
        for p in items:
            b["counts"][p["status"]] = b["counts"].get(p["status"], 0) + 1
        if ok:
            hi, lo = max(ok, key=lambda p: p["i_total_a"]), min(ok, key=lambda p: p["i_total_a"])
            b["worst_corner_max"], b["best_corner_min"] = {"id": hi["id"], "i_total_a": hi["i_total_a"]}, {"id": lo["id"], "i_total_a": lo["i_total_a"]}
        return b

    s = block(list(pts.values()))
    s["per_supply"] = {f"{v:g}": block(by_v[v]) for v in sorted(by_v)}
    ok = [p for p in pts.values() if p["status"] == "ok"]
    s["excluded"] = [{"id": p["id"], "status": p["status"], "why": "; ".join(p.get("nonphysical_reasons", []) + p.get("unsettled_reasons", []) + ([p["reason"]] if p.get("reason") else []))} for p in pts.values() if p["status"] != "ok"]
    s["attribution"] = {k: {"ok_only": stats([p["subcell_a"][k] for p in ok]), "per_supply": {f"{v:g}": stats([p["subcell_a"][k] for p in by_v[v] if p["status"] == "ok"]) for v in sorted(by_v)}} for k in qc.SUBCELLS}
    s["sum_vs_direct_max_abs_rel"] = max((abs(p["sum_minus_direct_rel"]) for p in ok), default=None)
    # the evidence that reset held and the comparator agreed, over the `ok` points
    s["resetn_trail_max_v"] = max((p["resetn_trail_max_v"] for p in ok), default=None)
    pr = [p["por_raw_trail_max_v"] for p in ok if p.get("por_raw_trail_max_v") is not None]
    s["por_raw_trail_max_v"] = max(pr) if pr else None
    return s


def released_temp_core(man: dict) -> dict:
    """The released temp_core supply current (the ruled temp-iq) from each committed iq-total
    record named in experiment.json -- read, not re-simulated (#619 owns that grid)."""
    out = {}
    src = man["natural_reset"]["released_sources"]
    for label, path_key, key_key in (("current_dut", "current_dut", "current_dut_key"), ("pre_455_dut", "pre_455_dut", "pre_455_dut_key")):
        rel = src[path_key]
        try:
            src_rec = json.loads((REPO_ROOT / rel).read_text())
            pts = src_rec["points"][src[key_key]]
        except (OSError, ValueError, KeyError) as e:
            out[label] = {"record": rel, "error": f"{type(e).__name__}: {e}"}
            continue
        ok = [(cid, p["subcell_a"]["temp_core"]) for cid, p in pts.items() if p.get("status") == "ok" and p.get("subcell_a")]
        vals = [v for _, v in ok]
        out[label] = {"record": rel, "points_key": src[key_key], "git": src_rec.get("git"), "n_points": len(pts), "n_ok": len(ok),
                      "ok_only": stats(vals), "worst_corner_max": max(((v, cid) for cid, v in ok), default=None)}
    return out


def absent_natural(pdk_d: dict, man: dict, crosschecked: bool, attempted: bool = False) -> list[str]:
    """What the natural-reset record does not cover (stated, not hidden)."""
    nr = man["natural_reset"]
    out = [
        "Constant-VDD settled current only, on the E10 ramp history (10 kV/s from 0 V, then held): no slow-ramp, inrush or brown-out current is measured here (sim/supply-ramp-top, sim/brownout-top).",
        "No ll/hh passive-skew axis and no mismatch Monte Carlo: the {tt,ss,ff,sf,fs} x temperature x in-reset-supply grid only. A mismatch draw whose rising threshold lies below a swept point is not represented.",
        f"The in-reset supply axis {', '.join(f'{v:g}' for v in nr['supply_v'])} V is a predeclared sweep below DR-004's provisional VPOR-up,min, not a ruled value: {nr['vdd_choice']}",
        "No por-iq ceiling, no temp-iq ceiling and no in-reset VDD is proposed; DR-006 TBD-6 (iq-total) is untouched.",
        "The released temp_core (temp-iq) figures are READ from the committed iq-total records named in experiment.json, not re-simulated in this run; a whole-block released-current grid on the current DUT is issue #619.",
        "PTAT/CTAT are left open (no output buffer exists) in every state quoted, so no sensor-output load current is included; MASSIST's current is inside the por_output_chain attribution and is not separated.",
        sim_common.fleet_pdk_sentence(
            pdk_d, "agreement with the local cross-check is this record's only evidence on the library itself" if crosschecked
            else "this record has no local cross-check, so the fleet waveforms are its only evidence on the library itself"),
    ]
    if not crosschecked and attempted:
        out.insert(0, "No local cross-check agreed with a fleet value: every local probe was rejected, returned no usable waveform, had no fleet value to compare with, or disagreed (see the Local cross-check section), so no fleet value is cross-checked against a local engine.")
    elif not crosschecked:
        out.insert(0, "No local cross-check: the single-corner local probe did not finish inside the submit worker's time limit (a shared dispatch host, not a simulation box), so no fleet value is cross-checked against a local engine.")
    return out


def cmd_record(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    meta = json.loads((run_dir / "run.json").read_text())
    states = run_states(meta)
    natural_only = states == [NATURAL]
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    git_info = cr.git_state()
    now = datetime.now(timezone.utc)
    record_id = f"{now:%Y%m%d}-{now:%H%M%S}-{git_info['sha']}"
    rate = man["measurement"]["rate_v_per_s"]
    rec_dir, snap_dir = HERE / "records", HERE / "netlist-snapshots" / record_id
    corners_dir = evidence_store.stage_dir_for(SLUG, record_id)  # git-ignored scratch; stored below
    sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", corners_dir, snap_dir, evidence_store.manifest_path(SLUG, record_id)))
    traces: dict = {}
    per = {st: analyze_state(st, run_dir, man, traces) for st in states}
    temp = None if natural_only else derive_temp_iq(per["por-iq"]["points"], per["iq-total"]["points"])
    summary = summarize_natural(per[NATURAL]["points"]) if natural_only else summarize(per, temp)
    corners_dir.mkdir(parents=True)
    snap_dir.mkdir(parents=True)
    for st in states:
        d = run_dir / st / sim_common.rate_tag(rate)
        for name in ("netlist.spice", "request.json"):
            if (d / name).is_file():
                (snap_dir / f"{st}.{name}").write_text(scrub((d / name).read_text(), run_dir))
        stage_klt_outputs(d, run_dir, corners_dir, st)
        if st in traces:
            with gzip.open(corners_dir / f"{st}.traces.json.gz", "wt") as fh:
                json.dump(traces[st], fh)
    deck_cmp = None
    if args.supersedes and all((snap_dir / f"{st}.netlist.spice").is_file() for st in states):
        deck_cmp = predecessor_deck_comparison(args.supersedes, {f"{st}.netlist.spice": (snap_dir / f"{st}.netlist.spice").read_text() for st in states})
    # local cross-check (one corner per state, at that state's probe supply)
    xc = None
    parts = []
    compared, agreed = [], []  # states whose local value was actually set against a fleet value / matched within tolerance
    host_ng = sim_common.host_ngspice_tag()
    for st in states:
        xp = run_dir / "crosscheck" / STATE_TAG[st] / "report.json"
        if not xp.is_file():
            continue
        pv = probe_supply(man, st)
        probe_dut = xp.parent / "dut_source.json"  # written by crosscheck: which DUT the probe ran
        try:
            probe_meta = json.loads(probe_dut.read_text())
        except (OSError, ValueError):
            probe_meta = {}
        probe_sha = probe_meta.get("sha256")
        run_sha = (meta.get("dut_source") or {}).get("sha256")
        if run_sha and probe_sha != run_sha:
            parts.append(f"{st}: local probe NOT used -- it ran DUT {probe_sha or 'of unrecorded source'}, not the submitted run's {run_sha}.")
            continue
        if not run_sha and not probe_meta.get("verified_against_run_decks"):  # legacy run: the probe must carry deck evidence
            parts.append(f"{st}: local probe NOT used -- the run recorded no DUT hash and the probe did not prove its DUT against a deck the run saved.")
            continue
        try:
            xrep = json.loads(xp.read_text())
        except json.JSONDecodeError:
            parts.append(f"{st}: local probe produced no JSON.")
            continue
        xcor = (xrep.get("corners") or [None])[0]
        if not xcor or not (xcor.get("artifacts") or {}).get("waveform"):
            parts.append(f"{st}: local probe returned no waveform ({xcor and xcor.get('status')}); UNRESOLVED -- the local {host_ng} probe produced no usable result for this state, so this state has NO local cross-check and the fleet value for tt/27C/{pv:.2f}V is not cross-checked.")
            continue
        try:
            g = qc.grade(qc.load_wave(Path(xcor["artifacts"]["waveform"])), st, pv, man)
        except (ValueError, OSError, EOFError) as e:
            parts.append(f"{st}: local probe waveform invalid ({e}); no cross-check.")
            continue
        fl = per[st]["points"].get(corner_id("tt", 27, pv), {})
        txt = f"{st}: local {host_ng} status **{g['status']}**, I = {ua(g.get('i_total_a'))} uA"
        if "contention_a" in g:
            txt += f", contention {ua(g['contention_a'])} uA"
        if fl.get("i_total_a") is not None and g.get("i_total_a"):
            rel = abs(fl["i_total_a"] - g["i_total_a"]) / abs(g["i_total_a"])
            compared.append(st)
            if rel <= XC_TOLERANCE:
                agreed.append(st)
            txt += f"; fleet {fl.get('ngspice') or ''} status {fl['status']}, I = {ua(fl['i_total_a'])} uA; |fleet - local|/local = {rel:.3%} (tolerance for 'matches': {XC_TOLERANCE:.0%}, stated here because the engines differ: {host_ng} local vs the fleet runner's)"
        else:
            txt += "; no fleet value for this point to compare with (fleet did not return it), so this probe is the only value for the typical corner and is NOT a cross-check of anything"
        parts.append(txt + ".")
    if parts:
        xc = {"text": " ".join(parts)}
    xc_agreed = bool(compared) and len(agreed) == len(compared)  # independent of any diagnostic text in `xc`
    all_pts = [p for st in states for p in per[st]["points"].values()]
    # This record states the fleet/host split in its own top-level `fleet_note` (jobs included)
    # and names its DUT in `Netlist provenance`, so the shared notes are not repeated in `tools`.
    pdk_d, tools_d = sim_common.record_pdk_tools(
        pdk, pin, meta, all_pts, [per[s]["requests"] for s in states],
        fleet_note=None, xschem_note=None,
    )
    pdk_d.update(sim_common.fleet_pdk_fields(
        (per[s]["requests"].get("runner_pdk") for s in states), pin))
    jobs = [per[s]["requests"].get("job_id") for s in states]
    fleet_note = (f"batch jobs {jobs}; runner klt {tools_d['fleet_runner_klt']}; fleet ngspice {tools_d['fleet_ngspice']}; client {meta['klt_client']}; "
                  "client/runner version skew accepted with batch.runner_version_check=warn")
    art_manifest, art_summary = evidence_store.store_or_exit(SLUG, record_id, corners_dir)
    links_tail = {"netlist_snapshots": f"sim/iq-top/netlist-snapshots/{record_id}/",
                  "artifact_manifest": str(art_manifest.relative_to(REPO_ROOT)) if art_manifest else None,
                  "artifact_summary": str(art_summary.relative_to(REPO_ROOT)) if art_summary else None,
                  "json": f"sim/iq-top/records/{record_id}.json", "record": f"sim/iq-top/records/{record_id}.md"}
    common = {
        "record_id": record_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(), "supersedes": args.supersedes,
        "dut_source": meta.get("dut_source") or {**WORKING_TREE_DUT, "sha256": None},
        "predecessor_deck_comparison": deck_cmp,
        "pdk": pdk_d,
        "tools": tools_d,
        "git": git_info, "fleet_note": fleet_note,
        "requests": {s: per[s]["requests"] for s in states}, "points": {s: per[s]["points"] for s in states},
        "summary": summary, "crosscheck": xc,
    }
    if natural_only:
        nr = man["natural_reset"]
        m = man["measurement"]
        record = {
            **common,
            "kind": NATURAL_KIND,
            "submit_git": meta.get("git"),  # the revision the fleet request was built from
            "experiment": {"slug": SLUG, "title": nr["title"], "claim": nr["claim"], "provenance": "schematic",
                           "provenance_source": "sim/iq-top/testbench/tb_temp_por_iq_por_nat.sch (DUT: design/netlist/temp_por_top.spice, the committed export of design/temp_por_top.sch)",
                           "statistical_convention": "N/A (corner-matrix measurement, not a distribution claim)"},
            "condition": {"ruling": nr["ruling"], "supply_v": nr["supply_v"], "supply_rationale": nr["supply_rationale"], "vdd_choice": nr["vdd_choice"],
                          "measurement": nr["measurement"], "process": man["corners"]["process"], "temperature_c": man["corners"]["temperature_c"],
                          "rate_v_per_s": m["rate_v_per_s"], "tstop_s": m["tstop_s"], "tmax_s": m["tmax_s"], "prev_window_s": m["prev_window_s"],
                          "trail_window_s": m["trail_window_s"], "reset_low_max_v": qc.RESET_LOW_MAX_V, "status": nr["status"]},
            "temp_iq_definition": nr["temp_iq_definition"],
            "released_temp_core": released_temp_core(man),
            "matrix": {"process": man["corners"]["process"], "temperature_c": man["corners"]["temperature_c"], "supply_v": nr["supply_v"],
                       "n_points": len(grid(man, NATURAL)), "n_with_value": sum(1 for p in all_pts if p.get("i_total_a") is not None),
                       "n_ok": sum(1 for p in all_pts if p["status"] == "ok")},
            "definitions": DEFS_NATURAL, "absent_coverage": absent_natural(pdk_d, man, xc_agreed, xc is not None), "not_proposed": nr["not_proposed"],
            "links": {"testbench": "sim/iq-top/testbench/tb_temp_por_iq_por_nat.sch", "manifest": "sim/iq-top/experiment.json",
                      "driver": "sim/iq-top/run_iq_campaign.py", "checker": "sim/iq-top/iq_checker.py", **links_tail},
        }
        md = render_natural_md(record)
    else:
        record = {
            **common,
            "experiment": {k: man[k] for k in ("slug", "title", "claim", "provenance", "provenance_source", "statistical_convention")},
            "matrix": {**man["corners"], "n_points_per_state": 45, "n_with_value": sum(1 for p in all_pts if p.get("i_total_a") is not None), "n_ok": sum(1 for p in all_pts if p["status"] == "ok")},
            "definitions": DEFS, "temp_iq": temp, "absent_coverage": absent(pdk_d, xc_agreed),
            "links": {"testbench_por": "sim/iq-top/testbench/tb_temp_por_iq_por.sch", "testbench_total": "sim/iq-top/testbench/tb_temp_por_iq_total.sch", "manifest": "sim/iq-top/experiment.json",
                      "driver": "sim/iq-top/run_iq_campaign.py", "checker": "sim/iq-top/iq_checker.py", **links_tail},
        }
        md = render_md(record)
    rec_dir.mkdir(parents=True, exist_ok=True)
    (rec_dir / f"{record_id}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=float) + "\n")
    (rec_dir / f"{record_id}.md").write_text(md)
    print(f"record {record_id}: {record['matrix']['n_ok']} ok / {len(all_pts)}, {record['matrix']['n_with_value']} with value; dirty={git_info['dirty']}")
    return 0


# --------------------------------------------------------------------------
# selftest
# --------------------------------------------------------------------------


def cmd_selftest(args) -> int:
    man = sim_common.load_manifest(MANIFEST)
    git_info = cr.git_state()
    now = datetime.now(timezone.utc)
    record_id = sim_common.selftest_record_id(now, git_info["sha"])
    (HERE / "selftest").mkdir(exist_ok=True)
    rows = qc.run_selftest(man, HERE / "selftest")
    ok = all(r["ok"] for r in rows)
    # re-grade the committed fixtures from disk: the on-disk waveform is the evidence
    again = {}
    for name, state, vf in (("settled_constant_total", "iq-total", 3.3), ("drifting_total", "iq-total", 3.3), ("settled_constant_por_natural", NATURAL, 2.68)):
        w = qc.load_wave(HERE / "selftest" / f"{name}.wave.json")
        again[name] = qc.grade(w, state, vf, man)["status"]
    ok = ok and again["settled_constant_total"] == "ok" and again["drifting_total"] == "unsettled" and again["settled_constant_por_natural"] == "ok"
    doc = {"record_id": record_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(), "supersedes": args.supersedes,
           "kind": "settling/physicality checker self-test (synthetic currents, no simulation)", "git": git_info, "cases": rows, "fixtures_regraded_from_disk": again, "overall_pass": ok}
    L = [f"# Record {record_id}", "", f"- **Record ID**: {record_id}", "- **Experiment**: `iq-top` -- settling/physicality checker self-test",
         "- **Claim**: proves `iq_checker.py` does not pass a drifting or non-released current as settled, does pass a clean constant one (so it is not vacuous), and (issue #618) grades a natural-reset trace WITHOUT a force-current vector while rejecting one that releases inside the window -- on synthetic currents with known answers. No simulation involved; the campaign records use the same code and thresholds (`experiment.json` `measurement`).",
         f"- **Repo state**: `{git_info['sha']}` on `{git_info['branch']}`" + (" (working tree dirty at run time)" if git_info["dirty"] else " (clean working tree)"),
         "- **Netlist provenance**: synthetic waveforms generated by `iq_checker.synth()`; three are committed under `sim/iq-top/selftest/`.", "",
         "| case | state | expected | got | drift | pk-pk | ok | reasons |", "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        f = lambda x: "-" if x is None else f"{x:.3e}"  # noqa: E731
        L.append(f"| {r['case']} | {r['state']} | {r['expected']} | {r['got']} | {f(r['drift_rel'])} | {f(r['pk_pk_rel'])} | {'yes' if r['ok'] else 'NO'} | {'; '.join(r['reasons']) or '-'} |")
    L += ["", f"Committed fixtures re-read from disk and re-graded: {again}."]
    L += sim_common.selftest_footer_lines(doc, ok, "sim/iq-top/run_iq_campaign.py selftest")
    sim_common.write_selftest_record(HERE / "records", record_id, doc, L)
    print(f"selftest record {record_id}: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 2


def dut_args(parser: argparse.ArgumentParser) -> None:
    """`--dut-revision` / `--dut-sha256`: run the DUT as committed at a revision (issue #679)."""
    parser.add_argument("--dut-revision", help=f"run {DUT_PATH} as committed at this git revision instead of the working tree's copy "
                        "(the circuit is whatever that revision holds; whether it matches a predecessor's deck is shown by the deck comparison)")
    parser.add_argument("--dut-sha256", help="refuse unless the selected DUT bytes hash to this sha256 (the predecessor's recorded DUT hash)")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--state", action="append", choices=ALL_STATES, help=f"submit one state (default: the two historical states; {NATURAL} is its own run and record)")
    r.add_argument("--jobs", type=int, default=2)
    r.add_argument("--run-id")
    r.add_argument("--retry-failed", action="store_true")
    sim_common.add_capacity_wait_arg(r)
    r.add_argument("--allow-dirty", action="store_true", help="submit from a dirty tree (debugging only; such a run's source revision does not resolve)")
    dut_args(r)
    x = sub.add_parser("crosscheck")
    x.add_argument("--run-id", required=True)
    x.add_argument("--state", action="append", choices=ALL_STATES)
    dut_args(x)
    c = sub.add_parser("record")
    c.add_argument("--run-id", required=True)
    sim_common.add_record_args(c)
    s = sub.add_parser("selftest")
    sim_common.add_record_args(s)
    args = ap.parse_args(argv)
    return {"run": cmd_run, "crosscheck": cmd_crosscheck, "record": cmd_record, "selftest": cmd_selftest}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
