# temp-core-accuracy-mc -- temp_core temperature error under mismatch (issue #105)

Full-signal-path mismatch Monte Carlo of `temp_core` (PTAT/CTAT vs temperature,
-40...125 C, process corners and supply), reported as **temperature error in
degC**, untrimmed and with a 1-point (27 C) gain trim, with a per-term
attribution (PNP pair, amplifier offset, PTAT-gain resistor ratio, branch-current
mirror, everything else) and an all-terms aggregate. It is **evidence only**:
DR-003 row 2 (`[TBD-1]`) is not touched and nothing under `spec/` changes.
`experiment.json` states the claim, the 3-sigma convention, the PVT + MC matrix,
the term list, the operating-point guards and the unmeasured terms.

Read the newest `records/<id>.md` for results. Records are append-only: a re-run
mints a new id and a correction names what it supersedes (`--supersedes`).

## What is (and is not) in the aggregate

Only **local** device mismatch from the PDK model library (`<corner>_mm`
sections, `monte_carlo.vary = mismatch`) is sampled. Global process Monte Carlo,
systematic/gradient mismatch, dynamic (cold-start) behaviour, trim-ladder
resolution and the readout chain are **not** measured; the record repeats this
list under "Not measured". Operating-point trust (the cold-start branch question)
is taken from the #86 solver-sweep record
`sim/temp-core-startup-solver/records/20261010-200708-47b96e5` and inherits its
limits; this campaign adds physical guards on every sample instead of repeating
that sweep.

## Method in four lines

1. One `klt sim` request per **term** (`nominal`, `none`, `pnp`, `amp`, `res`,
   `mirror`, `other`, `all`), 5 `_mm` process sections x 3 supplies x N samples,
   submitted to the Spot batch fleet as one request per process section (the fleet
   job limit is ~1 h at concurrency 1; a single 3000-unit request timed out). The runner never launches ngspice over a
   grid and never falls back to a local grid.
2. Exactly one device group has mismatch live in a term run; the others are
   instantiated through `mmoff_*` wrapper subckts that zero the model library's
   mismatch-sigma `.param`s in the wrapper scope. Controls: `none` (everything
   wrapped) must equal `nominal` exactly; every term row must be nonzero. The
   `none` control is graded **three-state** -- PASS / FAIL / NOT VERIFIED: a
   corner with no valid sample, no usable nominal point, or no report at all
   compared nothing, so it can never read 0 V, and one such corner makes the
   whole control NOT VERIFIED (named in the record) however flat the compared
   corners are. Grading is against the expected 5 x 3 corner grid, so a process
   section that produced no report leaves its three corners uncompared rather
   than shrinking the corner count (`test_none_control.py`).
3. Temperature is swept **inside** each ngspice process (`dc temp -40 125 1`):
   klt derives the per-sample seed from the corner index, so a klt temperature
   axis would give a different device realisation at each temperature.
4. Error in degC = (PTAT_sample - PTAT_nominal) / S, with S the same-corner
   nominal full-range slope; 3 sigma = 3 x sample standard deviation per corner.
   Samples failing a physical operating-point guard at any of -40/27/125 C are
   excluded, counted and disclosed. The guards include a branch-consistency
   check (V(NA)-V(NB) must agree across the three temperatures to 0.5 mV), so a
   DC solution that jumps to another branch at a single temperature is caught.

`record` can re-grade an existing run without re-simulating (`record --run-id
<id> --supersedes <old record id>`); the record states the grading SHA next to
the run SHA.

On an archived-snapshot run (`--netlist-snapshot`), `--supersedes` names the record that owns the
snapshot or, for a later regrade, a committed record of the same run on that snapshot whose per-unit
fleet job ids are this run's; any other record is refused. A resume that only re-ran the nominal
reference (no Monte Carlo block) does not count as a Monte Carlo submission at its default N.

## Measured: DR-007 degenerated-mirror variant (issue #284)

`run --variant mirror-degen` rewrites the generated deck only (XMP1..3 L4 W8 -> W32, plus a series
`res_xhigh_po` W2 L660, about 679 kOhm, per leg) and `compare` grades a baseline + variant pair of
`nominal`, `none` and `mirror` terms into one record. Record
`records/20261107-235128-679442ca.md` (N = 100 per corner, pin `f6eeac7`, batch fleet) reports the
measured mirror-term ratio next to DR-007's 0.10x projection (about 0.09 untrimmed worst corner, 0.08
1-point trim) and the per-corner guard failures, including the 2.97 V corners. DR-007 itself is
unedited; its update belongs to the ratification lane. Example:

```bash
python3 sim/temp-core-accuracy-mc/run_accuracy_mc.py run --run-id <id> --n 100 --wait-for-capacity 600 --term nominal --term none --term mirror
python3 sim/temp-core-accuracy-mc/run_accuracy_mc.py run --run-id <id> --variant mirror-degen --n 100 --wait-for-capacity 600 --term nominal --term none --term mirror
python3 sim/temp-core-accuracy-mc/run_accuracy_mc.py compare --run-id <id>
```

## Re-running a superseded record like for like

`run --netlist-snapshot <record-id>` ships that record's own committed decks instead of decks
built from the live `design/netlist/` sources, which may by then be a later circuit revision. A
`record` snapshot is flat (`netlist-snapshots/<record-id>/<term>[.<process>].spice`); a
`compare` snapshot keeps each deck under its own deck name (`<record-id>/baseline/`,
`<record-id>/<variant>/`). Every deck is read from the commit, never the working copy, and
`record` / `compare` verify the run directory against those bytes before writing anything; the
record they write must carry `--supersedes <that record-id>`. The record then has an
`archived_netlist` block, a `Netlist source` line and an `archived_netlist` link.

What a superseding record is to the one it replaces is read off the two records' `.json` twins,
not stated by a literal: a re-grade of the same fleet outputs needs the same `run_id` *and* the same fleet job
ids per unit (a resume keeps its run id and can add jobs); different job ids are a new fleet
run, and missing or partly shared ids are reported as not established, never as a different
run. A new fleet run's inputs (N, seed, term list and corner grid, guards, device
groups) are each set beside the predecessor's, `equal` or `DIFFERS`. Both `.json` twins carry a
`pdk` block: the recording host's install, every fleet runner's own PDK stamp, how many jobs
reported one, `fleet_matches_pin`, and klt's runner-vs-client model-library comparison when the
runners made one (`fleet_models_lib_comparison`; each job's own `runner_pdk`,
`models_lib_comparison` and `runner_models_lib_sha256` sit under `fleet.<term>.jobs`).

## Cold start (from a clean checkout)

Prerequisites are machine-level: `ngspice`, the pinned sky130A PDK
(`ciel enable --pdk-family sky130 -l sky130_fd_pr f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`),
`python3` (3.9+, standard library only) and `klt` on `PATH`. Monte Carlo goes to
the 2am EDA batch fleet (`KLT_SIM_BACKEND=batch`); on a host with no fleet access
`run` records a refusal and the affected terms are NOT-RUN -- it does not fall back
to a local grid.

```bash
# 0. debug only: a SINGLE-corner LOCAL probe (a few samples; not evidence)
python3 sim/temp-core-accuracy-mc/run_accuracy_mc.py probe --run-id dbg --term nominal --term all --n 3

# 1. commit first: the runner refuses to start from a dirty tree (provenance-clean records)
# 2. submit every term to the fleet (default N = 30 per corner, seed 20261010; one fleet request per term x process section)
python3 sim/temp-core-accuracy-mc/run_accuracy_mc.py run
#    resume after an interrupted/refused submit (terms with a usable report.json are skipped):
python3 sim/temp-core-accuracy-mc/run_accuracy_mc.py run --run-id <id> --resume

# 3. grade, write sim/temp-core-accuracy-mc/{records,netlist-snapshots,corners}/<new id>
python3 sim/temp-core-accuracy-mc/run_accuracy_mc.py record --run-id <id>
```

Raw fleet outputs land in the git-ignored `sim/build/temp-core-accuracy-mc/<run id>/`;
`record` keeps what is evidence: scrubbed netlists and requests in the tracked tree, and
per-sample CSVs, nominal point logs and each fleet job's own klt `report.json` (the runner's
PDK stamp and model-library comparison) in the fleet artifact store (`sim/README.md`).
`record` refuses to overwrite an existing record id and refuses a run made from a dirty
tree.

## Layout

| Path | Content |
|---|---|
| `experiment.json` | claim, 3-sigma convention, PVT + MC settings, terms, guards, unmeasured terms |
| `run_accuracy_mc.py` | runner (`run`, `probe`, `record`); builds the per-term deck and request |
| `records/<id>.{md,json}` | the evidence record and its machine-readable twin |
| `netlist-snapshots/<id>/` | generated deck and request for every term |
| `corners/<id>/` | `samples-<term>.csv` (every sample, valid flag and guard reason) and `nominal_*.log` |
| `hand-calc-20261017.md`, `hand_calc_20261017.py` | issue #187: closed-form Pelgrom check of the mirror/amplifier terms against record `20261011-165907-69d13ac` (verdict: confirmed) |
