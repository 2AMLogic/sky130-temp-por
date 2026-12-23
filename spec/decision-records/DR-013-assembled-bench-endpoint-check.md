# DR-013: Checking the ratified operating-temperature and supply rows on the assembled `temp_por_top` — cold-start branch selection and a single RESETn release at the range endpoints

- **Status**: proposed (a verification reading that extends [DR-009](DR-009-operating-range-row-check.md)
  from `bias_core` to the assembled block; it changes no ratified number and no row status,
  invents no limit, and awards no T1 tier. Whether this reading needs the two-key ceremony is
  for the ratification lane to decide — this record does not self-ratify).
- **Date**: 2026-12-23
- **Decided by**: Loom Builder agent, issue #616
- **Extends**: [DR-009](DR-009-operating-range-row-check.md) §1 (the reading). DR-009 itself
  is untouched: its `bias_core` evidence, its five checks and its record stand as written.

## Context

[DR-009](DR-009-operating-range-row-check.md) fixed how the two rows [DR-003](DR-003-ratify-target-spec-recommendation.md)
ratified are read — operating temperature, −40…+125 °C, and supply, 2.97–3.63 V — and
declared that reading to `klt` for `bias_core` alone. Its "What the chosen bench
establishes" section states the gap rather than closing it: the shared reference core
starting and settling at each endpoint does not show that `temp_core`, `por_comparator` or
the assembled `temp_por_top` operate there, and "closing that needs row-tagged benches of
those cells, which is new work".

The assembled block is where two behaviours exist that no cell-level bench can exercise:
the real shared `IBIAS` node, loaded by both `por_comparator` and `temp_core`, and the
internal `RESETn → temp_core.EN` feedback that enables the sensor only once the POR has
released. The as-drawn supply-ramp campaign (`sim/supply-ramp-top/`) already drives the
unchanged assembly from a physical 0 V cold start and grades RESETn transitions from the
full-resolution waveform, but its request declares no bounded measurement for any row, so
no envelope from it is citable: at `3f830e76` item 5 of `manifests/sky130-temp-por.json`
cites only the `bias_core` envelope for the two rows. At the four endpoint combinations of
that campaign's 100 kV/s rate, the current as-drawn record (`20261220-131121-604b257d`, the
pre-#455 frozen decks replayed at the current pin) reads 18 PASS and 2 FAIL, both `fs` /
125 °C, both carrying only the `nonphysical` code.

## Decision

**1. The reading, extended to the assembled block.** A range row is checked on the
as-drawn `temp_por_top` by a physical 0 V cold start at a constant supply ramp that, at
each endpoint of the range, settles on the intended branch and releases `RESETn` exactly
once. The endpoints and process corners are DR-009's: the four combinations −40/+125 °C ×
2.97/3.63 V over tt/ss/ff/sf/fs, 20 points. DR-009's reading is a necessary condition of
this one and keeps its own record; this one adds what only the assembly can show — that the
reference core's branch survives the loaded `IBIAS` node, that `POR_RAW` rises with
comparator authority, that the output chain releases once and never re-asserts, and that
the enabled sensor settles with a positive supply current.

**2. The stimulus.** The campaign's existing 100 kV/s primary rate, chosen because it is
the fastest rate whose baseline traces exist at every endpoint and whose release delays are
quasi-static (`censored` / `consistent` on the half-rate guard at that rate). The supply is
`V(VDD) = min(vf, rate·t)` from 0 V; the observation window is the campaign's
`3.63 V / rate + 15 ms` (`tstop` = 15.0363 ms), and the solver settings are the testbench's
(`method=gear trtol=50`, maximum step 5 µs). Nothing in `sim/supply-ramp-top/experiment.json`
`rates` or `grading` is changed; this is one rate, not ramp-rate coverage.

**3. The expected branch and release sequence**, the order the record checks:

1. `bias_core` starts on its intended branch: `VREF` settles near 1.25 V and `BIAS_OK`
   asserts — the settle flag `por_comparator`'s enable and clamp path waits for.
2. The shared `IBIAS` node comes alive and settles at its loaded operating point inside
   the physicality window (in `bias_core` alone it rails; here both dependents load it).
3. `por_comparator` releases `POR_RAW`: its first rising 0.5·vf (`V_MID`) crossing is the
   release's authority.
4. `por_output_chain` releases `RESETn` once: one rising 0.8·vf (`V_IH`) crossing, no
   falling 0.2·vf (`V_IL`) re-assertion, no runt above 0.1·vf, and no release before
   `POR_RAW` rose.
5. `RESETn` high enables `temp_core` through the internal `EN` feedback; the released block
   settles with a strictly positive supply current.

**4. The bounded checks, each declared once per row.** klt's `spec_row` is single-valued,
so each check is declared twice, named `<check>_row_<row>` with the row id's hyphen spelled
as an underscore (DR-009 §3). Every bound is an existing definition; this record invents
none, and the two declarations of a check are pinned to the same expression, unit and bounds
by `sim/supply-ramp-top/test_endpoint_envelope.py`.

| Check (per row) | Observable | Unit | Bound | Origin of the bound | Role |
|---|---|---|---|---|---|
| `vref_end` | `V(VREF)` at `tstop` − 0.1 ms | V | 1.0 … 1.4 | DR-009's `vref_row_<row>`: the `sim/bias-core-startup` `vref` window, unchanged | Branch selection of the shared core, in the assembly |
| `bias_ok_end` | `V(BIAS_OK)` at the same instant | V | 2.0 … 3.7 | DR-009's `bias_ok_row_<row>`: the `sim/bias-core-startup` `bias_ok` window, unchanged | Startup assertion |
| `ibias_end` | `V(IBIAS)` at the same instant | V | −0.3 … 4.13 | `ramp_checker.PHYS_LO` and `PHYS_HI_MARGIN` at vf = 3.63 V: the `grading.physicality` node window at its loosest over the endpoints | The shared bias node settles inside the window; the checker's per-corner window (vf + 0.5 V) is tighter at 2.97 V and stays the authority |
| `por_raw_max` | `MAX V(POR_RAW)` | V | ≥ 0.5·vf | `ramp_checker.FRAC_MID`: `grading.levels` `V_MID`, the POR_RAW rise crossing (supply-relative `frac_of`) | POR_RAW rose: the release has comparator authority |
| `resetn_end` | `V(RESETn)` at the same instant | V | ≥ 0.8·vf | `ramp_checker.FRAC_IH`: `grading.levels` `V_IH`, the release level (supply-relative `frac_of`) | RESETn released and still high at the end of the window |
| `isup_end` | mean of `−i(BVDD)` over the trailing 1 ms | A | > 0 (exclusive) | `ramp_checker` physicality: settled supply current `−i(BVDD) > 0` over `SETTLE_WINDOW`, as the checker computes it | Physicality: rejects the zero-current state and a sign-flipped false convergence |

The two supply-relative bounds are resolved by klt per corner against `corners.supply_v.vset`
(`limits_resolved` in the envelope: 2.376 / 1.485 V at 2.97 V, 2.904 / 1.815 V at 3.63 V),
so they are the checker's own thresholds, not a corner-blind floor.

**5. What stays with the waveform checker.** The bounded checks sample the waveform at its
end or its extremes; a settled `RESETn` level alone cannot exclude a re-assertion, and no
end-point sample sees a node excursion. `sim/supply-ramp-top/ramp_checker.py` therefore
grades every full-resolution trace exactly as the rate campaign does: release, re-assertion
(`V_IL`), runt (`V_RUNT`), premature release and mid-crossing counts; the resolution guards
(largest sample gap ≤ 20 µs, sampled VDD within 20 mV of `min(vf, rate·t)`, else UNRESOLVED
rather than PASS); and the 14-node physicality window `[-0.3 V, vf + 0.5 V]` for t > 0 with
the positive settled supply current. Each point's record carries klt's grade and the
checker's verdict side by side, and the checker is the authority for transitions and
physicality. DR-009 rejected one tagged measurement per row because nothing would then
grade physicality; here the tagged `isup_end` catches a sign-flipped current and the
checker's node window catches what klt does not sample — the record shows both are needed.

**6. The evidence.** The run of record is
`sim/supply-ramp-top/records/20261223-171102-137b59ea-endpoints` (clean tree at
`137b59ea`, fleet job `klt-sim-af7213089dd4`, spot c7i.4xlarge, 52 s, runner klt 0.10.0 /
ngspice-47, runner PDK stamp `open_pdks f6eeac7…` matching the pin). The deck is a live
build of the as-drawn design: `tb_temp_por_ramp.sch` netlisted by `klt netlist` and the
committed `design/netlist/temp_por_top.spice` (post-#455 `bias_core`) spliced in — the
current design, where the campaign's own current-pin records replay the pre-#455 frozen
decks. Its klt envelope
`sim/supply-ramp-top/netlist-snapshots/20261223-171102-137b59ea-endpoints/batch/klt-report.json`
is what item 5 and item 8 cite for both rows, with the request and netlist beside it.

- **The chosen measurement form is graded.** `.meas` cards (the form the campaign already
  uses on this deck) with `limits` and `spec_row`: `coverage.measurements_with_limits` is
  12 of 12, 360 bounds checked, no unrecognized key, `coverage.known: true`; the runner
  reported the `exclusive_bounds` feature as `supported`.
- **Envelope `status: fail`, 15 of 20 corners pass.** The same five corners fail the
  checker, so the two graders agree on the suspect set: `tt` / −40 °C / 2.97 V, `ss` /
  −40 °C / 3.63 V, `ff` / −40 °C at both supplies, and `sf` / 125 °C / 2.97 V.
- **The 15 clean endpoints** (both graders): one release, no re-assertion, no runt, not
  premature, every node inside the window, positive current. Release 1.532–4.039 ms,
  POR_RAW→RESETn delay 1.489–3.992 ms, supply current 16.4–35.4 µA, VREF 1.24678–1.26051 V,
  IBIAS 0.644–0.943 V, `RESETn` 2.638–3.383 V at the end. Every trace: largest sample gap
  5 µs, ramp error ≤ 1.4e-15 V, and the stored trace re-derives the same counts.
- **The five suspects**, all with a negative settled supply current (−2.7 to −6.3 mA), so
  `isup_end` fails on each and klt's own grade names them:
  - `ff` / −40 °C at 2.97 V and 3.63 V: `PTAT` at −2.0975 V (the #86 signature), already
    outside the window at t = 0; one clean release on time.
  - `tt` / −40 °C / 2.97 V: `PTAT` −2.27…−1.44 V and `temp_core.nb` 4.57 V; one clean release.
  - `sf` / 125 °C / 2.97 V: **no node leaves the window** — only the current rule fails
    (−3.54 mA). This is the point a node-only physicality check would pass.
  - `ss` / −40 °C / 3.63 V: the severe landing — `bias_core.nb` at 665–980 V, VREF railed to
    3.626 V (so `vref_end` fails too), `RESETn` never releases (one runt to 0.81 V). The
    block did not start in this run.
- **Physical coverage of the assembled endpoints is therefore 15 of 20.** The five
  suspects are recorded, not withheld: they are outside any statement that the assembled
  block starts at the DR-003 endpoints until the solver comparison below disposes them
  (§7: one is disposed as an artifact, four stay unresolved).
- **Against the baseline.** The pre-#455 frozen decks read 18/20 with `fs` / 125 °C at both
  supplies failing (`20261220-131121-604b257d`); on the current design both `fs` / 125 °C
  endpoints pass and five others fail, four of them at −40 °C. The suspect set moves with
  the circuit revision and with the engine build: the byte-identical `tt` / −40 °C / 2.97 V
  deck (sha256 `8832627529d2c…`) landed physical, one release at 2.214 ms and +24.4 µA, on
  this host's ngspice-47 build with the local `spiceinit`, minutes before the fleet's
  differently built ngspice-47 (`engine_build_comparison: mismatch`) returned −6.3 mA for
  it — the behaviour the #86 lineage records.

**7. The solver/physicality disposition of the suspects.** Each suspect's endpoint and
stimulus were held fixed while the re-assertion diagnosis's discriminators
(`experiment.json` `reassert_diagnosis.variants`) varied, each a single-corner request on
the same live deck; the per-endpoint verdict is assigned mechanically by
`run_ramp_campaign.endpoint_verdict` under the re-assertion diagnosis's rules asked of the
whole landing: *physical design-level failure* if any physical, resolved run fails a
transition check; *solver/nonphysical artifact* if the campaign landing is not clean, at
least two physical, resolved runs show one clean release agreeing within 5 %, and none
fails a transition check; *unresolved* otherwise. The companion record is
`sim/supply-ramp-top/records/20261223-184035-b1558fe9-endpoint-solver` (clean tree at
`b1558fe9`, runner klt 0.10.0 / ngspice-47, PDK stamp matching the pin; `trtol7`,
`reltol2e-4`, `tmax1u` and `reltol2e-4-tmax1u` at each of the five suspects, 20 requests):

| Endpoint | Verdict | What the runs show |
|---|---|---|
| `sf` / 125 °C / 2.97 V | solver/nonphysical artifact | 2 physical, resolved runs (`trtol7`, `reltol2e-4-tmax1u`), one clean release each, spread 0.06 %; one further run (`reltol2e-4`) returned a klt `pass` but no exportable waveform (`waveform_too_large`), so it is ungraded; 1 request (`tmax1u`) refused for capacity |
| `ss` / −40 °C / 3.63 V | unresolved | 1 physical, resolved run only (`reltol2e-4`: VREF 1.25 V, one release at 2.9197 ms, +32.6 µA); under `trtol7` the block starts and releases (2.9199 ms) but the current is still −1.2 mA; 2 requests refused for capacity |
| `ff` / −40 °C / 2.97 V | unresolved | 3 runs (`trtol7`, `tmax1u`, `reltol2e-4-tmax1u`): the current turns positive (+25.8 µA, klt `pass`) and `RESETn` releases once on time, but `PTAT` still leaves the window at every setting, so no physical-branch run exists; 1 request refused |
| `ff` / −40 °C / 3.63 V | unresolved | the same picture at 3.63 V (`trtol7`, `reltol2e-4-tmax1u`: +36.5 µA, `PTAT` out of window); 2 requests refused |
| `tt` / −40 °C / 2.97 V | unresolved | no run: all 4 requests were refused with `batch_no_capacity` after exhausting the 600 s capacity wait (a fleet gap, not a simulation result) |

Ten of the twenty requests returned a report; ten were refused for fleet capacity
(`batch_no_capacity`, shared vCPU budget, each after its full 600 s wait) and are recorded
as missing, not as outcomes. **No physical, resolved run anywhere in the matrix fails a
transition check, so no measured physical FAIL exists at these endpoints and no
design-iteration issue is opened on this evidence.** The one `artifact` verdict is a
statement about `sf` / 125 °C / 2.97 V only. The other four suspects stay unresolved and
outside physical coverage, for three different reasons that the record keeps apart: not
enough physical runs (`ss`), no physical-branch run at any setting tried (`ff`, where the
sign of the current follows the solver but the `PTAT` excursion does not), and no run at
all (`tt`). Whether the block starts at those four endpoints is not established by this
record; a run from a physical initial state, or a retry of the refused cells once the
fleet has capacity, is the untried observation.

## What this establishes about the block

On the current as-drawn design and under the pinned PDK, the assembled `temp_por_top`
starts from a 0 V cold start at 100 kV/s, settles on its intended branch and releases
`RESETn` exactly once at 15 of the 20 DR-003 endpoint combinations outright, and at one more
(`sf` / 125 °C / 2.97 V) once the solver is moved off the campaign's landing — 16 of 20
with a physical, resolved, single-release run to show for it. klt itself graded every
bounded check of both rows against bounds whose origin is DR-009 or the campaign's own
definitions.

It does **not** establish behaviour at `ss` / −40 °C / 3.63 V, `ff` / −40 °C at either supply
or `tt` / −40 °C / 2.97 V (all unresolved); anything at any other rate (the `supply-ramp` row, no ratified envelope); anything between the two
temperature and supply points; behaviour under mismatch or the ll/hh passive-skew axis;
accuracy, brown-out, glitch or post-layout behaviour; or that the one `artifact` endpoint
is robust — its campaign landing is nonphysical under the campaign's own solver settings,
which is a fact about the as-drawn verification, not a pass.

## Alternatives considered

- **Wait for a clean 20/20 before citing anything** — rejected: the citation is per-row
  evidence and the honest result is 15/20 with five named suspects; a FAIL recorded by an
  envelope is cited as such, never withheld (DR-009 §4).
- **Cite the rate campaign's existing 100 kV/s envelope under the rows** — rejected: its
  measurements are untagged observations without limits, klt grades none of them, and its
  current-pin record is the pre-#455 circuit.
- **Tag only `resetn_end`** — rejected: a settled level hides a re-assertion and passes a
  nonphysical landing; the checker keeps the transitions and the node window.
- **Tag only the supply current for physicality** — rejected in turn: `tt`, `ff` (×2) and
  `ss` carry node excursions klt does not sample, and the `ss` landing fails three checks
  at once; both graders are kept side by side.
- **A fixed numeric `RESETn` floor (2.376 V) instead of a supply-relative bound** —
  rejected: at 3.63 V it would be a corner-blind floor 0.53 V below the checker's `V_IH`;
  `frac_of` is the checker's own threshold at every corner.
- **A wider rate sweep for the row check** — out of scope (#616): a ramp-rate specification
  is its own row and has no ratified envelope.
- **Count releases with klt `crossings` instead of the checker** — rejected: the checker's
  Schmitt accounting, runt detection and premature-release rule are the campaign's graded
  definitions; a second counter would need its own reconciliation.

## Spec lines affected

`spec/target-spec.md` rows "Operating temperature −40…+125 °C" and "Supply 2.97–3.63 V
(3.3 V ±10 %)": **no value, stretch or status change**. This record extends the check each
row is read by to the assembled block. On the signoff side,
`manifests/sky130-temp-por.json` cites the endpoint envelope under item 5 with
`rows: ["operating-temperature", "supply"]` beside the DR-009 envelope, and
`manifests/inventories/item-8.json` cites it under each row.

## Consequences

- The two rows now rest on an assembled-block envelope that klt graded: item 5's
  `row_sources` carries the block-level evidence beside `bias_core`'s, and the
  characterization report states the verified extent — 15 of 20 endpoints clean, 1 more
  on the physical branch under a different solver setting, 4 unresolved — rather than
  "no row-tagged bench at the endpoints".
- The envelope is `fail`, and it is cited as a FAIL: a reader of the signoff report sees a
  failing envelope for both rows until a design or harness change moves the five landings,
  and a re-run after such a change mints a new record and moves the citations.
- Four endpoints are named open: `ss` / −40 °C / 3.63 V (one physical run), `ff` / −40 °C
  at both supplies (no physical-branch run at any setting tried) and `tt` / −40 °C / 2.97 V
  (no run; fleet capacity). The cause is not established at any of them.
- `sim/supply-ramp-top/run_ramp_campaign.py` gains four subcommands and a new test file;
  the rate campaign's request builder is untouched (pinned by test), and item 9 is
  re-attested for the runner change.
- The reading is at one rate with the campaign's solver settings. A tighter row limit, a
  second rate or a physical initial state is a new record superseding this one, never an
  edit of it.
