# `por-thresholds` yield evidence: VPOR-up against the provisional 2.97 V reference

The `klt yield` report T1 item 6 cites for the `por-thresholds` spec row
(`manifests/sky130-temp-por.json`, `evidence."6"`), and the sample-set
document it was computed from. No simulation was run for it: both files are
derived from a committed, append-only record, and the derivation is
reproducible with the commands at the end of this page.

The row is **not ratified**. The manifest carries `"ratified": false` on it,
and `klt signoff` grades item 6 `unmet` with reason `undersized_sample`
because of this report. Nothing here is a spec claim.

## Where the samples come from

- **Campaign record**:
  `sim/por-comparator-thresholds/records/20261123-210355-a21a8ca0-real-bias-core-mismatch-mc.json`
  (issue #348, `run_thresholds_campaign.py run --axis mc`).
- **Variant**: `real-bias-core`, the block that ships. Local mismatch only
  (`vary: mismatch`), at the primary 100 V/s sweep rate, without the 50 V/s
  half-rate guard (the record discloses the MC points as unguarded).
- **Requests**: one `klt sim` request per process x temperature corner,
  N = 20 draws each, 15 corners, 300 draws in total.
- **Seeds**: request k ran with `20261201 + k` (k = 1..15 in the table's
  order), so the record's base seed is never any request's actual seed; the
  per-request seeds are in the table and in the report's
  `source.provenance.request_seeds`, an untyped key because `klt yield`'s
  typed `provenance.seed` is a single integer
  (klayout-tools#8847). Each draw's own derived seed is in the record.
- **Quantity**: `vup`, the VDD at which `POR_RAW` rises on the constant-rate
  up-sweep, in volts, carried exactly as the record stores it.
- **Exclusions**: every corner has 20 valid draws and none excluded. The
  builder would count an excluded draw as `failed_unmeasurable` (a failure
  `klt yield` keeps in the denominator), never drop it.

## The limit and why it is provisional

Every measurement carries `limits: {"max": 2.97}` and nothing else.

- **Source**: DR-004 section 2b
  (`spec/decision-records/DR-004-por-threshold-hysteresis-ramp-recommendation.md`),
  which is `proposed`, not ratified. It recommends that no bound tighter than
  "VPOR-up, max < 2.97 V by a Monte Carlo-backed margin" be ratified yet; the
  2.97 V is DR-001's low supply rail, and section 2a's structural check is
  stated against it as a corner margin of +257 mV.
- **Shape of the claim**: one-sided, on the rising threshold only. DR-004
  proposes no numerical mismatch window for the falling threshold or for the
  hysteresis, and its corner extrema in sections 2a/3a cannot supply one, so
  no yield report is produced for `por-hysteresis` and that row stays
  uncovered.
- **Inclusive bound**: DR-004 words the reference as a strict inequality. The
  limit uses `klt yield`'s default inclusive `max` because no draw equals the
  boundary, so the two readings give the same result.
- **No `target_yield`**: the row has no ratified yield target, so none is
  declared. `klt yield` therefore reports every measurement (`status:
  reported`) rather than passing or failing it.

## What the report says

`klt yield` at its default settings (confidence 0.95, `target_ci_halfwidth`
0.01, `min_samples` 2), graded with `klayout-tools[yield]==0.9.2`
(`klt_yield_native` 0.1.0).

| corner | request seed | N valid / excluded | draws over 2.97 V | VPOR-up mean ± s (V) | empirical yield (95 % CI) | N required for ±0.01 |
|---|---|---|---|---|---|---|
| tt/-40C | 20261202 | 20 / 0 | 0 | 2.7441 ± 0.0955 | 1.00 [0.832, 1.000] | 183 |
| tt/27C | 20261203 | 20 / 0 | 0 | 2.7326 ± 0.0971 | 1.00 [0.832, 1.000] | 183 |
| tt/125C | 20261204 | 20 / 0 | 0 | 2.6657 ± 0.1202 | 1.00 [0.832, 1.000] | 183 |
| ss/-40C | 20261205 | 20 / 0 | 0 | 2.7052 ± 0.0987 | 1.00 [0.832, 1.000] | 183 |
| ss/27C | 20261206 | 20 / 0 | 0 | 2.7116 ± 0.1696 | 1.00 [0.832, 1.000] | 183 |
| ss/125C | 20261207 | 20 / 0 | 2 | 2.7130 ± 0.1505 | 0.90 [0.683, 0.988] | 3458 |
| ff/-40C | 20261208 | 20 / 0 | 1 | 2.7178 ± 0.1212 | 0.95 [0.751, 0.999] | 1825 |
| ff/27C | 20261209 | 20 / 0 | 0 | 2.6831 ± 0.1041 | 1.00 [0.832, 1.000] | 183 |
| ff/125C | 20261210 | 20 / 0 | 0 | 2.7300 ± 0.1439 | 1.00 [0.832, 1.000] | 183 |
| sf/-40C | 20261211 | 20 / 0 | 0 | 2.6724 ± 0.0785 | 1.00 [0.832, 1.000] | 183 |
| sf/27C | 20261212 | 20 / 0 | 1 | 2.7246 ± 0.1624 | 0.95 [0.751, 0.999] | 1825 |
| sf/125C | 20261213 | 20 / 0 | 0 | 2.7117 ± 0.0741 | 1.00 [0.832, 1.000] | 183 |
| fs/-40C | 20261214 | 20 / 0 | 0 | 2.7029 ± 0.0885 | 1.00 [0.832, 1.000] | 183 |
| fs/27C | 20261215 | 20 / 0 | 0 | 2.7462 ± 0.1052 | 1.00 [0.832, 1.000] | 183 |
| fs/125C | 20261216 | 20 / 0 | 1 | 2.7394 ± 0.1333 | 0.95 [0.751, 0.999] | 1825 |

- **Sample size**: every corner is `sample_size.verdict: insufficient`. With
  N = 20 a zero-failure corner bounds its yield only from below ("at least
  83.2 % at 95 % confidence") and needs 183 draws for a ±1-point interval; the
  corners with a failing draw need 1825 or 3458. This is the report's own
  verdict and `klt signoff` reports it as `undersized_sample`; it is kept, not
  tuned away.
- **Over the reference**: 5 of the 300 draws exceed 2.97 V (two at ss/125 C,
  one each at ff/-40 C, sf/27 C and fs/125 C). At those four corners the
  empirical yield is 0.90 or 0.95 with a wide interval. These are the same
  five draws the characterization report's E8 entry already quantifies per
  corner and #494 (closed) dispositioned as the expected tail of each
  corner's own sigma (5 observed against 6.56 Gaussian-expected, no draw
  beyond +3.1 sigma of its corner): a tolerable statistical tail, no design
  action. This report adds no attribution and changes that disposition in no
  way; it is the same data seen through `klt yield`'s limit and interval.
  DR-004's +257 mV corner margin is a no-mismatch number; this is the
  mismatch spread beside it, at N = 20.
- **Negative control**: none was declared, because the campaign has no seeded
  known-bad variant. `klt yield` warns and `klt signoff` records
  `yield_campaign.negative_control: not_declared` beside the refusal.
- **Not sampled** (from the record): global process Monte Carlo, the ideal
  bias variant, the resistor-skew axis, the half-rate guard and post-layout
  parasitics. The corners are not pooled: temperatures drew independent
  realisation sets, so no cross-corner or per-sample temperature claim is
  made.

## What this does not claim

- It does not check the falling threshold or the hysteresis; see the limit
  section.
- It does not establish a yield figure for the row: N is too small and no
  target exists.
- It is not evidence against a ratified limit. When DR-004 is ratified, the
  limit, the sample size and the negative control all have to be revisited.

## Reproduce

From the repository root, with the pinned build and its yield extra installed
(`pip install "klayout-tools[yield]==0.9.2"`):

```sh
python3 -I manifests/yield/build_por_thresholds_vup_samples.py --check
cd manifests/yield/por-thresholds-vup-a21a8ca0
klt yield samples.json --format json > report.json
```

The first command rebuilds `samples.json` from the record in memory and exits
non-zero if the committed file differs; drop `--check` to rewrite it. The
second reproduces `report.json` byte-for-byte (`klt yield` exits 0 for a
`reported` document). `python3 -I
manifests/yield/test_build_por_thresholds_vup_samples.py` pins the record,
the sample set and the report to each other without running `klt`.

The report records `"samples": "samples.json"`, which `klt signoff` resolves
relative to this directory, so it hashes the committed sample set from any
repository-root invocation. The manifest cites the report without a
`content_hash` pin: a `klt yield` report carries no `provenance.input`
block, and `manifests/check-citations.py` fails a pin closed when the envelope
has none to compare against.
