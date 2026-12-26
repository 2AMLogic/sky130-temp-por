#!/usr/bin/env python3
"""Shared helpers for the bespoke `sim/*/run_*.py` experiment scripts.

`sim/bin/corner-run.py` drives exactly one deterministic deck per PVT point.
An experiment about a *distribution* (local mismatch, global process Monte
Carlo) needs the same deck resampled N times at a single process point, which
is a different axis -- those experiments ship a bespoke `run_*.py` script
instead of an `experiment.json` (see `sim/pnp-mismatch/run_pnp_mismatch.py`),
but still reuse `corner-run.py`'s PDK resolution, pin enforcement, xschem
netlisting, and tool-version/git-provenance helpers by import.

Ported from sky130-bandgap/sim/bin/sim_common.py (issue #17), **trimmed** to
the generically-reusable subset -- this file is ~700 lines in the precedent
because it accumulated helpers specific to that repo's own bandgap-core
resistor-array/trim topology (`chain_lines()`, `r1_segments_um()`,
`r2_segments_um()`, `substitute_arrays()`, `TARGET_LINES`, `load_base_body()`,
`dc_temp_sweep_control()`, `build_deck()`) across many follow-on
characterization issues that repo has and this repo does not yet have. None
of that is generic PDK/harness machinery -- it is keyed to bandgap-core's own
netlist node names (`VOUT`, `VBQ`, `VB`, `VA`) and its chained-resistor-array
trim ladder, which this repo's `bias_core`/`temp_core`/`por_*` cells do not
have. Porting it here would be dead code, not infrastructure; if a future
characterization issue for this repo needs the same pattern (e.g. this
repo's own resistor legs), port the relevant pieces then, against this
repo's own netlist, rather than carrying gf180/bandgap-shaped code that
nothing here calls.

Kept below (all repo/circuit-generic, actually used by
`sim/pnp-mismatch/run_pnp_mismatch.py`, `sim/bias-core-op-branch/run_op_branch.py`,
and/or `corner-run.py` itself):

    load_corner_run()    the importlib shim that loads corner-run.py (its
                          filename has a dash, so it can't be `import`ed
                          normally); one copy per process, like `import`
    render_log()            the shared `.log` tail-formatting skeleton,
                          called directly by both bespoke scripts (inline
                          in `run_op_branch.py`; from inside
                          `run_pnp_mismatch.py`'s own local `write_log()`)
    render_record_id_experiment() the `Record ID` + `Experiment` lines
                          shared verbatim across every bespoke script's
                          (and `corner-run.py`'s) `render_record()`
    render_pdk_tools_repo_state() the `PDK` (pin-state ternary) + `Tools` +
                          `Repo state` (dirty-tree ternary) lines from the
                          same block
    add_common_args()      adds the `--author`/`--supersedes`/`--timeout`/
                          `--allow-pdk-mismatch`/`--dry-run` flags (and
                          `--samples` when requested) a bespoke script's
                          `parse_args()` needs
    add_capacity_wait_arg()/CAPACITY_WAIT_DEFAULT
                          the ONE declaration of `--wait-for-capacity`, the
                          CLI surface of `batch.capacity_wait_s`, callable on
                          a top-level parser or a `run` subparser; eleven
                          runners declared it by hand under two names with
                          two defaults before issue #339
    say()/rate_tag()/scrub()/usable_report()/
    report_usable()/submit_request()
                          batch-fleet campaign-runner helpers shared by
                          por-comparator-thresholds and supply-ramp-top
    open_run()/fan_out()/refuse_unsubmittable()
                          the campaign submit bootstrap every fleet
                          `cmd_run` opens with: the run id + run-directory
                          rule, the bounded submit pool, and the
                          submit-time clean-tree guard
    load_request_report()/fleet_job_fields()
                          the per-request report triage every campaign
                          grader runs before its corner loop: one gradeable
                          report or one scrubbed reason it cannot be graded,
                          then the one `environment.remote` field list a
                          request record carries (issue #322)
    record_pdk_tools()      the record's `pdk` + `tools` provenance dicts,
                          every tool version derived from what actually ran
                          rather than hand-copied, plus the pieces it is
                          built from -- fleet_ngspice() (the one klt-log
                          banner regex), joined_versions(),
                          host_tool_versions()/host_ngspice_tag()
    runner_pdk()/fleet_pdk_fields()/fleet_pdk_clause()/fleet_pdk_sentence()
                          the one reader of the PDK the fleet runner
                          actually ran under (`environment.remote.
                          worker_environment.pdk`, never the client-resolved
                          `provenance.pdk`), the `pdk.fleet_pdk*` fields a
                          record states it in, and the one sentence that
                          states it in prose -- clause and full sentence
                          (clause + coverage + `pdk.fleet_matches_pin`
                          pointer + hand-off to `PIN_COMMIT_LIMIT`)
                          (issues #328, #368)
    fleet_pdk_commit()/fleet_pin_verdict()/fleet_pin_state()/PIN_COMMIT_LIMIT
                          the fleet half of the pin check (issue #333): the
                          one open_pdks-commit parser (moved here from
                          `corner-run.py`), the THREE-state
                          `match`/`mismatch`/`not-reported` verdict over a
                          set of runner stamps, its rendered phrase, and the
                          one sentence stating what an equal commit does not
                          establish
    pin_state()             the `sim/pdk.json` pin-state ternary every
                          record's `PDK` line carries
    deck_list_record_blocks()/deck_list_batch_fields()/deck_list_batch_clause()
                          the same one-builder rule applied to a deck-list
                          (`decks[]`) run's record provenance (issue #350):
                          the `pdk`/`tools`/`batch` blocks in one call, the
                          `batch` dict's own 15-key shape (a unit tally, not
                          `fleet_job_fields()`' corner one), and the
                          `Backend`/`Fleet engine` sentences that render it
    require_deck_report()  the deck-list runners' post-submit report check
                          (issue #528): the `(report, units)` a finished
                          `submit_prepared()` left behind, or the one refusal
                          that keeps klt's exit code, report status, stderr
                          and request path for a stdout that was not a
                          usable report
    preflight_evidence_store()/resolve_pinned_pdk()
                          the gate every bespoke driver opens with (issue
                          #654): fail closed on the evidence store unless the
                          invocation records nothing, then resolve the pinned
                          PDK or raise the one `--allow-pdk-mismatch` refusal
    deck_record_id()/deck_evidence_paths()
                          the record id a bespoke driver mints, and the five
                          paths its record appends to, after refusing to reuse
                          any (issue #654)
    submit_deck_list()/store_deck_evidence()
                          the two paired calls a deck-list driver's `main()`
                          made around its own grading: submit + report check,
                          then snapshot + store (issue #654)
    deck_record_blocks()/deck_record_head()
                          a deck-list record's `pdk`/`tools`/`batch` blocks
                          with their archived attempts, and the head every
                          bespoke driver's record opens with (issue #654)
    walk_request()/file_sha256()
                          the per-request grading walk the brown-out and
                          glitch drivers each carried as a private copy
                          (issue #651): archived attempts, report triage,
                          the submitted-vs-reported netlist sha256, the fleet
                          job and runner/client PDK fields, every reported
                          corner (waveform load, grade, stored-trace
                          agreement, `.log`) and the NOT_COVERED tail -- with
                          each campaign's grade call, trace codec, log header
                          and extra keys passed in, so both records keep
                          their exact shape
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import errno
import fcntl
import functools
import gzip
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from typing import NamedTuple

import evidence_store

BIN_DIR = Path(__file__).resolve().parent


# The host rule ("pass `--wait-for-capacity 600` on every batch `klt sim`") expressed as
# the default, not as help text a runner may or may not carry.  Nine of the eleven
# hand-rolled declarations this replaces defaulted the wait to 0, i.e. a Spot capacity
# refusal failed the submit instead of being waited out -- which is exactly how
# `sim/temp-core-startup-solver/records/20261010-100955-292949a.md` came to record four
# `NOT-RUN: fleet refused (batch_no_capacity)` rows (issue #339).
CAPACITY_WAIT_DEFAULT = 600.0


def add_capacity_wait_arg(
    parser: argparse.ArgumentParser,
    *,
    default: float = CAPACITY_WAIT_DEFAULT,
) -> None:
    """Declare `--wait-for-capacity` -- the one CLI surface of `batch.capacity_wait_s`.

    `base_request()` and `deck_request()` are the only writers of that field, so this is
    the only flag any runner needs for it.  Call this on whichever parser actually parses
    a submit: the top-level parser for a bespoke runner (`add_common_args()` does it for
    you), or the `run` subparser for a campaign runner.

    `--capacity-wait` survives as a hidden alias on the same `dest`, because six
    campaign runners shipped under that spelling and operator notes, READMEs and earlier
    records cite it (e.g. `sim/por-comparator-thresholds/README.md`).  It is
    `help=argparse.SUPPRESS` so `--help` teaches exactly one name, and
    `default=argparse.SUPPRESS` so it cannot win the default from the canonical flag
    (argparse seeds a shared `dest` from the FIRST action declaring it).

    `0` leaves the field out of the request entirely -- the fail-fast behaviour that was
    the default before issue #339, still reachable as `--wait-for-capacity 0`.
    """
    parser.add_argument(
        "--wait-for-capacity",
        dest="wait_for_capacity",
        type=float,
        default=default,
        metavar="S",
        help="batch.capacity_wait_s: seconds klt waits out a Spot/fleet capacity refusal "
        f"instead of failing the submit (host rule: {default:g}; 0 omits the field)",
    )
    parser.add_argument(
        "--capacity-wait",
        dest="wait_for_capacity",
        type=float,
        default=argparse.SUPPRESS,
        metavar="S",
        help=argparse.SUPPRESS,
    )


def add_record_args(parser: argparse.ArgumentParser) -> None:
    """Declare the record-provenance flags `--author` and `--supersedes` (issue #353).

    Both default to `None`: "no predecessor" is a falsy value in the record, never the
    display string `(none)` -- renderers spell that fallback themselves with `x or '(none)'`.
    Split out of `add_common_args` so a `record`/`grade` subparser that runs no SPICE can
    take just these two without `--timeout`/`--dry-run`.
    """
    parser.add_argument("--author", default=None, help="record author (default: git user.email)")
    parser.add_argument("--supersedes", default=None, help="record id this record supersedes (append-only: the old record is untouched)")


def add_common_args(
    parser: argparse.ArgumentParser,
    *,
    timeout_default: int,
    samples_default: int | None = None,
) -> None:
    """Add the `--author`/`--supersedes`/`--timeout`/`--wait-for-capacity`/
    `--allow-pdk-mismatch`/`--dry-run` flags a bespoke `run_*.py` script's
    `parse_args()` needs (and, when `samples_default` is given, `--samples`).

    Callers add any script-specific flags to `parser` first, then call this
    to append the shared set -- `--samples` (when requested) is added first
    within this call, matching sky130-bandgap's own convention.

    A campaign runner parses its submit on a `run` subparser rather than here, so it
    calls `add_capacity_wait_arg()` on that subparser directly (issue #339).
    """
    if samples_default is not None:
        parser.add_argument(
            "--samples", type=int, default=samples_default, help="Monte Carlo samples per point"
        )
    add_record_args(parser)
    parser.add_argument(
        "--timeout", type=int, default=timeout_default, help="per-point ngspice timeout (s)"
    )
    add_capacity_wait_arg(parser)
    parser.add_argument(
        "--allow-pdk-mismatch",
        action="store_true",
        help="run even if the installed PDK differs from the sim/pdk.json pin",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the plan, write nothing under sim/")


def load_corner_run() -> ModuleType:
    """Import sim/bin/corner-run.py (the dash makes it non-importable normally).

    One copy per process: an already-registered `sys.modules["corner_run"]` is
    returned as-is, so every caller resolves against the same `Pdk`,
    `HarnessError` etc. A second exec would give a second set of classes that
    the rest of the harness does not match (issue #304); `import` gives that
    guarantee for free and this shim has to supply it itself.

    Registers the loaded module in `sys.modules` under its spec name
    ("corner_run") *before* `exec_module` runs -- required because
    `@dataclass`-decorated classes inside corner-run.py resolve type
    annotations through `sys.modules[cls.__module__]`, which fails on an
    unregistered module. A failed exec un-registers the half-built module so
    the next call retries a fresh load rather than handing back a broken one.
    """
    loaded = sys.modules.get("corner_run")
    if loaded is not None:
        return loaded
    path = BIN_DIR / "corner-run.py"
    spec = importlib.util.spec_from_file_location("corner_run", path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[spec.name]
        raise
    return module


def corner_id(proc: str, temp: float, vf: float) -> str:
    """Record/run-directory key for one (process, temperature, supply) corner, e.g. tt_27c_1.80v."""
    return f"{proc}_{load_corner_run().fmt_temp(temp)}c_{vf:.2f}v"


def fmt(x, spec: str = ".4g", unit: str = "") -> str:
    """Format a number for a report table; None -> "n/a"."""
    return "n/a" if x is None else f"{x:{spec}}{unit}"


def selftest_record_id(now, sha: str) -> str:
    """Record id of a checker self-test record (`<date>-<time>-<sha>-checker-selftest`)."""
    return f"{now:%Y%m%d}-{now:%H%M%S}-{sha}-checker-selftest"


def selftest_footer_lines(doc: dict, ok: bool, script: str) -> list[str]:
    """Closing lines shared by every self-test record's markdown: verdict, timestamp/author, supersedes."""
    return ["", f"**Overall: {'PASS' if ok else 'FAIL'}**", "", f"- **Timestamp / author**: {doc['timestamp']}, {doc['author']}",
            f"- **Supersedes**: {doc['supersedes'] or '(none)'}", "", f"Written by `{script}`. Append-only.", ""]


RECORD_APPEND_ONLY = (
    "Append-only: never edit this file -- a correction is a new record with a "
    "`Supersedes` field (see `sim/README.md`)."
)


def record_footer_lines(rec: dict, script: str, *, links=None, nested: bool = False,
                        after_links=(), after_supersedes=()) -> list[str]:
    """Closing lines shared by every EVIDENCE record's markdown: the `Links`
    block, `Timestamp / author`, `Supersedes`, and the one canonical
    append-only sentence.

    `selftest_footer_lines()` above is this helper's sibling for the self-test
    record.  The evidence record's trailer was the half that never got the same
    treatment: ten renderers each re-emitted it by hand, and the sentence
    restating `sim/README.md`'s own append-only rule had drifted into four
    texts -- three with an em dash, one that dropped the `(see sim/README.md)`
    pointer, one truncated to `Append-only: never edit this file.` -- so two of
    ten record classes no longer pointed a reader at the policy they were
    asserting (issue #337).  A committed record can never be corrected in
    place, only superseded, which is precisely why the sentence that states
    that rule must not be maintained in ten places.

    `rec` supplies `links` / `timestamp` / `author` / `supersedes`.  The
    `(none)` fallback is fixed rather than a parameter: `sim/README.md`'s field
    table defines it ("prior `<record-id>` this corrects or re-runs; `(none)`
    otherwise"), and the three callers that had their own wording had drifted
    away from the ratified text, not extended it.

    What is genuinely per-record stays at the call site:

    * `links` replaces the default `rec["links"].items()` walk for the renderers
      whose link lines carry prose labels (`Testbench:`, `Netlist snapshot:`)
      instead of the JSON keys -- entries are `(label, value)` pairs, or a bare
      string for a link that is a sentence covering several stored objects
      (`run_op_branch.py`'s artifact-store line); the same bullet is prepended
      either way.
    * `nested=True` renders a `- **Links**:` sub-list instead of a `## Links`
      section, for the three renderers that nest the block inside the bullet
      list above it.  That is layout, not policy, so it is preserved rather
      than converged.
    * `after_links` / `after_supersedes` carry extra bullets at the two points
      callers actually insert them -- `sim/glitch-top`'s `Evidence bytes: none
      stored` belongs with the links it qualifies, `sim/brownout-top`'s
      `Companion of` after the `Supersedes` it distinguishes itself from.  A
      record's field ORDER is part of its format, so the two hooks are not
      collapsed into one.

    An empty link value renders as `none` rather than an empty pair of
    backticks: a link the run could not produce (nothing graded, so no
    artifacts stored) is stated outright instead of rendered blank.
    """
    bullet = "  - " if nested else "- "
    out = ["- **Links**:" if nested else "## Links"]
    for entry in (rec["links"].items() if links is None else links):
        if isinstance(entry, str):
            out.append(f"{bullet}{entry}")
        elif entry[1]:
            out.append(f"{bullet}{entry[0]}: `{entry[1]}`")
        else:
            out.append(f"{bullet}{entry[0]}: none")
    out += list(after_links)
    out += [f"- **Timestamp / author**: {rec['timestamp']}, {rec['author']}",
            f"- **Supersedes**: {rec['supersedes'] or '(none)'}"]
    out += list(after_supersedes)
    out += ["", f"Written by `{script}`. {RECORD_APPEND_ONLY}", ""]
    return out


def write_selftest_record(rec_dir: Path, record_id: str, doc: dict, md_lines: list[str]) -> None:
    """Write a self-test record's `.json` + `.md`, refusing to touch an existing record (records/ is append-only)."""
    rec_dir.mkdir(exist_ok=True)
    refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json"))
    (rec_dir / f"{record_id}.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    (rec_dir / f"{record_id}.md").write_text("\n".join(md_lines))


def write_wave_fixture(path: Path, doc: dict) -> None:
    """Write a synthetic-waveform fixture as compact JSON, gzipped when `path` ends `.gz`.

    The suffix dispatch mirrors `load_wave()`'s, so writer and reader agree on which
    form a given path carries.  In the gzip branch mtime=0 keeps the file byte-identical
    on every run, so a self-test never dirties the committed fixtures; the plain branch
    is deterministic for the same reason (no newline, compact separators).
    """
    payload = json.dumps(doc, separators=(",", ":")).encode()
    if str(path).endswith(".gz"):
        with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=9, mtime=0) as gz:
            gz.write(payload)
    else:
        path.write_bytes(payload)


def render_record_id_experiment(record_id: str, slug: str, title: str) -> list[str]:
    """`Record ID` + `Experiment` lines shared verbatim across every
    experiment's `render_record()`.

    Split out from `render_pdk_tools_repo_state()` below rather than combined
    into one "header" helper because every caller's own `Claim` / `Netlist
    provenance` lines render between the two blocks.
    """
    return [
        f"- **Record ID**: {record_id}",
        f"- **Experiment**: `{slug}` — {title}",
    ]


def pin_state(matches_pin: bool) -> str:
    """The `sim/pdk.json` pin-state ternary a record's `PDK` line carries.

    One definition: the renderer below, `run_solver_sweep.py` and `run_accuracy_mc.py`
    each wrote this conditional out in full, so the wording a reader greps for
    (`**MISMATCH vs sim/pdk.json pin**`) lived in three places at once (issue #328).
    """
    return "matches sim/pdk.json pin" if matches_pin else "**MISMATCH vs sim/pdk.json pin**"


def fleet_pin_state(verdict: str) -> str:
    """`pin_state()`'s three-state sibling, for the FLEET runners' stamp (issue #333).

    `pin_state()` takes a bool because the host's own install always has a commit to
    compare.  A fleet runner may report no commit at all, and "unverifiable" is not
    "wrong": collapsing it onto the mismatch branch is the conflation #306/#312/#328
    exist to prevent, and was live in `corner-run.py`'s batch path, which rendered an
    unreported stamp as `**MISMATCH vs sim/pdk.json pin**`.

    Shares `pin_state()`'s match/mismatch wording on purpose -- `**MISMATCH vs
    sim/pdk.json pin**` is the string a reader greps a record for -- and the
    not-reported branch deliberately contains neither "matches" nor "MISMATCH".
    """
    if verdict == "match":
        return "matches sim/pdk.json pin"
    if verdict == "mismatch":
        return "**MISMATCH vs sim/pdk.json pin**"
    if verdict == "not-reported":
        return "no open_pdks commit reported, so not compared with sim/pdk.json pin"
    raise ValueError(f"not a fleet pin verdict: {verdict!r}")


def render_pdk_tools_repo_state(r: dict) -> list[str]:
    """`PDK` (pin-state ternary) + `Tools` + `Repo state` (dirty-tree
    ternary) lines shared verbatim across every experiment's
    `render_record()`."""
    pdk = r["pdk"]
    tools = r["tools"]
    # `local_installed_commit` exists for exactly one reason: on a batch record
    # `corner-run.py` substitutes the FLEET runner's commit into `installed_commit` and
    # parks this host's under that key.  So when it is present this line's pin state is
    # the fleet verdict, which is three-state -- an unreported runner stamp must not
    # render as a mismatch (issue #333).  Campaign-runner records carry
    # `fleet_matches_pin` too, but their `installed_commit` is the host's, so they
    # keep the host's bool here and state the fleet verdict in their own prose.
    verdict = pdk.get("fleet_matches_pin")
    state = (fleet_pin_state(verdict) if verdict and "local_installed_commit" in pdk
             else pin_state(pdk["matches_pin"]))
    return [
        f"- **PDK**: {pdk['variant']} @ open_pdks `{pdk['installed_commit']}` ({state}); "
        f"models `{pdk['lib_file']}`",
        f"- **Tools**: {tools['ngspice']}; {tools['xschem']}; {tools['platform']}",
        f"- **Repo state**: `{r['git']['sha']}` on `{r['git']['branch']}`"
        + (" (working tree dirty at run time)" if r["git"]["dirty"] else " (clean working tree)"),
    ]


def render_log(header_lines, pdk, rc, timed_out, stamp, sections, raw) -> str:
    """Shared `.log` tail skeleton: caller's `header_lines` + pdk/exit/
    timestamp + `(label, text)` `sections` + raw ngspice output."""
    lines = [
        *header_lines,
        f"# pdk: {pdk.variant} @ open_pdks {pdk.installed_commit} ({pdk.lib_file})",
        f"# ngspice exit: {rc}{' (TIMEOUT)' if timed_out else ''}",
        f"# run (UTC): {stamp:%Y-%m-%dT%H:%M:%SZ}",
        "",
    ]
    for label, text in sections:
        lines += [f"# ==== {label} ====", *[f"| {ln}" for ln in text.splitlines()], ""]
    lines += ["# ==== ngspice stdout+stderr ====", raw.rstrip(), ""]
    return "\n".join(lines)


def point_log(corner: dict, header: list[str], run_dir: Path, repo_root: Path) -> str:
    """One graded point's `.log` for a fleet corner: caller's `header`, the exact deck klt
    gave ngspice, klt's diagnostics, and the raw ngspice output.  Scrubbed (the committed
    copy must not carry build or home paths)."""
    art = corner.get("artifacts") or {}
    deck = Path(art["deck"]).read_text() if art.get("deck") and Path(art["deck"]).is_file() else "(no deck retrieved)"
    log = Path(art["log"]).read_text() if art.get("log") and Path(art["log"]).is_file() else "(no ngspice log retrieved)"
    lines = list(header) + [""]
    lines += ["# ==== klt sim deck (exact input given to ngspice on the runner) ====", *[f"| {ln}" for ln in deck.splitlines()], ""]
    lines += ["# ==== klt diagnostics ====", *[f"| {dg.get('severity')}/{dg.get('code')}: {dg.get('message')}" for dg in corner.get("diagnostics", [])], ""]
    lines += ["# ==== ngspice stdout+stderr ====", log.rstrip(), ""]
    return scrub("\n".join(lines), run_dir, repo_root)


def classify_error(corner: dict, log_text: str) -> str:
    """`error_class` for a corner that produced no usable result (display only, never a grade)."""
    if "could not find a valid modelname" in log_text:
        return "model_not_found"
    if "timestep too small" in log_text.lower():
        return "timestep_too_small"
    codes = [d.get("code") for d in corner.get("diagnostics", [])]
    if any(c and "timeout" in c for c in codes):
        return "timeout"
    return ("error:" + ",".join(sorted({c for c in codes if c}))) if codes else "error"


# --------------------------------------------------------------------------
# batch-fleet campaign helpers (sim/por-comparator-thresholds, sim/supply-ramp-top)
# --------------------------------------------------------------------------

_print_lock = threading.Lock()


def say(msg: str) -> None:
    """Print one line atomically (campaign runners submit from a thread pool)."""
    with _print_lock:
        print(msg, flush=True)


def rate_tag(rate: float) -> str:
    return "r" + f"{rate:g}".replace("+", "")


def scrub(text: str, run_dir: Path, repo_root: Path) -> str:
    """Make a build-tree log portable: build dir -> <build>, repo prefix dropped, home -> <home>."""
    text = text.replace(str(run_dir), "<build>")
    text = text.replace(str(repo_root) + os.sep, "")
    return re.sub(r"/home/[^/\s]+", "<home>", text)


def open_run(build_dir: Path, run_id_arg: str | None, git_sha: str, *,
             reuse: str | None = None, sub: str | None = None,
             create: bool = True) -> tuple[str, Path, datetime]:
    """Open one campaign run: derive its id, apply the run-directory rule, return
    ``(run_id, run_dir, now)``.

    Every fleet campaign runner's ``cmd_run`` used to start with its own copy of this:
    a ``<timestamp>-<short sha>`` run id (overridable with ``--run-id``),
    ``<build_dir>/<run_id>`` as the run directory, and a rule about an existing
    directory.  ``reuse`` selects that rule:

    ``None``      a fresh run: refuse an existing directory (``sim/`` evidence is
                  append-only, and a reused id would mix two runs into one) and
                  create it.
    ``"require"`` ``--retry-failed``: the directory must already exist, because the
                  retry re-submits only the unusable requests of *that* run.
    ``"allow"``   ``--resume`` (and a ``--retry-failed`` that tolerates a first run):
                  create it when missing, accept it when present.

    ``sub`` nests the run directory one level below the run id (``run_accuracy_mc.py``'s
    ``--variant`` shares its baseline's run id).  ``create=False`` applies the rule but
    leaves the ``mkdir`` to the caller (``run_brownout_campaign.py`` creates the
    directory only once its request selection has been validated).
    """
    if reuse not in (None, "require", "allow"):
        raise ValueError(f"reuse must be None, 'require' or 'allow', not {reuse!r}")
    now = datetime.now(timezone.utc)
    run_id = run_id_arg or f"{now:%Y%m%d-%H%M%S}-{git_sha}"
    run_dir = (build_dir / run_id / sub) if sub else (build_dir / run_id)
    if reuse == "require":
        if not run_dir.exists():
            raise SystemExit(f"{run_dir} does not exist")
    else:
        if reuse is None and run_dir.exists():
            raise SystemExit(f"{run_dir} exists; refusing to reuse a run id")
        if create:
            run_dir.mkdir(parents=True, exist_ok=(reuse == "allow"))
    return run_id, run_dir, now


def fan_out(fn, units, jobs: int, *, label=None, tag: str | None = None) -> list[dict]:
    """Run ``fn(unit)`` over ``units`` in the shared bounded pool, results in ``units`` order.

    The pool is capped at 2 workers however large ``--jobs`` is -- these are fleet
    submits against a vCPU-budgeted fleet, not local simulations -- and a ``jobs``
    below 1 still gets one worker rather than a ``ThreadPoolExecutor`` ``ValueError``.
    An exception from ``fn`` becomes an ``{"error": repr(err)}`` entry plus an
    ``[error]`` log line: never swallowed, and never allowed to abandon the rest of the
    campaign, because a submit failure is evidence the record reports.

    ``label(unit)`` names a unit for the log line; with ``tag`` that name is also
    prefixed to each of the unit's results as ``{tag: name, ...}`` (a key the result
    itself carries wins, exactly as it did when the runners merged these by hand).
    """
    results: list[dict] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(2, jobs))) as ex:
        for unit, fut in [(u, ex.submit(fn, u)) for u in units]:
            name = label(unit) if label else None
            head = {tag: name} if tag else {}
            try:
                results.append({**head, **fut.result()})
            except Exception as err:  # noqa: BLE001 -- recorded, never swallowed
                results.append({**head, "error": repr(err)})
                say(f"[error] submit{'' if name is None else ' ' + name} raised: {err!r}")
    return results


MODEL_LIB = "libs.tech/combined/sky130.lib.spice"


def base_request(
    netlist: str,
    backend: str,
    corners: dict,
    analysis: dict,
    measurements: list[dict],
    timeout_s: int,
    capacity_wait_s: float = 0,
    waveforms: bool = True,
    monte_carlo: dict | None = None,
) -> dict:
    """Fleet request skeleton shared by every campaign driver: the sky130A `models` block, the
    `options` block and, on the batch backend, the `batch` block.  Key order is part of the
    contract (request.json is recorded evidence)."""
    req = {
        "netlist": netlist,
        "backend": backend,
        "models": {"pdk": "sky130A", "lib": MODEL_LIB},
        "corners": corners,
        "analysis": analysis,
        "measurements": measurements,
        "options": {"timeout_s": timeout_s, "keep_artifacts": True, **({"waveforms": True} if waveforms else {})},
    }
    if monte_carlo:
        req["monte_carlo"] = monte_carlo
    if backend == "batch":
        req["batch"] = {"runner_version_check": "warn"}
        if capacity_wait_s:
            req["batch"]["capacity_wait_s"] = capacity_wait_s
    return req


FLEET_NOTE = "client/runner klt skew accepted with batch.runner_version_check=warn; the runner ignores options.ngspice_init so a netlist-carried `set ng_nomodcheck` is used"
XSCHEM_NOTE = "only the testbench is netlisted by xschem here; the DUT is spliced from the committed design/netlist/temp_por_top.spice (host xschem leaves expr() parameters unevaluated)"


# --------------------------------------------------------------------------
# record provenance: the shared `pdk` / `tools` block (issue #297)
# --------------------------------------------------------------------------

RUNNER_LIB_FILE = MODEL_LIB + " (resolved on the runner as /opt/pdk/sky130A/...)"
HOST_PDK_ROOT = "<host $PDK_ROOT>"
HOST_NGSPICE_SUFFIX = " (host; the grid ran on the fleet)"

_FLEET_NGSPICE_RE = re.compile(r"(ngspice-\d+) done")


def fleet_ngspice(log_text: str) -> str | None:
    """The fleet runner's ngspice version as it announces itself in a per-corner klt log
    (`... ngspice-47 done ...`), or None when the log carries no such banner.

    Every fleet campaign runner reads its per-point `ngspice` field through this, so a
    record states the engine that actually ran instead of a literal that goes stale."""
    m = _FLEET_NGSPICE_RE.search(log_text)
    return m.group(1) if m else None


def joined_versions(items, key: str) -> str:
    """Sorted, comma-joined set of `item[key]` across `items`, or `"unknown"` when none
    carries one.  `items` may hold `None` entries (a request that never got a report)."""
    return ", ".join(sorted({v for it in items if (v := (it or {}).get(key))})) or "unknown"


def runner_pdk(src) -> dict:
    """The PDK install of the fleet machine that actually RAN a job, off its klt report.

    NOT `provenance.pdk`: that is the PDK the *client* resolved, while the runner executes
    against its own `/opt/pdk`, stamped under `environment.remote.worker_environment.pdk`.
    The two genuinely diverge -- `sim/bias-core-smoke/records/20261023-171642-e69f5b2e.json`
    recorded a grid executed under open_pdks `c6d73a35...` while the client had merely
    resolved `f6eeac7d...` -- so citing the client's value makes an unverified fleet read
    as pinned, which is the stated-not-observed claim it exists to remove.

    `sim/bin/corner-run.py` settled which field is correct; issues #306 and #312 then
    repeated the walk as a private helper in two more runners, and three campaign runners
    stored the client's value under the key `fleet_pdk_report` anyway (visible in
    `sim/glitch-top/records/20261113-082829-da28d31-vdd_level-rerun181.json`, whose
    "fleet" PDK report names search roots on the SUBMITTING host).  This is the one
    reader, so "which field is the fleet's PDK?" is answered in one place (issue #328).

    Accepts a whole report, its `environment` section, or one `remote`-shaped section --
    which is also the shape of a per-process job in accuracy-MC's `ent['jobs']`.  Returns
    `{}` when any link in the chain is absent, so an unreported stamp becomes `unknown`
    via `joined_versions()` rather than falling back to the client's value.
    """
    d = src or {}
    d = d.get("environment") or d   # a whole klt report -> its environment section
    d = d.get("remote") or d        # an environment section -> its remote section
    return (d.get("worker_environment") or {}).get("pdk") or {}


def fleet_pdk_commit(version: str) -> str:
    """The open_pdks commit out of a PDK stamp string, or `"unknown"` when it carries none.

    One parser for the whole repo.  It lived in `corner-run.py`, the only runner that
    compared a runner stamp with the pin at all; issue #333 moved it here so the other
    seven runners inherit the comparison instead of each re-deriving it, which is the
    move issue #328 made for the *reader* (`runner_pdk()`).  `corner-run.py` imports
    `sim_common`, and `load_corner_run()` is a lazy importlib shim, so this is the one
    direction that creates no import cycle.
    """
    m = re.search(r"\b[0-9a-f]{40}\b", version or "")
    return m.group(0) if m else "unknown"


def fleet_pin_verdict(commits, pin: dict) -> str:
    """The THREE-state verdict of a set of fleet-runner commits against the pin:
    `"match"` / `"mismatch"` / `"not-reported"` (issue #333).

    `commits` is one `fleet_pdk_commit()` result per fleet job (any iterable; `None` and
    `"unknown"` both mean that job named no commit).

      * `"not-reported"` -- no job named a commit.  An absent stamp and a stamp that
        carries no 40-hex commit are the SAME answer: nothing to compare.  This is the
        branch that must never collapse into `"mismatch"`, and the reason this is a
        string and not a bool -- `corner-run.py` used a bool and so reported an
        unstamped fleet run as `**MISMATCH vs sim/pdk.json pin**` and exited 3.
      * `"match"` -- at least one job named a commit and every named commit equals
        `pin["open_pdks_commit"]`.
      * `"mismatch"` -- otherwise, which includes the MIXED case (some jobs on the pin,
        some not).  A grid is not on the pin because part of it was.

    Partial coverage is deliberately not a fourth state: `fleet_pdk_jobs` /
    `fleet_pdk_reporting` already carry it, so this is a verdict over the jobs that
    ANSWERED, never over the whole grid.  `"match"` from 2 of 5 reporting jobs says "the
    jobs that reported ran the pin", not "the grid ran the pin"; render the coverage
    beside it.  Note the denominators differ on purpose: `fleet_pdk_reporting` counts
    jobs with a *stamp*, this counts jobs with a parseable *commit*, so a malformed
    stamp is reported-but-not-comparable rather than silently wrong.

    See `PIN_COMMIT_LIMIT` for what a `"match"` does not establish.
    """
    named = [c for c in commits if c and c != "unknown"]
    if not named:
        return "not-reported"
    return "match" if all(c == pin["open_pdks_commit"] for c in named) else "mismatch"


def answered_runner_pdk(row: dict):
    """A request/job row's `runner_pdk` for `fleet_pdk_fields()`, or `None` while no runner has answered it.

    The shared walk gives an accepted job that is still pending or polled out an empty `runner_pdk` (`{}`) so the key always exists; counted as
    is, that empty object reads as a job that ran and omitted its stamp.  Only a row carrying the report-derived `netlist_matches_report`
    key was answered by a runner; every other row is outstanding (or never reached the fleet) and is not in the denominator.
    """
    return row.get("runner_pdk") if "netlist_matches_report" in row else None


def fleet_pdk_fields(pdks, pin: dict) -> dict:
    """The fleet half of a record's `pdk` block: what the runners reported, how many, and
    how that compares with the `sim/pdk.json` pin.

    `pdks` is one `runner_pdk()` result per fleet job the record covers (any iterable;
    `None` for a request that never reached the fleet, which is NOT counted as a job --
    only a job that ran and reported no stamp belongs in the denominator).

    `fleet_pdk` is the sorted SET of observed stamps, `unknown` when no job reported one;
    `fleet_pdk_jobs` / `fleet_pdk_reporting` are its coverage, so a value joined over the
    jobs that answered cannot be rendered as one they all agreed on.  Named for the
    `pdk.fleet_pdk*` keys `run_accuracy_mc.py` already writes -- deliberately NOT the old
    `fleet_pdk_report`, whose recorded contents are the client's resolution, so a reader
    comparing an old record with a new one sees the key change with the meaning.

    `fleet_matches_pin` is `fleet_pin_verdict()`'s three-state string (issue #333): until
    then every record *stated* the runners' stamp and no record *compared* it, so "the
    fleet ran under the pinned PDK" was an assumption disclosed in prose with
    local-vs-fleet engine agreement as its only indirect evidence.  `pin` is required,
    not optional, so a runner cannot keep writing the uncompared shape by omission.
    """
    observed = [p for p in pdks if p is not None]
    return {"fleet_pdk": joined_versions(observed, "stamp_text"),
            "fleet_pdk_jobs": len(observed),
            "fleet_pdk_reporting": sum(1 for p in observed if p.get("stamp_text")),
            "fleet_matches_pin": fleet_pin_verdict(
                (fleet_pdk_commit(p.get("stamp_text")) for p in observed), pin)}


def fleet_pdk_clause(fleet_pdk: str, verdict: str) -> str:
    """One sentence-initial clause stating what the fleet runners reported about their PDK
    **and how it compares with the pin**.

    Four record texts used to state "the fleet PDK commit is not reported by the runner"
    as a literal.  The runners do report it, so the claim went stale into append-only
    records that can no longer be corrected (issue #328).  Those four then said, still
    weakly, that the stamp is recorded and *not compared* with the pin -- also a literal,
    and also false once the comparison exists (issue #333).  Both halves are derived
    here: `fleet_pdk_fields()`'s `fleet_pdk` and its `fleet_matches_pin`.

    `verdict` is required for the same reason `pin` is required above: a caller that
    renders only the stamp is a caller that silently keeps the uncompared claim.
    """
    if fleet_pdk == "unknown":
        got = "The fleet runners that executed the grid reported no PDK stamp"
    else:
        got = f"The fleet runners that executed the grid reported PDK `{fleet_pdk}`"
    # One parenthetical form for all three states.  `pin_state()`'s wording is a noun
    # fragment ("**MISMATCH vs sim/pdk.json pin**"), not a predicate, so splicing it in
    # after "which" is ungrammatical -- and a parenthetical is what every record's PDK
    # header line already uses.  `not-reported` is reached two ways (no stamp at all, and
    # a stamp carrying no 40-hex commit); both name whatever was reported and then decline
    # to compare it, which is NOT the mismatch branch.
    return f"{got} (verdict: {fleet_pin_state(verdict)})"


def fleet_pdk_sentence(fleet: dict, evidence_tail: str, *, mid_sentence: bool = False) -> str:
    """The whole fleet-PDK record sentence: `fleet_pdk_clause()`, the coverage count,
    the pointer to `pdk.fleet_matches_pin`, and the commits-only hand-off to
    `PIN_COMMIT_LIMIT`, closed by the caller's own `evidence_tail`.

    One wording for one claim about one mechanism (issue #368).  The bridge between
    `fleet_pdk_clause()` and `PIN_COMMIT_LIMIT` used to be hand-assembled at six sites
    across five runners, and the copies had already drifted four ways: two coverage
    nouns ("reported a stamp" / "reported one"), two comparison scopes ("of commits
    only" / "of open_pdks commits only"), two records with no pointer to the
    machine-readable field at all, and one copy asserting a host-path literal about a
    machine the recording host never inspected.  Every one of those landed in
    append-only records that cannot be corrected, so the bridge is code now: `fleet`
    is a `fleet_pdk_fields()` result and its four keys are read unconditionally, so a
    caller cannot state the clause without the verdict, the coverage and the pointer.

    `evidence_tail` is required for the same reason `verdict` is required in
    `fleet_pdk_clause()`: once `PIN_COMMIT_LIMIT` has said what the commit comparison
    does not establish, a record that stops there says neither what evidence it does
    have on the library itself nor that it has none.  Campaign runners pass their
    agreement statement ("agreement with the local cross-check is this record's only
    evidence on the library itself"); the fleet-only grids pass the honest negative
    ("this record has no evidence on the runner's model library itself").  The tail is
    a clause without its final period -- the renderer punctuates the sentence.

    The coverage count follows the rule `run_accuracy_mc.py`'s absorbed
    `coverage_note()` stated: it is rendered only when it says something --
    `0 < reporting < jobs`.  Every job reporting (the value speaks for itself), none
    reporting (the clause already reads "reported no PDK stamp"), and no job at all
    are the unambiguous cases.  `mid_sentence` lowercases the leading "The" for the
    two bespoke runners whose PDK header line embeds the fleet half after the
    recording host's install ("...; the fleet runners that executed the grid ...").
    """
    clause = fleet_pdk_clause(fleet["fleet_pdk"], fleet["fleet_matches_pin"])
    if mid_sentence:
        clause = clause[0].lower() + clause[1:]
    coverage = (f" -- {fleet['fleet_pdk_reporting']} of {fleet['fleet_pdk_jobs']} fleet jobs"
                " reported a stamp"
                if 0 < fleet["fleet_pdk_reporting"] < fleet["fleet_pdk_jobs"] else "")
    limit = PIN_COMMIT_LIMIT_RUNNER_HASH if fleet.get("fleet_runner_models_lib_hash_reporting") else PIN_COMMIT_LIMIT
    return (f"{clause}{coverage}{', and ' if coverage else '; '}the verdict is recorded"
            f" as `pdk.fleet_matches_pin`. That comparison is of commits only, so "
            f"{limit}; {evidence_tail}.")


def fleet_models_lib_evidence(fleet: dict) -> str:
    """The evidence tail of the PDK sentence for a record whose fleet jobs may have reported what the RUNNER
    loaded: a runner-side hash of the model library (`runner_models_lib_sha256`) and/or klt's runner-vs-client
    comparison (`models_lib_comparison`).

    Rendered only from what the reports carried: how many jobs gave each, out of how many ran, and the
    comparison outcome(s) observed.  A job with neither is not described as having hashed or compared
    anything; with no job reporting either, the honest negative -- the same text the fleet-only grids pass.
    `fleet_pdk_sentence()` reads the same `fleet_runner_models_lib_hash_reporting` count to narrow its
    hand-off, so the tail and the limit it follows cannot disagree about what the runners reported.
    """
    n, cmp_n = fleet["fleet_models_lib_jobs"], fleet["fleet_models_lib_reporting"]
    hash_n = fleet.get("fleet_runner_models_lib_hash_reporting", 0)
    if not cmp_n and not hash_n:
        return "this record has no evidence on the runner's model library itself"
    parts = [f"{hash_n} of {n} fleet jobs reported the runner's own hash of the model library it loaded"
             if hash_n else
             f"no fleet job reported a runner-side hash of the model library (0 of {n})"]
    parts.append(f"klt's runner-vs-client library comparison was reported on {cmp_n} of {n} fleet jobs: "
                 f"`{fleet['fleet_models_lib_comparison']}`"
                 if cmp_n else
                 f"klt reported no runner-vs-client library comparison (0 of {n})")
    return "; ".join(parts) + " (`runner_pdk`, `models_lib_comparison` and `runner_models_lib_sha256` per job in the twin)"


PIN_COMMIT_LIMIT = (
    "an equal open_pdks commit is not proof that the runner's model library is "
    "byte-identical to this host's -- it identifies the open_pdks build, not a hash of "
    "the `sky130.lib.spice` the runner loaded, and the only model-library hash a klt "
    "report carries (`environment.models_lib_sha256`) is client-scope "
    "(`models_lib_sha256_scope: \"client\"`), taken on the submitting host, so it is not "
    "fleet-side evidence about the runner's library"
)
"""What a `"match"` from `fleet_pin_verdict()` does NOT establish (issue #333).

Issue #333 asked whether `environment.models_lib_sha256` is the stronger check.  It is
not: every klt report in this tree carries `models_lib_sha256_scope: "client"`, and
`sim/bias-core-smoke/records/20261023-171642-e69f5b2e.json` shows a client-scope hash
sitting beside a *runner* that ran a different open_pdks commit than the client resolved.

klt does have the comparison -- `environment.remote.models_lib_comparison`, from
klayout-tools #5321 -- and on every batch report in this tree it answers
`{"status": "not_comparable", "reason": "runner_hash_unavailable"}`, because its input
(the runner inner report's own `models_lib_sha256`) is absent.  Most of this repo's
requests declare no `models.lib` at all (they select corners per section), which is the
structural case already filed and open as **klayout-tools #5457**; that issue is the
friction-protocol record for this gap, so do not file it again.  The commit comparison
above is the strongest fleet-side PDK claim available until it closes.

The runner does report a runner-scope hash -- `worker_environment.pdk.stamp_sha256` with
`stamp_scope: "executed"` -- but `stamp_scheme: "sources-sha256"` makes it a hash of the
open_pdks sources, not of the `sky130.lib.spice` the simulator loaded, so it answers the
same question as the commit rather than a stronger one.
"""

_CLIENT_ONLY = ("and the only model-library hash a klt report carries (`environment.models_lib_sha256`) "
                "is client-scope")
assert _CLIENT_ONLY in PIN_COMMIT_LIMIT, "PIN_COMMIT_LIMIT wording changed"
PIN_COMMIT_LIMIT_RUNNER_HASH = PIN_COMMIT_LIMIT.replace(
    _CLIENT_ONLY, "and the report-level hash (`environment.models_lib_sha256`) is client-scope")
"""`PIN_COMMIT_LIMIT` for a record whose runners reported their own model-library hash: the client-scope sentence
is narrowed to the report-level hash it describes, so it does not contradict the runner-side evidence in the tail."""



@functools.lru_cache(maxsize=1)
def host_tool_versions() -> dict:
    """`corner-run.tool_versions()` read once per process -- each call shells out to
    `ngspice -v` and `xschem --version`, and a record needs the same answer throughout."""
    return load_corner_run().tool_versions()


def host_ngspice_tag() -> str:
    """Just the `ngspice-NN` token of the host's own ngspice, for a local-probe-vs-fleet
    cross-check sentence; `"unknown"` when the banner carries no version."""
    m = re.search(r"ngspice-\d+", host_tool_versions()["ngspice"])
    return m.group(0) if m else "unknown"


def record_pdk_tools(
    pdk,
    pin: dict,
    meta: dict,
    points=(),
    requests=(),
    *,
    lib_file: str | None = RUNNER_LIB_FILE,
    root: str | None = HOST_PDK_ROOT,
    host_tools: bool = True,
    fleet_note: str | None = FLEET_NOTE,
    xschem_note: str | None = XSCHEM_NOTE,
    ngspice_key: str = "ngspice",
    runner_key: str = "runner_klt_version",
) -> tuple[dict, dict]:
    """Build a record's `pdk` and `tools` provenance dicts.

    Every tool version here is *observed*, never a literal: the fleet's ngspice from the
    per-point banners the runners pull out of each corner's klt log (`fleet_ngspice()`),
    the fleet runner's klt from each request's `runner_klt_version`, the host's from
    `corner-run.tool_versions()`.  A hand-copied constant in one of these fields is how a
    record ends up reporting a tool nobody ran (issue #297).

    `points` / `requests` are the record's own lists (any iterable of dicts, `None`
    entries tolerated); pass `ngspice_key` / `runner_key` when a runner names those
    fields differently.  Pass `None` for `lib_file`, `root`, `fleet_note` or
    `xschem_note` to leave that key out, and `host_tools=False` for a runner that never
    invokes ngspice or xschem itself.  Runner-specific extras (`fleet_klu_points`,
    `klt_sim_backend_env`, ...) are added by the caller on top of the returned dicts --
    including the fleet half of the `pdk` block, which every caller adds from the one
    shared `fleet_pdk_fields()` below rather than reading a report itself (issue #328).
    """
    pdk_d = {
        "variant": pdk.variant,
        "installed_commit": pdk.installed_commit,
        "pinned_commit": pin["open_pdks_commit"],
        "matches_pin": pdk.matches_pin,
    }
    if root is not None:
        pdk_d["root"] = root
    if lib_file is not None:
        pdk_d["lib_file"] = lib_file

    tv = host_tool_versions()
    tools_d = {"platform": tv["platform"], "python": tv["python"], "klt_client": meta.get("klt_client")}
    if host_tools:
        tools_d["ngspice"] = tv["ngspice"] + HOST_NGSPICE_SUFFIX
        tools_d["xschem"] = tv["xschem"]
    tools_d["fleet_runner_klt"] = joined_versions(requests, runner_key)
    tools_d["fleet_ngspice"] = joined_versions(points, ngspice_key)
    if fleet_note is not None:
        tools_d["fleet_note"] = fleet_note
    if xschem_note is not None:
        tools_d["xschem_note"] = xschem_note
    return pdk_d, tools_d


def deck_drift(repo_root: Path, deck_inputs, run_sha: str | None, grade_sha: str | None) -> list[str] | None:
    """Deck-affecting paths changed between the submit and grading commits (None = not determinable)."""
    if not run_sha or not grade_sha:
        return None
    p = subprocess.run(["git", "-C", str(repo_root), "diff", "--name-only", run_sha, grade_sha, "--", *deck_inputs], capture_output=True, text=True)
    return None if p.returncode != 0 else [ln for ln in p.stdout.splitlines() if ln.strip()]


def snapshot_request_artifacts(src: Path, tag: str, snap_dir: Path, corners_dir: Path, run_dir: Path, repo_root: Path) -> None:
    """Copy a request's netlist/request snapshots into snap_dir and its scrubbed klt report into corners_dir/<tag>."""
    for name in ("netlist.spice", "request.json"):
        if (src / name).is_file():
            snap_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / name, snap_dir / f"{tag}.{name}")
    if (src / "report.json").is_file():
        (corners_dir / tag).mkdir(parents=True, exist_ok=True)
        (corners_dir / tag / "klt-report.json").write_text(scrub((src / "report.json").read_text(), run_dir, repo_root))


def submit_failures(requests: list[dict]) -> list[dict]:
    """Requests that never got a job id and ended in a non-passing outcome."""
    return [{"tag": q["tag"], "reason": q["outcome"]} for q in requests if q.get("job_id") is None and q.get("outcome") and q["outcome"] not in ("ok", "OK", "PASS")]


def refuse_unsubmittable(gi: dict, allow_dirty: bool, *, require_pushed: bool = False) -> None:
    """Exit unless the tree is clean: the submit-time twin of ``refuse_unrecordable``.

    A fleet run's record cites its submit commit as the source revision of the evidence,
    so a dirty tree leaves that citation unresolvable -- what
    ``docs/characterization-report.md`` calls a provenance-weak record.
    ``--allow-dirty`` overrides it for a debug run; the state is recorded either way.
    ``require_pushed`` additionally demands that HEAD is on a remote branch, so the
    fleet runners' own source SHA resolves (brown-out and glitch).
    """
    if require_pushed:
        if (gi["dirty"] or not gi["pushed_to_remote"]) and not allow_dirty:
            raise SystemExit(f"refusing to submit: dirty={gi['dirty']} pushed={gi['pushed_to_remote']} (commit + push first, or --allow-dirty; the state is recorded either way)")
    elif gi["dirty"] and not allow_dirty:
        raise SystemExit("refusing to submit from a dirty tree (commit first so the record cites a resolvable source revision, or --allow-dirty; the state is recorded either way)")


def refuse_unrecordable(gi: dict, drift: list[str] | None, allow_dirty: bool, allow_deck_drift: bool) -> None:
    """Exit unless the tree is clean and the deck unchanged since submit (each overridable)."""
    if gi["dirty"] and not allow_dirty:
        raise SystemExit("refusing to record from a dirty tree (commit first, or --allow-dirty; the state is recorded either way)")
    if drift and not allow_deck_drift:
        raise SystemExit(f"deck inputs changed between the submit commit and HEAD: {drift} -- the record would mis-attribute the evidence")


def usable_report(report_path: Path, *, require_corner_result: bool = False) -> dict | None:
    """The klt report.json at ``report_path`` when a campaign may read it, else None: the file exists, is a JSON object and
    carries per-corner results. Campaigns can also require at least one non-error corner, since a fleet timeout can return
    an error entry for every corner in the request.

    The one read behind ``report_usable`` and behind every predicate that classifies a usable report (``report_interrupted``
    and the brown-out job attribution). A caller that tests the file with ``report_usable`` and then reads it again
    classifies whatever the second read returns, which need not be the document that passed the test (issue #833)."""
    if not report_path.is_file():
        return None
    try:
        rep = json.loads(report_path.read_text())
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(rep, dict) or "corners" not in rep:
        return None
    if require_corner_result:
        corners = rep["corners"]
        if not isinstance(corners, list) or not any(
            isinstance(corner, dict) and corner.get("status") not in (None, "error") for corner in corners
        ):
            return None
    return rep


def report_usable(report_path: Path, *, require_corner_result: bool = False) -> bool:
    """True when ``usable_report(report_path, require_corner_result=...)`` returns a report."""
    return usable_report(report_path, require_corner_result=require_corner_result) is not None


def _body_all_corners_carry(rep, code: str) -> bool:
    """``rep`` holds a nonempty list of corners and every one carries a ``code`` diagnostic.  A corner's diagnostic list that is missing
    or null reads as empty, so such a corner carries nothing: it cannot make the report qualify on its own."""
    corners = rep.get("corners") if isinstance(rep, dict) else None
    return bool(corners) and isinstance(corners, list) and all(
        isinstance(c, dict) and any(dg.get("code") == code for dg in c.get("diagnostics") or [] if isinstance(dg, dict)) for c in corners)


def body_poll_timeout(rep) -> bool:
    """A report body whose every corner carries klt's ``batch_poll_timeout``: the attach ran out of its own poll budget.  It records the
    fleet job's last observed state (``environment.remote.state``, possibly ``running`` or ``interrupted`` inside klt's grace), not an
    outcome: the fleet job is still outstanding and holds no result."""
    return _body_all_corners_carry(rep, "batch_poll_timeout")


def body_corners_interrupted(rep) -> bool:
    """A report body whose every corner carries klt's ``batch_job_interrupted`` diagnostic: the fleet reclaimed the job and no corner ran.
    klt writes one such entry per declared corner (``_unrun_corner_report``); they are not measurements and not a runner's answer."""
    return _body_all_corners_carry(rep, "batch_job_interrupted")


def report_poll_timeout(rp: Path) -> bool:
    """``body_poll_timeout`` of the report at ``rp`` (False when it is missing or unreadable)."""
    try:
        return body_poll_timeout(json.loads(rp.read_text()))
    except (OSError, json.JSONDecodeError):
        return False


def report_interrupted(rp: Path) -> bool:
    """A report that says the fleet reclaimed the job and no corner was observed: ``environment.remote.state`` ``interrupted``,
    or every corner carrying klt's ``batch_job_interrupted`` diagnostic.  Such a report holds no result (the fleet's own
    wording is "re-run it"), so ``--retry-failed`` submits the job again; a whole-job timeout is not retried.
    Decided on the one document ``usable_report`` read, not on a second read of the file."""
    rep = usable_report(rp)
    return rep is not None and report_dict_interrupted(rep)


def report_dict_interrupted(rep: dict) -> bool:
    """`report_interrupted`'s criteria applied to an already-parsed, usable klt report."""
    if body_poll_timeout(rep):
        return False  # an exhausted poll budget is not klt's word that the grace elapsed: the job is still outstanding
    if ((rep.get("environment") or {}).get("remote") or {}).get("state") == "interrupted":
        return True
    return body_corners_interrupted(rep)


def launch_receipt(d: Path) -> dict | None:
    """What a ``--submit-only`` launch receipt (``job.json``) in ``d`` says, or None when ``d`` holds none.

    ``{"job_id": <id or None>, "refusal": None | {"code", "message"}}``: a receipt naming a job id is a launch
    that may still be running (collect it); one without is a refused launch, whose klt error is the diagnostic
    (``batch_no_capacity`` ...), taken from the receipt, else from ``klt.stderr``."""
    f = d / "job.json"
    if not f.is_file():
        return None
    body = _json_document(f.read_text())
    body = body if isinstance(body, dict) else {}
    job_id = body.get("job_id")
    if job_id:
        return {"job_id": job_id, "refusal": None}
    err = body.get("error") if isinstance(body.get("error"), dict) else {}
    if not err:
        e = d / "klt.stderr"
        env = _json_document(e.read_text()) if e.is_file() else None
        err = env.get("error") if isinstance(env, dict) and isinstance(env.get("error"), dict) else {}
        if not err and e.is_file():
            err = {"message": e.read_text()[-300:].strip()}
    return {"job_id": None, "refusal": {"code": err.get("code"), "message": str(err.get("message") or "launch refused (no job id, no klt error)")[:300]}}


TRIAGE_CAP = 600

# The one wording for "this request never reached the fleet".  Named, because a
# grader that treats it differently from a post-submission failure (iq-top keeps its
# pre-seeded per-point reason) must test for it without re-encoding the text, and
# because the "NOT SUBMITTED" prefix is asserted on by
# sim/iq-top/test_solver_sensitivity.py.
NOT_SUBMITTED = "NOT SUBMITTED / no report"

#: What the submitting client observed of one `klt sim` run, kept beside the request: `{"outcome": "returned", "exit": N}`
#: when klt returned, `{"outcome": "client_timeout", "timeout_s": N}` when the client gave up waiting.  A timeout leaves
#: no `report.json`, which on its own reads as "never submitted"; this record is what tells the two apart.
SUBMISSION_NAME = "submission.json"
#: A replayed outcome's structured ``error.code`` where its reconstructed report/stderr cannot carry it verbatim (``assemble``).
ERROR_CODE_NAME = "error-code.json"
# an `assemble`d outcome's source identity: beside the current report, and (renamed) inside the attemptN/ it is archived to
CURRENT_MARK = "current-imported-from.txt"
IMPORT_MARK = "imported-from.txt"
CLIENT_TIMEOUT = "CLIENT TIMEOUT"
#: `{"outcome": "submitting"}` is written BEFORE klt is invoked and replaced when klt returns or times out.  Finding it
#: with no report means the client was interrupted (or is still waiting) inside the call: a worker may have run.
SUBMIT_UNRESOLVED = "SUBMIT UNRESOLVED"
UNRESOLVED_OUTCOMES = ("client_timeout", "submitting")

FLEET_JOB_KEYS = ("job_id", "instance_type", "lifecycle", "runner_klt_version",
                  "client_klt_version", "elapsed_seconds", "state")


def load_request_report(d: Path, run_dir: Path, repo_root: Path, cap: int = TRIAGE_CAP) -> tuple[dict | None, str | None]:
    """One fleet request's gradeable klt report, or the scrubbed reason it cannot be graded.

    Exactly one of the two is None: `(report, None)` when `d/report.json` parses to a
    JSON object and carries per-corner results -- the same predicate `report_usable()`
    applies on the retry path -- and `(None, why)` for each of the three ways a request
    yields nothing to grade:

        no report.json       "NOT SUBMITTED / no report"
        unparseable          "NO JSON (klt failed before a report existed): <klt.stderr tail>"
        report without corners "klt error (no corners reported): <report error message>"

    "Unparseable" covers a document that is JSON but not an object (`[]`, `null`, a
    string): `klt sim --format json` prints an object, so anything else is klt failing
    ahead of its report, and the stderr tail is the diagnostic (issue #530).

    Every campaign grader used to carry its own copy of this block.  The copies had
    drifted into three wordings for a missing report, two for a report without
    corners, and stderr-tail caps of 500/600/800 (issue #322); one wording and one
    cap now serve all six.  The "NOT SUBMITTED" prefix is load-bearing --
    `sim/iq-top/test_solver_sensitivity.py` asserts on it.  `klt.stderr` is read only
    when it exists: klt can refuse before writing either file.
    """
    rep_path = d / "report.json"
    if not rep_path.is_file():
        return None, NOT_SUBMITTED
    try:
        rep = json.loads(rep_path.read_text())
    except json.JSONDecodeError:
        rep = None
    if not isinstance(rep, dict):
        err = d / "klt.stderr"
        tail = err.read_text()[-cap:] if err.is_file() else ""
        return None, "NO JSON (klt failed before a report existed): " + scrub(tail, run_dir, repo_root)
    if "corners" not in rep:
        msg = str((rep.get("error") or {}).get("message", rep))[:cap]
        return None, "klt error (no corners reported): " + scrub(msg, run_dir, repo_root)
    return rep, None


def request_failure(d: Path, why: str) -> dict:
    """The cause of a request that yielded no gradeable report, as fields a record can carry.

    `why` is `load_request_report()`'s reason.  Returns `{"outcome", "error_code", "submission"}`: `error_code` is the
    structured `error.code` klt printed (`batch_no_capacity`, ...) from `report.json`, else from the `klt.stderr`
    envelope, None when klt printed none -- the message alone ("fleet is full") never carries it; `submission` is
    the client's own observation (`SUBMISSION_NAME`), None for a request written before it existed.  A client
    timeout replaces the "NOT SUBMITTED" reason: no report exists because the client stopped waiting, not
    because nothing was submitted.
    """
    code = _error_code(d)
    sub = _submission_record(d)
    if sub and sub.get("outcome") == "client_timeout":
        why = (f"{CLIENT_TIMEOUT} (klt did not return within {sub.get('timeout_s')} s; no report was written, "
               "so whether a worker ran is not established)")
    elif sub and sub.get("outcome") == "submitting" and not (d / "report.json").is_file():
        why = (f"{SUBMIT_UNRESOLVED} (klt was launched and never recorded a result: still running or interrupted; "
               "no report was written, so whether a worker ran is not established)")
    elif (sub and sub.get("outcome") == "returned" and not (d / "report.json").is_file()
          and not (d / "job.json").is_file() and code != "batch_no_capacity"):
        # klt returned but its result is not on disk (the write was interrupted, or the directory was copied without
        # it): an attempted submission with no result and no affirmative refusal is unknown, never "not submitted"
        why = (f"{SUBMIT_UNRESOLVED} (klt returned exit {sub.get('exit')} but no result was published; "
               "whether a worker ran is not established)")
    return {"outcome": why, "error_code": code, "submission": sub}


def _error_code(d: Path) -> str | None:
    """The structured `error.code` klt printed in `d/report.json`, else in `d/klt.stderr`; None when it printed none."""
    for name in ("report.json", "klt.stderr"):
        f = d / name
        body = _json_document(f.read_text()) if f.is_file() else None
        err = body.get("error") if isinstance(body, dict) else None
        if isinstance(err, dict) and isinstance(err.get("code"), str):
            return err["code"]
    f = d / ERROR_CODE_NAME  # a replayed outcome's recorded code, when the reconstructed files cannot hold the envelope
    try:
        body = json.loads(f.read_text()) if f.is_file() else None
    except json.JSONDecodeError:
        body = None
    return body["code"] if isinstance(body, dict) and isinstance(body.get("code"), str) else None


def _submission_record(d: Path) -> dict | None:
    """`d/submission.json` as a dict, None when absent or unreadable (a request written before it existed)."""
    f = d / SUBMISSION_NAME
    try:
        sub = json.loads(f.read_text()) if f.is_file() else None
    except json.JSONDecodeError:
        sub = None
    return sub if isinstance(sub, dict) else None


def fleet_job_fields(report: dict) -> dict:
    """The fleet-job provenance a request record carries: `environment.remote` plus the report's own status.

    One key list for every grader.  `client_klt_version` is in it on purpose: a request
    record that omits it cannot show a client-versus-runner klt version skew, which is
    exactly what two of the six copies did before issue #322.  Keys absent from the
    report are recorded as None rather than dropped, so a record always has the same
    shape whatever the fleet reported.
    """
    remote = (report.get("environment") or {}).get("remote") or {}
    fields = {k: remote.get(k) for k in FLEET_JOB_KEYS}
    fields["corner_count"] = report.get("corner_count")
    fields["outcome"] = report.get("status")
    return fields


def _json_document_text(text: str) -> tuple[object, str] | None:
    """``_json_document``'s parse together with the text that parsed: all of ``text``, or its tail from the first ``{`` when
    non-JSON noise precedes the document.  None when nothing parses.  The second item is what a file read with a strict
    ``json.loads`` (``report.json``) has to hold for the document to be found again."""
    for candidate in (text, text[text.index("{"):] if "{" in text else None):
        if candidate is None:
            continue
        try:
            return json.loads(candidate), candidate
        except json.JSONDecodeError:
            continue
    return None


def _json_document(text: str):
    """Parse a JSON document that may be preceded by non-JSON noise (klt prints a plain
    line ahead of its error envelope).  None when nothing parses."""
    found = _json_document_text(text)
    return found[0] if found else None


#: What klt printed on stdout AHEAD of the JSON document it answered with (a client notice), kept beside the report it preceded.
#: ``report.json`` holds the document alone: its readers parse it strictly (``report_usable``, the graders), so a notice written
#: into it makes an answered fleet job read as one with no report -- a retry submits it again, a grader skips it.
STDOUT_NOTICE_NAME = "klt.stdout-notice"


def _split_report(stdout: str) -> tuple[str, str]:
    """klt's stdout as ``(the text to publish as report.json, the notice ahead of it)``.

    The text is the JSON document alone when klt printed anything ahead of it (``_json_document_text``, the parse the tolerant readers
    apply), so a strict reader of ``report.json`` finds what a tolerant one does; the notice is then what preceded the document, else
    ``""``.  Stdout that holds no JSON document is returned whole: klt failed ahead of its report, and its output stays the diagnostic
    it was."""
    found = _json_document_text(stdout)
    if found is None or found[1] == stdout:
        return stdout, ""
    return found[1], stdout[:len(stdout) - len(found[1])]


def _note_stdout_notice(name: str, notice: str) -> None:
    say(f"[note]   {name}: klt printed ahead of its report (kept in {STDOUT_NOTICE_NAME}, not part of report.json): {notice.strip()[:300]}")


def _republish_noisy_report(d: Path) -> bool:
    """Republish ``d/report.json`` as its JSON document alone when it was written with a client notice ahead of it; True when it was.

    The submit and attach paths publish the document alone (``_split_report``).  A report written before they did still holds the
    notice, and the strict readers take the job it names for one with no report, so a ``--retry-failed`` would submit that job again.
    The notice is kept first (``STDOUT_NOTICE_NAME``) and the report is then replaced in one step: ``d/report.json`` is the report as
    it was or the document, never absent or partial.  A write that fails raises with the report as it was, so the command stops
    before it selects anything and the next retry recovers the report.  A report that is already a JSON document, or holds none, is
    left alone.  The caller holds ``submit_lock(d)``."""
    rp = d / "report.json"
    if not rp.is_file():
        return False
    text, notice = _split_report(rp.read_text())
    if not notice:
        return False
    staged = [(d / (STDOUT_NOTICE_NAME + ".tmp"), d / STDOUT_NOTICE_NAME, notice), (d / "report.json.tmp", rp, text)]
    try:
        for tmp, _, body in staged:
            tmp.write_text(body)
        for tmp, dst, _ in staged:
            os.replace(tmp, dst)
    except BaseException:
        for tmp, _, _ in staged:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
        raise
    _note_stdout_notice(d.name, notice)
    return True


#: Where an archived attempt keeps the fleet's own status of a job that never completed (Spot-reclaimed):
#: ``archive_interrupted`` writes it, ``attempt_message`` reads it.
FLEET_STATUS_NAME = "fleet-status.json"


def attempt_message(ad: Path) -> str:
    """One archived attempt's outcome: the report's error/status, else klt's stderr error envelope.

    An attempt the fleet ended by Spot reclamation holds no report: its outcome is the fleet's own
    status (``FLEET_STATUS_NAME``, written by ``archive_interrupted`` from ``klt sim --job-status``).
    """
    f = ad / FLEET_STATUS_NAME
    if f.is_file():
        body = _json_document(f.read_text())
        if isinstance(body, dict) and body.get("state"):
            return (f"fleet job {body.get('job_id')} {body['state']}: {body.get('detail')} "
                    f"({body.get('elapsed_seconds')} s before the reclaim; {body.get('updated_at')}; no report: klt sim --job-status)")
    sub = _submission_record(ad)
    if sub and sub.get("outcome") == "client_timeout":
        return (f"{CLIENT_TIMEOUT}: klt did not return within {sub.get('timeout_s')} s; no report, "
                "whether a worker ran is not established")
    if sub and sub.get("outcome") == "submitting" and not (ad / "report.json").is_file():
        return f"{SUBMIT_UNRESOLVED}: klt was launched and never recorded a result; whether a worker ran is not established"
    if (sub and sub.get("outcome") == "returned" and not (ad / "report.json").is_file()
            and not (ad / "job.json").is_file() and _error_code(ad) != "batch_no_capacity"):
        # the same attempted-but-unpublished wording `request_failure` gives the live request, so archiving it (or
        # replaying a record that quotes it) keeps the exit code and the unknown execution status
        return (f"{SUBMIT_UNRESOLVED}: klt returned exit {sub.get('exit')} but no result was published; "
                "whether a worker ran is not established")
    for name in ("report.json", "klt.stderr"):
        f = ad / name
        if not f.is_file():
            continue
        body = _json_document(f.read_text())
        if isinstance(body, dict) and (body.get("error") or body.get("status")):
            return (body.get("error") or {}).get("message") or ("report status " + str(body.get("status")))
    tail = (ad / "klt.stderr").read_text()[-300:].strip() if (ad / "klt.stderr").is_file() else ""
    return "unparseable report" + (f": {tail}" if tail else "")


def attempt_messages(d: Path, run_dir: Path, repo_root: Path, cap: int = 400) -> list[str]:
    """A request's `failed_earlier_attempts`: one scrubbed line per `attemptN/` under `d`, oldest first.

    `submit_prepared` archives each superseded submit as `attemptN/report.json`
    (klt's stdout) + `attemptN/klt.stderr`; both are read, because klt writes its
    `--format json` error envelope to stderr when it refuses before any report exists.
    A Spot-reclaimed attempt keeps its receipt and the fleet's status instead
    (`archive_interrupted`).  Sorted numerically, so attempt10 follows attempt9 rather than attempt1.
    """
    def order(p: Path) -> tuple[int, str]:
        n = p.name[len("attempt"):]
        return (int(n) if n.isdigit() else 0, p.name)

    return [scrub(attempt_message(ad), run_dir, repo_root)[:cap] for ad in sorted(d.glob("attempt*"), key=order)]


def attempt_error_codes(d: Path) -> list[str | None]:
    """The structured ``error.code`` of each ``attemptN/`` under ``d``, in `attempt_messages` order (None: klt printed none)."""
    def order(p: Path) -> tuple[int, str]:
        n = p.name[len("attempt"):]
        return (int(n) if n.isdigit() else 0, p.name)

    return [_error_code(ad) for ad in sorted(d.glob("attempt*"), key=order)]


def refused_attempt_count(d: Path) -> int:
    """How many of `d`'s archived attempts are ESTABLISHED refusals: the fleet's own structured `batch_no_capacity`.

    A client timeout, an interrupted submit, a Spot reclaim or any other klt error is a failed attempt but not a
    proven refusal -- whether a worker ran is not established -- so it is not counted here (`len(attempt_messages())`
    counts them all)."""
    n = 0
    for ad in d.glob("attempt*"):
        sub = _submission_record(ad)
        if (sub or {}).get("outcome") in UNRESOLVED_OUTCOMES or (ad / FLEET_STATUS_NAME).is_file():
            continue
        n += _error_code(ad) == "batch_no_capacity"
    return n


def file_sha256(path: Path) -> str | None:
    """A file's sha256 hex digest, or None when it is not on disk (never an invented value)."""
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def report_deck_mismatch(d: Path) -> str | None:
    """Why the klt report in ``d`` was not produced from the deck prepared in ``d``, or None.

    A report names the input it simulated (``provenance.input.content_hash``, role ``netlist``).
    Comparing it with the sha256 of the prepared ``netlist.spice`` catches a report, or a deck,
    filed under the wrong case, rate or circuit variant. A directory with no deck, no parseable
    report, or a report that names no netlist hash has nothing to compare and returns None.
    """
    nl, rp = d / "netlist.spice", d / "report.json"
    if not nl.is_file() or not rp.is_file():
        return None
    try:
        rep = json.loads(rp.read_text())
    except ValueError:
        return None
    inp = ((rep.get("provenance") or {}).get("input") or {}) if isinstance(rep, dict) else {}
    want = inp.get("content_hash")
    if not want or inp.get("role", "netlist") != "netlist":
        return None
    have = file_sha256(nl)
    if str(want).removeprefix("sha256:") != have:
        return f"the fleet report simulated input {str(want)[:19]}... but the prepared deck hashes sha256:{have[:12]}..."
    return None


def walk_request(req: dict, run_dir: Path, repo_root: Path, declared: list[tuple[str, float, float]], info: dict, t0: float, *,
                 grade, compress, transitions, write_trace, log_header,
                 row_keys: dict | None = None, point_fields=None, report_fields=None, refuse=None,
                 corners_dir: Path | None = None, write: bool = False,
                 subdir: str | None = None, out_name: str | None = None) -> dict:
    """One fleet request's per-point record: every declared point, graded or NOT_COVERED.

    The walk `run_brownout_campaign.analyze_request()` and `run_glitch_campaign.
    analyze_request()` each carried as a private copy (57 identical lines, four lockstep
    edits in two days -- issue #651).  The walk owns what is the same in every campaign:
    the archived-attempt lines, the report triage (`load_request_report()`), the
    submitted-vs-reported netlist sha256, the fleet job fields (`fleet_job_fields()`) and
    the runner / client PDK pair, then each reported corner -- artifacts, waveform load,
    grade, the `stored_trace` agreement block, the `.log` through `point_log()` -- and
    the NOT_COVERED tail for declared corners the report left out.

    `info` is the request's record so far (tag, kind, stimulus, tstop_s, tmax_s, ...);
    the walk completes it in place and returns `{"info": info, "points": [...]}`.  What
    differs per campaign is passed in, and each driver's record keeps its exact keys:

        grade(wave, vf)           the checker's verdict for one corner's waveform
        refuse(c, deck_text, proc, temp, matches_report)
                                  optional: the point's result when the driver will not
                                  grade that corner at all (the glitch deck attribution),
                                  else None.  It replaces the grade; it does not skip it
        compress(wave) / transitions(rows, vf, t0) / write_trace(path, rows)
                                  the checker's event-preserving trace codec
        log_header(c, pt, proc, temp, vf)
                                  the point `.log`'s header lines (written when `write`)
        row_keys                  extra keys on every point row, NOT_COVERED rows too
        point_fields(c, log_text) extra keys on each reported corner's row
        report_fields(rep)        extra `info` keys read from the loaded report
        subdir / out_name        optional: a sub-directory of the request's own to walk
                                  (one declared fleet job of a split request) and the
                                  directory under `corners_dir` its trace and `.log` go
                                  to; default: the request's own directory, `<tag>/`

    A corner with no waveform is never graded: it is ERROR with `error_class` from
    `classify_error()`, unless `refuse` supplied the result.  With `write`, the trace
    (`.trace.csv.gz`) and `.log` go under `corners_dir/<tag>/`.
    """
    d = run_dir / req["tag"] / subdir if subdir else run_dir / req["tag"]
    out = corners_dir / (out_name or req["tag"]) if corners_dir is not None else None
    row_keys = row_keys or {}
    attempts = attempt_messages(d, run_dir, repo_root)
    if attempts:
        info["failed_earlier_attempts"] = attempts
    rep, why = load_request_report(d, run_dir, repo_root)
    if rep is not None and body_corners_interrupted(rep) and not body_poll_timeout(rep):
        # the fleet reclaimed the job and klt wrote an unrun entry per corner: no runner answered, so nothing is graded (an ERROR per corner would
        # count a reclaimed job as covered, as a usable report and as a runner-PDK job).  The interruption and job id stay on the row, the
        # corners stay NOT_COVERED, and the report file itself still makes the job retry-eligible (`report_interrupted`).
        remote = (rep.get("environment") or {}).get("remote") or {}
        rep, why = None, (f"fleet job {remote.get('job_id')} was reclaimed (batch_job_interrupted, last observed state {remote.get('state')}); "
                          f"no corner ran, no result")
        info["job_id"], info["state"] = remote.get("job_id"), remote.get("state")
        info["runner_pdk"], info["client_pdk_report"] = {}, {}
    elif rep is not None and body_poll_timeout(rep):
        # the attach ran out of its poll budget: the fleet job has not answered, so its corners hold no result (an ERROR per corner here would
        # count a still-running job as graded); they stay NOT_COVERED, with the polling reason and the job id, until a terminal report arrives
        remote = (rep.get("environment") or {}).get("remote") or {}
        rep, why = None, (f"fleet job {remote.get('job_id')} still outstanding: batch_poll_timeout polling "
                          f"(last observed state {remote.get('state')}); no result yet")
        # the accepted job stays identifiable: its id and last observed state ride the job row (so the points' `job_id` and the mapping's
        # successor id carry it, and it is not a submit failure); the grades stay NOT_COVERED
        info["job_id"], info["state"] = remote.get("job_id"), remote.get("state")
        info["runner_pdk"], info["client_pdk_report"] = {}, {}  # no result, so no stamp yet (the keys a job that ran always carries)
    pts = []
    if rep is None:
        info["outcome"] = why
        for p, t, v in declared:
            pts.append({"id": corner_id(p, t, v), "tag": req["tag"], **row_keys, "process": p, "temperature_c": t, "supply_v": v, "outcome": "NOT_COVERED", "reason": why})
        return {"info": info, "points": pts}
    info["netlist_sha256_submitted"] = file_sha256(d / "netlist.spice")
    info["netlist_sha256_reported"] = (rep.get("environment") or {}).get("netlist_sha256")
    info["netlist_matches_report"] = info["netlist_sha256_submitted"] is not None and info["netlist_sha256_submitted"] == info["netlist_sha256_reported"]
    info.update(fleet_job_fields(rep))
    if report_fields is not None:
        info.update(report_fields(rep))
    # Both PDK values this job's report carries, each under a key that says whose it is:
    # the stamp of the machine that RAN the corners (`runner_pdk()`, the repo's
    # one reader of it) and, separately, the PDK the submitting CLIENT resolved for
    # itself.  This record used to store the client's value as `pdk.fleet_pdk_report`
    # (issue #328); only a request that reached the fleet carries either key at all, so a
    # request that never ran is not counted as a job that reported no stamp.
    info["runner_pdk"] = runner_pdk(rep)
    info["client_pdk_report"] = (rep.get("provenance") or {}).get("pdk") or {}
    seen = set()
    for c in rep.get("corners", []):
        proc, vf, temp = c["process"], c["supply_v"]["vset"], c["temperature_c"]
        cid = corner_id(proc, temp, vf)
        seen.add(cid)
        art = c.get("artifacts") or {}
        wave_path = Path(art["waveform"]) if art.get("waveform") else None
        log_text = Path(art["log"]).read_text() if art.get("log") and Path(art["log"]).is_file() else ""
        deck_text = Path(art["deck"]).read_text() if art.get("deck") and Path(art["deck"]).is_file() else ""
        pt = {"id": cid, "tag": req["tag"], **row_keys, "process": proc, "temperature_c": temp, "supply_v": vf, "klt_status": c.get("status"), "runtime_s": c.get("runtime_s"),
              "ngspice": fleet_ngspice(log_text), **(point_fields(c, log_text) if point_fields is not None else {}),
              "measurements": {m["name"]: m.get("value") for m in c.get("measurements", [])},
              "diagnostics": [{"severity": dg.get("severity"), "code": dg.get("code"), "message": scrub(dg.get("message", ""), run_dir, repo_root)[:400]} for dg in c.get("diagnostics", [])]}
        wave, load_err = None, None
        if wave_path is not None and wave_path.is_file():
            try:
                wave = load_wave(wave_path)
            except Exception as err:  # noqa: BLE001
                load_err = f"waveform unreadable: {err!r}"
        res = grade(wave, vf)
        refused = refuse(c, deck_text, proc, temp, info["netlist_matches_report"]) if refuse is not None else None
        if refused:
            res = refused
        elif wave is None:
            res["detail"] = load_err or "no waveform artifact for this corner"
            res["error_class"] = classify_error(c, log_text)
        pt["outcome"] = res["verdict"]
        pt["check"] = res
        if wave is not None and res["verdict"] != "ERROR":
            rows = compress(wave)
            stt = transitions(rows, vf, t0)
            n_as, n_rel = res["resetn"]["n_assert"], res["resetn"]["n_release_after_t0"]
            pt["stored_trace"] = {"rows": len(rows), "full_samples": len(wave["time"]), "n_assert": stt["n_assert"], "n_release": stt["n_release"],
                                  "agrees_with_full_resolution": stt["n_assert"] == n_as and stt["n_release"] == n_rel}
            if write:
                write_trace(out / f"{cid}.trace.csv.gz", rows)
        if write:
            header = log_header(c, pt, proc, temp, vf)
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{cid}.log").write_text(point_log(c, header, run_dir, repo_root))
        pts.append(pt)
    for p, t, v in declared:
        cid = corner_id(p, t, v)
        if cid not in seen:
            pts.append({"id": cid, "tag": req["tag"], **row_keys, "process": p, "temperature_c": t, "supply_v": v, "outcome": "NOT_COVERED",
                        "reason": "corner absent from an otherwise returned report"})
    return {"info": info, "points": pts}


def _next_attempt(d: Path) -> Path:
    """The next free ``attemptN/`` under ``d`` (N = the first free number)."""
    n = 1
    while (d / f"attempt{n}").exists():
        n += 1
    return d / f"attempt{n}"


def _archive_attempt(d: Path, keep_receipt: bool = False) -> Path | None:
    """Move d's current report.json / klt.stderr / job.json / submission.json into attemptN/ (N = the first free number): never overwritten.

    `keep_receipt` leaves `job.json` in place: an attach re-reads the same job, so its launch receipt must stay
    reachable for a re-collect, `--reattach` and the `--retry-failed` pending guard.  Returns the attempt
    directory, or None when there was nothing to archive.  A notice klt printed ahead of the report (`STDOUT_NOTICE_NAME`)
    is that report's own and goes with it.
    """
    names = [n for n in ("report.json", "klt.stderr", STDOUT_NOTICE_NAME, "job.json", SUBMISSION_NAME, ERROR_CODE_NAME)
             if (d / n).is_file() and not (keep_receipt and n == "job.json")]
    if not names:
        return None
    ad = _next_attempt(d)
    ad.mkdir()
    try:
        for name in names:  # the replayed code and the occurrence mark are the archived outcome's own: the next attempt must not read them
            shutil.move(str(d / name), str(ad / name))
        if (d / CURRENT_MARK).is_file():
            shutil.move(str(d / CURRENT_MARK), str(ad / IMPORT_MARK))
    except BaseException:
        _unarchive_attempt(d, ad)  # a half-done archive leaves the previous outcome exactly where it was
        raise
    return ad


def _unarchive_attempt(d: Path, ad: Path) -> None:
    """Undo `_archive_attempt`: put every file of `ad` back as d's current outcome and drop the empty attempt directory.

    Best effort per file (a failure here must not mask the error being handled); an item that cannot be moved back
    stays in `ad`, still reachable as the attempt it was archived into.
    """
    for src in sorted(ad.iterdir()):
        dst = d / (CURRENT_MARK if src.name == IMPORT_MARK else src.name)
        try:
            if not dst.exists():
                shutil.move(str(src), str(dst))
        except OSError:
            pass
    try:
        ad.rmdir()
    except OSError:
        pass


def _swap_in_report(d: Path, report_text: str, stderr_text: str, notice: str = "") -> Path:
    """Archive d's current outcome as ``attemptN/`` and publish ``report_text`` / ``stderr_text`` in its place; ``d/report.json`` is never absent.
    ``notice`` (what klt printed ahead of ``report_text``) is published beside it as ``STDOUT_NOTICE_NAME``; the archived outcome's own goes with it.

    ``_archive_attempt`` moves the report away before its replacement exists.  That suits a new submit, and not a report that is the only
    record of the fleet job being answered (``reattach_polled``; ``d`` holds no ``job.json``): a publish that then failed (a full disk) or
    was interrupted would leave no report, and the next ``--retry-failed`` would submit that job again.  So the new files are staged in
    full first, the old outcome is COPIED into ``attemptN/``, and one ``os.replace`` swaps the report: at every instant ``d/report.json`` is
    the old report or all of the new one.  A failure up to and including the swap removes the staged files and the copy, leaving ``d`` as
    it was, and is re-raised; everything that needs disk space happens before the swap, and only after it do the old outcome's other
    files leave ``d``.  A process killed just before the swap can leave its copy behind as an extra ``attemptN/``; the report in ``d`` is
    untouched.  Returns the attempt directory.
    """
    names = [n for n in ("report.json", "klt.stderr", STDOUT_NOTICE_NAME, SUBMISSION_NAME, ERROR_CODE_NAME) if (d / n).is_file()]
    texts = {"report.json": report_text, "klt.stderr": stderr_text, **({STDOUT_NOTICE_NAME: notice} if notice else {})}
    staged = {n: d / (n + ".tmp") for n in texts}
    ad, made = _next_attempt(d), False
    try:
        for n, tmp in staged.items():
            tmp.write_text(texts[n])
        ad.mkdir()
        made = True
        for n in names:
            shutil.copy2(d / n, ad / n)
        if (d / CURRENT_MARK).is_file():
            shutil.copy2(d / CURRENT_MARK, ad / IMPORT_MARK)
        os.replace(staged["report.json"], d / "report.json")
    except BaseException:
        for tmp in staged.values():
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
        if made:
            shutil.rmtree(ad, ignore_errors=True)
        raise
    os.replace(staged["klt.stderr"], d / "klt.stderr")
    if notice:
        os.replace(staged[STDOUT_NOTICE_NAME], d / STDOUT_NOTICE_NAME)
    else:
        (d / STDOUT_NOTICE_NAME).unlink(missing_ok=True)  # the archived report's notice, not this one's: its copy is in attemptN/
    for n in (SUBMISSION_NAME, ERROR_CODE_NAME, CURRENT_MARK):  # the archived outcome's own: its copies are in attemptN/
        (d / n).unlink(missing_ok=True)
    return ad


def archive_interrupted(d: Path, status: dict) -> Path:
    """Archive the launch receipt of a Spot-interrupted job as the attempt it was, with the fleet's own status beside it.

    ``status`` is ``job_status()``'s document.  The job never completed, so there is no report to keep: the
    attempt directory holds the receipt (``job.json``), klt's stderr and ``FLEET_STATUS_NAME`` -- what
    ``attempt_message`` reads, so the record names the reclamation as this attempt's outcome instead of an
    unparseable report.  The job directory itself is left as a never-submitted one, so ``run --retry-failed``
    submits the declared job again.
    """
    ad = _archive_attempt(d) or _next_attempt(d)
    ad.mkdir(exist_ok=True)
    (ad / FLEET_STATUS_NAME).write_text(json.dumps(status, indent=2, sort_keys=True) + "\n")
    return ad


def _klt_report_status(stdout: str) -> str:
    """The status a klt `--format json` document carries: `?` without one, `NO-JSON` when stdout is not a JSON object."""
    try:
        body = json.loads(stdout)
    except json.JSONDecodeError:
        body = None
    return body.get("status", "?") if isinstance(body, dict) else "NO-JSON"


# errno values that prove the client process never existed: the child could not exec the program (it reports the failure over the
# exec-status pipe, with the program as `filename`) or the parent could not create the process / its pipes at all.
_EXEC_FAILED = frozenset({errno.ENOENT, errno.EACCES, errno.ENOEXEC, errno.ENOTDIR, errno.ETXTBSY})
_SPAWN_FAILED = frozenset({errno.EAGAIN, errno.ENOMEM, errno.EMFILE, errno.ENFILE})


def _raised_after_start(exc: BaseException) -> bool:
    """True when `exc` was raised by a client process that already existed: from `communicate`/`wait` (reading its output, reaping it)."""
    tb = exc.__traceback__
    while tb is not None:
        if tb.tb_frame.f_code.co_name in ("communicate", "_communicate", "wait", "_wait") and "subprocess" in tb.tb_frame.f_code.co_filename.rsplit("/", 1)[-1]:
            return True
        tb = tb.tb_next
    return False


def _client_never_started(exc: OSError, program: str) -> bool:
    """True only when `exc` establishes that the klt client was never executed, so nothing can have reached the fleet.

    Everything else stays in flight: an I/O error on the parent's read of the exec-status pipe (`EIO`) arrives *after* a successful
    exec, so the child may already have submitted its job.  Positive evidence is required: the child's own exec failure (an exec-type
    errno naming `program`), or the parent failing to fork / open pipes (a spawn-type errno).  A traceback through
    `communicate`/`wait` is also proof of a started child, whatever the errno.
    """
    if _raised_after_start(exc):
        return False
    if exc.errno in _EXEC_FAILED:
        return exc.filename in (program, None)
    return exc.errno in _SPAWN_FAILED


SUBMIT_TIMEOUT_S = 4 * 3600


SUBMIT_LOCK_NAME = ".submit.lock"
RUN_LOCK_NAME = ".run.lock"


class SubmitInFlight(RuntimeError):
    """Another process holds the submit lock of this request directory (an initial submit, a retry or an attach)."""


@contextlib.contextmanager
def submit_lock(d: Path, name: str = SUBMIT_LOCK_NAME):
    """Exclusive, non-blocking lock on a request directory for the whole archive -> submit -> publish sequence.

    A second writer of the same run/request (an overlapping `run --retry-failed`, an attach) would archive the first
    writer's receipt, submit the same work twice and replace its report.  It is refused here instead, loudly.  The lock
    is an OS `flock`, so it dies with its holder: a process that exited (or was killed) leaves nothing to clear, and
    a retry after that is the normal recovery path.
    """
    d.mkdir(parents=True, exist_ok=True)
    with open(d / name, "a") as fh:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SubmitInFlight(f"{d}: another process is submitting or collecting this request; "
                                 "wait for it to exit, then retry") from None
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def run_lock(run_dir: Path):
    """Exclusive, non-blocking lock on a whole campaign run directory, held from work selection through publication.

    The per-request `submit_lock` only serialises one request; two commands on the same run ID (an initial run and
    `--retry-failed`, or two retries) would each select the same unusable work and the second would submit whatever
    the first had not reached yet.  Raises `SubmitInFlight` when another process holds the run.
    """
    return submit_lock(run_dir, RUN_LOCK_NAME)


def _write_atomic(path: Path, text: str) -> None:
    """Write `text` so `path` holds either its old content or all of the new, never a truncated file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def submit_prepared(d: Path, netlist: str | None, request: dict, submit_msg: str, done_label: str,
                    files: dict[str, str] | None = None, submit_only: bool = False,
                    return_client_timeout: bool = False, on_locked=None, *,
                    before_launch=None, on_not_started=None, keep_answer_on_write_error: bool = False) -> dict:
    """Archive d's earlier attempt, write netlist.spice + request.json, run `klt sim --backend batch`.

    An earlier attempt's report.json/klt.stderr is archived to attemptN/, never
    overwritten. `submit_msg`/`done_label` are the texts after "[submit] " and
    "[done]   " in the log lines. A fleet capacity refusal is waited out by klt itself
    (`batch.capacity_wait_s` in the request); this makes exactly one klt run.

    `netlist` is None for a `decks[]` request, which carries no `netlist` field; its
    per-unit decks and inputs are passed as `files`, a map of d-relative paths to their
    text, written before the submit so each `decks[].deck`/`inputs[].path` resolves
    against the request file's own directory (see `deck_request()`).

    With `submit_only` the run is `klt sim --submit-only`: the job is launched and klt
    returns at once with its receipt, kept as `job.json` -- not a report, so nothing is
    gradeable until `attach_submitted()` has collected the job. A job can then outlive
    the session that launched it.

    The client's own observation is recorded in `submission.json` before klt is invoked (`submitting`) and replaced
    when klt returns (`returned`) or the client gives up (`client_timeout`), so a request left holding `submitting`
    was interrupted inside the call.  klt's stderr is written into `klt.stderr` as klt writes it (the file is klt's
    stderr, never a captured pipe), so that request also holds what klt had printed: the `batch job <id>` line it
    prints ahead of its upload, which names the fleet job a stopped submit may have staged.  A client timeout is
    re-raised (`subprocess.TimeoutExpired`, receipt already written) unless `return_client_timeout`, which returns
    `{"exit": None, "status": "CLIENT-TIMEOUT"}` instead for a caller that records the structured result.

    Returns `{"exit", "status"}`: klt's own exit code, and the report's `status` --
    `?` when the object carries none, `NO-JSON` when stdout is not a JSON object
    (klt failed ahead of its report; the diagnostic is the saved `klt.stderr`).
    A blocking run's `report.json` is klt's JSON document alone: a client notice printed
    ahead of it is kept beside it (`STDOUT_NOTICE_NAME`), so the strict readers of the
    report -- the retry selection among them -- find the job it names.
    A `--submit-only` run adds `"job_id"` (None when the launch was refused); a blocking run adds it when its report names the fleet job.

    `before_launch`, when given, is called once everything is on disk and immediately before klt runs: a caller that must record
    "the fleet may now hold a job" does so there, so a local failure while preparing (full disk, bad input) proves nothing reached
    the fleet.  An exception from it stops the submit before klt is invoked and withdraws the `submitting` receipt.

    `on_not_started`, when given, is called when the operating system could not start the klt client at all (`subprocess.run` raised
    `OSError`: no process, so nothing reached the fleet), just before that error propagates: a caller that recorded "the fleet may now
    hold a job" in `before_launch` withdraws it there.  A client that did start and then timed out or died raises no `OSError` and
    leaves the attempt in flight -- the fleet may hold its job.

    A receipt file (`job.json`, `report.json`) that cannot be written raises its `OSError`, as it always has, so the
    caller sees the failure.  With `keep_answer_on_write_error` the error is instead returned as `res["write_errors"]` together with
    the fleet's answer, for a caller that records the attempt from that answer itself (the brownout ledger).  `klt.stderr` is
    opened before klt runs, so a failure to create it is a preparation failure: it raises ahead of `before_launch`, leaving
    no in-flight record to withdraw.

    `on_locked()`, when given, runs once the submit lock is held AND the request has been durably prepared (the previous
    attempt archived, `request.json` written), immediately before klt is invoked: a caller that records "this request was
    submitted" in its own metadata does it there.  A refused lock (`SubmitInFlight`) or a preparation failure (an archive
    or write that raises) therefore leaves that metadata describing the attempt that actually holds the directory, never a
    request that was not put in place.  A raising callback stops the submit before klt runs.
    """
    with submit_lock(d):
        return _submit_prepared_locked(d, netlist, request, submit_msg, done_label, files, submit_only, before_launch, on_not_started,
                                       keep_answer_on_write_error, return_client_timeout, on_locked)


def _submit_prepared_locked(d: Path, netlist: str | None, request: dict, submit_msg: str, done_label: str,
                            files: dict[str, str] | None, submit_only: bool, before_launch, on_not_started,
                            keep_answer_on_write_error: bool, return_client_timeout: bool, on_locked=None) -> dict:
    # the files this preparation replaces, so a failure part-way leaves the previous attempt as it was: its report, receipt
    # AND the deck/request it ran, never a new deck beside the old job's request.  They are read BEFORE anything is
    # archived: an unreadable deck then fails with the previous attempt (receipt included) still in place.
    targets = ([d / "netlist.spice"] if netlist is not None else []) + [d / rel for rel in (files or {})] + [d / "request.json"]
    before = {t: (t.read_bytes() if t.is_file() else None) for t in targets}
    ad = None
    try:
        ad = _archive_attempt(d)
        if netlist is not None:
            (d / "netlist.spice").write_text(netlist)
        for rel, text in (files or {}).items():
            unit_file = d / rel
            unit_file.parent.mkdir(parents=True, exist_ok=True)
            unit_file.write_text(text)
        _write_atomic(d / "request.json", json.dumps(request, indent=2) + "\n")
        if on_locked is not None:
            on_locked()
    except BaseException:
        for t, data in before.items():
            try:
                if data is None:
                    t.unlink(missing_ok=True)
                else:
                    _write_atomic(t, data.decode()) if t.name == "request.json" else t.write_bytes(data)
            except OSError:
                pass  # e.g. the read-only file that made the preparation fail: its content was never changed
        if ad is not None:
            _unarchive_attempt(d, ad)
        raise
    (d / SUBMISSION_NAME).write_text(json.dumps({"outcome": "submitting"}, indent=2) + "\n")
    # klt writes its own stderr straight into the receipt (a file, never a captured pipe): a driver stopped inside the
    # call -- at the capacity wait, mid-upload, mid-launch -- leaves what klt had printed, the `batch job <id>` line it
    # prints ahead of its upload, which names the fleet job it went on to stage.  Opened ahead of `before_launch`: a
    # receipt that cannot be created proves klt was never invoked, like any other preparation failure.
    try:
        err = open(d / "klt.stderr", "wb")
    except BaseException:
        (d / SUBMISSION_NAME).unlink(missing_ok=True)  # `submitting` says klt was invoked; it was not
        raise
    with err:
        cmd = ["klt", "sim", str(d / "request.json"), "--backend", "batch", "-o", str(d / "out"), "--format", "json"]
        if submit_only:
            cmd.append("--submit-only")
        say(f"[submit] {submit_msg}")
        if before_launch is not None:
            try:
                before_launch()
            except BaseException:
                (d / SUBMISSION_NAME).unlink(missing_ok=True)  # as above: klt was not invoked, so nothing is in flight
                raise
        try:
            p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=err, text=True, timeout=SUBMIT_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            # The client stopped waiting; nothing says whether a worker ran.  klt's stderr is already in the receipt as klt
            # left it; write no report (there is none), and record the timeout so the record never reads this request as
            # "not submitted".  The client existed, so its job may be held: the attempt stays in flight (no `on_not_started`).
            _write_atomic(d / SUBMISSION_NAME, json.dumps({"outcome": "client_timeout", "timeout_s": SUBMIT_TIMEOUT_S}, indent=2) + "\n")
            say(f"[done]   {done_label}: klt did not return within {SUBMIT_TIMEOUT_S} s (client timeout; worker execution unknown)")
            if not return_client_timeout:
                raise
            res = {"exit": None, "status": "CLIENT-TIMEOUT"}
            return {**res, "job_id": None} if submit_only else res
        except OSError as exc:
            # Only a failure to create the process proves nothing reached the fleet.  An OSError raised while reading a started child's output
            # (or waiting for it) comes from communicate()/wait(): the client existed, so its job may be held and the attempt stays in flight.
            if on_not_started is not None and _client_never_started(exc, cmd[0]):
                on_not_started()
            raise
    stderr_text = (d / "klt.stderr").read_text(errors="replace")
    # klt has answered: whatever the fleet said must survive a local write that fails from here on (a full disk).  The answer, and the error
    # envelopes it carried (``error_envelopes``), are returned in ``res`` so the caller records the attempt from them even when a receipt
    # file could not be written; a confirmed pre-launch refusal is then not read later as an answer that never arrived.
    write_errors = []
    def keep(name: str, text: str) -> None:
        try:
            _write_atomic(d / name, text)
        except OSError as exc:
            if not keep_answer_on_write_error:
                raise
            write_errors.append(f"{name}: {exc}")
    # klt's stderr is already in the receipt, as klt wrote it.  Publish the result BEFORE the receipt says it was returned: an
    # interruption between the two leaves `submitting` (unresolved: a worker may have run), never a `returned` receipt with no
    # result behind it.
    # A blocking run's report is published as its JSON document alone, the notice klt printed ahead of it beside it: the report is the only
    # record of the accepted job (no ``job.json``), and the retry path reads it strictly -- a notice left inside it would send that job to
    # the fleet a second time.  A ``--submit-only`` receipt is kept as klt printed it: every reader of ``job.json`` parses tolerantly.
    text, notice = (p.stdout, "") if submit_only else _split_report(p.stdout)
    keep("job.json" if submit_only else "report.json", text)
    if notice:
        keep(STDOUT_NOTICE_NAME, notice)
        _note_stdout_notice(d.name, notice)
    body = _json_document(p.stdout)
    errs = [doc["error"] for doc in (body, _json_document(stderr_text)) if isinstance(doc, dict) and doc.get("error")]
    res = {"exit": p.returncode, "status": _klt_report_status(text)}
    if errs:
        res["error_envelopes"] = errs
    if submit_only:
        # the same tolerant parse ``launch_receipt`` applies when it reads ``job.json`` back: a client notice ahead of the JSON receipt
        # must not make the submit forget the id of a job the fleet accepted
        parsed = _json_document(p.stdout)
        res["job_id"] = parsed.get("job_id") if isinstance(parsed, dict) else None
    elif isinstance(body, dict):
        # a blocking run that the fleet accepted names its job in the report (``environment.remote.job_id``): carried in ``res`` so the
        # caller records it even when ``report.json`` could not be written
        jid = ((body.get("environment") or {}).get("remote") or {}).get("job_id")
        if jid:
            res["job_id"] = jid
    if not write_errors:  # a result that could not be published stays `submitting` (unresolved), never `returned`
        keep(SUBMISSION_NAME, json.dumps({"outcome": "returned", "exit": p.returncode}, indent=2) + "\n")
    if write_errors:
        res["write_errors"] = write_errors
    say(f"[done]   {done_label}: exit {p.returncode}, report status {res['status']}")
    return res


def holds_receipt_of(d: Path, job_id: str) -> bool:
    """Whether ``d/job.json`` is still the launch receipt of fleet job ``job_id``: the job directory still belongs to the attempt that job answers.
    A later submit archives the receipt as it starts (``submit_prepared``), so a directory that no longer holds it has moved on to that submit."""
    try:
        receipt = launch_receipt(d)  # the parser that chose this job_id (tolerates a leading client notice), not a stricter one
    except OSError:
        return False
    return receipt is not None and receipt["job_id"] == job_id


def _late_report_dir(d: Path, job_id: str) -> Path:
    """Where the report of ``job_id`` goes once a later submit has taken ``d``: the archived attempt that holds that job's receipt (when it has no
    report yet), else a fresh ``attemptN/``.  Never ``d`` itself, never an existing file."""
    for ad in sorted(d.glob("attempt*")):
        if ad.is_dir() and holds_receipt_of(ad, job_id) and not (ad / "report.json").exists():
            return ad
    ad = _next_attempt(d)
    ad.mkdir()
    return ad


def _publish_attached(where: Path, report_text: str, stderr_name: str, stderr_text: str, notice: str) -> None:
    """Publish an attach's answer in ``where`` with the report LAST: ``report.json`` lands only once what goes beside it is written.

    A collect takes a usable ``report.json`` for a job it already collected.  Written first, a report whose notice or stderr write
    then failed (a full disk) left exactly that: a completed job the ledger never recorded, skipped by every later collect and never
    graded.  The diagnostics are therefore written first and the report is the step that publishes the answer; a write that fails
    raises with no report in place (the diagnostics this call wrote are removed again), so the next collect attaches to the same
    fleet job and records, grades and stores it once, the notice klt prints then kept with it."""
    written: list[Path] = []
    try:
        for name, body in ((STDOUT_NOTICE_NAME, notice), (stderr_name, stderr_text)):
            if name == STDOUT_NOTICE_NAME and not body:
                continue
            _write_atomic(where / name, body)
            written.append(where / name)
        _write_atomic(where / "report.json", report_text)
    except BaseException:
        for p in written:
            with contextlib.suppress(OSError):
                p.unlink(missing_ok=True)
        raise


def attach_submitted(d: Path, job_id: str, guard=None, keep_report: bool = False, *, locked: bool = False) -> dict:
    """Collect a `--submit-only` job of `d/request.json`: `klt sim --attach JOB_ID`, which never re-launches.

    Waits for the job (bounded by the request's own `batch.poll_timeout_s`) and writes its report as
    `report.json` exactly as the blocking submit would have (the JSON document alone; a client notice klt printed
    ahead of it is kept beside it as `STDOUT_NOTICE_NAME`, wherever the report lands); an earlier report of the job is archived
    like a retry's; the launch receipt (`job.json`) stays in place. Returns `{"job_id", "exit", "status"}`.

    The report is published only while `d` is still the attempt that job answers (`holds_receipt_of`): the wait can outlive a later submit
    of the same declared job (a Spot-reclaimed job's replacement), and that submit's directory must never receive its predecessor's report.
    A report that arrives after the directory moved on is written beside the archived receipt of its own job (`attemptN/`) and the result
    says so (`superseded`, `report_path`); nothing at `d/report.json` or `d/klt.stderr` is touched.  With `keep_report` the result also carries the report body that was written
    (`report_text`; never part of the default result): a caller records the attach from that body, never from a re-read of `d/report.json`, which a retry may archive once the guard is
    released.  `guard`, when given, returns a context
    manager that serialises the check and the write with the other writers of the job directory (the campaign passes the job's reservation).

    `locked=True` means the caller already holds `submit_lock(d)` (an `flock` is not re-entrant across file
    descriptors, so taking it again would refuse the caller's own lock): the caller took ownership before it
    changed anything in `d`, and the attach runs under that ownership.  The receipt check above still applies.
    """
    guard = guard or contextlib.nullcontext
    with (contextlib.nullcontext() if locked else submit_lock(d)):
        with guard():
            if not holds_receipt_of(d, job_id):
                say(f"[attach] {d.name}: fleet job {job_id} is no longer this directory's attempt; not attached")
                return {"job_id": job_id, "exit": None, "status": "superseded", "superseded": True, "report_path": None}
            _archive_attempt(d, keep_receipt=True)
        cmd = ["klt", "sim", str(d / "request.json"), "--backend", "batch", "--attach", job_id, "-o", str(d / "out"), "--format", "json"]
        say(f"[attach] {d.name}: fleet job {job_id}")
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=SUBMIT_TIMEOUT_S)
        # one published form wherever the report lands: the JSON document alone, a client notice ahead of it kept beside it.  The body the
        # caller records the attach from (``report_text``) is that same text, so the ledger and the grader read one report.
        text, notice = _split_report(p.stdout)
        with guard():
            if holds_receipt_of(d, job_id):
                _publish_attached(d, text, "klt.stderr", p.stderr, notice)
                res = {"job_id": job_id, "exit": p.returncode, "status": _klt_report_status(text)}
            else:
                ad = _late_report_dir(d, job_id)
                _publish_attached(ad, text, "klt.stderr" if not (ad / "klt.stderr").exists() else "klt.attach.stderr", p.stderr, notice)
                res = {"job_id": job_id, "exit": p.returncode, "status": _klt_report_status(text), "superseded": True, "report_path": str(ad / "report.json")}
                say(f"[late]   {d.name}: fleet job {job_id} answered after a later submit took the directory; its report is kept in {ad.name}/")
        if notice:
            _note_stdout_notice(d.name, notice)
    say(f"[done]   {d.name}: exit {p.returncode}, report status {res['status']}")
    return {**res, "report_text": text} if keep_report else res


def reattach_polled(d: Path) -> str | None:
    """The recovery path of a BLOCKING submit whose poll budget ran out: attach to the job its ``report.json`` names.

    A blocking run keeps no launch receipt (``job.json``), so the poll-timeout report is the only record of the accepted job.  It is
    therefore replaced only by that job's terminal answer, in one step that never leaves the directory without a report
    (``_swap_in_report``; the poll-timeout outcome is kept as ``attemptN/``, like any archived attempt).  A failed attach, another poll
    timeout or an answer that could not be written leaves the directory's report as it was, so the job id survives for the next
    ``--retry-failed``.  What is published is the answer's JSON document alone: a client notice klt printed ahead of it is kept beside
    it (``STDOUT_NOTICE_NAME``) and logged, never written into the report, because every reader of ``report.json`` parses it strictly
    and would otherwise take the answered job for one with no report.  The same holds for the report already in ``d``: one that an
    earlier revision of the submit wrote with a notice ahead of it is republished as its document first (``_republish_noisy_report``),
    so the job it names is found here and by the caller's retry selection.  Nothing is ever submitted.  Returns None when ``d`` holds
    no poll-timeout report, else ``"answered"``, ``"outstanding"`` or ``"no-job-id"``."""
    with submit_lock(d):
        rp = d / "report.json"
        if (d / "job.json").is_file():
            return None  # a ``--submit-only`` launch: its receipt names the job, and ``collect`` attaches to it
        _republish_noisy_report(d)
        if not report_poll_timeout(rp):
            return None
        job_id = ((json.loads(rp.read_text()).get("environment") or {}).get("remote") or {}).get("job_id")
        if not job_id:
            say(f"[kept]   {d.name}: its report ran out of poll budget and names no job id; not submitted again")
            return "no-job-id"
        cmd = ["klt", "sim", str(d / "request.json"), "--backend", "batch", "--attach", job_id, "-o", str(d / "out"), "--format", "json"]
        say(f"[attach] {d.name}: fleet job {job_id} (its blocking submit ran out of poll budget)")
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=SUBMIT_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            say(f"[kept]   {d.name}: fleet job {job_id} did not answer within {SUBMIT_TIMEOUT_S} s; `run --retry-failed` attaches again")
            return "outstanding"
        body, text = _json_document_text(p.stdout) or (None, "")
        if not isinstance(body, dict) or "corners" not in body or body_poll_timeout(body):
            _write_atomic(d / "klt.attach.stderr", p.stderr)
            say(f"[kept]   {d.name}: fleet job {job_id} has no terminal answer yet (klt exit {p.returncode}); `run --retry-failed` attaches again")
            return "outstanding"
        notice = p.stdout[:len(p.stdout) - len(text)]
        _swap_in_report(d, text, p.stderr, notice)
        if notice:
            _note_stdout_notice(d.name, notice)
        say(f"[done]   {d.name}: fleet job {job_id} answered, report status {_klt_report_status(text)}")
        return "answered"


def job_status(d: Path, job_id: str) -> dict | None:
    """The fleet's own record of a ``--submit-only`` job of ``d/request.json``: ``klt sim --job-status JOB_ID``.

    One ``status.json`` read (``state`` ``done`` / ``running`` / ``interrupted`` / ..., ``detail``,
    ``elapsed_seconds``, ``updated_at``); submits and launches nothing.  None when klt did not name a state:
    its error envelope (an unknown job id), a non-JSON answer or a failed klt is "not known", never a state,
    so a caller falls back to the attach.
    """
    cmd = ["klt", "sim", str(d / "request.json"), "--backend", "batch", "--job-status", job_id, "--format", "json"]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    body = _json_document(p.stdout)
    return body if isinstance(body, dict) and isinstance(body.get("state"), str) else None


def submit_request(
    variant_name: str,
    rate: float,
    run_dir: Path,
    netlist: str,
    request: dict,
    label: str,
    points: int,
    on_locked=None,
) -> dict:
    """Write netlist.spice + request.json under run_dir/variant/rate_tag and run `klt sim --backend batch`.

    `label` is the text after the rate tag in the [submit] log line (e.g. ""
    or " (axis)"); `points` is the caller's own point count.  `on_locked` is
    `submit_prepared`'s hook, called once the request directory's lock is held.
    """
    tag = rate_tag(rate)
    res = submit_prepared(
        run_dir / variant_name / tag, netlist, request,
        f"{variant_name} {tag}{label}: {points} points -> batch fleet", f"{variant_name} {tag}",
        on_locked=on_locked,
    )
    return {"variant": variant_name, "rate": rate, "tag": tag, **res}


# --------------------------------------------------------------------------
# deck-list (`decks[]`) requests: the fleet as transport, not as corner engine
# --------------------------------------------------------------------------

DECK_NOTE = (
    "submitted as a `klt sim` deck-list (`decks[]`) request, the transport klt documents "
    "for a harness that renders its own decks and mints its own evidence from the raw logs "
    "(klayout-tools #2804): each point's deck is shipped byte-for-byte and run as "
    "`ngspice -b <deck>` in its own directory on the fleet worker, so the artifact is the "
    "one this harness mints rather than one klt re-composed from a corner axis. The "
    "per-point `.spiceinit` rides as a `decks[].inputs[]` entry, which is how a setting the "
    "fleet drops from `options.ngspice_init` still reaches the run"
)


def runner_lib_ref(variant: str = "sky130A", lib: str = MODEL_LIB) -> str:
    """The model library as a *shipped deck* must spell it: `$PDK_ROOT/<variant>/<lib>`.

    A deck-list request never rewrites the deck, so an absolute path under the SUBMITTING
    host's `$PDK_ROOT` is refused by name rather than retargeted at the runner's PDK. The
    `$PDK_ROOT` spelling is the one each executing host -- this one for a local probe, the
    fleet worker for the real run -- expands for itself.
    """
    return f"$PDK_ROOT/{variant}/{lib}"


def deck_request(
    units: list[dict],
    backend: str,
    *,
    timeout_s: int,
    pdk_variant: str = "sky130A",
    capacity_wait_s: float = 0,
    max_workers: int | None = None,
) -> dict:
    """`decks[]` request skeleton shared by the deck-transport campaign drivers.

    `units` is the `decks[]` list (each: `id`, `deck`, optional `inputs`, `timeout_s`).
    A deck request must NOT also declare `netlist`, `corners`, `analysis`, `measurements`
    or `monte_carlo` -- klt rejects a document carrying both by name -- so this skeleton
    deliberately has no overlap with `base_request()`. Key order is part of the contract
    (request.json is recorded evidence).
    """
    req = {
        "backend": backend,
        "models": {"pdk": pdk_variant},
        "decks": units,
        "options": {"timeout_s": timeout_s, **({"max_workers": max_workers} if max_workers else {})},
    }
    if backend == "batch":
        req["batch"] = {"runner_version_check": "warn"}
        if capacity_wait_s:
            req["batch"]["capacity_wait_s"] = capacity_wait_s
    return req


def deck_request_from_points(points, unit_fn, backend: str, pdk, args) -> tuple[dict, dict[str, str]]:
    """The request-build loop every deck-transport driver shared by copy (issue #641).

    `unit_fn(point, args.timeout)` returns one `decks[]` entry plus the files it ships,
    keyed relative to the request file's own directory (see `deck_request()`); the units
    keep point order and the files are merged in that same order.  The result goes
    through `deck_request()` with the request-shape knobs read off the runner's parsed
    `args` (`--timeout`, `--wait-for-capacity`, `--max-workers`), so that policy lives
    in one place.  `deck_request()` writes `batch.capacity_wait_s` only on the batch
    backend, so `args.wait_for_capacity` is passed as is: a local run carries no `batch`
    block either way.  Returns `(request, files)`.
    """
    units, files = [], {}
    for point in points:
        unit, unit_files = unit_fn(point, args.timeout)
        units.append(unit)
        files.update(unit_files)
    request = deck_request(
        units,
        backend,
        timeout_s=args.timeout,
        pdk_variant=pdk.variant,
        capacity_wait_s=args.wait_for_capacity,
        max_workers=args.max_workers,
    )
    return request, files


def snapshot_deck_request(src: Path, corners_dir: Path, run_dir: Path, repo_root: Path) -> None:
    """Copy a deck-list submit's own artifacts into the record's committed evidence.

    The same convention `corner-run.py` uses for a batch corner run (`corners/<record>/
    batch/`): the request as submitted, klt's report, and klt's stderr, each scrubbed of
    build-tree and home paths. There is no `netlist.spice` for a deck request, and the
    per-unit decks are not duplicated here because each point's own `.log` already
    embeds the exact deck ngspice was given.
    """
    for name in ("request.json", "report.json", "klt.stderr"):
        f = src / name
        if f.is_file():
            dst = corners_dir / "batch" / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(scrub(f.read_text(), run_dir, repo_root))


# The record `batch` block's key order.  Named for the same reason `FLEET_JOB_KEYS` is:
# the block is committed evidence under `sim/*/records`, append-only, so a key that
# changes name or disappears cannot be corrected in an already-minted record, only
# superseded.  `DECK_LIST_REMOTE_KEYS` is the half read straight off the job's
# `environment.remote`; the rest come from the report, the client and the CLI.
DECK_LIST_REMOTE_KEYS = ("job_id", "region", "instance_type", "state",
                         "runner_klt_version", "runner_request_features")

DECK_LIST_BATCH_KEYS = (*DECK_LIST_REMOTE_KEYS, "klt_client", "klt_sim_backend_env",
                        "capacity_wait_s", "report_status", "unit_count", "passed",
                        "errored", "timed_out", "failed_earlier_attempts")


def deck_list_batch_fields(report: dict, *, capacity_wait_s, attempts: list[str],
                           klt_client: str | None = None) -> dict:
    """The record `batch` block a deck-list (`decks[]`) fleet run carries.

    A deck-list job reports UNITS, not corners, so this is a different shape from the
    per-corner `fleet_job_fields()` above and not a narrower view of it: the unit tally
    (`unit_count`/`passed`/`errored`/`timed_out`) stands where that one has
    `corner_count`, and it additionally records what the transport itself was asked for
    (`runner_request_features`, `klt_sim_backend_env`, `capacity_wait_s`) because a
    deck-list run's result depends on the request's features being honoured.

    Keys absent from the report are recorded as None rather than dropped, so a record
    always has the same shape whatever the fleet reported -- the same contract
    `fleet_job_fields()` keeps.  `attempts` is `attempt_messages()`' list of earlier
    submit refusals (empty when the first submit landed).  `klt_client` defaults to
    observing the client now; pass it when the caller already observed it for the same
    record, so one record reports one client version.

    Experiment-specific claims do NOT belong here -- `run_pnp_mismatch.py` adds its
    `sampling_method` key at the call site, because that is a statement about how that
    experiment drew its samples, not about the fleet job that carried them.
    """
    remote = (report.get("environment") or {}).get("remote") or {}
    fields = {k: remote.get(k) for k in DECK_LIST_REMOTE_KEYS}
    fields["klt_client"] = klt_version() if klt_client is None else klt_client
    fields["klt_sim_backend_env"] = os.environ.get("KLT_SIM_BACKEND")
    fields["capacity_wait_s"] = capacity_wait_s
    fields["report_status"] = report.get("status")
    fields["unit_count"] = report.get("unit_count")
    fields["passed"] = report.get("passed")
    fields["errored"] = report.get("errored")
    fields["timed_out"] = report.get("timed_out")
    fields["failed_earlier_attempts"] = attempts
    return fields


def deck_list_record_blocks(pdk, pin: dict, report: dict, *, points, capacity_wait_s,
                            attempts: list[str]) -> tuple[dict, dict, dict]:
    """A deck-list fleet run's `pdk`, `tools` and `batch` record blocks, in one call.

    Provenance is OBSERVED, never a literal (issue #297): the engine from each unit's
    own `ngspice-NN done` banner, the runner's klt from the job's report.

    This is `record_pdk_tools()` wired for the deck-list profile -- the model library
    spelled as a shipped deck must spell it (`runner_lib_ref()`), the host's `$PDK_ROOT`
    parked under `root`, no xschem note (a deck-list runner nets nothing), and
    `DECK_NOTE` as the fleet note -- plus the `batch` block that always accompanies it.
    `points` stays a keyword argument on purpose: a reader of either call site must be
    able to see WHICH of that runner's result lists the per-point banners are read from.
    """
    remote = (report.get("environment") or {}).get("remote") or {}
    client = klt_version()
    pdk_block, tools_block = record_pdk_tools(
        pdk,
        pin,
        {"klt_client": client},
        points=points,
        requests=[remote],
        lib_file=runner_lib_ref(pdk.variant),
        root=HOST_PDK_ROOT,
        xschem_note=None,
        fleet_note=DECK_NOTE,
    )
    batch_block = deck_list_batch_fields(
        report, capacity_wait_s=capacity_wait_s, attempts=attempts, klt_client=client
    )
    return pdk_block, tools_block, batch_block


def deck_list_batch_clause(b: dict, fleet_ngspice: str) -> list[str]:
    """The `Backend` + `Fleet engine` record lines a deck-list fleet run renders.

    Mirrors `render_pdk_tools_repo_state()`: returns the lines so the caller `L.extend`s
    them and keeps its own trailing lines local (`run_pnp_mismatch.py` adds
    `**Sampling method**`, both add `**Transport**`).  These two lines are record text
    under an append-only tree, so the wording is as much a contract as the dict's keys.
    """
    return [
        f"- **Backend**: `klt sim --backend batch` deck-list request (fleet job "
        f"`{b['job_id']}`, {b['instance_type']} in {b['region']}, report status "
        f"`{b['report_status']}`: {b['passed']}/{b['unit_count']} unit(s) passed, "
        f"{b['errored']} errored, {b['timed_out']} timed out); fleet runner klt "
        f"`{b['runner_klt_version']}`, client `{b['klt_client']}`, "
        f"`--wait-for-capacity {b['capacity_wait_s']:g}`"
        + (
            ""
            if not b["failed_earlier_attempts"]
            else f"; {len(b['failed_earlier_attempts'])} earlier submit attempt(s) refused: "
            + "; ".join(b["failed_earlier_attempts"])
        ),
        f"- **Fleet engine**: {fleet_ngspice} (per-point, from each unit's own log banner)",
    ]


def deck_units(report: dict | None) -> dict[str, dict]:
    """`{unit id: unit}` of a `decks[]` report; empty for anything that is not one.

    Only a unit whose `id` is a nonempty string is indexed: a list/object id is unhashable and
    a number/bool id is not a unit name, so each is dropped here, never indexed (issue #528).
    """
    return {
        u["id"]: u
        for u in (report or {}).get("units", [])
        if isinstance(u, dict) and isinstance(u.get("id"), str) and u["id"]
    }


DECK_STDERR_CAP = 1200


def require_deck_report(d: Path, outcome: dict, cap: int = DECK_STDERR_CAP) -> tuple[dict, dict[str, dict]]:
    """The `decks[]` report a finished `submit_prepared()` left in `d`, and `deck_units()` of it.

    Returns `(report, units)` when `report.json` is a JSON object that indexes at least one
    unit.  Anything else raises the runners' `HarnessError`, so the run ends after ONE
    submission, before any evidence is recorded, with what the fleet said in hand: klt's
    exit code and the report status from `outcome` -- `submit_prepared()`'s own summary,
    read here and never reshaped -- the head of `klt.stderr`, and the request's path.
    No local-grid fallback, ever (host rules).

    "Anything else" is deliberately every way a report can be unusable, because the three
    deck-list runners each used to decide it with an unguarded `json.loads`: a NONEMPTY
    malformed stdout raised `JSONDecodeError` there and took the stderr with it, and only
    an empty stdout reached the refusal that reports it (issue #528).  Covered: a stdout
    that is not JSON, is empty, or is JSON that is not an object; a report whose `units`
    is missing, empty, not a list, or holds no entry with a nonempty string `id`; no `report.json` at all.

    The bytes `submit_prepared()` wrote are left as written -- `report.json` is what klt
    printed, and that is what an operator needs to see what the fleet said.  A report that
    indexes units but not every id requested is NOT refused here: each campaign grades its
    own missing units (`run_pnp_mismatch.py` fails the run, `run_op_branch.py` fails the
    point, `run_early_assert.py` logs it).
    """
    try:
        report = json.loads((d / "report.json").read_text())
    except (OSError, ValueError):
        report = None
    units = deck_units(report) if isinstance(report, dict) and isinstance(report.get("units"), list) else {}
    if units:
        return report, units
    err = d / "klt.stderr"
    raise load_corner_run().HarnessError(
        f"batch submit produced no usable deck report (klt exit {outcome['exit']}, "
        f"report status {outcome['status']}); NOT falling back to a local grid.\n"
        f"  klt stderr: {err.read_text().strip()[:cap] if err.is_file() else ''}\n"
        f"  request:    {d / 'request.json'}"
    )


def deck_streams(report: dict, unit: dict) -> str:
    """One unit's captured `stdout.bin` + `stderr.bin`, concatenated the way a local
    `ngspice -b` harness read `proc.stdout + proc.stderr`.

    klt ships the streams back as bytes and never normalizes them, so they are decoded
    here with `errors="replace"` rather than assumed to be clean UTF-8. Stream paths in
    the report are relative to its own absolute `outdir`.
    """
    out_dir = Path(report.get("outdir", ""))
    text = ""
    for key in ("stdout", "stderr"):
        rel = unit.get(key)
        if not rel:
            continue
        path = out_dir / rel
        if path.is_file():
            text += path.read_bytes().decode(errors="replace")
    return text


_SOLVER_RE = re.compile(r"Using (.+?) as Direct Linear Solver")


def log_solver(log_text: str) -> str | None:
    """The linear solver ngspice announced in a run log (`KLU`, `SPARSE 1.3`), or None.

    This is the observable that proves a `.spiceinit` solver setting actually reached the
    engine. It matters because the fleet runner ignores `options.ngspice_init`: a variant
    whose setting was silently dropped would otherwise be indistinguishable from one that
    took effect, and the record would name a numerical path nobody ran (issue #319).
    """
    m = _SOLVER_RE.search(log_text)
    return m.group(1).strip() if m else None


# --------------------------------------------------------------------------
# the bespoke deck-list drivers' main() scaffold (issue #654)
# --------------------------------------------------------------------------
# `run_op_branch.py`, `run_pnp_mismatch.py` and `run_early_assert.py` each opened
# `main()` with the same skeleton around their own campaign, and six hoists in
# thirteen days (#319, #325, #350, #338, #314, #528; then #641) each rewrote the
# lines that CALL the hoisted leaf, in every driver that had them.  The calls are
# shared too now; a `main()` reads gate, build, dry-run, submit, grade, store,
# record, with the per-campaign pieces inline between the shared calls.  What stays
# in a driver is what differs outright: its dry-run print, its per-point loop, its
# record's own keys and `links` names, and how it writes the record (`default=str`
# on two of the three).


def preflight_evidence_store(args) -> None:
    """Fail closed on the evidence store before a run submits anything.

    Skipped for the two invocations that record nothing -- `--dry-run` and a
    `--probe` of one point -- which is the rule each driver's `main()` wrote out by
    hand: new evidence goes to the artifact store and there is no fallback that
    commits raw bytes (sim/README.md).  The store's own refusal passes through as
    is; it already says why and exits.
    """
    if not (args.dry_run or args.probe):
        evidence_store.preflight_or_exit()


def resolve_pinned_pdk(args):
    """The pinned PDK a run resolved, or the one refusal every pin guard raises.

    `load_pin()` -> `resolve_pdk()` -> the `--allow-pdk-mismatch` gate, as
    `corner-run.py` and four bespoke drivers wrote it.  The refusal is the text
    `corner-run.py` raises for the same override -- the record states a mismatch
    either way (`pdk.matches_pin`) -- so the hint cannot drift per driver again.
    """
    cr = load_corner_run()
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    if not pdk.matches_pin and not args.allow_pdk_mismatch:
        raise cr.HarnessError(
            cr.pdk_mismatch_message(pdk, pin)
            + "\n  or re-run with --allow-pdk-mismatch (the record will say so)"
        )
    return pdk


def deck_record_id(suffix: str = "") -> tuple[str, dict, datetime]:
    """Mint a bespoke driver's record id with the provenance it is minted from.

    Returns ``(record_id, git_info, now)``: the ``<timestamp>-<short sha>`` id
    (`open_run()`'s expression for the campaign runners), the `git_state()` the sha
    came from -- the record's ``git`` block -- and the ``now`` its ``timestamp`` is
    rendered from, so one call yields all three and they agree.  ``suffix`` is
    appended to the id: `run_early_assert.py` names its grid that way.
    """
    git_info = load_corner_run().git_state()
    now = datetime.now(timezone.utc)
    return f"{now:%Y%m%d}-{now:%H%M%S}-{git_info['sha']}{suffix}", git_info, now


class DeckEvidencePaths(NamedTuple):
    """Where one deck-list record appends: `deck_evidence_paths()`'s result.

    The identity it belongs to (``slug``, ``record_id``) rides with the paths, so the
    helpers that store and that build the record's provenance take this one object.
    """

    slug: str
    record_id: str
    record_md: Path
    record_json: Path
    snapshot: Path
    stage_dir: Path
    art_manifest_path: Path


def deck_evidence_paths(here: Path, slug: str, record_id: str) -> DeckEvidencePaths:
    """The five paths one deck-list record appends to, after refusing to reuse any.

    Under ``here`` (the driver's experiment directory): the committed ``.md`` and
    ``.json`` record and the netlist snapshot; the store's stage directory, where the
    raw per-point evidence stages in git-ignored scratch; and the artifact manifest
    its store writes -- only the manifest and its summary are committed.  Any that
    already exists aborts the run (`refuse_existing()`), checked in the order the
    drivers listed them so a collision is told about the same path it always was.
    Callable before or after a dry run: `run_early_assert.py` prints its plan first.
    """
    paths = DeckEvidencePaths(
        slug=slug,
        record_id=record_id,
        record_md=here / "records" / f"{record_id}.md",
        record_json=here / "records" / f"{record_id}.json",
        snapshot=here / "netlist-snapshots" / f"{record_id}.spice",
        stage_dir=evidence_store.stage_dir_for(slug, record_id),
        art_manifest_path=evidence_store.manifest_path(slug, record_id),
    )
    refuse_existing((paths.record_md, paths.record_json, paths.snapshot,
                     paths.stage_dir, paths.art_manifest_path))
    return paths


def submit_deck_list(submit_dir: Path, request: dict, files: dict[str, str],
                     submit_msg: str, done_label: str) -> tuple[dict, dict[str, dict]]:
    """Submit one `decks[]` request to the fleet and return its usable `(report, units)`.

    `submit_prepared()` then `require_deck_report()`, the two calls every deck-list
    driver made back to back: the run still ends after ONE submission when the fleet's
    report cannot be graded, with what the fleet said in hand (issue #528).  A deck
    request carries no `netlist`; its decks ride as `files`.
    """
    outcome = submit_prepared(submit_dir, None, request, submit_msg, done_label, files=files)
    return require_deck_report(submit_dir, outcome)


def store_deck_evidence(submit_dir: Path, run_dir: Path, repo_root: Path,
                        paths: DeckEvidencePaths) -> tuple[Path, Path]:
    """Snapshot the submit into the staged evidence, then store it; `(manifest, summary)`.

    The order is the point: the request as submitted, klt's report and its stderr are
    copied into the stage directory first (`snapshot_deck_request()`), and the staged
    bytes go to the artifact store BEFORE anything is written under `sim/<experiment>/`
    or `manifests/` -- on a store failure nothing is committed and the bytes stay for a
    retry.  The store's own refusal passes through as is.
    """
    snapshot_deck_request(submit_dir, paths.stage_dir, run_dir, repo_root)
    return evidence_store.store_or_exit(paths.slug, paths.record_id, paths.stage_dir)


def deck_record_blocks(submit_dir: Path, run_dir: Path, repo_root: Path, pdk, report: dict, *,
                       points, capacity_wait_s) -> tuple[dict, dict, dict]:
    """A deck-list record's `pdk`, `tools` and `batch` blocks, after the submit.

    `deck_list_record_blocks()` fed the attempts archived under ``submit_dir`` --
    `attempt_messages()` reads a re-submit's `attemptN/` off the same three paths --
    and the pin the ``pdk`` was resolved from (``pdk.pin``).  ``points`` stays a
    keyword: a reader of the call site must be able to see WHICH of the runner's
    result lists the per-point banners are read from.  An experiment's own claim
    about its run is still added at the call site (`run_pnp_mismatch.py`'s
    `sampling_method`), never here (issue #350 scope note).
    """
    return deck_list_record_blocks(
        pdk,
        pdk.pin,
        report,
        points=points,
        capacity_wait_s=capacity_wait_s,
        attempts=attempt_messages(submit_dir, run_dir, repo_root),
    )


def deck_record_head(record_id: str, now: datetime, args, *, slug: str, title: str, claim: str,
                     provenance_source, statistical_convention: str) -> dict:
    """The head of a bespoke driver's record: the keys all three wrote identically.

    ``record_id``, ``timestamp``, ``author``, ``supersedes`` and the ``experiment``
    block -- ``slug``, ``title``, ``claim``, the ``schematic`` provenance and its
    source (a path relative to the repo root), and the statistical convention.
    Returns the dict alone, so a driver's ``main()`` splats it into its own record
    and keeps its per-campaign keys, and its own ``links`` key names, inline.  The
    values are what the hand-written literals minted (the committed records are the
    oracle), and the JSON is written ``sort_keys=True``, so a splat of this helper is
    the same bytes.
    """
    return {
        "record_id": record_id,
        "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": args.author or load_corner_run().default_author(),
        "supersedes": args.supersedes,
        "experiment": {
            "slug": slug,
            "title": title,
            "claim": claim,
            "provenance": "schematic",
            "provenance_source": str(provenance_source),
            "statistical_convention": statistical_convention,
        },
    }


def spiceinit_text(sim_dir: Path, *, disable: tuple[str, ...] = (), extra: tuple[str, ...] = (), by: str = "") -> str:
    """`<sim_dir>/spiceinit` rendered as the `.spiceinit` one point actually runs under.

    `disable` comments out every init line starting with one of its entries (e.g.
    `"option klu"`), naming `by` as the script that disabled it; `extra` appends lines
    (e.g. a Monte Carlo point's `set mc_seed=`). Both edits stay visible in the returned
    text, because this is the exact file shipped into the run directory as `.spiceinit`
    and embedded verbatim in the point's log.
    """
    lines = []
    for line in (sim_dir / "spiceinit").read_text().splitlines():
        if any(line.strip().startswith(d) for d in disable):
            lines.append(f"* {line}")
            lines.append(f"*   ^ DISABLED by {by}")
        else:
            lines.append(line)
    if extra:
        lines += ["", f"* injected by {by}", *extra]
    return "\n".join(lines) + "\n"


def klt_version() -> str:
    p = subprocess.run(["klt", "--version"], capture_output=True, text=True)
    return p.stdout.strip() or p.stderr.strip()


DUT_NETLIST = Path(__file__).resolve().parents[2] / "design" / "netlist" / "temp_por_top.spice"

# Fleet-runner workaround: the runner ignores options.ngspice_init, so the setting
# from sim/spiceinit is carried in the netlist itself.  Change it here only.
NOMODCHECK_CONTROL = ".control\nset ng_nomodcheck\n.endc\n"


def drop_end(text: str) -> str:
    """Drop the `.end` line(s) so the netlist can be embedded in a wrapper deck."""
    return "\n".join(ln for ln in text.splitlines() if ln.strip().lower() != ".end") + "\n"


def load_dut_netlist(path: Path = DUT_NETLIST) -> str:
    """Read a committed DUT export with its `.end` dropped."""
    return drop_end(Path(path).read_text())


def netlist_tb_head(sch: Path, out_dir: Path, pdk) -> str:
    """Netlist a testbench via `klt netlist`; keep only the testbench part (the DUT comes from the committed export)."""
    cr = load_corner_run()
    produced = cr.netlist_with_klt(sch, out_dir, pdk)
    text = produced.read_text().replace(str(BIN_DIR.parent.parent) + os.sep, "")
    head = text.split("\n* expanding")[0]
    return drop_end(head)


def load_manifest(path: Path) -> dict:
    return json.loads(Path(path).read_text())


def load_wave(path: Path) -> dict[str, list[float]]:
    """Load a klt waveform JSON (optionally gzip) into {lowercased name: samples}.

    Raises ValueError on a malformed document, ragged row or non-numeric value.
    """
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt") as fh:
        doc = json.load(fh)
    try:
        names = [v["name"].lower() for v in doc["variables"]]
        rows = doc["points"]
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"malformed waveform document: {e!r}") from e
    if not names or not isinstance(rows, list):
        raise ValueError("malformed waveform document: no variables or points not a list")
    cols: dict[str, list[float]] = {n: [] for n in names}
    for i, row in enumerate(rows):
        if not isinstance(row, (list, tuple)) or len(row) != len(names):
            raise ValueError(f"malformed waveform row {i}: expected {len(names)} values, got {len(row) if isinstance(row, (list, tuple)) else type(row).__name__}")
        for n, x in zip(names, row):
            try:
                cols[n].append(float(x))
            except (TypeError, ValueError) as e:
                raise ValueError(f"malformed waveform row {i}: non-numeric value {x!r} for {n}") from e
    return cols


def write_raw_fixture(path: Path, cols: dict) -> None:
    """Write a synthetic waveform as an ngspice ASCII rawfile (``set filetype=ascii`` + ``write``).

    The twin of ``write_wave_fixture`` for the streaming reader: ``cols`` is ``{name: samples}``
    with the scale (``time``) first; every value is written with ``repr`` so the reader recovers
    the exact double.  Point indices are right-aligned as ngspice prints them.
    """
    names = list(cols)
    n = len(cols[names[0]])
    width = max(2, len(str(max(n - 1, 0))))
    lines = ["Title: synthetic rawfile", "Plotname: Transient Analysis", "Flags: real",
             f"No. Variables: {len(names)}", f"No. Points: {n}", "Variables:"]
    lines += [f"\t{i}\t{nm}\t{'time' if i == 0 else 'voltage'}" for i, nm in enumerate(names)]
    lines.append("Values:")
    for k in range(n):
        lines.append(f"{k:>{width}}\t{cols[names[0]][k]!r}")
        lines += [f"\t{cols[nm][k]!r}" for nm in names[1:]]
        lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")


_RAW_HEADER_LINE_MAX = 1 << 20  # a header line longer than this is not an ngspice header


def _scan_raw_header(fh, hasher=None) -> tuple[list[str], int, int | None]:
    """Parse an open rawfile's header once: ``(names, npts, body offset)``; the offset is None when the file has no ``Values:`` line.

    Reads line by line (each bounded), so a file with no ``Values:`` line stops at EOF having
    buffered one line at a time, and returns the byte offset just past the ``Values:`` line
    (LF or CRLF) -- where the body starts.  ``hasher`` is fed every byte consumed.
    """
    nvars = npts = None
    names: list[str] = []
    in_vars = False
    offset = 0
    found = False
    while True:
        raw = fh.readline(_RAW_HEADER_LINE_MAX)
        if not raw:
            break
        offset += len(raw)
        if hasher is not None:
            hasher.update(raw)
        line = raw.decode("ascii", "replace").strip()
        if in_vars:
            if not line:
                continue
            fields = line.split("\t")
            if len(fields) < 3:
                in_vars = False
            else:
                names.append(fields[1].lower())
                continue
        if line.startswith("No. Variables:"):
            nvars = int(line.split(":", 1)[1])
        elif line.startswith("No. Points:"):
            npts = int(line.split(":", 1)[1])
        elif line == "Variables:":
            in_vars = True
        elif line == "Values:":
            found = True
            break
    if not nvars or npts is None or len(names) != nvars:
        raise ValueError(f"malformed rawfile header: {len(names)} variable names for No. Variables {nvars}, No. Points {npts}")
    return names, npts, (offset if found else None)


def raw_header(path: Path) -> tuple[list[str], int]:
    """Header of an ngspice ASCII rawfile: ``(lowercased variable names, declared point count)``.

    The first variable is the scale (``time`` for a transient).  Raises ValueError when the
    header carries no ``No. Variables``, ``No. Points``, ``Variables`` or ``Values`` card, or
    declares no variables.  LF and CRLF line endings are both accepted.
    """
    with open(path, "rb") as fh:
        names, npts, _ = _scan_raw_header(fh)
    return names, npts


def iter_raw_batches(path: Path, batch_points: int = 2048, hasher=None, columns=None):
    """Stream an ngspice ASCII rawfile's ``Values:`` section as flat row-major batches.

    Yields ``(n_points, values)`` with ``len(values) == n_points * n_columns``; memory is
    bounded by one batch however large the file (a multi-gigabyte rawfile klt refused to
    convert).  Without ``columns`` every value line is parsed with ``float``, so a
    non-numeric token raises ValueError with the wording ``load_wave`` uses and a non-finite
    sample raises ValueError with the wording ``validate_wave`` uses -- the two things that
    make a JSON waveform ungradeable; a point with fewer than ``No. Variables`` values is
    refused wherever it sits, inside a batch already yielded or not.  ``columns`` (variable
    indices; the scale is always kept) restricts what is parsed and returned, for a reader
    that no longer needs to validate.  ``hasher`` (a ``hashlib`` object) is fed the file's
    bytes as they are read.
    """
    with open(path, "rb") as fh:
        names, _, body = _scan_raw_header(fh, hasher)  # one bounded header parse; the body streams from its offset
        if body is None:
            raise ValueError("malformed rawfile: no Values section")
        nv = len(names)
        keep = list(range(nv)) if columns is None else [0, *sorted({int(c) for c in columns if 0 < int(c) < nv})]
        keepset = set(keep)
        full = columns is None
        pending = b""
        batch: list[float] = []
        n = 0            # complete points in `batch`
        pos = 0          # the column the next value line belongs to (0: a point's first line)
        counted = 0      # points yielded so far (for the error wording)
        while True:
            chunk = fh.read(64 << 20)
            if hasher is not None:
                hasher.update(chunk)
            data = pending + chunk if chunk else pending
            if chunk:
                cut = data.rfind(b"\n")
                if cut < 0:
                    pending = data
                    continue
                pending = data[cut + 1:]
                lines = data[:cut].split(b"\n")
            else:
                lines = data.split(b"\n") if data else []
            for ln in lines:
                if ln.endswith(b"\r"):  # CRLF rawfile
                    ln = ln[:-1]
                if not ln:
                    continue
                if ln[0:1] == b"\t":
                    col = pos
                    pos += 1
                    if col >= nv:
                        raise ValueError(f"malformed waveform row {counted + n}: more than {nv} values")
                    if col == 0:
                        raise ValueError(f"malformed waveform row {counted + n}: a point does not start with the scale {names[0]}")
                else:
                    if pos:  # the previous point ended short: a row of the wrong length, wherever it sits in a batch
                        raise ValueError(f"malformed waveform row {counted + n}: {pos} value(s) for {nv} variables")
                    _, sep, val = ln.rpartition(b"\t")
                    if not sep:
                        raise ValueError(f"malformed waveform row {counted + n}: non-numeric value {ln!r} for {names[0]}")
                    ln = val
                    col, pos = 0, 1  # the first line holds the scale; the next value line is column 1
                if col in keepset:
                    try:
                        x = float(ln)
                    except ValueError:
                        raise ValueError(f"malformed waveform row {counted + n}: non-numeric value {ln.strip()!r} for {names[col]}") from None
                    if full and not math.isfinite(x):  # every spelling, and an overflowing exponent too (`1e999`)
                        raise ValueError(f"invalid input: non-finite or non-numeric sample {x!r} in {names[col]} at index {counted + n}")
                    batch.append(x)
                if pos == nv:
                    n += 1
                    pos = 0
                    if n == batch_points:
                        yield n, batch
                        counted += n
                        batch, n = [], 0
            if not chunk:
                break
    if n or pos:
        if pos or len(batch) != n * len(keep):
            raise ValueError(f"malformed waveform: {len(batch)} values for {n} points of {nv} variables")
        yield n, batch


# --------------------------------------------------------------------------
# waveform primitives shared by the supply-ramp and brown-out checkers
# --------------------------------------------------------------------------


def interp_cross(t0, y0, t1, y1, level):
    """Time ``level`` is crossed on the segment (t0,y0)-(t1,y1); t1 for a flat segment."""
    if y1 == y0:
        return t1
    return t0 + (level - y0) * (t1 - t0) / (y1 - y0)


def crossings(t, y, level, direction, t_from=0.0):
    """Interpolated crossing times of ``level`` ('rise' or 'fall'), t > t_from."""
    out = []
    for i in range(1, len(t)):
        if t[i] <= t_from:
            continue
        a, b = y[i - 1], y[i]
        if direction == "rise" and a < level <= b:
            out.append(interp_cross(t[i - 1], a, t[i], b, level))
        elif direction == "fall" and a > level >= b:
            out.append(interp_cross(t[i - 1], a, t[i], b, level))
    return out


def interp_at(t, y, when):
    """Piecewise-linear value of y at ``when`` (clamped to the end samples)."""
    if when <= t[0]:
        return y[0]
    if when >= t[-1]:
        return y[-1]
    lo, hi = 0, len(t) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if t[mid] <= when:
            lo = mid
        else:
            hi = mid
    return y[lo] + (when - t[lo]) * (y[hi] - y[lo]) / (t[hi] - t[lo]) if t[hi] != t[lo] else y[hi]


def schmitt(t, y, lo, hi, init_high=False, t_from=0.0):
    """(rise_times, fall_times) of a two-threshold detector over t > t_from, starting in ``init_high``."""
    state = init_high
    rises, falls = [], []
    for i in range(1, len(t)):
        if t[i] <= t_from:
            continue
        a, b = y[i - 1], y[i]
        if not state and b >= hi:
            rises.append(interp_cross(t[i - 1], a, t[i], b, hi) if a < hi else t[i])
            state = True
        elif state and b <= lo:
            falls.append(interp_cross(t[i - 1], a, t[i], b, lo) if a > lo else t[i])
            state = False
    return rises, falls


def write_gz_rows(path: Path, header: str, rows, time_fmt: str = ".6g") -> None:
    """Write ``header`` then one ``%.6g`` CSV line per row to a gzip file (parents created).

    ``time_fmt`` formats the first column (time) only; the default keeps every other caller's output unchanged."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [header] + [",".join(format(x, time_fmt if i == 0 else ".6g") for i, x in enumerate(r)) for r in rows]
    with gzip.open(path, "wt", compresslevel=9) as fh:
        fh.write("\n".join(lines) + "\n")


def decimate(cols, keep_dt, thresholds, keep_at=None):
    """Change-triggered decimation of column-major ``cols`` (``cols[0]`` is time).

    Keep the first and last sample, plus any sample where ``dt >= keep_dt`` since the last kept
    row, or a column with a non-None entry in ``thresholds`` (aligned with ``cols``) moved by at
    least that much, or ``keep_at(t)`` is true.  Returns kept rows (row-major).  An empty input
    returns ``[]``; a single-sample input returns that one row exactly once.
    """
    n = len(cols[0])
    if n <= 1:
        return [[c[0] for c in cols]] if n else []
    trig = [(k, th) for k, th in enumerate(thresholds) if k and th is not None]
    rows = [[c[0] for c in cols]]
    last = rows[0]
    for i in range(1, n - 1):
        cur = [c[i] for c in cols]
        if (keep_at is not None and keep_at(cur[0])) or cur[0] - last[0] >= keep_dt or any(abs(cur[k] - last[k]) >= th for k, th in trig):
            rows.append(cur)
            last = cur
    rows.append([c[n - 1] for c in cols])
    return rows


def refuse_existing(paths) -> None:
    """Abort if any of ``paths`` already exists: ``sim/`` is append-only evidence, never overwritten."""
    for pth in paths:
        if pth.exists():
            raise SystemExit(f"{pth} exists -- sim/ is append-only")


def spiceinit_lines(sim_dir: Path) -> list[str]:
    """The ngspice init lines of ``<sim_dir>/spiceinit`` (blank and ``*`` comment lines dropped)."""
    return [ln.strip() for ln in (sim_dir / "spiceinit").read_text().splitlines() if ln.strip() and not ln.startswith("*")]


def run_local_probe(d: Path) -> subprocess.CompletedProcess:
    """Run ``<d>/request.json`` as ONE local ``klt sim`` (never a grid); save ``report.json`` and ``klt.stderr`` in ``d``."""
    p = subprocess.run(
        ["klt", "sim", str(d / "request.json"), "--backend", "local", "-o", str(d / "out"), "--format", "json"],
        capture_output=True,
        text=True,
        timeout=3600,
    )
    (d / "report.json").write_text(p.stdout)
    (d / "klt.stderr").write_text(p.stderr)
    return p
