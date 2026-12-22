# `por-thresholds` yield evidence: VPOR-up against the provisional 2.97 V reference (issue #749)

The `klt yield` report T1 item 6 cites for the `por-thresholds` spec row
(`manifests/sky130-temp-por.json`, `evidence."6"`), and the sample-set document it was
computed from. It is the successor of `manifests/yield/por-thresholds-vup-a21a8ca0/` and
replaces it as the row's citation. No simulation was run for this page: both files are
derived from a committed, append-only record, and the derivation is reproducible with the
commands at the end.

The row is **not ratified**. The manifest carries `"ratified": false` on it, and nothing
here is a spec claim. DR-004 supplies the provisional comparison (#137 owns its
ratification); the report declares no target yield, because none is ratified.

## Predecessor history

| step | what it left |
|---|---|
| #348, record `20261123-210355-a21a8ca0` | 20 local-mismatch draws at each of 15 corners of the `real-bias-core` comparator (300 draws; 5 over 2.97 V) |
| #458, `manifests/yield/por-thresholds-vup-a21a8ca0/` | the `klt yield` report item 6 graded `undersized_sample`: 183 / 1,825 / 3,458 draws required at the zero-, one- and two-exceedance corners, no negative control |
| #494 | the five over-limit draws dispositioned as the statistical tail of each corner's own sigma (5 observed against 6.56 Gaussian-expected) |
| #678 | the record's seven fleet jobs verified against the pinned open_pdks `f6eeac7` stamp |
| **#749, record `20261221-225231-999676dc-real-bias-core-mismatch-mc`** | this campaign: 15,000 planned nominal draws, 3,000 planned control draws, 15 separate populations, a known-bad control |

## Where the samples come from

- **Campaign record**: `sim/por-comparator-thresholds/records/20261221-225231-999676dc-real-bias-core-mismatch-mc.json`
  (issue #749, `run_thresholds_campaign.py run --axis mc`, run `yield749`).
- **Plan, committed before the first submit**:
  `sim/por-comparator-thresholds/plans/20261221-issue-749-yield-campaign.md`. It fixes the
  design and PDK revisions, the planned draws and seeds per corner and the control with its
  expected direction. The run's `run.json` records submit commit `f8c58301`; the record
  was written at `999676dc`.
- **Variant**: `real-bias-core`, the block that ships. Local mismatch only (`vary:
  mismatch`, `_mm` sections), the primary 100 V/s rate, `.tran ... uic`, without the 50 V/s
  half-rate guard (unguarded, as the predecessor's MC points are). The DUT, testbench and
  extractor are byte-identical to the predecessor record's run commit `13bbc7b2`, and the
  fleet's netlist closure digest (`f57db085...`) is the predecessor's.
- **Requests**: one `klt sim` request per corner carrying all its draws, base seed
  20270101 (request k = base + k, k = 1..15 in the table's order; no request seed
  collides with the predecessor's `20261202`..`20261216`). The deck is the predecessor's;
  `n`, `seed` and `options.save_vectors` (the saved waveform restricted to the vectors the
  record reads) are the declared differences.
- **Fleet**: 30 jobs on 30 instances, runner klt
  0.10.0, ngspice-47; every worker's
  open_pdks stamp reads `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (`fleet_matches_pin: match`,
  30 of 30 jobs reporting).
- **Quantity**: `vup`, the VDD at which `POR_RAW` rises on the constant-rate up-sweep, in
  volts, carried exactly as the record stores it.
- **Exclusions (paired-edge eligibility rule)**: a draw is measured only with a clean, single,
  correctly directed edge on **both** the rising and the falling sweep. Every other draw is
  `failed_unmeasurable` (a failure `klt yield` keeps in the denominator), never dropped, even
  when its rising edge is clean and its `vup` exists. Of the 42 excluded control draws, 17 never
  release reset (`failed_release`: no transition on the rising sweep, `POR_RAW` stayed low). The
  other 25 are `excluded_other`; among them, two have a clean rising edge and multiple falling
  transitions. The record's own `definitions` text words `failed_release` as `no_transition`; its
  counts are the same under the rising-sweep rule.
- **Per-draw CSVs and submit provenance**: see the
  [issue #749 corrections](../../../sim/por-comparator-thresholds/corrections/20261221-issue-749/README.md).
  The record's stored `samples.csv` files have blank voltage columns on valid rows and are
  superseded by the copies cited there; five requests were submitted from a dirty tree and are
  reconciled there against the fleet's copy of their inputs.
- **Missing draws** are disclosed below and in `provenance.draw_accounting`; they enter no
  count and are not imputed.

## Draw accounting (planned against returned)

| population | requested | returned | measured | failed-release | excluded (other) | missing |
|---|---|---|---|---|---|---|
| nominal | 15,000 | 15,000 | 15,000 | 0 | 0 | 0 |
| known-bad control | 3,000 | 3,000 | 2,958 | 17 | 25 | 0 |

30 fleet jobs (15 nominal, 15 control), runner klt 0.10.0 on c7i/m7i 4xlarge spot instances. 12 requests carry earlier failed attempts, each re-submitted unchanged: launches refused on the submitting host (`batch_launch_credentials`: the provisioner's IMDS credential resolution timed out; two `job.json` upload races), and one nominal request, fs/27C, whose first job was reclaimed by Spot 156 s in (`interrupted`) and whose client was stopped after the reclamation rather than after the 1,800 s grace. Nothing fell back to a local grid.

## The limit and why it is provisional

Every measurement carries `limits: {"max": 2.97} and nothing else: DR-004 section 2b
(`spec/decision-records/DR-004-por-threshold-hysteresis-ramp-recommendation.md`), `proposed`,
not ratified. One-sided, on the rising threshold only; inclusive `max` because no draw
equals the boundary; no `target_yield`, so every measurement is `status: reported`.

## What the report says

`klt yield` at its default settings (confidence 0.95, `target_ci_halfwidth` 0.01,
`min_samples` 2), graded with `klayout-tools[yield]==0.9.2` (`klt_yield_native` 0.1.0).
Yield is `yield.empirical` with its exact (Clopper-Pearson) 95 % interval; `N req` is the
report's own `sample_size.required_n` for a ±0.01 interval at the observed rate.

| corner | request seed | returned / measured / failed-release / excluded / missing | draws over 2.97 V | VPOR-up mean ± s (V) | empirical yield (95 % CI) | N req | sample size | control yield (95 % CI) | control |
|---|---|---|---|---|---|---|---|---|---|
| tt/-40C | 20270102 | 1000 / 1000 / 0 / 0 / 0 | 16 | 2.7055 ± 0.1184 | 0.984 [0.974, 0.991] | 605 | sufficient | 0.780 [0.716, 0.835] | detected |
| tt/27C | 20270103 | 1000 / 1000 / 0 / 0 / 0 | 20 | 2.7100 ± 0.1193 | 0.980 [0.969, 0.988] | 753 | sufficient | 0.790 [0.727, 0.844] | detected |
| tt/125C | 20270104 | 1000 / 1000 / 0 / 0 / 0 | 13 | 2.7054 ± 0.1204 | 0.987 [0.978, 0.993] | 493 | sufficient | 0.795 [0.732, 0.849] | detected |
| ss/-40C | 20270105 | 1000 / 1000 / 0 / 0 / 0 | 20 | 2.7026 ± 0.1219 | 0.980 [0.969, 0.988] | 753 | sufficient | 0.780 [0.716, 0.835] | detected |
| ss/27C | 20270106 | 1000 / 1000 / 0 / 0 / 0 | 22 | 2.7132 ± 0.1220 | 0.978 [0.967, 0.986] | 827 | sufficient | 0.750 [0.684, 0.808] | detected |
| ss/125C | 20270107 | 1000 / 1000 / 0 / 0 / 0 | 24 | 2.7081 ± 0.1227 | 0.976 [0.964, 0.985] | 900 | insufficient | 0.785 [0.722, 0.840] | detected |
| ff/-40C | 20270108 | 1000 / 1000 / 0 / 0 / 0 | 10 | 2.6989 ± 0.1198 | 0.990 [0.982, 0.995] | 381 | sufficient | 0.730 [0.663, 0.790] | detected |
| ff/27C | 20270109 | 1000 / 1000 / 0 / 0 / 0 | 23 | 2.7025 ± 0.1250 | 0.977 [0.966, 0.985] | 864 | sufficient | 0.775 [0.711, 0.831] | detected |
| ff/125C | 20270110 | 1000 / 1000 / 0 / 0 / 0 | 14 | 2.6976 ± 0.1229 | 0.986 [0.977, 0.992] | 531 | sufficient | 0.805 [0.743, 0.858] | detected |
| sf/-40C | 20270111 | 1000 / 1000 / 0 / 0 / 0 | 15 | 2.6971 ± 0.1208 | 0.985 [0.975, 0.992] | 568 | sufficient | 0.800 [0.738, 0.853] | detected |
| sf/27C | 20270112 | 1000 / 1000 / 0 / 0 / 0 | 20 | 2.7038 ± 0.1200 | 0.980 [0.969, 0.988] | 753 | sufficient | 0.860 [0.804, 0.905] | detected |
| sf/125C | 20270113 | 1000 / 1000 / 0 / 0 / 0 | 12 | 2.7001 ± 0.1233 | 0.988 [0.979, 0.994] | 456 | sufficient | 0.735 [0.668, 0.795] | detected |
| fs/-40C | 20270114 | 1000 / 1000 / 0 / 0 / 0 | 20 | 2.7091 ± 0.1210 | 0.980 [0.969, 0.988] | 753 | sufficient | 0.815 [0.754, 0.866] | detected |
| fs/27C | 20270115 | 1000 / 1000 / 0 / 0 / 0 | 19 | 2.7168 ± 0.1213 | 0.981 [0.970, 0.989] | 717 | sufficient | 0.760 [0.695, 0.817] | detected |
| fs/125C | 20270116 | 1000 / 1000 / 0 / 0 / 0 | 17 | 2.7092 ± 0.1186 | 0.983 [0.973, 0.990] | 642 | sufficient | 0.800 [0.738, 0.853] | detected |

- **Sample size**: 14 of 15 corners are `sufficient` and one, `vup_ss_125C`, is
  `insufficient`: its observed exact interval is 0.976 [0.964, 0.985], a half-width just
  over the 0.01 target at N = 1,000 (24 of 1,000 draws over the reference). The residual is
  retained as the report states it, not topped up after the fact; `N req` is the grader's
  normal-approximation estimate at each corner's observed rate, quoted for planning.
- **Over the reference**: 265 of the 15,000 measured nominal draws
  exceed 2.97 V, and 0 realisations never release reset; each is
  a failure to the grading. An over-limit draw and a failed release are both failures of the same one-sided comparison.
- **Negative control**: 15 of 15 `detected`.
  The control is the same testbench, DUT, stimulus, corner and extraction path with
  `monte_carlo.mismatch_scale = 2.5` (klt writes the sky130 mismatch switch
  `mc_mm_switch` at 2.5 x nominal into every sample's deck; the report's
  per-sample `mismatch_scale` reads 2.5 on every returned control draw).
  Its draws come from base seed 20271101, disjoint from the nominal seeds, and are never
  pooled into a nominal population: `klt yield` grades each corner's control as that
  measurement's `negative_control`, `detected` only when its empirical yield is lower than
  the nominal's with non-overlapping intervals. The planned direction was lower yield; a
  `not_detected` control would be kept as such.

## What this does not claim

- It does not establish a yield figure for the row: no target is ratified, and the report
  passes or fails nothing.
- It does not check the falling threshold or the hysteresis; `por-hysteresis` and
  `temperature-error` remain uncovered.
- It is not evidence against a ratified limit. When DR-004 is ratified, the limit, the
  sample size and the control all have to be revisited.
- `klt signoff` renders item 6 from this report's own verdicts: `undersized_sample` while
  any measurement is `insufficient`, `negative_control_not_detected` while any control is,
  and otherwise `partial_coverage` for as long as the row set stays unratified and
  uncovered. The row stays unratified and no target yield is declared.

## Reproduce

From the repository root, with the pinned build and its yield extra:

```sh
python3 -I manifests/yield/build_por_thresholds_vup_yield.py --check
cd manifests/yield/por-thresholds-vup-999676dc
uvx --from "klayout-tools[yield]==0.9.2" klt yield samples.json --format json > report.json
```

The first command rebuilds `samples.json` from the record in memory and exits non-zero if
the committed file differs; drop `--check` to rewrite it. The second reproduces
`report.json` byte-for-byte (`klt yield` exits 0 for a `reported` document). `python3 -I
manifests/yield/test_build_por_thresholds_vup_yield.py` pins the record, the sample set and
the report to each other without running `klt`. The record itself is re-derived from the
fleet reports with `python3 run_thresholds_campaign.py record --run-id yield749` (see the
campaign README).

The report records `"samples": "samples.json"`, which `klt signoff` resolves relative to
this directory. The manifest cites the report without a `content_hash` pin: a `klt yield`
report carries no `provenance.input` block, and `manifests/check-citations.py` fails a pin
closed when the envelope has none to compare against.
