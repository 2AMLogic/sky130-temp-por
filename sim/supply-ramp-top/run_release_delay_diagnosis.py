#!/usr/bin/env python3
"""Focused diagnosis of the one cross-record release-delay excursion in the as-drawn
supply-ramp campaign (issue #710).

The predecessor and successor campaign records named in experiment.json ran the SAME
frozen as-drawn_r500000 deck but under different runner toolchains and different
open_pdks pins.  At fs / -40 C / 3.30 V the graded release_delay_s moved beyond the
retained [0.8, 1.25] band between them; which record used which pin and engine is
declared in the manifest block, never here.

Question: is that a PDK-pin effect, a runner-toolchain effect, or the known
nonphysical temp_core startup branch (issue #86) moving?

The matrix is declared in experiment.json (``release_delay_diagnosis``).  Every case is
ONE single-corner ``klt sim --backend local`` request on the UNCHANGED frozen deck
(solver variants append one ``.options`` card or change ``tmax`` only).  Cells the batch fleet cannot supply
(its image enforces an engine floor above the predecessor's and carries only the current pin) run locally.  The
committed manifest's ``batch_cells`` block routes the eight cells the fleet CAN supply through ONE
``klt sim --batch-set --wait-for-capacity 600``, so a default run submits those eight to the fleet and runs the rest
locally; ``--fleet-only`` submits only the fleet cells.  The engine binary reaches klt through
``$KLT_NGSPICE_BINARY`` and the PDK root through ``--pdk-root``, so the archived request
stays free of machine paths, and a local request pins ``models.pdk_version`` so klt refuses a
tree that is not the declared revision (klt refuses that field on a batch request: a fleet case is checked against the worker's executed PDK stamp at grading time).  At record time every case's OBSERVED PDK, models
library, engine and deck identity is checked against what it was submitted with; a
mismatch leaves the affected comparison unresolved.

Stages:  matrix | run | record
"""

from __future__ import annotations

import argparse
import bisect
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ramp_checker as rc  # noqa: E402
import run_ramp_campaign as camp  # noqa: E402

sim_common = camp.sim_common
evidence_store = camp.evidence_store
cr = camp.cr
SLUG = camp.SLUG
MANIFEST = camp.MANIFEST
BUILD = camp.BUILD
REPO_ROOT = camp.REPO_ROOT
SCRIPT = "sim/supply-ramp-top/run_release_delay_diagnosis.py"
KEY = "release_delay_diagnosis"
SUFFIX = "release-delay-diagnosis"
say = camp.say
fmt = sim_common.fmt
def s(text: str) -> str:
    return sim_common.scrub(text, BUILD, REPO_ROOT)



RUN_TIMEOUT_S = 2400
DIV_V = 1e-3
END_NODES = (
    "v(vdd)", "v(resetn)", "v(xdut.por_raw)", "v(xdut.ibias)", "v(xdut.vref)", "v(xdut.bias_ok)",
    "v(ptat)", "v(ctat)", "v(xdut.xtemp.na)", "v(xdut.xtemp.nb)", "i(bvdd)",
)
CONTEXT_RATES = (1000000.0, 500000.0, 100000.0)
DIVERGENCE_ENGINES = ("ng46", "ng47")
CORRECTABLE_SOURCE = "20261220-173208-069aeb42-release-delay-diagnosis"  # the one fleet record `correct` has a correction text for
LOCAL_RECORD = "20261220-134056-ad79c95a-release-delay-diagnosis"  # the record whose local cells ran the ng46 rebuild


# --------------------------------------------------------------------------
# matrix
# --------------------------------------------------------------------------


def block(man: dict) -> dict:
    return man[KEY]


def case_backend(man: dict, case: dict) -> str:
    """``batch`` for the cells the fleet can supply (manifest ``batch_cells``), else the manifest's local backend."""
    bc = block(man).get("batch_cells")
    return "batch" if bc and case["pdk"] == bc["pdk"] and case["engine"] == bc["engine"] else block(man)["backend"]


def case_id(role: str, pdk: str, engine: str, variant: str) -> str:
    return f"{role}__{pdk}__{engine}__{variant}"


def build_matrix(man: dict) -> list[dict]:
    d = block(man)
    m = d["matrix"]
    cells = [("reproduce", *c) for c in m["reproduce"]] + [("repeat", *c) for c in m["repeat"]]
    for e in m["solver_engines"]:
        cells += [("solver", m["solver_pdk"], e, v) for v in d["solver_variants"] if v != "base"]
    known = set(d["pdks"]), set(d["engines"]), set(d["solver_variants"])
    cases = []
    for role, pdk, eng, var in cells:
        if pdk not in known[0] or eng not in known[1] or var not in known[2]:
            raise SystemExit(f"matrix cell names an undeclared pdk/engine/variant: {(role, pdk, eng, var)}")
        cases.append({"id": case_id(role, pdk, eng, var), "role": role, "pdk": pdk, "engine": eng, "variant": var})
    ids = [c["id"] for c in cases]
    if len(ids) != len(set(ids)):
        raise SystemExit("duplicate matrix case")
    return cases


def committed(rel: str, what: str) -> bytes:
    blob = cr.committed_blob(rel)
    if blob is None:
        raise SystemExit(f"{what} is not committed at HEAD: {rel}")
    return blob


def frozen_deck(man: dict) -> str:
    """The frozen deck from HEAD, verified to be the declared Git blob in BOTH records' snapshots."""
    d = block(man)
    rels = (d["frozen_deck"], f"sim/supply-ramp-top/netlist-snapshots/{d['predecessor_record']}/as-drawn_r500000.spice")
    for rel in rels:
        blob = committed(rel, "frozen deck")
        got = hashlib.sha1(b"blob %d\0" % len(blob) + blob).hexdigest()
        if got != d["frozen_deck_git_blob"]:
            raise SystemExit(f"{rel} is Git blob {got}, not the declared {d['frozen_deck_git_blob']}")
    return blob.decode()


def frozen_request(man: dict) -> dict:
    return json.loads(committed(block(man)["frozen_request"], "frozen request"))


def netlist_for(base: str, man: dict, case: dict) -> str:
    v = block(man)["solver_variants"][case["variant"]]
    if not v.get("options"):
        return base
    return (base.rstrip("\n") + "\n"
            f"* ---- issue #710 diagnostic addition (case {case['id']}): solver options only, circuit untouched ----\n"
            f".options {v['options']}\n")


def request_for(man: dict, case: dict, archived: dict) -> dict:
    """The archived request with the PVT axes narrowed to the one point; everything else as archived."""
    d = block(man)
    pt = d["point"]
    v = d["solver_variants"][case["variant"]]
    req = json.loads(json.dumps(archived))
    req["backend"] = case_backend(man, case)
    req["corners"] = {"process": [pt["process"]], "supply_v": {"vset": [pt["supply_v"]]}, "temperature_c": [pt["temperature_c"]]}
    if req["backend"] == "batch":
        # klt refuses models.pdk_version on a batch request; the PDK a fleet case ran on is read back from the worker's own executed
        # stamp and checked against the declared pin at grading time (identity_problems), so the pin is verified after the run, not asserted by klt.
        req["models"].pop("pdk_version", None)
    else:
        req["models"]["pdk_version"] = d["pdks"][case["pdk"]]["open_pdks_commit"]
    req.pop("batch", None)
    if v.get("tmax_s"):
        parts = archived["analysis"]["args"].split()
        parts[3] = f"{v['tmax_s']:.3g}"
        req["analysis"] = {"kind": "tran", "args": " ".join(parts)}
    return req


def case_inputs(man: dict, case: dict, base: str, archived: dict) -> tuple[str, dict]:
    return netlist_for(base, man, case), request_for(man, case, archived)


# --------------------------------------------------------------------------
# run
# --------------------------------------------------------------------------


def parse_pairs(values, what: str) -> dict[str, str]:
    out = {}
    for item in values or ():
        if "=" not in item:
            raise SystemExit(f"--{what} expects NAME=PATH, got {item!r}")
        name, path = item.split("=", 1)
        if not name or not path:
            raise SystemExit(f"--{what} expects NAME=PATH, got {item!r}")
        out[name] = str(Path(path).expanduser().resolve())
    return out


def resolve_identities(args, man: dict) -> dict:
    """Every PDK root and engine binary named on the command line, verified against the manifest's identity."""
    d = block(man)
    roots = parse_pairs(args.pdk_root, "pdk-root")
    binaries = parse_pairs(args.ngspice_binary, "ngspice-binary")
    libs = parse_pairs(args.spice_lib_dir, "spice-lib-dir")
    if set(roots) != set(d["pdks"]) or set(binaries) != set(d["engines"]):
        raise SystemExit(f"name every declared pdk ({sorted(d['pdks'])}) and engine ({sorted(d['engines'])}) exactly once")
    if set(libs) - set(d["engines"]):
        raise SystemExit(f"--spice-lib-dir names an undeclared engine: {sorted(set(libs) - set(d['engines']))}")
    out = {"pdks": {}, "engines": {}}
    for name, spec in d["pdks"].items():
        p = subprocess.run(["klt", "pdk", "find", "--pdk", "sky130A", "--pdk-root", roots[name], "--format", "json"],
                           capture_output=True, text=True, timeout=300)
        try:
            found = json.loads(p.stdout) if isinstance(p.stdout, str) else {}
        except ValueError:
            found = {}
        version = found.get("version") if isinstance(found, dict) else None
        want = f"open_pdks {spec['open_pdks_commit']}"
        if p.returncode != 0 or version != want:
            raise SystemExit(f"pdk {name!r}: {roots[name]} resolves to {version!r}, not {want}")
        lib = Path(roots[name]) / "sky130A" / sim_common.MODEL_LIB
        out["pdks"][name] = {"root": roots[name], "version": version, "models_lib": s(str(lib)),
                             "models_lib_sha256": sim_common.file_sha256(lib)}
    for name, spec in d["engines"].items():
        binary = Path(binaries[name])
        if not binary.is_file() or not os.access(binary, os.X_OK):
            raise SystemExit(f"engine {name!r}: {binary} is not an executable file")
        p = subprocess.run([str(binary), "--version"], capture_output=True, text=True, timeout=60)
        banner = (p.stdout or p.stderr).strip()
        m = re.search(r"ngspice-(\d+)", banner)
        if p.returncode != 0 or not m or m.group(1) != spec["engine_version"]:
            raise SystemExit(f"engine {name!r}: {binary} reports {m.group(0) if m else banner[:80]!r}, not ngspice-{spec['engine_version']}")
        out["engines"][name] = {"binary": str(binary), "version": m.group(0), "version_banner": banner,
                                "binary_sha256": sim_common.file_sha256(binary), "spice_lib_dir": libs.get(name)}
    return out


#: klt's explicit local preflight refusals (exit != 0, nothing on stdout, no simulator run): the request never reached a simulator
LOCAL_REFUSAL_CODES = frozenset({"pdk_version_unmet", "does not name a runnable ngspice binary"})


def local_refusal(stderr: str, stdout: str, returncode: int | None) -> str | None:
    """The first stderr line naming a local preflight refusal code, or None.  Explicit only: a failed exit, empty stdout and a listed code."""
    if not returncode or (stdout or "").strip():
        return None
    for ln in (stderr or "").splitlines():
        if any(code in ln for code in LOCAL_REFUSAL_CODES):
            return ln.strip()[:300]
    return None


def submit_case(case: dict, run_dir: Path, ident: dict, backend: str) -> dict:
    """Run one local case on the deck/request pair `prepare_local` already wrote.  Never rewrites them: a failed second write
    could truncate a valid frozen input and stop `record` from publishing every completed case."""
    d = run_dir / case["id"]
    d.mkdir(parents=True, exist_ok=True)
    eng, pdk = ident["engines"][case["engine"]], ident["pdks"][case["pdk"]]
    env = dict(os.environ)
    env["KLT_NGSPICE_BINARY"] = eng["binary"]
    if eng.get("spice_lib_dir"):
        env["SPICE_LIB_DIR"] = eng["spice_lib_dir"]
    cmd = ["klt", "sim", str(d / "request.json"), "--backend", backend, "--pdk-root", pdk["root"], "-o", str(d / "out"), "--format", "json"]
    say(f"[run]  {case['id']}: local klt sim, pdk {pdk['version']}, engine {eng['version']}")
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=RUN_TIMEOUT_S)
    except subprocess.TimeoutExpired as exc:
        err = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        (d / "klt.stderr").write_text(err + f"\nklt did not return within {RUN_TIMEOUT_S} s\n")
        say(f"[done] {case['id']}: CLIENT TIMEOUT")
        return {"id": case["id"], "exit": None, "status": "CLIENT-TIMEOUT", "submission": "unknown",
                "submission_note": f"the local klt client did not return within {RUN_TIMEOUT_S} s and wrote no report"}
    (d / "klt.stderr").write_text(p.stderr)
    (d / "report.json").write_text(p.stdout)
    status, submission, note = classify_local_report(p.stdout, p.stderr, p.returncode)
    say(f"[done] {case['id']}: exit {p.returncode}, report status {status}")
    return {"id": case["id"], "exit": p.returncode, "status": status, "submission": submission, "submission_note": note}


def parse_report(text: str) -> tuple[str, dict | None]:
    """``(status, body)`` of a klt report text: ``NO-JSON`` with no body when it is unreadable, ``?`` when it names no top-level status."""
    try:
        body = json.loads(text)
    except ValueError:
        return "NO-JSON", None
    if not isinstance(body, dict):
        return "NO-JSON", None
    return str(body.get("status", "?")), body


def report_has_run_evidence(body: dict | None) -> bool:
    """A readable report whose corner shows klt accepted the request: an engine exit code, a signal or a runtime, and not an unrun placeholder."""
    corners = (body or {}).get("corners")
    return any(isinstance(c, dict) and not unrun_placeholder(c)
               and (c.get("engine_exit_code") is not None or c.get("engine_killed_by_signal") is not None or c.get("runtime_s"))
               for c in (corners if isinstance(corners, list) else []))


def classify_local_report(stdout: str, stderr: str, returncode: int | None, *, suffix: str = "") -> tuple[str, str, str]:
    """``(status, submission, note)`` for one local klt call: the ONE rule the live run and the on-disk recovery both apply.

    A report that names a top-level status, or (without one) a corner that shows the simulator ran, is an accepted submission; a missing
    top-level status keeps ``?`` so the case stays out of causal attribution.  Anything unreadable with no explicit refusal is unknown."""
    status, body = parse_report(stdout)
    refused = local_refusal(stderr, stdout, returncode)
    if refused:
        return status, "refused", f"the local klt client refused the request before any simulator ran: {refused}{suffix}"
    if status not in ("?", "NO-JSON"):
        return status, "accepted", f"the local klt sim returned a report{suffix}"
    if status == "?" and report_has_run_evidence(body):
        return status, "accepted", f"the local klt sim returned a report with corner evidence but no top-level status; excluded from attribution{suffix}"
    return status, "unknown", "the local klt client wrote no readable report" + local_diagnostic(stderr) + suffix


def local_diagnostic(stderr: str) -> str:
    """The first non-empty stderr line of a local klt call, as a note suffix (empty when klt said nothing)."""
    first = next((ln.strip() for ln in (stderr or "").splitlines() if ln.strip()), "")
    return f": {first[:300]}" if first else ""


def submitted_request_file(man: dict, case: dict, d: Path) -> Path:
    """The request file klt actually read: a fleet cell's ``<case>.request.json`` (the batch-set argument), else ``request.json``."""
    return d / f"{case['id']}.request.json" if case_backend(man, case) == "batch" else d / "request.json"


def member_for(case_id: str, members: list[dict]) -> dict:
    """The one batch member whose submitted request IS this case's request file (exact name, never a substring).

    Case ids overlap (``solver__new__ng47__reltol2e-4`` is a prefix of its ``-tmax1u`` variant), so a containment test
    can hand one case another's report.  A case with no member, or an ambiguous one, is left unassigned.
    """
    want = {f"{case_id}.request.json", case_id}
    hits = [m for m in members if Path(str(m.get("request") or m.get("name") or "")).name in want]
    return hits[0] if len(hits) == 1 else {}


def write_json_atomic(path: Path, obj: dict) -> None:
    """Replace ``path`` whole or not at all: a failed write (disk full, size limit) leaves the previous file intact, never truncated JSON."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(obj, indent=2) + "\n")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def prepare_local(cases: list[tuple[dict, str, dict]], run_dir: Path) -> None:
    """Write every local case's deck and request before ANY simulation starts, so a driver stopped after the first local cell still
    leaves the declared inputs of the later ones on disk: `record` can then validate the run and recover what finished."""
    for case, deck, req in cases:
        d = run_dir / case["id"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "netlist.spice").write_text(deck)
        (d / "request.json").write_text(json.dumps(req, indent=2) + "\n")


def prepare_batch(cases: list[tuple[dict, str, dict]], run_dir: Path) -> list[Path]:
    """Write every fleet cell's deck and request before ANY case is dispatched, so a driver stopped mid-run still leaves each
    declared case's inputs on disk for `record` to check (and local results already returned stay recordable)."""
    reqs = []
    for case, deck, req in cases:
        d = run_dir / case["id"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "netlist.spice").write_text(deck)
        rp = d / f"{case['id']}.request.json"
        rp.write_text(json.dumps(req, indent=2) + "\n")
        (d / "request.json").write_text(json.dumps(req, indent=2) + "\n")
        reqs.append(rp)
    return reqs


def member_dir_ok(m: dict, out: Path, case_id: str, rp_req: Path) -> bool:
    """True when the manifest entry's directory is this request's member directory under ``out``.

    klt names a batch-set member directory after the request file's stem (``<case>.request``); older layouts use ``<case>``.
    Both must sit directly under this batch's output directory."""
    if not m.get("dir"):
        return False
    got = Path(str(m["dir"])).resolve()
    return got in {(out / case_id).resolve(), (out / rp_req.stem).resolve()}


def submit_batch(reqs: list[Path], run_dir: Path, wait_s: float, max_in_flight: int, cases: list[tuple[dict, str, dict]]) -> list[dict]:
    """ONE ``klt sim --batch-set`` for every fleet-supplied cell, never a hand-written loop (host rule; sim guide).

    ``reqs`` are the request files `prepare_batch` wrote before dispatch."""
    out = run_dir / "batch-set"
    cmd = ["klt", "sim", "--batch-set", *map(str, reqs), "--max-in-flight", str(max_in_flight), "--wait-for-capacity", f"{wait_s:g}",
           "-o", str(out), "--format", "json"]
    say(f"[run]  {len(reqs)} fleet cell(s) as one klt sim --batch-set (--wait-for-capacity {wait_s:g}, max in flight {max_in_flight})")
    manifest_path = out / "set-manifest.json"
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=RUN_TIMEOUT_S * 3)
    except subprocess.TimeoutExpired:
        (run_dir / "batch-set.stderr").write_text(f"klt did not return within {RUN_TIMEOUT_S * 3} s\n")
        # klt rewrites set-manifest.json on every transition: members it finished before the client gave up are recoverable from it
        # by their exact request, directory and job id; every other member keeps the unknown CLIENT-TIMEOUT state.
        return collect_members(cases, run_dir, manifest_entries(manifest_path), None, timed_out=True, out=out, reqs=reqs)
    (run_dir / "batch-set.stderr").write_text(p.stderr)
    (run_dir / "batch-set.envelope.json").write_text(p.stdout)
    try:
        env = json.loads(p.stdout)
    except ValueError:
        env = {}
    if not isinstance(env, dict):
        env = {}
    members = reconcile_members([m for m in (env.get("requests") or []) if isinstance(m, dict)], manifest_entries(manifest_path))
    refusal = set_refusal(f"{p.stderr or ''}\n{p.stdout or ''}", run_dir, manifest_path, members, p.returncode)
    return collect_members(cases, run_dir, members, p.returncode, out=out, reqs=reqs, refusal=refusal)


PREFLIGHT_CODE = "batch_set_preflight_failed"
PREFLIGHT_PHRASE = "refused before submitting anything"


def set_refusal(text: str, run_dir: Path, manifest_path: Path, members: list[dict], returncode: int | None) -> str | None:
    """klt's whole-set preflight refusal text, or None.  Explicit only: a failed exit (when known), no manifest, no member, and klt's own marker.

    ``returncode`` is None on recovery: klt's saved envelope/stderr prove it returned, but not its exit status."""
    failed = returncode is None or returncode != 0
    if failed and not manifest_path.exists() and not members and (PREFLIGHT_CODE in text or PREFLIGHT_PHRASE in text):
        return scrub_text(text.strip()[:800], run_dir)
    return None


def scrub_text(text: str, run_dir: Path) -> str:
    return sim_common.scrub(text, run_dir, REPO_ROOT)


def manifest_entries(path: Path) -> list[dict]:
    """The members klt's incrementally written ``set-manifest.json`` lists (none when it is absent or unreadable)."""
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    rows = doc if isinstance(doc, list) else (doc.get("requests") or doc.get("entries") or []) if isinstance(doc, dict) else []
    return [m for m in rows if isinstance(m, dict)]


def read_status(path: Path) -> str:
    try:
        body = json.loads(path.read_text())
    except (OSError, ValueError):
        return "NO-JSON"
    return str(body.get("status", "?")) if isinstance(body, dict) else "NO-JSON"


def member_job_ids(m: dict) -> list[str]:
    """Every job id klt recorded for one member: the envelope's ``job_ids``/``job_id`` AND each shard receipt's ``job_id``, de-duplicated."""
    got = [j for j in (m.get("job_ids") or []) if j]
    if m.get("job_id"):
        got.append(m["job_id"])
    for sh in (m.get("shards") or []):
        if isinstance(sh, dict) and sh.get("job_id"):
            got.append(sh["job_id"])
    return list(dict.fromkeys(str(j) for j in got))


def reconcile_members(envelope: list[dict], manifest: list[dict]) -> list[dict]:
    """One member per request, merging klt's envelope entry with its ``set-manifest.json`` entry for the SAME request.

    klt can end a member as an error after a job id was assigned, or the client can die with an empty stdout; either way the
    id survives in a shard receipt or in the manifest.  Job ids are the union of every source, so an accepted job is never dropped.
    The envelope wins for scalar fields it fills; the manifest fills the rest.
    """
    def key(m):
        return Path(str(m.get("request") or m.get("name") or "")).name
    by_manifest = {}
    for m in manifest:
        by_manifest.setdefault(key(m), []).append(m)
    out, seen = [], set()
    for e in envelope:
        mm = by_manifest.get(key(e), [])
        merged = dict(mm[0]) if len(mm) == 1 else {}
        merged.update({k: v for k, v in e.items() if v not in (None, [], "")})
        ids = member_job_ids(e) + (member_job_ids(mm[0]) if len(mm) == 1 else [])
        merged["job_ids"] = list(dict.fromkeys(ids))
        if len(mm) == 1 and not merged.get("job_id") and ids:
            merged["job_id"] = ids[0]
        out.append(merged)
        seen.add(key(e))
    out += [m for m in manifest if key(m) not in seen]
    return out


#: klt's explicit refusals before a job id exists (capacity and launch-credential refusals); any other error is not a refusal
REFUSAL_CODES = frozenset({"batch_no_capacity", "batch_concurrency_cap", "batch_launch_credentials"})
#: klt's code for a member its scheduler withheld; with no attempt and no job id it is a refusal, with a job id it is an accepted submission
NOT_LAUNCHED_CODE = "not_launched"


def member_submission(m: dict, has_report: bool) -> tuple[str, str]:
    """What klt reports about whether THIS member's request reached the fleet: ``(state, why)``.

    ``accepted``  a job id was assigned (or a VALIDATED report came back: ``has_report`` is True only for a readable report), even while the result is still pending;
    ``refused``   klt ended the member with an explicit refusal code (``REFUSAL_CODES``, e.g. ``batch_no_capacity``) before any job id was assigned: nothing was submitted;
    ``unknown``   no job id and no explicit refusal (an uncoded error such as a client timeout or lost response, no member entry): submission is not established.
    """
    ids = member_job_ids(m)
    if ids:
        return "accepted", "job " + ",".join(map(str, ids))
    if has_report:
        return "accepted", "a report was returned"
    if m and str(m.get("status")) == "error":
        err = m.get("error") if isinstance(m.get("error"), dict) else {}
        code = err.get("code") or m.get("error_code")  # the envelope carries error.code; the manifest carries error_code
        if code in REFUSAL_CODES:
            return "refused", f"klt ended this member as an error before assigning a job id ({code})"
        # klt finalizes a member it withheld (the set's admission gate) as ``not_launched`` with no attempt and no job id: nothing was submitted
        attempts = m.get("attempts")
        if code == NOT_LAUNCHED_CODE and not (isinstance(attempts, int) and attempts > 0):
            return "refused", f"klt ended this member as an error before assigning a job id ({code}; attempts {attempts if attempts is not None else 'not recorded'})"
        # klt's member handler wraps ANY exception (a client timeout, a lost response) in this same error envelope: without an
        # explicit refusal code, acceptance is unknown, and the diagnostic stays in the note
        detail = str(err.get("message") or "").strip().splitlines()[0][:200] if err.get("message") else ""
        return "unknown", (f"klt ended this member as an error with no refusal code ({code or 'no code recorded'}"
                           + (f": {detail}" if detail else "") + ") and recorded no job id")
    return "unknown", "klt recorded no job id and no final outcome for this member"


def recoverable_report(m: dict, out: Path, case_id: str, rp_req: Path) -> Path | None:
    """The ``report.json`` klt left for THIS member when the client stopped before (or while) finishing, or None.

    The manifest must name this exact request and this case's member directory under ``out``.  A member klt marked finished supplies its
    report as before.  klt writes ``report.json`` BEFORE it moves the manifest status from ``running`` to its final value, so a member
    still ``pending``/``running`` may also supply one, but only when the report is complete (a readable top-level status) and its own
    ``environment.remote.job_id`` is one of the job ids the manifest recorded for the member; a partial file or a mismatched job stays ungraded."""
    if not (m and m.get("dir") and m.get("request")):
        return None
    if not (member_dir_ok(m, out, case_id, rp_req) and Path(str(m["request"])).resolve() == rp_req.resolve()):
        return None
    cand = Path(str(m["dir"])) / "report.json"
    if not cand.is_file():
        return None
    if str(m.get("status") or "pending") not in ("pending", "running", "launching", "queued"):
        return cand
    try:
        st, body = parse_report(cand.read_text(errors="replace"))
    except OSError:
        return None
    if st in ("?", "NO-JSON") or body is None:
        return None
    got = (((body.get("environment") or {}).get("remote") or {}).get("job_id"))
    return cand if got and str(got) in member_job_ids(m) else None


def collect_members(cases, run_dir: Path, members: list[dict], aggregate_exit, *, out: Path, reqs: list[Path],
                    timed_out: bool = False, refusal: str | None = None) -> list[dict]:
    results = []
    for (case, _, _), rp_req in zip(cases, reqs):
        d = run_dir / case["id"]
        m = member_for(case["id"], members)
        src = None
        if timed_out:
            # only a manifest entry for THIS request, in THIS case's member directory, with a finished or verified-complete report may supply one
            src = recoverable_report(m, out, case["id"], rp_req)
            if not src:
                m = {k: v for k, v in m.items() if k in ("status", "job_id", "job_ids", "shards", "error", "error_code", "attempts")} if m else {}
        else:
            rp = m.get("report")
            src = Path(rp) if rp and Path(rp).is_file() else None  # no matching member: unassigned, no directory-glob fallback
            if not src:  # the manifest names this exact request and directory (client died, empty stdout)
                src = recoverable_report(m, out, case["id"], rp_req)
        status = "CLIENT-TIMEOUT" if timed_out else "NO-REPORT"
        if src:
            shutil.copyfile(src, d / "report.json")
            status = read_status(d / "report.json")
        member_exit = m.get("exit_code") if isinstance(m, dict) else None
        valid = False
        if src:
            st, body = parse_report(Path(d / "report.json").read_text(errors="replace"))
            valid = st not in ("?", "NO-JSON") or report_has_run_evidence(body)
        state, why = member_submission(m or {}, valid)
        row = {"id": case["id"], "exit": member_exit if isinstance(member_exit, int) else None, "aggregate_exit": aggregate_exit,
               "status": status, "batch_member": m or None, "submission": state, "submission_note": why}
        if state == "refused":
            row["submitted"] = False
        if refusal:
            lines = [ln.strip() for ln in refusal.splitlines() if rp_req.name in ln]
            row.update(status="PREFLIGHT-REFUSED", submitted=False, submission="refused",
                       submission_note="klt refused the whole set before submitting anything: " + (lines[0] if lines else refusal.splitlines()[0]))
        results.append(row)
        say(f"[done] {case['id']}: batch member report status {row['status']}")
    return results


def apply_submission(c: dict, res: dict) -> None:
    """Carry klt's per-member submission outcome (`collect_members`' row) into the case record and, with no report, into its outcome.

    The outcome states what klt recorded about this request, never a blanket "not submitted": a refusal before any job id is NOT RUN,
    a job id is a submission whose result is pending, and a lost or timed-out member is a submission that is not established."""
    if not res:  # no receipt for this case (the driver stopped before it recorded one): a prepared request is not a submission
        res = {"submission": "unknown", "submission_note": "no run receipt was recorded for this case (the driver did not finish)"}
    state = res.get("submission") or ("refused" if res.get("submitted") is False else None)
    member = res.get("batch_member") or {}
    c["submission"] = {"state": state, "note": res.get("submission_note"),
                       "job_ids": member_job_ids(member)}
    if c.get("report_loaded"):
        return
    if state == "refused":
        c["outcome"] = f"NOT RUN ({res.get('submission_note') or 'klt refused the set before submitting anything'})"
    elif state == "accepted":
        c["outcome"] = f"SUBMITTED, NO REPORT ({res.get('submission_note')}; klt member status {member.get('status')!r}; execution and backend not established)"
    elif state == "unknown":
        c["outcome"] = f"SUBMISSION UNKNOWN ({res.get('submission_note')}; whether the fleet accepted it is not established)"


def recover_receipts(man: dict, planned: list[dict], run_dir: Path, meta: dict) -> list[dict]:
    """The per-case receipts `run` recorded, plus what klt left on disk for every planned case it did not.

    `run` writes `run_results` only after the batch call returns, so an interrupted driver leaves none.  A fleet cell's member is
    then recovered from klt's own `batch-set.envelope.json` and incrementally written `set-manifest.json` (the same recovery a
    client timeout gets: only an accepted job id or a finished report counts); a case with nothing recovered stays receipt-less,
    which `apply_submission` records as an unknown submission, never as submitted.
    """
    have = {r.get("id"): r for r in (meta.get("run_results") or []) if isinstance(r, dict)}
    missing = [c for c in planned if c["id"] not in have]
    fleet = [c for c in missing if case_backend(man, c) == "batch"]
    out = list(have.values())
    for c in missing:  # a local cell finishes before the batch call: its on-disk report is its receipt, whatever stopped the driver later
        if case_backend(man, c) == "batch":
            continue
        rep = run_dir / c["id"] / "report.json"
        if not rep.is_file():  # no report on disk: nothing recoverable, the case stays receipt-less (unknown)
            continue
        err = run_dir / c["id"] / "klt.stderr"
        stderr = err.read_text(errors="replace") if err.is_file() else ""
        status, submission, note = classify_local_report(rep.read_text(errors="replace"), stderr, 1,
                                                         suffix=" (recovered from disk; the driver stopped before its run summary)")
        out.append({"id": c["id"], "exit": None, "status": status, "submission": submission, "submission_note": note})
    if fleet:
        out_dir = run_dir / "batch-set"
        try:
            env = json.loads((run_dir / "batch-set.envelope.json").read_text())
        except (OSError, ValueError):
            env = {}
        env_members = [m for m in (env.get("requests") or []) if isinstance(m, dict)] if isinstance(env, dict) else []
        members = reconcile_members(env_members, manifest_entries(out_dir / "set-manifest.json"))
        reqs = [run_dir / c["id"] / f"{c['id']}.request.json" for c in fleet]
        text = "\n".join((run_dir / n).read_text(errors="replace") for n in ("batch-set.stderr", "batch-set.envelope.json") if (run_dir / n).is_file())
        refusal = set_refusal(text, run_dir, out_dir / "set-manifest.json", members, None)  # the saved whole-set outcome, as the uninterrupted run reads it
        out += collect_members([(c, None, None) for c in fleet], run_dir, members, None, out=out_dir, reqs=reqs, timed_out=True, refusal=refusal)
    return out


def cmd_matrix(args) -> int:
    for c in build_matrix(sim_common.load_manifest(MANIFEST)):
        print(f"{c['id']:40s} {c['role']:10s} pdk={c['pdk']} engine={c['engine']} variant={c['variant']}")
    return 0


def cmd_run(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    git_info = cr.git_state()
    sim_common.refuse_unsubmittable(git_info, args.allow_dirty)
    if args.fleet_only:
        if args.pdk_root or args.ngspice_binary or args.spice_lib_dir:
            raise SystemExit("--fleet-only runs no local cell: do not name --pdk-root/--ngspice-binary/--spice-lib-dir")
        if not block(man).get("batch_cells"):
            raise SystemExit("--fleet-only needs the manifest's batch_cells block")
        ident = {"pdks": {}, "engines": {}}
    else:
        ident = resolve_identities(args, man)
    run_id, run_dir, now = sim_common.open_run(BUILD, args.run_id, git_info["sha"])
    base, archived = frozen_deck(man), frozen_request(man)
    declared = build_matrix(man)
    cases = [c for c in declared if case_backend(man, c) == "batch"] if args.fleet_only else declared
    digests = {}
    for c in cases:
        deck, req = case_inputs(man, c, base, archived)
        digests[c["id"]] = {"deck_sha256": hashlib.sha256(deck.encode()).hexdigest(),
                            "request_sha256": hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()}
    public = {"pdks": {k: {x: v for x, v in p.items() if x != "root"} for k, p in ident["pdks"].items()},
              "engines": {k: {x: v for x, v in e.items() if x not in ("binary", "spice_lib_dir")} for k, e in ident["engines"].items()},
              "pdk_roots": {k: s(p["root"]) for k, p in ident["pdks"].items()},
              "engine_binaries": {k: s(e["binary"]) for k, e in ident["engines"].items()},
              "spice_lib_dirs": {k: s(e["spice_lib_dir"]) for k, e in ident["engines"].items() if e.get("spice_lib_dir")}}
    meta = {"run_id": run_id, "started_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "git": git_info,
            "klt_client": sim_common.klt_version(), "klt_sim_backend_env": os.environ.get("KLT_SIM_BACKEND"),
            "backend_default": block(man)["backend"], "case_backends": {c["id"]: case_backend(man, c) for c in cases}, "jobs": args.jobs, "cases": [c["id"] for c in cases], "declared_cases": [c["id"] for c in declared], "fleet_only": bool(args.fleet_only),
            "case_roles": {c["id"]: c["role"] for c in cases}, "case_inputs": digests, "identities": public,
            "frozen_deck_sha256": hashlib.sha256(base.encode()).hexdigest(),
            "frozen_request_sha256": hashlib.sha256(json.dumps(archived, sort_keys=True).encode()).hexdigest()}
    mp = run_dir / "run.json"
    write_json_atomic(mp, meta)
    fleet = [c for c in cases if case_backend(man, c) == "batch"]
    local = [c for c in cases if case_backend(man, c) != "batch"]
    say(f"run id {run_id}: {len(local)} single-corner local klt sim(s), {len(fleet)} fleet cell(s) in one batch set")
    fleet_inputs = [(c, *case_inputs(man, c, base, archived)) for c in fleet]
    batch_reqs = prepare_batch(fleet_inputs, run_dir) if fleet else []
    prepare_local([(c, *case_inputs(man, c, base, archived)) for c in local], run_dir)
    results = sim_common.fan_out(lambda c: submit_case(c, run_dir, ident, case_backend(man, c)),
                                 local, args.jobs, label=lambda c: c["id"], tag="case")
    if fleet:
        bc = block(man)["batch_cells"]
        wait_s = args.wait_for_capacity  # forwarded as parsed: a fractional wait must not truncate to 0 (klt reads 0 as unbounded)
        results += submit_batch(batch_reqs, run_dir, wait_s, bc["max_in_flight"], fleet_inputs)
    meta["run_results"] = results
    write_json_atomic(mp, meta)
    print(f"raw outputs: {run_dir}")
    return 0


# --------------------------------------------------------------------------
# grading
# --------------------------------------------------------------------------


def campaign_point(record_id: str, man: dict, rate: float | None = None) -> dict | None:
    """One point's committed grading in a campaign record, read from HEAD at the declared PVT and rate."""
    pt = block(man)["point"]
    tag = sim_common.rate_tag(pt["rate_v_per_s"] if rate is None else rate)
    doc = json.loads(committed(f"sim/supply-ramp-top/records/{record_id}.json", "campaign record"))
    return next((p for p in doc["points"] if p["rate_tag"] == tag and p["id"] == pt["id"]), None)


def record_point(record_id: str, man: dict) -> dict:
    hit = campaign_point(record_id, man)
    c = (hit or {}).get("check") or {}
    if "resetn" not in c:
        raise SystemExit(f"record {record_id} carries no graded point {block(man)['point']['id']} at the declared rate")
    return {"record_id": record_id, "release_delay_s": c["release_delay_s"], "t_release_s": c["resetn"]["t_release_s"],
            "t_release_mid_s": c["resetn"]["t_release_mid_s"], "por_raw_t_rise_mid_s": c["por_raw"]["t_rise_mid_s"],
            "physical_ok": c["physical"]["ok"], "violations_after_t0": c["physical"]["violations_after_t0"],
            "isup_end_a": c["physical"]["isup_end_a"], "end": c["end"], "n_samples": c["n_samples"],
            "verdict": c["verdict"], "transition_verdict": c["transition_verdict"], "ngspice": hit["ngspice"]}


def context_points(man: dict) -> dict:
    """The same PVT at the primary rate and both neighbours, read off the two committed records (not re-simulated)."""
    out = {}
    for rate in CONTEXT_RATES:
        row = {"rate_v_per_s": rate}
        for tag, rid in (("predecessor", block(man)["predecessor_record"]), ("successor", block(man)["successor_record"])):
            hit = campaign_point(rid, man, rate) or {}
            c = hit.get("check") or {}
            row[tag] = {"release_delay_s": c.get("release_delay_s"), "physical_ok": (c.get("physical") or {}).get("ok"),
                        "isup_end_a": (c.get("physical") or {}).get("isup_end_a"), "ngspice": hit.get("ngspice")}
        a, b = row["predecessor"]["release_delay_s"], row["successor"]["release_delay_s"]
        row["ratio_successor_over_predecessor"] = mult(b, a)
        out[sim_common.rate_tag(rate)] = row
    return out


def worker_evidence(rep: dict) -> dict:
    """What the fleet machine that RAN a batch case reports about itself (``environment.remote.worker_environment``).

    ``provenance.pdk`` and the top-level ``models_lib_sha256`` are scoped to the submitting client, so they say nothing
    about the PDK the runner executed against; ``sim_common.runner_pdk`` is the one reader of the worker's stamp.  A field the
    worker did not report is None here, never filled from the client's value.
    """
    wp = sim_common.runner_pdk(rep)
    wenv = (((rep.get("environment") or {}).get("remote") or {}).get("worker_environment")) or {}
    banner = (wenv.get("simulator") or {}).get("version_banner")
    m = re.search(r"ngspice-(\d+)", banner or "")
    stamp = wp.get("stamp_text")
    commit = sim_common.fleet_pdk_commit(stamp) if stamp else None
    renv = (rep.get("environment") or {})
    remote = renv.get("remote") or {}
    cmpd = remote.get("models_lib_comparison")
    cmp_status = cmpd.get("status") if isinstance(cmpd, dict) else cmpd
    commit = None if commit == "unknown" else commit
    executed_scope = wp.get("stamp_scope") in (None, "executed")
    # a stamp scoped to the worker image is provenance: it is kept (pdk_stamp_*, pdk_image_commit) but never read as the executed PDK
    return {"pdk_stamp_text": stamp, "pdk_stamp_scope": wp.get("stamp_scope"), "pdk_stamp_sha256": wp.get("stamp_sha256"),
            "pdk_commit": commit if executed_scope else None, "pdk_image_commit": None if executed_scope else commit, "engine_version": m.group(1) if m else None,
            "version_banner": banner,
            # worker scope: environment.remote.runner_models_lib_sha256; client scope: the report's top-level models_lib_sha256
            "models_lib_sha256": remote.get("runner_models_lib_sha256"),
            "models_lib_sha256_client": renv.get("models_lib_sha256"),
            "models_lib_comparison": cmp_status,
            "models_evidence": "worker scope: environment.remote.runner_models_lib_sha256 (None = the worker reported none); client scope: the report's "
                               "top-level models_lib_sha256, kept separately; klt's own comparison of the two is environment.remote.models_lib_comparison.status"}


def corner_observed(rep: dict) -> dict:
    """The PVT coordinates klt reports for the case's corner(s): the count, and process / temperature / supply of a lone corner.

    Coordinates are read only from a single-corner report; with several corners there is no one point to attribute the
    waveform to, so none are recorded (the count alone is evidence).  A coordinate klt did not report stays None.
    """
    corners = rep.get("corners") or []
    out = {"n_corners": len(corners), "process": None, "temperature_c": None, "supply_v": None}
    if len(corners) == 1:
        c = corners[0] or {}
        out.update(process=c.get("process"), temperature_c=c.get("temperature_c"), supply_v=(c.get("supply_v") or {}).get("vset"))
    return out


def physical_state(ok, partial: bool):
    """True / False / None for one cell's physicality: a violation seen in what was saved stays False even on a partial trace;
    a pass on a partial trace is unknown (None) because the missing vectors or samples could hide a violation."""
    if ok is None:
        return None
    return False if not ok else (None if partial else True)


def phys_label(ok, coverage) -> str:
    st = physical_state(ok, bool(coverage))
    return {True: "ok", False: "NONPHYSICAL" + (" (partial coverage)" if coverage else ""), None: "unknown (partial coverage)"}[st]


def phys_partial(c: dict | None) -> bool:
    """Is this cell's physicality incomplete: a partial trace, or a verdict that differs between the real samples and the interpolated stop endpoint."""
    return bool((c or {}).get("coverage_problems")) or bool((((c or {}).get("check") or {}).get("stop_endpoint") or {}).get("uncertain_physicality"))


def solver_physical(ck: dict, c: dict | None):
    return physical_state((ck.get("physical") or {}).get("ok"), phys_partial(c) or bool((ck.get("stop_endpoint") or {}).get("uncertain_physicality")))


_SPICE_SCALE = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}


def spice_time(tok: str) -> float:
    """A SPICE time argument as seconds: a float with an optional scale suffix (``1u``, ``15m``, ``5e-06``, ``1meg``).

    SPICE ignores trailing unit letters after the scale (``1us``); ``meg`` is checked before ``m`` as ngspice does.
    Raises ValueError for anything else.
    """
    m = re.fullmatch(r"([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)([a-zA-Z]*)", tok.strip())
    if not m:
        raise ValueError(f"not a SPICE number: {tok!r}")
    num, suf = float(m.group(1)), m.group(2).lower()
    if not suf:
        return num
    for key in ("meg", "t", "g", "k", "m", "u", "n", "p", "f"):
        if suf.startswith(key):
            return num * _SPICE_SCALE[key]
    return num  # bare unit letters (s, v, ...) carry no scale


def requested_window(man: dict) -> tuple[float | None, float | None, float]:
    """``(tstep, tstop, tstart)`` the archived request asked for (args are ``tstep tstop tstart tmax``).

    ``tstop`` is None when it cannot be read; an absent ``tstart`` is ngspice's default, 0.  ``tstep`` is None when unreadable.
    """
    try:
        parts = frozen_request(man)["analysis"]["args"].split()
        tstop = spice_time(parts[1])
    except (KeyError, IndexError, ValueError, TypeError, SystemExit):
        return None, None, 0.0
    try:
        tstep = spice_time(parts[0])
    except ValueError:
        tstep = None
    try:
        tstart = spice_time(parts[2]) if len(parts) > 2 else 0.0
    except ValueError:
        tstart = 0.0
    return tstep, tstop, tstart


def requested_tstop(man: dict) -> float | None:
    """The stop time the archived request asked for; None when it cannot be read."""
    return requested_window(man)[1]


def coverage_problems(w: dict, tstop: float | None, tstart: float = 0.0, tstep: float | None = None) -> list[str]:
    """What the saved waveform lacks for physicality, single-release and full-waveform grading.

    Every node the checker grades for physicality must have been saved (a missing one makes ``physical`` unreliable: it can
    only look at the vectors present), and the trace must span the requested window at BOTH ends: a short trace can miss a
    later reassertion, and one that starts late can miss the first transition (a late-starting trace would otherwise count as
    a single-release run).  The start is allowed one sampling step of slack (never less than the end's relative tolerance).
    Measurements taken from what is present stay recorded; the case just does not qualify for those uses.
    """
    out = []
    missing = [n for n in rc.PHYS_NODES if n not in w]
    if missing:
        out.append(f"saved vectors missing: {', '.join(missing)}")
    t = w.get("time") or []
    if tstop is None:
        out.append("requested analysis window unknown")
    else:
        if not t:
            out.append(f"trace has no samples, short of the requested {tstop * 1e3:.6g} ms")
        else:
            if t[-1] < tstop * (1 - 1e-6):
                out.append(f"trace ends at {t[-1] * 1e3:.6g} ms, short of the requested {tstop * 1e3:.6g} ms")
            if startup_missing(w, tstop, tstart, tstep):
                out.append(f"trace starts at {t[0] * 1e3:.6g} ms, after the requested window start {tstart * 1e3:.6g} ms (startup samples missing)")
    return out


def startup_missing(w: dict, tstop: float | None, tstart: float = 0.0, tstep: float | None = None) -> bool:
    """True when the saved trace starts later than one sampling step after the requested window start, so the first RESETn
    transition may be missing and a measured release delay cannot stand for the first release."""
    t = w.get("time") or []
    if not t or tstop is None:
        return False  # no samples / unknown window are reported by coverage_problems, and no delay was measured from nothing
    return t[0] > tstart + max(tstep or 0.0, tstop * 1e-6)


def first_transition_gap(w: dict, res: dict) -> float | None:
    """The largest sample gap up to and including the interval holding the first POR_RAW and RESETn midpoint crossings, when it
    exceeds the checker's resolution limit; None when sampling there is adequate.  A coarse stretch inside that span can hide a
    pulse before the measured transition, so a delay taken from such a trace is not the delay of the first release."""
    t = w.get("time") or []
    rs = res.get("resetn") or {}
    # The span runs through the Schmitt release crossing too: a coarse stretch between the midpoint and the release threshold can hide a
    # runt pulse that returned low, so the midpoint would be credited to a release it does not belong to.
    ends = [x for x in ((res.get("por_raw") or {}).get("t_rise_mid_s"), rs.get("t_release_mid_s"), rs.get("t_release_s") if rs.get("n_release") else None) if x is not None]
    if len(t) < 2:
        return None
    t_end = max(ends) if ends else t[-1]
    gaps = [t[i + 1] - t[i] for i in range(len(t) - 1) if t[i] < t_end]
    worst = max(gaps, default=0.0)
    return worst if worst > rc.MAX_DT else None


RAMP_EVIDENCE_FRAC = 0.25  # a sample on the rising edge must reach at least this fraction of the final supply to pin down the slope


def ramp_slope_evidenced(w: dict, vf: float, rate: float) -> bool:
    """True when the trace holds a sample ON the rising edge (0 < t <= vf/rate) whose expected AND measured VDD both sit at least
    RAMP_EVIDENCE_FRAC of the way up and more than the checker's RAMP_TOL below the final supply.  The checker's ramp error is only
    as good as its samples: a trace whose first interval spans the whole ramp matches a half-rate ramp too, and a faster ramp
    sampled near the plateau is already at the rail, so within tolerance of the expected value.  Neither establishes the slope."""
    tramp = vf / rate
    t, vdd = (w.get("time") or []), (w.get("v(vdd)") or [])
    lo, hi = RAMP_EVIDENCE_FRAC * vf, vf - rc.RAMP_TOL
    return any(0 < x <= tramp and lo <= rate * x <= hi and lo <= v <= hi for x, v in zip(t, vdd))


def crop_to_window(w: dict, tstop: float | None) -> tuple[dict, float | None]:
    """The trace limited to the requested analysis window, and the original end time when samples were dropped (else None).

    A trace that runs past the archived stop is graded only up to that stop: samples are kept only at ``t <= tstop`` (no endpoint
    tolerance, so a release a few ns past the stop cannot count), and the cut end is interpolated onto ``tstop`` so a trace that spans
    the window is not reported short.  A trace that starts after the stop has no samples in the window: the returned trace has empty
    vectors, which the caller treats as ungradeable."""
    t = w.get("time") or []
    if tstop is None or not t or t[-1] <= tstop:
        return w, None
    n = bisect.bisect_right(t, tstop)
    out = {k: list(v[:n]) for k, v in w.items()}
    if n > 0 and out["time"][-1] < tstop:
        out["time"].append(tstop)
        for k, v in w.items():
            if k != "time":
                out[k].append(_interp_at(t, v, tstop))
    return out, t[-1]


def stop_bracket_gap(w: dict, tstop: float | None) -> float | None:
    """The width of the ORIGINAL sample interval that crop_to_window interpolates across to reach ``tstop`` when it exceeds the
    checker's resolution limit (None otherwise, or when nothing is interpolated).  The cropped trace's endpoint is synthetic, so the
    checker's own largest-gap figure understates the interval that actually supports it; a release resting on that endpoint is not resolved."""
    t = w.get("time") or []
    if tstop is None or not t or t[-1] <= tstop:
        return None
    n = bisect.bisect_right(t, tstop)
    if n == 0 or t[n - 1] >= tstop:
        return None
    gap = t[n] - t[n - 1]
    return gap if gap > rc.MAX_DT else None


def stop_endpoint_release_unknown(w: dict, res: dict, stop_gap: float | None) -> str | None:
    """Why the release status rests on the interpolated stop endpoint (None when it does not).  When the cropped trace's last sample is
    synthetic (interpolated across an under-sampled interval) and the real samples before it hold no Schmitt release, both a release
    counted at that endpoint and a zero count there depend on the unresolved final interval.  A release already established by earlier
    real samples is an observation and stays confirmed."""
    t = w.get("time") or []
    if stop_gap is None or len(t) < 2 or "v(resetn)" not in w or "levels_v" not in res:
        return None
    lv = res["levels_v"]
    rel, _ = rc.schmitt(t[:-1], w["v(resetn)"][:-1], lv["V_IL"], lv["V_IH"])
    if rel:
        return None
    return (f"release status depends on the stop endpoint interpolated across a {stop_gap * 1e6:.6g} us sample interval "
            f"> {rc.MAX_DT * 1e6:.6g} us (no release in the samples before it)")


def endpoint_basis_override(res: dict, w: dict, pt: dict) -> None:
    """Base the definite failures of a stop-interpolated trace on the REAL samples only.  ``w`` ends in a synthetic point interpolated
    across an under-sampled interval, so a failure code or a physicality violation that appears only because of that point is not an
    observation, and one that the real samples show must not be masked by it.  The fail codes, physicality and verdicts are re-derived
    from the trace without its last point; what only the interpolated endpoint adds is kept for audit under ``stop_endpoint`` and
    listed as uncertain.  An earlier confirmed release or violation is in the real samples, so it is preserved by construction."""
    if len(w.get("time") or []) < 4:
        # Fewer than three real samples cannot be graded by the checker, so no failure CODE is derived here.  What the real samples
        # themselves show is still an observation and is kept: a RESETn release inside a real sample interval the checker resolves, and a
        # physicality violation at a real sample.  Only what rests on the interpolated endpoint is withheld.
        synth_codes, synth_phys = list(res.get("fail_codes") or []), (res.get("physical") or {}).get("ok")
        vf = pt["supply_v"]
        real = {k: v[:-1] for k, v in w.items()}
        tr = real.get("time") or []
        v_il, v_ih, v_mid = rc.FRAC_IL * vf, rc.FRAC_IH * vf, rc.FRAC_MID * vf
        obs_rel = []
        if "v(resetn)" in real and len(tr) >= 2:
            for x in rc.schmitt(tr, real["v(resetn)"], v_il, v_ih)[0]:
                i = bisect.bisect_left(tr, x)
                if 0 < i < len(tr) and tr[i] - tr[i - 1] <= rc.MAX_DT:  # a crossing inside an unresolved real interval is not an observation
                    obs_rel.append(x)
        mid_up = [x for x in rc.crossings(tr, real["v(resetn)"], v_mid, "rise") if obs_rel and x <= obs_rel[0]] if obs_rel else []
        viol = {}
        for name in rc.PHYS_NODES:
            col = real.get(name)
            bad = [x for tt, x in zip(tr, col or []) if tt > 0 and not (rc.PHYS_LO <= x <= vf + rc.PHYS_HI_MARGIN)]
            if bad:
                viol[name] = {"count": len(bad), "min": min(bad), "max": max(bad)}
        res["stop_endpoint"] = {
            "basis": "fewer than 3 real samples before the interpolated stop endpoint: no failure code is graded from the interpolation; "
                     "a release and a physicality violation observed at the real samples are kept",
            "synthetic_fail_codes": synth_codes, "synthetic_physical_ok": synth_phys,
            "uncertain_fail_codes": sorted(set(synth_codes) - ({"nonphysical"} if viol else set())),
            "masked_fail_codes": ["nonphysical"] if viol and "nonphysical" not in synth_codes else [],
            "uncertain_physicality": not viol, "ungradeable": True, "synthetic_ramp_ok": res.get("ramp_ok"),
            "synthetic_violations_after_t0": (res.get("physical") or {}).get("violations_after_t0"),
            "synthetic_resetn": {k: (res.get("resetn") or {}).get(k) for k in ("n_release", "n_reassert", "n_mid_up", "n_mid_down", "t_release_s")},
            "counts_basis": "real samples only: a release resolved between real samples is counted; a crossing or violation that exists only through the interpolated stop endpoint is not",
        }
        res["fail_codes"], res["transition_fail_codes"] = (["nonphysical"] if viol else []), []
        res["physical"] = dict(res.get("physical") or {}, ok=not viol, violations_after_t0=viol, violations_at_t0={})
        # The ramp decision is read from the real samples too: the interpolated endpoint (and any post-stop sample behind it) must not decide it.
        if "v(vdd)" in real and tr:
            ramp_err = max(abs(x - min(vf, pt["rate_v_per_s"] * tt)) for tt, x in zip(tr, real["v(vdd)"]))
            res["ramp_error_v"], res["ramp_ok"] = ramp_err, ramp_err <= rc.RAMP_TOL
        if "resetn" in res:
            real_mid = rc.crossings(tr, real["v(resetn)"], v_mid, "rise") if "v(resetn)" in real else []
            real_mid_dn = rc.crossings(tr, real["v(resetn)"], v_mid, "fall") if "v(resetn)" in real else []
            res["resetn"] = dict(res["resetn"], n_release=len(obs_rel), n_reassert=0, n_mid_up=len(real_mid), n_mid_down=len(real_mid_dn),
                                 t_release_s=obs_rel[0] if obs_rel else None, t_release_mid_s=mid_up[0] if mid_up else (real_mid[0] if real_mid else None))
        # POR_RAW timing and the POR_RAW-to-RESETn delay are read from the same real samples: a post-stop sample that only the interpolated
        # endpoint carries must not supply the POR_RAW crossing (it would manufacture a delay, even a negative one, out of the endpoint).
        raw_up = []
        if "v(xdut.por_raw)" in real and len(tr) >= 2:
            for x in rc.crossings(tr, real["v(xdut.por_raw)"], v_mid, "rise"):
                i = bisect.bisect_left(tr, x)
                if 0 < i < len(tr) and tr[i] - tr[i - 1] <= rc.MAX_DT:  # a crossing inside an unresolved real interval is not an observation
                    raw_up.append(x)
        t_raw = raw_up[0] if raw_up else None
        # the count is the checker's Schmitt transitions (as on the long-trace path); only the timing is the midpoint crossing
        raw_sch = []
        if "v(xdut.por_raw)" in real and len(tr) >= 2:
            for x in rc.schmitt(tr, real["v(xdut.por_raw)"], v_il, v_ih)[0]:
                i = bisect.bisect_left(tr, x)
                if 0 < i < len(tr) and tr[i] - tr[i - 1] <= rc.MAX_DT:
                    raw_sch.append(x)
        t_mid = (res.get("resetn") or {}).get("t_release_mid_s")
        res["stop_endpoint"]["synthetic_por_raw"] = {"t_rise_mid_s": (res.get("por_raw") or {}).get("t_rise_mid_s"), "release_delay_s": res.get("release_delay_s")}
        if "por_raw" in res:
            res["por_raw"] = dict(res["por_raw"], t_rise_mid_s=t_raw, n_rise=len(raw_sch), n_fall=0,
                                  vdd_at_rise_v=rc.interp_at(tr, real["v(vdd)"], t_raw) if (t_raw is not None and "v(vdd)" in real) else None,
                                  rise_after_ramp_end_censored=False, vdd_at_rise_resolved=False)
        res["release_delay_s"] = (t_mid - t_raw) if (t_mid is not None and t_raw is not None) else None
        res["verdict"] = "FAIL" if viol else "UNRESOLVED"
        res["transition_verdict"] = "UNRESOLVED"
        return
    real = rc.analyze({k: v[:-1] for k, v in w.items()}, pt["supply_v"], pt["rate_v_per_s"])
    if "transition_fail_codes" not in real:
        return
    synth_codes, synth_phys = list(res.get("fail_codes") or []), (res.get("physical") or {}).get("ok")
    res["stop_endpoint"] = {
        "basis": "failures graded on the real samples before the interpolated stop endpoint",
        "synthetic_fail_codes": synth_codes, "synthetic_physical_ok": synth_phys,
        "uncertain_fail_codes": sorted(set(synth_codes) - set(real["fail_codes"])),  # raised only by the interpolated endpoint
        "masked_fail_codes": sorted(set(real["fail_codes"]) - set(synth_codes)),  # real observations the endpoint hid
        "uncertain_physicality": bool(synth_phys) != bool(real["physical"]["ok"]),
    }
    res["fail_codes"], res["transition_fail_codes"], res["physical"] = real["fail_codes"], real["transition_fail_codes"], real["physical"]
    # The ramp decision, the RESETn transition counts and the delay are likewise read from the real samples: a post-stop sample that only
    # the interpolated endpoint carries must not change whether the ramp is the requested one or how many crossings were confirmed.
    res["stop_endpoint"]["synthetic_ramp_ok"] = res.get("ramp_ok")
    res["stop_endpoint"]["synthetic_resetn"] = {k: res["resetn"].get(k) for k in ("n_release", "n_reassert", "n_mid_up", "n_mid_down", "t_release_s")}
    for key in ("ramp_ok", "ramp_error_v", "resetn"):
        res[key] = real[key]
    # POR_RAW timing and the delay come from the real samples as well: the interpolated endpoint is the only place a post-stop POR_RAW
    # crossing could appear, and a delay built on it is not an observation.  The full-trace values stay in stop_endpoint for audit.
    res["stop_endpoint"]["synthetic_por_raw"] = {"t_rise_mid_s": (res.get("por_raw") or {}).get("t_rise_mid_s"), "release_delay_s": res.get("release_delay_s")}
    for key in ("por_raw", "release_delay_s"):
        if key in real:
            res[key] = real[key]
    res["stop_endpoint"]["counts_basis"] = "real samples only; a crossing that exists only through the interpolated stop endpoint is not counted"
    for key, codes in (("verdict", res["fail_codes"]), ("transition_verdict", res["transition_fail_codes"])):
        res[key] = "FAIL" if codes else "UNRESOLVED"  # resolution_ok is already False on this path


def release_window_unknown(w: dict, res: dict, coverage: list, tstop: float | None, endpoint: str | None = None) -> str | None:
    """Why a zero observed RESETn release count does NOT establish that RESETn never released (None when it does).  Missing time
    can hold the whole release pulse: a trace short of the requested end or late at the start, or any sample gap wider than the
    checker's resolution limit anywhere in the window.  The observed zero itself is kept; only its meaning is withheld."""
    if endpoint:
        return endpoint  # a count (zero or not) that rests on the synthetic stop endpoint is not an observation of release or absence
    if (res.get("resetn") or {}).get("n_release"):
        return None  # a confirmed release is an observation, not an absence claim
    t = w.get("time") or []
    if tstop is None or not t:
        return "requested window or samples unavailable"
    span = [p for p in coverage if p.startswith("trace ends") or p.startswith("trace starts") or p.startswith("trace has no samples")]
    if span:
        return span[0]
    worst = max((t[i + 1] - t[i] for i in range(len(t) - 1)), default=0.0)
    if worst > rc.MAX_DT:
        return f"sample gap {worst * 1e6:.6g} us in the window exceeds {rc.MAX_DT * 1e6:.6g} us (a release pulse could fall inside it)"
    return None


# klt's synthesized "unit never ran" corner codes (sim_remote._unrun_corner_report; batch_poll_timeout / batch_job_interrupted from
# sim_batch._poll_timeout_corners): the corner entry is a placeholder with no runtime and no waveform, not evidence a simulation executed.
UNRUN_CORNER_CODES = frozenset({"batch_poll_timeout", "batch_job_interrupted", "batch_job_failed", "batch_job_timeout", "batch_launch_credentials", "pdk_stamp_mismatch", "pdk_stamp_not_comparable", "budget_exceeded", "orphaned", "lost_shard", "timeout_budget_unreachable"})


def launch_failed(corner: dict) -> bool:
    """True when klt could not start the simulator executable (sim._run_corner's FileNotFoundError branch: diagnostic code `unknown`,
    message `could not launch <engine>: ...`).  The deck was written and a nonzero elapsed time was stamped around the failed launch, so
    runtime and artifacts look like a run; the absent engine exit code and signal are what say the process never started.  A simulator
    that started and exited unsuccessfully carries an exit code or a signal and stays countable."""
    corner = corner or {}
    return (corner.get("engine_exit_code") is None and corner.get("engine_killed_by_signal") is None
            and any(str((g or {}).get("message") or "").startswith("could not launch ") for g in corner.get("diagnostics") or []))


def unrun_placeholder(corner: dict) -> bool:
    """True for a corner klt synthesized for a unit whose simulator never started (sim_remote._unrun_corner_report: batch launch
    credential refusal, failed/timed-out job, PDK stamp refusal, poll timeout, ...).  Recognised by its listed code OR by its shape,
    because the producers keep adding codes: status error, zero runtime, no engine exit code or signal and no artifact at all.  A real
    simulator failure carries an exit code, a signal, a runtime or an artifact and so stays countable."""
    corner = corner or {}
    if any((g or {}).get("code") in UNRUN_CORNER_CODES for g in corner.get("diagnostics") or []):
        return True
    if launch_failed(corner):
        return True
    arts = corner.get("artifacts") or {}
    return (corner.get("status") == "error" and not corner.get("runtime_s") and corner.get("engine_exit_code") is None
            and corner.get("engine_killed_by_signal") is None and not any(arts.values()) and "engine_exit_code" in corner)


def corner_executed(rep: dict) -> bool:
    """True when the report carries a corner entry that is not a synthesized unrun placeholder.  A real simulator failure keeps its own
    diagnostic codes and still establishes execution; a refused/queued/timed-out/lost unit does not."""
    corners = rep.get("corners") or []
    return bool(corners) and not any(unrun_placeholder(c) for c in corners)


def build_sha(c):
    return ((c or {}).get("engine_observed") or {}).get("binary_sha256")


def same_build(a, b):
    """True when both cases record the same ngspice binary hash, False when they record different ones, None when either is missing."""
    x, y = build_sha(a), build_sha(b)
    return None if not x or not y else x == y


def build_status(hashes, same, n_ran):
    """Classify a build comparison for prose: 'changed' only when recorded hashes establish it, 'same', 'unavailable' when no member
    ran (n_ran == 0: nothing to compare), 'unknown' when members ran but some identity is missing and no change is established."""
    if same is False:
        return "changed"
    if same is True:
        return "same"
    return "unknown" if n_ran else "unavailable"


def range_build_note(s):
    """Build qualification of a delay range, derived only from the rows that supplied the delays (archived rows lack the field: no note)."""
    if "delay_same_build" not in s:
        return ""
    st = build_status(s["delay_engine_build_sha256"], s["delay_same_build"], s.get("delay_n", 0))
    if st == "changed":
        return (f" [CROSS-BUILD: the rows that supplied these delays recorded more than one ngspice executable ({', '.join(h[:12] for h in s['delay_engine_build_sha256'])}); "
                "the spread mixes the solver setting with the build]")
    if st == "unknown":
        return " [build identity unrecorded for at least one row that supplied these delays; the spread cannot be attributed to the solver setting alone]"
    return ""


def released(c) -> bool:
    """RESETn released per the checker's Schmitt crossing count (a midpoint delay alone is not a confirmed release).  A release status
    marked unknown (an uncovered window, or a crossing resting on the interpolated stop endpoint) is never confirmed."""
    return bool(c) and not c.get("release_window_unknown") and (((c.get("check") or {}).get("resetn") or {}).get("n_release") or 0) >= 1


def load_case(case: dict, run_dir: Path, man: dict, stage_dir: Path, write: bool) -> dict:
    d = run_dir / case["id"]
    rec = dict(case)
    rep, why = sim_common.load_request_report(d, run_dir, REPO_ROOT)
    if rep is None:
        rec["outcome"], rec["check"] = why, None
        return rec
    env = rep.get("environment") or {}
    prov = (rep.get("provenance") or {}).get("pdk") or {}
    build = env.get("engine_build") or {}
    rec["klt_status"] = rep.get("status")
    rec["report_loaded"] = True  # a report was read: it is graded on its own identity evidence even if its top-level status is absent
    rec["corner_read"] = corner_executed(rep)  # a real corner entry came back: the only evidence a corner executed (no corner, or an unrun placeholder, is not one)
    rec["corner_observed"] = corner_observed(rep)
    rec["engine_observed"] = {"version": env.get("engine_version"), "binary": s(str(env.get("ngspice_binary") or "")),
                     "binary_sha256": build.get("binary_sha256"), "version_banner": build.get("version_banner"),
                     "probe": build.get("probe"), "ngspice_init": env.get("ngspice_init"), "host": env.get("engine_host")}
    rec["pdk_observed"] = {"version": prov.get("version"), "source": prov.get("source"), "models_lib_sha256": env.get("models_lib_sha256"),
                  "netlist_sha256": env.get("netlist_sha256"), "backend": (env.get("backend") or {}).get("resolved")}
    rec["fleet"] = sim_common.fleet_job_fields(rep) if (env.get("backend") or {}).get("resolved") == "batch" else None
    rec["worker_observed"] = worker_evidence(rep) if rec["fleet"] is not None else None
    if rec["fleet"] is not None:
        # Older klt puts the SUBMITTER's local probe in environment.engine_build even when engine_host is "worker", so a fleet case's
        # build identity is read only from the worker's own simulator report; with only a banner the major is kept and the digest is unknown.
        wsim = ((((env.get("remote") or {}).get("worker_environment")) or {}).get("simulator")) or {}
        rec["engine_observed"]["binary_sha256"] = wsim.get("binary_sha256")
        rec["engine_observed"]["version_banner"] = wsim.get("version_banner")
        rec["engine_observed"]["probe"] = wsim.get("version_probe")
    rec["runner_pdk"] = sim_common.runner_pdk(rep) if rec["fleet"] is not None else None  # None = not a fleet job
    rec["report_diagnostics"] = [{"severity": g.get("severity"), "code": g.get("code")} for g in rep.get("diagnostics") or []]
    c = (rep.get("corners") or [None])[0] or {}
    rec["diagnostics"] = [{"severity": g.get("severity"), "code": g.get("code"), "message": s(str(g.get("message", ""))[:300])}
                          for g in c.get("diagnostics") or []]
    rec["runtime_s"] = c.get("runtime_s")
    rec["measurements"] = {m["name"]: m.get("value") for m in c.get("measurements") or []}
    art = c.get("artifacts") or {}
    if write:
        (stage_dir / f"{case['id']}.klt-report.json").write_text(s((d / "report.json").read_text()))
        for key, name in (("deck", "corner.cir"), ("log", "ngspice.log")):
            if art.get(key) and Path(art[key]).is_file():
                (stage_dir / f"{case['id']}.{name}").write_text(s(Path(art[key]).read_text()))
    wp = Path(art["waveform"]) if art.get("waveform") else None
    if c.get("status") != "pass" or wp is None or not wp.is_file():
        codes = ", ".join(g["code"] for g in rec["diagnostics"]) or f"corner status {c.get('status')!r}"
        rec["outcome"] = f"ERROR (no gradeable waveform: {codes}; .meas cards above are all it returned)"
        rec["check"] = None
        return rec
    pt = block(man)["point"]
    try:
        w = rc.load_wave(wp)
    except Exception as err:  # noqa: BLE001 - one unreadable waveform must not abort the other cases (the campaign reader does the same)
        rec["outcome"] = f"ERROR (waveform unreadable: {err!r}; .meas cards above are all it returned)"
        rec["check"] = None
        rec["diagnostics"].append({"severity": "error", "code": "waveform_unreadable", "message": s(f"waveform unreadable: {err!r}"[:300])})
        return rec
    tstep, tstop, tstart = requested_window(man)
    stop_gap = stop_bracket_gap(w, tstop)
    w, rec["trace_end_before_crop_s"] = crop_to_window(w, tstop)  # None = nothing dropped; else the raw trace ran past the requested stop
    if not w.get("time"):  # the whole trace lies past the requested stop: nothing to grade, and the sibling cases must still be recorded
        end = rec["trace_end_before_crop_s"]
        if end is None:  # nothing was cropped: the waveform carries no timestamps at all (empty or missing time vector), so no end time exists to quote
            rec["outcome"] = "ERROR (no samples inside the requested window: the waveform has no timestamps)"
            rec["diagnostics"].append({"severity": "error", "code": "trace_no_samples", "message": "waveform has no time samples"})
        else:
            stop = f"{tstop:.9g} s" if tstop is not None else "(unknown)"
            rec["outcome"] = (f"ERROR (no samples inside the requested window: the trace starts after the archived stop {stop}; "
                              f"raw trace ended at {end:.9g} s)")
            rec["diagnostics"].append({"severity": "error", "code": "trace_outside_window", "message": "waveform has no samples inside the requested window"})
        rec["check"] = None
        return rec
    res = rc.analyze(w, pt["supply_v"], pt["rate_v_per_s"])
    w_real = {k: v[:-1] for k, v in w.items()} if stop_gap is not None else w  # the samples that really exist; the last point of a stop-gap trace is interpolated
    if stop_gap is not None and "resolution_ok" in res:  # the endpoint at the stop was interpolated across an under-sampled interval
        res["resolution_ok_checker"] = res["resolution_ok"]
        res["resolution_ok"] = False
        res["stop_bracket_gap_s"] = stop_gap
        res.setdefault("unresolved_reasons", []).append(f"stop endpoint interpolated across a {stop_gap * 1e6:.6g} us sample interval > {rc.MAX_DT * 1e6:.6g} us")
        if res.get("verdict") == "PASS":
            res["verdict"] = "UNRESOLVED"
        if res.get("transition_verdict") == "PASS":
            res["transition_verdict"] = "UNRESOLVED"
        endpoint_basis_override(res, w, pt)
    if "ramp_ok" in res:  # the checker's flag stands only with a sample on the rising edge to establish the slope; its own value is kept
        res["ramp_ok_checker"] = res["ramp_ok"]
        res["ramp_slope_evidenced"] = ramp_slope_evidenced(w_real, pt["supply_v"], pt["rate_v_per_s"])
        res["ramp_ok"] = bool(res["ramp_ok"]) and res["ramp_slope_evidenced"]
    if "resetn" in res and "levels_v" in res:
        # The checker's delay uses the FIRST RESETn midpoint rise, which a runt pulse can supply while the confirmed (Schmitt) release is a
        # later, separate pulse.  Record whether the midpoint belongs to the confirmed release: the last midpoint rise at or before it.
        t_conf = res["resetn"].get("t_release_s")
        if t_conf is None or not res["resetn"].get("n_release"):
            res["resetn"]["mid_belongs_to_release"] = None  # no confirmed release: nothing for a midpoint to belong to
        else:
            ups = [x for x in rc.crossings(w_real["time"], w_real["v(resetn)"], res["levels_v"]["V_MID"], "rise") if x <= t_conf]
            first_up = res["resetn"].get("t_release_mid_s")
            res["resetn"]["mid_belongs_to_release"] = bool(ups) and first_up is not None and first_up == ups[-1]
    rec["check"], rec["outcome"] = res, res["verdict"]
    rec["checker_outcome"] = res["verdict"]  # the checker's own verdict, kept for audit; the published outcome below is derived from the evidence
    rec["n_nodes"] = len(w) - 1
    rec["coverage_problems"] = coverage_problems(w, tstop, tstart, tstep)
    rec["startup_missing"] = startup_missing(w, tstop, tstart, tstep)
    gap = first_transition_gap(w, res) if "resetn" in res else None
    rec["first_transition_gap_s"] = gap
    if gap is not None:
        rec["coverage_problems"].append(f"sample gap {gap * 1e6:.6g} us before the first RESETn crossing exceeds {rc.MAX_DT * 1e6:.6g} us (first transition not resolved)")
    rec["release_window_unknown"] = release_window_unknown(w, res, rec["coverage_problems"], tstop, stop_endpoint_release_unknown(w, res, stop_gap)) if "resetn" in res else None
    if rec["coverage_problems"]:
        rec["outcome"] = f"{rec['outcome']} [partial coverage: {'; '.join(rec['coverage_problems'])}]"
    if "resetn" in res:
        res["stored_trace"] = rc.stored_trace_summary(rc.compress(w), pt["supply_v"], res)
        rec["end_state"] = {k: w[k][-1] for k in END_NODES if k in w}
        # Compare observed samples only: the last point of a stop-gap trace is interpolated from the first post-stop sample, so a difference
        # confined to it is not an observed waveform difference (the stored trace and the grade keep the endpoint, flagged in stop_endpoint).
        rec["_wave"] = w_real
        rec["wave_compared_without_interpolated_endpoint"] = stop_gap is not None
        if res["release_delay_s"] is None:
            none = "no RESETn release in the window"
            if (res["resetn"].get("n_release") or 0) >= 1 and not res.get("transition_fail_codes"):  # released, but no POR_RAW-to-RESETn delay exists: say both
                none = (f"RESETn release observed at {res['resetn']['t_release_s'] * 1e6:.6g} us; "
                        "POR_RAW-to-RESETn delay unavailable (POR_RAW midpoint not observed)")
            rec["outcome"] = f"{res['verdict']} ({', '.join(res.get('transition_fail_codes') or [none])})"
        if rec["release_window_unknown"]:  # a zero release count over an uncovered window is not a no-release finding, whether or not a midpoint delay exists
            observed = [c for c in (res.get("fail_codes") or []) if c != "no_release"]  # failures seen in the samples (incl. a physicality violation), not inferred from absence
            if observed:  # e.g. a completed runt pulse is a transition failure however the window ends; only the release status stays unknown
                rec["outcome"] = (f"FAIL ({', '.join(observed)}; release status unknown: {rec['release_window_unknown']}; "
                                  f"checker: {res['verdict']})")
            else:
                rec["outcome"] = (f"UNRESOLVED (no RESETn release confirmed; release status unknown: {rec['release_window_unknown']}; "
                                  f"checker: {res['verdict']})")
    if "ramp_ok" in res and not res["ramp_ok"]:  # ramp not evidenced at the requested rate: excluded from comparison, so the case does not read PASS/FAIL
        why = "no mid-edge sample establishes the slope" if res.get("ramp_ok_checker") else "ramp error beyond the checker's tolerance"
        rec["outcome"] = f"EXCLUDED (supply ramp not evidenced at the requested rate: {why}; checker: {res['verdict']})"
    if write and "resetn" in res:
        rc.write_trace(stage_dir / f"{case['id']}.trace.csv.gz", rc.compress(w))
    return rec


def rel(a, b):
    """|a-b|/|b|; None when undefined (a value missing or a zero reference), except that two equal values differ by exactly 0."""
    if a is None or b is None:
        return None
    if a == b:
        return 0.0
    return None if b == 0 else abs(a - b) / abs(b)


def und(x, spec=".4g", suffix=""):
    """Format a possibly undefined number: 'undefined' for None."""
    return "undefined" if x is None else f"{format(x, spec)}{suffix}"


def mult(a, b):
    """The actual multiplier a / b (None when either is missing or b is zero)."""
    return None if (a is None or b is None or b == 0) else a / b


def within(a, b, tol):
    r = rel(a, b)
    return r is not None and r <= tol


def corner_problems(case: dict, man: dict) -> list[str]:
    """The returned corner versus the requested PVT point: exactly one corner, and process, temperature and supply all equal.

    A corner that is missing, a coordinate klt did not report, or a different point keeps the case out of reproduction and
    branch evidence.  A report with no corner at all is already counted as returned-not-executed and is not repeated here.
    """
    want = block(man)["point"]
    got = case.get("corner_observed")
    if got is None:
        return ["corner: not observed"]
    n = got.get("n_corners")
    if not n:
        return []
    if n != 1:
        return [f"corner: {n} corners returned, exactly one (the requested point) expected"]
    out = []
    for what, key, exp in (("process", "process", want["process"]), ("temperature_c", "temperature_c", want["temperature_c"]), ("supply_v", "supply_v", want["supply_v"])):
        v = got.get(key)
        if v is None:
            out.append(f"corner {what}: not observed")
        elif (abs(float(v) - float(exp)) > 1e-9) if what != "process" else (v != exp):
            out.append(f"corner {what}: observed {v!r}, requested {exp!r}")
    return out


def identity_problems(case: dict, man: dict, meta: dict) -> list[str]:
    """What klt OBSERVED for a case versus what the case was planned and submitted with.

    A case counts toward a causal verdict only if the PDK revision, models library, engine
    version and binary, and deck klt reports are the ones its planned labels name.  A missing
    observation is a mismatch: the label alone is never evidence.  A case with no report at
    all is not checked here (it is already ungraded).
    """
    loaded = case.get("report_loaded")
    if loaded is None:  # a case record written before the flag: a status meant a report was read
        loaded = case.get("klt_status") is not None
    if not loaded:
        return []  # no report at all (not run / not returned): already ungraded
    d = block(man)
    ident = meta.get("identities") or {}
    po, eo = case.get("pdk_observed") or {}, case.get("engine_observed") or {}
    want = {
        "pdk version": (po.get("version"), f"open_pdks {d['pdks'][case['pdk']]['open_pdks_commit']}"),
        "models_lib_sha256": (po.get("models_lib_sha256"), ((ident.get("pdks") or {}).get(case["pdk"]) or {}).get("models_lib_sha256")),
        "engine version": (eo.get("version"), d["engines"][case["engine"]]["engine_version"]),
        "engine binary_sha256": (eo.get("binary_sha256"), ((ident.get("engines") or {}).get(case["engine"]) or {}).get("binary_sha256")),
        "backend": (po.get("backend"), (meta.get("case_backends") or {}).get(case["id"], "local")),
        "netlist_sha256": (po.get("netlist_sha256"), ((meta.get("case_inputs") or {}).get(case["id"]) or {}).get("deck_sha256")),
    }
    if want["backend"][1] == "batch":
        # The client-scoped fields (provenance.pdk, top-level models hash, client engine fields) describe the submitting host, not
        # the fleet machine that ran the case.  Grade the WORKER's own evidence instead; an unreported field is a mismatch.
        wo = case.get("worker_observed") or {}
        image_scoped = wo.get("pdk_stamp_scope") not in (None, "executed")
        want["pdk version"] = (None if image_scoped else wo.get("pdk_commit"), d["pdks"][case["pdk"]]["open_pdks_commit"])
        if image_scoped:
            want["worker pdk stamp scope"] = (wo.get("pdk_stamp_scope"), "executed")
        want["worker pdk stamp"] = (wo.get("pdk_stamp_text"), wo.get("pdk_stamp_text"))
        # the worker's OWN model-library hash (client hash is client-scoped) and klt's comparison of the two: a mismatch or an
        # unreported comparison keeps the cell out of attribution
        want["worker models_lib_sha256"] = (wo.get("models_lib_sha256"), wo.get("models_lib_sha256"))
        want["worker models_lib_comparison"] = (wo.get("models_lib_comparison"), "match")
        want.pop("models_lib_sha256")
        want["engine version"] = (wo.get("engine_version"), d["engines"][case["engine"]]["engine_version"])
        want.pop("engine binary_sha256")  # the worker reports a banner, not a binary hash
        want["worker simulator banner"] = (wo.get("version_banner"), wo.get("version_banner"))
        # the job id the report carries must be the one the submission assigned to THIS case's batch member (two cases can share a
        # deck digest and PVT, so the corner/deck checks cannot tell them apart); a missing id on either side is a mismatch
        member = next((r.get("batch_member") or {} for r in (meta.get("run_results") or []) if r.get("id") == case["id"]), {})
        want["fleet job_id"] = ((case.get("fleet") or {}).get("job_id"), member.get("job_id"))
    out = []
    if case.get("klt_status") is None:
        out.append("report status: not observed")
    out += corner_problems(case, man)
    for what, (got, exp) in want.items():
        if got is None or exp is None:
            out.append(f"{what}: {'not observed' if got is None else 'no submitted value to compare with'}")
        elif what == "engine version":
            if str(got).replace("ngspice-", "") != str(exp):
                out.append(f"{what}: observed {got!r}, submitted ngspice-{exp}")
        elif got != exp:
            out.append(f"{what}: observed {got!r}, submitted {exp!r}")
    return out


def waveform_identity(wa, wb) -> dict:
    """Whether two full-resolution waveforms are the same bytes of numbers (a first, b second)."""
    out = {"time_grid_identical": wa["time"] == wb["time"], "n_samples": [len(wa["time"]), len(wb["time"])],
           "time_grid_first_differs_at_index": None, "time_grid_first_differs_at_s": None}
    n = min(len(wa["time"]), len(wb["time"]))
    i = next((i for i in range(n) if wa["time"][i] != wb["time"][i]), n)
    if i < n:
        out["time_grid_first_differs_at_index"] = i
        out["time_grid_first_differs_at_s"] = wa["time"][i]
        out["identical"] = False
        return out
    if len(wa["time"]) != len(wb["time"]):
        # one grid is a strict prefix of the other: the first differing sample is the first extra one
        longer = wa if len(wa["time"]) > len(wb["time"]) else wb
        out["time_grid_first_differs_at_index"] = n
        out["time_grid_first_differs_at_s"] = longer["time"][n]
        out["identical"] = False
        return out
    ka = sorted(k for k in wa if k != "time")
    kb = {k for k in wb if k != "time"}
    out["n_nodes"] = len(ka)
    out["node_sets_identical"] = set(ka) == kb
    out["differing_sample_values"] = sum(1 for k in ka if k in wb for x, y in zip(wa[k], wb[k]) if x != y)
    out["identical"] = out["node_sets_identical"] and out["differing_sample_values"] == 0
    return out


def _interp_at(ts, vs, t):
    """Linear interpolation of one trace at ``t`` (``t`` lies within ``ts``'s span)."""
    j = bisect.bisect_left(ts, t)
    if j == 0:
        return vs[0]
    if j >= len(ts):
        return vs[-1]
    t0, t1 = ts[j - 1], ts[j]
    if ts[j] == t:
        return vs[j]
    f = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
    return vs[j - 1] * (1 - f) + vs[j] * f


def first_divergence(wa, wb, label_a: str, label_b: str, thr=DIV_V) -> dict:
    """Earliest time any shared node differs by more than ``thr``, compared on the UNION of both time grids within their common window
    (each trace linearly interpolated at the other's samples), so a sample present in either trace can expose the first difference."""
    ta, tb = wa["time"], wb["time"]
    lo, hi = max(ta[0], tb[0]), min(ta[-1], tb[-1])
    grid = sorted({t for t in (*ta, *tb) if lo <= t <= hi})
    best = None
    for k in sorted(k for k in wa if k != "time" and k in wb and k.lower().startswith("v(")):  # voltage channels only: the threshold and the report units are volts
        if len(wa[k]) != len(ta) or len(wb[k]) != len(tb):
            continue
        for t in grid:
            if best is not None and t >= best["t_s"]:
                break
            va, vb = _interp_at(ta, wa[k], t), _interp_at(tb, wb[k], t)
            if abs(va - vb) > thr:
                best = {"t_s": t, "node": k, label_a: va, label_b: vb}
                break
    return {"threshold_v": thr, "compared_on": "union of both time grids within their common window", "window_s": [lo, hi], "first": best}


def compare(man: dict, cases: list[dict], pred: dict, succ: dict) -> dict:
    d = block(man)
    tol, band = d["reproduce_rel_tol"], d["band"]
    by = {c["id"]: c for c in cases}

    def raw_delay(c):
        """The delay as observed, whatever the coverage (kept in the record as raw)."""
        return (c.get("check") or {}).get("release_delay_s") if c else None

    def ramp_ok(c):
        """The checker's own validation that the supply ramp in the trace is the requested one (a half-rate ramp is another experiment)."""
        return bool(((c or {}).get("check") or {}).get("ramp_ok"))

    def usable(c):
        """May this cell's delay be compared at the target rate: the trace covers the start of the window, so the first RESETn
        release is the one measured, its first transition is resolved, and the ramp is the requested one."""
        return bool(c) and not (c.get("startup_missing") or c.get("first_transition_gap_s") is not None) and ramp_ok(c)

    def mid_ok_of(c):
        """False when the checker's first midpoint rise is not the one that belongs to the confirmed release (a runt pulse supplied it);
        None = not evaluated (archived record) or no release.  Only False withholds the delay from reproduction and range claims."""
        return (((c or {}).get("check") or {}).get("resetn") or {}).get("mid_belongs_to_release")

    def usable_raw(c):
        """The raw midpoint delay of a cell that covers the first transition at the requested rate (midpoint ownership not applied)."""
        return raw_delay(c) if usable(c) else None

    def delay(c):
        """The delay that may establish reproduction, repeat agreement, a pin/engine/solver comparison or a range: the usable delay whose
        midpoint belongs to the confirmed release (None otherwise; raw_delay keeps the measured midpoint).  A pulse that never crossed the
        release threshold (no confirmed release) has a midpoint but no release to measure a delay to."""
        return usable_raw(c) if released(c) and mid_ok_of(c) is not False else None

    def wave(c):
        # a waveform from a cell whose identity is unverified, or whose ramp is not the requested one, is raw evidence only, never a comparison input
        return c.get("_wave") if c and not c.get("identity_problems") and not c.get("coverage_problems") and ramp_ok(c) else None

    def unverified(*cs):
        return sorted({p for c in cs if c for p in (c.get("identity_problems") or [])})

    ratio = mult(succ["release_delay_s"], pred["release_delay_s"])  # None (undefined) for a zero predecessor delay
    out = {"reproduce_rel_tol": tol, "band": band,
           "cross_record": {"predecessor_release_delay_s": pred["release_delay_s"], "successor_release_delay_s": succ["release_delay_s"],
                            "ratio_successor_over_predecessor": ratio, "in_band": None if ratio is None else band[0] <= ratio <= band[1],
                            "predecessor_t_release_s": pred["t_release_s"], "successor_t_release_s": succ["t_release_s"],
                            "ratio_t_release": mult(succ["t_release_s"], pred["t_release_s"])}}
    rep = {}
    for pdk in d["pdks"]:
        for eng in d["engines"]:
            c = by.get(case_id("reproduce", pdk, eng, "base"))
            x = delay(c)  # qualified: None when the midpoint belongs to a runt pulse rather than the confirmed release
            xr_raw = usable_raw(c)  # measured at the target rate, midpoint ownership not applied
            rel_ok = released(c)
            mid_ok = (((c or {}).get("check") or {}).get("resetn") or {}).get("mid_belongs_to_release")  # None = not evaluated (archived record) or no release
            prob = (c or {}).get("identity_problems") or []
            if prob:
                x = xr_raw = None  # an unverified identity cannot reproduce or contradict either record
            rep[f"{pdk}__{eng}"] = {"case": c["id"] if c else None, "measured": xr_raw is not None, "delay_measured": x is not None, "identity_problems": prob, "release_delay_s": x,
                                   "raw_release_delay_s": raw_delay(c), "startup_missing": bool((c or {}).get("startup_missing")),
                                   "ramp_ok": ramp_ok(c),
                                   # the confirmed RESETn crossing time is kept even when no POR_RAW-to-RESETn delay exists
                                   "t_release_s": ((c["check"].get("resetn") or {}).get("t_release_s")) if (rel_ok and usable(c) and not prob) else None,
                                   "ratio_over_predecessor": mult(x, pred["release_delay_s"]),
                                   "ratio_over_successor": mult(x, succ["release_delay_s"]),
                                   "rel_vs_predecessor": rel(x, pred["release_delay_s"]), "rel_vs_successor": rel(x, succ["release_delay_s"]),
                                   "released": rel_ok,
                                   "release_unknown_reason": None if rel_ok else (c or {}).get("release_window_unknown"),
                                   # the raw numerical matches are kept; a match supports attribution only when the midpoint belongs to the confirmed release
                                   "release_midpoint_confirmed": mid_ok,
                                   "raw_matches_predecessor": within(xr_raw if rel_ok else None, pred["release_delay_s"], tol), "raw_matches_successor": within(xr_raw if rel_ok else None, succ["release_delay_s"], tol),
                                   "matches_predecessor": within(x if rel_ok else None, pred["release_delay_s"], tol),
                                   "matches_successor": within(x if rel_ok else None, succ["release_delay_s"], tol)}
    out["reproduce"] = rep
    out["pdk_effect"] = {}
    for eng in d["engines"]:
        a, b = rep[f"old__{eng}"], rep[f"new__{eng}"]
        ca, cb = by.get(a["case"]), by.get(b["case"])
        out["pdk_effect"][eng] = {"rel_new_over_old": rel(b["release_delay_s"], a["release_delay_s"]),
                                  "ratio_new_over_old": mult(b["release_delay_s"], a["release_delay_s"]),
                                  "waveform": waveform_identity(wave(ca), wave(cb)) if (wave(ca) and wave(cb)) else None,
                                  "identity_problems": unverified(ca, cb),
                                  "engine_build_sha256": [build_sha(ca), build_sha(cb)],
                                  "same_build": same_build(ca, cb),  # True = one executable ran both pins (a pin-only pair); False = the executable also changed; None = not established
                                  "waveform_order": [a["case"], b["case"]]}
    out["engine_effect"] = {}
    for pdk in d["pdks"]:
        a, b = rep[f"{pdk}__ng46"], rep[f"{pdk}__ng47"]
        out["engine_effect"][pdk] = {"ratio_ng47_over_ng46": mult(b["release_delay_s"], a["release_delay_s"])}
    out["repeat"] = {}
    for pdk in d["pdks"]:
        for eng in d["engines"]:
            cid = case_id("repeat", pdk, eng, "base")
            r, o = by.get(cid), by.get(case_id("reproduce", pdk, eng, "base"))
            if r is None:
                continue
            bad = unverified(r, o)  # either run under another identity than submitted: the pair is not a repeat of the same inputs
            dr, do = (None, None) if bad else (delay(r), delay(o))
            out["repeat"][f"{pdk}__{eng}"] = {"case": cid, "first_run": o["id"] if o else None, "measured": dr is not None,
                                             "identity_problems": bad, "raw_release_delay_s": raw_delay(r),
                                             "release_delay_s": dr, "rel_vs_first_run": rel(dr, do), "ratio_vs_first_run": mult(dr, do),
                                             "waveform": waveform_identity(wave(r), wave(o)) if (wave(r) and wave(o)) else None,
                                             "engine_build_sha256": [build_sha(r), build_sha(o)],
                                             "n_waveforms": sum(1 for x in (r, o) if wave(x)),  # members with a graded waveform, independent of whether a delay was measured
                                             "same_build": same_build(r, o),  # True = one executable ran both (a controlled repeat); False = the executable changed; None = not established
                                             "waveform_order": [cid, o["id"]]}
    sol = {}
    for eng in d["matrix"]["solver_engines"]:
        rows = {}
        for v in d["solver_variants"]:
            cid = case_id("reproduce" if v == "base" else "solver", d["matrix"]["solver_pdk"], eng, v)
            c = by.get(cid)
            ck = (c or {}).get("check") or {}
            bad = unverified(c)
            nostart = bool((c or {}).get("startup_missing") or (c or {}).get("first_transition_gap_s") is not None)  # first transition not covered or not resolved: observed, but not a comparison input
            noramp = "resetn" in ck and not nostart and not ramp_ok(c)  # a trace at another supply ramp rate: observed, but not a same-rate comparison input
            gap = (c or {}).get("first_transition_gap_s")
            why = ("identity unverified" if bad else "no waveform" if "resetn" not in ck
                   else "trace does not cover the start of the window" if (c or {}).get("startup_missing")
                   else f"sampling gap {gap * 1e6:.4g} us before the first transition" if gap is not None
                   else "supply ramp is not the requested rate" if noramp else None)
            rows[v] = {"case": cid, "measured": "resetn" in ck and not bad and not nostart and not noramp, "identity_problems": bad,
                       "ungraded_reason": why,
                       "raw_release_delay_s": ck.get("release_delay_s"), "startup_missing": nostart, "ramp_ok": bool(ck.get("ramp_ok")),
                       "release_delay_s": None if bad or nostart or noramp or not released(c) or mid_ok_of(c) is False else ck.get("release_delay_s"),
                       "t_release_s": None if bad or nostart or noramp or not released(c) else ck.get("resetn", {}).get("t_release_s"), "physical": solver_physical(ck, c),
                       "coverage_problems": (c or {}).get("coverage_problems") or [],
                       "release_midpoint_confirmed": mid_ok_of(c),
                       "resolved": bool(ck.get("resolution_ok")) and bool(ck.get("ramp_ok")),
                       # tri-state: True = confirmed crossing; False = zero crossings over a fully covered window; None = zero observed, window not covered
                       "released": True if released(c) else (None if (c or {}).get("release_window_unknown") else False),
                       "release_unknown_reason": None if released(c) else (c or {}).get("release_window_unknown"),
                       "n_release": (ck.get("resetn") or {}).get("n_release"), "n_reassert": (ck.get("resetn") or {}).get("n_reassert"),
                       "n_samples": ck.get("n_samples"), "isup_end_a": (ck.get("physical") or {}).get("isup_end_a"),
                       "violations": sorted((ck.get("physical") or {}).get("violations_after_t0") or {}),
                       "runtime_s": (c or {}).get("runtime_s"), "outcome": (c or {}).get("outcome")}
        def has_delay(r):  # a delay supports a range only when its midpoint belongs to the confirmed release; the raw delay stays in the row
            return bool(r["measured"] and r["released"] and r["release_delay_s"] is not None and r["release_midpoint_confirmed"] is not False)
        xs = [r["release_delay_s"] for r in rows.values() if has_delay(r)]
        for r in rows.values():
            r["engine_build_sha256"] = build_sha(by.get(r["case"]))
        shas = [r["engine_build_sha256"] for r in rows.values() if r["measured"]]
        sol[eng] = {"engine_build_sha256": sorted({h for h in shas if h}),
                    "same_build": False if len({h for h in shas if h}) > 1 else None if not shas or not all(shas) else True,  # True = one executable ran every graded variant; False = recorded hashes show the executable changed across variants (even if another is unrecorded); None = not established
                    "delay_engine_build_sha256": sorted({r["engine_build_sha256"] for r in rows.values() if has_delay(r) and r["engine_build_sha256"]}),
                    "delay_n": sum(1 for r in rows.values() if has_delay(r)),
                    "delay_same_build": (lambda ds: False if len({h for h in ds if h}) > 1 else None if not ds or not all(ds) else True)(
                        [r["engine_build_sha256"] for r in rows.values() if has_delay(r)]),  # same question, asked only of the rows that supplied the delay range
                    "variants": rows, "n_graded": sum(1 for r in rows.values() if r["measured"]),
                    "n_no_release": sum(1 for r in rows.values() if r["measured"] and r["released"] is False),
                    "n_release_unknown": sum(1 for r in rows.values() if r["measured"] and r["released"] is None),
                    "n_ungraded": sum(1 for r in rows.values() if not r["measured"]),
                    "n_released": sum(1 for r in rows.values() if r["measured"] and r["released"]),  # confirmed crossings, whether or not a POR_RAW-to-RESETn delay exists
                    "n_with_delay": len(xs), "spread_ms": [min(xs) * 1e3, max(xs) * 1e3] if xs else None,
                    "max_over_min": mult(max(xs), min(xs)) if xs else None}
    out["solver"] = sol
    # Each cell is graded on its OWN measurements (any role), not only the solver-table subset.
    good = []
    for c in cases:
        ck = c.get("check") or {}
        rs = ck.get("resetn") or {}
        if (not c.get("identity_problems") and not c.get("coverage_problems") and ck.get("release_delay_s") is not None and (ck.get("physical") or {}).get("ok") and ck.get("resolution_ok") and ck.get("ramp_ok")
                and rs.get("mid_belongs_to_release") is not False
                and ck.get("transition_verdict") == "PASS"  # a runt pulse or other transition failure keeps its raw midpoint delay for audit but never bounds the physical range
                and rs.get("n_release") == 1 and not rs.get("n_reassert")):
            good.append({"engine": c["engine"], "variant": c["variant"], "role": c["role"], "case": c["id"],
                         "release_delay_s": ck["release_delay_s"], "t_release_s": rs.get("t_release_s")})
    xs = [g["release_delay_s"] for g in good]
    per = {}
    for g in good:
        lo, hi = per.get(g["engine"], (g["release_delay_s"], g["release_delay_s"]))
        per[g["engine"]] = (min(lo, g["release_delay_s"]), max(hi, g["release_delay_s"]))
    out["physical_branch"] = {"runs": good, "n": len(good), "release_delay_s_range": [min(xs), max(xs)] if xs else None,
                              "per_engine_range": per, "spread_rel": rel(max(xs), min(xs)) if xs else None,  # None = undefined (zero minimum with a nonzero maximum)
                              "predecessor_inside": (min(xs) * (1 - tol) <= pred["release_delay_s"] <= max(xs) * (1 + tol)) if xs else None,
                              "successor_inside": (min(xs) * (1 - tol) <= succ["release_delay_s"] <= max(xs) * (1 + tol)) if xs else None,
                              "predecessor_rel_offset": rel(pred["release_delay_s"], sum(xs) / len(xs)) if xs else None,
                              "successor_rel_offset": rel(succ["release_delay_s"], sum(xs) / len(xs)) if xs else None,
                              "predecessor_over_mean": mult(pred["release_delay_s"], sum(xs) / len(xs)) if xs else None,
                              "successor_over_mean": mult(succ["release_delay_s"], sum(xs) / len(xs)) if xs else None}
    # every confirmed release counts, delay or not; only a numeric delay can reproduce a record (within() is False for None)
    every = [{"engine": c["engine"], "variant": c["variant"], "role": c["role"], "case": c["id"], "release_delay_s": c["check"].get("release_delay_s"),
              "release_midpoint_confirmed": mid_ok_of(c),
              "t_release_s": (c["check"].get("resetn") or {}).get("t_release_s"),
              "physical": solver_physical(c["check"], c)} for c in cases
             if c.get("check") and not c.get("identity_problems") and usable(c) and released(c)]
    meas = [c for c in cases if (c.get("check") or {}).get("physical")]
    out["physicality"] = {
        "n_cells": len(cases), "n_measured": len(meas),
        "nonphysical": [c["id"] for c in meas if not c["check"]["physical"]["ok"]],  # a violation observed in the saved vectors
        "physical_unknown": [c["id"] for c in meas if c["check"]["physical"]["ok"] and phys_partial(c)],  # passed on a partial trace
        "physical_unqualified": [c["id"] for c in meas if c["check"]["physical"]["ok"] and not phys_partial(c)
                                 and c["id"] not in {g["case"] for g in good}],
        "physical_qualified": [g["case"] for g in good],
        "partial_coverage": {c["id"]: c["coverage_problems"] for c in meas if c.get("coverage_problems")}}
    out["who_reproduces"] = {name: [e for e in every if e["release_midpoint_confirmed"] is not False and within(e["release_delay_s"], r["release_delay_s"], tol)]
                             for name, r in (("predecessor", pred), ("successor", succ))}
    out["who_reproduces"]["n_released_runs"] = len(every)
    out["solver_ratio_ng47_over_ng46"] = {
        v: mult(sol["ng47"]["variants"][v]["release_delay_s"], sol["ng46"]["variants"][v]["release_delay_s"])
        for v in d["solver_variants"]}
    a, b = by.get(case_id("reproduce", "new", DIVERGENCE_ENGINES[0], "base")), by.get(case_id("reproduce", "new", DIVERGENCE_ENGINES[1], "base"))
    if wave(a) and wave(b):  # wave() is None for an identity-unverified cell, so no divergence is claimed from one
        out["engine_divergence"] = {"cases": [a["id"], b["id"]], "labels": list(DIVERGENCE_ENGINES), "pdk": "new",
                                    "time_grid": waveform_identity(wave(a), wave(b)),
                                    "first_node_divergence": first_divergence(wave(a), wave(b), *DIVERGENCE_ENGINES),
                                    "end_state": {k: {DIVERGENCE_ENGINES[0]: a["end_state"].get(k), DIVERGENCE_ENGINES[1]: b["end_state"].get(k)} for k in END_NODES}}
    else:
        out["engine_divergence"] = None
    for c in cases:
        c.pop("_wave", None)
    return out


def attribute(man: dict, cmp: dict) -> tuple[str, str]:
    d = block(man)
    tol = cmp["reproduce_rel_tol"]
    rep = cmp["reproduce"]
    bad = {r["case"]: r["identity_problems"] for r in rep.values() if r.get("identity_problems")}
    if bad:
        return "unresolved", ("observed identity does not match the submitted case for " + "; ".join(f"{k} ({', '.join(v)})" for k, v in bad.items())
                              + ": the comparison(s) using these cells (pin effect under that engine, engine effect under that pin, reproduction of each record) "
                              "are unestablished until the cell is re-run under the identity it names")
    missing = [r["case"] for r in rep.values() if not r["measured"]]
    if missing:
        return "unresolved", (f"reproduction cell(s) {', '.join(missing)} returned no graded release_delay_s (no waveform, no RESETn release, or a trace that does not cover the start of the window), so the "
                              f"{'/'.join(d['engines'])} x {'/'.join(d['pdks'])} comparison is incomplete: the exact missing comparison is each named cell against both records")
    unk = {k: r["release_unknown_reason"] for k, r in rep.items() if r.get("release_unknown_reason")}
    if unk:
        return "unresolved", ("release status unknown for " + "; ".join(f"{k} ({v})" for k, v in unk.items())
                              + ": whether RESETn released in the under-sampled interval is not established, so these cells neither reproduce nor rule out either record")
    norel = {k: r["case"] for k, r in rep.items() if r["measured"] and r["release_delay_s"] is None and r.get("release_midpoint_confirmed") is not False}
    if norel:  # a covered trace whose RESETn never confirmed a release has no delay: the comparison is undefined, not a measured disagreement
        return "unresolved", ("no confirmed RESETn release, hence no release_delay_s, for " + ", ".join(f"{k} ({v})" for k, v in norel.items())
                              + ": the pin and record comparisons that need these cells are undefined (not measured disagreements)")
    stray = {k: r["case"] for k, r in rep.items() if r.get("release_midpoint_confirmed") is False}
    if stray:  # the raw delays and numerical matches stay in the record; they just cannot carry a causal attribution
        return "unresolved", ("the RESETn midpoint behind release_delay_s does not belong to the confirmed release for " + ", ".join(f"{k} ({v})" for k, v in stray.items())
                              + " (an earlier runt pulse crossed the midpoint and returned low; the release was a later pulse), so these delays neither reproduce nor rule out either record")
    mixed = [e for e, r in cmp["pdk_effect"].items() if r.get("same_build") is not True]
    if mixed:  # a pin-vs-pin ratio only isolates the pin when one executable ran both; a confirmed change needs two different observed hashes
        def hs(e):
            return "/".join(str(h)[:12] if h else "unrecorded" for h in cmp["pdk_effect"][e]["engine_build_sha256"])
        changed = [e for e in mixed if cmp["pdk_effect"][e].get("same_build") is False]
        unknown = [e for e in mixed if e not in changed]
        parts = []
        if changed:
            parts.append("under " + ", ".join(f"ngspice {e[2:]}" for e in changed) + " the old-pin and new-pin cells ran different ngspice executables (recorded binary hashes "
                         + "; ".join(f"{e[2:]}: {hs(e)}" for e in changed) + "), so the pin ratio changes pin and executable together")
        if unknown:
            parts.append("under " + ", ".join(f"ngspice {e[2:]}" for e in unknown) + " the executable identity is unrecorded for at least one of the old-pin and new-pin cells (recorded binary hashes "
                         + "; ".join(f"{e[2:]}: {hs(e)}" for e in unknown) + "), so only the pin change is established and whether the executable also changed is not")
        return "unresolved", ("mixed-build comparison: " + "; ".join(parts) + "; the pin ratio supports neither a pin-only nor an engine-only statement; "
                              "a same-build pair (or a documented control establishing equivalence for the point) is needed")
    pdk_ok = all(r["rel_new_over_old"] is not None and r["rel_new_over_old"] <= tol for r in cmp["pdk_effect"].values())
    pred_ok = all(r["matches_predecessor"] for k, r in rep.items() if k.endswith("__ng46"))
    succ_ok = all(r["matches_successor"] for k, r in rep.items() if k.endswith("__ng47"))
    if pdk_ok and pred_ok and succ_ok:
        pe = ", ".join(f"ngspice {e[2:]}: new-vs-old relative difference {und(r['rel_new_over_old'], '.3g')}" for e, r in cmp["pdk_effect"].items())
        ee = ", ".join(f"pin {p}: ng47/ng46 {und(r['ratio_ng47_over_ng46'], '.9f')}" for p, r in cmp["engine_effect"].items())
        return "runner_toolchain", (f"under each engine the old and new pin agree on release_delay_s within {tol:g} ({pe}); the archived base-setting ng46 "
                                    f"reproduction cells reproduce the predecessor record and the archived base-setting ng47 reproduction cells the successor within {tol:g} "
                                    f"(solver-variant cells keep their own measured outcomes, see the branch section); the excursion "
                                    f"follows the ngspice major and crosses the band on that axis alone ({ee})")
    old_pred = all(r["matches_predecessor"] for k, r in rep.items() if k.startswith("old__"))
    new_succ = all(r["matches_successor"] for k, r in rep.items() if k.startswith("new__"))
    if (not pdk_ok) and old_pred and new_succ:
        return "pdk_pin", "the old-pin cells reproduce the predecessor and the new-pin cells the successor under each engine, while the pins disagree beyond tolerance"
    bits = []
    if not pdk_ok:
        bits.append("the pins disagree beyond tolerance under at least one engine: " + ", ".join(f"ngspice {e[2:]} new-vs-old relative difference {und(r['rel_new_over_old'], '.3g')}" for e, r in cmp["pdk_effect"].items()))
    if not pred_ok:
        bits.append("ng46 cell(s) do not reproduce the predecessor within tolerance: " + ", ".join(f"{r['case']} (x{und(r['ratio_over_predecessor'], '.9f')})" for k, r in rep.items() if k.endswith("__ng46") and not r["matches_predecessor"]))
    if not succ_ok:
        bits.append("ng47 cell(s) do not reproduce the successor within tolerance: " + ", ".join(f"{r['case']} (x{und(r['ratio_over_successor'], '.9f')})" for k, r in rep.items() if k.endswith("__ng47") and not r["matches_successor"]))
    return "unresolved", "; ".join(bits) or "the cells follow neither the engine nor the pin"


def branch_statement(man: dict, cmp: dict) -> tuple[str, list[str]]:
    pb = cmp["physical_branch"]
    lines = []
    pc = cmp["physicality"].get("partial_coverage") or {}
    if pc:
        lines.append("partial waveform coverage (measurements kept, but excluded from physical-branch qualification and waveform comparison): "
                     + "; ".join(f"{k} ({', '.join(v)})" for k, v in sorted(pc.items())))
    for eng, s in cmp["solver"].items():
        nphys = sum(1 for r in s["variants"].values() if r["measured"] and r["physical"] is True and r["resolved"])
        nunk = sum(1 for r in s["variants"].values() if r["measured"] and r["physical"] is None)
        bits = [f"{s['n_graded']} of {len(s['variants'])} graded"]
        if s["n_no_release"]:
            bits.append(f"{s['n_no_release']} graded run(s) with no RESETn release in the fully covered window")
        if s.get("n_release_unknown"):
            bits.append(f"{s['n_release_unknown']} graded run(s) with no RESETn release observed but release status unknown (window not fully covered: "
                        + "; ".join(sorted({r['release_unknown_reason'] for r in s['variants'].values() if r['measured'] and r['released'] is None and r.get('release_unknown_reason')})) + ")")
        if s["n_ungraded"]:
            # archived rows carry no reason and keep the original wording
            why = sorted({"no waveform returned" if r.get("ungraded_reason") in (None, "no waveform") else r["ungraded_reason"]
                          for r in s["variants"].values() if not r["measured"]})
            bits.append(f"{s['n_ungraded']} ungraded ({'; '.join(why)})")
        bits.append(f"{nphys} physical+resolved run(s)")
        if nunk:
            bits.append(f"{nunk} run(s) of unknown physicality (partial coverage)")
        if s["spread_ms"]:
            bits.append(f"release_delay_s spans {s['spread_ms'][0]:.4g}-{s['spread_ms'][1]:.4g} ms over the {s.get('n_with_delay', s['n_released'])} released run(s){' with a delay' if s.get('n_with_delay', s['n_released']) != s['n_released'] else ''} (max/min x{und(s['max_over_min'], '.4f')})"
                        + range_build_note(s))
        lines.append(f"under ngspice {eng[2:]}: " + ", ".join(bits))
    if pb["n"] == 0:
        ph = cmp["physicality"]
        unk = ph.get("physical_unknown") or []
        if ph["physical_unqualified"] or unk:
            parts = []
            if ph["physical_unqualified"]:
                parts.append(f"{len(ph['physical_unqualified'])} cell(s) measured physical but did not qualify (" + ", ".join(ph["physical_unqualified"]) + ")")
            if unk:
                parts.append(f"{len(unk)} cell(s) are of unknown physicality because the saved trace is partial (" + ", ".join(unk) + ")")
            head = (f"No run in this matrix qualifies for the physical-branch range (physical + resolved + single release), so the point's "
                    f"physical-branch release delay is not established. This is a limit of the evidence, not a finding that every cell is nonphysical: "
                    + "; ".join(parts) + f"; {len(ph['nonphysical'])} of {ph['n_measured']} measured cell(s) show an observed physicality violation (issue #86).")
        else:
            head = (f"No physical+resolved single-release run exists anywhere in this matrix: the point's physical-branch release delay is not "
                    f"established, and all {ph['n_measured']} measured cell(s) are nonphysical-branch (issue #86).")
        return "no physical-branch run", [head, *lines]
    inside = f"the committed predecessor value is {'inside' if pb['predecessor_inside'] else 'OUTSIDE'} and the successor value {'inside' if pb['successor_inside'] else 'OUTSIDE'} that range"
    per = "; ".join(f"ngspice {e[2:]} {v[0] * 1e3:.4g}-{v[1] * 1e3:.4g} ms" for e, v in pb["per_engine_range"].items())
    mean = ""
    if pb["n"]:
        m = sum(g["release_delay_s"] for g in pb["runs"]) / pb["n"] * 1e3
        mean = (f"; against their mean {m:.4g} ms the predecessor value stands at x{und(pb['predecessor_over_mean'], '.4f')} "
                f"and the successor value at x{und(pb['successor_over_mean'], '.4f')}")
    wr = cmp["who_reproduces"]
    who = (f"of the {wr['n_released_runs']} released run(s) in this matrix, the successor record's value is reproduced (within {cmp['reproduce_rel_tol']:g}) by {len(wr['successor'])}: "
           + ", ".join(f"{e['engine']}/{e['variant']} ({e['role']})" for e in wr["successor"]) + f"; the predecessor record's by {len(wr['predecessor'])}: "
           + ", ".join(f"{e['engine']}/{e['variant']} ({e['role']})" for e in wr["predecessor"]))
    return f"{pb['n']} physical-branch run(s)", [
        f"{pb['n']} physical+resolved single-release run(s) at the exact rate: "
        + ", ".join(f"ngspice {g['engine'][2:]} {g['variant']} {g['release_delay_s'] * 1e3:.4f} ms ({g['role']})" for g in pb["runs"])
        + f"; release_delay_s range {pb['release_delay_s_range'][0] * 1e3:.4g}-{pb['release_delay_s_range'][1] * 1e3:.4g} ms (spread {und(None if pb['spread_rel'] is None else pb['spread_rel'] * 100, '.3g', '%')}; per engine: {per}); {inside}{mean}",
        who, *lines]


# --------------------------------------------------------------------------
# record
# --------------------------------------------------------------------------


def ms(x, spec=".6g"):
    return "-" if x is None else format(x * 1e3, spec)


def us(x, spec=".4g"):
    return "-" if x is None else format(x * 1e6, spec)


def pct(x, spec=".3g"):
    """A relative difference |a-b|/|b| shown as a percentage (never as a multiplier)."""
    return "-" if x is None else f"{format(x * 100, spec)}%"


def xr(x, spec=".6f"):
    return "-" if x is None else f"x{format(x, spec)}"


def short(x):
    return "-" if not x else f"`{x[:12]}`"


def executed_runner_pdk(p):
    """A runner_pdk() result as executed-PDK evidence: a stamp scoped to the worker image is dropped (it stays on the case as provenance)."""
    if p is None or p.get("stamp_scope") in (None, "executed"):
        return p
    return {k: v for k, v in p.items() if k not in ("stamp_text", "stamp_sha256")}


def pdk_shown(r) -> str:
    """The PDK a case ran on: the fleet worker's executed stamp for a fleet case, klt's resolved version otherwise."""
    w = r.get("worker_observed")
    if w is not None:
        if w.get("pdk_stamp_scope") not in (None, "executed"):
            return f"executed PDK not identified (worker {w.get('pdk_stamp_scope')} stamp: {w.get('pdk_stamp_text') or 'not reported'})"
        return f"worker: {w.get('pdk_stamp_text') or 'not reported'}"
    return str((r.get("pdk_observed") or {}).get("version"))


def case_loaded(c: dict) -> bool:
    """True only when a klt report was actually read for the case: the one evidence of execution.

    A missing report alone establishes neither an execution nor its backend (a batch timeout or a lost member leaves exactly
    that).  A record written before the `report_loaded` flag: a recorded klt status meant a report was read.
    """
    v = c.get("report_loaded")
    return bool(v) if v is not None else c.get("klt_status") is not None


def usable_grade(c: dict) -> bool:
    """True when the case carries a checker grade computed from a waveform.  The checker's error-only response (`verdict` ERROR, no
    `resetn` section: waveform lacks nodes, too few samples, bad time axis) is a diagnostic, not a grade; a valid failing grade still has
    its sections and counts.  The claim count and the per-case table both use this one criterion."""
    ck = (c or {}).get("check")
    return bool(ck) and "resetn" in ck


def case_executed(c: dict) -> bool:
    """True only when a report was read AND it carried a corner entry: evidence a corner executed.

    Three separate facts: a report was returned (`case_loaded`), a corner executed (this), a release delay was measured
    (the graded comparison).  A record written before `corner_read` falls back to the report-read fact.
    """
    v = c.get("corner_read")
    return case_loaded(c) and (bool(v) if v is not None else True)


def run_facts(cases: list[dict]) -> dict:
    """What was declared, attempted and confirmed, counted from the recorded cases (never from a declared constant).

    declared skips (`NOT RUN`) are cases never submitted; `ran` is the attempted submissions (declared minus skips);
    `confirmed` are the attempted cases whose report was read; `unconfirmed` are attempted cases with no report, whose
    execution and backend are not established.  Backends, fleet jobs and executed combinations come from `confirmed` only.
    """
    not_run = [c["id"] for c in cases if str(c.get("outcome") or "").startswith("NOT RUN")]
    ran = [c for c in cases if c["id"] not in not_run]
    confirmed = [c for c in ran if case_loaded(c)]
    unknown_sub = [c["id"] for c in ran if (c.get("submission") or {}).get("state") == "unknown"]
    submitted = [c for c in ran if c["id"] not in unknown_sub]  # a submission klt cannot establish is attempted, not submitted
    unconfirmed = [c["id"] for c in submitted if not case_loaded(c)]  # submitted, no report; unknown-submission cases are counted apart
    executed = [c for c in confirmed if case_executed(c)]
    no_corner = [c["id"] for c in confirmed if not case_executed(c)]
    by = {}
    for c in executed:  # the backend a case ran on is established only by a corner entry, not by a returned report alone
        by.setdefault((c.get("pdk_observed") or {}).get("backend") or "not observed", []).append(c["id"])
    fleet = [c for c in confirmed if (c.get("fleet") or {}).get("job_id")]  # a job id stays as evidence that a report returned
    jobs = sorted({c["fleet"]["job_id"] for c in fleet})
    pinned = [c["id"] for c in submitted if c.get("submitted_models_pdk_version")]
    wos = [c["worker_observed"] for c in executed if c.get("worker_observed") is not None]  # executed cases only: a refused unit's stamp is no executed PDK
    refused = [{"id": c["id"], "stamp": (c.get("worker_observed") or {}).get("pdk_stamp_text"), "codes": [g.get("code") for g in c.get("diagnostics") or []]}
               for c in confirmed if not case_executed(c) and c.get("worker_observed") is not None]  # kept on the receipt, outside the executed aggregates
    stamps = sorted({w.get("pdk_stamp_text") or "not reported" for w in wos if w.get("pdk_stamp_scope") in (None, "executed")})
    image_stamps = sorted({w.get("pdk_stamp_text") or "not reported" for w in wos if w.get("pdk_stamp_scope") not in (None, "executed")})
    return {"declared": len(cases), "ran": len(ran), "submitted": len(submitted), "confirmed": [c["id"] for c in confirmed], "unconfirmed": unconfirmed, "not_run": not_run,
            "submission_unknown": unknown_sub,
            "executed": [c["id"] for c in executed], "no_corner": no_corner,
            "by_backend": {k: len(v) for k, v in sorted(by.items())},
            "jobs": jobs, "n_fleet": len(by.get("batch", [])), "pinned_requests": pinned, "worker_stamps": stamps, "worker_image_stamps": image_stamps, "refused_units": refused}


def observed_backend(cases: list[dict]) -> str:
    """The backend(s) the executed cases report they ran on, sorted and `+`-joined; `not established` when no case has corner evidence.

    The manifest's configured default (`run_meta.backend_default`) is only what a local cell was asked to use, never evidence of
    where any case ran.
    """
    got = sorted({(c.get("pdk_observed") or {}).get("backend") or "not observed" for c in cases if case_executed(c)})
    return "+".join(got) if got else "not established"


def backends_phrase(f: dict) -> str:
    parts = [f"{n} on backend `{k}`" for k, n in f["by_backend"].items()]
    if f["unconfirmed"]:
        parts.append(f"{len(f['unconfirmed'])} with no report read, so neither execution nor backend is established")
    if f["no_corner"]:
        parts.append(f"{len(f['no_corner'])} returned a report with no corner, so neither execution nor backend is established")
    unk = f["submission_unknown"]
    sub = f"{f['submitted']} of {f['declared']} declared case(s) were submitted ({', '.join(parts) or 'none'})"
    if unk:
        sub += f"; {len(unk)} more have an unestablished submission status ({', '.join(unk)})"
    return f"{sub}; {len(f['not_run'])} declared case(s) were NOT RUN"


def nr_reason(cases: list[dict], ids: list[str]) -> str:
    """Why the NOT RUN cases were not run, grouped from each case's own outcome (set refusal, per-member klt refusal, fleet supply gap)."""
    by = {c["id"]: str(c.get("outcome") or "") for c in cases}
    whole = [i for i in ids if "refused the whole set" in by.get(i, "")]
    member = [i for i in ids if i not in whole and "klt ended this member as an error" in by.get(i, "")]
    local = [i for i in ids if i not in whole and i not in member and "the local klt client refused" in by.get(i, "")]
    gap = [i for i in ids if i not in whole and i not in member and i not in local]
    groups = [g for g in (gap, local, member, whole) if g]
    sole = len(groups) == 1  # one reason for every id: the caller already lists them, so do not print them a second time

    def tail(g):
        return "" if sole else f" ({len(g)}: {', '.join(g)})"
    parts = []
    if gap:
        parts.append("the fleet cannot supply their PDK pin and/or engine" + tail(gap))
    if local:
        codes = sorted({c for i in local for c in LOCAL_REFUSAL_CODES if c in by[i]}) or ["code not recorded"]
        parts.append(f"the local klt client refused each request before any simulator ran, e.g. {', '.join(codes)}" + tail(local))
    if member:
        codes = sorted({m.group(1) for i in member for m in [re.search(r"before assigning a job id \(([^)]*)\)", by[i])] if m}) or ["code not recorded"]
        parts.append(f"klt refused each member before a job id was assigned, e.g. {', '.join(codes)}" + tail(member))
    if whole:
        parts.append("klt refused the batch set before submitting anything" + ("" if not sole else " (each case's outcome carries klt's reason)") + tail(whole))
    return "; ".join(parts) if parts else "no reason recorded"


def identity_flagged(c: dict, what: str) -> bool:
    """Whether grading found the case's observed `what` ("pdk version" / "engine version") missing or different from the one requested."""
    return any(str(p).startswith(what) for p in c.get("identity_problems") or [])


def identity_contradicted(c: dict, what: str) -> bool:
    """Whether the case's observed `what` was seen AND differs from the requested one (a missing observation is not a contradiction)."""
    return any(str(p).startswith(f"{what}: observed") for p in c.get("identity_problems") or [])


def observed_identity(c: dict) -> tuple:
    """(PDK revision, engine version) the case's own evidence reports: the worker's for a fleet job, the report's otherwise.  None = not reported."""
    wo = c.get("worker_observed")
    if wo is not None:
        pdk, eng = wo.get("pdk_commit"), wo.get("engine_version")
        if wo.get("pdk_stamp_scope") not in (None, "executed"):
            pdk = None  # a stamp that describes the worker image (not the models that ran) does not identify the executed PDK
    else:
        pdk, eng = (c.get("pdk_observed") or {}).get("version"), (c.get("engine_observed") or {}).get("version")
    return pdk, (str(eng).replace("ngspice-", "") if eng else None)


def observed_combo(c: dict) -> str:
    """The pin/engine combination a case is credited with: the requested label while the observation agrees, else what was observed
    (named as such, `NOT OBSERVED` when the evidence is missing) beside the label that was requested."""
    pdk, eng = observed_identity(c)
    scope_bad = any(str(x).startswith("worker pdk stamp scope") for x in c.get("identity_problems") or [])
    if scope_bad and not pdk:
        p = f"pdk NOT IDENTIFIED (worker stamp does not describe the executed PDK; requested {c['pdk']})"
    else:
        p = c["pdk"] if not identity_flagged(c, "pdk version") and pdk else f"pdk {str(pdk)[:20] if pdk else 'NOT OBSERVED'} (requested {c['pdk']})"
    e = c["engine"] if not identity_flagged(c, "engine version") and eng else f"ngspice-{eng or 'NOT OBSERVED'} (requested {c['engine']})"
    return f"{p}/{e}"


def observed_pair(c: dict, declared: dict) -> tuple | None:
    """(declared PDK pin label, declared engine major) the case's own evidence reports, or None when either half is not
    reported or is not one of the declared values.  The requested label is never consulted."""
    pdk, eng = observed_identity(c)
    rev = re.search(r"[0-9a-f]{7,40}", str(pdk or "").lower())
    labels = [k for k, v in declared["pdks"].items() if rev and v["open_pdks_commit"].lower().startswith(rev.group(0))]
    majors = {v["engine_version"] for v in declared["engines"].values()}
    return (labels[0], str(eng)) if len(labels) == 1 and eng is not None and str(eng) in majors else None


def fill_claim(text: str, cases: list[dict], cmp: dict | None = None) -> str:
    """The manifest claim/disclosure with its run-description placeholders filled from the recorded cases.

    Counts three things apart: submitted, executed (a report with a corner entry) and, when the graded comparison is given,
    measured (a release delay read off a reproduction cell).
    """
    f = run_facts(cases)
    declared = block(sim_common.load_manifest(MANIFEST))
    combos, unidentified, mismatched = {}, [], []
    for c in cases:
        if c["id"] not in f["executed"]:
            continue
        pair = observed_pair(c, declared)
        if pair is None:
            unidentified.append(c)
        else:
            combos.setdefault(f"{pair[0]}/ng{pair[1]}", []).append(c["id"])
        if identity_contradicted(c, "pdk version") or identity_contradicted(c, "engine version"):
            mismatched.append(c)  # only an observed contradiction; an unobserved identity is reported as unidentified, not as a mismatch
    executed = (f"{len(combos)} of the declared pin/engine combination(s) executed: "
                + ", ".join(f"{k} ({len(v)} case(s))" for k, v in sorted(combos.items())) if combos else "no pin/engine combination executed")
    executed += " [pairs counted from each case's observed PDK revision and engine major, not its requested label]" if combos else ""
    if unidentified:
        executed += f"; {len(unidentified)} executed case(s) have no identifiable declared pin/engine pair and credit no combination ({', '.join(sorted(observed_combo(c) for c in unidentified))})"
    if mismatched:
        executed += (f"; {len(mismatched)} executed case(s) did not run what they requested ("
                     + ", ".join(sorted(f"{c['id']}: {observed_combo(c)}" for c in mismatched)) + ")")
    if f["unconfirmed"]:
        executed += f" ({len(f['unconfirmed'])} submitted case(s) returned no report and are not counted as executed)"
    if f["submission_unknown"]:
        executed += f" ({len(f['submission_unknown'])} case(s) with an unestablished submission are not counted as executed)"
    if f["no_corner"]:
        executed += f" ({len(f['no_corner'])} submitted case(s) returned a report with no corner and are not counted as executed)"
    if cmp is not None:
        m = [r for r in cmp["reproduce"].values() if r.get("delay_measured", r["measured"] and r["release_delay_s"] is not None)]
        executed += f"; {len(m)} of {len(cmp['reproduce'])} reproduction cell(s) gave a measured release delay"
    unexec = len(f["unconfirmed"]) + len(f["no_corner"])
    scope = (f"counted as executed here ({len(f['executed'])} of the {f['submitted']} submitted case(s); the {len(f['not_run'])} listed NOT RUN"
             + (f" and the {unexec} submitted without corner evidence" if unexec else "")
             + (f" and the {len(f['submission_unknown'])} with an unestablished submission" if f["submission_unknown"] else "") + " are not counted)")
    ex = [c for c in cases if c["id"] in f["executed"]]
    graded = [c for c in ex if usable_grade(c)]  # execution and grading differ: a run can return no gradeable waveform (error, too large, unreadable)
    ungraded = [c["id"] for c in ex if not usable_grade(c)]
    graded_scope = (f"{len(graded)} of the {len(ex)} executed cell(s) have a usable waveform grade"
                    + (f"; {len(ungraded)} executed without one ({', '.join(ungraded)}) and are counted as executed but not graded" if ungraded else ""))
    return (text.replace("{run_backends}", backends_phrase(f)).replace("{executed_combos}", executed).replace("{rerun_scope}", scope)
            .replace("{graded_scope}", graded_scope))


def pdk_line(rec) -> str:
    f = run_facts(rec["cases"])
    pins = "; ".join(f"`{k}` = open_pdks `{v['open_pdks_commit']}` ({v['role']})" for k, v in sorted(rec["pdks_declared"].items()))
    resolved = sorted((rec.get("run_meta", {}).get("identities") or {}).get("pdks") or {})
    return (f"- **PDK**: two pins declared: {pins}; sim/pdk.json resolves to `{rec['pdk']['installed_commit']}` (matches pin: {rec['pdk']['matches_pin']}). "
            f"Of the {f['submitted']} submitted request(s), {len(f['pinned_requests'])} pin `models.pdk_version` and {len(resolved)} PDK root(s) were resolved at submit"
            + ("" if not f["n_fleet"] else f"; the {f['n_fleet']} fleet case(s) are graded on the worker's executed PDK stamp ({'; '.join(f'`{x}`' for x in f['worker_stamps']) or 'none reported'}), not on a client-resolved pin"
                                          + (f"; worker-image stamp(s) {'; '.join(f'`{x}`' for x in f['worker_image_stamps'])} are provenance only and identify no executed PDK" if f["worker_image_stamps"] else ""))
            + "; the model-library hash is scoped per case (client = klt's observation on the submitting host, worker = `environment.remote.runner_models_lib_sha256`)")


def absent_derived(rec) -> list[str]:
    f = run_facts(rec["cases"])
    out = []
    if f["not_run"]:
        graded = (rec.get("comparison") or {}).get("reproduce") or {}
        cells = (("reproduce__old__ng46__base", "old__ng46"), ("reproduce__new__ng47__base", "new__ng47"))

        def cell_state(i, k):  # graded comparison first: a returned report is not a measured release delay
            if i in f["not_run"] or i in f["unconfirmed"] or i in f["submission_unknown"]:
                return "has no measurement"
            if k in graded:
                return "was measured" if graded[k].get("delay_measured", graded[k]["measured"]) else "has no measured release delay (no report, no corner, no release, or unverified identity)"
            return "was measured" if i in f["executed"] else "has no measurement"
        out.append(f"{len(f['not_run'])} declared case(s) were NOT RUN in this record ({', '.join(f['not_run'])}): {nr_reason(rec['cases'], f['not_run'])}, "
                   "so every comparison that needs them (pin effect under an engine, engine effect under a pin) is not established here. "
                   "Reproduction of the predecessor record and of the successor record rests on separate base cells: "
                   + "; ".join(f"`{i}` {cell_state(i, k)}" for i, k in cells) + ".")
    if f["unconfirmed"]:
        out.append(f"{len(f['unconfirmed'])} submitted case(s) returned no report ({', '.join(f['unconfirmed'])}): a missing report establishes neither an execution nor its backend, "
                   "so they are counted as attempted, not executed, and are excluded from attribution.")
    if f["submission_unknown"]:
        out.append(f"{len(f['submission_unknown'])} case(s) have an unestablished submission status ({', '.join(f['submission_unknown'])}): klt recorded no job id and no final outcome, "
                   "so they are counted as attempted, not submitted or executed, and are excluded from attribution.")
    if f["no_corner"]:
        out.append(f"{len(f['no_corner'])} submitted case(s) returned a report with no corner ({', '.join(f['no_corner'])}): a returned report is not evidence a corner executed, "
                   "so they are counted as returned, not executed, and are excluded from attribution.")
    bad = [c["id"] for c in rec["cases"] if c.get("identity_problems")]
    if bad:
        out.append(f"{len(bad)} submitted case(s) carry unverified observed identity and are excluded from attribution: {', '.join(bad)}.")
    return out


def hash_cell(r, key) -> str:
    """Model-library hash cell: client and worker scopes shown separately for a fleet case."""
    po, w = r.get("pdk_observed") or {}, r.get("worker_observed")
    if w is None:
        return short(po.get(key))
    return f"client {short(po.get(key))} / worker {short(w.get('models_lib_sha256'))} ({w.get('models_lib_comparison') or 'no comparison'})"


def backend_summary(rec) -> str:
    """The backend sentence, derived from what each recorded case reports it ran on (never a constant)."""
    cases = rec["cases"]
    f = run_facts(cases)
    nr = f["not_run"] if rec.get("derived_provenance") else []
    unc = (f["unconfirmed"] + f["submission_unknown"]) if rec.get("derived_provenance") else []
    nc = f["no_corner"] if rec.get("derived_provenance") else []
    cases = [c for c in cases if c["id"] not in nr and c["id"] not in unc and c["id"] not in nc]  # NOT RUN, no report, or no corner: ran on no established backend
    if not cases:
        return (f"backend not established: no case has a returned report with a corner ({len(unc)} submitted or attempted without a report, {len(nc)} returned no corner, {len(nr)} declared NOT RUN); "
                "a missing report or an empty corner list does not show where, or whether, a case ran")
    if all("worker_observed" not in c for c in cases):  # a record written before fleet cells existed: every case ran locally, as it always said
        return (f"backend local (one single-corner `klt sim --backend local` per case, {rec['run_meta']['jobs']} at a time; "
                "engine via `$KLT_NGSPICE_BINARY`, PDK root via `--pdk-root`); no fleet worker ran any case")
    by = {}
    for c in cases:
        b = (c.get("pdk_observed") or {}).get("backend") or "not observed"
        by.setdefault(b, []).append(c)
    parts = [f"{len(v)} case(s) ran on backend `{k}`" for k, v in sorted(by.items())]
    jobs = sorted({(c.get("fleet") or {}).get("job_id") for c in by.get("batch", []) if (c.get("fleet") or {}).get("job_id")})
    out = "backend per recorded case: " + "; ".join(parts)
    if by.get("local"):
        out += f" (each one single-corner `klt sim --backend local`, {rec['run_meta']['jobs']} at a time; engine via `$KLT_NGSPICE_BINARY`, PDK root via `--pdk-root`)"
    if by.get("batch"):
        out += (f"; {len(jobs)} fleet job id(s) recorded for the {len(by['batch'])} fleet case(s): " + (", ".join(f"`{j}`" for j in jobs) or "none")
                + "; fleet cases are graded on the worker's own executed PDK stamp and simulator banner, not the client's resolved PDK")
    else:
        out += "; no fleet worker ran any case"
    if nr:
        out += f"; {len(nr)} declared case(s) NOT RUN"
    if unc:
        out += f"; {len(unc)} case(s) submitted or attempted returned no report, so their backend is not established ({', '.join(unc)})"
    if nc:
        out += f"; {len(nc)} submitted case(s) returned a report with no corner, so their backend is not established ({', '.join(nc)})"
    return out


def render_md(rec):
    cmp = rec["comparison"]
    cr_, rep, band = cmp["cross_record"], cmp["reproduce"], cmp["band"]
    engines = rec["tools"]["engines"]
    pin_note = (f" ({len(run_facts(rec['cases'])['pinned_requests'])} of {run_facts(rec['cases'])['submitted']} submitted requests pin `models.pdk_version`)"
                if rec.get("derived_provenance") else " and `models.pdk_version` pinned")
    snap_where = (rec["links"]["netlist_snapshots"].split("sim/supply-ramp-top/")[-1] if rec.get("derived_provenance")
                  else f"netlist-snapshots/{rec['record_id']}/")
    L = [f"# Record {rec['record_id']}", "",
         f"- **Record ID**: {rec['record_id']}",
         f"- **Experiment**: `supply-ramp-top` -- release-delay excursion diagnosis (issue #710); compares predecessor record `{rec['cites']['predecessor']}` with successor record `{rec['cites']['successor']}`",
         "- **Claim**: " + rec["claim"],
         *([f"- **Corrects**: {rec['supersedes']} (its run provenance text; the measurements are unchanged)"] if rec.get("correction") else []),
         f"- **Netlist provenance**: archived netlist snapshot `{rec['frozen']['deck']}` -- the frozen `as-drawn_r500000` deck both cited records submitted (identical Git blob `{rec['frozen']['deck_git_blob']}` in both records' snapshots, verified against HEAD: {rec['frozen']['blob_verified']}); base cases submit it byte-for-byte (sha256 `{rec['frozen']['deck_sha256'][:16]}`), solver cases append only the disclosed `.options` card; the request is the archived `{Path(rec['frozen']['request']).name}` with the PVT axes narrowed to the one point{pin_note}; decks and requests under `{snap_where}`",
         f"- **Point**: {rec['point']['id']} at {rec['point']['rate_v_per_s']:g} V/s (analysis window, measurement cards and solver settings as archived)",
         pdk_line(rec) if rec.get("derived_provenance") else
         ("- **PDK**: two pins crossed, each verified by `klt pdk find` before any run and pinned in every request: "
          + "; ".join(f"`{k}` = open_pdks `{v['open_pdks_commit']}` ({v['role']})" for k, v in sorted(rec["pdks_declared"].items()))
          + f"; sim/pdk.json resolves to `{rec['pdk']['installed_commit']}` (matches pin: {rec['pdk']['matches_pin']}); per-case `models_lib_sha256` is klt's own observation"),
         "- **Engines**: " + "; ".join(f"`{k}` = ngspice-{v['version']} (binary sha256 {short(v['binary_sha256'])}, "
         + ((f"{v['distinct_builds_observed']} build(s) observed in " if "cases_without_binary_sha256" in v else "one build observed in ") + f"{len(v['observed_in'])} case(s)")
         + (f"; binary hash NOT observed in {', '.join(v['cases_without_binary_sha256'])}" if v.get("cases_without_binary_sha256") else "") + ")" for k, v in sorted(engines.items()))
         + f"; klt client `{rec['tools']['klt_client']}` for every case; {backend_summary(rec)}",
         f"- **Repo state**: `{rec['git']['sha']}` on `{rec['git']['branch']}` ({'DIRTY' if rec['git']['dirty'] else 'clean working tree'}); run id `{rec['run_id']}`",
         "- **Statistical convention**: N/A (diagnostic cases, not a distribution claim)",
         "- **Status**: EXPLORATORY. No ratified ramp envelope exists (DR-003 Sec8); nothing here is a spec claim, the [0.8, 1.25] band is retained, no gf180 numeric limit is used, `spec/` and circuit geometry are untouched, and no other point is re-graded.", "",
         "## The excursion, from the two committed records", "",
         "| quantity | predecessor | successor | successor / predecessor |", "|---|---:|---:|---:|",
         f"| `release_delay_s` (s, full precision; the graded quantity) | {cr_['predecessor_release_delay_s']!r} | {cr_['successor_release_delay_s']!r} | {'undefined' if cr_['ratio_successor_over_predecessor'] is None else repr(cr_['ratio_successor_over_predecessor'])} |",
         f"| `resetn.t_release_s` (s, reported separately) | {cr_['predecessor_t_release_s']!r} | {cr_['successor_t_release_s']!r} | {'undefined' if cr_['ratio_t_release'] is None else repr(cr_['ratio_t_release'])} |",
         f"| physical (ramp_checker) | {rec['records']['predecessor']['physical_ok']} | {rec['records']['successor']['physical_ok']} | - |",
         f"| settled supply current (A) | {rec['records']['predecessor']['isup_end_a']:.4g} | {rec['records']['successor']['isup_end_a']:.4g} | - |",
         f"| fleet engine | {rec['records']['predecessor']['ngspice']} | {rec['records']['successor']['ngspice']} | - |",
         "",
         f"Cross-record ratio {'undefined (zero predecessor delay)' if cr_['ratio_successor_over_predecessor'] is None else repr(cr_['ratio_successor_over_predecessor'])} against the retained band {band}: {'not assessable' if cr_['in_band'] is None else 'within' if cr_['in_band'] else 'BEYOND'} band. "
         "This is a same-point, two-record comparison; it is not the full/half-rate quasi-staticity ratio the band was defined for.", "",
         "## Matrix (all declared cases, none dropped)", "",
         "| case | role | pdk | engine | variant | outcome | klt | engine version | pdk version | runtime (s) |", "|---|---|---|---|---|---|---|---|---|---:|"]
    for r in rec["cases"]:
        L.append(f"| {r['id']} | {r['role']} | {r['pdk']} | {r['engine']} | {r['variant']} | {str(r['outcome'])[:80]} | {r.get('klt_status')} | "
                 f"{(r.get('engine_observed') or {}).get('version')} | {pdk_shown(r)} | {fmt(r.get('runtime_s'), '.4g')} |")
    L += ["", "Variants:", ""]
    for k, v in sorted(rec["variants"].items()):
        L.append(f"- `{k}`: {v['description']}")
    L += ["", "## Per-case grading (full-resolution waveforms)", "",
          "| case | physical | resolved | release_delay (ms) | RESETn release (ms) | POR_RAW V_MID rise (us) | vs predecessor | vs successor | settled isup (A) | violating nodes | engine binary sha256 | models_lib sha256 | netlist sha256 |",
          "|---|---|---|---:|---:|---:|---:|---:|---:|---|---|---|---|"]
    for r in rec["cases"]:
        c = r.get("check")
        if not usable_grade(r):
            L.append(f"| {r['id']} | - | - | - | - | - | - | - | - | - | - | - | - |")
            continue
        x = c["release_delay_s"]
        qual = (released(r) and (c.get("resetn") or {}).get("mid_belongs_to_release") is not False  # only a confirmed release with its own midpoint is compared
                and not r.get("identity_problems") and not r.get("startup_missing") and r.get("first_transition_gap_s") is None and bool(c.get("ramp_ok")))  # same eligibility as the solver rows
        L.append(f"| {r['id']} | {phys_label(c['physical']['ok'], phys_partial(r))} | {'yes' if c['resolution_ok'] and c['ramp_ok'] else 'NO'} | {ms(x, '.6f')} | "
                 f"{ms(c['resetn']['t_release_s'], '.6f') if released(r) else ('unknown' if r.get('release_window_unknown') else ms(None, '.6f'))} | {us(c['por_raw'].get('t_rise_mid_s'))} | {xr(mult(x, cr_['predecessor_release_delay_s'])) if qual else '- (raw)'} | "
                 f"{xr(mult(x, cr_['successor_release_delay_s'])) if qual else '- (raw)'} | {c['physical']['isup_end_a']:.4g} | {', '.join(sorted(c['physical']['violations_after_t0'])) or '-'} | "
                 f"{short(r['engine_observed'].get('binary_sha256'))} | {hash_cell(r, 'models_lib_sha256') if rec.get('derived_provenance') else short(r['pdk_observed'].get('models_lib_sha256'))} | {short(r['pdk_observed'].get('netlist_sha256'))} |")
    L += ["", "## Reproduction of the two records (base variant, `release_delay_s`)", "",
          f"Agreement threshold: relative difference <= {cmp['reproduce_rel_tol']:g}.", "",
          "| pdk | engine | release_delay (ms) | vs predecessor | vs successor | reproduces |", "|---|---|---:|---:|---:|---|"]
    by_id = {c["id"]: c for c in rec["cases"]}
    for k, r in sorted(rep.items(), key=lambda kv: (kv[0].split("__")[0], kv[0].split("__")[1])):
        pdk, eng = k.split("__")
        derived = bool(rec.get("derived_provenance"))  # an older record keeps its committed wording
        who = ("not measured (NOT RUN)" if derived and (r["case"] is None or str((by_id.get(r["case"]) or {}).get("outcome") or "").startswith("NOT RUN"))
               else "not measured (identity unverified)" if derived and r["identity_problems"] else "not measured" if derived and not r["measured"]
               else "predecessor" if r["matches_predecessor"] and not r["matches_successor"] else "successor" if r["matches_successor"] and not r["matches_predecessor"]
               else "both" if r["matches_successor"] else "neither")
        if derived and not r.get("released") and r.get("release_unknown_reason"):  # release status unknown: the delay is a raw midpoint, not a reproduction
            L.append(f"| {pdk} | {eng} | {ms(r.get('raw_release_delay_s'), '.6f')} (raw midpoint) | - | - | indeterminate (release status unknown) |")
            continue
        if r.get("release_midpoint_confirmed") is False and r.get("release_delay_s") is None:  # a runt pulse supplied the midpoint: shown raw, never as a comparison
            L.append(f"| {pdk} | {eng} | {ms(r.get('raw_release_delay_s'), '.6f')} (raw midpoint, not the release) | - | - | indeterminate (midpoint is a runt pulse) |")
            continue
        if r.get("release_delay_s") is None and r.get("raw_release_delay_s") is not None and not r.get("released") and r.get("measured"):  # a midpoint with no confirmed release: raw, never a comparison
            L.append(f"| {pdk} | {eng} | {ms(r.get('raw_release_delay_s'), '.6f')} (raw midpoint, no confirmed release) | - | - | not reproduced (RESETn never released) |")
            continue
        L.append(f"| {pdk} | {eng} | {ms(r['release_delay_s'], '.6f')} | {xr(r['ratio_over_predecessor'])} | {xr(r['ratio_over_successor'])} | {who} |")
    L += ["", "**PDK-pin effect** (new pin over old pin, same engine):"]
    for e, v in sorted(cmp["pdk_effect"].items()):
        wi = v["waveform"] or {}
        if v.get("identity_problems"):
            L.append(f"- ngspice {e[2:]}: UNVERIFIED (identity: {'; '.join(v['identity_problems'])}); no pin comparison is drawn from these cells")
        elif wi.get("identical"):
            L.append(f"- ngspice {e[2:]}: {xr(v['ratio_new_over_old'], '.9f')} on release_delay_s ({pct(v['rel_new_over_old'])} relative difference); full waveforms BIT-IDENTICAL ({wi['n_nodes']} nodes x {wi['n_samples'][0]} samples, 0 differing values)")
        elif not wi:
            L.append(f"- ngspice {e[2:]}: {xr(v['ratio_new_over_old'], '.9f')} on release_delay_s ({pct(v['rel_new_over_old'])} relative difference); no graded waveform pair to compare")
        else:
            L.append(f"- ngspice {e[2:]}: {xr(v['ratio_new_over_old'], '.9f')} on release_delay_s ({pct(v['rel_new_over_old'])} relative difference); waveforms differ ({wi.get('differing_sample_values', 'n/a')} differing values; time grids {'identical' if wi.get('time_grid_identical') else 'differ'})")
    L += ["", f"**Engine effect** ({DIVERGENCE_ENGINES[1]} over {DIVERGENCE_ENGINES[0]}, same pin):"]
    for p, v in sorted(cmp["engine_effect"].items()):
        L.append(f"- pin {p}: {xr(v['ratio_ng47_over_ng46'])} on release_delay_s")
    L += ["", "## Repeat agreement (same inputs run twice)", ""]
    for k, v in sorted(cmp["repeat"].items()):
        wi = v["waveform"] or {}
        if v.get("identity_problems"):
            L.append(f"- {k.replace('__', ' / ')}: UNVERIFIED (identity: {'; '.join(v['identity_problems'])}); raw second run {ms(v.get('raw_release_delay_s'), '.6f')} ms is kept as evidence but is not compared with the first run")
            continue
        how = "BIT-IDENTICAL" if wi.get("identical") else "differ" if wi else "not compared (no graded waveform pair)"
        xb = ""
        if "same_build" in v:  # archived records predate the field and keep their committed wording
            st = build_status(v["engine_build_sha256"], v["same_build"], v["n_waveforms"] if "n_waveforms" in v else 2 if v.get("measured") else 0)
            if st == "changed":
                xb = (" [CROSS-BUILD: the two runs recorded different ngspice executables (" + " / ".join(str(h)[:12] if h else "unrecorded" for h in v["engine_build_sha256"])
                      + "); this is not a repeat of the same inputs on one build]")
            elif st == "unknown":
                xb = (" [build identity unrecorded for at least one run (" + " / ".join(str(h)[:12] if h else "unrecorded" for h in v["engine_build_sha256"])
                      + "); whether the executable changed between the runs is not established]")
            elif st == "unavailable":
                xb = " [no graded pair ran: the build comparison is unavailable]"
        if v["release_delay_s"] is None and v.get("raw_release_delay_s") is not None:  # a runt-pulse midpoint on either run: raw evidence, no ratio
            L.append(f"- {k.replace('__', ' / ')}: second run raw midpoint {ms(v['raw_release_delay_s'], '.6f')} ms is not compared with the first run (a midpoint that is not the confirmed release, or an uncovered first transition, on one of the runs)")
            continue
        L.append(f"- {k.replace('__', ' / ')}: second run {ms(v['release_delay_s'], '.6f')} ms, {xr(v['ratio_vs_first_run'], '.9f')} the first run ({pct(v['rel_vs_first_run'])} relative difference); waveforms {how}{xb}")
    L += ["", "## Solver sensitivity (new pin)", "",
          "| variant | ng46 delay (ms) | ng46 physical | ng47 delay (ms) | ng47 physical | ng47 / ng46 |", "|---|---:|---|---:|---|---:|"]
    for v in sorted(rec["variants"]):
        a, b = cmp["solver"]["ng46"]["variants"][v], cmp["solver"]["ng47"]["variants"][v]

        def rel(r):
            # Archived rows predate the `released` field: fall back to the recorded crossing count; None = no release evidence.
            if "released" in r:  # an explicit null is "unknown" (uncovered window), never the crossing-count fallback
                return None if r["released"] is None else bool(r["released"])
            n = r.get("n_release")
            return None if n is None else n >= 1

        def cell(r):
            if r.get("identity_problems"):
                return f"unverified (raw {ms(r.get('raw_release_delay_s'), '.5f')})"
            if not r["measured"]:
                return r.get("ungraded_reason") or "no waveform"
            if r.get("release_delay_s") is None and r.get("release_midpoint_confirmed") is False:  # raw midpoint of a runt pulse, not a release delay
                return f"raw {ms(r.get('raw_release_delay_s'), '.5f')} (midpoint is a runt pulse, not the release; not compared)"
            if r.get("release_delay_s") is None and r.get("raw_release_delay_s") is not None and rel(r) is not True and "release_midpoint_confirmed" in r:  # a midpoint with no confirmed release: raw, not compared
                return f"raw {ms(r.get('raw_release_delay_s'), '.5f')} ({'no release' if rel(r) is False else 'release unconfirmed'}; not compared)"
            return f"{ms(r['release_delay_s'], '.5f')}{' (no release)' if rel(r) is False else ' (release unconfirmed)' if rel(r) is None else ''}"

        def ph(r):
            if not r["measured"]:
                return "unverified" if r.get("identity_problems") else "-"
            tag = {True: "ok", False: "NONPHYSICAL", None: "unknown (partial coverage)"}[r["physical"]]
            return tag + (" (unresolved)" if not r["resolved"] else "") + (" (no release)" if rel(r) is False else " (release unconfirmed)" if rel(r) is None else "")
        L.append(f"| {v} | {cell(a)} | {ph(a)} | {cell(b)} | {ph(b)} | {xr(cmp['solver_ratio_ng47_over_ng46'][v], '.4f')} |")
    for e, sv in sorted(cmp["solver"].items()):
        if "same_build" in sv:  # archived records predate the field and keep their committed wording
            st = build_status(sv["engine_build_sha256"], sv["same_build"], sv.get("n_graded", 0))
            if st == "changed":
                L.append(f"- ngspice {e[2:]}: CROSS-BUILD solver comparison: the graded variants recorded more than one ngspice executable "
                         f"({', '.join(h[:12] for h in sv['engine_build_sha256'])}), so differences between variants mix the solver setting with the build")
            elif st == "unknown":
                L.append(f"- ngspice {e[2:]}: solver comparison build identity unrecorded for at least one graded variant "
                         f"(recorded: {', '.join(h[:12] for h in sv['engine_build_sha256'])}); whether the executable changed across variants is not established")
            elif st == "unavailable":
                L.append(f"- ngspice {e[2:]}: no graded run under this engine, so the solver build comparison is unavailable")
    div = cmp.get("engine_divergence")
    if div:
        tg, fd, (la, lb) = div["time_grid"], div["first_node_divergence"], div["labels"]
        if tg["time_grid_identical"]:
            grid = f"time grids identical ({tg['n_samples'][0]} samples)"
        else:
            t0 = tg["time_grid_first_differs_at_s"]
            grid = (f"time grids first differ at sample index {tg['time_grid_first_differs_at_index']}, t = {t0 * 1e6:.6f} us (VDD = {min(t0 * rec['point']['rate_v_per_s'], rec['point']['supply_v']):.3g} V, ramp capped at the supply); "
                    f"samples {la} {tg['n_samples'][0]}, {lb} {tg['n_samples'][1]}")
        L += ["", f"## Where the two engines part ({la} vs {lb}; new pin; base variant)", "", f"- {grid}"]
        f = fd["first"]
        L.append(f"- first shared node diverging by more than {fd['threshold_v'] * 1e3:g} mV: "
                 + (f"`{f['node']}` at t = {f['t_s'] * 1e6:.3f} us (VDD = {min(f['t_s'] * rec['point']['rate_v_per_s'], rec['point']['supply_v']):.3g} V, ramp capped at the supply; {la} {f[la]:.4g} V, {lb} {f[lb]:.4g} V)" if f else "none")
                 + (f" (compared on the {fd['compared_on']}; each trace interpolated at the other's samples)" if "compared_on" in fd
                    else f" ({fd['coarser_run']} interpolated onto the {fd['finer_run']} grid)"))
        L += ["", f"| node (end of window) | {la} | {lb} |", "|---|---:|---:|"]
        L += [f"| `{k}` | {fmt(div['end_state'][k][la], '.6g')} | {fmt(div['end_state'][k][lb], '.6g')} |" for k in END_NODES if k in div["end_state"]]
    L += ["", "## Attribution", "", f"### **{rec['attribution']['verdict']}**", "", rec["attribution"]["basis"], "",
          "Rules (issue #710, applied mechanically by `run_release_delay_diagnosis.py`):", ""]
    for k, v in sorted(rec["attribution_rules"].items()):
        L.append(f"- `{k}`: {v}")
    L += ["", "## Branch statement", "", f"**{rec['branch']['verdict']}**", ""]
    L += ["- " + line for line in rec["branch"]["basis"]]
    L += ["", "## Context read off the two committed records (same PVT; not re-simulated here)", "",
          "| rate (V/s) | predecessor delay (ms) | successor delay (ms) | successor / predecessor | predecessor physical | successor physical |", "|---|---:|---:|---:|---|---|"]
    for r in sorted(rec["record_context"].values(), key=lambda r: -r["rate_v_per_s"]):
        L.append(f"| {r['rate_v_per_s']:g} | {ms(r['predecessor']['release_delay_s'], '.6f')} | {ms(r['successor']['release_delay_s'], '.6f')} | {xr(r['ratio_successor_over_predecessor'], '.6f')} | "
                 f"{'ok' if r['predecessor']['physical_ok'] else 'NONPHYSICAL'} | {'ok' if r['successor']['physical_ok'] else 'NONPHYSICAL'} |")
    L += ["", "## Absent coverage (stated, not hidden)"]
    for a in [*rec["absent_coverage"], *(absent_derived(rec) if rec.get("derived_provenance") else [])]:
        L.append(f"- {a}")
    if rec.get("correction"):
        L += ["", "## Correction", "", rec["correction"]]
    L += ["", "**Disclosure**: " + rec["disclosure"], ""]
    L += [""] + sim_common.record_footer_lines(rec, SCRIPT, links=sorted(rec["links"].items()))
    return "\n".join(L)


def engine_summary(man: dict, cases: list[dict], meta: dict, cmp: dict | None = None) -> dict:
    d = block(man)
    engines = {}
    for name, spec in d["engines"].items():
        # attribution to an engine follows what the case OBSERVED, not what it requested; a request that disagrees is kept as a conflict
        major = spec["engine_version"]
        def ran_here(c):
            obs = observed_identity(c)[1]
            return case_executed(c) and obs is not None and obs == major
        conflicts = [{"id": c["id"], "requested_engine": c["engine"], "observed_engine_version": observed_identity(c)[1],
                      "observed_banner": (c.get("worker_observed") or c.get("engine_observed") or {}).get("version_banner")}
                     for c in cases if c.get("report_loaded") and identity_contradicted(c, "engine version")
                     and (c["engine"] == name or observed_identity(c)[1] == major)]
        here = [c for c in cases if ran_here(c)]
        sound = [c for c in here if c.get("engine_observed") and c["engine"] == name and not identity_flagged(c, "engine version")]
        seen = [c["engine_observed"] for c in here if c.get("engine_observed")]  # builds by the major that RAN, whatever was requested
        # a build identity can be incomplete (a case whose hash was not observed): sort with None first, never compare None to str
        builds = sorted({(s.get("binary_sha256"), s.get("version_banner") or "") for s in seen}, key=lambda b: (b[0] is not None, b[0] or "", b[1]))
        incomplete = [c["id"] for c in here if not (c.get("engine_observed") or {}).get("binary_sha256")]
        lim = spec.get("provenance_limit")
        archived = (spec.get("build") or {}).get("binary_sha256_observed")
        if lim and here and sound:
            # The manifest text describes the build archived in LOCAL_RECORD.  It is a claim about THIS run only when this run recorded
            # that same binary hash and the predecessor reproduction was verified here; otherwise it stays scoped to the archived record.
            hashes = {b[0] for b in builds}
            build_ok = bool(archived) and hashes == {archived} and not incomplete
            cells = [r for k, r in ((cmp or {}).get("reproduce") or {}).items() if k.endswith(f"__{name}")]
            repro_ok = bool(cells) and all(r.get("measured") and r.get("matches_predecessor") for r in cells)
            if not (build_ok and repro_ok):
                lim = (f"ARCHIVED, about the build recorded in `{LOCAL_RECORD}` and not asserted for this run: {lim} "
                       f"This run: binary hash {', '.join(sorted(h for h in hashes if h)) or 'not recorded'} "
                       f"{'equals' if build_ok else 'is not shown to equal'} the archived {archived or 'digest (none declared)'}; "
                       f"reproduction of the predecessor at the declared precision is {'verified' if repro_ok else 'NOT verified'} by this run's cells.")
        if here and not sound:
            seen_hashes = sorted({b[0] for b in builds if b[0]})
            lim = (f"{len(here)} case(s) observed ngspice {major} but requested another engine, so they are excluded from the requested comparison; "
                   + (f"the worker executable they report is binary hash {', '.join(seen_hashes)}" if seen_hashes else "no binary hash was reported for them")
                   + (f" ({len(incomplete)} without one)" if seen_hashes and incomplete else "")
                   + f"; this record states nothing about whether that build is the one recorded in `{LOCAL_RECORD}`")
        elif not here:
            lim = (f"no case of this engine ran in this record, so it states nothing about a build; the ngspice-{major} build, where one was used, "
                   f"is the one recorded in `{LOCAL_RECORD}`") if lim else None
        engines[name] = {"declared_engine_version": spec["engine_version"], "role": spec["role"],
                         "provenance_limit": lim,
                         "version": next((s.get("version") for s in seen if s.get("version")), None),
                         "binary_sha256": builds[0][0] if len(builds) == 1 else None,
                         "version_banner": builds[0][1] if len(builds) == 1 else None,
                         "distinct_builds_observed": len({b[0] for b in builds if b[0]}), "cases_without_binary_sha256": incomplete, "observed_in": [c["id"] for c in here], "observed_conflicts": conflicts,
                         "resolved_at_submit": (meta.get("identities") or {}).get("engines", {}).get(name)}
    return engines


def cmd_record(args) -> int:
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    run_dir = BUILD / args.run_id
    mp = run_dir / "run.json"
    if not mp.is_file():
        raise SystemExit(f"--run-id: {mp} is missing; nothing to record")
    meta = json.loads(mp.read_text())
    pin = cr.load_pin()
    pdk = cr.resolve_pdk(pin)
    git_info = cr.git_state()
    if git_info["dirty"]:
        raise SystemExit("working tree is dirty: commit the driver/manifest before recording")
    now = datetime.now(timezone.utc)
    d = block(man)
    declared = build_matrix(man)
    if meta.get("declared_cases", meta.get("cases")) != [c["id"] for c in declared]:
        raise SystemExit("refusing to record: the run declared case(s) the manifest no longer builds (or in another order); restore the manifest this run was submitted under")
    ran = set(meta.get("cases") or [])
    if not ran <= {c["id"] for c in declared} or (not meta.get("fleet_only") and ran != {c["id"] for c in declared}):
        raise SystemExit("refusing to record: the cases this run submitted are not the declared matrix (only --fleet-only may submit a subset)")
    planned = [c for c in declared if c["id"] in ran]  # the cases this run submitted
    not_run = [c for c in declared if c["id"] not in ran]
    if meta.get("case_roles") != {c["id"]: c["role"] for c in planned}:
        raise SystemExit("refusing to record: case roles differ from those the run was submitted under")
    base, archived = frozen_deck(man), frozen_request(man)
    bad = {}
    for c in planned:
        deck, req = case_inputs(man, c, base, archived)
        dd = run_dir / c["id"]
        sent = submitted_request_file(man, c, dd)
        if not (dd / "netlist.spice").is_file() or not (dd / "request.json").is_file() or not sent.is_file():
            bad[c["id"]] = "no prepared deck/request on disk"
            continue
        if (dd / "netlist.spice").read_text() != deck:
            bad[c["id"]] = "the prepared deck differs from the deck assembled now"
        try:
            if json.loads((dd / "request.json").read_text()) != req:
                bad[c["id"]] = "the prepared request differs from the request built now"
            elif json.loads(sent.read_text()) != req:
                bad[c["id"]] = f"the request file passed to klt ({sent.name}) differs from the request built now"
        except ValueError:
            bad[c["id"]] = "the prepared request.json is unreadable"
        fr = meta.get("case_inputs", {}).get(c["id"])
        if fr and (fr.get("deck_sha256") != hashlib.sha256(deck.encode()).hexdigest()
                   or fr.get("request_sha256") != hashlib.sha256(json.dumps(req, sort_keys=True).encode()).hexdigest()):
            bad[c["id"]] = "inputs differ from the submission-time digests"
    if bad:
        raise SystemExit(f"refusing to record, nothing published: {bad}")
    record_id = f"{now:%Y%m%d-%H%M%S}-{git_info['sha']}-{SUFFIX}"
    rec_dir = HERE / "records"
    stage_dir = evidence_store.stage_dir_for(SLUG, record_id)
    snap_dir = HERE / "netlist-snapshots" / record_id
    sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json", stage_dir, snap_dir,
                                evidence_store.manifest_path(SLUG, record_id)))
    stage_dir.mkdir(parents=True)
    receipts = recover_receipts(man, planned, run_dir, meta)
    meta["run_results"] = receipts  # identity checks and the record read the recovered receipts too
    cases = [load_case(c, run_dir, man, stage_dir, True) for c in planned]
    for c in cases:
        apply_submission(c, next((r for r in receipts if r.get("id") == c["id"]), None) or {})
        c["submitted_models_pdk_version"] = (case_inputs(man, c, base, archived)[1].get("models") or {}).get("pdk_version")
    for c in not_run:  # declared, none dropped: a cell this run did not submit is listed as such, never graded
        cases.append({**c, "check": None, "klt_status": None, "report_loaded": False, "worker_observed": None, "fleet": None,
                      "outcome": "NOT RUN (fleet-only run: this host cannot supply this cell's PDK pin and/or engine; the comparison it would give stays unresolved)"})
    cases.sort(key=lambda c: [x["id"] for x in declared].index(c["id"]))
    for c in cases:
        c["identity_problems"] = identity_problems(c, man, meta)
    pred, succ = record_point(d["predecessor_record"], man), record_point(d["successor_record"], man)
    cmp = compare(man, cases, pred, succ)
    verdict, basis = attribute(man, cmp)
    bverdict, bbasis = branch_statement(man, cmp)
    snap_stage = run_dir / f"snapshots-{record_id}"  # untracked until the upload succeeds: a failed attempt must not dirty the tree
    shutil.rmtree(snap_stage, ignore_errors=True)
    snap_stage.mkdir(parents=True)
    for c in planned:
        dd = run_dir / c["id"]
        if (dd / "netlist.spice").is_file():
            shutil.copyfile(dd / "netlist.spice", snap_stage / f"{c['id']}.spice")
            shutil.copyfile(submitted_request_file(man, c, dd), snap_stage / f"{c['id']}.request.json")
    tv = sim_common.host_tool_versions()
    engines = engine_summary(man, cases, meta, cmp)
    record = {
        "record_id": record_id, "run_id": args.run_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": args.author or cr.default_author(), "supersedes": args.supersedes,
        "cites": {"predecessor": d["predecessor_record"], "successor": d["successor_record"]},
        "claim": fill_claim(d["claim"], cases, cmp), "git": git_info, "point": d["point"], "derived_provenance": True,
        "frozen": {"deck": d["frozen_deck"], "request": d["frozen_request"], "deck_git_blob": d["frozen_deck_git_blob"], "blob_verified": True,
                   "deck_sha256": meta["frozen_deck_sha256"], "request_sha256": meta["frozen_request_sha256"]},
        "records": {"predecessor": pred, "successor": succ},
        "pdks_declared": d["pdks"],
        "pdk": {"variant": pdk.variant, "installed_commit": pdk.installed_commit, "pinned_commit": pin["open_pdks_commit"], "matches_pin": pdk.matches_pin,
                "roots_resolved_at_submit": (meta.get("identities") or {}).get("pdks"),
                **sim_common.fleet_pdk_fields([executed_runner_pdk(c.get("runner_pdk")) for c in cases if case_executed(c)], pin)},
        "tools": {"platform": tv["platform"], "python": tv["python"], "klt_client": meta.get("klt_client"), "backend": observed_backend(cases),
                  "ngspice_host": tv["ngspice"], "engines": engines},
        "run_meta": meta, "variants": d["solver_variants"], "cases": cases, "comparison": cmp,
        "attribution": {"verdict": verdict, "basis": basis}, "attribution_rules": d["attribution_rules"],
        "branch": {"verdict": bverdict, "basis": bbasis}, "record_context": context_points(man),
        "disclosure": fill_claim(d["disclosure"], cases, cmp), "absent_coverage": d["absent_coverage"],
        "links": {"manifest": "sim/supply-ramp-top/experiment.json", "driver": SCRIPT,
                  "predecessor_record": f"sim/supply-ramp-top/records/{d['predecessor_record']}.md",
                  "successor_record": f"sim/supply-ramp-top/records/{d['successor_record']}.md",
                  "frozen_deck": d["frozen_deck"], "frozen_request": d["frozen_request"],
                  "netlist_snapshots": f"sim/supply-ramp-top/netlist-snapshots/{record_id}/",
                  "artifact_manifest": None, "artifact_summary": None,
                  "json": f"sim/supply-ramp-top/records/{record_id}.json", "record": f"sim/supply-ramp-top/records/{record_id}.md"},
    }
    staged = stage_dir.is_dir() and any(p.is_file() for p in stage_dir.rglob("*"))
    art_manifest, art_summary = evidence_store.store_or_exit(SLUG, record_id, stage_dir) if staged else (None, None)
    if art_manifest:
        record["links"]["artifact_manifest"] = str(art_manifest.relative_to(REPO_ROOT))
        record["links"]["artifact_summary"] = str(art_summary.relative_to(REPO_ROOT))
    snap_dir.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(snap_stage), str(snap_dir))  # published only now that the artifact store accepted the upload
    (rec_dir / f"{record_id}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=float) + "\n")
    (rec_dir / f"{record_id}.md").write_text(render_md(record))
    print(f"record {record_id}")
    print(f"  attribution: {verdict} -- {basis}")
    print(f"  branch: {bverdict}")
    return 0


def source_manifest_entries(old: dict) -> dict[str, dict]:
    """The source record's artifact-manifest entries, keyed by file name (the restored copy of each is checked against its entry)."""
    link = old["links"].get("artifact_manifest")
    if not link:
        raise SystemExit(f"{old['record_id']}: the record links no artifact manifest, so a restored report cannot be tied to what it archived")
    entries: dict[str, list[dict]] = {}
    for e in json.loads((REPO_ROOT / link).read_text())["entries"]:
        entries.setdefault(Path(e["name"]).name, []).append(e)
    return {k: v[0] for k, v in entries.items() if len(v) == 1}


def restored_report(case: dict, arts: Path, entries: dict[str, dict]) -> dict:
    """The archived klt report for one recorded case, accepted only if it is the artifact the source record archived for that case.

    Two cases can share a deck and differ only in a request setting, so a report found by file name alone could be another
    case's.  The file's sha256 must equal the source manifest's entry for ``<case>.klt-report.json``, and a recorded fleet job id
    must equal the job id inside the report; anything else exits before a successor is written.
    """
    name = f"{case['id']}.klt-report.json"
    reports = sorted(arts.rglob(name))
    if len(reports) != 1:
        raise SystemExit(f"--artifacts: expected exactly one archived klt report for {case['id']}, found {len(reports)}")
    entry = entries.get(name)
    if entry is None:
        raise SystemExit(f"--artifacts: the source artifact manifest has no single entry for {name}")
    data = reports[0].read_bytes()
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise SystemExit(f"--artifacts: {reports[0]} is not the report the source record archived for {case['id']} (sha256 differs from its artifact-manifest entry)")
    rep = json.loads(data)
    want = (case.get("fleet") or {}).get("job_id")
    if want and (sim_common.fleet_job_fields(rep) or {}).get("job_id") != want:
        raise SystemExit(f"--artifacts: the report restored for {case['id']} carries a different fleet job id than the source record recorded ({want})")
    return rep


def carry_waveform_comparisons(cmp: dict, old_cmp: dict) -> None:
    """Carry the archived full-resolution pair comparisons into a recomputed comparison (persisted cases hold no in-memory waveform).
    An identity-unverified pair keeps none.  A repeat's waveform count travels with its accepted comparison: a pair was compared,
    so the archived count (else both members) had a waveform; with no comparison carried, none is claimed."""
    for sect in ("pdk_effect", "repeat"):
        for k, v in cmp[sect].items():
            prev = (old_cmp[sect].get(k)) or {}
            v["waveform"] = None if v.get("identity_problems") else prev.get("waveform")
            if sect == "repeat":
                v["n_waveforms"] = prev.get("n_waveforms", 2) if v["waveform"] is not None else 0


def cmd_correct(args) -> int:
    """Append a corrected successor to a committed record, from its own committed JSON and its archived klt reports.

    No simulation runs and no waveform is needed: every measurement, check and waveform comparison is carried over from
    the superseded record unchanged.  What is re-derived is the PROVENANCE text (claim, PDK header, backend and absent
    coverage, disclosure), the worker's model-library evidence (read from each archived report), and the identity
    grading and attribution that depend on it.
    """
    evidence_store.preflight_or_exit()
    man = sim_common.load_manifest(MANIFEST)
    d = block(man)
    if args.supersedes not in (None, args.from_record):
        raise SystemExit("--supersedes: a correction supersedes exactly the record it is made from (--from-record)")
    if args.from_record != CORRECTABLE_SOURCE:
        raise SystemExit(f"--from-record: the correction text states what changed from `{CORRECTABLE_SOURCE}` (a fleet record) and is written for that source only; "
                         f"`{args.from_record}` is refused before anything is written")
    old = json.loads((HERE / "records" / f"{args.from_record}.json").read_text())
    arts = Path(args.artifacts)
    git_info = cr.git_state()
    if git_info["dirty"]:
        raise SystemExit("working tree is dirty: commit the driver/manifest before recording")
    now = datetime.now(timezone.utc)
    rec = copy.deepcopy(old)
    meta = rec["run_meta"]
    snaps = REPO_ROOT / old["links"]["netlist_snapshots"]
    source_entries = source_manifest_entries(old)
    for c in rec["cases"]:
        if str(c.get("outcome") or "").startswith("NOT RUN"):
            continue
        rep = restored_report(c, arts, source_entries)
        env = rep.get("environment") or {}
        c["report_loaded"] = True
        c["corner_read"] = corner_executed(rep)
        c["corner_observed"] = corner_observed(rep)
        c["klt_status"] = rep.get("status")
        c["fleet"] = sim_common.fleet_job_fields(rep) if (env.get("backend") or {}).get("resolved") == "batch" else None
        c["worker_observed"] = worker_evidence(rep) if c["fleet"] is not None else None
        c["runner_pdk"] = sim_common.runner_pdk(rep) if c["fleet"] is not None else None
        c["pdk_observed"] = {**(c.get("pdk_observed") or {}), "backend": (env.get("backend") or {}).get("resolved"),
                             "models_lib_sha256": env.get("models_lib_sha256")}
        req = json.loads((snaps / f"{c['id']}.request.json").read_text())
        c["submitted_models_pdk_version"] = (req.get("models") or {}).get("pdk_version")
    if "backend" in meta:  # the source copied the manifest default into run metadata: keep it, labelled as the configured default
        meta["backend_default"] = meta.pop("backend")
    for c in rec["cases"]:
        c["identity_problems"] = identity_problems(c, man, meta)
    pred, succ = rec["records"]["predecessor"], rec["records"]["successor"]
    cmp = compare(man, rec["cases"], pred, succ)
    carry_waveform_comparisons(cmp, old["comparison"])
    cmp["engine_divergence"] = (None if any(c.get("identity_problems") for c in rec["cases"] if c["id"] in {case_id("reproduce", "new", e, "base") for e in DIVERGENCE_ENGINES})
                              else old["comparison"].get("engine_divergence"))
    verdict, basis = attribute(man, cmp)
    bverdict, bbasis = branch_statement(man, cmp)
    record_id = f"{now:%Y%m%d-%H%M%S}-{git_info['sha']}-{SUFFIX}"
    rec_dir = HERE / "records"
    sim_common.refuse_existing((rec_dir / f"{record_id}.md", rec_dir / f"{record_id}.json"))
    rec.update({"record_id": record_id, "timestamp": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "author": args.author or cr.default_author(),
                "supersedes": args.from_record, "git": git_info, "derived_provenance": True, "comparison": cmp,
                "claim": fill_claim(d["claim"], rec["cases"], cmp), "disclosure": fill_claim(d["disclosure"], rec["cases"], cmp),
                "absent_coverage": d["absent_coverage"], "attribution": {"verdict": verdict, "basis": basis}, "attribution_rules": d["attribution_rules"],
                "branch": {"verdict": bverdict, "basis": bbasis}, "tools": {**rec["tools"], "backend": observed_backend(rec["cases"]), "engines": engine_summary(man, rec["cases"], meta, cmp)},
                "correction": (f"This record supersedes `{args.from_record}`. That record's JSON said `local` for `.tools.backend` and `.run_meta.backend` although its eight executed cases reported backend `batch`: "
                               "the driver had copied the manifest's configured default into both. `.tools.backend` is now derived from the cases that returned a corner entry (the only evidence a case ran), "
                               "and the configured default is kept apart as `.run_meta.backend_default`; a returned report with no corner establishes neither an execution nor a backend, in the JSON and in the Markdown, "
                               "while its fleet job id stays as evidence that a report returned. Each archived case is also graded on the corner klt returned: exactly one corner whose process, temperature and supply equal "
                               "the requested point, with the observed coordinates recorded in `corner_observed`; anything else excludes the case from reproduction and branch evidence. "
                               "Each archived klt report (restored with `klt artifact get`) is accepted only if its sha256 equals the source record's artifact-manifest entry for that case and its fleet "
                               "job id equals the recorded one. Every measurement, check and waveform comparison is carried over unchanged; nothing was re-simulated."),
                "links": {**rec["links"], "json": f"sim/supply-ramp-top/records/{record_id}.json", "record": f"sim/supply-ramp-top/records/{record_id}.md"}})
    (rec_dir / f"{record_id}.json").write_text(json.dumps(rec, indent=1, sort_keys=True, default=float) + "\n")
    (rec_dir / f"{record_id}.md").write_text(render_md(rec))
    print(f"record {record_id} (corrects {args.from_record})")
    print(f"  attribution: {verdict} -- {basis}")
    return 0


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("matrix")
    r = sub.add_parser("run")
    sim_common.add_capacity_wait_arg(r)
    r.add_argument("--jobs", type=int, default=1, help="local klt sim processes at a time (default 1; the host is shared)")
    r.add_argument("--run-id")
    r.add_argument("--pdk-root", action="append", metavar="NAME=PATH", help="one per declared pdk: old=PATH new=PATH")
    r.add_argument("--ngspice-binary", action="append", metavar="NAME=PATH", help="one per declared engine: ng46=PATH ng47=PATH")
    r.add_argument("--spice-lib-dir", action="append", metavar="NAME=DIR", help="optional SPICE_LIB_DIR per engine (a relocated build's share/ngspice)")
    r.add_argument("--allow-dirty", action="store_true")
    r.add_argument("--fleet-only", action="store_true",
                   help="submit only the cells the manifest routes to the fleet (no local cell, so no --pdk-root/--ngspice-binary); every other "
                        "declared cell is recorded as NOT RUN and its comparison stays unresolved")
    c = sub.add_parser("record")
    c.add_argument("--run-id", required=True)
    sim_common.add_record_args(c)
    k = sub.add_parser("correct", help="append a corrected successor to a committed record from its JSON and its archived klt reports")
    k.add_argument("--from-record", required=True)
    k.add_argument("--artifacts", required=True, help="directory the record's artifact manifest was restored into (klt artifact get --all)")
    sim_common.add_record_args(k)
    a = ap.parse_args(argv)
    return {"matrix": cmd_matrix, "run": cmd_run, "record": cmd_record, "correct": cmd_correct}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
