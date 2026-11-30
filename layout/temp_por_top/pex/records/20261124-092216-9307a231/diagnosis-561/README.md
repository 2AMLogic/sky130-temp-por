# The absent `nrd`/`nrs` on the extracted instances, measured at ss/3.300V/27C -- issue #561 (2026-11-30)

**New appended evidence.** Nothing in `../diagnosis-454-5/`, `../diagnosis-454-4/`,
`../diagnosis-454-3/`, `../diagnosis-454-2/`, `../diagnosis-454/`, `../grid/`, the
pilot or any earlier record is edited. `../diagnosis-454-5/README.md` recorded that
the extracted netlist's 115 MOS instances carry no `nrd`/`nrs` while the schematic
DUT sets both on all 115, and left three questions open (#561): whether the omission
is the extractor's contract or a tool gap (Q1); whether the pex disclosure should say
so (Q2); and how much of each ss/3.300V/27C delta it accounts for (Q3). This
directory answers them: Q1 from `klt`'s own code and docs, Q3 from one A/B on the
`../diagnosis-454-5/` deck (the extracted netlist with the 114 model names restored,
plus the schematic's `nrd`/`nrs` on every instance), Q2 by a generic tool-gap filing.
Every run is single-point and local (one `ngspice -b` per run, sequential,
`ss/3.300V/27C`; no grid, no fleet job). Item 7 stays `unmet`.

| where | what |
|---|---|
| `inputs/match-devices.py` | matches every extracted device to its schematic counterpart topologically (colour refinement on the device-net graph) and verifies the match is a graph isomorphism |
| `inputs/instance-map.tsv` | the per-instance match it writes: extracted `X$N`, schematic `X.x*.XM*`, model, L, W, `nrd`, `nrs`, class size, d/s orientation (115 rows) |
| `inputs/derive-nrd-nrs-variant.sh` | derives the variant from `../diagnosis-454-5/inputs/temp_por_top.pex.all-5v.spice` by appending `nrd=`/`nrs=` to each MOS card from `instance-map.tsv` |
| `inputs/temp_por_top.pex.all-5v-nrdnrs.spice` | the variant as run: the all-5v netlist plus `nrd`/`nrs` on its 115 MOS cards, nothing else |
| `inputs/deck-ss-ext-all-5v-nrdnrs.cir`, `inputs/deck-ss-iq-ext-all-5v-nrdnrs.cir` | the block decks as run (`<repo>` / `~` written as in the earlier records); line 3 names the variant; each differs from its `../diagnosis-454-5/inputs/` predecessor in line 3 only |
| `runs/*-run.txt` | the six ngspice-47 run logs: the two variant runs, and four baseline reruns of the `../diagnosis-454-3/` and `../diagnosis-454-5/` decks on the schematic and all-5v legs |

## Summary

| question | answer (measured here, `ss/3.300V/27C`, model set `g5v0d10v5` on both legs) |
|---|---|
| **Q1**: is dropping `nrd`/`nrs` the extractor's contract or a tool gap? | **Contract.** The curated engine's MOS `X`-card writer emits exactly the six parameters KLayout measures (`L W AS AD PS PD`) and `klt`'s docs name `nrd`/`nrs`/`sa`/`sb`/`sd` as "parasitic-only, not carried by `klt extract` either". `nrd`/`nrs` are not layout-measured: the schematic gets them from the xschem symbol's own `0.29 / W`, and the only parameter-carrying flag (`--device-param`) is runset-engine only and takes a *measured* KLayout parameter. No extractor gap filed. What the omission means is fixed by the PDK: the model's own default is `nrd = nrs = {0.14/w}`, so the extracted leg was simulating every MOS at 48.3 % of the schematic's series resistance. |
| **Q3**: how much of each delta is it? | **None of it, at this corner.** With the schematic's `nrd`/`nrs` written onto all 115 extracted instances the crossing moves 0.59 us of its 92.09 us delta (0.6 %, toward the schematic); the Iq delta grows from 10.66 % to 11.93 % smaller magnitude (0.932 uA away); the RESETn-at-30-ms delta grows from -48.37 mV to -57.94 mV (9.57 mV away). The absent parameters were not causing the deltas; on two of the three they were partly offsetting a larger one. |
| **Q2**: should the pex disclosure say which reference instance parameters the extracted leg lacks? | **Yes; filed as a generic tool gap, klayout-tools#8196.** The curated-engine report has no `params_not_carried` at all (it is runset-only, #6559), and even that field is scoped to *measured* parameters, so neither engine's report can name a parameter the extractor never measures. This repo does not edit the report format. |

## Q1 -- the omission is the extractor's contract

Read from the `klt` package on this host (`klayout-tools` `0.9.3.dev6067` and
`0.9.3.dev6074`; the record's report was made at the `0.9.2` pin, whose MOS cards
are the same six parameters):

- `pdk_models.py`, the `_ModelBindingSpiceWriterDelegate` MOS writer: `X<name>
  <pins> <subckt> {length_param}=<L> {width_param}=<W> AS=<..> AD=<..> PS=<..>
  PD=<..>`, and nothing else. Its comment scopes the set: "Source/drain junction
  area+perimeter (issue #695): the extractor measures these on every MOS device".
  The written set is the measured set.
- `netlist_normalize.py` and `data/cli/lvs.md` both list `nrd`/`nrs`/`sa`/`sb`/`sd`
  with `ad`/`as`/`pd`/`ps` as "parasitic-only, not carried by `klt extract`
  either". (That sentence is stale on `ad`/`as`/`pd`/`ps`, which #695 added; it
  holds for the other five.)
- `klt extract --help`, `--device-param CLASS:PARAM=NAME[:SUFFIX]`: "carry the
  measured KLayout parameter PARAM of device CLASS onto every `X` call",
  "`--engine klayout-runset` only (a clean error elsewhere)". The record's
  extraction ran the curated `klayout` engine, and `nrd`/`nrs` have no KLayout
  parameter to name: the symbol computes them (`expr('0.29 / @W ')`, the Curator's
  verification; `0.29 / W` holds on all 115 schematic instances, checked here).

So the extractor writes what it measures and documents that it writes nothing
else; `nrd`/`nrs` are a schematic-side derivation the layout does not carry. That
is a contract, not a defect, and nothing is filed against the extractor for it.

What the contract costs is a PDK fact. The sky130 wrapper for every MOS model the
DUT uses declares `.param ... nrd = {0.14/w} nrs = {0.14/w}`
(`libs.tech/combined/continuous/models_fet/sky130_fd_pr__nfet_g5v0d10v5.spice`
line 31, `..._pfet_g5v0d10v5.spice` line 32, `..._nfet_05v0_nvt.spice` line 32).
A card without `nrd`/`nrs` therefore simulates at `0.14 / W`, the schematic at
`0.29 / W`: the extracted leg's source/drain series resistance was 0.483x the
schematic's on every MOS (`X.xpor.XMN1`, W = 0.42 um: 0.333 against 0.6905). Of
the other call-site parameters the wrapper defaults, `nf = 1`, `sa = sb = sd = 0`
and `mult = 1` equal the schematic DUT's values on all 115 instances, so beyond
the extractor's own `AS`/`AD`/`PS`/`PD` the legs differ in `nrd`/`nrs` alone.

## The device match

The extracted netlist names its instances `X$N` and flattens the hierarchy, so the
115 pairs cannot be looked up by name. `match-devices.py` matches them
topologically: it recovers the extracted side's physical nets by union-find over
the 569 stub resistors (every `R` card but the substrate tie `Rvsubs_dctie`; the
real resistors are `X` cards), expands the schematic's one `m=4` capacitor into
the four unit caps the layout draws, and runs colour refinement on the device-net
graph with (model kind, L, W) as a device's base colour and the pin name as a
net's. Source and drain share a role (the extractor assigns them arbitrarily from
the symmetric diffusion; 6 of the 115 pairs come out swapped), as do a
capacitor's and a poly resistor's two ends.

Result, written to `instance-map.tsv` and exited non-zero on any count mismatch:

- 154/154 devices and 71/71 nets on both sides; the colour partition gives **71
  uniquely coloured nets**, so the net bijection is fixed first and every device
  pair is then checked to agree on its nets role by role -- a graph isomorphism.
- **All 115 MOS match uniquely** (class size 1): 61 `nfet_g5v0d10v5`, 53
  `pfet_g5v0d10v5`, 1 `nfet_05v0_nvt`; 35 in `xbias`, 18 `xcmp`, 29 `xpor`, 33
  `xtemp`. No MOS sits in an equivalence class. The three classes that do exist
  are the 16 parallel PNP cards on `ec` / `er` and the four timer unit caps, all
  on identical nets.
- The two anchors `../diagnosis-454-5/` established by hand agree: `X$32` is
  `X.xpor.XMN1` (L = 20, W = 0.42, `nrd = 0.69047619047619`) and `X$115` is
  `X.xpor.XMASSIST` (`nfet_05v0_nvt`, W = 1, `nrd = 0.29`).
- `nrd` equals `nrs` on every schematic instance, so the six swapped pairs take
  the same values either way round; the orientation column records them for the
  record, not because the result depends on it.

`derive-nrd-nrs-variant.sh` then appends `nrd=<v> nrs=<v>` to the last line of
each MOS card (the continuation line for the two cards whose model sits there),
reading the value per instance from the map, and exits 1 unless exactly 115 cards
were rewritten from a 115-row map. The variant differs from the all-5v netlist in
exactly 115 of 1984 lines; its model multiset is the all-5v netlist's; every one
of its 115 MOS cards satisfies `nrd = nrs = 0.29 / W`.

## Results -- ramp testbench (`../diagnosis-454-5/inputs/tb.spice`)

| run | DUT | initial operating point | transient time advanced | RESETn crossed 2.64 V within 30 ms | run status |
|---|---|---|---|---|---|
| `ss-sch` | schematic (`../diagnosis-454-3/inputs/deck-ss-sch.cir`, rerun) | converged directly | **yes**: 3040 rows | **yes**: `t_release_v_ih = 2.86202e-03` s | complete |
| `ss-ext-all-5v` | extracted, 114 models restored (the A leg; `../diagnosis-454-5/` deck, rerun) | converged directly | **yes**: 3060 rows | **yes**: `t_release_v_ih = 2.95411e-03` s, `vdd_at_release = 3.30000` V | complete |
| `ss-ext-all-5v-nrdnrs` | the A leg plus the schematic's `nrd`/`nrs` on all 115 MOS (the B leg) | converged directly | **yes**: 3048 rows | **yes**: `t_release_v_ih = 2.95352e-03` s, `vdd_at_release = 3.30000` V | complete |

| run | PTAT at 30 ms | CTAT at 30 ms | RESETn at 10 / 20 / 30 ms | RESETn max |
|---|---|---|---|---|
| `ss-sch` | -2.02436 V | 6.58612e-01 V | 3.01087 V at all three | 3.01089 V at 2.86317e-03 s |
| `ss-ext-all-5v` | **-3.39342 V** | 6.58969e-01 V | 2.96250 V at all three | 2.96250 V at 2.96318e-03 s |
| `ss-ext-all-5v-nrdnrs` | **1.40646 V** | 6.58969e-01 V | 2.95293 V at all three | 2.95294 V at 2.95942e-03 s |

## Results -- Iq testbench (`../diagnosis-454-5/inputs/tb-iq-por.spice`)

| run | DUT | initial operating point | transient time advanced | `iq_por_settled`, mean of `i(bvdd)` over [25, 30] ms | run status |
|---|---|---|---|---|---|
| `ss-iq-sch` | schematic (`../diagnosis-454-5/` deck, rerun) | converged directly | **yes**: 3012 rows | **-7.29743e-05 A** | complete |
| `ss-iq-ext-all-5v` | the A leg (`../diagnosis-454-5/` deck, rerun) | converged directly | **yes**: 3013 rows | **-6.51981e-05 A** | complete |
| `ss-iq-ext-all-5v-nrdnrs` | the B leg | converged directly | **yes**: 3017 rows | **-6.42661e-05 A** | complete |

No run prints a singular-matrix line, a gmin or source-stepping fallback, or a
warning; ngspice raises no diagnostic on the `nrd`/`nrs` it is handed.

## The three grid measurements at ss/3.300V/27C

| grid measurement | schematic | A: extracted, models restored | A vs schematic | B: A + the schematic's `nrd`/`nrs` | B vs schematic | how much of the delta moved |
|---|---|---|---|---|---|---|
| `request-ramp.t_release_v_ih` | 2.86202e-03 s | 2.95411e-03 s | +92.09 us (+3.22 %) | 2.95352e-03 s | +91.50 us (+3.20 %) | **-0.59 us, toward the schematic: 0.6 % of the delta** |
| `request-iq-por.iq_por_settled` | -7.29743e-05 A | -6.51981e-05 A | 10.66 % smaller magnitude (7.776 uA) | -6.42661e-05 A | 11.93 % smaller magnitude (8.708 uA) | **0.932 uA, away from the schematic: the delta grows 12.0 %** |
| RESETn at 30 ms | 3.01087 V | 2.96250 V | -48.37 mV | 2.95293 V | -57.94 mV | **-9.57 mV, away from the schematic: the delta grows 19.8 %** |

The A column is `../diagnosis-454-5/`'s table to all its digits (its +3.2 % /
10.7 % / -48 mV), reproduced here from fresh runs whose measurement lines are
identical to the committed `../diagnosis-454-3/runs/ss-sch-run.txt` and
`../diagnosis-454-5/runs/ss-{iq-sch,iq-ext-all-5v,ext-all-5v}-run.txt`. The
percentages are arithmetic on the two values; whether they fall inside the pex
tolerance is the grid's grading, not this record's, and no tolerance is stated in
`../pextb-grid/request-*.json`.

Reading the last column: the B leg is no closer to the schematic than the A leg on
any of the three. Restoring the absent parameters closes 0.6 % of the crossing
delta -- 0.59 us, which the deck's 1 us maximum timestep leaves to ngspice's
crossing interpolation, and which is far inside the +3.2 % the grid would see --
and widens the other two. So at this corner the absent `nrd`/`nrs` does not move
any of the three measurements toward its schematic value, and cannot be what
carries a row across its tolerance; on Iq and RESETn it was hiding part of a
larger difference. What remains -- the parasitic network, the extractor's own
`AS`/`AD`/`PS`/`PD` values (schematic 0.29 um extension against the layout's
0.42 um on every MOS: `ad = as = 0.58` against `AS = AD = 0.84` at W = 2 um), or
both -- is not split here (out of scope; still open).

## Observation: the extracted leg's PTAT operating point depends on `nrd`/`nrs`

`../diagnosis-454-5/` recorded that the all-5v leg converges to the false PTAT
operating point (PTAT -3.39 V at t = 0 and at 30 ms, reproduced by the A rerun)
and classed it with the schematic's (`ss-sch`: -2.02 V). With the schematic's
`nrd`/`nrs` the same leg sits at PTAT **+1.40646 V** at 30 ms instead, CTAT
unchanged at 0.659 V. So that state on the extracted leg is not a property of the
model set alone: a 2x change in MOS series resistance moves it by 4.8 V while
moving the three graded measurements by at most 10 mV. Whether +1.41 V is the
physical PTAT level is not determined here (the grid does not measure PTAT); the
schematic's -2.02 V is the `../diagnosis-454-4/` class. Recorded, not acted on.

## What this establishes

1. **The omission is the extractor's documented contract, not a gap** (Q1). The
   extracted leg's MOS simulate at the PDK wrapper's `0.14 / W` against the
   schematic symbol's `0.29 / W`, and in no other call-site parameter do the legs
   differ besides the extractor's measured `AS`/`AD`/`PS`/`PD`.
2. **The absent `nrd`/`nrs` accounts for none of the three ss/3.300V/27C
   deltas** (Q3): 0.6 % of the crossing delta, and -12 % / -20 % of the Iq and
   RESETn deltas (negative: restoring them makes those larger). The
   `../diagnosis-454-5/` statement that its deltas "compare the two legs across
   that difference" stands, with the difference now measured to be in the other
   direction from the deltas on two of the three.
3. **The pex report should name the reference call-site parameters the extracted
   leg lacks, and today cannot** (Q2): klayout-tools#8196, generic (no design
   name, no PDK value). The report's `model_mismatch` says the legs may be
   "electrically unrelated" through their model names and is silent on a
   parameter difference that this A/B shows is worth measuring before a delta is
   read as parasitic.
4. The 115-instance correspondence between the two netlists is now a committed,
   regenerable artifact (`instance-map.tsv`), which any later instance-parameter
   A/B on this extraction can reuse.

Not claimed: that any grid row passes or fails; that the result holds at any
other corner (one corner was asked for and one was run); that the post-#467
extraction's cards will look like these.

## What remains open

- The split of the remaining deltas between the parasitic network and the
  extractor's `AS`/`AD`/`PS`/`PD` values (not asked; the only other instance-level
  difference, now that `nrd`/`nrs` is measured).
- The other 44 corners: the A/B was run at `ss/3.300V/27C` only.
- The PTAT operating point: now known to be `nrd`/`nrs`-sensitive on the
  extracted leg; its relation to #153 and to the 24 ramp rows is not tested.
- Everything `../diagnosis-454-5/README.md` lists as open, unchanged.

## klt gaps

One filed, as a disclosure gap and not an extraction defect: **klayout-tools#8196**
-- `klt pex` has no field naming the reference call-site parameters the extracted
cards omit; `extraction.params_not_carried` (#6559) is runset-engine only and
scoped to measured parameters, so neither engine's report can name a
symbol-derived quantity. The extractor's six-parameter MOS card itself is its
contract (above) and nothing is filed against it. The runs here do not involve
`klt`: the decks are hand-derived from committed netlists and the variant is a
text substitution over a topological match of the same two netlists. klayout-tools
#7904 and #7905 from `../diagnosis-454/` and the #467 mismatch (klayout-tools
#1912, #2402, #6185) stand unchanged.

## Reproducibility

- Engine: ngspice-47 via the `ngspice` wrapper on `PATH` (`~/.local/opt/ngspice-47p1`;
  the wrapper exports `SPICE_LIB_DIR` so that `spinit` is found). Default SPARSE 1.3
  solver; integration method and `trtol` as the testbench's own
  `.options method=gear trtol=50` line sets them, unchanged from the earlier
  records.
- PDK: `~/.ciel/sky130A` (the `sim/pdk.json` pin, open_pdks `f6eeac7d`),
  `.lib ss` of `libs.tech/combined/sky130.lib.spice`, 27 C. The `0.14 / w` default
  is read from the same install's `continuous/models_fet/` wrappers.
- `klt` sources read for Q1: `klayout-tools` `0.9.3.dev6067+g74662c35358d` and
  `0.9.3.dev6074+g439a0a2c79de` under `~/.local/share/loom-worker/klt-envs/`
  (the host's provisioned builds; the record's report is klt `0.9.2`,
  `046ba74652fc`, whose `pdk_models.py` MOS writer is the same code).
- Match: `python3 match-devices.py ../../diagnosis-454-5/inputs/temp_por_top.pex.all-5v.spice
  ../../grid/artifacts/schematic-dut.flat.spice instance-map.tsv` from `inputs/`
  (Python 3.12, standard library only). It exits 0 and prints `device bijection:
  154 of 154; net bijection: 71 of 71`, `MOS matched: 115`, `MOS matched
  uniquely: 115; MOS in equivalence classes: 0`, `ds_swapped 6, same 109`.
- Variant: `./derive-nrd-nrs-variant.sh temp_por_top.pex.all-5v-nrdnrs.spice` from
  `inputs/` (defaults: the all-5v netlist and `./instance-map.tsv`); regenerates
  the committed file byte for byte (`cmp`), 115 of 1984 lines differ from the
  all-5v netlist, `nrd=` and `nrs=` each occur 115 times.
- Substitutions: `<repo>` ->
  `/home/ubuntu/GitHub/sky130-temp-por/.loom/worktrees/issue-561` (checkout at
  `5244696a`); `~` -> `/home/ubuntu`. Each deck was copied to a scratch directory
  as `<run>.run.cir` beside `tb.spice` and `tb-iq-por.spice` (copies of the
  `../diagnosis-454-5/inputs/` files, `cmp`-identical to them).
- Command, one at a time: `ngspice -b <run>.run.cir > <run>-run.txt 2>&1`. The six
  committed logs are one pass over the committed inputs after the last edit. Exit
  status 0 for all six. Wall times in run order (`ss-sch`, `ss-iq-sch`,
  `ss-ext-all-5v`, `ss-iq-ext-all-5v`, `ss-ext-all-5v-nrdnrs`,
  `ss-iq-ext-all-5v-nrdnrs`): 3.3, 3.1, 3.5, 4.4, 3.7, 3.7 s.
- Input checks made before reading the results: the four baseline reruns'
  measurement lines are identical to the committed `../diagnosis-454-3/` and
  `../diagnosis-454-5/` logs; both new decks differ from their `../diagnosis-454-5/`
  predecessors in line 3 only; the variant's model multiset equals the all-5v
  netlist's; `nrd = nrs = 0.29 / W` on all 115 schematic MOS and on all 115
  variant MOS; the match's two hand-established anchors agree; the map has 115
  rows, one per MOS, every class size 1.
- Input digests (sha256): `../diagnosis-454-5/inputs/temp_por_top.pex.all-5v.spice`
  `5f22e72220e05e0460a7614f5d71934ffc6dc248a63fde436705675ae42fd05d`;
  `temp_por_top.pex.all-5v-nrdnrs.spice`
  `c99684870efd45580206187cc3821c0c3865421a88cb37d682505240848d7d3b`;
  `instance-map.tsv`
  `6343452500b6ad2f2993a11f21cdebdecc4b315721c26f3a250299237e872059`;
  `../grid/artifacts/schematic-dut.flat.spice`
  `c2e8f53d755f4cab03abc77466f701ba2f29c7d4a64f36ed1ad846bcf1793e2c`;
  `../diagnosis-454-5/inputs/tb.spice`
  `d11836aa0418bf90d5f984c51924bb0eb92e588c55f7980eb3c977832cfd7865`;
  `../diagnosis-454-5/inputs/tb-iq-por.spice`
  `9ba2b2b0c7dd2b4147d4ef4d21247ff6ec48111303b94d186d666361e29e1009`;
  `sky130.lib.spice`
  `48de7c677e2c6e7d09b2559279de9f818be71010a4aa933d728eb4db3b133c84`.

## Disclosure for the cited report

`../grid/klt-pex.report.json` (klt `0.9.2`, grid `status: error`, 84/135 pass,
51 error, 45 corners) is the only report cited; it is unchanged and, like the
pilot, not cited as item 7 in the manifest.

- **`body_bias.status`: `biased`** (`unbiased_device_count: 0`, no unbiased
  nets, no unbiased PMOS body nets).
- **`extraction.model`**: net-to-ground capacitance for every net's own
  (non-coupled) area/perimeter, plus a direct capacitor between the two hub
  nodes of each vertically-overlapping net pair; lateral same-layer coupling
  only for pairs naming a declared `--critical-net`; fringe shielding not
  modelled; one lumped series resistance per net, star-distributed across its
  device terminals, not a per-segment RC ladder unless `--distributed-rc` names
  the net.
- **`model_mismatch`**: `kind: model_set`, `reference_only`
  `sky130_fd_pr__nfet_g5v0d10v5` / `sky130_fd_pr__pfet_g5v0d10v5`,
  `extracted_only` `sky130_fd_pr__nfet_01v8` / `sky130_fd_pr__pfet_01v8`
  (61 + 53 devices). The all-5v leg undoes this substitution by hand; the
  `nrdnrs` leg is that plus the schematic's `nrd`/`nrs`.
- **Not disclosed by the report**: that the extracted cards carry no
  `nrd`/`nrs` (nor `sa`/`sb`/`sd`, `nf`, `mult`, which equal the wrapper's
  defaults). The report's `extraction` block has no `params_not_carried`; see Q2
  and klayout-tools#8196. A reader of its `delta[]` rows is told the legs differ
  in model name and not that they differ in MOS series resistance by 2.07x.
