# Work Plan

The Loom Guide generates this backlog snapshot from GitHub labels. The [project roadmap](docs/ROADMAP.md) describes the engineering milestones.

<!-- guide:plan-body:start -->
_Generated: 2026-12-23T18:35:04Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#454**: T1 item 7: re-run the temp_por_top post-layout ramp grid from a discharged-node (uic) start

## Important

`loom:important`; taken before unlabelled work.

- **#137**: Run the two-key ratification ceremony on DR-004 and DR-005 *(held)*
- **#461**: temp_core: build DR-007 chopped-amplifier + degenerated-mirror sim variant and measure chopper residual offset (part a of #456)
- **#614**: Check the DR-003 range endpoints through the real-bias POR comparator and output chain
- **#616**: Verify as-drawn temp_por_top startup and RESETn release at the DR-003 endpoints
- **#619**: iq-total: land all 45 corners on the physical branch in one campaign on the current as-drawn DUT (reopens DR-006 TBD-6) *(held)*
- **#634**: Route the iq-total physical-start run to a broker-enabled batch submit worker *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#461**: temp_core: build DR-007 chopped-amplifier + degenerated-mirror sim variant and measure chopper residual offset (part a of #456) — open PR #472 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#454**: T1 item 7: re-run the temp_por_top post-layout ramp grid from a discharged-node (uic) start
- **#614**: Check the DR-003 range endpoints through the real-bias POR comparator and output chain
- **#616**: Verify as-drawn temp_por_top startup and RESETn release at the DR-003 endpoints
- **#793**: docs: characterization report 3.1.1.2 overstates campaign/control digit agreement by one pair

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#4**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(curated)* *(held)*
- **#454**: T1 item 7: re-run the temp_por_top post-layout ramp grid from a discharged-node (uic) start *(curated)*
- **#461**: temp_core: build DR-007 chopped-amplifier + degenerated-mirror sim variant and measure chopper residual offset (part a of #456) *(curated)*
- **#614**: Check the DR-003 range endpoints through the real-bias POR comparator and output chain *(curated)*
- **#616**: Verify as-drawn temp_por_top startup and RESETn release at the DR-003 endpoints *(curated)*
- **#619**: iq-total: land all 45 corners on the physical branch in one campaign on the current as-drawn DUT (reopens DR-006 TBD-6) *(curated)* *(held)*
- **#793**: docs: characterization report 3.1.1.2 overstates campaign/control digit agreement by one pair *(curated)*

## Proposed (Architect / Hermit)

- **#137**: Run the two-key ratification ceremony on DR-004 and DR-005 *(architect)* *(held)*
- **#770**: Remove the finished ruling-disposition writer in temp-core-startup-solver, and keep the test that checks its two records *(hermit)* *(held)*
- **#771**: iq-top assemble: refuse an older record combined with its own run, instead of matching their refusals by wording *(hermit)* *(held)*

## Epics

- **#4**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 6 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 4 |
| Held, no other bucket | 10 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 0 |
| Curated | 7 |
| Architect / Hermit proposals | 3 |
| Active epics | 1 |
<!-- guide:plan-body:end -->
