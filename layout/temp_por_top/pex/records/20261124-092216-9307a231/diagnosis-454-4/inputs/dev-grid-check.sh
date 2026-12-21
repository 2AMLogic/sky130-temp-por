#!/bin/sh
# Issue #454 diagnosis-454-4: single-device BSIM4 parameter-check grid.
# For one model and one corner, instantiates one device at every (W, L) of the
# grid (wrapper-default instance parameters, Vgs = Vds = Vbs = 0) and runs one
# operating point with ngspice's parameter check ENABLED (no `set ng_nomodcheck`;
# the block testbench carries that setting from sim/spiceinit and it suppresses
# this check). BSIM4 binning evaluates Pclm per instance from (L, W), so a bin's
# centre can pass while a corner of the same bin fails; hence a grid, not bins.
# Prints one line per cell with a Fatal check or an aborted op, then a count.
# Pinned engine (ngspice-47 via the `ngspice` wrapper), pinned PDK, 30 s cap per cell.
#
# Usage: sh dev-grid-check.sh <model-suffix> <corner> <W,list> <L,list>
#   e.g. sh dev-grid-check.sh nfet_01v8 ss 0.42,0.5,1 8,20
M=${1:?model suffix, e.g. nfet_01v8}; C=${2:?corner}; WS=${3:?comma list of W (um)}; LS=${4:?comma list of L (um)}
PDK=~/.ciel/sky130A/libs.tech/combined
S=/tmp/d454-4-grid
mkdir -p "$S"; cd "$S"
N=0; BAD=0
echo "## model sky130_fd_pr__$M corner $C  W=[$WS] L=[$LS]  $(date -u +%FT%TZ)"
for W in $(echo "$WS" | tr ',' ' '); do
  for L in $(echo "$LS" | tr ',' ' '); do
    N=$((N+1))
    T="grid-$M-$C-w$W-l$L"
    cat > "$T.cir" <<EOF
.lib $PDK/sky130.lib.spice $C
.temp 27
XD d g s b sky130_fd_pr__$M L=$L W=$W
VG g 0 0
VS s 0 0
VB b 0 0
VD d 0 0
.op
.end
EOF
    timeout 30 ngspice -b "$T.cir" > "$T.log" 2>&1; RC=$?
    if grep -q '^Fatal' "$T.log"; then
      BAD=$((BAD+1)); printf 'FATAL   W=%-6s L=%-6s : %s\n' "$W" "$L" "$(grep -E '^(Fatal|Checking)' "$T.log" | tr -s ' ' | tr '\n' ' ')"
    elif [ "$RC" -eq 124 ]; then
      BAD=$((BAD+1)); printf 'TIMEOUT W=%-6s L=%-6s : no result in 30 s\n' "$W" "$L"
    elif grep -q 'aborted' "$T.log"; then
      BAD=$((BAD+1)); printf 'ABORTED W=%-6s L=%-6s : op aborted without a Fatal parameter message: %s\n' "$W" "$L" "$(grep -m1 -E 'Warning: singular|Timestep too small' "$T.log" | tr -s ' ')"
    else
      rm -f "$T.cir" "$T.log"
    fi
  done
done
echo "## $N cells, $BAD with a Fatal check, an aborted op or a timeout; failing cells kept under $S"
