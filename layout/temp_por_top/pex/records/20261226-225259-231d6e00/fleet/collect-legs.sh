#!/usr/bin/env bash
# Collect every unit of the reltol=1e-4 run that has a result (read-only on the fleet; nothing is re-launched):
#   - one-corner requests: an unsharded leg's job through `klt sim --attach <job id>` (waits for the job);
#   - rails: each leg's shard map through `klt sim --attach <map> --collect-partial` (reads each shard once;
#     units that never ran or are still running read lost_shard).
# usage: collect-legs.sh <scratch> <dest-dir> [wait|now]
#   wait: one-corner legs attach with the request's poll timeout; now: rail legs are read once (collect-partial)
#         and a one-corner leg whose job is not terminal is skipped (its status is written instead).
set -u
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1 AWS_METADATA_SERVICE_TIMEOUT=10 AWS_METADATA_SERVICE_NUM_ATTEMPTS=8
S="$1"   # the directory the submits wrote into
dest="$2"
mode="${3:-now}"
mkdir -p "$dest"
KLT="uvx --from git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7 klt"
log="$dest/collect.log"
say() { echo "$(date -u +%FT%TZ) $*" >> "$log"; }

RAILS="ramp-2p970 ramp-3p300 ramp-3p630"
CORNERS="ramp-2p970-ffn40c ramp-2p970-ff27c ramp-2p970-ssn40c ramp-2p970-tt125c ramp-3p300-ffn40c ramp-3p300-ff27c ramp-3p300-sfn40c ramp-3p300-ss125c ramp-3p630-ffn40c ramp-3p630-ssn40c ramp-3p630-sf27c ramp-3p630-ttn40c ramp-3p630-tt125c ramp-2p970-ff125c ramp-2p970-fsn40c ramp-2p970-fs125c ramp-2p970-fs27c ramp-2p970-sf125c ramp-2p970-sf27c ramp-2p970-ss125c ramp-2p970-ss27c ramp-2p970-ttn40c ramp-2p970-tt27c ramp-3p300-ff125c ramp-3p300-fs125c ramp-3p300-fs27c ramp-3p300-sf125c ramp-3p300-sf27c ramp-3p300-ssn40c ramp-3p300-ss27c ramp-3p300-ttn40c ramp-3p300-tt125c ramp-3p300-tt27c ramp-3p630-ff125c ramp-3p630-ff27c ramp-3p630-fsn40c ramp-3p630-fs125c ramp-3p630-fs27c ramp-3p630-ss125c ramp-3p630-ss27c ramp-3p630-tt27c"

# A launched leg that ends without a report makes this script exit 1; install-collected.py then refuses to place
# the collection, naming the job.
failed=0
say "collect start mode=$mode"
# The launch evidence of every request goes with the collection first, whichever branch below reads the request (and
# if none does): every submit manifest, complete or not, shard map and launch receipt. So no job id is left behind.
forward() { [ ! -f "$1" ] || cp -p "$1" "$2" || { say "COLLECTION FAILED, launch evidence not copied: $1"; failed=1; }; }
for name in $RAILS $CORNERS; do
  [ -d "$S/$name" ] || continue
  forward "$S/$name/pex-submit.json" "$dest/$name.pex-submit.json"
  for leg in schematic extracted; do
    for f in batch-shards.json batch-receipt.json; do
      forward "$S/$name/00-request-$name/$leg/$f" "$dest/$name.$leg.$f"
    done
  done
done
for name in $RAILS; do
  [ -d "$S/$name" ] || continue
  for leg in schematic extracted; do
    m="$S/$name/00-request-$name/$leg/batch-shards.json"
    r="$S/$name/00-request-$name.$leg-request.json"
    [ -f "$m" ] || { say "$name $leg: no shard map"; continue; }
    [ -f "$r" ] || { say "$name $leg: COLLECTION FAILED, shard map without its request"; rm -f "$dest/$name-$leg.klt-sim.report.json"; failed=1; continue; }
    out="$dest/$name-$leg.klt-sim.report.json"
    rm -f "$out"
    timeout 600 $KLT sim "$r" --backend batch --hosts 15 --max-units-per-job 1 --attach "$m" --collect-partial --format json --report-out "$out" -o "$dest/.artifacts-$name-$leg" > "$out.stdout" 2> "$out.stderr"
    rc=$?
    say "$name $leg: klt sim --attach --collect-partial rc=$rc -> $(basename "$out")"
    [ -s "$out" ] || { say "$name $leg: COLLECTION FAILED, no report"; failed=1; }
    cp -p "$r" "$dest/$name.$leg-request.json"
    cp -p "$S/$name/00-request-$name.$leg-dut-testbench.spice" "$dest/$name.$leg-dut-testbench.spice" 2>/dev/null
  done
done
for name in $CORNERS; do
  [ -d "$S/$name" ] || continue
  if [ -f "$S/$name/pex-submit.json" ] && python3 -c "import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get('complete') is True else 1)" "$S/$name/pex-submit.json"; then
    say "$name: manifest complete; klt pex --attach"
    timeout 3300 $KLT pex --attach "$S/$name/pex-submit.json" --format json > "$dest/$name.attach.json" 2> "$dest/$name.attach.stderr"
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
    status=$(timeout 120 $KLT sim --job-status "$job" --format json 2>/dev/null > "$dest/$name-$leg.job-status.json" && python3 -c "import json,sys; d=json.load(open(sys.argv[1])); print(d.get('state'))" "$dest/$name-$leg.job-status.json")
    say "$name $leg: job $job state=$status"
    if [ "$mode" = now ] && [ "$status" != done ] && [ "$status" != failed ]; then say "$name $leg: not terminal, skipped"; failed=1; continue; fi
    out="$dest/$name-$leg.klt-sim.report.json"
    rm -f "$out"
    timeout 3300 $KLT sim "$r" --backend batch --max-units-per-job 1 --attach "$job" --format json --report-out "$out" -o "$dest/.artifacts-$name-$leg" > "$out.stdout" 2> "$out.stderr"
    say "$name $leg: klt sim --attach rc=$? -> $(basename "$out")"
    [ -s "$out" ] || { say "$name $leg: COLLECTION FAILED, no report"; failed=1; }
  done
done
say "collect end failed=$failed"
exit "$failed"
