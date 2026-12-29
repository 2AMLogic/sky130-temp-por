#!/usr/bin/env python3
"""One-line-per-unit status of the fourth submit window's four scratch directories (read-only)."""
import glob
import json
from collections import Counter

BASE = "/tmp/issue-454-reltol-grid-1226-r4"
SCRATCHES = [("r4", "ramp-3p630"), ("r4b", "ramp-3p630-sf125c"), ("r4c", "ramp-3p300-fsn40c"), ("r4d", "ramp-2p970-sfn40c")]
LAUNCHED = ("launched", "done", "collected", "failed", "finished")


def tail(path):
    try:
        return open(path).read().splitlines()[-1]
    except Exception:
        return "(no timeline)"


for d, name in SCRATCHES:
    s = f"{BASE[:-2]}{d}" if d != "r4" else BASE
    print(f"== {d} {name}: {tail(f'{s}/{name}.timeline')}")
    for leg in ("schematic", "extracted"):
        maps = glob.glob(f"{s}/{name}/00-request-{name}/{leg}/batch-shards.json")
        for mp in maps:
            shards = json.load(open(mp)).get("shards", [])
            print(f"   {leg} shards: {dict(Counter(x.get('state') for x in shards))}")
            for x in shards:
                if x.get("state") != "pending":
                    print(f"      {x.get('state'):10s} {x.get('job_id')} {x.get('units')} {(x.get('launched_at') or '')[11:19]}")
        for rec in glob.glob(f"{s}/{name}/00-request-{name}/{leg}/batch-receipt.json"):
            r = json.load(open(rec))
            print(f"   {leg} receipt: {r.get('job_id')} state={r.get('state')} launched={(r.get('launched_at') or '')[11:19]}")
    for mf in glob.glob(f"{s}/{name}/pex-submit.json"):
        m = json.load(open(mf))
        print(f"   manifest: complete={m.get('complete')} legs={[(l.get('side'), l.get('attach'), l.get('sharded')) for l in m.get('legs', [])]}")
