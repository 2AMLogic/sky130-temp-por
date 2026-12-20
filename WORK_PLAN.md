# Work Plan

The Loom Guide generates this backlog snapshot from GitHub labels. The [project roadmap](docs/ROADMAP.md) describes the engineering milestones.

<!-- guide:plan-body:start -->
_Generated: 2026-12-20T04:14:11Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#454**: T1 item 7: isolate the slow-process startup failure in the temp_por_top post-layout grid *(held)*
- **#467**: Bump layout klt pin past klayout-tools#6185 and re-render por_comparator with its hvi marker *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#153**: brownout-top: re-grade NONPHYSICAL brown-out points with a tightened-solver fleet re-run
- **#461**: temp_core: build DR-007 chopped-amplifier + degenerated-mirror sim variant and measure chopper residual offset (part a of #456)
- **#619**: iq-total: land all 45 corners on the physical branch in one campaign on the current as-drawn DUT (reopens DR-006 TBD-6) *(held)*
- **#634**: Route the iq-total physical-start run to a broker-enabled batch submit worker *(held)*
- **#677**: Re-qualify supply-ramp campaigns under open_pdks f6eeac7
- **#678**: Re-qualify comparator threshold campaigns under open_pdks f6eeac7

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#461**: temp_core: build DR-007 chopped-amplifier + degenerated-mirror sim variant and measure chopper residual offset (part a of #456) — open PR #472 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#153**: brownout-top: re-grade NONPHYSICAL brown-out points with a tightened-solver fleet re-run
- **#677**: Re-qualify supply-ramp campaigns under open_pdks f6eeac7
- **#678**: Re-qualify comparator threshold campaigns under open_pdks f6eeac7
- **#679**: Re-qualify whole-block IQ and solver sensitivity under open_pdks f6eeac7
- **#680**: Re-qualify brownout campaign under open_pdks f6eeac7
- **#696**: temp_core accuracy Monte Carlo: the f6eeac7 successors lose the tt_3.63V nominal to a non-physical DC landing and add an sf_3.30V off-branch cluster; disposition the DC-sweep landings
- **#698**: glitch-top: verdict sets move between PASS and NONPHYSICAL in the f6eeac7 like-for-like successors; one PASS point FAILs with reassert_after_recovery
- **#700**: Fix undefined worst-case temperature for single-draw accuracy MC comparison corners

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#691**: feat(sim): re-qualify brownout record on frozen decks, point by point
- **#701**: docs: disposition DC-sweep landings in accuracy-MC successor records
- **#702**: fix(sim): give a one-draw compare corner no worst-case temperature

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#4**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(curated)* *(held)*
- **#153**: brownout-top: re-grade NONPHYSICAL brown-out points with a tightened-solver fleet re-run *(curated)*
- **#303**: Gate items 1 and 9 with klt's own local_only attestation check instead of the repo's re-hasher *(curated)* *(held)*
- **#454**: T1 item 7: isolate the slow-process startup failure in the temp_por_top post-layout grid *(curated)* *(held)*
- **#461**: temp_core: build DR-007 chopped-amplifier + degenerated-mirror sim variant and measure chopper residual offset (part a of #456) *(curated)*
- **#521**: Measure the 45-corner PEX ramp grid with per-rail RESETn thresholds and compare group-A recovery *(curated)* *(held)*
- **#618**: Rule on the por-iq quoting condition and the temp-iq definition, then measure por-iq in that state (reopens DR-006 TBD-4/TBD-5) *(curated)* *(held)*
- **#619**: iq-total: land all 45 corners on the physical branch in one campaign on the current as-drawn DUT (reopens DR-006 TBD-6) *(curated)* *(held)*
- **#677**: Re-qualify supply-ramp campaigns under open_pdks f6eeac7 *(curated)*
- **#678**: Re-qualify comparator threshold campaigns under open_pdks f6eeac7 *(curated)*
- **#679**: Re-qualify whole-block IQ and solver sensitivity under open_pdks f6eeac7 *(curated)*
- **#680**: Re-qualify brownout campaign under open_pdks f6eeac7 *(curated)*
- **#696**: temp_core accuracy Monte Carlo: the f6eeac7 successors lose the tt_3.63V nominal to a non-physical DC landing and add an sf_3.30V off-branch cluster; disposition the DC-sweep landings *(curated)*
- **#698**: glitch-top: verdict sets move between PASS and NONPHYSICAL in the f6eeac7 like-for-like successors; one PASS point FAILs with reassert_after_recovery *(curated)*
- **#700**: Fix undefined worst-case temperature for single-draw accuracy MC comparison corners *(curated)*

## Proposed (Architect / Hermit)

- **#137**: Run the two-key ratification ceremony on DR-004 and DR-005 *(architect)* *(held)*

## Epics

- **#4**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 2 |
| Important | 6 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 8 |
| Held, no other bucket | 15 |
| PRs awaiting review | 3 |
| Approved PRs awaiting merge | 0 |
| Curated | 15 |
| Architect / Hermit proposals | 1 |
| Active epics | 1 |
<!-- guide:plan-body:end -->
