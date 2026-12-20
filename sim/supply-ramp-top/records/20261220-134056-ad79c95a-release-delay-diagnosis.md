# Record 20261220-134056-ad79c95a-release-delay-diagnosis

- **Record ID**: 20261220-134056-ad79c95a-release-delay-diagnosis
- **Experiment**: `supply-ramp-top` -- release-delay excursion diagnosis (issue #710); compares predecessor record `20261010-015905-fbd6329` with successor record `20261220-033253-662609a0`
- **Claim**: Issue #710 -- NOT a spec claim and NOT a ratified ramp envelope (DR-003 Sec8). Diagnoses the single cross-record release-delay excursion of the as-drawn supply-ramp campaign: point fs / -40 C / 3.30 V / 500 kV/s, release_delay_s 0.003741605192464135 s in predecessor record 20261010-015905-fbd6329 (open_pdks c6d73a35, fleet klt 0.5.0 / ngspice 46) -> 0.004697676886760329 s in successor record 20261220-033253-662609a0 (open_pdks f6eeac7, fleet klt 0.10.0 / ngspice 47), cross-record ratio 1.2555244728176536 against the retained [0.8, 1.25] band. The point is re-run on the frozen as-drawn_r500000 deck (identical Git blob in both records' snapshots) as single-corner LOCAL klt sim requests that cross the two open_pdks pins with the two ngspice majors, every cell graded from its full-resolution waveform with ramp_checker.py under the archived analysis window, measurement cards and solver settings. The attribution (pdk_pin | runner_toolchain | unresolved) and the branch statement are assigned mechanically by run_release_delay_diagnosis.py under the rules below. The band is retained, no spec changes, and no other point is re-graded (#706 owns the other campaign gaps).
- **Netlist provenance**: archived netlist snapshot `sim/supply-ramp-top/netlist-snapshots/20261220-033253-662609a0/as-drawn_r500000.spice` -- the frozen `as-drawn_r500000` deck both cited records submitted (identical Git blob `16cfef630f97ad46dc9b1af101f151ac056a6677` in both records' snapshots, verified against HEAD: True); base cases submit it byte-for-byte (sha256 `2e07a4acbf4710d3`), solver cases append only the disclosed `.options` card; the request is the archived `as-drawn_r500000.request.json` with the PVT axes narrowed to the one point and `models.pdk_version` pinned; decks and requests under `netlist-snapshots/20261220-134056-ad79c95a-release-delay-diagnosis/`
- **Point**: fs_-40c_3.30v at 500000 V/s (analysis window, measurement cards and solver settings as archived)
- **PDK**: two pins crossed, each verified by `klt pdk find` before any run and pinned in every request: `new` = open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (the successor record's pin (sim/pdk.json)); `old` = open_pdks `c6d73a35f524070e85faff4a6a9eef49553ebc2b` (the predecessor record's pin (sim/pdk.json before #188)); sim/pdk.json resolves to `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (matches pin: True); per-case `models_lib_sha256` is klt's own observation
- **Engines**: `ng46` = ngspice-46 (binary sha256 `3c65786a7a5d`, one build observed in 9 case(s)); `ng47` = ngspice-47 (binary sha256 `e12148baf532`, one build observed in 9 case(s)); klt client `klt 0.10.8.dev337+g42cc26282bfe` for every case; backend local (one single-corner `klt sim --backend local` per case, 1 at a time; engine via `$KLT_NGSPICE_BINARY`, PDK root via `--pdk-root`); no fleet worker ran any case
- **Repo state**: `ad79c95a` on `feature/issue-710` (clean working tree); run id `20261220-130822-c8167a5b`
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
| reproduce__old__ng46__base | reproduce | old | ng46 | base | FAIL | pass | 46 | open_pdks c6d73a35f524070e85faff4a6a9eef49553ebc2b | 15.25 |
| reproduce__new__ng46__base | reproduce | new | ng46 | base | FAIL | pass | 46 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 25.52 |
| reproduce__old__ng47__base | reproduce | old | ng47 | base | FAIL | pass | 47 | open_pdks c6d73a35f524070e85faff4a6a9eef49553ebc2b | 5.028 |
| reproduce__new__ng47__base | reproduce | new | ng47 | base | FAIL | pass | 47 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 5.179 |
| repeat__old__ng46__base | repeat | old | ng46 | base | FAIL | pass | 46 | open_pdks c6d73a35f524070e85faff4a6a9eef49553ebc2b | 15.3 |
| repeat__new__ng47__base | repeat | new | ng47 | base | FAIL | pass | 47 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 4.981 |
| solver__new__ng46__trtol7 | solver | new | ng46 | trtol7 | PASS | pass | 46 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 25.73 |
| solver__new__ng46__reltol2e-4 | solver | new | ng46 | reltol2e-4 | FAIL (no_release) | pass | 46 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 24.82 |
| solver__new__ng46__trap | solver | new | ng46 | trap | FAIL | pass | 46 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 55.38 |
| solver__new__ng46__tmax1u | solver | new | ng46 | tmax1u | PASS | pass | 46 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 36.98 |
| solver__new__ng46__reltol1e-4 | solver | new | ng46 | reltol1e-4 | ERROR (no gradeable waveform: dc_homotopy_recovery, waveform_too_large; .meas ca | pass | 46 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 334.7 |
| solver__new__ng46__reltol2e-4-tmax1u | solver | new | ng46 | reltol2e-4-tmax1u | PASS | pass | 46 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 30.78 |
| solver__new__ng47__trtol7 | solver | new | ng47 | trtol7 | PASS | pass | 47 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 5.127 |
| solver__new__ng47__reltol2e-4 | solver | new | ng47 | reltol2e-4 | PASS | pass | 47 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 4.977 |
| solver__new__ng47__trap | solver | new | ng47 | trap | FAIL | pass | 47 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 23.63 |
| solver__new__ng47__tmax1u | solver | new | ng47 | tmax1u | PASS | pass | 47 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 10.79 |
| solver__new__ng47__reltol1e-4 | solver | new | ng47 | reltol1e-4 | FAIL | pass | 47 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 86.94 |
| solver__new__ng47__reltol2e-4-tmax1u | solver | new | ng47 | reltol2e-4-tmax1u | PASS | pass | 47 | open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 | 11.7 |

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
| reproduce__old__ng46__base | NONPHYSICAL | yes | 3.741605 | 3.775986 | 32.73 | x1.000000 | x0.796480 | 0.003604 | v(ctat), v(xdut.xtemp.na), v(xdut.xtemp.nb) | `3c65786a7a5d` | `48de7c677e2c` | `2e07a4acbf47` |
| reproduce__new__ng46__base | NONPHYSICAL | yes | 3.741605 | 3.775986 | 32.73 | x1.000000 | x0.796480 | 0.003604 | v(ctat), v(xdut.xtemp.na), v(xdut.xtemp.nb) | `3c65786a7a5d` | `48de7c677e2c` | `2e07a4acbf47` |
| reproduce__old__ng47__base | NONPHYSICAL | yes | 4.697677 | 4.779394 | 81.57 | x1.255524 | x1.000000 | 2.843e-05 | v(ptat) | `e12148baf532` | `48de7c677e2c` | `2e07a4acbf47` |
| reproduce__new__ng47__base | NONPHYSICAL | yes | 4.697677 | 4.779394 | 81.57 | x1.255524 | x1.000000 | 2.843e-05 | v(ptat) | `e12148baf532` | `48de7c677e2c` | `2e07a4acbf47` |
| repeat__old__ng46__base | NONPHYSICAL | yes | 3.741605 | 3.775986 | 32.73 | x1.000000 | x0.796480 | 0.003604 | v(ctat), v(xdut.xtemp.na), v(xdut.xtemp.nb) | `3c65786a7a5d` | `48de7c677e2c` | `2e07a4acbf47` |
| repeat__new__ng47__base | NONPHYSICAL | yes | 4.697677 | 4.779394 | 81.57 | x1.255524 | x1.000000 | 2.843e-05 | v(ptat) | `e12148baf532` | `48de7c677e2c` | `2e07a4acbf47` |
| solver__new__ng46__trtol7 | ok | yes | 3.719626 | 3.744151 | 24.51 | x0.994126 | x0.791801 | 2.842e-05 | - | `3c65786a7a5d` | `48de7c677e2c` | `41327ee47da3` |
| solver__new__ng46__reltol2e-4 | NONPHYSICAL | yes | - | - | 24.88 | - | - | -0.005567 | v(xdut.xbias.nb) | `3c65786a7a5d` | `48de7c677e2c` | `b6c840d02956` |
| solver__new__ng46__trap | NONPHYSICAL | yes | 3.711665 | 3.727440 | 15.45 | x0.991998 | x0.790107 | -0.007658 | v(ptat) | `3c65786a7a5d` | `48de7c677e2c` | `c5d44cc7dfef` |
| solver__new__ng46__tmax1u | ok | yes | 3.721178 | 3.746078 | 24.56 | x0.994540 | x0.792131 | 2.842e-05 | - | `3c65786a7a5d` | `48de7c677e2c` | `2e07a4acbf47` |
| solver__new__ng46__reltol1e-4 | - | - | - | - | - | - | - | - | - | - | - | - |
| solver__new__ng46__reltol2e-4-tmax1u | ok | yes | 3.720042 | 3.743997 | 23.79 | x0.994237 | x0.791890 | 2.842e-05 | - | `3c65786a7a5d` | `48de7c677e2c` | `ca6ced72a62a` |
| solver__new__ng47__trtol7 | ok | yes | 3.719436 | 3.743961 | 24.51 | x0.994075 | x0.791761 | 2.842e-05 | - | `e12148baf532` | `48de7c677e2c` | `4b8ea271457b` |
| solver__new__ng47__reltol2e-4 | ok | yes | 3.717209 | 3.742108 | 24.88 | x0.993480 | x0.791287 | 2.842e-05 | - | `e12148baf532` | `48de7c677e2c` | `37ab16813075` |
| solver__new__ng47__trap | NONPHYSICAL | yes | 3.711665 | 3.727440 | 15.45 | x0.991998 | x0.790107 | 0.00234 | v(ctat), v(xdut.xtemp.na), v(xdut.xtemp.nb) | `e12148baf532` | `48de7c677e2c` | `c6907168e580` |
| solver__new__ng47__tmax1u | ok | yes | 3.959916 | 4.002744 | 42.49 | x1.058347 | x0.842952 | 2.842e-05 | - | `e12148baf532` | `48de7c677e2c` | `2e07a4acbf47` |
| solver__new__ng47__reltol1e-4 | NONPHYSICAL | yes | 3.718030 | 3.741738 | 23.62 | x0.993699 | x0.791461 | -0.006125 | v(xdut.xtemp.nb) | `e12148baf532` | `48de7c677e2c` | `eb006853edd0` |
| solver__new__ng47__reltol2e-4-tmax1u | ok | yes | 3.719951 | 3.743780 | 23.79 | x0.994213 | x0.791870 | 2.842e-05 | - | `e12148baf532` | `48de7c677e2c` | `723e9c3603f2` |

## Reproduction of the two records (base variant, `release_delay_s`)

Agreement threshold: relative difference <= 1e-06.

| pdk | engine | release_delay (ms) | vs predecessor | vs successor | reproduces |
|---|---|---:|---:|---:|---|
| new | ng46 | 3.741605 | x1.000000 | x0.796480 | predecessor |
| new | ng47 | 4.697677 | x1.255524 | x1.000000 | successor |
| old | ng46 | 3.741605 | x1.000000 | x0.796480 | predecessor |
| old | ng47 | 4.697677 | x1.255524 | x1.000000 | successor |

**PDK-pin effect** (new pin over old pin, same engine):
- ngspice 46: x1.000000000 on release_delay_s (0% relative difference); full waveforms BIT-IDENTICAL (439 nodes x 3032 samples, 0 differing values)
- ngspice 47: x1.000000000 on release_delay_s (0% relative difference); full waveforms BIT-IDENTICAL (439 nodes x 3065 samples, 0 differing values)

**Engine effect** (ng47 over ng46, same pin):
- pin new: x1.255524 on release_delay_s
- pin old: x1.255524 on release_delay_s

## Repeat agreement (same inputs run twice)

- new / ng47: second run 4.697677 ms, x1.000000000 the first run (0% relative difference); waveforms BIT-IDENTICAL
- old / ng46: second run 3.741605 ms, x1.000000000 the first run (0% relative difference); waveforms BIT-IDENTICAL

## Solver sensitivity (new pin)

| variant | ng46 delay (ms) | ng46 physical | ng47 delay (ms) | ng47 physical | ng47 / ng46 |
|---|---:|---|---:|---|---:|
| base | 3.74161 | NONPHYSICAL | 4.69768 | NONPHYSICAL | x1.2555 |
| reltol1e-4 | no waveform | - | 3.71803 | NONPHYSICAL | - |
| reltol2e-4 | - (no release) | NONPHYSICAL (no release) | 3.71721 | ok | - |
| reltol2e-4-tmax1u | 3.72004 | ok | 3.71995 | ok | x1.0000 |
| tmax1u | 3.72118 | ok | 3.95992 | ok | x1.0642 |
| trap | 3.71167 | NONPHYSICAL | 3.71167 | NONPHYSICAL | x1.0000 |
| trtol7 | 3.71963 | ok | 3.71944 | ok | x0.9999 |

## Where the two engines part (ng46 vs ng47; new pin; base variant)

- time grids first differ at sample index 8, t = 1.248524 us (VDD = 0.624 V); samples ng46 3032, ng47 3065
- first shared node diverging by more than 1 mV: `v(xdut.bias_ok)` at t = 4.320 us (VDD = 2.16 V; ng46 2.162 V, ng47 2.156 V) (ng46 interpolated onto the ng47 grid)

| node (end of window) | ng46 | ng47 |
|---|---:|---:|
| `v(vdd)` | 3.3 | 3.3 |
| `v(resetn)` | 2.99773 | 2.99773 |
| `v(xdut.por_raw)` | 3.3 | 3.3 |
| `v(xdut.ibias)` | 0.942235 | 0.942235 |
| `v(xdut.vref)` | 1.24964 | 1.24964 |
| `v(xdut.bias_ok)` | 3.3 | 3.3 |
| `v(ptat)` | 1.40927e-05 | -2.09767 |
| `v(ctat)` | 47820.9 | 0.783342 |
| `v(xdut.xtemp.na)` | -2716.11 | 0.783342 |
| `v(xdut.xtemp.nb)` | 0.128391 | 0.783342 |
| `i(bvdd)` | -0.00360372 | -2.84288e-05 |

## Attribution

### **runner_toolchain**

under each engine the old and new pin agree on release_delay_s within 1e-06 (ngspice 46: new-vs-old relative difference 0, ngspice 47: new-vs-old relative difference 0); the archived base-setting ng46 reproduction cells reproduce the predecessor record and the archived base-setting ng47 reproduction cells the successor within 1e-06 (solver-variant cells keep their own measured outcomes, see the branch section); the excursion follows the ngspice major and crosses the band on that axis alone (pin new: ng47/ng46 1.255524473, pin old: ng47/ng46 1.255524473)

Rules (issue #710, applied mechanically by `run_release_delay_diagnosis.py`):

- `pdk_pin`: Under EACH engine the two PDK cells disagree beyond reproduce_rel_tol, AND each old-pin cell reproduces the predecessor within reproduce_rel_tol while each new-pin cell reproduces the successor: the excursion follows the pin.
- `runner_toolchain`: Under EACH engine the two PDK cells agree on release_delay_s within reproduce_rel_tol, AND each archived-base-setting ng46 reproduction cell (role `reproduce`, variant `base`) reproduces the predecessor record's release_delay_s within reproduce_rel_tol, AND each archived-base-setting ng47 reproduction cell reproduces the successor record's within reproduce_rel_tol (solver-variant and repeat cells are not part of this rule and keep their measured outcomes): the excursion follows the engine and the PDK pin contributes nothing at reproduction precision.
- `unresolved`: anything else; the record names the exact comparison that failed or is missing.

## Branch statement

**7 physical-branch run(s)**

- 7 physical+resolved single-release run(s) at the exact rate: ngspice 46 trtol7 3.7196 ms, ngspice 46 tmax1u 3.7212 ms, ngspice 46 reltol2e-4-tmax1u 3.7200 ms, ngspice 47 trtol7 3.7194 ms, ngspice 47 reltol2e-4 3.7172 ms, ngspice 47 tmax1u 3.9599 ms, ngspice 47 reltol2e-4-tmax1u 3.7200 ms; release_delay_s range 3.717-3.96 ms (spread 6.53%; per engine: ngspice 46 3.72-3.721 ms; ngspice 47 3.717-3.96 ms); the committed predecessor value is inside and the successor value OUTSIDE that range; against their mean 3.754 ms the predecessor value stands at x0.9967 and the successor value at x1.2514
- of the 16 released run(s) in this matrix, the successor record's value is reproduced (within 1e-06) by 3: ng47/base (reproduce), ng47/base (reproduce), ng47/base (repeat); the predecessor record's by 3: ng46/base (reproduce), ng46/base (reproduce), ng46/base (repeat)
- under ngspice 46: 6 of 7 graded, 1 graded run(s) with no RESETn release in the window, 1 ungraded (no waveform returned), 3 physical+resolved run(s), release_delay_s spans 3.712-3.742 ms over the 5 released run(s) (max/min x1.0081)
- under ngspice 47: 7 of 7 graded, 4 physical+resolved run(s), release_delay_s spans 3.712-4.698 ms over the 7 released run(s) (max/min x1.2657)

## Context read off the two committed records (same PVT; not re-simulated here)

| rate (V/s) | predecessor delay (ms) | successor delay (ms) | successor / predecessor | predecessor physical | successor physical |
|---|---:|---:|---:|---|---|
| 1e+06 | 3.927198 | 3.927290 | x1.000023 | NONPHYSICAL | NONPHYSICAL |
| 500000 | 3.741605 | 4.697677 | x1.255524 | NONPHYSICAL | NONPHYSICAL |
| 100000 | 3.664078 | 3.663995 | x0.999977 | NONPHYSICAL | ok |

## Absent coverage (stated, not hidden)
- Only the one point (and its solver-setting neighbours) is simulated; this is a focused diagnosis of one cross-record excursion, not a re-run of the 360-point campaign, and it re-grades no other point (#706 owns the other campaign gaps).
- The predecessor's actual fleet binary (klt 0.5.0 composing for its own ngspice 46) cannot be reconstructed: the batch image enforces ngspice >= 47 and archives no older engine artifact. The ng46 cells use a build from the upstream release tarball with the batch image's configure flags; the klt version is the host client's for every cell, so a klt 0.5.0-vs-0.10 deck-composition effect is excluded only insofar as the ng46 cells reproduce the predecessor record exactly.
- The cross-record ratio compares the same point in two records; it is NOT the full/half-rate quasi-staticity ratio the [0.8, 1.25] band was defined for, which is reported by the campaign records themselves and is not recomputed here.
- The orthogonal ll/hh passive-skew axis and mismatch Monte Carlo are not exercised; no ratified ramp envelope exists (DR-003 Sec8).
- Solver variants change integration settings only; none changes the circuit, and none removes the temp_core startup nonphysical-branch behaviour of #86 by construction, so a 'no physical-branch run exists' outcome is possible and is reported as such.
- Adjacent-rate behaviour is read off the two committed records (not re-simulated) and is cited as context only.

**Disclosure**: Before this matrix was declared, four exploratory single-point probes (the four reproduction cells) were run by hand under sim/build/ (git-ignored scratch, not recorded evidence) to learn that both open_pdks pins and both ngspice majors were reachable on this host. They showed the engine, not the pin, moving the delay; the solver and repeat roles were then added to this declared matrix to test the branch hypothesis, and every cell below is re-run by the driver as this record's own evidence. The verdict rules were fixed before any declared cell ran.


## Links
- artifact_manifest: `manifests/artifacts/supply-ramp-top-20261220-134056-ad79c95a-release-delay-diagnosis.manifest.json`
- artifact_summary: `manifests/artifacts/supply-ramp-top-20261220-134056-ad79c95a-release-delay-diagnosis.summary.md`
- driver: `sim/supply-ramp-top/run_release_delay_diagnosis.py`
- frozen_deck: `sim/supply-ramp-top/netlist-snapshots/20261220-033253-662609a0/as-drawn_r500000.spice`
- frozen_request: `sim/supply-ramp-top/netlist-snapshots/20261220-033253-662609a0/as-drawn_r500000.request.json`
- json: `sim/supply-ramp-top/records/20261220-134056-ad79c95a-release-delay-diagnosis.json`
- manifest: `sim/supply-ramp-top/experiment.json`
- netlist_snapshots: `sim/supply-ramp-top/netlist-snapshots/20261220-134056-ad79c95a-release-delay-diagnosis/`
- predecessor_record: `sim/supply-ramp-top/records/20261010-015905-fbd6329.md`
- record: `sim/supply-ramp-top/records/20261220-134056-ad79c95a-release-delay-diagnosis.md`
- successor_record: `sim/supply-ramp-top/records/20261220-033253-662609a0.md`
- **Timestamp / author**: 2026-12-20T13:40:56Z, 313063438+loom-fleet-dispatch[bot]@users.noreply.github.com
- **Supersedes**: (none)

Written by `sim/supply-ramp-top/run_release_delay_diagnosis.py`. Append-only: never edit this file -- a correction is a new record with a `Supersedes` field (see `sim/README.md`).
