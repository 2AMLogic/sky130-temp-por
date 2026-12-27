#!/usr/bin/env python3
"""One-line-per-unit status of a submit window's scratch directory (read-only).

usage: status.py --record DIR --scratch DIR

Lists every request the record declares that has a timeline or a run directory in the scratch: the last line of its
timeline, each leg's shards by state and every launched one, each leg's launch receipt and its submit manifest.
A run directory, a timeline or an attempt file of a request the record does not declare is refused.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


declared = load("declared", HERE / "declared.py")
LAUNCHED = ("launched", "done", "collected", "failed", "finished")


def tail(path: Path) -> str:
    try:
        return path.read_text().splitlines()[-1]
    except (OSError, IndexError):
        return "(no timeline)"


def units(shard: dict) -> str:
    return ",".join(shard.get("units") or [])


def status(scratch: Path, name: str) -> list[str]:
    """The lines of one request's status."""
    out = [f"== {name}: {tail(scratch / f'{name}.timeline')}"]
    run = scratch / name
    for leg in ("schematic", "extracted"):
        for mp in sorted(run.glob(f"00-request-{name}/{leg}/batch-shards.json")):
            shards = json.load(open(mp)).get("shards", [])
            out.append(f"   {leg} shards: {dict(Counter(x.get('state') for x in shards))}")
            for x in shards:
                if x.get("state") != "pending":
                    out.append(f"      {str(x.get('state')):10s} {x.get('job_id')} {units(x)} {(x.get('launched_at') or '')[11:19]}")
        for rec in sorted(run.glob(f"00-request-{name}/{leg}/batch-receipt.json")):
            r = json.load(open(rec))
            out.append(f"   {leg} receipt: {r.get('job_id')} state={r.get('state')} launched={(r.get('launched_at') or '')[11:19]}")
    for mf in sorted(run.glob("pex-submit.json")):
        m = json.load(open(mf))
        out.append(f"   manifest: complete={m.get('complete')} legs={[(l.get('side'), l.get('attach'), l.get('sharded')) for l in m.get('legs', [])]}")
    return out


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
        names = [*rails, *corners]
        undeclared = declared.undeclared(scratch, names)
        if undeclared:
            raise declared.Refused(f"{scratch} holds evidence of a request the record does not declare: {', '.join(undeclared)}")
    except declared.Refused as e:
        print(f"refusing to read: {e}", file=sys.stderr)
        return 1
    lines = [line for name in names if (scratch / name).is_dir() or (scratch / f"{name}.timeline").exists() for line in status(scratch, name)]
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
