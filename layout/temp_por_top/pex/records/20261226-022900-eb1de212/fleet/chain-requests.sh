#!/usr/bin/env bash
# Run requests one client at a time: each starts when the previous request's --submit-only has exited 0
# (its --attach may still be polling, which holds no admission).
# usage: chain-requests.sh <chain-log> <name> [<name> ...]
export SCRATCH="${SCRATCH:-/tmp/issue-454-reltol-grid-1226}"
scratch="$SCRATCH"
log="$1"; shift
prev=""
for name in "$@"; do
  if [ -n "$prev" ]; then
    while ! grep -qE '^submit attempt [0-9]+ exit=0' "$scratch/$prev.timeline" 2>/dev/null; do
      if [ -f "$scratch/STOP" ] || [ "$(date -u +%s)" -ge "${DEADLINE_EPOCH:-9999999999}" ]; then
        echo "$(date -u +%FT%TZ) stop while waiting for $prev submit; $name not started" >> "$log"; exit 2
      fi
      sleep 10
    done
  fi
  echo "$(date -u +%FT%TZ) starting $name" >> "$log"
  DEADLINE_EPOCH="${DEADLINE_EPOCH:-9999999999}" setsid nohup bash "$scratch/submit-request.sh" "$name" > "$scratch/runner-$name.out" 2>&1 < /dev/null &
  sleep 5
  prev="$name"
done
echo "$(date -u +%FT%TZ) chain done" >> "$log"
