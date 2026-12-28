# DR-004: Recommended sky130 VPOR↑/VPOR↓, hysteresis and supply-ramp rows (from committed #98/#102 evidence)

- **Status**: ratified (two-key path, issue #137) — **scoped**: the
  recommendations stand as written. README.md rows "POR thresholds" and
  "POR hysteresis" carry the §2a / §3a corner envelopes marked "provisional,
  corner-only"; the numeric bounds and the hysteresis ceiling stay `[TBD-2]`
  / `[TBD-3]`, and "Supply-ramp coverage" stays a structural requirement with
  no numeric ramp-rate envelope. **No numeric limit is released**, so those
  three rows remain `not ratified` and none moves to `spec/target-spec.md`.
  Evidence published after this record's date is disclosed in "Evidence
  since 2026-10-09" below. Awards no T1 tier and relaxes nothing.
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

Per CLAUDE.md "thresholds do not port": every number below is from a cited
sky130 record. No gf180-temp-por number is used. (DR-003 mentions gf180's
100 mV floor only as a flagged non-sky130 figure; it is not used here.)

## Decision

**Recommend the following.** "Corner" is the binding PVT corner of the cited
extremum. The statistical basis of every number is **PVT-corner extremes only,
no mismatch Monte Carlo** (the #102 README says so explicitly).

### Row 2 (README "POR thresholds VPOR↑ / VPOR↓", `[TBD-2]`): split

**2a. Recommend recording a provisional corner envelope** (real-bias-core is
the binding variant, because it is the block that ships; ideal-bias is
corroborating):

| quantity | min (corner) | max (corner) | record |
|---|---|---|---|
| VPOR↑, real-bias-core | 2.6908 V (sf, -40 C) | 2.7130 V (ss, 27 C) | 20261009-054331-79eebd4-real-bias-core |
| VPOR↓, real-bias-core | 2.5353 V (sf, -40 C) | 2.5567 V (ss, 27 C) | 20261009-054331-79eebd4-real-bias-core |
| VPOR↑, ideal-bias | 2.6832 V (ff, 125 C) | 2.7010 V (ss, -40 C) | 20261009-054322-10d3e9f-ideal-bias |
| VPOR↓, ideal-bias | 2.5430 V (fs, 125 C) | 2.5510 V (ss, -40 C) | 20261009-054322-10d3e9f-ideal-bias |
| VPOR↑, real-bias, ll/hh | 2.6950 V (ll, -40 C) | 2.7110 V (hh, 27 C) | 20261009-062845-bf30f6c-real-bias-core-passive-skew |
| VPOR↓, real-bias, ll/hh | 2.5412 V (ll, -40 C) | 2.5557 V (ll, 125 C) | 20261009-062845-bf30f6c-real-bias-core-passive-skew |

The ll/hh envelope lies inside the main-grid real-bias envelope, so the
real-bias main grid is the binding set. One-sided structural check against
[DR-001](DR-001-supply-flavor.md)'s 2.97 V low rail: margin
`2.97 V - max(VPOR↑)` = **+257 mV** (real-bias, ss, 27 C, record
`...054331-79eebd4-real-bias-core`); +259 mV in the ll/hh set. Also +917 mV
below the 3.63 V rail's top end.

**2b. Numeric ratifiable bounds stay `[TBD-2]`.** Recommend that no bound
tighter than "VPOR↑,max < 2.97 V by a Monte Carlo-backed margin" be
ratified yet. Missing evidence, specifically:

1. Mismatch Monte Carlo of `por_comparator` (comparator offset and divider
   ratio; the #102 README calls these "the likely dominant spread for a
   ratio-set threshold"). A bound without it would be a corner bound dressed as
   a statistical one.
2. Variant disagreement: real `bias_core` moves VPOR↑ by -6…+20 mV and VPOR↓
   by -13…+12 mV against ideal-bias and reverses the temperature trend
   (#102 README "Reading of the numbers"). The two variants differ in their
   binding corners, so the real-bias number depends on the unresolved `bias_core`
   startup/VREF behavior (issue #86).
3. Combined MOS x resistor-skew corners (e.g. ss MOS with hh resistors) are not
   run; ll/hh were run only with tt MOS.
4. Post-layout parasitics (no layout exists), and sweep rates other than
   100/50 V/s.
5. The as-drawn assembled-block threshold/behavior (see row 8): #102 measured
   `por_comparator` in isolation, not inside `temp_por_top`.

### Row 3 (README "POR hysteresis", `[TBD-3]`): floor candidate, ceiling TBD

**3a. Corner envelope** (hysteresis = VPOR↑ - VPOR↓ at the same corner):

| variant | min (corner) | max (corner) | record |
|---|---|---|---|
| real-bias-core | 145.9 mV (sf, 125 C) | 156.3 mV (ss, 27 C) | 20261009-054331-79eebd4-real-bias-core |
| ideal-bias | 139.7 mV (sf, 125 C) | 150.1 mV (ss, -40 C) | 20261009-054322-10d3e9f-ideal-bias |
| real-bias, ll/hh | 147.8 mV (ll, 125 C) | 158.1 mV (hh, 27 C) | 20261009-062845-bf30f6c-real-bias-core-passive-skew |
| ideal-bias, ll/hh | 141.8 mV (ll, 125 C) | 150.3 mV (hh, -40 C) | 20261009-062844-09eb234-ideal-bias-passive-skew |

The lowest value anywhere is **139.7 mV** (ideal-bias, sf, 125 C); the lowest
for the shipped variant is **145.9 mV** (real-bias, sf, 125 C). Recommend the
operators treat these as the sky130-derived basis for any floor. This record
does **not** recommend carrying the README's former "≥100 mV" as a sky130
number: it is a gf180 figure (DR-003 row 5). Whatever floor is ratified
must be chosen against the corner-minimum above and the Monte Carlo result
below, not against 100 mV. Numeric floor stays `[TBD-3]` pending the same
Monte Carlo (item 1 in row 2b); the corner minimum is a ceiling on how high
a floor could be set, not a margin-bearing floor.

**3b. Ceiling stays `[TBD-3]`.** Missing evidence: `por-digital-min-vdd`
(the downstream digital domain's minimum operating voltage, integrator-supplied,
`spec/porting-plan.md` §2.3), which the ceiling is constructed from together
with VPOR↓,min. The reference value that ceiling would be checked against is
VPOR↓,min = 2.5353 V (real-bias, sf, -40 C, record `...054331-79eebd4-real-bias-core`).
No committed record supplies `por-digital-min-vdd`.

### Row 8 (README "Supply-ramp coverage"): HOLD structural, numeric envelope `[TBD]`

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
  different circuit and mostly fails on physicality.
- **Carry gf180 thresholds or its 100/150/250 mV hysteresis structure
  numerically** — rejected (CLAUDE.md).
- **Say nothing until Monte Carlo and the ramp grid exist** — rejected: the
  corner envelope, the +257 mV margin and the exact missing-evidence list are
  already citable and unblock grading design work.

## Spec lines affected

README.md "Target specification" rows "POR thresholds VPOR↑ / VPOR↓"
(`[TBD-2]`), "POR hysteresis" (`[TBD-3]`) and "Supply-ramp coverage" (`[TBD]`).
Per the ratification (Status above), the edit is limited to annotating
rows 2/3 with the 2a/3a corner envelopes marked "provisional, corner-only";
the numeric bounds and the ceiling stay `[TBD]`, and row 8 stays a structural
requirement. Rows 1 and 6 (final per DR-003) are untouched.

## Consequences

- Verification issues (#105, #106, #116, #117) get a cited corner envelope to
  compare against, but still no ratified bound; they must report against the
  envelope as "provisional".
- The +257 mV margin is a corner number only; it must not be quoted as the
  design margin until Monte Carlo exists.
- Hysteresis on sky130 measured ~140-158 mV across all variants; any ratified
  floor in that range or below leaves little or large room depending on
  the Monte Carlo spread, which is unknown.
- Three evidence gaps are named as follow-on work: `por_comparator` mismatch
  Monte Carlo; `por-digital-min-vdd` plus a ceiling; the as-drawn
  `temp_por_top` ramp grid (blocked by fleet capacity and #86).
- If the as-drawn ramp grid later contradicts the #102 isolated-comparator
  edges, a new record supersedes this one; it is not silently reinterpreted.

## Evidence since 2026-10-09 (disclosed at ratification, 2026-12-28)

Added by the ratification PR (issue #137). Nothing above is rewritten. This
section records what `main` gained after the record's date, so the
"missing evidence" lists above are not read as current. None of it
contradicts a recommendation above; each item fills a gap that item named,
and the recommendation to keep the numeric bounds `[TBD]` stands.

1. **Post-layout, `por_comparator` (issue #124,
   `layout/por_comparator/pex/README.md`).** Fills the post-layout half of
   §2b item 4 for the isolated comparator (other sweep rates and the
   assembled block stay open). Extracted lumped-RC parasitics move VPOR↑ by
   −1.7…0.0 mV, VPOR↓ by −2.0…+0.2 mV and hysteresis by −1.4…+1.2 mV over
   the 15 corners (real-bias-core; ideal-bias −1.8…+0.1, −1.6…+2.0 and
   −3.5…+1.4 mV), mostly at or below the 2 mV sample step. The §2a and §3a
   envelopes are unchanged by it. Not modelled: lateral coupling and
   distributed RC. The block-level grid is #454.
2. **Mismatch Monte Carlo (issues #348 and #749,
   `manifests/yield/por-thresholds-vup-999676dc/README.md`).** Fills §2b
   item 1. 15,000 nominal local-mismatch draws of the real-bias-core
   comparator, 1,000 at each of the 15 corners, unguarded 100 V/s.
   **265 of the 15,000 draws (10–24 per corner) have VPOR↑ above 2.97 V**;
   per-corner σ is 0.118–0.125 V; the worst corner is `ss`/125 °C at
   empirical yield 0.976, and its sample size is `insufficient`. All 15
   negative controls were detected. So the **+257 mV in §2a is a
   corner-to-corner figure with no mismatch in it and is not the design
   margin** (Consequences said so before the evidence existed); the §2a
   envelope bounds no population. The report measures against 2.97 V as this
   record's §2b provisional reference, declares no target yield, and says
   its limit, sample size and control are to be revisited once this record
   is ratified; that revisit is follow-on work, not part of the ratification.
3. **As-drawn `temp_por_top` ramp grid (row 8).** "Row 8" above says no
   usable as-drawn result exists. Records now exist under
   `sim/supply-ramp-top/records/`: `20261010-015905-fbd6329` (klt `0.5.0`,
   ngspice-46, the `c6d73a35` PDK pin) and `20261220-131121-604b257d` (klt
   `0.10.0`, ngspice-47, the `f6eeac7d` pin, the same decks resubmitted),
   each 360 of 360 points over 8 exploratory rates × 15 PVT corners × 3
   final supplies. Each record states it is not a spec claim, and each
   rate's own summary lists nonphysical-node points (12–24 of 45) and a few
   `reassert_after_release` or `no_release` transition FAILs. This record
   reads no ramp-rate envelope out of them; the recommendation to ratify no
   numeric envelope stands.
