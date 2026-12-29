#!/usr/bin/env bash
# Read-only: the fleet inventory and the launched klt jobs, about once a minute. Writes nothing to the fleet.
# Stops at $SCRATCH/MONITOR_STOP or END_EPOCH.
# usage: SCRATCH=<dir> KLT_PIN=<commit> fleet-condition.sh
set -u
source "$(dirname "${BASH_SOURCE[0]}")/fleet-common.sh"
need_scratch; need_pin
S="$scratch"
KLT=("${klt_cmd[@]}")
while [ ! -f "$S/MONITOR_STOP" ] && [ "$(date -u +%s)" -lt "${END_EPOCH:-9999999999}" ]; do
  out=$(timeout 90 "${KLT[@]}" sim --list-jobs --format json 2>/dev/null | python3 -c "
import sys,json
try: d=json.load(sys.stdin)
except Exception: print('unreadable'); sys.exit(0)
f=d.get('fleet',{})
jobs=d.get('jobs',[])
ids=[j.get('job_id') for j in jobs]
r=f.get('oldest_reservation_at') or '-'
print(f\"fleet=[inst={f.get('instance_count')}/{f.get('instance_cap')} vcpu_in_use={f.get('vcpus_in_use')} vcpu_headroom={f.get('vcpu_headroom')} reservations={f.get('reservation_count')} headroom={f.get('vcpu_headroom')} oldest_res={r}] jobs={len(jobs)} klt-sim={ids}\")")
  echo "$(date -u +%FT%TZ) $out" >> "$S/fleet-condition.txt"
  sleep 45
done
