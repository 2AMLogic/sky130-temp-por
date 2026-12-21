# Work Plan

The Loom Guide generates this backlog snapshot from GitHub labels. The [project roadmap](docs/ROADMAP.md) describes the engineering milestones.

<!-- guide:plan-body:start -->
_Generated: 2026-12-21T20:59:44Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#691**: feat(sim): re-qualify brownout record on frozen decks, point by point *(held: champion merge-risk hold)*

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
- **#749**: Measure per-corner POR rising-threshold yield with sufficient draws and a seeded negative control

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#749**: Measure per-corner POR rising-threshold yield with sufficient draws and a seeded negative control

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#461**: temp_core: build DR-007 chopped-amplifier + degenerated-mirror sim variant and measure chopper residual offset (part a of #456) — open PR #472 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#153**: brownout-top: re-grade NONPHYSICAL brown-out points with a tightened-solver fleet re-run
- **#680**: Re-qualify brownout campaign under open_pdks f6eeac7
- **#747**: Centralize the frozen request digest in the supply-ramp re-assertion runner
- **#748**: Detect RESETn re-assertion after the first crossing in block PEX ramp measurements

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#667**: sim(brownout-top): record the reltol2e-4-klu tightened companion re-run (108 fleet jobs, 945 points)

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#691**: feat(sim): re-qualify brownout record on frozen decks, point by point *(held: champion merge-risk hold)*
- **#751**: refactor(sim): centralize the frozen request digest in the re-assertion diagnosis runner — closes #747

## Proposed

Issues carrying `loom:curated`.

- **#4**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(curated)* *(held)*
- **#153**: brownout-top: re-grade NONPHYSICAL brown-out points with a tightened-solver fleet re-run *(curated)*
- **#454**: T1 item 7: isolate the slow-process startup failure in the temp_por_top post-layout grid *(curated)* *(held)*
- **#461**: temp_core: build DR-007 chopped-amplifier + degenerated-mirror sim variant and measure chopper residual offset (part a of #456) *(curated)*
- **#618**: Rule on the por-iq quoting condition and the temp-iq definition, then measure por-iq in that state (reopens DR-006 TBD-4/TBD-5) *(curated)* *(held)*
- **#619**: iq-total: land all 45 corners on the physical branch in one campaign on the current as-drawn DUT (reopens DR-006 TBD-6) *(curated)* *(held)*
- **#679**: Re-qualify whole-block IQ and solver sensitivity under open_pdks f6eeac7 *(curated)* *(held)*
- **#680**: Re-qualify brownout campaign under open_pdks f6eeac7 *(curated)*

## Proposed (Architect / Hermit)

- **#137**: Run the two-key ratification ceremony on DR-004 and DR-005 *(architect)* *(held)*
- **#733**: Consolidate IQ campaign and sensitivity refusal-artifact staging *(hermit)* *(held)*

## Epics

- **#4**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 1 |
| Very important | 2 |
| Important | 5 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 4 |
| Held, no other bucket | 13 |
| PRs awaiting review | 1 |
| Approved PRs awaiting merge | 2 |
| Curated | 8 |
| Architect / Hermit proposals | 2 |
| Active epics | 1 |
<!-- guide:plan-body:end -->
