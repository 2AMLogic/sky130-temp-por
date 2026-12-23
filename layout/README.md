# layout

Physical layout evidence for sky130-temp-por, built with `klayout-tools`
(`klt`) against the sky130 open PDK. See `layout/pdk.json` for the PDK/tool
pin.

## Evidence regenerated at the pin (issue #243)

All `layout/*` evidence (leaf and sub-block streams, `drc/lvs/extract/erc.json`,
`temp_por_top`) was regenerated with `klt 0.7.1.dev1610+g758c6e224053`, the
`layout/pdk.json` and CI pin. The earlier per-cell statements below that cite
`klt 0.6.0` / `0ce8c64842d9` are the history of how each cell was first closed;
the committed files now come from the pin. Results: DRC 0 violations on every
cell and on `temp_por_top`; LVS `match` everywhere it matched before. The
regeneration shifted hand-declared sub-block ports in
`layout/bias_core/cell.json`, which were re-synced to each sub-block's
`compose.response.json` (otherwise `bias_core` LVS regressed to 45/50).

## Evidence regenerated for sky130 `difftap.10` (issue #643)

`layout/pdk.json`'s pin moved from `0.9.2` / `046ba74652fc` to the git
commit `ae519b7923a1` (`0.10.1.dev489+gae519b7923a1`). That is the earliest
upstream build carrying both halves of the fix: `klt gen bjt_array` drawing
its base well 0.20 um past the base-tie taps instead of 0.15 um
([klayout-tools#9052](https://github.com/2AMLogic/klayout-tools/pull/9052),
merged as `9c7e7241c0c7`), and the curated sky130 deck checking
`difftap.10` as `tap.enclosed.nwell.1`, which asks for 0.18 um
([klayout-tools#9037](https://github.com/2AMLogic/klayout-tools/issues/9037),
merged as `ae519b7923a1`). No tagged release contains either (`v0.10.0`
predates both), so this pin is a commit, not a PyPI version: install it with
`uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt …`
or a worktree venv, never by changing a shared host's `klt`.

Checked against the new deck, the streams committed at the old pin read 15
`tap.enclosed.nwell.1` edge pairs in `bias_core.gds` (5 in
`bias_core_xq1_xqr`'s array, 10 in `bias_core_pnp8_leg`'s) and 28 in
`temp_por_top.gds` (the same 15 plus 13 from `temp_core`: 3 in its own 1x1
`bjt_array` and 10 in its placed `pnp8_leg`). All
three `klt gen bjt_array` calls in the repo carry the defect, so all three
streams were regenerated and every cell containing them re-composed
bottom-up with `layout/bin/compose-cell.py` at the pin:

| Cell | DRC | LVS |
|---|---|---|
| `bias_core_xq1_xqr` | clean, 0 violations (42 rules) | `match` 2/2 devices, 3/3 nets |
| `bias_core_pnp8_leg` | clean, 0 violations (42 rules) | `match` 8/8, 2/2 |
| `temp_core` | clean, 0 violations (98 rules) | `match` 48/48, 24/24 |
| `bias_core` | clean, 0 violations (110 rules) | `match` 51/51, 27/27 |
| `temp_por_top` | clean, 0 violations (115 rules) | `match` 154/154, 71/71 |

`tap.enclosed.nwell.1` is among the rules checked on all five, and every
`drc.json` is field-identical to the `0.9.2` evidence outside provenance
and coverage. LVS is `match` everywhere with the same `status`,
`mismatch_count` and `error_count`; `counts` is identical except at
`temp_por_top`, where `counts.pins` moves 10 -> 9 because a label-promoted
sub-circuit pin (`NC|ec` on `temp__temp_core`) is now scoped as an
instance-internal net -- see `layout/temp_por_top/README.md`. The newer
envelopes also carry fields `0.9.2` did not write (`pin_set_difference`,
`device_parameter_coverage`, `dead_metal_summary`, an explicit `warnings`
list), and report `body_verification` differently for the two PNP-only
cells: `verified` at `0.9.2` with nothing inspected is now `unchecked`,
"no MOS device was eligible for the body check". None of it changes a
verdict.
`compose-cell.py --check` reports "rebuild matches committed evidence" for
each cell.

**What else moved, stated plainly.** Each base well grows 0.05 um per side
(measured with the rule's own expression, `nwell.enclosing_check((tap -
uhvi) & nsdm, 180)`: 5 / 10 / 3 edge pairs on the old arrays, 0 on the new
ones at 199 nm). Both PNP cells keep their port positions and generator-reported
bounding boxes. In `bias_core_pnp8_leg`, rerouting a stub raised the upper
edge of the drawn metal from 10.085 to 10.210 um. Both `bias_core` and
`temp_core` now read this instance's bounds from its GDS for placement and
clearance checks.

Re-composing `temp_core` at this build also picked up two
generator changes unrelated to `difftap.10`: `klt gen res_array`
(`flavor: xhigh`) extends each end contact by 1.77 um (sky130 `licon.1c` /
`li.5`), which moves the five resistor ports and grows the cell from
2794.11 to 2797.65 um wide, and `klt gen cap_array` moves the MiM
top-plate stub 0.5 um. `gen-compose` then re-drew the legs landing on those
moved ports and the two stub escape legs of `bias_core_pnp8_leg` (now
anchored on `Q5_B` / `Q7_E` instead of `COLL_E` / `Q3_E`, both shorter).
In `temp_core`, the compose response flags the 0.21 um gap between `cc`
and `rz` in both directions. Using the drawn bounds of `pnp8` also exposes
a 0.39 um gap to `rz`, below its 0.40 um clearance hint. The sky130 DRC
reports zero violations.

The other leaf streams were **not** regenerated and still record the build
that produced them: `bias_core_mirror_amp`, `bias_core_passives`,
`bias_core_settle_flag`, `bias_core_startup`, `por_comparator` and
`por_output_chain`. Read-only `--check` runs at the new pin show no DRC,
extract or LVS verdict drift for any of them; only `bias_core_passives` and
`por_comparator` would grow their bbox (the same resistor/cap change), so
they embed unchanged and clean in the re-composed parents.

Refreshed with the redrawn GDS: `erc.json` for `bias_core` and
`temp_por_top` (both still `erc_status: clean`, 0 findings, same islands),
`bias_core/pad-island-census.json` (still `ok`, 15 nets one island each),
the T1 item-2 attestation, the manifest pins and the signoff report (see
`manifests/README.md`). Not refreshed, and now stale against the current
streams: the `downstream-check.*` files of the regenerated cells and the
append-only `pex/` records.

## Evidence regenerated with the 5 V `hvi` marker (issue #467)

Every 5 V MOS in the block now carries sky130's `hvi` (75/20) thick-oxide
marker, and every cell that holds one compares MOS flavour in LVS
(`lvs.options.compare_mos_flavour`). The pin did not move: `ae519b7923a1`
already contains the marker fix
([klayout-tools#6185](https://github.com/2AMLogic/klayout-tools/pull/6185)).
Each `mos_array` and each n-well `guard_ring` sets `voltage_flavor: "hvi"`;
`por_output_chain`'s native `massist` keeps `nvt`.

| Cell | DRC | LVS, flavour compared |
|---|---|---|
| `por_comparator` | clean, 0 violations (96 rules) | `match` 21/21 devices, 15/15 nets |
| `por_output_chain` | clean, 0 violations (114 rules) | `match` 34/34, 18/18 |
| `bias_core_mirror_amp` | clean, 0 violations (69 rules) | `match` 15/15, 13/13 |
| `bias_core_settle_flag` | clean, 0 violations (69 rules) | `match` 11/11, 11/11 |
| `bias_core_startup` | clean, 0 violations (69 rules) | `match` 9/9, 10/10 |
| `temp_core` | clean, 0 violations (101 rules) | `match` 48/48, 24/24 |
| `bias_core` | clean, 0 violations (113 rules) | `match` 51/51, 27/27 |
| `temp_por_top` | clean, 0 violations (115 rules) | `match` 154/154, 71/71 |

`nwell.enclosed.hvi.1` is among the rules checked on all eight. In
`temp_por_top.gds` all 119 gate regions lie inside `hvi`. Changing one
reference card's flavour in a scratch copy turns the match into a mismatch
(tried on `temp_por_top`, `bias_core`, `temp_core` and `por_comparator`), so the
compare does see flavour.

Three things moved besides the marker:

- **`temp_core`'s PMOS row is wider.** The marker narrowed the n-well gaps to
  1.22 um against a 1.27 um rule, so each column sits 0.06 um further from its
  neighbour than before. The top's ERC spec names two of those wells by their
  boxes, which were re-measured.
- **`bias_core_startup`'s `vss` and `por_comparator`'s `SNSB` have new
  waypoints.** One leg of each was refused at this pin, and `gen-compose` joined
  the net another way without failing. In `bias_core_startup` that path shorted
  `PG` to `VSS` once `bias_core` was composed, with DRC clean. When a leaf is
  re-rendered, read `nets[].legs[].routed` as well as the net's own `routed`,
  and read the parent's LVS net count as well as its DRC verdict.
- `por_comparator` picked up the longer `res_array` end contacts described for
  `temp_core` above.

`bias_core_passives` was left alone. It has no transistors, and re-rendering it
at this pin moves its resistor ends away from the routes `bias_core` lands on
them. It and the two PNP cells keep their streams. `compose-cell.py --check`
reports "rebuild matches committed evidence" for the eight cells above.

Refreshed with the redrawn streams: `erc.json` for `bias_core` and
`temp_por_top` (both `erc_status: clean`, 0 findings),
`bias_core/pad-island-census.json` (`ok`), the `downstream-check.*` files of the
four re-rendered cells that have them, the comparator's `klt pex` report
(`por_comparator/pex/klt-pex.hvi.report.json`, `model_mismatch: null`), the T1
item-2 attestation, the manifest pins and the signoff report. The older `pex/`
reports and records are append-only and describe the unmarked streams.

## `klt` version pin: the commit, not the semver, is authoritative (issue #51)

`layout/pdk.json` carries two fields for the `klt` build this evidence was
generated/verified against: `klt_version_pin` (the full `version` string
`klt version --format json` reports, e.g. `0.4.0+gba213c617b4e`) and
`klt_commit_pin` (just the `git_commit` half of that same build, e.g.
`ba213c617b4e`). **`klt_commit_pin` is the one that actually identifies the
build** — the leading semver is not reliable on its own. The same commit can
be packaged under more than one semver (a local `+g<hash>` build bumps
`package_version` independently of `git_commit`), and the reverse has also
been observed in a churning toolchain (`klt_version_pin` moving *backwards*
in semver order between sessions while `open_pdks_commit` held still — see
`2AMLogic/sky130-trng`'s own `layout/pdk.json` `_comment` for a worked
example). A host whose installed `klt` happens to share a semver prefix with
the pin but not the commit is still stale, and vice versa.

`layout/bin/_klt_common.py`'s `check_klt_pin()` runs `klt version --format
json` once per `layout/bin/compose-cell.py` invocation and compares the
installed build's `git_commit` against `klt_commit_pin`. A mismatch prints a
**warning**, not a hard failure — the pin is "a provenance pin, not a hard
gate" (`layout/pdk.json`'s own `_comment`), and re-verifying against a newer
`klt` is expected to happen and should simply update the pin plus the
affected evidence directories together. The point of the warning is to make
a stale install self-report plainly, up front, instead of surfacing many
steps later as a confusing "unrecognized key(s)" error deep inside a `klt
gen-compose` call the way it did in issue #51 — at that point the installed
`klt` predated `connectivity[].layer_role` entirely and simply did not
recognize the key.

**Status (issue #30, this increment): the recipe lands, proven on a real
`bias_core` sub-block.** `layout/bin/compose-cell.py` and
`layout/bin/_klt_common.py` are ported byte-for-byte from
[`2AMLogic/sky130-trng`](https://github.com/2AMLogic/sky130-trng)'s own
`layout/bin/` (a shared, design-agnostic driver for the
`klt gen` → `klt gen-compose` → `klt drc` → `klt extract` → `klt lvs` chain —
see that script's own module docstring for the full contract).
`compose-cell.py` still cites two of `sky130-trng`'s own issue numbers,
`#22` and `#27` — those refer to *that* repo's history. Every other issue
number in the file is this repo's own (`#97`, `#110`) or names its tracker
in text (`#1189`, `klayout-tools#1492`, `klayout-tools#2335`,
`klayout-tools#2336` — all klayout-tools).
`_klt_common.py`'s docstring cites none of `sky130-trng`'s: after #44 and
#47 the only issue number it cites is this repo's own #51. Don't assume the
two scripts still match, or that a number listed here is still cited:
re-check with `grep -nE '#[0-9]+\b' layout/bin/*.py`, read the matched
lines, and check the introducing commit's `Loom-Story` trailer before
assuming which tracker a bare number belongs to.
`layout/bias_core_pnp8_leg/` and `layout/bias_core_xq1_xqr/` are
new to this repo.

## `bias_core_pnp8_leg`: the first real sub-block

[`layout/bias_core_pnp8_leg/`](bias_core_pnp8_leg/README.md) lays out
`design/netlist/bias_core.spice`'s `XQ8A..XQ8H` device group — the "8:1 PNP
emitter-count ratio" leg `design/bias_core.md`'s sizing section describes —
as a standalone proof cell, using `klt gen bjt_array`'s common-centroid
matched-array generator (one call draws the whole matched, guard-ringed
group; no manual multi-block placement the way a digital gate needs).

**`klt drc`: clean, 0 violations.** **`klt extract`: 8 devices, 2 nets.**
**`klt lvs` against `design/netlist/bias_core.spice`'s own device cards:
match** (8/8 devices, 2/2 nets, as of issue #30's `klt 0.6.0` toolchain
bump) — with six disclosed `device.parameter_excluded` warnings (the `PNP`
class scoped to compare only `NE`, excluding `AB`/`AC`/`AE`/`PB`/`PC`/`PE`).
The collector-ring-to-`VSS` strap the schematic's own device cards require
(`XQ8A VSS VSS EC ...` — collector and base both explicitly tied to `VSS`)
is now landed through the array's own `COLL_E` tap; the gap it previously
hit was a real `klt gen-compose`/`klt extract` limitation, not a cell.json
bug — see "Known klt gaps hit building this recipe" below,
[`2AMLogic/klayout-tools#1894`](https://github.com/2AMLogic/klayout-tools/issues/1894)
→ #2008 → #2312 (resolved by PR #2320, in the pinned `klt 0.6.0`).

Issue #61 added `pins[]` promotions for `ec` and `vss` (this cell had none
at all before), via a `params.ring_gap_side` opening in the collector ring —
device count, net count, LVS verdict, and the extracted netlist's own
`sha256` are all unchanged by it. See that cell's own README.

## `bias_core_xq1_xqr`: the matching 1x reference PNPs (issue #36, part of #34)

[`layout/bias_core_xq1_xqr/`](bias_core_xq1_xqr/README.md) lays out
`design/netlist/bias_core.spice`'s `XQ1` and `XQR` devices — the matching 1x
reference unit for `bias_core_pnp8_leg`'s 8:1 group, and the separate
`VREF`-leg unit, respectively — as a second standalone proof cell, using one
shared-ring `klt gen bjt_array` call (`rows=1 cols=2 ratio=1`) rather than
two independently-ringed blocks (bussing a net between two closed guard
rings does not route — see that cell's own README "Routing" section).

**`klt drc`: clean, 0 violations.** **`klt extract`: 2 devices, 3 nets.**
**`klt lvs` against `design/netlist/bias_core.spice`'s own device cards:
match** (2/2 devices, 3/3 nets, as of issue #30's `klt 0.6.0` toolchain
bump, with the same six disclosed `PNP` parameter exclusions as
`bias_core_pnp8_leg`): the `COLL_E` collector strap that
[`2AMLogic/klayout-tools#1894`](https://github.com/2AMLogic/klayout-tools/issues/1894)
→ #2008 → #2312 used to block now lands (resolved by PR #2320, in the
pinned `klt 0.6.0`).

Issue #61 added a `pins[]` promotion for `vss` alongside the existing
`na`/`er`, via the same `params.ring_gap_side` opening technique — device
count, net count, LVS verdict, and the extracted netlist's own `sha256` are
all unchanged by it. See that cell's own README.

## `bias_core_passives`: the bias/ratio resistors and Miller caps (issue #37, part of #34)

[`layout/bias_core_passives/`](bias_core_passives/README.md) lays out
`design/netlist/bias_core.spice`'s `XRT`/`XR1`/`XR2`/`XRZ`/`XCC`/`XCOK`
device group — the bias/ratio resistor network (4x
`sky130_fd_pr__res_xhigh_po`, each its own distinct length) and Miller
compensation caps (2x `sky130_fd_pr__cap_mim_m3_1`) — as a third standalone
proof cell, using one single-instance `klt gen res_array`/`cap_array` call
per device (no matched array: none of these 6 devices are meant to match
each other).

**`klt drc`: clean, 0 violations.** **`klt extract`: 6 devices, 11 nets.**
**`klt lvs` against `design/netlist/bias_core.spice`'s own device cards:
mismatch** (4/6 devices, 7/11 nets as of issue #30's `klt 0.6.0` toolchain
bump — improved from 0/6 devices, 0/11 nets; every resistor and
resistor-touching net now matches, leaving exactly the two MiM caps and
their 4 cap-touching nets unmatched) — **not** the `bias_core_pnp8_leg`/
`bias_core_xq1_xqr` collector-strap gap (confirmed: this device group's own
`VSS`↔`vsubs` naming makes no difference to the result). Two different,
newly-found `klt lvs`/`klt extract` gaps block it instead — see that cell's
own README "Verification" section for the full diagnosis,
[`2AMLogic/klayout-tools#1907`](https://github.com/2AMLogic/klayout-tools/issues/1907)
and
[`2AMLogic/klayout-tools#1908`](https://github.com/2AMLogic/klayout-tools/issues/1908).

**Update (issue #81): `klt lvs` now reads `match`, with 6/6 devices and
11/11 nets.** Two things changed together. The `klt` pin moved to
`0ce8c64842d9`. `layout/bin/compose-cell.py` now passes the deck on the
`klt lvs` request's layout side, so the bare-mode 3-terminal resistor `X`
cards that `klt extract` writes (klayout-tools#2336) read back as
resistors instead of unmatched subcircuit stubs. The two MiM caps match
too. The `R=0`/`C=0` reference placeholders remain, so the match is
topology only (see that cell's README).

## `bias_core_settle_flag`: the settle-flag output stage (issue #39, part of #34)

[`layout/bias_core_settle_flag/`](bias_core_settle_flag/README.md) lays out
`design/netlist/bias_core.spice`'s `XMPOK`/`XMOKA`/`XMOKB`/`XMOL1`/`XMOL2`/
`XMOKC`/`XMOK2`/`XMOK2P`/`XMO1P`/`XMO1N`/`XMOKH` device group — the settle-flag
comparator/driver chain that produces `bias_core`'s own `BIAS_OK` output, 11
devices (6x `sky130_fd_pr__pfet_g5v0d10v5` + 5x
`sky130_fd_pr__nfet_g5v0d10v5`, no two of them the same size) — as a fourth
standalone proof cell: a two-row CMOS floorplan (NMOS row, signal channel,
PMOS row) with per-device `guard_ring` body-tie islands abutted at a 0.10um
nwell overlap, and all eight routed nets split across three metal planes by
`connectivity[].layer_role` so the whole cell composes in a single
`klt gen-compose` pass.

**`klt drc`: clean, 0 violations.** **`klt extract`: 11 devices, 11 nets, 11
pins.** **`klt lvs` against `design/netlist/bias_core.spice`'s own device
cards: `match` — 11/11 devices, 11/11 nets, 11/11 pins, 0 mismatches.** This
is **the first sub-block in this repo to reach a full LVS match**: none of
the three gaps blocking the sibling cells touches a MOS device, so this group
was free to go the whole way.

Its first renders carried no `hvi` marker, which no step of the chain could see
([klayout-tools#1912](https://github.com/2AMLogic/klayout-tools/issues/1912)).
Since #467 the marker is drawn, its rules are checked and LVS compares the
flavour.

## `bias_core_startup`: the startup kick chain (issue #38, part of #34)

[`layout/bias_core_startup/`](bias_core_startup/README.md) lays out
`design/netlist/bias_core.spice`'s `XKS0..XKS4`/`XKA`/`XKAN`/`XKPD`/`XKICK`
device group — a 5-stage diode-connected NFET stack (`XKS0..XKS4`, chained
`VDD -> KS1 -> KS2 -> KS3 -> KS4 -> NKG`) plus the kick node's own
PFET/NFET pull-down network (`XKA`/`XKAN`/`XKPD`) and the NFET that injects
the kick pulse onto `PG` (`XKICK`) — as a fifth standalone proof cell, all 9
devices `sky130_fd_pr__nfet_g5v0d10v5`/`sky130_fd_pr__pfet_g5v0d10v5`: one
long single-row floorplan with per-net `connectivity[].layer_role`
(`bias_core_settle_flag`'s own technique) moving one bundle net (`nkm`) to a
second metal plane so it clears another net's own li1 detour.

**`klt drc`: clean, 0 violations.** **`klt extract`: 9 devices, 10 nets.**
**`klt lvs` against `design/netlist/bias_core.spice`'s own device cards:
`match` — 9/9 devices, 10/10 nets, 10/10 pins, 0 mismatches.** The second
sub-block in this repo (after `bias_core_settle_flag`) to reach a full LVS
match — none of these 9 devices are the `sky130_fd_pr__pnp_05v5_W3p40L3p40`
device `2AMLogic/klayout-tools#1894` blocks, so this group was free to go
the whole way. Its `hvi` marker is drawn since #467.
An earlier draft hit a new, distinct `gen-compose` gap — promoting several
of an earlier stage's `pins[]` ports through a bundle net at a different
`routing.layer_role` via a `"stages"`/`blocks[].from_stage` two-pass
composition reproducibly failed via-drop with spurious same-layer spacing
violations, where the identical ports routed directly in a single pass with
a per-net `layer_role` did not — filed as
[`2AMLogic/klayout-tools#1917`](https://github.com/2AMLogic/klayout-tools/issues/1917);
see that cell's own README for the full repro. Not blocking: the single-pass
technique is what landed.

## `bias_core_mirror_amp`: the current-mirror + error-amp stack (issue #35, part of #34)

[`layout/bias_core_mirror_amp/`](bias_core_mirror_amp/README.md) lays out
`design/netlist/bias_core.spice`'s `XMP1`/`XMP2`/`XMP3`/`XMPBN`/`XMBN`/
`XMBN2`/`XMBP`/`XMPIB`/`XMPT`/`XMI1`/`XMI2`/`XML1`/`XML2`/`XMS2N`/`XMS2P`
device group — the four PFET mirror legs off `PG`, the NFET/PFET bias-mirror
pair that sets `NBG`/`PB`, the `PB`-gated bias-current outputs (`IBIAS`,
`NT`), and the PFET-input error amp with its NFET mirror load and the
`XMS2N`/`XMS2P` pair that closes the loop back onto `PG` — as a sixth
standalone proof cell, 15 devices (10x `sky130_fd_pr__pfet_g5v0d10v5` + 5x
`sky130_fd_pr__nfet_g5v0d10v5`). Same two-row CMOS shape as
`bias_core_settle_flag`, scaled up: a 10-wide PMOS row on a 9.0um column
pitch with a per-device `guard_ring` nwell tap island abutted at the same
0.10um nwell overlap, a 5-wide NMOS row, and nine routed nets split across
three metal planes by `connectivity[].layer_role` — plus, for `n2`, two
planes within one net by `connectivity[].legs[].layer_role`, the first use
of the per-*leg* form in this repo.

**`klt drc`: clean, 0 violations.** **`klt extract`: 15 devices, 13 nets.**
**`klt lvs` against `design/netlist/bias_core.spice`'s own device cards:
`match` — 15/15 devices, 13/13 nets, 13/13 pins, 0 mismatches.** The third
sub-block in this repo to reach a full LVS match, and the largest. Its `hvi`
marker is drawn since #467.
No new tool gap was hit building it.

## Known klt gaps hit building this recipe

Filed generically at
[`2AMLogic/klayout-tools#1894`](https://github.com/2AMLogic/klayout-tools/issues/1894)
per this repo's CLAUDE.md friction protocol (describing the tool gap, not
this design). Two related findings, both isolated with reduced repro cells
(an 8-unit `bjt_array`, `rows=2 cols=4 ratio=8 common_centroid
add_collector_ring=true`, with two same-block self-nets — a base bus and an
emitter bus, `routing.cross_block_layer_role` configured per
`docs/cli/gen-compose.md`'s own worked example for exactly this shape):

1. **A `bjt_array` collector-ring port (`COLL_N`/`COLL_S`/`COLL_E`/`COLL_W`,
   declared on the diffusion role, not `li1`) never receives a real
   `licon`/`mcon` contact from `klt gen-compose`'s via-drop, at any
   `routing.layer_role` tried.** The leg reports `routed: true`, and at the
   `"metal2"`/`"metal3"` role pair `klt drc` reports clean — but `klt
   extract` always recovers the collector as a separate, unstrapped `vsubs`
   node, never merged with the net it was wired to. (The diffusion region
   itself *is* correctly extracted as one shared node across all 8 units —
   confirming the guard ring's own physical continuity — only the strap up
   to routing metal is missing.) At the base `"metal"` (`li1`) role, the
   *same* connectivity additionally produces 10 reproducible `li1.space.1`
   violations from routing to `COLL_*` alone (no second net involved).
2. **Routing that same collector-ring net *and* a second same-block net
   (the emitter bus) together, at the `"metal2"`/`"metal3"` role pair,
   silently shorts the two unrelated nets together** — `klt extract` merges
   the base and emitter nodes into one — while `klt gen-compose` still
   reports both nets fully `routed: true` and `klt drc` still reports clean.
   Excluding the collector-ring pins from the base net's connectivity (this
   repo's own shipped `cell.json`) avoids this; the base and emitter nets
   then extract correctly separate, per-device, matching the schematic
   exactly.

**Update (issue #61) — #1894 is fixed upstream, but the pinned `klt` predates
the fix.** The issue **closed as COMPLETED on 2026-09-16**, by
[PR #1930](https://github.com/2AMLogic/klayout-tools/pull/1930) (merged
`2026-09-16T06:44:04Z`), and the fix is a *real* one, not just a guard:
`_resolve_via_drop_layer()` gained a diffusion-role branch that drops
through the deck's contact to `metals[0]` and ladders up, so a `COLL_*` port
now receives an actual `licon`/`mcon` contact instead of falling through to
"already covered, nothing to do". Finding 2 follows from finding 1 and is
covered by the same fix.

**Update (issue #30, 2026-09-23) — the strap gap is closed for real, under
the `klt 0.6.0` pin.** #1930's fix did not survive direct reproduction (a
wired `routed: true` strap still extracted as an unmerged `vsubs` node), so
the gap was re-filed with byte-exact repros as
[#2008](https://github.com/2AMLogic/klayout-tools/issues/2008) (closed by
an investigation that found no repro) and then
[#2312](https://github.com/2AMLogic/klayout-tools/issues/2312), closed by
[PR #2320](https://github.com/2AMLogic/klayout-tools/pull/2320) (merged
`2026-09-22T18:10:31Z`, commit `ba1039d4`): the collector ring is drawn on
the `tap` role extraction uses to unify substrate ties, so the strap is
electrically recognized. `layout/pdk.json` then pinned `klt 0.6.0`
(`c622e8addb36`, which contains that fix; issue #81 later moved the pin to
`main` @ `0ce8c64842d9` for the met3–met5 routing roles of
klayout-tools#2738), every `layout/*/` evidence
directory is regenerated against it, and both PNP cells strap `vss` through
their array's own `COLL_E` tap: their `klt extract` drops the separate
`vsubs` node (8 devices / 2 nets, and 2 devices / 3 nets respectively) and
their `klt lvs` reads `match` — with six disclosed
`device.parameter_excluded` warnings each (the `PNP` class scoped to
compare only `NE`, excluding `AB`/`AC`/`AE`/`PB`/`PC`/`PE`, via
`compose-cell.py`'s new `lvs.options` pass-through — the sky130
fixed-geometry `AE` gap, filed generically as
[#2335](https://github.com/2AMLogic/klayout-tools/issues/2335)). Findings 1
and 2 above are the *historical* record of the pre-fix behavior; they no
longer describe the committed evidence.

**Update (issue #56):** the installed `klt` build also actively *detects* a
closed guard/collector ring and refuses any leg targeting one of the
array's own non-tap ports (`Q*_B`/`Q*_E`) once that block also carries an
unopened `TAP_*`/`COLL_*` ring — "a route to its non-tap port would cross
the ring's own metal loop and merge this net with the ring's tap net"
(citing this same issue #1527 that #56's own `na`/`pg`/`pb`/`vdd`/`vss`/`n2`
promotions on `bias_core_mirror_amp`/`bias_core_settle_flag` hit and
resolved with a west-edge metal stub). That fix does not transfer here: the
rejection fires on the very *first* leg leaving the block, before any
question of tap-point placement, because `bjt_array`'s ring had no
`GAP_*` opening (`params.ring_gap_side` unset in both cells) — a
defensive improvement (this is exactly the silent-short failure mode
finding 2 above describes, now caught instead of silently drawn), but it
meant `bias_core_pnp8_leg`'s `ec`/`vss` and `bias_core_xq1_xqr`'s `vss` —
all of which the design's own device cards route outside this device
group — had no `pins[]` promotion, and #56 could not add one without either
the upstream collector-strap fix or a `ring_gap_side` floorplan change to
one (or both) of these cells.

**Resolved by issue #61, via the floorplan route.** Since the upstream fix
is merged but not installed (above), both cells were regenerated with a
`params.ring_gap_side: "N"` opening and their nets promoted out through it
— `ec`/`vss` on `bias_core_pnp8_leg`, `vss` on `bias_core_xq1_xqr`. Both
cells' extracted netlists come back **byte-identical** to their pre-#61
committed evidence (same `sha256`, same device/net/pin counts, same LVS
verdict), so the opening merged nothing; and both promotions are verified
downstream by `layout/bin/check-promotion.py` (`unrouted_nets: []`, clean
downstream `klt drc`). Each cell's own README documents the opening and
what it costs — the ring is now a C-shaped conductor, so its isolation is
interrupted for the width of the opening. Revisit and close the rings again
once `klt` is upgraded past #1930.

Two more, both found building `layout/bias_core_settle_flag/` (the first MOS
cell in this repo) and both filed the same way:

3. **`klt gen` drew no thick-oxide/medium-voltage marker on the sky130
   family at any pin this recipe was built under**, for any `voltage_flavor`
   value, even though the curated sky130 *extraction* deck declares the
   matching `MOSFlavour(marker=(75, 20),
   flavour="hvi")` and `pdk_models` binds it to the real `g5v0d10v5`
   subcircuits. Since no `klt drc` rule read `hvi`, and `klt lvs` mapped both
   flavours onto one device class, a 5V design drawn in the 1.8V domain
   passed the whole chain clean —
   [`2AMLogic/klayout-tools#1912`](https://github.com/2AMLogic/klayout-tools/issues/1912).
   This was an open caveat on both of this repo's LVS-matching cells
   (`bias_core_settle_flag` and `bias_core_startup`) at their render pins;
   the gap itself has closed — see the update at the end of this section.
4. **A via-ladder's intermediate landing pad can silently short an unrelated
   net.** `gen-compose`'s route-vs-route check deliberately excludes a
   multi-hop ladder's intermediate pads (they are not on the leg's own
   plane) and names `klt drc` as the backstop — but the failure is a *merge*,
   which no rule deck can see. Reproduced in three blocks with `klt drc`
   completely clean and `klt extract` reporting the two nets as one `a|b`
   node —
   [`2AMLogic/klayout-tools#1913`](https://github.com/2AMLogic/klayout-tools/issues/1913).
   `bias_core_settle_flag` hits this for real when its supply rail is left to
   the automatic spanning tree; its own README records the measurement.
5. **Promoting an earlier stage's `pins[]` ports through a bundle net at a
   different `routing.layer_role`, via a `"stages"`/`blocks[].from_stage`
   two-pass composition, reproducibly fails via-drop** with spurious
   same-layer spacing violations against the promoting stage's own
   flattened geometry — every pairwise candidate leg among the promoted
   ports fails, at coordinates resolving to the ports' own reported
   positions. The *identical* target ports, routed directly in a single
   `gen-compose` pass with a per-net `connectivity[].layer_role` override
   instead of `from_stage`, route and DRC clean on the same underlying
   device geometry —
   [`2AMLogic/klayout-tools#1917`](https://github.com/2AMLogic/klayout-tools/issues/1917).
   `bias_core_startup` hit this building an early draft; its own README
   records the repro and the working single-pass alternative.

And one more, found building issue #61's `ec`/`vss` promotions:

6. **The closed-guard/collector-ring rejection is plane-agnostic**, so the
   only way to give a net inside a ringed block an external pad is to
   *break the ring*. `gen-compose` decides the rejection from block/port
   identity alone, never from the level the leg would be drawn on:
   verified by composing a leg from a `bjt_array`'s `Q0_B` (li1, 67/20) to
   a stub outside the array with the backbone on `metal3` (met2, 70/20) —
   two via levels above the ring's own diffusion role (65/20), where no
   merge is physically possible, and where the via-drop ladder's landing
   pads all sit at the port's own position *inside* the ring. Rejected
   anyway, with the same message and the same three remedies. Of those
   remedies, "route to the ring's own tap port" does not apply (the escaping
   net is a device net, not the ring's tap net), and the other two both
   destroy the ring. Filed generically as
   [`2AMLogic/klayout-tools#1960`](https://github.com/2AMLogic/klayout-tools/issues/1960);
   both PNP cells pay for it with a `ring_gap_side` opening (see #61 above).

**Update (issue #420, 2026-11-17) — finding 3 is closed: the tool draws the
sky130 marker.** [klayout-tools#1912](https://github.com/2AMLogic/klayout-tools/issues/1912)
closed as COMPLETED, and at the klt `0.9.2` release (`046ba74652fc`, which
the repo's `layout/pdk.json` pin moved to from `0.8.0`/`c572046be644`;
PR #419, merged) `klt gen mos_array` accepts sky130 `voltage_flavor: "nvt"`
and draws that
flavour's marker pair — `hvi` (75/20) + `lvtn` (125/44) — with the HV marker
rules (`hvi.angle.1`/`hvi.ongrid.1`, `nwell.enclosed.hvi.1`, and their
`lvtn` counterparts) genuinely checked rather than skipped: measured on PR
#419's `por_output_chain` re-render (head `81837fe3`) by a layer/datatype
scan of the committed streams and that cell's `drc.json` coverage. Finding 3
above is the historical record of the pre-`0.9.2` pins. One step was left at
that point: the marker covered only the device array, so a marked device beside
a well tap ring tripped `nwell.enclosed.hvi.1`
([`klayout-tools#6025`](https://github.com/2AMLogic/klayout-tools/issues/6025)).
[`klayout-tools#6185`](https://github.com/2AMLogic/klayout-tools/pull/6185)
fixed it, and #467 re-rendered every 5 V cell with the marker on its devices
and its n-well tap rings.

## `bias_core`: the full-cell assembly (issue #40, the final step of #34)

[`layout/bias_core/`](bias_core/README.md) composes all six `bias_core_*`
device-group sub-blocks below into one cell against
`design/netlist/bias_core.spice`'s own `.subckt bias_core VDD VSS IBIAS VREF
BIAS_OK`, each placed as an opaque `blocks[].cell` sibling (no fresh `klt
gen` calls in this cell.json at all).

**`klt drc`: clean, 0 violations.** **`klt extract`: 51 devices, 27 nets,
27 pins.** The device count matches `design/netlist/bias_core.spice`
exactly. **`klt lvs`: `match`, 51/51 devices and 27/27 nets** (issue #81;
up from 21/50 devices, when the cell had 50 devices pre-#455, and 14/27
nets). Every cross-block net is wired:
`VDD`/`VSS`/`nkg` on li1/met1/met2 as before, and the remaining ten nets
on the met3/met4/met5 routing roles klayout-tools#2738 added, by a
hand-made layer plan (that cell's README, "Layer plan"). Five disclosed
warnings limit the match to topology: PNP `AE` is not compared, and the
resistor/MiM values and secondary geometry are not compared. `klt erc`
is `erc_status: clean` with `VDD`/`VSS` one island each, and the
pad-point island census passes for all 15 nets. See that cell's README
for the full evidence, the MiM clearance, and the remaining limits.

## `por_comparator` and `por_output_chain`: the POR leaf cells (issues #82, #97)

Two further whole-subckt leaf cells, each composed from per-device `klt gen`
calls against its own `design/netlist/*.spice` subckt:

- [`layout/por_comparator/`](por_comparator/README.md) (#82): 21 devices,
  `klt drc` clean, `klt lvs` `match` 21/21 devices.
- [`layout/por_output_chain/`](por_output_chain/README.md) (#97): 29 MOS
  (including the native-Vt `XMASSIST`, `sky130_fd_pr__nfet_05v0_nvt`, drawn
  with `mos_array`'s `voltage_flavor: "nvt"` since the klt `0.9.2` pin bump)
  and 5 MiM capacitors drawn, `klt drc` clean, `klt lvs` `match` 34/34
  devices and 18/18 nets **with no exclusion** — the reference card that
  klayout-tools#2912 once refused is now read and compared. The
  compare covers MOS flavour since #467, when the 28 5 V devices got their
  `hvi` marker; the leaf's README records the negative controls. Its
  `lvs.expand_multiplier` option (new in `compose-cell.py`) writes the
  reference's `m=4` capacitor as four single devices, as the layout draws it.

Neither is a block-level layout claim: whole-block item 2 stays `unmet`
(`manifests/README.md`).

## `temp_core`: the PTAT/CTAT sensing core leaf (issue #104)

[`layout/temp_core/`](temp_core/README.md) lays out the whole `.subckt
temp_core` of `design/netlist/temp_core.spice`: 48 devices (17 NMOS, 16
PMOS, 9 PNP, 5 `res_xhigh_po`, 1 MiM). **`klt drc`: clean, 0 violations.**
**`klt lvs`: `match`, 48/48 devices, 24/24 nets, no exclusions.** The five
warnings limit the match the same way they do for `bias_core`: PNP `AE`,
resistor and MiM values, and secondary geometry are not compared. MOS
`L`/`W` and all four terminals are compared, including the separate `NT`
n-well of the input pair `XMI1`/`XMI2`.

`XQ8A..XQ8H` reuse `layout/bias_core_pnp8_leg/`'s stream unchanged. `XQ1`
is its own one-unit `bjt_array` stage with a closed ring. The resistors are
fresh straight `res_array` bars, because no device in `bias_core_passives`
matches a `temp_core` size, and the longest (`XR2`, 2652.6 um) makes the
cell 2.8 mm wide. Signal nets are routed as a two-layer channel route: met1
verticals and met2 tracks, joined at small hand-made junction blocks
(`jct_m1.gds`). That technique was needed because a `gen-compose` leg cannot
change plane at a waypoint, filed as
[klayout-tools#2930](https://github.com/2AMLogic/klayout-tools/issues/2930).
The 5 V `hvi` marker is drawn since #467, which also widened the PMOS row.

## What's next

Per issue #36, this fleet prefers landing DRC-clean/LVS-blocked increments
(isolated to a known, upstream-filed gap) over waiting on the upstream fix.
As of issue #81, all six `bias_core_*` sub-blocks and the `bias_core`
full-cell assembly are DRC-clean and LVS `match` at the `0ce8c64842d9` pin.
`por_comparator` (#82), `por_output_chain` (#97, complete since the klt
`0.9.2` pin bump drew its native device) and `temp_core` (#104) are
DRC-clean and LVS `match` as well. `temp_por_top` (#240) places the four
leaf streams and wires the nets `design/temp_por_top.sch` connects; see
[`temp_por_top/README.md`](temp_por_top/README.md) for its results and what
blocks a clean sign-off (tracked from
[#4](https://github.com/2AMLogic/sky130-temp-por/issues/4)).

`cell.json` accepts an `extract` block (`top_cell_pins`, `hierarchical_cells`)
forwarded to `klt extract`; a cell that places several composed siblings needs
it (see `compose-cell.py`'s docstring). `layout/bin/attest-layout.py` writes
the T1 item 2 envelope.
