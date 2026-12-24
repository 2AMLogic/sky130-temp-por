#!/usr/bin/env bash
# One request of the reltol=1e-4 uic grid (issue #454): submit one unit per job to the batch fleet, then collect with --attach.
# $1 = request name under $record/pextb-grid (e.g. ramp-2p970 or ramp-2p970-sfn40c), $2 = start offset in seconds.
# Re-running the same --submit-only command finishes an interrupted submit without new jobs for recorded shards.
# Stops starting new attempts at $DEADLINE_EPOCH; each attempt waits up to 600 s for capacity.
name="$1"; offset="${2:-0}"
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 AWS_METADATA_SERVICE_TIMEOUT=10 AWS_METADATA_SERVICE_NUM_ATTEMPTS=8
sleep "$offset"
cd /home/ubuntu/GitHub/sky130-temp-por/.loom/worktrees/issue-454 || exit 1
record=layout/temp_por_top/pex/records/20261224-072800-b2f711a8
scratch=/tmp/issue-454-reltol-grid
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt "$@"; }
common=(--deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel" --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn --rename-declared-pins --flatten-schematic --format json)
T="$scratch/$name.timeline"
mkdir -p "$scratch/att"
attempt=0
while [ -f "$scratch/$name.submit.attempt$((attempt+1)).err" ] || [ -f "$scratch/att/$name.attempt$((attempt+1)).err" ]; do attempt=$((attempt+1)); done
echo "runner pid=$$ name=$name start $(date -u +%FT%TZ)" >> "$T"
while true; do
  if [ "$(date -u +%s)" -ge "${DEADLINE_EPOCH:-9999999999}" ]; then echo "deadline reached before attempt $((attempt+1)) $(date -u +%FT%TZ)" >> "$T"; exit 2; fi
  attempt=$((attempt+1))
  echo "submit attempt $attempt start $(date -u +%FT%TZ)" >> "$T"
  klt pex layout/temp_por_top/temp_por_top.gds "$record/pextb-grid/request-$name.json" "${common[@]}" \
    --backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only \
    -o "$scratch/$name.pex.spice" --outdir "$scratch/$name" \
    --envelope-out "$scratch/att/$name.attempt$attempt.env.json" \
    > "$scratch/att/$name.attempt$attempt.out" 2> "$scratch/att/$name.attempt$attempt.err"
  rc=$?
  echo "submit attempt $attempt exit=$rc $(date -u +%FT%TZ)" >> "$T"
  if [ "$rc" -eq 0 ]; then break; fi
  if [ "$attempt" -ge 12 ]; then echo "giving up after $attempt attempts $(date -u +%FT%TZ)" >> "$T"; exit 1; fi
  sleep $((15 + RANDOM % 15))
done
echo "attach start $(date -u +%FT%TZ)" >> "$T"
klt pex --attach "$scratch/$name/pex-submit.json" --format json > "$scratch/$name.attach.json" 2> "$scratch/$name.attach.err"
echo "attach exit=$? $(date -u +%FT%TZ)" >> "$T"
