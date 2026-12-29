#!/usr/bin/env python3
"""Build fleet/submits.tsv and fleet/submit-error-*.json of a record from the run's scratch directory.

usage: build_submits.py --record DIR --scratch DIR
  --record   the record (under layout/temp_por_top/pex/records/, or its name); its pextb-grid/ declares the requests
  --scratch  the window's scratch directory, where submit-request.sh wrote the timelines and attempt files

Read-only on the scratch directory. The requests are the record's declared ones, rails first and then the one-corner
requests in name order; the ledger's ``target`` of each is its rail or its corner. The new history is built and
checked in full before anything is written: the script exits non-zero, leaving the record untouched, when the scratch
directory is missing or holds no attempt, when it holds evidence of a request the record does not declare, when a
failed attempt has no error output, or when a row already in submits.tsv would be dropped or changed.
It writes into the record's fleet/ directory:
  submits.tsv  one row per submit attempt: target, attempt, start, end, exit, code, shards launched, message
  submit-error-<name>-attempt<N>.json  every refusal envelope the client printed, in full
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


declared = load("declared", HERE / "declared.py")
HEADER = "target\trequest\tattempt\tstart_utc\tend_utc\texit_code\tcode\tshards_launched_by_request_after_attempt\tmessage"


def err_file(scratch: Path, name: str, attempt: int) -> Path | None:
    new = scratch / "att" / f"{name}.attempt{attempt}.err"
    old = scratch / f"{name}.submit.attempt{attempt}.err"
    return new if new.exists() else old if old.exists() else None


def launched_jobs(scratch: Path, name: str, when=None) -> set:
    """The distinct job ids of this request launched by the end of second `when` (all of them when None): a
    shard map entry with `launched_at`, or, for an unsharded leg, the `batch-receipt.json` klt writes after its
    launch. Logged times are truncated to the second, so a launch anywhere inside `when` counts."""
    jobs = set()
    for path in scratch.glob(f"{name}/00-request-{name}/*/batch-shards.json"):
        try:
            doc = json.loads(path.read_text())
        except ValueError:
            continue
        for shard in doc.get("shards", []):
            at = shard.get("launched_at") or ""
            if at and (when is None or at[:19].replace("T", " ") <= when[:19].replace("T", " ")):
                jobs.add(shard["job_id"])
    for path in scratch.glob(f"{name}/00-request-{name}/*/batch-receipt.json"):
        if when is None or path.stat().st_mtime < when_epoch(when) + 1:
            jobs.add(json.loads(path.read_text())["job_id"])
    return jobs


def manifest_jobs(scratch: Path, name: str) -> set:
    """The job ids of a finished submit: every leg of a complete manifest was launched."""
    path = scratch / name / "pex-submit.json"
    if not path.exists():
        return set()
    doc = json.loads(path.read_text())
    if doc.get("complete") is not True:
        return set()
    return {leg["attach"] for leg in doc.get("legs", []) if not leg.get("sharded") and leg.get("attach")}


def when_epoch(when: str) -> float:
    from datetime import datetime, timezone

    return datetime.strptime(when, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def build(scratch: Path, rails: list[str], corners: dict[str, str]) -> tuple[list[tuple], dict[str, str], dict[str, list]]:
    """((row, ...), {submit-error file name: text}, request -> its rows) from the scratch directory's timelines.
    Raises ``declared.Refused`` for every refusal, before anything is written."""
    names = [*rails, *corners]
    undeclared = declared.undeclared(scratch, names)
    if undeclared:
        raise declared.Refused(f"{scratch} holds evidence of a request the record does not declare: {', '.join(undeclared)}")
    label = {name: declared.label(name) for name in names}
    rows: list[tuple] = []
    envelopes: dict[str, str] = {}
    for name in names:
        timeline = scratch / f"{name}.timeline"
        if not timeline.exists():
            continue
        starts = {}
        for line in timeline.read_text().splitlines():
            m = re.match(r"submit attempt (\d+) start (\S+)", line)
            if m:
                starts[int(m.group(1))] = m.group(2)
                continue
            m = re.match(r"submit attempt (\d+) exit=(\d+) (\S+)", line)
            if not m:
                continue
            attempt, rc, end = int(m.group(1)), m.group(2), m.group(3)
            start = starts.get(attempt, "")
            code, message, launched = "", "", 0
            path = err_file(scratch, name, attempt)
            if path is None and rc != "0":
                raise declared.Refused(f"{name} attempt {attempt} exited {rc} and {scratch} holds no error output for it")
            if path is not None:
                text = path.read_text()
                jobs = launched_jobs(scratch, name, end) | (manifest_jobs(scratch, name) if rc == "0" else set())
                launched = len(jobs)
                brace = text.find("{")
                if brace >= 0:
                    try:
                        env = json.loads(text[brace:])
                        err = env.get("error") or {}
                        code = err.get("code", "")
                        message = err.get("message", "")
                        if not any(r[1] == name for r in rows):
                            # the first refusal of each request in full; the others differ in their figures only
                            envelopes[f"submit-error-{name.replace('ramp-', '')}-attempt{attempt}.json"] = json.dumps(env, indent=2) + "\n"
                    except ValueError:
                        message = text.strip().splitlines()[-1][:200]
                elif rc == "0":
                    code, message = "submitted", ""
            rows.append((label[name], name, attempt, start, end, rc, code, launched, message))
    if not rows:
        raise declared.Refused(f"{scratch} holds no submit attempt")
    by_request: dict[str, list] = {}
    for row in rows:
        by_request.setdefault(row[1], []).append(row)
    return rows, envelopes, by_request


def write(out: Path, rows: list[tuple], envelopes: dict[str, str], scratch: Path) -> None:
    """Write the ledger and the envelopes into the record's ``fleet/`` directory (``out``), after checking that
    nothing the ledger already records is dropped or changed."""
    table = out / "submits.tsv"
    lines = ["\t".join(str(x) for x in row) for row in rows]
    recorded = table.read_text().splitlines()[1:] if table.exists() else []
    lost = [line for line in recorded if line not in lines]
    if lost:
        named = ", ".join("{} attempt {}".format(*line.split("\t")[1:3]) for line in lost)
        raise declared.Refused(f"{scratch} does not reproduce {len(lost)} recorded attempt(s): {named}")
    out.mkdir(parents=True, exist_ok=True)
    for filename, text in [*envelopes.items(), ("submits.tsv", "\n".join([HEADER, *lines]) + "\n")]:
        staged = out / f".{filename}.tmp"
        staged.write_text(text)
        os.replace(staged, out / filename)


def readme_table(names: list[str], by_request: dict[str, list]) -> str:
    """The README's per-request table: one row per request, in the order the requests are declared."""
    out = ["| Request | Attempts (UTC) | Result |", "|---|---|---|"]
    for name in names:
        attempts = by_request.get(name, [])
        if not attempts:
            continue
        times = ", ".join(a[3][11:19] for a in attempts)
        codes = sorted({a[6] for a in attempts})
        last = attempts[-1]
        refused = sum(a[6] == "batch_no_capacity" for a in attempts)
        detail = f"`batch_no_capacity` at each of {refused} attempts" if refused == len(attempts) else ", ".join(f"{c} x{sum(a[6] == c for a in attempts)}" for c in codes)
        running: set[int] = set()
        flight: set[int] = set()
        for a in attempts:
            m = re.search(r"(\d+) vCPU already running", a[8] or "")
            if m:
                running.add(int(m.group(1)))
            m = re.search(r"\+ (\d+) vCPU in flight", a[8] or "")
            if m:
                flight.add(int(m.group(1)))
        out.append(
            f"| `{name}` | {len(attempts)}: {times} | {detail}; {last[7]} unit(s) launched by the request; "
            f"the refusal named {'/'.join(str(x) for x in sorted(running)) or '-'} vCPU running and {min(flight) if flight else '-'} to {max(flight) if flight else '-'} vCPU in flight |"
        )
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    declared.window_args(parser)
    args = parser.parse_args(argv)
    scratch = Path(args.scratch)
    try:
        if not scratch.is_dir():
            raise declared.Refused(f"scratch directory {scratch} does not exist")
        record = declared.record_path(args.record)
        rails, corners = declared.declared(record)
        rows, envelopes, by_request = build(scratch, rails, corners)
        write(record / "fleet", rows, envelopes, scratch)
    except declared.Refused as e:
        print(f"refusing to write: {e}", file=sys.stderr)
        return 1
    print(readme_table([*rails, *corners], by_request), file=sys.stderr)
    # Cumulative row counts are not additive across retries: the total is the distinct job identities.
    launched = set().union(*(launched_jobs(scratch, n) | manifest_jobs(scratch, n) for n in [*rails, *corners]))
    print(f"{len(rows)} attempts, {len(launched)} distinct units launched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
