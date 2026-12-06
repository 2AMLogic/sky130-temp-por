# DR-010: por-iq quoting condition and temp-iq definition after the 2026-12-06 operator ruling, with the first natural-reset measurement

- **Status**: proposed (records an operator ruling and its first measurement;
  proposes no value, awards no T1 tier, relaxes nothing, and does not edit
  `README.md`'s table or `spec/target-spec.md`. Ratification is the two-key
  ceremony, not this record).
- **Date**: 2026-12-06
- **Decided by**: operator ruling (@rjwalters, attended `/fleet:decide` round
  20261206-r27, slate F, "approve all"), option `fixed-core`; recorded by the
  Loom Builder agent, issue #618.
- **Supersedes**: [DR-006](DR-006-iq-rows-recommendation.md) §6.4 rows TBD-4
  and TBD-5 only. DR-006 stays the record for TBD-6 (iq-total, issue #619).

## Context

[DR-006](DR-006-iq-rows-recommendation.md) §6 left two of the three Iq rows
waiting on operator decisions, not on data:

- **TBD-4, por-iq.** The only settled por-iq grid (record
  `20261009-191705-df85523`, E10) holds `RESETn` low with a testbench source,
  and 91.03-93.45 % of that current is the output stage's contention against
  the clamp. `temp_por_top` has no reset input (`RESETn` is an output and
  drives `temp_core.EN` internally), so the block is in reset only while VDD
  is below its rising threshold; the forced state is one an integrator cannot
  present.
- **TBD-5, temp-iq.** `iq-total - por-iq` is negative at every one of E10's 28
  `ok` points (-83.759 .. -33.956 uA) because the por-iq half carries the
  contention. It is not a sensor current.

The operator ruled in #618. This record states the ruling as a definition,
fixes the measurement condition so the definition can be applied, and records
what the first measurement under it shows. No number is proposed.

## Decision

**1. por-iq is quoted at a FIXED in-reset VDD with natural reset.** The state
is `temp_por_top` with `RESETn` asserted by the block itself: VDD held below
the rising threshold, **no force source in the deck**. The measurement
condition is fixed by `sim/iq-top/experiment.json` `natural_reset` and
`sim/iq-top/iq_checker.py`:

- transient from a physical 0 V start, VDD = min(final, 1e4 V/s * t) held to
  30 ms (the E10 ramp history); I = time-weighted mean of `-i(BVDD)` over
  25-30 ms; `I` in uA of positive supply draw (A x 1e6);
- `ok` only if the current is settled (1 % window-to-window drift, 2 %
  trailing pk-pk), VDD is within 5 mV of target, `RESETn` stays <= 50 mV for
  the whole window (checked on the saved waveform, never assumed from VDD; a
  release inside the window is `unsettled`), and no saved node is outside
  [-0.3 V, VDD+0.5 V] with the E10 current rules;
- **the VDD value is the integrator's to supply and has not been supplied**
  (the always-on rail minimum or `por-digital-min-vdd`). This record chooses
  none. The predeclared sweep {2.2, 2.4, 2.5, 2.6, 2.68} V exists so the
  choice can be made on data; every point is below DR-004 row 2a's provisional
  VPOR-up,min (2.6908 V, sf / -40 C).

**2. temp-iq is the RELEASED `temp_core` supply current**: `i(v.xdut.vstemp)`,
the 0 V ammeter in series with the `temp_core` VDD pin, in the natural released
state. Boundary: that ammeter closes on `temp_core` alone and **excludes
`bias_core`**, which generates the shared `IBIAS` and is drawn separately by
`i(v.xdut.vsbias)`; a budget that counts the sensor as the only `IBIAS` user
adds that share. Loads: the released-state records leave PTAT/CTAT open, which
is inside the [DR-005](DR-005-temp-buffer-scope-and-load-assumption.md) (b)
reference load (1 TOhm, `Cload = 0`); at the (b) pad requirement (1 GOhm) E18
(record `20261203-211141-df3355b8`) measures 1.410 nA into the PTAT load and a
`guard_isup` change of 4.1e-8 relative at tt / 27 C / 3.3 V. The gf180-style
increment `iq-total - por-iq` is **not** the temp-iq definition.

### The first measurement under the ruling

Record **20261206-212751-d4cda11a** (`sim/iq-top/records/`, issue #618): the
as-drawn `design/netlist/temp_por_top.spice`, no reset clamp, {tt, ss, ff, sf,
fs} x {-40, 27, 125 C} x {2.2, 2.4, 2.5, 2.6, 2.68} V = 75 points, one batch
fleet request (job `klt-sim-89812a52c1e2`, runner klt 0.9.0, ngspice-47,
open_pdks `f6eeac7d...` matching the pin), submitted from `fe7257db` and
recorded from `d4cda11a`, both clean. Checker selftest record
`20261206-210947-9e57e446-checker-selftest`: 27/27.

**Status: 44 `ok`, 31 non-physical-branch, 0 unsettled, 0 nonconverged.**
Every current settled (no drift, pk-pk or VDD failure anywhere).

| VDD | ok / 15 | `ok` min | median | max | worst (max) corner |
|---|---|---|---|---|---|
| 2.2 V | 9 | 1.488 | 2.353 | 2.798 | sf / 125 C |
| 2.4 V | 9 | 1.514 | 2.385 | 3.443 | sf / 125 C |
| 2.5 V | 9 | 1.526 | 2.405 | 4.096 | sf / 125 C |
| 2.6 V | 9 | 1.538 | 2.434 | 5.395 | sf / 125 C |
| 2.68 V | 8 | 1.548 | 2.992 | 13.154 | sf / 125 C |
| all | 44 / 75 | 1.488 | 2.394 | 13.154 | sf / 125 C / 2.68 V |

(uA; `ok` points only. Every VDD has 6-7 of 15 corners non-physical, so no
row is a complete grid and none of these maxima is a `[CWC]` value.)

**Where the in-reset current goes** (`ok` points, attribution): `bias_core`
1.305-2.178 uA, nearly flat in VDD; `por_output_chain` 0.015-0.046 uA (no
contention without the clamp); `temp_core` <= 3 nA (the sensor is off); and
`por_comparator` 0.167-10.928 uA, which is the whole VDD dependence. At
-40 C the block draws 1.488-1.582 uA at every supply; at 125 C the comparator
rises steeply as VDD approaches the rising threshold (sf / 125 C: 0.603, 1.234,
1.881, 3.174, 10.928 uA over the five supplies; tt 0.230 .. 2.867; ss 0.202 ..
0.861; fs 0.195 .. 0.743). The in-reset draw is therefore largest exactly where
an integrator is most likely to quote it: hot, just under the trip point.

**RESETn.** 73 of 75 points hold `RESETn` below 50 mV for the whole window;
over the `ok` points the largest trailing maximum is 2.2 nV and the largest
comparator output `v(xdut.por_raw)` 0.29 uV. At **2.68 V the two fast cold
corners release**: ff / -40 C (trailing `RESETn` max 2.411 V) and sf / -40 C
(2.370 V), both non-physical as well. 2.68 V sits 10.8 mV under the isolated
comparator's minimum, and that is too close for the assembled block at those
corners; whether that is the block's own threshold or a consequence of the
non-physical landing is not established here.

**The 31 non-`ok` points.** Every one is the whole-block `temp_core`
signature of DR-006 §2 and E12c, **in a state where the sensor is disabled**:
every node outside the rails is inside `xdut.xtemp.*` or is its `PTAT` pin, and
no `bias_core`, comparator or output-chain node ever leaves the rails. The set
is the whole 27 C row (25 points, all five processes and all five supplies),
ff / -40 C at all five supplies, and sf / -40 C at 2.68 V. 30 of the 31 were
already outside the bounds at the engine's first stored sample (the initial
solution at VDD = 0 V; worst `v(xdut.xtemp.xr2trim.t1)` at -7120 V or
`v(xdut.xtemp.xr1.t2)` at -5.9e8 V), and all 44 `ok` points started inside.
17 also fail a current rule (block current -12.6 .. -3.2 mA); tt / 27 C reads
+5.93 mA through `temp_core`; and 9 (ss / 27 C, ff / -40 C at 2.2-2.6 V) read a
normal-looking 1.51-1.91 uA block current and are flagged by the disabled
sensor's floating ladder alone. This is the observation E12c made in the
released state, now shown to be independent of the sensor being enabled. It is
an observation about the starting point, not a demonstrated cause.

### Candidate quantities, recorded not proposed

| | por-iq, natural reset | temp-iq, released `temp_core` |
|---|---|---|
| Quantity | settled VDD supply current of the as-drawn `temp_por_top` with `RESETn` asserted by the block and no force source | `i(v.xdut.vstemp)` in the natural released state, `temp_core`'s own supply draw |
| Conditions | transient from 0 V, 10 kV/s, VDD held at a fixed in-reset value (open); `I` = mean of `-i(BVDD)` over 25-30 ms; the §1 checks | the iq-total decks of E10 and E12c `baseline`: transient from 0 V, 10 kV/s, held at 2.97-3.63 V, 25-30 ms |
| Boundary | whole block, PTAT/CTAT open | `temp_core` alone; `bias_core` excluded |
| Loads | none (`Rload` open, `Cload = 0`) | PTAT/CTAT open, inside DR-005 (b)'s 1 TOhm reference; the 1 GOhm pad cost is E18's |
| Grid | {tt,ss,ff,sf,fs} x {-40,27,125 C} x {2.2,2.4,2.5,2.6,2.68} V; 44/75 `ok`; basis would be `[CWC]` | 5 x 3 x {2.97,3.30,3.63} V; 24/45 `ok` on the current DUT (E12c `baseline`, `4cebc1d9`), 28/45 on the pre-#455 DUT (E10) |
| Units | uA of positive supply draw | uA of positive supply draw |
| Largest physical landing | **13.154 uA at sf / 125 C / 2.68 V** (per VDD: 2.798 / 3.443 / 4.096 / 5.395 / 13.154) | **4.800 uA at ff / 125 C / 3.63 V** (current DUT; 2.744 .. 4.800 over 24 `ok`; pre-#455: 4.792 over 28) |

Why neither is a ceiling:

1. **por-iq: no complete grid at any VDD, and no VDD chosen.** 6-7 of 15
   corners are non-physical at every swept supply, including every 27 C point,
   so the nominal-temperature in-reset current is not measured at all, and the
   row's own supply value is still the integrator's to supply.
2. **temp-iq: the figure is attribution on a partial released grid.** It comes
   from the same deck's KCL ammeter, not an independent measurement, and the
   `ok` set it is taken over is the iq-total records' own (DR-006 TBD-6,
   issue #619). It is a different quantity from the one TBD-5 used to name, so
   the README row's wording must follow before any value can.

### Disposition (supersedes DR-006 §6.4 for TBD-4 and TBD-5)

| Row | State after the ruling and this record | What reopens the decision |
|---|---|---|
| TBD-4 por-iq | Condition **ruled**: fixed in-reset VDD, natural reset, no clamp. VDD value **open** (integrator). Measured: 44/75 `ok`, 0 unsettled; every 27 C point and ff / -40 C non-physical; 13.154 uA largest landing at 2.68 V, where two corners release. No `[CWC]` value | The integrator supplies the VDD, and at that VDD every process x temperature corner yields a physical, settled reset current -- which needs a physical landing at the 27 C row and ff / -40 C in natural reset (the first-sample question of E12c / #616) |
| TBD-5 temp-iq | Definition **ruled**: released `temp_core` supply current, boundary and loads stated. Figures exist at 24/45 (current DUT) and 28/45 (pre-#455) of the released grid: 2.744-4.800 uA. No `[CWC]` value | A physical released grid (#619) and an independent verification of the ammeter figure |
| TBD-6 iq-total | Untouched by this record; DR-006 §6.4 and #619 stand | As DR-006 §6.4 |

No ratification PR is opened: there is no value for the keys to rule on. The
item-5 `iq` row stays `"ratified": false` with no released limit, units or
operating state for #610 to cite.

## Alternatives considered

- **Quote por-iq at the largest landing over the swept axis, 13.154 uA** --
  rejected: 7 of 15 corners are non-physical at 2.68 V and two release there;
  an observed maximum over a partial grid is not a `[CWC]` value (DR-006 §6.3).
- **Adopt 2.6 V as the in-reset VDD because `RESETn` holds at every corner
  there** -- rejected: choosing the VDD is the integrator's (the issue says so
  and the Champion repeated it), and 6 of 15 corners are non-physical at 2.6 V
  too.
- **Keep the incremental temp-iq** -- rejected by the ruling; it is negative at
  every `ok` point and is not a sensor current.
- **Read the 27 C non-physical landings as the block's in-reset current being
  wrong at room temperature** -- not established: every violated node is in the
  disabled sensor's ladder, 30 of 31 were out of bounds at the first stored
  sample, and the block's own cells never leave the rails. The cause is
  undemonstrated (#616, #86 lineage); a run from a physical initial state is
  the untried observation, and this deck (sensor off, about 5.5 s per corner on
  the fleet) is the cheapest place to try it.
- **Re-simulate the released `temp_core` current in this campaign** -- rejected:
  whole-block released-current coverage is #619's; this record reads the
  committed figures and says so.
- **Open a ratification PR so the ruling itself goes through the keys** --
  rejected: the #137 ceremony ratifies a proposed value, and none is proposed.

## Spec lines affected

README.md "Target specification" row "Iq (block total)": `[TBD-4]` por-iq now
has a ruled **condition** (fixed in-reset VDD, natural reset) and `[TBD-5]`
temp-iq a ruled **definition** (released `temp_core` supply current). Both stay
`not ratified` with no number; `[TBD-6]` is unchanged. `spec/target-spec.md` is
untouched. Before any value can be written, the row's `[TBD-5]` wording must
change from an increment to the sensor's own current.

## Consequences

- The forced-reset por-iq figures (50.836-120.264 uA and "less contention"
  4.404-8.102 uA, E10) are no longer candidates for TBD-4; they remain
  committed evidence of the clamp's cost.
- The natural-reset deck is now the reference measurement for TBD-4 and a
  cheap probe for the whole-block physicality question: it reproduces the
  E12c first-sample signature with the sensor disabled, in 156 s of fleet time
  for 75 corners.
- The in-reset current is strongly dependent on where the integrator fixes the
  VDD: between 2.2 V and 2.68 V the `ok` total at 125 C rises 1.24x (fs), 1.29x
  (ss), 2.11x (tt), 4.42x (ff) and 4.70x (sf), while at -40 C it moves under
  7 %; the growth is the comparator's. A fixed-VDD quote must state the VDD, and a VDD close
  under the trip point will cost the comparator's crossover current at hot
  corners. 2.68 V is shown to be too close: two fast cold corners release.
- What becomes harder: TBD-4 now depends on the same physical-landing work as
  TBD-6 (27 C, ff / -40 C). Until that lands, the nominal-temperature in-reset
  current is unknown at every supply, and no por-iq ceiling can be derived.
- Verification work that reports por-iq must quote it as "provisional, 44/75
  settled in natural reset, no 27 C point, VDD not chosen", never as a margin
  against a bound.
