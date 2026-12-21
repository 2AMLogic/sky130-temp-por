# Pre-registered plan: POR rising-threshold yield campaign (issue #749)

Written and committed **before** any request was submitted, so the campaign's
size, seeds and control are fixed ahead of its result. The run records the
commit this page is part of (`run.json` -> `git`), and the record that
follows carries the same block as `run_git`. Nothing below is edited after
the fleet returns; a deviation, if one happens, is stated in the record and in
the yield report, never absorbed into this page.

Evidence, not a spec claim. The row is unratified (DR-004 is `proposed`;
ratification is #137), no target yield exists and none is declared here.

## Design and PDK revisions

| what | revision |
|---|---|
| DUT | `design/netlist/por_comparator.spice` (sha256 `1071bd8c...95fd9`) and `design/netlist/bias_core.spice` (sha256 `f6ca0ff8...e398`), the committed exports of `design/por_comparator.sch` and `design/bias_core.sch`: the block that ships, post-#455 |
| Testbench | `sim/por-comparator-thresholds/testbench/tb_por_comparator_thresholds_realbias.sch` (sha256 `b39d8bed...b9f`), variant `real-bias-core` of `experiment.json` |
| Extractor | `sim/por-comparator-thresholds/threshold_extractor.py` (sha256 `c16676ab...dfd5`), unchanged |
| Design vs the predecessor's run | the four files above are byte-identical to the predecessor record's run commit `13bbc7b2` (`git diff --stat 13bbc7b2 HEAD` on them is empty), so the successor samples the same circuit the N = 20 record did |
| PDK pin | open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (`sim/pdk.json`), installed under `~/.ciel`; the fleet workers' own stamps are recorded per request and must read `match` |
| Stimulus | the campaign's primary 100 V/s triangle, 0 -> 3.63 V -> 0 V, `.tran ... uic` (issue #474), max step 20 us; unchanged from the predecessor |

## Populations

15 separate local-mismatch populations, one per process x temperature corner
(`tt, ss, ff, sf, fs` x `-40, 27, 125 C`), `_mm` sections, `vary: mismatch`,
never `MC_PR_SWITCH` global process MC. One `klt sim` request per corner; all
N draws of a corner are in that one request and run on the fleet worker's
own pool. Each request keeps the predecessor's request shape (deck, `models`,
`analysis`, `measurements`, `options.timeout_s`); three things differ and are
declared here: `n`, `seed`, and `options.save_vectors`, which restricts the
saved waveform to the vectors the record reads (the testbench body's own
`.save` set plus the issue #401/#455 diagnostic nodes). The circuit, the
stimulus and every number the record derives are unchanged by it.

### Nominal population: planned draws and seeds

Base seed `20270101`; request k runs with `20270101 + k`, k = 1..15 in the
table's order. No request seed collides with the predecessor's
(`20261202`..`20261216`), so every draw here is independent of the N = 20
record's.

| k | corner | request seed | planned N |
|---|---|---|---|
| 1 | tt/-40C | 20270102 | 1000 |
| 2 | tt/27C | 20270103 | 1000 |
| 3 | tt/125C | 20270104 | 1000 |
| 4 | ss/-40C | 20270105 | 1000 |
| 5 | ss/27C | 20270106 | 1000 |
| 6 | ss/125C | 20270107 | 1000 |
| 7 | ff/-40C | 20270108 | 1000 |
| 8 | ff/27C | 20270109 | 1000 |
| 9 | ff/125C | 20270110 | 1000 |
| 10 | sf/-40C | 20270111 | 1000 |
| 11 | sf/27C | 20270112 | 1000 |
| 12 | sf/125C | 20270113 | 1000 |
| 13 | fs/-40C | 20270114 | 1000 |
| 14 | fs/27C | 20270115 | 1000 |
| 15 | fs/125C | 20270116 | 1000 |

15,000 draws planned.

### Sizing, from the grader's own estimates

The predecessor report's `sample_size.required_n` at confidence 0.95 and
`target_ci_halfwidth` 0.01 is 183 at each zero-exceedance corner, 1,825 at
each one-exceedance corner and 3,458 at the two-exceedance corner
(`manifests/yield/por-thresholds-vup-a21a8ca0/README.md`). Those are
planning estimates conditioned on a rate seen in 20 draws. Five of 300 draws
exceeded the reference (1.7 %), and a corner with no exceedance in 20 draws
is consistent (95 % upper bound) with a rate up to 16.8 %, so 183 would be
sufficient only where the next 183 draws again show none.

This campaign therefore plans a uniform **N = 1,000 per corner**, which
exceeds the 183 estimate everywhere and is sized so that the observed
interval reaches +/-0.01 whenever a corner's true exceedance rate is up to
about 2.4 % (23 of 1,000; exact binomial, 0.95). A corner whose rate is
higher than that will come back `insufficient` exactly as the grader says,
toward its own larger estimate; that residual is the result and is retained,
not topped up after the fact.

### Known-bad control population

| field | value |
|---|---|
| what | the same `real-bias-core` comparator, testbench, stimulus, corner and extraction path, with `monte_carlo.mismatch_scale = 2.5` |
| how it acts | klt writes the sky130 local-mismatch switch `mc_mm_switch` at 2.5 x its nominal value into every sample's deck, after the `.lib`, so every per-instance mismatch sigma is 2.5 x nominal; the request is otherwise byte-for-byte the nominal request's |
| base seed | `20271101`; request k runs with `20271101 + k` in the same corner order (20271102..20271116), disjoint from the nominal seeds (the driver refuses an overlap) |
| planned N | 200 per corner, 3,000 draws |
| expected direction | **lower yield against the same 2.97 V reference**: the nominal VPOR-up sigma is 0.08-0.17 V at a mean of 2.67-2.75 V, so 2.5 x sigma puts roughly a sixth of the draws over the reference, and more realisations fail to release at all |
| kept separate | the control's draws are never pooled into a nominal population; `klt yield` grades them as each measurement's `negative_control` |

`detected` requires the control's empirical yield to be lower than the
nominal's with non-overlapping Clopper-Pearson intervals. An undetected
control is published as `not_detected` and makes item 6
`negative_control_not_detected`; it is not retried with a larger scale.

## Grading (fixed here)

- `klt yield` at its defaults: confidence 0.95, `target_ci_halfwidth` 0.01,
  `min_samples` 2, with the pinned grader `klayout-tools[yield]==0.9.2`.
- Limit: `limits: {"max": 2.97}`, the DR-004 section 2b provisional reference
  (proposed, not ratified). No `target_yield`.
- One measurement per corner, `vup_<process>_<temperature>C`, samples = that
  corner's valid draws' `vup` in record order.
- An excluded draw (no clean single rising edge: `no_transition`,
  `multiple_transitions`, `unresolved`, `wrong_direction`, no waveform) is
  `failed_unmeasurable`: a failure kept in the denominator, never dropped.
- A missing draw (planned, but absent from the fleet's report) is disclosed
  in the sample set's provenance and in the record's draw accounting; it is
  not imputed and enters no count.
- Report per corner: exceedance count, empirical yield with its interval,
  `sample_size` verdict, and the control's verdict.

## Commands

```sh
cd sim/por-comparator-thresholds
python3 run_thresholds_campaign.py run --axis mc --run-id yield749 \
    --mc-process tt --mc-process ss --mc-process ff --mc-process sf --mc-process fs \
    --mc-seed 20270101 --mc-n 1000 \
    --mc-control-scale 2.5 --mc-control-seed 20271101 --mc-control-n 200 \
    --jobs 8 --wait-for-capacity 1500
python3 run_thresholds_campaign.py record --run-id yield749 --author "<name>"
```

A request refused for fleet capacity is re-submitted unchanged with
`run --retry-failed`; nothing runs as a local grid.
