#!/usr/bin/env bash
# Derives the extracted-netlist DUT variants of diagnosis-454-5 from the grid's
# committed extracted netlist. A variant changes MOS model names only: instance
# order, node names, geometry, the parasitic R/C cards and every other byte are
# the extracted netlist's own. Each spec fails unless it rewrote exactly the
# number of lines it expects.
#
#   derive-extracted-variants.sh xmn1-5v <out> [<src>]
#       X$32 only: sky130_fd_pr__nfet_01v8 -> sky130_fd_pr__nfet_g5v0d10v5.
#       X$32 is X.xpor.XMN1's counterpart (NMOS, L = 20 um, W = 0.42 um), the
#       one device ../diagnosis-454-4/ showed to carry the ss abort.
#   derive-extracted-variants.sh all-5v <out> [<src>]
#       all 61 sky130_fd_pr__nfet_01v8 -> sky130_fd_pr__nfet_g5v0d10v5 and all
#       53 sky130_fd_pr__pfet_01v8 -> sky130_fd_pr__pfet_g5v0d10v5: the model set
#       the #467 hvi re-render would extract for the same 114 devices.
#
# <src> defaults to ../../grid/temp_por_top.pex.spice, relative to this directory.
set -euo pipefail

spec="${1:?spec: xmn1-5v | all-5v}"
out="${2:?output path}"
src="${3:-../../grid/temp_por_top.pex.spice}"

case "$spec" in
  xmn1-5v)
    awk '
      /^X\$32 PDN__t0 IBIAS\|ibias__t5 VSS__t110 VSS__t83 sky130_fd_pr__nfet_01v8 L=20$/ {
        if (sub(/sky130_fd_pr__nfet_01v8 /, "sky130_fd_pr__nfet_g5v0d10v5 ")) n++
      }
      { print }
      END {
        if (n != 1) {
          printf "xmn1-5v: expected exactly one X$32 line, rewrote %d\n", n > "/dev/stderr"
          exit 1
        }
      }
    ' "$src" > "$out"
    ;;
  all-5v)
    awk '
      {
        if (sub(/sky130_fd_pr__nfet_01v8/, "sky130_fd_pr__nfet_g5v0d10v5")) n++
        else if (sub(/sky130_fd_pr__pfet_01v8/, "sky130_fd_pr__pfet_g5v0d10v5")) p++
        print
      }
      END {
        if (n != 61 || p != 53) {
          printf "all-5v: expected 61 nfet_01v8 and 53 pfet_01v8 lines, rewrote %d and %d\n", n, p > "/dev/stderr"
          exit 1
        }
      }
    ' "$src" > "$out"
    ;;
  *)
    echo "unknown spec: $spec (xmn1-5v | all-5v)" >&2
    exit 2
    ;;
esac
