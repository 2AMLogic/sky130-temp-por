#!/usr/bin/env python3
"""Build fleet/submits.tsv and fleet/submit-error-*.json from the run's scratch directory.

Read-only on the scratch directory. The new history is built and checked in full before anything is written: the
script exits non-zero, leaving the record untouched, when the scratch directory is missing or holds no attempt, when
a failed attempt has no error output, or when a row already in submits.tsv would be dropped or changed.
It writes into the record's fleet/ directory:
  submits.tsv  one row per submit attempt: target, attempt, start, end, exit, code, shards launched, message
  submit-error-<name>-attempt<N>.json  every refusal envelope the client printed, in full
"""
import json
import os
import re
import sys
from pathlib import Path

scratch = Path(sys.argv[1])
record = Path(sys.argv[2])
out = record / "fleet"
if not scratch.is_dir():
    sys.exit(f"refusing to write: scratch directory {scratch} does not exist")

RAILS = ["ramp-2p970", "ramp-3p300", "ramp-3p630"]
#: One-corner requests, each its rail's narrowed to (process, temperature): the fifth window's thirteen and the
#: twenty-eight added in the seventh for the corners whose control class is `sustained_release`.
CORNERS = {
    "ramp-2p970-ffn40c": ("2.970", "ff", -40),
    "ramp-2p970-ff27c": ("2.970", "ff", 27),
    "ramp-2p970-ssn40c": ("2.970", "ss", -40),
    "ramp-2p970-tt125c": ("2.970", "tt", 125),
    "ramp-3p300-ffn40c": ("3.300", "ff", -40),
    "ramp-3p300-ff27c": ("3.300", "ff", 27),
    "ramp-3p300-sfn40c": ("3.300", "sf", -40),
    "ramp-3p300-ss125c": ("3.300", "ss", 125),
    "ramp-3p630-ffn40c": ("3.630", "ff", -40),
    "ramp-3p630-ssn40c": ("3.630", "ss", -40),
    "ramp-3p630-sf27c": ("3.630", "sf", 27),
    "ramp-3p630-ttn40c": ("3.630", "tt", -40),
    "ramp-3p630-tt125c": ("3.630", "tt", 125),
    "ramp-2p970-ff125c": ("2.970", "ff", 125),
    "ramp-2p970-fsn40c": ("2.970", "fs", -40),
    "ramp-2p970-fs125c": ("2.970", "fs", 125),
    "ramp-2p970-fs27c": ("2.970", "fs", 27),
    "ramp-2p970-sf125c": ("2.970", "sf", 125),
    "ramp-2p970-sf27c": ("2.970", "sf", 27),
    "ramp-2p970-ss125c": ("2.970", "ss", 125),
    "ramp-2p970-ss27c": ("2.970", "ss", 27),
    "ramp-2p970-ttn40c": ("2.970", "tt", -40),
    "ramp-2p970-tt27c": ("2.970", "tt", 27),
    "ramp-3p300-ff125c": ("3.300", "ff", 125),
    "ramp-3p300-fs125c": ("3.300", "fs", 125),
    "ramp-3p300-fs27c": ("3.300", "fs", 27),
    "ramp-3p300-sf125c": ("3.300", "sf", 125),
    "ramp-3p300-sf27c": ("3.300", "sf", 27),
    "ramp-3p300-ssn40c": ("3.300", "ss", -40),
    "ramp-3p300-ss27c": ("3.300", "ss", 27),
    "ramp-3p300-ttn40c": ("3.300", "tt", -40),
    "ramp-3p300-tt125c": ("3.300", "tt", 125),
    "ramp-3p300-tt27c": ("3.300", "tt", 27),
    "ramp-3p630-ff125c": ("3.630", "ff", 125),
    "ramp-3p630-ff27c": ("3.630", "ff", 27),
    "ramp-3p630-fsn40c": ("3.630", "fs", -40),
    "ramp-3p630-fs125c": ("3.630", "fs", 125),
    "ramp-3p630-fs27c": ("3.630", "fs", 27),
    "ramp-3p630-ss125c": ("3.630", "ss", 125),
    "ramp-3p630-ss27c": ("3.630", "ss", 27),
    "ramp-3p630-tt27c": ("3.630", "tt", 27),
}
names = [*RAILS, *CORNERS]
unlabelled = sorted(path.stem for path in scratch.glob("*.timeline") if path.stem not in names)
if unlabelled:
    sys.exit(f"refusing to write: {scratch} holds a submit timeline this script does not label: {', '.join(unlabelled)}")
label = {name: f"{name[5:].replace('p', '.')}V rail" for name in RAILS}
label.update({name: f"one corner {proc}/{volt}V/{temp}C" for name, (volt, proc, temp) in CORNERS.items()})


def err_file(name, attempt):
    new = scratch / "att" / f"{name}.attempt{attempt}.err"
    old = scratch / f"{name}.submit.attempt{attempt}.err"
    return new if new.exists() else old if old.exists() else None


def launched_jobs(name, when=None):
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


def manifest_jobs(name):
    """The job ids of a finished submit: every leg of a complete manifest was launched."""
    path = scratch / name / "pex-submit.json"
    if not path.exists():
        return set()
    doc = json.loads(path.read_text())
    if doc.get("complete") is not True:
        return set()
    return {leg["attach"] for leg in doc.get("legs", []) if not leg.get("sharded") and leg.get("attach")}


def when_epoch(when):
    from datetime import datetime, timezone

    return datetime.strptime(when, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


rows = []
envelopes = {}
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
        path = err_file(name, attempt)
        if path is None and rc != "0":
            sys.exit(f"refusing to write: {name} attempt {attempt} exited {rc} and {scratch} holds no error output for it")
        if path is not None:
            text = path.read_text()
            jobs = launched_jobs(name, end) | (manifest_jobs(name) if rc == "0" else set())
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

header = "target\trequest\tattempt\tstart_utc\tend_utc\texit_code\tcode\tshards_launched_by_request_after_attempt\tmessage"
lines = ["\t".join(str(x) for x in row) for row in rows]
if not lines:
    sys.exit(f"refusing to write: {scratch} holds no submit attempt")
table = out / "submits.tsv"
recorded = table.read_text().splitlines()[1:] if table.exists() else []
lost = [line for line in recorded if line not in lines]
if lost:
    named = ", ".join("{} attempt {}".format(*line.split("\t")[1:3]) for line in lost)
    sys.exit(f"refusing to write: {scratch} does not reproduce {len(lost)} recorded attempt(s): {named}")

out.mkdir(parents=True, exist_ok=True)
for filename, text in [*envelopes.items(), ("submits.tsv", "\n".join([header, *lines]) + "\n")]:
    staged = out / f".{filename}.tmp"
    staged.write_text(text)
    os.replace(staged, out / filename)

# The README's per-request table: one row per request.
by_request: dict[str, list] = {}
for row in rows:
    by_request.setdefault(row[1], []).append(row)
print("| Request | Attempts (UTC) | Result |", file=sys.stderr)
print("|---|---|---|", file=sys.stderr)
for name in names:
    attempts = by_request.get(name, [])
    if not attempts:
        continue
    times = ", ".join(a[3][11:19] for a in attempts)
    codes = sorted({a[6] for a in attempts})
    first = attempts[0]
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
    print(
        f"| `{name}` | {len(attempts)}: {times} | {detail}; {last[7]} unit(s) launched by the request; "
        f"the refusal named {'/'.join(str(x) for x in sorted(running)) or '-'} vCPU running and {min(flight) if flight else '-'} to {max(flight) if flight else '-'} vCPU in flight |",
        file=sys.stderr,
    )
# Cumulative row counts are not additive across retries: the total is the distinct job identities.
launched = set().union(*(launched_jobs(n) | manifest_jobs(n) for n in names))
print(f"{len(rows)} attempts, {len(launched)} distinct units launched")
