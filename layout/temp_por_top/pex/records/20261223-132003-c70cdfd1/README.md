# Block PEX grid on the `hvi`-marked top -- issue #454 (2026-12-23)

**New appended evidence.** Nothing in
[`../20261124-092216-9307a231/`](../20261124-092216-9307a231/README.md),
[`../20261126-073411-84645d06/`](../20261126-073411-84645d06/README.md),
[`../20261126-122246-6640c3df/`](../20261126-122246-6640c3df/README.md),
[`../20261221-193604-4565da46/`](../20261221-193604-4565da46/README.md) or any
earlier record is edited. This record is the re-run of the block-level grid
on the stream #467 delivered (PR #777): every 5 V MOS now extracts as the
model the design uses, so the `01v8` substitution that #553 tied the `ss`
abort to is gone from the extraction. Same stimulus, same pins, same deck
options, same solver settings, same 30 ms window as the two earlier grids.
The ramp requests are the #521 per-rail thresholds plus the four #748
companion rows at each rail's own literals.

**Measured result.** The `ss` abort is gone and the por-Iq grid passes
45/45. The ramp grid does not pass: on the extracted leg RESETn never
reaches V_IH at 9 of 45 corners and falls back after releasing at 5 more.
Every extracted leg completes the 30 ms transient. Roadmap item 7 stays
`unmet`; the manifest is not changed.

| file | what |
|---|---|
| [`pilot/klt-pex.report.json`](pilot/klt-pex.report.json) | one `klt pex` run of the committed `pextb/` requests at tt / 3.300 V / 27 C, backend `local`, before the grid: `status: pass`, 7 of 7 delta rows |
| [`pextb-grid/`](pextb-grid/) | the fleet requests and testbenches: the three #521 per-rail ramp requests with the four companion rows added, and the baseline record's 45-corner por-Iq request, byte-identical. The testbench copies differ from `pextb/` in the depth of their one `.include` line only |
| [`grid-2p970/`](grid-2p970/klt-pex.report.json), [`grid-3p300/`](grid-3p300/klt-pex.report.json), [`grid-3p630/`](grid-3p630/klt-pex.report.json) | the fleet ramp reports, one per rail (15 corners x 6 rows): `status: error`, 80 / 85 / 68 rows pass and 10 / 5 / 22 error |
| [`grid-iq-por/klt-pex.report.json`](grid-iq-por/klt-pex.report.json) | the fleet por-Iq report (45 corners x 1 row): **`status: pass`**, 45 of 45 |
| [`grid/temp_por_top.pex.spice`](grid/temp_por_top.pex.spice) | the extraction all five runs produced (154 devices, 71 nets) |
| [`comparison/compare_grid.py`](comparison/compare_grid.py) | joins the new reports with the baseline grid and the #521 run; `--check` re-derives the three files below and byte-compares with the committed ones, `--selftest` runs synthetic reports |
| [`comparison/grid-comparison.tsv`](comparison/grid-comparison.tsv) | the 135 grid rows (45 corners x 3 measurements): baseline group, baseline, #521 and new statuses and values, the extracted leg's release class |
| [`comparison/release-stability.tsv`](comparison/release-stability.tsv) | `release_stability.py` over the three ramp reports: one class per corner and leg |
| [`comparison/summary.json`](comparison/summary.json) | the counts quoted below, and every fleet job |
| [`probe/`](probe/) | three single-corner local probes at the 3.630 V rail: the 3.630 V ramp request with three added `optional` rows (`v_resetn_max`, `v_ptat_at_30ms`, `v_ctat_at_30ms`), unseeded at two corners and with a `.nodeset` at one |

## Run

Layout `sha256:ca234a2c71...`, the post-#467 stream (`main` @ `c70cdfd1`). Client
klt `0.10.1.dev489+gae519b7923a1` (`ae519b7923a1`, the `layout/pdk.json`
pin, via `uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7"`),
KLayout 0.30.14, `--pdk-root ~/.ciel` (open_pdks `f6eeac7dad08...`), `--deck
sky130 --pdk sky130A --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
--rename-declared-pins --flatten-schematic`.

- **Pilot (local), 13:19 UTC.** 22 s wall for extract + 4 simulations. Same values as the grid's `tt/3.300V/27C` rows: `t_release_v_ih` 2.70377 ms schematic against 2.78302 ms extracted (+2.9 %), `iq_por_settled` -79.425 uA against -70.507 uA (+11.2 %). Before #467 the same request read 16.69 ms and -111.0 uA on the extracted leg.
- **Grid (fleet), submitted 13:21 to 13:39 UTC, collected 13:41 UTC.** Four `klt pex` calls, one per request, each `--backend batch --max-units-per-job 9 --wait-for-capacity 600 --submit-only`, then `klt pex --attach <pex-submit.json>` for each. 22 fleet jobs, 17 to 107 s each, on the fleet's `sim` image profile, Spot `m6i.4xlarge` or `c7i.4xlarge`, AMI `ami-001472b34c8e75632`, runner klt `0.10.0` (`runner_compatibility: match`), ngspice 47, PDK stamp `open_pdks f6eeac7...` (`match`). No capacity refusal was reported. `backend_failure` is null and `unfinished` is empty in all four reports.

| Request | Schematic-leg jobs | Extracted-leg jobs |
|---|---|---|
| [`request-ramp-2p970.json`](pextb-grid/request-ramp-2p970.json) | `klt-sim-3833f7ac767f`, `klt-sim-b1b06623b98a` | `klt-sim-1059d68c7870`, `klt-sim-0e35177b0e99` |
| [`request-ramp-3p300.json`](pextb-grid/request-ramp-3p300.json) | `klt-sim-3a8a80743dda`, `klt-sim-8cf9f6a78a22` | `klt-sim-a1109c6cac53`, `klt-sim-a6ee7000f1c8` |
| [`request-ramp-3p630.json`](pextb-grid/request-ramp-3p630.json) | `klt-sim-e6cee3d14b12`, `klt-sim-769060205a61` | `klt-sim-9c7823041237`, `klt-sim-03641b8e8130` |
| [`request-iq-por.json`](pextb-grid/request-iq-por.json) | `klt-sim-aee9403c731a`, `klt-sim-4cf067a4f0f9`, `klt-sim-2949f9a496aa`, `klt-sim-4892d89baec5`, `klt-sim-4cdcf1e816c7` | `klt-sim-697a88e916f6`, `klt-sim-95ea3ecc06fc`, `klt-sim-7b9602c50354`, `klt-sim-bac677d9977b`, `klt-sim-81a72f9fd563` |

Every schematic-leg job and every por-Iq job ended `done` (exit 0). Five
extracted-leg ramp jobs ended `failed` with exit 4, the verdict exit code for
units that errored; each one's `exit_reason` states it is neither a runner
crash nor the whole-job ceiling.

Checks on the four reports. `compare_grid.py` performs the first five and
exits 1, writing nothing, if any fails:

- `backend_failure` is null and `unfinished` is empty; every leg records fleet jobs with ids.
- Each ramp report holds one rail only, its 15 corners and 90 rows; the por-Iq report holds 45 corners and 45 rows. Across the four, the 135 (corner, measurement) pairs of the three grid measurements are unique and equal the baseline's key set, and each rail's 30 ramp pairs equal the #521 report's.
- Each report's `request_sha256` equals the sha256 of its committed request, and the request's cards carry the rail's own V_IH and V_IL literals.
- The four runs and the pilot extracted one netlist (`sha256:bd495bf5...`, the committed copy), and `provenance.input.content_hash` equals the sha256 of `../../../temp_por_top.gds`.
- No leg carries an error-severity abort diagnostic (`singular_matrix`, `timestep_too_small`, `nonconvergence`, `analysis_aborted`), and the MOS model counts of the two legs are equal with no `01v8` model present.

## Ramp grid: 72 of 90 rows pass, 9 corners never release

The two required rows per corner, `t_release_v_ih` and `vdd_at_release`, over 45 corners:

| Run | pass | error | Extracted legs with a value |
|---|---:|---:|---:|
| Baseline, 2.64 V literal (`20261124-092216-9307a231`) | 48 | 42 | 24 of 45 |
| Per-rail thresholds (`20261126-122246-6640c3df`) | 48 | 42 | 24 of 45 |
| **This run, `hvi`-marked top** | **72** | **18** | **36 of 45** |

Against the per-rail run, 19 corners recovered (38 rows), 7 regressed (14
rows) and 19 are unchanged. The schematic leg is unchanged: its 90 values are
identical to the per-rail run's (largest relative difference 0), as expected
from the same flattened netlist (`sha256:c2e8f53d...`).

The extracted leg, per corner, classified by `release_stability.py` from the
companion rows:

| Class | Corners | Count |
|---|---|---:|
| `sustained_release` | releases once and holds V_IH to 30 ms | 31 |
| `reasserted` | releases, then falls through V_IL | 5: `sf/2.970V/-40C`, `sf/2.970V/27C`, `sf/3.300V/27C`, `ss/3.630V/27C`, `ff/3.630V/27C` |
| `no_release` | never reaches V_IH; ends low | 9: `ss/2.970V/-40C`, `ff/2.970V/27C`, `fs/3.300V/-40C`, `tt/3.630V/-40C`, `tt/3.630V/125C`, `sf/3.630V/-40C`, `sf/3.630V/27C`, `sf/3.630V/125C`, `fs/3.630V/125C` |

- **All 45 extracted legs are complete transients.** `v_resetn_at_30ms` has a value on every leg of every corner, and no leg carries an abort diagnostic. A missing crossing here is a completed 30 ms run in which RESETn stayed low, not an aborted one.
- **The 9 `no_release` rows error on both required rows** (18 rows). RESETn ends between -9.7 mV and +12.4 mV on those legs.
- **The 5 `reasserted` corners pass both required rows**, because the first rising crossing exists, and error on the two fall rows (10 rows): the extracted leg has a V_IL fall the schematic leg does not. At `sf/2.970V/-40C`, `sf/2.970V/27C` and `sf/3.300V/27C` the first release lasts 0.55 ms, 0.81 ms and 2.9 ms; RESETn rises through V_IH again at 14.646, 17.276 and 17.482 ms and falls for the last time 59 us, 2.1 us and 2.1 us after that; the first two end low, the third at 2.03 V. At `ss/3.630V/27C` and `ff/3.630V/27C` there is one release and one fall, 2.2 us and 1.68 ms after it, and no second rise. The other 20 error rows are the `t_last_rise_v_ih` row of the 9 `no_release` corners and the 10 fall rows.
- **Where the release holds, it is close to the schematic.** At 30 of the 31 `sustained_release` corners the extracted release is 1.7 % to 4.1 % later than the schematic one. The exception is `ff/3.630V/-40C`: 10.420 ms against 2.807 ms (+271 %), held to 30 ms.
- **The three `tt/.../-40C` corners are `sustained_release` on both legs.** The release-then-re-assert trajectory `diagnosis-454-2/` recorded at `tt/3.300V/-40C` on the `01v8` extraction does not occur on this one; the corner releases at 2.8375 ms.

By baseline group:

- **Group A, 24 rows at 12 corners that had no 2.64 V crossing: 22 pass.** 11 corners recovered: 10 release and hold, `sf/2.970V/-40C` releases and re-asserts. `sf/3.630V/27C` still does not release.
- **Group B, 18 rows at the nine `ss` corners: 16 pass, and all nine por-Iq rows pass.** Eight `ss` corners release on the extracted leg (seven hold; `ss/3.630V/27C` releases 51 % late at 4.6759 ms and falls back 2.2 us later). The ninth, `ss/2.970V/-40C`, is a completed transient with no release. No `ss` leg aborts, and none carries `singular_matrix` at error severity. The prediction of `diagnosis-454-4/` and `diagnosis-454-5/` holds at all nine `ss` corners: the abort was the `01v8` model on one device, and removing it leaves no abort behind. At `ss/3.300V/27C` the extracted release is 2.9528 ms, beside the 2.95411 ms that `diagnosis-454-5/` measured on the old netlist with its 114 model names rewritten by hand.
- **Seven corners that released on the `01v8` extraction do not release now:** `ff/2.970V/27C`, `fs/3.300V/-40C`, `tt/3.630V/-40C`, `tt/3.630V/125C`, `sf/3.630V/-40C`, `sf/3.630V/125C`, `fs/3.630V/125C`. Three more corners that released there release and fall back now (`sf/2.970V/27C`, `sf/3.300V/27C`, `ff/3.630V/27C`). Those earlier crossings were measured on the `01v8` models, which the design does not use, and are not a reference for this netlist.

Diagnostics on the extracted legs are narration only: `measurement` x18
(the two required cards at the 9 `no_release` corners),
`measurement_absent` x89 and `dc_homotopy_recovery` x15. On the schematic
legs, `measurement_absent` x90, `dc_homotopy_recovery` x12 and the
`singular_matrix` warning at `xdut.x.xtemp.xr2.t2` on the three `tt/-40C`
corners, which both earlier runs also show.

## Probes at the 3.630 V rail

Three single-corner local runs of the 3.630 V ramp request with three added
`optional` rows, 8 to 15 s wall. The two unseeded runs reproduce their grid
rows to all digits (`v_resetn_at_30ms` -1.89959 mV; `t_release_v_ih`
3.02467 ms).

| Corner | Leg | `t_release_v_ih` | `v_resetn_max`, 1 to 30 ms | `v_ptat_at_30ms` | `v_ctat_at_30ms` |
|---|---|---:|---:|---:|---:|
| `tt/3.630V/125C` (`no_release`) | schematic | 2.98181 ms | 3.366 V | 1.87649 V | 0.46613 V |
| | extracted | no value | **11.7 mV** | **-3.17699 V** | **24.0 mV** |
| `tt/3.630V/27C` (`sustained_release`) | schematic | 2.94380 ms | 3.315 V | -2.02427 V | 0.65826 V |
| | extracted | 3.02467 ms | 3.254 V | 0.37355 V | 0.62380 V |
| `tt/3.630V/125C`, `.nodeset` on `ptat` and `ctat` | schematic | 2.98599 ms | 3.366 V | -1.91056 V | 13.3 mV |
| | extracted | **5.91841 ms** | **3.325 V** | -3.22908 V | 0.46662 V |

Reports: [`probe/klt-pex.report.json`](probe/klt-pex.report.json),
[`probe/klt-pex.control-tt-3p630-27c.report.json`](probe/klt-pex.control-tt-3p630-27c.report.json)
and [`probe/klt-pex.nodeset-tt-3p630-125c.report.json`](probe/klt-pex.nodeset-tt-3p630-125c.report.json).

- **At the no-release corner the extracted leg ends on the negative-PTAT branch.** PTAT sits 3.18 V below ground on a 3.63 V rail and CTAT at 24 mV; RESETn peaks at 11.7 mV. That is the non-physical `temp_core` branch the earlier records name, on this netlist.
- **The branch is not what keeps RESETn low by itself.** At `tt/3.630V/27C` the schematic leg sits on the same branch (PTAT -2.02 V, the value `diagnosis-454-5/` reports for the schematic at `ss`) and releases, while its extracted leg is off it (PTAT +0.374 V) and releases too. Which leg lands on the branch depends on the corner.
- **A nominal-process corner fails.** `tt` at 3.630 V and -40 C or 125 C does not release on the extracted leg and does at 27 C.
- **A `.nodeset` makes the same extracted netlist release and hold.** With `.nodeset v(ptat)=1.87649 v(ctat)=0.46613` in the testbench, the schematic leg's unseeded values at this corner ([`probe/tb-ramp.nodeset.spice`](probe/tb-ramp.nodeset.spice) differs from `tb-ramp.spice` in that one line), the extracted leg releases at 5.91841 ms, 98 % later than its schematic leg, and holds 3.325 V to 30 ms: `sustained_release`, 10 of 10 rows. Its PTAT still reads -3.23 V at 30 ms. The nodeset moves the schematic leg onto the negative-PTAT branch (PTAT -1.91 V, CTAT 13.3 mV), which still releases at 2.986 ms.

## Por-Iq grid: 45 of 45

| Run | pass | error |
|---|---:|---:|
| Baseline | 36 | 9 (the `ss` aborts) |
| **This run** | **45** | **0** |

The extracted leg reads -46.6 uA to -103.4 uA at every corner. At 39 corners
the two legs agree within 8.2 % to 14.0 %, the extracted current the smaller
in magnitude. At the other six, `ss/-40C` and `sf/-40C` on each rail, the
**schematic** leg reads -6.0 mA or +10.5 mA, the same values as in the
baseline, so those six deltas (98.5 % to 100.9 %) say nothing about
parasitics. In the baseline three `ff/-40C` extracted legs also read a
positive current (+0.43 to +1.03 mA); on this netlist they read -67 to -103
uA.

A delta row's `pass` means that both legs produced a value. The requests
declare no tolerance, and the report passes the +271 % release above; `pass`
is not a spec grade.

## What this establishes

1. **The `ss` abort is closed at every `ss` corner by the `hvi` marker.** Measured here at nine corners, inferred before at eight. What #553 predicted is what the grid shows: no abort, and a release or a completed transient without one.
2. **Item 7 is still unmet, for a different reason than before.** Before #467 the grid had 42 ramp errors, of which 18 were aborts and 24 missing crossings. It now has 18, all missing crossings on complete transients, at 9 corners; and 5 corners release and fall back.
3. **The missing crossings are not a property of the old models.** Seven of the nine corners released on the `01v8` extraction.
4. **Where the block starts, parasitics move the release by 2 % to 4 %.** No bound is proposed.
5. **At `tt/3.630V/125C` the missing release depends on the operating point the solver reaches, not on the parasitics alone.** The same extracted netlist, given a starting guess, releases and holds. A negative PTAT at 30 ms does not by itself stop the release: both legs release with one under the nodeset.

## Next discriminating measurement

At `tt/3.630V/125C` the nodeset probe answers the question for one corner: the
missing release depends on where the solver starts. Three things stay open,
each one comparison away:

- **The other 12 corners.** The same `.nodeset` probe, one corner at a time,
  at the eight remaining `no_release` corners and the five `reasserted` ones.
  A release-and-hold under the nodeset at each would make the whole group a
  solver-branch property of this netlist. A corner that still does not
  release would be the first parasitic-driven startup failure, and a design
  finding for #454 to record.
- **The physical start-up state.** A `.nodeset` is a solver aid, not a state
  the silicon has. Which operating point the block physically starts from is
  a question for the spec and the startup check (DR-003), not for the
  extractor; `diagnosis-454-2/` found the same dependence on the `01v8`
  extraction.
- **The release time under seeding.** 5.918 ms is 98 % after the schematic
  leg at this corner, against 2 % to 4 % where the unseeded block starts. A
  run at `reltol=1e-4` with the nodeset would show whether that shift is a
  tolerance artefact of the seeded trajectory, the way the cold control's
  was.

## Disclosure

- **`body_bias.status`: `biased`** in all five reports: 0 unbiased devices, 0 unbiased nets, 0 unbiased PMOS body nets.
- **`extraction.model`**, the report's lumped-RC text: net-to-ground capacitance from each net's own area and perimeter plus net-to-net capacitance for vertical-overlap coupling; lateral coupling only for a pair naming a declared `--critical-net` (none declared), and no fringe shielding; one lumped series resistance per net as a star over its terminals; quasi-static. `extraction.parasitic_integrity`: 0 open nets, 0 island components, 0 orphan nodes, 0 suspicious resistors, 0 short candidates, 0 capacitance mismatches over 71 nets.
- **`model_mismatch` is `count_only`:** both legs instantiate `sky130_fd_pr__nfet_g5v0d10v5` x61, `..._pfet_g5v0d10v5` x53 and `..._nfet_05v0_nvt` x1; no `01v8` model on either side. The one count difference is `cap_mim_m3_1`, 5 reference cards against 8 extracted cards, the unit-versus-card counting of the timer capacitor that both earlier records disclose.
- **Client against pin.** The client is the pinned build; its stderr warns that the engine it resolved, KLayout 0.30.14, is not the 0.30.13 the build was tested against ([`pilot/klt-stderr.txt`](pilot/klt-stderr.txt)). The comparator's #467 run used the same pair.
- **Fleet against client.** The fleet ran runner klt `0.10.0` on `ami-001472b34c8e75632` with an ngspice 47 built on 2026-12-07. The two earlier grids ran runner `0.9.0` on `ami-09c14f55df4958cbd` with the 2026-11-13 build. The schematic leg's 90 identical ramp values across the per-rail run and this one show that the image change moved nothing measurable on that leg.

## Not committed

The per-corner decks and `ngspice.log` files, the batch receipts and the four grid runs' extraction copies stayed in the run's scratch directory. The repo keeps raw run bytes out of git, and the four copies are byte-identical to the committed one.

## Reproduce

From the repository root, with the pinned build and `~/.ciel`:

```bash
export OMP_THREAD_LIMIT=1 OMP_NUM_THREADS=1
klt() { uvx --from "git+https://github.com/2AMLogic/klayout-tools@ae519b7923a1cc057b5c33f9d14245788527a7a7" klt "$@"; }
record=layout/temp_por_top/pex/records/20261223-132003-c70cdfd1
scratch=$(mktemp -d)
common=(--deck sky130 --pdk sky130A --pdk-root "$HOME/.ciel"
        --top temp_por_top --pins VDD,VSS,PTAT,CTAT,RESETn
        --rename-declared-pins --flatten-schematic --format json)

# pilot (both legs, both testbenches)
klt pex layout/temp_por_top/temp_por_top.gds \
  layout/temp_por_top/pex/pextb/request-ramp.json \
  layout/temp_por_top/pex/pextb/request-iq-por.json "${common[@]}" \
  --backend local -o "$scratch/pilot.pex.spice" --outdir "$scratch/pilot" \
  > "$scratch/pilot.json"

# the grid: submit each request, then collect it
for name in ramp-2p970 ramp-3p300 ramp-3p630 iq-por; do
  klt pex layout/temp_por_top/temp_por_top.gds "$record/pextb-grid/request-$name.json" "${common[@]}" \
    --backend batch --max-units-per-job 9 --wait-for-capacity 600 --submit-only \
    -o "$scratch/$name.pex.spice" --outdir "$scratch/$name" --envelope-out "$scratch/$name.submit.json"
done
for name in ramp-2p970 ramp-3p300 ramp-3p630 iq-por; do
  klt pex --attach "$scratch/$name/pex-submit.json" --format json > "$scratch/$name.json"
done

# the three probes
for probe in probe-tt-3p630-125c probe-tt-3p630-27c probe-tt-3p630-125c-nodeset; do
  klt pex layout/temp_por_top/temp_por_top.gds "$record/probe/request-$probe.json" "${common[@]}" \
    --backend local -o "$scratch/$probe.pex.spice" --outdir "$scratch/$probe" > "$scratch/$probe.json"
done
```

The comparison needs no fleet access and no SPICE:

```bash
cd layout/temp_por_top/pex/records/20261223-132003-c70cdfd1
python3 -I comparison/compare_grid.py --selftest
python3 -I comparison/compare_grid.py --check    # re-derive and byte-compare
```

The classifier table can also be re-derived directly, from this directory;
it is the same bytes as `comparison/release-stability.tsv`:

```bash
python3 -I ../../release_stability.py --check comparison/release-stability.tsv \
  grid-2p970/klt-pex.report.json grid-3p300/klt-pex.report.json grid-3p630/klt-pex.report.json
```

## Scope

No DUT, stimulus, solver setting, window, tolerance, spec row or manifest
entry was changed. No grid ran locally: the fleet ran the 22 grid jobs, and
the three probes and the pilot are single corners. Nothing here is graded, and
roadmap item 7 stays `unmet` until a passing block-level report is cited.
