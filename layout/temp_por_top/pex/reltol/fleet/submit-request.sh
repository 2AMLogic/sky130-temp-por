#!/usr/bin/env bash
# One request of the reltol=1e-4 uic grid (issue #454): submit one unit per job to the batch fleet with the pinned
# client, then collect with --attach. Re-running the same --submit-only command finishes an interrupted submit
# without new jobs for recorded shards.
# usage: SCRATCH=<dir> RECORD=<record> KLT_PIN=<commit> submit-request.sh <request>
#   <request>  a request the record declares under pextb-grid/ (ramp-<rail> or ramp-<rail>-<corner>)
# Stops starting new attempts at $DEADLINE_EPOCH or when $scratch/STOP exists; each launch waits up to 600 s for capacity.
set -u
source "$(dirname "${BASH_SOURCE[0]}")/fleet-common.sh"
[ $# -eq 1 ] || die "usage: SCRATCH=<dir> RECORD=<record> KLT_PIN=<commit> submit-request.sh <request>"
name="$1"
need_scratch; need_record; need_pin
declared "$name"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || exit 1
cd "$(cd "$here/../../../../.." && pwd)" || exit 1   # the repository root, where the block's GDS and the record are
mkdir -p "$scratch/att"
common=(--deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel" --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn --rename-declared-pins --flatten-schematic --format json)
T="$scratch/$name.timeline"
attempt=0
while [ -e "$scratch/att/$name.attempt$((attempt+1)).err" ]; do attempt=$((attempt+1)); done
echo "runner pid=$$ $([ "$attempt" -gt 0 ] && echo '(resumed)') name=$name start $(date -u +%FT%TZ)" >> "$T"
while true; do
  if [ -f "$scratch/STOP" ] || [ "$(date -u +%s)" -ge "${DEADLINE_EPOCH:-9999999999}" ]; then echo "deadline/STOP reached before attempt $((attempt+1)) $(date -u +%FT%TZ)" >> "$T"; exit 2; fi
  attempt=$((attempt+1))
  echo "submit attempt $attempt start $(date -u +%FT%TZ)" >> "$T"
  klt pex layout/temp_por_top/temp_por_top.gds "$record/pextb-grid/request-$name.json" "${common[@]}" \
    --backend batch --max-units-per-job 1 --wait-for-capacity 600 --submit-only \
    -o "$scratch/$name.pex.spice" --outdir "$scratch/$name" \
    --envelope-out "$scratch/att/$name.attempt$attempt.env.json" \
    > "$scratch/att/$name.attempt$attempt.out" 2> "$scratch/att/$name.attempt$attempt.err"
  rc=$?
  echo "submit attempt $attempt exit=$rc $(date -u +%FT%TZ)" >> "$T"
  [ "$rc" -eq 0 ] && break
  if [ "$attempt" -ge 40 ]; then echo "giving up after $attempt attempts $(date -u +%FT%TZ)" >> "$T"; exit 1; fi
  sleep $((10 + RANDOM % 10))
done
echo "attach start $(date -u +%FT%TZ)" >> "$T"
klt pex --attach "$scratch/$name/pex-submit.json" --format json > "$scratch/$name.attach.json" 2> "$scratch/$name.attach.err"
rc=$?
echo "attach exit=$rc $(date -u +%FT%TZ)" >> "$T"
# A report whose simulations errored exits non-zero and is kept; no report at all is a failed collection.
if ! python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if isinstance(d,dict) and "testbenches" in d and "delta" in d and not d.get("backend_failure") and not d.get("unfinished") else 1)' "$scratch/$name.attach.json" 2>/dev/null; then
  echo "attach produced no usable report $(date -u +%FT%TZ)" >> "$T"
  exit "$(( rc != 0 ? rc : 1 ))"
fi
