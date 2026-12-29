# Release-stability companion rows on the block PEX ramp harness -- issue #748 (2026-12-21)

**New appended evidence.** Nothing in
[`../20261124-092216-9307a231/`](../20261124-092216-9307a231/README.md),
[`../20261126-073411-84645d06/`](../20261126-073411-84645d06/README.md),
[`../20261126-122246-6640c3df/`](../20261126-122246-6640c3df/README.md), the
pilot or any earlier record is edited. This record checks the four companion
rows that [`pextb/request-ramp.json`](../../pextb/request-ramp.json) now carries
beside `t_release_v_ih` and `vdd_at_release`, on the archived cold control of
`diagnosis-454-2/`, the nominal pilot and synthetic traces. Every run is
single-point and local: one `ngspice -b` per leg through `klt sim` (the two
cold-control legs ran side by side, the rest one at a time); no grid, no fleet
job. Item 7 stays `unmet`; nothing here is graded.

**Result.** On the archived cold control the companion rows retain the
1.21387 ms first crossing of the archived run and report a re-assertion:
RESETn falls back through 0.66 V at **1.28516 ms**, 71 us after the release,
again at 16.1707 ms after a second rise, and ends at -0.114 mV. The same rows
read `sustained_release` on the cold corner's schematic leg and on both legs
of the nominal pilot, keep an intermediate re-assertion visible on a trace
that dips and finishes high, and read `incomplete` on a trace that stops
before 30 ms.

## What was added

The ramp request keeps its two rows (the #521 per-rail literal release
threshold, the first rising 0.8 x rail crossing) and gains four `optional`
rows, so a value that does not exist is data, not a corner error:

| row | card | what it carries |
|---|---|---|
| `t_first_fall_v_il` | `.meas tran t_first_fall_v_il WHEN v(resetn)=0.66 FALL=1` | first falling 0.2 x rail crossing of RESETn |
| `t_last_fall_v_il` | `.meas tran t_last_fall_v_il WHEN v(resetn)=0.66 FALL=LAST` | last falling 0.2 x rail crossing of RESETn |
| `t_last_rise_v_ih` | `.meas tran t_last_rise_v_ih WHEN v(resetn)=2.64 RISE=LAST` | last rising 0.8 x rail crossing of RESETn |
| `v_resetn_at_30ms` | `.meas tran v_resetn_at_30ms FIND v(resetn) AT=0.03` | RESETn at the end of the window; the completeness probe |

The literals shown are the 3.300 V rail's; per rail they are V_IL = 0.594 /
0.66 / 0.726 V beside the #521 V_IH = 2.376 / 2.64 / 2.904 V. `AT=0.03` is the
harness's own tstop and must move with it. The bench (`pextb/tb-ramp.spice`,
`sha256:f2ffcf4d...`) is unchanged: no threshold element, same stimulus, same
solver settings, same 30 ms window. The committed request hashes
`sha256:63b827d1...`.

[`../../release_stability.py`](../../release_stability.py) reads a `klt pex`
or `klt sim` report and classifies every leg of every corner from these rows:

- `reasserted` -- a release and a later fall through V_IL
  (`t_last_fall_v_il > t_release_v_ih`). Reported on an incomplete trace too:
  the fall was observed.
- `incomplete` -- no value for `v_resetn_at_30ms` (ngspice: `out of interval`
  when the transient stops before 30 ms), a solver abort, or a card that
  failed for a reason other than an unreached target. A release seen on such a
  trace is never called sustained.
- `no_release` -- complete window, no V_IH crossing.
- `sustained_release` -- complete window, a release, no V_IL fall after it,
  RESETn at 30 ms at or above V_IH.
- `released_unsettled` -- complete window, a release, no V_IL fall after it,
  RESETn at 30 ms below V_IH: neither re-asserted nor sustained.
- `inconsistent` -- the rows contradict each other.

`release-stability.tsv` is that classifier's output over every report
committed here (12 rows); CI re-derives it with `--check`.

## Where

| where | what |
|---|---|
| [`cold-control/`](cold-control/) | the archived cold control through the harness measurement cards: `tt` / 3.300 V / -40 C, `reltol=1e-4`, 30 ms, on the archived netlists of record `20261124-092216-9307a231` (extracted: `grid/temp_por_top.pex.spice`, `sha256:27086204...`; schematic: `grid/artifacts/schematic-dut.flat.spice`, `sha256:c2e8f53d...`) |
| [`nominal-pilot/`](nominal-pilot/) | one `klt pex` run of the committed request at `tt` / 3.300 V / 27 C, default tolerance, both legs: the positive control and the end-to-end check that the companion rows pass through `klt pex` |
| [`synthetic/`](synthetic/) | seven `klt sim` runs of the same six cards on one voltage source in place of the DUT, each with a known RESETn shape (no SPICE model, no PDK device) |
| [`release-stability.tsv`](release-stability.tsv) | the classifier's table over every report above |

`klt pex` has no input mode for an already-extracted netlist (it always
extracts the layout it is given), so the cold control could not go through it:
the current `temp_por_top.gds` is the post-#643 stream, not the one the
archived control simulated. The cold-control legs therefore run the way `klt
pex` runs its two legs: a copy of `tb-ramp.spice` whose one `.include` line is
re-pointed at the archived DUT (`tb-ramp.extracted.spice`,
`tb-ramp.schematic.spice`; they differ from `pextb/tb-ramp.spice` in that line
only, and from each other in nothing else), measured by `klt sim` with the
request's cards. The committed copies write `<repo>` for the absolute include
path; the generated `corner-*.cir` and the reports carry the run's own paths.

## Cold control (tt / 3.300 V / -40 C, `reltol=1e-4`)

Both legs: `klt sim --backend local`, ngspice-47p1 (`SPARSE 1.3`), open_pdks
`f6eeac7dad08...` from `~/.ciel`, `OMP_NUM_THREADS=1`, per-corner timeout
7200 s (the harness's 3000 s would not cover the extracted leg).

| leg | `t_release_v_ih` | `t_first_fall_v_il` | `t_last_fall_v_il` | `t_last_rise_v_ih` | `v_resetn_at_30ms` | data rows | wall | class |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| extracted | 1.21387 ms | 1.28516 ms | 16.1707 ms | 15.026 ms | -0.113973 mV | 2,247,983 | 86 min 23 s | `reasserted` (2 falls after the release, re-released, ends low) |
| schematic | 2.75573 ms | absent | absent | 2.75573 ms | 2.96976 V | 532,051 | 29 min 57 s | `sustained_release` |

- **The archived run is reproduced.** The extracted leg reports the same
  first crossing (archived `t_release_v_ih = 1.21387e-03`), the same RESETn at
  30 ms (archived `r_end = -1.13973e-04`) and the same number of transient
  rows (2,247,983) as
  [`diagnosis-454-2/runs/tt-n40-reltol-1e-4-30ms-run.txt`](../20261124-092216-9307a231/diagnosis-454-2/runs/tt-n40-reltol-1e-4-30ms-run.txt),
  so the companion rows were read on the archived trajectory and not on a new
  one. The archived log's 60,314 `Reference value` progress lines are absent
  from this run's log; they are printout, not data.
- **The re-assertion the archived samples implied is now timed.** The archived
  run knew RESETn was low at 10 ms and 20 ms and peaked at 3.05454 V at
  16.17 ms. With the companion rows: the first release lasts 71 us (rise
  through 2.64 V at 1.21387 ms, fall through 0.66 V at 1.28516 ms), RESETn
  rises through 2.64 V again at 15.026 ms, falls through 0.66 V at 16.1707 ms
  and stays low to 30 ms. The existing first-crossing row alone returns
  1.21387 ms for this trace, a value that reads like a release.
- **Positive control at the same corner and tolerance.** The schematic leg
  releases once at 2.75573 ms and holds 2.96976 V to 30 ms: no V_IL fall, one
  V_IH rise, `sustained_release`. The archived default-tolerance schematic
  control (`diagnosis-454-2/runs/sch-tt-run.txt`) gives 2.7574 ms and
  2.96978 V; its `reltol=1e-4` run stopped at 12.6 ms and is completed here.
- **A truncated window on the same deck reads `incomplete`.** A 100 us probe
  of the extracted deck (`request-cold-extracted-100us-probe.json`,
  [`report-cold-extracted-100us-probe.json`](cold-control/report-cold-extracted-100us-probe.json))
  gives every companion row no value, `v_resetn_at_30ms` included, and the
  classifier returns `incomplete`, not `no_release`.

Diagnostics on both legs are narration only: the extracted leg
`dc_homotopy_recovery` (the `1.47691e+236 ... b.xdut.x$153.brbody` gmin
stepping the archived log also shows); the schematic leg the same recovery and
a `singular_matrix` warning at `xdut.x.xtemp.xr2.t2`, the node the #521 grid
reports on its three `tt/-40C` corners.

## Nominal pilot (`klt pex`, tt / 3.300 V / 27 C, default tolerance)

`klt 0.10.10.dev246+gee6e74a21e78` (the host build, not the `layout/pdk.json`
pin `ae519b7923a1`), KLayout 0.30.14, ngspice-47p1, `--deck sky130 --pdk
sky130A --pdk-root ~/.ciel --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
--rename-declared-pins --flatten-schematic --backend local`, 33 s wall.
[`klt-pex.report.json`](nominal-pilot/klt-pex.report.json): `status: pass`,
6 of 6 delta rows `pass`.

| leg | `t_release_v_ih` | `vdd_at_release` | `t_first_fall_v_il` / `t_last_fall_v_il` | `t_last_rise_v_ih` | `v_resetn_at_30ms` | class |
|---|---:|---:|---|---:|---:|---|
| schematic | 2.70377 ms | 3.300 V | absent / absent | 2.70377 ms | 3.01385 V | `sustained_release` |
| extracted | 1.60312 ms | 3.300 V | absent / absent | 1.60312 ms | 3.09571 V | `sustained_release` |

- **The companion rows pass through `klt pex`.** The two fall rows are
  `absent` on both legs and their delta rows are `pass` with null values;
  the report-level status stays `pass`. The existing rows are untouched: the
  schematic leg reproduces the post-#501 pilot's 2.70377 ms.
- **The extracted leg is a new extraction, not the archived one.** It is
  the current stream (`sha256:576e195a...`, the post-#643 re-render) at this
  klt build: netlist `sha256:e5b145a0...`, 154 devices, 71 nets, 570 R + 211 C
  cards. Its 1.60312 ms is recorded as measured; it is not the archived
  pilot's 16.6871 ms (a different stream and klt build) and it is not graded.

## Synthetic traces (the same six cards, `klt sim`, one corner each)

| deck | RESETn shape | rows | class |
|---|---|---|---|
| `single-release` | rises at 1.0 ms, holds | release 0.98 ms, no fall, end 3.3 V | `sustained_release` |
| `dip-then-high` | rises 1.0 ms, falls 2.0 ms, rises 3.0 ms | release 0.98 ms, fall 1.98 ms, last rise 2.98 ms, end 3.3 V | `reasserted`, ends high, `rereleased` |
| `cold-shape` | the cold control's shape | release 1.21387 ms, falls 9.978 / 19.978 ms, last rise 16.16 ms, end 0 V | `reasserted`, 2 falls, ends low |
| `no-release` | stays at 50 mV | `t_release_v_ih` no value (`out of interval`), end 0.05 V | `no_release` |
| `runt-then-release` | 1.5 V runt at 0.5 ms, rises at 1.0 ms | release 0.98 ms, fall 0.556 ms (before it), end 3.3 V | `sustained_release` |
| `single-release`, window 2.5 ms | as above, trace ends high at 2.5 ms | release 0.98 ms, no window-end value | `incomplete` |
| `dip-then-high`, window 2.5 ms | as above, trace ends low at 2.5 ms | release 0.98 ms, fall 1.98 ms, no window-end value | `reasserted`, `complete` false |

The two short-window runs stand in for a truncated transient: the data stops
before 30 ms and `AT=0.03` finds nothing, which is the state an aborted or
timed-out transient leaves. A trace that releases and ends high before 30 ms
reads `incomplete`, never `sustained_release`; a re-assertion already on the
trace stays visible. The runt case shows why the verdict compares the fall
time with the release time instead of counting V_IL falls: a fall before the
release is not a re-assertion.

## What this establishes

1. The ramp harness now separates a sustained release from a release that the
   block takes back: on the archived cold control it returns the archived
   first crossing and the re-assertion beside it, per leg.
2. The four outcomes the next grid needs are distinguishable from the report
   alone, and a fifth (`released_unsettled`) and a refusal (`inconsistent`)
   are named rather than folded into a neighbour.
3. Nothing is claimed about the circuit. That the cold-control trajectory
   re-asserts is a property of the archived non-physical branch
   (`diagnosis-454-2/`); its cause is unchanged and open in #454.

## Disclosure

- For [`nominal-pilot/klt-pex.report.json`](nominal-pilot/klt-pex.report.json):
  **`body_bias.status`: `biased`** (0 unbiased devices, 0 unbiased nets, 0
  unbiased PMOS body nets); `extraction.model` is the report's lumped-RC text
  (net-to-ground area/perimeter capacitance, vertical-overlap coupling,
  lateral coupling only for declared `--critical-net` pairs, none declared,
  one lumped series resistance per net as a star over its terminals,
  quasi-static); `extraction.parasitic_integrity`: 0 open nets, 0 island
  components, 0 orphan nodes, 0 suspicious resistors, 0 short candidates, 0
  capacitance mismatches, and 39 nets flagged `poly_dominance` (gate-poly
  series resistance dominating the net's `rc_model`).
- **`model_mismatch`** (`model_set`, #467): the 5 V MOS still extract as
  `sky130_fd_pr__{n,p}fet_01v8` (61 + 53) against the design's
  `..._g5v0d10v5`; `cap_mim_m3_1` 8 extracted cards against 5 reference cards.
- The cold-control legs are the archived netlists as committed and carry the
  archived record's own disclosures; no extraction was made for them.
- `klt` warned at the pilot's extraction that two installs provide
  `sky130A` and that it read `~/.ciel`; the report records the PDK as
  `--pdk-root flag`, `open_pdks f6eeac7dad08...` ([`klt-stderr.txt`](nominal-pilot/klt-stderr.txt)).
- The cold-control legs ran under a host load average near 30; the wall times
  above are this host's, not a bound for the fleet. The 86 min of the
  extracted leg exceeds the ramp request's `timeout_s: 3000`, which the grid
  keeps because the grid runs at default tolerance.

## Reproduce

Cold control (from a checkout root, `<repo>` below; the committed requests
and testbench copies are the ones to copy to a scratch directory first):

```bash
scratch=$(mktemp -d); cp <repo>/layout/temp_por_top/pex/records/20261221-193604-4565da46/cold-control/{request-cold-*.json,tb-ramp.*.spice} "$scratch"/
cd "$scratch" && sed -i "s#<repo>#<repo absolute path>#" tb-ramp.*.spice
export OMP_NUM_THREADS=1 OMP_THREAD_LIMIT=1
for leg in schematic extracted; do
  klt sim "request-cold-$leg.json" --pdk-root "$HOME/.ciel" --backend local \
    -o "out-$leg" --format json > "report-cold-$leg.json"
done
```

Nominal pilot, from the repository root:

```bash
scratch=$(mktemp -d)
klt pex layout/temp_por_top/temp_por_top.gds layout/temp_por_top/pex/pextb/request-ramp.json \
  --deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel" \
  --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn \
  --rename-declared-pins --flatten-schematic --format json \
  --backend local -o "$scratch/pilot.pex.spice" --outdir "$scratch/pilot" > "$scratch/pilot.json"
```

Synthetic traces: `klt sim <request> --pdk-root "$HOME/.ciel" --backend local -o <dir> --format json`
for each `request-*.json` in `synthetic/`, run from that directory.

The classifier needs no SPICE and no PDK:

```bash
cd <repo>/layout/temp_por_top/pex/records/20261221-193604-4565da46
python3 -I ../../release_stability.py --selftest
python3 -I ../../release_stability.py schematic=cold-control/report-cold-schematic.json \
  extracted=cold-control/report-cold-extracted.json \
  extracted=cold-control/report-cold-extracted-100us-probe.json \
  nominal-pilot/klt-pex.report.json \
  synthetic=synthetic/report-cold-shape-30ms.json \
  synthetic=synthetic/report-dip-then-high-30ms.json \
  synthetic=synthetic/report-dip-then-high-trunc.json \
  synthetic=synthetic/report-no-release-30ms.json \
  synthetic=synthetic/report-runt-then-release-30ms.json \
  synthetic=synthetic/report-single-release-30ms.json \
  synthetic=synthetic/report-single-release-trunc.json \
  --check release-stability.tsv
```

## Scope

No DUT, stimulus, solver setting, window, tolerance or spec row was changed;
the existing ramp rows are byte-identical. No grid was submitted: #454 owns
the next fleet grid after #467, and this record supplies the rows it will
read. Whether the post-#467 extraction shows a release-then-re-assert
trajectory anywhere is unmeasured.
