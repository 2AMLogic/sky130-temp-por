# DR-011: Checking the ratified operating-temperature and supply rows on the sensor — `temp_core` cold-start branch selection and settling at the range endpoints, under both EN orderings

- **Status**: proposed (a verification reading and a control declared before any
  result was read: it changes no ratified number and no row status, invents no
  limit, and awards no T1 tier. It extends [DR-009](DR-009-operating-range-row-check.md)
  to the sensor and does not supersede it — DR-009's file and the source
  records are untouched. Whether the reading needs the two-key ceremony is for
  the ratification lane to decide; this record does not self-ratify).
- **Date**: 2026-12-23
- **Decided by**: Loom Builder agent, issue #615

## Context

[DR-009](DR-009-operating-range-row-check.md) fixed how the two rows DR-003
ratified are checked — a range row is read at its endpoints, by a physical 0 V
cold start that settles on the intended branch — and applied that reading to
`bias_core` only. It named the reason: the `temp_core` cold-start records were
42/45 with the non-physical signature, and the solver sweep showed the failing
set moves with the solver setting, so "a FAIL there reports the solver, not the
circuit". DR-009 left the sensor's coverage of the rows as a stated gap.

Four records at the current PDK pin since landed on the current design
(characterization report 3.1.1.1): 41/45, 40/45, 38/45 and 43/45, all
`Overall: FAIL`, 18 FAIL entries at 15 corners, every one violating a
`sim/README.md` branch-selection rule 4 guard. The current-pin solver sweep
(E5d) supports the solver-artifact attribution at **matrix level only** (failing
sets move with the setting; every FAIL entry passes in at least one variant),
and it ran the pre-#455 `bias_core`, so the current-design records E5g and E5h
have no like-for-like solver evidence. No committed record states a verdict for
an individual endpoint, and no `klt` envelope declares either row for
`temp_core`.

Two things therefore have to be fixed before any result is read: what the
sensor's check of each row is, and how a FAIL in that check is read.

## Decision

**1. The reading, unchanged.** A range row is checked at its endpoints, −40 °C
and +125 °C for the temperature row and 2.97 V and 3.63 V for the supply row,
each with the other ratified axis at its endpoints too: the four combinations
over the five process corners are the 20 conditions a campaign runs. The
interior points are not run here; they stay with the source experiments' own
records. The block under test is the sensor core, `temp_core` co-instantiated
with `bias_core` on the shared `IBIAS` node, under **both** EN orderings issue
#22 named: EN tied high through the power-up ramp, and EN released after the
supply is up (the DR-002 ordering `temp_por_top` imposes when it drives EN from
`RESETn`).

**2. The campaigns.** Two new experiment manifests, each referencing the live
testbench of its source experiment rather than copying it, so one schematic and
one hash stand behind the source, the campaign and the control:

| Ordering | Campaign | Bench, deck and windows inherited from |
|---|---|---|
| EN tied high | `sim/dr003-rows-temp-core-startup-check/` | `sim/temp-core-startup/` |
| EN released after the supply is up | `sim/dr003-rows-temp-core-startup-en-delayed-check/` | `sim/temp-core-startup-en-delayed/` |

The cold-start stimulus, EN timing and deck are byte-identical to each source
manifest: VDD ramps 0 → VDD as a PWL over `tramp` = 100 µs (about 30 kV/s at
3.3 V) and holds to `tstop` = 10 ms; `tran 10u 10m uic` (no operating-point
solve: the all-zero state the silicon starts from); `wnflag=1`, `method=gear`,
`trtol=50`, `reltol` at ngspice's default. Under the second ordering EN is held
at 0 V until `ten_start` = 300 µs, 200 µs after the ramp ends, ramps to VDD by
`ten_end` = 350 µs and holds. What differs from the source is only the matrix
(the 20 endpoints, not the 45-point grid) and that every check declares a
`spec_row`, so `klt` grades it. Each campaign is one fleet request, and its
netlist, request and envelope are preserved in the tree.

**3. The mapping.** Each row maps to the same eight checks, each declared once
per row (`<check>_row_<row>`, because klt's `spec_row` is single-valued) with
the window it already had. The source of every bound is the source
`experiment.json`, unchanged: this record invents no limit.

| Check | Observable at `tstop` = 10 ms | Unit | Window | Role for the row |
|---|---|---|---|---|
| `ptat_row_<row>` | `V(PTAT)`, settled | V | 0.3 … 2.6 | Branch selection on the PTAT output: the band around `design/temp_core.md`'s own spot check; the near-0 V degenerate branch and the railed landings outside it fail |
| `ptat_settled_row_<row>` | \|V(PTAT)[nlast] − V(PTAT)[nlast−100]\| | V | 0 … 1 mV | Settling over the last 1 ms, well past the 100 µs ramp and the 350 µs EN release |
| `ctat_row_<row>` | `V(CTAT)`, settled | V | 0.2 … 1.1 | Branch selection on the CTAT output (XQ1's own VEB) |
| `ctat_settled_row_<row>` | \|V(CTAT)[nlast] − V(CTAT)[nlast−100]\| | V | 0 … 1 mV | Settling of CTAT |
| `na_row_<row>` | `V(XDUT.NA)` | V | −1.0 … 4.7 | Physicality (rule 4): a ΔVBE loop node must sit inside the rails plus about a volt |
| `nb_row_<row>` | `V(XDUT.NB)` | V | −1.0 … 4.7 | Physicality (rule 4), on the loop's other ΔVBE node |
| `isup_row_<row>` | `−I(V1)` | A | 1e−8 … 5e−5 | Physicality (rule 4), signed: the floor rejects the zero-current state; the sign rejects a landing that has the circuit sourcing current into its only supply |
| `bias_ok_row_<row>` | `V(BIAS_OK)` | V | 2.0 … 3.7 | Startup assertion of the shared bias; low means `XBIAS` did not start and the point says nothing about `temp_core` |

`isup`, `na` and `nb` are the physicality guards, `ptat`/`ctat` the branch
windows, the two `_settled` checks the settling guards.

**4. The verdict by point, and the citation.** A point **PASSes** when all 16
checks pass; otherwise it **FAILs**, and the envelope's own corner status is the
verdict of record. A campaign's envelope is cited under both rows whatever its
`status`: a FAIL is cited as a FAIL and never withheld, and no deck is re-run
until a point passes (DR-009 §4; `sim/README.md` rule 6).

**5. Reading a FAIL: three classes, fixed here.** A FAIL is graded from the
values the record already carries, before any control run:

- **Non-physical** — it violates a rule 4 guard: `isup` below 1e−8 A (not
  positive, or the degenerate zero-current state), or `na` or `nb` outside
  −1 … 4.7 V, or a settled PTAT or CTAT outside the rails plus about a volt
  (below −1 V, or above the corner's supply + 1 V). Such a "solution" is one
  the circuit cannot occupy; it says nothing about where the sensor would
  settle.
- **Unsettled** — no guard is violated, the supply current is positive and the
  recorded nodes are inside the rails, but a settling guard fails: the loop is
  still moving, or chattering, at 10 ms. Its cause is not established (E5d's 28
  such FAILs).
- **A measured physical FAIL** — no guard is violated, both settling guards
  pass, and a branch window or `bias_ok` fails: the point settled, on a
  physical operating point, somewhere other than the intended branch.

**6. The declared solver control: `ramp2m`, on every endpoint.** A **suspect
point** is an endpoint whose campaign verdict is FAIL. Its control is the same
DUT, the same EN ordering and the same corner under the `ramp2m` variant of
`sim/temp-core-startup-solver/run_solver_sweep.py` `VARIANTS`: the supply ramp
slowed from 100 µs to 2 ms (about 1.65 kV/s at 3.3 V), the integration options,
the 10 ms window and — under the second ordering — the 200 µs settle and 50 µs
EN release (now 2.2 ms to 2.25 ms) unchanged. It is declared now, before any
result exists, because at the current pin it is the variant with the fewest
FAILs in **both** orderings (E5d: EN tied high 45/45, EN released late 41/45),
so a FAIL under it is least likely to be the control's own artifact.

The control is its own harness-graded experiment on the campaign's bench,
`sim/dr003-rows-temp-core-startup-control/` and
`sim/dr003-rows-temp-core-startup-en-delayed-control/`: untagged, because a
changed stimulus is not the row check this record defines; graded against the
same eight windows, so the physicality guards apply unchanged. It runs **all 20
endpoints of each ordering**, one fleet request each, not a subset picked after
the campaign: every suspect point is then compared like for like, no corner is
selected because of its verdict, and the current design gains the endpoint
control evidence E5d lacks (it ran the pre-#455 `bias_core`).

**7. The disposition of a point, fixed here.**

| Campaign verdict | Control verdict | Disposition |
|---|---|---|
| PASS | PASS | The sensor starts on its intended branch at the endpoint under that ordering |
| PASS | non-physical or unsettled | Recorded as a control-side FAIL; the campaign's PASS stands as the row's evidence, the control's landing is an evidence gap |
| FAIL (non-physical or unsettled) | PASS | **Not reproduced under the control.** The point stays FAIL in the cited envelope. Its landing did not persist under the declared control, which is consistent with a solver artifact and does not demonstrate one at the point: an evidence gap, never a pass and never a design failure by itself |
| FAIL (non-physical or unsettled) | FAIL (non-physical or unsettled) | **Persists, unresolved.** Unknown at that endpoint under that ordering: an evidence gap |
| FAIL (measured physical) | any | **A measured physical FAIL**: cited in the characterization report with both records, and linked to a design-iteration issue (an existing one, or one filed with the record ids) |
| any | FAIL (measured physical) | **A measured physical FAIL**, as above; the campaign's own verdict stands beside it |

## Alternatives considered

- **Tag the existing `temp-core-startup*` manifests in place** — rejected: it
  edits the source experiments whose records are history, and it is not the
  pattern #605 set (new experiment, bench referenced).
- **Run the full 45-point grid, as DR-009's campaign did** — rejected: the
  reading is at the endpoints; the interior points would double the fleet
  compute for conditions the reading does not require, and they already exist
  on the current design (E5g, E5h).
- **Wait for a deck that passes before citing anything** — rejected: chasing a
  tolerance that produces a clean grid is what rule 6 forbids, and DR-009 §4
  already rules that a FAIL is cited.
- **`trtol7` or `reltol2e-4` as the control** — rejected: under the
  EN-released-late ordering at the current pin they FAIL 43/45 and 25/45, mostly
  unsettled, so a FAIL under them would mostly report the control.
- **`ramp1u` as the control** — not chosen: also clean (44/45 and 42/45), but
  less so than `ramp2m`; a second control is a follow-up, not declared here.
- **Run the control on the suspect points only** — rejected: it selects corners
  after seeing the campaign, and a request's axes are a cross product that would
  run neighbours anyway; all 20 gives the like-for-like control on the current
  design.
- **Run the control through `run_solver_sweep.py`** — rejected: its decks
  re-express the supply as a behavioural source rather than the bench's own PWL,
  and its record path is the #86 disposition, not this check.

## Spec lines affected

`spec/target-spec.md` rows "Operating temperature −40…+125 °C" and "Supply
2.97–3.63 V (3.3 V ±10 %)": **no value, stretch or status change**. DR-009's
file, status and every other row are untouched. On the signoff side,
`manifests/sky130-temp-por.json` cites each campaign's envelope under item 5
with `rows: ["operating-temperature", "supply"]`, and
`manifests/inventories/item-8.json` cites it under each row.

## Consequences

- The rows gain sensor evidence under both orderings, and the `bias_core`-only
  gap (characterization report, section 6 item 4) narrows to whichever
  endpoints FAIL.
- A campaign envelope with `status: fail` makes its item 5 citation `unmet`,
  named in `detail.failed_citations` beside the row's DR-009 citation, which
  stays `met`. Item 5 stays `unmet` on the rows other issues own either way.
- A measured physical FAIL is a reproduced defect at a ratified endpoint and
  becomes a design-iteration issue; a non-physical or unsettled FAIL does not.
- Four experiment manifests join item 9's inventory (re-attested).
- The campaigns and the control each run one ramp. Neither is ramp-rate,
  brown-out or glitch coverage, neither is accuracy (`temperature-error`), and
  neither speaks for `por_comparator` or the assembled `temp_por_top`.
- A re-run after a design change or a PDK re-pin mints a new record, and the
  citations move to it. The windows are harness windows: a tighter row limit is
  a new record superseding this reading, never an edit of it.
