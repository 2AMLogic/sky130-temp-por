# DR-006: Recommended sky130 Iq rows (TBD-4 / TBD-5 / TBD-6) from the committed iq-top evidence

- **Status**: proposed (recommendation only; ratification is the two-key
  ceremony, not this record). Awards no T1 tier, relaxes nothing, and does not
  edit `README.md`'s table.
- **Date**: 2026-10-09
- **Decided by**: Loom Builder agent, issue #136
- **Revised**: 2026-12-04, Loom Builder agent, issue #609 — §3 re-reviewed against
  the solver-sensitivity records E12 (#160) and E12b (#608); §6 records the
  two-key disposition. §1-§5 retain the 2026-10-09 measurements. §3 clarifies
  the reset measurement window, and §6 updates the missing experiments.
- **Revised**: 2026-12-06, Loom Builder agent, issue #618 — the two open rulings
  of §6.4 (the TBD-4 por-iq quoting condition and the TBD-5 temp-iq definition)
  are decided in [DR-010](DR-010-por-iq-quoting-condition-and-temp-iq-definition.md),
  which supersedes §6.4 for those two rows and records the first natural-reset
  measurement. The TBD-6 row, §1-§5 and §6.1-§6.3 are unchanged.

## Context

[DR-003](DR-003-ratify-target-spec-recommendation.md) row 7 split the README
"Iq (block total)" row into `[TBD-4]` por-iq, `[TBD-5]` temp-iq and
`[TBD-6]` iq-total and carried no number. [DR-004](DR-004-por-threshold-hysteresis-ramp-recommendation.md)
did the same job for the POR rows. The Iq evidence is now on `main`: record
**20261009-191705-df85523** (`sim/iq-top/records/20261009-191705-df85523.md` and `.json`, issue #107):
the unchanged assembled `design/netlist/temp_por_top.spice`, 5 MOS corners
(tt, ss, ff, sf, fs) x {-40, 27, 125 C} x {2.97, 3.30, 3.63 V} = 45 points in
each of two directly simulated states (por-iq: RESETn forced low; iq-total:
natural released state) = **90 points, 73 `ok`, 17 non-`ok`**. temp-iq is the
derived incremental iq-total - por-iq. The record states that the TBD-4/5/6
rows "are owned by a follow-on decision record"; this is that record.

Every number in §1-§5 is read from record **20261009-191705-df85523** (no
simulation was run for this DR); numbers marked "derived" are arithmetic on
that record's numbers and are the only ones not printed in it. §6 also cites
the comparator, solver-sensitivity and pad-load records. Per CLAUDE.md and
`spec/porting-plan.md` §2.7, no gf180-temp-por number is used or compared against.

Value-tag conventions applied (`spec/porting-plan.md` §1.1 and §3.2): each
row needs a named binding corner and a statistical-basis tag; Iq is a
budget/limit row, so the basis is **[CWC]** (worst point of the deterministic
corner grid, mismatch not modeled). A row with no stated basis, or whose grid
has a failing point inside the envelope, is not ratifiable. §2.7 adds that any
Iq figure not produced by block-level measurement is provisional.

## Decision

**Recommend: none of the three Iq rows is recommendable as a ratifiable value
yet.** The observed ok-point extremes are recorded below as *provisional,
[CWC], evidence-only* so that downstream work can cite them. No ceiling is
proposed, and no failing point is hidden under one.

### 1. Grid data (all numbers: record 20261009-191705-df85523, uA)

**por-iq** (direct; RESETn forced low by VRST; 45/45 `ok`):

| corner / T | 2.97 V | 3.30 V | 3.63 V |
|---|---|---|---|
| tt -40 C | 70.623 | 90.496 | 111.688 |
| tt 27 C | 62.509 | 79.443 | 97.643 |
| tt 125 C | 55.395 | 69.403 | 84.558 |
| ss -40 C | 64.367 | 83.158 | 103.302 |
| ss 27 C | 57.030 | 72.993 | 90.241 |
| ss 125 C | 50.836 | 64.076 | 78.484 |
| ff -40 C | 77.125 | 98.053 | 120.264 |
| ff 27 C | 68.190 | 86.065 | 105.179 |
| ff 125 C | 60.059 | 74.789 | 90.638 |
| sf -40 C | 64.592 | 83.862 | 104.518 |
| sf 27 C | 57.492 | 73.901 | 91.626 |
| sf 125 C | 51.447 | 65.056 | 79.845 |
| fs -40 C | 76.863 | 97.318 | 119.027 |
| fs 27 C | 67.702 | 85.145 | 103.806 |
| fs 125 C | 59.474 | 73.873 | 89.385 |

**iq-total** (direct, own simulation, never a sum; **X** = non-`ok`, the value
shown is the non-physical settled number the record printed, not a measurement
of Iq; 28/45 `ok`):

| corner / T | 2.97 V | 3.30 V | 3.63 V |
|---|---|---|---|
| tt -40 C | 24.427 | 29.237 | 34.515 |
| tt 27 C | 19.878 | **X** (-1547.102) | **X** (-7776.200) |
| tt 125 C | 17.111 | 19.362 | 21.813 |
| ss -40 C | 23.094 | **X** (-4666.624) | **X** (-1232.266) |
| ss 27 C | **X** (-4675.618) | **X** (22.097) | **X** (-4668.941) |
| ss 125 C | 16.424 | 18.554 | 20.875 |
| ff -40 C | **X** (-5276.614) | 30.919 | 36.504 |
| ff 27 C | **X** (-6206.566) | **X** (-7737.648) | **X** (-6198.869) |
| ff 125 C | 17.863 | 20.256 | 22.861 |
| sf -40 C | **X** (-6202.218) | 30.043 | **X** (-2703.334) |
| sf 27 C | 20.405 | 23.826 | 27.565 |
| sf 125 C | 17.491 | 19.780 | 22.267 |
| fs -40 C | 23.695 | **X** (-6124.676) | **X** (-1239.155) |
| fs 27 C | 19.344 | 22.651 | 26.277 |
| fs 125 C | 16.732 | **X** (-1760.862) | **X** (-6327.092) |

**temp-iq** (derived incremental = iq-total - por-iq; "excl." where iq-total is
non-`ok`; 28/45 `ok`):

| corner / T | 2.97 V | 3.30 V | 3.63 V |
|---|---|---|---|
| tt -40 C | -46.196 | -61.259 | -77.173 |
| tt 27 C | -42.631 | excl. | excl. |
| tt 125 C | -38.285 | -50.041 | -62.745 |
| ss -40 C | -41.273 | excl. | excl. |
| ss 27 C | excl. | excl. | excl. |
| ss 125 C | -34.412 | -45.523 | -57.610 |
| ff -40 C | excl. | -67.134 | -83.759 |
| ff 27 C | excl. | excl. | excl. |
| ff 125 C | -42.195 | -54.533 | -67.776 |
| sf -40 C | excl. | -53.819 | excl. |
| sf 27 C | -37.087 | -50.075 | -64.061 |
| sf 125 C | -33.956 | -45.276 | -57.578 |
| fs -40 C | -53.168 | excl. | excl. |
| fs 27 C | -48.358 | -62.493 | -77.529 |
| fs 125 C | -42.742 | excl. | excl. |

**temp_core attribution delta** (temp_core sub-cell current in iq-total minus in
por-iq; attribution only, from the same runs; 28/45 `ok`):

| corner / T | 2.97 V | 3.30 V | 3.63 V |
|---|---|---|---|
| tt -40 C | 2.777 | 2.825 | 2.871 |
| tt 27 C | 3.515 | excl. | excl. |
| tt 125 C | 4.614 | 4.668 | 4.722 |
| ss -40 C | 2.751 | excl. | excl. |
| ss 27 C | excl. | excl. | excl. |
| ss 125 C | 4.583 | 4.637 | 4.690 |
| ff -40 C | excl. | 2.868 | 2.922 |
| ff 27 C | excl. | excl. | excl. |
| ff 125 C | 4.662 | 4.725 | 4.790 |
| sf -40 C | excl. | 2.845 | excl. |
| sf 27 C | 3.542 | 3.592 | 3.642 |
| sf 125 C | 4.642 | 4.697 | 4.751 |
| fs -40 C | 2.740 | excl. | excl. |
| fs 27 C | 3.474 | 3.523 | 3.571 |
| fs 125 C | 4.574 | excl. | excl. |

Record summary extremes (`ok` points only, as printed in the record): por-iq
50.836 (ss, 125 C, 2.97 V) .. 120.264 (ff, -40 C, 3.63 V), median 78.484;
iq-total 16.424 (ss, 125 C, 2.97 V) .. 36.504 (ff, -40 C, 3.63 V), median
22.040; temp-iq -83.759 (ff, -40 C, 3.63 V) .. -33.956 (sf, 125 C, 2.97 V),
median -51.622. The temp_core attribution delta (per-point table of the
record, `ok` points) spans 2.740 (fs, -40 C, 2.97 V) .. 4.790 (ff, 125 C,
3.63 V); the record's summary prints the iq-total-state temp_core current as
2.740 .. 4.792 uA.

### 2. Accounting for all 90 points

- **por-iq: 45 points, all `ok`, all used** (status counts `{'ok': 45}`).
- **iq-total: 45 points; 28 `ok` and used; 17 non-`ok`, excluded from every
  statistic, reasons below.** None is excluded for being large or small; the
  record excludes only on the documented non-physical-branch signature.
- **temp-iq: 45 derived points; 28 used; 17 excluded** because their
  iq-total is non-`ok` (the por-iq half is fine). The record's temp-iq status
  counts are `{'ok': 28, 'excluded': 17}`.
- 45 + 28 + 17 = 90 points of the iq-total/por-iq grid are accounted for
  (45 por-iq + 28 ok + 17 non-ok iq-total); temp-iq adds no independent
  simulation.

**The 17 non-`ok` points** (all `non-physical-branch`, all iq-total state,
record 20261009-191705-df85523 "Excluded / flagged points"):

| # | point | signature (record) |
|---|---|---|
| 1 | tt 27 C 3.30 V | PTAT -2.024 V; total -1547.102 uA; temp_core -1566.780 uA |
| 2 | tt 27 C 3.63 V | NB 5.16 V; total -7776.200 uA |
| 3 | ss -40 C 3.30 V | NB 4.896 V; total -4666.624 uA |
| 4 | ss -40 C 3.63 V | no node out of range; total -1232.266 uA |
| 5 | ss 27 C 2.97 V | PTAT -2.024 V, NB 4.502 V; total -4675.618 uA |
| 6 | ss 27 C 3.30 V | **PTAT -2.024 V only; total +22.097 uA, temp_core +3.542 uA (positive)** |
| 7 | ss 27 C 3.63 V | PTAT -2.024 V, NB 5.162 V; total -4668.941 uA |
| 8 | ff -40 C 2.97 V | PTAT 4.478 V; total -5276.614 uA |
| 9 | ff 27 C 2.97 V | PTAT 4.645 V; total -6206.566 uA |
| 10 | ff 27 C 3.30 V | PTAT 4.975 V, NB -2.197..-1.857 V; total -7737.648 uA |
| 11 | ff 27 C 3.63 V | PTAT 5.305 V; total -6198.869 uA |
| 12 | sf -40 C 2.97 V | PTAT 4.706 V; total -6202.218 uA |
| 13 | sf -40 C 3.63 V | no node out of range; total -2703.334 uA |
| 14 | fs -40 C 3.30 V | NB 4.896 V; total -6124.676 uA |
| 15 | fs -40 C 3.63 V | no node out of range; total -1239.155 uA |
| 16 | fs 125 C 3.30 V | PTAT -1.911 V; total -1760.862 uA |
| 17 | fs 125 C 3.63 V | NB 5.042 V; total -6327.092 uA |

Location against the ratified envelope ([DR-003](DR-003-ratify-target-spec-recommendation.md)
rows 1 and 6: -40..+125 C, 2.97-3.63 V): **all 17 are inside it.** Every grid
point is at one of the three ratified temperatures and one of the three
ratified supplies (several sit on the envelope edge, which is inclusive), so no
non-`ok` point can be excluded as out-of-envelope. Distribution: by
temperature, 7 at -40 C, 8 at 27 C, 2 at 125 C (27 C loses 8 of its 15 points,
including the nominal tt/27 C/3.30 V point); by corner tt 2, ss 5, ff 4, sf 2,
fs 4. Sixteen of the 17 have a negative total and a temp_core current below
-1 nA (#4, #13 and #15 show no node outside range and are flagged by the
negative-current test alone); #6 is flagged only by the PTAT range test while
its current is positive.

**What #86 explains (verified, not assumed).** Issue #86 (open) concerns six
failing points of the *standalone* `temp_core` startup records
`sim/temp-core-startup/records/20260826-053032-ee63b45.md` (tt -40 C 3.30 V,
tt 125 C 3.30 V, ff -40 C 3.30 V) and
`sim/temp-core-startup-en-delayed/records/20260826-054047-ee63b45.md`
(tt 27 C 3.63 V, tt 125 C 3.63 V, sf -40 C 2.97 V). Matching those by point
identity against the 17 above: only **two coincide** (tt 27 C 3.63 V = #2,
sf -40 C 2.97 V = #12). The other four #86 points are `ok` in 20261009-191705-df85523
(tt -40 C 3.30 V 29.237; tt 125 C 3.30 V 19.362; ff -40 C 3.30 V 30.919;
tt 125 C 3.63 V 21.813), and the other 15 non-`ok` points are not in #86's
list. What #86 and the 17 share is the *signature* documented in
`design/temp_core.md` (negative temp_core supply current, PTAT/NB railed
outside `[-0.3 V, VDD+0.5 V]`), which `design/temp_core.md` reports moves to a
different point set when the solver tolerance changes. #86's cause is itself
undemonstrated (its open acceptance criteria), so this DR does not claim #86
*explains* any of the 17: it can only say the 17 are the same documented class
of artifact, in the assembled design, with its cause open. Whether they are
solver artifacts or real latch-up branches of `temp_core` is **not
established by any committed record**.

### 3. Per-row recommendation

**Reviewed 2026-12-04 (issue #609).** The three "missing experiment" lists
below are as of 2026-10-09. The TBD-6 list has since been run twice (E12, E12b);
the TBD-4 and TBD-5 lists have not. [§6](#6-two-key-decision-review-2026-12-04-issue-609)
is the current state: the candidate limit's exact scope and units, the
disposition per row, and what reopens each. The recommendations are unchanged —
none of the three rows is recommendable.

**TBD-4, por-iq: not recommendable yet as a ratifiable value.** Data are
complete (45/45 `ok`), so a provisional **[CWC]** observed maximum exists:
**120.264 uA, binding corner ff / -40 C / 3.63 V** (record 20261009-191705-df85523). But the
state itself is the problem. In E10's por-iq run, the testbench forces the
RESETn output low with VRST throughout the 25-30 ms measurement window.
See §6.2(a) for the unforced startup trace. The record reports
46.343 / 72.622 / 112.162 uA (min/median/max, binding ff / -40 C /
3.63 V) of that current as contention between the output stage and VRST, and
"por-iq less contention" as 4.404 .. 8.102 uA (max at ff / -40 C / 3.63 V).
Ratifying either figure would encode a testbench artifact (the 120 uA) or a
number the record labels as not a proposed ceiling (the 8 uA). Missing
experiment: an agreed supply condition and window for measuring settled
por-iq with RESETn naturally low, then the 45-point grid in that state.

**TBD-5, temp-iq: not recommendable yet.** The incremental
iq-total - por-iq is **negative at every one of the 28 `ok` points**
(-83.759 .. -33.956 uA, record 20261009-191705-df85523) because por-iq contains the forced-reset
contention that iq-total does not. As defined it is not a sensor current and
cannot carry a [CWC] ceiling. The temp_core attribution delta (2.740 ..
4.790 uA over the 28 `ok` points; binding corner ff / 125 C / 3.63 V) is the
only sensor-own figure, but it is attribution, not an independent
verification (§1.1 requires independent verification), covers `temp_core`
only (no output buffer exists; PTAT/CTAT are unloaded in the record's "Absent
coverage"), and misses the 17 excluded points, eight of which are on the
27 C row where it is otherwise ~3.5 uA. Missing experiments: (a) the TBD-4
state definition above, so the increment has a meaningful baseline; (b)
resolution of the 17 iq-total points; (c) an Iq measurement with the
buffer/load assumption of [DR-005](DR-005-temp-buffer-scope-and-load-assumption.md).

**TBD-6, iq-total: not recommendable yet.** 17 of 45 points, including the
nominal tt / 27 C / 3.30 V point and 8 of 15 points at 27 C, are non-`ok`
inside the ratified envelope. The 28 `ok` values (16.424 ss/125 C/2.97 V ..
36.504 ff/-40 C/3.63 V; median 22.040) are a *survivor* set; the maximum of
the survivors is not the grid maximum, because the missing points include
the fast/cold-and-27 C neighbours of the survivors' maximum (e.g. ff -40 C
2.97 V, and every ff 27 C point). A ceiling taken from 36.504 would hide 17
failing points under it, which this DR does not do. Missing experiment: a
re-run of the iq-total grid (at minimum the 17 points, plus a replicate of
all 45 with a changed solver setting to see whether the failing set moves,
the check `design/temp_core.md` describes) that either lands every in-envelope
point on the physical branch, or shows a point is a real failing state of the
design (a design issue, not an Iq number). That is the demonstration #86
asks for, applied to the assembled block. Until then, any statement about
iq-total must be "28/45 points settled; 17 non-physical".

### 4. Statistical basis and limitations

- Basis for any eventual value: **[CWC]**, worst point of the corner grid
  (`spec/porting-plan.md` §3.2). No mismatch Monte Carlo and no ll/hh
  passive-skew axis were run (record "Absent coverage").
- **Attribution-sum discrepancy.** Two different things must not be conflated.
  (i) The record's sub-cell ammeter sum equals the direct -i(BVDD) to
  2.6e-16 (por-iq) and 2.0e-16 (iq-total) relative over `ok` points; the
  record itself calls this a KCL/instrumentation check, not independent
  physical evidence. (ii) The *derived temp-iq* does not equal the temp_core
  attribution delta: e.g. tt / 27 C / 2.97 V is -42.631 vs +3.515 uA, because
  por_output_chain goes 60.584 -> 14.453 uA between the states and por-iq
  carries the contention. This ~tens-of-uA mismatch between the two ways of
  reading "temp-iq" is a stated limitation, and is why TBD-5 is not
  recommendable. iq-total remains directly measured, never a sum
  (`spec/porting-plan.md` §1.1).
- iq-total at tt / 27 C / 3.30 V has **no local cross-check** (the single
  local run was stopped; record "Local cross-check"); por-iq at that point
  agrees fleet vs local at 79.443 uA. The fleet PDK commit is not reported
  by the runner.
- Constant-VDD settled current only: no ramp inrush, no brown-out. PTAT/CTAT
  unloaded. MASSIST is not separated inside the por_output_chain figure.
- §2.7 warning stands: block-level Iq numbers are provisional until the
  failing points are resolved.

### 5. What this DR does not cover

- **TBD-1 (temperature error) belongs to #105.** No accuracy claim here.
- **Post-layout parasitics** belong to #124 and the
  `spec/porting-plan.md` §3.6 re-verification; all numbers here are
  pre-layout schematic simulation.
- POR thresholds, hysteresis and supply ramp (DR-004), the sensor-output row
  (DR-005), and the `temp_core` startup root cause (#86) are not decided here.
- No netlist change is proposed, and no design-sizing change (the always-on
  MASSIST cost is a design question for a separate record).

## 6. Two-key decision review (2026-12-04, issue #609)

**Decision reviewed: can any of TBD-4, TBD-5 or TBD-6 go to the independent EE
and market keys, with the release check #137 describes (the #78 procedure)?
No. Nothing is released. All three rows stay `[TBD]`, this record stays
`proposed`, and no ratification PR is opened, because there is no value for the
keys to rule on.**

### 6.1 What changed since 2026-10-09

Two committed records, both on the natural-release `iq-total` state only:

- **E12** (#160, `sim/iq-top/records/20261011-073715-9d8605a-solver-sensitivity`):
  the whole 45-point grid under `trtol7` and `reltol2e-4` beside a `baseline`
  control, on the pre-#455 DUT. Its `baseline` reproduces E10 exactly.
- **E12b** (#608, `sim/iq-top/records/20261204-002335-58edda92-solver-sensitivity`):
  a fresh `baseline` (`method=gear trtol=50`) and `trtol20` on the current
  as-drawn DUT (`24adbcf0...`, the post-#455 `bias_core` OK-detector update),
  open_pdks `f6eeac7d...`, `ngspice-47`, joined by corner ID to E10 and E12.

`por-iq` was not re-run, so TBD-4 has no new measurement, and `temp-iq` is
derived from it.

### 6.2 The three identifications

**(a) por-iq: the integrator's reset state and the forced-low contention.**
`temp_por_top` has the pins `VDD VSS PTAT CTAT RESETn`. `RESETn` is an output
and there is no reset or enable input: `temp_core.EN` is wired to `RESETn`
inside the block (`design/netlist/temp_por_top.spice`).

- **Natural reset during startup.** In E10's unforced `tt_-40c_2.97v` run
  (graded `ok`), VDD is 2.970 V at both samples. At 0.982 ms, `RESETn` is
  0.575 nV. At 25.068 ms, inside the settled-current window, it is 2.672 V.
  The output-chain timer delays release after the rail rises. This shows
  natural reset at the operating rail. Whether the current settles while
  reset is still asserted is open. [E10 iq-total traces](../../sim/iq-top/corners/20261009-191705-df85523/iq-total.traces.json.gz)
- The 2.6908-2.7130 V VPOR-up range in DR-004 row 2a is for the isolated
  comparator with real bias. In E8, VPOR-up exceeded 2.97 V in 5 of 300
  fresh mismatch draws. The assembled output has its own release timing.
  [DR-004](DR-004-por-threshold-hysteresis-ramp-recommendation.md) · [E8](../../docs/characterization-report.md#e8)
- **E10's settled por-iq measurement.** A 0 V source (`VRST`) holds `RESETn`
  low throughout the 25-30 ms window. Contention against that source accounts
  for 46.343 / 72.622 / 112.162 uA (minimum / median / maximum), or
  91.03-93.45 % of the measured supply draw per corner. Subtracting it gives
  4.404-8.102 uA. A direct unforced measurement requires a specified VDD,
  ramp history and observation window in which reset holds and current settles.

**(b) temp-iq: the derived nature and the load assumption.**

- **Derived.** `temp-iq = iq-total - por-iq` per corner is the difference of two
  direct simulations, negative at every `ok` point (-83.759 .. -33.956 uA)
  because the por-iq half carries the contention and the iq-total half does
  not. The sensor follows `RESETn`. E10 observes both natural states at the
  same VDD during startup and after release, but qualifies settled current
  only after release in the unforced run. A meaningful increment needs
  reproducible, settled measurements in both natural states at the same VDD.
  The `temp_core` sub-cell attribution delta (2.740 .. 4.790 uA at the 28
  `ok` points, largest at ff / 125 C / 3.63 V) comes from the same deck's
  KCL check. Independent verification of a sensor-current value is still open.
- **Load.** E10 leaves PTAT/CTAT open, so no sensor-output load current is in
  either state. [DR-005](DR-005-temp-buffer-scope-and-load-assumption.md) (b)
  fixes the reference load for claims at 1 TOhm, `Cload = 0`, and states a
  proposed `>= 1 GOhm` PTAT pad requirement. At tt / 27 C / 3.3 V in E18's
  `temp_core` and `bias_core` bench, the 1 GOhm PTAT load draws 1.410 nA.
  The bench supply current (`guard_isup`) is 7.2797731 uA for `ref` and
  7.2797734 uA for `ptat_1g`. The effect of loading on worst-corner supply
  current remains open. Any proposed row must state its pad resistances and
  capacitances. [E18 record](../../sim/temp-core-pad-load/records/20261203-211141-df3355b8.json)

**(c) iq-total: physical grid coverage of the direct measurement.**

- **Across the five distinct runs** (E10, which equals the E12 `baseline`
  exactly; E12 `trtol7`; E12 `reltol2e-4`; E12b `baseline`; E12b `trtol20`),
  **38 of 45 corners have at least one physical settled landing and 7 have
  none**: tt / 27 C / 3.30 V (nominal), all three ss 27 C points and all three
  ff 27 C points. By temperature: -40 C 15/15, 27 C 8/15, 125 C 15/15. Only 4
  corners are `ok` in all five runs.
- **On the current as-drawn DUT, same campaign:** `baseline` 24 `ok` / 21
  non-physical; `trtol20` 24 `ok` / 19 non-physical / 2 nonconverged (two
  `fs_27c` waveforms over 5.3 GB were not returned). 21 corners are `ok` in
  both and **18 in neither** — all 15 points at 27 C and the three ff -40 C
  points, **including ff / -40 C / 3.63 V, the corner of the E10 maximum**:
  there the fresh `baseline` settles at 36.482 uA with `v(ptat) = -2.097 V`
  (railed) and is flagged, and `trtol20` lands at -2663.798 uA.
- **The failure set moves with the solver.** 37 of 45 corners change status
  between runs; 24 of the 28 E10 `ok` points are not `ok` in at least one run.
  This is consistent with a numerical artifact, but no committed record
  establishes the cause (E5d is matrix-level only, and the signature recurs in
  every whole-block record).
- **The value is reproducible where it lands.** At the 34 corners with two or
  more `ok` landings the settled currents agree within the predeclared 1 %
  (E10 against fresh `baseline`: 0.16 % at the 18 shared corners; fresh
  `baseline` against `trtol20`: <= 1.23e-11 at 21). The open question is
  whether a corner lands on the physical branch, not what the current is.
- **The 17 E10 exclusions, combined over all runs:** 10 recovered-solver-sensitive,
  4 reproduced-non-physical (`ss_27c_3.30v`; `ff_27c` at all three supplies),
  3 unresolved (`tt_27c_3.30v`, `ss_27c_2.97v`, `ss_27c_3.63v`), 0
  physical-failure. Nominal is still unknown: non-physical in every graded
  run (fresh `baseline` +23.236 uA with `v(ptat) = -2.024 V` and
  `v(ptat_trim) = -7120 V`; `trtol20` -3185.786 uA; no `trtol7` result). A
  recovered label shows a physical landing exists under some setting; it is
  not a demonstration that the corner is physical.

### 6.3 Candidate limit: recorded, not proposed

| | iq-total, natural release |
|---|---|
| Quantity | Settled VDD supply current of the as-drawn `temp_por_top` with `RESETn` released and `temp_core` enabled through the internal `RESETn -> EN` feedback |
| Conditions | Transient from 0 V, 10 kV/s ramp, VDD held constant; `I` = time-weighted mean of `-i(BVDD)` over 25-30 ms; the E10/E12/E12b settling and physicality checks |
| Grid | {tt, ss, ff, sf, fs} x {-40, 27, 125 C} x {2.97, 3.30, 3.63 V}; basis **[CWC]**; mismatch not modeled; no ll/hh axis |
| Exclusions | PTAT/CTAT open (no load current); no ramp inrush; no brown-out; pre-layout schematic |
| Units | uA of positive supply draw (A x 1e6). klt's `iq_trail_neg` is the same quantity with the opposite sign, in A (E12b sign and units check) |
| Largest physical landing | **36.504 uA at ff / -40 C / 3.63 V** (E10, E12 `baseline`, E12 `trtol7` — all on the pre-#455 DUT). Within the current-DUT campaign alone: 35.388 uA (sf / -40 C / 3.63 V, `trtol20`) |

Why this is not a ceiling:

1. **The grid still has failing points inside the envelope.** 7 corners,
   nominal included, have no physical landing in any run. The Context rule of
   this record makes such a row non-ratifiable, and the 7 are not shown to lie
   below 36.504 uA: at 27 C the 8 covered corners read 19.344-27.565 uA, which
   is an observation about other corners, not a bound on these.
2. **The binding corner is unverified on the current design.** 36.504 uA exists
   only on the pre-#455 netlist; on the current DUT ff / -40 C / 3.63 V is
   non-physical in both fresh runs.
3. **An observed maximum is not a derivation.** A `[CWC]` ceiling is the worst
   point of a complete physical grid on one DUT in one campaign; the union of
   partial landings across two netlists, two PDK pins and two ngspice versions
   is not that grid (24/45 in the current-DUT `baseline`).

Por-iq has no candidate ceiling. Its only settled-current grid uses the
reset clamp, and the startup trace leaves the unforced settling window open.
Temp-iq also has no candidate ceiling. The forced comparison gives a negative
increment, and the attribution delta measures a different quantity.

### 6.4 Disposition

| Row | Missing evidence or decision | Owner | What reopens the decision |
|---|---|---|---|
| TBD-4 por-iq | Choose VDD, ramp history and observation window for the integrator's reset-current budget. On the as-drawn DUT, measure supply draw in uA without `VRST` and verify at each corner that `RESETn` stays asserted and current settles throughout the window. | Operator chooses the condition and the Iq campaign measures it (#618). | The condition is ruled and all 45 points yield physical, settled reset current for a `[CWC]` maximum. |
| TBD-5 temp-iq | Choose the incremental block current, the sensor's own released current, or whole-block ceilings only. State the DR-005 (b) loads for a retained sensor row. Keeping the increment requires two qualified, settled natural states at the same VDD. | Operator rules in #618. The #618 and #619 campaigns supply the measurements. | Definition ruled, loads specified, and, for the increment, TBD-4 and TBD-6 closed with a comparable pair. |
| TBD-6 iq-total | (1) A physical settled landing at the 7 never-`ok` corners, or a demonstrated cause of the non-physical landings plus a setting that avoids them. (2) One same-campaign 45/45 physical run on the current as-drawn DUT whose `ok` set does not move between two settings. (3) The `[CWC]` maximum of that run; post-layout re-verification per `spec/porting-plan.md` §3.6 before signoff | The assembled-block physicality work (#616 ramp bench, #153 brown-out) informs the setting; the settled-Iq campaign is tracked in #619 | (1) and (2) done, then a superseding DR proposes the value and a dedicated ratification PR goes to both keys with the #137 release check |

Until then the item-5 `iq` row stays `"ratified": false` with no released
limit, units or operating state for #610 to cite; #610 keeps that gap explicit
(#606).

### 6.5 What this review does not do

- No simulation was run and no record under `sim/` is changed.
- No value is proposed, relaxed or withdrawn; `README.md`, `spec/target-spec.md`
  and every signoff file are untouched.
- It does not rule on the cause of the non-physical landings (#86, #150, #153
  and #616 own that), and it does not choose the por-iq quoting condition or
  the temp-iq definition — both are recorded as open rulings (#618).

## Alternatives considered

- **Recommend a ceiling from the 28 `ok` iq-total points (e.g. 36.504 uA
  rounded up)** — rejected: it would hide the 17 failing in-envelope points,
  including the nominal corner.
- **Declare the 17 out-of-scope as "solver artifacts"** — rejected: #86's cause
  is undemonstrated, and its list overlaps only 2 of the 17 by point.
- **Recommend por-iq = 120.264 uA (ff / -40 C / 3.63 V)** — rejected as a
  ratifiable value: dominated by a testbench-forced contention current.
- **Recommend por-iq less contention (4.404..8.102 uA) as por-iq** — rejected:
  the record flags it as a comparison figure, not a ceiling, and it is a
  difference of quantities rather than a direct simulation of a state.
- **Recommend the temp_core attribution delta as temp-iq** — rejected: it is
  attribution only and misses 17 points.
- **Carry gf180 Iq figures** — rejected (CLAUDE.md, `spec/porting-plan.md` §2.7).

Alternatives considered in the 2026-12-04 review (§6):

- **Release iq-total at the largest physical landing, 36.504 uA (ff / -40 C /
  3.63 V), rounded outward** — rejected: 7 in-envelope corners including
  nominal have no physical landing in any of five runs, the binding corner is
  non-physical in both current-DUT runs, and an observed maximum is not a
  derivation.
- **Release iq-total for -40 C and 125 C only, where every corner has a
  physical landing** — rejected: a ceiling that excludes room temperature is
  not a spec row, and only 4 corners are `ok` in every run.
- **Read E12b's 10-of-17 recovery as closing TBD-6** — rejected: a recovered
  label shows a physical landing exists under some setting, not that the corner
  is physical under the design's own deck; 7 corners have none, and the
  current-DUT `baseline` is 24/45.
- **Redefine temp-iq as the `temp_core` sub-cell supply current** — not
  adopted here: it is a different quantity from the incremental block current
  the row names, and the choice between them is a spec-structure ruling
  (§6.4, #618).
- **Open a ratification PR so the "defer" itself goes through the keys** —
  rejected: there is no value for the keys to rule on; the #137 ceremony
  ratifies a proposed value.

## Spec lines affected

README.md "Target specification" row "Iq (block total)" (`[TBD-4]` /
`[TBD-5]` / `[TBD-6]`). This record changes none of it. If the operators
accept it, the only recommended README change is to annotate the row's
status "not ratified; evidence 28/45 iq-total points settled, see DR-006". No
ratified row (1, 6) is touched.

The 2026-12-04 review (§6) changes no row either: `[TBD-4]`, `[TBD-5]` and
`[TBD-6]` stay `not ratified`, `spec/target-spec.md` is untouched, and the
item-5 `iq` row keeps `"ratified": false` with no limit to cite. If the
annotation above is ever made, it must quote the §6.2(c) coverage rather than
"28/45".

## Consequences

- TBD-4, TBD-5 and TBD-6 all stay open; the row cannot be ratified from the
  current evidence. Closing it needs: a spec-level por-iq state definition;
  resolution (or demonstration as real) of the 17 iq-total points, with a
  solver-sensitivity replicate; then a superseding Iq record and a DR that
  supersedes this one.
- Verification work that reports Iq must quote it as "provisional, 28/45
  settled", not as a margin against any bound.
- The finding that tt / 27 C / 3.30 V, the nominal point, does not settle in
  the assembled iq-total run strengthens the case for finishing #86 for the
  assembled design before any Iq ratification.
- The ok-point survivor statistics (16.424 .. 36.504 uA) are biased toward
  125 C (13 of 15 points ok there vs 7 of 15 at 27 C); do not read the
  survivor median as a typical value.
- 2026-12-04 (§6): no Iq limit is released, so there is no limit, units or
  operating state for #610 to grade against. The `iq` citation of #606 stays
  an explicit gap until §6.4's reopen conditions are met (#618, #619).
- The TBD-6 question is now "which setting lands all 45 corners on the physical
  branch in one campaign on the current DUT?", not "are the 17 non-physical
  points artifacts?". Because the current-DUT `baseline` is 24/45 against E10's
  28/45, a future ceiling must be measured on the current netlist, not
  inherited from E10's maximum.
