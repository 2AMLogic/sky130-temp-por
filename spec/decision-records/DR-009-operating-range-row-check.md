# DR-009: Checking the ratified operating-temperature and supply rows — bias_core cold-start branch selection and settling at the range endpoints

- **Status**: proposed (a verification reading, not a value: it changes no
  ratified number and no row status, invents no limit, and awards no T1 tier.
  Whether this reading of the two rows needs the two-key ceremony is for the
  ratification lane to decide — this record does not self-ratify).
- **Date**: 2026-12-03
- **Decided by**: Loom Builder agent, issue #605

## Context

[DR-003](DR-003-ratify-target-spec-recommendation.md) made exactly two rows of
`spec/target-spec.md` final — operating temperature, −40…+125 °C, and supply,
2.97–3.63 V — yet no committed `klt` envelope declares either row. Every PVT
campaign only *sweeps* temperature and supply; each corner's PASS/FAIL is judged
by the harness, after the run, against windows the experiment manifests
themselves call "NOT a spec claim". So signoff item 5 lists both rows in
`detail.uncovered_rows`, and item 8's attestation fails their `citation` checks
(`manifests/README.md`, run of record 2026-12-03: 23/29). Per that README, a
campaign covers a row only once its `klt sim` request declares the row with
`limits` and a `spec_row` tag.

A row states a range, not a quantity, so nothing in it says what a *check* of
"−40…+125 °C" is. That has to be fixed before any request can declare it.

## Decision

**1. The reading.** A range row is checked by the block starting from a
physical 0 V cold start and settling on its intended branch at each endpoint of
the range. For the temperature row the endpoints are −40 °C and +125 °C; for the
supply row, 2.97 V and 3.63 V. Each row is checked with the other ratified axis
at its endpoints too, so the four combinations −40/+125 °C × 2.97/3.63 V, over
every process corner, are the conditions the circuit is checked at. The
interior points (27 °C, 3.30 V) are recorded but are not required by the
reading.

Why branch selection and settling, and not an accuracy figure: the block's job
is to power up correctly. A corner at which a self-biased ΔVBE core lands on
its degenerate zero-current branch, or has not settled by the end of the
window, is outside the operating range whatever its accuracy there would be.
These are also the only checks the repository has that are physical (a supply
ramp from 0 V under `uic`, never a cold `.op`), guarded (positive supply
current, nodes inside the rails) and already measured across the whole grid —
the six house rules of `sim/README.md`, "Branch selection".

**2. The selected campaign: `bias_core`, cold start.** The bench is
`sim/bias-core-startup/testbench/tb_bias_core_startup.sch` — `design/bias_core`
alone on a 0 → VDD PWL ramp (100 µs, `tran 10u 10m uic`, `reltol=1e-4`), run at
the full 45-point grid as one fleet request — re-declared as
`sim/dr003-rows-startup-check/` with every measurement tagged for one of the
two rows. Nothing in the bench, deck, matrix or windows differs from
`sim/bias-core-startup/`; the `nlast` helper, the settling expressions and the
five windows are byte-identical.

`bias_core` is the shared reference core: `temp_core` takes `IBIAS` from it, and
`por_comparator` takes `IBIAS`, `VREF` and `BIAS_OK` (its enable and clamp path
does not release until `BIAS_OK` asserts — characterization report E8). "The
block operates at this corner" therefore presupposes "the reference core starts
at this corner". Its measurement set is exactly branch selection, settling and
physicality, and it is the one core-level cold-start campaign whose
current-design record is clean at every point (`20261121-114436-50e1d37f`,
45/45) under the tolerance `sim/README.md` rule 5 measured to be load-bearing
for a ~1 µA ΔVBE cell.

**3. The mapping.** Each row maps to the same five checks, each declared with
the row id and the window it already had:

| Check (manifest name, per row) | Observable at `tstop` = 10 ms | Unit | Window | Role for the row |
|---|---|---|---|---|
| `vref_row_<row>` | `V(VREF)`, settled reference | V | 1.0 … 1.4 | Branch selection: the intended branch lands near 1.25 V; the zero-current branch near 0 V and the railed branch near VDD both fail |
| `vref_settled_row_<row>` | \|V(VREF)[nlast] − V(VREF)[nlast−100]\| | V | 0 … 1 mV | Settling: under 1 mV of movement over the last 1 ms, well past the 100 µs ramp |
| `bias_ok_row_<row>` | `V(BIAS_OK)` | V | 2.0 … 3.7 | Startup assertion: the on-die kick cleared the degenerate state |
| `isup_row_<row>` | `−I(V1)` | A | 1e−8 … 1e−5 | Physicality (rule 4): the lower bound rejects the zero-current state, the sign rejects a false convergence |
| `ibias_row_<row>` | `V(IBIAS)`, open circuit | V | 2.0 … 3.7 | Liveness of the bias output both dependents consume |

`<row>` is `operating_temperature` or `supply` (the row id with its hyphen
spelled as an underscore; klt measurement names carry no hyphens). The source
of every bound is `sim/bias-core-startup/experiment.json`, unchanged: this
record invents no limit. Each check is declared once per row because klt's
`spec_row` is single-valued and `klt signoff` credits a row only from a
*passing* tagged measurement that carries a limit; the two declarations of a
check are pinned to the same expression, unit and bounds by
`sim/bin/test_corner_run_batch.py`.

**4. The evidence.** The run of record is
`sim/dr003-rows-startup-check/records/20261203-234637-e3587f4a` (clean tree at
`e3587f4a`, fleet job `klt-sim-7afa17ef4b63`, runner PDK matching the pin,
ngspice-47). Its klt envelope,
`sim/dr003-rows-startup-check/netlist-snapshots/20261203-234637-e3587f4a/batch/klt-report.json`,
is what item 5 and item 8 cite for both rows: `status: pass`, 45/45 corners,
900 of 900 limit checks applied, and no per-corner diagnostics. The run recorded
one warning, `batch_runner_request_feature_unverified`. All 20 corners at the
four endpoint combinations pass. Over the grid: VREF 1.24678–1.26051 V, settling
movement at most 1.02e−9 V, BIAS_OK 2.9697–3.63 V, supply current
7.41e−7–1.18e−6 A. The envelope's `provenance.input.content_hash` is the sha256
of the `netlist.spice` preserved beside it.

A measured FAIL would be cited as a FAIL and become a design-iteration issue;
it is never a reason to withhold the citation.

## What the chosen bench establishes about the block

It establishes that the block's shared reference core starts from a physical
cold start and settles on its intended branch at every point of the grid, the
four DR-003 endpoint combinations across all five process corners included, on
the current design and under the pinned PDK.

It does **not** establish that `temp_core`, `por_comparator` or the assembled
`temp_por_top` operate at those endpoints; any accuracy figure (that is the
`temperature-error` row, DR-003 `[TBD-1]`); any ramp-rate, brown-out or glitch
behaviour (the `supply-ramp` row); behaviour between the three temperature and
supply points; behaviour under mismatch (process corners only, no Monte Carlo);
or anything post-layout. Those stay with their own experiments, and the
temperature and supply rows' coverage of the other cells is an open gap this
record states rather than closes (characterization report, section 3).

## Alternatives considered

- **`temp-core-startup-en-delayed`** (the sensor core, `EN` released after the
  supply settles) — rejected as the row check today. Its records are 42/45 with
  the non-physical signature, and the solver sweep E5d showed the failing set
  moves with the solver setting, so a FAIL there reports the solver, not the
  circuit; the row's verdict would not be a statement about the design. It is
  the natural second bench once that signature is settled.
- **A block-level campaign** (`temp_por_top` supply-ramp, Iq or brown-out) —
  rejected: no as-drawn supply-ramp PVT result exists (E9), and the whole-block
  records carry the same non-physical signature at most points (673/945
  brown-out, 17/45 `iq-total`).
- **`por-output-chain-deglitch`** (45/45) — rejected: it drives the output
  chain from an ideal 1 µA source and an ideal `POR_RAW` edge, so it exercises
  nothing the temperature or supply range could break.
- **Read the rows as accuracy windows and tag `vref` or `PTAT` with a band** —
  rejected: it would turn a harness liveness window into a spec limit by
  another name and pre-empt `[TBD-1]`, which DR-003 deliberately left open.
- **One tagged measurement per row** — rejected: a row would then pass with a
  negative supply current, the exact false-convergence signature rule 4 exists
  to catch, because nothing would grade physicality for it.
- **Wait for a block-level bench before citing anything** — rejected: the
  citation is per-row evidence, a necessary-condition check on the shared core
  is real evidence today, and the gap it leaves is declared.

## Spec lines affected

`spec/target-spec.md` rows "Operating temperature −40…+125 °C" and "Supply
2.97–3.63 V (3.3 V ±10 %)": **no value, stretch or status change**. This record
adds the check each row is read by. DR-003's statuses and every other row are
untouched. On the signoff side, `manifests/sky130-temp-por.json` cites the
envelope under item 5 with `rows: ["operating-temperature", "supply"]`, and
`manifests/inventories/item-8.json` cites it under each row.

## Consequences

- Items 5 and 8 can cite an envelope for both rows, and both leave item 5's
  `detail.uncovered_rows`. Item 5 stays `unmet` (other rows are uncovered, and
  the older citations apply no limit) and item 8 stays `fail` (four rows are
  still uncited): this record closes two rows, not the items.
- The reading is scoped to `bias_core`. A `temp_core` or POR failure at an
  endpoint would not be caught by this check; closing that needs row-tagged
  benches of those cells, which is new work.
- `sim/bin/corner-run.py` gains `spec_row`; every untagged campaign builds the
  request it built before (pinned by test), and item 9 is re-attested for the
  runner change.
- A re-run after a design change or a PDK re-pin mints a new record, and the
  citations move to it. The windows are harness windows: a tighter row limit is
  a new record superseding this reading, never an edit of it.
