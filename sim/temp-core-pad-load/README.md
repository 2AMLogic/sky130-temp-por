# temp-core-pad-load -- what the unbuffered PTAT/CTAT pads cost at the DR-005 loads (issue #598)

DR-005 delivers `temp_core`'s PTAT and CTAT **unbuffered** and proposes a 1 GΩ consumer
load on PTAT, "to be confirmed or moved by the evidence". This experiment is that
evidence at one nominal corner: the measured change each pad undergoes under the loads
DR-005 (b) names, and the startup lag a capacitive load adds. It is **evidence only** --
DR-005 supplies no numeric pass/fail bound on loading error, so nothing here is graded
against the `sensor-output` row; #599 owns that citation once #137 releases a limit.

Read the newest `records/<id>.md` for results. Records are append-only: a re-run mints a
new id and a correction names what it supersedes (`--supersedes`).

## Measured pad loading

The [corrected record](records/20261203-211141-df3355b8.md) uses the nine cases from fleet job
`klt-sim-e89afa5ff79f` and supersedes [the original record](records/20261203-202913-9678aff2.md).

Eight of nine cases sit on a usable operating point. Against the 1 TΩ / 0 F reference
(PTAT 1.4140905 V, CTAT 0.6582613 V at tt / 27 °C / 3.3 V):

| load | PTAT dV/V_ref (settled) | CTAT dV (settled) |
|---|---:|---:|
| 1 GΩ on PTAT | −3.178e-03 (−4.494 mV) | 0 |
| 100 MΩ on PTAT | −3.093e-02 (−43.73 mV) | 0 |
| 1 GΩ on CTAT | −7.13e-04 (−1.009 mV, through the loop) | −0.133 mV |
| 100 MΩ on CTAT | −7.22e-03 (−10.21 mV, through the loop) | −1.334 mV |
| 1 GΩ on both | −3.889e-03 (−5.500 mV: the two per-pad effects to within 3 µV) | −0.133 mV |
| 100 MΩ on both | unusable operating point (non-physical branch, see below) | — |

For capacitive loads, the table gives the first sample at which the pad is within 1 mV
of the C = 0 reference transient and stays within that band at every later sample.

| capacitance on both pads | PTAT | CTAT |
|---|---:|---:|
| 10 pF | 500 µs | 100 µs (first sample) |
| 100 pF | 5 ms | 500 µs |

- PTAT's source resistance is **3.19 MΩ** (3.188 MΩ from the 1 GΩ row, 3.191 MΩ from the
  100 MΩ row), which replaces DR-005's ~3 MΩ drawn-geometry estimate. The 1 GΩ proposal
  costs −0.318 %, about 0.95 K at 300 K before trim -- DR-005's "~0.3 %, ~1 K" first-order
  estimate is confirmed, not moved.
- A CTAT load reaches PTAT: the load draws current from XQ1's emitter, VBE drops and the
  ΔVBE loop lowers the PTAT branch current, so a consumer on CTAT alone shifts PTAT by
  −7.2e-03 at 100 MΩ. CTAT's own source resistance is 202 kΩ.
- A capacitive load leaves the settled pads unchanged to the printed digit and delays
  startup instead. The lag is far larger than `Rsource * C` (32 µs at 10 pF, 319 µs at
  100 pF) because the pad is driven by a current source into `Rsource`: during the ramp the
  pad can rise no faster than the PTAT branch current can charge C. That current is
  0.44 µA once settled (the settled PTAT voltage over its source resistance), a ceiling of
  44 mV/µs at 10 pF and 4.4 mV/µs at 100 pF, and it is still establishing while the loop
  starts, so the measured rise is slower still. At the end of the 100 µs ramp PTAT is
  640 mV (10 pF) and 1.32 V (100 pF) below the unloaded transient; it is within 1 mV by
  500 µs and 5 ms.
- `both_100m` (100 MΩ on both pads) settles on a **non-physical branch**: PTAT reads
  4.97 V, above the 3.3 V rail, and the supply current is −6.2 mA (the circuit delivering
  power into its only source). The rail and supply-current guards flag it, the record keeps
  it as an unusable operating point and compares it with nothing, and a single-case local
  probe reproduces it to the digit -- the #19 / #22 artifact class of `sim/README.md`'s
  branch-selection rules 4 and 6, where the guards rather than a tolerance are the defense.

## What is measured

One `klt sim` request, one operating point (`tt` / 27 °C / 3.3 V), one stimulus for every
case: the `temp-core-startup` supply ramp (0 → 3.3 V over 100 µs, held to 10 ms, `uic`,
EN tied to VDD) applied to `bias_core` and `temp_core` sharing `IBIAS` exactly as
`sim/temp-core-accuracy-mc/run_accuracy_mc.py` connects them. Each pad is loaded to VSS
by an ideal resistor and capacitor whose values are the request's `corners.params` axis,
so every case is one ngspice unit of the same deck:

| case | PTAT load | CTAT load | what it isolates |
|---|---|---|---|
| `ref` | 1 TΩ / 0 F | 1 TΩ / 0 F | the DR-005 (b.1) reference every change is against |
| `ptat_1g`, `ptat_100m` | 1 GΩ, 100 MΩ / 0 F | reference | the proposed PTAT resistance and a load drawing ten times the current at the same voltage |
| `ctat_1g`, `ctat_100m` | reference | 1 GΩ, 100 MΩ / 0 F | the same two resistances on CTAT |
| `both_1g`, `both_100m` | 1 GΩ, 100 MΩ / 0 F | 1 GΩ, 100 MΩ / 0 F | a consumer loading both pads |
| `cap_10p`, `cap_100p` | 1 TΩ / 10 pF, 100 pF | 1 TΩ / 10 pF, 100 pF | the small-capacitance case and one decade up |

Per case, at ten sample times from the end of the ramp to `tstop` (100 µs, 120 µs,
150 µs, 200 µs, 300 µs, 500 µs, 1 ms, 2 ms, 5 ms, 10 ms), ngspice measures both pad
voltages with `.meas tran FIND ... AT`, interpolating between saved points as needed. From them:

- **PTAT fractional change** `(V_loaded - V_ref) / V_ref` at the same sample time,
  signed, the settled sample (10 ms) quoted as the result;
- **CTAT's voltage change** in mV (and the same fraction);
- **each pad's source resistance** `Rsource = Rload * (V_ref / V_loaded - 1)`, from the
  case that loads that pad alone -- the figure DR-005's Consequences asks a run to
  replace its drawn-geometry estimate with;
- **the capacitive effect**: the signed change against the reference *transient* at
  every sample time (the matched C = 0 comparison is the `ref` case under the same
  stimulus), the first sample from which all remaining samples have |ΔV| < 1 mV, and
  `Rsource * C` for scale.

Every PTAT/CTAT pad-voltage measurement carries `spec_row: "sensor-output"` and **no
limit**. The only limited measurements are the untagged operating-point guards (PTAT /
CTAT / NA / NB windows, loop closure, positive supply current, BIAS_OK high, both pads
settled) -- the harness windows `temp-core-startup` and `temp-core-accuracy-mc` use. A
case failing one has an unusable operating point: it is named, kept, and compared with
nothing.

## Cold start (from a clean checkout)

Prerequisites are machine-level: `ngspice`, the pinned sky130A PDK (`sim/pdk.json`),
`python3` (3.9+, standard library only) and `klt` on `PATH`. The case list goes to the
2am EDA batch fleet as ONE `klt sim` request; the runner never launches a local grid and
never falls back to one when the fleet refuses.

```bash
# 0. debug only: ONE case locally (nothing recorded)
python3 sim/temp-core-pad-load/run_pad_load.py --probe ref

# 1. show the request and the generated deck; submits nothing
python3 sim/temp-core-pad-load/run_pad_load.py --dry-run

# 2. commit first: the runner refuses to submit from a dirty tree (the record cites a resolvable sha)
# 3. submit, grade, store the raw output, write the record
python3 sim/temp-core-pad-load/run_pad_load.py --wait-for-capacity 600
```

Raw fleet outputs land in the git-ignored `sim/build/temp-core-pad-load/<record id>/`
and are stored through `sim/bin/evidence_store.py` into the fleet artifact store
(`$KLT_ARTIFACT_BROKER` required; fail closed, no fallback to committing bytes). Git
keeps `records/<id>.{md,json}`, `netlist-snapshots/<id>/{netlist.spice,request.json}`,
and the `manifests/artifacts/temp-core-pad-load-<id>.{manifest.json,summary.md}` pair.

Check the stored bytes using the manifest linked by the selected record. A metadata
correction points to the original fleet job’s artifacts.

```bash
klt artifact verify manifests/artifacts/temp-core-pad-load-20261203-202913-9678aff2.manifest.json
```

## Layout

| Path | Content |
|---|---|
| `experiment.json` | claim, operating point, stimulus, sample times, the case table, guard windows, not-measured list |
| `run_pad_load.py` | runner (`--probe`, `--dry-run`, the fleet run); builds the deck and request |
| `test_pad_load.py` | unit tests (no SPICE, no PDK) |
| `records/<id>.{md,json}` | the evidence record and its machine-readable twin |
| `netlist-snapshots/<id>/` | the generated bench deck and the request as submitted |

## Reproducing a reported change from the raw output

`klt artifact verify` the record's manifest, then read `<case>.log` for the exact deck
and ngspice's own `.meas` lines, or `<case>.waveform.json` for the saved transient. At a
fixed temperature the PTAT fractional change is `(V_loaded - V_ref) / V_ref` with both
voltages at the same sample time; `Rsource` is `Rload * (V_ref / V_loaded - 1)` from a
case that loads one pad alone. The `.json` twin carries every parsed value under
`cases[]` and every derived figure under `comparison`.
