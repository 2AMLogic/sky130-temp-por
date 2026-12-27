#!/usr/bin/env bash
# Collect every unit of the reltol=1e-4 run that has a result (read-only on the fleet; nothing is re-launched):
#   - one-corner requests: an unsharded leg's job through `klt sim --attach <job id>` (waits for the job);
#   - rails: each leg's shard map through `klt sim --attach <map> --collect-partial` (reads each shard once;
#     units that never ran or are still running read lost_shard).
# usage: SCRATCH=<dir> RECORD=<record> KLT_PIN=<commit> collect-legs.sh <dest-dir> [wait|now]
#   SCRATCH   the directory the submits wrote into; its requests are the record's declared ones
#   wait: one-corner legs attach with the request's poll timeout; now: rail legs are read once (collect-partial)
#         and a one-corner leg whose job is not terminal is skipped (its status is written instead).
set -u
source "$(dirname "${BASH_SOURCE[0]}")/fleet-common.sh"
if [ $# -lt 1 ] || [ $# -gt 2 ]; then die "usage: SCRATCH=<dir> RECORD=<record> KLT_PIN=<commit> collect-legs.sh <dest-dir> [wait|now]"; fi
need_scratch; need_record; need_pin
S="$scratch"   # the directory the submits wrote into
dest="$1"
mode="${2:-now}"
refuse_undeclared
rails=("${record_rails[@]}")
corners=("${record_corners[@]+"${record_corners[@]}"}")
mkdir -p "$dest"
log="$dest/collect.log"
say() { echo "$(date -u +%FT%TZ) $*" >> "$log"; }

# A launched leg that ends without a report makes this script exit 1; install-collected.py then refuses to place
# the collection, naming the job.
failed=0
say "collect start mode=$mode"
# The launch evidence of every request goes with the collection first, whichever branch below reads the request (and
# if none does): every submit manifest, complete or not, shard map and launch receipt. So no job id is left behind.
forward() { [ ! -f "$1" ] || cp -p "$1" "$2" || { say "COLLECTION FAILED, launch evidence not copied: $1"; failed=1; }; }
for name in "${rails[@]}" "${corners[@]+"${corners[@]}"}"; do
  [ -d "$S/$name" ] || continue
  forward "$S/$name/pex-submit.json" "$dest/$name.pex-submit.json"
  for leg in schematic extracted; do
    for f in batch-shards.json batch-receipt.json; do
      forward "$S/$name/00-request-$name/$leg/$f" "$dest/$name.$leg.$f"
    done
  done
done
for name in "${rails[@]}"; do
  [ -d "$S/$name" ] || continue
  for leg in schematic extracted; do
    m="$S/$name/00-request-$name/$leg/batch-shards.json"
    r="$S/$name/00-request-$name.$leg-request.json"
    [ -f "$m" ] || { say "$name $leg: no shard map"; continue; }
    [ -f "$r" ] || { say "$name $leg: COLLECTION FAILED, shard map without its request"; rm -f "$dest/$name-$leg.klt-sim.report.json"; failed=1; continue; }
    out="$dest/$name-$leg.klt-sim.report.json"
    rm -f "$out"
    timeout 600 "${klt_cmd[@]}" sim "$r" --backend batch --hosts 15 --max-units-per-job 1 --attach "$m" --collect-partial --format json --report-out "$out" -o "$dest/.artifacts-$name-$leg" > "$out.stdout" 2> "$out.stderr"
    rc=$?
    say "$name $leg: klt sim --attach --collect-partial rc=$rc -> $(basename "$out")"
    [ -s "$out" ] || { say "$name $leg: COLLECTION FAILED, no report"; failed=1; }
    cp -p "$r" "$dest/$name.$leg-request.json"
    cp -p "$S/$name/00-request-$name.$leg-dut-testbench.spice" "$dest/$name.$leg-dut-testbench.spice" 2>/dev/null
  done
done
for name in "${corners[@]+"${corners[@]}"}"; do
  [ -d "$S/$name" ] || continue
  if [ -f "$S/$name/pex-submit.json" ] && python3 -c "import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get('complete') is True else 1)" "$S/$name/pex-submit.json"; then
    say "$name: manifest complete; klt pex --attach"
    timeout 3300 "${klt_cmd[@]}" pex --attach "$S/$name/pex-submit.json" --format json > "$dest/$name.attach.json" 2> "$dest/$name.attach.stderr"
    rc=$?
    say "$name: klt pex --attach rc=$rc"
    [ -s "$dest/$name.attach.json" ] || { say "$name: COLLECTION FAILED, no report"; failed=1; }
    mkdir -p "$dest/$name"
    cp -p "$S/$name/00-request-$name".*-request.json "$S/$name/00-request-$name".*-dut-testbench.spice "$dest/$name/" || failed=1
    continue
  fi
  say "$name: manifest incomplete (pex-submit.json $( [ -f "$S/$name/pex-submit.json" ] && echo present || echo absent )); legs collected one by one"
  for leg in schematic extracted; do
    rec="$S/$name/00-request-$name/$leg/batch-receipt.json"
    r="$S/$name/00-request-$name.$leg-request.json"
    [ -f "$rec" ] || { say "$name $leg: no launch receipt"; continue; }
    job=$(python3 -c "import json,sys; print(json.load(open(sys.argv[1]))['job_id'])" "$rec")
    [ -f "$r" ] || { say "$name $leg: COLLECTION FAILED, job $job without its request"; rm -f "$dest/$name-$leg.klt-sim.report.json"; failed=1; continue; }
    cp -p "$r" "$dest/$name.$leg-request.json"
    cp -p "$S/$name/00-request-$name.$leg-dut-testbench.spice" "$dest/$name.$leg-dut-testbench.spice" 2>/dev/null
    status=$(timeout 120 "${klt_cmd[@]}" sim --job-status "$job" --format json 2>/dev/null > "$dest/$name-$leg.job-status.json" && python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(d.get('state'))" "$dest/$name-$leg.job-status.json")
    say "$name $leg: job $job state=$status"
    if [ "$mode" = now ] && [ "$status" != "done" ] && [ "$status" != "failed" ]; then
      say "$name $leg: not terminal, skipped"
      failed=1
      continue
    fi
    out="$dest/$name-$leg.klt-sim.report.json"
    rm -f "$out"
    timeout 3300 "${klt_cmd[@]}" sim "$r" --backend batch --max-units-per-job 1 --attach "$job" --format json --report-out "$out" -o "$dest/.artifacts-$name-$leg" > "$out.stdout" 2> "$out.stderr"
    say "$name $leg: klt sim --attach rc=$? -> $(basename "$out")"
    [ -s "$out" ] || { say "$name $leg: COLLECTION FAILED, no report"; failed=1; }
  done
done
say "collect end failed=$failed"
exit "$failed"
