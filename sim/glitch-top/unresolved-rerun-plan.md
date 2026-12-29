# Plan: tightened-tolerance re-run of the 53 unresolved glitch-top points (issue #811)

Committed before the first submission. Driver: `run_glitch_unresolved.py`.

## Points (53)

The rows of the two `20261220-085751-8c67d6ec-*-solver-disposition` records
whose disposition is not SOLVER-ARTIFACT.

| Group | Points | Pilot |
|---|---|---|
| `por_raw` (2) | `por_raw_cube_r1000_w0.0002_e2em05` `fs_27c_3.30v`; `por_raw_cube_r1000_w2em05_e2em05` `sf_-40c_3.63v` | the first |
| `slew` (45) | `vdd_slew_v1.2_h0.0002_s200000`, all 45 corners | `tt_27c_3.30v` |
| `cube` (6) | `vdd_cube_v2_h0.0002_s50000` `sf_-40c_2.97v`, `ss_125c_3.30v`, `tt_27c_2.97v`; `vdd_cube_v2_h2em05_s50000` `fs_-40c_3.30v`; disagreeing: `vdd_cube_v2_h2em05_s50000` `ss_125c_3.30v`, `vdd_slew_v1.2_h0.0002_s20000` `sf_125c_3.63v` | `vdd_cube_v2_h2em05_s50000` `ss_125c_3.30v` |

The disagreeing pilot is the cheaper of the two (`klu`: 16 s against 620 s).
The group `cube` is named for its pilot; it also holds one slew point.

Negative controls (physical and PASS under `klu`):
`por_raw_cube_r1000_w0.0002_e2em05` `sf_-40c_3.30v` and
`vdd_cube_v2_h2em05_s50000` `tt_27c_3.30v`.

## Settings

The archived deck with its one `.options` line replaced by
`.options method=gear trtol=50 reltol=2e-4 klu` (variant `reltol2e-4-klu`).
One corner per fleet job; the request is otherwise the archived one, with
`options.save_mode = netlist` and a capacity wait of 600 s.

## Stop rule

1. Submit the three pilots and two controls.
2. Each pilot decides its own group only. The group's remaining points are
   submitted if its pilot returns within the job limit (3600 s) and grades
   PASS or FAIL (a physical landing). Otherwise the group's remaining points
   are **not run**. So pilots that disagree split the campaign by group.
3. Each point runs once. A launch that never started a job (capacity refusal,
   client stopped before launch) is retried until it launches or the builder
   session's time runs out, then the point is **not run**. One resubmission is
   allowed for a job that launched and was lost to the infrastructure (Spot
   reclaim), never for a timeout or a non-physical landing. (The capacity rule
   was set after the first launch attempt was refused and before any result.)
4. No other setting is tried. If points remain, the record names the next
   discriminator (for example a shorter window around the event).

## What "resolved" means

A point is **resolved** only if this run lands it physical, grades it PASS, and
(where `20261012-113515-25e2978-*` has a PASS reading at that point) agrees
with that reading within the driver's `AGREE_BANDS`. This applies to the two
disagreeing points too: a physical landing alone is not enough. Agreement with
their `klu` reading is reported but does not resolve them. The 45 slew points
have no earlier reading (ERROR), so a physical PASS resolves them. A physical
FAIL is **still unresolved**, with the failure codes in the record.

If either control does not reproduce its `klu` verdict and reading within the
bands, no point is marked resolved.

No immunity claim is added for any point without a physical landing.
