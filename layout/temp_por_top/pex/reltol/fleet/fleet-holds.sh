#!/usr/bin/env bash
# Read-only: the provisioner's own inventory, which names the admission ledger's reservations (the klt sim
# --list-jobs summary does not), about once every five minutes. Writes nothing to the fleet.
# Stops at $SCRATCH/MONITOR_STOP or END_EPOCH. Each read is kept whole as fleet-status-<utc>.json beside the one-line
# summary in fleet-holds.txt.
# usage: SCRATCH=<dir> PROVISIONER=<path> fleet-holds.sh
#   PROVISIONER  the provisioner's batch-fleet-provision.sh, from a checkout of 2AMLogic/2am
set -u
source "$(dirname "${BASH_SOURCE[0]}")/fleet-common.sh"
need_scratch
[ -n "${PROVISIONER:-}" ] || die "PROVISIONER=<path> is required: the provisioner's batch-fleet-provision.sh (no default)"
P="$PROVISIONER"
[ -x "$P" ] || die "PROVISIONER=$P is not an executable file"
S="$scratch"
while [ ! -f "$S/MONITOR_STOP" ] && [ "$(date -u +%s)" -lt "${END_EPOCH:-9999999999}" ]; do
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  out="$S/fleet-status-$ts.json"
  timeout 120 "$P" status --json --profile batch-runner-submit --region us-east-1 > "$out" 2> "$out.err"
  python3 - "$out" >> "$S/fleet-holds.txt" <<'PY'
import json, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    print("unreadable", sys.argv[1])
    sys.exit(0)
res = d.get("reservations") or []
holds = ["%s/%s/%s/%s" % (r.get("gate"), r.get("kind"), r.get("job_state"), str(r.get("written_at", ""))[:16]) for r in res if not r.get("waiting")]
print("observed=%s inst=%s vcpu_in_use=%s reserved=%s reservations=%s waiting=%s oldest=%s holds=%d [%s]" % (
    d.get("observed_at"), d.get("instance_count"), d.get("vcpus_in_use"), d.get("vcpus_reserved"), d.get("reservation_count"),
    d.get("waiting_launch_count"), d.get("oldest_reservation_at"), len(holds), " | ".join(holds)))
PY
  sleep 280
done
