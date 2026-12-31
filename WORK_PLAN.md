# Work Plan

The Loom Guide generates this backlog snapshot from GitHub labels. The [project roadmap](docs/ROADMAP.md) describes the engineering milestones.

<!-- guide:plan-body:start -->
_Generated: 2026-12-31T16:15:39Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#454**: T1 item 7: re-run the temp_por_top post-layout uic ramp grid with reltol=1e-4 *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#462**: temp_core: re-run all-terms accuracy Monte Carlo (N >= 100) on the DR-007 variant and record results (part b of #456) *(held)*
- **#810**: Resolve the four cold-start endpoints of temp_por_top that DR-013 leaves open *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

_None._

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

_None._

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides), and PRs marked `*(draft: not queued)*` are drafts the Champion queue skips.

_None._

## Proposed

Issues carrying `loom:curated`.

- **#4**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(curated)* *(held)*
- **#454**: T1 item 7: re-run the temp_por_top post-layout uic ramp grid with reltol=1e-4 *(curated)* *(held)*
- **#462**: temp_core: re-run all-terms accuracy Monte Carlo (N >= 100) on the DR-007 variant and record results (part b of #456) *(curated)* *(held)*
- **#810**: Resolve the four cold-start endpoints of temp_por_top that DR-013 leaves open *(curated)* *(held)*

## Proposed (Architect / Hermit)

- **#871**: Share the pending-launch check across the glitch runners *(hermit)*

## Epics

- **#4**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 0 |
| In Progress (`loom:building`) | 0 |
| Held, no other bucket | 6 |
| PRs awaiting review | 0 |
| Approved PRs awaiting merge | 0 |
| Curated | 4 |
| Architect / Hermit proposals | 1 |
| Active epics | 1 |
<!-- guide:plan-body:end -->
