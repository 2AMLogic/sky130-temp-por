# `por-comparator-thresholds` — VPOR-up / VPOR-down / hysteresis of `por_comparator`

Issue #102. **Evidence, not a spec claim.** This campaign measures the supply
voltages at which `design/por_comparator.sch` (committed export
`design/netlist/por_comparator.spice`, unchanged) switches `POR_RAW`. It
measures them on a slow, constant-rate VDD sweep, over process x temperature.
The numbers below are **proposals** for a separate follow-on DR-003 amendment
that would resolve `[TBD-2]` (VPOR-up/VPOR-down) and `[TBD-3]` (hysteresis
floor/ceiling) in
`spec/decision-records/DR-003-ratify-target-spec-recommendation.md` rows 4/5.
They are **not ratified**. This campaign does not edit `spec/` or `design/`
and does not relax anything.

## What is measured

| quantity | definition (this campaign's, not a ratified bound) |
|---|---|
| VDD stimulus | `V(VDD) = min(3.63, rate*t, max(0, 2*3.63 - rate*t))`. The supply starts at a physical 0 V, rises at constant +rate to the DR-001 high rail (3.63 V), then falls at -rate back to 0 V. Total time is `2*3.63/rate`, derived from the rate rather than a fixed duration, which avoids the gf180 DR-021 ramp-rate/supply confound (porting-plan §2.3). |
| sweep rates | primary **100 V/s** (72.6 ms sweep) plus the **50 V/s half-rate guard** (145.2 ms), each as its own `klt sim` request |
| POR_RAW polarity | `POR_RAW` is **high** when `v(POR_RAW) > 0.5*v(VDD)`, i.e. above half the instantaneous supply. It is evaluated only for `VDD >= 1.0 V`; below that the comparator has no meaningful rail. On the UP sweep `POR_RAW` is expected to **rise** (reset released). On the DOWN sweep it is expected to **fall** (reset re-asserted). A crossing in the other direction is reported as `wrong_direction`. |
| VPOR-up | VDD at the single rising `POR_RAW` crossing of the UP segment, linearly interpolated between the two bracketing samples |
| VPOR-down | VDD at the single falling crossing of the DOWN segment |
| hysteresis | VPOR-up - VPOR-down at the same process/temperature |
| resolution | max time step 20 us = **2 mV of VDD** per sample at 100 V/s (1 mV at 50 V/s). An edge whose bracketing samples are more than 10 mV of VDD apart is `unresolved`. |
| non-results | a segment with no crossing is reported as `no_transition`, along with the state it stayed in. Several crossings are `multiple_transitions`. Neither is ever omitted, and either makes the point `NO_RESULT`. |
| quasi-static guard | VPOR-up and VPOR-down at 100 V/s must agree with 50 V/s within **10 mV**, a tolerance chosen for this campaign and not ratified. Otherwise the point is `RATE-DEPENDENT`. If the half-rate waveform is missing, the point is `UNGUARDED`. Either way it is kept in the table and left out of the binding set. |
| margin | `2.97 V - max(VPOR-up)` against the DR-001 low rail. A non-positive value is a measured failure, never a reason to relax the spec. |

## IBIAS / VREF / BIAS_OK treatment (two variants, never mixed)

The DUT has the ports `VDD VSS IBIAS VREF BIAS_OK POR_RAW`. The campaign runs
two separately recorded variants (`variants` in `experiment.json`):

| variant | testbench | IBIAS | VREF | BIAS_OK | why |
|---|---|---|---|---|---|
| **`ideal-bias`** (PRIMARY) | `testbench/tb_por_comparator_thresholds.sch` | ideal 1 uA source into the mirror-input node | ideal `min(1.25 V, v(VDD))` | `v(VDD)` (always asserted) | Isolates what the comparator itself sets: the xhigh_po divider ratio (XRTOP/XRBOT), the comparator offset, and the XRHYS/XMHSW hysteresis network. `bias_core`'s own process/temperature/startup behaviour (issue #86) is kept out of the threshold numbers. 1 uA and 1.25 V are the `bias_core` intended-branch values (`sim/bias-core-startup`). |
| **`real-bias-core`** (second, separate table) | `testbench/tb_por_comparator_thresholds_realbias.sch` | real `design/netlist/bias_core.spice` on the same VDD | real `bias_core` | real `bias_core` | Shows how far the real VREF(P,T,VDD) and delivered IBIAS move the edges relative to the ideal-bias numbers |

## Corner axes

- **main** (the issue's grid): process `tt, ss, ff, sf, fs` x temperature
  `-40, 27, 125 C` = 15 points, at both rates, for both variants. VDD is the
  swept variable, so there is no separate supply axis. The klt `supply_v`
  axis carries only the 3.63 V sweep peak.
- **passive-skew** (supplement, separate records ending in `-passive-skew`):
  process `ll, hh` x the same 3 temperatures. sky130's `ll`/`hh` `.lib`
  sections are tt MOS with low/high resistor and capacitor parameters. Per
  `sim/pdk.json` they are the **only** sections that move xhigh_po sheet
  resistance; tt/ss/ff/sf/fs all share `parameters_res_nom`. klt passes a
  bare process name straight through to `.lib`, so this axis is reachable.
  Combined MOS-corner x resistor-skew points (for example ss MOS with high
  resistors) are **not** run.
- **mc** (supplement, issue #348, separate records ending in
  `-mismatch-mc`): local **mismatch Monte Carlo** on the `real-bias-core`
  variant only — process sections `tt_mm, ss_mm` x temperature
  `-40, 27, 125 C`, at the primary 100 V/s rate, N = 20 mismatch samples per
  corner (klt `monte_carlo` block, `vary: mismatch`; local mismatch only,
  never `MC_PR_SWITCH` global process MC). One `klt sim` request per
  (process, temperature) = 6 requests: the measured worst-corner cost of the
  real-bias-core 100 V/s grid is 142 s, so 20 x 142 s = 2840 s fits the
  fleet's 3600 s per-job ceiling with headroom, while a request folding the
  three temperatures together (60 x 142 s = 8520 s) would hit
  `batch_job_timeout` — the failure `sim/temp-core-accuracy-mc` already
  recorded. Each request's seed is the base seed plus a distinct offset
  (`tt/-40C -> 20261115` … `ss/125C -> 20261120`; klt derives per-sample
  seeds from the corner index, which is 0 in every one-corner request here,
  so a shared base seed would re-draw the same realisations in all six).
  Each sample is its own transient VDD sweep and returns its own waveform;
  `threshold_extractor.py` extracts that sample's VPOR-up / VPOR-down, and
  hysteresis is computed **per sample**. Since issue #401 the reduction also
  keeps, per sample, the enable/clamp-path nodes the netlist already saves
  (`v(bias_ok)`, `v(xdut.cmpo)`, `v(xdut.n1)`, `v(xdut.sns)`: sweep max +
  value at the sweep peak) and classifies every failed-release realisation
  (`enable-clamp` / `comparator-stuck` / `extractor-miss`, criteria stated in
  the record), so a non-release is attributed from data rather than argued.
  A re-run can state seed-for-seed reproduction against a predecessor record
  (`record --against-record <record-id>`; a non-reproduction is stated, never
  re-baselined). The record reports, per corner, the
  mean and sample sigma (Bessel, n-1) of the three metrics over the valid
  samples, the N, and the statistical resolution of that sigma,
  `1/sqrt(2(N_valid-1))` (16.2% at N = 20). Disclosures: the MC points run
  **without** the half-rate quasi-staticity guard; temperatures draw
  **independent** realisation sets, so per-corner statistics are valid and no
  per-sample temperature-drift or temperature-correlation claim is made; the
  ideal-bias variant, ff/sf/fs, the ll/hh axis, global process MC and
  post-layout parasitics are not sampled. Evidence only — the record states
  no threshold and edits neither `spec/` nor DR-004. The issue #749 yield
  campaign enlarges this axis without re-editing the manifest: `--mc-n`
  puts all N draws of a corner in that corner's one request, and
  `--mc-control-scale` / `--mc-control-seed` / `--mc-control-n` add the
  known-bad control population beside it (see "POR rising-threshold yield
  campaign" below).

## Cold-start invocation (from a clean checkout)

Prerequisites: `xschem`, `klt` (klayout-tools, with `KLT_SIM_BACKEND=batch`
fleet credentials), and the pinned PDK
(`ciel enable --pdk-family sky130 -l sky130_fd_pr f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, or
`PDK_ROOT` pointing at an install of that commit). The working tree must be
clean: `run` and `record` both refuse a dirty tree, because records carry
the commit SHA.

```sh
cd sim/por-comparator-thresholds

# 0. extractor selftest (stdlib only, no simulation; also run by CI)
python3 -I threshold_extractor.py

# 1. submit the 5x3 grid to the Spot batch fleet: 2 variants x 2 rates
#    = 4 klt sim requests of 15 points each. Raw outputs go to sim/build/ (gitignored).
python3 run_thresholds_campaign.py run --run-id main --wait-for-capacity 2700
#    a request refused for fleet capacity is re-submitted (only the failed
#    ones; earlier attempts are archived, not overwritten):
python3 run_thresholds_campaign.py run --run-id main --retry-failed --wait-for-capacity 2700

# 2. optional ll/hh passive-skew supplement (2 x 2 requests of 6 points)
python3 run_thresholds_campaign.py run --axis passive-skew --run-id skew --wait-for-capacity 2700

# 2b. mismatch Monte Carlo supplement (issue #348): 6 requests, one per
#     (process, temperature), N = 20 mismatch samples each, real-bias-core only
python3 run_thresholds_campaign.py run --axis mc --run-id mc --capacity-wait 600
# 2c. the issue #749 yield campaign (pre-registered in plans/): N = 1000 per
#     corner over tt/ss/ff/sf/fs plus a mismatch-scale-2.5 control population
python3 run_thresholds_campaign.py run --axis mc --run-id yield749 \
    --mc-process tt --mc-process ss --mc-process ff --mc-process sf --mc-process fs \
    --mc-seed 20270101 --mc-n 1000 \
    --mc-control-scale 2.5 --mc-control-seed 20271101 --mc-control-n 200 \
    --jobs 8 --wait-for-capacity 1500

# 3. ONE single-corner local cross-check (the only local simulation; never a grid)
python3 run_thresholds_campaign.py probe --variant ideal-bias --process tt --temp 27

# 4. extract + write the append-only evidence (records/, corners/, netlist-snapshots/)
python3 run_thresholds_campaign.py record --run-id main --author "<name>" --probe-note-file <note.md>
python3 run_thresholds_campaign.py record --run-id skew --author "<name>"
python3 run_thresholds_campaign.py record --run-id mc --author "<name>"
#    a re-run of the same seeded MC grid states seed-for-seed reproduction against
#    the record it re-runs (issue #401):
python3 run_thresholds_campaign.py record --run-id mc2 --author "<name>" \
    --against-record <prior-mismatch-mc-record-id> --supersedes <prior-mismatch-mc-record-id>
```

The driver never launches ngspice over a grid itself. Every multi-point run
is a `klt sim` request with explicit `--backend batch`, and each record lists
the fleet job ids (`environment.remote.job_id`). The fleet runner (klt 0.5.0,
ngspice-46) ignores `options.ngspice_init`, so `set ng_nomodcheck` travels in
a `.control` block inside the generated netlist.

## Results

Records: `records/` (markdown + JSON). Per-point ngspice logs and
change-triggered VDD/POR_RAW/VREF traces: `corners/<record-id>/`. Exact
fleet netlists and requests: `netlist-snapshots/<record-id>/`. Every fleet
request was submitted from a clean tree on `feature/issue-102`. The main
grid used `5e78ab3`. The passive-skew requests used `10d3e9f` and
`9f589eb`, which differ from `5e78ab3` only in runner, manifest and
evidence files; the testbenches and DUT netlists are unchanged. Each
record's fleet-submissions table names the submit commit of every request.

### Main grid: 15/15 points per variant, all rate-consistent

All 4 fleet requests (2 variants x 2 rates, 60 points) passed. Every point
shows exactly one rising edge on the UP segment and one falling edge on the
DOWN segment, each bracketed by 2 mV of VDD. There are no `no_transition`,
`multiple_transitions`, `unresolved` or `RATE-DEPENDENT` points. The worst
full-vs-half-rate delta is 1.8 mV (ideal-bias) and 3.3 mV (real-bias-core),
against the 10 mV guard. No ngspice log contains a model-bin or fatal error,
so every `por_comparator` (and `bias_core`) device resolved a model at every
corner.

**`ideal-bias`** (record `records/20261009-054322-10d3e9f-ideal-bias.md`;
fleet jobs `klt-sim-2371181be7d8` at 100 V/s and `klt-sim-6f5cf1c50d2f` at
50 V/s)

| metric | min | corner | max | corner |
|---|---|---|---|---|
| VPOR-up | 2.6832 V | ff, 125 C | 2.7010 V | ss, -40 C |
| VPOR-down | 2.5430 V | fs, 125 C | 2.5510 V | ss, -40 C |
| hysteresis | 139.7 mV | sf, 125 C | 150.1 mV | ss, -40 C |

**`real-bias-core`** (record
`records/20261009-054331-79eebd4-real-bias-core.md`; fleet jobs
`klt-sim-5fdfcee6a735` at 100 V/s and `klt-sim-34aea90a673a` at 50 V/s)

| metric | min | corner | max | corner |
|---|---|---|---|---|
| VPOR-up | 2.6908 V | sf, -40 C | 2.7130 V | ss, 27 C |
| VPOR-down | 2.5353 V | sf, -40 C | 2.5567 V | ss, 27 C |
| hysteresis | 145.9 mV | sf, 125 C | 156.3 mV | ss, 27 C |

**Margin vs the DR-001 2.97 V low rail** (`2.97 V - max(VPOR-up)`):

| variant | max(VPOR-up) | margin | min(VPOR-up) | 3.63 V high rail above max(VPOR-up) |
|---|---|---|---|---|
| ideal-bias | 2.7010 V (ss, -40 C) | **+269 mV** | 2.6832 V (ff, 125 C) | +929 mV |
| real-bias-core | 2.7130 V (ss, 27 C) | **+257 mV** | 2.6908 V (sf, -40 C) | +917 mV |

Both margins are positive. At every simulated corner the rising threshold
is at least 257 mV below the worst-case low rail.

**Local cross-check** (one point, `--backend local`, host ngspice-42,
ideal-bias, tt, 27 C, 100 V/s): VPOR-up 2.6932 V vs the fleet's 2.6950 V
(-1.9 mV, inside one 2 mV sample step). VPOR-down 2.5470 V matches the
fleet exactly.

### Reading of the numbers (evidence for the DR-003 amendment, not ratified)

- **Thresholds are set by the divider ratio, not by MOS process.** In
  ideal-bias, VPOR-up spans only 18 mV and VPOR-down only 8 mV over all
  15 points. The divider is all xhigh_po, and the five MOS corners leave
  resistor parameters at nominal (`sim/pdk.json`). With an ideal VREF,
  temperature is the larger effect: VPOR-up falls 12-14 mV from -40 to
  125 C at every MOS corner, while the MOS corner spread at 27 C is 4 mV.
- **Real `bias_core` moves the edges by -6 to +20 mV (VPOR-up) and -13 to
  +12 mV (VPOR-down)** relative to ideal-bias at the same corner. It also
  reverses the temperature trend: VPOR-up now rises 6-8 mV from -40 to
  125 C, and the 27 C corner spread grows to 10 mV. Both effects follow the
  real VREF(P,T). The real-bias binding corners are ss/27 C (high side) and
  sf/-40 C (low side). Hysteresis grows by 4.5-9.6 mV.
- **Hysteresis is about 140-156 mV** across both variants. That is above
  the README's unsourced "100 mV" floor (DR-003 row 5). A **ceiling** still
  needs the `[TBD]` `por-digital-min-vdd` input (porting-plan §2.3), which
  this campaign cannot supply. VPOR-down,min (2.535 V, real bias) is the
  number that ceiling would be checked against.
- **What these numbers do not cover:** the corner tables are corner values of
  the nominal drawn circuit. Mismatch Monte Carlo is now run as the `--axis
  mc` supplement (real-bias-core, tt/ss, N = 20 per corner, issue #348); a
  DR-003 amendment should weigh its distributions before treating +257 mV as
  the design margin. Still not covered: combined MOS x resistor-skew corners,
  post-layout parasitics (MC included), sweep rates other than 100/50 V/s,
  and mismatch on the ideal-bias variant. Fast-ramp behaviour of the
  assembled block is `sim/supply-ramp-top/`'s job.

### Passive-skew supplement (ll/hh x -40/27/125 C, tt MOS): 6/6 per variant

Records: `records/20261009-062844-09eb234-ideal-bias-passive-skew.md` and
`records/20261009-062845-bf30f6c-real-bias-core-passive-skew.md`. All points
show clean single edges and are rate-consistent (worst guard delta 3.9 mV).
These tables stand alone; they are **not** merged into the 5x3 tables above.

| variant | VPOR-up min / max | VPOR-down min / max | hysteresis min / max | margin vs 2.97 V |
|---|---|---|---|---|
| ideal-bias | 2.6868 V (ll, 125 C) / 2.6990 V (hh, -40 C) | 2.5430 V (hh, 125 C) / 2.5490 V (ll, -40 C) | 141.8 mV (ll, 125 C) / 150.3 mV (hh, -40 C) | +271 mV |
| real-bias-core | 2.6950 V (ll, -40 C) / 2.7110 V (hh, 27 C) | 2.5412 V (ll, -40 C) / 2.5557 V (ll, 125 C) | 147.8 mV (ll, 125 C) / 158.1 mV (hh, 27 C) | +259 mV |

With an ideal reference, ll vs hh moves VPOR-up by at most 0.2 mV and
VPOR-down by at most 2 mV against the tt points at the same temperature, so
the divider-ratio cancellation holds. With real `bias_core`, hh widens the
hysteresis by about 2-4 mV compared with tt. Neither changes the binding
corners or the margin of the main grid.

### Post-layout variants (issue #124)

`ideal-bias-postlayout` and `real-bias-core-postlayout` re-run the same 5x3 grid at both rates with the `por_comparator` DUT
replaced by the klt-extracted lumped-RC netlist (`layout/por_comparator/pex/`). New record ids; the schematic records above are
untouched. Delta table, extraction model, and the `klt pex` blocker (pin order, MOS flavour) are in
[`layout/por_comparator/pex/README.md`](../../layout/por_comparator/pex/README.md). Run with `run --variant <name>-postlayout`

### Bias-core post-layout variant (issue #487): `real-bias-core-biaspex`

Same testbench, stimulus, comparator model, 5x3 grid and both rates (100 / 50 V/s) as `real-bias-core`; the schematic `bias_core` is
swapped for the klt-extracted lumped-RC netlist of `layout/bias_core/` (the post-#473/#488 render) and **only `bias_core` is extracted**
(`por_comparator` stays the schematic export; it is never mixed with the `-postlayout` extraction in one record). Extraction model,
resistor handling and limits: [`layout/bias_core/pex/README.md`](../../layout/bias_core/pex/README.md). Run with
`run --variant real-bias-core-biaspex --capacity-wait 600` (batch fleet; one local tt/27 C probe first).

Records (new ids; no prior record or snapshot edited):

- extracted: `records/20261124-031933-1df0a90f-real-bias-core-biaspex.md` (+ `.json`), 15/15 points clean at both rates, DUT include
  `layout/bias_core/pex/bias_core.pex.sim.spice` (sha256 `97e60988...ab79`, see the record's netlist snapshots).
- schematic baseline: `records/20261124-032201-1de4b460-real-bias-core.md` -- a **fresh** `real-bias-core` run on current main. The
  2026-10-09 `real-bias-core` record predates the #455 `bias_core` schematic change (its netlist differs from today's
  `design/netlist/bias_core.spice`), so it is not a like-for-like baseline for an extraction of the post-#455 layout.

Delta (extracted minus schematic), reproduce with
`python3 -I postlayout_delta.py records/20261124-032201-1de4b460-real-bias-core.json records/20261124-031933-1df0a90f-real-bias-core-biaspex.json`:

Schematic record `20261124-032201-1de4b460-real-bias-core` vs post-layout record `20261124-031933-1df0a90f-real-bias-core-biaspex` (rate 100 V/s; delta = post-layout - schematic)

| corner (process, T) | VPOR-up sch / pex (V) | dUP (mV) | VPOR-down sch / pex (V) | dDOWN (mV) | hyst sch / pex (mV) | dHYST (mV) | status sch / pex |
|---|---|---|---|---|---|---|---|
| tt_-40c | 2.7001 / 2.6999 | -0.2 | 2.5444 / 2.5443 | -0.1 | 155.8 / 155.6 | -0.1 | OK / OK |
| tt_27c | 2.7130 / 2.7125 | -0.6 | 2.5570 / 2.5580 | +0.9 | 156.0 / 154.5 | -1.5 | OK / OK |
| tt_125c | 2.7082 / 2.7093 | +1.0 | 2.5579 / 2.5610 | +3.0 | 150.3 / 148.3 | -2.0 | OK / OK |
| ss_-40c | 2.7035 / 2.7030 | -0.4 | 2.5465 / 2.5470 | +0.4 | 156.9 / 156.1 | -0.9 | OK / OK |
| ss_27c | 2.7162 / 2.7171 | +0.9 | 2.5598 / 2.5609 | +1.1 | 156.3 / 156.2 | -0.1 | OK / OK |
| ss_125c | 2.7125 / 2.7131 | +0.6 | 2.5595 / 2.5610 | +1.5 | 153.0 / 152.2 | -0.9 | OK / OK |
| ff_-40c | 2.6970 / 2.6970 | +0.0 | 2.5412 / 2.5412 | -0.0 | 155.8 / 155.8 | +0.0 | OK / OK |
| ff_27c | 2.7096 / 2.7090 | -0.6 | 2.5541 / 2.5555 | +1.3 | 155.5 / 153.6 | -1.9 | OK / OK |
| ff_125c | 2.7050 / 2.7052 | +0.2 | 2.5570 / 2.5590 | +2.0 | 148.1 / 146.3 | -1.8 | OK / OK |
| sf_-40c | 2.6928 / 2.6930 | +0.3 | 2.5372 / 2.5390 | +1.8 | 155.6 / 154.1 | -1.5 | OK / OK |
| sf_27c | 2.7060 / 2.7070 | +1.1 | 2.5520 / 2.5527 | +0.7 | 153.9 / 154.3 | +0.4 | OK / OK |
| sf_125c | 2.7030 / 2.7037 | +0.7 | 2.5570 / 2.5581 | +1.2 | 146.1 / 145.6 | -0.5 | OK / OK |
| fs_-40c | 2.7030 / 2.7030 | +0.0 | 2.5470 / 2.5472 | +0.3 | 156.1 / 155.8 | -0.3 | OK / OK |
| fs_27c | 2.7150 / 2.7170 | +1.9 | 2.5596 / 2.5610 | +1.3 | 155.4 / 156.0 | +0.6 | OK / OK |
| fs_125c | 2.7111 / 2.7130 | +1.9 | 2.5583 / 2.5592 | +0.9 | 152.8 / 153.8 | +1.0 | OK / OK |

- VPOR-up delta over 15 comparable points: min -0.6 mV (tt_27c), max +1.9 mV (fs_27c)
- VPOR-down delta over 15 comparable points: min -0.1 mV (tt_-40c), max +3.0 mV (tt_125c)
- hysteresis delta over 15 comparable points: min -2.0 mV (tt_125c), max +1.0 mV (fs_125c)
- max(VPOR-up): schematic 2.7162 V (ss_27c), post-layout 2.7171 V (ss_27c)
- margin vs 2.97 V low rail: schematic +254 mV, post-layout +253 mV

Reading: extracted `bias_core` parasitics move VPOR-up by -0.6..+1.9 mV, VPOR-down by -0.1..+3.0 mV and hysteresis by -2.0..+1.0 mV.
The worst-case corners are tt_125c for VPOR-down (+3.0 mV) and hysteresis (-2.0 mV), and fs_27c / fs_125c for VPOR-up (+1.9 mV). The
binding corner is unchanged (max VPOR-up at ss_27c: 2.7162 V -> 2.7171 V); margin to the 2.97 V low rail is +254 mV schematic vs +253 mV
extracted. The sweep resolution is 2 mV of VDD per sample (1 mV at 50 V/s), so most deltas are at or near the measurement resolution.
Every one of the 15 points at each rate converged and the BIAS_OK startup released (single-edge up and down); none was dropped.
Not covered: lateral coupling, distributed RC (incl. the res_xhigh_po bodies), mismatch Monte Carlo, ll/hh skew, other rates, the
fast supply ramp of the assembled block. Spec thresholds are not relaxed.

### Mismatch Monte Carlo supplement (issue #348): real-bias-core, tt/ss x -40/27/125 C, N = 20 per corner

Record: `records/20261115-002854-ad5bbeda-real-bias-core-mismatch-mc.md` (+
`.json`); fleet jobs `klt-sim-75437447430e`, `klt-sim-fcad8d4af43e`,
`klt-sim-f0072776735a`, `klt-sim-d71889c27127`, `klt-sim-2e35a2e1c04a`,
`klt-sim-c4092f427b38` (one per (process, temperature), 20 mismatch samples
each, seeds 20261115-20261120, primary 100 V/s only, no half-rate guard).
Per corner, over the **valid** samples (Bessel (n-1) sigmas; hysteresis per
sample):

| corner | N valid/N run | VPOR-up mean ± sigma (V) | VPOR-down mean ± sigma (V) | hysteresis mean ± sigma (mV) | sigma resolution | excluded |
|---|---|---|---|---|---|---|
| tt/-40C | 13/20 | 2.7789 ± 0.1520 | 2.6195 ± 0.1444 | 159.4 ± 7.6 | 20.4% | 7 |
| tt/27C | 10/20 | 2.7023 ± 0.1157 | 2.5521 ± 0.1127 | 150.2 ± 14.4 | 23.6% | 10 |
| tt/125C | 15/20 | 2.7396 ± 0.1478 | 2.5874 ± 0.1405 | 152.2 ± 7.4 | 18.9% | 5 |
| ss/-40C | 11/20 | 2.7675 ± 0.1033 | 2.6082 ± 0.0979 | 159.3 ± 5.5 | 22.4% | 9 |
| ss/27C | 13/20 | 2.7344 ± 0.1006 | 2.5776 ± 0.0957 | 156.9 ± 5.0 | 20.4% | 7 |
| ss/125C | 19/20 | 2.7283 ± 0.1405 | 2.5749 ± 0.1335 | 153.3 ± 7.1 | 16.7% | 1 |

Two findings the corner tables could not show:

- **The mismatch spread of the thresholds is 4.5-6.9x the same-variant
  corner envelope.** Across the real-bias-core 5x3 corner grid VPOR-up spans
  22 mV (16 mV across the tt/ss corners the MC actually samples); under
  mismatch its sigma is 100-152 mV at every simulated corner. The record states the resolution of
  each sigma (17-24% at these N) alongside.
- **38 of 120 samples never release reset at all**: POR_RAW held low through
  the entire 0 -> 3.63 V -> 0 sweep (up AND down `no_transition`), with
  `bias_core`'s VREF healthy (1.14-1.38 V at the intended branch), i.e. the
  failure is downstream of the reference. One further sample shows
  `multiple_transitions` on the DOWN segment. The per-corner distributions
  therefore describe the **releasing subset** only; the failed-release
  fraction (5-50% per corner) is part of the mismatch behaviour, and neither
  DR-004's +257 mV corner margin nor a release-subset sigma describes those
  samples.

Evidence only, as everywhere in this campaign: no threshold is proposed,
`spec/` and DR-004 are untouched. Temperatures draw independent realisation
sets, so no per-sample temperature-drift claim is made.
(post-layout variants are never part of the default `run`).

#### Transient startup of the MC records (issue #474)

The two records `records/20261123-210152-13bbc7b2-real-bias-core-mismatch-mc.md` (paired, seed 20261114,
tt/ss, 120/120 valid) and `records/20261123-210355-a21a8ca0-real-bias-core-mismatch-mc.md` (fresh, seed 20261201,
tt/ss/ff/sf/fs, 300/300 valid) were run with **`.tran ... uic`** (`monte_carlo.tran_uic` in `experiment.json`: the
all-zero initial state, no DC operating point at VDD=0). The records themselves do not carry this: the run data
(`sim/.work/`) that rendered them is not retained, so they were not re-rendered, and the `.tran` args are recoverable
only from `netlist-snapshots/*/request.json`. This is the controlled variable separating them from the #455 pair
(`20261121-114636-63e27cba`, `20261121-115035-c591b93b`, default startup), and it is the cause the "NOT reproduced"
delta of the paired record leaves unnamed. Records rendered from this commit on state the startup in a
"Transient startup" line and in `monte_carlo.tran_uic`. Evidence and the one-variable comparison:
`replay-474/README.md`.

#### POR rising-threshold yield campaign (issue #749)

Record: `records/20261221-225231-999676dc-real-bias-core-mismatch-mc-real-bias-core-mismatch-mc.md` (+ `.json`),
from run `yield749` (15/15 corners with a distribution, 15,000 valid nominal draws of 15,000; control 2,958 valid of 3,000). It is the successor of the N = 20
record `20261123-210355-a21a8ca0` for the `por-thresholds` yield report
(`manifests/yield/por-thresholds-vup-999676dc/README.md`).

The campaign was pre-registered before its first request
(`plans/20261221-issue-749-yield-campaign.md`): N = 1,000 nominal draws per corner (15,000) and N = 200 per corner of a known-bad control at `mismatch_scale` 2.5 (3,000). The plan
fixes the design and PDK revisions, the seeds, N and the control ahead of
the result; the run's `run.json` records the commit the plan is part of.

What differs from the N = 20 requests, and nothing else:

- **One request holds all N draws of its corner.** The fleet worker runs a
  request's samples on its own `local-parallel` pool, so the serial bound
  the N = 20 sizing quotes does not apply: a 1,000-draw request ran in
  517 s on a c7i.4xlarge. The driver submits the one-corner requests up to
  8 in flight (`--jobs 8`), each waiting out a capacity refusal through its
  own `batch.capacity_wait_s`.
- **`options.save_vectors`** restricts each sample's saved waveform to the
  vectors the record reads (`MC_SAVE_VECTORS`: the testbench body's own
  `.save` set plus the issue #401/#455 diagnostic nodes). The circuit, the
  stimulus and every derived number are unchanged.
- **A known-bad control population** runs beside the nominal one:
  `--mc-control-scale 2.5` adds `monte_carlo.mismatch_scale` to otherwise
  identical requests with their own base seed (`--mc-control-seed`). klt
  writes the sky130 mismatch switch `mc_mm_switch` at 2.5 x nominal into
  every sample's deck and echoes it on the report. The driver refuses a
  control seed that overlaps a nominal request seed, and the record keeps
  the control in its own `control.corners`, reduced through the same
  extraction, validity rule and per-corner statistics as the nominal
  corners. It is never pooled into them: `klt yield` grades it as each
  measurement's `negative_control`.
- **Draw accounting** (`draw_accounting` in the record): per corner and
  population, `requested` (the planned N) against `returned`, `measured`,
  `failed_release`, `excluded_other` and `missing`. A missing draw is
  disclosed, never imputed and never counted.
- **Compact per-sample storage** (`sample_storage` in the record): a valid
  draw keeps its seeds, status and the three extracted edges; an excluded
  draw keeps all of its diagnostics and a trace, as do the first 20 valid
  draws of each corner.

Fleet friction, reported: twelve of the thirty requests (nine nominal, three control) had an
earlier failed attempt. Most were refused on the submitting host by
`batch_launch_credentials` (the provisioner's IMDS credential resolution
timed out) or by a `job.json` upload race; nothing was launched for them.
One nominal request, fs/27C, lost its first job to a Spot reclamation
156 s in. Each was re-submitted unchanged and its record entry counts the
failed attempts. No point fell back to a local grid.

### Fleet friction (reported, not worked around locally)

25 batch launches were refused before a request ran: 22 by the shared
fleet's `BATCH_MAX_CONCURRENT_INSTANCES=8` cap and 3 by a Spot "no capacity
in any of the 30 pools" shortfall. Each refused request was re-submitted
unchanged (`run --retry-failed`) until it ran, and no point fell back to a
local grid. Each record counts its request's refusals in the
fleet-submissions table. The main `real-bias-core` record lists its 8 as
"unparseable report", because it was written before the runner learned to
read the error document klt puts on stderr. The raw `klt.stderr` for each
of those attempts is the concurrency-cap message. `request.batch.capacity_wait_s`
does not wait out the concurrency-cap refusal, and `--format json` leaves
stdout empty on a launch failure. Both gaps are tracked at
2AMLogic/klayout-tools#2917.

### Re-qualifying a record under a new PDK pin: archived-deck replay (issue #678)

`sim/pdk.json` was re-pinned for #188 (open_pdks `c6d73a35...` -> `f6eeac7...`).
A record cited under the new pin has to be re-run, and the re-run is evidence
only if ONE thing changed. The live tree cannot provide that for every record:
`design/netlist/bias_core.spice` and the real-bias testbench changed on
2026-11-21 (issue #455), so a deck regenerated from the live tree is a later
circuit, not the one the October records measured. The replay therefore runs the
predecessor's OWN committed decks:

```sh
# 1. re-submit one committed record's archived decks + requests to the fleet
#    (netlist-snapshots/<record-id>/, read from the commit at HEAD; the live
#    testbench and DUT exports are NOT netlisted). The request is the
#    predecessor's, with batch.capacity_wait_s set to the host rule's wait.
python3 run_thresholds_campaign.py run --replay-record <record-id> --run-id replay-<record-id>
# 2. one successor record per predecessor, pointing at it
python3 run_thresholds_campaign.py record --run-id replay-<record-id> \
    --variant <variant> --supersedes <record-id>
```

What the successor record states, all computed from the two records and never
asserted (`predecessor` in the `.json` twin, "Predecessor comparison" in the
Markdown):

- **Decks the fleet ran**: the archived deck's sha256 against the worker's own
  netlist closure (`environment.remote.runner_netlist_closure`, accepted only
  when `netlist_closure_verified_by` is `worker`). `environment.netlist_sha256`
  is the submitting client's digest of what it staged, so it is recorded
  separately (`netlist_sha256_client_reported`) and never certifies execution; a
  job whose worker returned no closure is rendered `unverified`, not `yes`.
- **Request equivalence**: which request fields differ; only
  `batch.capacity_wait_s` (a queue wait, not a simulation input) may.
- **What held**: the corner matrix and every measurement-definition text (which
  carries the campaign's tolerances), and the same extractor and grading code.
- **What changed**: the PDK and the tool versions (fleet ngspice, runner and
  client klt) -- stated together, never "only the PDK".
- **Fleet PDK provenance, both sides**: the successor's runners report their
  open_pdks stamp (`pdk.fleet_pdk`, `pdk.fleet_matches_pin`, the shared
  three-state verdict) and klt's `models_lib_comparison` of the library they
  loaded; the predecessor's verdict is derived from the per-job reports it
  committed under `corners/<record-id>/`, which for the October records name
  no stamp at all.
- **Per corner**: old / new / delta (mV) of VPOR-up, VPOR-down and hysteresis,
  every status and half-rate-guard grade change, corners missing from the
  successor, the binding corners and the low-rail margin old / new.
- **Against the stated tolerance**: the campaign states one tolerance, the
  10 mV half-rate guard. It is quoted as the reference scale of the cross-PDK
  delta -- a flag for a follow-up where a corner's old-to-new delta exceeds it,
  never a grade, since no ratified VPOR window exists.

The mismatch-MC records have their own replay path and are refused here:
`run --axis mc` + `record --against-record <id> --supersedes <id>`.

#### Re-qualification under open_pdks `f6eeac7` (issue #678)

The six October 2026 records were minted with the client on open_pdks
`c6d73a35...` and a fleet (klt 0.5.0, ngspice-46) that named no PDK stamp in
its reports, so their runner PDK was never verified. Each was replayed with
the command pair above on 2026-12-20; every successor's two fleet jobs ran on
the pinned `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (`pdk.fleet_matches_pin:
match`, runner `models_lib_comparison: match`, each worker-verified
`runner_netlist_closure` equal to the archived deck's sha256), on klt 0.10.0 / ngspice-47.

| predecessor (superseded) | successor | clean corners | margin vs 2.97 V old -> new | largest abs. delta up / down / hyst. (mV) | corners with every edge exactly equal (VPOR-up and VPOR-down, both rates, unrounded) | corners that moved (VPOR-down at the primary rate, mV) |
|---|---|---|---|---|---|---|
| `20261009-054322-10d3e9f-ideal-bias` | `20261220-040429-1384d7c0-ideal-bias` | 15/15 | +269 -> +269 | 0.00 / 0.00 / 0.00 | 15/15 | none |
| `20261009-054331-79eebd4-real-bias-core` | `20261220-040528-63dfa644-real-bias-core` | 15/15 | +257 -> +257 | 0.00 / 0.25 / 0.25 | 7/15 | ss_27c +0.25, ff_-40c -0.25 |
| `20261009-062844-09eb234-ideal-bias-passive-skew` | `20261220-032253-f9ebf9b1-ideal-bias-passive-skew` | 6/6 | +271 -> +271 | 0.00 / 0.00 / 0.00 | 6/6 | none |
| `20261009-062845-bf30f6c-real-bias-core-passive-skew` | `20261220-040658-7385981f-real-bias-core-passive-skew` | 6/6 | +259 -> +259 | 0.00 / 0.11 / 0.11 | 3/6 | hh_-40c +0.11 |
| `20261010-011227-e2e3fff-ideal-bias-postlayout` | `20261220-034656-7b2b7090-ideal-bias-postlayout` | 15/15 | +269 -> +269 | 0.00 / 0.00 / 0.00 | 14/15 | `sf_-40c` +2.3e-11 mV (100 V/s) |
| `20261010-011229-e2e3fff-real-bias-core-postlayout` | `20261220-040738-55c8db71-real-bias-core-postlayout` | 15/15 | +257 -> +257 | 0.00 / 1.75 / 1.75 | 6/15 | ss_27c -1.75, sf_125c +0.25, fs_27c -0.03 |

No corner changed status or half-rate-guard grade, and no corner's
old-to-new delta approaches the campaign's one stated tolerance (the 10 mV
half-rate guard): the largest is 1.75 mV of VPOR-down at ss/27 C on the
post-layout real-bias record. VPOR-up is unchanged to within 3.2e-9 V at
100 V/s (the primary rate) and within 1.88e-7 V at 50 V/s (the half-rate
guard; the largest is real-bias-core `tt_-40c`, 2.695486172867621 V ->
2.6954859849224957 V). The three ideal-bias records reproduce their
predecessors at every extracted edge except one VPOR-down edge, post-layout
`sf_-40c` at 100 V/s (2.3e-14 V). What moves beyond that is VPOR-down, and
only on the real-`bias_core` variants, whose VREF and BIAS_OK path shows floating-point-level differences
(end-of-sweep `v(vref)` within 5e-11 to 2.6e-8 V) between ngspice-46 /
`c6d73a35` and ngspice-47 / `f6eeac7`. Three binding-corner labels moved,
each where two corners sat within 0.3 mV of each other: real-bias-core
hysteresis max 156.34 mV at ss/27 C -> 156.09 mV at fs/-40 C; post-layout
real-bias-core hysteresis max 157.01 mV at fs/-40 C -> 157.66 mV at ss/27 C,
and VPOR-down max 2.5570 V at ss/27 C -> 2.5553 V at fs/27 C. Every binding
value stays within 1.75 mV of its predecessor's. The pin is not the only
thing that moved -- engine, runner klt and transport moved with it -- so the
deltas are successor versus predecessor as run, not a PDK-only isolation; the
model library file the two clients resolved is byte-identical (`sky130.lib.spice` sha256 `48de7c67...`
in every klt report, October and December). The three `real-bias-core`
replays hold the bias_core revision BEFORE the #455 OK-detector changes,
which is what their predecessors measured; the November 24 record
`20261124-032201-1de4b460-real-bias-core` is NOT a successor of
`20261009-054331-79eebd4-real-bias-core`: its deck carries the #455 bias_core
(XRT L 17.5 -> 350 um, resized XMOKA/B, XMOL1/2, XMOK2, XMOK2P, and a new
XMOKH), so it is a later circuit. Six batch launches were refused for fleet
capacity (`batch_no_capacity`, 224 vCPU budget saturated) before they ran;
each was re-submitted unchanged with `run --retry-failed` and is counted in
its successor's "refused earlier attempts" column. Nothing ran locally.

The seven mismatch-MC records cited under the new pin
(`20261115-002854-ad5bbeda`, `20261117-042350-6b30b777`,
`20261121-021436-42491e20`, `20261121-114636-63e27cba`,
`20261121-115035-c591b93b`, `20261123-210152-13bbc7b2`,
`20261123-210355-a21a8ca0`, all `-real-bias-core-mismatch-mc`) were not
re-run: their per-job klt reports were restored from the artifact store
(`klt artifact get <manifest> --all --prefix sim/.work/.stage/por-comparator-thresholds/<record-id>/mc_`)
and checked against the committed manifests. All 60 reports re-hash to their
manifest entry; every one names the pin as its executed open_pdks stamp
(`stamp_scope: executed`, `models_lib_comparison: match`), every job id equals
the one the record lists, and the aggregate recomputed with the shared
`fleet_pdk_fields()` equals each record's `pdk.fleet_*` block (6/6 jobs per
record, 15/15 for `c591b93b` and `a21a8ca0`). Those records stand as written.
For the #683 reconciliation: the two November 24 records
(`20261124-032201-1de4b460-real-bias-core`,
`20261124-031933-1df0a90f-real-bias-core-biaspex`) carry no `fleet_*` fields,
but their stored per-job reports likewise name the pin on both jobs each.
