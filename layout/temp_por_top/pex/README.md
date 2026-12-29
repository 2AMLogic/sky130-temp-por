# `temp_por_top` block-level post-layout (parasitic extraction) evidence -- issue #454, T1 item 7

**Block-level `klt pex` evidence, currently `status: error`: the extracted leg
cannot start.** The cause is measured, single and upstream:
[klayout-tools#7091](https://github.com/2AMLogic/klayout-tools/issues/7091)
(net labels differing only by case -> duplicate parasitic card names +
case-folded node shorts; closed upstream as a clean refusal, not a rename, so the
forward path is repo-side, #501). Per #454's step 6, the report is committed as it is,
the cause is linked, and the issue stays open. No spec or harness window was
relaxed; nothing here edits existing records.

> **Staleness note (#473, PR #488).** This record predates the #473 re-render
> of `temp_por_top.gds`. It extracted the superseded stream
> `sha256:746e20de…` (153 devices, 71 nets, pre-`XMOKH`); the current
> `../temp_por_top.gds` is `sha256:5eb5432a…` and `klt lvs` now matches
> 154/154 devices and 71/71 nets. The 153-device counts below describe the old
> stream, not the current tree. PEX was **not** re-run for #473: the record is
> already `status: error` from klayout-tools#7091, the repo-side fix is #501,
> and item 7 belongs to #454.

> **Fix landed (#501): the extracted leg now loads.** The composed siblings'
> net labels are case-consistent (the `bias_core` family re-labelled uppercase,
> matching its own reference netlists), and the block-level re-run lives in
> **`records/20261124-092216-9307a231/`** as new appended evidence: the
> single-corner pilot is **`status: pass`** on all four legs (extracted netlist
> loads in ngspice, no `device already exists`), and the 5x3x3 grid ran on the
> batch fleet (84/135 delta rows pass, 51 error -- singular-matrix and
> release-out-of-interval findings, taxonomy in the record). Roadmap item 7
> stays `unmet` until #454's signoff has a passing block-level report. The
> `status: error` files below stay verbatim as the historical record.

> **Staleness note (#643).** Every record under `records/` extracted the
> pre-#643 stream `sha256:9cb72633…` (154 devices, 71 nets); the current
> `../temp_por_top.gds` is `sha256:576e195a…1943c11e`, re-rendered at the
> layout pin for sky130 `difftap.10`. Device and net counts are unchanged --
> the geometry differences are the three `bjt_array` base wells, the
> `temp_core` resistor end contacts and the router legs landing on those
> ports -- but the parasitic deltas below were not measured against it. PEX
> was **not** re-run for #643.

> **Grid on the `hvi`-marked top (#454, 2026-12-23).** The stream
> `../temp_por_top.gds` is now `sha256:ca234a2c...` (#467): every 5 V MOS
> extracts as `g5v0d10v5`, and `model_mismatch` is `count_only`, the timer
> capacitor's card count alone. The re-run is in
> **`records/20261223-132003-c70cdfd1/`**: no `ss` leg aborts, por-Iq 45 of
> 45 rows, ramp 72 of 90. On the extracted leg RESETn does not release at 9
> corners and is taken back at 5. The ramp reports read `status: error`, and
> item 7 stays `unmet`.

> **Fixed-seed re-run (#454, 2026-12-23).** The same three ramp requests
> with one `.nodeset` line in the testbench are in
> **`records/20261223-155806-3f830e76/`**. Of the 14 extracted legs that
> failed unseeded, 9 release and hold under the seed and 5 do not; but 10
> legs that held unseeded no longer do. The extracted leg's class follows
> the starting guess at 22 of 45 corners, and the schematic leg is
> unchanged at all 45. The reports read `status: error`, and item 7 stays
> `unmet`.

> **Discharged-node re-run (#454, 2026-12-23).** The same three ramp requests
> with `uic` on the transient and the testbench unchanged are in
> **`records/20261223-203840-fcec3c14/`**: every node starts at 0 V and no
> operating point is solved. All 90 legs complete 30 ms; none aborts. On the
> extracted leg 28 corners release and hold, 6 are taken back and 11 never
> release, against 31, 5 and 9 from the default start. Extracted PTAT at
> 30 ms is outside ground and the rail at 12 of 45 corners. The reports read
> `status: error`, and item 7 stays `unmet`.

> **Tighter-tolerance attempt (#454, 2026-12-24).** The same three ramp
> requests with `reltol=1e-4` on the testbench's `.options` line are prepared
> in **`records/20261224-011435-61569929/`**, with a one-corner local
> pre-flight: ngspice reports the tolerance effective on both legs, the
> release moves by at most 0.45 % at the two corners that ran, and PTAT at
> 30 ms moves by volts on the schematic leg. **The grid did not run**: the
> fleet refused twelve submit attempts with `batch_no_capacity` and admitted
> one unit of 90. No class table exists for this tolerance, and item 7 stays
> `unmet`.

> **Second submit window (#454, 2026-12-24).** The same inputs, with four
> one-corner requests for the corners that fail under every start tried,
> were submitted again from **`records/20261224-072800-b2f711a8/`**
> (07:49 to 09:30 UTC, 49 attempts over seven requests): the
> fleet refused every launch with `batch_no_capacity` and admitted no unit,
> 40 of the refusals counting 0 vCPU already running. Five admission holds a day old reserve 160 of its
> 224 vCPU and waiting launches refuse each other in the rest
> (2AMLogic/2am#10172, 2AMLogic/2am#10101); #454 is parked on those two. No
> class table exists for this tolerance, and item 7 stays `unmet`.

> **Third submit window (#454, 2026-12-26).** The same inputs, the three
> rails and the four one-corner requests, were submitted again from
> **`records/20261226-022900-eb1de212/`**: the fleet admitted 7 of 90 units
> between 02:50 and 04:19 UTC, each of the 12 refusals counting two durable
> holds of finished jobs and 7 of them also 1 to 10 other launches with
> unconfirmed admission (2AMLogic/2am#10251, 2AMLogic/2am#10327; both closed
> as of 2026-12-26 05:38 UTC, with no launch tried since).
> Six are schematic legs that release and hold within 0.3 % of the `uic`
> control while PTAT at 30 ms moves by volts at four of them; a unit takes
> 41 s to 1209 s at this tolerance. **The seventh is the extracted leg of
> `sf/3.630V/-40C`, which re-asserts from the discharged start at the
> default tolerance and releases and holds at `reltol=1e-4`**, with PTAT at
> 30 ms inside ground and the rail. One of the four corners that fail under
> every start tried depends on the solver's accuracy; the other 44 extracted
> legs are unmeasured at this tolerance, and item 7 stays `unmet`.

> **Fourth submit window (#454, 2026-12-26).** The same inputs, read from the
> third window's record, with the fleet's admissions spent on the three
> one-corner requests the third window did not reach, one client per corner:
> 7 of 90 units launched between 08:55 and 10:19 UTC, all 9 refusals again
> counting two durable holds of finished jobs and other launches in flight.
> **Extracted `sf/3.630V/125C` releases and holds at `reltol=1e-4`** (release
> 2.474 ms, RESETn 3.30 V at 30 ms, PTAT +2.07 V) where the `uic` control
> never releases it. **Extracted `sf/2.970V/-40C` and `fs/3.300V/-40C` are
> `no_release` at `reltol=1e-4` as at the default tolerance**, RESETn under
> 20 mV from 1 ms to 30 ms. Two of the four always-failing corners were
> therefore observed to release at the tighter setting and two do not release
> at a tolerance ten times tighter either. The runs also differ in worker CPU
> and, at the cold corners, thread pin, so they do not isolate the tolerance as
> the cause of this window's recovery. The schematic leg releases and holds at
> all four corners that ran while PTAT at 30 ms moves by more than 1 V at all
> four. The other 41 extracted legs have no fleet result at this tolerance (one,
> `tt/3.300V/27C`, has a local pre-flight measurement at this tolerance, release at 2.80445 ms), and item 7 stays `unmet`.

> **Fifth submit window (#454, 2026-12-26).** The same testbench and rails,
> with thirteen one-corner requests for the thirteen corners whose `uic` class
> on the extracted leg is not `sustained_release` and which had no fleet
> result at this tolerance, submitted from
> **`records/20261226-172738-cd024157/`**: the three rails first, then the
> one-corner requests in four chains. The fleet admitted 4 of 90 units
> between 17:28 and 19:00 UTC, all schematic legs (three `tt` rail shards and
> `sf/3.630V/27C`), every refusal again counting two durable holds of finished
> jobs and launches in flight. **No extracted leg ran**, so the fourth
> window's reading of the four always-failing corners stands. The four
> schematic legs release and hold within 0.34 % of the `uic` control while
> PTAT at 30 ms falls to 13 uV and 14 uV at two corners and to 2.02 V below
> ground at one, and a schematic unit took 245 s to 1069 s against 15 s to
> 39 s in the control. The other 41 extracted legs have no fleet result, and
> item 7 stays `unmet`.

> **Sixth submit window (#454, 2026-12-26).** The same seventeen inputs,
> submitted from **`records/20261226-195408-8c162f5e/`**: the three rails
> first, then the one-corner requests for the `uic`-failing corners in two
> rounds of two-client chains, the rails and a third chain having been
> stopped on a suspicion that the chains were holding capacity against each
> other. The fleet admitted 18 of 90 units between 19:55 and 21:38 UTC, 8 of
> them extracted legs. **The tighter tolerance splits
> those eight**: `tt/3.630V/-40C`, `tt/3.630V/125C`, `sf/3.630V/27C` and
> `ff/3.300V/27C` were observed to go to `sustained_release` (at the last
> two the worker CPU changed as well, so their cause is open) with RESETn
> 2.96 V to 3.32 V and
> PTAT +1.13 V to +2.02 V at 30 ms where the control reads both at ground;
> `ss/2.970V/-40C` and `ff/3.630V/-40C` release and are taken back at
> 26.6 ms and 18.4 ms (`reasserted`); `sf/3.300V/-40C` and `ff/2.970V/-40C`
> stay `no_release`, the latter with PTAT at 30 ms +11.04 V on a 2.97 V
> rail. With the third and fourth windows, 12 of the 45 extracted corners
> have a fleet result at this tolerance: 6 recover, 2 re-assert and 4 do not
> release; 5 of the 6 recoveries are on the 3.630 V rail and none at
> 2.970 V. The ten schematic units release and hold within 0.34 %, five of
> them fleet repeats of earlier windows' units to every digit across a
> change of worker CPU, while PTAT at 30 ms falls to microvolts or below
> ground at six corners and is the control's to every digit at three. The
> four always-failing corners did not run; the other 33 extracted legs have
> no fleet result, and item 7 stays `unmet`.

> **Seventh submit window (#454, 2026-12-26 to 2026-12-27).** The testbench
> and rails unchanged and **twenty-eight one-corner requests added**, for the
> corners whose `uic` class on the extracted leg is `sustained_release`, so
> that with the thirteen every corner but the four always-failing ones has a
> one-corner request on file: submitted from
> **`records/20261226-225259-231d6e00/`**. **The fleet admitted none of the
> 90 units**: 12 attempts over three requests between 22:53 and 00:19 UTC,
> 11 refused `batch_no_capacity` after six tries each and one ended by the run.
> A read-only `status` read, taken six times from 23:56, shows four recurring
> `armed` `request-` holds, 128 vCPU, job states `done`, `failed` and twice
> `unknown`, the oldest written on 2026-12-25 02:06 UTC, three of them those of
> 2AMLogic/2am#10366 (open, operator-held) and a fourth not in its table. The
> reads do not attribute all the in-flight vCPU of earlier refusals. While the
> four are held the budget is full
> at 96 vCPU running, and the inventory read 96 or 112 vCPU in use in 65 of
> 84 reads while the fleet listed nineteen other clients' sim jobs for the
> first time. No leg has a new fleet result; the sixth window's reading
> stands, and item 7 stays `unmet`.

## What is here

| file | what |
|---|---|
| `temp_por_top.pex.spice` | the raw `klt pex` extraction of `../temp_por_top.gds` (153 devices, 71 nets, 566 R + 210 C parasitic cards), verbatim |
| `klt-pex.report.json` | the `klt pex` report -- **status `error`**: both schematic legs `pass`, both extracted legs `error` (`ngspice_fatal`, `analysis_started: false`), 3/3 delta rows `error` |
| `pextb/` | the two `klt sim` testbench requests + netlists (the spec suite, below) |
| `release_stability.py` | classifies every leg of a `klt pex` or `klt sim` ramp report as `sustained_release`, `reasserted`, `no_release`, `incomplete`, `released_unsettled` or `inconsistent` from the ramp request's rows (#748); `--selftest` runs synthetic reports, `--check` byte-compares a committed table |
| `reltol/` | the live `reltol=1e-4` submit-window harness (#845): `compare_reltol.py` and `compare_partial.py`, one copy pointed at a record with `--record` instead of copied into every window's record, and under `reltol/fleet/` the fleet helpers that drive a window and place its results, taking the scratch directory, the record and the client pin as parameters instead of carrying a window's values; `--selftest`, `--exercise-on-control`, `test_reltol_harness.py` and `test_fleet_helpers.py` run in CI, and the sixth window's tables are re-derived from it. See [`reltol/README.md`](reltol/README.md) |
| `records/` | append-only re-runs, where **append-only means new paths only**: a committed file here is never edited, not even by an end-of-file append (see "Correcting a record" below); `records/20261124-092216-9307a231/` is the post-#501 fix record (pilot `pass` + the 5x3x3 fleet grid); `records/20261126-122246-6640c3df/` is the 45-corner ramp grid re-run with the per-rail release thresholds; `records/20261221-193604-4565da46/` is the release-stability companion rows' own check (#748: archived cold control, nominal pilot, synthetic traces); `records/20261223-132003-c70cdfd1/` is the grid on the `hvi`-marked top with the companion rows (#454: por-Iq 45 of 45, ramp 72 of 90, no `ss` abort); `records/20261223-155806-3f830e76/` is the same three ramp requests with a fixed `.nodeset` on the fleet (#454: 9 of the 14 failing extracted legs recover, 10 others regress, schematic leg unchanged); `records/20261223-203840-fcec3c14/` is the same three with `uic`, every node discharged (#454: all 90 legs complete, 28 extracted corners release and hold, 6 re-assert, 11 never release); `records/20261224-011435-61569929/` is the same three with `reltol=1e-4` on the `.options` line (#454: inputs and one-corner pre-flight only; the fleet refused the grid with `batch_no_capacity` and one unit of 90 ran); `records/20261224-072800-b2f711a8/` is the same three and four one-corner requests, second submit window (#454: the fleet again refused every launch and none of 90 ran, 40 of 49 refusals counting 0 vCPU already running; the admission ledger is the blocker, 2AMLogic/2am#10172); `records/20261226-022900-eb1de212/` is the same inputs, third submit window (#454: the fleet admitted 7 of 90 units; six schematic legs release and hold within 0.3 % of the `uic` control while PTAT at 30 ms moves by volts at four, and the extracted leg of `sf/3.630V/-40C` goes from `reasserted` to `sustained_release` with PTAT inside ground and the rail; the other 44 extracted legs are unmeasured; its refusals cite 2AMLogic/2am#10251 and 2AMLogic/2am#10327, both closed as of 2026-12-26 05:38 UTC with no launch tried since); `records/20261226-085533-bdb01a69/` is the same inputs, fourth submit window, with the three always-failing corners the third window did not reach run as one-corner requests (#454: the fleet admitted 7 of 90 units; extracted `sf/3.630V/125C` goes from `no_release` to `sustained_release`, extracted `sf/2.970V/-40C` and `fs/3.300V/-40C` stay `no_release` with RESETn under 20 mV from 1 ms to 30 ms, and the four schematic legs release and hold within 0.33 % while PTAT at 30 ms moves by more than 1 V at all four; the runs also differ from the control in worker CPU and, at the cold corners, thread pin; the other 41 extracted legs have no fleet result, and one of them, `tt/3.300V/27C`, has a local pre-flight measurement at this tolerance, release at 2.80445 ms); `records/20261226-172738-cd024157/` is the same testbench and rails with thirteen one-corner requests for the `uic`-failing corners that had no result at this tolerance, fifth submit window (#454: the fleet admitted 4 of 90 units, all schematic legs, which release and hold within 0.34 % of the `uic` control while PTAT at 30 ms moves at all four and a unit takes 245 s to 1069 s; no extracted leg ran, and the fourth window's reading of the four always-failing corners stands); `records/20261226-195408-8c162f5e/` is the same seventeen inputs, sixth submit window, the rails first and then the one-corner requests in two rounds of two-client chains (#454: the fleet admitted 18 of 90 units between 19:55 and 21:38 UTC, 8 of them extracted legs; extracted `tt/3.630V/-40C`, `tt/3.630V/125C`, `sf/3.630V/27C` and `ff/3.300V/27C` were observed to go to `sustained_release` (at the last two the worker CPU changed as well) with RESETn 2.96 V to 3.32 V and PTAT +1.13 V to +2.02 V at 30 ms where the control reads both at ground, `ss/2.970V/-40C` and `ff/3.630V/-40C` go from `no_release` to `reasserted`, and `sf/3.300V/-40C` and `ff/2.970V/-40C` stay `no_release`, the latter with PTAT at 30 ms +11.04 V on a 2.97 V rail; so 12 of the 45 extracted corners have a fleet result at this tolerance, 6 recover, 2 re-assert and 4 do not; the ten schematic units release and hold within 0.34 %, five as exact fleet repeats of earlier windows' units across a change of worker CPU, while PTAT at 30 ms falls to microvolts or below ground at six corners and is the control's to every digit at three; the four always-failing corners did not run, and the other 33 extracted legs have no fleet result); `records/20261226-225259-231d6e00/` is the same testbench and rails with forty-one one-corner requests, twenty-eight of them new for the corners whose `uic` class is `sustained_release`, seventh submit window (#454: the fleet admitted 0 of 90 units, 12 attempts, 11 refused `batch_no_capacity` and one ended by the run; read-only ledger reads from 23:56 show four recurring armed `request-` holds, 128 vCPU, job states `done`, `failed` and twice `unknown`, three of them in 2AMLogic/2am#10366; no new fleet result, and no corner now depends on a rail being admitted whole) |

### Correcting a record

Once committed, nothing under `records/` may be modified, deleted or moved:
`.github/scripts/check_records_append_only.py` fails the PR on any change to
an existing path under `layout/*/pex/records/` that is not an addition, and
an end-of-file append to a record's `README.md` is a modification, not an
addition. "Append-only" means that evidence is **added as new paths**: a
re-run as a new run directory, and a correction to a record as a **new
sibling file** in that record's own directory, named `CORRECTION-<issue>.md`
for the issue that found the error. The correction carries its date and
states that the original is unedited; the original stays byte-for-byte as
committed, and the two files are read together. A record's `README.md` cannot
point at its correction, so when reading a record, check its directory for a
`CORRECTION-*.md` sibling.

## The spec suite (whole-block testbenches, per #454 step 3)

Both requests re-use the existing whole-block campaigns' stimulus exactly:
physical 0 V start, `V(VDD) = min(vf, rate*t)` at rate 10000 V/s (the
`sim/iq-top` rate), held to tstop 30 ms, `.options method=gear trtol=50`,
`set ng_nomodcheck` carried in the netlist (the fleet runner ignores
`options.ngspice_init`). Measurements reference **top-level nodes only**
(VDD, RESETn, i(BVDD)) because the extracted leg is flat -- DUT-internal nets
(POR_RAW, IBIAS, ...) do not exist there.

- `request-ramp.json` / `tb-ramp.spice` -- the supply-ramp **release
  measurement** (`sim/supply-ramp-top`): first rising V_IH = 0.8*vf crossing
  of RESETn (the campaign's release definition; 3.30 V -> 2.64 V literal).
  The bench adds no threshold element to the circuit. For other rails the
  threshold is a literal per rail (2.97 V -> 2.376 V, 3.63 V -> 2.904 V), so
  the 45-corner grid is split into one request per rail.
  Rows: `t_release_v_ih`, `vdd_at_release`.
  [Per-rail requests, nominal pilot and rail checks](records/20261126-073411-84645d06/README.md)
  [45-corner fleet run with the per-rail thresholds, compared with the 2.64 V baseline](records/20261126-122246-6640c3df/README.md)
  **Release-stability companion rows (#748).** The request also carries four
  `optional` rows, so a value that does not exist is data and not a corner
  error: `t_first_fall_v_il` and `t_last_fall_v_il` (first and last falling
  V_IL = 0.2*vf crossing of RESETn), `t_last_rise_v_ih` (last rising V_IH
  crossing) and `v_resetn_at_30ms` (`FIND v(resetn) AT=0.03`). The window-end
  row is the completeness probe: ngspice reports `out of interval` for it when
  the transient stops before 30 ms, so a truncated trace cannot read as a
  sustained release. The first-crossing rows and the bench are unchanged, and
  no threshold element is added. Per rail the literals are

  | rail (V) | V_IH = 0.8 x rail (V) | V_IL = 0.2 x rail (V) |
  |---:|---:|---:|
  | 2.970 | 2.376 | 0.594 |
  | 3.300 | 2.640 | 0.66 |
  | 3.630 | 2.904 | 0.726 |

  `release_stability.py` turns the rows into one verdict per leg
  (`sustained_release`, `reasserted`, `no_release`, `incomplete`, plus
  `released_unsettled` for a release that ends between the thresholds without
  a V_IL fall); both legs are always reported. A re-assertion is reported on
  an incomplete trace too, since it was observed.
  [The rows on the archived cold control, the nominal pilot and synthetic traces](records/20261221-193604-4565da46/README.md)
- `request-iq-por.json` / `tb-iq-por.spice` -- **Iq** (`sim/iq-top`), in the
  `por-iq` state (RESETn forced low by a 0 V `VRST`, disabling `temp_core`):
  trailing-window mean of i(BVDD) over [25, 30] ms, the same window
  `sim/iq-top` grades. The por-iq state is the Iq spec row because the
  `sim/iq-top` record graded it `ok` at 45/45 corners, while the natural
  released state (iq-total) hits the known non-physical `temp_core` branch at
  17/45 points **including tt/27C/3.30V**
  (`sim/iq-top/records/20261009-191705-df85523.md`).

## Result (pilot: one tt / 27 C / 3.30 V point, local backend)

Per #454: one point first, to learn the run time before any grid. klt `0.9.2`
(`046ba74652fc`, the `layout/pdk.json` pin, via `uvx --from
"klayout-tools==0.9.2"`), `--pdk-root ~/.ciel` (open_pdks `f6eeac7dad08...`),
`--pins VDD,VSS,PTAT,CTAT,RESETn --rename-declared-pins --flatten-schematic`,
backend `local`, single corner. **No grid was run, locally or on the fleet.**

- Extraction: 1.8 s, `status: extracted`, 153 devices / 71 nets (the same
  counts `klt lvs` matched 153/153 and 71/71 for that stream, before the #473 re-render), `.SUBCKT temp_por_top VDD VSS
  PTAT CTAT RESETn` in the declared order, so the positional `XDUT` is wired
  correctly (the #3269 pin-order fix holds at the block level too).
- Schematic legs (both testbenches): `pass` within a 22 s total wall time for
  the whole run. Values: `t_release_v_ih` 2.71265 ms, `vdd_at_release`
  3.30000 V (censored by construction at this rate: the ramp ends at 0.33 ms
  and release is one-shot-delay-dominated, so VDD is already at its final
  value -- the campaign's r10000 records show the same), `iq_por_settled`
  -79.443 uA (i(BVDD) sign; = 79.443 uA supply current, inside the
  `sim/iq-top` por-iq table's 50.8..120.3 uA band).
- Extracted legs (both testbenches): `error` before any analysis started --
  see the blocker. The extracted-netlist **simulation** run time is therefore
  **unmeasured**; what the pilot establishes is that no grid is worth
  submitting until the repo-side net-label fix (#501) lands (every fleet point would reproduce the same
  load failure).

## Blocker: case-colliding net names (single cause, upstream)

The flat parasitic extraction keeps the composed sibling cells' internal nets
distinct (71 nets, LVS-matched) but names them from their layout labels, and
one leaf's labels are uppercase while a sibling's are lowercase. Nine net
pairs differ only by case (`N1/n1`, `N2/n2`, `NA/na`, `NB/nb`, `NBG/nbg`,
`NT/nt`, `NZ/nz`, `PB/pb`, `PG/pg`), which yields 53 case-colliding parasitic
card names. ngspice folds case, so the extracted netlist dies at load:

```
Error on line 1542 or its substitute:
  r.xdut.rn1_t0 xdut.n1__t0 xdut.n1 2337.15353461
device already exists, bail out
```

(first duplicate: `RN1_t0 ... N1` vs `Rn1_t0 ... n1`). Even with unique card
names, the two nets' nodes would fold to one node -- an electrical short --
so the netlist is unsimulatable as generated, in a way no `klt pex` flag at
0.9.2 avoids (`--tie-net` maps body nets; `--rename-declared-pins` covers only
the declared pin set; `--critical-net`/`--distributed-rc` keep net-derived
names). Filed as
[klayout-tools#7091](https://github.com/2AMLogic/klayout-tools/issues/7091)
(searched first: #5494 is multi-top, #5894 lumped net R, #4200 the closed
same-named-net *merge* -- none covers the case-collision of distinct nets).
Device-only extraction is unaffected (unique `$n` device names), which is why
`klt lvs` on the same stream passes.

## Disclosure (per #454 step 4)

- **`body_bias.status`: `biased`** -- 0 unbiased devices, 0 unbiased nets, 0
  unbiased PMOS body nets (verbatim in `klt-pex.report.json`).
- **`extraction.model`**: the same lumped-RC text as the `por_comparator` runs
  -- single lumped series R per net in a star over the net's device terminals,
  net-to-ground C from area/perimeter, vertical-overlap net-to-net C
  unconditionally, lateral same-layer coupling only for declared
  `--critical-net` pairs (none declared), quasi-static; no distributed RC, no
  fringe shielding, no inductance. Quoted verbatim in the report's
  `extraction.model`.
- **`model_mismatch`** (disclosed, not a grading blocker): the 61 n + 52 p
  5 V MOS extract as `sky130_fd_pr__{n,p}fet_01v8` against the design's
  `..._g5v0d10v5` -- the streams' missing `hvi` marker, whose re-render is
  tracked in [#467](https://github.com/2AMLogic/sky130-temp-por/issues/467)
  (klt release carrying klayout-tools#6185). Matched: `nfet_05v0_nvt` 1/1
  (XMASSIST), `pnp_05v5` 19/19, `res_xhigh_po` 12/12; `cap_mim_m3_1` counts
  8 extracted vs 5 reference cards (unit-vs-card counting of the MF=4 timer
  cap; both sides instantiate the same model).
- **Fleet**: nothing was submitted (nothing to dispatch -- see above), so
  there are no fleet job ids to record for this report. Once the net labels are
  case-consistent (#501) and the extracted leg loads, the 5x3x3 grid goes through the batch fleet with `--wait-for-capacity 600`
  (`klt pex` 0.9.2 speaks the fleet protocol: `--backend batch`,
  `--max-units-per-job`, `--submit-only`/`--attach`), never as a local grid.

## Reproduce

    uvx --from "klayout-tools==0.9.2" klt pex \
      layout/temp_por_top/temp_por_top.gds \
      layout/temp_por_top/pex/pextb/request-ramp.json \
      layout/temp_por_top/pex/pextb/request-iq-por.json \
      --deck sky130 --pdk sky130A --pdk-root ~/.ciel \
      --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn \
      --rename-declared-pins --flatten-schematic \
      -o layout/temp_por_top/pex/temp_por_top.pex.spice \
      --outdir <scratch> --backend local --format json \
      > layout/temp_por_top/pex/klt-pex.report.json

Exit code 4 (`status: error`) is the recorded outcome until the repo-side net-label fix (#501) lands; #7091 itself is closed upstream as a clean refusal, not a rename.
