#!/usr/bin/env bash
# Run requests one client at a time per chain: each starts when the previous request's --submit-only has exited 0
# (its --attach may still be polling, which holds no admission). Chains run side by side, each in its own scratch.
# A runner that exits before its submit succeeds stops the chain with a non-zero exit, the last one included.
# usage: SCRATCH=<dir> RECORD=<record> KLT_PIN=<commit> chain-requests.sh <chain-log> <request> [<request> ...]
set -u
source "$(dirname "${BASH_SOURCE[0]}")/fleet-common.sh"
[ $# -ge 2 ] || die "usage: SCRATCH=<dir> RECORD=<record> KLT_PIN=<commit> chain-requests.sh <chain-log> <request> [<request> ...]"
need_scratch; need_record; need_pin
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || exit 1
mkdir -p "$scratch/att"
log="$1"; shift
for name in "$@"; do declared "$name"; done

# Successful submits on a request's timeline; a resumed request already has some, so wait for one more.
submitted() {
  local n
  n=$(grep -cE '^submit attempt [0-9]+ exit=0' "$scratch/$1.timeline" 2>/dev/null)
  echo "${n:-0}"
}

for name in "$@"; do
  echo "$(date -u +%FT%TZ) starting $name" >> "$log"
  before=$(submitted "$name")
  DEADLINE_EPOCH="${DEADLINE_EPOCH:-9999999999}" setsid nohup bash "$here/submit-request.sh" "$name" > "$scratch/runner-$name.out" 2>&1 < /dev/null &
  pid=$!
  while [ "$(submitted "$name")" -le "$before" ]; do
    if ! kill -0 "$pid" 2>/dev/null; then
      wait "$pid"; rc=$?
      [ "$(submitted "$name")" -gt "$before" ] && break
      echo "$(date -u +%FT%TZ) $name runner exited rc=$rc before submitting, see $scratch/runner-$name.out; chain stopped" | tee -a "$log" >&2
      exit 1
    fi
    if [ -f "$scratch/STOP" ] || [ "$(date -u +%s)" -ge "${DEADLINE_EPOCH:-9999999999}" ]; then
      echo "$(date -u +%FT%TZ) stop while waiting for $name submit; later requests not started" >> "$log"; exit 2
    fi
    sleep "${CHAIN_POLL_S:-10}"
  done
done
echo "$(date -u +%FT%TZ) chain done" >> "$log"
