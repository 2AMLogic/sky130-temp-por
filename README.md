# sky130-temp-por

A temperature sensor + power-on-reset (POR) pair on
[SkyWater sky130](https://github.com/google/skywater-pdk), a 130 nm CMOS
open PDK — designed by AI agents driving
[klayout-tools](https://github.com/2AMLogic/klayout-tools) and the
open-source xschem + ngspice flow.

![fleet burndown](https://raw.githubusercontent.com/2AMLogic/2am/main/fleet-metrics/charts/sky130-temp-por.svg)

**Status: schematic complete and netlisted; verification and layout
in progress.** `design/` has a full, netlist-checked schematic hierarchy
(four leaf cells plus the assembled `temp_por_top`); `sim/` has testbench
harnesses with recorded PVT-corner results; `layout/` has all six
`bias_core` sub-blocks fully assembled and routed (clean DRC and a
50-device/27-net LVS match at sub-block level), plus the assembled
`temp_por_top` block layout. The signoff report grades the block against its
own layout, `layout/temp_por_top/`: **7/11 T1 items met** (1, 2, 3, 4, 9, 10, 11).
Item 3 is [`drc.json`](layout/temp_por_top/drc.json) `clean`. Item 4 is
[`lvs.json`](layout/temp_por_top/lvs.json) `match` (154/154 devices, 71/71
nets) with the native-Vt `XMASSIST` included and no exclusion (the top was
re-rendered from the current leaf streams at the klt `0.9.2` pin in #453
and at the layout pin `ae519b7923a1` in #643); it
compares MOS flavour since the 5 V devices' `hvi` marker was drawn in #467. Item 11
(structural power delivery) is `met`: [`erc.json`](layout/temp_por_top/erc.json)
is clean against the block-specific supply spec (#260). Items 5 to 8 are unmet.
`spec/` is partially ratified: DR-003 finalized the operating-temperature
and supply rows through the two-key process (their values are in
`spec/target-spec.md`), while the remaining target rows
are still explicit placeholders (`spec/README.md`,
`spec/decision-records/`, `ratification/`). See "Target specification"
below for the maturity-ladder detail. sky130 is fully supported by the
toolchain, so there is no tooling prerequisite.

**Built agent-native.** Every specification, decision record, testbench, and
line of documentation here is produced by AI agents working from a ratified
spec and an append-only evidence trail — not human-authored work that agents
merely assisted with. Verification is the product: every claim traces to a
recorded result under PVT corners. Where the agents hit friction with the
open-source tooling — most often
[klayout-tools](https://github.com/2AMLogic/klayout-tools) — that friction is
filed as a public issue against the tool itself, so the fix benefits everyone
using sky130, not just this repo.

## Why this block, on this PDK

This is a port of
[gf180-temp-por](https://github.com/2AMLogic/gf180-temp-por), the fleet's
proven temp/POR block: same block, second PDK. The PDK is the variable, not
the design — the architecture, spec structure, and testbench discipline carry
over from the gf180 repo, so anything that behaves differently here is
attributable to sky130's devices, deck, or models rather than to the circuit.
Work starts from that repo's `spec/`, schematics, and decision records, not
from a blank page.

The one thing that expressly does **not** port is the numbers at the heart of
the block: POR trip points and brown-out behavior depend on device thresholds
and their corners, and sky130's differ from gf180mcu's. VPOR↑/VPOR↓, the
hysteresis window, and the temperature-sensing element's characteristics must
be re-derived against sky130 models, and supply-ramp-rate coverage belongs in
the testbench matrix from the start — a POR that is only ever simulated with
one ramp rate has not been verified at all.

## Target specification (partially ratified — DR-003, issue #78; remaining rows TBD)

Ratified by [DR-003](spec/decision-records/DR-003-ratify-target-spec-recommendation.md)
through the two-key path, per the operator ruling of 2026-10-02 on issue #31:
**only** the operating-temperature and supply rows are final, and their values live
in [`spec/target-spec.md`](spec/target-spec.md)
([DR-008](spec/decision-records/DR-008-relocate-ratified-target-spec-rows.md)).
Every other row
is an explicit placeholder (`[TBD-n]`, numbering per DR-003) until measured;
no T1 tier is awarded and no draft number below is a ratified target.
The supply value follows [DR-001](spec/decision-records/DR-001-supply-flavor.md),
which is itself still `proposed`; DR-003 is what ratifies the supply row.
DR-001 and DR-002 remain `proposed`.
[DR-004](spec/decision-records/DR-004-por-threshold-hysteresis-ramp-recommendation.md)
is ratified (issue #137) and records provisional, corner-only envelopes on the
POR-threshold and POR-hysteresis rows; it releases no numeric limit, so those
two rows and Supply-ramp coverage stay `not ratified` below.

| Parameter | Target | Stretch | Status |
|---|---|---|---|
| Operating temperature | see [`spec/target-spec.md`](spec/target-spec.md) | — | ratified (DR-003) |
| Temperature error, untrimmed | [TBD-1] | [TBD-1] | not ratified |
| Sensor output | [TBD] (draft: analog PTAT + CTAT pads) | [TBD] (draft: digital out via SAR pairing) | not ratified |
| POR thresholds VPOR↑ / VPOR↓ | [TBD-2] — numeric bound not ratified. Provisional, corner-only envelope per [DR-004](spec/decision-records/DR-004-por-threshold-hysteresis-ramp-recommendation.md) §2a (schematic, real-bias-core, current `bias_core`, 15 MOS x temperature corners at the primary 100 V/s rate, record `20261124-032201-1de4b460-real-bias-core`; excludes the 50 V/s guard, mismatch, passive skew and post-layout): VPOR↑ 2.6928–2.7162 V, VPOR↓ 2.5372–2.5598 V | — | not ratified (DR-004 §2a envelope recorded, provisional) |
| POR hysteresis | [TBD-3] — floor and ceiling not ratified. Provisional, corner-only envelope per [DR-004](spec/decision-records/DR-004-por-threshold-hysteresis-ramp-recommendation.md) §3a: 146.1–156.9 mV (schematic, real-bias-core, current `bias_core`, 15 MOS x temperature corners at the primary 100 V/s rate; excludes the 50 V/s guard, mismatch, passive skew and post-layout). At 100 V/s, older-`bias_core` sweeps reach 158.1 mV (schematic passive skew) and the lowest corner value in any variant is 139.7 mV schematic (ideal-bias), 138.0 mV post-layout. The 50 V/s guard goes lower: 140.95 mV (current real-bias), 137.44 mV (ideal-bias), 136.01 mV (ideal-bias, post-layout). Nominal mismatch draws (15,000, current real-bias, 100 V/s) span 126.73–178.91 mV | — | not ratified (DR-004 §3a envelope recorded, provisional) |
| Supply | see [`spec/target-spec.md`](spec/target-spec.md) | — | ratified (DR-003) |
| Iq (block total) | [TBD-4] por-iq / [TBD-5] temp-iq / [TBD-6] iq-total | [TBD-4..6] | not ratified |
| Supply-ramp coverage | [TBD] (draft: ramp-rate sweep in the POR testbench matrix) | — | not ratified (DR-004: structural requirement only, no numeric ramp-rate envelope) |

Port parity note: the targets deliberately mirror `gf180-temp-por`'s ratified
spec where a target is device-independent. Where sky130's devices make a
target inappropriate rather than merely harder — the threshold rows above
being the expected cases — change it and record why in a decision record.

Maturity ladder: spec ratified → schematic simulated across PVT →
layout DRC/LVS-clean → post-layout re-verification → shuttle seat →
measured silicon. **Current position: schematic complete and netlisted,
with per-cell PVT sim results recorded in `sim/`; spec ratification and
layout are both advancing in parallel rather than in strict ladder order —
DR-003 has ratified the operating-temperature and supply rows while the
remaining target rows stay open, and `layout/` has the
assembled `temp_por_top` block, with clean DRC and a full-block LVS match
(154/154 devices) that includes the native startup-assist device
(`XMASSIST`, #97) with no exclusion since the #453 re-render (the top was
re-rendered again at the layout pin `ae519b7923a1` in #643, and in #467 with
the 5 V devices' `hvi` marker, so the compare covers MOS flavour). Its
ERC is clean against the block-specific supply spec (#260), so structural
power-delivery item 11 is `met`; the signoff report renders 7/11 T1 items met
(`manifests/signoff-report.json`). The `bias_core` assembly (clean DRC,
50-device/27-net LVS match) and the leaf layouts for `temp_core`,
`por_comparator` and `por_output_chain` are sub-block evidence only and are not
cited. Whole-block verification evidence is incomplete, so no single ladder
rung is complete yet.**

## Repo layout

```
spec/          decision records + ratification process (ratified rows 1 and 6 in target-spec.md, DR-003)
design/        schematics / netlists (xschem)
sim/           testbenches + PVT corner results (ngspice)
layout/        GDS + DRC/LVS reports (klayout-tools driven)
measurements/  silicon characterization (empty until tape-out)
```

## CI

`signoff-manifest.yml` guards the tier verdict: it re-renders the graded report
with the pinned `klt` build and requires a byte match against the committed one,
re-hashes every cited artifact against its envelope, and re-attests items 1, 9
and 10. `self-checks.yml` runs the stdlib-only self-checks (no SPICE, no `klt`,
no xschem) — append-only enforcement for records, netlist snapshots and corner
evidence against the Git baseline; artifact-manifest well-formedness
(artifact-only URIs, no committed bytes) and citation freshness; the
`sim/pdk.json` pin enforcement; per-checker selftests (brown-out, glitch,
supply-ramp, Iq, POR thresholds, pad-island census); the `sim_common` runner
contracts; committed-netlist pinout invariants; sim JSON well-formedness; and
characterization-report coverage. No SPICE, layout composition, or xschem
netlist-vs-schematic check runs in CI -- see [manifests/README.md](manifests/README.md#what-ci-covers-and-does-not).

## License

Apache License 2.0 — see [LICENSE](LICENSE).
