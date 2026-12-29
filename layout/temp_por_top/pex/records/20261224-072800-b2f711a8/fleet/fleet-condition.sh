#!/usr/bin/env bash
# Every 60 s: one line of fleet condition (inventory via klt sim --list-jobs, live admission reservations via S3) to fleet-condition.log.
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 AWS_METADATA_SERVICE_TIMEOUT=10 AWS_METADATA_SERVICE_NUM_ATTEMPTS=8
cd /tmp/issue-454-reltol-grid || exit 1
B=<bucket>
while true; do
  t=$(date -u +%FT%TZ)
  fleet=$(timeout 90 uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt sim --list-jobs --format json 2>/dev/null | jq -r '.fleet | "\(.instance_count)/\(.instance_cap) inst, \(.vcpus_in_use)/\(.vcpu_budget) vCPU"' 2>/dev/null)
  since=$(date -u -d "-11 min" +%FT%TZ)
  timeout 60 aws --region us-east-1 --profile batch-runner-submit s3api list-objects-v2 --bucket $B --prefix _records/_admission/inflight/ --query "Contents[?LastModified>='$since'].Key" --output text 2>/dev/null | tr '\t' '\n' | grep -v "^$" | sort > /tmp/issue-454-reltol-grid/fc-keys.txt
  held=$(grep -c "\.held\." fc-keys.txt)
  released=$(grep -c "\.released\." fc-keys.txt)
  live=$(grep "\.held\." fc-keys.txt | while read k; do r="${k/.held./.released.}"; grep -qxF "$r" fc-keys.txt || echo x; done | wc -l)
  jobs=$(sed 's#.*/##' fc-keys.txt | awk -F. '{print $(NF-1)}' | sort -u | wc -l)
  echo "$t fleet=[$fleet] reservations(11min): held=$held released=$released live=$live live_vcpu=$((live*32)) distinct_jobs=$jobs"
  sleep 60
done
