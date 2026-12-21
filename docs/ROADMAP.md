# Roadmap

sky130-temp-por is a temperature sensor + power-on-reset block on sky130, ported
from [gf180-temp-por](https://github.com/2AMLogic/gf180-temp-por) and built with
[klayout-tools](https://github.com/2AMLogic/klayout-tools) (`klt`), xschem and ngspice.
It is driving toward T1 (sim-validated) on the klayout-tools design-evidence
ladder, tracked in #4: all 11 T1 items graded `met` in
[`manifests/signoff-report.json`](../manifests/signoff-report.json) for the
block's own layout, against a target specification whose every row is ratified
through the two-key process. Today that report reads 7 of 11, and two of the
eight target rows are ratified.

Status as of 2026-12-21, `main` @ `4565da46`. This page is hand-written and
re-anchored only when a roadmap pass runs — no cadence is promised between
passes, so it is expected to lag the tracker in between. It orders the work;
it is not evidence. The live queue is [`WORK_PLAN.md`](../WORK_PLAN.md)
(generated from labels), the verdict of record for the T1 checklist is
`manifests/signoff-report.json`, and the per-experiment findings are in
[`docs/characterization-report.md`](characterization-report.md).

## Where it stands

The signoff report grades `layout/temp_por_top/` at **7 of 11 T1 items met**
(rendered by klt `0.9.2`). The count has not moved since the previous pass
(2026-11-15); two reason codes have (#458).

| Item | Status | Evidence or gap |
|---|---|---|
| 1 Design sources | met | `design/` (four leaf cells and `temp_por_top`), attested in `manifests/attestations/` |
| 2 Layout | met | `layout/temp_por_top/temp_por_top.gds` |
| 3 DRC clean | met | `layout/temp_por_top/drc.json` |
| 4 LVS clean | met | `layout/temp_por_top/lvs.json`: `match` 154/154 devices, 71/71 nets, native-Vt `XMASSIST` included, no exclusion (#453, #643). The compare is flavour-blind until the 5 V devices' `hvi` marker is drawn (#467) |
| 5 Corner verification vs a ratified spec | unmet (`no_limits_checked`) | Eight rows declared (#458). The nine cited `klt sim` envelopes are observation-only, so `por-thresholds` and `supply-ramp` fail; `temperature-error`, `por-hysteresis` and `iq` are uncovered; `sensor-output` is a declared gap; five rows are unratified. The two ratified rows are credited as `derived` from the `bias_core` check only (DR-009, #605) |
| 6 Monte Carlo for statistical claims | unmet (`undersized_sample`) | One `klt yield` report cited for `por-thresholds` (`manifests/yield/por-thresholds-vup-a21a8ca0/`): 20 draws at each of 15 corners is insufficient and no negative control is declared. `temperature-error` and `por-hysteresis` are uncovered; all three rows unratified |
| 7 Post-layout verification | unmet (`no_evidence`) | No passing block-level `klt pex` report. The block grid has 84 of 135 delta rows passing and 51 erroring (`layout/temp_por_top/pex/records/20261124-092216-9307a231/`, #454) |
| 8 Characterization report | unmet (`no_evidence`) | `docs/characterization-report.md` records FAILs and gaps; the item-8 inventory exists (`manifests/inventories/item-8.json`, #459) but rows such as `iq` have no envelope to cite (#606) |
| 9 Testbenches shipped | met | `manifests/attestations/`, item 9 |
| 10 Repo hygiene | met | `manifests/attestations/`, item 10 |
| 11 Power delivery (structural) | met | `layout/temp_por_top/erc.json` against the block supply spec (#260) |

- **Spec.** DR-003 is the only ratified record: operating temperature and
  supply, in [`spec/target-spec.md`](../spec/target-spec.md). DR-001 and
  DR-002 and DR-004 to DR-010 are `proposed`
  ([`spec/README.md`](../spec/README.md)); six target rows are still `[TBD]`
  in the README. DR-006 releases no Iq limit; DR-010 records the operator
  ruling of 2026-12-06 on the por-iq condition and the temp-iq definition
  (#618) and proposes no value.
- **Simulation.** Eighteen experiment directories under `sim/`, indexed with
  their FAILs in the characterization report (E1 to E20). Its section 6 lists
  the open gaps: non-physical solver branches in the whole-block Iq, brown-out
  and glitch campaigns; `temp_core` startup failures; row-tagged checks of the
  ratified rows on `bias_core` only; no ratified target for six rows.
- **Since the last pass (PRs #384 to #746).** The three evidence gaps that
  were in flight closed: the POR-threshold mismatch Monte Carlo (#348), the
  `por_output_chain` cell-level record (#349) and the store-routed live record
  (#335). That Monte Carlo found a design defect in the `bias_core` OK
  detector, which was fixed and re-laid-out (#401, #455, #473, #474, #495).
  The item 5 and 6 row sets were declared and cited (#458), the item-8
  inventory written (#459), the pad-load bench run (#598), and the DR-003 rows
  declared to `klt` (#605, DR-009). The item-7 `ss` aborts were traced to
  invalid model parameters in the PDK (#553, #560). Eight of the ten
  re-qualification campaigns under the current PDK pin `f6eeac7` landed
  (#673 to #678, #681, #682).

## Now

| What | Done when | Issue |
|---|---|---|
| Finish re-qualifying cited evidence under open_pdks `f6eeac7` | the brown-out campaign has superseding records (#680, in flight; PR #691) and the Iq campaign's live-fleet verification criterion is settled (#679, operator hold) | #189 |
| Tightened-solver brown-out re-run, split into smaller requests per the operator ruling of 2026-12-06 | the NONPHYSICAL points of the 945-point grid are re-graded in a new record | #153 (in flight; PR #667) |
| DR-007 chopped-amplifier + degenerated-mirror `temp_core` sim variant, with a measured chopper residual offset | the variant and its record are merged | #461 (PR #472, changes requested, operator hold) |

## Next

Each is unblocked by a named item above, or is a proposal not yet approved.

- **Reconcile citations after re-qualification** (#683): re-derive every
  record cited by the characterization report, `spec/` and the manifest
  against the `f6eeac7` pin. Waits on #679 and #680.
- **Post-change accuracy Monte Carlo** (#462, parent #456): N >= 100 per
  corner on the DR-007 variant. Waits on #461. DR-007 requires this run
  before any ratification of `temperature-error`.
- **Item 6, POR rising-threshold yield** (#749, proposed): a larger seeded
  campaign with a deterministic negative control, sized from the grader's own
  estimates in `manifests/yield/por-thresholds-vup-a21a8ca0/README.md`.
- **Item 7, re-assertion detection** (#748, proposed): the PEX ramp
  measurements take the first rising crossing and so can report a release on a
  trajectory where RESETn later falls.
- **Item 5, limits-bearing envelopes**: every committed envelope for the
  threshold, ramp and Iq rows is observation-only. They need `klt sim`
  requests whose measurements carry `limits` and `spec_row`, as DR-009 did for
  the two ratified rows. No single issue owns this for the unratified rows;
  the limits themselves wait on ratification.
- **Runner maintenance** (#747, and #733 whose cited blocker has cleared).

## Later (direction, with the question to answer first)

- **Temperature accuracy (`[TBD-1]`).** *Does the measured chopper residual
  (#461) and the post-change Monte Carlo (#462) support DR-007's budget?* Then
  the schematic change and DR-007's ratification.
- **Iq rows (`[TBD-4..6]`).** *Do all 45 iq-total corners land on the physical
  branch on the current as-drawn DUT (#619)?* Only then can a limit be
  released, measured in the fleet envelope and cited (#610, #606).
- **Brown-out and glitch envelopes.** *Do the NONPHYSICAL points resolve under
  the tightened solver (#153)?* Only then can an envelope be proposed.
- **Block-level post-layout verification (item 7).** The 27 `ss` rows abort
  because the extractor's `01v8` model substitution lands on a model cell with
  an invalid parameter (#553); the 24 ramp rows miss the fixed 2.64 V crossing
  (per-rail thresholds were measured under #521). The path to a passing report
  is the `hvi` re-render (#467) and a re-run of the grid; `ss` rows that still
  abort after it are a different cause (#454).
- **Remaining ladder rungs** from the README: post-layout re-verification,
  shuttle seat, measured silicon (`measurements/` is empty by design).

## Blocked and waiting

- **#137, ratification of DR-004 and DR-005**: waits on the two independent
  keys (operator triage of 2026-10-15). The ratification pull requests can be
  prepared; they merge only when both keys are recorded. Gates items 5 and 6,
  and #599 (citing the sensor-output pad-load evidence).
- **#467, `hvi` marker re-render**: waits on the klayout-tools `0.10.0`
  release reaching PyPI (klayout-tools#6897, per #467). It is the sole blocker
  of **#454** (item 7) and of a flavour-aware LVS compare.
- **#605, DR-003 rows declared to `klt`**: PR #613 merged; the issue is held
  for the operator on its "real run on the batch fleet" acceptance criterion.
  It blocks #614, #615 and #616 (endpoint checks through the POR chain, the
  sensor and the assembled block), and #612 waits on those three.
- **#679, Iq re-qualification**: PR #711 merged; held for the operator on a
  live-fleet verification criterion. With #680 it gates #683 and #189.
- **#619, iq-total physical grid**: waits on #634, an operator decision on
  which worker runs the campaign. #610 and #606 wait on a released Iq limit.
- **#618, por-iq value**: condition ruled (DR-010); waits on the integrator
  supplying the fixed in-reset VDD before a value can be proposed.
- **#399, item-9 attestation conflicts**: parked by the operator ruling of
  2026-11-15 on a mergeable record format (klayout-tools#5945).
- #3 is a standing hold unrelated to the design.

Nothing on the path to the four unmet items is ready to draw beyond the Now
list; items 5 and 6 wait on ratification and item 7 on a tool release.

## Not planned

- Relaxing a spec row or a harness window to make a result pass
  ([`CLAUDE.md`](../CLAUDE.md)). A moved result becomes an issue; a spec
  change needs a decision record.
- Carrying POR thresholds or hysteresis numerically from the gf180 spec; they
  are re-derived against sky130 models (README, "Why this block, on this PDK").
- A plain-NMOS stand-in for `XMASSIST`, or editing the LVS reference to match
  the layout.
- Running SPICE campaigns, layout composition or DRC/LVS in CI
  ([`manifests/README.md`](../manifests/README.md#what-ci-covers-and-does-not)).
- Local multi-corner or Monte Carlo grids (those go through `klt sim`), or
  edits to the append-only records under `sim/**/records/`.
- Replacing `layout/bin/attest-layout.py` with `klt signoff --attest 2` (#308,
  closed not planned, 2026-11-18).

## Open direction questions

1. DR-008, DR-009 and DR-010 are `proposed` and "do not self-ratify", but no
   issue tracks their ratification (#137 covers only DR-004 and DR-005). Do
   they go through the two-key ceremony, and should issues be opened for them?
2. DR-010 leaves the fixed in-reset VDD for por-iq to "the integrator" (#618).
   Who supplies that value for this block, and when?
3. The README ladder ends at shuttle seat and measured silicon, and nothing in
   the repository says whether a seat is planned. Is T1 the end goal for this
   block, or should work beyond T1 be planned?
