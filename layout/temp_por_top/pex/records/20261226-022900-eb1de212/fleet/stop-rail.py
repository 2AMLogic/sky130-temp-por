#!/usr/bin/env python3
"""Stop one rail's submit client between launch attempts: kill the runner script at once, then the klt client
only while its shard map reads `submitted` (after a capacity refusal, during the backoff sleep), never while a
provisioner invocation is in flight (`launching`): a launch killed mid-invocation would strand the shard.

usage: stop-rail.py <rail> <runner-pid>
"""
import json
import os
import signal
import subprocess
import sys
import time

rail, runner_pid = sys.argv[1], int(sys.argv[2])
root = "/tmp/issue-454-reltol-grid-1226"


def klt_pids() -> list[int]:
    out = subprocess.run(["pgrep", "-f", f"klt pex layout/temp_por_top/temp_por_top.gds layout/temp_por_top/pex/records/20261226-022900-eb1de212/pextb-grid/request-ramp-{rail}.json"], capture_output=True, text=True).stdout.split()
    return [int(p) for p in out]


def provisioner_for_rail(rail: str) -> bool:
    """True while a provisioner `launch` of any of this rail's shards is running (a job id is not needed: the
    shard map directory names the rail's requests, and the provisioner is invoked with --job <id>)."""
    maps = [f"{root}/ramp-{rail}/00-request-ramp-{rail}/{side}/batch-shards.json" for side in ("schematic", "extracted")]
    jobs = []
    for m in maps:
        try:
            jobs += [s["job_id"] for s in json.load(open(m))["shards"]]
        except FileNotFoundError:
            pass
    ps = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout
    return any(f"batch-fleet-provision.sh launch --job {j} " in ps for j in jobs)


def tree(pid: int) -> list[int]:
    kids = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()
    out = [pid]
    for k in kids:
        out += tree(int(k))
    return out


try:
    os.kill(runner_pid, signal.SIGTERM)
    print(f"{time.strftime('%H:%M:%S', time.gmtime())} runner {runner_pid} terminated", flush=True)
except ProcessLookupError:
    print(f"runner {runner_pid} already gone", flush=True)

deadline = time.time() + 900
while time.time() < deadline:
    maps = [f"{root}/ramp-{rail}/00-request-ramp-{rail}/{side}/batch-shards.json" for side in ("schematic", "extracted")]
    states = []
    for m in maps:
        try:
            states += [s["state"] for s in json.load(open(m))["shards"]]
        except FileNotFoundError:
            pass
    pids = klt_pids()
    if not pids:
        print(f"{time.strftime('%H:%M:%S', time.gmtime())} klt client already exited", flush=True)
        break
    if "launching" not in states and not provisioner_for_rail(rail):
        victims = sorted({p for pid in pids for p in tree(pid)})
        for p in victims:
            try:
                os.kill(p, signal.SIGTERM)
            except ProcessLookupError:
                pass
        print(f"{time.strftime('%H:%M:%S', time.gmtime())} killed klt client tree {victims} while states={sorted(set(states))}", flush=True)
        time.sleep(2)
        for p in victims:
            try:
                os.kill(p, signal.SIGKILL)
            except ProcessLookupError:
                pass
        break
    time.sleep(0.2)
else:
    print("timeout: never found a safe moment", flush=True)
