#!/usr/bin/env python3
"""Summarise the batch fleet's admission ledger as one listing saw it (read-only).

Input: the tab-separated `Key LastModified` rows of
  aws s3api list-objects-v2 --bucket <bucket> --prefix _records/_admission/inflight/ --query 'Contents[].[Key,LastModified]'
Output (stdout): one TSV row per reservation hold the provisioner would count -- a `.held.` key with no `.released.` twin:
  kind  written  profile  instances  vcpu  job  id
`kind` is `preflight` (dated, expires after 600 s), `request` or `unseen` (durable, no TTL).  `--cutoff ISO` drops
dated preflight holds older than the cutoff, as `reservation_live_list` does; durable holds are never dropped.
"""
import re
import sys
from collections import Counter

stamp = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"
pattern = re.compile(rf"^((request-)?{stamp}\.[0-9]+|unseen-i-[A-Za-z0-9-]+)\.(held|released)\.([a-z0-9]+)\.([0-9]+)\.([0-9]+)\.(.+)\.json$")

cutoff = None
args = sys.argv[1:]
if args and args[0] == "--cutoff":
    cutoff = args[1]
    args = args[2:]

held: dict[str, tuple] = {}
released: set[str] = set()
for line in sys.stdin:
    parts = line.rstrip("\n").split("\t")
    if len(parts) != 2:
        continue
    key, written = parts
    m = pattern.match(key.rsplit("/", 1)[-1])
    if not m:
        continue
    ident, _, state, profile, instances, vcpu, job = m.groups()
    if state == "held":
        held[ident] = (written, profile, instances, vcpu, job, ident)
    else:
        released.add(ident)

live = [row for ident, row in held.items() if ident not in released]
rows = []
for written, profile, instances, vcpu, job, ident in live:
    kind = "request" if ident.startswith("request-") else "unseen" if ident.startswith("unseen-") else "preflight"
    if kind == "preflight" and cutoff and written < cutoff:
        continue
    rows.append((kind, written, profile, instances, vcpu, job, ident))
rows.sort()
print("kind\twritten\tprofile\tinstances\tvcpu\tjob\tid")
for row in rows:
    print("\t".join(row))
print(f"# live holds: {len(rows)}; by kind: {dict(Counter(r[0] for r in rows))}; vCPU held: {sum(int(r[4]) for r in rows)}; distinct jobs: {len({r[5] for r in rows})}", file=sys.stderr)
