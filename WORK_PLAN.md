# Work Plan

Current roadmap derived from GitHub label state. The region below is maintained by the Loom Guide role.

<!-- guide:plan-body:start -->
_Generated: 2026-12-04T01:16:50Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

_None._

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

- **#454**: T1 item 7: isolate the slow-process startup failure in the temp_por_top post-layout grid *(held)*

## Important

`loom:important`; taken before unlabelled work.

- **#467**: Bump layout klt pin past klayout-tools#6185 and re-render por_comparator with its hvi marker *(held)*
- **#619**: iq-total: land all 45 corners on the physical branch in one campaign on the current as-drawn DUT (reopens DR-006 TBD-6)

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

- **#619**: iq-total: land all 45 corners on the physical branch in one campaign on the current as-drawn DUT (reopens DR-006 TBD-6)

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

- **#461**: temp_core: build DR-007 chopped-amplifier + degenerated-mirror sim variant and measure chopper residual offset (part a of #456) — open PR #472 (held)

## In Progress

Issues currently being built (`loom:building`).

- **#586**: Deduplicate shared grading logic between brownout_checker.py and glitch_checker.py
- **#605**: Declare the ratified operating-temperature and supply rows in a klt sim request with limits + spec_row so items 5 and 8 can cite an envelope
- **#609**: Track the DR-006 two-key decision for the block Iq limits

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#589**: refactor(sim): share glitch/brown-out grading blocks via brownout_checker *(held)*
- **#613**: feat(sim): grade spec-row measurements in klt and cite the bias_core cold-start envelope for the two DR-003 rows
- **#620**: docs(spec): record the DR-006 Iq two-key review — no limit released, reopen work in #618/#619

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

_None._

## Proposed

Issues carrying `loom:curated`.

- **#4**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(curated)* *(held)*
- **#153**: brownout-top: re-grade NONPHYSICAL brown-out points with a tightened-solver fleet re-run *(curated)* *(held)*
- **#189**: Re-qualify cited sky130 evidence under open_pdks f6eeac7 (split from #188) *(curated)* *(held)*
- **#303**: Gate items 1 and 9 with klt's own local_only attestation check instead of the repo's re-hasher *(curated)* *(held)*
- **#376**: Self-check: assert every spec/decision-records/DR-*.md is indexed in spec/README.md with its own status *(curated)* *(held)*
- **#454**: T1 item 7: isolate the slow-process startup failure in the temp_por_top post-layout grid *(curated)* *(held)*
- **#461**: temp_core: build DR-007 chopped-amplifier + degenerated-mirror sim variant and measure chopper residual offset (part a of #456) *(curated)*
- **#521**: Measure the 45-corner PEX ramp grid with per-rail RESETn thresholds and compare group-A recovery *(curated)* *(held)*
- **#619**: iq-total: land all 45 corners on the physical branch in one campaign on the current as-drawn DUT (reopens DR-006 TBD-6) *(curated)*

## Proposed (Architect / Hermit)

- **#137**: Run the two-key ratification ceremony on DR-004 and DR-005 *(architect)* *(held)*
- **#499**: Remove the installed klt and broker prerequisites from the deck-transport tripwire test *(hermit)* *(held)*

## Epics

- **#4**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 0 |
| Very important | 1 |
| Important | 2 |
| Ready (`loom:issue`, net of holds/building/open-linked-PRs) | 1 |
| In Progress (`loom:building`) | 3 |
| Held, no other bucket | 13 |
| PRs awaiting review | 3 |
| Approved PRs awaiting merge | 0 |
| Curated | 9 |
| Architect / Hermit proposals | 2 |
| Active epics | 1 |
<!-- guide:plan-body:end -->
