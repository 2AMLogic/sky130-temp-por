#!/bin/sh
# Derives the diagnostic DUT netlists of this directory from the pinned grid
# schematic DUT (../../grid/artifacts/schematic-dut.flat.spice, the 114-MOS
# g5v0d10v5 netlist that passes the ss/3.300V/27C ramp at 2.86202 ms).
# Run `sh derive-variants.sh <spec> <out>` from this directory.
#
# <spec> := <base>[+<modifier>]*
#   base:
#     orig                         no model change (the original schematic)
#     swap-all                     nfet/pfet_g5v0d10v5 -> nfet/pfet_01v8 on all
#                                  114 MOS (== ../diagnosis-454-2's 01v8swap)
#     swap-block:<b>[,<b>...]      the substitution only on the MOS whose instance
#                                  name starts with `X.<b>.`; blocks of the flat
#                                  DUT: xbias (35 MOS), xcmp (18), xpor (28),
#                                  xtemp (33)
#     swap-inst:<i>[,<i>...]       the substitution only on the named instances,
#                                  e.g. swap-inst:X.xtemp.XMI1,X.xtemp.XMI2
#   modifiers (applied in order after the base):
#     +idealr                      every sky130_fd_pr__res_xhigh_po instance replaced
#                                  by an ideal resistor: same two terminals, the
#                                  body terminal dropped, value = the zero-bias
#                                  resistance at ss / 27 C measured by res-rnom.cir
#     +ns0                         a 0 V .nodeset on every DUT-scope node (ports and
#                                  all node names of the flat DUT except VSS), inserted
#                                  inside the subckt before `.ends`
#
# The committed copies in dut/ were produced by exactly these pipelines; the
# committed decks differ only in the DUT include line (and, where the README
# says so, in appended probe cards or the `uic` flag).
set -e
SRC=../../grid/artifacts/schematic-dut.flat.spice
SPEC=${1:?spec, e.g. swap-block:xtemp | swap-inst:X.xtemp.XMI1 | swap-all+idealr | orig+ns0}
OUT=${2:?output file}
BASE=${SPEC%%+*}
MODS=${SPEC#"$BASE"}
LIST=

case "$BASE" in
  orig)         MODE=none ;;
  swap-all)     MODE=all ;;
  swap-block:*) MODE=block; LIST=${BASE#swap-block:} ;;
  swap-inst:*)  MODE=inst;  LIST=${BASE#swap-inst:} ;;
  *) echo "unknown base: $BASE" >&2; exit 2 ;;
esac

awk -v mode="$MODE" -v list="$LIST" '
  BEGIN {
    n = split(list, b, ",")
    for (k = 1; k <= n; k++) {
      if (mode == "block") p[k] = "X." b[k] "."
      if (mode == "inst")  want[b[k]] = 1
    }
  }
  /^X[A-Za-z0-9_$.|]* / && /sky130_fd_pr__(n|p)fet_g5v0d10v5/ {
    sel = (mode == "all")
    if (mode == "block") {
      sel = 0
      for (k = 1; k <= n; k++) if (index($1, p[k]) == 1) sel = 1
    }
    if (mode == "inst") sel = ($1 in want)
    if (sel) {
      sub(/sky130_fd_pr__nfet_g5v0d10v5/, "sky130_fd_pr__nfet_01v8")
      sub(/sky130_fd_pr__pfet_g5v0d10v5/, "sky130_fd_pr__pfet_01v8")
    }
  }
  { print }
' < "$SRC" | awk -v mods="$MODS" '
  BEGIN {
    # zero-bias resistance (ohm) at ss / 27 C, from res-rnom.cir, keyed by the
    # L string as written in the DUT netlist (all instances are W = 2)
    rnom["350.0"]    = 3.601335e+05   # xbias.XRT, xbias.XR1
    rnom["4104.0"]   = 4.222273e+06   # xbias.XR2
    rnom["1016.0"]   = 1.045319e+06   # xbias.XRZ
    rnom["7897.44"]  = 8.124989e+06   # xcmp.XRTOP
    rnom["6769.23"]  = 6.964280e+06   # xcmp.XRBOT
    rnom["775.0"]    = 7.973763e+05   # xcmp.XRHYS
    rnom["1000"]     = 1.028858e+06   # xtemp.XRZ
    rnom["119.47"]   = 1.229627e+05   # xtemp.XR1
    rnom["2652.6"]   = 2.729064e+06   # xtemp.XR2
    rnom["450.88"]   = 4.639195e+05   # xtemp.XR2TRIM
    rnom["111.05"]   = 1.143002e+05   # xtemp.XRISO
    idealr = (index(mods, "+idealr") > 0)
    ns0    = (index(mods, "+ns0") > 0)
  }
  function collect() {
    # every node a DUT element names: tokens after the instance name up to the
    # model name. VSS is the ground port and is skipped.
    for (i = 2; i < NF; i++) {
      if ($i ~ /^sky130_fd_pr__/ || $i ~ /^[A-Za-z]+=/) break
      if ($i == "VSS" || $i == "0") continue
      if (!($i in seen)) { seen[$i] = 1; nodes[++nn] = $i }
    }
  }
  idealr && /^X[A-Za-z0-9_$.|]* / && /sky130_fd_pr__res_xhigh_po/ {
    name = $1; sub(/^X/, "R", name)
    l = ""
    for (i = 5; i <= NF; i++) if ($i ~ /^L=/) { l = substr($i, 3) }
    if (!(l in rnom)) { print "no rnom for L=" l > "/dev/stderr"; exit 3 }
    if (ns0) collect()   # same two terminals on the replacement line
    printf "%s %s %s %.6e\n", name, $2, $3, rnom[l]
    next
  }
  ns0 && /^X[A-Za-z0-9_$.|]* / { collect() }
  ns0 && /^\.ends temp_por_top/ {
    line = ".nodeset"
    for (k = 1; k <= nn; k++) {
      line = line " v(" nodes[k] ")=0"
      if (k % 6 == 0) { print line; line = "+" }
    }
    if (line != "+") print line
  }
  { print }
' > "$OUT"
echo "wrote $OUT" >&2
