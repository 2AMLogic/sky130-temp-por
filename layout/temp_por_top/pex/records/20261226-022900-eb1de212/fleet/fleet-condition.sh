#!/usr/bin/env bash
# Every 60 s: one line of fleet inventory (klt sim --list-jobs) to fleet-condition.log; stops at STOP or after 10000 s.
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 AWS_METADATA_SERVICE_TIMEOUT=10 AWS_METADATA_SERVICE_NUM_ATTEMPTS=8
cd /tmp/issue-454-reltol-grid-1226 || exit 1
log=/tmp/issue-454-reltol-grid-1226/fleet-condition.log
end=$(( $(date -u +%s) + 10000 ))
while [ "$(date -u +%s)" -lt "$end" ] && [ ! -f /tmp/issue-454-reltol-grid-1226/STOP ]; do
  t=$(date -u +%FT%TZ)
  out=$(timeout 90 uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt sim --list-jobs --format json 2>/dev/null)
  fleet=$(echo "$out" | jq -r '.fleet | "inst=\(.instance_count)/\(.instance_cap) vcpu_in_use=\(.vcpus_in_use) vcpu_reserved=\(.vcpus_reserved // 0) reservations=\(.reservation_count // 0) headroom=\(.vcpu_headroom) oldest_res=\(.oldest_reservation_at // "-")"' 2>/dev/null)
  jobs=$(echo "$out" | jq -r '[.jobs[].job_id] | length' 2>/dev/null)
  mine=$(echo "$out" | jq -r '[.jobs[] | select(.job_id | startswith("klt-sim-")) | .job_id] | join(",")' 2>/dev/null)
  echo "$t fleet=[$fleet] jobs=$jobs klt-sim=[$mine]" >> "$log"
  sleep 60
done
echo "logger exit $(date -u +%FT%TZ)" >> "$log"
