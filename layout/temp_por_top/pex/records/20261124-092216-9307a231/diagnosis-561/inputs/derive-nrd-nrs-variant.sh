#!/usr/bin/env bash
# Derives the nrd/nrs DUT variant of diagnosis-561 from diagnosis-454-5's
# all-5v netlist (the committed extracted netlist with all 114 MOS model
# names restored to the schematic's set). The variant appends the schematic
# DUT's nrd and nrs to each of the 115 MOS cards, per instance from
# instance-map.tsv, which match-devices.py derives topologically from the
# same two netlists. Nothing else changes: instance order, node names,
# geometry, model names, the parasitic R/C cards and every other byte are the
# all-5v netlist's own. A card's parameters go on its last line, which is
# the continuation line where the card has one.
#
#   derive-nrd-nrs-variant.sh <out> [<src>] [<map>]
#
# <src> defaults to ../../diagnosis-454-5/inputs/temp_por_top.pex.all-5v.spice
# and <map> to ./instance-map.tsv, both relative to this directory. Fails
# unless every MOS card found an entry in the map and exactly 115 were
# rewritten.
set -euo pipefail

out="${1:?output path}"
src="${2:-../../diagnosis-454-5/inputs/temp_por_top.pex.all-5v.spice}"
map="${3:-./instance-map.tsv}"

awk -F'\t' '
  NR == FNR {
    if (FNR > 1 && $1 != "") { nrd[$1] = $6; nrs[$1] = $7; entries++ }
    next
  }
  function flush_card(   i, name, is_mos) {
    if (ncard == 0) return
    is_mos = 0
    for (i = 1; i <= ncard; i++) if (card[i] ~ /sky130_fd_pr__(n|p)fet/) is_mos = 1
    if (is_mos) {
      name = card[1]; sub(/ .*/, "", name)
      if (!(name in nrd)) {
        printf "no nrd/nrs entry for %s\n", name > "/dev/stderr"; failed = 1; exit 1
      }
      card[ncard] = card[ncard] " nrd=" nrd[name] " nrs=" nrs[name]
      rewritten++
    }
    for (i = 1; i <= ncard; i++) print card[i]
    ncard = 0
  }
  /^X/ { card[++ncard] = $0; next }
  /^\+/ { if (ncard == 0) { print; next } card[++ncard] = $0; next }
  { flush_card(); print }
  END {
    flush_card()
    if (rewritten != 115) {
      printf "expected 115 MOS cards, rewrote %d\n", rewritten > "/dev/stderr"; exit 1
    }
    if (entries != 115) {
      printf "instance map has %d entries, expected 115\n", entries > "/dev/stderr"; exit 1
    }
  }
' "$map" "$src" > "$out"
