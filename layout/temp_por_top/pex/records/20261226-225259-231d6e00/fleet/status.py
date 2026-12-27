#!/usr/bin/env python3
"""One-line-per-unit status of the seventh submit window's scratch directory (read-only)."""
import glob
import json
from collections import Counter

BASE = "/tmp/issue-454-reltol-grid-1226-r7"
REQUESTS = ["ramp-3p630", "ramp-3p300", "ramp-2p970"]
LAUNCHED = ("launched", "done", "collected", "failed", "finished")


def tail(path):
    try:
        return open(path).read().splitlines()[-1]
    except Exception:
        return "(no timeline)"


def units(shard):
    return ",".join(shard.get("units") or [])


for name in REQUESTS:
    s = BASE
    print(f"== {name}: {tail(f'{s}/{name}.timeline')}")
    for leg in ("schematic", "extracted"):
        for mp in glob.glob(f"{s}/{name}/00-request-{name}/{leg}/batch-shards.json"):
            shards = json.load(open(mp)).get("shards", [])
            print(f"   {leg} shards: {dict(Counter(x.get('state') for x in shards))}")
            for x in shards:
                if x.get("state") != "pending":
                    print(f"      {str(x.get('state')):10s} {x.get('job_id')} {units(x)} {(x.get('launched_at') or '')[11:19]}")
        for rec in glob.glob(f"{s}/{name}/00-request-{name}/{leg}/batch-receipt.json"):
            r = json.load(open(rec))
            print(f"   {leg} receipt: {r.get('job_id')} state={r.get('state')} launched={(r.get('launched_at') or '')[11:19]}")
    for mf in glob.glob(f"{s}/{name}/pex-submit.json"):
        m = json.load(open(mf))
        print(f"   manifest: complete={m.get('complete')} legs={[(l.get('side'), l.get('attach'), l.get('sharded')) for l in m.get('legs', [])]}")
