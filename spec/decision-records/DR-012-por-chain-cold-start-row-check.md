# DR-012: Checking the DR-003 range endpoints through the real-bias POR comparator and output chain — POR_RAW and RESETn from a 0 V cold start

- **Status**: proposed (a verification reading, not a value: it changes no
  ratified number and no row status, invents no limit, and awards no T1 tier.
  It extends the reading [DR-009](DR-009-operating-range-row-check.md) records
  for `bias_core` to the POR signal path and edits nothing in DR-009. Whether
  this reading needs the two-key ceremony is for the ratification lane to
  decide — this record does not self-ratify).
- **Date**: 2026-12-23
- **Decided by**: Loom Builder agent, issue #614
- **Extends**: [DR-009](DR-009-operating-range-row-check.md) §1–§3 (the reading
  of a range row and its endpoint conditions), which stays the record for the
  `bias_core` check.

## Context

[DR-009](DR-009-operating-range-row-check.md) made the two rows DR-003
ratified checkable — a range row is read as a physical 0 V cold start that
settles on the intended branch at each endpoint — and then scoped its own
evidence to `bias_core` alone, naming the gap it left: the rows' coverage of
`por_comparator`, `por_output_chain` and `temp_por_top` was "an open gap this
record states rather than closes".

The three benches that do exercise the POR signal path each idealize a
neighbour of the thing this row asks about. The comparator threshold campaign
(E8) drives `por_comparator` from the real `bias_core` but omits `RESETn` and
moves VDD in a quasi-static up-and-down sweep. The deglitch bench
([E16](../../docs/characterization-report.md#e16)) measures `RESETn` from an
ideal 1 µA `IBIAS` and an ideal `POR_RAW` edge fixed at 2 ms. The early-assert
bench ([E17](../../docs/characterization-report.md#e17)) assembles
`bias_core` + `por_comparator` + `por_output_chain` on a shared `IBIAS`, but
splices a forced offset into a derived copy of the bias core and sweeps VDD up
and down. None of them is a row-tagged cold-start check at the endpoints, and
no envelope declares either row for this path.

## Decision

**1. The reading, extended to the POR signal path.** For the as-drawn
`bias_core → por_comparator → por_output_chain` path, a range row is checked
when, at each endpoint of the range, the path started from a physical 0 V cold
start and:

- the reference core settles on its intended branch **under its real loads**
  (the comparator and the output chain both hang a mirror diode on the shared
  `IBIAS`);
- `POR_RAW` ends released, and the release is the comparator's own decision
  made against a reference that had reached its branch — not a state left
  over from power-up;
- the output chain holds `RESETn` asserted while the supply rises, releases
  it **once**, inside the window, and keeps it released.

The endpoint conditions are DR-009's: −40 and +125 °C × 2.97 and 3.63 V, over
every process corner — 20 combinations. They are the whole matrix of this
bench, not a subset of a larger one (§3).

**2. The bench: `bias_core` + `por_comparator` + `por_output_chain`, cold
start.** `sim/dr003-rows-por-chain-check/` wires the three cells exactly as
`sim/por-bias-ok-early-assert/testbench/tb_bias_ok_early_assert.sch` wires
them — the same instances (`XBIAS`, `XDUT`, `XCHAIN`), the same net-label
connections, one `IBIAS` node — and takes its stimulus, window and deck from
DR-009's `bias_core` bench: a PWL ramp 0 V → VDD over 100 µs, held flat to
10 ms, run as `tran 10u 10m uic` with `wnflag=1` and `reltol=1e-4`, with the
final supply as a parameter axis. `bias_core` is the unmodified
`design/bias_core.sym`: no offset source is drawn and none is spliced in; `klt
netlist` expands the three cells element for element as the committed
`design/netlist/*.spice` exports (compared before the first submit).

The early-assert bench's own supply and solver settings are not inherited.
Its behavioural up-then-down sweep tests hysteresis, which is out of scope
here; a cold start to a held rail is what the row asks. Its
`method=gear trtol=50` is left behind too: this deck ran in 2 to 4 s per
corner under the default integration method, which is what both source
benches (E16 and the DR-009 bench) ran, and `reltol=1e-4` is kept because it
is `sim/README.md` branch selection rule 5 for any deck containing
`bias_core` and the setting under which the reference core's own cold start
is on record at 45/45. The 10 ms window is both source benches' window and
more than four times the largest release delay on record after a trip
(2.234 ms, E16).

The ramp is one fixed duration, so its rate is about 30 kV/s at 3.3 V and
varies with the rail (29.7 kV/s at 2.97 V, 36.3 kV/s at 3.63 V): one point on
the ramp-rate axis, not ramp-rate coverage.

**3. The matrix is exactly the 20 endpoint combinations.** DR-009's bench
also recorded the interior points (27 °C, 3.30 V) because it re-used a 45-point
campaign unchanged and says they are not required by the reading. This bench
has no such predecessor, so its manifest declares the endpoints only and the
run is the manifest's full matrix. The corner runner printed every non-subset
matrix as "the full PVT matrix (−40/27/125 °C × ±10 % supply × process
corners)"; it now prints the axes a record ran when the manifest's full matrix
is another cross product, so this record does not describe axes it did not
execute. The conventional grid's line is unchanged.

**4. The checks.** Each is declared once per row (klt's `spec_row` is
single-valued and `klt signoff` credits a row only from a passing tagged
measurement that carries a limit), named `<check>_row_<row id>` with the row
id's hyphen spelled as an underscore. Every bound is a harness window; where
one existed it is carried over unchanged, and where none existed the basis
below derives it from the design's own interface or from committed evidence.
None is a ratified spec limit and this record invents none.

| Check (per row) | Observable | Unit | Window | Basis of the window | Role |
|---|---|---|---|---|---|
| `vref` | `V(VREF)` at `tstop` | V | 1.0 … 1.4 | DR-009 / `bias-core-startup`, unchanged | Branch selection of the loaded reference core |
| `vref_settled` | \|VREF[nlast] − VREF[nlast−100]\| | V | 0 … 1 mV | DR-009, unchanged | Settled over the last 1 ms |
| `bias_ok` | `V(BIAS_OK)` at `tstop` | V | 2.0 … 3.7 | DR-009, unchanged | Startup assertion; the comparator's enable never releases without it |
| `isup` | `−I(V1)` at `tstop` | A | 1e−8 … 1e−4 | Floor from DR-009, unchanged. Ceiling re-derived: 2.7× the largest released whole-block current on record (36.504 µA, E10 `iq-total`), which already contains this assembly's | Physicality (rule 4): rejects the zero-current state, a negative supply current and the mA-class artifact |
| `por_raw_below_rail` | VDD − `V(POR_RAW)` at `tstop` | V | ±0.1 | `POR_RAW` is an unloaded CMOS inverter output, so released means on its rail; 0.1 V is a tenth of the released-`RESETn` drop E16 records | Comparator end state. `POR_RAW` is active high; both rails exceed the highest characterized VPOR-up (2.7130 V, E8) |
| `por_raw_settled` | \|POR_RAW[nlast] − POR_RAW[nlast−100]\| | V | 0 … 1 mV | DR-009's `vref_settled` window | The decision is a DC state at the end |
| `por_raw_held_after_reference` | min of `V(POR_RAW)` over samples with `V(VREF) ≥ 1.0` | V | ±0.1 | 1.0 V is the floor of the DR-009 `vref` window | Transition: after the reference reached its branch the comparator is still seen holding `POR_RAW` asserted, so the release is its own decision. A premature release that stays high leaves no such sample and reads ≥ 10 V |
| `por_raw_released_hold` | time `POR_RAW ≥ 80 % of VDD` after 6 ms | s | 3.9 … 4.1 ms | All of the last 4 ms, within the 0.1 ms one output step can straddle the boundary | Transition: the release is held |
| `rstn_released` | `V(RESETn)` at `tstop` | V | 1.8 … 3.8 | E16 `rstn_released`, unchanged | Output-chain end state. `RESETn` is active low: released = high |
| `rstn_settled` | \|RESETn[nlast] − RESETn[nlast−100]\| | V | 0 … 1 mV | DR-009's `vref_settled` window | The released level (an analog divider) is settled |
| `rstn_asserted_through_ramp` | max of `V(RESETn)` for 1.0 V ≤ VDD ≤ 2.5 V | V | ±0.05 | 1.0 V is the state-validity floor E17's extractor uses; 2.5 V is 0.18 V under the lowest characterized static VPOR-up (2.6832 V); 50 mV is the in-reset level E20's natural-reset checker holds `RESETn` to | Transition: asserted throughout the powered, pre-release part of the ramp — a chain that comes up released, or glitches high, fails here where its end state would pass |
| `rstn_release_time` | `tstop` − time `RESETn > 1.65 V` | s | 0.2 … 6 ms | Floor = twice the ramp: the release comes after the supply has stood at its final value for 100 µs, so it is the one-shot that releases (E16's shortest delay after a trip is 0.624 ms). Ceiling = E16's `t_release` ceiling, unchanged | Transition: the release is the chain's, and lands well inside the window. Never releasing reads `tstop`; coming up released reads 0 |
| `rstn_released_hold` | time `RESETn > 1.65 V` after 6 ms | s | 3.9 … 4.1 ms | As `por_raw_released_hold` | Transition: the release is held |
| `maximum_`/`minimum_` × `tim`, `ndg`, `trip`, `rstb` | window max and min of each internal node of the output chain | V | −1.0 … 4.7 | E16's rail-band guards on the same nodes, unchanged | Physicality (rule 4) of the one-shot, deglitch, trip detector and release NAND |

E16's `release_delay` is not carried over: it hard-codes the ideal trip at
2 ms, and with a real comparator edge there is no fixed trip time. E16's
`rstn_asserted` (the window minimum) is not carried over either: from 0 V
under `uic` the minimum is the all-zero start, whatever the chain later did.

**5. Transitions, not only end states — and how far they go.** A settled
level can hide an earlier state, so each signal has an end state, a settling
guard and at least one transition check. Together they exclude every outcome
in which `RESETn` is released before the supply stands, released after 6 ms,
never released, released and dropped again after 6 ms, or comes up released;
and every outcome in which `POR_RAW` is released for good before the
reference reached its branch, never releases, or is re-asserted after 6 ms.
What they do not resolve: a re-assertion that corrects itself before 6 ms is
invisible to the hold checks and moves the apparent release instant later by
exactly the time spent low, which the 0.2–6 ms window may still admit;
`POR_RAW` has no release-instant check of its own; and the release-instant
and hold expressions use one threshold (1.65 V for `RESETn`, 80 % of VDD for
`POR_RAW`), not a two-threshold state machine.

**Relation to the assembled bench of #616.** That bench keeps the waveform
checker of `sim/supply-ramp-top/ramp_checker.py`, whose `RESETn` definitions
are a rising crossing of 0.8 × the final supply for a release, a fall through
0.2 × it for a re-assert, and a release before `POR_RAW` first rises through
0.5 × it for a premature one. This record uses the deglitch bench's single
1.65 V crossing (50–56 % of either rail) for the release instant and 50 mV for
asserted. The two agree on these trajectories: `RESETn` crosses 1.65 V and
0.8 × its rail in the same edge (released level 89–93 % of the rail), never
returns toward 0.2 × it, and releases after `POR_RAW`'s first rise. They
differ in stimulus (a 100 µs fixed-duration ramp and a 10 ms window here; the
proposed 100 kV/s ramp and `3.63 V / rate + 15 ms` window there), so release
instants are not comparable between the two records, and the assembled bench
alone exercises the `RESETn` → `temp_core.EN` feedback.

**6. A POR_RAW pulse at zero offset is recorded, not graded.** Three untagged,
unlimited observations are taken at every corner and graded by nothing (the
corner runner refuses a tag without a bound). `por_raw_first_release_vdd` and
`vref_at_por_raw_first_release` record the lowest VDD, and the lowest VREF, at
any sample where `POR_RAW` stood released above the 1.0 V validity floor.

They show a release-then-reassert pulse at **17 of the 20 endpoints**. `POR_RAW`
first stood released at 2.26–2.42 V at every cold corner and at 1.55–1.68 V
at seven of the ten hot corners, with VREF still 0.58–0.87 V — below its own
window, far under its settled 1.25 V. It then re-asserted; the release that
holds is at the final supply at every corner. At ff/125 °C/2.97 V and
fs/125 °C at both rails the first release is the genuine one.

The pre-submit single-corner local probes show the mechanism. `BIAS_OK`
asserts while VREF is still about 0.56–0.58 V and the divider is already
above it, so the comparator, once enabled, releases `POR_RAW`; VREF then
rises, overshoots to 1.49–1.60 V, and overtakes the divider, re-asserting
`POR_RAW` 0.2–2.8 µs after the release; the genuine release follows at
102–110 µs, once VREF has decayed back under the divider. That is the
mechanism E17 reproduced with a forced offset at 100–1000 V/s (issue #495),
reached here without an offset on a ramp about 30 times faster than E17's
fastest: the reference core's start-up now spans a large part of the ramp.
The pulse is orders of magnitude shorter than the output chain's deglitch
delay (0.6 ms or more, E16) and was absorbed before `RESETn` at every corner:
each corner's `RESETn` was released inside the window, 1.60–4.12 ms in, and
held. Under the ramp checker's definitions of #616 these trajectories are a
single, non-premature release.

Whether a sub-deglitch `POR_RAW` pulse at power-up is acceptable is a
question for the supply-ramp and glitch rows, which are unratified. Grading
the first release voltage as a row check would fail 17 of 20 endpoints on a
pulse the output chain is drawn to reject, and would make the operating-range
rows a statement about an unratified quantity. So this bench records the pulse
at every corner and does not grade it.

The pulse's onset is numerically marginal at the cold corners: in the
pre-submit probes at ss/−40 °C/2.97 V it was present under the sparse linear
solver klt runs and absent under KLU, with `BIAS_OK` asserting 0.37 V later
in VREF; at tt/125 °C/3.63 V the pulse was identical under both solvers. The
hot-corner pulse is robust and the cold-corner onset is not established.

**7. The evidence.** The run of record is
`sim/dr003-rows-por-chain-check/records/20261223-174640-91caca65` (clean tree
at `91caca65`, fleet job `klt-sim-e342885fee6e`, spot c7i.4xlarge, 22 s
elapsed; runner klt 0.10.0, runner PDK stamp matching the pin, ngspice-47; a
capacity wait of 63 s over two launch attempts). A first submit half an
hour earlier was refused `batch_no_capacity` after its 600 s capacity wait
and minted nothing. Its klt envelope,
`sim/dr003-rows-por-chain-check/netlist-snapshots/20261223-174640-91caca65/batch/klt-report.json`,
is what item 5 and item 8 cite for both rows: `status: pass`, 20/20 corners,
**1680 of 1680 limit checks applied** (20 corners × 42 tagged measurements ×
2 bounds), the 60 observations marked `characterization_without_limits`, no
per-corner diagnostics and no report warning. The fleet's `job_ceiling.check`
warns that its conservative serial bound (6120 s) exceeds its 3600 s
whole-job ceiling on paper; the job itself ran in 22 s.

Per row (both rows carry the same 21 checks): VREF 1.24678–1.26051 V; VREF
settling movement at most 6.8e−10 V; BIAS_OK 2.9697–3.63 V; supply current
11.96–33.56 µA; `POR_RAW` within 0.47 mV of its rail; `POR_RAW` asserted
after the reference reached 1.0 V (largest magnitude 5.6 mV, sf/−40 °C/2.97
V); `RESETn` released at
2.64–3.38 V (89–93 % of the rail); `RESETn` below 2.5 mV from the 1.0 V floor
to 2.5 V; `RESETn` released at 1.60 ms (sf/−40 °C/2.97 V) to 4.12 ms
(fs/−40 °C/3.63 V); both signals released for all of the last 4 ms at every
corner; every guarded node within its band (closest: NDG at −9.4 mV,
ss/−40 °C/2.97 V). The tightest functional margin is the release instant:
1.40 ms above its floor at the fastest corner and 1.88 ms below its ceiling at
the slowest. The corner-sensitivity check on VREF passes (spread 0.013734 V,
required ≥ 0.005 V). VREF agrees with the DR-009 record to the printed digit
at every shared endpoint (`sf_-40c_2.97v` 1.24678 V here and there).

The envelope's `provenance.input.content_hash` is the sha256 of the
`netlist.spice` preserved beside it. The record's own claim text calls this
reading `DR-011`, its working number when the run was submitted: the sensor
endpoint check (#615, [DR-011](DR-011-sensor-operating-range-row-check.md))
took that number on `main` first, so this reading is DR-012. Records are
append-only, so the embedded claim is left as written; the manifest now says
DR-012.

**8. `RESETn` below 1.0 V.** `resetn_below_floor_peak` records that `RESETn`
is not driven low from the first millivolt of VDD, as
`design/por_output_chain.md`'s interface table describes: on this ramp it
follows VDD at roughly half its level for the first few microseconds, peaking
at 2.6–7.8 mV at the hot corners and 31–58 mV at the cold ones, and is driven
to nanovolts once the cell is powered. Below 1.0 V no logic level is defined,
so the row check starts at that floor and this is an observation about the
documented claim, not a failure.

## What the chosen bench establishes about the block

It establishes that the block's POR signal path — the shared reference core
driving the real comparator and the real output chain — starts from a physical
cold start at every DR-003 endpoint combination on the current design and
under the pinned PDK, and ends with the reference on its branch, `POR_RAW`
released by the comparator's own decision, and `RESETn` held asserted through
the ramp, released inside the window and kept released.

It does **not** establish that `temp_core` or the assembled `temp_por_top`
operate at those endpoints (#615, #616); any accuracy figure; any hysteresis,
glitch-rejection, deglitch-time or reset-pulse-width limit, including whether
the recorded `POR_RAW` pulse is acceptable; behaviour between the two
temperature and two supply points; behaviour at any other ramp rate (one
fixed-duration ramp); behaviour under mismatch (process corners only); or
anything post-layout.

## Alternatives considered

- **Grade the first `POR_RAW` release (≥ 2.6 V, under the lowest static
  VPOR-up)** — rejected: it fails 17 of 20 endpoints on a 0.2–2.8 µs pulse
  the output chain absorbs, a glitch-class quantity no ratified row covers.
  The harmful class — a premature release that stays high — is excluded by
  `por_raw_held_after_reference` instead, and the pulse is recorded.
- **End states only** — rejected: a comparator that released for good at
  1.6 V, or a chain that came up released, would pass every end-state check.
- **The early-assert bench's sweep and `method=gear trtol=50`** — rejected:
  see §2.
- **The full 45-point grid, as DR-009 ran** — rejected: the reading names the
  endpoints; interior points are not required and this bench has no
  predecessor whose grid it must preserve.
- **E16's `release_delay` and `rstn_asserted`** — rejected: see §4.
- **A two-threshold crossing count (`deriv` of a state machine)** — not
  adopted: on the solver's non-uniform time grid the integral of a boolean's
  derivative depends on the step sizes either side of an edge, so one edge
  would not reliably count as one. It was reasoned about, not run.
- **A local grid on the dispatch host** — rejected: host rules; the grid is one
  fleet request, and only single-corner debug probes ran locally.
- **Grade the pulse under the row with a wide first-release window that the
  hot corners pass** — rejected: no bound can separate a 1.55 V pulse from a
  premature release by voltage alone; only the reference-validity gate does.

## Spec lines affected

`spec/target-spec.md` rows "Operating temperature −40…+125 °C" and "Supply
2.97–3.63 V (3.3 V ±10 %)": **no value, stretch or status change**. This
record adds the check each row is read by for the POR signal path. DR-009 and
every other record are untouched. On the signoff side,
`manifests/sky130-temp-por.json` cites this envelope under item 5 beside the
`bias_core` one with `rows: ["operating-temperature", "supply"]`, and
`manifests/inventories/item-8.json` cites it under each row.

## Consequences

- Items 5 and 8 carry a second limits-bearing envelope for both rows, scoped
  to the POR signal path beside the one scoped to `bias_core`. Neither item
  changes grade on its own evidence: item 5's other rows are still uncovered
  or unratified, and item 8 still has uncited rows.
- The operating-range rows now rest on two single-file benches. The assembled
  `temp_por_top`, with its `RESETn` → `temp_core.EN` feedback, is still
  unchecked at the endpoints; that is #616's deliverable, and this record's
  `RESETn` definitions are stated against it in §5 so the two do not drift.
- The zero-offset `POR_RAW` pulse is now on the record at 17 of 20 endpoints.
  It is absorbed here and it is a finding for whoever ratifies the ramp-rate
  and glitch rows: on a 100 µs ramp the OK detector asserts before the
  reference is valid. Whether that needs a design change is not decided by
  this record.
- `design/por_output_chain.md`'s "held low from the first millivolt" is not
  what the cold-start simulation shows below 1.0 V (§8).
- `sim/bin/corner-run.py` renders a record's matrix scope from the axes it
  ran; existing records of the conventional grid are byte-identical.
- A re-run after a design change or a PDK re-pin mints a new record, and the
  citations move to it. Every window is a harness window: a tighter row limit
  is a new record superseding this reading, never an edit of it.
