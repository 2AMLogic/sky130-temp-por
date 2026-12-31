# DR-004: Recommended sky130 VPOR↑/VPOR↓, hysteresis and supply-ramp rows (from committed #98/#102 evidence)

- **Status**: ratified (two-key path, issue #137) — **scoped to POR hysteresis
  only**. Ratified: the §3 disposition. README.md row "POR hysteresis" carries
  the §3a corner envelope marked "provisional, corner-only", and the floor and
  ceiling stay `[TBD-3]`. **No numeric limit is released.** **Not submitted for
  ratification, and still `proposed` recommendations:** §2 (POR thresholds,
  `[TBD-2]`) and "Supply-ramp coverage". Their README rows are unchanged; see
  "Ratification scope" below. Evidence published after this record's date is
  disclosed in "Evidence since 2026-10-09". Awards no T1 tier and relaxes
  nothing. Merging this PR ratifies the scoped part, once the independent EE
  and market keys have both approved its current head.
- **Date**: 2026-10-09
- **Decided by**: Loom Builder agent, issue #123

## Context

[DR-003](DR-003-ratify-target-spec-recommendation.md) deferred three rows
because no sky130 evidence existed: `[TBD-2]` (VPOR↑ / VPOR↓), `[TBD-3]`
(hysteresis floor and ceiling) and the supply-ramp row (README.md rows
"POR thresholds", "POR hysteresis", "Supply-ramp coverage"). Evidence now on
`main`:

- **#102**, `sim/por-comparator-thresholds/` (README.md plus records below):
  `por_comparator` edges from a constant-rate VDD sweep (100 V/s, with a
  50 V/s half-rate guard at 10 mV tolerance), 5 MOS corners
  (tt, ss, ff, sf, fs) x {-40, 27, 125 C} = 15 points per variant, 15/15
  clean and rate-consistent. Records:
  `20261009-054322-10d3e9f-ideal-bias` (ideal 1 uA IBIAS / 1.25 V VREF),
  `20261009-054331-79eebd4-real-bias-core` (real `bias_core`),
  `20261009-062844-09eb234-ideal-bias-passive-skew` and
  `20261009-062845-bf30f6c-real-bias-core-passive-skew` (ll/hh resistor skew,
  tt MOS, 6 points each).
- **#98 / #101**, `sim/supply-ramp-top/` records `20261009-024606-285dd08`
  (as-drawn), `20261009-024607-285dd08` (`diag-mn1-l20` diagnostic),
  `20261009-055755-5346c37` (as-drawn re-run) plus its
  `-local-probe` companion, and `20261009-180056-987e04f-fleet-refusal`.

- **Current-circuit re-run (added at ratification, 2026-12-29)**:
  `20261124-032201-1de4b460-real-bias-core`. The #102 real-bias-core records
  above simulate the older `bias_core` (XRT `L=17.5` µm); this one simulates
  the current one (XRT `L=350` µm), schematic, same 15 points. Sections 2a and
  3a take the real-bias main grid from it. The `20261220-*` records replay the
  older netlist under a newer PDK pin and do not supersede it for this purpose.

Per CLAUDE.md "thresholds do not port": every number below is from a cited
sky130 record. No gf180-temp-por number is used. (DR-003 mentions gf180's
100 mV floor only as a flagged non-sky130 figure; it is not used here.)

## Decision

### Ratification scope (2026-12-31)

The market-key review of this record (PR #858, head `8db1b9d1`) found the
three-row submission uncompetitive. It asked for a release yield required at
2.97 V with threshold bounds that support it, and for a ramp interval over
which the assembled block releases reset. Neither exists: no yield requirement
is set, and no ramp rate grid of the current circuit is cited here. The
submission is therefore narrowed rather than any limit being relaxed:

- **Ratified:** §3 (POR hysteresis), a provisional envelope with no limit.
- **Not submitted:** §2 (POR thresholds). Reopens when a release yield at
  2.97 V is set and mismatch-inclusive bounds are shown to meet it.
- **Not submitted:** "Supply-ramp coverage". Reopens when a ramp rate grid of
  the current `temp_por_top` supports an interval.

The text of §2 and the ramp section is kept as recommendation and evidence.
Ratification of this record does not extend to it.

**Recommend the following.** "Corner" is the binding PVT corner of the cited
extremum. The statistical basis of every number is **PVT-corner extremes only,
no mismatch Monte Carlo** (the #102 README says so explicitly).

### POR thresholds VPOR↑ / VPOR↓ (`[TBD-2]`): split — `proposed`, not submitted

**2a. Recommend recording a provisional corner envelope** (real-bias-core is
the binding variant, because it is the block that ships; ideal-bias is
corroborating). Current circuit, MOS x temperature main grid, schematic,
primary 100 V/s sweep rate, no mismatch (every envelope and extremum in 2a
and 3a is a 100 V/s value unless it says otherwise; the 50 V/s half-rate guard
is quoted separately below):

| quantity | min (corner) | max (corner) | record |
|---|---|---|---|
| VPOR↑, real-bias-core | 2.6928 V (sf, -40 C) | 2.7162 V (ss, 27 C) | 20261124-032201-1de4b460-real-bias-core |
| VPOR↓, real-bias-core | 2.5372 V (sf, -40 C) | 2.5598 V (ss, 27 C) | 20261124-032201-1de4b460-real-bias-core |

Comparison, 2026-10-09 schematic records (real-bias rows use the older
`bias_core`):

| quantity | min (corner) | max (corner) | record |
|---|---|---|---|
| VPOR↑, real-bias-core | 2.6908 V (sf, -40 C) | 2.7130 V (ss, 27 C) | 20261009-054331-79eebd4-real-bias-core |
| VPOR↓, real-bias-core | 2.5353 V (sf, -40 C) | 2.5567 V (ss, 27 C) | 20261009-054331-79eebd4-real-bias-core |
| VPOR↑, ideal-bias | 2.6832 V (ff, 125 C) | 2.7010 V (ss, -40 C) | 20261009-054322-10d3e9f-ideal-bias |
| VPOR↓, ideal-bias | 2.5430 V (fs, 125 C) | 2.5510 V (ss, -40 C) | 20261009-054322-10d3e9f-ideal-bias |
| VPOR↑, real-bias, ll/hh | 2.6950 V (ll, -40 C) | 2.7110 V (hh, 27 C) | 20261009-062845-bf30f6c-real-bias-core-passive-skew |
| VPOR↓, real-bias, ll/hh | 2.5412 V (ll, -40 C) | 2.5557 V (ll, 125 C) | 20261009-062845-bf30f6c-real-bias-core-passive-skew |

The ll/hh threshold envelope lies inside the 2026-10-09 main-grid real-bias
envelope (both older `bias_core`); ll/hh has not been run on the current
circuit. One-sided structural check against
[DR-001](DR-001-supply-flavor.md)'s 2.97 V low rail: margin
`2.97 V - max(VPOR↑)` = **+253.8 mV** (current circuit, ss, 27 C, record
`...032201-1de4b460-real-bias-core`; +257 mV on the 2026-10-09 record, +259 mV
in its ll/hh set). Also +914 mV below the 3.63 V rail's top end.

**2b. Numeric ratifiable bounds stay `[TBD-2]`.** Recommend that no bound
tighter than "VPOR↑,max < 2.97 V by a Monte Carlo-backed margin" be
ratified yet. Evidence listed as missing on 2026-10-09, with what has arrived
since noted on the item:

1. Mismatch Monte Carlo of `por_comparator` (comparator offset and divider
   ratio; the #102 README calls these "the likely dominant spread for a
   ratio-set threshold"). A bound without it would be a corner bound dressed as
   a statistical one. **Since run** ("Evidence since 2026-10-09" item 2); what
   remains open is the release yield to require at 2.97 V.
2. Variant disagreement: in the 2026-10-09 records, real `bias_core` moves VPOR↑ by -6…+20 mV and VPOR↓
   by -13…+12 mV against ideal-bias and reverses the temperature trend
   (#102 README "Reading of the numbers"). The two variants differ in their
   binding corners, so the real-bias number depends on the unresolved `bias_core`
   startup/VREF behavior (issue #86).
3. Combined MOS x resistor-skew corners (e.g. ss MOS with hh resistors) are not
   run; ll/hh were run only with tt MOS.
4. Post-layout parasitics (no layout exists), and sweep rates other than
   100/50 V/s. **Partly filled since:** comparator post-layout runs exist for
   the older `bias_core` ("Evidence since 2026-10-09" item 1).
5. The as-drawn assembled-block threshold/behavior (see "Supply-ramp coverage"): #102 measured
   `por_comparator` in isolation, not inside `temp_por_top`.

### POR hysteresis (`[TBD-3]`): floor candidate, ceiling TBD

**3a. Corner envelope** (hysteresis = VPOR↑ - VPOR↓ at the same corner;
primary 100 V/s sweep rate, PVT or passive-skew corners, no mismatch):

| variant and sweep (schematic) | min (corner) | max (corner) | record |
|---|---|---|---|
| **real-bias-core, current circuit, main grid** | 146.1 mV (sf, 125 C) | 156.9 mV (ss, -40 C) | 20261124-032201-1de4b460-real-bias-core |
| real-bias-core, older `bias_core`, main grid | 145.9 mV (sf, 125 C) | 156.3 mV (ss, 27 C) | 20261009-054331-79eebd4-real-bias-core |
| ideal-bias, main grid | 139.7 mV (sf, 125 C) | 150.1 mV (ss, -40 C) | 20261009-054322-10d3e9f-ideal-bias |
| real-bias, older `bias_core`, ll/hh | 147.8 mV (ll, 125 C) | 158.1 mV (hh, 27 C) | 20261009-062845-bf30f6c-real-bias-core-passive-skew |
| ideal-bias, ll/hh | 141.8 mV (ll, 125 C) | 150.3 mV (hh, -40 C) | 20261009-062844-09eb234-ideal-bias-passive-skew |

At the primary 100 V/s rate the lowest schematic corner value is **139.7 mV**
(ideal-bias, sf, 125 C); post-layout ideal-bias reaches 138.0 mV at the same
corner. The lowest for the shipped variant on the current circuit, schematic,
is **146.1 mV** (sf, 125 C). The highest schematic value at that rate is
158.1 mV (older `bias_core`, hh, 27 C), above the current main grid's
156.9 mV; no ll/hh sweep of the current circuit exists.

These are not the lowest values on record. At the 50 V/s half-rate guard the
same corner (sf, 125 C) measures 140.95 mV (real-bias, current circuit,
schematic, `20261124-032201-1de4b460-real-bias-core`), 137.44 mV
(ideal-bias, schematic, `20261009-054322-10d3e9f-ideal-bias`) and 136.01 mV
(ideal-bias, extracted, `20261010-011227-e2e3fff-ideal-bias-postlayout`).
Mismatch is wider still: the 15,000 valid nominal draws of the current
real-bias comparator (100 V/s, schematic,
`20261221-225231-999676dc-real-bias-core-mismatch-mc`) span 126.73–178.91 mV.
Recommend the
operators treat these as the sky130-derived basis for any floor. This record
does **not** recommend carrying the README's former "≥100 mV" as a sky130
number: it is a gf180 figure (DR-003 row 5). Whatever floor is ratified
must be chosen against the corner-minimum above and the Monte Carlo result
below, not against 100 mV. That Monte Carlo has been run; the numeric floor
stays `[TBD-3]` because the choice of floor is still open. The corner minimum
is a ceiling on how high a floor could be set, not a margin-bearing floor.

**3b. Ceiling stays `[TBD-3]`.** Missing evidence: `por-digital-min-vdd`
(the downstream digital domain's minimum operating voltage, integrator-supplied,
`spec/porting-plan.md` §2.3), which the ceiling is constructed from together
with VPOR↑,min: since VPOR↓ = VPOR↑ - hysteresis at each corner, a conservative
ceiling that keeps reset asserting above the digital minimum is VPOR↑,min -
`por-digital-min-vdd`. The current VPOR↑,min is 2.6928 V (real-bias, sf, -40 C,
record `...032201-1de4b460-real-bias-core`, corner-only, schematic).
No committed record supplies `por-digital-min-vdd`.

### Supply-ramp coverage: HOLD structural, numeric envelope `[TBD]` — `proposed`, not submitted

Recommend: keep the row as a structural requirement (constant-rate ramp sweep
with half-rate quasi-staticity guard, per porting-plan §3.3) and ratify **no
numeric ramp-rate envelope**. The committed #98 / #101 records contain no
usable result for the as-drawn block:

- `20261009-024606-285dd08` (as-drawn, 360 points): all 360 ERROR,
  `model_not_found` (por_output_chain `XMN1` L=25 had no valid bin; #101).
- `20261009-055755-5346c37` (as-drawn after the #101 fix) and
  `20261009-180056-987e04f-fleet-refusal`: 360 points declared, **none run**;
  every fleet submission was refused. The only as-drawn simulation is one local
  probe (tt, 27 C, 3.30 V, 10 kV/s; no model error; no transition claim).
- `20261009-024607-285dd08` is the `diag-mn1-l20` variant (XMN1 at L=20),
  explicitly not the design. It is **not** used for any number here. For
  context only: 358/360 points show one release and no re-assert, but 151/360
  points FAIL physicality (temp_core self-biased nodes below -0.3 V, issue
  #86), the two transition FAILs sit at 500 kV/s and were flagged for re-run at
  finer resolution, and its own text says no bound is ratified.

Missing evidence, specifically: the as-drawn `temp_por_top` rate x PVT grid
(`run_ramp_campaign.py run --variant as-drawn`, then `record`) completing on
the fleet; resolution of the #86 temp_core startup artifacts so physicality
does not mask the transition verdict; the ll/hh passive-skew axis crossed with
rate; brown-out/dip behavior (porting-plan §3.4); rates outside 500 V/s to
1 MV/s.

## Alternatives considered

- **Recommend a numeric VPOR↑/VPOR↓ window now (e.g. the corner envelope
  rounded outward)** — not chosen as a ratifiable bound: corner-only, no
  mismatch, and ideal vs real bias disagree. Recorded as the provisional 2a
  envelope instead.
- **Use the diag-mn1-l20 ramp record as ramp evidence** — rejected: it is a
  different circuit, and 151 of its 360 points fail physicality.
- **Carry gf180 thresholds or its 100/150/250 mV hysteresis structure
  numerically** — rejected (CLAUDE.md).
- **Say nothing until Monte Carlo and the ramp grid exist** — rejected: the
  corner envelope, the +253.8 mV margin and the exact missing-evidence list are
  already citable and unblock grading design work.

## Spec lines affected

README.md "Target specification" row "POR hysteresis" (`[TBD-3]`) only: it is
annotated with the §3a corner envelope marked "provisional, corner-only", and
the floor and ceiling stay `[TBD-3]`. The rows "POR thresholds VPOR↑ / VPOR↓"
(`[TBD-2]`) and "Supply-ramp coverage" are not edited, because those parts of
this record are not submitted for ratification. The operating-temperature and
supply rows (final per DR-003) are untouched.

## Consequences

- Verification issues (#105, #106, #116, #117) get cited corner envelopes to
  compare against, but still no ratified bound; they must report against them
  as "provisional". The §2a threshold envelope is an unratified
  recommendation.
- The +253.8 mV margin is a corner number only; it must not be quoted as the
  design margin: mismatch Monte Carlo puts 265 of 15,000 nominal draws of
  VPOR↑ above 2.97 V ("Evidence since 2026-10-09" item 2).
- Hysteresis corner values on sky130 at the primary 100 V/s rate, schematic
  and post-layout, all variants, run ~138-158 mV. The 50 V/s guard reaches
  down to 136.01 mV (§3a). Neither range includes mismatch, and the room a
  floor leaves depends on the mismatch spread (126.73–178.91 mV over 15,000
  nominal draws, §3a). Same-draw Monte Carlo now gives
  that distribution for the nominal real-bias-core comparator (tt, 27 C:
  155.3 mV mean, 6.2 mV sample sigma; corner means 145.7-156.2 mV, sigmas
  5.6-6.4 mV; each sigma from 1,000 draws, statistical resolution 2.2%;
  record `20261221-225231-999676dc-real-bias-core-mismatch-mc`).
  The choice of floor remains open.
- Still open: the hysteresis floor; the release yield to require at 2.97 V;
  `por-digital-min-vdd` and the ceiling built on it; and a `temp_por_top` ramp
  rate grid of the current circuit, with the #86 startup artifacts resolved.
  `por_comparator` mismatch Monte Carlo, named as a gap on 2026-10-09, has
  been run.
- If the as-drawn ramp grid later contradicts the #102 isolated-comparator
  edges, a new record supersedes this one; it is not silently reinterpreted.

## Evidence since 2026-10-09 (disclosed at ratification, 2026-12-28)

Added by the ratification PR (issue #137); revised 2026-12-29 after EE key
review, which also corrected sections 2a, 3a, 3b, "Spec lines affected" and
"Consequences" above. This section records what `main` gained after the record's date, so the
"missing evidence" lists above are not read as current. The recommendation to keep the numeric bounds `[TBD]` stands.
Items about thresholds and ramp coverage concern the parts not submitted for
ratification.

1. **Post-layout, `por_comparator` (issue #124,
   `layout/por_comparator/pex/README.md`).** Fills the post-layout half of
   §2b item 4 for the isolated comparator (other sweep rates and the
   assembled block stay open). Extracted lumped-RC parasitics move VPOR↑ by
   −1.7…0.0 mV, VPOR↓ by −2.0…+0.2 mV and hysteresis by −1.4…+1.2 mV over
   the 15 corners (real-bias-core; ideal-bias −1.8…+0.1, −1.6…+2.0 and
   −3.5…+1.4 mV), mostly at or below the 2 mV sample step. These runs, and the
   2026-10-09 schematic records they are compared with, use the older
   `bias_core`; the current circuit has no comparator post-layout run. The
   15-corner extracted runs are extracted parasitics with the 18 MOS models
   remapped from `01v8` to the schematic's `g5v0d10v5`, because that layout
   carried no `hvi` marker. The later run on the marked layout, with no
   remapping (same PEX README), covers tt / 27 °C only. The
   extrema do move: at sf, −40 °C the extracted real-bias edges are
   2.6890 / 2.5340 V, below the schematic minima, and at sf, 125 °C extracted
   hysteresis is 144.5 mV (real-bias; 144.3 mV in the
   `20261220-040738-55c8db71` replay) and 138.0 mV (ideal-bias), all at
   100 V/s (the 50 V/s guard values are in §3a). The §2a and
   §3a schematic envelopes therefore do not bound post-layout values. Not modelled: lateral coupling and
   distributed RC. The block-level grid is #454.
   A separate 15-corner run of the current circuit with **only `bias_core`
   extracted**
   (`20261124-031933-1df0a90f-real-bias-core-biaspex`, `por_comparator` still
   schematic) gives, at 100 V/s, a maximum VPOR↑ of 2.7171 V and a minimum
   hysteresis of 145.6 mV (sf, 125 °C), both just outside the §2a / §3a
   schematic envelopes.
2. **Mismatch Monte Carlo (issues #348 and #749,
   `manifests/yield/por-thresholds-vup-999676dc/README.md`).** Fills §2b
   item 1. 15,000 nominal local-mismatch draws of the real-bias-core
   comparator, 1,000 at each of the 15 corners, unguarded 100 V/s.
   **265 of the 15,000 draws (10–24 per corner) have VPOR↑ above 2.97 V**;
   per-corner σ of VPOR↑ is 0.118–0.125 V (statistical resolution 2.2% at
   1,000 draws per corner); the worst corner is `ss`/125 °C at
   empirical yield 0.976, and its sample size is `insufficient`. All 15
   negative controls were detected. So the **+253.8 mV in §2a is a
   corner-to-corner figure with no mismatch in it and is not the design
   margin** (Consequences said so before the evidence existed); the §2a
   envelope bounds no population. The report measures against 2.97 V as this
   record's §2b provisional reference, declares no target yield, and says
   its limit, sample size and control are to be revisited once this record
   is ratified; that revisit is follow-on work, not part of the ratification.
3. **Historical as-drawn `temp_por_top` ramp grids.** "Supply-ramp
   coverage" above says no usable as-drawn result exists. Records now exist under
   `sim/supply-ramp-top/records/`: `20261010-015905-fbd6329` (klt `0.5.0`,
   ngspice-46, the `c6d73a35` PDK pin) and `20261220-131121-604b257d` (klt
   `0.10.0`, ngspice-47, the `f6eeac7d` pin, the same decks resubmitted),
   each 360 of 360 points over 8 exploratory rates × 15 PVT corners × 3
   final supplies. **Both ran the October circuit (`bias_core` XRT
   `L=17.5` µm), not the current assembly (`L=350` µm)**; "as-drawn" is
   their variant name, and the December record states that its decks differ
   from a live build. None of the counts in this item is coverage of the
   current circuit. Each record states it is not a spec claim. Physicality:
   every rate has nonphysical-node points (15–24 of 45 in the October run,
   12–22 in December). Transitions: only some rates fail
   (`reassert_after_release` or `no_release`): 2 points at 2 rates in October,
   4 points at 3 rates in December. December's 100 kV/s slice of the
   historical circuit, for example, passes 45/45 transitions and has 12
   nonphysical points.

   **Current assembly (live deck, XRT `L=350` µm).** The one committed result
   is the DR-003 endpoint check,
   `20261223-171102-137b59ea-endpoints` (100 kV/s only, 20 endpoint
   combinations: 5 MOS corners × −40/125 °C × 2.97/3.63 V): 19 of 20
   transition passes and 15 of 20 clean on transitions and physicality. At
   `ss`, −40 °C, 3.63 V `RESETn` did not release within the recorded window,
   on a nonphysical solver branch.
   [DR-013](DR-013-assembled-bench-endpoint-check.md) (record
   `20261223-184035-b1558fe9-endpoint-solver`) classifies that endpoint
   **unresolved**, along with three other endpoints; the fifth suspect is a
   solver artifact. No rate grid of the current circuit is cited here.

   This record reads no ramp-rate envelope out of any of these; the
   recommendation to ratify no numeric envelope stands.
