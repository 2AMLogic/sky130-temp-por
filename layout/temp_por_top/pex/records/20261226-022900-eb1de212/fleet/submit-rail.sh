#!/usr/bin/env bash
# One rail of the reltol=1e-4 uic grid (issue #454): submit one unit per job to the batch fleet with the pinned client.
# Re-running the same --submit-only command finishes an interrupted submit without new jobs for recorded shards.
# $1 = rail (2p970 | 3p300 | 3p630). Stops starting new attempts at $DEADLINE_EPOCH or when /tmp/issue-454-reltol-grid-1226/STOP exists;
# each launch waits up to 600 s for capacity.
rail="$1"
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 AWS_METADATA_SERVICE_TIMEOUT=10 AWS_METADATA_SERVICE_NUM_ATTEMPTS=8
cd /home/ubuntu/GitHub/sky130-temp-por/.loom/worktrees/issue-454 || exit 1
record=layout/temp_por_top/pex/records/20261226-022900-eb1de212
scratch="${SCRATCH:-/tmp/issue-454-reltol-grid-1226}"
mkdir -p "$scratch/att"
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt "$@"; }
common=(--deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel" --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn --rename-declared-pins --flatten-schematic --format json)
T="$scratch/ramp-$rail.timeline"
attempt=0
while [ -e "$scratch/att/ramp-$rail.attempt$((attempt+1)).err" ]; do attempt=$((attempt+1)); done
echo "runner pid=$$ rail=$rail start $(date -u +%FT%TZ)" >> "$T"
while true; do
  if [ -f "$scratch/STOP" ] || [ "$(date -u +%s)" -ge "${DEADLINE_EPOCH:-9999999999}" ]; then echo "deadline/STOP reached before attempt $((attempt+1)) $(date -u +%FT%TZ)" >> "$T"; exit 2; fi
  attempt=$((attempt+1))
  echo "submit attempt $attempt start $(date -u +%FT%TZ)" >> "$T"
  klt pex layout/temp_por_top/temp_por_top.gds "$record/pextb-grid/request-ramp-$rail.json" "${common[@]}" \
    --backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only \
    -o "$scratch/ramp-$rail.pex.spice" --outdir "$scratch/ramp-$rail" \
    --envelope-out "$scratch/att/ramp-$rail.attempt$attempt.env.json" \
    > "$scratch/att/ramp-$rail.attempt$attempt.out" 2> "$scratch/att/ramp-$rail.attempt$attempt.err"
  rc=$?
  echo "submit attempt $attempt exit=$rc $(date -u +%FT%TZ)" >> "$T"
  [ "$rc" -eq 0 ] && break
  if [ "$attempt" -ge 20 ]; then echo "giving up after $attempt attempts $(date -u +%FT%TZ)" >> "$T"; exit 1; fi
  sleep $((15 + RANDOM % 15))
done
echo "attach start $(date -u +%FT%TZ)" >> "$T"
klt pex --attach "$scratch/ramp-$rail/pex-submit.json" --format json > "$scratch/ramp-$rail.attach.json" 2> "$scratch/ramp-$rail.attach.err"
echo "attach exit=$? $(date -u +%FT%TZ)" >> "$T"
