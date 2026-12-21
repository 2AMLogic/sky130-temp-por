# Record 20261220-185503-4a72ee99-release-delay-diagnosis

- **Record ID**: 20261220-185503-4a72ee99-release-delay-diagnosis
- **Experiment**: `supply-ramp-top` -- release-delay excursion diagnosis (issue #710); compares predecessor record `20261010-015905-fbd6329` with successor record `20261220-033253-662609a0`
- **Claim**: Issue #710 -- NOT a spec claim and NOT a ratified ramp envelope (DR-003 Sec8). Diagnoses the single cross-record release-delay excursion of the as-drawn supply-ramp campaign: point fs / -40 C / 3.30 V / 500 kV/s, release_delay_s 0.003741605192464135 s in predecessor record 20261010-015905-fbd6329 (open_pdks c6d73a35, fleet klt 0.5.0 / ngspice 46) -> 0.004697676886760329 s in successor record 20261220-033253-662609a0 (open_pdks f6eeac7, fleet klt 0.10.0 / ngspice 47), cross-record ratio 1.2555244728176536 against the retained [0.8, 1.25] band. The point is re-run on the frozen as-drawn_r500000 deck (identical Git blob in both records' snapshots) as single-corner klt sim requests. Declared matrix: the cells cross the two open_pdks pins with the two ngspice majors. Executed in this record: 8 of 18 declared case(s) were submitted (8 on backend `batch`); 10 declared case(s) were NOT RUN; 1 of the declared pin/engine combination(s) executed: new/ng47 (8 case(s)); 1 of 4 reproduction cell(s) gave a measured release delay. Every executed cell is graded from its full-resolution waveform with ramp_checker.py under the archived analysis window, measurement cards and solver settings. The attribution (pdk_pin | runner_toolchain | unresolved) and the branch statement are assigned mechanically by run_release_delay_diagnosis.py under the rules below. The band is retained, no spec changes, and no other point is re-graded (#706 owns the other campaign gaps).
- **Corrects**: 20261220-173208-069aeb42-release-delay-diagnosis (its run provenance text; the measurements are unchanged)
- **Netlist provenance**: archived netlist snapshot `sim/supply-ramp-top/netlist-snapshots/20261220-033253-662609a0/as-drawn_r500000.spice` -- the frozen `as-drawn_r500000` deck both cited records submitted (identical Git blob `16cfef630f97ad46dc9b1af101f151ac056a6677` in both records' snapshots, verified against HEAD: True); base cases submit it byte-for-byte (sha256 `2e07a4acbf4710d3`), solver cases append only the disclosed `.options` card; the request is the archived `as-drawn_r500000.request.json` with the PVT axes narrowed to the one point (0 of 8 submitted requests pin `models.pdk_version`); decks and requests under `netlist-snapshots/20261220-155641-7ae96ecc-release-delay-diagnosis/`
- **Point**: fs_-40c_3.30v at 500000 V/s (analysis window, measurement cards and solver settings as archived)
- **PDK**: two pins declared: `new` = open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (the successor record's pin (sim/pdk.json)); `old` = open_pdks `c6d73a35f524070e85faff4a6a9eef49553ebc2b` (the predecessor record's pin (sim/pdk.json before #188)); sim/pdk.json resolves to `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches pin: True). Of the 8 submitted request(s), 0 pin `models.pdk_version` and 0 PDK root(s) were resolved at submit; the 8 fleet case(s) are graded on the worker's executed PDK stamp (`open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`), not on a client-resolved pin; the model-library hash is scoped per case (client = klt's observation on the submitting host, worker = `environment.remote.runner_models_lib_sha256`)
- **Engines**: `ng46` = ngspice-None (binary sha256 -, 0 build(s) observed in 0 case(s)); `ng47` = ngspice-47 (binary sha256 `b53a1e335ff2`, 1 build(s) observed in 8 case(s)); klt client `klt 0.10.9.dev15+ge557e470f9c1` for every case; backend per recorded case: 8 case(s) ran on backend `batch`; 8 fleet job id(s) recorded for the 8 fleet case(s): `klt-sim-21f1f221f8f3`, `klt-sim-318fea27a29a`, `klt-sim-4b7be84a1937`, `klt-sim-5d9c22ac94a3`, `klt-sim-69eae024ff7d`, `klt-sim-862309c975d5`, `klt-sim-883400666631`, `klt-sim-9d298dc2a663`; fleet cases are graded on the worker's own executed PDK stamp and simulator banner, not the client's resolved PDK; 10 declared case(s) NOT RUN
- **Repo state**: `4a72ee99` on `feature/issue-710` (clean working tree); run id `fleet710b`
- **Statistical convention**: N/A (diagnostic cases, not a distribution claim)
- **Status**: EXPLORATORY. No ratified ramp envelope exists (DR-003 Sec8); nothing here is a spec claim, the [0.8, 1.25] band is retained, no gf180 numeric limit is used, `spec/` and circuit geometry are untouched, and no other point is re-graded.

## The excursion, from the two committed records

| quantity | predecessor | successor | successor / predecessor |
|---|---:|---:|---:|
| `release_delay_s` (s, full precision; the graded quantity) | 0.003741605192464135 | 0.004697676886760329 | 1.2555244728176536 |
| `resetn.t_release_s` (s, reported separately) | 0.003775985752356215 | 0.004779394211654459 | 1.2657341751546909 |
| physical (ramp_checker) | False | False | - |
| settled supply current (A) | 0.003604 | 2.843e-05 | - |
| fleet engine | ngspice-46 | ngspice-47 | - |

Cross-record ratio 1.2555244728176536 against the retained band [0.8, 1.25]: BEYOND band. This is a same-point, two-record comparison; it is not the full/half-rate quasi-staticity ratio the band was defined for.

## Matrix (all declared cases, none dropped)

| case | role | pdk | engine | variant | outcome | klt | engine version | pdk version | runtime (s) |
|---|---|---|---|---|---|---|---|---|---:|
| reproduce__old__ng46__base | reproduce | old | ng46 | base | NOT RUN (fleet-only run: this host cannot supply this cell's PDK pin and/or engi | None | None | None | n/a |
| reproduce__new__ng46__base | reproduce | new | ng46 | base | NOT RUN (fleet-only run: this host cannot supply this cell's PDK pin and/or engi | None | None | None | n/a |
| reproduce__old__ng47__base | reproduce | old | ng47 | base | NOT RUN (fleet-only run: this host cannot supply this cell's PDK pin and/or engi | None | None | None | n/a |
| reproduce__new__ng47__base | reproduce | new | ng47 | base | FAIL | pass | 47 | worker: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 5.624 |
| repeat__old__ng46__base | repeat | old | ng46 | base | NOT RUN (fleet-only run: this host cannot supply this cell's PDK pin and/or engi | None | None | None | n/a |
| repeat__new__ng47__base | repeat | new | ng47 | base | FAIL | pass | 47 | worker: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 5.825 |
| solver__new__ng46__trtol7 | solver | new | ng46 | trtol7 | NOT RUN (fleet-only run: this host cannot supply this cell's PDK pin and/or engi | None | None | None | n/a |
| solver__new__ng46__reltol2e-4 | solver | new | ng46 | reltol2e-4 | NOT RUN (fleet-only run: this host cannot supply this cell's PDK pin and/or engi | None | None | None | n/a |
| solver__new__ng46__trap | solver | new | ng46 | trap | NOT RUN (fleet-only run: this host cannot supply this cell's PDK pin and/or engi | None | None | None | n/a |
| solver__new__ng46__tmax1u | solver | new | ng46 | tmax1u | NOT RUN (fleet-only run: this host cannot supply this cell's PDK pin and/or engi | None | None | None | n/a |
| solver__new__ng46__reltol1e-4 | solver | new | ng46 | reltol1e-4 | NOT RUN (fleet-only run: this host cannot supply this cell's PDK pin and/or engi | None | None | None | n/a |
| solver__new__ng46__reltol2e-4-tmax1u | solver | new | ng46 | reltol2e-4-tmax1u | NOT RUN (fleet-only run: this host cannot supply this cell's PDK pin and/or engi | None | None | None | n/a |
| solver__new__ng47__trtol7 | solver | new | ng47 | trtol7 | PASS | pass | 47 | worker: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 6.628 |
| solver__new__ng47__reltol2e-4 | solver | new | ng47 | reltol2e-4 | PASS | pass | 47 | worker: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 6.631 |
| solver__new__ng47__trap | solver | new | ng47 | trap | FAIL | pass | 47 | worker: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 23.97 |
| solver__new__ng47__tmax1u | solver | new | ng47 | tmax1u | PASS | pass | 47 | worker: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 11.48 |
| solver__new__ng47__reltol1e-4 | solver | new | ng47 | reltol1e-4 | FAIL | pass | 47 | worker: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 88.23 |
| solver__new__ng47__reltol2e-4-tmax1u | solver | new | ng47 | reltol2e-4-tmax1u | PASS | pass | 47 | worker: open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 11.93 |

Variants:

- `base`: The archived deck byte-for-byte (testbench `.options method=gear trtol=50`, tmax 5 us) and the archived request with only the PVT axes narrowed to the one point; nothing added. Reproduction control for both records.
- `reltol1e-4`: A trailing `.options method=gear trtol=50 reltol=1e-4`.
- `reltol2e-4`: A trailing `.options method=gear trtol=50 reltol=2e-4` (tighter relative tolerance; the #86 discriminator of the same name).
- `reltol2e-4-tmax1u`: `reltol2e-4` options combined with maximum time step 1 us.
- `tmax1u`: The archived deck unchanged; maximum time step 1 us in the request's analysis line (5x finer than the archived 5 us).
- `trap`: A trailing `.options method=trap trtol=7` (trapezoidal instead of gear integration).
- `trtol7`: A trailing `.options method=gear trtol=7` appended to the frozen deck (tighter local-truncation-error acceptance; the #86 discriminator of the same name).

## Per-case grading (full-resolution waveforms)

| case | physical | resolved | release_delay (ms) | RESETn release (ms) | POR_RAW V_MID rise (us) | vs predecessor | vs successor | settled isup (A) | violating nodes | engine binary sha256 | models_lib sha256 | netlist sha256 |
|---|---|---|---:|---:|---:|---:|---:|---:|---|---|---|---|
| reproduce__old__ng46__base | - | - | - | - | - | - | - | - | - | - | - | - |
| reproduce__new__ng46__base | - | - | - | - | - | - | - | - | - | - | - | - |
| reproduce__old__ng47__base | - | - | - | - | - | - | - | - | - | - | - | - |
| reproduce__new__ng47__base | NONPHYSICAL | yes | 4.697677 | 4.779394 | 81.57 | x1.255524 | x1.000000 | 2.843e-05 | v(ptat) | `b53a1e335ff2` | client `48de7c677e2c` / worker `48de7c677e2c` (match) | `2e07a4acbf47` |
| repeat__old__ng46__base | - | - | - | - | - | - | - | - | - | - | - | - |
| repeat__new__ng47__base | NONPHYSICAL | yes | 4.697677 | 4.779394 | 81.57 | x1.255524 | x1.000000 | 2.843e-05 | v(ptat) | `b53a1e335ff2` | client `48de7c677e2c` / worker `48de7c677e2c` (match) | `2e07a4acbf47` |
| solver__new__ng46__trtol7 | - | - | - | - | - | - | - | - | - | - | - | - |
| solver__new__ng46__reltol2e-4 | - | - | - | - | - | - | - | - | - | - | - | - |
| solver__new__ng46__trap | - | - | - | - | - | - | - | - | - | - | - | - |
| solver__new__ng46__tmax1u | - | - | - | - | - | - | - | - | - | - | - | - |
| solver__new__ng46__reltol1e-4 | - | - | - | - | - | - | - | - | - | - | - | - |
| solver__new__ng46__reltol2e-4-tmax1u | - | - | - | - | - | - | - | - | - | - | - | - |
| solver__new__ng47__trtol7 | ok | yes | 3.719436 | 3.743961 | 24.51 | x0.994075 | x0.791761 | 2.842e-05 | - | `b53a1e335ff2` | client `48de7c677e2c` / worker `48de7c677e2c` (match) | `4b8ea271457b` |
| solver__new__ng47__reltol2e-4 | ok | yes | 3.717209 | 3.742108 | 24.88 | x0.993480 | x0.791287 | 2.842e-05 | - | `b53a1e335ff2` | client `48de7c677e2c` / worker `48de7c677e2c` (match) | `37ab16813075` |
| solver__new__ng47__trap | NONPHYSICAL | yes | 3.711665 | 3.727440 | 15.45 | x0.991998 | x0.790107 | 0.00234 | v(ctat), v(xdut.xtemp.na), v(xdut.xtemp.nb) | `b53a1e335ff2` | client `48de7c677e2c` / worker `48de7c677e2c` (match) | `c6907168e580` |
| solver__new__ng47__tmax1u | ok | yes | 3.959916 | 4.002744 | 42.49 | x1.058347 | x0.842952 | 2.842e-05 | - | `b53a1e335ff2` | client `48de7c677e2c` / worker `48de7c677e2c` (match) | `2e07a4acbf47` |
| solver__new__ng47__reltol1e-4 | NONPHYSICAL | yes | 3.718030 | 3.741738 | 23.62 | x0.993699 | x0.791461 | -0.006125 | v(xdut.xtemp.nb) | `b53a1e335ff2` | client `48de7c677e2c` / worker `48de7c677e2c` (match) | `eb006853edd0` |
| solver__new__ng47__reltol2e-4-tmax1u | ok | yes | 3.719951 | 3.743780 | 23.79 | x0.994213 | x0.791870 | 2.842e-05 | - | `b53a1e335ff2` | client `48de7c677e2c` / worker `48de7c677e2c` (match) | `723e9c3603f2` |

## Reproduction of the two records (base variant, `release_delay_s`)

Agreement threshold: relative difference <= 1e-06.

| pdk | engine | release_delay (ms) | vs predecessor | vs successor | reproduces |
|---|---|---:|---:|---:|---|
| new | ng46 | - | - | - | not measured (NOT RUN) |
| new | ng47 | 4.697677 | x1.255524 | x1.000000 | successor |
| old | ng46 | - | - | - | not measured (NOT RUN) |
| old | ng47 | - | - | - | not measured (NOT RUN) |

**PDK-pin effect** (new pin over old pin, same engine):
- ngspice 46: - on release_delay_s (- relative difference); no graded waveform pair to compare
- ngspice 47: - on release_delay_s (- relative difference); no graded waveform pair to compare

**Engine effect** (ng47 over ng46, same pin):
- pin new: - on release_delay_s
- pin old: - on release_delay_s

## Repeat agreement (same inputs run twice)

- new / ng47: second run 4.697677 ms, x1.000000000 the first run (0% relative difference); waveforms BIT-IDENTICAL
- old / ng46: second run - ms, - the first run (- relative difference); waveforms not compared (no graded waveform pair)

## Solver sensitivity (new pin)

| variant | ng46 delay (ms) | ng46 physical | ng47 delay (ms) | ng47 physical | ng47 / ng46 |
|---|---:|---|---:|---|---:|
| base | no waveform | - | 4.69768 | NONPHYSICAL | - |
| reltol1e-4 | no waveform | - | 3.71803 | NONPHYSICAL | - |
| reltol2e-4 | no waveform | - | 3.71721 | ok | - |
| reltol2e-4-tmax1u | no waveform | - | 3.71995 | ok | - |
| tmax1u | no waveform | - | 3.95992 | ok | - |
| trap | no waveform | - | 3.71167 | NONPHYSICAL | - |
| trtol7 | no waveform | - | 3.71944 | ok | - |

## Attribution

### **unresolved**

reproduction cell(s) reproduce__old__ng46__base, reproduce__old__ng47__base, reproduce__new__ng46__base returned no graded release_delay_s (no waveform or no RESETn release), so the ng46/ng47 x old/new comparison is incomplete: the exact missing comparison is each named cell against both records

Rules (issue #710, applied mechanically by `run_release_delay_diagnosis.py`):

- `pdk_pin`: Under EACH engine the two PDK cells disagree beyond reproduce_rel_tol, AND each old-pin cell reproduces the predecessor within reproduce_rel_tol while each new-pin cell reproduces the successor: the excursion follows the pin.
- `runner_toolchain`: Under EACH engine the two PDK cells agree on release_delay_s within reproduce_rel_tol, AND each archived-base-setting ng46 reproduction cell (role `reproduce`, variant `base`) reproduces the predecessor record's release_delay_s within reproduce_rel_tol, AND each archived-base-setting ng47 reproduction cell reproduces the successor record's within reproduce_rel_tol (solver-variant and repeat cells are not part of this rule and keep their measured outcomes): the excursion follows the engine and the PDK pin contributes nothing at reproduction precision.
- `unresolved`: anything else; the record names the exact comparison that failed or is missing.

## Branch statement

**4 physical-branch run(s)**

- 4 physical+resolved single-release run(s) at the exact rate: ngspice 47 trtol7 3.7194 ms (solver), ngspice 47 reltol2e-4 3.7172 ms (solver), ngspice 47 tmax1u 3.9599 ms (solver), ngspice 47 reltol2e-4-tmax1u 3.7200 ms (solver); release_delay_s range 3.717-3.96 ms (spread 6.53%; per engine: ngspice 47 3.717-3.96 ms); the committed predecessor value is inside and the successor value OUTSIDE that range; against their mean 3.779 ms the predecessor value stands at x0.9901 and the successor value at x1.2431
- of the 8 released run(s) in this matrix, the successor record's value is reproduced (within 1e-06) by 2: ng47/base (reproduce), ng47/base (repeat); the predecessor record's by 0: 
- under ngspice 46: 0 of 7 graded, 7 ungraded (no waveform returned), 0 physical+resolved run(s)
- under ngspice 47: 7 of 7 graded, 4 physical+resolved run(s), release_delay_s spans 3.712-4.698 ms over the 7 released run(s) (max/min x1.2657)

## Context read off the two committed records (same PVT; not re-simulated here)

| rate (V/s) | predecessor delay (ms) | successor delay (ms) | successor / predecessor | predecessor physical | successor physical |
|---|---:|---:|---:|---|---|
| 1e+06 | 3.927198 | 3.927290 | x1.000023 | NONPHYSICAL | NONPHYSICAL |
| 500000 | 3.741605 | 4.697677 | x1.255524 | NONPHYSICAL | NONPHYSICAL |
| 100000 | 3.664078 | 3.663995 | x0.999977 | NONPHYSICAL | ok |

## Absent coverage (stated, not hidden)
- Only the one point (and its solver-setting neighbours) is simulated; this is a focused diagnosis of one cross-record excursion, not a re-run of the 360-point campaign, and it re-grades no other point (#706 owns the other campaign gaps).
- The predecessor's actual fleet binary (klt 0.5.0 composing for its own ngspice 46) cannot be reconstructed: the batch image enforces ngspice >= 47 and archives no older engine artifact. The nine local ng46 cells of the earlier record `20261220-134056-ad79c95a-release-delay-diagnosis` (binary SHA-256 `3c65786a...`) used a build from the upstream release tarball with the batch image's configure flags; a record that lists its ng46 cells as NOT RUN used no such build. The klt version is the host client's for every executed cell, so a klt 0.5.0-vs-0.10 deck-composition effect is excluded only insofar as executed ng46 cells reproduce the predecessor record exactly.
- The cross-record ratio compares the same point in two records; it is NOT the full/half-rate quasi-staticity ratio the [0.8, 1.25] band was defined for, which is reported by the campaign records themselves and is not recomputed here.
- The orthogonal ll/hh passive-skew axis and mismatch Monte Carlo are not exercised; no ratified ramp envelope exists (DR-003 Sec8).
- Solver variants change integration settings only; none changes the circuit, and none removes the temp_core startup nonphysical-branch behaviour of #86 by construction, so a 'no physical-branch run exists' outcome is possible and is reported as such.
- Adjacent-rate behaviour is read off the two committed records (not re-simulated) and is cited as context only.
- 10 declared case(s) were NOT RUN in this record (reproduce__old__ng46__base, reproduce__new__ng46__base, reproduce__old__ng47__base, repeat__old__ng46__base, solver__new__ng46__trtol7, solver__new__ng46__reltol2e-4, solver__new__ng46__trap, solver__new__ng46__tmax1u, solver__new__ng46__reltol1e-4, solver__new__ng46__reltol2e-4-tmax1u): the fleet cannot supply their PDK pin and/or engine, so every comparison that needs them (pin effect under an engine, engine effect under a pin) is not established here. Reproduction of the predecessor record and of the successor record rests on separate base cells: `reproduce__old__ng46__base` has no measurement; `reproduce__new__ng47__base` was measured.

## Correction

This record supersedes `20261220-173208-069aeb42-release-delay-diagnosis`. That record's JSON said `local` for `.tools.backend` and `.run_meta.backend` although its eight executed cases reported backend `batch`: the driver had copied the manifest's configured default into both. `.tools.backend` is now derived from the cases that returned a corner entry (the only evidence a case ran), and the configured default is kept apart as `.run_meta.backend_default`; a returned report with no corner establishes neither an execution nor a backend, in the JSON and in the Markdown, while its fleet job id stays as evidence that a report returned. Each archived case is also graded on the corner klt returned: exactly one corner whose process, temperature and supply equal the requested point, with the observed coordinates recorded in `corner_observed`; anything else excludes the case from reproduction and branch evidence. Each archived klt report (restored with `klt artifact get`) is accepted only if its sha256 equals the source record's artifact-manifest entry for that case and its fleet job id equals the recorded one. Every measurement, check and waveform comparison is carried over unchanged; nothing was re-simulated.

**Disclosure**: Before this matrix was declared, four exploratory single-point probes (the four reproduction cells) were run by hand under sim/build/ (git-ignored scratch, not recorded evidence) to learn that both open_pdks pins and both ngspice majors were reachable on this host. They showed the engine, not the pin, moving the delay; the solver and repeat roles were then added to this declared matrix to test the branch hypothesis, and every cell counted as executed here (8 of the 8 submitted case(s); the 10 listed NOT RUN are not counted) was run by the driver as this record's own evidence. The verdict rules were fixed before any declared cell ran.


## Links
- artifact_manifest: `manifests/artifacts/supply-ramp-top-20261220-155641-7ae96ecc-release-delay-diagnosis.manifest.json`
- artifact_summary: `manifests/artifacts/supply-ramp-top-20261220-155641-7ae96ecc-release-delay-diagnosis.summary.md`
- driver: `sim/supply-ramp-top/run_release_delay_diagnosis.py`
- frozen_deck: `sim/supply-ramp-top/netlist-snapshots/20261220-033253-662609a0/as-drawn_r500000.spice`
- frozen_request: `sim/supply-ramp-top/netlist-snapshots/20261220-033253-662609a0/as-drawn_r500000.request.json`
- json: `sim/supply-ramp-top/records/20261220-185503-4a72ee99-release-delay-diagnosis.json`
- manifest: `sim/supply-ramp-top/experiment.json`
- netlist_snapshots: `sim/supply-ramp-top/netlist-snapshots/20261220-155641-7ae96ecc-release-delay-diagnosis/`
- predecessor_record: `sim/supply-ramp-top/records/20261010-015905-fbd6329.md`
- record: `sim/supply-ramp-top/records/20261220-185503-4a72ee99-release-delay-diagnosis.md`
- successor_record: `sim/supply-ramp-top/records/20261220-033253-662609a0.md`
- **Timestamp / author**: 2026-12-20T18:55:03Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: 20261220-173208-069aeb42-release-delay-diagnosis

Written by `sim/supply-ramp-top/run_release_delay_diagnosis.py`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
